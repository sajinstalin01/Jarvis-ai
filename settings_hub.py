"""Central JARVIS settings and feature hub.

All widget creation and callbacks happen on the Qt GUI thread. Commands are
sent through the host's queued Qt signal instead of touching widgets from
background workers.
"""
from __future__ import annotations

from threading import Thread

from PyQt6.QtCore import Qt, QTime, pyqtSignal
from PyQt6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFileDialog, QFormLayout,
    QLineEdit, QListWidget, QTimeEdit,
    QFrame, QHBoxLayout, QLabel, QPushButton, QScrollArea, QVBoxLayout, QWidget,
)


class CalendarSettingsDialog(QDialog):
    saved = pyqtSignal(bool)

    def __init__(self, parent):
        super().__init__(parent)
        from features.briefing import briefing_time, calendar_files
        from memory.config_manager import get_state

        settings = get_state()
        self.setWindowTitle("Calendar & Briefings")
        self.setMinimumWidth(500)
        form = QFormLayout(self)
        self._files = QListWidget(self)
        self._files.addItems(calendar_files(settings))
        form.addRow("Local calendar files", self._files)
        buttons = QHBoxLayout()
        add = QPushButton("Add .ics files…", self)
        add.clicked.connect(self._add_files)
        remove = QPushButton("Remove selected", self)
        remove.clicked.connect(self._remove_files)
        buttons.addWidget(add)
        buttons.addWidget(remove)
        buttons.addStretch()
        form.addRow(buttons)

        self._enabled = QCheckBox("Show once a day while JARVIS is running", self)
        self._enabled.setChecked(bool(settings.get("brief_enabled")))
        form.addRow(self._enabled)
        planned = briefing_time(settings.get("briefing_time"))
        self._time = QTimeEdit(QTime(planned.hour, planned.minute), self)
        self._time.setDisplayFormat("HH:mm")
        form.addRow("Daily time (local)", self._time)
        self._speak = QCheckBox("Read daily briefings aloud with the local system voice", self)
        self._speak.setChecked(bool(settings.get("briefing_speak")))
        form.addRow(self._speak)
        self._error = QLabel(self)
        self._error.setWordWrap(True)
        form.addRow(self._error)
        actions = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel, self)
        actions.accepted.connect(self._save)
        actions.rejected.connect(self.reject)
        form.addRow(actions)

    def _add_files(self):
        paths, _ = QFileDialog.getOpenFileNames(self, "Add calendars", "", "iCalendar (*.ics)")
        existing = {self._files.item(i).text() for i in range(self._files.count())}
        self._files.addItems(list(dict.fromkeys(path for path in paths if path not in existing)))

    def _remove_files(self):
        for item in self._files.selectedItems():
            self._files.takeItem(self._files.row(item))

    def _save(self):
        from memory.config_manager import save_all

        enabled = self._enabled.isChecked()
        try:
            save_all(brief_enabled=enabled, briefing_time=self._time.time().toString("HH:mm"),
                     briefing_speak=self._speak.isChecked(),
                     calendar_files=[self._files.item(i).text() for i in range(self._files.count())])
        except OSError:
            self._error.setText("JARVIS could not save calendar settings. Check the local config folder.")
            return
        self.saved.emit(enabled)
        self.accept()


class ApiKeysDialog(QDialog):
    def __init__(self, parent, check, *, provider=None):
        super().__init__(parent)
        from core.api_key_manager import PROVIDERS, saved_api_keys

        self.setWindowTitle("API Management")
        self.setMinimumWidth(500)
        self._pools = {provider: saved_api_keys(provider) for provider in PROVIDERS}
        self._changed = set()
        form = QFormLayout(self)
        hint = QLabel("Add or remove local keys. Environment and .env keys are tried first.")
        hint.setWordWrap(True)
        form.addRow(hint)
        self._provider = QComboBox()
        for name, definition in PROVIDERS.items():
            self._provider.addItem(definition["title"], name)
        self._provider.setCurrentIndex(max(0, self._provider.findData(provider)))
        form.addRow("Provider", self._provider)
        self._keys = QListWidget()
        self._keys.setMinimumHeight(120)
        form.addRow("Saved keys", self._keys)
        self._entry = QLineEdit()
        self._entry.setEchoMode(QLineEdit.EchoMode.Password)
        self._entry.setPlaceholderText("Paste an API key")
        self._entry.returnPressed.connect(self._add)
        form.addRow("New key", self._entry)
        row = QHBoxLayout()
        add = QPushButton("Add key")
        add.clicked.connect(self._add)
        remove = QPushButton("Remove selected")
        remove.clicked.connect(self._remove)
        replace = QPushButton("Replace selected with entered key")
        replace.clicked.connect(self._replace)
        row.addWidget(add)
        row.addWidget(replace)
        row.addWidget(remove)
        form.addRow(row)
        self._error = QLabel()
        self._error.setWordWrap(True)
        form.addRow(self._error)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        verify = buttons.addButton("Save & check keys", QDialogButtonBox.ButtonRole.ActionRole)
        verify.clicked.connect(lambda: self._check(check))
        buttons.accepted.connect(self._save)
        buttons.rejected.connect(self.reject)
        form.addRow(buttons)
        self._provider.currentIndexChanged.connect(self._refresh)
        self._refresh()

    def _refresh(self):
        from core.api_key_manager import mask_api_key

        self._entry.clear()
        self._keys.clear()
        self._keys.addItems([mask_api_key(key) for key in self._pools[self._provider.currentData()]])

    def _add(self):
        key = self._entry.text().strip()
        provider = self._provider.currentData()
        if key and key not in self._pools[provider]:
            self._pools[provider].append(key)
            self._changed.add(provider)
        self._refresh()

    def _replace(self):
        row = self._keys.currentRow()
        key = self._entry.text().strip()
        provider = self._provider.currentData()
        if row >= 0 and key:
            self._pools[provider][row] = key
            self._changed.add(provider)
            self._refresh()

    def _remove(self):
        row = self._keys.currentRow()
        provider = self._provider.currentData()
        if row >= 0:
            self._pools[provider].pop(row)
            self._changed.add(provider)
            self._refresh()

    def _check(self, check):
        if self._save():
            check()

    def _save(self):
        from core.api_key_manager import save_key_pools

        if self._entry.text().strip():
            self._add()
        try:
            if self._changed:
                save_key_pools({provider: self._pools[provider] for provider in self._changed})
        except (OSError, ValueError):
            self._error.setText("JARVIS could not update config/api_keys.json. Check permissions and JSON syntax.")
            return False
        self.accept()
        return True


class EngineSettingsDialog(QDialog):
    """Configure the three stages used by the active desktop assistant."""

    saved = pyqtSignal()
    eleven_finished = pyqtSignal(str, object)

    def __init__(self, parent, preview=None):
        super().__init__(parent)
        from memory.config_manager import get_provider_config, get_state
        from core.studio_speech import DEFAULT_MODEL, VOICE_MODELS
        from providers.registry import VOICES, discover, selected

        self.setWindowTitle("Engine & Voice")
        self.setMinimumWidth(470)
        self._preview = preview
        self._get_settings = get_provider_config
        self._selectors = {}
        form = QFormLayout(self)
        fields = (
            ("stt", "Microphone", "Configured default"),
            ("llm", "AI replies", "Default order"),
            ("tts", "Speech playback", "Configured default"),
        )
        for kind, label, default in fields:
            selector = QComboBox(self)
            selector.addItem(default, "")
            for provider in discover(kind):
                selector.addItem(provider["label"], provider["id"])
            provider_id, _ = selected(kind)
            selector.setCurrentIndex(max(0, selector.findData(provider_id)))
            self._selectors[kind] = selector
            form.addRow(label, selector)

        self._model = QLineEdit(self)
        self._model.setPlaceholderText("Use provider default")
        self._selectors["llm"].currentIndexChanged.connect(self._load_model)
        form.addRow("Chat model", self._model)
        self._load_model()

        self._voice = QComboBox(self)
        self._voice.addItems(VOICES)
        self._voice.setCurrentText(get_provider_config("studio-tts").get("voice_id", VOICES[0]))
        form.addRow("Studio voice", self._voice)
        self._studio_model = QComboBox()
        self._studio_model.setEditable(True)
        self._studio_model.addItems(VOICE_MODELS)
        self._studio_model.setCurrentText(get_provider_config("studio-tts").get("model") or DEFAULT_MODEL)
        form.addRow("Gemini speech model", self._studio_model)
        self._recognition_language = QComboBox()
        self._recognition_language.setEditable(True)
        self._recognition_language.addItems(("en-US", "en-IN", "en-GB", "hi-IN", "ml-IN", "ta-IN", "te-IN", "es-ES"))
        self._recognition_language.setCurrentText(get_state().get("stt_language") or "en-US")
        form.addRow("Google recognition language", self._recognition_language)
        system = get_provider_config("system-tts")
        eleven = get_provider_config("elevenlabs-tts")
        self._system_voice = QComboBox()
        self._system_voice.setEditable(True)
        self._system_voice.addItem("System default", "")
        catalog = getattr(parent, "on_voice_catalog", None)
        for name, voice_id in catalog() if catalog else ():
            self._system_voice.addItem(name, voice_id)
        saved_voice = system.get("voice_name", "")
        if saved_voice:
            match = self._system_voice.findData(saved_voice)
            if match >= 0:
                self._system_voice.setCurrentIndex(match)
            else:
                self._system_voice.setEditText(saved_voice)
        form.addRow("Installed system voice", self._system_voice)
        self._rate = QLineEdit(str(system.get("rate") or "172"))
        self._volume = QLineEdit(str(system.get("volume") or "100"))
        form.addRow("System speech speed · 90–280 WPM", self._rate)
        form.addRow("System speech volume · 0–100", self._volume)
        from core.elevenlabs_speech import DEFAULT_MODEL as ELEVEN_DEFAULT
        self._eleven_voice = QComboBox()
        self._eleven_voice.setEditable(True)
        self._eleven_voice.addItem("Automatic voice", "")
        if eleven.get("voice_id"):
            self._eleven_voice.setEditText(eleven["voice_id"])
        self._eleven_model = QComboBox()
        self._eleven_model.setEditable(True)
        self._eleven_model.addItem("Eleven Flash v2.5", ELEVEN_DEFAULT)
        if eleven.get("model") and eleven["model"] != ELEVEN_DEFAULT:
            self._eleven_model.setEditText(eleven["model"])
        form.addRow("ElevenLabs voice ID (optional)", self._eleven_voice)
        form.addRow("ElevenLabs model", self._eleven_model)
        eleven_actions = QHBoxLayout()
        self._eleven_catalog = QPushButton("Load voices and models")
        self._eleven_test = QPushButton("Test ElevenLabs speech")
        self._eleven_catalog.clicked.connect(lambda: self._start_eleven("catalog"))
        self._eleven_test.clicked.connect(lambda: self._start_eleven("test"))
        eleven_actions.addWidget(self._eleven_catalog)
        eleven_actions.addWidget(self._eleven_test)
        manage_keys = getattr(parent, "_open_api_key_settings", None)
        if manage_keys:
            key_button = QPushButton("API keys")
            key_button.clicked.connect(lambda: manage_keys(provider="elevenlabs"))
            eleven_actions.addWidget(key_button)
        form.addRow(eleven_actions)
        self._eleven_result = QLabel()
        self._eleven_result.setWordWrap(True)
        self._eleven_result.setTextFormat(Qt.TextFormat.PlainText)
        form.addRow(self._eleven_result)
        self.eleven_finished.connect(self._finish_eleven)
        self._llm_enabled = QCheckBox("Allow this AI provider")
        self._llm_enabled.setChecked(self._get_settings(self._selectors["llm"].currentData()).get("enabled", True))
        self._selectors["llm"].currentIndexChanged.connect(self._load_provider_enabled)
        form.addRow(self._llm_enabled)
        self._speech_hint = QLabel(self)
        self._speech_hint.setWordWrap(True)
        form.addRow(self._speech_hint)
        self._selectors["tts"].currentIndexChanged.connect(self._update_speech_hint)
        self._update_speech_hint()

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel, self
        )
        play = buttons.addButton("Preview voice", QDialogButtonBox.ButtonRole.ActionRole)
        play.setEnabled(preview is not None)
        play.clicked.connect(self._play_preview)
        buttons.accepted.connect(self._save)
        buttons.rejected.connect(self.reject)
        form.addRow(buttons)

    def _load_model(self):
        selection = self._selectors["llm"].currentData()
        self._model.setEnabled(bool(selection))
        self._model.setText(self._get_settings(selection).get("model", ""))

    def _update_speech_hint(self):
        selection = self._selectors["tts"].currentData()
        self._voice.setEnabled(selection != "system-tts")
        self._studio_model.setEnabled(selection != "system-tts")
        message = ("The system voice runs locally." if selection == "system-tts" else
                   "Configured cloud voices receive the reply text. Automatic mode tries ElevenLabs, Gemini, then system speech.")
        self._speech_hint.setText(message)

    def _load_provider_enabled(self):
        provider = self._selectors["llm"].currentData()
        self._llm_enabled.setEnabled(bool(provider))
        self._llm_enabled.setChecked(self._get_settings(provider).get("enabled", True))

    def _engine_configs(self):
        selected = self._system_voice.currentText().strip()
        current = self._system_voice.currentIndex()
        if current >= 0 and selected == self._system_voice.itemText(current):
            selected = self._system_voice.itemData(current) or ""
        return {"studio-tts": self._studio_config(),
                "system-tts": {"voice_name": selected, "rate": self._rate.text(), "volume": self._volume.text()},
                "elevenlabs-tts": self._eleven_config()}

    @staticmethod
    def _combo_value(control):
        index = control.currentIndex()
        typed = control.currentText().strip()
        return (control.itemData(index) or "") if index >= 0 and typed == control.itemText(index) else typed

    def _eleven_config(self):
        return {"voice_id": self._combo_value(self._eleven_voice), "model": self._combo_value(self._eleven_model)}

    def _start_eleven(self, action):
        from core.elevenlabs_speech import load_catalog, render_elevenlabs

        config = self._eleven_config()
        self._eleven_catalog.setEnabled(False)
        self._eleven_test.setEnabled(False)
        self._eleven_result.setText("Contacting ElevenLabs…" if action == "catalog" else "Testing the selected voice and model…")

        def work():
            try:
                if action == "catalog":
                    result = load_catalog()
                else:
                    import io
                    import wave
                    wav = render_elevenlabs("JARVIS voice check.", config)
                    with wave.open(io.BytesIO(wav), "rb") as audio:
                        if audio.getnframes() < 1:
                            raise ValueError("ElevenLabs returned empty speech.")
                    result = "ElevenLabs synthesized speech with the selected voice and model. Use Preview voice to hear it."
            except (RuntimeError, ValueError) as exc:
                result = str(exc)
            except (OSError, TypeError, AttributeError):
                result = "The ElevenLabs check could not finish."
            try:
                self.eleven_finished.emit(action, result)
            except RuntimeError:
                pass

        Thread(target=work, name="JarvisElevenLabsCheck", daemon=True).start()

    def _finish_eleven(self, action, result):
        self._eleven_catalog.setEnabled(True)
        self._eleven_test.setEnabled(True)
        if isinstance(result, str):
            self._eleven_result.setText(result)
            return
        voices, models, warning = result
        saved = self._eleven_config()
        self._eleven_voice.clear()
        self._eleven_voice.addItem("Automatic voice", "")
        for item in voices:
            self._eleven_voice.addItem(f"{item.name} · {item.identifier}", item.identifier)
        if models:
            self._eleven_model.clear()
            for item in models:
                self._eleven_model.addItem(f"{item.name} · {item.identifier}", item.identifier)
        for control, value in ((self._eleven_voice, saved["voice_id"]), (self._eleven_model, saved["model"])):
            index = control.findData(value)
            if index >= 0:
                control.setCurrentIndex(index)
            else:
                control.setEditText(value)
        self._eleven_result.setText(f"{len(voices):,} voices and {len(models):,} speech models listed. {warning}".strip())

    def _studio_config(self):
        return {**self._get_settings("studio-tts"), "voice_id": self._voice.currentText(),
                "model": self._studio_model.currentText().strip()}

    def _play_preview(self):
        selected = self._selectors["tts"].currentData()
        configs = self._engine_configs()
        if not selected:
            from providers.registry import speech_order
            selected = speech_order(("", {}))[0][0]
        self._preview(selected, configs.get(selected, {}))

    def _save(self):
        import re
        from memory.config_manager import save_provider_selection

        pipeline = {kind: widget.currentData() for kind, widget in self._selectors.items()}
        language = self._recognition_language.currentText().strip() or "en-US"
        if not re.fullmatch(r"[A-Za-z]{2,3}(?:-[A-Za-z0-9]{2,8}){0,3}", language):
            self._speech_hint.setText("Enter a language code such as en-IN, en-GB, or ml-IN.")
            return
        changes = self._engine_configs()
        from core.elevenlabs_speech import normalize_model_id, normalize_voice_id
        try:
            eleven = changes["elevenlabs-tts"]
            eleven["voice_id"] = normalize_voice_id(eleven["voice_id"])
            eleven["model"] = normalize_model_id(eleven["model"])
        except ValueError as exc:
            self._eleven_result.setText(str(exc))
            return
        if pipeline["llm"]:
            changes[pipeline["llm"]] = {"model": self._model.text().strip(), "enabled": self._llm_enabled.isChecked()}
        try:
            save_provider_selection(pipeline, changes, stt_language=language)
        except OSError:
            self._speech_hint.setText("Could not save the audio settings. Check the configuration folder permissions.")
            return
        self.saved.emit()
        self.accept()


class SettingsHubOverlay(QWidget):
    """Scrollable, categorized settings hub for the existing JARVIS features."""

    def __init__(self, parent, callbacks=None, command_callback=None):
        super().__init__(parent)
        self._callbacks = callbacks or {}
        self._command_callback = command_callback
        self.setObjectName("JarvisSettingsHub")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setStyleSheet("""
            QWidget#JarvisSettingsHub { background: #080e16; border: 1px solid #3d718b; border-radius: 9px; }
            QLabel { color: #c7e3eb; background: transparent; }
            QLabel#HubTitle { color: #78d5ed; font-size: 16px; font-weight: 700; }
            QLabel#HubSection { color: #78d5ed; font-size: 10px; font-weight: 700; padding: 5px 2px 2px; border-bottom: 1px solid #263b4e; }
            QLabel#HubHint { color: #93b2bd; font-size: 10px; }
            QPushButton { color: #c7e3eb; background: #0d1722; border: 1px solid #263b4e; border-radius: 5px; padding: 7px 9px; text-align: left; }
            QPushButton:hover { color: #e8f1f5; background: #102b39; border-color: #78d5ed; }
            QPushButton#HubClose { text-align: center; padding: 4px 10px; }
            QScrollArea { border: none; background: transparent; }
        """)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(14, 12, 14, 12)
        outer.setSpacing(8)

        head = QHBoxLayout()
        title = QLabel("⚙  J.A.R.V.I.S. SETTINGS HUB")
        title.setObjectName("HubTitle")
        head.addWidget(title)
        head.addStretch()
        close = QPushButton("✕")
        close.setObjectName("HubClose")
        close.setFixedWidth(34)
        close.clicked.connect(self.close)
        head.addWidget(close)
        outer.addLayout(head)

        hint = QLabel(
            "One place for assistant setup, PC operation, memory, automation, "
            "integrations, privacy and diagnostics."
        )
        hint.setObjectName("HubHint")
        hint.setWordWrap(True)
        outer.addWidget(hint)

        safety = QLabel(
            "PC-control permissions are enabled by default. Individual mouse, keyboard, "
            "window and power actions still show confirmation; Windows/UAC permissions "
            "cannot be granted by an application."
        )
        safety.setWordWrap(True)
        safety.setStyleSheet("color: #e9cc83; background: #111e2c; border: 1px solid #304b60; border-radius: 5px; padding: 8px;")
        outer.addWidget(safety)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        outer.addWidget(scroll, 1)
        body = QWidget()
        layout = QVBoxLayout(body)
        layout.setContentsMargins(2, 2, 2, 2)
        layout.setSpacing(7)
        scroll.setWidget(body)

        self._add_section(layout, "01  ASSISTANT & APPEARANCE", [
            ("Customise assistant", "customise"),
            ("Engine & AI providers", "providers"),
            ("API Management", "api_keys"),
            ("Provider latency and cost", "provider_usage"),
            ("Command palette · Ctrl+K", "palette"),
            ("Desktop & Branding", "desktop_preferences"),
            ("Calendar & Briefings", "calendar"),
            ("Show daily briefing", "cmd:briefing"),
            ("Audio devices", "audio"),
            ("Camera preview", "webcam"),
            ("Font collection", "fonts"),
        ])
        self._add_section(layout, "02  PC CONTROL & HARDWARE", [
            ("PC control command guide", "cmd:pc control help"),
            ("Live PC metrics · CPU / RAM / disk / network / GPU", "cmd:pc metrics"),
            ("Open windows", "cmd:pc windows"),
            ("Multi-monitor layout", "cmd:pc monitors"),
            ("Windows settings shortcuts", "cmd:pc settings display"),
            ("Permission status", "cmd:permissions"),
        ])
        self._add_section(layout, "03  MEMORY, CONTEXT & KNOWLEDGE", [
            ("Memory Brain", "memory"),
            ("Knowledge graph", "cmd:graph"),
            ("Local file search & indexing help", "cmd:features"),
            ("Active project list", "cmd:projects"),
        ])
        self._add_section(layout, "04  AUTOMATION & TASKS", [
            ("Monitored news topics", "cmd:list monitored topics"),
            ("Recent topic headlines", "cmd:show topic alerts"),
            ("Task list", "cmd:tasks list"),
            ("Saved workflows", "cmd:workflows"),
            ("Proactive assistant status", "cmd:proactive status"),
            ("Wake-word and voice commands help", "cmd:help"),
        ])
        self._add_section(layout, "05  PLUGINS, MODELS & INTEGRATIONS", [
            ("Plugin manager", "plugins"),
            ("Plugin settings", "plugin_settings"),
            ("Local AI models / Ollama status", "cmd:models status"),
            ("Remote-control setup", "remote"),
        ])
        self._add_section(layout, "06  PRIVACY, BACKUP & DIAGNOSTICS", [
            ("Windows Hello startup verification", "startup_verification"),
            ("Security audit", "cmd:security audit"),
            ("Backup status", "cmd:backup status"),
            ("Create safe source backup", "cmd:backup create"),
            ("Network diagnostics", "cmd:network diagnose"),
            ("Performance report", "cmd:profile report"),
        ])
        layout.addStretch(1)

    def _add_section(self, parent_layout, heading, actions):
        label = QLabel(heading)
        label.setObjectName("HubSection")
        parent_layout.addWidget(label)
        for text, action in actions:
            button = QPushButton("›  " + text)
            button.setMinimumHeight(32)
            button.setToolTip(text)
            button.clicked.connect(lambda checked=False, key=action: self._run(key))
            parent_layout.addWidget(button)

    def _run(self, action):
        # Close this overlay first so the next overlay can own the foreground.
        self.hide()
        if action == "webcam":
            from webcam_dialog import show_webcam_dialog
            show_webcam_dialog(self.window())
            return
        if action == "startup_verification":
            from startup_verification import show_startup_verification_settings
            show_startup_verification_settings(self.window())
            return
        if action.startswith("cmd:"):
            if self._command_callback:
                self._command_callback(action[4:])
            return
        callback = self._callbacks.get(action)
        if callback:
            callback()
        else:
            self.show()
