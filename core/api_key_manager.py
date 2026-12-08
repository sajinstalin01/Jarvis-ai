"""Local multi-key registry and live health checks for JARVIS API integrations.

Supported services are Groq, Gemini and ElevenLabs. Any number of keys may be
configured per service. Secret values are
never returned by status functions; only a masked suffix is shown.
"""
from __future__ import annotations

import json
import os
import re
from pathlib import Path
from tempfile import NamedTemporaryFile
from threading import RLock
from typing import Any, Callable

ROOT = Path(__file__).resolve().parents[1]
API_FILE = ROOT / "config" / "api_keys.json"
ENV_FILE = ROOT / ".env"
_CONFIG_LOCK = RLock()

PROVIDERS = {
    "whatsapp": {"title": "WhatsApp Cloud", "env": "WHATSAPP_ACCESS_TOKEN", "legacy": ()},
    "groq": {"title": "Groq", "env": "GROQ_API_KEY", "legacy": ("groq_api_key", "groq")},
    "gemini": {"title": "Gemini", "env": "GEMINI_API_KEY", "legacy": ("gemini_api_key", "gemini")},
    "openai": {"title": "OpenAI", "env": "OPENAI_API_KEY", "legacy": ("openai_api_key",)},
    "elevenlabs": {"title": "ElevenLabs", "env": "ELEVENLABS_API_KEY", "legacy": ("elevenlabs_api_key",)},
    "openweather": {"title": "OpenWeather", "env": "OPENWEATHER_API_KEY", "legacy": ("openweather_api_key",)},
    "weatherapi": {"title": "WeatherAPI.com", "env": "WEATHERAPI_API_KEY", "legacy": ("weatherapi_api_key",)},
}
ALIASES = {
    "google": "gemini", "google gemini": "gemini", "genai": "gemini",
}
_KEY_VARIABLE = re.compile(r"(?:(?:GROQ|GEMINI|GOOGLE|OPENAI|ELEVENLABS|OPENWEATHER|WEATHERAPI)_API_KEY|WHATSAPP_ACCESS_TOKEN)(?:S|_\d+)?$", re.I)


def read_environment_file(path: Path) -> dict[str, str]:
    """Read local settings, including BOM, export syntax and quoted values."""
    try:
        lines = path.read_text(encoding="utf-8-sig").splitlines()
    except (OSError, UnicodeError):
        return {}
    values = {}
    for line in lines:
        if "\x00" in line:
            continue
        match = re.fullmatch(r"\s*(?:export\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.*)", line)
        if not match:
            continue
        name, value = match.groups()
        if value[:1] in ('"', "'"):
            quoted = re.fullmatch(r"(['\"])(.*)\1\s*(?:#.*)?", value)
            if not quoted:
                continue
            value = quoted[2]
        elif value.startswith("["):
            try:
                _, end = json.JSONDecoder().raw_decode(value)
            except ValueError:
                continue
            if value[end:].strip() and not value[end:].lstrip().startswith("#"):
                continue
            value = value[:end]
        else:
            value = re.split(r"\s+#", value, maxsplit=1)[0]
        values[name] = value.strip()
    return values


def load_environment_defaults(path: Path, *, include_keys: bool = False) -> None:
    for name, value in read_environment_file(path).items():
        if include_keys or not _KEY_VARIABLE.fullmatch(name):
            os.environ.setdefault(name, value)


def _provider_name(provider: str) -> str:
    value = str(provider or "").strip().casefold().replace("-", "_")
    value = ALIASES.get(value, value).replace(" ", "")
    if value not in PROVIDERS:
        raise ValueError(f"Unsupported API provider: {provider}")
    return value


def _read_config() -> dict[str, Any]:
    try:
        value = json.loads(API_FILE.read_bytes())
        return value if isinstance(value, dict) else {}
    except (OSError, ValueError, TypeError):
        return {}


def save_api_settings(updates: dict[str, Any]) -> None:
    """Update local settings atomically while preserving existing key pools."""
    with _CONFIG_LOCK:
        try:
            current = json.loads(API_FILE.read_bytes())
        except FileNotFoundError:
            current = {}
        if not isinstance(current, dict):
            raise ValueError("API settings must be a JSON object.")
        # Protect scalar legacy keys as well as keys managed through the pool UI.
        # Preserve existing DPAPI ciphertext and non-Windows behavior.
        from core.windows_credentials import protect
        changes = dict(updates)
        legacy_fields = {field for definition in PROVIDERS.values() for field in definition["legacy"]}
        for field in legacy_fields:
            value = changes.get(field)
            if isinstance(value, str) and value.strip() and not value.startswith("dpapi:user:v1:"):
                changes[field] = protect(value)
        current.update(changes)
        API_FILE.parent.mkdir(parents=True, exist_ok=True)
        temporary = None
        try:
            with NamedTemporaryFile(mode="w", encoding="utf-8", dir=API_FILE.parent,
                                    prefix=".api-keys-", suffix=".tmp", delete=False) as handle:
                temporary = Path(handle.name)
                json.dump(current, handle, indent=2)
            temporary.replace(API_FILE)
        finally:
            if temporary is not None:
                temporary.unlink(missing_ok=True)


def _clean_key(value: str) -> str:
    value = value.strip()
    if len(value) >= 2 and value[0] == value[-1] and value[0] in ('"', "'"):
        return value[1:-1].strip()
    return value


def _values(value: Any) -> list[str]:
    """Normalize a single key, a list, or a small {keys: [...]} config shape."""
    if isinstance(value, dict):
        value = value.get("keys", value.get("api_keys", value.get("key", [])))
    if isinstance(value, str):
        value = value.strip()
        if not value:
            return []
        if value.startswith("["):
            try:
                parsed = json.loads(value)
                if isinstance(parsed, list):
                    value = parsed
            except ValueError:
                return []
        if isinstance(value, str):
            value = re.split(r"[;\r\n]+", value)
    if not isinstance(value, (list, tuple, set)):
        return []
    result = []
    for item in value:
        if isinstance(item, str) and item.strip():
            from core.windows_credentials import reveal
            clear = reveal(item.strip())
            if clear:
                result.append(clear)
    return result


def get_api_keys(provider: str, *, config: dict[str, Any] | None = None,
                 env: dict[str, str] | None = None) -> list[str]:
    """Return unique keys in priority order, without imposing a pool-size limit.

    Supported formats:
      - GROQ_API_KEY, GROQ_API_KEY_2, GROQ_API_KEY_3, ...
      - GROQ_API_KEYS='["key1", "key2"]' (JSON array)
      - config/api_keys.json: {"api_keys": {"groq": ["key1", "key2"]}}
      - legacy provider-specific fields such as "gemini_api_key".
    """
    name = _provider_name(provider)
    definition = PROVIDERS[name]
    if env is None:
        environment = {key.upper(): value for key, value in read_environment_file(ENV_FILE).items()}
        environment.update({key.upper(): value for key, value in os.environ.items()
                            if value.strip() and _KEY_VARIABLE.fullmatch(key)})
    else:
        environment = {key.upper(): value for key, value in env.items()}
    settings = _read_config() if config is None else config
    base = definition["env"]
    candidates: list[str] = []

    for alias in (base, "GOOGLE_API_KEY") if name == "gemini" else (base,):
        candidates.extend(_values(environment.get(alias, "")))
        numbered = []
        for env_name, value in environment.items():
            match = re.fullmatch(re.escape(alias) + r"_(\d+)", env_name)
            if match:
                numbered.append((int(match.group(1)), value))
        for _, value in sorted(numbered):
            candidates.extend(_values(value))
        candidates.extend(_values(environment.get(alias + "S", "")))

    all_keys = settings.get("api_keys", {})
    if isinstance(all_keys, dict):
        for key_name in (name, base, base.casefold(), base.lower() + "s"):
            if key_name in all_keys:
                candidates.extend(_values(all_keys[key_name]))
    for legacy in definition["legacy"]:
        if legacy in settings:
            candidates.extend(_values(settings[legacy]))

    unique: list[str] = []
    seen: set[str] = set()
    for key in candidates:
        key = _clean_key(key)
        if key and key not in seen:
            seen.add(key)
            unique.append(key)
    return unique


def saved_api_keys(provider: str) -> list[str]:
    return get_api_keys(provider, env={})


def save_key_pools(pools: dict[str, list[str]]) -> None:
    """Replace selected local pools and carry forward every other setting."""
    from core.windows_credentials import is_locked, protect

    with _CONFIG_LOCK:
        stored = _read_config().get("api_keys", {})
        saved = dict(stored) if isinstance(stored, dict) else {}
        updates: dict[str, Any] = {}
        for provider, keys in pools.items():
            name = _provider_name(provider)
            definition = PROVIDERS[name]
            base = definition["env"]
            for alias in (name, base, base.casefold(), base.lower() + "s"):
                previous = saved.get(alias)
                if isinstance(previous, list) and any(isinstance(item, str) and is_locked(item) for item in previous):
                    raise OSError("The current Windows account cannot unlock all existing keys.")
                saved.pop(alias, None)
            clean = (_clean_key(item) for item in keys if isinstance(item, str))
            saved[name] = [protect(item) for item in dict.fromkeys(item for item in clean if item)]
            for legacy in definition["legacy"]:
                updates[legacy] = ""
        save_api_settings({"api_keys": saved, **updates})


def mask_api_key(key: str) -> str:
    value = str(key or "")
    if not value:
        return "(empty)"
    return "••••" + value[-4:] if len(value) > 4 else "••••"


def classify_api_error(exc: Exception, detail: str = "") -> tuple[str, str]:
    """Classify provider errors without printing request headers or API keys."""
    status = getattr(exc, "status_code", None) or getattr(exc, "code", None) or getattr(exc, "status", None)
    response = getattr(exc, "response", None)
    status = status or getattr(response, "status_code", None)
    message = (str(exc) + " " + detail).casefold()
    try:
        status = int(status) if status is not None else None
    except (TypeError, ValueError):
        status = None
    match = re.search(r"\b(400|401|403|404|408|429|500|502|503|504)\b", message)
    if status is None and match:
        status = int(match.group(1))

    if status == 401 or any(term in message for term in (
        "api_key_invalid", "invalid_api_key", "invalid api key", "api key not valid", "unauthenticated", "unauthorized",
    )):
        return "INVALID", "Provider rejected the key (authentication failed)."
    if status == 403 or any(term in message for term in ("permission_denied", "permission denied", "forbidden")):
        return "FAILED", "Provider denied access; verify key permissions and account access."
    if status == 429 or any(term in message for term in ("rate limit", "quota", "resource_exhausted")):
        return "RATE LIMITED", "Provider is reachable, but rate limit or quota was reported."
    if (status == 404 and "model" in message) or "model_decommissioned" in message:
        return "MODEL UNAVAILABLE", "Choose a supported chat model in Engine & Providers."
    if status == 408 or isinstance(exc, (TimeoutError, ConnectionError)) or any(term in message for term in ("timeout", "timed out", "connection error", "connection refused",
                                        "name or service not known", "network is unreachable", "urlerror")):
        return "CONNECTION FAILED", "Could not reach the provider; check internet access and retry."
    # Don't echo provider exception bodies because some SDKs include request details.
    if status is not None:
        return "FAILED", f"Provider request failed (HTTP {status})."
    return "FAILED", f"Provider check failed ({type(exc).__name__})."


def probe_api_key(provider: str, key: str, *, timeout: float = 12.0,
                  clients: dict[str, Callable[[str], Any]] | None = None) -> dict[str, str]:
    """Test one credential with a lightweight authenticated API request."""
    name = _provider_name(provider)
    title = PROVIDERS[name]["title"]
    if not str(key or "").strip():
        return {"provider": title, "key": mask_api_key(key), "status": "NOT CONFIGURED",
                "detail": "No key was provided."}
    try:
        if clients and name in clients:
            clients[name](key)
        elif name == "groq":
            from groq import Groq
            client = Groq(api_key=key, timeout=timeout, max_retries=0)
            try:
                client.models.list()
            finally:
                close = getattr(client, "close", None)
                if callable(close):
                    close()
        elif name == "gemini":
            from google import genai
            client = genai.Client(api_key=key, vertexai=False,
                                  http_options={"timeout": max(1, round(timeout * 1000))})
            try:
                iterator = iter(client.models.list())
                next(iterator, None)
            finally:
                close = getattr(client, "close", None)
                if callable(close):
                    close()
        elif name == "openai":
            from urllib.request import Request, urlopen
            request = Request("https://api.openai.com/v1/models", headers={"Authorization": "Bearer " + key})
            with urlopen(request, timeout=timeout) as response:
                response.read(1024)
        elif name == "elevenlabs":
            from core.elevenlabs_speech import ElevenLabsError, check_catalog_key
            try:
                check_catalog_key(key, timeout=timeout)
            except ElevenLabsError as exc:
                return {"provider": title, "key": mask_api_key(key), "status": exc.status, "detail": str(exc)}
            return {"provider": title, "key": mask_api_key(key), "status": "VALID",
                    "detail": "Voice catalog access verified. Test the selected voice in Engine & Voice."}
        elif name == "whatsapp":
            from core.whatsapp_send import check_cloud_key
            check_cloud_key(key, timeout)
        elif name == "openweather":
            from openweather import probe_weather_key
            probe_weather_key(key, timeout)
        elif name == "weatherapi":
            from weather_api import probe_weather_key
            probe_weather_key(key, timeout)
        return {"provider": title, "key": mask_api_key(key), "status": "VALID",
                "detail": "Authenticated API request succeeded."}
    except Exception as exc:  # SDK/network error types differ by provider version.
        status, detail = classify_api_error(exc)
        return {"provider": title, "key": mask_api_key(key), "status": status, "detail": detail}


def check_all_api_keys(*, providers: list[str] | None = None,
                       config: dict[str, Any] | None = None,
                       env: dict[str, str] | None = None,
                       clients: dict[str, Callable[[str], Any]] | None = None) -> list[dict[str, str]]:
    """Probe every configured key for each provider, plus unconfigured provider rows."""
    names = [_provider_name(p) for p in providers] if providers else list(PROVIDERS)
    results: list[dict[str, str]] = []
    for name in names:
        keys = get_api_keys(name, config=config, env=env)
        if not keys:
            results.append({
                "provider": PROVIDERS[name]["title"], "key": "(none)",
                "status": "NOT CONFIGURED", "detail": "Add a key in the local .env or config/api_keys.json.",
            })
            continue
        for index, key in enumerate(keys, 1):
            row = probe_api_key(name, key, clients=clients)
            row["slot"] = str(index)
            results.append(row)
    return results


def format_api_status(rows: list[dict[str, str]]) -> str:
    lines = ["API KEY HEALTH (key values are masked):"]
    for row in rows:
        slot = f" #{row['slot']}" if row.get("slot") else ""
        lines.append(
            f"{row.get('provider', 'API')}{slot} [{row.get('key', '(hidden)')}] — "
            f"{row.get('status', 'UNKNOWN')}: {row.get('detail', '')}"
        )
    return "\n".join(lines)
