"""Exact local controls for work that is pending inside JARVIS."""

_ACTIONS = {
    "pause": "pause", "pause commands": "pause", "pause command": "pause", "pause messages": "pause",
    "resume": "resume", "resume commands": "resume", "resume command": "resume", "resume messages": "resume",
    "wait": "pause", "emergency stop": "stop", "stop all active tasks": "stop", "stop listening": "stop listening",
    "stop": "stop", "stop command": "stop", "cancel command": "stop", "cancel draft": "stop",
    "cancel message": "stop", "stop messages": "stop", "stop work": "stop",
    "pause speech": "pause speech", "pause speaking": "pause speech", "pause voice": "pause speech",
    "resume speech": "resume speech", "resume speaking": "resume speech", "resume voice": "resume speech",
    "stop speech": "stop speech", "stop speaking": "stop speech", "stop voice": "stop speech", "stop talking": "stop speech",
}

HANDS_FREE_DIRECT = frozenset({
    "time", "what time is it", "date", "what is the date", "what's the date", "pc status", "pc metrics",
    "pc windows", "pc monitors", "calendar", "calendar today", "calendar tomorrow", "briefing", "daily briefing",
})


def normalize(text):
    words = " ".join(str(text).casefold().strip(" \t?.,!").split())
    return words.removeprefix("jarvis, ").removeprefix("jarvis ").removeprefix("please ")


def control_action(text):
    return _ACTIONS.get(normalize(text))


def playback_control(text):
    """Recognize only an addressed control phrase while the assistant is speaking."""
    words = " ".join(str(text).casefold().strip(" \t?.,!").split()).removeprefix("hey ")
    if not words.startswith(("jarvis ", "jarvis, ")):
        return None
    return control_action(words)
