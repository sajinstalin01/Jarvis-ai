"""Read a daily agenda from local iCalendar exports."""
from __future__ import annotations

import itertools
import re
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError


_MAX_BYTES = 4 * 1024 * 1024
_MAX_OCCURRENCES = 128
_DURATION = re.compile(r"P(?:(\d+)W)?(?:(\d+)D)?(?:T(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?)?")


@dataclass(frozen=True)
class AgendaEntry:
    starts: date | datetime
    ends: date | datetime
    title: str

    def display(self, day: date) -> str:
        if not isinstance(self.starts, datetime):
            return f"All day • {self.title}"
        start = "Ongoing" if self.starts.date() < day else self.starts.strftime("%H:%M")
        return f"{start} • {self.title}"


def _time_zone(tzid, calendar_text):
    # An export may include Windows or embedded zone names. Only system zone
    # identifiers go to the OS lookup. Custom names use the supplied file.
    system_name = re.fullmatch(r"[A-Za-z0-9_+ -]+(?:/[A-Za-z0-9_+-]+)*", tzid)
    if system_name:
        try:
            return ZoneInfo(tzid)
        except ZoneInfoNotFoundError:
            pass
    from dateutil.tz import gettz, tzical

    zone = gettz(tzid) if system_name else None
    if zone is None and "BEGIN:VTIMEZONE" in calendar_text.upper():
        from io import StringIO
        zone = tzical(StringIO(calendar_text)).get(tzid)
    if zone is not None:
        return zone
    raise ValueError("Unknown calendar time zone.")


def _wall_zone():
    try:
        from dateutil.tz import tzlocal
        return tzlocal()
    except ImportError:
        return datetime.now().astimezone().tzinfo


def _parse_time(value, parameters, calendar_text):
    value = value.strip()
    if len(value) == 8:
        return datetime.strptime(value, "%Y%m%d").date()
    utc = value.endswith("Z")
    clock = value[:-1] if utc else value
    parsed = datetime.strptime(clock, "%Y%m%dT%H%M%S" if len(clock) == 15 else "%Y%m%dT%H%M")
    tzid = parameters.get("TZID")
    return parsed.replace(tzinfo=timezone.utc if utc else _time_zone(tzid, calendar_text) if tzid else None)


def _components(text):
    stack = []
    event = None
    for line in re.sub(r"\n[ \t]", "", text.replace("\r\n", "\n")).split("\n"):
        quoted = False
        for split, character in enumerate(line):
            if character == '"':
                quoted = not quoted
            if character == ":" and not quoted:
                break
        else:
            continue
        header, raw = line[:split], line[split + 1:]
        name, *parameters = header.split(";")
        name = name.upper()
        component = raw.strip().upper()
        if name == "BEGIN":
            stack.append(component)
            if component == "VEVENT" and stack[-2:] == ["VCALENDAR", "VEVENT"]:
                event = {}
        elif name == "END":
            if component == "VEVENT" and event is not None:
                yield event
                event = None
            if stack and stack[-1] == component:
                stack.pop()
        elif event is not None and stack[-1:] == ["VEVENT"]:
            options = {key.upper(): value.strip('"') for item in parameters
                       for key, sep, value in [item.partition("=")] if sep}
            event.setdefault(name, []).append((raw, options))


def _value(event, name, default=""):
    return event.get(name, [(default, {})])[0][0]


def _first_time(event, name, text):
    item = event.get(name)
    return _parse_time(*item[0], text) if item else None


def _duration(fields, starts, text):
    ends = _first_time(fields, "DTEND", text)
    if ends is not None:
        duration = ends - starts
        if duration < timedelta(0):
            raise ValueError("Event ends before it starts.")
        return duration
    value = _value(fields, "DURATION")
    if value:
        match = _DURATION.fullmatch(value)
        if not match or not any(match.groups()):
            raise ValueError("Invalid calendar duration.")
        weeks, days, hours, minutes, seconds = (int(part or 0) for part in match.groups())
        return timedelta(weeks=weeks, days=days, hours=hours, minutes=minutes, seconds=seconds)
    return timedelta(0) if isinstance(starts, datetime) else timedelta(days=1)


def _identity(value):
    if isinstance(value, datetime) and value.tzinfo is not None:
        return value.astimezone(timezone.utc)
    return value


def _date_time(value):
    return value if isinstance(value, datetime) else datetime.combine(value, time.min)


def _render_time(value, zone):
    if not isinstance(value, datetime):
        return value
    return value.astimezone(zone) if value.tzinfo else value.replace(tzinfo=zone)


def _occurrences(fields, starts, duration, day, zone, text):
    if not (fields.get("RRULE") or fields.get("RDATE")):
        yield starts
        return
    from dateutil.rrule import rruleset, rrulestr

    rules = rruleset()
    origin = _date_time(starts)
    for rule, _ in fields.get("RRULE", []):
        if not re.search(r"(?:^|;)FREQ=(?:DAILY|WEEKLY|MONTHLY|YEARLY)(?:;|$)", rule, re.I):
            raise ValueError("Unsupported calendar recurrence frequency.")
        rules.rrule(rrulestr(rule, dtstart=origin))
    rules.rdate(origin)
    for property_name, add in (("RDATE", rules.rdate), ("EXDATE", rules.exdate)):
        for value, params in fields.get(property_name, []):
            for raw in value.split(","):
                add(_date_time(_parse_time(raw, params, text)))
    lower = datetime.combine(day, time.min, zone)
    if origin.tzinfo:
        lower = lower.astimezone(origin.tzinfo)
    else:
        lower = lower.replace(tzinfo=None)
    limit = datetime.combine(day + timedelta(days=1), time.min, zone)
    for occurrence in itertools.islice(rules.xafter(lower - duration, inc=True), _MAX_OCCURRENCES):
        candidate = occurrence if isinstance(starts, datetime) else occurrence.date()
        local = _render_time(candidate, zone)
        if (local.date() if isinstance(local, datetime) else local) > day:
            break
        if isinstance(local, datetime) and local >= limit:
            break
        yield candidate


def agenda_for(paths, day: date, zone=None) -> tuple[list[AgendaEntry], list[str]]:
    zone = zone or _wall_zone()
    midnight = datetime.combine(day, time.min, zone)
    next_day = day + timedelta(days=1)
    cutoff = datetime.combine(next_day, time.min, zone)
    agenda = []
    warnings = []
    for value in paths:
        path = Path(value)
        try:
            with path.open("rb") as source:
                raw = source.read(_MAX_BYTES + 1)
            if len(raw) > _MAX_BYTES:
                raise ValueError("Calendar exceeds the 4 MB limit.")
            text = raw.decode("utf-8-sig")
            if not any(line.strip().upper() == "BEGIN:VCALENDAR" for line in text.splitlines()):
                raise ValueError("Not an iCalendar file.")
        except (OSError, ValueError) as exc:
            warnings.append(f"{path.name}: {type(exc).__name__ if isinstance(exc, OSError) else str(exc)}")
            continue

        skipped = 0
        events = []
        overridden = set()
        for fields in _components(text):
            try:
                recurrence_id = _first_time(fields, "RECURRENCE-ID", text)
                uid = _value(fields, "UID")
                if uid and recurrence_id is not None:
                    overridden.add((uid, _identity(recurrence_id)))
                if _value(fields, "STATUS").strip().upper() == "CANCELLED":
                    continue
                starts = _first_time(fields, "DTSTART", text)
                if starts is None:
                    raise ValueError("Missing DTSTART.")
                duration = _duration(fields, starts, text)
                title = re.sub(r"\\([nN,;\\])", lambda m: " " if m[1].lower() == "n" else m[1],
                               _value(fields, "SUMMARY", "Untitled event"))
                events.append((uid, recurrence_id, starts, duration, " ".join(title.split())[:240], fields))
            except (ValueError, TypeError, OverflowError, ImportError):
                skipped += 1
        for uid, recurrence_id, starts, duration, title, fields in events:
            try:
                occurrences = ((starts,) if recurrence_id is not None
                               else _occurrences(fields, starts, duration, day, zone, text))
                for occurrence in occurrences:
                    if recurrence_id is None and uid and (uid, _identity(occurrence)) in overridden:
                        continue
                    start = _render_time(occurrence, zone)
                    end = _render_time(occurrence + duration, zone)
                    if isinstance(start, datetime):
                        overlaps = start < cutoff and (start >= midnight or end > midnight)
                    else:
                        overlaps = start < next_day and end > day
                    if overlaps:
                        agenda.append(AgendaEntry(start, end, title or "Untitled event"))
            except (ValueError, TypeError, OverflowError, ImportError):
                skipped += 1
        if skipped:
            warnings.append(f"{path.name}: {skipped} unsupported or incomplete event(s).")
    return sorted(set(agenda), key=lambda event: (
        isinstance(event.starts, datetime), _date_time(event.starts).replace(tzinfo=None), event.title.casefold()
    )), warnings
