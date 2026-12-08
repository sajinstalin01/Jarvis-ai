"""Exercise the local command entry point and file worker on an isolated Qt display."""
import os
from pathlib import Path
import subprocess
import sys
from threading import Event
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch


class DriveBrowserTests(unittest.TestCase):
    def test_local_file_and_settings_controls(self):
        run = subprocess.run([sys.executable, str(Path(__file__).resolve()), "--desktop"],
                             cwd=Path(__file__).resolve().parents[1], timeout=45,
                             env={**os.environ, "QT_QPA_PLATFORM": "offscreen", "JARVIS_DISABLE_PYQT6_AUTO_REPAIR": "1"},
                             capture_output=True, text=True)
        self.assertEqual(run.returncode, 0, run.stdout + run.stderr)


def exercise():
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from PyQt6.QtWidgets import QApplication, QMessageBox
    from PyQt6.QtTest import QTest
    from core.visual_navigation import VisualNavigator
    from jarvis import JarvisBridge
    from pc_library import DriveBrowser
    from windows_tools_dialog import WindowsToolsDialog

    app = QApplication([])
    bridge = Mock()
    bridge._commands_paused = False
    bridge.ui._win._assistant_name = "JARVIS"
    browser = DriveBrowser(lambda: bridge._commands_paused)
    bridge.ui._win._dashboard.drive_browser = browser
    bridge._ai_cancel = Event()
    permissions = Mock()
    permissions.has.return_value = True
    confirm = Mock()
    backend = Mock()
    bridge.visual_navigator = VisualNavigator(permissions, confirm, backend)

    def send(command):
        JarvisBridge.handle_command(bridge, command, voice_turn=True)
        for _ in range(150):
            QTest.qWait(10)
            if not browser.busy:
                break
        assert not browser.busy
    # Both handlers share the real voice/text entry point after the merge.
    plan = "visual preview Notepad | click File | expect Open"
    send(plan)
    bridge._log_answer.assert_called_once()
    assert "Preview only" in bridge._log_answer.call_args.args[0]
    backend.assert_not_called()
    confirm.assert_not_called()
    with TemporaryDirectory() as temp:
        root = Path(temp)
        send("show my drives")
        assert not browser.tree.rootIndex().isValid()
        send(f'open folder "{root}"')
        send('create file "draft.txt" in "."')
        assert (root / "draft.txt").is_file(), browser.notice.text()
        send('rename file "draft.txt" to "final.txt"')
        assert (root / "final.txt").is_file()
        with patch.object(QMessageBox, "question", return_value=QMessageBox.StandardButton.No):
            send('recycle file "final.txt"')
        assert (root / "final.txt").exists()
        bridge._commands_paused = True
        calls_before = bridge._log_answer.call_count
        send(plan)
        assert bridge._log_answer.call_count == calls_before
        send('rename file "final.txt" to "paused.txt"')
        assert not (root / "paused.txt").exists()
        bridge._commands_paused = False
        browser.show_drives()
    panel = WindowsToolsDialog(None, bridge.app_control, Mock(), lambda *_: "test", Mock(), lambda: False)
    bridge._windows_tools = panel
    with patch("core.windows_tools.list_windows_switches", return_value=[("Night light", "On", True),
                                                                         ("Managed option", "Off", False)]) as read:
        JarvisBridge._windows_tools_command(bridge, "list switches in Display")
        for _ in range(150):
            QTest.qWait(10)
            if panel._work is None:
                break
        assert panel.setting_name.currentText() == "Night light", panel._feedback.text()
        assert "Managed option — Off (disabled)" in panel._feedback.text()
        read.assert_called_once()
    panel.close()
    browser.close()
    app.processEvents()


if __name__ == "__main__":
    if sys.argv[1:] == ["--desktop"]:
        exercise()
    else:
        unittest.main()
