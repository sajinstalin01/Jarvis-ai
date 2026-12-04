"""Synthesize an explicitly authorized ElevenLabs voice through the WAV playback path."""
import io
import json
import re
import wave
from functools import lru_cache
from urllib.error import HTTPError
from urllib.request import Request, urlopen

DEFAULT_MODEL = "eleven_flash_v2_5"
DEFAULT_VOICE = "JBFqnCBsd6RMkjVDRZzb"  # ElevenLabs' published George example.
_VOICE_ID = re.compile(r"[A-Za-z0-9_-]{8,64}")


@lru_cache(maxsize=4)
def _default_voice(key):
    request = Request("https://api.elevenlabs.io/v2/voices?page_size=50", headers={"xi-api-key": key})
    try:
        with urlopen(request, timeout=4) as response:
            voices = json.loads(response.read(256_000)).get("voices", [])
        premade = [voice for voice in voices if voice.get("category") in {"premade", "default"}
                   and _VOICE_ID.fullmatch(str(voice.get("voice_id", "")))]
        if premade:
            ranked = sorted(premade, key=lambda voice: (
                str(voice.get("name", "")).casefold() != "george",
                "british" not in str(voice.get("labels", {})).casefold(),
                str(voice.get("name", "")).casefold(),
            ))
            return ranked[0]["voice_id"]
    except (AttributeError, OSError, TypeError, ValueError):
        pass
    return DEFAULT_VOICE


def render_elevenlabs(text, config, cancelled=lambda: False):
    from core.api_key_manager import classify_api_error, get_api_keys

    voice_id = str(config.get("voice_id") or "").strip()
    if voice_id and not _VOICE_ID.fullmatch(voice_id):
        raise ValueError("Enter an authorized ElevenLabs voice ID in Voice Settings.")
    keys = get_api_keys("elevenlabs")[:2]
    if not keys:
        raise RuntimeError("Configure an ElevenLabs API key.")
    model = config.get("model") or DEFAULT_MODEL
    body = json.dumps({"text": text, "model_id": model}).encode()
    for key in keys:
        if cancelled():
            raise RuntimeError("ElevenLabs speech was cancelled.")
        selected = voice_id or _default_voice(key)
        if cancelled():
            raise RuntimeError("ElevenLabs speech was cancelled.")
        request = Request(f"https://api.elevenlabs.io/v1/text-to-speech/{selected}?output_format=pcm_24000",
                          data=body, headers={"xi-api-key": key, "Content-Type": "application/json"})
        try:
            with urlopen(request, timeout=7) as response:
                pcm = response.read(8 * 1024 * 1024 + 1)
            break
        except HTTPError as exc:
            status, detail = classify_api_error(exc)
            exc.close()
            if status not in {"INVALID", "RATE LIMITED"} and exc.code not in {403, 408, 500, 502, 503, 504}:
                raise RuntimeError(detail) from None
        except OSError:
            detail = "ElevenLabs could not connect."
    else:
        raise RuntimeError(detail)
    if not pcm or len(pcm) % 2 or len(pcm) > 8 * 1024 * 1024:
        raise RuntimeError("ElevenLabs returned incomplete or oversized audio.")
    stream = io.BytesIO()
    with wave.open(stream, "wb") as output:
        output.setparams((1, 2, 24000, 0, "NONE", "not compressed"))
        output.writeframes(pcm)
    return stream.getvalue()
