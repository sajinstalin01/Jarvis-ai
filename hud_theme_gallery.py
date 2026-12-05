"""Picture previews for themes that can be applied directly from Settings."""
from functools import lru_cache

from PyQt6.QtCore import QRectF, QSize, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QIcon, QPainter, QPixmap
from PyQt6.QtWidgets import QDialog, QGridLayout, QLabel, QScrollArea, QSizePolicy, QToolButton, QVBoxLayout, QWidget

from hud_graphics import chamfer, paint_core_emblem, stroke, tint
from hud_themes import THEMES


@lru_cache(maxsize=32)
def _preview(assets, theme, colours):
    accent, backdrop = colours
    size = QSize(432, 234)
    image = QPixmap(size)
    image.fill(QColor(backdrop))
    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
    artwork = QPixmap(str(assets / theme.artwork)) if theme.artwork else QPixmap()
    if not artwork.isNull():
        artwork = artwork.scaled(size, Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                                 Qt.TransformationMode.SmoothTransformation)
        painter.drawPixmap((size.width() - artwork.width()) // 2, (size.height() - artwork.height()) // 2, artwork)
    painter.fillRect(image.rect(), tint(backdrop, 44))
    outer = QRectF(28, 32, 376, 170)
    layout = theme.layout
    top = layout.navigation == "top"
    nav = QRectF(outer.left(), outer.top(), outer.width(), 21) if top else QRectF(
        outer.left() if layout.navigation == "left" else outer.right() - 43, outer.top(), 43, outer.height(),
    )
    body = outer.adjusted(0 if top or layout.navigation == "right" else 51,
                          31 if top else 0, -51 if layout.navigation == "right" else 0, 0)
    painter.setPen(stroke(tint(accent, 180), 1.1))
    painter.setBrush(tint(theme.surface, 178))
    painter.drawPath(chamfer(nav, theme.corner))
    dock_y = body.top() if layout.dock_on_top else body.bottom() - 8
    painter.drawPath(chamfer(QRectF(body.x(), dock_y, body.width(), 8), 3))
    body = body.adjusted(0, 14 if layout.dock_on_top else 0, 0, 0 if layout.dock_on_top else -14)
    x = body.x()
    side_roles = iter((layout.left, layout.right))
    for index in range(3):
        reactor = index == layout.reactor_column
        width = body.width() * (.48 if reactor else .26)
        cell = QRectF(x + 4, body.y(), width - 8, body.height())
        if reactor:
            if layout.below_reactor:
                painter.drawPath(chamfer(QRectF(cell.x(), cell.bottom() - 26, cell.width(), 26), 6))
                cell = cell.adjusted(0, 0, 0, -30)
            center = cell.center()
            radius = min(cell.width(), cell.height()) * .34
            painter.setBrush(tint(backdrop, 85))
            painter.setPen(stroke(tint(accent, 55), 7))
            painter.drawEllipse(center, radius, radius)
            painter.setPen(stroke(tint(accent, 210), 1.8))
            painter.drawEllipse(center, radius, radius)
            painter.drawEllipse(center, radius * .74, radius * .74)
            if theme.core == "text":
                painter.setPen(stroke("#E8FAFF", 3))
                painter.drawEllipse(center, radius * .19, radius * .19)
            else:
                painter.save()
                painter.translate(center)
                painter.scale(radius / 125, radius / 125)
                paint_core_emblem(painter, theme.core, accent)
                painter.restore()
        else:
            painter.setBrush(tint(theme.surface, 194))
            painter.setPen(stroke(tint(accent, 137), 1.2))
            roles = next(side_roles)
            row_height = cell.height() / len(roles)
            for row in range(len(roles)):
                box = QRectF(cell.x(), cell.y() + row * row_height, cell.width(), row_height - 4)
                painter.drawPath(chamfer(box, min(12, theme.corner)))
        x += width
    painter.end()
    image.setDevicePixelRatio(2)
    return QIcon(image)


class ThemeGallery(QDialog):
    theme_selected = pyqtSignal(str)

    def __init__(self, assets, preferences, parent=None):
        super().__init__(parent)
        self.setWindowTitle("JARVIS Theme Collection")
        self.resize(790, 600)
        self.setMinimumWidth(530)
        self.setStyleSheet("""
            QDialog, QWidget#themeCards { background:#08121d; color:#edf6ff; }
            QScrollArea { border:0; background:transparent; }
            QToolButton {
                background:#101f2e; color:#f2f8ff; border:1px solid #344f64;
                border-radius:8px; padding:9px; font-size:14px; font-weight:600;
            }
            QToolButton:hover, QToolButton:focus { background:#193247; border-color:#82d9f6; }
            QToolButton[active="true"] { background:#142b3a; border:2px solid #45d6ff; }
            QLabel { color:#c4d8e8; }
        """)
        layout = QVBoxLayout(self)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        content = QWidget()
        content.setObjectName("themeCards")
        cards = QGridLayout(content)
        cards.setSpacing(12)
        for index, (key, theme) in enumerate(THEMES.items()):
            colours = (preferences.accent, preferences.background) if key == "custom" else (theme.accent, theme.background)
            button = QToolButton()
            button.setProperty("active", key == preferences.theme)
            button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextUnderIcon)
            button.setText(theme.name)
            button.setAccessibleName(f"{theme.name} (current)" if key == preferences.theme else theme.name)
            button.setIcon(_preview(assets, theme, colours))
            button.setIconSize(QSize(196, 107))
            button.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            button.setMinimumHeight(150)
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
            button.clicked.connect(lambda _, selected=key: self.theme_selected.emit(selected))
            cards.addWidget(button, index // 3, index % 3)
        scroll.setWidget(content)
        layout.addWidget(scroll)
        self.status = QLabel()
        self.status.setWordWrap(True)
        layout.addWidget(self.status)
