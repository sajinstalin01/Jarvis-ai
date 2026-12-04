"""Desktop preferences and paginated Memory Brain."""
import json
from pathlib import Path
from threading import Thread
from urllib.parse import urlsplit

from jarvis_remote import relay_origin

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFileDialog, QFormLayout, QHBoxLayout, QLabel, QLineEdit,
    QListWidget, QListWidgetItem, QMessageBox, QPlainTextEdit, QPushButton, QSpinBox, QVBoxLayout,
)


def instagram_link(value):
    try:
        url = urlsplit(str(value).strip())
        if url.scheme == "https" and url.netloc.lower() in {"instagram.com", "www.instagram.com"}:
            return url.geturl()
    except ValueError:
        pass
    return ""


class DesktopPreferencesDialog(QDialog):
    saved = pyqtSignal()

    def __init__(self, parent):
        super().__init__(parent)
        from memory.config_manager import get_state

        settings = get_state()
        self.setWindowTitle("Desktop & Branding")
        form = QFormLayout(self)
        form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)
        self._always = QCheckBox("Always-on microphone while JARVIS is running")
        self._always.setChecked(bool(settings.get("always_listen")))
        form.addRow(self._always)
        mic_hint = QLabel("Detected phrases go to your selected recognizer. Mute pauses listening.")
        mic_hint.setWordWrap(True)
        form.addRow(mic_hint)
        self._voice_interrupt = QCheckBox("Hear JARVIS stop, pause, and resume commands during playback")
        self._voice_interrupt.setChecked(bool(settings.get("voice_interrupt", True)))
        self._voice_interrupt.setToolTip("Uses the configured recognizer when the always-on mic or wake listening is active.")
        form.addRow(self._voice_interrupt)
        self._wake = QCheckBox("Listen for the wake word at Windows sign-in")
        self._wake.setChecked(bool(settings.get("wake_at_sign_in")))
        form.addRow(self._wake)
        form.addRow(QLabel("Enable Auto-start and download the wake model in Controls first."))
        self._wake_window = QSpinBox()
        self._wake_window.setRange(0, 180)
        self._wake_window.setSuffix(" s")
        self._wake_window.setSpecialValueText("Single request")
        try:
            self._wake_window.setValue(int(settings.get("wake_conversation_seconds", 35)))
        except (TypeError, ValueError):
            self._wake_window.setValue(35)
        form.addRow("Follow-up listening after wake", self._wake_window)
        self._hands_free = QCheckBox("Allow spoken confirmations for hands-free commands")
        self._hands_free.setChecked(bool(settings.get("hands_free")))
        form.addRow(self._hands_free)
        self._instagram = QLineEdit(settings.get("instagram_url") or "")
        self._instagram.setPlaceholderText("https://www.instagram.com/your-profile/")
        form.addRow("Instagram credit link", self._instagram)
        self._relay = QLineEdit(settings.get("remote_https_url") or "")
        self._relay.setPlaceholderText("https://your-pc.example.ts.net/")
        form.addRow("Private phone access URL", self._relay)
        self._transport = QComboBox()
        for title, mode in (("Automatic", "auto"), ("Direct local Wi-Fi", "direct"), ("Private Tailscale VPN", "vpn"),
                            ("Private HTTPS relay", "relay"), ("Direct Wi-Fi HTTPS", "lan"),
                            ("This PC only", "local")):
            self._transport.addItem(title, mode)
        self._transport.setCurrentIndex(max(0, self._transport.findData(settings.get("remote_transport"))))
        form.addRow("Phone network", self._transport)
        relay_help = QLabel("Automatic prefers an available private VPN or HTTPS route, then tries the local network. "
                            "Stop any open session before changing how phones connect.")
        relay_help.setWordWrap(True)
        form.addRow(relay_help)
        self._error = QLabel()
        self._error.setWordWrap(True)
        form.addRow(self._error)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self._save)
        buttons.rejected.connect(self.reject)
        form.addRow(buttons)

    def _save(self):
        from memory.config_manager import save_all

        typed = self._instagram.text().strip()
        link = instagram_link(typed)
        if typed and not link:
            self._error.setText("Use an https://www.instagram.com link, or leave the field blank.")
            return
        relay = relay_origin(self._relay.text())
        if self._relay.text().strip() and not relay:
            self._error.setText("Enter a private HTTPS origin with no login, path, or query string.")
            return
        try:
            save_all(instagram_url=link, wake_at_sign_in=self._wake.isChecked(), hands_free=self._hands_free.isChecked(),
                     always_listen=self._always.isChecked(), remote_https_url=relay,
                     voice_interrupt=self._voice_interrupt.isChecked(),
                     wake_conversation_seconds=self._wake_window.value(),
                     remote_transport=self._transport.currentData())
        except OSError:
            self._error.setText("Could not save desktop preferences.")
            return
        self.saved.emit()
        self.accept()


class MemoryBrainDialog(QDialog):
    completed = pyqtSignal(str, bool)
    PAGE_SIZE = 50

    def __init__(self, parent, store):
        super().__init__(parent)
        self._store = store
        self._before = None
        self.setWindowTitle("Memory Brain")
        self.resize(650, 530)
        layout = QVBoxLayout(self)
        self._count = QLabel()
        layout.addWidget(self._count)
        self._search = QLineEdit()
        self._search.setPlaceholderText("Search all saved memories")
        self._search.returnPressed.connect(self._reset)
        search = QPushButton("Search")
        search.clicked.connect(self._reset)
        top = QHBoxLayout()
        top.addWidget(self._search, 1)
        top.addWidget(search)
        layout.addLayout(top)
        self._items = QListWidget()
        self._items.currentItemChanged.connect(self._show_memory)
        layout.addWidget(self._items, 1)
        self._detail = QPlainTextEdit()
        self._detail.setPlaceholderText("Select a saved memory to view or edit it.")
        layout.addWidget(self._detail)
        row = QHBoxLayout()
        self._next = QPushButton("Load more")
        self._next.clicked.connect(self._load)
        remove = QPushButton("Forget selected")
        remove.clicked.connect(self._forget)
        save = QPushButton("Save edit")
        save.clicked.connect(self._edit)
        export = QPushButton("Export")
        export.clicked.connect(self._export)
        import_file = QPushButton("Import")
        import_file.clicked.connect(self._import)
        health = QPushButton("Health check")
        health.clicked.connect(lambda: self._background(lambda: "Database check: " + self._store.memory_database_health()))
        close = QPushButton("Close")
        close.clicked.connect(self.close)
        for button in (self._next, save, remove, export, import_file, health, close):
            row.addWidget(button)
        layout.addLayout(row)
        self._status = QLabel()
        self._status.setWordWrap(True)
        layout.addWidget(self._status)
        self.completed.connect(self._completed)
        self._reset()

    def _reset(self):
        self._before = None
        self._query = self._search.text().strip()
        self._items.clear()
        self._detail.clear()
        try:
            size = f" · database {self._store.db_path.stat().st_size / 1024:,.0f} KB"
        except OSError:
            size = ""
        self._count.setText(f"{self._store.memory_count():,} saved locally" + size)
        self._load()

    def _load(self):
        rows = self._store.list_memories(self._query, self.PAGE_SIZE + 1, before_id=self._before)
        self._next.setEnabled(len(rows) > self.PAGE_SIZE)
        for memory in rows[:self.PAGE_SIZE]:
            summary = " ".join(memory["content"].split())[:140]
            item = QListWidgetItem(f"#{memory['id']}  {summary}")
            item.setData(Qt.ItemDataRole.UserRole, memory)
            self._items.addItem(item)
            self._before = memory["id"]

    def _show_memory(self, current, previous):
        record = current.data(Qt.ItemDataRole.UserRole) if current else None
        self._detail.setPlainText(record["content"] if record else "")

    def _forget(self):
        current = self._items.currentItem()
        if not current:
            return
        record = current.data(Qt.ItemDataRole.UserRole)
        if QMessageBox.question(self, "Forget memory", f"Delete memory #{record['id']}?",
                                defaultButton=QMessageBox.StandardButton.No) == QMessageBox.StandardButton.Yes:
            self._store.forget_memory(record["id"])
            self._reset()

    def _edit(self):
        current = self._items.currentItem()
        text = self._detail.toPlainText().strip()
        if current and text:
            record = current.data(Qt.ItemDataRole.UserRole)
            if self._store.update_memory(record["id"], text):
                self._reset()
                self._status.setText("Memory updated.")

    def _export(self):
        path, _ = QFileDialog.getSaveFileName(self, "Export memory", "jarvis-memories.json", "JSON (*.json)")
        if path:
            def write():
                data = self._store.export_memories()
                Path(path).write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
                return f"Exported {len(data):,} memories."
            self._background(write)

    def _import(self):
        path, _ = QFileDialog.getOpenFileName(self, "Import memory", "", "JSON (*.json)")
        if path:
            def read():
                source = Path(path)
                if source.stat().st_size > 24 * 1024 * 1024:
                    raise ValueError("Select a JSON file smaller than 24 MB.")
                count = self._store.import_memories(json.loads(source.read_text(encoding="utf-8-sig")))
                return f"Imported {count:,} new memories."
            self._background(read)

    def _background(self, operation):
        self._status.setText("Working…")
        def worker():
            try:
                message, success = operation(), True
            except (OSError, ValueError) as exc:
                message, success = str(exc), False
            except Exception as exc:
                message, success = f"Memory operation failed ({type(exc).__name__}).", False
            try:
                self.completed.emit(message, success)
            except RuntimeError:
                pass
        Thread(target=worker, name="JarvisMemoryOperation", daemon=True).start()

    def _completed(self, message, success):
        if success:
            self._reset()
        self._status.setText(message)
