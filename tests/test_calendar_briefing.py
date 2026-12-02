import importlib.util
import tempfile
import unittest
from datetime import date, timedelta, timezone
from pathlib import Path

from features.briefing import briefing_time, render_report
from features.calendar_agenda import agenda_for
from features.hub import FeatureHub
from jarvis_services import JarvisStore


class CalendarBriefingTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.file = self.root / "schedule.ics"

    def save_calendar(self, events):
        self.file.write_text(f"BEGIN:VCALENDAR\nVERSION:2.0\n{events.strip()}\nEND:VCALENDAR\n", encoding="utf-8")

    def test_calendar_handles_folded_text_all_day_and_utc_conversion(self):
        self.save_calendar(r"""
BEGIN:VEVENT
UID:all-day
DTSTART;VALUE=DATE:20261203
DTEND;VALUE=DATE:20261204
SUMMARY:Business holiday
END:VEVENT
BEGIN:VEVENT
UID:meeting
DTSTART:20261202T200000Z
DURATION:PT30M
SUMMARY:Project review\, with
  the team
BEGIN:VALARM
SUMMARY:Ignore alarm title
END:VALARM
END:VEVENT
""")
        india = timezone(timedelta(hours=5, minutes=30))
        events, warnings = agenda_for([self.file], date(2026, 12, 3), india)
        self.assertEqual(warnings, [])
        self.assertEqual([event.display(date(2026, 12, 3)) for event in events],
                         ["All day • Business holiday", "01:30 • Project review, with the team"])
        tomorrow, _ = agenda_for([self.file], date(2026, 12, 4), india)
        self.assertEqual(tomorrow, [])

    @unittest.skipUnless(importlib.util.find_spec("dateutil"), "Recurrence requires python-dateutil")
    def test_recurring_calendar_respects_exclusion_and_moved_instance(self):
        self.save_calendar("""
BEGIN:VEVENT
UID:weekly
DTSTART:20261126T090000Z
DTEND:20261126T093000Z
RRULE:FREQ=WEEKLY;COUNT=4
EXDATE:20261210T090000Z
SUMMARY:Weekly review
END:VEVENT
BEGIN:VEVENT
UID:weekly
RECURRENCE-ID:20261203T090000Z
DTSTART:20261203T110000Z
DTEND:20261203T113000Z
SUMMARY:Moved review
END:VEVENT
""")
        moved, warnings = agenda_for([self.file], date(2026, 12, 3), timezone.utc)
        self.assertEqual(warnings, [])
        self.assertEqual([(item.starts.hour, item.title) for item in moved], [(11, "Moved review")])
        excluded, _ = agenda_for([self.file], date(2026, 12, 10), timezone.utc)
        self.assertEqual(excluded, [])
        normal, _ = agenda_for([self.file], date(2026, 12, 17), timezone.utc)
        self.assertEqual([item.title for item in normal], ["Weekly review"])

    def test_briefing_includes_only_tasks_due_by_tonight(self):
        hub = FeatureHub(self.root)
        hub.task_add("Overdue invoice | due=2026-12-02 15:00")
        hub.task_add("Meeting notes | due=2026-12-03 19:00")
        hub.task_add("Tomorrow | due=2026-12-04 00:00")
        hub.task_add("Someday")
        day = date(2026, 12, 3)
        text = render_report(day, [str(self.file)], hub.briefing_tasks(day))
        self.assertIn("Overdue invoice", text)
        self.assertIn("Meeting notes", text)
        self.assertIn("schedule.ics: FileNotFoundError", text)
        self.assertNotIn("Tomorrow", text)
        self.assertNotIn("Someday", text)

    def test_daily_briefing_is_claimed_once_across_restarts(self):
        database = self.root / "jarvis.sqlite3"
        day = date(2026, 12, 3)
        first = JarvisStore(database)
        self.assertFalse(first.briefing_already_run(day))
        self.assertTrue(first.claim_daily_briefing(day))
        restarted = JarvisStore(database)
        self.assertTrue(restarted.briefing_already_run(day))
        self.assertFalse(restarted.claim_daily_briefing(day))
        self.assertTrue(restarted.claim_daily_briefing(day + timedelta(days=1)))
        self.assertEqual(briefing_time("bad time").hour, 8)
