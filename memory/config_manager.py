"""Small local configuration store used by the uploaded Qt HUD.

Provider secrets remain in .env; this module stores UI preferences only.
"""
from __future__ import annotations
from copy import deepcopy
import json
from pathlib import Path
from tempfile import NamedTemporaryFile
from threading import RLock

ROOT = Path(__file__).resolve().parents[1]
CONFIG_DIR = ROOT / "config"
FILE = CONFIG_DIR / "ui_settings.json"
_LOCK = RLock()
DEFAULT_VOICE = "Kore"
AVAILABLE_VOICES = ["Kore", "Aoede", "Charon", "Fenrir", "Leda", "Orus", "Puck", "Zephyr"]
_DEFAULT = {
    "hud_style": "core", "brief_enabled": False, "briefing_time": "08:00",
    "briefing_speak": False, "calendar_files": [], "voice": DEFAULT_VOICE,
    "wake_at_sign_in": False, "always_listen": False, "stt_language": "en-US", "wake_conversation_seconds": 35,
    "remote_https_url": "", "remote_transport": "auto", "hands_free": False,
    "instagram_url": "https://www.instagram.com/",
    "input_device": "", "output_device": "", "wake_word_enabled": False,
    "push_to_talk_enabled": False, "mic_sensitivity": "normal", "plugins": {}, "plugin_config": {},
    "providers": {}, "pipeline": {"stt": "", "llm": "", "tts": ""},
    "provider_mode": "auto", "sidecar_first": False, "sidecar_provider": "",
}

def _read():
    current = deepcopy(_DEFAULT)
    try:
        data = json.loads(FILE.read_bytes())
    except (OSError, ValueError):
        return current
    if not isinstance(data, dict):
        return current
    current.update((key, value) for key, value in data.items()
                   if key not in _DEFAULT or type(value) is type(_DEFAULT[key]))
    current["calendar_files"] = [path for path in current["calendar_files"] if isinstance(path, str)]
    current["pipeline"] = {kind: provider for kind, provider in current["pipeline"].items()
                           if isinstance(provider, str)}
    providers = {}
    for provider, values in current["providers"].items():
        if not isinstance(values, dict):
            continue
        settings = values.copy()
        for key in ("api_key", "model", "voice_id", "voice_name"):
            if key in settings and not isinstance(settings[key], str):
                del settings[key]
        if "enabled" in settings and type(settings["enabled"]) is not bool:
            del settings["enabled"]
        providers[provider] = settings
    current["providers"] = providers
    current["plugin_config"] = {
        key: values for key, values in current["plugin_config"].items() if isinstance(values, dict)
    }
    return current

def save_all(data=None, **kwargs):
    with _LOCK:
        current = _read()
        if isinstance(data, dict): current.update(data)
        current.update(kwargs)
        FILE.parent.mkdir(parents=True, exist_ok=True)
        temporary = None
        try:
            with NamedTemporaryFile(mode="w", encoding="utf-8", dir=FILE.parent, delete=False) as handle:
                temporary = Path(handle.name)
                json.dump(current, handle, indent=2)
            temporary.replace(FILE)
        finally:
            if temporary is not None:
                temporary.unlink(missing_ok=True)
        return current

def get_state(): return _read()
def get_cfg(namespace=None):
    data = _read()
    if namespace is None: return data
    return data.get("plugin_config", {}).get(str(namespace), {})
def get_hud_style(): return _read().get("hud_style", "core")
def save_hud_style(value): save_all(hud_style="face" if value == "face" else "core")
def get_brief_enabled(): return bool(_read().get("brief_enabled", False))
def save_brief_enabled(value): save_all(brief_enabled=bool(value))
def get_voice(): return _read().get("voice", DEFAULT_VOICE)
def save_voice(value):
    if value in AVAILABLE_VOICES: save_all(voice=value)
def get_input_device(): return _read().get("input_device", "")
def get_output_device(): return _read().get("output_device", "")
def save_input_device(value): save_all(input_device=str(value or ""))
def save_output_device(value): save_all(output_device=str(value or ""))
def get_wake_word_enabled(): return bool(_read().get("wake_word_enabled", False))
def save_wake_word_enabled(value): save_all(wake_word_enabled=bool(value))
def get_push_to_talk_enabled(): return bool(_read().get("push_to_talk_enabled", False))
def save_push_to_talk_enabled(value): save_all(push_to_talk_enabled=bool(value))
def get_mic_sensitivity(): return str(_read().get("mic_sensitivity", "normal"))
def save_mic_sensitivity(value):
    if str(value).lower() in {"low", "normal", "high"}: save_all(mic_sensitivity=str(value).lower())
def get_plugin_enabled(name): return bool(_read().get("plugins", {}).get(str(name), True))
def save_plugin_enabled(name, value):
    with _LOCK:
        data = _read()
        data.setdefault("plugins", {})[str(name)] = bool(value)
        save_all(data)
def save_plugin_config(namespace, values):
    with _LOCK:
        data = _read()
        data.setdefault("plugin_config", {})[str(namespace)] = dict(values)
        save_all(data)
def get_plugin_config(namespace): return dict(get_cfg(namespace))
def get_plugin_settings():
    from features.plugins import settings
    return settings(ROOT / "plugins")
def get_plugins():
    from features.plugins import rows
    return rows(ROOT / "plugins")
def get_pipeline(): return dict(_read().get("pipeline", {}))
def get_provider_config(provider_id): return dict(_read().get("providers", {}).get(str(provider_id), {}))
def get_provider_mode(): return _read().get("provider_mode", "auto")
def get_sidecar_first(): return bool(_read().get("sidecar_first", False))
def get_sidecar_provider(): return _read().get("sidecar_provider", "")
def save_providers(mode="auto", pipeline=None, sidecar_first=False, sidecar_provider="", providers=None, **kwargs):
    data = dict(provider_mode=mode, pipeline=dict(pipeline or {}), sidecar_first=bool(sidecar_first),
                sidecar_provider=sidecar_provider, providers=dict(providers or {}))
    data.update(kwargs)
    save_all(data)
def save_provider_config(provider_id, values):
    with _LOCK:
        providers = _read()["providers"]
        providers[str(provider_id)] = dict(values)
        save_all(providers=providers)
def save_provider_selection(pipeline, changes, **preferences):
    with _LOCK:
        data = _read()
        providers = data.setdefault("providers", {})
        for provider_id, values in changes.items():
            providers.setdefault(provider_id, {}).update(values)
        save_all(data, pipeline=dict(pipeline), **preferences)
def save_ns(namespace, values): save_plugin_config(namespace, values)
def get_desktop_dir(): return str(Path.home() / "Desktop")
def get_gpu(): return -1
def get_temp(): return -1
def get_declaration(provider_id):
    from providers.registry import get_declaration as declaration
    return declaration(provider_id)
