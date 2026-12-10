"""Verify startup recovery without changing the user's local data."""
import importlib.util
import os
from pathlib import Path
import subprocess
import sys
from textwrap import dedent
from types import SimpleNamespace
import unittest
from unittest.mock import patch


@unittest.skipUnless(importlib.util.find_spec("PyQt6"), "PyQt6 startup tests")
class StartupRecoveryTests(unittest.TestCase):
    def test_successful_qt_repair_returns_the_reloaded_classes(self):
        import jarvis

        qt = (object(), object(), object(), object())
        with patch.dict(os.environ, {"JARVIS_DISABLE_PYQT6_AUTO_REPAIR": "0"}), patch.object(
            jarvis, "_load_pyqt6", side_effect=[ImportError("fixture"), qt]
        ), patch.object(jarvis, "_repair_pyqt6_install",
                        return_value=SimpleNamespace(returncode=0, stdout="", stderr="")) as repair:
            self.assertEqual(jarvis._ensure_pyqt6(), qt)
        repair.assert_called_once_with()

    def test_packaged_app_does_not_restart_itself_to_repair_qt(self):
        import jarvis

        with patch.object(sys, "frozen", True, create=True), patch.object(
            jarvis, "_load_pyqt6", side_effect=ImportError("fixture")
        ), patch.object(jarvis, "_repair_pyqt6_install") as repair:
            with self.assertRaisesRegex(SystemExit, "Reinstall the packaged application"):
                jarvis._ensure_pyqt6()
        repair.assert_not_called()

    def test_main_launches_with_invalid_settings_and_corrupt_database_files(self):
        self._run_startup_fixture("damaged_files")

    def test_damaged_task_table_keeps_dashboard_open(self):
        self._run_startup_fixture("damaged_task_table")

    def _run_startup_fixture(self, scenario):
        script = dedent("""
            from contextlib import ExitStack
            from pathlib import Path
            from tempfile import TemporaryDirectory
            from unittest.mock import patch
            import sys
            from PyQt6.QtCore import QTimer
            from PyQt6.QtWidgets import QApplication

            import app_permissions
            import font_manager
            import jarvis
            import ui
            from features.hub import FeatureHub
            from jarvis_services import JarvisStore
            from memory import config_manager

            with TemporaryDirectory() as directory, ExitStack() as stack:
                root = Path(directory)
                prefs = root / "prefs.json"
                identity = root / "identity.json"
                identity.write_text('{"assistant_name": 42, "ui_color": {"value": "#123456"}}', encoding="utf-8")
                prefs.write_text('{"providers": null, "pipeline": {"tts": []}, '
                                 '"holographic_hud": {"startup": false, "startup_voice": false}}', encoding="utf-8")
                fonts = root / "fonts.json"
                fonts.write_bytes(bytes([255, 0]))
                data = root / "jarvis_data"
                data.mkdir()
                chat_database = data / "jarvis.sqlite3"
                damaged_task_table = sys.argv[1] == "damaged_task_table"
                if damaged_task_table:
                    hub = FeatureHub(root)
                    hub.task_add("Fixture task")
                    with hub.db() as connection:
                        page_size = connection.execute("PRAGMA page_size").fetchone()[0]
                        task_page = connection.execute(
                            "SELECT rootpage FROM sqlite_master WHERE name='tasks'"
                        ).fetchone()[0]
                    with hub.dbpath.open("r+b") as database:
                        database.seek((task_page - 1) * page_size)
                        database.write(bytes([0]))
                    originals = [hub.dbpath]
                else:
                    originals = [chat_database, data / "features.sqlite3", data / "system_watch.sqlite3"]
                    for path in originals:
                        path.write_bytes(b"Damaged database fixture")
                original_bytes = {path: path.read_bytes() for path in originals}

                for module, setting, value in (
                    (jarvis, "ROOT", root), (ui, "API_FILE", identity), (config_manager, "FILE", prefs),
                    (font_manager, "SETTINGS_FILE", fonts), (app_permissions, "DEFAULT_PERMISSION_FILE", root / "permissions.json"),
                ):
                    stack.enter_context(patch.object(module, setting, value))
                stack.enter_context(patch.object(jarvis, "JarvisStore", lambda path=chat_database: JarvisStore(path)))
                stack.enter_context(patch.object(jarvis.JarvisBridge, "_refresh_private_vpn"))
                stack.enter_context(patch("voice_control.pyttsx3", None))
                stack.enter_context(patch("command_dashboard.CommandDashboard.scan_dock"))
                stack.enter_context(patch("system_tray.install_system_tray", return_value=None))
                stack.enter_context(patch("core.api_key_manager.get_api_keys", return_value=[]))
                stack.enter_context(patch("jarvis.get_api_keys", return_value=[]))
                stack.enter_context(patch("memory.memory_manager.legacy_archive", return_value=([], [], False)))

                finished = []
                failures = []
                original_bridge = jarvis.JarvisBridge

                class TestBridge(original_bridge):
                    def __init__(self, handle):
                        super().__init__(handle)
                        QTimer.singleShot(25, self.check_startup)

                    def check_startup(self):
                        try:
                            assert self.ui._win.isVisible()
                            assert self.ui._win._assistant_name == "JARVIS"
                            if damaged_task_table:
                                dashboard = self.ui._win._dashboard
                                dashboard.refresh()
                                assert "Task list unavailable" in dashboard._task_lines[0].text()
                                assert self._session_storage is None
                            else:
                                assert self._session_storage is not None
                                assert self._feature_hub.dashboard_tasks() == []
                            self.store.remember("fixture note")
                            assert self.store.memory_count() == 1
                            assert self._feature_hub.system_watch is self.system_watch
                            assert all(path.read_bytes() == content for path, content in original_bytes.items())
                            from settings_hub import EngineSettingsDialog
                            dialog = EngineSettingsDialog(self.ui._win)
                            dialog.close()
                            finished.append(self)
                        except BaseException as error:
                            failures.append(error)
                        finally:
                            QApplication.instance().quit()

                stack.enter_context(patch.object(jarvis, "JarvisBridge", TestBridge))
                jarvis.main()
                if failures:
                    raise failures[0]
                assert len(finished) == 1 and finished[0]._reminder_stop.is_set()
                print("JARVIS recovered and shut down")
        """)
        environment = {**os.environ, "QT_QPA_PLATFORM": "offscreen", "JARVIS_DISABLE_PYQT6_AUTO_REPAIR": "1"}
        if os.name == "nt":
            environment.setdefault("QT_QPA_FONTDIR", str(Path(os.environ.get("SystemRoot", r"C:\Windows")) / "Fonts"))
        result = subprocess.run([sys.executable, "-X", "faulthandler", "-c", script, scenario],
                                cwd=Path(__file__).resolve().parents[1], env=environment, timeout=35,
                                capture_output=True, text=True, encoding="utf-8", errors="replace", check=False)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("JARVIS recovered and shut down", result.stdout)
