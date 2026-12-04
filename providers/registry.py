"""Speech and chat providers supported by the desktop assistant."""
from copy import deepcopy
from dataclasses import dataclass

from providers.base import Field


def _declaration(provider_id, kind, label, local, *fields):
    return {
        "id": provider_id, "kind": kind, "label": label, "needs": fields,
        "_module": "registry",
        "catalog": ({"id": provider_id, "label": label, "local": local},),
    }


VOICES = ("Orus", "Charon", "Kore", "Zephyr", "Aoede", "Puck")
_PROVIDERS = {
    entry["id"]: entry
    for entry in (
        _declaration("google-stt", "stt", "Google speech recognition", False),
        _declaration("whisper", "stt", "Whisper (local)", True, Field("model", "Whisper model", "base")),
        _declaration("openai", "llm", "OpenAI", False, Field("model", "OpenAI model")),
        _declaration("groq", "llm", "Groq first, Gemini fallback", False, Field("model", "Groq model")),
        _declaration("gemini", "llm", "Gemini first, Groq fallback", False, Field("model", "Gemini model")),
        _declaration("ollama", "llm", "Ollama (local chat)", True, Field("model", "Installed model name")),
        _declaration("system-tts", "tts", "System voice (local)", True,
                     Field("voice_name", "Installed voice (name or ID)"),
                     Field("rate", "Words per minute", "172"), Field("volume", "Volume (0–100)", "100")),
        _declaration("elevenlabs-tts", "tts", "ElevenLabs (authorized voice)", False,
                     Field("voice_id", "Voice ID (optional)"), Field("model", "Speech model", "eleven_flash_v2_5")),
        _declaration("studio-tts", "tts", "Gemini Studio voice", False,
                     Field("voice_id", "Voice", "Orus", "choice", VOICES),
                     Field("model", "Speech model", "gemini-3.8-flash-lite-tts")),
    )
}


def discover(kind):
    return [deepcopy(entry) for entry in _PROVIDERS.values() if entry["kind"] == kind]


def get_declaration(provider_id):
    return deepcopy(_PROVIDERS.get(provider_id))


def selected(kind):
    from memory.config_manager import get_pipeline, get_provider_config

    provider_id = get_pipeline().get(kind, "")
    declaration = _PROVIDERS.get(provider_id)
    if declaration is None or declaration["kind"] != kind:
        return "", {}
    return provider_id, get_provider_config(provider_id)


def missing_fields(provider_id, config):
    from core.api_key_manager import get_api_keys

    if provider_id not in _PROVIDERS:
        return ["supported provider"]
    key_provider = {"groq": "groq", "gemini": "gemini", "openai": "openai", "studio-tts": "gemini", "elevenlabs-tts": "elevenlabs"}.get(provider_id)
    if key_provider and not (str(config.get("api_key") or "").strip() or get_api_keys(key_provider)):
        return [key_provider.upper() + "_API_KEY"]
    return []


def speech_order(selection=None):
    """Honor explicit local speech and discover configured cloud fallbacks."""
    import os
    from core.api_key_manager import get_api_keys
    from memory.config_manager import get_provider_config

    provider, config = selection or selected("tts")
    if provider == "system-tts":
        return [(provider, config)]
    cloud = ("elevenlabs-tts", "studio-tts")
    if not provider and os.getenv("JARVIS_TTS_PROVIDER", "").strip().casefold() == "studio":
        provider, config = "studio-tts", get_provider_config("studio-tts")
    choices = [(provider, config)] if provider in cloud else []
    for candidate, key_name in zip(cloud, ("elevenlabs", "gemini")):
        if candidate != provider and get_api_keys(key_name):
            choices.append((candidate, get_provider_config(candidate)))
    return [*choices, ("system-tts", get_provider_config("system-tts"))]


@dataclass(frozen=True)
class ChatProvider:
    provider_id: str
    config: dict

    def probe(self):
        from core.api_key_manager import get_api_keys, probe_api_key

        key = str(self.config.get("api_key") or "").strip() or next(iter(get_api_keys(self.provider_id)), "")
        result = probe_api_key(self.provider_id, key)
        return result["status"] == "VALID", result["detail"]

    def complete(self, messages, *, tools=None, timeout=None, temperature=None):
        """Adapt the background Gemini helper's text requests to the chat backend."""
        from jarvis_ai import generate_response

        rendered = []
        for entry in messages:
            content = entry.get("content")
            if isinstance(content, list):
                if any(part.get("type") != "text" for part in content):
                    raise ValueError("This background provider accepts text only.")
                content = "\n".join(part.get("text", "") for part in content)
            if content:
                rendered.append({"role": entry.get("role", "user"), "content": str(content)})
        if not rendered:
            raise ValueError("No text to send to the provider.")
        key = str(self.config.get("api_key") or "").strip() or None
        model = str(self.config.get("model") or "").strip() or None
        options = {"groq_key": "", "gemini_key": "", "openai_key": ""}
        options[self.provider_id + "_key"] = key
        options[self.provider_id + "_model"] = model
        answer, _ = generate_response(rendered[-1]["content"], context=rendered[:-1],
                                      timeout=timeout, temperature=temperature, primary=self.provider_id, **options)
        return answer, []


def build(provider_id, config):
    if provider_id in {"groq", "gemini", "openai"}:
        return ChatProvider(provider_id, dict(config))
    raise ValueError(f"No text chat adapter for {provider_id!r}.")


def reset():
    """Providers are built from the current configuration on each use."""
