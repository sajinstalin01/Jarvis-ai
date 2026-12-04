"""Safe parser for JARVIS 'open' commands and supported website shortcuts."""
from __future__ import annotations

import re
import urllib.parse
from dataclasses import dataclass
from urllib.parse import urlsplit

SITE_ALIASES = {
    "google": "google",
    "google.com": "google",
    "www.google.com": "google",
    "youtube": "youtube",
    "youtube.com": "youtube",
    "www.youtube.com": "youtube",
    "youtu.be": "youtube",
    "github": "github",
    "github.com": "github",
    "www.github.com": "github",
    "gmail": "gmail",
    "mail.google.com": "gmail",
    "wikipedia": "wikipedia",
    "wikipedia.org": "wikipedia",
    "www.wikipedia.org": "wikipedia",
}

SITE_URLS = {
    "google": "https://www.google.com",
    "youtube": "https://www.youtube.com",
    "github": "https://github.com",
    "gmail": "https://mail.google.com",
    "wikipedia": "https://www.wikipedia.org",
}
BROWSER_NAMES = frozenset({
    "chrome", "googlechrome", "edge", "microsoftedge", "firefox", "mozillafirefox",
    "brave", "bravebrowser", "opera", "vivaldi", "arc",
})
MESSENGERS = {"whatsapp": "WhatsApp", "whatsappdesktop": "WhatsApp",
              "telegram": "Telegram", "telegramdesktop": "Telegram"}
_QUOTES = {'"': '"', "'": "'", "“": "”", "‘": "’"}
_OPEN = re.compile(r"^(?:app launch|open|launch|start|run the app|pull up|bring up)\s+(.+)$", re.I | re.S)
_JOIN = re.compile(
    r"(?:\s*[,;\n]\s*(?:(?:and then|and|then)\s+)?|\s+(?:and then|and|then)\s+)"
    r"(?=(?:search|find|look up|type|write|draft|send|open|launch|close|quit|start|switch|"
    r"focus|minimi[sz]e|maximi[sz]e|paste|press|click|lock|restart|delete|run|execute|install)\b)", re.I,
)
_SEARCH = re.compile(r"^(?:search(?:\s+for)?|find|look\s+up)\s+(.+)$", re.I | re.S)
_CONTACT = re.compile(r"^(?:the\s+|a\s+)?contact(?:\s+(?:name(?:d)?|called))?\s*(?:[:=]\s*|\s+)", re.I)
_DRAFT = re.compile(r"^(?:type|write|draft)\s+(?:(?:a|the)\s+)?(?:message|text)(?:\s*:\s*|\s+)(.+)$",
                    re.I | re.S)


@dataclass(frozen=True)
class AppFollowup:
    target: str
    query: str
    message: str = ""
    web: bool = False
    contact: bool = False


def is_web_browser(name):
    return _name_key(name) in BROWSER_NAMES


def _name_key(name):
    return "".join(character for character in name.casefold() if character.isalnum())


def messenger_name(name):
    return MESSENGERS.get(_name_key(name), "")


def unquoted(value):
    """Mask quoted literals while retaining offsets for parsing separators."""
    masked = []
    end = None
    for i, char in enumerate(value):
        apostrophe = char in {"'", "’"} and i > 0 and i + 1 < len(value) and value[i - 1].isalnum() and value[i + 1].isalnum()
        if end:
            masked.append("\x01")
            if char == end and not apostrophe:
                end = None
        elif char in _QUOTES and not apostrophe:
            end = _QUOTES[char]
            masked.append("\x01")
        else:
            masked.append(char)
    return "".join(masked)


def _literal(value):
    cleaned = value.strip()
    if len(cleaned) >= 2 and _QUOTES.get(cleaned[0]) == cleaned[-1]:
        return cleaned[1:-1]
    return cleaned


def _ambiguous_search(target, tail):
    search = re.match(r"^search\s+(.+)", tail, re.I | re.S)
    if not search or is_web_browser(target) or safe_website_url(target) or messenger_name(target):
        return False
    query = search[1].lstrip()
    return (bool(query) and not re.match(r"(?:for|contact)\b", query, re.I) and query[0] not in _QUOTES
            and not _JOIN.search(unquoted(tail)))


def _parse_followup(value):
    raw = value.strip()
    masked = unquoted(raw)
    join = _JOIN.search(masked)
    if join:
        target, tail = _literal(raw[:join.start()]), raw[join.end():]
        if _ambiguous_search(target, tail):
            return None
    else:
        # Legacy compact web-search syntax and explicit contact-search syntax.
        legacy = re.search(r"\s+(?=search\b)", masked, re.I)
        if not legacy:
            return None
        target, tail = _literal(raw[:legacy.start()]), raw[legacy.end():]
        if not (is_web_browser(target) or safe_website_url(target) or messenger_name(target)
                or re.match(r"search\s+(?:for\s+)?(?:the\s+)?contact\b", tail, re.I)):
            return None
    target = re.sub(r"^(?:the\s+)?(?:app(?:lication)?\s+|program\s+)|^the\s+", "", target, flags=re.I)
    target = re.sub(r"\s+(?:app(?:lication)?|program|browser)$", "", target, flags=re.I).strip()
    if not target or len(target) > 120 or any(c in target for c in "\r\n;"):
        return None
    next_step = _JOIN.search(unquoted(tail))
    search_text = tail[:next_step.start()] if next_step else tail
    match = _SEARCH.fullmatch(search_text.strip())
    if not match:
        return None
    query = match[1].strip()
    contact = bool(_CONTACT.match(query) or messenger_name(target))
    query = _literal(_CONTACT.sub("", query, count=1))
    if not query or len(query) > 500 or any(c in query for c in "\r\n\x00"):
        return None
    draft = ""
    if next_step:
        match = _DRAFT.fullmatch(tail[next_step.end():].strip())
        if not match or (not contact and (is_web_browser(target) or safe_website_url(target))):
            return None
        # A further instruction outside quotes is a separate action.
        if _JOIN.search(unquoted(match[1])):
            return None
        draft = _literal(match[1])
        if not draft.strip() or len(draft) > 2000 or any(ord(c) < 32 and c not in "\n\r" for c in draft):
            return None
        contact = True
    web = not contact and bool(is_web_browser(target) or safe_website_url(target))
    return AppFollowup(target, query, draft, web, contact)


def parse_app_followup(text):
    match = _OPEN.fullmatch(text.strip())
    return _parse_followup(match[1]) if match else None


def has_app_followup(text):
    match = _OPEN.fullmatch(text.strip())
    if not match:
        return False
    raw = match[1].strip()
    join = _JOIN.search(unquoted(raw))
    return bool(join and not _ambiguous_search(_literal(raw[:join.start()]), raw[join.end():]))


def parse_open_payload(value: str) -> tuple[str, str | None]:
    """Split web searches from literal app names."""
    raw = str(value or "").strip()
    if not raw:
        return "", None
    followup = _parse_followup(raw)
    if followup and followup.web:
        return followup.target, followup.query
    return _literal(raw), None


def safe_website_url(target: str, query: str | None = None) -> str | None:
    """Return URLs for explicitly allow-listed sites only, or None for other targets."""
    raw = str(target or "").strip().casefold().rstrip("/")
    if not raw:
        return None

    alias_key = raw
    if "://" in raw:
        try:
            parts = urlsplit(raw)
            if parts.scheme not in {"http", "https"} or parts.username or parts.password:
                return None
            if parts.port not in (None, 80, 443):
                return None
            alias_key = (parts.hostname or "").casefold()
        except ValueError:
            return None
    site = SITE_ALIASES.get(alias_key)
    if not site:
        return None

    if not query:
        return SITE_URLS[site]

    q = urllib.parse.quote_plus(str(query).strip())
    if not q:
        return SITE_URLS[site]
    if site == "google":
        return f"https://www.google.com/search?q={q}"
    if site == "youtube":
        return f"https://www.youtube.com/results?search_query={q}"
    if site == "github":
        return f"https://github.com/search?q={q}"
    if site == "wikipedia":
        return f"https://en.wikipedia.org/w/index.php?search={q}"
    if site == "gmail":
        return "https://mail.google.com/mail/u/0/#search/" + urllib.parse.quote(str(query).strip(), safe="")
    return SITE_URLS[site]
