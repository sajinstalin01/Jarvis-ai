"""Graphical OpenWeather forecast and on-demand spoken briefing."""
from itertools import groupby

from PyQt6.QtCore import QLineF, QPointF, QRectF, Qt
from PyQt6.QtGui import QColor, QLinearGradient, QPainter, QPainterPath, QPen
from PyQt6.QtWidgets import QDialog, QGridLayout, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget


def text_label(value=""):
    label = QLabel(value)
    label.setTextFormat(Qt.TextFormat.PlainText)
    label.setWordWrap(True)
    return label


class TemperatureGraph(QWidget):
    def __init__(self):
        super().__init__()
        self.setMinimumHeight(158)
        self.points = ()

    def set_forecast(self, points):
        self.points = tuple(points[:8])
        self.setAccessibleName("24-hour forecast: " + ", ".join(
            f"{point.time:%H:%M}, {point.temperature:.0f} degrees Celsius" for point in self.points))
        self.setToolTip("\n".join(f"{p.time:%a %H:%M} · {p.temperature:.0f} °C" for p in self.points))
        self.update()

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(QColor("#B0D3E5"))
        if not self.points:
            painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, "Forecast graph unavailable")
            return
        area = QRectF(self.rect()).adjusted(47, 14, -33, -26)
        low = min(p.temperature for p in self.points) - 1
        high = max(p.temperature for p in self.points) + 1
        total = max(1.0, (self.points[-1].time - self.points[0].time).total_seconds())
        chart_points = [
            QPointF(area.left() + (point.time - self.points[0].time).total_seconds() / total * area.width(),
                    area.bottom() - (point.temperature - low) / (high - low) * area.height())
            for point in self.points
        ]
        for fraction in (0, .5, 1):
            y = area.bottom() - fraction * area.height()
            painter.setPen(QColor("#284B61"))
            painter.drawLine(QLineF(area.left(), y, area.right(), y))
            painter.setPen(QColor("#B0D3E5"))
            painter.drawText(QRectF(0, y - 10, 42, 21), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight,
                             f"{low + fraction * (high - low):.0f}°")
        line = QPainterPath(chart_points[0])
        for point in chart_points[1:]:
            line.lineTo(point)
        fill = QPainterPath(line)
        fill.lineTo(chart_points[-1].x(), area.bottom())
        fill.lineTo(chart_points[0].x(), area.bottom())
        fill.closeSubpath()
        gradient = QLinearGradient(0, area.top(), 0, area.bottom())
        gradient.setColorAt(0, QColor(27, 219, 249, 110))
        gradient.setColorAt(1, QColor(27, 219, 249, 5))
        painter.fillPath(fill, gradient)
        painter.setPen(QPen(QColor("#70EEFF"), 2.4))
        painter.drawPath(line)
        painter.setBrush(QColor("#DDFBFF"))
        for idx, (forecast, point) in enumerate(zip(self.points, chart_points)):
            painter.setPen(Qt.PenStyle.NoPen)
            painter.drawEllipse(point, 3, 3)
            if idx % 2 == 0 or idx == len(chart_points) - 1:
                painter.setPen(QColor("#C6E4F2"))
                painter.drawText(QRectF(point.x() - 27, area.bottom() + 5, 54, 18),
                                 Qt.AlignmentFlag.AlignCenter, format(forecast.time, "%H:%M"))


class WeatherForecastDialog(QDialog):
    def __init__(self, parent, speak, settings, keys):
        super().__init__(parent)
        self.setWindowTitle("OpenWeather forecast")
        self.setMinimumWidth(460)
        self.resize(535, 415)
        self._report = None
        self._speak = speak
        self._current = text_label()
        headline = self._current.font()
        headline.setPointSize(16)
        headline.setBold(True)
        self._current.setFont(headline)
        self._details = text_label()
        self._status = text_label()
        self._graph = TemperatureGraph()
        self._days = [text_label() for _ in range(5)]
        days = QGridLayout()
        for index, cell in enumerate(self._days):
            days.setColumnStretch(index, 1)
            days.addWidget(cell, 0, index)
        buttons = QHBoxLayout()
        self._broadcast = QPushButton("Read aloud")
        self._broadcast.clicked.connect(self._read)
        buttons.addWidget(self._broadcast)
        for title, callback in (("Weather settings", settings), ("API keys", keys), ("Close", self.close)):
            control = QPushButton(title)
            control.clicked.connect(callback)
            buttons.addWidget(control)
        layout = QVBoxLayout(self)
        layout.addWidget(self._current)
        layout.addWidget(self._details)
        layout.addWidget(text_label("Next 24 hours · local time at the forecast location"))
        layout.addWidget(self._graph, 1)
        layout.addLayout(days)
        layout.addWidget(self._status)
        layout.addWidget(text_label("Weather data provided by OpenWeather"))
        layout.addLayout(buttons)

    def set_report(self, report, status):
        self._report = report
        self._broadcast.setEnabled(bool(report and self._speak))
        self._graph.set_forecast(report.forecast if report else ())
        for cell in self._days:
            cell.clear()
        if not report:
            self._current.setText("Weather unavailable")
            self._details.clear()
            self._status.setText(status)
            return
        self._current.setText(f"{report.city} · {report.temperature:.0f} °C")
        details = [report.condition]
        for caption, value, suffix in (("Feels like", report.feels_like, " °C"), ("Humidity", report.humidity, "%"),
                                       ("Wind", report.wind_kmh, " km/h")):
            if value is not None:
                details.append(f"{caption} {value:.0f}{suffix}")
        self._details.setText(" · ".join(details))
        self._status.setText(" · ".join(filter(None, (f"Observed {report.observed:%a %H:%M}", status, report.forecast_error))))
        for cell, (day, group) in zip(self._days, groupby(report.forecast, key=lambda item: item.time.date())):
            readings = list(group)
            rain = [point.rain for point in readings if point.rain is not None]
            cell.setText(f"{day:%a %d}\n{min(p.low for p in readings):.0f}° / {max(p.high for p in readings):.0f}°"
                         + (f"\nRain {max(rain):.0%}" if rain else ""))

    def _read(self):
        if self._speak and self._report:
            self._speak(self._report.broadcast())
