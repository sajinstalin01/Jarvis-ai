import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from core.api_key_manager import (
    check_all_api_keys, format_api_status, get_api_keys, mask_api_key, probe_api_key,
)


class ApiKeyManagerTests(unittest.TestCase):
    def test_unlimited_style_key_sources_are_deduplicated_without_limit(self):
        env = {
            "GROQ_API_KEY": "primary-key",
            "GROQ_API_KEY_2": "second-key",
            "GROQ_API_KEY_9": "ninth-key",
            "GROQ_API_KEYS": '["list-key", "second-key"]',
        }
        config = {"api_keys": {"groq": ["config-key", "primary-key"]},
                  "groq_api_key": "legacy-key"}
        self.assertEqual(
            get_api_keys("groq", config=config, env=env),
            ["primary-key", "second-key", "ninth-key", "list-key", "config-key", "legacy-key"],
        )

    def test_legacy_single_key_fields_remain_supported(self):
        self.assertEqual(get_api_keys("gemini", config={"gemini_api_key": "gemini-test"},
                                      env={}), ["gemini-test"])

    def test_keys_are_only_masked_in_display(self):
        self.assertEqual(mask_api_key("private-secret-1234"), "••••1234")
        self.assertNotIn("private-secret", mask_api_key("private-secret-1234"))

    def test_live_probe_reports_valid_without_exposing_key(self):
        rows = check_all_api_keys(
            providers=["groq"],
            config={"api_keys": {"groq": ["private-key-1234"]}},
            env={},
            clients={"groq": lambda key: None},
        )
        self.assertEqual(rows[0]["status"], "VALID")
        self.assertEqual(rows[0]["key"], "••••1234")
        self.assertNotIn("private-key", format_api_status(rows))

    def test_invalid_key_classification(self):
        row = probe_api_key("gemini", "invalid-test-key",
                            clients={"gemini": lambda key: (_ for _ in ()).throw(RuntimeError("HTTP 401 unauthorized"))})
        self.assertEqual(row["status"], "INVALID")

    def test_invalid_gemini_key_is_distinguished_from_other_bad_requests(self):
        def invalid(_):
            raise RuntimeError("400 INVALID_ARGUMENT: API_KEY_INVALID secret-example")

        row = probe_api_key("gemini", "secret-example", clients={"gemini": invalid})
        self.assertEqual(row["status"], "INVALID")
        self.assertNotIn("secret-example", format_api_status([row]))
        self.assertEqual(mask_api_key("tiny"), "••••")

    def test_dotenv_reload_and_precedence_over_saved_key(self):
        with tempfile.TemporaryDirectory() as directory, patch.dict(os.environ, {}, clear=True):
            env_file = Path(directory) / ".env"
            env_file.write_text('export GEMINI_API_KEY="fresh" # comment\n'
                                'GEMINI_API_KEYS=["second", "third"] # backup\n'
                                'GOOGLE_API_KEY=alternate\n', encoding="utf-8-sig")
            config = {"gemini_api_key": "saved", "api_keys": {"gemini": ["pool"]}}
            with patch("core.api_key_manager.ENV_FILE", env_file):
                self.assertEqual(get_api_keys("gemini", config=config),
                                 ["fresh", "second", "third", "alternate", "pool", "saved"])
                env_file.write_text("GEMINI_API_KEY=rotated\n", encoding="utf-8")
                self.assertEqual(get_api_keys("gemini", config=config), ["rotated", "pool", "saved"])
                with patch.dict(os.environ, {"GEMINI_API_KEY": "process"}):
                    self.assertEqual(get_api_keys("gemini", config=config), ["process", "pool", "saved"])

    def test_damaged_environment_line_does_not_abort_startup(self):
        from core.api_key_manager import load_environment_defaults

        with tempfile.TemporaryDirectory() as directory, patch.dict(os.environ, {}, clear=True):
            path = Path(directory) / ".env"
            path.write_bytes(b"JARVIS_DAMAGED=bad\x00value\nJARVIS_VALID=ready\n")
            load_environment_defaults(path)
            self.assertNotIn("JARVIS_DAMAGED", os.environ)
            self.assertEqual(os.environ["JARVIS_VALID"], "ready")

    def test_saving_a_new_key_preserves_existing_pools(self):
        from core.api_key_manager import save_api_settings

        with tempfile.TemporaryDirectory() as directory, patch(
            "core.api_key_manager.API_FILE", Path(directory) / "keys.json"
        ):
            save_api_settings({"api_keys": {"groq": ["pool-key"]}, "assistant_name": "JARVIS"})
            save_api_settings({"gemini_api_key": "new-key"})
            self.assertEqual(get_api_keys("gemini", env={}), ["new-key"])
            self.assertEqual(get_api_keys("groq", env={}), ["pool-key"])

    def test_managed_provider_pools_can_add_and_remove_saved_keys(self):
        from core.api_key_manager import save_api_settings, save_key_pools, saved_api_keys

        with tempfile.TemporaryDirectory() as directory, patch(
            "core.api_key_manager.API_FILE", Path(directory) / "keys.json"
        ):
            save_api_settings({"gemini_api_key": "legacy", "groq_api_key": "unrelated"})
            save_key_pools({"gemini": ["first", "second", "first"]})
            self.assertEqual(saved_api_keys("gemini"), ["first", "second"])
            save_key_pools({"gemini": ["second"]})
            self.assertEqual(saved_api_keys("gemini"), ["second"])
            self.assertEqual(saved_api_keys("groq"), ["unrelated"])

    def test_elevenlabs_reads_its_own_credentials(self):
        self.assertEqual(get_api_keys("elevenlabs", config={}, env={"ELEVENLABS_API_KEY": "voice-key"}), ["voice-key"])
        self.assertEqual(get_api_keys("elevenlabs", config={}, env={"GEMINI_API_KEY": "text-key"}), [])

    def test_openweather_uses_its_own_key_and_checks_authentication(self):
        from openweather import WeatherError

        self.assertEqual(get_api_keys("openweather", config={}, env={"OPENWEATHER_API_KEY": "weather-key"}), ["weather-key"])
        with patch("openweather.probe_weather_key", side_effect=WeatherError("Rejected", 401)) as check:
            result = probe_api_key("openweather", "weather-key")
        self.assertEqual(result["status"], "INVALID")
        self.assertNotIn("weather-key", str(result))
        check.assert_called_once_with("weather-key", 12.0)


if __name__ == "__main__":
    unittest.main()
