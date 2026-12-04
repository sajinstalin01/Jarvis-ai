from datetime import datetime
import io
import os
import subprocess
import sys
import unittest
from unittest.mock import Mock, patch

import psutil

from app_permissions import resolve_permission
from core import windows_tools as tools
from core.command_control import playback_control


class WindowsToolsTests(unittest.TestCase):
    def test_clock_parser_and_confirmed_operation_payload(self):
        value = tools.parse_clock("2026-12-05 17:26:09")
        self.assertEqual(value, datetime(2026, 12, 5, 17, 26, 9))
        self.assertEqual(tools.parse_clock("8:30 p.m.").hour, 20)
        with self.assertRaises(ValueError):
            tools.parse_clock("2026-02-30 17:26")
        with patch.object(tools, "_powershell") as run:
            tools.set_clock(value)
        self.assertIn("[datetime]::new(2026, 12, 5, 17, 26, 9,[DateTimeKind]::Local)", run.call_args.args[0])
        self.assertTrue(run.call_args.kwargs["admin"])

    def test_device_action_targets_one_instance_and_checks_status(self):
        device = tools.DeviceRow("USB\\DEVICE&01", "Test fixture", "USB", 0)
        disabled = tools.DeviceRow(device.identifier, device.name, device.category, 22)
        with patch.object(tools, "_powershell") as run, patch.object(tools, "device_rows", return_value=[disabled]):
            self.assertIn("Disabled", tools.change_device(device, False))
            self.assertIn("'USB\\DEVICE&01'", run.call_args.args[0])
            self.assertTrue(run.call_args.kwargs["admin"])
        wildcard = tools.DeviceRow("*", "Wildcard", "USB", 0)
        with patch.object(tools, "_powershell") as run, self.assertRaises(ValueError):
            tools.change_device(wildcard, False)
        run.assert_not_called()

    def test_process_creation_time_is_rechecked_before_control(self):
        row = tools.ProcessRow(987654, "Test fixture", 100.0, 0, "Background")
        process = Mock()
        process.create_time.return_value = 101.0
        process.parents.return_value = []
        with patch.object(tools, "_windows"), patch.object(psutil, "Process", return_value=process):
            with self.assertRaises(PermissionError):
                tools.process_action(row, "End")
        process.terminate.assert_not_called()

    @unittest.skipUnless(os.name == "nt", "Windows process controls")
    def test_suspend_resume_and_end_owned_test_process(self):
        child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"],
                                 creationflags=subprocess.CREATE_NO_WINDOW)
        try:
            process = psutil.Process(child.pid)
            fixture = tools.ProcessRow(child.pid, process.name(), process.create_time(), 0, "Background")
            self.assertIn("suspend", tools.process_action(fixture, "Suspend"))
            self.assertIn("resume", tools.process_action(fixture, "Resume"))
            self.assertIn("exited", tools.process_action(fixture, "End"))
        finally:
            if child.poll() is None:
                child.kill()
            child.wait(timeout=5)

    def test_bounded_speed_check_and_cancellation(self):
        open_url = Mock(side_effect=[io.BytesIO(bytes(5_000_000)), io.BytesIO(b"OK")])
        report = tools.internet_speed(lambda: False, open_url)
        self.assertIn("Download", report)
        self.assertIn("Upload", report)
        self.assertEqual(open_url.call_args_list[0].args[0].full_url, "https://speed.cloudflare.com/__down?bytes=5000000")
        self.assertEqual(len(open_url.call_args_list[1].args[0].data), 1_000_000)
        cancel = Mock(return_value=True)
        open_url.reset_mock()
        with self.assertRaises(InterruptedError):
            tools.internet_speed(cancel, open_url)
        open_url.assert_not_called()

    def test_permissions_and_fixed_voice_actions(self):
        self.assertEqual(resolve_permission("hardware control"), "hardware_control")
        self.assertEqual(resolve_permission("system clock"), "system_clock")
        self.assertEqual(playback_control("Hey Jarvis, stop speaking."), "stop speech")
        self.assertEqual(playback_control("Jarvis resume speech"), "resume speech")
        self.assertIsNone(playback_control("stop speaking"))
        self.assertIsNone(playback_control("Jarvis restart Windows"))
