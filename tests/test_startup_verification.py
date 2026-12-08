"""Exercise startup consent outcomes without ever opening a real Hello prompt."""
import ctypes
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtWidgets import QApplication, QDialog
from core import windows_hello
import startup_verification as startup


class StartupVerificationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_missing_preference_is_off_and_only_boolean_is_valid(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "local" / "startup.json"
            self.assertFalse(startup.required(path))
            startup.save_required(True, path)
            self.assertTrue(startup.required(path))
            startup.save_required(False, path)
            self.assertFalse(startup.required(path))
            path.write_text('{"required":"false"}', encoding="utf-8")
            with self.assertRaises(ValueError):
                startup.required(path)
            self.assertEqual(list(path.parent.glob(".verification-*")), [])

    def test_optional_and_required_startup_modes(self):
        with patch.object(startup.sys, "platform", "win32"), patch.object(
            startup.windows_hello, "supported", return_value=True
        ), patch.object(startup, "required", return_value=False) as requirement, patch.object(
            startup, "verify", return_value=False
        ) as verification:
            self.assertTrue(startup.allow_startup())
            verification.assert_not_called()
            requirement.return_value = True
            self.assertFalse(startup.allow_startup())
            verification.return_value = True
            self.assertTrue(startup.allow_startup())

    def test_enabled_on_unsupported_system_is_not_bypassed(self):
        with patch.object(startup.sys, "platform", "win32"), patch.object(
            startup, "required", return_value=True
        ), patch.object(startup.windows_hello, "supported", return_value=False), patch.object(
            startup.QMessageBox, "critical"
        ) as error, patch.object(startup, "verify") as verification:
            self.assertFalse(startup.allow_startup())
            error.assert_called_once()
            verification.assert_not_called()

    def test_corrupt_preference_does_not_open_dashboard(self):
        with patch.object(startup.sys, "platform", "win32"), patch.object(
            startup, "required", side_effect=ValueError()
        ), patch.object(startup.QMessageBox, "critical"), patch.object(startup, "verify") as verification:
            self.assertFalse(startup.allow_startup())
            verification.assert_not_called()

    def test_dashboard_is_not_constructed_when_startup_verification_denies(self):
        import jarvis
        with patch.object(startup, "allow_startup", return_value=False), patch.object(
            jarvis, "JarvisUI"
        ) as dashboard, patch.object(jarvis, "JarvisBridge") as bridge:
            jarvis.main()
            dashboard.assert_not_called()
            bridge.assert_not_called()

    def test_only_windows_verified_result_unlocks(self):
        for result in (windows_hello.VERIFIED, windows_hello.CANCELED, 5, 999, False, "0"):
            with self.subTest(result=result):
                operation = Mock()
                operation.poll.return_value = result
                dialog = startup.VerificationDialog(operation_factory=Mock(return_value=operation))
                dialog._begin()
                dialog._poll()
                self.assertEqual(
                    dialog.result() == QDialog.DialogCode.Accepted, type(result) is int and result == 0
                )
                operation.close.assert_called_once()
                self.assertFalse(dialog.timer.isActive())
                dialog.reject()
                operation.close.assert_called_once()

    def test_cancel_closes_pending_prompt_and_cannot_be_accepted_without_verification(self):
        operation = Mock()
        operation.poll.return_value = None
        dialog = startup.VerificationDialog(operation_factory=Mock(return_value=operation))
        dialog.accept()
        self.assertEqual(dialog.result(), QDialog.DialogCode.Rejected)
        dialog._begin()
        dialog._poll()
        self.assertTrue(dialog.timer.isActive())
        dialog.reject()
        operation.close.assert_called_once()
        self.assertFalse(dialog.timer.isActive())

    def test_verification_timeout_is_not_success(self):
        operation = Mock()
        dialog = startup.VerificationDialog(operation_factory=Mock(return_value=operation), timeout=0)
        dialog._begin()
        dialog._poll()
        self.assertIn("timed out", dialog.status.text())
        self.assertTrue(dialog.verify_button.isEnabled())
        self.assertEqual(dialog.result(), QDialog.DialogCode.Rejected)
        operation.close.assert_called_once()

    def test_settings_hub_exposes_separate_camera_and_startup_controls(self):
        from settings_hub import SettingsHubOverlay
        hub = SettingsHubOverlay(None)
        with patch("webcam_dialog.show_webcam_dialog") as camera, patch.object(
            startup, "show_startup_verification_settings"
        ) as verification:
            hub._run("webcam")
            hub._run("startup_verification")
        camera.assert_called_once_with(hub)
        verification.assert_called_once_with(hub)
        hub.close()

    def test_cannot_enable_without_successful_setup_check(self):
        with patch.object(startup.windows_hello, "supported", return_value=True), patch.object(
            startup, "required", return_value=False
        ), patch.object(startup.QMessageBox, "question", return_value=startup.QMessageBox.StandardButton.Yes
        ), patch.object(startup, "verify", return_value=False), patch.object(startup, "save_required") as save:
            startup.show_startup_verification_settings(None)
            save.assert_not_called()


class WinRTContractTests(unittest.TestCase):
    def test_parameterized_iid_and_guid_layout(self):
        self.assertEqual(str(windows_hello.RESULT_IID), "fd596ffd-2318-558f-9dbe-d21df43764a5")
        self.assertEqual(bytes(windows_hello._guid(windows_hello.INTEROP_IID)).hex(),
                         "c350e039744e1a448dc0b81104df949c")

    def test_native_abi_dispatches_results_and_releases_interfaces(self):
        # Isolate the WinRT boundary while checking the ordered IInspectable vtable calls.
        operation = windows_hello.HelloOperation.__new__(windows_hello.HelloOperation)
        operation._info = windows_hello.P(1)
        operation._operation = windows_hello.P(2)
        operation._initialized = True
        operation._finished = False
        operation._uninit = Mock()
        def invoke(pointer, slot, result_type, args, *values):
            if (pointer.value, slot) == (1, 7):
                ctypes.cast(values[0], ctypes.POINTER(ctypes.c_int32))[0] = 1
            elif (pointer.value, slot) == (2, 8):
                ctypes.cast(values[0], ctypes.POINTER(ctypes.c_int32))[0] = 0
            return 0
        with patch.object(windows_hello, "_call", side_effect=invoke) as call:
            self.assertEqual(operation.poll(), windows_hello.VERIFIED)
            operation.close()
            operation.close()
        self.assertEqual([(c.args[0].value, c.args[1]) for c in call.call_args_list],
                         [(1, 7), (2, 8), (1, 10), (1, 2), (2, 2)])
        operation._uninit.assert_called_once()
