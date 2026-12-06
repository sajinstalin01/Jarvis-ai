"""Verify the real window shortcut and both dialogs without cloud or PC actions."""
import os
from pathlib import Path
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]


class DesktopCommandPaletteTests(unittest.TestCase):
    def test_keyboard_actions_and_provider_dashboard(self):
        result = subprocess.run([sys.executable, "-X", "faulthandler", __file__, "--exercise"],
                                cwd=ROOT, env={**os.environ, "QT_QPA_PLATFORM": "offscreen"},
                                capture_output=True, text=True, timeout=45)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)


def exercise():
    from contextlib import ExitStack
    from tempfile import TemporaryDirectory
    from unittest.mock import patch

    sys.path.insert(0, str(ROOT))
    from PyQt6.QtCore import Qt, QTimer
    from PyQt6.QtTest import QTest
    from PyQt6.QtWidgets import QApplication, QDialog, QDoubleSpinBox, QPushButton
    from core.provider_usage import UsageStore
    from desktop_command_palette import CommandPalette
    from provider_dashboard import ProviderDashboard
    from memory import config_manager
    import ui

    app = QApplication([])
    ui.apply_realistic_theme(ui, app)
    with TemporaryDirectory() as tmp, ExitStack() as stack:
        root = Path(tmp)
        stack.enter_context(patch.object(config_manager, "FILE", root / "prefs.json"))
        stack.enter_context(patch.object(ui, "API_FILE", root / "identity.json"))
        stack.enter_context(patch("hud_services.get_api_keys", return_value=[]))
        stack.enter_context(patch("command_dashboard.CommandDashboard.scan_dock"))
        handle = ui.JarvisUI("")
        window = handle._win
        deck = window._dashboard
        window.provider_usage = store = UsageStore(root / "usage.sqlite3")
        window.show()
        window.activateWindow()
        QTest.qWait(50)
        seen, commands = [], []
        window.on_text_command = commands.append

        def drive_palette(query, key=Qt.Key.Key_Return, steps=0):
            window.activateWindow()
            QTest.qWait(25)
            before = len(seen)
            def enter():
                dialog = app.activeModalWidget()
                if isinstance(dialog, CommandPalette):
                    seen.append("palette")
                    dialog.search.setText(query)
                    for _ in range(steps):
                        QTest.keyClick(dialog.search, Qt.Key.Key_Down)
                    QTest.keyClick(dialog.search, key)
            QTimer.singleShot(25, enter)
            QTest.keyClick(window, Qt.Key.Key_K, Qt.KeyboardModifier.ControlModifier)
            QTest.qWait(45)
            assert len(seen) == before + 1, "Ctrl+K did not open the palette"

        try:
            drive_palette("api man")
            assert deck._current_page == "keys"
            drive_palette("example free text")
            assert commands == ["example free text"]
            drive_palette("never submit", Qt.Key.Key_Escape)
            assert commands == ["example free text"]
            drive_palette("calculator", steps=1)
            assert commands[-1] == "calculator", commands
            store.record("groq", "test-model", "success", 1200, 100000, 20000)
            captures = {}

            def edit_rates():
                dialog = app.activeModalWidget()
                if isinstance(dialog, QDialog):
                    for spin, value in zip(dialog.findChildren(QDoubleSpinBox), [2, 5]):
                        spin.setValue(value)
                    dialog.accept()

            def inspect_dashboard():
                dialog = app.activeModalWidget()
                if isinstance(dialog, ProviderDashboard):
                    captures["latency"] = dialog.table.item(0, 4).text()
                    captures["before"] = dialog.table.item(0, 8).text()
                    QTimer.singleShot(5, edit_rates)
                    dialog.rates.click()
                    captures["after"] = dialog.table.item(0, 8).text()
                    dialog.accept()

            deck.go("keys")
            btn = next(b for b in deck._pages["keys"].findChildren(QPushButton) if b.text() == "Provider latency and cost")
            QTimer.singleShot(10, inspect_dashboard)
            btn.click()
            assert captures == {"latency": "1.20 s", "before": "—", "after": "$0.300000"}, captures
            assert store.summary(7)[0]["estimate"] == 0.3
        finally:
            deck._clock.stop()
            window.close()


if __name__ == "__main__":
    if sys.argv[1:] == ["--exercise"]:
        exercise()
    else:
        unittest.main()
