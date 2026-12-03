"""Generate Gemini speech and normalize the returned audio for PortAudio playback."""
import base64
import binascii
import io
import json
import re
import wave
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

DEFAULT_MODEL = "gemini-3.8-flash-lite-tts"
VOICE_MODELS = (DEFAULT_MODEL, "gemini-3.8-flash-tts", "gemini-3.1-flash-tts-preview",
                "gemini-2.5-flash-preview-tts")
DEFAULT_VOICE = "Orus"
_STYLE = "Calm professional British English delivery. Clear diction, a measured pace and natural pauses."
_API = "https://generativelanguage.googleapis.com/v1beta/"
_MAX_RESPONSE = 12 * 1024 * 1024


def _audio_parts(result):
    output = result.get("output_audio") or result.get("outputAudio")
    if isinstance(output, dict):
        yield output
    for item in reversed(result.get("outputs", [])):
        if isinstance(item, dict) and item.get("type") == "audio":
            yield item
    for step in reversed(result.get("steps", [])):
        if step.get("type") == "model_output":
            yield from (part for part in reversed(step.get("content", [])) if part.get("type") == "audio")
    for candidate in result.get("candidates", []):
        for part in candidate.get("content", {}).get("parts", []):
            inline = part.get("inlineData") or part.get("inline_data")
            if isinstance(inline, dict):
                yield inline


def _decode_wav(part):
    try:
        data = base64.b64decode(part["data"], validate=True)
    except (KeyError, ValueError, TypeError, binascii.Error) as exc:
        raise ValueError("Gemini returned unreadable audio.") from exc
    if data[:4] == b"RIFF" and data[8:12] == b"WAVE":
        try:
            with wave.open(io.BytesIO(data), "rb") as audio:
                if audio.getnframes() < 1 or not audio.readframes(1):
                    raise ValueError("Gemini returned an empty WAV.")
        except (EOFError, wave.Error) as exc:
            raise ValueError("Gemini returned an unsupported WAV.") from exc
        return data
    mime = str(part.get("mime_type") or part.get("mimeType") or "").casefold()
    if not mime.startswith(("audio/l16", "audio/pcm")) or not data or len(data) % 2:
        raise ValueError("Gemini returned an unsupported audio format.")
    rate_match = re.search(r"\brate=(\d+)", mime)
    channels_match = re.search(r"\bchannels=(\d+)", mime)
    rate = int(part.get("sample_rate") or (rate_match[1] if rate_match else 24000))
    channels = int(channels_match[1]) if channels_match else 1
    if not 8000 <= rate <= 96000 or channels not in (1, 2) or len(data) % (2 * channels):
        raise ValueError("Gemini returned an invalid PCM audio format.")
    stream = io.BytesIO()
    with wave.open(stream, "wb") as audio:
        audio.setparams((channels, 2, rate, 0, "NONE", "not compressed"))
        audio.writeframes(data)
    return stream.getvalue()


def _request(model, voice, text, style, key):
    if model.startswith(("gemini-2.5-", "gemini-3.1-")):
        route = "models/" + model + ":generateContent"
        body = {
            "contents": [{"parts": [{"text": f"Say the following aloud in this style: {style}\n\n{text}"}]}],
            "generationConfig": {
                "responseModalities": ["AUDIO"],
                "speechConfig": {"voiceConfig": {"prebuiltVoiceConfig": {"voiceName": voice}}},
            },
        }
    else:
        route = "interactions"
        body = {
            "model": model,
            "input": [{"type": "user_input", "content": [
                {"type": "text", "text": text, "annotations": [{"type": "speech_metadata", "style": style}]}
            ]}],
            "response_format": {"type": "audio"},
            "generation_config": {"speech_config": [{"voice": voice}]},
            "store": False,
        }
    request = Request(_API + route, data=json.dumps(body).encode(),
                      headers={"Content-Type": "application/json", "x-goog-api-key": key})
    with urlopen(request, timeout=15) as response:
        payload = response.read(_MAX_RESPONSE + 1)
        if len(payload) > _MAX_RESPONSE:
            raise ValueError("Gemini returned an oversized audio response.")
        return json.loads(payload)


def render_studio(text, config):
    from core.api_key_manager import classify_api_error, get_api_keys

    keys = get_api_keys("gemini")
    if not keys:
        raise RuntimeError("Add a Gemini key in API Management to play Studio voice.")
    selected = str(config.get("model") or DEFAULT_MODEL).strip().removeprefix("models/")
    if not re.fullmatch(r"gemini-[a-z0-9.-]+", selected):
        raise ValueError("Choose a Gemini speech model in Engine & Voice.")
    models = tuple(dict.fromkeys((selected, *VOICE_MODELS)))
    voice = str(config.get("voice_id") or DEFAULT_VOICE)
    style = str(config.get("speech_style") or _STYLE)
    detail = "Gemini did not return speech."
    exhausted = set()
    for model in models:
        model_unavailable = False
        for key in keys:
            if key in exhausted:
                continue
            try:
                result = _request(model, voice, text, style, key)
            except HTTPError as exc:
                raw = exc.read(16384).decode("utf-8", "replace") if exc.fp else ""
                status, detail = classify_api_error(exc, raw)
                exc.close()
                description = raw.casefold()
                if exc.code == 404 or ("model" in description and
                        any(term in description for term in ("not supported", "does not support", "unsupported",
                                                              "not found", "not available", "does not exist"))):
                    model_unavailable = True
                    detail = "The selected Gemini speech model is unavailable."
                    break
                if status == "INVALID":
                    exhausted.add(key)
                if status in {"INVALID", "RATE LIMITED"} or exc.code in {403, 503}:
                    continue
                raise RuntimeError(detail) from None
            except (TimeoutError, URLError):
                detail = "Gemini speech could not connect. Check your internet connection."
                continue
            except ValueError as exc:
                raise RuntimeError("Gemini returned an invalid speech response.") from exc
            audio = next(_audio_parts(result), None)
            if audio is None:
                raise RuntimeError("Gemini returned no playable speech for this request.")
            return _decode_wav(audio)
        if not model_unavailable:
            break
    raise RuntimeError(detail)
