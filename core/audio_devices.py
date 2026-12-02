"""PortAudio capture, WAV playback and Windows endpoint volume for the HUD."""
from __future__ import annotations

import io
import math
import struct
import wave
from contextlib import contextmanager
from pathlib import Path

DEFAULT_LABEL = "System default"
WAKE_CHIME = Path(__file__).resolve().parents[1] / "assets" / "wake.wav"


@contextmanager
def _portaudio():
    import pyaudio

    audio = pyaudio.PyAudio()
    try:
        yield audio
    finally:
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
        with _portaudio() as audio:
            return list(dict.fromkeys(label for _, _, label in _devices(audio, kind)))
    except (ImportError, OSError):
        return []


def _resolve(audio, label, kind):
    if not label or str(label).casefold() == DEFAULT_LABEL.casefold():
        return None
    devices = list(_devices(audio, kind))
    wanted = str(label).casefold()
    for index, name, qualified in devices:
        if wanted == qualified.casefold() or wanted == name.casefold():
            return index
    raise OSError(f"{kind.capitalize()} device is unavailable. Select a device in Audio Devices.")


def resolve_input(name):
    with _portaudio() as audio:
        return _resolve(audio, name, "input")


def _play_pcm(frames, rate, width, channels, device, cancelled, on_level=None):
    with _portaudio() as audio:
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
                block = frames[start:start + step]
                stream.write(block)
                if on_level and width == 2:
                    on_level(_level(block))
        finally:
            stream.close()
            if on_level:
                on_level(0.0)


def _level(frames):
    squares = [sample * sample for (sample,) in struct.iter_unpack("<h", frames)]
    return min(1.0, math.sqrt(sum(squares) / max(1, len(squares))) / 8192)


def play_wave(source, device="", cancelled=lambda: False, on_level=None):
    if cancelled():
        return
    source = io.BytesIO(source) if isinstance(source, bytes) else str(source)
    with wave.open(source, "rb") as wav:
        frames = wav.readframes(wav.getnframes())
        _play_pcm(frames, wav.getframerate(), wav.getsampwidth(), wav.getnchannels(),
                  device, cancelled, on_level)


def play_tone(device=""):
    try:
        play_wave(WAKE_CHIME, device)
        return {"ok": True, "verdict": "Test chime played"}
    except Exception as exc:
        return {"ok": False, "verdict": str(exc)}


def measure_input(device="", on_level=None):
    try:
        with _portaudio() as audio:
            index = _resolve(audio, device, "input")
            info = (audio.get_default_input_device_info() if index is None
                    else audio.get_device_info_by_index(index))
            rate = int(info["defaultSampleRate"])
            size = rate // 20
            stream = audio.open(format=audio.get_format_from_width(2), channels=1,
                                rate=rate, input=True, input_device_index=index,
                                frames_per_buffer=size)
            peak = 0.0
            try:
                for _ in range(60):
                    level = _level(stream.read(size, exception_on_overflow=False))
                    peak = max(peak, level)
                    if on_level:
                        on_level(level)
            finally:
                stream.close()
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
