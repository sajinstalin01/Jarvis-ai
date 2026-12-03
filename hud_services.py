"""Bounded, read-only dashboard work performed outside the GUI thread."""
import json
import hashlib
from datetime import datetime
from time import monotonic
from urllib.parse import urlencode
from urllib.request import urlopen

import psutil

from core.api_key_manager import get_api_keys, probe_api_key


def local_greeting(address="", now=None):
    current = now if now is not None else datetime.now().astimezone()
    hour = current.hour
    greeting = "Good morning" if hour < 12 else "Good afternoon" if hour < 18 else "Good evening"
    return greeting + (f", {address.strip()}" if address.strip() else "") + "."


def optional(read):
    try:
        return read()
    except (AttributeError, OSError, psutil.Error, ValueError, TypeError):
        return None


def detailed_metrics(previous_disk, previous_net, elapsed):
    disk = optional(psutil.disk_io_counters)
    network = optional(psutil.net_io_counters)
    memory = optional(psutil.virtual_memory)
    battery = optional(psutil.sensors_battery) if hasattr(psutil, "sensors_battery") else None
    frequency = optional(psutil.cpu_freq)
    addresses = optional(psutil.net_if_addrs) or {}
    adapters = optional(psutil.net_if_stats) or {}
    active = [name for name, stats in adapters.items() if stats.isup and any(
        getattr(address.family, "name", "") in {"AF_INET", "AF_INET6"}
        and not address.address.startswith(("127.", "::1", "169.254.", "fe80:"))
        for address in addresses.get(name, [])) and not name.casefold().startswith("loopback")]
    active.sort(key=lambda name: (
        any(token in name.casefold() for token in ("virtual", "vmware", "docker", "vethernet", "tunnel")),
        not any(token in name.casefold() for token in ("wifi", "wi-fi", "ethernet", "wireless")),
    ))
    elapsed = max(.01, elapsed)

    def speed(first, current, key):
        if first is not None and current is not None:
            return max(0, getattr(current, key) - getattr(first, key)) / elapsed
        return None

    from pathlib import Path
    return {
        "disk": optional(lambda: psutil.disk_usage(Path.home().anchor or "/").percent),
        "ram_gb": memory.total / 1024 ** 3 if memory else None,
        "mhz": frequency.current if frequency else None,
        "battery": (battery.percent, battery.power_plugged) if battery else None,
        "uptime": optional(lambda: datetime.now().timestamp() - psutil.boot_time()),
        "processes": optional(lambda: len(psutil.pids())),
        "read": speed(previous_disk, disk, "read_bytes"),
        "write": speed(previous_disk, disk, "write_bytes"),
        "download": speed(previous_net, network, "bytes_recv"),
        "upload": speed(previous_net, network, "bytes_sent"),
        "link": active[0] if active else None,
    }, disk, network


def provider_details():
    from jarvis_ai import DEFAULT_GEMINI_MODEL, DEFAULT_GROQ_MODEL
    from memory.config_manager import get_provider_config
    definitions = {
        "gemini": ("Google Gemini", DEFAULT_GEMINI_MODEL),
        "groq": ("Groq", DEFAULT_GROQ_MODEL),
        "openai": ("OpenAI", ""),
        "studio": ("Studio Voice", ""),
        "elevenlabs": ("ElevenLabs", ""),
        "system": ("Offline Voice", "System voices"),
    }
    rows = {}
    for key, (title, default_model) in definitions.items():
        config_key = {"studio": "studio-tts", "elevenlabs": "elevenlabs-tts", "system": "system-tts"}.get(key, key)
        config = get_provider_config(config_key)
        credential = "gemini" if key == "studio" else key
        keys = get_api_keys(credential) if key != "system" else []
        disabled = config.get("enabled") is False
        rows[key] = {
            "title": title, "model": config.get("model") or config.get("voice_id") or default_model,
            "keys": keys if not disabled else [], "disabled": disabled,
            "configured": bool(keys) and not disabled,
            "fingerprint": hashlib.sha256("\x00".join(keys).encode()).digest() if keys and not disabled else b"",
        }
    return rows


def check_connections():
    """Try keys in order. Results returned to the HUD never contain credentials."""
    rows = provider_details()
    checked = datetime.now().astimezone().strftime("%H:%M:%S %Z")
    for key, row in rows.items():
        keys = row.pop("keys")
        if key in {"system", "studio"} or not keys:
            continue
        started = monotonic()
        for credential in keys[:3]:
            result = probe_api_key(key, credential, timeout=5)
            if result["status"] == "VALID":
                break
        row.update(status=result["status"], detail=result["detail"],
                   latency=round((monotonic() - started) * 1000), checked=checked)
    if rows["studio"]["configured"] and "status" in rows["gemini"]:
        authenticated = rows["gemini"]["status"] == "VALID"
        rows["studio"].update(status="AUTHENTICATED" if authenticated else rows["gemini"]["status"],
                              detail="Gemini credential verified. Preview voice to test synthesis."
                              if authenticated else rows["gemini"]["detail"])
    return rows


def _get_json(endpoint, parameters):
    with urlopen(endpoint + "?" + urlencode(parameters), timeout=5) as response:
        return json.loads(response.read(256_000))


def fetch_weather(city):
    """Return the current model weather for an explicitly selected city."""
    locations = _get_json("https://geocoding-api.open-meteo.com/v1/search",
                          {"name": city, "count": 1, "language": "en"}).get("results", [])
    if not locations:
        raise ValueError("City not found")
    point = locations[0]
    report = _get_json("https://api.open-meteo.com/v1/forecast", {
        "latitude": point["latitude"], "longitude": point["longitude"],
        "current": "temperature_2m,weather_code", "timezone": "auto",
    })
    current = report["current"]
    code = int(current["weather_code"])
    condition = ("Clear" if code == 0 else "Cloudy" if code <= 3 else "Fog" if code <= 48 else
                 "Drizzle" if code <= 57 else "Rain" if code <= 67 else "Snow" if code <= 77 else
                 "Showers" if code <= 86 else "Thunderstorm")
    return f"{current['temperature_2m']:.0f} °C · {condition}", point["name"]
