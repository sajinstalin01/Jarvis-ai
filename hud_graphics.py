"""Native Qt artwork for the command dashboard and its animated reactor."""
from collections import deque
from functools import lru_cache
from math import cos, pi, radians, sin

from PyQt6.QtCore import QPointF, QRectF, Qt
from PyQt6.QtGui import (
    QColor, QFont, QIcon, QLinearGradient, QPainter, QPainterPath, QPen,
    QPixmap, QPolygonF, QRadialGradient,
)
from PyQt6.QtWidgets import QFrame, QWidget


INK = "#02060D"
TEXT = "#F0F8FF"
SOFT = "#B7D3E3"
CYAN = "#00E5FF"
LINE = "#1b6078"
RED = "#FF304F"
_PANEL_STYLE = (CYAN, 87, 65, "#071B2A", 13)


def style_panels(accent, opacity, glow, surface, corner):
    global _PANEL_STYLE
    _PANEL_STYLE = (accent, opacity, glow, surface, corner)
STATE_COLOURS = {
    "READY": CYAN, "LISTENING": "#48eaff", "THINKING": "#a291ff",
    "PROCESSING": "#a291ff", "SPEAKING": "#50f3cb", "PAUSED": "#ffbc63",
    "MUTED": "#FF7184", "ERROR": RED, "INITIALISING": CYAN,
    "EXECUTING": "#009DFF", "OFFLINE": "#A5C6D8", "RECONNECTING": "#FFC75F",
}
STATE_TEXT = {
    "READY": "Ready for a command", "LISTENING": "Listening…",
    "THINKING": "Thinking…", "PROCESSING": "Processing audio…",
    "SPEAKING": "Speaking…", "PAUSED": "Commands paused", "MUTED": "Microphone muted",
    "ERROR": "Action failed", "INITIALISING": "Starting up…",
    "EXECUTING": "Executing command…", "OFFLINE": "Offline · local controls ready",
    "RECONNECTING": "Microphone reconnecting…",
}


def tint(colour, opacity):
    value = QColor(colour)
    value.setAlpha(max(0, min(255, int(opacity))))
    return value


def stroke(colour, width=1.0):
    return QPen(QColor(colour), width, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)


def font(size, bold=False, family="Segoe UI"):
    value = QFont(family)
    value.setPointSizeF(size)
    value.setWeight(QFont.Weight.Bold if bold else QFont.Weight.Normal)
    return value


def chamfer(bounds, corner):
    left, top, right, bottom = bounds.left(), bounds.top(), bounds.right(), bounds.bottom()
    c = min(corner, bounds.width() / 4, bounds.height() / 4)
    path = QPainterPath(QPointF(left + c, top))
    for x, y in ((right - c, top), (right, top + c), (right, bottom - c),
                 (right - c, bottom), (left + c, bottom), (left, bottom - c), (left, top + c)):
        path.lineTo(x, y)
    path.closeSubpath()
    return path


class Panel(QFrame):
    def __init__(self, parent=None, *, emphasis=False):
        super().__init__(parent)
        self.emphasis = emphasis

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(self.rect()).adjusted(1.5, 1.5, -2, -2)
        if rect.isEmpty():
            return
        accent, opacity, glow, surface, corner = _PANEL_STYLE
        path = chamfer(rect, corner)
        alpha = round(opacity * 2.55)
        fill = QLinearGradient(rect.topLeft(), rect.bottomRight())
        material = QColor(surface)
        fill.setColorAt(0, tint(material.lighter(124), alpha))
        fill.setColorAt(.50, tint(material, min(255, alpha + 9)))
        fill.setColorAt(1, tint(material.darker(139), alpha))
        border = QLinearGradient(rect.topLeft(), rect.bottomRight())
        edge = QColor(accent)
        border.setColorAt(0, edge if self.emphasis else tint(edge, 164))
        border.setColorAt(.52, edge.darker(320))
        border.setColorAt(.83, edge.darker(235))
        border.setColorAt(1, tint(edge, 220 if self.emphasis else 138))
        p.fillPath(path, fill)
        if self.emphasis and corner > 4 and glow:
            p.setPen(QPen(tint(accent, round(glow * .56)), 4))
            p.drawPath(path)
        p.setPen(QPen(border, 1.15))
        p.drawPath(path)
        p.setPen(stroke(tint(accent, 158), 1.1))
        p.drawLine(QPointF(rect.left() + 14, rect.top()), QPointF(rect.left() + 44, rect.top()))
        if self.emphasis:
            p.setPen(stroke(tint(accent, 205), 1.4))
            p.drawLine(QPointF(rect.right() - 34, rect.bottom()), QPointF(rect.right() - 13, rect.bottom()))


class Gauge(QWidget):
    def __init__(self, title, colour, parent=None):
        super().__init__(parent)
        self.name = title
        self.colour = colour
        self.value = None
        self.display = None
        self._bars = False
        self.setMinimumSize(52, 68)

    def set_bar_style(self, bars):
        self._bars = bars
        self.setMinimumHeight(29 if bars else 68)
        self.setMaximumHeight(32 if bars else 16777215)
        self.update()

    def set_value(self, value):
        value = max(0, min(100, value)) if value is not None and value >= 0 else None
        if value != self.value:
            self.value = value
            self.setToolTip(f"{self.name} {value:.0f} percent" if value is not None
                            else f"{self.name} data unavailable")
            self.update()

    def animate(self, dt, animated=True):
        if self.value is None or self.display is None or not animated:
            if self.display == self.value:
                return
            self.display = self.value
        elif abs(self.display - self.value) > .03:
            self.display += (self.value - self.display) * min(1, dt * 8)
        else:
            return
        self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        if self._bars:
            value = f"{self.display:.0f}%" if self.display is not None else "N/A"
            area = QRectF(1, 0, self.width() - 2, 18)
            p.setFont(font(9, True))
            p.setPen(QColor(TEXT))
            p.drawText(area, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, self.name)
            p.drawText(area, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, value)
            p.setPen(Qt.PenStyle.NoPen)
            track = QRectF(1, 21, self.width() - 2, 5)
            p.setBrush(tint(self.colour, 44))
            p.drawRoundedRect(track, 2.5, 2.5)
            if self.display:
                colour = RED if self.display >= 94 else "#FFC107" if self.display >= 82 else self.colour
                p.setBrush(QColor(colour))
                track.setWidth(track.width() * self.display / 100)
                p.drawRoundedRect(track, 2.5, 2.5)
            return
        radius = min(self.width() - 11, self.height() - 15) / 2
        center = QPointF(self.width() / 2, self.height() / 2)
        ring = QRectF(center.x() - radius, center.y() - radius, 2 * radius, 2 * radius)
        p.setPen(stroke(tint(self.colour, 45), 4))
        p.drawArc(ring, 18 * 16, 324 * 16)
        if self.display is not None:
            colour = RED if self.display >= 94 else "#FFC107" if self.display >= 82 else self.colour
            p.setPen(stroke(tint(colour, 54), 8))
            p.drawArc(ring, 342 * 16, -round(324 * 16 * self.display / 100))
            p.setPen(stroke(colour, 4))
            p.drawArc(ring, 342 * 16, -round(324 * 16 * self.display / 100))
        p.setFont(font(8, True))
        p.setPen(QColor(SOFT))
        p.drawText(QRectF(0, center.y() - 15, self.width(), 14), Qt.AlignmentFlag.AlignCenter, self.name)
        p.setFont(font(12, True))
        p.setPen(QColor(TEXT))
        value = f"{self.display:.0f}%" if self.display is not None else "N/A"
        p.drawText(QRectF(0, center.y() - 1, self.width(), 21), Qt.AlignmentFlag.AlignCenter, value)


class TelemetryGraph(QWidget):
    def __init__(self):
        super().__init__()
        self.setMinimumHeight(148)
        self.series = {key: deque(maxlen=60) for key in ("cpu", "mem", "gpu")}
        self.setAccessibleName("Live CPU, RAM and GPU history")

    def record(self, snapshot):
        for key, series in self.series.items():
            value = snapshot.get(key)
            series.append(value if value is not None and value >= 0 else None)
        self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        box = QRectF(self.rect()).adjusted(8, 10, -8, -25)
        p.fillRect(box, QColor("#020F1C"))
        p.setPen(stroke("#214558", .75))
        for index in range(5):
            height = box.top() + box.height() * index / 4
            p.drawLine(QPointF(box.left(), height), QPointF(box.right(), height))
        for index, (key, caption, colour) in enumerate(
            (("cpu", "CPU", "#00E5FF"), ("mem", "RAM", "#00FF88"), ("gpu", "GPU", "#A855F7"))
        ):
            trail = QPainterPath()
            begin = True
            points = self.series[key]
            first = 60 - len(points)
            for i, value in enumerate(points, first):
                if value is None:
                    begin = True
                    continue
                x = box.left() + box.width() * i / 59
                y = box.bottom() - box.height() * value / 100
                (trail.moveTo if begin else trail.lineTo)(x, y)
                begin = False
            p.setPen(stroke(colour, 1.5))
            p.drawPath(trail)
            p.setFont(font(8, True))
            p.drawText(QRectF(12 + index * 62, box.bottom() + 4, 60, 15),
                       Qt.AlignmentFlag.AlignLeft, caption)


_ICON_LINES = {
    "home": (((3, 11), (12, 3), (21, 11)), ((5, 10), (5, 21), (10, 21), (10, 15), (14, 15), (14, 21), (19, 21), (19, 10))),
    "chat": (((4, 5), (20, 5), (20, 16), (12, 16), (7, 20), (7, 16), (4, 16), (4, 5)), ((8, 10), (16, 10))),
    "pc": (((3, 5), (21, 5), (21, 17), (3, 17), (3, 5)), ((12, 17), (12, 21)), ((8, 21), (16, 21))),
    "pulse": (((2, 12), (7, 12), (10, 5), (13, 19), (16, 12), (22, 12)),),
    "grid": tuple(((x, y), (x + 6, y), (x + 6, y + 6), (x, y + 6), (x, y))
                  for x in (4, 14) for y in (4, 14)),
    "folder": (((3, 6), (9, 6), (12, 9), (21, 9), (21, 19), (3, 19), (3, 6)),),
    "flow": (((5, 4), (5, 20)), ((5, 9), (13, 9), (13, 5), (19, 5), (19, 11), (13, 11), (13, 9)),
             ((5, 16), (14, 16), (14, 14), (20, 14), (20, 20), (14, 20), (14, 16))),
    "memory": (((7, 4), (17, 4), (20, 7), (20, 17), (17, 20), (7, 20), (4, 17), (4, 7), (7, 4)),
               ((9, 9), (15, 9), (15, 15), (9, 15), (9, 9)), ((12, 1), (12, 4)), ((12, 20), (12, 23))),
    "bell": (((5, 16), (7, 14), (7, 8), (10, 5), (14, 5), (17, 8), (17, 14), (19, 16), (5, 16)), ((10, 19), (12, 21), (14, 19))),
    "key": (((10, 14), (4, 20), (4, 16), (8, 12)), ((4, 20), (8, 20), (8, 17))),
    "remote": (((7, 3), (17, 3), (17, 21), (7, 21), (7, 3)), ((11, 18), (13, 18))),
    "mic": (((7, 10), (7, 13), (9, 16), (15, 16), (17, 13), (17, 10)), ((12, 16), (12, 21)), ((8, 21), (16, 21))),
    "shot": (((9, 4), (4, 4), (4, 9)), ((15, 4), (20, 4), (20, 9)),
             ((4, 15), (4, 20), (9, 20)), ((20, 15), (20, 20), (15, 20))),
    "restart": (((18, 3), (20, 7), (16, 8)),),
    "pause": (((9, 5), (9, 19)), ((15, 5), (15, 19))),
    "play": (((8, 5), (19, 12), (8, 19), (8, 5)),),
    "stop": (((6, 6), (18, 6), (18, 18), (6, 18), (6, 6)),),
    "expand": (((9, 4), (4, 4), (4, 9)), ((15, 4), (20, 4), (20, 9)),
               ((4, 15), (4, 20), (9, 20)), ((20, 15), (20, 20), (15, 20))),
    "close": (((6, 6), (18, 18)), ((18, 6), (6, 18))),
    "down": (((5, 13), (19, 13)),),
    "square": (((6, 6), (18, 6), (18, 18), (6, 18), (6, 6)),),
}


def draw_icon(p, name, rect, colour=CYAN):
    p.save()
    p.translate(rect.x(), rect.y())
    p.scale(rect.width() / 24, rect.height() / 24)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setPen(stroke(colour, 1.55))
    p.setBrush(Qt.BrushStyle.NoBrush)
    for line in _ICON_LINES.get(name, ()):
        p.drawPolyline(QPolygonF([QPointF(x, y) for x, y in line]))
    if name == "mic":
        p.drawRoundedRect(QRectF(9, 3, 6, 11), 3, 3)
    elif name == "reactor":
        p.drawEllipse(QRectF(3, 3, 18, 18))
        p.drawEllipse(QRectF(8, 8, 8, 8))
        for start in (15, 135, 255):
            p.drawArc(QRectF(1, 1, 22, 22), start * 16, 65 * 16)
    elif name == "key":
        p.drawEllipse(QRectF(9, 3, 11, 11))
        p.drawPoint(QPointF(16, 7))
    elif name in {"search", "globe", "settings", "power", "restart"}:
        if name == "search":
            p.drawEllipse(QRectF(3, 3, 12, 12))
            p.drawLine(QPointF(13, 13), QPointF(21, 21))
        elif name == "globe":
            p.drawEllipse(QRectF(3, 3, 18, 18))
            p.drawEllipse(QRectF(8, 3, 8, 18))
            p.drawLine(QPointF(3, 12), QPointF(21, 12))
        elif name == "settings":
            p.drawEllipse(QRectF(8, 8, 8, 8))
            for index in range(8):
                angle = index * pi / 4
                p.drawLine(QPointF(12 + cos(angle) * 8, 12 + sin(angle) * 8),
                           QPointF(12 + cos(angle) * 10, 12 + sin(angle) * 10))
        else:
            p.drawArc(QRectF(4, 4, 16, 16), 122 * 16, 295 * 16)
            if name == "power":
                p.drawLine(QPointF(12, 2), QPointF(12, 12))
    p.restore()


@lru_cache(maxsize=160)
def icon(name, colour=CYAN):
    pixmap = QPixmap(48, 48)
    pixmap.fill(Qt.GlobalColor.transparent)
    p = QPainter(pixmap)
    draw_icon(p, name, QRectF(2, 2, 44, 44), colour)
    p.end()
    return QIcon(pixmap)


@lru_cache(maxsize=60)
def nav_icon(name, colour=CYAN):
    """Rasterize scale-independent sidebar line artwork once at high density."""
    from PyQt6.QtCore import QByteArray
    from PyQt6.QtSvg import QSvgRenderer
    lines = _ICON_LINES.get(name, ())
    if not lines:
        return icon(name, colour)
    extras = {
        "mic": '<rect x="9" y="3" width="6" height="11" rx="3"/>',
        "key": '<circle cx="14.5" cy="8.5" r="5.5"/>',
    }
    shape = "".join(
        '<polyline points="' + " ".join(f"{x},{y}" for x, y in line) + '"/>' for line in lines
    )
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" '
           f'stroke="{colour}" stroke-width="1.65" stroke-linecap="round" stroke-linejoin="round">'
           + shape + extras.get(name, "") + "</svg>")
    graphic = QSvgRenderer(QByteArray(svg.encode()))
    pixmap = QPixmap(72, 72)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    graphic.render(painter)
    painter.end()
    return QIcon(pixmap)


def _circle(radius):
    return QRectF(-radius, -radius, radius * 2, radius * 2)


def _arc(p, radius, start, angle, colour, width=1.0):
    p.setPen(stroke(colour, width))
    p.drawArc(_circle(radius), round(start * 16), round(angle * 16))


def _point(radius, angle):
    rad = radians(angle)
    return QPointF(cos(rad) * radius, -sin(rad) * radius)


def _segment(inner, outer, start, length):
    outside = [_point(outer, start + length * part / 7) for part in range(8)]
    inside = [_point(inner, start + length * part / 7) for part in reversed(range(8))]
    return QPolygonF(outside + inside)


def reactor_geometry(width, height):
    radius = min(width * .465, height * .365)
    center_y = height * .433
    microphone_y = center_y + radius * 1.225
    return radius, center_y, microphone_y


def paint_core_emblem(p, shape, light, heartbeat=0):
    p.setBrush(Qt.BrushStyle.NoBrush)
    if shape == "lens":
        for index in range(3):
            p.save()
            p.rotate(60 * index)
            p.setPen(stroke(tint(light, 215 - index * 24), 2))
            p.drawEllipse(QRectF(-62, -25, 124, 50))
            p.restore()
        p.setPen(stroke("#F4F1FF", 2))
        p.setBrush(tint(light, 127 + heartbeat))
        p.drawEllipse(_circle(13))
        return

    points = 3 if shape == "triangle" else 6
    start = -90 if shape == "triangle" else 30
    for radius, opacity, weight in ((75, 68, 10), (73, 225, 2.5), (58, 230, 3)):
        polygon = QPolygonF([_point(radius, start + (360 / points) * i) for i in range(points)])
        fill = QLinearGradient(0, -radius, 0, radius)
        fill.setColorAt(0, tint(light, 62))
        fill.setColorAt(.45, tint(light, 170 + heartbeat))
        fill.setColorAt(1, tint(light, 22))
        p.setBrush(fill if radius == 58 else Qt.BrushStyle.NoBrush)
        p.setPen(stroke(tint(light, opacity), weight))
        p.drawPolygon(polygon)
    p.setBrush(tint("#F2FAFF", 218))
    p.setPen(stroke(tint(light, 202), 1.1))
    p.drawPolygon(QPolygonF([_point(35, start + (360 / points) * i) for i in range(points)]))


def paint_reactor(p, width, height, state, phase, audio, name, accent=CYAN, frame=None, particles=12, *, core="text"):
    """Paint the instrument at a normalized scale, including a live waveform."""
    state = state if state in STATE_COLOURS else "READY"
    active = accent if state in {"READY", "LISTENING", "INITIALISING"} else STATE_COLOURS[state]
    audio = max(0.0, min(1.0, audio))
    r, center_y, _ = reactor_geometry(width, height)
    if r <= 4:
        return
    paused = state in {"MUTED", "PAUSED"}
    phase = 0.0 if paused else phase
    p.save()
    p.translate(width / 2, center_y)
    p.scale(r / 200, r / 200)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)

    haze = QRadialGradient(QPointF(), 207)
    haze.setColorAt(0, QColor(5, 14, 26, 248))
    haze.setColorAt(.65, QColor(4, 15, 26, 230))
    haze.setColorAt(.85, tint(active, 30 + audio * 26))
    haze.setColorAt(1, tint(active, 0))
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(haze)
    p.drawEllipse(_circle(207))
    p.setBrush(Qt.BrushStyle.NoBrush)

    # Fine drafting marks stay fixed while the telemetry rings counter-rotate.
    _arc(p, 196, 0, 360, "#153444", .75)
    _arc(p, 186, 0, 360, "#14384c", .65)
    _arc(p, 174, 0, 360, "#235064", .9)
    for i in range(96):
        angle = i * 3.75
        p.setPen(stroke(tint(active, 145 if i % 8 == 0 else 52), 1.1 if i % 8 == 0 else .65))
        p.drawLine(_point(192 if i % 8 == 0 else 187, angle), _point(181, angle))
    for start in (12, 103, 195, 283):
        _arc(p, 198, start + phase * 9, 52, tint(active, 58), 4)
        _arc(p, 198, start + phase * 9, 52, tint(active, 175), 1.35)
    for start in (62, 237):
        _arc(p, 181, start - phase * 14, 42, tint(active, 225), 3.2)
        _arc(p, 185, start - phase * 14, 48, tint(active, 110), .9)

    beam_angle = (phase * 49 + 30) % 360
    for index in range(12):
        _arc(p, 176, beam_angle - index * 2.3, 3.4, tint(active, 56 - index * 4), 9)
    p.setPen(stroke(tint(active, 94), .85))
    p.drawLine(_point(108, beam_angle), _point(200, beam_angle))
    for i in range(particles):
        radius = 170 + (i * 13) % 29
        dot = _point(radius, i * 137.5 - phase * (8 + i % 5))
        p.setPen(stroke(tint(active, 54 + 47 * sin(i + phase * 2)), 1.7))
        p.drawPoint(dot)
    if state in {"THINKING", "PROCESSING", "EXECUTING", "LISTENING"}:
        radius = 175 + 14 * ((phase * .85) % 1) if state == "LISTENING" else 100
        _arc(p, radius, -phase * 74, 82, tint(active, 145 + audio * 46), 2.6)

    # Steel rings give the light bars physical depth.
    metal = QLinearGradient(QPointF(-130, -150), QPointF(125, 145))
    for at, color in ((0, "#2b6c83"), (.19, "#122b40"), (.45, "#4d8499"),
                      (.61, "#030b14"), (.81, "#112d3f"), (1, "#4199ae")):
        metal.setColorAt(at, QColor(color))
    for radius, weight in ((163, 12), (143, 13), (119, 7), (104, 6)):
        p.setPen(QPen(metal, weight))
        p.drawEllipse(_circle(radius))
    for radius in (170, 157, 150, 135, 128, 113, 98):
        _arc(p, radius, 0, 360, "#246782" if radius % 2 else "#203a54", 1)

    heartbeat = (.5 + .5 * sin(phase * (3.5 if state == "THINKING" else 2.1))) * 24
    for start in (350, 80, 172, 260):
        hot = active if state in {"PAUSED", "MUTED", "ERROR"} else RED
        _arc(p, 154, start, 27, tint(hot, 46), 8)
        _arc(p, 154, start, 27, tint(hot, 190 + heartbeat / 2), 2.2)
    p.setPen(Qt.PenStyle.NoPen)
    offset = phase * (2 if state in {"READY", "LISTENING"} else 4.5)
    for i in range(12):
        start = i * 30 + offset
        shell = QLinearGradient(_point(105, start), _point(169, start + 22))
        shell.setColorAt(0, QColor("#051322"))
        shell.setColorAt(.58, QColor("#285169"))
        shell.setColorAt(.79, QColor("#12394e"))
        shell.setColorAt(1, QColor("#050e19"))
        p.setBrush(shell)
        p.drawPolygon(_segment(108, 148, start, 25))
        beam = QLinearGradient(_point(113, start + 13), _point(143, start + 13))
        beam.setColorAt(0, QColor("#102a3e"))
        beam.setColorAt(.43, tint(active, 180 + heartbeat + 39 * audio))
        beam.setColorAt(.62, QColor("#b5f1ff") if not paused else QColor(active))
        beam.setColorAt(1, tint(active, 115))
        p.setBrush(beam)
        p.drawPolygon(_segment(116, 140, start + 2.5, 20))
        p.setBrush(Qt.BrushStyle.NoBrush)
        _arc(p, 144, start + 5, 16, "#427c94", 1.2)
        _arc(p, 114, start + 3, 19, tint(active, 150), .8)
        p.setPen(Qt.PenStyle.NoPen)

    glass = QRadialGradient(QPointF(-14, -36), 139)
    glass.setColorAt(0, tint(active, 135))
    glass.setColorAt(.49, QColor("#0a2334"))
    glass.setColorAt(.83, QColor("#050e1a"))
    glass.setColorAt(1, QColor("#020912"))
    p.setBrush(glass)
    p.drawEllipse(_circle(97))
    p.setBrush(Qt.BrushStyle.NoBrush)
    _arc(p, 97, 0, 360, "#26637e", 1.4)
    _arc(p, 89, 0, 360, "#0e354b", .8)
    _arc(p, 81, 24 - phase * 21, 80, tint(active, 150), 1.0)
    _arc(p, 84, 204 - phase * 21, 80, tint(active, 100), .7)
    for x in (-67, 67):
        p.setPen(stroke("#1e465c", .8))
        p.drawLine(QPointF(x, -7), QPointF(x, 8))

    center_label = (name or "JARVIS").strip().upper()[:17]
    if core == "text":
        center_font = font(29 if len(center_label) <= 8 else 18, True)
        center_font.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 2)
        p.setFont(center_font)
        p.setPen(tint(active, 120))
        p.drawText(QRectF(-98, -25, 196, 49), Qt.AlignmentFlag.AlignCenter, center_label)
        p.setPen(QColor("#e7f9ff"))
        p.drawText(QRectF(-98, -27, 196, 49), Qt.AlignmentFlag.AlignCenter, center_label)
        p.setFont(font(9.3, True, "Consolas"))
        p.setPen(QColor(active))
        p.drawText(QRectF(-86, 23, 172, 20), Qt.AlignmentFlag.AlignCenter, "AI  ·  " + state)
    else:
        paint_core_emblem(p, core, active, heartbeat)
        p.setFont(font(23 if len(center_label) <= 10 else 15, True))
        p.setPen(QColor("#F0F8FF"))
        p.drawText(QRectF(-112, 176, 224, 43), Qt.AlignmentFlag.AlignCenter, center_label)

    # Separate waveform wings use the same actual amplitude as the reactor.
    y = 245
    for side in (-1, 1):
        for bar in range(20):
            distance = 43 + bar * 6.9
            envelope = sin(pi * (bar + 1) / 21)
            swing = abs(sin(bar * .84 - phase * 6.0)) if not paused else 0
            if frame:
                _, waveform, bands = frame
                peak = 1.6 + envelope * (abs(waveform[bar % len(waveform)]) * 36 + bands[bar % len(bands)] * 25)
            else:
                peak = 1.7 + envelope * (swing * 4 + audio * 18)
            p.setPen(stroke(tint(active, 115 + 125 * envelope), 1.3 if bar > 14 else 2.2))
            p.drawLine(QPointF(side * distance, y - peak), QPointF(side * distance, y + peak))
    for radius, alpha in ((37, 35), (33, 150), (30, 75)):
        p.setPen(stroke(tint(active, alpha + audio * 75), 1.3))
        p.drawEllipse(QRectF(-radius, y - radius, radius * 2, radius * 2))
    if frame and frame[0] > .012:
        _, _, bands = frame
        for index, strength in enumerate(bands):
            theta = 2 * pi * index / len(bands)
            x, dy = cos(theta), sin(theta)
            outer = 39 + 7 * strength
            p.setPen(stroke(tint(active, 96 + strength * 150), 1.25))
            p.drawLine(QPointF(x * 37, y + dy * 37), QPointF(x * outer, y + dy * outer))
    p.restore()
