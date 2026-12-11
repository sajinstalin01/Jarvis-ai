"""Natural-language aliases for supported JARVIS commands.

This module only maps clear requests to existing local commands. It never runs shell
text or grants new operating-system permissions.
"""
import re
from open_command import has_app_followup, parse_app_followup, unquoted
from whatsapp_control import parse_whatsapp_command

_POLITE_START = re.compile(
    r"^(?:please|could you|can you|would you mind|would you|will you|do me a favor and|kindly|"
    r"maybe|just|go ahead and|"
    r"i(?:'d|’d) like you to|i would like you to|i want you to|i need you to)\b[,: ]+",
    re.I,
)
_POLITE_END = re.compile(r"[,.!? ]+(?:please|for me|sir|thanks)[.!? ]*$", re.I)
_LITERAL_PAYLOAD = re.compile(
    r"^(?:remember|type text|pc keyboard (?:type|background)|type in background|draft message|send message|(?:draft|send) (?:whatsapp|telegram) message|"
    r"tasks add|save workflow|save session summary|(?:watch|monitor) news (?:about|on)|"
    r"monitor topic|topic monitor (?:add|remove)|remove (?:news )?topic|stop (?:watching|monitoring) (?:news (?:about|on)|topic))\s",
    re.I,
)
_APP_ACTIONS = {
    "close": "close", "quit": "close", "exit": "close", "shut down": "close", "dismiss": "close",
    "minimize": "minimize", "minimise": "minimize", "maximize": "maximize", "maximise": "maximize",
    "restore": "restore", "focus": "focus", "switch to": "focus", "go back to": "focus",
}
_APP_START = re.compile(r"^(?:app launch|open|launch|start|quit|close|exit|switch to|bring|pull up|run the app)\s+", re.I)
_APP_SEQUENCE = re.compile(
    r"\b(?:and then|(?:then|and)\s+(?:open|launch|close|quit|start|switch|lock|restart|focus|bring|"
    r"find|look up|type|write|draft|send|paste|press|click|minimi[sz]e|maximi[sz]e))\b",
    re.I,
)


def is_compound_app_request(text):
    if not _APP_START.match(text):
        return False
    masked = unquoted(text)
    return bool(has_app_followup(text) or _APP_SEQUENCE.search(masked) or ";" in masked or "\n" in masked)


def request_body(text, assistant="JARVIS"):
    raw = str(text or "").strip()
    names = "|".join(re.escape(name) for name in (str(assistant).strip(), "jarvis") if name)
    prefix = rf"^(?:(?:hey|hello)\s+)?(?:{names})(?=[\s,:!]|$)[\s,:!]*"
    raw = re.sub(prefix, "", raw, count=1, flags=re.I)
    while (cleaned := _POLITE_START.sub("", raw, count=1)) != raw:
        if raw.casefold().startswith("would you mind "):
            gerunds = {"opening": "open", "closing": "close", "switching": "switch", "bringing": "bring"}
            word, _, rest = cleaned.partition(" ")
            if word.casefold() in gerunds:
                cleaned = f"{gerunds[word.casefold()]} {rest}"
        raw = cleaned
    followup = parse_app_followup(raw)
    whatsapp = parse_whatsapp_command(raw, active=True)
    if not (_LITERAL_PAYLOAD.match(raw) or (followup and followup.message)
            or (whatsapp and (whatsapp.message or whatsapp.action == "draft"))):
        while (cleaned := _POLITE_END.sub("", raw, count=1)) != raw:
            raw = cleaned
    return raw.strip()


def app_target(value):
    """Remove natural-language framing while preserving the app name."""
    target = re.sub(r"^(?:the\s+)?(?:app(?:lication)?|program)\s+(?:(?:called|named)\s+)?|^the\s+", "",
                    value.strip(), flags=re.I)
    target = re.sub(r"\s+(?:app(?:lication)?|program|window)$", "", target, flags=re.I).strip(' "“”')
    if target and len(target) <= 120 and not any(ch in target for ch in "\r\n;") and not _APP_SEQUENCE.search(target):
        return target
    return None


def normalize_natural_command(text: str, *, assistant="JARVIS") -> str | None:
    """Return a supported local command for clear natural-language requests."""
    raw = request_body(text, assistant)
    if not raw:
        return None
    from core.windows_settings import settings_target
    page = settings_target(raw)
    if page is not None and not is_compound_app_request(raw):
        return "pc settings " + page
    if parse_app_followup(raw) or is_compound_app_request(raw):
        return None
    p = raw.casefold().strip(" .!?")
    direct = {
        "what time is it": "time",
        "tell me the time": "time",
        "what is today's date": "date",
        "what's today's date": "date",
        "what is the date": "date",
        "check my pc": "pc status",
        "check my computer": "pc status",
        "check system status": "pc status",
        "how is my pc doing": "pc status",
        "show system status": "pc status",
        "take a screenshot": "pc screenshot",
        "capture my screen": "pc screenshot",
        "lock my computer": "pc lock",
        "lock my pc": "pc lock",
        "lock the computer": "pc lock",
        "mute my computer": "pc mute",
        "show my tasks": "tasks list",
        "list my tasks": "tasks list",
        "what are my tasks": "tasks list",
        "show overdue tasks": "tasks due",
        "show project list": "projects",
        "list my projects": "projects",
        "show my projects": "projects",
        "monitor my system": "monitor on",
        "start system monitoring": "monitor on",
        "stop system monitoring": "monitor off",
        "show system alerts": "monitor alerts",
        "show monitoring history": "monitor history",
        "show connected smart devices": "devices list",
        "list smart devices": "devices list",
        "check alexa integration": "alexa status",
        "what tasks are overdue": "tasks due",
        "show my reminders": "list reminders",
        "list my reminders": "list reminders",
        "what can you do": "help",
        "show commands": "help",
        "check api status": "api status",
        "check my api keys": "api status",
        "show me my calendar": "calendar today",
        "what's on my schedule today": "calendar today",
        "what's on my schedule tomorrow": "calendar tomorrow",
        "read my daily briefing": "briefing",
        "show me the weather": "weather forecast",
        "what's the weather": "weather forecast",
        "how is the weather": "weather forecast",
        "give me the forecast": "weather forecast",
        "show me the apps i have installed": "apps",
        "which apps are installed": "apps",
        "what apps are installed": "apps",
        "show me what's running": "app running",
        "which apps are open": "app running",
        "what apps are open": "app running",
        "which apps are running": "app running",
        "what apps are running": "app running",
        "show running apps": "app running",
        "list running apps": "app running",
        "show running windows apps": "app running",
        "list running windows apps": "app running",
        "show open apps": "app running",
        "list open apps": "app running",
        "show me the apps that are open": "app running",
        "show me open apps": "app running",
        "show apps that are running": "app running",
        "stop what you're doing": "stop",
        "stop what you’re doing": "stop",
        "cancel that": "stop",
        "keep going": "resume",
        "start remote server": "remote server start",
        "stop remote server": "remote server stop",
        "open remote access": "remote server start",
        "open my project": "project open active",
        "open my current project": "project open active",
        "check my internet connection": "network diagnose",
        "read what is on my screen": "vision read screen",
        "read this error": "vision read screen",
    }
    if p in direct:
        return direct[p]
    direct.update({
        "show cpu usage": "pc metrics",
        "show system resources": "pc metrics",
        "check hardware usage": "pc metrics",
        "show open windows": "pc windows",
        "list open windows": "pc windows",
        "show connected monitors": "pc monitors",
        "what window is active": "pc foreground",
        "which app is open": "pc foreground",
        "what am i working on": "pc foreground",
    })
    if p in direct:
        return direct[p]
    sentence = raw.rstrip(" .!?")
    match = re.fullmatch(r"(open|launch|start|close|quit|exit|stop)\s+(?:the\s+)?windows\s+(?:app|application|program)\s+(.+)", sentence, re.I)
    if match:
        target = app_target(match[2])
        verb = "app launch " if match[1].lower() in {"open", "launch", "start"} else "app window close "
        return verb + target if target else None
    match = re.fullmatch(r"open (?:my |the )?(.+?) project", sentence, re.I)
    if match:
        return f"project open {match[1]}"
    if re.fullmatch(r"(?:turn off|power down|switch off) (?:my |the )?(?:pc|computer|system|desktop)", sentence, re.I):
        return "pc power shutdown"
    match = re.fullmatch(r"(shut down|restart|reboot|lock|sleep) (?:my |the )?(?:pc|computer|system)", sentence, re.I)
    if match:
        power = {"shut down": "shutdown", "reboot": "restart"}.get(match.group(1).casefold(), match.group(1).casefold())
        return f"pc power {power}"
    match = re.fullmatch(r"(?:set|change|turn|increase|reduce|lower|raise) (?:the |my )?volume(?: to)? (\d{1,3})(?: percent|%)?", sentence, re.I)
    if match and int(match.group(1)) <= 100:
        return "pc volume set " + match.group(1)
    match = re.fullmatch(r"(?:set|change) (?:the |my )?brightness(?: to)? (\d{1,3})(?: percent|%)?", sentence, re.I)
    if match and int(match.group(1)) <= 100:
        return "pc brightness set " + match.group(1)
    match = re.fullmatch(r"(?:switch|set) power plan to (balanced|high performance|power saver)", sentence, re.I)
    if match:
        return "pc power plan " + match.group(1).casefold()
    match = re.fullmatch(r"(?:is|do i have|check (?:if|whether))\s+(.+?)\s+(?:already\s+)?(?:open|running)", sentence, re.I)
    if match:
        target = app_target(match.group(1))
        return f"app status {target}" if target else None
    # Keep explicit window-title requests and project commands on their existing routes.
    match = re.fullmatch(r"(minimize|maximize|restore|focus|close|switch to)\s+(?:the\s+)?window\s+(.+)", sentence, re.I)
    if match:
        return f"pc window {_APP_ACTIONS[match.group(1).casefold()]} {match.group(2)}"
    action_names = "|".join(_APP_ACTIONS)
    match = re.fullmatch(rf"({action_names})\s+(.+)", sentence, re.I)
    if match and not match.group(2).casefold().startswith(("project ", "power plan ", "workflow ")):
        target = app_target(match.group(2))
        return f"app window {_APP_ACTIONS[match.group(1).casefold()]} {target}" if target else None
    match = re.fullmatch(r"bring (.+?) (?:up|to (?:the )?(?:front|foreground))", sentence, re.I)
    if match:
        target = app_target(match.group(1))
        return f"app window focus {target}" if target else None
    match = re.fullmatch(r"(open|launch|start|run the app|pull up|bring up)\s+(.+)", sentence, re.I)
    if match:
        verb, value = match.groups()
        target = app_target(value)
        if target:
            if verb.casefold() == "run the app" or re.search(
                r"^(?:the\s+)?(?:app(?:lication)?|program)\s+|\s+(?:app(?:lication)?|program)$", value, re.I
            ):
                return f"app launch {target}"
            return ("launch " if verb.casefold() in {"launch", "start", "run the app"} else "open ") + target
    match = re.fullmatch(r"(?:search for|look up|find information about)\s+(.+)", raw, re.I)
    if match and len(match.group(1).strip()) <= 500:
        return "search " + match.group(1).strip()
    match = re.fullmatch(r"(?:calculate|work out|what is)\s+([0-9(). +*/%^-]+)", raw, re.I)
    if match and re.search(r"\d", match.group(1)):
        return "calculate " + match.group(1).strip()
    match = re.fullmatch(r"(?:add|create) (?:a )?(?:new )?task[: ]+(.+)", raw, re.I)
    if match:
        title = match.group(1).strip()
        if title and len(title) <= 240 and not title.casefold().startswith("due "):
            return "tasks add " + title
    match = re.fullmatch(r"(?:mark|set) task #?(\d+) (?:as )?(?:complete|completed|done)", raw, re.I)
    if match:
        return "tasks done " + match.group(1)
    match = re.fullmatch(r"(?:delete|remove) task #?(\d+)", raw, re.I)
    if match:
        return "tasks delete " + match.group(1)
    return None
