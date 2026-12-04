"""Exercise the microphone handoff with fake audio and model inference."""
import queue
import sys
import tempfile
import threading
import time
import unittest
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from voice_control import VoiceController


class FakeMicrophone:
    SAMPLE_RATE = 48000

    def __init__(self, events, frames):
        self.events = events
        self.CHUNK = frames
        self.mode = "wake" if frames == 1280 else "command"
        self.stream = self

    def __enter__(self):
        self.events.put((self.mode, "open"))
        return self

    def __exit__(self, *_):
        self.events.put((self.mode, "close"))

    def read(self, frames):
        time.sleep(0.005)
        return bytes(frames * 2)


class WakeListeningTests(unittest.TestCase):
    def setUp(self):
        self.events = queue.Queue()
        self.results = queue.Queue()
        self.activities = queue.Queue()
        self.playing = threading.Event()
        engine = self.engine = Mock()
        engine.getProperty.return_value = []
        engine.say.side_effect = lambda _text: self.playing.set()
        engine.isBusy.side_effect = self.playing.is_set
        engine.stop.side_effect = self.playing.clear
        self.start_patch(patch("voice_control.pyttsx3", SimpleNamespace(init=lambda: engine)))
        self.controller = VoiceController(
            self.results.put,
            review_required=True,
            on_activity=lambda channel, state: self.activities.put((channel, state)),
        )
        self.start_patch(patch.dict("os.environ", {"JARVIS_STT_PROVIDER": "google"}))
        self.start_patch(patch("voice_control.play_wave"))
        self.start_patch(patch("voice_control.selected_provider", return_value=("", {})))
        self.start_patch(patch.object(
            self.controller, "_microphone", side_effect=lambda frames: FakeMicrophone(self.events, frames)
        ))
        numpy = SimpleNamespace(int16=object(), frombuffer=lambda data, dtype: data)
        self.start_patch(patch.dict(sys.modules, {"numpy": numpy}))

        self.trigger = threading.Event()
        self.model = Mock()
        self.model.predict.side_effect = lambda data: {"hey_jarvis": float(self.trigger.is_set())}
        self.load_model = self.start_patch(patch("core.mark_lvi_wake_word.load_model", return_value=self.model))
        self.recognizer = Mock()
        self.recognizer.recognize_google.return_value = "time"
        self.start_patch(patch("voice_control.sr", SimpleNamespace(Recognizer=lambda: self.recognizer)))
        self.addCleanup(self.close_controller)

    def start_patch(self, patcher):
        self.addCleanup(patcher.stop)
        return patcher.start()

    def close_controller(self):
        self.controller.close()
        worker = self.controller._mic_thread
        if worker is not None:
            worker.join(timeout=2)
            self.assertFalse(worker.is_alive())
        self.controller._tts_thread.join(timeout=2)

    def check_events(self, *events):
        for event in events:
            self.assertEqual(self.events.get(timeout=2), event)

    def test_wake_hands_off_one_stream_and_rearms_after_review(self):
        self.controller.set_wake_word(True)
        self.check_events(("wake", "open"))
        self.trigger.set()
        self.check_events(("wake", "close"), ("command", "open"), ("command", "close"))
        self.assertEqual(self.results.get(timeout=2), "time")
        self.recognizer.adjust_for_ambient_noise.assert_not_called()
        self.assertEqual(len(self.model.predict.call_args.args[0]), 2560)
        self.trigger.clear()
        with self.assertRaises(queue.Empty):
            self.events.get(timeout=0.1)
        self.controller.finish_review()
        self.check_events(("wake", "open"))
        self.load_model.assert_called_once()

    def test_hud_gets_live_input_level_and_returns_to_idle_after_capture(self):
        levels = []
        self.controller._on_level = levels.append
        self.recognizer.listen.side_effect = lambda source, **_: source.stream.read(1024)
        signal = b"\x00\x10" * 1024
        with patch.object(FakeMicrophone, "read", return_value=signal):
            self.controller.listen_once()
            self.assertEqual(self.results.get(timeout=2), "time")
            seen = []
            while len(seen) < 3:
                channel, state = self.activities.get(timeout=2)
                if channel == "input":
                    seen.append(state)
            self.assertEqual(seen, ["LISTENING", "PROCESSING", "READY"])
            self.assertEqual(levels, [0.5, 0.0])

    def test_push_to_talk_has_priority_and_mute_cancels_capture(self):
        recording = threading.Event()

        def listen(source, **_):
            recording.set()
            while True:
                source.stream.read(source.CHUNK)

        self.recognizer.listen.side_effect = listen
        self.controller.set_wake_word(True)
        self.check_events(("wake", "open"))
        self.controller.listen_once()
        self.check_events(("wake", "close"), ("command", "open"))
        self.assertTrue(recording.wait(timeout=2))
        self.controller.set_muted(True)
        self.check_events(("command", "close"))
        self.recognizer.recognize_google.assert_not_called()
        self.controller.listen_once()
        self.controller.toggle_wake_pause()
        self.controller.set_muted(False)
        with self.assertRaises(queue.Empty):
            self.events.get(timeout=0.1)
        self.controller.toggle_wake_pause()
        self.check_events(("wake", "open"))
        self.controller.set_wake_word(False)
        self.check_events(("wake", "close"))

    def test_missing_wake_model_leaves_manual_voice_available(self):
        self.load_model.side_effect = RuntimeError("model unavailable")
        status = threading.Event()
        self.controller.on_status = lambda msg: status.set() if msg.startswith("Wake word disabled:") else None
        self.controller.set_wake_word(True)
        self.assertTrue(status.wait(timeout=2))
        self.assertFalse(self.controller.wake_state()["enabled"])
        self.controller.listen_once()
        self.check_events(("command", "open"), ("command", "close"))
        self.assertEqual(self.results.get(timeout=2), "time")

    def test_wake_listening_waits_for_spoken_reply(self):
        self.controller.set_wake_word(True)
        self.check_events(("wake", "open"))
        self.controller.speak("Ready, Sir.")
        self.assertTrue(self.playing.wait(timeout=2))
        self.check_events(("wake", "close"))
        with self.assertRaises(queue.Empty):
            self.events.get(timeout=0.1)
        self.controller.stop()
        self.check_events(("wake", "open"))

    def test_voice_chat_reopens_after_review_and_reply(self):
        self.controller.set_voice_chat(True)
        self.check_events(("command", "open"), ("command", "close"))
        self.assertEqual(self.results.get(timeout=2), "time")
        self.controller.speak("It is noon.")
        self.controller.finish_review()
        self.assertTrue(self.playing.wait(timeout=2))
        with self.assertRaises(queue.Empty):
            self.events.get(timeout=0.1)
        self.controller.stop()
        self.check_events(("command", "open"), ("command", "close"))
        self.controller.set_voice_chat(False)

    def test_always_on_mic_activated_during_startup_waits_for_playback(self):
        self.controller.speak("Startup greeting.", selection=("system-tts", {}))
        self.assertTrue(self.playing.wait(timeout=2))
        self.controller.set_voice_chat(True)
        with self.assertRaises(queue.Empty):
            self.events.get(timeout=.1)
        self.playing.clear()
        self.check_events(("command", "open"), ("command", "close"))
        self.assertEqual(self.results.get(timeout=2), "time")

    def test_resuming_playback_cancels_background_capture(self):
        def listen(source, **_):
            while True:
                source.stream.read(source.CHUNK)

        self.recognizer.listen.side_effect = listen
        self.controller.speak("Startup greeting.", selection=("system-tts", {}))
        self.assertTrue(self.playing.wait(timeout=2))
        self.controller.pause_speech()
        self.controller.set_voice_chat(True)
        self.check_events(("command", "open"))
        self.controller.resume_speech()
        self.check_events(("command", "close"))
        self.recognizer.recognize_google.assert_not_called()

    def test_always_listening_retries_temporary_recognition_failure(self):
        self.recognizer.recognize_google.side_effect = [OSError("Temporary service outage"), "time"]
        with patch("voice_control.get_state", return_value={"stt_language": "en-IN"}):
            self.controller.set_voice_chat(True)
            self.assertEqual(self.results.get(timeout=4), "time")
            self.assertTrue(self.controller.voice_chat_enabled())
            self.assertEqual(self.recognizer.recognize_google.call_args.kwargs["language"], "en-IN")
            self.controller.set_voice_chat(False)

    def test_push_to_talk_can_interrupt_studio_preparation(self):
        preparing = threading.Event()
        release = threading.Event()
        played = threading.Event()

        def render(*_, **_kw):
            preparing.set()
            release.wait(2)
            return b"audio"

        def play(_audio, _device, cancelled, _on_level, **_):
            if not cancelled():
                played.set()

        with patch("voice_control.render_studio", side_effect=render), patch("voice_control.play_wave", side_effect=play):
            self.controller.speak("Studio voice.", selection=("studio-tts", {}))
            try:
                self.assertTrue(preparing.wait(2))
                self.controller.listen_once()
                self.check_events(("command", "open"), ("command", "close"))
                self.assertEqual(self.results.get(timeout=2), "time")
            finally:
                release.set()
                self.close_controller()
        self.assertFalse(played.is_set())

    def test_studio_failure_uses_system_speech(self):
        with patch("voice_control.render_studio", side_effect=OSError("offline")):
            self.controller.speak("System fallback.", selection=("studio-tts", {}))
            self.assertTrue(self.playing.wait(2))

    def test_system_speech_pause_and_resume_restart_interrupted_utterance(self):
        self.controller.speak("Saved utterance.")
        self.assertTrue(self.playing.wait(2))
        self.controller.pause_speech()
        until = time.monotonic() + 2
        while self.playing.is_set() and time.monotonic() < until:
            time.sleep(0.005)
        self.assertFalse(self.playing.is_set())
        self.controller.resume_speech()
        self.assertTrue(self.playing.wait(2))
        self.assertEqual(self.engine.say.call_count, 2)

    def test_spoken_confirmation_uses_separate_callback_during_review(self):
        confirmations = queue.Queue()
        self.controller.on_confirmation = confirmations.put
        self.controller.listen_once()
        self.check_events(("command", "open"), ("command", "close"))
        self.assertEqual(self.results.get(timeout=2), "time")
        self.recognizer.recognize_google.return_value = "confirm command"
        self.assertTrue(self.controller.listen_for_confirmation())
        self.check_events(("command", "open"), ("command", "close"))
        self.assertEqual(confirmations.get(timeout=2), "confirm command")
        self.assertTrue(self.results.empty())


class WakeModelSetupTests(unittest.TestCase):
    def test_retries_only_the_missing_onnx_download(self):
        from core.mark_lvi_wake_word import _download_onnx_models

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)

            def model(name):
                return {"model_path": str(root / f"{name}.tflite"),
                        "download_url": f"https://example.test/{name}.tflite"}

            package = SimpleNamespace(FEATURE_MODELS={"embedding": model("embedding_model")},
                                      MODELS={"hey_jarvis": model("hey_jarvis")})
            (root / "hey_jarvis.tflite").write_bytes(b"existing TFLite model")

            with patch.dict(sys.modules, {"openwakeword": package}), patch("urllib.request.urlopen") as download:
                download.side_effect = [BytesIO(b"embedding"), OSError("download interrupted")]
                with self.assertRaises(OSError):
                    _download_onnx_models()
                self.assertFalse((root / "hey_jarvis.onnx").exists())
                download.reset_mock()
                download.side_effect = None
                download.return_value = BytesIO(b"wake model")
                _download_onnx_models()
                download.assert_called_once_with("https://example.test/hey_jarvis.onnx", timeout=30)
                self.assertEqual((root / "hey_jarvis.onnx").read_bytes(), b"wake model")


if __name__ == "__main__":
    unittest.main()
