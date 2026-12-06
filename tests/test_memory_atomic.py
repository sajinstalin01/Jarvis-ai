import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from memory import memory_manager


class MemoryAtomicTests(unittest.TestCase):
    def test_remember_and_forget(self):
        with tempfile.TemporaryDirectory() as directory:
            file = Path(directory) / "memory.json"
            with patch.object(memory_manager, "FILE", file):
                memory_manager.remember("name", "value")
                self.assertEqual(memory_manager.all_entries_for_ui()[0]["value"], "value")
                self.assertTrue(memory_manager.forget("name"))
                self.assertEqual(memory_manager.all_entries_for_ui(), [])
                self.assertEqual(list(file.parent.glob("*.tmp")), [])

    def test_corruption_does_not_get_overwritten(self):
        with tempfile.TemporaryDirectory() as directory:
            file = Path(directory) / "memory.json"
            file.write_text("{broken", encoding="utf-8")
            with patch.object(memory_manager, "FILE", file):
                with self.assertRaises(ValueError):
                    memory_manager.remember("name", "value")
                self.assertEqual(file.read_text(encoding="utf-8"), "{broken")

    def test_mixed_legacy_entries_remain_recoverable(self):
        with tempfile.TemporaryDirectory() as directory:
            file = Path(directory) / "memory.json"
            file.write_text('[null, {"key":"old","value":"kept"}, 7]', encoding="utf-8")
            with patch.object(memory_manager, "FILE", file):
                memory_manager.remember("new", "value")
                self.assertEqual({row["key"] for row in memory_manager.all_entries_for_ui()}, {"old", "new"})
