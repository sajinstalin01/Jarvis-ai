"""Translate explicit desktop request sequences into bounded, typed actions."""
from dataclasses import dataclass
import re

from open_command import is_web_browser, parse_app_followup, safe_website_url, unquoted

_NEXT = (
    r"open|launch|start|search|look up|set|change|increase|reduce|lower|raise|turn|check|"
    r"show|read|broadcast|report|close|click|install|run|delete|send|download"
)
_SEPARATOR = re.compile(rf"(?:\s*[,;]\s*(?:and then\s+|then\s+|and\s+)?|\s+(?:and then|then|and)\s+)(?=(?:{_NEXT})\b)", re.I)
_START = re.compile(rf"^(?:{_NEXT})\b", re.I)


@dataclass(frozen=True)
class Step:
    kind: str
    value: str
    extra: str = ""

    @property
    def label(self):
        return {"app": "Open " + self.value, "search": "Search for " + self.extra, "volume": "Set speaker volume",
                "weather": "Read weather", "system": "Read system status"}[self.kind]


@dataclass(frozen=True)
class Result:
    status: str
    detail: str


def _segments(text):
    indices = list(_SEPARATOR.finditer(unquoted(text)))
    start = 0
    parts = []
    for separator in indices:
        parts.append(text[start:separator.start()].strip())
        start = separator.end()
    return (*parts, text[start:].strip())


def _clean(value):
    return value.strip().strip(' "“”')


def plan_request(text, *, browser=""):
    """Return steps only for a complete, supported chain or an explicit follow-up search."""
    app_followup = parse_app_followup(text)
    if app_followup and not app_followup.web:
        return ()
    parts = _segments(text)
    if len(parts) < 2:
        return ()
    if app_followup and app_followup.web and len(parts) == 2:
        return ()
    if not _START.match(parts[0]):
        return ()
    if len(parts) > 8 or len(text) > 1600:
        raise ValueError("Use up to eight desktop steps in one request.")
    active_browser = browser
    steps = []
    for raw in parts:
        clause = raw.rstrip(" .!?")
        opening = re.fullmatch(r"(?:open|launch|start)\s+(.+)", clause, re.I)
        search = re.fullmatch(r"(?:search|look up)(?:\s+(Google|YouTube|GitHub|Wikipedia|Gmail|Chrome|Edge|Firefox|Brave))?(?:\s+for)?\s+(.+)", clause, re.I)
        volume = re.fullmatch(r"(?:set|change|turn|increase|lower|reduce|raise)\s+(?:my |the )?(?:system |speaker )?volume\s+(?:to\s+)?(\d{1,3})(?:\s*%|\s+percent)?", clause, re.I)
        if opening:
            target = _clean(opening[1])
            if (not re.fullmatch(r"[\w][\w .()&+'-]{0,100}", target)
                    or re.search(r"\b(?:the |a )?(?:best|first|second|third|next|top|\d+(?:st|nd|rd|th)) result\b", target, re.I)):
                raise ValueError(f"JARVIS needs a named app or supported website for “{raw}”.")
            steps.append(Step("app", target))
            if is_web_browser(target):
                active_browser = target
        elif search:
            target, query = search[1] or active_browser or "Google", _clean(search[2])
            if not query or any(ch in query for ch in "\r\n") or len(query) > 500:
                raise ValueError("Enter a search phrase up to 500 characters.")
            if not (is_web_browser(target) or safe_website_url(target)):
                raise ValueError("Select a supported search site or browser.")
            steps.append(Step("search", target, query))
        elif volume and 0 <= int(volume[1]) <= 100:
            steps.append(Step("volume", volume[1]))
        elif clause.casefold() in {"read the weather", "read weather", "broadcast the weather", "broadcast weather", "show weather"}:
            steps.append(Step("weather", ""))
        elif clause.casefold() in {"check my pc", "check system status", "show system status", "report system status"}:
            steps.append(Step("system", ""))
        else:
            raise ValueError(f"This sequence could not be started. JARVIS has no supported step for “{raw}”.")
    return tuple(steps)


def run_plan(steps, dispatch, cancelled, wait_until_ready, progress):
    results = []
    for index, step in enumerate(steps, 1):
        if cancelled() or not wait_until_ready():
            break
        progress(index, len(steps))
        try:
            result = dispatch(step)
        except Exception as exc:
            result = Result("failed", f"The step failed ({type(exc).__name__}).")
        results.append((step, result))
        if result.status == "failed":
            break
    if cancelled():
        state = "cancelled"
    elif results and results[-1][1].status == "failed":
        state = "failed"
    else:
        state = "complete" if len(results) == len(steps) else "cancelled"
    return state, tuple(results)


def render_plan_report(state, results, total):
    lines = [f"Task {state}. {len(results)} of {total} steps attempted."]
    for step, result in results:
        label = {"verified": "Verified", "reported": "Reported", "requested": "Handed off",
                 "failed": "Failed"}[result.status]
        lines.append(f"• {step.label} · {label}\n  {result.detail}")
    return "\n".join(lines)
