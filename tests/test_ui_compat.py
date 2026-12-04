import tempfile
import json
import unittest
from pathlib import Path

from memory import config_manager, memory_manager


class UICompatibilityTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        root = Path(self.temp.name)
        self.old_config_file = config_manager.FILE
        self.old_memory_file = memory_manager.FILE
        config_manager.FILE = root / "ui_settings.json"
        memory_manager.FILE = root / "long_term.json"

    def tearDown(self):
        config_manager.FILE = self.old_config_file
        memory_manager.FILE = self.old_memory_file
        self.temp.cleanup()

    def test_hud_settings_persist(self):
        config_manager.save_hud_style("core")
        self.assertEqual(config_manager.get_hud_style(), "core")
        config_manager.save_brief_enabled(True)
        self.assertTrue(config_manager.get_brief_enabled())

    def test_memory_panel_add_and_forget(self):
        memory_manager.remember("favorite_editor", "VS Code", "preferences")
        rows = memory_manager.all_entries_for_ui()
        self.assertEqual(rows[0]["key"], "favorite_editor")
        self.assertTrue(memory_manager.forget("favorite_editor", "preferences"))
        self.assertEqual(memory_manager.all_entries_for_ui(), [])

    def test_invalid_provider_and_plugin_settings_are_ignored_individually(self):
        data = {
            "pipeline": {"tts": ["invalid"], "llm": "groq"},
            "providers": {"groq": {"model": "valid-model"}, "studio-tts": None,
                          "elevenlabs-tts": {"voice_id": 123, "model": None, "enabled": [], "rate": 170}},
            "stt_language": {"invalid": True},
            "plugin_config": {"sample": None},
            "calendar_files": [None, "agenda.ics"],
        }
        config_manager.FILE.write_bytes(json.dumps(data).encode("utf-16"))
        from providers.registry import selected
        self.assertEqual(selected("tts"), ("", {}))
        self.assertEqual(selected("llm"), ("groq", {"model": "valid-model"}))
        self.assertEqual(config_manager.get_provider_config("elevenlabs-tts"), {"rate": 170})
        self.assertEqual(config_manager.get_provider_config("studio-tts"), {})
        self.assertEqual(config_manager.get_plugin_config("sample"), {})
        self.assertEqual(config_manager.get_state()["calendar_files"], ["agenda.ics"])
        self.assertEqual(config_manager.get_state()["stt_language"], "en-US")

    def test_settings_defaults_are_independent_between_reads(self):
        config_manager.get_state()["providers"]["discard"] = {"model": "test"}
        self.assertEqual(config_manager.get_provider_config("discard"), {})

    def test_legacy_memory_ignores_damaged_entries(self):
        memory_manager.FILE.write_text('[null, {"key": "editor", "value": "VS Code"}, 5]', encoding="utf-8")
        memory_manager.remember("music", "Jazz")
        self.assertEqual({entry["key"] for entry in memory_manager.all_entries_for_ui()}, {"editor", "music"})

if __name__ == "__main__":
    unittest.main()
