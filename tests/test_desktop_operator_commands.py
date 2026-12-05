"""Regression coverage for desktop commands. No message is transmitted by this suite."""
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Event
import unittest
from unittest.mock import Mock, patch

from app_permissions import PermissionStore
from core import windows_tools
from core.intent_router import normalize_natural_command, request_body
from core.whatsapp_send import _verified_send_button, resolve_recipient, save_contact, send_cloud
from core.windows_settings import ALIASES, PAGE_IDS, page_id, setting_switch
from pc_operator import PCOperator
from whatsapp_control import parse_whatsapp_command


class WindowsCommandsTests(unittest.TestCase):
    def test_settings_phrase_is_never_sent_to_the_app_launcher(self):
        prefs = Mock()
        prefs.has.return_value = True
        operator = PCOperator(prefs, Mock())
        with patch("pc_operator.platform.system", return_value="Windows"), patch(
                "pc_operator.os.startfile", create=True) as launch:
            for phrase in ("open window settings Bluetooth and Dev", "Hey Jarvis, open Bluetooth & devices",
                           "please open Windows Settings Bluetooth and devices"):
                operator.dispatch(normalize_natural_command(phrase))
                launch.assert_called_with("ms-settings:bluetooth")
            operator.dispatch("pc settings latest unknown setting")
            launch.assert_called_with("ms-settings:")
            prefs.has.return_value = False
            launch.reset_mock()
            operator.dispatch("pc settings bluetooth")
            launch.assert_not_called()
        self.assertTrue(all(not value or value in PAGE_IDS for value in ALIASES.values()))
        self.assertIsNone(page_id("ms-settings:windowsupdate-action"))

    def test_switch_and_app_commands(self):
        self.assertEqual(setting_switch("turn Bluetooth off"), ("Bluetooth", "Bluetooth", False))
        self.assertEqual(setting_switch("set Windows setting Night light to on in Display"),
                         ("Display", "Night light", True))
        self.assertIsNone(setting_switch("turn off JARVIS"))
        self.assertEqual(normalize_natural_command("open Windows app Notepad"), "app launch Notepad")
        self.assertEqual(normalize_natural_command("close Windows app Notepad"), "app window close Notepad")

    def test_process_selection_and_ambiguity(self):
        rows = [windows_tools.ProcessRow(pid, "example.exe", pid, 0, "Background") for pid in (123, 124)]
        self.assertEqual(windows_tools.find_process(rows, "124"), rows[1])
        with self.assertRaisesRegex(ValueError, "Several"):
            windows_tools.find_process(rows, "EXAMPLE")
        with self.assertRaisesRegex(ValueError, "No running"):
            windows_tools.find_process(rows, "exam")

    @unittest.skipUnless(os.name == "nt", "Windows process lifecycle")
    def test_process_controls_on_our_own_child(self):
        import psutil
        child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(45)"])
        try:
            process = psutil.Process(child.pid)
            row = windows_tools.ProcessRow(child.pid, process.name(), process.create_time(), 0, "Background")
            windows_tools.process_action(row, "Suspend")
            self.assertEqual(process.status(), psutil.STATUS_STOPPED)
            windows_tools.process_action(row, "Resume")
            self.assertNotEqual(process.status(), psutil.STATUS_STOPPED)
            windows_tools.process_action(row, "End")
            self.assertIsNotNone(child.poll())
        finally:
            if child.poll() is None:
                child.kill()
            child.wait(timeout=5)


class WhatsAppSubmissionTests(unittest.TestCase):
    def test_speech_preserves_message_and_named_number(self):
        from memory import config_manager
        body = request_body("Hey Jarvis, send a WhatsApp message to Alex saying Meet at six, please!")
        parsed = parse_whatsapp_command(body)
        self.assertEqual((parsed.action, parsed.value, parsed.message), ("send", "Alex", "Meet at six, please!"))
        with TemporaryDirectory() as tmp, patch.object(config_manager, "FILE", Path(tmp) / "ui.json"):
            save_contact("Alex", "+12025550123")
            self.assertEqual(resolve_recipient("alex"), "+12025550123")
            self.assertEqual(resolve_recipient("Ale"), "")
            self.assertEqual(resolve_recipient("plus one two zero two five five five zero one two three"), "+12025550123")
        self.assertIsNone(parse_whatsapp_command("Send this message", active=True))

    def test_cloud_submission_requires_provider_acknowledgement(self):
        sender = ("https://graph.facebook.com/v23.0/12345", "test-only")
        with patch("core.whatsapp_send._request", return_value={"messages": [{"id":"wamid.example"}]}) as post:
            self.assertIn("accepted", send_cloud(sender, "+12025550123", "Hi"))
            url, _, payload = post.call_args.args
            self.assertEqual(url, sender[0] + "/messages")
            self.assertEqual((payload["to"], payload["text"]["body"]), ("12025550123", "Hi"))
        with patch("core.whatsapp_send._request", return_value={}):
            with self.assertRaisesRegex(RuntimeError, "message ID"):
                send_cloud(sender, "+12025550123", "Hi")

    def test_desktop_requires_matching_recipient_message_and_send_button(self):
        def element(kind, name, identifier=""):
            node = Mock()
            node.element_info.control_type = kind
            node.element_info.name = name
            node.element_info.automation_id = identifier
            node.descendants.return_value = []
            return node
        header = element("Button", "+1 202 555 0123", "ChatHeader")
        edit = element("Edit", "Type a message")
        edit.iface_value.CurrentValue = "Hello"
        send = element("Button", "Send")
        window = Mock()
        window.descendants.return_value = [header, edit, send]
        self.assertIs(_verified_send_button(window, "+12025550123", "Hello"), send)
        self.assertIsNone(_verified_send_button(window, "+12025550124", "Hello"))
        self.assertIsNone(_verified_send_button(window, "+12025550123", "Different"))
        window.descendants.return_value.append(element("Button", "Send"))
        self.assertIsNone(_verified_send_button(window, "+12025550123", "Hello"))

    def test_permission_confirmation_and_single_submission(self):
        from app_control_manager import AppControlManager
        ui = Mock()
        manager = AppControlManager(ui)
        entered, finish, reported = Event(), Event(), Event()
        ui.write_log.side_effect = lambda _: reported.set()
        def submit(*_):
            entered.set()
            self.assertTrue(finish.wait(3))
            return "WhatsApp accepted the message."
        with TemporaryDirectory() as tmp, patch("core.whatsapp_send.cloud_sender", return_value=("url", "test")), patch(
            "core.whatsapp_send.send_cloud", side_effect=submit
        ) as send, patch.object(manager, "_confirm", return_value=False) as confirm:
            manager.permissions = PermissionStore(Path(tmp) / "permissions.json")
            args = ("+12025550123", "Test")
            self.assertIn("Enable", manager._send_whatsapp(*args))
            confirm.assert_not_called()
            manager.permissions.set("whatsapp_send", True)
            self.assertIn("cancelled", manager._send_whatsapp(*args))
            send.assert_not_called()
            confirm.return_value = True
            manager._send_whatsapp(*args)
            self.assertTrue(entered.wait(2))
            self.assertIn("in progress", manager._send_whatsapp(*args))
            finish.set()
            self.assertTrue(reported.wait(2))
            send.assert_called_once()
            self.assertTrue(PermissionStore(manager.permissions.path).has("whatsapp_send"))
