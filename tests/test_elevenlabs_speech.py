"""ElevenLabs catalog discovery and synthesis regressions with simulated HTTP responses."""
import io
import json
import unittest
import wave
from urllib.error import HTTPError
from urllib.parse import parse_qs, urlsplit
from unittest.mock import patch

from core.api_key_manager import probe_api_key
from core.elevenlabs_speech import ElevenLabsError, load_catalog, normalize_voice_id, render_elevenlabs


def reply(data):
    return io.BytesIO(json.dumps(data).encode())


def rejected(code, status):
    return HTTPError("https://api.elevenlabs.io/", code, "Rejected", None,
                     reply({"detail": {"status": status, "message": "Sensitive details: fixture-secret"}}))


class ElevenLabsSpeechTests(unittest.TestCase):
    def test_catalog_follows_pages_and_only_lists_tts_models(self):
        with patch("core.api_key_manager.get_api_keys", return_value=["fixture-key"]), patch(
            "core.elevenlabs_speech.urlopen", side_effect=[
                reply({"voices": [{"voice_id": "VoiceIdAlpha", "name": "Zoe"}],
                       "has_more": True, "next_page_token": "page / 2"}),
                reply({"voices": [{"voice_id": "VoiceIdBeta", "name": "Amelia"},
                                  {"voice_id": "VoiceIdAlpha", "name": "Zoe"},
                                  {"voice_id": "invalid voice", "name": "Bad"}]}),
                reply([{"model_id": "eleven_v3", "name": "Eleven v3", "can_do_text_to_speech": True},
                       {"model_id": "scribe", "name": "Scribe", "can_do_text_to_speech": False}]),
            ],
        ) as api:
            voices, models, warnings = load_catalog()
        self.assertEqual([item.identifier for item in voices], ["VoiceIdBeta", "VoiceIdAlpha"])
        self.assertEqual([item.identifier for item in models], ["eleven_v3"])
        self.assertFalse(warnings)
        self.assertEqual(parse_qs(urlsplit(api.call_args_list[1].args[0].full_url).query)["next_page_token"], ["page / 2"])

    def test_voice_catalog_scope_error_is_distinct_from_bad_key(self):
        for code, status, expected in ((401, "missing_permissions", "LIMITED"), (401, "invalid_api_key", "INVALID")):
            with self.subTest(status=status), patch("core.elevenlabs_speech.urlopen", side_effect=rejected(code, status)):
                result = probe_api_key("elevenlabs", "fixture-secret")
                self.assertEqual(result["status"], expected)
                self.assertNotIn("fixture-secret", str(result))

    def test_voice_link_alternate_key_and_pcm_format_fallback(self):
        link = "https://elevenlabs.io/app/voice-library?voiceId=VoiceIdAlpha"
        self.assertEqual(normalize_voice_id(link), "VoiceIdAlpha")
        with self.assertRaises(ValueError):
            normalize_voice_id(link.replace("elevenlabs.io", "elevenlabs.io.example.com"))
        with patch("core.api_key_manager.get_api_keys", return_value=["first-fixture", "second-fixture"]), patch(
            "core.elevenlabs_speech.urlopen", side_effect=[
                rejected(404, "voice_not_found"), rejected(400, "invalid_output_format"), io.BytesIO(b"\x01\0" * 8)
            ],
        ) as api:
            audio = render_elevenlabs("Hello.", {"voice_id": link, "model": "eleven_v3"})
        with wave.open(io.BytesIO(audio)) as wav:
            self.assertEqual((wav.getframerate(), wav.getnframes()), (16000, 8))
        self.assertIn("/VoiceIdAlpha?output_format=pcm_16000", api.call_args.args[0].full_url)
        self.assertEqual(json.loads(api.call_args.args[0].data)["model_id"], "eleven_v3")
        self.assertEqual(api.call_args.args[0].get_header("Xi-api-key"), "second-fixture")

    def test_unavailable_voice_explains_how_to_fix_it(self):
        with patch("core.api_key_manager.get_api_keys", return_value=["fixture-secret"]), patch(
            "core.elevenlabs_speech.urlopen", side_effect=rejected(404, "voice_not_found"),
        ), self.assertRaises(ElevenLabsError) as context:
            render_elevenlabs("Hello.", {"voice_id": "VoiceIdAlpha"})
        self.assertIn("available in your account", str(context.exception))
        self.assertNotIn("fixture-secret", str(context.exception))
