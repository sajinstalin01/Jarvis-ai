from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import date, timedelta
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from core import provider_usage
from core.provider_usage import ResponseCancelled, UsageStore, measure
from jarvis_ai import generate_response
from providers import ollama_chat, openai_chat


class ProviderUsageTests(unittest.TestCase):
    def setUp(self):
        folder = self.enterContext(TemporaryDirectory())
        self.store = UsageStore(Path(folder) / "usage.db")
        self.enterContext(patch.object(provider_usage, "desktop_store", self.store))

    def test_stream_migration_records_failed_and_completed_models(self):
        chunk = SimpleNamespace(choices=[SimpleNamespace(delta=SimpleNamespace(content="Hi"))])
        counts = SimpleNamespace(prompt_tokens=100, completion_tokens=40)
        last = SimpleNamespace(choices=[], x_groq=SimpleNamespace(usage=counts))
        client = Mock()
        client.chat.completions.create.side_effect = [RuntimeError("404 model_not_found"), iter([chunk, last])]
        with patch("groq.Groq", return_value=client):
            answer, _ = generate_response("private input", groq_key="secret", groq_model="llama-3.3-70b-versatile",
                                          gemini_key="", on_delta=lambda *_: None)
        self.assertEqual(answer, "Hi")
        rows = self.store.summary(1)
        self.assertEqual(len(rows), 2)
        failed, ok = sorted(rows, key=lambda r: -r["failed"])
        self.assertEqual((failed["failed"], failed["measured"], failed["avg_ms"]), (1, 0, None))
        self.assertEqual((ok["incoming"], ok["outgoing"], ok["measured"]), (100, 40, 1))
        self.assertIsNone(ok["estimate"])
        self.store.set_rates("groq", ok["model"], 1, 5)
        updated = next(row for row in self.store.summary(7) if row["measured"])
        self.assertAlmostEqual(updated["estimate"], 0.000300)
        self.assertNotIn(b"private input", self.store.path.read_bytes())

    def test_gemini_stream_uses_final_cumulative_counts_and_thought_tokens(self):
        def chunk(text, input_tokens, output_tokens):
            usage = SimpleNamespace(prompt_token_count=input_tokens, candidates_token_count=output_tokens, thoughts_token_count=3)
            return SimpleNamespace(text=text, usage_metadata=usage)
        client = Mock()
        client.models.generate_content_stream.return_value = iter([chunk("A", 10, 1), chunk("B", 10, 4)])
        with patch("google.genai.Client", return_value=client):
            answer, _ = generate_response("x", primary="gemini", groq_key="", gemini_key="test",
                                          on_delta=lambda *_: None)
        self.assertEqual(answer, "AB")
        row, = self.store.summary(1)
        self.assertEqual((row["attempts"], row["incoming"], row["outgoing"]), (1, 10, 7))

    def test_openai_stream_reads_usage_only_event(self):
        stream = BytesIO(b'data: {"choices":[{"delta":{"content":"ok"}}]}\n'
                         b'data: {"choices":[],"usage":{"prompt_tokens":80,"completion_tokens":4}}\n'
                         b'data: [DONE]\n')
        with patch.object(openai_chat, "urlopen", return_value=stream) as call:
            answer, _ = generate_response("x", primary="openai", groq_key="", gemini_key="", openai_key="key",
                                          on_delta=lambda *_: None)
        self.assertEqual(answer, "ok")
        self.assertIn(b'"include_usage": true', call.call_args.args[0].data)
        row, = self.store.summary(1)
        self.assertEqual((row["incoming"], row["outgoing"]), (80, 4))

    def test_local_transport_and_cancellation(self):
        response = BytesIO(b'{"message":{"content":"ok"},"done":true,"prompt_eval_count":12,"eval_count":3}\n')
        with patch.object(ollama_chat, "installed_models", return_value=("m",)), patch.object(ollama_chat, "_open", return_value=response):
            generate_response("x", primary="ollama", ollama_model="m")
        row, = self.store.summary(1)
        self.assertEqual((row["incoming"], row["outgoing"], row["estimate"]), (12, 3, 0))
        with self.assertRaises(ResponseCancelled), measure("ollama", "m"):
            raise ResponseCancelled
        row, = self.store.summary(1)
        self.assertEqual((row["attempts"], row["measured"], row["cancelled"]), (2, 1, 1))

    def test_concurrent_writes_persist_and_old_requests_leave_window(self):
        def save(i):
            self.store.record("openai", "m", "success", i, None, None)
        with ThreadPoolExecutor(max_workers=4) as pool:
            list(pool.map(save, range(20)))
        row, = UsageStore(self.store.path).summary(30)
        self.assertEqual((row["attempts"], row["avg_ms"], row["measured"]), (20, 9.5, 0))
        with closing(self.store.connect()) as db, db:
            db.execute("UPDATE usage SET day=?", ((date.today()-timedelta(days=12)).isoformat(),))
        self.assertFalse(self.store.summary(7))
        self.assertEqual(self.store.summary(30)[0]["attempts"], 20)

    def test_telemetry_write_failure_preserves_answer(self):
        import sqlite3
        with patch.object(self.store, "record", side_effect=sqlite3.OperationalError("locked")), self.assertLogs("core.provider_usage"):
            with measure("groq", "m"):
                pass
