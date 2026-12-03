"""Synthesize an explicitly authorized ElevenLabs voice through the WAV playback path."""
import io
import json
import re
import wave
from urllib.error import HTTPError
from urllib.request import Request, urlopen


def render_elevenlabs(text, config):
    from core.api_key_manager import classify_api_error, get_api_keys

    voice_id = str(config.get("voice_id") or "").strip()
    if not re.fullmatch(r"[A-Za-z0-9_-]{8,64}", voice_id):
        raise ValueError("Enter an authorized ElevenLabs voice ID in Voice Settings.")
    keys = get_api_keys("elevenlabs")
    if not keys:
        raise RuntimeError("Configure an ElevenLabs API key.")
    model = config.get("model") or "eleven_multilingual_v2"
    body = json.dumps({"text": text, "model_id": model}).encode()
    for key in keys:
        request = Request(f"https://api.elevenlabs.io/v1/text-to-speech/{voice_id}?output_format=pcm_24000",
                          data=body, headers={"xi-api-key": key, "Content-Type": "application/json"})
        try:
            with urlopen(request, timeout=15) as response:
                pcm = response.read(8 * 1024 * 1024 + 1)
            break
        except HTTPError as exc:
            status, detail = classify_api_error(exc)
            exc.close()
            if status not in {"INVALID", "RATE LIMITED"}:
                raise RuntimeError(detail) from None
    else:
        raise RuntimeError(detail)
    if not pcm or len(pcm) % 2 or len(pcm) > 8 * 1024 * 1024:
        raise RuntimeError("ElevenLabs returned incomplete or oversized audio.")
    stream = io.BytesIO()
    with wave.open(stream, "wb") as output:
        output.setparams((1, 2, 24000, 0, "NONE", "not compressed"))
        output.writeframes(pcm)
    return stream.getvalue()
