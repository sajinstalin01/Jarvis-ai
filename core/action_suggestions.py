"""Convert an AI reply to one bounded, reviewable desktop suggestion."""
from dataclasses import dataclass
import json
import re

from core.intent_router import request_body


@dataclass(frozen=True)
class ActionSuggestion:
    command: str
    preview: str


_ACTIONS = {
    "open": ("app launch", "Open"), "focus": ("app window focus", "Bring forward"),
    "minimize": ("app window minimize", "Minimize"), "maximize": ("app window maximize", "Maximize"),
    "restore": ("app window restore", "Restore"), "status": ("app status", "Check open windows for"),
}

SYSTEM_INSTRUCTION = (
    'Classify the user’s request. Return one JSON object with exactly two fields: '
    '"action" and "app". Allowed actions: open, focus, minimize, maximize, restore, status, none. '
    'For an application action, copy the app name verbatim from the request. '
    'Use {"action":"none","app":""} for explanations, negative requests, quotes, multiple actions, '
    'unclear app names, or any action outside the allowed list. Do not produce code or explanation.'
)


def is_suggestion_candidate(prompt, assistant="JARVIS"):
    if len(prompt) > 450 or "\n" in prompt:
        return False
    request = request_body(prompt, assistant)
    if (re.search(r"\b(?:not|never|don’t|don't|do not)\b", request, re.I)
            or not re.search(r"\b(?:app|application|window|open|front|foreground|forward|screen|running|desktop|visible)\b",
                             request, re.I)):
        return False
    return bool(re.match(
        r"^(?:i (?:want|need|would like)\b|i(?:'d|’d) like\b|(?:get|put|show|check|find|make|take me)\b|"
        r"would you mind\b|(?:bring|pull)\b|(?:my|the)\s+.+?\b(?:should|needs)\b)", request, re.I))


def parse_suggestion(value, prompt):
    if not isinstance(value, str) or len(value) > 500:
        return None
    try:
        result = json.loads(value)
    except ValueError:
        return None
    if not isinstance(result, dict) or set(result) != {"action", "app"}:
        return None
    action, name = result["action"], result["app"]
    if not isinstance(action, str) or action not in _ACTIONS or not isinstance(name, str):
        return None
    name = name.strip()
    if not re.fullmatch(r"[\w][\w .+'(),&-]{0,79}", name):
        return None
    if not re.search(rf"(?<!\w){re.escape(name)}(?!\w)", prompt, re.I):
        return None
    command, verb = _ACTIONS[action]
    return ActionSuggestion(f"{command} {name}", f"{verb} {name}")
