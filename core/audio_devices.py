"""PortAudio capture, WAV playback and Windows endpoint volume for the HUD."""
from __future__ import annotations

import io
import math
import struct
import wave
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from threading import Lock

DEFAULT_LABEL = "System default"
WAKE_CHIME = Path(__file__).resolve().parents[1] / "assets" / "wake.wav"
_PORTAUDIO_LOCK = Lock()  # PortAudio device setup and teardown share process-wide native state.


@contextmanager
def _portaudio():
    import pyaudio

    with _PORTAUDIO_LOCK:
        audio = pyaudio.PyAudio()
    try:
        yield audio
    finally:
        with _PORTAUDIO_LOCK:
            audio.terminate()


def _devices(audio, kind):
    channel_key = "maxInputChannels" if kind == "input" else "maxOutputChannels"
    for index in range(audio.get_device_count()):
        info = audio.get_device_info_by_index(index)
        if not info.get(channel_key):
            continue
        name = str(info["name"])
        api = audio.get_host_api_info_by_index(info["hostApi"])["name"]
        yield index, name, f"{name} [{api}]"


def list_devices(kind="input"):
    try:
        with _portaudio() as audio, _PORTAUDIO_LOCK:
            if kind is None:
                return [audio.get_device_info_by_index(index)["name"] for index in range(audio.get_device_count())]
            return list(dict.fromkeys(label for _, _, label in _devices(audio, kind)))
    except (ImportError, OSError):
        return []


def _resolve(audio, label, kind, *, partial=False):
    if not label or str(label).casefold() == DEFAULT_LABEL.casefold():
        return None
    devices = list(_devices(audio, kind))
    wanted = str(label).strip().casefold()
    if wanted.isdigit() and any(index == int(wanted) for index, _, _ in devices):
        return int(wanted)
    qualified = [index for index, _, display in devices if wanted == display.casefold()]
    if qualified:
        return qualified[0]
    matching = [(index, name) for index, name, _ in devices if wanted == name.casefold()]
    if not matching and partial:
        matching = [(index, name) for index, name, _ in devices if wanted in name.casefold()]
    if matching and len({name.casefold() for _, name in matching}) == 1:
        try:
            default = getattr(audio, f"get_default_{kind}_device_info")()["index"]
        except (OSError, KeyError):
            default = None
        return next((index for index, _ in matching if index == default), matching[0][0])
    if matching:
        raise OSError(f"More than one {kind} matches. Select a full device name in Audio Devices.")
    raise OSError(f"{kind.capitalize()} device is unavailable. Select a device in Audio Devices.")


def resolve_input(name):
    with _portaudio() as audio, _PORTAUDIO_LOCK:
        return _resolve(audio, name, "input")


@dataclass
class InputCapture:
    stream: object
    rate: int
    channels: int
    name: str

    def read(self, size):
        data = self.stream.read(size, exception_on_overflow=False)
        if self.channels == 1:
            return data
        from audioop import tomono

        return tomono(data, 2, 0.5, 0.5)


@contextmanager
def open_input(device="", *, sample_rate=None, chunk_size=1024, use_default_if_missing=False,
               partial=False, on_status=None):
    """Open a usable 16-bit stream and present mono frames to voice recognition."""
    try:
        with _portaudio() as audio:
            fallback = False
            with _PORTAUDIO_LOCK:
                try:
                    index = _resolve(audio, device, "input", partial=partial)
                except OSError:
                    if not use_default_if_missing:
                        raise
                    index = None
                    fallback = True
                if index is None:
                    try:
                        info = audio.get_default_input_device_info()
                    except OSError as exc:
                        raise OSError("No default microphone. Select an available input in Audio Devices.") from exc
                    index = int(info["index"])
                else:
                    info = audio.get_device_info_by_index(index)
                fmt = audio.get_format_from_width(2)
                rates = tuple(dict.fromkeys(rate for rate in (
                    sample_rate, int(info.get("defaultSampleRate") or 48000), 48000, 44100, 16000
                ) if rate and 8000 <= rate <= 192000))
                channels = (1, 2) if info.get("maxInputChannels", 0) >= 2 else (1,)
                stream = None
                last_error = None
                for rate in rates:
                    for count in channels:
                        try:
                            stream = audio.open(format=fmt, channels=count, rate=rate, input=True,
                                                input_device_index=index, frames_per_buffer=chunk_size)
                            break
                        except OSError as exc:
                            last_error = exc
                    if stream is not None:
                        break
            if stream is None:
                raise OSError("Could not open the microphone. Check OS microphone permissions, try a different input, or close another app using it.") from last_error
            try:
                if fallback and on_status:
                    on_status("Saved microphone is unavailable. Using the system default microphone.")
                yield InputCapture(stream, rate, count, str(info["name"]))
            finally:
                with _PORTAUDIO_LOCK:
                    stream.close()
    except ImportError as exc:
        raise RuntimeError("Microphone capture needs PyAudio and PortAudio. Run the JARVIS setup script.") from exc


def _play_pcm(frames, rate, width, channels, device, cancelled, on_level=None, wait=None, on_pcm=None):
    with _portaudio() as audio:
        with _PORTAUDIO_LOCK:
            index = _resolve(audio, device, "output")
            fmt = audio.get_format_from_width(width)
            try:
                stream = audio.open(format=fmt, channels=channels, rate=rate, output=True,
                                    output_device_index=index, frames_per_buffer=rate // 40)
            except OSError:
                from audioop import ratecv, tostereo

                info = (audio.get_default_output_device_info() if index is None
                        else audio.get_device_info_by_index(index))
                native_rate = int(info["defaultSampleRate"])
                if channels == 1 and int(info["maxOutputChannels"]) >= 2:
                    frames = tostereo(frames, width, 1, 1)
                    channels = 2
                if rate != native_rate:
                    frames, _ = ratecv(frames, width, channels, rate, native_rate, None)
                    rate = native_rate
                stream = audio.open(format=fmt, channels=channels, rate=rate, output=True,
                                    output_device_index=index, frames_per_buffer=rate // 40)
        try:
            step = (rate // 40) * width * channels
            for start in range(0, len(frames), step):
                if cancelled():
                    break
                if wait and not wait():
                    break
                block = frames[start:start + step]
                stream.write(block)
                if width == 2:
                    if on_level:
                        on_level(pcm_level(block))
                    if on_pcm:
                        on_pcm(block, rate, channels)
        finally:
            with _PORTAUDIO_LOCK:
                stream.close()
            if on_level:
                on_level(0.0)


def pcm_level(frames):
    squares = [sample * sample for (sample,) in struct.iter_unpack("<h", frames)]
    return min(1.0, math.sqrt(sum(squares) / max(1, len(squares))) / 8192)


def play_wave(source, device="", cancelled=lambda: False, on_level=None, *, wait=None, on_pcm=None):
    if cancelled():
        return
    source = io.BytesIO(source) if isinstance(source, bytes) else str(source)
    with wave.open(source, "rb") as wav:
        frames = wav.readframes(wav.getnframes())
        _play_pcm(frames, wav.getframerate(), wav.getsampwidth(), wav.getnchannels(),
                  device, cancelled, on_level, wait, on_pcm)


def play_tone(device=""):
    try:
        play_wave(WAKE_CHIME, device)
        return {"ok": True, "verdict": "Test chime played"}
    except Exception as exc:
        return {"ok": False, "verdict": str(exc)}


def measure_input(device="", on_level=None):
    try:
        with open_input(device) as capture:
            size = capture.rate // 20
            peak = 0.0
            for _ in range(60):
                level = pcm_level(capture.read(size))
                peak = max(peak, level)
                if on_level:
                    on_level(level)
        return {"ok": peak > 0.01, "peak": round(peak, 4),
                "verdict": "Input detected" if peak > 0.01 else "No clear input detected"}
    except Exception as exc:
        return {"ok": False, "peak": 0, "verdict": str(exc)}


@contextmanager
def _windows_audio():
    from comtypes import CoInitialize, CoUninitialize

    CoInitialize()
    try:
        yield
    finally:
        CoUninitialize()


def get_output_volume(device=""):
    try:
        from core.mark_lvi_audio_devices import get_output_volume as volume
        with _windows_audio():
            return volume(str(device).rsplit(" [", 1)[0])
    except (ImportError, OSError):
        return None


def set_output_volume(value, device=""):
    try:
        from core.mark_lvi_audio_devices import set_output_volume as volume
        with _windows_audio():
            return volume(value, str(device).rsplit(" [", 1)[0])
    except (ImportError, OSError):
        return False
