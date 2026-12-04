"""Wall-clock and speech settings shared by the HUD and the startup greeting."""
from datetime import datetime
import re
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

DEFAULT_TEMPLATES = {
    "morning": "{greeting} {assistant} is ready.",
    "afternoon": "{greeting} {assistant} is ready.",
    "evening": "{greeting} {assistant} is ready.",
}
ENGINES = {
    "gemini": "Gemini Studio (system voice if unavailable)",
    "current": "Follow Engine & Voice",
    "system": "Windows system voice",
}


def named_zone(value):
    if not value:
        return None
    try:
        return ZoneInfo(value)
    except (ZoneInfoNotFoundError, ValueError):
        try:
            from dateutil.zoneinfo import get_zonefile_instance
            return get_zonefile_instance().zones.get(value)
        except ImportError:
            return None


def local_clock(zone="", now=None):
    current = now if now is not None else datetime.now().astimezone()
    selected = named_zone(zone)
    return current.astimezone(selected) if selected else current


def day_period(current):
    return "morning" if 5 <= current.hour < 12 else "afternoon" if 12 <= current.hour < 18 else "evening"


def local_greeting(address="", now=None, *, zone=""):
    current = local_clock(zone, now)
    phrase = "Good " + day_period(current)
    address = str(address).strip()
    return phrase + (f", {address}" if address else "") + "."


def startup_message(settings, assistant, now=None):
    current = local_clock(settings.timezone, now)
    period = day_period(current)
    template = getattr(settings, f"startup_{period}") or DEFAULT_TEMPLATES[period]
    values = {
        "greeting": local_greeting(settings.address, current),
        "assistant": assistant,
        "address": settings.address,
        "time": current.strftime("%H:%M") if settings.clock_24h else current.strftime("%I:%M %p").lstrip("0"),
        "timezone": current.tzname() or "local time",
    }
    return re.sub(r"\{(greeting|assistant|address|time|timezone)\}", lambda match: values[match[1]], template).strip()


def startup_selection(settings):
    from core.api_key_manager import get_api_keys
    from memory.config_manager import get_provider_config, get_state
    from providers.registry import selected

    if settings.startup_engine == "current":
        provider, config = selected("tts")
        if provider:
            if provider == "studio-tts":
                config = {**config, "voice_id": config.get("voice_id") or get_state().get("voice"),
                          "speech_style": settings.style}
            return provider, config
    if settings.startup_engine != "system" and get_api_keys("gemini"):
        config = get_provider_config("studio-tts")
        voice = config.get("voice_id") or get_state().get("voice")
        return "studio-tts", {**config, "voice_id": voice, "speech_style": settings.style}
    if settings.startup_engine != "system" and get_api_keys("elevenlabs"):
        return "elevenlabs-tts", get_provider_config("elevenlabs-tts")
    return "system-tts", get_provider_config("system-tts")
