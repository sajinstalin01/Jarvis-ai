"""J.A.R.V.I.S. Qt HUD entry point.

The active UI is the uploaded PyQt6 holographic interface in ui.py. Existing
AI, local SQLite history/memory, app-launch helpers, reminders and safe PC
controls remain wired through this bridge.
"""
from __future__ import annotations
import ast
import datetime as dt
import importlib
import importlib.util
import json
import os
import platform
import re
import sqlite3
import subprocess
import sys
import threading
import time
import urllib.parse
import webbrowser
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parent

from core.api_key_manager import load_environment_defaults

load_environment_defaults(ROOT / ".env")

def _load_pyqt6():
    """Import the Qt classes required by JARVIS."""
    from PyQt6.QtCore import QObject, Qt, pyqtSignal
    from PyQt6.QtWidgets import QApplication
    return QObject, Qt, pyqtSignal, QApplication


def _repair_pyqt6_install():
    """Install/repair PyQt6 with this exact Python interpreter, then retry."""
    package_present = False
    try:
        package_present = importlib.util.find_spec("PyQt6") is not None
    except (ImportError, ValueError):
        pass

    command = [sys.executable, "-m", "pip", "install", "--disable-pip-version-check"]
    if package_present:
        # A present package that cannot load often has an incomplete/mismatched wheel.
        command.extend(["--upgrade", "--force-reinstall", "--no-cache-dir"])
    command.append("PyQt6>=6.7.0")
    print("[JARVIS] PyQt6 import failed; attempting a repair using this Python interpreter:")
    print(f"[JARVIS] {sys.executable}")
    return subprocess.run(
        command,
        capture_output=True,
        text=True,
        timeout=300,
        check=False,
    )


def _ensure_pyqt6():
    try:
        return _load_pyqt6()
    except (ImportError, OSError) as error:
        first_error = error

    # The old message told users to install requirements, but did not ensure pip
    # targeted the Python interpreter actually launching this file. Try a focused
    # repair once; set JARVIS_DISABLE_PYQT6_AUTO_REPAIR=1 to disable network changes.
    repair_error = ""
    frozen = getattr(sys, "frozen", False)
    disabled = frozen or os.getenv("JARVIS_DISABLE_PYQT6_AUTO_REPAIR", "").strip().casefold() in {
        "1", "true", "yes", "on"
    }
    if not disabled:
        try:
            repair = _repair_pyqt6_install()
            repair_log = (repair.stderr or repair.stdout or "").strip()
            if repair.returncode != 0:
                repair_error = repair_log[-2500:]
            else:
                # Remove any partially imported modules before retrying the wheel.
                # Keep successfully imported extension modules. Re-importing
                # QtCore after QtWidgets failed can leave duplicate SIP types.
                importlib.invalidate_caches()
                try:
                    qt = _load_pyqt6()
                    print("[JARVIS] PyQt6 repair succeeded.")
                    return qt
                except (ImportError, OSError) as retry_error:
                    repair_error = f"Import still fails after repair: {retry_error}"
        except (OSError, subprocess.SubprocessError) as repair_exc:
            repair_error = f"Automatic pip repair could not run: {repair_exc}"
        except Exception as repair_exc:
            repair_error = f"Automatic PyQt6 repair failed: {type(repair_exc).__name__}: {repair_exc}"

    # Abort before importing ui.py, which also requires Qt, and show actionable
    # diagnostics instead of the previous generic SystemExit message.
    try:
        from PyQt6.QtCore import PYQT_VERSION_STR, QT_VERSION_STR
        qt_versions = f"PyQt {PYQT_VERSION_STR}; Qt {QT_VERSION_STR}"
    except Exception:
        qt_versions = "PyQt6 version unavailable"

    details = [
        "JARVIS could not load the PyQt6 desktop UI.",
        f"Python executable: {sys.executable}",
        f"Initial import error: {first_error}",
        qt_versions,
        "",
    ]
    if frozen:
        details.append("Reinstall the packaged application or rebuild it from the source checkout.")
    else:
        details.extend([
            "Try repairing PyQt6 with the same Python interpreter:",
            f'"{sys.executable}" -m pip install --upgrade --force-reinstall --no-cache-dir "PyQt6>=6.7.0"',
            f'"{sys.executable}" -m pip install -r "{ROOT / "requirements.txt"}"',
            "If the error mentions a missing DLL on Windows, check the Microsoft Visual C++ Redistributable.",
        ])
    if disabled and not frozen:
        details.append("Automatic repair was disabled by JARVIS_DISABLE_PYQT6_AUTO_REPAIR.")
    elif repair_error:
        details.extend(["", "Repair diagnostic:", repair_error])
    raise SystemExit("\n".join(details)) from first_error


QObject, Qt, pyqtSignal, QApplication = _ensure_pyqt6()

import ui as _ui_module
from ui import JarvisUI, apply_realistic_theme, polish_window
from font_manager import (get_font_settings, install_font_menu, load_custom_fonts)
from open_command import is_web_browser, parse_app_followup, parse_open_payload, safe_website_url
from app_control_manager import AppControlManager
from jarvis_ai import ReplyPrefixFilter, clean_assistant_reply, generate_response
from core.action_suggestions import SYSTEM_INSTRUCTION, is_suggestion_candidate, parse_suggestion
from core.api_key_manager import check_all_api_keys, format_api_status, get_api_keys
from core.command_control import control_action, normalize as normalize_command_control
from core.intent_router import is_compound_app_request, normalize_natural_command, request_body
from core.task_plan import Result, plan_request, render_plan_report, run_plan
from startup_greeting import startup_message, startup_selection
from core.wake_word import is_ready as wake_word_ready
from features.briefing import DesktopReport, briefing_time, calendar_files, render_report
from memory.config_manager import get_state as get_preferences
from memory import recall
from actions import background_monitor
from concurrent.futures import ThreadPoolExecutor
from providers.registry import selected as selected_provider
from memory.evolution import is_enabled as auto_memory_enabled, learn_from_message, set_enabled as set_auto_memory, status_text as auto_memory_status
from jarvis_control import lock_screen, take_screenshot, toggle_mute
from jarvis_remote import JarvisRemoteServer, relay_origin
from remote_network import PrivateVpn, discover_local_network, discover_private_vpn, lan_ipv4, probe_companion
from jarvis_services import JarvisStore, SAFE_WEBSITES, developer_diagnostics, parse_reminder_command, system_metrics
from voice_control import VoiceController

API_STATUS_COMMANDS = {"api status", "api check", "check api keys", "check api status", "api keys status"}
CALENDAR_COMMANDS = {
    "briefing": True, "daily briefing": True, "morning brief": True, "give me my daily briefing": True,
    "calendar": False, "calendar today": False, "calendar tomorrow": False,
    "what's on my calendar": False, "what's on my calendar tomorrow": False,
}
try:
    # Reuse the existing safe app allow-list and arithmetic parser.
    from jarvis_legacy import safe_calculate, web_search
except Exception as exc:
    def safe_calculate(expr):
        try:
            tree = ast.parse(expr, mode="eval")
            allowed = (ast.Expression, ast.BinOp, ast.UnaryOp, ast.Constant,
                       ast.Add, ast.Sub, ast.Mult, ast.Div, ast.FloorDiv,
                       ast.Mod, ast.Pow, ast.USub, ast.UAdd)
            if any(not isinstance(n, allowed) for n in ast.walk(tree)):
                raise ValueError("Only basic arithmetic is allowed.")
            return str(eval(compile(tree, "<calculator>", "eval"), {"__builtins__": {}}, {}))
        except Exception as err:
            return f"Calculation failed: {err}"
    def web_search(query):
        webbrowser.open("https://www.google.com/search?q=" + urllib.parse.quote(query))
        return "Opened a browser search."
    print(f"[JARVIS] Legacy launcher unavailable; using limited fallback: {exc}")



class _VoiceCommandRelay(QObject):
    """Queue voice-worker callbacks safely onto the Qt GUI thread."""
    command_requested = pyqtSignal(str)
    status_requested = pyqtSignal(str)
    log_requested = pyqtSignal(str)
    reminder_speech_requested = pyqtSignal(str)
    transcript_requested = pyqtSignal(str)
    answer_requested = pyqtSignal(str, str, bool, int, str, str)
    action_suggested = pyqtSignal(object, bool, int, str, str)
    error_requested = pyqtSignal(str, bool, int, str)
    delta_requested = pyqtSignal(str, str, int, str, bool)
    confirmation_ready = pyqtSignal(str)
    remote_action_requested = pyqtSignal(str)
    workflow_tick_requested = pyqtSignal()
    report_requested = pyqtSignal(object)
    plan_finished = pyqtSignal(str, str, str, bool, int, str)
    local_report_finished = pyqtSignal(str, str, str, str, bool, int)


class JarvisBridge:
    def __init__(self, ui: JarvisUI):
        self.ui = ui
        self._reminder_stop = threading.Event()
        self._topics_changed = threading.Event()
        self._memory_worker = ThreadPoolExecutor(max_workers=1, thread_name_prefix="JarvisMemory")
        self._session_storage = None
        from core import provider_usage
        self.ui._win.provider_usage, _ = self._open_local_store(
            "Provider usage", lambda: provider_usage.UsageStore(ROOT / "jarvis_data" / "provider_usage.sqlite3"),
            lambda folder: provider_usage.UsageStore(folder / "provider_usage.sqlite3"),
        )
        provider_usage.desktop_store = self.ui._win.provider_usage
        self.store, memory_persistent = self._open_local_store(
            "Memory and history", JarvisStore, lambda folder: JarvisStore(folder / "jarvis.sqlite3"),
        )
        from memory.memory_manager import legacy_archive
        try:
            entries, sessions, grouped = legacy_archive()
            self.store.import_legacy_memories(entries, sessions, grouped=grouped)
        except (OSError, ValueError, sqlite3.DatabaseError) as exc:
            self.ui.write_log(f"MEMORY: Legacy memory import could not finish ({type(exc).__name__}).")
        from features.hub import FeatureHub
        self._feature_hub, _ = self._open_local_store(
            "Tasks and workflows", lambda: FeatureHub(ROOT, bridge=self),
            lambda folder: FeatureHub(ROOT, bridge=self, data_dir=folder),
        )
        self.app_control = AppControlManager(ui)
        self._windows_tools = None
        self.ui._win.installed_app_names = self.app_control.installed_app_names
        self.ui._win.running_apps = self.app_control.running_apps
        self.ui._win.app_window_action = self.app_control.app_window_action
        from pc_operator import PCOperator
        self.pc_operator = PCOperator(self.app_control.permissions, self.app_control._confirm)
        from core.visual_navigation import VisualNavigator
        self.visual_navigator = VisualNavigator(self.app_control.permissions, self.app_control._confirm)
        from features.device_integrations import DeviceIntegrationHub
        from features.system_watch import SystemWatch
        self.device_hub = DeviceIntegrationHub(ROOT, confirm=self.app_control._confirm)
        self.system_watch, _ = self._open_local_store(
            "System monitor", lambda: SystemWatch(ROOT),
            lambda folder: SystemWatch(ROOT, data_dir=folder),
        )
        self._feature_hub.system_watch = self.system_watch
        self._voice_relay = _VoiceCommandRelay()
        # A GUI-thread-owned timer samples lightweight OS counters. All widget
        # logging stays on the Qt thread, avoiding cross-thread QObject parenting.
        from PyQt6.QtCore import QTimer
        self._watch_sampling = threading.Lock()
        self._watch_timer = QTimer(self._voice_relay)
        self._watch_timer.setInterval(15000)
        self._watch_timer.timeout.connect(self._system_watch_tick)
        self._watch_timer.start()
        self._voice_relay.log_requested.connect(self._log_on_ui, Qt.ConnectionType.QueuedConnection)
        self._voice_relay.reminder_speech_requested.connect(self._speak_reminder_on_ui, Qt.ConnectionType.QueuedConnection)
        self._voice_relay.transcript_requested.connect(self._dispatch_voice_transcript, Qt.ConnectionType.QueuedConnection)
        self._voice_relay.answer_requested.connect(
            self._ai_answer_on_ui, Qt.ConnectionType.QueuedConnection
        )
        self._voice_relay.action_suggested.connect(self._review_action_suggestion, Qt.ConnectionType.QueuedConnection)
        self._voice_relay.error_requested.connect(
            self._ai_error_on_ui, Qt.ConnectionType.QueuedConnection
        )
        self._voice_relay.delta_requested.connect(self._ai_delta_on_ui, Qt.ConnectionType.QueuedConnection)
        self._voice_relay.command_requested.connect(
            self.handle_command, Qt.ConnectionType.QueuedConnection
        )
        self._voice_relay.status_requested.connect(
            self._voice_status_on_ui, Qt.ConnectionType.QueuedConnection
        )
        self._voice_relay.workflow_tick_requested.connect(
            self._run_due_workflows_on_ui, Qt.ConnectionType.QueuedConnection
        )
        self._voice_relay.report_requested.connect(self._show_report, Qt.ConnectionType.QueuedConnection)
        self._voice_relay.plan_finished.connect(self._finish_plan, Qt.ConnectionType.QueuedConnection)
        self._voice_relay.local_report_finished.connect(self._finish_local_report, Qt.ConnectionType.QueuedConnection)
        self._voice_relay.confirmation_ready.connect(self._finish_spoken_confirmation, Qt.ConnectionType.QueuedConnection)
        self._voice_relay.remote_action_requested.connect(self._remote_action_on_ui, Qt.ConnectionType.QueuedConnection)
        self._voice = VoiceController(self._voice_transcript, self._voice_status,
                                      review_required=True, on_level=self.ui.set_audio_level,
                                      on_activity=self.ui.set_voice_activity, on_frame=self.ui.set_audio_frame)
        self._voice.on_confirmation = self._voice_relay.confirmation_ready.emit
        self._commands_paused = False
        self._command_generation = 0
        self._request_index = 0
        self._active_plan = ""
        self._last_browser = ""
        self._ai_pending = {}
        self._ai_cancel = threading.Event()
        self.ui._win.chat_workspace.attach_store(self.store)
        self._deferred_work = []
        self._spoken_dialog = None
        self._voice_command_depth = 0
        self.app_control.voice_confirmation = self._action_voice_confirmation
        self._voice.set_muted(self.ui.muted)
        self.remote = JarvisRemoteServer(self._remote_command, self._remote_status,
                                         app_catalog=self.app_control.installed_app_names,
                                         running_apps=self.app_control.running_apps, window_action=self._remote_window_action)
        self._remote_public_base = ""
        self._remote_vpn = PrivateVpn()
        self._remote_warning = ""
        self._network_discovery = threading.Lock()
        self._last_briefing_day = None
        self._api_check_lock = threading.Lock()
        self.tray = None
        self.ui.on_text_command = self.handle_command
        self.ui.on_interrupt = self.interrupt
        self.ui.on_push_to_talk = self._ptt_enable
        self.ui.ptt_hold = self._ptt_hold
        self.ui.on_wake_toggle = self._wake_toggle
        self.ui.on_wake_manual = self._wake_manual
        self.ui.wake_get_state = self._wake_state
        self.ui._win.on_mute_changed = self._voice.set_muted
        self.ui._win.on_voice_preview = self._voice.preview
        self.ui._win.on_weather_broadcast = self._broadcast_weather
        self.ui._win.on_voice_catalog = lambda: self._voice.available_voices
        self.ui._win.on_cancel_listening = self._voice.cancel_capture
        self.ui._win.on_input_test = self._voice.test_microphone
        self.ui._win.memory_store = self.store
        self.ui._win.remote_devices = self.remote.devices
        self.ui._win.rotate_remote_key = lambda: self._remote_overlay_request(rotate=True)
        self.ui._win.stop_remote_session = self.remote.stop
        self.ui._win.on_share_remote = self.remote.share_folder
        self.ui._win.get_remote_shared_folder = self.remote.shared_folder_name
        self.ui._win.on_remote_probe = self._test_remote_url
        self._refresh_private_vpn()
        self.ui._win.on_voice_chat = self._set_always_listening
        self.ui._win.on_desktop_preferences = self._apply_desktop_preferences
        self.ui._win.voice_chat_enabled = self._voice.voice_chat_enabled
        self.ui._win.dashboard_tasks = self._feature_hub.dashboard_tasks
        self.ui._win._dashboard.refresh()
        self.ui._win._dashboard.boot_status(
            "memory", "Memory database loaded" if memory_persistent else "Memory using temporary session storage",
        )
        if self.app_control.permissions.has("app_list"):
            self.ui._win._dashboard.scan_dock()
        if any(get_api_keys(provider) for provider in ("groq", "gemini", "openai", "elevenlabs")):
            from PyQt6.QtCore import QTimer
            QTimer.singleShot(250, self.ui._win._dashboard.check_providers)
        self.ui.on_audio_device_change = self._voice.refresh_devices
        self.ui.get_plugins = self._feature_hub.plugin_ui_list
        self.ui.get_plugin_settings = self._feature_hub.plugin_settings
        self.ui.on_remote_clicked = self._remote_overlay_request
        from PyQt6.QtGui import QKeySequence, QShortcut
        self._control_shortcuts = []
        for key, callback in (("F8", lambda: self._apply_command_control("stop")), ("F9", self.toggle_pause)):
            shortcut = QShortcut(QKeySequence(key), self.ui._win)
            shortcut.setContext(Qt.ShortcutContext.ApplicationShortcut)
            shortcut.activated.connect(callback)
            self._control_shortcuts.append(shortcut)
        self._global_control_hotkeys = None
        if os.name == "nt" and QApplication.instance() is not None:
            from core.windows_hotkeys import WindowsControlHotkeys
            self._global_control_hotkeys = WindowsControlHotkeys(
                QApplication.instance(), lambda: self._apply_command_control("stop"), self.toggle_pause,
            )
            if len(self._global_control_hotkeys.callbacks) < 2:
                self.ui.write_log("SYS: A Windows-wide control shortcut is unavailable. Use F8 or F9 in JARVIS.")
        self._reminder_thread = threading.Thread(target=self._reminder_loop, daemon=True, name="JarvisReminders")
        self._reminder_thread.start()
        self._topic_thread = threading.Thread(target=self._topic_loop, daemon=True, name="JarvisTopicNews")
        self._topic_thread.start()
        self.ui.write_log("SYS: PyQt6 HUD connected to Groq/Gemini, local memory, app launcher and PC controls.")
        if not any(get_api_keys(provider) for provider in ("groq", "gemini", "openai")):
            self.ui.write_log("SYS: Local commands are ready. Open Settings → API Keys to configure AI chat.")

    def _open_local_store(self, title, open_default, open_temporary):
        try:
            return open_default(), True
        except (OSError, sqlite3.DatabaseError) as exc:
            if self._session_storage is None:
                self._session_storage = TemporaryDirectory(prefix="jarvis-session-", ignore_cleanup_errors=True)
            alternate = open_temporary(Path(self._session_storage.name))
            self.ui.write_log(
                f"SYS: {title} could not open its local database ({type(exc).__name__}). "
                "Changes in this session are temporary. The original files were kept."
            )
            return alternate, False

    def _system_watch_tick(self):
        """Keep hardware reads and SQLite waits outside the Qt event loop."""
        if not self.system_watch.enabled() or not self._watch_sampling.acquire(blocking=False):
            return

        def sample():
            try:
                result = self.system_watch.sample()
                messages = result.get("alerts", [])
                if result.get("error"):
                    messages = [result["error"]]
            except Exception as exc:
                messages = [f"Sample unavailable ({type(exc).__name__})."]
            finally:
                self._watch_sampling.release()
            if not self._reminder_stop.is_set():
                for message in messages:
                    self._voice_relay.log_requested.emit("SYSTEM WATCH: " + message)

        threading.Thread(target=sample, daemon=True, name="JarvisSystemWatch").start()

    def _log_on_ui(self, message):
        """Only mutate Qt widgets from the GUI thread."""
        self.ui.write_log(str(message))

    def _speak_reminder_on_ui(self, message):
        """Dispatch reminder speech on the Qt thread, never the timer worker."""
        try:
            if not self.ui.muted:
                self._voice.speak("Reminder: " + str(message))
        except Exception as exc:
            self._voice_relay.log_requested.emit("VOICE: Reminder speech unavailable: " + str(exc))

    def _run_due_workflows_on_ui(self):
        """Run scheduled local workflows on the Qt GUI thread.

        Scheduled steps can open windows or display confirmation dialogs.
        Running them from the reminder worker caused Qt cross-thread parent
        warnings and could touch widgets outside their owning thread.
        """
        try:
            count = self._feature_hub.run_due_workflows()
            if count:
                self.ui.write_log(f"WORKFLOW: processed {count} scheduled workflow(s).")
        except Exception as exc:
            self.ui.write_log(
                f"WORKFLOW: scheduled run failed ({type(exc).__name__}: {exc})"
            )

    def _voice_status(self, message):
        self._voice_relay.status_requested.emit(str(message))

    def _voice_status_on_ui(self, message):
        self.ui.write_log("VOICE: " + str(message))
        self.ui._win._dashboard.note_voice_status(message)
        if message.startswith("Wake word disabled:"):
            self.ui._win._refresh_wake_btns()
        if message.startswith("Voice Chat stopped:"):
            self.ui._win._refresh_voice_chat_btn()

    def _voice_transcript(self,text):
        if text: self._voice_relay.transcript_requested.emit(str(text))

    def _dispatch_voice_transcript(self, text):
        """Route recognized speech through the same dispatcher as typed input."""
        response_pending = False
        try:
            if self.ui.muted:
                return
            self._voice_command_depth += 1
            try:
                response_pending = self.handle_command(text, voice_turn=True)
            finally:
                self._voice_command_depth -= 1
        finally:
            if not response_pending:
                self._voice.finish_review()

    def _apply_desktop_preferences(self):
        settings = get_preferences()
        self._voice.set_voice_chat(bool(settings.get("always_listen")))
        self._voice.set_wake_conversation(settings.get("wake_conversation_seconds", 35))
        self.ui._win._refresh_voice_chat_btn()
        self._refresh_private_vpn()

    def _set_always_listening(self, enabled):
        from memory.config_manager import save_all

        try:
            save_all(always_listen=bool(enabled))
        except OSError:
            self.ui.write_log("VOICE: Could not save the always-on microphone setting.")
            return
        self._apply_desktop_preferences()
        self.ui.write_log("VOICE: Always-on microphone enabled." if enabled else "VOICE: Always-on microphone off.")

    def _action_voice_confirmation(self, title, detail):
        if self._voice_command_depth and get_preferences().get("hands_free") and not self.ui.muted:
            return self._confirm_spoken(title, detail)
        return None

    def _confirm_spoken(self, title, detail):
        from PyQt6.QtCore import QTimer
        from PyQt6.QtWidgets import QMessageBox

        if self.tray:
            self.tray.show_window()
        dialog = QMessageBox(self.ui._win)
        dialog.setWindowTitle(title)
        dialog.setTextFormat(Qt.TextFormat.PlainText)
        dialog.setText(detail)
        dialog.setInformativeText("Say ‘confirm command’ or ‘cancel command’, or use the buttons.")
        dialog.setStandardButtons(QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
        dialog.setDefaultButton(QMessageBox.StandardButton.No)
        deadline = QTimer(dialog)
        deadline.setSingleShot(True)
        deadline.timeout.connect(lambda: dialog.done(QMessageBox.StandardButton.No.value))
        self._spoken_dialog = dialog
        try:
            self._voice.listen_for_confirmation(f"{title}. {detail[:160]} Use your approval or cancellation phrase.")
            deadline.start(35000)
            return dialog.exec() == QMessageBox.StandardButton.Yes.value
        finally:
            deadline.stop()
            self._voice.end_confirmation()
            self._spoken_dialog = None
            dialog.deleteLater()

    def _finish_spoken_confirmation(self, text):
        from PyQt6.QtWidgets import QMessageBox

        dialog = self._spoken_dialog
        if dialog is None:
            return
        heard = normalize_command_control(text)
        if heard == "confirm command":
            dialog.done(QMessageBox.StandardButton.Yes.value)
        elif heard in {"cancel command", "stop"}:
            dialog.done(QMessageBox.StandardButton.No.value)
        else:
            self._voice.listen_for_confirmation()

    def toggle_pause(self):
        self._apply_command_control("resume" if self._commands_paused else "pause")

    def _apply_command_control(self, action):
        if action == "stop listening":
            self._voice.stop_listening()
            self.ui._win._refresh_voice_chat_btn()
            self.ui._win._refresh_wake_btns()
            text = "Background listening paused. Use the microphone button or resume wake listening in Controls."
        elif action == "pause speech":
            self._voice.pause_speech()
            text = "Speech paused. Say or type ‘resume speech’ to continue."
        elif action == "resume speech":
            self._voice.resume_speech()
            text = "Speech resumed."
        elif action == "stop speech":
            self._voice.stop()
            text = "Speech stopped."
        elif action == "pause":
            self._commands_paused = True
            self.ui.set_work_paused(True)
            self._voice.pause_speech()
            self._voice.finish_review()
            self.app_control.cancel_pending()
            if self._spoken_dialog:
                self._spoken_dialog.reject()
            text = "Commands and speech paused. Say or type ‘resume’ to continue."
        elif action == "resume":
            self._commands_paused = False
            self.ui.set_work_paused(False)
            self._voice.resume_speech()
            pending, self._deferred_work = self._deferred_work, []
            for callback, args in pending:
                callback(*args)
            text = "Commands and speech resumed."
        else:
            self._command_generation += 1
            self._ai_cancel.set()
            self._ai_cancel = threading.Event()
            for request in self._ai_pending:
                self.ui.task_event(request, "AI request", "cancelled")
                self.ui._win.chat_workspace.finished(request)
            self._ai_pending.clear()
            self._deferred_work.clear()
            if self._spoken_dialog:
                self._spoken_dialog.reject()
            active = QApplication.activeModalWidget()
            from PyQt6.QtWidgets import QMessageBox
            if isinstance(active, QMessageBox):
                active.reject()
            self.app_control.cancel_pending()
            if self._windows_tools is not None:
                self._windows_tools.cancel()
            self._voice.cancel_capture()
            self._voice.stop()
            if self._commands_paused:
                self._voice.pause_speech()
            self.ui.set_state("LISTENING")
            text = "Pending work and speech stopped."
        self.ui.write_log("SYS: " + text)
        return text

    def _ptt_enable(self, enabled):
        return "window" if enabled else ""

    def _ptt_hold(self, held):
        if held:
            self._voice.listen_once()

    def _wake_toggle(self, enabled):
        self._voice.set_wake_word(enabled)
        if enabled:
            self.ui.write_log("VOICE: Say 'Hey Jarvis', then wait for the command prompt.")

    def _wake_manual(self):
        self._voice.toggle_wake_pause()

    def _wake_state(self):
        return {"ready": wake_word_ready(), **self._voice.wake_state()}

    def interrupt(self):
        """Stop queued/current speech without touching Qt widgets from the audio thread."""
        try:
            self._voice.stop()
            self.ui.write_log("SYS: Speech interrupted.")
        except Exception as exc:
            self.ui.write_log("SYS: Speech interrupt failed: " + str(exc))

    def shutdown(self):
        """Release background services cleanly when the Qt window closes."""
        if self._reminder_stop.is_set():
            return
        self._reminder_stop.set()
        self._topics_changed.set()
        self._ai_cancel.set()
        self._memory_worker.shutdown(wait=False, cancel_futures=True)
        try:
            if self._global_control_hotkeys is not None:
                self._global_control_hotkeys.close()
            self.app_control.cancel_pending()
            if self._windows_tools is not None:
                self._windows_tools.cancel()
            self._watch_timer.stop()
            if self.tray:
                self.tray.hide()
            self._voice.close()
            self.remote.stop()
        except Exception as exc:
            print("[JARVIS] Shutdown warning:", exc)

    def _remote_status(self):
        permissions = self.app_control.permissions
        weather = self.ui._win._dashboard.weather_snapshot()
        return {**system_metrics(), "commands_paused": self._commands_paused, **self._voice.remote_status(), "weather": weather,
                "capabilities": {"apps": permissions.has("app_list"), "launch": permissions.has("app_launch"),
                                 "windows": permissions.has("window_control"), "audio": permissions.has("system_settings"),
                                 "lock": permissions.has("system_power")}}

    def _remote_window_action(self, identifier, action, *, confirmed=False):
        if self._commands_paused:
            return False, "Desktop commands are paused. Resume them before controlling apps."
        return self.app_control.app_window_action(identifier, action, confirmed=confirmed)

    def _remote_command(self, command):
        normalized = command.strip().lower()
        if normalized in ("status", "pc status"):
            return json.dumps(self._remote_status(), ensure_ascii=False)
        if normalized in {"dashboard", "briefing", "mute assistant", "unmute assistant"} or control_action(normalized):
            self._voice_relay.remote_action_requested.emit(normalized)
            return "Action requested on the desktop."
        if self._commands_paused:
            return "Desktop commands are paused. Resume them before requesting an action."
        if normalized in ("lock", "lock screen", "pc lock"):
            if not self.app_control.permissions.has("system_power"):
                return "System power permission is disabled."
            return lock_screen()[1]
        if normalized.startswith("pc volume "):
            return self.pc_operator.volume(normalized.rsplit(" ", 1)[1])
        if normalized.startswith("launch "):
            return self.app_control.open_known_app(normalized[7:].strip())[1]
        return "Remote command rejected."

    def _remote_action_on_ui(self, command):
        if command in {"dashboard", "briefing"}:
            if self.tray:
                self.tray.show_window()
            else:
                self.ui._win.showNormal()
                self.ui._win.activateWindow()
            if command == "briefing":
                self.handle_command("briefing")
        elif command in {"mute assistant", "unmute assistant"}:
            self.ui._win._set_muted(command == "mute assistant")
        elif action := control_action(command):
            self._apply_command_control(action)

    @staticmethod
    def _remote_port():
        value = int(os.getenv("JARVIS_REMOTE_PORT", "8765"))
        if not 1024 <= value <= 65535:
            raise ValueError("JARVIS_REMOTE_PORT must be between 1024 and 65535.")
        return value

    def _refresh_private_vpn(self):
        if not self._network_discovery.acquire(blocking=False):
            return

        def discover():
            try:
                self._remote_vpn = discover_private_vpn(self._remote_port())
            except (OSError, ValueError):
                self._remote_vpn = PrivateVpn()
            finally:
                self._network_discovery.release()

        threading.Thread(target=discover, daemon=True, name="JarvisVPNDiscovery").start()

    def _test_remote_url(self):
        base, instance = self._remote_public_base, self.remote.probe_id
        if not base or not instance:
            return
        if urllib.parse.urlsplit(base).hostname == "127.0.0.1":
            self.ui.set_phone_probe("This preview is reachable from the JARVIS PC. Set up a private phone route to get a QR code.")
            return

        def check():
            result = probe_companion(base, instance)
            if self.remote.probe_id == instance:
                self.ui.set_phone_probe(result)

        threading.Thread(target=check, daemon=True, name="JarvisPhoneLinkCheck").start()

    def _remote_overlay_request(self, *, rotate=False):
        """Publish a QR for a reachable private endpoint or label the session PC-only."""
        from ipaddress import ip_address
        from PyQt6.QtWidgets import QMessageBox

        try:
            if self.remote.running:
                token = self.remote.rotate() if rotate else self.remote.token
            else:
                self._refresh_private_vpn()
                settings = get_preferences()
                port = self._remote_port()
                mode = settings.get("remote_transport") or "auto"
                manual = os.getenv("JARVIS_REMOTE_HTTPS_URL", "").strip() or settings.get("remote_https_url", "")
                relay = relay_origin(manual) if manual else self._remote_vpn.https_origin
                cert = os.getenv("JARVIS_TLS_CERT", "").strip()
                key = os.getenv("JARVIS_TLS_KEY", "").strip()
                vpn = self._remote_vpn.address
                options = {"port": port}
                public = ""
                warning = ""
                if manual and not relay and mode in {"auto", "relay"}:
                    warning = "The private phone URL is invalid. Enter the HTTPS address from your relay in Desktop & Branding."
                if relay and mode in {"auto", "relay"}:
                    public, options["proxied"] = relay, True
                elif vpn and mode in {"auto", "vpn"}:
                    public = f"http://{vpn}:{port}/"
                    options["vpn_address"] = vpn
                elif cert and key and mode in {"auto", "lan"}:
                    host = os.getenv("JARVIS_LAN_HOST", "").strip()
                    if not host:
                        host = lan_ipv4()
                    try:
                        address = ip_address(host.strip("[]"))
                    except ValueError:
                        if host.casefold() == "localhost" or not re.fullmatch(r"[A-Za-z0-9.-]{1,253}", host):
                            raise ValueError("JARVIS_LAN_HOST must match the certificate hostname.")
                    else:
                        if address.is_loopback or address.is_unspecified:
                            raise ValueError("JARVIS_LAN_HOST must be an address the phone can reach.")
                        host = f"[{address}]" if address.version == 6 else str(address)
                    public = f"https://{host}:{port}/"
                    options.update(allow_lan=True, certfile=cert, keyfile=key)
                elif mode in {"auto", "direct"}:
                    interface = discover_local_network(os.getenv("JARVIS_LOCAL_IP", "").strip())
                    if interface:
                        public = f"http://{interface.ip}:{port}/"
                        options["local_network"] = interface
                    elif mode == "direct":
                        warning = "No active private IPv4 address found. Connect this PC to your Wi-Fi or Ethernet network."
                elif mode == "vpn":
                    warning = "No connected Tailscale adapter detected. Join the same private network on both devices and reopen Remote Access."
                elif mode == "relay" and not warning:
                    warning = "Enter a private HTTPS address or configure Tailscale Serve for the selected local port."
                elif mode == "lan":
                    warning = "Direct Wi-Fi requires JARVIS_TLS_CERT and JARVIS_TLS_KEY in your .env file."

                if public:
                    if options.get("local_network"):
                        description = ("Connect your phone to the same trusted Wi-Fi. This direct link uses unencrypted HTTP. "
                                       "File sharing requires private VPN or HTTPS. Allow Python on the Windows Private network if prompted.")
                    elif options.get("vpn_address"):
                        description = ("This address works only on your authorized Tailscale VPN. "
                                       "The browser uses HTTP inside the encrypted private network.")
                    else:
                        description = "Use this address on your approved private network."
                    answer = QMessageBox.question(
                        self.ui._win, "Start private phone access",
                        f"{public}\n\n{description}\n\n"
                        "Paired devices can view status, control JARVIS, and launch permitted apps. "
                        "Allow pairing for 10 minutes?",
                        QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                        QMessageBox.StandardButton.No,
                    )
                    if answer != QMessageBox.StandardButton.Yes:
                        public, options = "", {"port": 0}
                        warning = "Private access was declined. This address is for the JARVIS PC only."
                else:
                    options["port"] = 0
                try:
                    token = self.remote.start(**options)
                except (OSError, ValueError) as exc:
                    if not public:
                        raise
                    public = ""
                    label = "Port is busy or the network address is unavailable."
                    if options.get("allow_lan"):
                        label = "Check the TLS certificate, private key, and Windows network port."
                    warning = f"Could not start this phone route ({type(exc).__name__}). {label}"
                    token = self.remote.start(port=0)
                self._remote_public_base = public or f"http://127.0.0.1:{self.remote.port}/"
                self._remote_warning = warning or ("" if public else
                    "PC-only preview. Connect both devices to the same trusted Wi-Fi or private VPN. "
                    "Stop this session and reopen Remote Access after setup.")
            if not token:
                return None
            base = self._remote_public_base or f"http://127.0.0.1:{self.remote.port}/"
            auto = "" if urllib.parse.urlsplit(base).hostname == "127.0.0.1" else base + "#pair=" + urllib.parse.quote(token)
            if self._remote_warning:
                self.ui.write_log("REMOTE: " + self._remote_warning)
            return base, token, auto, base, self._remote_warning, self.remote.token_expires_at, not self.remote.local_direct
        except (OSError, ValueError) as exc:
            self.ui.write_log("REMOTE: Could not start the companion — " + str(exc))
            return None

    def _context(self, query="", conversation=None):
        rows = list(reversed(self.store.search_history("", limit=20, conversation=conversation)))
        context = []
        for row in rows:
            speaker = str(row.get("speaker", "")).upper()
            role = "user" if speaker in {"BOSS", "USER", "YOU"} else "assistant"
            content = str(row.get("content", "")).strip()
            if content:
                context.append({"role": role, "content": content[:3000]})
        # Add foreground context only when the user explicitly asks about the
        # current/active window. Titles are not continuously collected.
        query_l = str(query or "").casefold()
        if any(term in query_l for term in ("this window", "current window", "active window", "foreground window", "what am i working on", "what is open on my screen")):
            try:
                from features.desktop_context import format_foreground_context
                context.append({"role": "system", "content": format_foreground_context()})
            except Exception:
                pass
        # Current prompt is stored before routing; generate_response appends it separately.
        if context and context[-1].get("role") == "user":
            context.pop()
        saved = self.store.memory_prompt(query)
        # Add the selected local project as context, without indexing or uploading its files.
        try:
            feature_hub = getattr(self, "_feature_hub", None)
            if feature_hub:
                project_data = feature_hub._projects()
                active_project = project_data.get("active", "")
                project_path = project_data.get("projects", {}).get(active_project, "")
                if active_project and project_path:
                    saved += f"\nActive project context: {active_project} ({project_path})"
                    evidence=feature_hub.relevant_context(query)
                    if evidence:
                        saved += "\nRelevant indexed project excerpts (cite the [Source: path:line] marker when using them):\n"+evidence
        except Exception:
            pass
        return context[-16:], saved

    def _remember_history(self, speaker, text, conversation="legacy"):
        try:
            self.store.save_message(speaker, str(text)[:12000], conversation=conversation)
        except Exception:
            pass

    def _log_answer(self, answer, provider=""):
        self.ui.write_log(f"JARVIS: {answer}")
        if provider:
            self.ui.write_log(f"SYS: Response provider: {provider}")
        try:
            if not self.ui.muted:
                self._voice.speak(answer)
        except Exception:
            pass

    def _local_command(self, text, *, interpret=True):
        raw = text.strip()
        if recall.is_memory_request(raw):
            return recall.command(self.store, raw)
        if whatsapp := self.app_control.whatsapp_request(raw):
            return self.app_control.run_whatsapp(whatsapp)
        followup = parse_app_followup(raw)
        if followup:
            if followup.web:
                return self._open_target(followup.target, followup.query)
            return self.app_control.perform_app_followup(followup)
        if is_compound_app_request(raw):
            return "Send one app action at a time, or ask to open an app and prepare an in-app search or draft."
        if interpret:
            raw = normalize_natural_command(raw) or raw
        p = raw.casefold()
        if p == "weather forecast":
            self.ui._win._dashboard._open_forecast()
            return "Opened the weather forecast."
        if p.startswith("project open "):
            from PyQt6.QtCore import QUrl
            from PyQt6.QtGui import QDesktopServices
            project = raw[len("project open "):].strip()
            projects = self._feature_hub._projects()
            name = projects.get("active") if project.casefold() == "active" else next(
                (name for name in projects["projects"] if name.casefold() == project.casefold()), "")
            directory = projects["projects"].get(name)
            if not directory or not Path(directory).is_dir():
                return "Project folder unavailable. Register it under Projects first."
            if QDesktopServices.openUrl(QUrl.fromLocalFile(directory)):
                return f"Handed off the {name} project folder to File Explorer."
            return "Windows could not open the project folder."
        if p in {"undo","undo last","undo last action"}:
            from core.undo import undo_last
            return undo_last()
        if p in {"undo history","undo list"}:
            from core.undo import history
            items=history()
            return "\n".join(f"{i+1}. {label}" for i,label in enumerate(items)) or "No reversible actions in this session."
        if p in {"voice sensitivity", "voice sensitivity status"}:
            from memory.config_manager import get_mic_sensitivity
            return "Microphone sensitivity: "+get_mic_sensitivity()+". Set low, normal or high with 'voice sensitivity <level>'."
        match=re.fullmatch(r"voice sensitivity (low|normal|high)",p)
        if match:
            from memory.config_manager import save_mic_sensitivity
            save_mic_sensitivity(match.group(1))
            return f"Microphone sensitivity set to {match.group(1)}."
        try:
            from features.hub import FeatureHub
            if not hasattr(self, "_feature_hub"):
                self._feature_hub = FeatureHub(ROOT, bridge=self)
            feature_result = self._feature_hub.dispatch(raw)
            if feature_result is not None:
                return feature_result
        except Exception as feature_error:
            self.ui.write_log(f"FEATURES: {type(feature_error).__name__}: {feature_error}")
        device_response = self.device_hub.dispatch(raw)
        if device_response is not None:
            return device_response
        app_control_response = self.app_control.handle_command(raw)
        if app_control_response is not None:
            return app_control_response
        pc_response = self.pc_operator.dispatch(raw)
        if pc_response is not None:
            return pc_response
        if p in {"help", "commands", "what can you do"}:
            return ("Ask JARVIS in your own words. Here are some examples.\n"
                    "• Could you open Visual Studio Code?\n"
                    "• Is Chrome already open?\n"
                    "• Bring Notepad to the front.\n"
                    "• Close the Calculator app.\n"
                    "• Open WhatsApp and find contact Alex and draft message “I'm on my way”.\n"
                    "• Show open apps or check my computer.\n"
                    "• Show me the weather or read my daily briefing.\n"
                    "• Watch news about space exploration, list monitored topics, or show topic alerts.\n"
                    "• Add a task to prepare tomorrow's demo.\n"
                    "• Recall memory about my project or save session summary followed by a note.\n"
                    "• Check my API keys or open remote access.\n\n"
                    "You can also ask questions. Use the dashboard to browse available controls and permissions.")
        if p in {"api keys", "api providers"}:
            rows = []
            for provider in ("groq", "gemini"):
                count = len(get_api_keys(provider))
                rows.append(f"{provider.title()}: {count} configured key(s)")
            return "\n".join(rows) + "\nUse 'api status' to check each key live; key values stay hidden."
        if p in {"memory auto", "memory auto status"}:
            return auto_memory_status()
        if p in {"memory auto on", "memory auto enable", "enable memory auto"}:
            set_auto_memory(True)
            return auto_memory_status()
        if p in {"memory auto off", "memory auto disable", "disable memory auto"}:
            set_auto_memory(False)
            return auto_memory_status()
        if p in {"time", "what time is it"}:
            return "Local time: " + dt.datetime.now().astimezone().strftime("%I:%M:%S %p")
        if p in {"date", "what is the date", "what's the date"}:
            return "Today is " + dt.datetime.now().astimezone().strftime("%A, %d %B %Y")
        if p in {"pc foreground", "active window", "foreground window"}:
            from features.desktop_context import format_foreground_context
            return format_foreground_context()
        if p in {"system info", "pc status", "computer status", "system status"}:
            return "\n".join(f"{k.replace('_',' ').title()}: {v}" for k, v in system_metrics().items())
        if p in {"pc lock", "lock pc", "lock screen", "lock computer"}:
            return lock_screen()[1]
        if p in {"pc mute", "toggle mute", "mute volume"}:
            return toggle_mute()[1]
        if p in {"pc screenshot", "take screenshot", "screenshot"}:
            return take_screenshot()[1]
        if p in {"remote server stop", "stop remote server"}:
            self.remote.stop()
            return "Authenticated remote API stopped; access token discarded."
        if p in {"remote server start", "start remote server"}:
            self.ui._win._open_remote()
            return "Open the companion from the desktop pairing panel. The pairing key is shown in that panel."
        if p == "memories" or p.startswith("memories "):
            query = raw[8:].strip() if len(raw) > 8 else ""
            rows = self.store.list_memories(query, limit=30)
            return "\n".join(f"#{m['id']} · {m['content']}" for m in rows) or "No saved memories found."
        match = re.fullmatch(r"forget memory (\d+)", p)
        if match:
            return "Memory deleted." if self.store.forget_memory(int(match.group(1))) else "Memory ID not found."
        if p == "history" or p.startswith("history "):
            query = raw[7:].strip() if len(raw) > 7 else ""
            rows = self.store.search_history(query, limit=25)
            return "\n".join(f"{r['speaker']}: {r['content'][:260]}" for r in reversed(rows)) or "No matching history."
        if p == "list reminders" or p == "reminders":
            rows = self.store.list_reminders()
            return "\n".join(f"#{r['id']} · {r['due_at']} · {r['message']} ({r['recurrence']})" for r in rows) or "No active reminders."
        match = re.fullmatch(r"snooze reminder (\d+) for (\d+) minutes?", p)
        if match:
            try:
                ok = self.store.snooze_reminder(int(match.group(1)), int(match.group(2)))
            except ValueError as exc:
                return str(exc)
            return "Reminder snoozed." if ok else "Reminder ID not found."
        if p.startswith("cancel reminder "):
            try: rid = int(p.rsplit(" ", 1)[1])
            except ValueError: return "Use: cancel reminder <id>"
            return "Reminder deleted." if self.store.delete_reminder(rid) else "Reminder ID not found."
        if p.startswith("remind me "):
            parsed = parse_reminder_command(raw)
            if not parsed:
                return "Use: remind me in 10 minutes to stretch, or remind me daily to review."
            message, due_at, recurrence = parsed
            rid = self.store.add_reminder(message, due_at, recurrence)
            return f"Reminder #{rid} saved for {due_at.astimezone().strftime('%Y-%m-%d %I:%M %p')} ({recurrence})."
        if p == "developer diagnostics":
            return developer_diagnostics()
        if p == "workflows":
            rows = self.store.list_workflows()
            return "\n".join(f"{w['name']}: {'; '.join(w['steps'])}" for w in rows) or "No saved workflows."
        match = re.fullmatch(r"save workflow ([^:]+):\s*(.+)", raw, flags=re.I | re.S)
        if match:
            name, steps_text = match.groups()
            steps = [s.strip() for s in steps_text.split(";") if s.strip()]
            self.store.save_workflow(name, steps)
            return f"Workflow '{name.strip()}' saved with {len(steps)} steps."
        match = re.fullmatch(r"run workflow (.+)", raw, flags=re.I)
        if match:
            workflow = self.store.get_workflow(match.group(1))
            if not workflow: return "Workflow not found."
            output = []
            for step in workflow["steps"]:
                output.append(self._local_command(step) or "Done.")
            return "\n".join(output)
        if p.startswith(("open ", "launch ")):
            verb, _, payload = raw.partition(" ")
            target, query = parse_open_payload(payload)
            return self._open_target(target, query, allow_site=verb.casefold() == "open")
        if p.startswith("search "):
            return web_search(raw[7:].strip()) if web_search else "Search helper unavailable."
        if p.startswith("calculate "):
            return safe_calculate(raw[10:].strip())
        return None

    def _open_target(self, target, query=None, *, allow_site=True):
        if not target:
            return "Tell JARVIS which app or site to open."
        from core.windows_settings import settings_target
        page = settings_target("open " + target) if not query else None
        if page is not None:
            return self.pc_operator.settings(page)
        site_url = safe_website_url(target, query) if allow_site else None
        if site_url:
            if not webbrowser.open(site_url):
                return f"The browser could not open {target}."
            return f"Opening {target}" + (f" and searching for '{query}'." if query else ".")
        if not self.app_control.permissions.has("app_launch"):
            return "App-launch permission is disabled. Enable Launch installed apps in JARVIS permissions."
        worked, detail = self.app_control.open_known_app(target, search_query=query)
        if worked and is_web_browser(target):
            self._last_browser = target
        return detail

    def _next_task(self):
        self._request_index += 1
        return f"request-{self._request_index}"

    def _report_started(self, title, detail):
        key = self._next_task()
        self.ui.task_event(key, title, "running", detail)
        return key

    def _broadcast_weather(self, text):
        key = self._report_started("Weather broadcast", "Preparing the forecast for playback.")
        if not self.ui.muted:
            self._voice.speak(text)
        note = "Microphone and speech are muted." if self.ui.muted else "Forecast queued for speech."
        self.ui.task_event(key, "Weather broadcast", "complete", f"{text}\n\n{note}")

    def _dispatch_plan_step(self, step, weather):
        if step.kind in {"app", "search"}:
            query = step.extra if step.kind == "search" else None
            from core.windows_settings import settings_target
            page = settings_target("open " + step.value) if step.kind == "app" else None
            if page is not None:
                worked, detail = self.pc_operator.open_settings(page)
                return Result("requested" if worked else "failed", detail)
            url = safe_website_url(step.value, query)
            if url:
                return (Result("requested", "The browser accepted the address.") if webbrowser.open(url)
                        else Result("failed", "The browser could not open the address."))
            worked, detail = self.app_control.open_known_app(step.value, search_query=query)
            return Result("requested" if worked else "failed", detail)
        if step.kind == "volume":
            from actions.computer_settings import volume_get, volume_set
            if not self.app_control.permissions.has("system_settings"):
                return Result("failed", "Enable System Settings permission to adjust volume.")
            volume_set(int(step.value))
            actual = volume_get()
            return Result("verified" if abs(actual - int(step.value)) <= 1 else "failed",
                          f"Windows reports {actual}% speaker volume.")
        if step.kind == "system":
            return Result("reported", "\n".join(f"{key.replace('_', ' ').title()}: {value}" for key, value in system_metrics().items()))
        return (Result("reported", weather) if weather else
                Result("failed", "Weather data is unavailable. Check the Weather panel for setup or connection details."))

    def _run_plan(self, steps, request, voice_turn, generation, cancel, weather):
        def ready():
            while self._commands_paused and not cancel.is_set():
                cancel.wait(.1)
            return not cancel.is_set()

        state, results = run_plan(steps, lambda step: self._dispatch_plan_step(step, weather), cancel.is_set, ready,
                                  lambda n, total: self.ui.task_event(request, "Desktop task", "running", f"Step {n} of {total}"))
        result_browser = next((step.value for step, result in reversed(results)
                               if step.kind in {"app", "search"} and is_web_browser(step.value)
                               and result.status == "requested"), "")
        self._voice_relay.plan_finished.emit(request, state, render_plan_report(state, results, len(steps)),
                                             voice_turn, generation, result_browser)

    def _finish_plan(self, request, state, report, voice_turn, generation, browser):
        if request != self._active_plan:
            return
        self._active_plan = ""
        self.ui.task_event(request, "Desktop task", state, report)
        if generation != self._command_generation:
            return
        if browser:
            self._last_browser = browser
        chat = self.ui._win.chat_workspace
        conversation = self._plan_conversation
        self._remember_history("JARVIS", report, conversation)
        chat.refresh_sessions()
        chat.reload()
        self.ui.write_log(report.splitlines()[0])
        if not self._commands_paused and not self.ui.muted:
            summary = [report.splitlines()[0]]
            summary.extend(line.lstrip("• ").replace(" · ", ", ") + "." for line in report.splitlines() if line.startswith("• "))
            self._voice.speak(" ".join(summary))
        self.ui.set_state("THINKING" if self._ai_pending else "LISTENING")
        if voice_turn:
            self._voice.finish_review()

    def _screen_read_worker(self, key, voice_turn, generation, cancel):
        try:
            ok, report = self._feature_hub.read_current_screen()
        except Exception as error:
            ok, report = False, f"The OCR runtime could not read the screen ({type(error).__name__})."
        if cancel.is_set():
            ok, report = False, "Screen reading cancelled."
        self._voice_relay.local_report_finished.emit(key, "Screen reading", "complete" if ok else "failed", report,
                                                     voice_turn, generation)

    def _run_memory_request(self, key, body, prompt, conversation, voice_turn, generation, cancel):
        if cancel.is_set():
            state, report = "cancelled", "Memory request cancelled."
        else:
            try:
                self._remember_history("BOSS", prompt, conversation)
                report = recall.command(self.store, body)
                state = "complete"
                self._remember_history("JARVIS", report, conversation)
            except (ValueError, OSError, sqlite3.DatabaseError) as exc:
                state, report = "failed", f"Memory request failed ({type(exc).__name__})."
        if not self._reminder_stop.is_set():
            self._voice_relay.local_report_finished.emit(key, "Saved memory", state, report, voice_turn, generation)

    def _finish_local_report(self, key, title, state, report, voice_turn, generation):
        current = generation == self._command_generation
        self.ui.task_event(key, title, state if current else "cancelled", report if current else "Task cancelled.")
        if current:
            if title == "Saved memory":
                self.ui._win.chat_workspace.refresh_sessions()
                self.ui._win.chat_workspace.reload()
            self.ui.show_content(title, report)
            if voice_turn:
                if state == "complete":
                    self._voice.speak(report[:1800])
                self._voice.finish_review()
            self.ui.set_state("LISTENING")

    def _windows_tools_command(self, body):
        from core.windows_settings import setting_switch
        raw = body.strip()
        command = raw.casefold().rstrip(" .!?")
        aliases = {
            "windows tools": "input", "open windows tools": "input",
            "task manager": "processes", "open task manager": "processes", "list processes": "processes",
            "show background apps": "processes", "list background apps": "processes",
            "show background processes": "processes", "list background processes": "processes",
            "windows settings catalog": "settings", "list windows settings": "settings",
            "show windows settings pages": "settings",
            "manage jarvis tools": "tools", "tool settings": "tools",
            "device manager": "hardware", "open device manager": "hardware", "list hardware devices": "hardware",
            "internet speed": "network", "check internet speed": "network", "check my internet speed": "network",
            "open on-screen keyboard": "input", "open on screen keyboard": "input", "pc keyboard show": "input",
        }
        match = re.fullmatch(r"pc tools(?: (input|processes|hardware|clock|network|settings|tools))?", command)
        switch = setting_switch(raw)
        inspect_switches = re.fullmatch(r"(?:show|list|read) (?:the )?(?:windows )?(?:settings )?switches (?:in|on|for) (.+)", raw, re.I)
        process = re.fullmatch(r"(end|terminate|suspend|pause|resume)\s+(?:(?:the|background)\s+)*(?:process|pid)\s+(?:pid\s+)?(.+)", raw, re.I)
        clock = re.fullmatch(r"(?:pc clock set|set (?:the )?(?:windows |system )?clock to)\s+(.+)", raw, re.I)
        typing = re.fullmatch(r"(?:pc keyboard background|type in background)\s+([^|]+)\|\s*(.+)", raw, re.I)
        page = (match[1] or "input") if match else aliases.get(command)
        if clock:
            page = "clock"
        if typing:
            page = "input"
        if switch or inspect_switches:
            page = "settings"
        if process:
            page = "processes"
        if page is None:
            return None
        if self._windows_tools is None:
            from windows_tools_dialog import WindowsToolsDialog
            self._windows_tools = WindowsToolsDialog(self.ui._win, self.app_control, self.pc_operator,
                                                      self._report_started, self.ui.task_event,
                                                      lambda: self._commands_paused)
        panel = self._windows_tools
        panel.open_page(page, load_inventory=not (process or "background" in command))
        if process:
            action = {"terminate": "End", "pause": "Suspend"}.get(process[1].lower(), process[1].title())
            return panel.request_process(action, process[2].strip())
        if switch:
            return panel.change_switch(*switch)
        if inspect_switches:
            return panel.read_switches(inspect_switches[1].strip())
        if page == "processes" and "background" in command:
            return panel.show_processes("Background")
        if clock:
            from core.windows_tools import parse_clock
            try:
                return panel.change_clock(parse_clock(clock[1]))
            except ValueError as error:
                return panel._status(str(error))
        if typing:
            title, _, field = typing[1].partition("::")
            return panel.type_background(title.strip().strip('"'), field, typing[2])
        if match:
            return f"Opened Windows Tools · {page.title()}."
        if page == "network":
            return panel.test_network()
        if page == "input" and "keyboard" in command:
            return panel.open_keyboard()
        return f"Opened Windows Tools · {page.title()}."

    def handle_command(self, text, *, voice_turn=False):
        """Route local actions on the Qt thread; keep network AI calls off it."""
        prompt = str(text or "").strip()
        if not prompt:
            return
        assistant = self.ui._win._assistant_name
        body = request_body(prompt, assistant)
        # Match the assistant name before wake-prefix stripping can turn this into a PC power command.
        name = rf"(?:jarvis|{re.escape(assistant)})"
        phrase = prompt.casefold().strip(" .!?")
        if (body.casefold().strip(" .!?") in {"shutdown", "shut down"}
                or re.fullmatch(rf"(?:hey\s+)?{name}[, :]+(?:shutdown|shut down|quit|exit)", phrase, re.I)
                or re.fullmatch(rf"(?:shutdown|shut down|quit|exit|close)\s+{name}", body, re.I)):
            if self.app_control._confirm("Quit JARVIS", "Close the assistant and stop its microphone and background tasks?"):
                from PyQt6.QtCore import QTimer
                QTimer.singleShot(0, QApplication.instance().quit)
            return False
        if (re.fullmatch(rf"(?:hey\s+)?{name}[, :]+(?:on|off|standby)", phrase, re.I)
                or re.fullmatch(rf"(?:turn|switch)\s+{name}\s+(?:on|off)", body, re.I)
                or re.fullmatch(rf"(?:turn|switch)\s+(?:on|off)\s+{name}", body, re.I)):
            enabled = "on" in re.findall(r"\w+", phrase)
            self._apply_command_control("resume" if enabled else "pause")
            if enabled:
                self._remote_action_on_ui("dashboard")
            return False
        memory_request = recall.is_memory_request(body)
        topic_request = background_monitor.parse_command(body)
        routed = None if memory_request or topic_request else normalize_natural_command(prompt, assistant=assistant)
        if action := control_action(routed or body):
            self._apply_command_control(action)
            return False
        console_command = (routed or body).casefold().strip(" .!?")
        if console_command in {"show task console", "task console"}:
            self.ui._win._open_task_console()
            return False
        if console_command in {"toggle task console", "task console on", "task console off", "hide task console"}:
            enabled = (not self.ui._win._dashboard.preferences.task_console
                       if console_command == "toggle task console" else console_command == "task console on")
            self._log_answer(self.ui._win._set_task_console_auto(enabled))
            return False
        if self._commands_paused:
            self.ui.write_log("SYS: Commands are paused. Ask JARVIS to resume.")
            return False
        if topic_request:
            try:
                reply = self._topic_command(topic_request)
            except (OSError, sqlite3.DatabaseError) as exc:
                reply = f"Could not access the local topic monitor ({type(exc).__name__})."
            self.ui.show_content("Topic news", reply)
            if voice_turn and not self.ui.muted:
                self._voice.speak(reply[:1800])
            return False
        if memory_request:
            key = self._report_started("Saved memory", "Checking local memory.")
            self.ui.set_state("EXECUTING")
            conversation = self.ui._win.chat_workspace.current
            self._memory_worker.submit(self._run_memory_request, key, body, prompt, conversation,
                                       voice_turn, self._command_generation, self._ai_cancel)
            return True
        if re.match(r"^visual\s+(?:help|windows|inspect|preview|run)(?:\s|$)", body, re.I):
            navigator = getattr(self, "visual_navigator", None)
            if navigator is not None:
                report = navigator.dispatch(body, self._ai_cancel)
                if report is not None:
                    self._log_answer(report)
                    return False
        from features.desktop_files import parse_file_request
        file_request = parse_file_request(body)
        if file_request is not None:
            dashboard = self.ui._win._dashboard
            dashboard.go("files")
            generation = self._command_generation
            def speak_result(report):
                if generation == self._command_generation and not self.ui.muted and not self._commands_paused:
                    self._voice.speak(report)
            self._log_answer(dashboard.drive_browser.run_request(file_request, speak_result if voice_turn else None))
            return False
        whatsapp = self.app_control.whatsapp_request(body)
        if whatsapp and whatsapp.action in {"send", "send_selected", "save_contact"}:
            self._log_answer(self.app_control.run_whatsapp(whatsapp))
            return False
        if windows_tool := self._windows_tools_command(body):
            self.ui.write_log("WINDOWS: " + windows_tool)
            return False
        generation = self._command_generation
        command = (routed or body).casefold().rstrip("?.!").strip()
        if command in {"read my screen", "read the screen", "read what is on my screen", "read this error message",
                       "read what's on my screen", "vision read screen"}:
            key = self._report_started("Screen reading", "Reading visible text locally.")
            self.ui.set_state("EXECUTING")
            threading.Thread(target=self._screen_read_worker, args=(key, voice_turn, generation, self._ai_cancel),
                             daemon=True, name="JarvisScreenReading").start()
            return True
        if command in {"broadcast weather", "broadcast the weather", "read the weather"}:
            report = self.ui._win._dashboard.weather_snapshot()
            if not report:
                self.ui._win._dashboard._open_forecast()
                key = self._next_task()
                self.ui.task_event(key, "Weather broadcast", "failed", "No observations are available. Check Weather settings.")
            else:
                self._broadcast_weather(f"Weather for {report['city']}. {report['temperature']:.0f} degrees Celsius. {report['condition']}.")
            return False
        if command in API_STATUS_COMMANDS:
            if not self._api_check_lock.acquire(blocking=False):
                self.ui.write_log("SYS: API key health check is already running.")
                return False
            self.ui.set_state("THINKING")
            key = self._report_started("API key health", "Testing the configured provider keys.")
            threading.Thread(target=self._api_report, args=(voice_turn, generation, key), daemon=True,
                             name="JarvisApiCheck").start()
            return True
        if command in CALENDAR_COMMANDS:
            day = dt.date.today() + dt.timedelta(days=command.endswith("tomorrow"))
            self.ui.set_state("THINKING")
            key = self._report_started("Daily briefing" if CALENDAR_COMMANDS[command] else "Calendar", "Reading local calendar data.")
            threading.Thread(target=self._calendar_report,
                             args=(day, CALENDAR_COMMANDS[command], voice_turn, generation, key), daemon=True,
                             name="JarvisCalendarReport").start()
            return True
        if command.startswith("workflow studio run "):
            self.ui.set_state("EXECUTING")
            name = (routed or body)[len("workflow studio run "):].strip()
            key = self._report_started(f"Workflow · {name}", "Running the saved workflow.")
            threading.Thread(target=self._run_manual_workflow,
                             args=(name, voice_turn, generation, self._ai_cancel, key), daemon=True,
                             name="JarvisWorkflow").start()
            return True
        if command in {"remote devices", "paired devices"}:
            key = self._report_started("Remote devices", "Reading paired browsers.")
            devices = self.remote.devices()
            overview = f"{sum(device['online'] for device in devices)} online · {len(devices)} paired"
            rows = [f"{device['label']} · {device['platform']} · {device['address']}"
                    for device in devices]
            report = "\n".join([overview, *rows])
            self.ui.show_content("Remote devices", report)
            self.ui.task_event(key, "Remote devices", "complete", report)
            return False
        chat = self.ui._win.chat_workspace
        conversation = chat.current
        self._remember_history("BOSS", prompt, conversation)
        chat.reload()
        try:
            learned = learn_from_message(self.store, prompt)
            if learned:
                self.ui.write_log("MEMORY: " + learned)
        except Exception as memory_error:
            self.ui.write_log(f"MEMORY: automatic learning skipped ({type(memory_error).__name__}).")
        self.ui.set_state("EXECUTING")
        async_started = False
        request = self._next_task()
        task_state = "complete"
        try:
            try:
                steps = () if whatsapp else plan_request(body, browser=self._last_browser)
            except ValueError as error:
                steps = ()
                local = str(error)
                task_state = "failed"
            else:
                local = None
            if steps:
                if self._active_plan:
                    local = "A desktop task is already in progress. Use Stop to cancel it."
                    task_state = "failed"
                else:
                    self._active_plan = request
                    self._plan_conversation = conversation
                    report = self.ui._win._dashboard.weather_snapshot()
                    weather = (f"{report['city']} · {report['temperature']:.0f} °C · {report['condition']}"
                               if report else "")
                    self.ui.task_event(request, "Desktop task", "running", "Preparing the requested steps.")
                    threading.Thread(target=self._run_plan, args=(steps, request, voice_turn, generation,
                                                                 self._ai_cancel, weather), daemon=True,
                                     name="JarvisDesktopTask").start()
                    async_started = True
                    return True
            # Local PC actions may show dialogs or create Qt widgets, so run them
            # on the GUI thread. Provider/network calls are dispatched separately.
            if local is None:
                self.ui.task_event(request, "Request", "running", "Checking supported desktop actions.")
                if whatsapp:
                    local = self.app_control.run_whatsapp(whatsapp)
                elif self._last_browser and routed and routed.startswith("search ") and re.match(r"(?:search for|look up)\b", body, re.I):
                    local = self._open_target(self._last_browser, routed[7:])
                else:
                    local = self._local_command(routed or body or prompt, interpret=False)
            if local is not None:
                try:
                    activity=(routed or prompt).strip().casefold()
                    if activity not in {"activity log","activity","actions history"}:
                        parts=activity.split()
                        category=" ".join(parts[:2]) if parts and parts[0] in {"pc","tasks","remind","cancel","snooze","launch","open","fm","workflow","project","plugins","backup","monitor","remote","security","devices","remember","forget","undo"} else (parts[0] if parts else "assistant")
                        outcome="failed" if any(x in str(local).casefold() for x in ("failed","not found","unavailable","rejected")) else "completed"
                        self.store.record_action(category,outcome)
                except Exception:
                    pass
                self.ui.task_event(request, "Request", task_state, str(local))
                self._remember_history("JARVIS", local, conversation)
                chat.refresh_sessions()
                chat.reload()
                self._log_answer(local)
                return
            self._ai_pending[request] = conversation
            self.ui.set_state("THINKING")
            self.ui.task_event(request, "AI request", "running", "Use Stop to cancel the response.")
            chat.stream(request, conversation, "", True)
            preferences = self.ui._win._dashboard.preferences
            threading.Thread(
                target=self._generate_response_worker,
                args=(prompt, voice_turn, generation, request, conversation, self._ai_cancel,
                      preferences.address, preferences.style, is_suggestion_candidate(prompt, assistant)),
                daemon=True,
                name="JarvisAIResponse",
            ).start()
            async_started = True
        except Exception as exc:
            self.ui.task_event(request, "Request", "failed", f"Request could not finish ({type(exc).__name__}).")
            self.ui.write_log("ERR: " + str(exc))
        finally:
            if not async_started:
                self.ui.set_state("LISTENING")
        return async_started

    def _generate_response_worker(self, prompt, voice_turn, generation, request, conversation, cancel, address, style,
                                  suggest_action=False):
        """Perform provider I/O off-thread and return results through Qt signals."""
        try:
            primary, settings = selected_provider("llm")
            model = settings.get("model") or None
            models = {"primary": primary, "groq_model": model if primary == "groq" else None,
                      "gemini_model": model if primary == "gemini" else None,
                      "openai_model": model if primary == "openai" else None,
                      "ollama_model": model if primary == "ollama" else None}
            if suggest_action and not cancel.is_set():
                deadline = time.monotonic() + 7
                try:
                    decision, _ = generate_response(prompt, **models, timeout=5, temperature=0,
                                                    system_instruction=SYSTEM_INSTRUCTION,
                                                    cancelled=lambda: cancel.is_set() or time.monotonic() >= deadline)
                    suggestion = parse_suggestion(decision, prompt)
                except Exception:
                    suggestion = None
                if cancel.is_set():
                    return
                if suggestion:
                    self._voice_relay.action_suggested.emit(suggestion, voice_turn, generation, request, conversation)
                    return
            context, memories = self._context(prompt, conversation)
            reply_filter = ReplyPrefixFilter(
                lambda text, reset: self._voice_relay.delta_requested.emit(
                    request, conversation, generation, text, reset,
                )
            )
            answer, provider = recall.answer_with_recall(
                generate_response, prompt, lookup=self.store.search_memory, context=context, saved_memories=memories, **models,
                timeout=20,
                address=address, style=style, cancelled=cancel.is_set,
                on_delta=reply_filter.feed,
            )
            if not cancel.is_set():
                self._voice_relay.answer_requested.emit(
                    clean_assistant_reply(str(answer)), str(provider or ""), voice_turn, generation, request, conversation,
                )
        except Exception as exc:
            if not cancel.is_set():
                self._voice_relay.error_requested.emit(
                    f"{type(exc).__name__}: {exc}", voice_turn, generation, request,
                )

    def _run_manual_workflow(self, name, voice_turn, generation, cancel, task_id=""):
        state = "complete"
        try:
            report = self._feature_hub.workflow_run(name, cancelled=cancel.is_set)
        except Exception as exc:
            report = f"Workflow could not finish ({type(exc).__name__})."
            state = "failed"
        if not self._reminder_stop.is_set():
            self._voice_relay.report_requested.emit(
                DesktopReport(f"Workflow · {name}", report, voice_turn, generation=generation, task_id=task_id,
                              state="cancelled" if cancel.is_set() else state)
            )

    def _ai_delta_on_ui(self, request, conversation, generation, text, reset):
        if generation == self._command_generation and request in self._ai_pending and not self._commands_paused:
            self.ui._win.chat_workspace.stream(request, conversation, text, reset)

    def _ignore_or_defer(self, generation, callback, args):
        if generation is not None and generation != self._command_generation:
            return True
        if self._commands_paused:
            self._deferred_work.append((callback, args))
            return True
        return False

    def _review_action_suggestion(self, suggestion, voice_turn, generation, request, conversation):
        args = (suggestion, voice_turn, generation, request, conversation)
        if request not in self._ai_pending or self._ignore_or_defer(generation, self._review_action_suggestion, args):
            return
        approved = self.app_control._confirm("Confirm suggested action", f"{suggestion.preview}?")
        if generation != self._command_generation or request not in self._ai_pending:
            return
        if approved and not self._commands_paused:
            try:
                result = self._local_command(suggestion.command, interpret=False)
            except (OSError, ValueError, RuntimeError):
                result = "Windows could not complete the suggested action."
            answer = result or "The suggested action is unavailable."
        else:
            answer = "The suggested action was cancelled."
        self._ai_answer_on_ui(answer, "", voice_turn, generation, request, conversation)

    def _ai_answer_on_ui(self, answer, provider, voice_turn, generation, request="", conversation="legacy"):
        if self._ignore_or_defer(generation, self._ai_answer_on_ui,
                                 (answer, provider, voice_turn, generation, request, conversation)):
            return
        try:
            self._remember_history("JARVIS", answer, conversation)
            if request:
                self._ai_pending.pop(request, None)
                self.ui.task_event(request, "AI request", "complete", str(answer))
            self.ui._win.chat_workspace.finished(request)
            self._log_answer(str(answer), str(provider or ""))
            self.ui.set_state("THINKING" if self._ai_pending else "LISTENING")
        finally:
            if voice_turn:
                self._voice.finish_review()

    def _ai_error_on_ui(self, message, voice_turn, generation, request=""):
        if self._ignore_or_defer(generation, self._ai_error_on_ui, (message, voice_turn, generation, request)):
            return
        try:
            self.ui.write_log("ERR: " + str(message))
            if request:
                conversation = self._ai_pending.pop(request, "legacy")
                self._remember_history("JARVIS", str(message), conversation)
                self.ui.task_event(request, "AI request", "failed", str(message))
                self.ui._win.chat_workspace.finished(request)
            self.ui.set_state("THINKING" if self._ai_pending else "OFFLINE" if "isn't configured" in message else "ERROR")
        finally:
            if voice_turn:
                self._voice.finish_review()

    def _show_report(self, report: DesktopReport):
        if report.task_id and report.generation is not None and report.generation != self._command_generation:
            self.ui.task_event(report.task_id, report.title, "cancelled", "Task cancelled.")
            return
        if not report.scheduled and self._ignore_or_defer(report.generation, self._show_report, (report,)):
            return
        try:
            if report.task_id or report.scheduled:
                self.ui.task_event(report.task_id or self._next_task(), report.title, report.state, report.text)
            self.ui.show_content(report.title, report.text)
            if report.scheduled and self.tray:
                if report.title == "Topic news":
                    self.tray.notify_topic_news()
                else:
                    self.tray.notify_briefing()
            if report.speak and not self.ui.muted:
                self._voice.speak(report.text, selection=("system-tts", {}))
            if not report.scheduled:
                self.ui.set_state("LISTENING")
        finally:
            if report.voice_turn:
                self._voice.finish_review()

    def _api_report(self, voice_turn, generation, task_id=""):
        state = "complete"
        try:
            text = format_api_status(check_all_api_keys())
        except Exception:
            text = "API key health check could not finish. Check the local API configuration and retry."
            state = "failed"
        finally:
            self._api_check_lock.release()
        if not self._reminder_stop.is_set():
            self._voice_relay.report_requested.emit(DesktopReport("API key health", text, voice_turn, generation=generation,
                                                                 task_id=task_id, state=state))

    def _calendar_report(self, day, include_tasks, voice_turn, generation, task_id=""):
        settings = get_preferences()
        title = "Daily briefing" if include_tasks else "Calendar"
        state = "complete"
        try:
            tasks = self._feature_hub.briefing_tasks(day) if include_tasks else None
            text = render_report(day, calendar_files(settings), tasks)
        except Exception:
            text = "Could not prepare the agenda. Check your calendar files and local settings."
            state = "failed"
        if not self._reminder_stop.is_set():
            self._voice_relay.report_requested.emit(DesktopReport(
                title, text, voice_turn, speak=include_tasks and bool(settings.get("briefing_speak")), generation=generation,
                task_id=task_id, state=state,
            ))

    def _briefing_tick(self):
        now = dt.datetime.now()
        day = now.date()
        if self._last_briefing_day == day:
            return
        settings = get_preferences()
        if not settings.get("brief_enabled") or now.time() < briefing_time(settings.get("briefing_time")):
            return
        if self.store.briefing_already_run(day):
            self._last_briefing_day = day
            return
        text = render_report(day, calendar_files(settings), self._feature_hub.briefing_tasks(day))
        if not self._reminder_stop.is_set() and self.store.claim_daily_briefing(day):
            self._voice_relay.report_requested.emit(DesktopReport(
                "Daily briefing", text, scheduled=True, speak=bool(settings.get("briefing_speak")),
            ))
        self._last_briefing_day = day

    def _topic_command(self, request):
        reply = background_monitor.handle_command(request, self.store)
        if request[0] in {"add", "remove"}:
            self._topics_changed.set()
        return reply

    def _topic_loop(self):
        def log_error(message):
            if not self._reminder_stop.is_set():
                self._voice_relay.log_requested.emit("NEWS: " + message)

        while not self._reminder_stop.is_set():
            self._topics_changed.clear()
            try:
                alerts = background_monitor.check_all(store=self.store, stopped=self._reminder_stop.is_set,
                                                     on_error=log_error)
                if alerts and not self._reminder_stop.is_set():
                    self._voice_relay.report_requested.emit(DesktopReport("Topic news", "\n\n".join(alerts),
                                                                         scheduled=True))
            except (OSError, sqlite3.DatabaseError) as exc:
                log_error(f"Topic monitor storage is unavailable ({type(exc).__name__}).")
            if not self._reminder_stop.is_set():
                self._topics_changed.wait(300)

    def _reminder_loop(self):
        while not self._reminder_stop.wait(5):
            try:
                due = self.store.due_reminders()
                for reminder in due:
                    # This loop runs on a worker thread: queue UI and speech work.
                    message = str(reminder.get("message", ""))
                    self._voice_relay.log_requested.emit("REMINDER: " + message)
                    self._voice_relay.reminder_speech_requested.emit(message)
                # Workflow steps may call local UI/PC commands. Queue them
                # onto the Qt thread instead of executing from this worker.
                if getattr(self, "_feature_hub", None):
                    self._voice_relay.workflow_tick_requested.emit()
                self._briefing_tick()
            except Exception:
                pass


def main():
    app = QApplication.instance() or QApplication([])
    app.setApplicationName("JARVIS — RolexSir")
    from startup_verification import allow_startup
    if not allow_startup():
        return
    # Load user-owned fonts before any widgets are built. Missing fonts safely
    # fall back to the system font without blocking startup.
    load_custom_fonts()
    font_family = get_font_settings()["font_family"]
    apply_realistic_theme(_ui_module, app, font_family=font_family)
    ui = JarvisUI("")  # The HUD builds its avatar from the procedural mesh.
    polish_window(ui._win, font_family=font_family)
    try:
        install_font_menu(ui._win, app)
    except Exception as exc:
        print(f"[Fonts] Font menu unavailable: {exc}")
    ui._win._dashboard.show_startup()
    app.processEvents()
    bridge = JarvisBridge(ui)
    preferences = ui._win._dashboard.preferences
    if preferences.startup_voice and not ui.muted:
        bridge._voice.speak(startup_message(preferences, ui._win._assistant_name),
                            selection=startup_selection(preferences))
    bridge._apply_desktop_preferences()
    if preferences.startup_sound:
        threading.Thread(target=bridge._voice.startup_chime, daemon=True, name='JarvisStartupSound').start()
    from system_tray import install_system_tray
    bridge.tray = install_system_tray(ui._win, lambda: bridge.handle_command("briefing"),
                                      stop=lambda: bridge._apply_command_control("stop"), pause=bridge.toggle_pause)
    if "--startup" in sys.argv[1:] and get_preferences().get("wake_at_sign_in"):
        if wake_word_ready():
            bridge._wake_toggle(True)
            ui._win._refresh_wake_btns()
        else:
            ui.write_log("VOICE: Download the wake model in Controls to use wake listening at sign-in.")
    # Keep references alive for Qt's lifetime and clean up the local API.
    ui._bridge = bridge
    app.aboutToQuit.connect(bridge.shutdown)
    app.aboutToQuit.connect(ui._win._dashboard._clock.stop)
    app.aboutToQuit.connect(ui._win._screen_recording.stop)
    app.aboutToQuit.connect(_ui_module._metrics._stop.set)
    ui.root.mainloop()

if __name__ == "__main__":
    main()
