"""Optional per-Windows-account JARVIS startup check using Windows Hello."""
from __future__ import annotations

import json
import os
from pathlib import Path
import sys
from tempfile import NamedTemporaryFile
from time import monotonic

from PyQt6.QtCore import QTimer, Qt
from PyQt6.QtWidgets import QDialog, QHBoxLayout, QLabel, QMessageBox, QPushButton, QVBoxLayout

from core import windows_hello

NOTE = (
    "Windows checks the current account. It may use your enrolled face, a fingerprint, or PIN. "
    "JARVIS cannot select a face-only method and does not receive or save biometric data."
)
SETUP_HELP = "Set up Windows Hello under Windows Settings → Accounts → Sign-in options."


def preference_path():
    base = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local")
    return base / "RolexKey" / "JARVIS" / "startup-verification.json"


def required(path=None):
    path = preference_path() if path is None else Path(path)
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return False
    if not isinstance(value, dict) or type(value.get("required")) is not bool:
        raise ValueError("Startup verification settings are invalid.")
    return value["required"]


def save_required(value, path=None):
    if type(value) is not bool:
        raise ValueError("Required must be a boolean.")
    path = preference_path() if path is None else Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent,
                                prefix=".verification-", delete=False) as output:
            temporary = Path(output.name)
            json.dump({"required": value}, output)
        os.replace(temporary, path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


class VerificationDialog(QDialog):
    def __init__(self, parent=None, *, operation_factory=None, timeout=60):
        super().__init__(parent)
        self.setWindowTitle("JARVIS · Windows Hello verification")
        self.setMinimumWidth(400)
        self.setAttribute(Qt.WidgetAttribute.WA_QuitOnClose, False)
        self._factory = operation_factory or windows_hello.HelloOperation
        self._timeout = timeout
        self._operation = None
        self._verified = False
        self._deadline = 0
        layout = QVBoxLayout(self)
        heading = QLabel("Verify your Windows account to continue.")
        heading.setWordWrap(True)
        layout.addWidget(heading)
        details = QLabel(NOTE)
        details.setWordWrap(True)
        layout.addWidget(details)
        self.status = QLabel(SETUP_HELP)
        self.status.setWordWrap(True)
        layout.addWidget(self.status)
        buttons = QHBoxLayout()
        self.verify_button = QPushButton("Verify with Windows Hello")
        self.verify_button.setDefault(True)
        self.verify_button.clicked.connect(self._begin)
        buttons.addWidget(self.verify_button)
        cancel = QPushButton("Cancel")
        cancel.clicked.connect(self.reject)
        buttons.addWidget(cancel)
        layout.addLayout(buttons)
        self.timer = QTimer(self)
        self.timer.setInterval(100)
        self.timer.timeout.connect(self._poll)

    def _begin(self):
        if self._operation is not None:
            return
        self.verify_button.setEnabled(False)
        self.status.setText("Waiting for Windows Hello…")
        try:
            self._operation = self._factory(int(self.winId()), "Verify your Windows account to open JARVIS.")
            self._deadline = monotonic() + self._timeout
            self.timer.start()
        except RuntimeError as error:
            self._fail(str(error))
        except Exception:
            self._fail("Could not start Windows Hello. " + SETUP_HELP)

    def _poll(self):
        if self._operation is None:
            return
        try:
            if monotonic() >= self._deadline:
                self._fail("Verification timed out. Select Verify to retry.")
                return
            result = self._operation.poll()
            if result is None:
                return
            if type(result) is int and result == windows_hello.VERIFIED:
                self._verified = True
                self.accept()
            else:
                self._fail(windows_hello.RESULTS.get(result, "Windows did not verify the account.")
                           if type(result) is int else "Windows did not verify the account.")
        except Exception:
            self._fail("Windows Hello did not complete. Try again or cancel.")

    def _stop(self):
        self.timer.stop()
        operation, self._operation = self._operation, None
        if operation is not None:
            try:
                operation.close()
            except Exception:
                # Never change a failed/canceled verification into success.
                pass

    def _fail(self, message):
        self._stop()
        self.status.setText(message)
        self.verify_button.setEnabled(True)

    def done(self, result):
        self._stop()
        if result == QDialog.DialogCode.Accepted and not self._verified:
            result = QDialog.DialogCode.Rejected
        super().done(result)


def verify(parent=None):
    return VerificationDialog(parent).exec() == QDialog.DialogCode.Accepted


def allow_startup():
    """Called before constructing the dashboard, voice, tray or remote controls."""
    if sys.platform != "win32":
        return True
    try:
        if not required():
            return True
    except (OSError, ValueError):
        QMessageBox.critical(None, "JARVIS startup verification",
                             "Could not read the verification setting. JARVIS did not start.")
        return False
    if not windows_hello.supported():
        QMessageBox.critical(None, "JARVIS startup verification",
                             "Startup verification is enabled but requires Windows 11. JARVIS did not start.")
        return False
    return verify()


def show_startup_verification_settings(parent):
    if not windows_hello.supported():
        QMessageBox.information(parent, "JARVIS startup verification",
                                "Startup verification uses Windows Hello and requires Windows 11.")
        return
    try:
        enabled = required()
        prompt = ("Startup verification is on. Turn it off?" if enabled else
                  "Require Windows Hello before future launches? You will verify once now before it is enabled.")
        choice = QMessageBox.question(parent, "JARVIS startup verification", prompt + "\n\n" + NOTE,
                                      QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                                      QMessageBox.StandardButton.No)
        if choice != QMessageBox.StandardButton.Yes:
            return
        if not enabled and not verify(parent):
            return
        save_required(not enabled)
    except (OSError, ValueError):
        QMessageBox.warning(parent, "JARVIS startup verification", "Could not update the verification setting.")
        return
    QMessageBox.information(parent, "JARVIS startup verification",
                            "Startup verification is off." if enabled else "Startup verification is on.")
