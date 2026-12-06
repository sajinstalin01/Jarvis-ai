"""Simple persistent key/value memory used by the uploaded HUD's memory panel."""
from __future__ import annotations
import json
from datetime import datetime
from pathlib import Path
from threading import RLock
from tempfile import NamedTemporaryFile
import os
ROOT = Path(__file__).resolve().parents[1]
FILE = Path(__file__).resolve().parent / "long_term.json"
_LOCK = RLock()
def _read(*, strict=False):
    try:
        value = json.loads(FILE.read_bytes())
        if not isinstance(value, list):
            raise ValueError("Invalid memory format.")
        # Preserve the legacy contract: recover valid entries from a mixed list.
        # Only invalid JSON or an invalid top-level shape blocks writes.
        return [record for record in value if isinstance(record, dict)]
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
    with _LOCK: return list(reversed(_read()))
def remember(key, value, category="general"):
    with _LOCK:
        rows=_read(strict=True); now=datetime.now().astimezone().isoformat(timespec="seconds")
        rows=[r for r in rows if not (r.get("key")==key and r.get("category")==category)]
        rows.append({"key":str(key)[:200],"value":str(value)[:4000],"category":str(category)[:40],"updated":now})
        _write(rows)
def forget(key, category="general"):
    with _LOCK:
        rows=_read(strict=True); kept=[r for r in rows if not (r.get("key")==key and r.get("category")==category)]; _write(kept); return len(kept)!=len(rows)
