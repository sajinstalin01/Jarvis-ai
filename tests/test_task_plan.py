import unittest

from core.task_plan import Result, plan_request, render_plan_report, run_plan


class TaskPlanTests(unittest.TestCase):
    def test_browser_context_and_volume(self):
        steps = plan_request("Open Chrome, search for Python tutorials, and reduce my volume to 30 percent.")
        self.assertEqual([(s.kind, s.value, s.extra) for s in steps], [
            ("app", "Chrome", ""), ("search", "Chrome", "Python tutorials"), ("volume", "30", ""),
        ])
        steps = plan_request('Search YouTube for "piano and lower volume", then read the weather.')
        self.assertEqual((steps[0].value, steps[0].extra, steps[1].kind),
                         ("YouTube", "piano and lower volume", "weather"))

    def test_unavailable_or_dangerous_steps_are_rejected_before_execution(self):
        for text in ("Open Chrome and run powershell", "Open Chrome and click the Download button",
                     "Open Chrome and open the second result", "Open Chrome and reduce volume to 120"):
            with self.subTest(text=text), self.assertRaises(ValueError):
                plan_request(text)
        self.assertEqual(plan_request('Open WhatsApp and find contact Alex and draft message "Hi"'), ())
        self.assertEqual(plan_request("Explain why I should open Chrome and check volume"), ())

    def test_cancellation_stops_before_the_next_action(self):
        steps = plan_request("Open Chrome and check system status")
        executed = []
        def dispatch(step):
            executed.append(step)
            return Result("requested", "Handed off to Windows.")
        state, report = run_plan(steps, dispatch, lambda: bool(executed), lambda: True, lambda *_: None)
        self.assertEqual(state, "cancelled")
        self.assertEqual(executed, [steps[0]])
        self.assertIn("Handed off", render_plan_report(state, report, len(steps)))
        self.assertNotIn("Verified", render_plan_report(state, report, len(steps)))

    def test_failure_halts_and_reports_the_failed_step(self):
        steps = plan_request("Open Chrome and set my volume to 10 percent and check system status")
        def dispatch(step):
            return Result("failed", "Permission disabled.") if step.kind == "volume" else Result("requested", "Opened.")
        state, results = run_plan(steps, dispatch, lambda: False, lambda: True, lambda *_: None)
        self.assertEqual(state, "failed")
        self.assertEqual([item.kind for item, _ in results], ["app", "volume"])
