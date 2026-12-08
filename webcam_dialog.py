"""Opt-in, local-only webcam preview. Not a biometric authenticator."""
from contextlib import suppress
from types import SimpleNamespace

from PyQt6.QtCore import Qt, QTimer
from PyQt6.QtWidgets import (
    QComboBox,
    QDialog,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
)


def _load_multimedia():
    # Some installations have the Qt GUI libraries but no multimedia backend.
    from PyQt6.QtMultimedia import QCamera, QMediaCaptureSession, QMediaDevices, QVideoFrame
    from PyQt6.QtMultimediaWidgets import QVideoWidget

    return SimpleNamespace(
        QCamera=QCamera,
        QMediaCaptureSession=QMediaCaptureSession,
        QMediaDevices=QMediaDevices,
        QVideoFrame=QVideoFrame,
        QVideoWidget=QVideoWidget,
    )


class WebcamDialog(QDialog):
    def __init__(self, parent=None, *, media=None):
        super().__init__(parent)
        self._media = media if media is not None else _load_multimedia()
        self._camera = None
        self._camera_id = None
        self._camera_signals = ()
        self._was_active = False
        self._devices = self._media.QMediaDevices(self)
        self._session = self._media.QMediaCaptureSession(self)
        self._video = self._media.QVideoWidget(self)
        self._video.setMinimumSize(480, 270)
        self._video.hide()
        self._session.setVideoOutput(self._video)

        self.setWindowTitle("Webcam preview")
        self.resize(620, 410)
        layout = QVBoxLayout(self)
        privacy = QLabel(
            "The camera stays off until you start the preview. No recording, audio, "
            "face matching, or upload. This is separate from Windows Hello.", self
        )
        privacy.setWordWrap(True)
        layout.addWidget(privacy)

        row = QHBoxLayout()
        self._camera_pick = QComboBox(self)
        self._camera_pick.setAccessibleName("Camera")
        camera_label = QLabel("&Camera:", self)
        camera_label.setBuddy(self._camera_pick)
        self._refresh_button = QPushButton("Refresh", self)
        row.addWidget(camera_label)
        row.addWidget(self._camera_pick, 1)
        row.addWidget(self._refresh_button)
        layout.addLayout(row)
        layout.addWidget(self._video, 1)

        self._status = QLabel("Camera is off.", self)
        self._status.setWordWrap(True)
        self._status.setTextFormat(Qt.TextFormat.PlainText)
        layout.addWidget(self._status)
        self._start_button = QPushButton("Start preview", self)
        self._stop_button = QPushButton("Stop preview", self)
        close_button = QPushButton("Close", self)
        # Pressing Enter on an unrelated control must not start the camera.
        for button in (self._refresh_button, self._start_button, self._stop_button, close_button):
            button.setAutoDefault(False)
        row = QHBoxLayout()
        row.addWidget(self._start_button)
        row.addWidget(self._stop_button)
        row.addStretch()
        row.addWidget(close_button)
        layout.addLayout(row)

        self._start_timeout = QTimer(self)
        self._start_timeout.setSingleShot(True)
        self._start_timeout.timeout.connect(self._timed_out)
        self._camera_pick.currentIndexChanged.connect(self._update_buttons)
        self._start_button.clicked.connect(self._start_preview)
        self._stop_button.clicked.connect(lambda: self._stop_preview())
        close_button.clicked.connect(self.reject)
        self._refresh_button.clicked.connect(self._refresh_devices)
        self._devices.videoInputsChanged.connect(self._refresh_devices)
        self._refresh_devices()
        close_button.setFocus()

    def _set_status(self, message):
        self._status.setText(message)

    def _update_buttons(self):
        stopped = self._camera is None
        self._start_button.setEnabled(stopped and self._camera_pick.currentIndex() >= 0)
        self._stop_button.setEnabled(not stopped)
        self._camera_pick.setEnabled(stopped)
        self._refresh_button.setEnabled(stopped)

    def _refresh_devices(self):
        selected = self._camera_pick.currentData()
        selected_id = selected.id() if selected is not None else None
        try:
            devices = list(self._devices.videoInputs())
        except (OSError, RuntimeError):
            self._stop_preview("The camera list is unavailable on this system.")
            self._camera_pick.clear()
            self._update_buttons()
            return

        disconnected = self._camera is not None and not any(
            device.id() == self._camera_id for device in devices
        )
        if disconnected:
            self._stop_preview("Camera disconnected. Select an available camera to restart.")
        self._camera_pick.clear()
        selected_index = -1
        for index, device in enumerate(devices):
            self._camera_pick.addItem(device.description() or f"Camera {index + 1}", device)
            if device.id() == selected_id:
                selected_index = index
        if selected_index >= 0:
            self._camera_pick.setCurrentIndex(selected_index)
        if not devices and not disconnected:
            self._set_status("No camera detected. Connect one or check camera access, then refresh.")
        elif self._camera is None and not disconnected:
            self._set_status("Camera is off.")
        self._update_buttons()

    def _start_preview(self):
        device = self._camera_pick.currentData()
        if self._camera is not None or device is None:
            return
        try:
            camera = self._media.QCamera(device, self)
            self._camera = camera
            self._camera_id = device.id()
            self._was_active = False
            active = lambda value: self._active_changed(camera, value)
            error = lambda _code, detail: self._camera_error(camera, detail)
            camera.activeChanged.connect(active)
            camera.errorOccurred.connect(error)
            self._camera_signals = ((camera.activeChanged, active), (camera.errorOccurred, error))
            self._set_status("Starting camera…")
            self._update_buttons()
            self._start_timeout.start(8000)
            self._session.setCamera(camera)
            if self._camera is camera:
                camera.start()
        except (OSError, RuntimeError) as exc:
            self._stop_preview(f"Unable to open camera. Check device access or close other camera apps. ({exc})")

    def _active_changed(self, camera, active):
        if self._camera is not camera:
            return
        if active:
            self._start_timeout.stop()
            self._was_active = True
            self._video.show()
            self._set_status("Camera preview is active.")
        elif self._was_active:
            self._stop_preview("Camera stopped. Press Start preview to retry.")

    def _camera_error(self, camera, detail):
        if self._camera is camera:
            self._stop_preview(f"Camera unavailable: {detail or 'Check permissions or other camera apps.'}")

    def _timed_out(self):
        if self._camera is not None:
            self._stop_preview("Camera did not start. Check camera permissions or close other camera apps.")

    def _stop_preview(self, message="Camera is off."):
        camera, self._camera = self._camera, None
        self._camera_id = None
        self._start_timeout.stop()
        if camera is not None:
            for signal, handler in self._camera_signals:
                try:
                    signal.disconnect(handler)
                except (RuntimeError, TypeError):
                    pass
            self._camera_signals = ()
            with suppress(RuntimeError):
                camera.stop()
            with suppress(RuntimeError):
                self._session.setCamera(None)
            with suppress(RuntimeError):
                camera.deleteLater()
            with suppress(RuntimeError):
                self._video.videoSink().setVideoFrame(self._media.QVideoFrame())
        self._video.hide()
        self._set_status(message)
        self._update_buttons()

    def done(self, result):
        self._stop_preview()
        super().done(result)


def show_webcam_dialog(parent=None):
    """Open a preview pane with the camera OFF. Return False if unavailable."""
    try:
        dialog = WebcamDialog(parent)
    except (ImportError, OSError, RuntimeError):
        QMessageBox.information(
            parent, "Webcam preview unavailable",
            "Qt Multimedia is unavailable. Check your PyQt6 installation and your camera drivers.",
        )
        return False
    try:
        dialog.exec()
    finally:
        dialog.deleteLater()
    return True
