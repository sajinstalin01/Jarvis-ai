"""Desktop preferences and paginated Memory Brain."""
from urllib.parse import urlsplit

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import (
    QCheckBox, QDialog, QDialogButtonBox, QFormLayout, QHBoxLayout, QLabel, QLineEdit,
    QListWidget, QListWidgetItem, QMessageBox, QPlainTextEdit, QPushButton, QVBoxLayout,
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
        self._wake = QCheckBox("Listen for the wake word at Windows sign-in")
        self._wake.setChecked(bool(settings.get("wake_at_sign_in")))
        form.addRow(self._wake)
        form.addRow(QLabel("Enable Auto-start and download the wake model in Controls first."))
        self._hands_free = QCheckBox("Allow spoken confirmations for hands-free commands")
        self._hands_free.setChecked(bool(settings.get("hands_free")))
        form.addRow(self._hands_free)
        self._instagram = QLineEdit(settings.get("instagram_url") or "")
        self._instagram.setPlaceholderText("https://www.instagram.com/your-profile/")
        form.addRow("Instagram credit link", self._instagram)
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
        try:
            save_all(instagram_url=link, wake_at_sign_in=self._wake.isChecked(), hands_free=self._hands_free.isChecked())
        except OSError:
            self._error.setText("Could not save desktop preferences.")
            return
        self.saved.emit()
        self.accept()


class MemoryBrainDialog(QDialog):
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
        self._detail.setReadOnly(True)
        layout.addWidget(self._detail)
        row = QHBoxLayout()
        self._next = QPushButton("Load more")
        self._next.clicked.connect(self._load)
        remove = QPushButton("Forget selected")
        remove.clicked.connect(self._forget)
        close = QPushButton("Close")
        close.clicked.connect(self.close)
        for button in (self._next, remove, close):
            row.addWidget(button)
        layout.addLayout(row)
        self._reset()

    def _reset(self):
        self._before = None
        self._query = self._search.text().strip()
        self._items.clear()
        self._detail.clear()
        self._count.setText(f"{self._store.memory_count():,} saved locally")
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
