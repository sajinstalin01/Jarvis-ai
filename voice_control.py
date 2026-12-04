"""Reliable microphone input and serialized local speech output for JARVIS.

Audio capture is isolated in a worker. TTS is owned by one dedicated worker
thread so pyttsx3/COM engines are never initialized on the Qt thread and then
used from unrelated threads. Device selection is optional and name-based.
"""
from __future__ import annotations

import os
import queue
import re
import threading
import time
from typing import Callable

from core.audio_devices import WAKE_CHIME, measure_input, open_input, pcm_level, play_wave
from core.studio_speech import render_studio
from core.elevenlabs_speech import render_elevenlabs
from hud_audio import analyze_pcm
from memory.config_manager import get_input_device, get_output_device, get_state
from providers.registry import selected as selected_provider

try:
    import speech_recognition as sr
except ImportError:
    sr = None

try:
    import pyttsx3
except ImportError:
    pyttsx3 = None


def list_microphones() -> list[str]:
    """Return installed microphone names without opening a recording stream."""
    if sr is None:
        return []
    try:
        return list(sr.Microphone.list_microphone_names())
    except Exception:
        return []


def resolve_microphone(device_setting: str | None, names: list[str]) -> int | None:
    """Resolve an explicit numeric index or case-insensitive name fragment."""
    value = str(device_setting or "").strip()
    if not value or value.casefold() in {"default", "system default", "auto"}:
        return None
    if value.isdigit():
        index = int(value)
        if 0 <= index < len(names):
            return index
        raise ValueError(f"Microphone index {index} is unavailable; found {len(names)} device(s).")
    matches = [i for i, name in enumerate(names) if value.casefold() in name.casefold()]
    if len(matches) == 1:
        return matches[0]
    if len(matches) > 1:
        raise ValueError("Microphone name is ambiguous: " + ", ".join(names[i] for i in matches))
    raise ValueError(f"Microphone '{value}' was not found. Available: " + (", ".join(names) or "none"))


class _CaptureCancelled(Exception):
    pass


class _InterruptibleStream:
    def __init__(self, stream, cancelled: threading.Event, on_level=None, on_pcm=None):
        self._stream = stream
        self._cancelled = cancelled
        self._on_level = on_level
        self._on_pcm = on_pcm

    def read(self, size: int) -> bytes:
        if self._cancelled.is_set():
            raise _CaptureCancelled
        data = self._stream.read(size)
        if self._on_level:
            self._on_level(pcm_level(data))
        if self._on_pcm:
            self._on_pcm(data)
        return data


class _RecognitionSource(sr.AudioSource if sr is not None else object):
    def __init__(self, context, chunk_size, microphone_lock):
        self._context = context
        self._lock = microphone_lock
        self.CHUNK = chunk_size
        self.SAMPLE_WIDTH = 2
        self.stream = None

    def __enter__(self):
        self._lock.acquire()
        try:
            capture = self._context.__enter__()
        except BaseException:
            self._lock.release()
            raise
        self.SAMPLE_RATE = capture.rate
        self.stream = capture
        return self

    def __exit__(self, *error):
        try:
            return self._context.__exit__(*error)
        finally:
            self.stream = None
            self._lock.release()


class VoiceController:
    """One microphone worker for wake detection and push-to-talk, plus local TTS.

    JARVIS_MIC_DEVICE accepts a device index or unique name fragment.
    JARVIS_TTS_VOICE optionally selects an installed OS voice by name/id fragment.
    """

    _STOP = object()

    def __init__(self, on_result: Callable[[str], None],
                 on_status: Callable[[str], None] = lambda _s: None,
                 *, review_required: bool = False, on_level: Callable[[float], None] | None = None,
                 on_activity: Callable[[str, str], None] | None = None,
                 on_frame: Callable[[str, object], None] | None = None):
        self.on_result = on_result
        self.on_confirmation = None
        self.on_status = on_status
        self._review_required = review_required
        self._on_level = on_level
        self._on_activity = on_activity
        self._on_frame = on_frame
        self._activity_states = {}
        self._state = threading.Condition()
        self._microphone_lock = threading.Lock()
        self._testing_microphone = False
        self._calibration = None
        self._capture_retry = 0
        self._mic_thread: threading.Thread | None = None
        self._pending_command: str | None = None
        self._capturing_command: str | None = None
        self._review_pending = False
        self._cancel_capture = threading.Event()
        self._wake_enabled = False
        self._wake_paused = False
        self._wake_seconds = 0
        self._wake_until = 0.0
        self._voice_chat = False
        self._voice_interrupt = False
        self._muted = False
        self._speaking = False
        self._speech_paused = False
        self._speech_generation = 0
        self._studio_fetching = False
        self._device_revision = 0
        self._tts_queue: queue.Queue = queue.Queue()
        self._closed = threading.Event()
        self._tts_ready = threading.Event()
        self.available_voices = ()
        self._tts_thread = threading.Thread(target=self._tts_loop, daemon=True, name="JarvisTTSOwner")
        self._tts_thread.start()

    def _status(self, message: str) -> None:
        try:
            self.on_status(str(message))
        except Exception:
            pass

    def listen_once(self) -> None:
        with self._state:
            if self._closed.is_set() or self._muted:
                return
            if self._capturing_command == "interrupt":
                self._cancel_capture.set()
            elif self._capturing_command or self._pending_command or self._review_pending:
                self._status("Finish the current voice command first.")
                return
            self._pending_command = "manual"
            if self._speaking:
                self.stop()
            self._start_microphone_worker()
            self._state.notify_all()

    def set_wake_word(self, enabled: bool) -> None:
        with self._state:
            if self._closed.is_set():
                return
            self._wake_enabled = enabled
            self._wake_paused = False
            if enabled:
                self._start_microphone_worker()
            else:
                self._wake_until = 0
                self._cancel_wake_command()
            self._state.notify_all()

    def toggle_wake_pause(self) -> None:
        with self._state:
            if self._wake_enabled:
                self._wake_paused = not self._wake_paused
                if self._wake_paused:
                    self._wake_until = 0
                    self._cancel_wake_command()
                self._state.notify_all()

    def wake_state(self) -> dict[str, bool]:
        with self._state:
            return {"enabled": self._wake_enabled, "awake": not self._wake_paused}

    def set_voice_chat(self, enabled: bool) -> None:
        with self._state:
            if self._closed.is_set():
                return
            self._voice_chat = enabled
            self._capture_retry = 0
            if enabled:
                self._start_microphone_worker()
            elif self._capturing_command == "chat":
                self._cancel_capture.set()
            if not enabled and self._activity_states.get("input") == "RECONNECTING":
                self._activity("input", "READY")
            self._state.notify_all()

    def voice_chat_enabled(self) -> bool:
        with self._state:
            return self._voice_chat

    def set_voice_interrupt(self, enabled):
        with self._state:
            self._voice_interrupt = bool(enabled)
            if not enabled and self._capturing_command == "interrupt":
                self._cancel_capture.set()
            self._state.notify_all()

    def set_wake_conversation(self, seconds):
        try:
            seconds = max(0, min(180, int(seconds)))
        except (TypeError, ValueError):
            seconds = 35
        with self._state:
            self._wake_seconds = seconds
            self._wake_until = 0
            self._state.notify_all()

    def stop_listening(self):
        with self._state:
            self._wake_until = 0
            self._voice_chat = False
            self._wake_paused = True
            self._pending_command = None
            self._cancel_capture.set()
            self._state.notify_all()

    def remote_status(self):
        with self._state:
            return {
                "mic_muted": self._muted,
                "always_listening": self._voice_chat,
                "voice_state": "Muted" if self._muted else "Speaking" if self._speaking else
                               "Listening" if self._activity_states.get("input") == "LISTENING" else
                               "Transcribing" if self._activity_states.get("input") == "PROCESSING" else "Ready",
            }

    def set_muted(self, muted: bool) -> None:
        with self._state:
            self._muted = muted
            if muted:
                self._pending_command = None
                self._cancel_capture.set()
                self.stop()
            self._state.notify_all()

    def finish_review(self) -> None:
        with self._state:
            self._review_pending = False
            self._state.notify_all()

    def refresh_devices(self) -> None:
        with self._state:
            self._device_revision += 1
            if self._capturing_command:
                self._cancel_capture.set()
            self._state.notify_all()

    def test_microphone(self, name, on_level=None):
        with self._state:
            if self._testing_microphone:
                return {"ok": False, "peak": 0, "verdict": "A microphone test is already running."}
            self._testing_microphone = True
            self.refresh_devices()
        try:
            with self._microphone_lock:
                return measure_input(name, on_level=on_level)
        finally:
            with self._state:
                self._testing_microphone = False
                self._state.notify_all()

    def listen_for_confirmation(self, prompt=None):
        with self._state:
            if self._closed.is_set() or self._muted or self._testing_microphone:
                return False
            self._pending_command = "confirmation"
            if self._speaking:
                self.stop()
            if prompt and not self._speech_paused:
                self.speak(prompt, selection=("system-tts", {}))
            self._start_microphone_worker()
            self._state.notify_all()
            return True

    def end_confirmation(self):
        with self._state:
            if self._pending_command == "confirmation":
                self._pending_command = None
            if self._capturing_command == "confirmation":
                self._cancel_capture.set()
            self._state.notify_all()

    def _start_microphone_worker(self) -> None:
        if self._mic_thread is None:
            self._mic_thread = threading.Thread(target=self._mic_loop, daemon=True, name="JarvisVoiceInput")
            self._mic_thread.start()

    def _cancel_wake_command(self) -> None:
        if self._pending_command == "wake":
            self._pending_command = None
        if self._capturing_command == "wake":
            self._cancel_capture.set()

    def _can_wake(self) -> bool:
        return self._wake_enabled and not self._wake_paused and not self._voice_chat and self._pending_command is None

    def _can_listen(self) -> bool:
        pending_review = self._review_pending and self._pending_command != "confirmation"
        return not (self._closed.is_set() or self._muted or self._speaking or pending_review
                    or self._testing_microphone)

    def _can_interrupt(self) -> bool:
        return (
            self._voice_interrupt and (self._speaking or self._speech_paused)
            and (self._voice_chat or (self._wake_enabled and not self._wake_paused))
            and self._pending_command is None and not (self._closed.is_set() or self._muted or self._testing_microphone)
        )

    def _frame(self, channel, pcm, rate, channels):
        if self._on_frame:
            try:
                frame = analyze_pcm(pcm, rate, channels)
            except (ImportError, AttributeError, ValueError, RuntimeError):
                frame = None
            self._on_frame(channel, frame)

    def _activity(self, channel: str, state: str) -> None:
        if self._on_activity and self._activity_states.get(channel) != state:
            self._activity_states[channel] = state
            self._on_activity(channel, state)

    def _mic_loop(self) -> None:
        wake_model = None
        while True:
            with self._state:
                self._state.wait_for(lambda: self._closed.is_set() or self._can_interrupt() or (
                    self._can_listen() and (self._pending_command is not None or self._voice_chat
                                             or self._wake_until > time.monotonic() or self._can_wake())
                ))
                if self._closed.is_set():
                    return
                followup = self._wake_until > time.monotonic()
                command = self._pending_command
                if not command:
                    command = "interrupt" if self._can_interrupt() else (
                        "chat" if self._voice_chat else "followup" if followup else None
                    )
                self._pending_command = None
                self._capturing_command = command
                self._cancel_capture.clear()
            if command:
                try:
                    self._capture_command(mode=command)
                finally:
                    with self._state:
                        self._capturing_command = None
                        retrying = (command == "chat" and self._capture_retry and self._voice_chat
                                    or command == "interrupt" and self._capture_retry and self._can_interrupt())
                        retrying = retrying and not self._closed.is_set()
                        self._activity("input", "RECONNECTING" if retrying else "READY")
                        if retrying:
                            self._state.wait(timeout=self._capture_retry)
                continue
            try:
                if wake_model is None:
                    from core.mark_lvi_wake_word import load_model
                    wake_model = load_model()
                if self._detect_wake_word(wake_model):
                    with self._state:
                        if self._can_listen() and self._can_wake():
                            self._pending_command = "wake"
            except Exception as exc:
                wake_model = None
                self.set_wake_word(False)
                self._status(f"Wake word disabled: {type(exc).__name__}: {exc}")

    def _microphone(self, chunk_size: int):
        if sr is None:
            raise RuntimeError("Install SpeechRecognition and PyAudio to use the microphone.")
        setting = os.getenv("JARVIS_MIC_DEVICE", "").strip()
        saved = get_input_device()
        sample_rate = os.getenv("JARVIS_MIC_SAMPLE_RATE", "").strip()
        stream = open_input(setting or saved, chunk_size=chunk_size,
                            sample_rate=int(sample_rate) if sample_rate.isdigit() else None,
                            use_default_if_missing=not setting,
                            partial=bool(setting), on_status=self._status)
        return _RecognitionSource(stream, chunk_size, self._microphone_lock)

    def _detect_wake_word(self, model) -> bool:
        from audioop import ratecv
        import numpy as np
        from core.mark_lvi_wake_word import DEFAULT_THRESHOLD, SAMPLE_RATE, WAKE_MODEL

        with self._state:
            if not (self._can_listen() and self._can_wake()):
                return False
            revision = self._device_revision
        model.reset()
        microphone = self._microphone(1280)
        with microphone as source:
            source.CHUNK = max(1, source.SAMPLE_RATE * 80 // 1000)
            resampler_state = None
            while True:
                with self._state:
                    if revision != self._device_revision or not (self._can_listen() and self._can_wake()):
                        return False
                data = source.stream.read(source.CHUNK)
                if source.SAMPLE_RATE != SAMPLE_RATE:
                    data, resampler_state = ratecv(data, 2, 1, source.SAMPLE_RATE, SAMPLE_RATE,
                                                   resampler_state)
                scores = model.predict(np.frombuffer(data, dtype=np.int16))
                if scores.get(WAKE_MODEL, 0.0) >= DEFAULT_THRESHOLD:
                    return True

    def _capture_command(self, *, mode: str) -> None:
        try:
            if self._cancel_capture.is_set():
                return
            if mode == "wake":
                try:
                    play_wave(WAKE_CHIME, get_output_device(), self._cancel_capture.is_set)
                except (OSError, ImportError):
                    pass  # A missing output device should not prevent voice input.
            microphone = self._microphone(1024)
            recognizer = sr.Recognizer()
            try:
                from memory.config_manager import get_mic_sensitivity
                sensitivity = get_mic_sensitivity()
            except Exception:
                sensitivity = "normal"
            thresholds = {"low": 350, "normal": 220, "high": 120}
            revision = (self._device_revision, sensitivity)
            calibrated = self._calibration and self._calibration[0] == revision
            recognizer.energy_threshold = self._calibration[1] if calibrated else thresholds.get(sensitivity, 220)
            recognizer.dynamic_energy_threshold = True
            recognizer.pause_threshold = 0.7
            recognizer.non_speaking_duration = 0.4
            recognizer.operation_timeout = 15
            if mode == "interrupt":
                recognizer.pause_threshold = 0.35
                recognizer.non_speaking_duration = 0.2
                recognizer.phrase_threshold = 0.15
                recognizer.operation_timeout = 5
            if self._cancel_capture.is_set():
                return
            with microphone as source:
                original_stream = source.stream
                source.stream = _InterruptibleStream(
                    original_stream, self._cancel_capture, self._on_level,
                    lambda data: self._frame('input', data, source.SAMPLE_RATE, 1),
                )
                self._activity("input", "LISTENING")
                try:
                    if mode in {"manual", "chat"} and not calibrated:
                        self._status("Calibrating the microphone. Wait for the prompt…")
                        recognizer.adjust_for_ambient_noise(source, duration=0.3)
                        self._calibration = (revision, recognizer.energy_threshold)
                    if mode == "manual":
                        self._status("Speak now.")
                    elif mode == "wake":
                        self._status("Hey Jarvis detected. Say your command now.")
                    elif mode == "confirmation":
                        self._status("Say ‘confirm command’ or ‘cancel command’.")
                    timeout = (2 if mode == "interrupt" else 20 if mode == "chat" else max(.25, self._wake_until - time.monotonic())
                               if mode == "followup" else 8)
                    audio = recognizer.listen(source, timeout=timeout, phrase_time_limit=3.5 if mode == "interrupt" else 15)
                    if mode in {"manual", "chat"}:
                        self._calibration = (revision, recognizer.energy_threshold)
                finally:
                    source.stream = original_stream
                    if self._on_level:
                        self._on_level(0.0)
                    if self._on_frame:
                        self._on_frame('input', None)

            if self._cancel_capture.is_set():
                return
            self._activity("input", "PROCESSING")
            provider, settings = selected_provider("stt")
            provider = provider or os.getenv("JARVIS_STT_PROVIDER", "google").strip().lower()
            if provider in {"whisper", "offline"}:
                if mode != "interrupt":
                    self._status("Transcribing locally with Whisper…")
                try:
                    import numpy as np
                    from core.stt import WhisperSTT
                    raw = audio.get_raw_data(convert_rate=16000, convert_width=2)
                    samples = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
                    model = settings.get("model") or os.getenv("JARVIS_WHISPER_MODEL", "base")
                    if getattr(self, "_whisper_model", None) != model:
                        self._whisper_stt = WhisperSTT(model_name=model)
                        self._whisper_model = model
                    text = self._whisper_stt.transcribe(samples)
                except ImportError as exc:
                    raise RuntimeError("Offline voice needs faster-whisper. Install it and set JARVIS_STT_PROVIDER=whisper.") from exc
            else:
                if mode != "interrupt":
                    self._status("Recognizing speech…")
                language = str(get_state().get("stt_language") or "en-US")
                text = recognizer.recognize_google(audio, language=language)
            self._capture_retry = 0
            with self._state:
                if self._cancel_capture.is_set():
                    return
                if mode == "interrupt":
                    from core.command_control import playback_control

                    action = playback_control(text)
                    if action and self._can_interrupt():
                        self.on_result(action)
                    return
                if text and text.strip():
                    if mode == "confirmation":
                        if self.on_confirmation:
                            self.on_confirmation(text.strip())
                        return
                    if mode in {"wake", "followup"} and self._wake_seconds:
                        self._wake_until = time.monotonic() + self._wake_seconds
                    self._review_pending = self._review_required
                    self.on_result(text.strip())
                    self._status("Voice command recognized.")
                else:
                    self._status("No speech was recognized.")
        except _CaptureCancelled:
            return
        except Exception as exc:
            if mode == "interrupt":
                quiet = (getattr(sr, "WaitTimeoutError", TimeoutError), getattr(sr, "UnknownValueError", ValueError))
                self._capture_retry = 0 if isinstance(exc, quiet) else 2
                return
            if mode == "followup":
                with self._state:
                    self._wake_until = 0
            self.finish_review()
            if not self._cancel_capture.is_set():
                if isinstance(exc, getattr(sr, "WaitTimeoutError", ())):
                    self._capture_retry = 0
                    if mode != "chat":
                        self._status("No speech detected. Check Audio Devices or try speaking closer to the microphone.")
                elif isinstance(exc, getattr(sr, "UnknownValueError", ())):
                    self._capture_retry = 0
                    if mode != "chat":
                        self._status("Speech was unclear. Try again or select your microphone language in Engine & Voice.")
                elif mode == "chat":
                    delay = min(15, self._capture_retry * 2 or 1)
                    if delay != self._capture_retry:
                        self._status(f"Always-on mic will reconnect in {delay}s ({type(exc).__name__}).")
                    self._capture_retry = delay
                else:
                    self._status(f"Microphone/voice error: {type(exc).__name__}: {exc}")

    def speak(self, text: str, *, selection=None) -> None:
        """Queue speech; never touch the TTS engine from the caller's thread."""
        message = str(text or "").strip()
        with self._state:
            if message and not (self._closed.is_set() or self._muted):
                self._speaking = not self._speech_paused
                if self._speaking and self._capturing_command in {"chat", "followup"}:
                    self._cancel_capture.set()
                self._tts_queue.put_nowait((message[:3000], self._speech_generation, selection))
                self._state.notify_all()

    def startup_chime(self):
        try:
            play_wave(WAKE_CHIME, get_output_device(), self._closed.is_set)
        except (OSError, ImportError):
            self._status("Startup chime unavailable on the selected output.")

    def preview(self, provider, config) -> None:
        if self._muted:
            self._status("Unmute JARVIS to hear the voice preview.")
            return
        self.speak("JARVIS voice check. All systems are ready.", selection=(provider, config))

    def _speech_cancelled(self, generation):
        return self._closed.is_set() or generation != self._speech_generation

    def pause_speech(self):
        with self._state:
            self._speech_paused = True
            self._state.notify_all()

    def resume_speech(self):
        with self._state:
            if self._speech_paused:
                self._speech_paused = False
                self._speaking = not self._muted
                self._state.notify_all()

    def cancel_capture(self):
        with self._state:
            self._pending_command = None
            self._cancel_capture.set()
            self._review_pending = False
            self._state.notify_all()

    def _wait_for_playback(self, generation):
        with self._state:
            if self._speech_paused:
                self._speaking = False
                self._activity("output", "PAUSED")
                self._state.notify_all()
                self._state.wait_for(lambda: not self._speech_paused or self._speech_cancelled(generation))
            if self._speech_cancelled(generation):
                return False
            self._speaking = True
            self._activity("output", "SPEAKING")
            return True

    def _play_studio(self, text, config, generation, renderer=None) -> bool:
        with self._state:
            if self._speech_cancelled(generation):
                return True
            self._studio_fetching = True
        self._activity("output", "PROCESSING")
        try:
            try:
                audio = (renderer or render_studio)(text, config, cancelled=lambda: self._speech_cancelled(generation))
            finally:
                with self._state:
                    self._studio_fetching = False
            play_wave(audio, get_output_device(), lambda: self._speech_cancelled(generation), self._on_level,
                      wait=lambda: self._wait_for_playback(generation),
                      on_pcm=lambda data, rate, channels: self._frame('output', data, rate, channels))
            if not self._speech_cancelled(generation):
                self._status(("ElevenLabs" if renderer else "Studio") + " voice PCM playback complete.")
        except Exception as exc:
            if self._speech_cancelled(generation):
                return True
            from core.elevenlabs_speech import ElevenLabsError
            detail = str(exc)[:190] if type(exc) in (RuntimeError, ValueError) or isinstance(exc, ElevenLabsError) else type(exc).__name__
            name = "ElevenLabs" if renderer else "Gemini Studio"
            self._status(f"{name} unavailable ({detail}). Trying the next configured voice.")
            return False
        finally:
            if self._on_frame:
                self._on_frame("output", None)
            self._activity("output", "READY")
        return True

    @staticmethod
    def _apply_system_voice(engine, config):
        for key, target, low, high, scale in (("rate", "rate", 90, 280, 1), ("volume", "volume", 0, 100, .01)):
            try:
                if config.get(key):
                    engine.setProperty(target, max(low, min(high, int(config[key]))) * scale)
            except (ValueError, TypeError):
                pass
        voice = str(config.get("voice_name") or "").casefold().strip()
        if voice:
            match = next((entry for entry in engine.getProperty("voices") or () if
                          voice in str(getattr(entry, "name", "")).casefold()
                          or voice == str(getattr(entry, "id", "")).casefold()), None)
            if match:
                engine.setProperty("voice", match.id)

    def _tts_loop(self) -> None:
        engine = None
        loop_started = False
        try:
            if pyttsx3 is not None:
                # The SAPI/COM engine and its event loop are owned by this thread.
                engine = pyttsx3.init()
                try:
                    rate = int(os.getenv("JARVIS_TTS_RATE", "172"))
                except ValueError:
                    rate = 172
                engine.setProperty("rate", max(125, min(210, rate)))
                engine.setProperty("volume", 1.0)
                voices = engine.getProperty("voices") or []
                self.available_voices = tuple((str(v.name), str(v.id)) for v in voices
                                              if getattr(v, "name", None) and getattr(v, "id", None))
                requested = os.getenv("JARVIS_TTS_VOICE", "").strip().casefold()
                selected = None
                if requested:
                    selected = next((v for v in voices if requested in str(getattr(v, "name", "")).casefold() or requested in str(getattr(v, "id", "")).casefold()), None)
                else:
                    # Prefer a naturally available English UK voice, then a
                    # commonly installed lower-register English voice. This is
                    # a delivery profile, not an imitation of a specific actor.
                    def voice_score(v):
                        name = str(getattr(v, "name", "")).casefold()
                        ident = str(getattr(v, "id", "")).casefold()
                        langs = " ".join(str(x) for x in (getattr(v, "languages", []) or [])).casefold()
                        text = name + " " + ident + " " + langs
                        score = 0
                        if "en-gb" in text or "english (united kingdom)" in text or "english uk" in text: score += 8
                        elif "english" in text or "en-us" in text: score += 4
                        if re.search(r"\b(male|george|daniel|ryan|david|james|guy)\b", text): score += 3
                        return score
                    selected = max(voices, key=voice_score) if voices else None
                if selected is not None:
                    engine.setProperty("voice", selected.id)
                engine.startLoop(False)
                loop_started = True
                self._status("JARVIS voice output ready.")
            else:
                self._status("System speech unavailable: install pyttsx3.")
        except Exception as exc:
            self._status(f"Voice output initialization failed: {exc}")
            engine = None
        finally:
            self._tts_ready.set()

        local_item = None
        paused_item = None
        busy = False
        while not self._closed.is_set():
            try:
                if engine is not None and local_item is not None and self._speech_cancelled(local_item[1]):
                    engine.stop()
                    local_item = None
                    busy = False
                if self._speech_paused:
                    if local_item is not None:
                        engine.stop()
                        paused_item, local_item = local_item, None
                    busy = False
                    with self._state:
                        if self._speech_paused:
                            self._speaking = False
                            self._state.notify_all()
                    self._closed.wait(0.01)
                elif busy:
                    self._closed.wait(0.01)
                else:
                    item, paused_item = paused_item, None
                    if item is None:
                        try:
                            item = self._tts_queue.get(timeout=0.01)
                        except queue.Empty:
                            pass
                    if item is self._STOP:
                        break
                    if item is not None:
                        message, generation, selection = item
                        if not self._speech_cancelled(generation):
                            from providers.registry import speech_order
                            for provider, config in speech_order(selection):
                                if self._speech_cancelled(generation):
                                    break
                                if provider == "system-tts":
                                    if engine is not None:
                                        self._apply_system_voice(engine, config)
                                        engine.say(message)
                                        local_item = (message, generation, ("system-tts", config))
                                    else:
                                        self._status("System speech is unavailable on this device.")
                                    break
                                renderer = render_elevenlabs if provider == "elevenlabs-tts" else None
                                if self._play_studio(message, config, generation, renderer):
                                    break
                if engine is not None and loop_started:
                    engine.iterate()
                    busy = engine.isBusy()
                    if not busy:
                        local_item = None
            except Exception as exc:
                self._status(f"Voice playback error: {type(exc).__name__}")
                busy = False
                local_item = None
                if engine is not None:
                    try:
                        engine.stop()
                    except Exception:
                        pass
            if self._speech_paused:
                self._activity("output", "PAUSED")
            else:
                self._activity("output", "SPEAKING" if local_item is not None and busy else "READY")
            with self._state:
                if self._speaking and not busy and self._tts_queue.empty() and paused_item is None:
                    self._speaking = False
                    self._state.notify_all()
        self._activity("output", "READY")
        if engine is not None:
            try:
                engine.stop()
                if loop_started:
                    engine.endLoop()
            except Exception:
                pass

    def stop(self) -> None:
        """Interrupt the current utterance and discard queued speech, keeping TTS ready."""
        with self._state:
            self._speech_generation += 1
            self._speech_paused = False
            try:
                while True:
                    self._tts_queue.get_nowait()
            except queue.Empty:
                pass
            if self._studio_fetching:
                self._speaking = False
            self._state.notify_all()

    def close(self) -> None:
        with self._state:
            if self._closed.is_set():
                return
            self._closed.set()
            self._cancel_capture.set()
            self._tts_queue.put_nowait(self._STOP)
            self._state.notify_all()
