"""Generate optional cloud speech with the configured Gemini credential."""
import base64
import json
from urllib.error import HTTPError
from urllib.request import Request, urlopen

DEFAULT_MODEL = "gemini-3.8-flash-lite-tts"
DEFAULT_VOICE = "Orus"
_STYLE = "Calm professional British English delivery. Clear diction, a measured pace and natural pauses."


def render_studio(text, config):
    from core.api_key_manager import classify_api_error, get_api_keys

    keys = get_api_keys("gemini")
    if not keys:
        raise RuntimeError("Configure a Gemini API key to use Studio voice.")
    body = {
        "model": str(config.get("model") or DEFAULT_MODEL),
        "input": [{
            "type": "user_input",
            "content": [{"type": "text", "text": text, "annotations": [
                {"type": "speech_metadata", "style": _STYLE},
            ]}],
        }],
        "response_format": {"type": "audio"},
        "generation_config": {"speech_config": [{"voice": config.get("voice_id") or DEFAULT_VOICE}]},
        "store": False,
    }
    for key in keys:
        request = Request(
            "https://generativelanguage.googleapis.com/v1beta/interactions",
            data=json.dumps(body).encode("utf-8"),
            headers={"Content-Type": "application/json", "x-goog-api-key": key},
        )
        try:
            with urlopen(request, timeout=15) as response:
                result = json.load(response)
            break
        except HTTPError as exc:
            raw = exc.read(16_384).decode("utf-8", errors="replace") if exc.fp else ""
            status, detail = classify_api_error(exc, raw)
            exc.close()
            if status not in {"INVALID", "RATE LIMITED"} and exc.code != 403:
                raise RuntimeError(detail) from None
    else:
        raise RuntimeError(detail)
    audio = next(
        (part.get("data") for step in reversed(result.get("steps", []))
         if step.get("type") == "model_output"
         for part in reversed(step.get("content", [])) if part.get("type") == "audio"),
        None,
    )
    if not audio:
        raise RuntimeError("Studio voice returned no audio.")
    return base64.b64decode(audio, validate=True)
