"""Single-recipient WhatsApp submission over Meta Cloud API or Windows WhatsApp."""
import json
import os
import re
from pathlib import Path
from time import monotonic, sleep
from urllib.error import HTTPError
from urllib.parse import quote, urlencode
from urllib.request import HTTPRedirectHandler, Request, build_opener

from whatsapp_control import international_number


def resolve_recipient(value):
    from memory.config_manager import get_state
    raw = value.strip()
    if raw.lower().startswith(("+", "plus ")):
        return international_number(raw)
    contacts = get_state().get("whatsapp_contacts", {})
    saved = contacts.get(raw.casefold()) if isinstance(contacts, dict) else None
    return international_number(saved) if isinstance(saved, str) else ""


def save_contact(name, number):
    from memory.config_manager import get_state, save_all
    contacts = get_state().get("whatsapp_contacts", {})
    contacts = dict(contacts) if isinstance(contacts, dict) else {}
    contacts[name.strip().casefold()] = number
    save_all(whatsapp_contacts=contacts)


def cloud_sender():
    from core.api_key_manager import get_api_keys
    keys = get_api_keys("whatsapp")
    phone = os.environ.get("WHATSAPP_PHONE_NUMBER_ID", "").strip()
    if not keys and not phone:
        return None
    if not keys or not re.fullmatch(r"[0-9]{5,30}", phone):
        raise ValueError("Configure the WhatsApp Cloud token and WHATSAPP_PHONE_NUMBER_ID together.")
    return cloud_endpoint(phone), keys[0]


def cloud_endpoint(phone):
    version = os.environ.get("WHATSAPP_GRAPH_VERSION", "v23.0")
    if not re.fullmatch(r"v[0-9]{1,2}\.0", version) or not re.fullmatch(r"[0-9]{5,30}", phone):
        raise ValueError("Check WHATSAPP_GRAPH_VERSION and WHATSAPP_PHONE_NUMBER_ID.")
    return f"https://graph.facebook.com/{version}/{phone}"


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def _request(url, token, data=None, timeout=12):
    headers = {"Authorization": "Bearer " + token, "Content-Type": "application/json"}
    request = Request(url, data=json.dumps(data).encode() if data is not None else None, headers=headers)
    try:
        with build_opener(_NoRedirect()).open(request, timeout=timeout) as response:
            return json.loads(response.read(32000))
    except HTTPError as error:
        code = ""
        try:
            detail = json.loads(error.read(8192)).get("error", {}).get("code")
            if isinstance(detail, int):
                code = f", Meta code {detail}"
        except (ValueError, AttributeError, OSError):
            pass
        raise RuntimeError(f"WhatsApp rejected the request (HTTP {error.code}{code}).") from None
    except (OSError, ValueError):
        raise RuntimeError("WhatsApp returned no verifiable response. Check the chat before retrying.") from None


def check_cloud_key(token, timeout):
    phone = os.environ.get("WHATSAPP_PHONE_NUMBER_ID", "")
    result = _request(cloud_endpoint(phone) + "?fields=id", token, timeout=timeout)
    if not isinstance(result, dict) or result.get("id") != phone:
        raise ValueError("WhatsApp did not verify the configured sender.")


def send_cloud(sender, number, message):
    url, token = sender
    result = _request(url + "/messages", token, {
        "messaging_product": "whatsapp", "to": number[1:], "type": "text",
        "text": {"body": message, "preview_url": False},
    })
    messages = result.get("messages") if isinstance(result, dict) else None
    if not (isinstance(messages, list) and messages and isinstance(messages[0], dict)
            and str(messages[0].get("id", "")).startswith("wamid.")):
        raise RuntimeError("WhatsApp did not return a message ID. Check the chat before retrying.")
    return "WhatsApp accepted the message. Delivery is pending."


def _verified_send_button(window, number, message, missing_pattern=NotImplementedError):
    """Only use the active chat header, a matching prefilled edit field and one Send button."""
    def name(item):
        return (item.element_info.name or "").strip()

    nodes = [item for item in window.descendants() if item.is_visible()]
    headers = [item for item in nodes if item.element_info.control_type in {"Group", "Pane", "ToolBar", "Button"}
               and re.search(r"(?:chat|conversation)[ _-]?(?:header|title)|header[ _-]?title",
                             (item.element_info.automation_id or "") + " " + name(item), re.I)]
    numbers = {international_number(name(child)) for header in headers
               for child in (header, *header.descendants(control_type="Text"))} - {""}
    if numbers != {number}:
        return None
    edits = [item for item in nodes if item.element_info.control_type == "Edit"
             and item.is_enabled() and re.search(r"message|compose", (item.element_info.automation_id or "")
                                                 + " " + name(item), re.I)]
    matched = []
    for edit in edits:
        try:
            actual = edit.iface_value.CurrentValue
        except (AttributeError, NotImplementedError, missing_pattern):
            try:
                actual = edit.iface_text.DocumentRange.GetText(-1)
            except (AttributeError, NotImplementedError, missing_pattern):
                continue
        if actual.replace("\r\n", "\n") == message.replace("\r\n", "\n"):
            matched.append(edit)
    sends = [item for item in nodes if item.element_info.control_type == "Button" and item.is_enabled()
             and name(item).casefold() in {"send", "send message"}]
    return sends[0] if len(matched) == 1 and len(sends) == 1 else None


def send_desktop(number, message, cancelled):
    if os.name != "nt":
        raise ValueError("Personal-account sending needs WhatsApp for Windows. Alternatively configure WhatsApp Cloud.")
    import ctypes
    from ctypes import wintypes
    try:
        from comtypes import CoInitialize, CoUninitialize
        from pywinauto import Desktop
        from pywinauto.uia_defines import NoPatternInterfaceError
    except ImportError:
        raise RuntimeError("Run install.bat to install the Windows accessibility components for WhatsApp.") from None
    import psutil

    if cancelled():
        raise InterruptedError("Send cancelled.")
    try:
        os.startfile("whatsapp://send?" + urlencode({"phone": number[1:], "text": message}, quote_via=quote))
    except OSError:
        raise RuntimeError("Windows could not open the WhatsApp link. Check that WhatsApp for Windows is installed and signed in.") from None
    api = ctypes.windll.user32
    api.GetForegroundWindow.restype = wintypes.HWND
    CoInitialize()
    try:
        desktop = Desktop(backend="uia")
        end = monotonic() + 8
        while monotonic() < end and not cancelled():
            hwnd = api.GetForegroundWindow()
            pid = wintypes.DWORD()
            api.GetWindowThreadProcessId(wintypes.HWND(hwnd), ctypes.byref(pid))
            try:
                path = Path(psutil.Process(pid.value).exe()) if hwnd and pid.value else None
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                path = None
            if path and path.name.casefold() in {"whatsapp.exe", "whatsapp.root.exe", "whatsappdesktop.exe"}:
                window = desktop.window(handle=hwnd).wrapper_object()
                send = _verified_send_button(window, number, message, NoPatternInterfaceError)
                if send is not None and hwnd == api.GetForegroundWindow() and not cancelled():
                    send.iface_invoke.Invoke()
                    return "Submitted through the WhatsApp Send button. Check the chat for delivery status."
            sleep(.22)
        if cancelled():
            raise InterruptedError("Send cancelled.")
        raise ValueError("JARVIS could not verify the chat number, draft and Send button. Review the draft in WhatsApp.")
    finally:
        CoUninitialize()
