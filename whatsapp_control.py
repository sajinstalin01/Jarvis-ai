"""WhatsApp Web helper. Contact/message selection is explicit and sending requires confirmation."""
import re
import webbrowser
from dataclasses import dataclass
from urllib.parse import quote

_WHATSAPP = r"whats\s*app(?:\s+desktop)?"
_DIGITS = dict(zip("zero one two three four five six seven eight nine".split(), "0123456789"))
_DIGITS["oh"] = "0"
_QUOTES = {'"': '"', "'": "'", '“': '”', '‘': '’'}


@dataclass(frozen=True)
class WhatsAppCommand:
    action: str
    value: str = ""
    message: str = ""


def _unquote(value):
    text = value.strip()
    if len(text) >= 2 and _QUOTES.get(text[0]) == text[-1]:
        return text[1:-1]
    return text


def parse_whatsapp_command(text, active=False):
    """Recognize explicit WhatsApp requests and follow-ups in an open composer."""
    raw = text.strip()
    separator = r"(?:\s*[:|]\s*|\s+(?:saying|that says|with (?:the )?message)\s+)"
    for pattern in (
        rf"(?:open\s+{_WHATSAPP}\s+and\s+)?send\s+(?:a\s+)?(?:{_WHATSAPP}\s+)?message\s+to\s+(.+?)\s+(?:on|via)\s+{_WHATSAPP}{separator}(.+)",
        rf"(?:send\s+(?:a\s+)?{_WHATSAPP}\s+message\s+to|{_WHATSAPP}\s+send(?:\s+to)?|open\s+{_WHATSAPP}\s+and\s+send\s+(?:a\s+)?message\s+to)\s+(.+?){separator}(.+)",
    ):
        match = re.fullmatch(pattern, raw, re.I | re.S)
        if match:
            return WhatsAppCommand("send", _unquote(match[1]), _unquote(match[2]))
    match = re.fullmatch(rf"save\s+{_WHATSAPP}\s+contact\s+(.+?)\s+as\s+(.+)", raw, re.I)
    if match:
        return WhatsAppCommand("save_contact", _unquote(match[1]), match[2])
    if active and re.fullmatch(r"send (?:this|the selected) whatsapp message[.!]?", raw, re.I):
        return WhatsAppCommand("send_selected")
    opening = re.fullmatch(r"(?:app launch|open|launch|start|bring up|pull up)\s+(?:the\s+)?(.+?)\s*[.!]?", raw, re.I)
    if opening and re.fullmatch(rf"{_WHATSAPP}(?:\s+app)?", _unquote(opening[1]), re.I):
        return WhatsAppCommand("open")
    match = re.fullmatch(rf"(?:search|find|look up)\s+{_WHATSAPP}(?:\s+for)?\s+(.+)", raw, re.I)
    if not match:
        match = re.fullmatch(rf"(?:search(?:\s+for)?|find|look up)\s+(.+?)\s+(?:on|in)\s+{_WHATSAPP}[.!]?", raw, re.I)
    if not match and active:
        match = re.fullmatch(r"(?:search(?:\s+for)?|find|look up)\s+(?=(?:the\s+)?contact\b)(.+)", raw, re.I)
    if match:
        contact = re.sub(r"^(?:the\s+)?contact(?:\s+(?:name(?:d)?|called))?\s*[:=]?\s+", "", match[1], flags=re.I)
        return WhatsAppCommand("search", _unquote(contact))
    match = re.fullmatch(rf"(?:draft(?:\s+a)?\s+message\s+to|message)\s+(.+?)\s+on\s+{_WHATSAPP}\s*[:|]\s*(.+)", raw, re.I | re.S)
    if match:
        return WhatsAppCommand("search", _unquote(match[1]), _unquote(match[2]))
    match = re.fullmatch(rf"(?:{_WHATSAPP}\s+)?(?:select|use|choose)\s+(?:the\s+)?(?:contact\s+)?(?:phone\s+)?number\s+(.+)", raw, re.I)
    if match and (active or re.match(_WHATSAPP, raw, re.I)):
        return WhatsAppCommand("number", _unquote(match[1]))
    if active:
        match = re.fullmatch(r"(?:type|write|draft)\s+(?:(?:a|the)\s+)?(?:message|draft)(?:\s*:\s*|\s+)(.+)", raw, re.I | re.S)
        if match:
            return WhatsAppCommand("draft", _unquote(match[1]))
        if re.fullmatch(r"open\s+(?:the\s+|this\s+)?(?:selected\s+)?(?:whatsapp\s+)?chat[.!]?", raw, re.I):
            return WhatsAppCommand("chat")
    return None


def international_number(value):
    text = re.sub(r"^plus\s+", "+", value.strip().rstrip(".!?"), flags=re.I)
    if text.startswith("+"):
        text = re.sub(r"[A-Za-z]+", lambda word: _DIGITS.get(word[0].casefold(), word[0]), text)
    if not re.fullmatch(r"\+?[0-9 ()-]+", text):
        return ""
    digits = re.sub(r"\D", "", text)
    return "+" + digits if re.fullmatch(r"[1-9][0-9]{7,14}", digits) else ""

def open_whatsapp():
    webbrowser.open("https://web.whatsapp.com/")
    return "WhatsApp Web opened. Use the in-app search bar to find the exact contact."

def search_contact(name):
    name=name.strip()
    if not name: return "Tell me the contact name to search for."
    webbrowser.open("https://web.whatsapp.com/")
    return f"WhatsApp Web opened. Search for '{name}' in WhatsApp's own search bar and verify the exact person before messaging. This helper does not read your private contacts."

def prepare_message(contact, message):
    contact=contact.strip(); message=message.strip()
    if not contact or not message: return "Usage: whatsapp message <contact name> | <message>"
    # Contact names cannot be resolved reliably via a public URL; never guess a recipient.
    return ("Draft prepared, not sent. Open WhatsApp Web, search for the exact contact "
            f"'{contact}', verify the recipient, then paste this message:\n\n{message}\n\n"
            "For direct wa.me links, use a verified international phone number and ask for confirmation first.")

def open_number_chat(number, message=""):
    url = number_chat_url(number, message)
    if not url:
        return False, "Use a verified international phone number including country code."
    if not webbrowser.open(url):
        return False, "The browser could not open the WhatsApp chat link."
    return True,"Opened a WhatsApp draft link. Review recipient and message, then press Send yourself."


def number_chat_url(number, message=""):
    number = international_number(number)
    return (f"https://wa.me/{number[1:]}" + ("?text=" + quote(message, safe="") if message else "")) if number else ""


def fill_desktop_search(query, cancelled):
    """Set the uniquely identified search field in the foreground Windows app."""
    import ctypes
    import platform
    import time
    from ctypes import wintypes

    if platform.system() != "Windows":
        return "Use Copy contact to search in WhatsApp Web."
    try:
        import psutil
        from comtypes import CoInitialize, CoUninitialize
        from pywinauto import Desktop
    except (ImportError, OSError):
        return "Use Copy contact to search in WhatsApp. Install the Windows requirements for desktop search."
    windows = ctypes.windll.user32
    windows.GetForegroundWindow.restype = wintypes.HWND
    names = {"whatsapp.exe", "whatsapp.root.exe", "whatsappdesktop.exe"}
    search_labels = {"search", "search chats", "search contacts", "search or start a new chat"}
    CoInitialize()
    try:
        for _ in range(12):
            if cancelled():
                break
            hwnd = windows.GetForegroundWindow()
            pid = wintypes.DWORD()
            if hwnd:
                windows.GetWindowThreadProcessId(wintypes.HWND(hwnd), ctypes.byref(pid))
            if pid.value and psutil.Process(pid.value).name().casefold() in names:
                window = Desktop(backend="uia").window(handle=hwnd).wrapper_object()
                fields = [
                    field for field in window.descendants(control_type="Edit")
                    if field.element_info.name.strip().casefold() in search_labels
                    and field.is_visible() and field.is_enabled()
                ]
                if len(fields) == 1 and not cancelled() and hwnd == windows.GetForegroundWindow():
                    value = fields[0].iface_value
                    if not value.CurrentIsReadOnly:
                        value.SetValue(query)
                        if value.CurrentValue == query:
                            return "Search entered in WhatsApp. Select the matching contact there."
            time.sleep(0.2)
    except Exception:
        # Access can fail when an app closes, updates, or changes its UI.
        pass
    finally:
        CoUninitialize()
    return "Use Copy contact and paste the name into WhatsApp’s search bar."
