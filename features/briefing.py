"""Local calendar and daily briefing reports."""
from dataclasses import dataclass
from datetime import date, datetime, time

from features.calendar_agenda import agenda_for


@dataclass(frozen=True)
class DesktopReport:
    title: str
    text: str
    voice_turn: bool = False
    scheduled: bool = False
    speak: bool = False
    generation: int | None = None
    task_id: str = ""
    state: str = "complete"


def briefing_time(value) -> time:
    try:
        return datetime.strptime(str(value), "%H:%M").time()
    except ValueError:
        return time(8)


def calendar_files(settings) -> list[str]:
    files = settings.get("calendar_files", [])
    return [name for name in files if isinstance(name, str) and name] if isinstance(files, list) else []


def render_report(day: date, paths: list[str], tasks=None) -> str:
    entries, warnings = agenda_for(paths, day)
    lines = [day.strftime("%A, %d %B %Y"), "", "Calendar"]
    if entries:
        lines.extend(entry.display(day) for entry in entries[:9])
        if len(entries) > 9:
            lines.append(f"And {len(entries) - 9} more event(s).")
    elif paths:
        lines.append("No events on the selected day.")
    else:
        lines.append("Add an .ics file under Calendar & Briefings.")
    lines.extend(warnings[:4])
    if tasks is not None:
        lines.extend(("", "Tasks due today or overdue"))
        for task in tasks[:6]:
            due = datetime.fromisoformat(task["due_at"])
            label = due.strftime("%H:%M") if due.date() == day else due.strftime("%d %b, %H:%M")
            title = " ".join(task["title"].split())[:120]
            lines.append(f"{label} • {title}")
        if len(tasks) > 6:
            lines.append("Open the task list for more.")
        if not tasks:
            lines.append("No open tasks due.")
    return "\n".join(lines)
