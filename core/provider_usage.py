"""Local, per-day measurements for desktop chat. No prompts or credentials are stored."""
from contextlib import closing, contextmanager
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import logging
import math
from pathlib import Path
import sqlite3
from time import perf_counter


class ResponseCancelled(Exception):
    """A response was stopped by its caller."""


class UsageStore:
    def __init__(self, path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(self.connect()) as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS usage (
                    day TEXT, provider TEXT, model TEXT, outcome TEXT,
                    attempts INTEGER, elapsed_ms REAL, measured INTEGER, input_tokens INTEGER,
                    output_tokens INTEGER, PRIMARY KEY(day, provider, model, outcome));
                CREATE TABLE IF NOT EXISTS rates (
                    provider TEXT, model TEXT, input_rate REAL, output_rate REAL,
                    PRIMARY KEY(provider, model));
            """)

    def connect(self, timeout=2):
        db = sqlite3.connect(self.path, timeout=timeout)
        db.row_factory = sqlite3.Row
        return db

    def record(self, provider, model, outcome, milliseconds, incoming, outgoing):
        measured = incoming is not None and outgoing is not None and outcome == "success"
        day = datetime.now(timezone.utc).date().isoformat()
        with closing(self.connect()) as db, db:
            db.execute("""INSERT INTO usage VALUES (?,?,?,?,1,?,?,?,?)
                ON CONFLICT(day,provider,model,outcome) DO UPDATE SET
                attempts=attempts+1, elapsed_ms=elapsed_ms+excluded.elapsed_ms,
                measured=measured+excluded.measured, input_tokens=input_tokens+excluded.input_tokens,
                output_tokens=output_tokens+excluded.output_tokens""",
                       (day, provider, model, outcome, milliseconds, int(measured),
                        incoming if measured else 0, outgoing if measured else 0))

    def set_rates(self, provider, model, incoming, outgoing):
        if any(not math.isfinite(v) or v < 0 for v in (incoming, outgoing)):
            raise ValueError("Rates must be finite and nonnegative.")
        with closing(self.connect(0.15)) as db, db:
            db.execute("INSERT OR REPLACE INTO rates VALUES (?,?,?,?)", (provider, model, incoming, outgoing))

    def summary(self, days):
        if days not in (1, 7, 30):
            raise ValueError("Choose 1, 7 or 30 days.")
        start = datetime.now(timezone.utc).date() - timedelta(days=days - 1)
        with closing(self.connect(0.15)) as db:
            return db.execute("""
                SELECT u.provider,u.model,SUM(attempts) AS attempts,
                    SUM(CASE WHEN outcome='failed' THEN attempts ELSE 0 END) AS failed,
                    SUM(CASE WHEN outcome='cancelled' THEN attempts ELSE 0 END) AS cancelled,
                    SUM(CASE WHEN outcome='success' THEN elapsed_ms END) /
                      SUM(CASE WHEN outcome='success' THEN attempts END) AS avg_ms,
                    SUM(measured) AS measured,SUM(input_tokens) AS incoming,SUM(output_tokens) AS outgoing,
                    r.input_rate,r.output_rate,
                    CASE WHEN u.provider='ollama' THEN 0.0 WHEN SUM(measured)>0 THEN
                      (SUM(input_tokens)*r.input_rate+SUM(output_tokens)*r.output_rate)/1000000 END AS estimate
                FROM usage u LEFT JOIN rates r USING(provider,model) WHERE day>=?
                GROUP BY u.provider,u.model ORDER BY attempts DESC,u.provider,u.model
            """, (start.isoformat(),)).fetchall()


# Installed by the desktop bridge. Library-only callers can run without a database.
desktop_store = None


@dataclass
class RequestUsage:
    incoming: int | None = None
    outgoing: int | None = None

    def tokens(self, incoming, outgoing):
        if type(incoming) is int and type(outgoing) is int and min(incoming, outgoing) >= 0:
            self.incoming, self.outgoing = incoming, outgoing

    def groq(self, response):
        usage = getattr(response, "usage", None) or getattr(getattr(response, "x_groq", None), "usage", None)
        self.tokens(getattr(usage, "prompt_tokens", None), getattr(usage, "completion_tokens", None))

    def gemini(self, response):
        usage = getattr(response, "usage_metadata", None)
        output = getattr(usage, "candidates_token_count", None)
        thoughts = getattr(usage, "thoughts_token_count", None) or 0
        if type(output) is int and type(thoughts) is int:
            self.tokens(getattr(usage, "prompt_token_count", None), output + thoughts)


@contextmanager
def measure(provider, model):
    store = desktop_store
    usage = RequestUsage()
    start = perf_counter()
    outcome = "success"
    try:
        yield usage
    except ResponseCancelled:
        outcome = "cancelled"
        raise
    except Exception:
        outcome = "failed"
        raise
    finally:
        if store is not None:
            try:
                store.record(provider, model, outcome, (perf_counter() - start) * 1000, usage.incoming, usage.outgoing)
            except (OSError, sqlite3.Error):
                logging.getLogger(__name__).warning("Could not save a provider usage measurement.")
