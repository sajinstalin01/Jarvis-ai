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

from memory import recall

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
                CREATE TABLE IF NOT EXISTS news_topics (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    topic_key TEXT NOT NULL UNIQUE,
                    topic TEXT NOT NULL,
                    added TEXT NOT NULL,
                    last_check TEXT NOT NULL DEFAULT ''
                );
                CREATE TABLE IF NOT EXISTS topic_headlines (
                    topic_id INTEGER NOT NULL,
                    digest TEXT NOT NULL,
                    checked_on TEXT NOT NULL,
                    alert TEXT NOT NULL,
                    PRIMARY KEY(topic_id, digest)
                );
                CREATE TABLE IF NOT EXISTS memory_migrations (
                    name TEXT PRIMARY KEY
                );
            """)
            columns = {row[1] for row in db.execute("PRAGMA table_info(messages)")}
            if "conversation" not in columns:
                db.execute("ALTER TABLE messages ADD COLUMN conversation TEXT NOT NULL DEFAULT 'legacy'")
            db.execute("CREATE INDEX IF NOT EXISTS messages_conversation ON messages(conversation, id)")
            db.execute("BEGIN IMMEDIATE")
            columns = {row[1] for row in db.execute("PRAGMA table_info(memories)")}
            if "category" not in columns:
                db.execute("ALTER TABLE memories ADD COLUMN category TEXT NOT NULL DEFAULT 'notes'")
            if "key" not in columns:
                db.execute("ALTER TABLE memories ADD COLUMN key TEXT")
            db.execute("CREATE UNIQUE INDEX IF NOT EXISTS memories_named ON memories(category, key)")
            db.execute("CREATE INDEX IF NOT EXISTS memories_recent ON memories(category, created_at DESC, id DESC)")
            db.execute("CREATE TABLE IF NOT EXISTS memory_sessions (id INTEGER PRIMARY KEY, date TEXT NOT NULL, "
                       "summary TEXT NOT NULL, language TEXT NOT NULL)")
            if db.execute("INSERT OR IGNORE INTO memory_migrations VALUES ('auto-fact-keys-v1')").rowcount:
                from memory.evolution import fact_location
                existing = db.execute("SELECT id,content FROM memories WHERE key IS NULL AND "
                                      "content LIKE 'AUTO-MEMORY [%' ORDER BY id DESC").fetchall()
                for row in existing:
                    match = re.fullmatch(r"AUTO-MEMORY \[(identity|role|response_style|preference|project|tooling)\]: (.+)",
                                         row["content"])
                    if match:
                        category, key = fact_location(*match.groups())
                        db.execute("UPDATE OR IGNORE memories SET category=?,key=?,content=? WHERE id=?",
                                   (category, key, f"{key}: {match[2]}", row["id"]))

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

    def add_news_topic(self, topic, topic_key):
        with self._connect() as db:
            inserted = db.execute("INSERT OR IGNORE INTO news_topics(topic,topic_key,added) VALUES(?,?,?)",
                                  (topic, topic_key, self._now())).rowcount
            label = db.execute("SELECT topic FROM news_topics WHERE topic_key=?", (topic_key,)).fetchone()[0]
            return bool(inserted), label

    def remove_news_topic(self, topic_key):
        """Remove an exact or unique substring match in one transaction."""
        with self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            matches = db.execute("SELECT id,topic FROM news_topics WHERE topic_key=?", (topic_key,)).fetchall()
            if not matches and topic_key:
                matches = db.execute("SELECT id,topic FROM news_topics WHERE instr(topic_key,?)>0 ORDER BY id",
                                     (topic_key,)).fetchall()
            if len(matches) == 1:
                topic_id = matches[0]["id"]
                db.execute("DELETE FROM topic_headlines WHERE topic_id=?", (topic_id,))
                db.execute("DELETE FROM news_topics WHERE id=?", (topic_id,))
            return [row["topic"] for row in matches]

    def news_topics(self, due_on=None):
        with self._connect() as db:
            return [dict(row) for row in db.execute("SELECT id,topic FROM news_topics WHERE "
                                                    "(? IS NULL OR last_check<?) ORDER BY id", (due_on, due_on))]

    def claim_news_check(self, topic_id, day):
        with self._connect() as db:
            return bool(db.execute("UPDATE news_topics SET last_check=? WHERE id=? AND last_check<?",
                                   (day, topic_id, day)).rowcount)

    def save_topic_headline(self, topic_id, day, digest, alert):
        with self._connect() as db:
            # A topic removed during network I/O may already have been added again under a new ID.
            return bool(db.execute("INSERT OR IGNORE INTO topic_headlines(topic_id,digest,checked_on,alert) "
                                   "SELECT id,?,?,? FROM news_topics WHERE id=? AND last_check=?",
                                   (digest, day, alert, topic_id, day)).rowcount)

    def recent_topic_alerts(self):
        with self._connect() as db:
            return [row[0] for row in db.execute("SELECT alert FROM topic_headlines ORDER BY rowid DESC LIMIT 20")]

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
                "SELECT id,created_at,category,key,content FROM memories WHERE (?='' OR content LIKE ? OR category LIKE ?) "
                "AND (? IS NULL OR id < ?) ORDER BY id DESC LIMIT ?",
                (query.strip(), f"%{query.strip()}%", f"%{query.strip()}%", before_id, before_id, max(1, min(int(limit), 200))),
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
            return bool(db.execute("UPDATE memories SET content=CASE WHEN key IS NULL OR "
                                   "substr(?,1,length(key)+2)=key||': ' THEN ? ELSE key||': '||? END, "
                                   "created_at=? WHERE id=?", (content, content, content, self._now(), int(memory_id))).rowcount)

    def export_memories(self):
        with self._connect() as db:
            return [dict(row) for row in db.execute("SELECT created_at,category,key,content FROM memories ORDER BY id")]

    def import_memories(self, records):
        if isinstance(records, dict):
            rows, sessions = recall.unpack_archive(records)
            with self._connect() as db:
                db.execute("BEGIN IMMEDIATE")
                count = self._import_facts(db, rows)
                for session in sessions[-3:]:
                    self._save_session(db, session, importing=True)
                return count
        if not isinstance(records, list):
            raise ValueError("Select a memory export or categorized long_term.json file.")
        with self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            existing = {row[0] for row in db.execute("SELECT content FROM memories")}
            fresh = []
            named = []
            for record in records:
                if isinstance(record, dict) and isinstance(record.get("key"), str):
                    key = record["key"]
                    value = record.get("value", record.get("content"))
                    if not isinstance(value, str):
                        raise ValueError("Every named memory needs a text value.")
                    if "value" not in record:
                        value = value.removeprefix(key + ": ")
                    named.append({**record, "value": value, "updated": record.get("updated") or record.get("created_at")})
                    continue
                if not isinstance(record, dict) or not isinstance(record.get("content"), str):
                    raise ValueError("Every memory must have a text content field.")
                content = record["content"].strip()
                if content and content not in existing:
                    fresh.append((str(record.get("created_at") or self._now()), content))
                    existing.add(content)
            db.executemany("INSERT INTO memories(created_at,content) VALUES(?,?)", fresh)
            return len(fresh) + self._import_facts(db, named)

    def memory_database_health(self):
        with self._connect() as db:
            return db.execute("PRAGMA quick_check").fetchone()[0]

    def _upsert_fact(self, category, key, value):
        category, key, value = category.strip().casefold(), key.strip(), value.strip()
        if not category or not key or not value:
            raise ValueError("A named memory needs a category, key and value.")
        content = f"{key}: {value}"
        with self._connect() as db:
            cursor = db.execute("INSERT INTO memories(created_at,category,key,content) VALUES(?,?,?,?) "
                       "ON CONFLICT(category,key) DO UPDATE SET content=excluded.content, created_at=excluded.created_at "
                       "WHERE memories.content!=excluded.content", (self._now(), category, key, content))
            memory_id = db.execute("SELECT id FROM memories WHERE category=? AND key=?", (category, key)).fetchone()[0]
            return memory_id, bool(cursor.rowcount)

    def remember_fact(self, category, key, value):
        return self._upsert_fact(category, key, value)[0]

    def learn_fact(self, category, key, value):
        return self._upsert_fact(category, key, value)[1]

    def forget_fact(self, category, key):
        with self._connect() as db:
            return bool(db.execute("DELETE FROM memories WHERE category=? AND key=?",
                                   (category.strip().casefold(), key.strip())).rowcount)

    def relevant_memories(self, query, limit=8):
        """Rank literal keyword matches across the whole store, including older facts."""
        limit = max(1, min(30, int(limit)))
        query = str(query or "").strip()
        words = recall.terms(query)
        if not words:
            return [] if query else self.list_memories(limit=limit)
        phrase = " ".join(words)

        def score(category, key, content):
            key = (key or "").replace("_", " ").casefold()
            value = content.casefold()
            category = category.casefold()
            exact = 15 if key == phrase else 0
            return exact + sum((10 if word == key else 6 if word in key else 0) +
                       (3 if word in value else 0) + (1 if word in category else 0) for word in words)
        with self._connect() as db:
            db.create_function("memory_score", 3, score, deterministic=True)
            rows = db.execute("SELECT id,created_at,category,key,content,memory_score(category,key,content) AS rank "
                              "FROM memories WHERE rank>0 ORDER BY rank DESC,created_at DESC,id DESC LIMIT ?", (limit,))
            return [dict(row) for row in rows]

    def search_memory(self, query="", limit=8):
        limit = max(1, min(29, int(limit)))
        rows = self.relevant_memories(query, limit=limit + 1)
        if not rows:
            return "No matching saved memories." if query else "No saved memories yet."
        lines = [f"#{r['id']} · {r['category']} · {r['content'][:380]}" for r in rows[:limit]]
        if len(rows) > limit:
            lines.append("More matches available. Try a narrower keyword.")
        return "\n".join(lines)

    def memory_prompt(self, query=""):
        # Fetch bounded previews. Values and history on disk retain their original length.
        with self._connect() as db:
            categories = list(recall.CATEGORIES)
            others = db.execute("SELECT DISTINCT category FROM memories ORDER BY category LIMIT 32")
            categories.extend(row[0] for row in others if row[0] not in recall.CATEGORIES)
            candidates = []
            for category in categories:
                sample = db.execute("SELECT id,category,key,substr(content,1,500) AS content FROM memories "
                                    "WHERE category=? ORDER BY created_at DESC,id DESC LIMIT 40", (category,))
                candidates.extend(dict(row) for row in sample)
            name = db.execute("SELECT id,category,key,substr(content,1,500) AS content FROM memories "
                              "WHERE category='identity' AND key='name'").fetchone()
            if name and not any(row["id"] == name["id"] for row in candidates):
                candidates.insert(0, dict(name))
        return recall.format_memory_for_prompt(candidates, self.relevant_memories(query) if query else ())

    def _import_facts(self, db, entries, *, metadata_only=False):
        count = 0
        for item in entries:
            if not isinstance(item, dict) or not item.get("value"):
                continue
            key = str(item.get("key") or "Note")
            category = str(item.get("category") or "general").strip().casefold()
            content = f"{key}: {item['value']}"
            if db.execute("SELECT 1 FROM memories WHERE category=? AND key=?", (category, key)).fetchone():
                continue
            # Previous desktop releases flattened imported rows. Attach metadata to the same ID.
            cursor = db.execute("UPDATE memories SET category=?,key=? WHERE id=("
                                "SELECT id FROM memories WHERE key IS NULL AND content=? ORDER BY id LIMIT 1)",
                                (category, key, content))
            if not cursor.rowcount and not metadata_only:
                db.execute("INSERT INTO memories(created_at,category,key,content) VALUES(?,?,?,?)",
                           (str(item.get("updated") or self._now()), category, key, content))
                count += 1
        return count

    def import_legacy_memories(self, entries, sessions=(), *, grouped=False):
        if not entries and not sessions:
            return
        marker = "categorized-json-v1" if grouped else "flat-json-metadata-v1"
        with self._connect() as db:
            if not db.execute("INSERT OR IGNORE INTO memory_migrations VALUES (?)", (marker,)).rowcount:
                return
            old_import = db.execute("SELECT 1 FROM memory_migrations WHERE name='legacy-json'").fetchone()
            self._import_facts(db, entries, metadata_only=bool(old_import) and not grouped)
            for session in sessions[-3:]:
                self._save_session(db, session, importing=True)
            db.execute("INSERT OR IGNORE INTO memory_migrations VALUES ('legacy-json')")

    def _save_session(self, db, session, *, importing=False):
        summary = session["summary"].strip()[:280]
        if not summary:
            return
        date = str(session.get("date") or self._now()[:10])
        language = str(session.get("language") or "")[:80]
        if importing and db.execute("SELECT 1 FROM memory_sessions WHERE date=? AND summary=? AND language=?",
                                    (date, summary, language)).fetchone():
            return
        db.execute("INSERT INTO memory_sessions(date,summary,language) VALUES(?,?,?)", (date, summary, language))
        db.execute("DELETE FROM memory_sessions WHERE id NOT IN (SELECT id FROM memory_sessions ORDER BY id DESC LIMIT 3)")

    def save_session_summary(self, summary, language=""):
        with self._connect() as db:
            self._save_session(db, {"summary": summary, "language": language})

    def pop_last_session(self):
        with self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT * FROM memory_sessions ORDER BY id DESC LIMIT 1").fetchone()
            if row is None:
                return None
            db.execute("DELETE FROM memory_sessions WHERE id=?", (row["id"],))
            return {key: row[key] for key in ("date", "summary", "language")}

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
