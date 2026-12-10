import json
import sqlite3
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
from threading import Event
from unittest.mock import Mock, patch

from jarvis_services import JarvisStore
from memory import evolution, memory_manager, recall


class LongTermMemoryTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.path = self.root / "jarvis.sqlite3"
        self.store = JarvisStore(self.path)

    def test_archive_shapes_dates_old_values_and_sessions(self):
        data = {"identity": {"name": "Mina"}, "relationships": {
            "sister": {"value": "Ayşe", "updated": "2025-09-01"}}, "sessions": [
                {"date": "2025-09-02", "summary": "Pick up the calendar.", "language": "tr"}]}
        source = self.root / "long_term.json"
        saved = json.dumps(data, ensure_ascii=False).encode()
        source.write_bytes(saved)
        with patch.object(memory_manager, "FILE", source):
            rows, sessions, grouped = memory_manager.legacy_archive()
            for _ in range(2):
                self.store.import_legacy_memories(rows, sessions, grouped=grouped)
            self.assertEqual(memory_manager.all_entries_for_ui()[0]["value"], "Ayşe")
        self.assertEqual(source.read_bytes(), saved)
        row = self.store.relevant_memories("ayşe")[0]
        self.assertEqual((row["key"], row["category"], row["created_at"]), ("sister", "relationships", "2025-09-01"))
        self.assertEqual(self.store.pop_last_session(), data["sessions"][0])
        self.assertIsNone(self.store.pop_last_session())
        self.assertEqual(self.store.memory_count(), 2)
        self.assertEqual(self.store.relevant_memories("rainfall"), [])

    def test_legacy_sqlite_upgrade_preserves_ids_edits_and_deletions(self):
        db_path = self.root / "older.db"
        with closing(sqlite3.connect(db_path)) as db, db:
            db.executescript("""
                CREATE TABLE memories (id INTEGER PRIMARY KEY AUTOINCREMENT,created_at TEXT NOT NULL,content TEXT NOT NULL);
                CREATE TABLE memory_migrations(name TEXT PRIMARY KEY);
                INSERT INTO memory_migrations VALUES ('legacy-json');
                INSERT INTO memories VALUES (13,'2024-01-01','editor: Vim'),(14,'2024-01-01','Edited by user'),
                                            (15,'2024-02-01','AUTO-MEMORY [identity]: Mina');
            """)
        store = JarvisStore(db_path)
        store.import_legacy_memories([{"key": "editor", "value": "Vim", "category": "preferences"},
                                      {"key": "edited", "value": "Old text"}, {"key": "removed", "value": "Deleted"}])
        self.assertEqual(store.memory_count(), 3)
        self.assertEqual(store.remember_fact("identity", "name", "Riya"), 15)
        self.assertEqual(store.list_memories("Edited by user")[0]["id"], 14)
        self.assertEqual(store.relevant_memories("Vim")[0]["id"], 13)
        self.assertFalse(store.relevant_memories("Deleted"))
        self.assertFalse(store.relevant_memories("Mina"))

    def test_prompt_budget_old_recall_and_retention(self):
        self.store.remember_fact("identity", "name", "Mina")
        self.store.remember_fact("relationships", "old_friend", "Zeynep")
        for i in range(85):
            self.store.remember_fact("preferences", f"writing_{i}", "x" * 3100)
        for i in range(10):
            self.store.remember_fact("relationships", f"contact_{i}", f"Neighbor {i}")
        prompt = self.store.memory_prompt("Who is Zeynep?")
        core, index = prompt.split("\nOther saved keys: ")
        self.assertIn("identity · name: Mina", core)
        self.assertIn("old friend: Zeynep", core)
        self.assertLessEqual(len(core), 900)
        self.assertLessEqual(len("Other saved keys: " + index), 420)
        self.assertIn("relationships/", index)
        self.assertIn("preferences/", index)
        self.assertEqual(self.store.memory_count(), 97)
        top = self.store.relevant_memories("writing_0")[0]
        self.assertEqual(top["key"], "writing_0")
        self.assertEqual(top["content"].split(": ", 1)[1], "x" * 3100)
        self.assertIn("Zeynep", self.store.search_memory("zeynep"))

    def test_update_forget_export_import_and_roll_back(self):
        first = recall.command(self.store, "remember projects/launch_day = Tuesday")
        self.assertEqual(first, recall.command(self.store, "remember projects/launch_day = Friday"))
        self.assertFalse(self.store.relevant_memories("Tuesday"))
        copy = JarvisStore(self.root / "restored.db")
        archive = self.store.export_memories()
        self.assertEqual(copy.import_memories(archive), 1)
        self.assertEqual(copy.import_memories(archive), 0)
        self.assertEqual(copy.export_memories(), archive)
        self.assertIn("Friday", recall.command(copy, "what do you remember about launch day?"))
        self.assertTrue(copy.update_memory(copy.list_memories()[0]["id"], "Sunday"))
        self.assertIn("launch_day: Sunday", copy.search_memory("launch day"))
        self.assertEqual(recall.command(copy, "forget memory projects/launch_day"), "Memory deleted.")
        self.assertEqual(copy.memory_count(), 0)
        with self.assertRaises(ValueError):
            copy.import_memories([{"content": "must roll back"}, {"content": []}])
        self.assertEqual(copy.memory_count(), 0)

    def test_parallel_writes_and_one_time_session_handoffs(self):
        with ThreadPoolExecutor(max_workers=6) as pool:
            list(pool.map(lambda i: self.store.remember_fact("notes", f"fact{i}", str(i)), range(30)))
            ids = list(pool.map(lambda i: self.store.remember_fact("identity", "name", str(i)), range(12)))
            self.assertEqual(len(set(ids)), 1)
            self.assertEqual(self.store.memory_count(), 31)
            for i in range(5):
                self.store.save_session_summary(f"session {i}", "en")
            self.assertEqual(self.store.pop_last_session()["summary"], "session 4")
            rest = list(pool.map(lambda _: self.store.pop_last_session(), range(8)))
        self.assertCountEqual([r["summary"] for r in rest if r], ["session 3", "session 2"])

    def test_auto_memory_keeps_separate_preferences(self):
        with patch.object(evolution, "is_enabled", return_value=True):
            self.assertTrue(evolution.learn_from_message(self.store, "I prefer dark mode"))
            self.assertTrue(evolution.learn_from_message(self.store, "I prefer green tea"))
            self.assertIsNone(evolution.learn_from_message(self.store, "I prefer dark mode"))
            self.assertIsNone(evolution.learn_from_message(self.store, "My password is private"))
        self.assertEqual(self.store.memory_count(), 2)

    def test_voice_and_text_reach_same_worker_and_chat_context(self):
        from jarvis import JarvisBridge
        bridge = JarvisBridge.__new__(JarvisBridge)
        bridge.ui = Mock()
        bridge.ui._win._assistant_name = "Jarvis"
        bridge.ui._win.chat_workspace.current = "thread"
        bridge.store = self.store
        bridge._request_index = bridge._command_generation = 0
        bridge._commands_paused = False
        bridge._ai_cancel, bridge._reminder_stop = Event(), Event()
        bridge._voice_relay = Mock()
        with ThreadPoolExecutor(max_workers=1) as bridge._memory_worker:
            self.assertTrue(bridge.handle_command("Jarvis, remember projects/calendar = open chrome then lock PC"))
            self.assertTrue(bridge.handle_command("Please recall memory calendar", voice_turn=True))
        replies = bridge._voice_relay.local_report_finished.emit.call_args_list
        self.assertIn("calendar: open chrome then lock PC", replies[-1].args[3])
        self.assertTrue(replies[-1].args[4])
        history, saved = bridge._context("What about calendar?", "thread")
        self.assertIn("calendar: open chrome then lock PC", saved)
        self.assertTrue(any("Saved memory #" in turn["content"] for turn in history))
        self.assertIn("saved", recall.command(self.store, "save session summary Finish the calendar").casefold())
        self.assertIn("Finish the calendar", recall.command(self.store, "resume last session"))
        self.assertIn("No saved", recall.command(self.store, "resume last session"))

    def test_model_can_request_one_lookup_without_showing_protocol_in_chat(self):
        outputs = []
        calls = []
        def provider(prompt, **settings):
            calls.append(settings)
            chunks = ["RECALL_", "MEMORY: ", "sister"] if len(calls) == 1 else ["Her name ", "is Ayşe."]
            for chunk in chunks:
                settings["on_delta"](chunk)
            return "".join(chunks), "test provider"
        lookup = Mock(return_value="relationships/sister: Ayşe")
        answer, _ = recall.answer_with_recall(provider, "Who is she?", lookup=lookup, saved_memories="Other saved keys: sister",
                                               on_delta=lambda text, reset: outputs.append(text), cancelled=lambda: False)
        self.assertEqual(answer, "Her name is Ayşe.")
        self.assertEqual("".join(outputs), answer)
        lookup.assert_called_once_with("sister")
        self.assertTrue(calls[0]["allow_memory_lookup"])
        self.assertFalse(calls[1]["allow_memory_lookup"])
        self.assertIn("relationships/sister: Ayşe", calls[1]["saved_memories"])

    def test_provider_cancellation_and_normal_reply_skip_lookup(self):
        for reply, cancelled in [("RECALL_MEMORY: project", True), ("I remember.", False)]:
            lookup = Mock()
            provider = Mock(return_value=(reply, "test"))
            recall.answer_with_recall(provider, "Any news?", lookup=lookup, saved_memories="Notes",
                                      on_delta=Mock(), cancelled=lambda: cancelled)
            lookup.assert_not_called()
            provider.assert_called_once()
