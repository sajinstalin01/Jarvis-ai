"""Local services for JARVIS: SQLite history/memory, reminders, metrics and safe diagnostics."""
from __future__ import annotations

import json
import os
import calendar
from contextlib import contextmanager
import platform
import re
import shutil
import sqlite3
import subprocess
import sys
import time
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent
DATA_DIR = ROOT / "jarvis_data"
DB_PATH = DATA_DIR / "jarvis.sqlite3"
SAFE_WEBSITES = {
    "google": "https://www.google.com",
    "youtube": "https://www.youtube.com",
    "github": "https://github.com",
    "gmail": "https://mail.google.com",
    "wikipedia": "https://www.wikipedia.org",
}


class JarvisStore:
    """Small local SQLite store. No conversation data is sent to a remote service."""

    def __init__(self, db_path: Path | str = DB_PATH):
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_db()

    @contextmanager
    def _connect(self, *, timeout=10):
        connection = sqlite3.connect(str(self.db_path), timeout=timeout)
        connection.row_factory = sqlite3.Row
        try:
            yield connection
            connection.commit()
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    def _init_db(self):
        with self._connect(timeout=1) as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS messages (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    created_at TEXT NOT NULL,
                    speaker TEXT NOT NULL,
                    content TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS memories (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    created_at TEXT NOT NULL,
                    content TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS reminders (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    created_at TEXT NOT NULL,
                    due_at TEXT NOT NULL,
                    message TEXT NOT NULL,
                    recurrence TEXT NOT NULL DEFAULT 'once',
                    enabled INTEGER NOT NULL DEFAULT 1
                );
                CREATE TABLE IF NOT EXISTS workflows (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT NOT NULL UNIQUE COLLATE NOCASE,
                    steps_json TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS action_audit (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    created_at TEXT NOT NULL,
                    action TEXT NOT NULL,
                    outcome TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS daily_briefings (
                    local_date TEXT PRIMARY KEY,
                    created_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS memory_migrations (
                    name TEXT PRIMARY KEY
                );
            """)
            columns = {row[1] for row in db.execute("PRAGMA table_info(messages)")}
            if "conversation" not in columns:
                db.execute("ALTER TABLE messages ADD COLUMN conversation TEXT NOT NULL DEFAULT 'legacy'")
            db.execute("CREATE INDEX IF NOT EXISTS messages_conversation ON messages(conversation, id)")

    @staticmethod
    def _now():
        return datetime.now().astimezone().isoformat(timespec="seconds")

    def claim_daily_briefing(self, day) -> bool:
        with self._connect() as db:
            return db.execute("INSERT OR IGNORE INTO daily_briefings VALUES (?, ?)",
                              (day.isoformat(), self._now())).rowcount == 1

    def briefing_already_run(self, day) -> bool:
        with self._connect() as db:
            return db.execute("SELECT 1 FROM daily_briefings WHERE local_date = ?",
                              (day.isoformat(),)).fetchone() is not None

    def save_message(self, speaker: str, content: str, *, conversation="legacy"):
        with self._connect() as db:
            db.execute("INSERT INTO messages(created_at,speaker,content,conversation) VALUES(?,?,?,?)",
                       (self._now(), speaker[:40], str(content)[:20000], conversation))

    def search_history(self, query: str = "", limit: int = 50, *, conversation=None):
        q = f"%{query.strip()}%"
        with self._connect(timeout=.075 if conversation is not None else 10) as db:
            rows = db.execute(
                "SELECT id,created_at,speaker,content FROM messages "
                "WHERE (?='' OR content LIKE ?) AND (? IS NULL OR conversation=?) ORDER BY id DESC LIMIT ?",
                (query.strip(), q, conversation, conversation, max(1, min(int(limit), 200))),
            ).fetchall()
        return [dict(row) for row in rows]

    def conversations(self):
        with self._connect(timeout=.075) as db:
            rows = db.execute(
                "WITH threads AS (SELECT conversation, MIN(id) AS first, MAX(id) AS last "
                "FROM messages WHERE conversation!='legacy' GROUP BY conversation) "
                "SELECT threads.conversation, substr(messages.content,1,47) AS title FROM threads "
                "JOIN messages ON messages.id=threads.first ORDER BY threads.last DESC LIMIT 100"
            ).fetchall()
        return [dict(row) for row in rows]

    def delete_conversation(self, conversation):
        with self._connect() as db:
            db.execute("DELETE FROM messages WHERE conversation=?", (conversation,))

    def clear_history(self):
        with self._connect() as db:
            db.execute("DELETE FROM messages")

    def record_action(self, action: str, outcome: str = "completed"):
        """Record a compact action category without storing user command text."""
        with self._connect() as db:
            db.execute("INSERT INTO action_audit(created_at,action,outcome) VALUES(?,?,?)",
                       (self._now(), str(action)[:80], str(outcome)[:40]))

    def recent_actions(self, limit: int = 30):
        with self._connect() as db:
            rows=db.execute("SELECT created_at,action,outcome FROM action_audit ORDER BY id DESC LIMIT ?",
                            (max(1,min(int(limit),100)),)).fetchall()
        return [dict(row) for row in rows]

    def remember(self, content: str):
        content = content.strip()
        if not content:
            raise ValueError("Memory text cannot be empty.")
        with self._connect() as db:
            cursor = db.execute("INSERT INTO memories(created_at,content) VALUES(?,?)",
                                (self._now(), content))
            return int(cursor.lastrowid)

    def list_memories(self, query: str = "", limit: int = 100, before_id: int | None = None):
        with self._connect() as db:
            rows = db.execute(
                "SELECT id,created_at,content FROM memories WHERE (?='' OR content LIKE ?) "
                "AND (? IS NULL OR id < ?) ORDER BY id DESC LIMIT ?",
                (query.strip(), f"%{query.strip()}%", before_id, before_id, max(1, min(int(limit), 200))),
            ).fetchall()
        return [dict(row) for row in rows]

    def memory_count(self):
        with self._connect() as db:
            return db.execute("SELECT COUNT(*) FROM memories").fetchone()[0]

    def update_memory(self, memory_id, content):
        content = str(content).strip()
        if not content:
            raise ValueError("Memory text cannot be empty.")
        with self._connect() as db:
            return bool(db.execute("UPDATE memories SET content=? WHERE id=?",
                                   (content, int(memory_id))).rowcount)

    def export_memories(self):
        with self._connect() as db:
            return [dict(row) for row in db.execute("SELECT created_at,content FROM memories ORDER BY id")]

    def import_memories(self, records):
        if not isinstance(records, list):
            raise ValueError("The import must contain a JSON list of memories.")
        with self._connect() as db:
            existing = {row[0] for row in db.execute("SELECT content FROM memories")}
            fresh = []
            for record in records:
                if not isinstance(record, dict) or not isinstance(record.get("content"), str):
                    raise ValueError("Every memory must have a text content field.")
                content = record["content"].strip()
                if content and content not in existing:
                    fresh.append((self._now(), content))
                    existing.add(content)
            db.executemany("INSERT INTO memories(created_at,content) VALUES(?,?)", fresh)
            return len(fresh)

    def memory_database_health(self):
        with self._connect() as db:
            return db.execute("PRAGMA quick_check").fetchone()[0]

    def relevant_memories(self, query):
        terms = tuple(dict.fromkeys(re.findall(r"\b\w{4,}\b", str(query).casefold())))[:8]
        if not terms:
            return self.list_memories(limit=8)
        score = " + ".join("(instr(lower(content), ?) > 0)" for _ in terms)
        with self._connect() as db:
            rows = db.execute(f"SELECT id,created_at,content FROM memories ORDER BY ({score}) DESC, id DESC LIMIT 8",
                              terms).fetchall()
        return [dict(row) for row in rows]

    def import_legacy_memories(self, entries):
        """Bring earlier Memory panel entries into the active SQLite store once."""
        if not entries:
            return
        with self._connect() as db:
            if not db.execute("INSERT OR IGNORE INTO memory_migrations VALUES ('legacy-json')").rowcount:
                return
            existing = {row[0] for row in db.execute("SELECT content FROM memories")}
            for item in reversed(entries):
                if not isinstance(item, dict) or not item.get("value"):
                    continue
                content = f"{item.get('key', 'Note')}: {item['value']}"
                if content not in existing:
                    db.execute("INSERT INTO memories(created_at,content) VALUES(?,?)",
                               (str(item.get("updated") or self._now()), content))
                    existing.add(content)

    def forget_memory(self, memory_id: int):
        with self._connect() as db:
            cursor = db.execute("DELETE FROM memories WHERE id=?", (int(memory_id),))
            return cursor.rowcount > 0

    def add_reminder(self, message: str, due_at: datetime, recurrence: str = "once"):
        recurrence = recurrence.lower().strip()
        if recurrence not in {"once", "daily", "weekly", "monthly"}:
            raise ValueError("Recurrence must be once, daily, weekly or monthly.")
        if due_at.tzinfo is None:
            due_at = due_at.astimezone()
        with self._connect() as db:
            cursor = db.execute(
                "INSERT INTO reminders(created_at,due_at,message,recurrence,enabled) VALUES(?,?,?,?,1)",
                (self._now(), due_at.isoformat(timespec="seconds"), message.strip()[:1000], recurrence),
            )
            return int(cursor.lastrowid)

    def list_reminders(self, include_disabled: bool = False):
        with self._connect() as db:
            rows = db.execute(
                "SELECT id,due_at,message,recurrence,enabled FROM reminders "
                + ("" if include_disabled else "WHERE enabled=1 ") + "ORDER BY due_at LIMIT 100"
            ).fetchall()
        return [dict(row) for row in rows]

    def delete_reminder(self, reminder_id: int):
        with self._connect() as db:
            cursor = db.execute("DELETE FROM reminders WHERE id=?", (int(reminder_id),))
            return cursor.rowcount > 0

    def snooze_reminder(self, reminder_id: int, minutes: int):
        """Move an active reminder forward by a bounded number of minutes."""
        minutes=int(minutes)
        if not 1 <= minutes <= 10080:
            raise ValueError("Snooze duration must be between 1 minute and 7 days.")
        due=(datetime.now().astimezone()+timedelta(minutes=minutes)).isoformat(timespec="seconds")
        with self._connect() as db:
            cur=db.execute("UPDATE reminders SET due_at=?,enabled=1 WHERE id=?",(due,int(reminder_id)))
            return cur.rowcount > 0

    def due_reminders(self, now: datetime | None = None):
        now = now or datetime.now().astimezone()
        due = []
        with self._connect() as db:
            rows = db.execute(
                "SELECT id,due_at,message,recurrence FROM reminders WHERE enabled=1"
            ).fetchall()
            for row in rows:
                try:
                    due_at = datetime.fromisoformat(row["due_at"])
                    if due_at.tzinfo is None:
                        due_at = due_at.astimezone()
                    if due_at <= now:
                        due.append(dict(row))
                        if row["recurrence"] == "daily":
                            next_due = due_at + timedelta(days=max(1, (now - due_at).days + 1))
                            db.execute("UPDATE reminders SET due_at=? WHERE id=?",
                                       (next_due.isoformat(timespec="seconds"), row["id"]))
                        elif row["recurrence"] == "weekly":
                            days = max(1, (now - due_at).days // 7 + 1) * 7
                            next_due = due_at + timedelta(days=days)
                            db.execute("UPDATE reminders SET due_at=? WHERE id=?",
                                       (next_due.isoformat(timespec="seconds"), row["id"]))
                        elif row["recurrence"] == "monthly":
                            next_due=due_at
                            while next_due<=now:
                                month=next_due.month%12+1; year=next_due.year+(1 if next_due.month==12 else 0)
                                next_due=next_due.replace(year=year,month=month,day=min(next_due.day,calendar.monthrange(year,month)[1]))
                            db.execute("UPDATE reminders SET due_at=? WHERE id=?",(next_due.isoformat(timespec="seconds"),row["id"]))
                        else:
                            db.execute("UPDATE reminders SET enabled=0 WHERE id=?", (row["id"],))
                except (ValueError, TypeError):
                    db.execute("UPDATE reminders SET enabled=0 WHERE id=?", (row["id"],))
        return due

    def save_workflow(self, name: str, steps: list[str]):
        name = name.strip()
        if not name or not steps:
            raise ValueError("Workflow name and at least one step are required.")
        if len(steps) > 10:
            raise ValueError("A workflow can contain at most 10 steps.")
        for step in steps:
            normalized = step.strip().lower()
            if not (normalized.startswith("launch ") or normalized.startswith("open ") or normalized.startswith("search ")):
                raise ValueError("Only launch, open, and search steps are allowed.")
            if normalized.startswith("open ") and normalized[5:].strip().startswith(("http://", "https://", "file:", "javascript:")):
                raise ValueError("Workflows can open named websites, not arbitrary URLs.")
        with self._connect() as db:
            db.execute(
                "INSERT INTO workflows(name,steps_json,created_at) VALUES(?,?,?) "
                "ON CONFLICT(name) DO UPDATE SET steps_json=excluded.steps_json,created_at=excluded.created_at",
                (name, json.dumps([step.strip() for step in steps]), self._now()),
            )

    def list_workflows(self):
        with self._connect() as db:
            rows = db.execute("SELECT id,name,steps_json FROM workflows ORDER BY name").fetchall()
        result = []
        for row in rows:
            try:
                steps = json.loads(row["steps_json"])
                if isinstance(steps, list):
                    result.append({"id": row["id"], "name": row["name"], "steps": steps})
            except (ValueError, TypeError):
                continue
        return result

    def get_workflow(self, name: str):
        for workflow in self.list_workflows():
            if workflow["name"].casefold() == name.strip().casefold():
                return workflow
        return None

    def delete_workflow(self, name: str):
        with self._connect() as db:
            cursor = db.execute("DELETE FROM workflows WHERE name=? COLLATE NOCASE", (name.strip(),))
            return cursor.rowcount > 0


def system_metrics():
    """Return available live metrics. psutil is optional and failures are non-fatal."""
    result: dict[str, Any] = {
        "host": platform.node(),
        "platform": platform.platform(),
        "python": platform.python_version(),
    }
    try:
        import psutil
        result.update({
            "cpu_percent": psutil.cpu_percent(interval=0.15),
            "memory_percent": psutil.virtual_memory().percent,
            "memory_used_gb": psutil.virtual_memory().used / (1024 ** 3),
            "disk_percent": psutil.disk_usage(str(Path.home().anchor or "/")).percent,
            "network_sent_mb": psutil.net_io_counters().bytes_sent / (1024 ** 2),
            "network_recv_mb": psutil.net_io_counters().bytes_recv / (1024 ** 2),
        })
        try:
            battery = psutil.sensors_battery()
            result["battery_percent"] = battery.percent if battery else None
        except (AttributeError, OSError):
            result["battery_percent"] = None
        try:
            temps = psutil.sensors_temperatures()
            readings = []
            for entries in temps.values():
                for entry in entries:
                    if entry.current is not None:
                        readings.append(float(entry.current))
            result["temperatures_c"] = readings[:8]
        except (AttributeError, OSError):
            result["temperatures_c"] = []
    except ImportError:
        result["metrics_note"] = "Install psutil to enable CPU, RAM, disk and network metrics."
    except Exception as exc:
        result["metrics_note"] = f"Some metrics are unavailable: {exc}"
    return result


def developer_diagnostics():
    """Read-only project diagnostics. Never runs arbitrary shell input."""
    import ast
    report = [
        f"Project: {ROOT}",
        f"Python: {sys.version.split()[0]}",
        f"Platform: {platform.platform()}",
    ]
    source = ROOT / "jarvis.py"
    try:
        ast.parse(source.read_text(encoding="utf-8"), filename=str(source))
        report.append("jarvis.py syntax: OK")
    except (OSError, SyntaxError) as exc:
        report.append(f"jarvis.py syntax: ERROR — {exc}")
    git = shutil.which("git")
    if git and (ROOT / ".git").exists():
        for args, label in ((["status", "--short"], "Git status"), (["log", "-1", "--oneline"], "Latest commit")):
            try:
                result = subprocess.run([git, *args], cwd=ROOT, capture_output=True, text=True, timeout=8)
                report.append(f"{label}: {(result.stdout or result.stderr).strip() or 'clean'}")
            except (OSError, subprocess.SubprocessError) as exc:
                report.append(f"{label}: unavailable ({exc})")
    else:
        report.append("Git: unavailable or this folder is not a repository")
    return "\n".join(report)


def parse_reminder_command(text: str, now: datetime | None = None):
    """Parse explicit forms: 'remind me in 10 minutes to stretch' or 'remind me daily to review'."""
    import re
    now = now or datetime.now().astimezone()
    value = text.strip()
    match = re.fullmatch(r"remind me in (\d+) (minute|minutes|hour|hours|day|days) to (.+)", value, re.I)
    if match:
        amount = int(match.group(1))
        unit = match.group(2).lower()
        if amount < 1 or amount > 365:
            raise ValueError("Reminder delay must be between 1 and 365 units.")
        delta = timedelta(minutes=amount) if unit.startswith("minute") else timedelta(hours=amount) if unit.startswith("hour") else timedelta(days=amount)
        return match.group(3).strip(), now + delta, "once"
    match = re.fullmatch(r"remind me (daily|weekly|monthly) to (.+)", value, re.I)
    if match:
        recurrence = match.group(1).lower()
        return match.group(2).strip(), now + timedelta(days=1 if recurrence == "daily" else 7 if recurrence=="weekly" else 30), recurrence
    return None
