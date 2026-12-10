"""Simple persistent key/value memory used by the uploaded HUD's memory panel."""
from __future__ import annotations
import json
from datetime import datetime
from pathlib import Path
from threading import RLock
from tempfile import NamedTemporaryFile
import os
import sys
from memory.recall import unpack_archive
ROOT = Path(__file__).resolve().parents[1]
FILE = ((Path(sys.executable).parent / "memory") if getattr(sys, "frozen", False)
        else Path(__file__).resolve().parent) / "long_term.json"
_LOCK = RLock()
def _read(*, strict=False):
    try:
        value = json.loads(FILE.read_bytes())
        unpack_archive(value)
        return value
    except FileNotFoundError:
        return []
    except (OSError, ValueError):
        if strict:
            raise
        return []

def _write(rows):
    FILE.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with NamedTemporaryFile(mode="w", encoding="utf-8", dir=FILE.parent,
                                prefix=".memory-", suffix=".tmp", delete=False) as handle:
            temporary = Path(handle.name)
            json.dump(rows, handle, indent=2, ensure_ascii=False)
            handle.flush()
            os.fsync(handle.fileno())
        temporary.replace(FILE)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
def all_entries_for_ui():
    with _LOCK:
        rows, _ = unpack_archive(_read())
        return sorted(reversed(rows), key=lambda row: str(row.get("updated") or ""), reverse=True)


def legacy_archive():
    with _LOCK:
        archive = _read(strict=True)
        rows, sessions = unpack_archive(archive)
        return rows, sessions, isinstance(archive, dict)
def remember(key, value, category="general"):
    with _LOCK:
        data = _read(strict=True)
        now = datetime.now().astimezone().isoformat(timespec="seconds")
        if isinstance(data, dict):
            if category == "sessions":
                raise ValueError("The sessions field is reserved for session summaries.")
            data.setdefault(category, {})[key] = {"value": str(value), "updated": now}
        else:
            rows, _ = unpack_archive(data)
            data = [r for r in rows if (r["key"], r.get("category", "general")) != (key, category)]
            data.append({"key": key, "value": str(value), "category": category, "updated": now})
        _write(data)
def forget(key, category="general"):
    with _LOCK:
        data = _read(strict=True)
        if isinstance(data, dict):
            section = data.get(category)
            if not isinstance(section, dict) or key not in section:
                return False
            del section[key]
        else:
            rows, _ = unpack_archive(data)
            data = [r for r in rows if (r["key"], r.get("category", "general")) != (key, category)]
            if len(data) == len(rows):
                return False
        _write(data)
        return True
