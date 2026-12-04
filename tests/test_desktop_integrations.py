"""Test the new voice, preferences and plugin integration without hardware."""
import base64
import io
import json
import shutil
import tempfile
import unittest
import wave
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError

from core.audio_devices import WAKE_CHIME, play_wave
from core.studio_speech import render_studio
from features.hub import FeatureHub
from memory import config_manager
from providers.registry import build, selected


ROOT = Path(__file__).resolve().parents[1]


class DesktopIntegrationTests(unittest.TestCase):
    def test_playback_asset_is_valid_pcm_and_uses_selected_output(self):
        with wave.open(str(WAKE_CHIME), "rb") as cue:
            self.assertEqual((cue.getnchannels(), cue.getsampwidth(), cue.getframerate()), (1, 2, 24_000))
            self.assertLess(cue.getnframes() / cue.getframerate(), 0.5)
        with patch("core.audio_devices._play_pcm") as playback:
            play_wave(WAKE_CHIME.read_bytes(), "Headphones")
            self.assertEqual(playback.call_args.args[4], "Headphones")
            play_wave(WAKE_CHIME, cancelled=lambda: True)
            playback.assert_called_once()

    def test_studio_request_uses_existing_key_and_extracts_wav(self):
        cue = WAKE_CHIME.read_bytes()
        payload = {"output_audio": {"data": base64.b64encode(cue).decode(), "mime_type": "audio/wav"}}
        with patch("core.api_key_manager.get_api_keys", return_value=["fake-key"]), patch(
            "core.studio_speech.urlopen", return_value=io.BytesIO(json.dumps(payload).encode())
        ) as request:
            self.assertEqual(render_studio("Ready.", {"voice_id": "Charon"}), cue)
        sent = request.call_args.args[0]
        self.assertEqual(sent.get_header("X-goog-api-key"), "fake-key")
        config = json.loads(sent.data)
        self.assertFalse(config["store"])
        self.assertEqual(config["generation_config"]["speech_config"][0]["voice"], "Charon")

    def test_studio_retries_the_next_configured_key(self):
        failure = HTTPError("https://generativelanguage.googleapis.com/", 400, "Bad Request", {},
                            io.BytesIO(b'{"error":{"reason":"API_KEY_INVALID"}}'))
        pcm = b"\x01\x02" * 8
        response = io.BytesIO(json.dumps({"steps": [{"type": "model_output", "content": [
            {"type": "audio", "data": base64.b64encode(pcm).decode(), "mime_type": "audio/L16;rate=24000"}
        ]}]}).encode())
        with patch("core.api_key_manager.get_api_keys", return_value=["old-key", "backup-key"]), patch(
            "core.studio_speech.urlopen", side_effect=[failure, response]
        ) as request:
            with wave.open(io.BytesIO(render_studio("Ready.", {})), "rb") as result:
                self.assertEqual(result.getframerate(), 24000)
                self.assertEqual(result.readframes(result.getnframes()), pcm)
        self.assertEqual(request.call_args.args[0].get_header("X-goog-api-key"), "backup-key")

    def test_studio_falls_back_from_retired_model_and_uses_legacy_generate_content(self):
        old_model = HTTPError("https://generativelanguage.googleapis.com/", 404, "Not Found", {},
                              io.BytesIO(b'{"error":{"message":"Model not found"}}'))
        audio = base64.b64encode(WAKE_CHIME.read_bytes()).decode()
        response = io.BytesIO(json.dumps({"output_audio": {"data": audio}}).encode())
        with patch("core.api_key_manager.get_api_keys", return_value=["configured-key"]), patch(
            "core.studio_speech.urlopen", side_effect=[old_model, response]
        ) as request:
            self.assertEqual(render_studio("Ready.", {"model": "gemini-2.5-flash-preview-tts"}), WAKE_CHIME.read_bytes())
        first, second = [call.args[0] for call in request.call_args_list]
        self.assertIn(":generateContent", first.full_url)
        self.assertIn("/interactions", second.full_url)

    def test_gemini_switches_models_after_empty_audio_and_quota_error(self):
        audio = base64.b64encode(WAKE_CHIME.read_bytes()).decode()
        limit = HTTPError("https://generativelanguage.googleapis.com/", 429, "Limit", {}, io.BytesIO(b"{}"))
        with patch("core.api_key_manager.get_api_keys", return_value=["fixture-key"]), patch(
            "core.studio_speech._request", side_effect=[
                {"output_audio": {"data": "broken"}}, limit, {"output_audio": {"data": audio}}
            ]
        ) as request:
            self.assertEqual(render_studio("Ready.", {}), WAKE_CHIME.read_bytes())
        self.assertEqual(len({entry.args[0] for entry in request.call_args_list}), 3)

    def test_automatic_voice_can_use_elevenlabs_with_no_voice_id(self):
        from core.elevenlabs_speech import _default_voice, render_elevenlabs
        from providers.registry import speech_order

        _default_voice.cache_clear()
        self.addCleanup(_default_voice.cache_clear)
        with patch("core.api_key_manager.get_api_keys", side_effect=lambda name: ["fixture-key"] if name == "elevenlabs" else []), patch(
            "memory.config_manager.get_provider_config", return_value={}
        ), patch("core.elevenlabs_speech.urlopen", side_effect=[
            io.BytesIO(b'{"voices":[{"name":"George","category":"premade","voice_id":"voiceDefault123"}]}'),
            io.BytesIO(b"\x01\0" * 8),
        ]) as api:
            self.assertEqual([name for name, _ in speech_order(("", {}))], ["elevenlabs-tts", "system-tts"])
            self.assertEqual([name for name, _ in speech_order(("system-tts", {}))], ["system-tts"])
            with wave.open(io.BytesIO(render_elevenlabs("Ready.", {}))) as speech:
                self.assertEqual(speech.getnframes(), 8)
        self.assertIn("/voiceDefault123?", api.call_args.args[0].full_url)
        self.assertEqual(json.loads(api.call_args.args[0].data)["model_id"], "eleven_flash_v2_5")

    def test_provider_selection_round_trip_and_background_adapter(self):
        with tempfile.TemporaryDirectory() as directory, patch.object(
            config_manager, "FILE", Path(directory) / "preferences.json"
        ):
            config_manager.save_provider_selection({"llm": "gemini", "tts": "studio-tts"},
                                                   {"gemini": {"model": "selected-model"}})
            self.assertEqual(selected("llm"), ("gemini", {"model": "selected-model"}))
            self.assertEqual(selected("stt"), ("", {}))
            with patch("jarvis_ai.generate_response", return_value=("Reply", "GEMINI")) as chat:
                provider, settings = selected("llm")
                self.assertEqual(build(provider, settings).complete([{"role": "user", "content": "Question"}]),
                                 ("Reply", []))
            self.assertEqual(chat.call_args.kwargs["gemini_model"], "selected-model")
            self.assertEqual(chat.call_args.kwargs["groq_key"], "")

    def test_bundled_plugin_uses_settings_and_respects_disabled_state(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            shutil.copytree(ROOT / "plugins" / "quick-status", root / "plugins" / "quick-status")
            with patch.object(config_manager, "FILE", root / "preferences.json"):
                hub = FeatureHub(root)
                self.assertIn("quick-status", hub.dispatch("plugins list"))
                config_manager.save_plugin_config("quick-status", {"title": "Work overview"})
                self.assertIn("Work overview", hub.dispatch("plugin quick-status run tasks"))
                self.assertEqual(hub.plugin_settings()[0]["values"]["title"], "Work overview")
                config_manager.save_plugin_enabled("Quick Status", False)
                self.assertIn("disabled", hub.dispatch("plugin quick-status run tasks"))
                self.assertEqual(hub.plugin_settings(), [])
