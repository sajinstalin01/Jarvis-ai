import threading
import unittest
from core.visual_navigation import VisualNavigator, parse_plan


class Permissions:
    def __init__(self):
        self.allowed = True

    def has(self, _):
        return self.allowed


class Backend:
    def __init__(self):
        self.items = ["Next"]
        self.actions = []
        self.window_id = "window"

    def window(self, _):
        return self.window_id

    def controls(self, _):
        return self.items

    def name(self, item):
        return item

    def identity(self, item):
        return item

    def activate(self, item):
        self.actions.append(item)
        self.items = ["Done"]


class VisualTests(unittest.TestCase):
    def setUp(self):
        self.permissions = Permissions()
        self.backend = Backend()
        self.cancel = threading.Event()

    def run_plan(self, command, confirm=lambda *_: True):
        return VisualNavigator(self.permissions, confirm, lambda: self.backend).dispatch(command, self.cancel)

    def test_plan_reobserves_and_verifies(self):
        result = self.run_plan("visual run Demo | click Next | expect Done")
        self.assertIn("2/2", result)
        self.assertEqual(self.backend.actions, ["Next"])

    def test_ambiguity_stops_without_action(self):
        self.backend.items = ["Next", "next"]
        self.assertIn("ambiguous", self.run_plan("visual run Demo | click Next"))
        self.assertEqual(self.backend.actions, [])

    def test_stale_target_after_confirmation(self):
        def change(*_):
            self.backend.window_id = "other"
            return True
        self.assertIn("changed", self.run_plan("visual run Demo | click Next", change))
        self.assertEqual(self.backend.actions, [])

    def test_cancel_and_permission_rechecked(self):
        def revoke(*_):
            self.permissions.allowed = False
            return True
        self.assertIn("revoked", self.run_plan("visual run Demo | click Next", revoke))
        self.assertEqual(self.backend.actions, [])

    def test_declined_and_cancelled(self):
        self.assertIn("declined", self.run_plan("visual run Demo | click Next", lambda *_: False))
        self.cancel.set()
        self.assertIn("cancelled", self.run_plan("visual run Demo | click Next"))
        self.assertEqual(self.backend.actions, [])

    def test_parser_limits(self):
        for value in ("Demo", "Demo | shell whoami", "Demo" + " | click Next" * 9):
            with self.assertRaises(ValueError):
                parse_plan(value)

    def test_preview_does_not_access_desktop_or_confirm(self):
        def unavailable():
            self.fail("Preview must not open desktop")
        result = VisualNavigator(self.permissions, lambda *_: self.fail("unexpected confirmation"),
                                 unavailable).dispatch("visual preview Demo | click Next | expect Done", self.cancel)
        self.assertIn("no actions taken", result)
        self.assertIn("2. expect: Done", result)

    def test_windows_read_only(self):
        self.backend.windows = lambda: ["Demo", "Other"]
        self.assertIn("Other", self.run_plan("visual windows"))
        self.assertEqual(self.backend.actions, [])

    def test_permission_denies_inspection(self):
        self.permissions.allowed = False
        self.assertIn("unavailable", self.run_plan("visual inspect Demo"))
        self.assertEqual(self.backend.actions, [])
