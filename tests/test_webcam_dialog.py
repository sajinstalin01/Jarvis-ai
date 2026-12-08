"""Exercise camera lifecycle without opening a physical camera."""
import os
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from PyQt6.QtCore import QObject, pyqtSignal
from PyQt6.QtWidgets import QApplication, QWidget

import webcam_dialog


class FakeDevice:
    def __init__(self, device_id, label):
        self.device_id = device_id
        self.label = label

    def id(self):
        return self.device_id

    def description(self):
        return self.label


class FakeSession(QObject):
    def __init__(self, parent):
        super().__init__(parent)
        self.camera = None

    def setVideoOutput(self, output):
        self.output = output

    def setCamera(self, camera):
        self.camera = camera


class FakeVideo(QWidget):
    frame_was_cleared = False

    def videoSink(self):
        return self

    def setVideoFrame(self, frame):
        self.frame_was_cleared = True


def fake_multimedia(*devices):
    media = SimpleNamespace(
        devices=list(devices), cameras=[], QVideoFrame=object,
        QVideoWidget=FakeVideo, QMediaCaptureSession=FakeSession,
    )

    class FakeMediaDevices(QObject):
        videoInputsChanged = pyqtSignal()

        @staticmethod
        def videoInputs():
            return media.devices

    class FakeCamera(QObject):
        activeChanged = pyqtSignal(bool)
        errorOccurred = pyqtSignal(int, str)

        def __init__(self, device, parent):
            super().__init__(parent)
            self.device = device
            self.start_count = 0
            self.stop_count = 0
            media.cameras.append(self)

        def start(self):
            self.start_count += 1
            self.activeChanged.emit(True)

        def stop(self):
            self.stop_count += 1
            self.activeChanged.emit(False)

    media.QMediaDevices = FakeMediaDevices
    media.QCamera = FakeCamera
    return media


class WebcamDialogTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        cls.app = QApplication.instance() or QApplication([])

    def dialog_for(self, *devices):
        media = fake_multimedia(*devices)
        dialog = webcam_dialog.WebcamDialog(media=media)
        self.addCleanup(dialog.deleteLater)
        self.addCleanup(dialog.reject)
        return dialog, media

    def test_camera_does_not_open_automatically_and_start_uses_selection(self):
        first = FakeDevice(b"one", "Integrated camera")
        second = FakeDevice(b"two", "USB camera")
        dialog, media = self.dialog_for(first, second)
        self.assertEqual(media.cameras, [])
        self.assertIsNone(dialog._session.camera)
        self.assertFalse(dialog._stop_button.isEnabled())
        dialog._camera_pick.setCurrentIndex(1)
        dialog._start_button.click()
        camera = media.cameras[0]
        self.assertIs(camera.device, second)
        self.assertIs(dialog._session.camera, camera)
        self.assertEqual(camera.start_count, 1)
        self.assertFalse(dialog._camera_pick.isEnabled())

        dialog._stop_button.click()
        self.assertIsNone(dialog._session.camera)
        self.assertEqual(camera.stop_count, 1)
        self.assertTrue(dialog._video.frame_was_cleared)
        self.assertTrue(dialog._video.isHidden())
        self.assertTrue(dialog._start_button.isEnabled())
        self.assertEqual(dialog._status.text(), "Camera is off.")

    def test_cancel_stops_camera_and_clears_preview(self):
        dialog, media = self.dialog_for(FakeDevice(b"one", "Camera"))
        dialog._start_button.click()
        dialog.reject()
        self.assertEqual(media.cameras[0].stop_count, 1)
        self.assertIsNone(dialog._session.camera)
        self.assertTrue(dialog._video.frame_was_cleared)

    def test_no_device_disables_start_but_can_refresh(self):
        dialog, media = self.dialog_for()
        self.assertFalse(dialog._start_button.isEnabled())
        self.assertIn("No camera detected", dialog._status.text())
        media.devices.append(FakeDevice(b"one", "New camera"))
        dialog._refresh_button.click()
        self.assertTrue(dialog._start_button.isEnabled())
        self.assertEqual(media.cameras, [])

    def test_camera_error_stops_and_cannot_reopen_without_user(self):
        dialog, media = self.dialog_for(FakeDevice(b"one", "Camera"))
        dialog._start_button.click()
        camera = media.cameras[0]
        camera.errorOccurred.emit(1, "Permission denied")
        self.assertIn("Permission denied", dialog._status.text())
        self.assertIsNone(dialog._session.camera)
        self.assertEqual(camera.stop_count, 1)
        self.assertEqual(camera.start_count, 1)

    def test_disconnected_camera_is_released(self):
        first = FakeDevice(b"one", "Integrated camera")
        second = FakeDevice(b"two", "USB camera")
        dialog, media = self.dialog_for(first, second)
        dialog._start_button.click()
        media.devices = [second]
        dialog._devices.videoInputsChanged.emit()
        self.assertEqual(media.cameras[0].stop_count, 1)
        self.assertIsNone(dialog._session.camera)
        self.assertIn("disconnected", dialog._status.text())
        self.assertIs(dialog._camera_pick.currentData(), second)
        self.assertEqual(len(media.cameras), 1)

    def test_missing_multimedia_shows_message_instead_of_raising(self):
        with (
            patch("webcam_dialog._load_multimedia", side_effect=ImportError("multimedia missing")),
            patch("webcam_dialog.QMessageBox.information") as info,
        ):
            self.assertFalse(webcam_dialog.show_webcam_dialog())
        info.assert_called_once()


if __name__ == "__main__":
    unittest.main()
