"""Synthesize an explicitly authorized ElevenLabs voice through the WAV playback path."""
import io
import json
import re
import time
import wave
from dataclasses import dataclass
from functools import lru_cache
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, urlencode, urlsplit
from urllib.request import Request, urlopen

DEFAULT_MODEL = "eleven_flash_v2_5"
DEFAULT_VOICE = "JBFqnCBsd6RMkjVDRZzb"  # ElevenLabs' published George example.
_VOICE_ID = re.compile(r"[A-Za-z0-9_-]{8,64}")
_MODEL_ID = re.compile(r"[A-Za-z0-9_.-]{1,96}")
_API = "https://api.elevenlabs.io"
_MAX_AUDIO_BYTES = 8 * 1024 * 1024


class ElevenLabsError(RuntimeError):
    def __init__(self, message, *, status="FAILED", code=None, format_error=False):
        super().__init__(message)
        self.status = status
        self.code = code
        self.format_error = format_error


@dataclass(frozen=True)
class CatalogEntry:
    identifier: str
    name: str


def normalize_voice_id(value):
    raw = str(value or "").strip()
    if not raw or _VOICE_ID.fullmatch(raw):
        return raw
    try:
        link = urlsplit(raw)
        if link.scheme == "https" and link.netloc.lower() in {"elevenlabs.io", "www.elevenlabs.io"}:
            parameters = parse_qs(link.query)
            voice = next(iter(parameters.get("voiceId") or parameters.get("voice_id") or ()), "")
            if not voice and "/voice-library/voice/" in link.path:
                voice = link.path.rstrip("/").rsplit("/", 1)[-1]
            if _VOICE_ID.fullmatch(voice):
                return voice
    except ValueError:
        pass
    raise ValueError("Paste a valid ElevenLabs voice ID or an official voice link.")


def normalize_model_id(value):
    model = str(value or "").strip() or DEFAULT_MODEL
    if not _MODEL_ID.fullmatch(model):
        raise ValueError("Choose an ElevenLabs model from the list or paste its model ID.")
    return model


def _api_error(exc, operation):
    code = exc.code
    try:
        detail = json.loads(exc.read(12_000)).get("detail", {})
        name = str(detail.get("status", "")).casefold()
        body = str(detail.get("message", "")).casefold()
    except (AttributeError, ValueError, OSError, TypeError):
        name, body = "", ""
    finally:
        exc.close()
    if name in {"missing_permissions", "insufficient_permissions"}:
        return ElevenLabsError(f"Your API key lacks {operation} access. Enable it in ElevenLabs or use a different key.",
                               status="LIMITED", code=code)
    if name in {"model_not_found", "model_not_available", "model_does_not_support_tts", "model_does_not_support_voice"} or "model" in body and "voice" in body:
        return ElevenLabsError("ElevenLabs could not use this voice and model together. Pick a supported speech model.",
                               status="MODEL UNAVAILABLE", code=code)
    if name in {"voice_not_found", "voice_not_available", "voice_access_denied", "voice_not_available_for_user"} or (
        code == 404 and operation == "Text to Speech"
    ):
        return ElevenLabsError("ElevenLabs could not use this voice ID. Choose a voice available in your account.",
                               status="VOICE UNAVAILABLE", code=code)
    if code in {429, 402} or name in {"quota_exceeded", "character_limit_exceeded", "insufficient_credits"}:
        return ElevenLabsError("ElevenLabs usage limit reached. Check the account's remaining credits or rate limits.",
                               status="RATE LIMITED", code=code)
    if any(marker in body or marker in name for marker in ("output format", "output_format", "pcm_24000")):
        return ElevenLabsError("This ElevenLabs key or model rejected the audio format.", code=code, format_error=True)
    if name in {"detected_unusual_activity", "paid_plan_required", "free_users_not_allowed", "subscription_required"}:
        return ElevenLabsError("ElevenLabs blocked this request for the current account or plan. Check account access and voice availability.",
                               status="LIMITED", code=code)
    if code == 401:
        return ElevenLabsError("ElevenLabs rejected the API key. Check the key in API Management.", status="INVALID", code=code)
    if code == 403:
        return ElevenLabsError(f"ElevenLabs denied {operation} access for this key or plan.", status="LIMITED", code=code)
    return ElevenLabsError(f"ElevenLabs {operation} request failed (HTTP {code}).", code=code)


def _json_call(path, key, operation, timeout=6):
    request = Request(_API + path, headers={"xi-api-key": key})
    try:
        with urlopen(request, timeout=timeout) as response:
            return json.loads(response.read(1_000_000))
    except HTTPError as exc:
        raise _api_error(exc, operation) from None
    except (OSError, URLError):
        raise ElevenLabsError("ElevenLabs could not connect.", status="CONNECTION FAILED") from None
    except ValueError:
        raise ElevenLabsError(f"ElevenLabs returned unreadable {operation} data.") from None


def check_catalog_key(key, timeout=6):
    result = _json_call("/v2/voices?page_size=1", key, "Voices Read", timeout)
    if not isinstance(result, dict) or not isinstance(result.get("voices"), list):
        raise ElevenLabsError("ElevenLabs did not return a voice list.")


def _voice_rows(key):
    tokens = set()
    token = ""
    while True:
        query = {"page_size": 100}
        if token:
            query["next_page_token"] = token
        page = _json_call("/v2/voices?" + urlencode(query), key, "Voices Read")
        if not isinstance(page, dict) or not isinstance(page.get("voices"), list):
            raise ElevenLabsError("ElevenLabs did not return a voice list.")
        yield from (row for row in page["voices"] if isinstance(row, dict))
        token = page.get("next_page_token")
        if not page.get("has_more"):
            return
        if not isinstance(token, str) or not token or token in tokens or len(tokens) >= 50:
            raise ElevenLabsError("ElevenLabs stopped the voice list before the last page.")
        tokens.add(token)


def load_catalog():
    """List account-visible voices and TTS models across enabled keys."""
    from core.api_key_manager import get_api_keys

    keys = get_api_keys("elevenlabs")
    if not keys:
        raise ElevenLabsError("Add an ElevenLabs key in API Management.")
    voices, models, warnings = {}, {}, []
    for key in keys:
        try:
            for row in _voice_rows(key):
                value = str(row.get("voice_id", ""))
                if _VOICE_ID.fullmatch(value):
                    voices.setdefault(value, CatalogEntry(value, str(row.get("name") or value)))
        except ElevenLabsError as exc:
            warnings.append(str(exc))
            if exc.status == "INVALID":
                continue
        try:
            rows = _json_call("/v1/models", key, "Models Read")
            if not isinstance(rows, list):
                raise ElevenLabsError("ElevenLabs did not return a model list.")
            for row in rows:
                if isinstance(row, dict) and row.get("can_do_text_to_speech") is True:
                    value = str(row.get("model_id", ""))
                    if _MODEL_ID.fullmatch(value):
                        models.setdefault(value, CatalogEntry(value, str(row.get("name") or value)))
        except ElevenLabsError as exc:
            warnings.append(str(exc))
    return (tuple(sorted(voices.values(), key=lambda entry: entry.name.casefold())),
            tuple(sorted(models.values(), key=lambda entry: entry.name.casefold())),
            " ".join(dict.fromkeys(warnings)))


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
    from core.api_key_manager import get_api_keys

    voice_id = normalize_voice_id(config.get("voice_id"))
    keys = get_api_keys("elevenlabs")
    if not keys:
        raise RuntimeError("Configure an ElevenLabs API key.")
    model = normalize_model_id(config.get("model"))
    body = json.dumps({"text": text, "model_id": model}).encode()
    failure = ElevenLabsError("ElevenLabs returned no playable speech.")
    deadline = time.monotonic() + 20
    for key in keys:
        if cancelled():
            raise RuntimeError("ElevenLabs speech was cancelled.")
        if time.monotonic() >= deadline:
            break
        selected = voice_id or _default_voice(key)
        for rate in (24_000, 16_000):
            if cancelled():
                raise ElevenLabsError("ElevenLabs speech was cancelled.")
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                break
            request = Request(f"{_API}/v1/text-to-speech/{selected}?output_format=pcm_{rate}", data=body,
                              headers={"xi-api-key": key, "Content-Type": "application/json", "Accept": "audio/pcm"})
            try:
                with urlopen(request, timeout=min(7, remaining)) as response:
                    headers = getattr(response, "headers", None)
                    content_type = headers.get_content_type() if headers is not None else ""
                    pcm = response.read(_MAX_AUDIO_BYTES + 1)
            except HTTPError as exc:
                failure = _api_error(exc, "Text to Speech")
                if failure.format_error and rate == 24_000:
                    continue
                break
            except (OSError, URLError):
                failure = ElevenLabsError("ElevenLabs could not connect.", status="CONNECTION FAILED")
                break
            except (ValueError, UnicodeError):
                failure = ElevenLabsError("ElevenLabs could not use this key. Paste the API key again.", status="INVALID")
                break
            if content_type in {"application/json", "text/html", "audio/mpeg"}:
                failure = ElevenLabsError("ElevenLabs returned an unexpected audio format.")
                if rate == 24_000:
                    continue
                break
            if not pcm or len(pcm) % 2 or len(pcm) > _MAX_AUDIO_BYTES:
                failure = ElevenLabsError("ElevenLabs returned incomplete or oversized audio.")
                break
            stream = io.BytesIO()
            with wave.open(stream, "wb") as output:
                output.setparams((1, 2, rate, 0, "NONE", "not compressed"))
                output.writeframes(pcm)
            return stream.getvalue()
    raise failure
