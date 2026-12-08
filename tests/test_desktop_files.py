import os
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from core.windows_tools import _visible_toggles
from features.desktop_files import FileRequest, apply_file_request, item_name, location, parse_file_request


class DesktopFileTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def test_voice_and_text_grammar_preserves_paths(self):
        req = parse_file_request(r'copy file "C:\Notes\Trip to India.txt" to "D:\Archive"')
        self.assertEqual(req, FileRequest("copy", r'"C:\Notes\Trip to India.txt"', r'"D:\Archive"', "file"))
        self.assertEqual(parse_file_request("open drive d").source, "D:\\")
        self.assertEqual(parse_file_request("open D drive").action, "browse")
        self.assertEqual(parse_file_request("show my drives").action, "drives")
        self.assertEqual(parse_file_request("show file notes.txt").action, "reveal")
        for command in ("open file explorer", "open file manager", "should I delete file notes.txt?"):
            self.assertIsNone(parse_file_request(command))

    def test_create_rename_and_collisions(self):
        for command in ('create folder "Work files" in "."', 'create file "notes.txt" in "Work files"',
                        'rename file "Work files/notes.txt" to "ideas.txt"'):
            apply_file_request(parse_file_request(command), self.root)
        original = self.root / "Work files" / "ideas.txt"
        self.assertTrue(original.is_file())
        with self.assertRaises(FileExistsError):
            apply_file_request(parse_file_request('create file "ideas.txt" in "Work files"'), self.root)
        self.assertTrue(original.is_file())
        for name in ("../escape.txt", "CON", "name:stream", "."):
            with self.assertRaises(ValueError):
                item_name(name)
        with self.assertRaises(ValueError):
            location("relative", None)

    def test_transfer_and_recycle_validate_before_acting(self):
        folder = self.root / "source"
        folder.mkdir()
        (folder / "inside").mkdir()
        with patch("features.desktop_files.shell_transfer") as transfer:
            with self.assertRaises(ValueError):
                apply_file_request(FileRequest("move", "source", "source/inside", "folder"), self.root)
            transfer.assert_not_called()
        with patch("features.desktop_files.QFile.moveToTrash", return_value=(False, "")) as trash:
            with self.assertRaises(ValueError):
                apply_file_request(FileRequest("recycle", str(self.root.anchor), kind="folder"), self.root)
            trash.assert_not_called()
            with self.assertRaises(OSError):
                apply_file_request(FileRequest("recycle", str(folder), kind="folder"), self.root)
            trash.assert_called_once_with(str(folder))
            self.assertTrue(folder.exists())

    @unittest.skipUnless(os.name == "nt", "Windows Shell transfer")
    def test_windows_shell_copies_and_moves_a_fixture(self):
        original = self.root / "fixture.txt"
        original.write_text("fixture", encoding="utf8")
        for name in ("copies", "moves"):
            (self.root / name).mkdir()
        for action, folder in (("copy", "copies"), ("move", "moves")):
            apply_file_request(FileRequest(action, original.name, folder, "file"), self.root)
            self.assertEqual((self.root / folder / original.name).read_text(encoding="utf8"), "fixture")
        self.assertFalse(original.exists())

    def test_settings_inventory_is_read_only_and_keeps_disabled_switches(self):
        def item(name, visible, enabled):
            return SimpleNamespace(element_info=SimpleNamespace(name=name), is_visible=lambda: visible,
                                   is_enabled=lambda: enabled, iface_toggle=Mock(CurrentToggleState=0))
        rows = [item("Night light", True, True), item("Managed switch", True, False), item("Hidden", False, True)]
        visible = list(_visible_toggles(rows, None, ValueError))
        self.assertEqual([(name, enabled) for name, _, enabled in visible], [("Night light", True), ("Managed switch", False)])
        self.assertEqual([name for name, _, _ in _visible_toggles(rows, "night light", ValueError)], ["Night light"])
        for row in rows:
            row.iface_toggle.Toggle.assert_not_called()
