"""Show task receipts separately from the conversation."""
from dataclasses import dataclass
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from time import monotonic

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QCheckBox, QDialog, QHBoxLayout, QLabel, QListWidget, QListWidgetItem, QPlainTextEdit, QPushButton, QVBoxLayout

_CONSOLE_VIEWER = """
from pathlib import Path
import sys
path = Path(sys.argv[1])
try:
    print(path.read_text(encoding='utf-8'))
finally:
    path.unlink(missing_ok=True)
try:
    input('Press Enter to close.')
except EOFError:
    pass
"""


@dataclass
class Receipt:
    title: str
    state: str
    started: float
    detail: str
    elapsed: float = 0


class TaskConsole(QDialog):
    def __init__(self, parent):
        super().__init__(parent)
        self.setWindowTitle("JARVIS Task Console")
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.resize(690, 395)
        self._entries = {}
        self._rows = {}
        self._list = QListWidget()
        self._list.setAccessibleName("Task reports")
        self._result = QPlainTextEdit()
        self._result.setReadOnly(True)
        self._result.setAccessibleName("Task result")
        self._status = QLabel()
        self._external = QPushButton("Open result in Windows console")
        self._external.clicked.connect(self._export)
        self._external.setEnabled(False)
        self.auto_show = QCheckBox("Show automatically for new tasks")
        hide = QPushButton("Hide")
        hide.clicked.connect(self.hide)
        self._list.currentItemChanged.connect(self._show_receipt)
        columns = QHBoxLayout()
        columns.addWidget(self._list, 2)
        columns.addWidget(self._result, 3)
        layout = QVBoxLayout(self)
        layout.addLayout(columns, 1)
        layout.addWidget(self._status)
        actions = QHBoxLayout()
        actions.addWidget(self.auto_show)
        actions.addStretch()
        actions.addWidget(self._external)
        actions.addWidget(hide)
        layout.addLayout(actions)

    def set_auto_show(self, enabled):
        previous = self.auto_show.blockSignals(True)
        self.auto_show.setChecked(enabled)
        self.auto_show.blockSignals(previous)

    def record(self, key, title, state, detail, *, show=False, external=False):
        receipt = self._entries.get(key)
        new_task = receipt is None
        finished = state != "running" and (new_task or receipt.state == "running")
        if receipt is None:
            receipt = self._entries[key] = Receipt(title, state, monotonic(), detail)
            item = self._rows[key] = QListWidgetItem()
            item.setData(Qt.ItemDataRole.UserRole, key)
            self._list.insertItem(0, item)
            self._list.setCurrentItem(item)
            if len(self._entries) > 60:
                old = next(iter(self._entries))
                del self._entries[old]
                self._list.takeItem(self._list.row(self._rows.pop(old)))
        receipt.title, receipt.state, receipt.detail = title, state, detail
        receipt.elapsed = monotonic() - receipt.started
        self._rows[key].setText(f"{title} · {state.capitalize()}")
        if self._list.currentItem() is self._rows[key]:
            self._show_receipt(self._rows[key])
        if show and new_task and not self.isVisible():
            self.show()
        if external and finished and os.name == "nt":
            self._write_external(receipt)

    def _show_receipt(self, item, _previous=None):
        receipt = self._entries.get(item.data(Qt.ItemDataRole.UserRole)) if item else None
        self._result.setPlainText(receipt.detail if receipt else "")
        self._status.setText(f"{receipt.state.capitalize()} · {receipt.elapsed:.1f}s" if receipt else "")
        self._external.setEnabled(bool(os.name == "nt" and receipt and receipt.state != "running"))

    def _export(self):
        item = self._list.currentItem()
        if not item or os.name != "nt":
            return
        receipt = self._entries[item.data(Qt.ItemDataRole.UserRole)]
        self._write_external(receipt)

    def _write_external(self, receipt):
        path = None
        try:
            if getattr(sys, "frozen", False):
                raise OSError("The embedded Python interpreter is unavailable.")
            with tempfile.NamedTemporaryFile(prefix="jarvis-receipt-", suffix=".txt", mode="w",
                                             encoding="utf-8", delete=False) as file:
                path = Path(file.name)
                file.write(f"{receipt.title}\n{receipt.state.capitalize()} · {receipt.elapsed:.1f}s\n\n{receipt.detail[:24000]}")
            subprocess.Popen([sys.executable, "-I", "-c", _CONSOLE_VIEWER, str(path)],
                             creationflags=subprocess.CREATE_NEW_CONSOLE)
            self._status.setText("Opened the selected task report.")
        except OSError:
            if path:
                path.unlink(missing_ok=True)
            self._status.setText("Windows could not open a separate console. The report is shown here.")
