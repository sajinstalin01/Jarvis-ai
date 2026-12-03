"""User-initiated screen recording with Qt's screen-capture backend."""
from pathlib import Path

from PyQt6.QtCore import QObject, QUrl
from PyQt6.QtWidgets import QFileDialog, QMessageBox


class ScreenRecording(QObject):
    def __init__(self, window):
        super().__init__(window)
        self.window = window
        self.session = self.screen = self.recorder = None

    def toggle(self):
        if self.recorder:
            self.stop()
            return
        try:
            from PyQt6.QtMultimedia import QMediaCaptureSession, QMediaFormat, QMediaRecorder, QScreenCapture
        except ImportError:
            QMessageBox.information(self.window, "Screen recording", "Screen capture is unavailable in this Qt installation.")
            return
        if QMessageBox.question(
            self.window, "Record your screen", "Start a video-only recording of this monitor? The recording may include private content."
        ) != QMessageBox.StandardButton.Yes:
            return
        path, _ = QFileDialog.getSaveFileName(self.window, "Save screen recording",
                                              str(Path.home() / "jarvis-capture.mp4"), "Video (*.mp4)")
        if not path:
            return
        self.session = QMediaCaptureSession(self)
        self.screen = QScreenCapture(self.session)
        self.screen.setScreen(self.window.screen())
        self.recorder = QMediaRecorder(self.session)
        media = QMediaFormat(QMediaFormat.FileFormat.MPEG4)
        self.recorder.setMediaFormat(media)
        self.session.setScreenCapture(self.screen)
        self.session.setRecorder(self.recorder)
        self.screen.errorOccurred.connect(lambda *_: self._error(self.screen.errorString()) if self.screen else None)
        self.recorder.errorOccurred.connect(lambda _, text: self._error(text))
        self.recorder.recorderStateChanged.connect(self._recorder_state)
        output = Path(path).with_suffix(".mp4")
        self.recorder.setOutputLocation(QUrl.fromLocalFile(str(output)))
        self.screen.start()
        if self.recorder:
            self.recorder.record()

    def _recorder_state(self, state):
        from PyQt6.QtMultimedia import QMediaRecorder
        if state == QMediaRecorder.RecorderState.RecordingState:
            self.window._dashboard.task_event("screen", "Screen recording", "running", "Select Record again to stop.")

    def _error(self, text):
        self.stop(failed=True)
        self.window._dashboard.task_event("screen", "Screen recording", "failed", text)
        QMessageBox.warning(self.window, "Screen recording", text or "Screen capture is unavailable.")

    def stop(self, failed=False):
        if self.recorder:
            recorder, screen, session = self.recorder, self.screen, self.session
            self.recorder = self.session = self.screen = None
            recorder.stop()
            screen.stop()
            session.deleteLater()
            if not failed:
                self.window._dashboard.task_event("screen", "Screen recording", "complete")
