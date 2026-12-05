"""Permission-gated Windows app discovery and user-confirmed interactions for JARVIS."""
from __future__ import annotations

import platform
import re
import urllib.parse
import webbrowser
from threading import Event, Lock, Thread
from uuid import uuid4

from PyQt6.QtCore import QThread, QTimer, QUrl
from PyQt6.QtGui import QDesktopServices
from PyQt6.QtWidgets import QMessageBox

from app_permissions import (
    PERMISSION_INFO,
    PermissionStore,
    filter_installed_apps,
    resolve_permission,
    type_text_into_foreground_window,
    validate_typing_text,
)
from open_command import messenger_name
from whatsapp_control import number_chat_url, parse_whatsapp_command

try:
    from jarvis_legacy import _start_apps_index, _start_menu_shortcuts, launch_app, registered_app_paths
except Exception:
    _start_apps_index = lambda: []
    _start_menu_shortcuts = registered_app_paths = dict
    launch_app = None


class AppControlManager:
    """Implements JARVIS-level app permissions with explicit action confirmations.

    Confirmed WhatsApp sending has its own permission, separate from creating drafts.
    """

    def __init__(self, ui):
        self.ui = ui
        self.permissions = PermissionStore()
        self.voice_confirmation = None
        self._typing_generation = 0
        self._followup_dialog = None
        self._send_lock = Lock()
        self._send_cancel = Event()

    def _confirm(self, title: str, detail: str) -> bool:
        window = getattr(self.ui, "_win", None)
        if window is None:
            return False
        # QWidget dialogs are GUI-thread-only. Fail closed when a command
        # arrives from a remote/worker thread rather than touching Qt widgets.
        if QThread.currentThread() != window.thread():
            return False
        if self.voice_confirmation is not None:
            spoken = self.voice_confirmation(title, detail)
            if spoken is not None:
                return spoken
        from PyQt6.QtCore import Qt
        dialog = QMessageBox(window)
        dialog.setTextFormat(Qt.TextFormat.PlainText)
        dialog.setWindowTitle(str(title))
        dialog.setText(str(detail))
        dialog.setStandardButtons(QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
        dialog.setDefaultButton(QMessageBox.StandardButton.No)
        answer = dialog.exec()
        return answer == QMessageBox.StandardButton.Yes

    def cancel_pending(self):
        self._typing_generation += 1
        self._send_cancel.set()
        if self._followup_dialog is not None:
            self._followup_dialog.close()

    def _show_followup(self, dialog):
        self._followup_dialog = dialog
        dialog.finished.connect(lambda _: self._clear_followup(dialog))
        dialog.show()
        dialog.raise_()

    def _clear_followup(self, dialog):
        if self._followup_dialog is dialog:
            self._followup_dialog = None
            self._send_cancel.set()

    def whatsapp_request(self, text):
        from whatsapp_composer import WhatsAppComposer

        return parse_whatsapp_command(text, isinstance(self._followup_dialog, WhatsAppComposer))

    def run_whatsapp(self, command):
        window = getattr(self.ui, "_win", None)
        if window is None or QThread.currentThread() != window.thread():
            return "Open the JARVIS desktop to use the WhatsApp panel."
        if command.action == "send":
            return self._send_whatsapp(command.value, command.message)
        if command.action == "save_contact":
            from core.whatsapp_send import save_contact
            from whatsapp_control import international_number
            number = international_number(command.message)
            if not number or not re.fullmatch(r"[\w .’'-]{1,80}", command.value):
                return "Use a contact name and its full international number."
            if self._confirm("Save WhatsApp contact", f"Use {number} for {command.value} in JARVIS?"):
                save_contact(command.value, number)
                return f"Saved the WhatsApp number for {command.value}."
            return "Contact change cancelled."
        if not self.permissions.has("app_launch"):
            return "Enable Launch installed apps in JARVIS permissions."
        from whatsapp_composer import WhatsAppComposer

        if command.action == "search" and (
            not command.value or len(command.value) > 500 or any(ord(char) < 32 for char in command.value)
        ):
            return "Enter a contact name or international phone number."

        dialog = self._followup_dialog
        if not isinstance(dialog, WhatsAppComposer):
            self.cancel_pending()
            dialog = WhatsAppComposer(
                window, self._open_whatsapp, self._open_whatsapp_chat,
                lambda: self.permissions.has("desktop_input") and self.permissions.has("app_launch"),
                lambda: self.permissions.has("draft_message"),
                lambda session, contact, message: self._queue_draft_typing(session, "WhatsApp", contact, message),
                self._send_whatsapp,
            )
            self._show_followup(dialog)
        elif not dialog.isVisible():
            dialog.show()
        if command.action == "open":
            return dialog.launch()
        if command.action == "number":
            return dialog.select_number(command.value)
        if command.action == "draft":
            return dialog.set_draft(command.value)
        if command.action == "chat":
            return dialog.open_selected()
        if command.action == "send_selected":
            return dialog.send_selected()
        dialog.contact.setText(command.value)
        status = dialog.search_contact()
        if command.message:
            return status + " " + dialog.set_draft(command.message)
        return status

    def _send_whatsapp(self, contact, message):
        from core.whatsapp_send import cloud_sender, resolve_recipient, send_cloud, send_desktop

        if not self.permissions.has("whatsapp_send"):
            return "Enable the WhatsApp sending tool in JARVIS before sending."
        number = resolve_recipient(contact)
        if not number:
            return "Give a number with + and the country code, or say ‘save WhatsApp contact Alex as +…’ first."
        if not message.strip() or len(message) > 2000 or any(ord(c) < 32 and c not in "\r\n\t" for c in message):
            return "Enter a WhatsApp message between 1 and 2,000 characters."
        try:
            sender = cloud_sender()
        except ValueError as error:
            return str(error)
        def permitted():
            return self.permissions.has("whatsapp_send") and (sender is not None or (
                self.permissions.has("desktop_input") and self.permissions.has("app_launch")))
        if not permitted():
            return "Enable Launch installed apps and Desktop input to send through WhatsApp for Windows."
        if not self._send_lock.acquire(blocking=False):
            return "A WhatsApp send is already in progress."
        cancel = self._send_cancel = Event()
        title = "WhatsApp Cloud" if sender else "WhatsApp for Windows"
        key = "whatsapp-" + uuid4().hex
        dialog = self._followup_dialog
        def send():
            try:
                def cancelled():
                    return cancel.is_set() or not permitted()
                if cancelled():
                    raise InterruptedError("Send cancelled.")
                result = send_cloud(sender, number, message) if sender else send_desktop(number, message, cancelled)
                status = "complete"
            except InterruptedError:
                result, status = "Send cancelled before submission.", "cancelled"
            except (RuntimeError, ValueError, OSError) as error:
                result, status = str(error), "failed"
            except Exception:
                result, status = "WhatsApp could not confirm submission. Check the chat before retrying.", "failed"
            finally:
                self._send_lock.release()
            try:
                self.ui.task_event(key, title, status, result)
                self.ui.write_log("WHATSAPP: " + result)
                if hasattr(dialog, "send_finished"):
                    dialog.send_finished.emit(result)
            except RuntimeError:
                pass  # The user may have closed the desktop while the provider was responding.

        started = False
        try:
            if not self._confirm("Send WhatsApp message", f"Send via {title} to {contact.strip()} ({number})?\n\n{message}"):
                return "Send cancelled."
            if cancel.is_set() or not permitted():
                return "Send cancelled before submission."
            self.ui.task_event(key, title, "running", "Submitting the confirmed message.")
            Thread(target=send, daemon=True, name="JarvisWhatsAppSend").start()
            started = True
            return f"Submitting via {title}. See Current Tasks for the result."
        finally:
            if not started:
                self._send_lock.release()

    def _open_whatsapp(self):
        if not self.permissions.has("app_launch"):
            return False, "Enable Launch installed apps in JARVIS permissions."
        opened, status = self.open_known_app("WhatsApp")
        if opened and platform.system() == "Windows":
            return True, status
        if not opened and not QDesktopServices.openUrl(QUrl("https://web.whatsapp.com/")):
            return False, "WhatsApp did not open. Use Copy contact in an open WhatsApp session."
        return False, "WhatsApp opened. Use Copy contact and paste in its search bar."

    def _open_whatsapp_chat(self, dialog, number, message):
        if not self.permissions.has("app_launch") or (message.strip() and not self.permissions.has("draft_message")):
            return "Check Launch installed apps and Prepare message drafts in JARVIS permissions."
        detail = f"Open WhatsApp for {number}?"
        if message:
            detail += "\n\nThe link includes the draft text. Verify the recipient before sending."
        if not self._confirm("Open selected WhatsApp chat", detail):
            return "Chat opening cancelled."
        if self._followup_dialog is not dialog:
            return "The draft session has ended."
        if QDesktopServices.openUrl(QUrl(number_chat_url(number, message))):
            return "Chat opened in WhatsApp. Verify the recipient and message there."
        return "The chat link could not open. You can still copy the contact and draft."

    def _queue_draft_typing(self, dialog, app, contact, message):
        if platform.system() != "Windows" or not validate_typing_text(message)[0]:
            return "Use Copy draft to paste this message into WhatsApp or your messaging app."
        if not (self.permissions.has("draft_message") and self.permissions.has("type_text")):
            return "Enable Prepare message drafts and Type literal text in JARVIS permissions."
        recipient = f" for {contact}" if contact else ""
        if not self._confirm("Type in selected chat", f"Open and verify the chat{recipient} in {app}. "
                             "After approval, click its message box within five seconds."):
            return "Typing cancelled."
        if self._followup_dialog is not dialog:
            return "The draft session has ended."
        self._typing_generation += 1
        generation = self._typing_generation
        self.ui._win.showMinimized()

        def finish_typing():
            if generation != self._typing_generation or self._followup_dialog is not dialog:
                return
            if not (self.permissions.has("draft_message") and self.permissions.has("type_text")):
                dialog.set_feedback("Typing permission was revoked.")
                return
            try:
                pids = {item.pid for item in self._matching_apps(app)}
                _, feedback = type_text_into_foreground_window(message, expected_pids=pids)
            except (OSError, RuntimeError):
                feedback = "JARVIS could not verify the foreground app. Use Copy draft."
            dialog.set_feedback(feedback)
            self.ui.write_log("DRAFT: " + feedback)

        QTimer.singleShot(5000, finish_typing)
        return "Click the verified chat’s message box now."

    def perform_app_followup(self, request):
        from app_followup_dialog import AppFollowupDialog
        from whatsapp_control import WhatsAppCommand

        window = getattr(self.ui, "_win", None)
        if window is None or QThread.currentThread() != window.thread():
            return "Open the JARVIS desktop to prepare an in-app search or draft."
        if not self.permissions.has("app_launch"):
            return "App-launch permission is disabled. Enable Launch installed apps in JARVIS permissions."
        if request.message and not self.permissions.has("draft_message"):
            return "Draft permission is disabled. Use ‘grant permission prepare message drafts’ and approve it."
        app = messenger_name(request.target) or request.target
        if app == "WhatsApp":
            return self.run_whatsapp(WhatsAppCommand("search", request.query, request.message))
        self.cancel_pending()

        def open_app():
            return self.open_known_app(app)[1]

        url = ""
        if request.message and app == "Telegram" and re.fullmatch(r"@[A-Za-z][A-Za-z0-9_]{3,31}", request.query):
            url = "tg://resolve?" + urllib.parse.urlencode({"domain": request.query[1:], "text": request.message})

        def open_chat():
            if not self.permissions.has("draft_message") or not self.permissions.has("app_launch"):
                return "Check Launch installed apps and Prepare message drafts in JARVIS permissions."
            detail = f"Open {app} for {request.query} with this draft? Verify the recipient before sending."
            if not self._confirm("Open identified chat", detail):
                return "Chat opening cancelled."
            if self._followup_dialog is not dialog:
                return "The draft session has ended."
            if QDesktopServices.openUrl(QUrl(url)):
                return "Handed the draft link to the app. Review the recipient and message there."
            return "The chat link could not open. You can still copy the contact and draft."

        def type_draft():
            return self._queue_draft_typing(dialog, app, request.query, request.message)

        literal_supported = (platform.system() == "Windows" and request.message
                             and validate_typing_text(request.message)[0])
        dialog = AppFollowupDialog(window, request, app, open_app(), open_app, open_chat if url else None,
                                   type_draft if literal_supported else None)
        self._show_followup(dialog)
        return (f"{app} draft ready. Use Copy contact to find the person, then Copy draft to paste the message."
                if request.message else f"{app} search ready. Use the panel to copy the search text.")

    def _type_if_current(self, text, generation):
        if generation == self._typing_generation:
            self._finish_typed_text(text)

    def _finish_typed_text(self, text: str) -> None:
        ok, message = type_text_into_foreground_window(text)
        self.ui.write_log(("TYPE: " if ok else "TYPE BLOCKED: ") + message)
        try:
            window = getattr(self.ui, "_win", None)
            if window is not None:
                window.showNormal()
                window.raise_()
                window.activateWindow()
        except Exception:
            pass

    def _permission_command(self, raw: str):
        switch = re.fullmatch(r"(enable|disable)\s+(?:the\s+)?(?:jarvis\s+)?(?:tool|feature)\s+(.+)", raw, re.I)
        state = re.fullmatch(r"(?:turn\s+)?(?:jarvis\s+)?(?:tool|feature)\s+(.+?)\s+(on|off)", raw, re.I)
        if switch:
            raw = f"{switch[1]} permission {switch[2]}"
        elif state:
            raw = f"{'enable' if state[2].lower() == 'on' else 'disable'} permission {state[1]}"
        p = str(raw or "").strip().casefold()
        if p in {"permissions", "app permissions", "permission status", "show permissions", "list tools", "list jarvis tools"}:
            return self.permissions.summary()

        match = re.fullmatch(r"(?:grant|allow|enable)\s+permission\s+(.+)", raw, flags=re.I)
        if match:
            requested = match.group(1).strip()
            if requested.casefold() in {"all", "everything"}:
                detail = (
                    "Enable all JARVIS-supported app capabilities?\n\n"
                    "This enables app and input controls, draft preparation, window management, power requests, process management, hardware changes and clock changes. Sensitive actions still require confirmation and Windows approval where required."
                )
                if not self._confirm("Grant supported app permissions", detail):
                    return "Permission grant cancelled; existing settings are unchanged."
                self.permissions.set_all(True)
                return "All supported JARVIS app capabilities are enabled. Sensitive actions still require per-action confirmation.\n\n" + self.permissions.summary()

            key = resolve_permission(requested)
            if not key:
                return "Unknown permission. Use ‘permissions’ to list the available capabilities."
            info = PERMISSION_INFO[key]
            if self.permissions.has(key):
                return f"Permission already enabled: {key}. No manual grant is needed; individual actions still require confirmation.\n{info['description']}"
            if not self._confirm(
                "Grant permission: " + info["label"],
                info["description"] + "\n\nEnable this JARVIS capability? This does not override Windows or app permissions.",
            ):
                return "Permission grant cancelled; existing settings are unchanged."
            self.permissions.set(key, True)
            return f"Permission enabled: {key}.\n{info['description']}"

        match = re.fullmatch(r"(?:revoke|deny|disable)\s+permission\s+(.+)", raw, flags=re.I)
        if match:
            requested = match.group(1).strip()
            if requested.casefold() in {"all", "everything"}:
                if not self._confirm(
                    "Revoke all JARVIS app permissions",
                    "Disable all JARVIS capabilities, including mouse/keyboard, window management, settings and system power actions?",
                ):
                    return "Permission change cancelled."
                self.permissions.set_all(False)
                return "All JARVIS app capabilities are now disabled."
            key = resolve_permission(requested)
            if not key:
                return "Unknown permission. Use ‘permissions’ to list the available capabilities."
            self.permissions.set(key, False)
            return f"Permission revoked: {key}."
        return None

    def _app_search(self, query: str = "", refresh: bool = False) -> str:
        if not self.permissions.has("app_list"):
            return "App discovery permission is disabled. Use 'grant permission read apps' to enable it."
        try:
            names = self.installed_app_names(refresh)
        except Exception as exc:
            return f"Could not query Windows' registered app list: {exc}"
        names = filter_installed_apps([(name,) for name in names], query=query, limit=50)
        if not names:
            if platform.system() != "Windows":
                return "Installed-app discovery currently uses Windows 10/11 Get-StartApps."
            return f"No registered apps matched {query!r}." if query else "Windows did not return any registered apps."
        heading = f"Apps matching '{query}':" if query else "Installed apps (first 50):"
        return heading + "\n" + "\n".join(f"• {name}" for name in names) + "\n\nTo open one, use: open <exact app name>"

    def installed_app_names(self, refresh=False):
        if not self.permissions.has("app_list"):
            raise PermissionError("App discovery is disabled. Enable Read Apps in JARVIS permissions.")
        if refresh:
            for source in (_start_apps_index, _start_menu_shortcuts, registered_app_paths):
                if hasattr(source, "cache_clear"):
                    source.cache_clear()
        records = [*_start_apps_index(),
                   *((path.stem,) for path in _start_menu_shortcuts().values()),
                   *((name,) for name in registered_app_paths())]
        return filter_installed_apps(records, query="", limit=10_000)

    def running_apps(self, _refresh=False):
        from core.appidentity import desktop_apps

        if not self.permissions.has("app_list"):
            raise PermissionError("App discovery is disabled. Enable Read Apps in JARVIS permissions.")
        return [{"id": app.identifier, "name": app.label, "windows": app.windows} for app in desktop_apps()[:120]]

    def app_window_action(self, identifier, action, *, confirmed=False):
        from core.appidentity import desktop_apps, desktop_window_action

        if not self.permissions.has("app_list") or not self.permissions.has("window_control"):
            raise PermissionError("Enable Read Apps and Window Control in JARVIS permissions.")
        if action not in {"focus", "minimize", "maximize", "restore", "close"} or action == "close" and not confirmed:
            raise ValueError("Choose a supported action and confirm any close request.")
        app = next((item for item in desktop_apps() if item.identifier == identifier), None)
        if app is None:
            return False, "This app is no longer open. Refresh the running apps list."
        if not desktop_window_action(app, action):
            return False, f"Windows could not {action} {app.label}. The window may be closed or restricted."
        if action == "close":
            return True, f"Asked {app.label} to close. Check the PC for any save prompts."
        return True, f"Requested {action} for {app.label}."

    def open_known_app(self, name, search_query=None):
        from core.appidentity import desktop_window_action

        if not self.permissions.has("app_launch"):
            return False, "App-launch permission is disabled. Use 'grant permission launch apps' to enable it."
        if not launch_app:
            return False, "App launching helper is unavailable."
        if not search_query and platform.system() == "Windows":
            try:
                match = next(iter(self._matching_apps(name)), None)
            except RuntimeError:
                match = None
            if match:
                focused = self.permissions.has("window_control") and desktop_window_action(match, "focus")
                extra = " Brought it to the front." if focused else " Its existing window is still open."
                return True, f"{match.label} is already open." + extra
        return launch_app(name, search_query=search_query)

    @staticmethod
    def _matching_apps(name):
        from core.appidentity import ALIASES, desktop_apps, fold

        alias = ALIASES.get(name.casefold(), {}).get("Windows", "")
        candidates = {fold(name.casefold().removesuffix(".exe")), fold(alias.casefold().removesuffix(".exe"))} - {""}
        return [app for app in desktop_apps() if {fold(app.name), fold(app.label)} & candidates]

    def _named_app_request(self, raw):
        launch = re.fullmatch(r"app launch (.+)", raw, re.I)
        if launch:
            return self.open_known_app(launch.group(1).strip())[1]
        action = re.fullmatch(r"app window (focus|minimize|maximize|restore|close) (.+)", raw, re.I)
        status = re.fullmatch(r"app status (.+)", raw, re.I)
        if raw.casefold() != "app running" and not (action or status):
            return None
        if not self.permissions.has("app_list"):
            return "Enable Read Apps in JARVIS permissions to see open apps."
        try:
            if raw.casefold() == "app running":
                rows = self.running_apps()
                return "\n".join(f"• {row['name']} ({row['windows']} open)" for row in rows) or "No visible apps are open."
            name = (action.group(2) if action else status.group(1)).strip()
            matches = self._matching_apps(name)
            if not matches:
                return f"No visible window for {name} is open."
            if not action:
                count = sum(app.windows for app in matches)
                return f"{matches[0].label} is open with {count} {'window' if count == 1 else 'windows'}."
            if not self.permissions.has("window_control"):
                return "Enable Window Control in JARVIS permissions to manage open apps."
            if len(matches) > 1:
                return f"Multiple instances of {matches[0].label} are open. Choose one in Apps & Tools → Open apps."
            selected = matches[0]
            verb = action.group(1).casefold()
            if verb == "close" and not self._confirm(
                "Close app windows", f"Ask {selected.label} to close its visible windows? It may ask you to save.",
            ):
                return "Close request cancelled."
            return self.app_window_action(selected.identifier, verb, confirmed=verb == "close")[1]
        except (OSError, RuntimeError) as exc:
            return str(exc)

    def handle_command(self, raw: str):
        """Return a response for app-control commands, or None when unrelated."""
        raw = str(raw or "").strip()
        if not raw:
            return None

        try:
            permission_response = self._permission_command(raw)
        except OSError:
            return "JARVIS could not save the permission change. Check access to the configuration folder."
        if permission_response is not None:
            return permission_response

        p = raw.casefold()
        app_request = self._named_app_request(raw)
        if app_request is not None:
            return app_request
        if p in {"apps", "list apps", "show apps", "installed apps", "search apps"}:
            return self._app_search()
        match = re.fullmatch(r"(?:apps|search apps|search app|find app|list apps)\s+search\s+(.+)", raw, flags=re.I)
        if match:
            return self._app_search(match.group(1).strip())
        match = re.fullmatch(r"(?:search app|find app|apps search|search apps)\s+(.+)", raw, flags=re.I)
        if match:
            return self._app_search(match.group(1).strip())
        if p == "refresh apps":
            return self._app_search(refresh=True)

        draft_match = re.fullmatch(
            r"(?:draft|send)\s+message\s+(?:on|via|in|to)\s+(whatsapp|telegram)\s*:\s*(.+)",
            raw, flags=re.I | re.S,
        ) or re.fullmatch(
            r"(?:draft|send)\s+(whatsapp|telegram)\s+message\s*:\s*(.+)",
            raw, flags=re.I | re.S,
        )
        if draft_match:
            groups = draft_match.groups()
            app = next(group for group in groups if group and group.casefold() in {"whatsapp", "telegram"})
            message_text = groups[-1].strip()
            if not self.permissions.has("draft_message"):
                return "Message-draft permission is disabled. Use 'grant permission send message' first."
            if not message_text:
                return "Message text is empty."
            if len(message_text) > 2000:
                return "Message drafts are limited to 2,000 characters."
            detail = (
                f"Open a {app.title()} share/draft link with this message?\n\n"
                f"{message_text[:1200]}\n\n"
                "The message text is included in the share URL and may appear in browser history. JARVIS will not select a recipient or press Send. Review the recipient and message in the app, then send manually."
            )
            if not self._confirm("Prepare message draft", detail):
                return "Message draft cancelled."
            encoded = urllib.parse.quote(message_text, safe="")
            url = f"https://wa.me/?text={encoded}" if app.casefold() == "whatsapp" else f"https://t.me/share/url?url=&text={encoded}"
            try:
                opened = webbrowser.open(url, new=2)
            except Exception as exc:
                return f"Could not open the {app.title()} draft link: {exc}"
            if not opened:
                return f"The default browser did not confirm opening the {app.title()} draft link. No message was sent."
            return f"Opened a {app.title()} message draft/share link. No message was sent; choose the recipient and send manually."

        call_match = re.fullmatch(r"(?:prepare\s+)?call\s+(?:on|in|via|with|using)\s+(whatsapp|telegram)", raw, flags=re.I)
        if call_match:
            app = call_match.group(1).casefold()
            if not self.permissions.has("prepare_call"):
                return "Call-preparation permission is disabled. Use 'grant permission call' first."
            if not self.permissions.has("app_launch"):
                return "App-launch permission is disabled. Use 'grant permission launch apps' first."
            if not launch_app:
                return "App launching helper is unavailable."
            if not self._confirm(
                "Open calling app",
                f"Open {app.title()} now? JARVIS will not choose a contact or start a call. You must verify the contact and place the call yourself.",
            ):
                return "Call preparation cancelled."
            ok, message = launch_app(app)
            if not ok:
                return message
            return f"Opened {app.title()}. Select the contact and start the call manually; JARVIS did not place a call."

        typing_prefix = next((prefix for prefix in ("type text ", "pc keyboard type ") if p.startswith(prefix)), "")
        if typing_prefix:
            if not self.permissions.has("type_text"):
                return "Foreground typing permission is disabled. Use 'grant permission type text' first."
            typed = raw[len(typing_prefix):]
            valid, validation_message = validate_typing_text(typed)
            if not valid:
                return validation_message
            detail = (
                "Type this literal text into whichever application is foreground after a 5-second countdown?\n\n"
                f"{typed[:1000]}\n\n"
                "After confirming, switch to the intended app and click its text field. JARVIS will not press Enter, click Send, or execute shortcuts."
            )
            if not self._confirm("Type plain text", detail):
                return "Typing cancelled."
            window = getattr(self.ui, "_win", None)
            if window is None:
                return "Typing cancelled because the desktop window is unavailable."
            window.showMinimized()
            generation = self._typing_generation
            QTimer.singleShot(5000, lambda: self._type_if_current(typed, generation))
            return "JARVIS minimized. You have 5 seconds to switch to the intended app and click the exact text field. Only plain text will be typed; no send/Enter action will occur."

        return None
