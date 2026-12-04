import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from app_permissions import (
    PERMISSION_INFO,
    PermissionStore,
    filter_installed_apps,
    resolve_permission,
    validate_typing_text,
)


class PermissionStoreTests(unittest.TestCase):
    def test_pc_control_capabilities_are_enabled_by_default(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = PermissionStore(Path(tmp) / "permissions.json")
            self.assertTrue(store.has("read"))
            self.assertTrue(store.has("launch"))
            self.assertFalse(store.has("type"))
            self.assertFalse(store.has("message"))
            self.assertFalse(store.has("call"))
            for capability in ("desktop_input", "window_control", "system_settings", "system_power"):
                self.assertTrue(store.has(capability), capability)


    def test_v1_permissions_migrate_pc_controls_to_default_enabled(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "permissions.json"
            path.write_text(json.dumps({
                "version": 1,
                "permissions": {
                    "desktop_input": False, "window_control": False,
                    "system_settings": False, "system_power": False,
                    "type_text": False, "draft_message": False, "prepare_call": False,
                },
            }), encoding="utf-8")
            store = PermissionStore(path)
            for capability in ("desktop_input", "window_control", "system_settings", "system_power"):
                self.assertTrue(store.has(capability), capability)
            self.assertFalse(store.has("type_text"))
            self.assertFalse(store.has("draft_message"))
            self.assertFalse(store.has("prepare_call"))
            self.assertEqual(json.loads(path.read_text(encoding="utf-8"))["version"], 3)

    def test_permission_change_persists_and_reloads(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "permissions.json"
            store = PermissionStore(path)
            self.assertTrue(store.set("type", True))
            self.assertTrue(PermissionStore(path).has("type"))
            data = json.loads(path.read_text(encoding="utf-8"))
            self.assertIs(data["permissions"]["type_text"], True)

    def test_unavailable_permissions_directory_does_not_block_initialization(self):
        with tempfile.TemporaryDirectory() as tmp:
            blocked = Path(tmp) / "existing-file"
            blocked.write_text("keep this file", encoding="utf-8")
            store = PermissionStore(blocked / "permissions.json")
            self.assertFalse(store.has("type"))
            with self.assertRaises(OSError):
                store.set("type", True)
            with self.assertRaises(OSError):
                store.set_all(True)
            self.assertFalse(store.has("type"))
            self.assertEqual(blocked.read_text(encoding="utf-8"), "keep this file")

    def test_failed_permission_replace_keeps_last_saved_settings(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "permissions.json"
            store = PermissionStore(path)
            store.set("type", True)
            with patch.object(Path, "replace", side_effect=PermissionError("file is in use")):
                with self.assertRaises(PermissionError):
                    store.set("type", False)
            self.assertTrue(store.has("type"))
            self.assertTrue(PermissionStore(path).has("type"))
            self.assertEqual(list(Path(tmp).iterdir()), [path])
    def test_unknown_permission_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = PermissionStore(Path(tmp) / "permissions.json")
            self.assertFalse(store.set("everything_including_files", True))
            self.assertFalse(store.has("everything_including_files"))
            self.assertEqual(resolve_permission("send_message"), "draft_message")

    def test_grant_all_covers_only_documented_capabilities(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = PermissionStore(Path(tmp) / "permissions.json")
            store.set_all(True)
            self.assertTrue(all(store.has(key) for key in PERMISSION_INFO))
            self.assertNotIn("read_all_files", PERMISSION_INFO)
            self.assertNotIn("auto_send_message", PERMISSION_INFO)
            self.assertNotIn("auto_place_call", PERMISSION_INFO)

    def test_bad_settings_restore_safe_defaults(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "permissions.json"
            path.write_text("{not valid", encoding="utf-8")
            store = PermissionStore(path)
            self.assertFalse(store.has("type_text"))
            self.assertFalse(store.has("draft_message"))
            self.assertFalse(store.has("prepare_call"))



    def test_v2_permission_file_migrates_pc_controls_once(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "permissions.json"
            path.write_text(json.dumps({
                "version": 2,
                "permissions": {
                    "desktop_input": False, "window_control": False,
                    "system_settings": False, "system_power": False,
                    "type_text": False, "draft_message": False, "prepare_call": False,
                },
            }), encoding="utf-8")
            store = PermissionStore(path)
            for capability in ("desktop_input", "window_control", "system_settings", "system_power"):
                self.assertTrue(store.has(capability), capability)
            self.assertFalse(store.has("type_text"))
            self.assertEqual(json.loads(path.read_text(encoding="utf-8"))["version"], 3)
            store.set("desktop_input", False)
            self.assertFalse(PermissionStore(path).has("desktop_input"))

class AppDiscoveryTests(unittest.TestCase):
    def test_filter_searches_names_without_exposing_app_ids(self):
        rows = [
            ("WhatsApp", "package.whatsapp!App"),
            ("Telegram Desktop", "package.telegram!App"),
            ("WhatsApp", "duplicate.id"),
            ("Paint", "mspaint.exe"),
        ]
        self.assertEqual(
            filter_installed_apps(rows, "whats"),
            ["WhatsApp"],
        )
        self.assertEqual(
            filter_installed_apps(rows),
            ["Paint", "Telegram Desktop", "WhatsApp"],
        )

    def test_typing_rejects_empty_control_characters_and_overlong_text(self):
        self.assertFalse(validate_typing_text("   ")[0])
        self.assertFalse(validate_typing_text("hello\nworld")[0])
        self.assertFalse(validate_typing_text("x" * 1001)[0])
        self.assertTrue(validate_typing_text("hello, world!")[0])


if __name__ == "__main__":
    unittest.main()
