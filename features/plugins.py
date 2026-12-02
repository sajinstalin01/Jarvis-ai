"""Manifest extensions that invoke supported, read-only JARVIS commands."""
import json
import re

from memory.config_manager import get_plugin_config, get_plugin_enabled

_COMMANDS = frozenset({"tasks list", "tasks due", "monitor snapshot", "activity log"})
_ID = re.compile(r"[a-z0-9][a-z0-9_-]{0,49}")


def _manifests(directory):
    for path in sorted(directory.glob("*/manifest.json")):
        try:
            if not path.resolve().is_relative_to(directory.resolve()) or path.stat().st_size > 65_536:
                raise ValueError("Manifest exceeds the supported size or location.")
            data = json.loads(path.read_text(encoding="utf-8"))
            if not isinstance(data, dict) or any(
                not isinstance(data.get(key), str) or not data[key].strip()
                for key in ("name", "version", "description")
            ):
                raise ValueError("Name, version and description are required.")
            if not _ID.fullmatch(path.parent.name):
                raise ValueError("Use a lowercase plugin directory name.")
            actions = data.get("actions", {})
            if not isinstance(actions, dict) or any(
                not _ID.fullmatch(action) or not isinstance(command, str) or command not in _COMMANDS
                for action, command in actions.items()
            ):
                raise ValueError("Actions must reference a supported read-only command.")
            fields = data.get("settings", [])
            if not isinstance(fields, list) or len(fields) > 12 or any(
                not isinstance(field, dict) or not _ID.fullmatch(str(field.get("key", "")))
                or field.get("type") not in {"text", "choice", "toggle"}
                or (field["type"] == "choice" and (
                    not isinstance(field.get("options"), list) or not field["options"]
                    or any(not isinstance(option, str) for option in field["options"])
                ))
                for field in fields
            ):
                raise ValueError("Invalid plugin settings.")
            data["actions"] = actions
            data["settings"] = fields
            yield path, data, ""
        except (OSError, ValueError, TypeError) as exc:
            yield path, None, str(exc)[:200]


def rows(directory):
    result = []
    for path, data, error in _manifests(directory):
        name = data["name"] if data else path.parent.name
        result.append({
            "name": name,
            "id": path.parent.name,
            "description": f"{data['description']} · v{data['version']}" if data else "Invalid manifest",
            "file": str(path.relative_to(directory.parent)),
            "valid": data is not None,
            "error": error,
            "enabled": bool(data and get_plugin_enabled(name)),
            "actions": list(data["actions"]) if data else [],
        })
    return result


def settings(directory):
    return [
        {"namespace": path.parent.name, "title": data["name"], "fields": data["settings"],
         "values": get_plugin_config(path.parent.name)}
        for path, data, _ in _manifests(directory)
        if data and data["settings"] and get_plugin_enabled(data["name"])
    ]


def run(directory, plugin_id, action, dispatch):
    for path, data, error in _manifests(directory):
        if path.parent.name != plugin_id:
            continue
        if data is None:
            return f"Plugin is invalid. {error}"
        if not get_plugin_enabled(data["name"]):
            return f"{data['name']} is disabled. Enable it in the Plugins panel."
        command = data["actions"].get(action)
        if not command:
            names = ", ".join(data["actions"]) or "none"
            return f"Available actions for {plugin_id}: {names}."
        defaults = {field["key"]: field.get("default") for field in data["settings"]}
        title = str(get_plugin_config(plugin_id).get("title", defaults.get("title") or ""))[:120].strip()
        result = dispatch(command)
        return f"{title}\n{result}" if title else result
    return f"Plugin '{plugin_id}' was not found. Use 'plugins list'."
