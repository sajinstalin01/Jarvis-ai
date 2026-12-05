"""Shared elapsed-time motion, separable holograms, and the skippable boot overlay."""
from math import pi, sin

from PyQt6.QtCore import (
    QElapsedTimer, QEasingCurve, QEvent, QObject, QPointF, QPropertyAnimation, QRectF, QSize, Qt, QTimer, pyqtSignal,
)
from PyQt6.QtGui import QLinearGradient, QPainter, QPainterPath, QPen, QPixmap
from PyQt6.QtSvg import QSvgRenderer
from PyQt6.QtWidgets import QGraphicsOpacityEffect, QLabel, QPushButton, QVBoxLayout, QWidget

from hud_graphics import font, stroke, tint


class HudClock(QObject):
    frame = pyqtSignal(float)

    def __init__(self, window):
        super().__init__(window)
        self.window = window
        self._elapsed = QElapsedTimer()
        self._timer = QTimer(self)
        self._timer.setTimerType(Qt.TimerType.PreciseTimer)
        self._timer.timeout.connect(self._tick)
        self._elapsed.start()
        self._fps = 0
        window.installEventFilter(self)

    def configure(self, fps):
        self._fps = fps
        self._adjust_timer()
        self._elapsed.restart()

    def _adjust_timer(self):
        paused = not self.window.isVisible() or self.window.isMinimized()
        if paused:
            self._timer.stop()
        else:
            self._timer.start(round(1000 / self._fps) if self._fps else 250)

    def eventFilter(self, target, event):
        if target is self.window and event.type() in {QEvent.Type.WindowStateChange, QEvent.Type.Show, QEvent.Type.Hide}:
            QTimer.singleShot(0, self._adjust_timer)
        return super().eventFilter(target, event)

    def _tick(self):
        elapsed = min(.26, self._elapsed.restart() / 1000)
        if self.window.isVisible() and not self.window.isMinimized():
            self.frame.emit(elapsed)

    def stop(self):
        self._timer.stop()


def fade(widget, duration=180):
    effect = QGraphicsOpacityEffect(widget)
    widget.setGraphicsEffect(effect)
    animation = QPropertyAnimation(effect, b"opacity", widget)
    animation.setDuration(duration)
    animation.setStartValue(.32)
    animation.setEndValue(1.0)
    animation.setEasingCurve(QEasingCurve.Type.OutCubic)
    animation.finished.connect(lambda: widget.setGraphicsEffect(None))
    animation.start(QPropertyAnimation.DeletionPolicy.DeleteWhenStopped)


class Hologram(QWidget):
    def __init__(self, asset, parent=None):
        super().__init__(parent)
        self.setMinimumSize(82, 85)
        self.phase = 0.0
        self.accent = "#00E5FF"
        self.figure = QSvgRenderer(str(asset), self)

    def paintEvent(self, event):
        painter = QPainter(self)
        area = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        if self.figure.isValid():
            self.figure.render(painter, area)
        glow = QLinearGradient(0, 0, 0, self.height())
        scan = (self.phase * .35) % 1.0
        glow.setColorAt(max(0.0, scan - .06), Qt.GlobalColor.transparent)
        glow.setColorAt(scan, tint(self.accent, 82))
        glow.setColorAt(min(1.0, scan + .06), Qt.GlobalColor.transparent)
        painter.fillRect(area, glow)
        painter.setPen(stroke(tint(self.accent, 75), .65))
        for y in range(2, self.height(), 6):
            painter.drawLine(QPointF(4, y), QPointF(self.width() - 4, y))


class WaveStrip(QWidget):
    """Compact envelope driven by the same PCM blocks as the reactor."""
    def __init__(self):
        super().__init__()
        self.setFixedHeight(14)
        self.frame = None
        self.accent = "#00E5FF"

    def update_frame(self, frame):
        if frame is not self.frame:
            self.frame = frame
            self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        center = self.height() / 2
        p.setPen(stroke(tint(self.accent, 80), .8))
        p.drawLine(QPointF(0, center), QPointF(self.width(), center))
        if not self.frame:
            return
        amplitude, wave, bands = self.frame
        if amplitude < .012:
            return
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(stroke(self.accent, 1.15))
        for i, band in enumerate(bands):
            x = (i + .5) * self.width() / len(bands)
            peak = min(center - 1, .8 + (band + abs(wave[i])) * (self.height() - 2))
            p.drawLine(QPointF(x, center - peak), QPointF(x, center + peak))


class Scenery:
    def __init__(self, assets):
        self.helmet = QSvgRenderer(str(assets / "hologram-helmet.svg"))
        self.globe = QSvgRenderer(str(assets / "hologram-globe.svg"))
        self._cache = {}

    def _layer(self, name, size):
        old = self._cache.get(name)
        if old and old.size() == size:
            return old
        layer = QPixmap(size)
        layer.fill(Qt.GlobalColor.transparent)
        painter = QPainter(layer)
        getattr(self, name).render(painter, QRectF(layer.rect()))
        painter.end()
        self._cache[name] = layer
        return layer

    def paint(self, painter, area, settings, phase, particles, *, draw_holograms=True):
        w, h = area.width(), area.height()
        accent, _ = settings.colours
        if not draw_holograms or settings.theme in {"minimal", "classic"}:
            return
        if settings.helmet and self.helmet.isValid():
            size = QSize(round(w * .25), round(w * .29))
            x, y = w * .572, h * .08 + sin(phase * .6) * 5
            painter.setOpacity(.68)
            painter.drawPixmap(QPointF(x, y), self._layer("helmet", size))
            painter.setOpacity(1)
            line = y + size.height() * ((phase * .23) % 1.0)
            brush = QLinearGradient(x, line, x + size.width(), line)
            for pos, opacity in ((0, 0), (.55, 88), (1, 0)):
                brush.setColorAt(pos, tint(accent, opacity))
            painter.fillRect(QRectF(x, line, size.width(), 2.75), brush)
        if settings.earth and self.globe.isValid():
            size = QSize(round(w * .95), round(h * .44))
            painter.setOpacity(.49)
            painter.drawPixmap(QPointF(w * .02, h * .729), self._layer("globe", size))
            painter.setOpacity(1)
            sphere = QRectF(w * .04, h * .76, w * .92, h * .65)
            painter.save()
            boundary = QPainterPath()
            boundary.addEllipse(sphere)
            painter.setClipPath(boundary)
            for i in range(9):
                longitude = sin((i - 4) * pi / 10 + phase * .22)
                edge = sphere.width() * longitude * .49
                line = QPainterPath(QPointF(sphere.center().x(), sphere.top()))
                line.quadTo(QPointF(sphere.center().x() + edge, sphere.top() + h * .13),
                            QPointF(sphere.center().x() + edge * 1.72, sphere.bottom()))
                painter.setPen(stroke(tint(accent, 22 + 16 * abs(longitude)), .85))
                painter.drawPath(line)
            painter.restore()
            for i in range(particles):
                arc = .12 + ((i * .147 + phase * .025) % .76)
                x = w * arc
                y = h * (.79 + (arc - .5) ** 2 * .53) + sin(i * 2.6 + phase) * 5
                painter.setPen(stroke(tint(accent, 98 + 49 * sin(i + phase)), 1.7))
                painter.drawPoint(QPointF(x, y))


class BootOverlay(QWidget):
    dismissed = pyqtSignal()

    def __init__(self, parent):
        super().__init__(parent)
        self.setGeometry(parent.rect())
        self.setStyleSheet("background:#02060D;color:#F0F8FF")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self._stage = 0.0
        self._stages = {}
        box = QVBoxLayout(self)
        box.setContentsMargins(20, 20, 20, 28)
        box.addStretch(3)
        logo = QLabel("JARVIS AI")
        logo.setFont(font(36, True))
        logo.setAlignment(Qt.AlignmentFlag.AlignCenter)
        logo.setStyleSheet("background:transparent;color:#80EFFF")
        box.addWidget(logo)
        self.status = QLabel("Initializing the desktop interface…")
        self.status.setWordWrap(True)
        self.status.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.status.setStyleSheet("background:transparent;color:#8BB8CE")
        box.addWidget(self.status)
        box.addStretch(3)
        skip = QPushButton("Skip startup")
        skip.clicked.connect(self.finish)
        box.addWidget(skip, 0, Qt.AlignmentFlag.AlignHCenter)
        self.show()
        self.raise_()
        self.setFocus()
        fade(self, 550)

    def set_status(self, name, status):
        self._stages[name] = status
        self.status.setText("  ·  ".join(self._stages.values()))

    def step(self, dt):
        self._stage += dt
        if self._stage > 3.0:
            self.finish()
        else:
            self.update()

    def finish(self):
        if self.isVisible():
            self.hide()
            self.dismissed.emit()
            self.deleteLater()

    def keyPressEvent(self, event):
        if event.key() == Qt.Key.Key_Escape:
            self.finish()
        else:
            super().keyPressEvent(event)

    def paintEvent(self, event):
        super().paintEvent(event)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.translate(self.width() / 2, self.height() * .49)
        for i in range(6):
            radius = (110 + i * 21) * max(.28, min(1.0, self._stage + .28))
            colour = "#00E5FF" if i % 3 else "#FF304F"
            painter.setPen(QPen(tint(colour, 155 - i * 15), 1.5))
            painter.drawArc(QRectF(-radius, -radius, radius * 2, radius * 2),
                            round((self._stage * (85 + i * 21) * (-1 if i % 2 else 1) + i * 76) * 16), 229 * 16)
