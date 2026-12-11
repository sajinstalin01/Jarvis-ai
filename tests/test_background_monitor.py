from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event, Thread
from unittest import TestCase
from unittest.mock import Mock, patch

from actions import background_monitor as monitor
from jarvis_services import JarvisStore


class TopicMonitorTests(TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.path = Path(temporary.name) / "jarvis.sqlite3"
        self.store = JarvisStore(self.path)

    def add(self, topic):
        return monitor.add_monitor(topic, store=self.store)

    def check(self, day, **options):
        with patch.object(monitor, "date") as clock:
            clock.today.return_value = date.fromisoformat(day)
            return monitor.check_all(store=self.store, **options)

    def test_empty_and_blocked_topics_never_send_a_query(self):
        for topic in ("  ", "Bitcoin ETFs", "KRIPTO fiyatları", "仮想通貨", "cryptoassets", "stock prices", "forex"):
            self.add(topic)
        self.assertEqual(monitor.list_monitors(store=self.store), [])
        with patch.object(monitor, "_ddg_news") as fetch:
            self.assertEqual(self.check("2026-08-01"), [])
            fetch.assert_not_called()

    def test_unicode_exact_partial_duplicate_and_removal(self):
        self.add("東京の宇宙開発")
        self.add("気象衛星")
        self.add("Space  exploration")
        self.add("Space weather")
        self.assertIn("Already monitoring: Space exploration", self.add("ＳＰＡＣＥ exploration"))
        for fragment in ("", "space"):
            monitor.remove_monitor(fragment, store=self.store)
        self.assertEqual(len(monitor.list_monitors(store=self.store)), 4)
        self.assertIn("Stopped monitoring: Space exploration", monitor.remove_monitor("explor", store=self.store))
        self.assertIn("気象衛星", monitor.list_monitors(store=JarvisStore(self.path)))

    def test_daily_claim_persists_and_headline_never_repeats(self):
        self.add("space")
        a = {"title": "Lunar &amp; polar ice", "body": "a" * 220, "source": "Science desk"}
        b = {"title": "New lunar map"}
        with patch.object(monitor, "_ddg_news", side_effect=[[{"title": "Stocks rise"}, a], [b], [a]]) as fetch:
            first = self.check("2026-08-01")
            self.assertEqual(first, ["[MONITOR_ALERT] space\nHeadline: Lunar & polar ice\n" + "a" * 150 + "\nSource: Science desk"])
            self.store = JarvisStore(self.path)
            self.assertEqual(self.check("2026-08-01"), [])
            self.assertIn("New lunar map", self.check("2026-08-02")[0])
            self.assertEqual(self.check("2026-08-03"), [])
            self.assertEqual(fetch.call_count, 3)
        self.assertEqual(len(self.store.recent_topic_alerts()), 2)
        monitor.remove_monitor("space", store=self.store)
        self.assertEqual(self.store.recent_topic_alerts(), [])

    def test_offline_empty_and_malformed_results_consume_one_attempt(self):
        self.add("geology")
        self.add("penguins")
        self.add("telescopes")
        errors = []
        with patch.object(monitor, "_ddg_news", side_effect=[OSError("offline"), [], [{"title": None}]]) as fetch:
            for _ in range(2):
                self.assertEqual(self.check("2026-08-01", on_error=errors.append), [])
            self.assertEqual(fetch.call_count, 3)
        self.assertEqual(len(errors), 1)
        self.assertIn("geology", errors[0])
        with patch.object(monitor, "_ddg_news", return_value=[]) as fetch:
            self.check("2026-08-02")
            self.assertEqual(fetch.call_count, 3)

    def test_simultaneous_checks_and_removal_in_flight(self):
        self.add("robotics")
        started, release = Event(), Event()
        def fetch(*args, **kwargs):
            started.set()
            self.assertTrue(release.wait(5))
            return [{"title": "Robots at sea"}]
        with ThreadPoolExecutor(max_workers=2) as pool, patch.object(monitor, "_ddg_news", side_effect=fetch) as lookup:
            first = pool.submit(monitor.check_all, store=self.store)
            try:
                self.assertTrue(started.wait(5))
                self.assertEqual(pool.submit(monitor.check_all, store=self.store).result(3), [])
                monitor.remove_monitor("robotics", store=self.store)
                self.add("Robotics")
            finally:
                release.set()
            self.assertEqual(first.result(5), [])
            lookup.assert_called_once()
        self.assertEqual(self.store.recent_topic_alerts(), [])
        with patch.object(monitor, "_ddg_news", return_value=[{"title": "New subscription"}]):
            self.assertEqual(len(monitor.check_all(store=self.store)), 1)

    def test_saved_monitor_metadata_is_not_personal_memory(self):
        from memory.recall import unpack_archive
        rows, _ = unpack_archive({"identity": {"name": "Jo"}, "monitors": {
            "space": {"topic": "Space", "last_check": "", "last_hash": ""}}})
        self.assertEqual([row["key"] for row in rows], ["name"])
        self.assertEqual(self.store.news_topics(), [])

    def test_voice_text_worker_delivery_and_shutdown(self):
        from jarvis import JarvisBridge
        bridge = JarvisBridge.__new__(JarvisBridge)
        bridge.store = self.store
        bridge.ui = Mock()
        bridge.ui._win._assistant_name = "JARVIS"
        bridge.ui.muted = False
        bridge._voice, bridge._voice_relay = Mock(), Mock()
        bridge._commands_paused = False
        bridge._topics_changed, bridge._reminder_stop = Event(), Event()
        self.assertIsNone(monitor.parse_command("monitor on"))
        self.assertIsNone(monitor.parse_command("monitor my system"))
        bridge.handle_command("JARVIS, please watch news about penguins", voice_turn=True)
        bridge._voice.speak.assert_called_once()
        bridge.handle_command("list monitored topics")
        self.assertIn("penguins", bridge.ui.show_content.call_args.args[1])
        bridge._voice_relay.report_requested.emit.side_effect = lambda _: bridge._reminder_stop.set()
        with patch.object(monitor, "_ddg_news", return_value=[{"title": "Penguin colony found"}]):
            thread = Thread(target=bridge._topic_loop, daemon=True)
            thread.start()
            try:
                thread.join(3)
                self.assertFalse(thread.is_alive())
            finally:
                bridge._reminder_stop.set()
                bridge._topics_changed.set()
        report = bridge._voice_relay.report_requested.emit.call_args.args[0]
        self.assertTrue(report.scheduled)
        self.assertIn("Penguin colony found", report.text)
        bridge.handle_command("stop watching news about penguins")
        self.assertEqual(self.store.news_topics(), [])
