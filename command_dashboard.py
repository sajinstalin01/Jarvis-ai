"""Layout and interaction for the JARVIS command dashboard."""
from dataclasses import replace
from datetime import datetime
from hashlib import sha256
from sqlite3 import DatabaseError, OperationalError
from threading import Thread
from time import monotonic
from pathlib import Path
import os
import platform
import re

from PyQt6.QtCore import QEvent, QEasingCurve, QRect, QRectF, QSize, Qt, QTimer, QVariantAnimation, pyqtSignal
from PyQt6.QtGui import QColor, QIcon, QLinearGradient, QPainter, QPixmap
from PyQt6.QtWidgets import (
    QBoxLayout, QFileDialog, QGridLayout, QHBoxLayout, QInputDialog, QLabel, QListWidget, QMenu, QMessageBox,
    QProgressBar, QPushButton, QScrollArea,
    QSizeGrip, QSizePolicy, QStackedWidget, QTabWidget, QToolButton, QVBoxLayout, QWidget,
)

from hud_graphics import (
    CYAN, RED, SOFT, TEXT, Panel, Gauge, TelemetryGraph, STATE_COLOURS, STATE_TEXT,
    font, icon, nav_icon, paint_core_emblem, reactor_geometry, style_panels,
)
from hud_effects import BootOverlay, Hologram, HudClock, Scenery, WaveStrip, fade
from hud_preferences import HudPreferences, HudSettings, WEATHER_PROVIDERS
from hud_themes import THEMES
from hud_theme_gallery import ThemeGallery
from core.api_key_manager import get_api_keys
from hud_services import check_connections, local_greeting, provider_details
from hud_weather import WeatherForecastDialog
from openweather import WeatherError, fetch_weather
from weather_api import fetch_weather as fetch_weatherapi
from pc_library import DriveBrowser, InstalledAppsBrowser


_NAV = (
    ("home", "Dashboard", "home"), ("chat", "AI Chat", "chat"), ("voice", "Voice Mode", "mic"),
    ("pc", "PC Control", "pc"), ("monitor", "System Monitor", "pulse"), ("tools", "Apps & Tools", "grid"),
    ("files", "File Manager", "folder"), ("automation", "Automation", "flow"),
    ("reminders", "Reminders", "bell"), ("memory", "Memory Brain", "memory"),
    ("keys", "API Management", "key"), ("settings", "Settings", "settings"), ("about", "About", "pulse"),
)


def label(text, size=10, colour=TEXT, bold=False):
    widget = QLabel(text)
    widget.setTextFormat(Qt.TextFormat.PlainText)
    widget.setFont(font(size, bold))
    widget.setStyleSheet(f"background:transparent; border:0; color:{colour};")
    return widget


def button(text, symbol, callback, *, tone="standard", compact=False):
    widget = QPushButton(text.replace('&', '&&'))
    widget.setProperty("hudTone", tone)
    widget.setCursor(Qt.CursorShape.PointingHandCursor)
    widget.setFont(font(9.5, tone in {"nav", "accent"}))
    widget.setIcon(icon(symbol, RED if tone == "danger" else "#9ae4fa"))
    widget.setIconSize(QSize(17, 17))
    widget.setMinimumHeight(31 if compact else 35)
    widget.clicked.connect(callback)
    return widget


def panel(title, symbol, *, emphasis=False, action=None):
    frame = Panel(emphasis=emphasis)
    box = QVBoxLayout(frame)
    box.setContentsMargins(15, 11, 15, 13)
    box.setSpacing(9)
    header = QHBoxLayout()
    glyph = label("")
    glyph.setPixmap(icon(symbol).pixmap(18, 18))
    header.addWidget(glyph)
    header.addWidget(label(title, 11, bold=True), 1)
    if action:
        header.addWidget(action)
    box.addLayout(header)
    return frame, box


class TitlePanel(Panel):
    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            handle = self.window().windowHandle()
            if handle and handle.startSystemMove():
                event.accept()
                return
        super().mousePressEvent(event)

    def mouseDoubleClickEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            win = self.window()
            win.showNormal() if win.isMaximized() else win.showMaximized()
            event.accept()
            return
        super().mouseDoubleClickEvent(event)


class CommandDashboard(QWidget):
    connection_results = pyqtSignal(object)
    weather_results = pyqtSignal(object, object, str)
    installed_apps = pyqtSignal(object)

    _ACTIONS = (
        ("apps", "Apps", "Open application", "grid", ""),
        ("web", "Web", "Open website", "globe", ""),
        ("files", "Files", "Find files", "search", ""),
        ("screenshot", "Capture", "Take screenshot", "shot", "pc screenshot"),
        ("record", "Record", "Screen recording", "shot", ""),
        ("display", "Settings", "Display settings", "settings", "pc settings display"),
        ("shutdown", "Power", "Shut down", "power", "pc power shutdown"),
        ("restart", "Restart", "Restart PC", "restart", "pc power restart"),
        ("explorer", "Explorer", "Open File Explorer", "folder", "open explorer"),
        ("taskmgr", "Tasks", "Open Task Manager", "pulse", "open task manager"),
        ("terminal", "Console", "Open Terminal", "pc", "open windows terminal"),
        ("calc", "Calc", "Open Calculator", "grid", "open calculator"),
        ("clipboard", "Clipboard", "Show clipboard", "folder", ""),
        ("volume", "Volume", "Adjust speaker volume", "pulse", ""),
        ("brightness", "Dimmer", "Adjust brightness", "settings", ""),
        ("lock", "Lock", "Lock computer", "key", "pc power lock"),
        ("sleep", "Sleep", "Sleep", "power", "pc power sleep"),
    )
    _DOCK = (
        ("explorer", "File Explorer", "folder", "open explorer", "explorer.exe"),
        ("edge", "Microsoft Edge", "globe", "open edge", "msedge.exe"),
        ("chrome", "Google Chrome", "globe", "open chrome", "chrome.exe"),
        ("code", "Visual Studio Code", "pc", "open vscode", "code.exe"),
        ("youtube", "YouTube", "play", "open youtube", ""),
        ("telegram", "Telegram", "chat", "open telegram", "telegram.exe"),
        ("whatsapp", "WhatsApp", "chat", "open whatsapp", "whatsapp.exe"),
        ("settings", "Windows Settings", "settings", "pc settings display", "systemsettings.exe"),
        ("remote", "Remote Access", "remote", "", ""),
        ("briefing", "Briefing", "bell", "briefing", ""),
    )


    def __init__(self, window, backdrop: Path):
        super().__init__(window)
        self.window_owner = window
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent)
        self.preferences = HudPreferences.load()
        self._theme = THEMES[self.preferences.theme]
        self._theme_gallery = None
        self._layout_key = None
        self._workspace_grids = {}
        self._workspace_columns = 2
        self.assets = backdrop.parent
        self._scenery = Scenery(self.assets)
        self._phase = 0.0
        self._decor_dt = 0.0
        self._boot = None
        self._rail_collapsed = False
        self._provider_rows = {}
        self._provider_busy = False
        self._provider_last = 0.0
        self._weather_key = None
        self._weather_pending = False
        self._weather_report = None
        self._weather_status = ""
        self._weather_stamp = None
        self._forecast_dialog = None
        self._event_lines = {}
        self._discovered = set()
        self._dock_running = ()
        self._last_metrics = {}
        self._clock = HudClock(window)
        self._clock.frame.connect(self._animate)
        self.connection_results.connect(self._apply_connection_results)
        self.weather_results.connect(self._apply_weather)
        self._weather_timer = QTimer(self)
        self._weather_timer.timeout.connect(self.refresh_weather)
        self._weather_timer.start(60_000)
        self.installed_apps.connect(self._apply_installed)
        self._backdrop = QPixmap()
        self._backdrop_scaled = QPixmap()
        self._backdrop_key = None
        self._buttons = {}
        self._state = "INITIALISING"
        self._current_page = "home"
        self._root = QVBoxLayout(self)
        self._root.setContentsMargins(12, 10, 12, 9)
        self._root.setSpacing(10)
        self._visual_css = """
            QPushButton[hudTone] {
                background: rgba(5, 25, 37, 218); color: #e0f4ff;
                border: 1px solid #28647d; border-radius: 6px; padding: 3px 8px; text-align: center;
            }
            QPushButton[hudTone]:hover { background: #123947; border-color: #52d9f3; }
            QPushButton[hudTone]:pressed { background: #1b5068; }
            QPushButton[hudTone]:focus, QToolButton[quickTile]:focus { border: 2px solid #75e9ff; }
            QPushButton[hudTone="accent"] { background: #0a344b; color: #ddfbff; border-color: #2da0be; }
            QPushButton[hudTone="danger"] { background: #29141e; border-color: #a43e53; }
            QPushButton[hudTone="danger"]:hover { background: #482139; border-color: #ff6079; }
            QPushButton[hudTone="nav"] {
                background: rgba(3, 16, 24, 200); color: #c3dcea; border-color: #173647;
                text-align: left; padding-left: 9px;
            }
            QPushButton[hudTone="nav"]:hover { border-color: #409abd; color: white; }
            QPushButton[hudTone="nav"]:checked {
                color: #f1fcff; background: qlineargradient(x1:0,y1:0,x2:1,y2:0,
                stop:0 #124f68,stop:1 #0a2639); border-color: #44c3e3;
            }
            QToolButton[quickTile] {
                background: rgba(6, 32, 46, 220); border: 1px solid #235b75;
                border-radius: 7px; color: #d1ecfa;
            }
            QToolButton[quickTile]:hover { background: #104157; border-color: #4ad9f7; }
            QToolButton[quickTile][critical="true"] { background: #221720; border-color: #603244; }
            QToolButton[quickTile][critical="true"]:hover { background: #461b2b; border-color: #ed5972; }
        """

    def populate(self, stage, chat, composer):
        self._root.addWidget(self._build_header())
        self._body = QGridLayout()
        self._body.setSpacing(11)
        self._rail = self._build_rail()
        self._stack = QStackedWidget()
        self._stack.setMinimumWidth(0)
        self._pages = {"home": self._build_home(stage), "chat": chat}
        for page in self._pages.values():
            self._stack.addWidget(page)
        self._root.addLayout(self._body, 1)
        self._dock = self._build_dock(composer)
        self._root.addWidget(self._dock)
        self.apply_preferences(self.preferences)
        self.go("home")
        self.refresh()
        timer = QTimer(self)
        timer.timeout.connect(self.refresh)
        timer.start(6000)

    def paintEvent(self, event):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(self.preferences.colours[1]))
        show_art = not self._backdrop.isNull() and (
            not self._theme.artwork_has_holograms or (self.preferences.earth and self.preferences.helmet)
        )
        if show_art:
            key = (self.size(), self.devicePixelRatioF())
            if key != self._backdrop_key:
                size, dpr = key
                self._backdrop_scaled = self._backdrop.scaled(
                    size * dpr, Qt.AspectRatioMode.KeepAspectRatioByExpanding, Qt.TransformationMode.SmoothTransformation,
                )
                self._backdrop_scaled.setDevicePixelRatio(dpr)
                self._backdrop_key = key
            natural_size = self._backdrop_scaled.deviceIndependentSize()
            x = round((self.width() - natural_size.width()) / 2)
            y = round((self.height() - natural_size.height()) / 2)
            p.drawPixmap(x, y, self._backdrop_scaled)
            shade = QLinearGradient(0, 0, 0, self.height())
            shade.setColorAt(0, QColor(2, 7, 13, 118))
            shade.setColorAt(.30, QColor(2, 8, 13, 28))
            shade.setColorAt(.80, QColor(2, 8, 13, 12))
            shade.setColorAt(1, QColor(2, 8, 13, 82))
            p.fillRect(self.rect(), shade)
        if self._current_page == "home":
            self._scenery.paint(p, self.rect(), self.preferences, self._phase, self.preferences.animation[1],
                                draw_holograms=not (show_art and self._theme.artwork_has_holograms
                                                     and self.preferences.theme != "advanced"))
        elif show_art:
            p.fillRect(self.rect(), QColor(2, 6, 13, 150))

    def _build_header(self):
        win = self.window_owner
        frame = TitlePanel(emphasis=True)
        row = QHBoxLayout(frame)
        row.setContentsMargins(14, 6, 14, 7)
        row.setSpacing(8)
        self._brand_mark = label("")
        row.addWidget(self._brand_mark)
        brand = QVBoxLayout()
        brand.setSpacing(0)
        name = win._assistant_name.upper()
        win._title_lbl = label(name if name.endswith(" AI") else f"{name} AI", 18, "#effaff", True)
        win._sub_lbl = label("Personal AI Assistant", 8.5, "#a1cee0")
        brand.addWidget(win._title_lbl)
        brand.addWidget(win._sub_lbl)
        row.addLayout(brand)
        row.addStretch(1)
        self._top_tabs = QWidget()
        self._top_indicator = QWidget(self._top_tabs)
        self._top_indicator.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self._top_indicator.hide()
        self._top_routes = {}
        self._nav_slide = QVariantAnimation(self)
        self._nav_slide.setDuration(190)
        self._nav_slide.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._nav_slide.valueChanged.connect(self._top_indicator.setGeometry)
        top = QHBoxLayout(self._top_tabs)
        top.setSpacing(5)
        top.setContentsMargins(0, 0, 0, 0)
        for key, name, glyph in _NAV:
            if key in {"home", "chat", "pc", "automation", "tools", "memory"}:
                tab = button(name, glyph, lambda _, dest=key: self.go(dest), tone="nav", compact=True)
                tab.setCheckable(True)
                self._buttons.setdefault(key, []).append(tab)
                top.addWidget(tab)
                self._top_routes[key] = tab
        row.addWidget(self._top_tabs)
        row.addStretch(1)
        win._drawer_btn = button("", "settings", win._toggle_drawer, compact=True)
        win._drawer_btn.setCheckable(True)
        win._drawer_btn.setAccessibleName("Quick settings")
        win._drawer_btn.setToolTip("Quick settings")
        win._ctrl_btn = button("", "pulse", win._toggle_controls, compact=True)
        win._ctrl_btn.setCheckable(True)
        win._ctrl_btn.setAccessibleName("Controls")
        win._ctrl_btn.setToolTip("Controls")
        row.addWidget(win._ctrl_btn)
        row.addWidget(win._drawer_btn)
        themes = button("", "grid", self.open_theme_gallery, compact=True)
        themes.setToolTip("Theme Collection")
        themes.setAccessibleName("Theme Collection")
        row.addWidget(themes)
        appearance = button("", "settings", self.open_preferences, compact=True)
        appearance.setToolTip("HUD appearance and startup settings")
        appearance.setAccessibleName("HUD appearance settings")
        row.addWidget(appearance)
        for glyph, description, callback in (
            ("down", "Minimize", win.showMinimized),
            ("square", "Maximize or restore", lambda: win.showNormal() if win.isMaximized() else win.showMaximized()),
            ("close", "Close", win.close),
        ):
            control = button("", glyph, callback, tone="danger" if glyph == "close" else "standard", compact=True)
            control.setAccessibleName(description)
            control.setToolTip(description)
            row.addWidget(control)
        return frame

    def _build_rail(self):
        frame = Panel(emphasis=True)
        frame.setFixedWidth(169)
        box = QBoxLayout(QBoxLayout.Direction.TopToBottom, frame)
        self._rail_layout = box
        box.setContentsMargins(10, 11, 10, 11)
        box.setSpacing(4)
        self._rail_buttons = []
        self._signature = label("")
        self._signature.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._signature.setAccessibleName("Neon Command reactor insignia")
        self._signature_name = label("RolexSir", 14, TEXT, True)
        self._signature_name.setAlignment(Qt.AlignmentFlag.AlignCenter)
        box.addWidget(self._signature)
        box.addWidget(self._signature_name)
        fold = button("", "expand", self._toggle_rail, compact=True)
        self._rail_fold = fold
        fold.setAccessibleName("Collapse or expand navigation")
        fold.setToolTip("Collapse or expand navigation")
        box.addWidget(fold)
        for key, title, symbol in _NAV:
            nav = button(title, symbol, lambda _, dest=key: self.go(dest), tone="nav", compact=True)
            nav.setIcon(nav_icon(symbol, "#80EFFF"))
            nav.setCheckable(True)
            nav.setMinimumHeight(32)
            nav.setAccessibleName(title)
            nav.setToolTip(title)
            self._rail_buttons.append((nav, title, key))
            self._buttons.setdefault(key, []).append(nav)
            box.addWidget(nav)
        box.addStretch(1)
        self._rail_credit = label("RolexSir", 9, SOFT)
        box.addWidget(self._rail_credit)
        return frame

    def _build_home(self, stage):
        home = QWidget()
        self._home_layout = QGridLayout(home)
        self._home_layout.setContentsMargins(0, 0, 0, 0)
        self._home_layout.setSpacing(12)
        self._left_column, self._left_panels = self._side_column()
        self._right_column, self._right_panels = self._side_column()
        welcome = Panel(emphasis=True)
        welcome_frame = QHBoxLayout(welcome)
        welcome_frame.setContentsMargins(9, 9, 12, 10)
        self._portrait = Hologram(self.assets / "hologram-portrait.svg")
        self._portrait.setFixedWidth(101)
        welcome_frame.addWidget(self._portrait)
        welcome_body = QVBoxLayout()
        welcome_body.setSpacing(5)
        self._greeting = label("", 16, TEXT, True)
        self._greeting.setWordWrap(True)
        welcome_body.addWidget(self._greeting)
        self._greeting_name = label("I’m " + self.window_owner._assistant_name, 13, CYAN, True)
        welcome_body.addWidget(self._greeting_name)
        self._mode = label("Local controls ready", 9, SOFT)
        self._mode.setWordWrap(True)
        welcome_body.addWidget(self._mode)
        self._greeting_wave = WaveStrip()
        welcome_body.addWidget(self._greeting_wave)
        welcome_frame.addLayout(welcome_body, 1)

        monitor, stats = panel("System Monitor", "pulse")
        rings = QBoxLayout(QBoxLayout.Direction.LeftToRight)
        self._gauge_layout = rings
        rings.setSpacing(3)
        self._gauges = {name: Gauge(title, colour) for name, title, colour in (
            ("cpu", "CPU", "#32c9ff"), ("mem", "RAM", "#42e6af"),
            ("gpu", "GPU", "#a88bff"), ("disk", "DISK", "#ffc45e"),
        )}
        for gauge in self._gauges.values():
            rings.addWidget(gauge, 1)
        stats.addLayout(rings)
        self._hardware = label("", 8.2, SOFT)
        self._hardware.setWordWrap(True)
        stats.addWidget(self._hardware)
        self._network = label("", 8.2, SOFT)
        stats.addWidget(self._network)

        network, network_box = panel("Network", "globe")
        self._network_detail = label("", 9, SOFT)
        self._network_detail.setWordWrap(True)
        network_box.addWidget(self._network_detail)
        power, power_box = panel("Power", "power")
        self._power_detail = label("Battery information unavailable", 9, SOFT)
        self._power_detail.setWordWrap(True)
        power_box.addWidget(self._power_detail)
        self._battery_meter = QProgressBar()
        self._battery_meter.setTextVisible(False)
        self._battery_meter.setFixedHeight(6)
        self._battery_meter.hide()
        power_box.addWidget(self._battery_meter)

        more = button("More", "grid", self.open_actions, compact=True)
        actions, action_box = panel("Quick Actions", "grid", emphasis=True, action=more)
        self._tiles = QGridLayout()
        self._tiles.setSpacing(6)
        action_box.addLayout(self._tiles)
        self._center_column = QWidget()
        middle = QVBoxLayout(self._center_column)
        self._center_panels = middle
        middle.setContentsMargins(0, 1, 0, 2)
        middle.setSpacing(3)
        middle.addWidget(stage, 1)
        self._hud = self.window_owner.hud
        self._listen = QPushButton(self._hud)
        self._listen.setCursor(Qt.CursorShape.PointingHandCursor)
        self._listen.setAccessibleName("Listen for a voice command")
        self._listen.clicked.connect(self._capture)
        self._hud.installEventFilter(self)
        self.position_microphone()
        self._core_status = label(STATE_TEXT["INITIALISING"], 11, CYAN, True)
        self._core_status.setAlignment(Qt.AlignmentFlag.AlignCenter)
        middle.addWidget(self._core_status)
        clock = Panel(emphasis=True)
        time_box = QVBoxLayout(clock)
        time_box.setContentsMargins(15, 9, 15, 9)
        time_box.setSpacing(1)
        self.window_owner._clock_lbl = label("", 23, "#effaff", True)
        self.window_owner._date_lbl = label("", 9.5, SOFT)
        time_box.addWidget(self.window_owner._clock_lbl)
        time_box.addWidget(self.window_owner._date_lbl)
        self._weather = label("Weather unavailable", 8.5, SOFT)
        self._weather.setWordWrap(True)
        weather_row = QHBoxLayout()
        weather_row.addWidget(self._weather, 1)
        weather_row.addWidget(button("Forecast", "pulse", self._open_forecast, compact=True))
        time_box.addLayout(weather_row)

        manage = button("Manage", "key", self.window_owner._open_api_key_settings, compact=True)
        models, model_box = panel("AI Models", "memory", emphasis=True, action=manage)
        self._providers = {}
        for key, title in (("gemini", "Google Gemini"), ("groq", "Groq"), ("studio", "Studio Voice"),
                           ("elevenlabs", "ElevenLabs"), ("openai", "OpenAI"), ("system", "Offline Voice")):
            row = QHBoxLayout()
            dot = label("●", 8, CYAN)
            row.addWidget(dot)
            provider_name = label(title, 10)
            provider_name.setMinimumHeight(16)
            row.addWidget(provider_name, 1)
            status = label("Checking", 8.2, SOFT)
            row.addWidget(status)
            self._providers[key] = (dot, status, provider_name)
            model_box.addLayout(row)
        model_box.addWidget(button("Check connections", "pulse", self.check_providers, compact=True),
                            0, Qt.AlignmentFlag.AlignRight)

        voice, voice_box = panel("Voice & Mode", "mic")
        self._engine = label("", 9.5, SOFT)
        self._engine.setWordWrap(True)
        voice_box.addWidget(self._engine)
        row = QHBoxLayout()
        row.addWidget(button("Voice settings", "pulse", self.window_owner._open_providers, compact=True))
        self._voice_chat = button("Always-on mic", "mic", self._chat_toggle, tone="accent", compact=True)
        self._voice_chat.setToolTip("Keep listening for commands. Your speech recognition engine processes detected phrases.")
        row.addWidget(self._voice_chat)
        voice_box.addLayout(row)

        view = button("View", "bell", lambda: self.command("tasks list"), compact=True)
        tasks, tasks_box = panel("Current Tasks", "bell", action=view, emphasis=True)
        self._task_lines = []
        self._active_task = label("", 9, CYAN)
        self._active_task.setWordWrap(True)
        tasks_box.addWidget(self._active_task)
        self._active_task.hide()
        self._task_progress = QProgressBar()
        self._task_progress.setTextVisible(False)
        self._task_progress.setFixedHeight(6)
        self._task_progress.hide()
        tasks_box.addWidget(self._task_progress)
        for _ in range(3):
            line = label("", 9.2, SOFT)
            line.setWordWrap(True)
            line.setMinimumHeight(21)
            tasks_box.addWidget(line)
            self._task_lines.append(line)
        shortcuts, self._shortcut_box = panel("Quick Apps", "grid", emphasis=True)
        controls, controls_box = panel("PC Control", "pc", emphasis=True)
        control_row = QHBoxLayout()
        control_row.setSpacing(4)
        for key, title, symbol in (("lock", "Lock", "key"), ("sleep", "Sleep", "pause"),
                                   ("restart", "Restart", "restart"), ("shutdown", "Shut down", "power")):
            control = QToolButton()
            control.setProperty("quickTile", True)
            control.setProperty("critical", key == "shutdown")
            control.setText(title)
            control.setIcon(icon(symbol, RED if key == "shutdown" else CYAN))
            control.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextUnderIcon)
            control.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            control.setMinimumHeight(52)
            control.clicked.connect(lambda _, key=key: self._run_action(key))
            control_row.addWidget(control)
        controls_box.addLayout(control_row)
        self._home_panels = {
            "welcome": welcome, "monitor": monitor, "actions": actions, "clock": clock,
            "models": models, "voice": voice, "tasks": tasks, "network": network,
            "power": power, "shortcuts": shortcuts, "pc_power": controls,
        }
        return home

    @staticmethod
    def _side_column():
        column = QWidget()
        box = QVBoxLayout(column)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(9)
        box.setAlignment(Qt.AlignmentFlag.AlignTop)
        side = QScrollArea()
        side.setWidgetResizable(True)
        side.setFrameShape(QScrollArea.Shape.NoFrame)
        side.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        side.setWidget(column)
        column.setObjectName("hudPanelColumn")
        column.setAutoFillBackground(False)
        side.viewport().setAutoFillBackground(False)
        side.setObjectName("hudDetailScroll")
        side.viewport().setObjectName("hudDetailViewport")
        side.setStyleSheet("#hudDetailScroll, #hudDetailViewport, #hudPanelColumn {background:transparent;border:0}")
        side.setMinimumWidth(213)
        return side, box

    def _build_dock(self, composer):
        win = self.window_owner
        dock = Panel(emphasis=True)
        row = QHBoxLayout(dock)
        row.setContentsMargins(11, 6, 11, 6)
        row.setSpacing(7)
        host = label(platform.system() or "Desktop", 9.2, SOFT, True)
        host.setToolTip(platform.platform())
        row.addWidget(host)
        row.addSpacing(5)
        self._dock_row = row
        self._dock_apps = QWidget()
        self._dock_items = QGridLayout(self._dock_apps)
        self._dock_items.setContentsMargins(0, 0, 0, 0)
        self._dock_items.setSpacing(4)
        row.addWidget(self._dock_apps)
        self._dock_add = button("+", "grid", self._add_dock_shortcut, compact=True)
        self._dock_add.setToolTip("Pin, reorder, or remove dock shortcuts")
        self._dock_add.setAccessibleName("Pin an application shortcut")
        row.addWidget(self._dock_add)
        row.addSpacing(4)
        row.addLayout(composer, 1)
        win._interrupt_btn = button("", "stop", win._do_interrupt, tone="danger", compact=True)
        win._interrupt_btn.setAccessibleName("Interrupt speech")
        win._interrupt_btn.setToolTip("Interrupt speech · Esc")
        row.addWidget(win._interrupt_btn)
        stop = button("", "close", lambda: self.command("stop", show_chat=False), tone="danger", compact=True)
        stop.setAccessibleName("Stop pending commands and speech")
        stop.setToolTip("Stop pending commands and speech · F8")
        row.addWidget(stop)
        self._pause = button("", "pause", self._toggle_pause, compact=True)
        self.set_paused(False)
        row.addWidget(self._pause)
        win._mute_btn = button("", "mic", win._toggle_mute, compact=True)
        row.addWidget(win._mute_btn)
        full = button("", "expand", win._toggle_fullscreen, compact=True)
        full.setAccessibleName("Toggle fullscreen")
        full.setToolTip("Toggle fullscreen · F11")
        row.addWidget(full)
        credit = label("", 8, SOFT)
        credit.setTextFormat(Qt.TextFormat.RichText)
        credit.setOpenExternalLinks(True)
        credit.setStyleSheet(f"background:transparent; border:0; color:{SOFT};")
        win._credit_label = credit
        win._refresh_credits()
        row.addWidget(credit)
        grip = QSizeGrip(dock)
        grip.setToolTip("Resize window")
        row.addWidget(grip, 0, Qt.AlignmentFlag.AlignBottom)
        return dock

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if getattr(self, "_boot", None):
            self._boot.setGeometry(self.rect())
        if hasattr(self, "_top_tabs"):
            self._resize_navigation()

    def _resize_navigation(self):
        horizontal = self._theme.layout.navigation == "top"
        wide = self.width() >= 1210 and not horizontal
        expanded = self.width() >= 1090 and not self._rail_collapsed
        self._top_tabs.setVisible(wide)
        if horizontal:
            self._rail.setMinimumWidth(0)
            self._rail.setMaximumWidth(16777215)
            self._rail.setFixedHeight(52)
        else:
            self._rail.setMinimumHeight(0)
            self._rail.setMaximumHeight(16777215)
            self._rail.setFixedWidth(169 if expanded else 57)
        self._dock_compact()
        self._rail_fold.setVisible(not horizontal)
        signature = self.preferences.theme == "neon" and expanded and self.height() >= 765
        self._signature.setVisible(signature)
        self._signature_name.setVisible(signature)
        self._rail_credit.setVisible(expanded and not horizontal and not signature)
        for control, title, key in self._rail_buttons:
            names_visible = self.width() >= 1580 if horizontal else expanded
            control.setText(title.replace("&", "&&") if names_visible else "")
            control.setVisible(key not in self.preferences.hidden)
        width_limit = 1260 if self._theme.bars else 1500
        workspace_columns = 3 if self.width() >= width_limit else 2
        if workspace_columns != self._workspace_columns:
            self._workspace_columns = workspace_columns
            for grid, actions in self._workspace_grids.values():
                self._place_workspace_actions(grid, actions)
        QTimer.singleShot(0, lambda: self._select_top(self._current_page, animate=False))

    def _select_top(self, page, animate=True):
        target = self._top_routes.get(page)
        shown = bool(target and self._top_tabs.isVisible())
        self._top_indicator.setVisible(shown)
        if not shown:
            return
        bounds = QRect(target.x() + 8, target.geometry().bottom() - 1, max(2, target.width() - 16), 2)
        self._nav_slide.stop()
        if animate and self.preferences.animation[0] and self._top_indicator.height() == 2:
            self._nav_slide.setStartValue(self._top_indicator.geometry())
            self._nav_slide.setEndValue(bounds)
            self._nav_slide.start()
        else:
            self._top_indicator.setGeometry(bounds)
        self._top_indicator.raise_()

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton and not self.window_owner.isMaximized() and not self.window_owner.isFullScreen():
            x, y = event.position().x(), event.position().y()
            edges = Qt.Edge(0)
            if x < 8:
                edges |= Qt.Edge.LeftEdge
            elif x > self.width() - 8:
                edges |= Qt.Edge.RightEdge
            if y < 8:
                edges |= Qt.Edge.TopEdge
            elif y > self.height() - 8:
                edges |= Qt.Edge.BottomEdge
            handle = self.window_owner.windowHandle()
            if edges and handle and handle.startSystemResize(edges):
                event.accept()
                return
        super().mousePressEvent(event)

    def _toggle_rail(self):
        self._rail_collapsed = not self._rail_collapsed
        self._resize_navigation()

    def eventFilter(self, target, event):
        if target is getattr(self, "_hud", None):
            if event.type() == QEvent.Type.Resize:
                self.position_microphone()
            elif event.type() == QEvent.Type.MouseButtonRelease and event.button() == Qt.MouseButton.LeftButton:
                radius, y, _ = reactor_geometry(target.width(), target.height())
                pos = event.position()
                if (pos.x() - target.width() / 2) ** 2 + (pos.y() - y) ** 2 < radius ** 2:
                    self._capture()
                    return True
        elif isinstance(target, (QPushButton, QToolButton)) and target.property("dockShortcut"):
            if event.type() in {QEvent.Type.Enter, QEvent.Type.Leave} and self.preferences.animation[0]:
                animation = target.property("hoverAnimation")
                if animation is None:
                    animation = QVariantAnimation(target)
                    animation.setDuration(140)
                    animation.setEasingCurve(QEasingCurve.Type.OutCubic)
                    animation.valueChanged.connect(lambda size: target.setIconSize(QSize(size, size)))
                    target.setProperty("hoverAnimation", animation)
                animation.stop()
                animation.setStartValue(target.iconSize().width())
                animation.setEndValue(23 if event.type() == QEvent.Type.Enter else 17)
                animation.start()
        return super().eventFilter(target, event)

    def position_microphone(self):
        width, height = self._hud.width(), self._hud.height()
        radius, _, center_y = reactor_geometry(width, height)
        size = max(38, min(68, round(radius * .29)))
        if self._hud.hud_style == "face" and self._hud._avatar is not None:
            center_y = min(height - size / 2 - 4, height / 2 + min(width, height) * .40 - size / 2 - 5)
        self._listen.setGeometry(round((width - size) / 2), round(center_y - size / 2), size, size)
        self._listen.setIconSize(QSize(round(size * .52), round(size * .52)))
        self._style_microphone()

    def _state_colour(self):
        if self._state in {"READY", "LISTENING", "INITIALISING"}:
            return self.preferences.colours[0]
        return STATE_COLOURS[self._state]

    def _style_microphone(self):
        colour = self._state_colour()
        self._listen.setIcon(icon("mic", colour))
        self._listen.setToolTip(STATE_TEXT[self._state] if not self._listen.isEnabled() else "Capture one voice command")
        self._listen.setStyleSheet(f"""
            QPushButton {{ background: #072535; border: 2px solid {colour};
                          border-radius: {self._listen.width() // 2}px; }}
            QPushButton:hover, QPushButton:focus {{ background: #17526a; border-color: #ddfaff; }}
            QPushButton:pressed {{ background: #0b121e; }}
            QPushButton:disabled {{ background: #091b2a; }}
        """)

    def set_paused(self, paused):
        self._pause.setIcon(icon("play" if paused else "pause", "#ffbc63" if paused else CYAN))
        name = "Resume commands and speech" if paused else "Pause commands and speech"
        self._pause.setAccessibleName(name)
        self._pause.setToolTip(f"{name} · F9")

    def _toggle_pause(self):
        self.command("resume" if self.window_owner._hud_work_paused else "pause", show_chat=False)

    def go(self, page):
        win = self.window_owner
        previous = self._current_page
        if page not in self._pages:
            widget = self._workspace(page)
            self._pages[page] = widget
            self._stack.addWidget(widget)
        self._current_page = page
        self._stack.setCurrentWidget(self._pages[page])
        if (previous == "home") != (page == "home") and "shortcuts" in (
            *self._theme.layout.left, *self._theme.layout.right
        ):
            self._place_shortcuts()
            self._populate_dock()
            self._dock_compact()
            self._update_dock_status(self._dock_running)
        self._select_top(page)
        if previous != page and self.preferences.animation[0]:
            fade(self._pages[page])
        for key, controls in self._buttons.items():
            for control in controls:
                control.setChecked(key == page)
        if page == "chat":
            win._input.setFocus(Qt.FocusReason.OtherFocusReason)

    def _workspace(self, page):
        win = self.window_owner
        tabs = {
            "about": (("JARVIS AI · Rolex Key", "reactor", lambda: QMessageBox.information(
                self, "About JARVIS AI", "JARVIS AI · Rolex Key\nWindows desktop assistant")),),
            "memory": (("Open Memory Core", "memory", win._open_memory_panel),
                       ("Search conversation history", "search", lambda: self.go("chat"))),
            "keys": (("Manage API key pools", "key", win._open_api_key_settings),
                     ("Provider latency and cost", "pulse", self.open_provider_usage),
                     ("Check connections", "pulse", self.check_providers),
                     ("Set provider and model", "settings", win._open_providers)),
            "settings": (("Theme Collection", "grid", self.open_theme_gallery),
                         ("Command palette · Ctrl+K", "search", self.open_command_palette),
                         ("Tool permissions", "key", lambda: self.command("manage jarvis tools", show_chat=False)),
                         ("HUD appearance", "reactor", self.open_preferences),
                         ("All JARVIS settings", "settings", win._open_settings_hub),
                         ("Name and identity", "chat", win._open_customize),
                         ("Desktop preferences", "pc", win._open_desktop_preferences),
                         ("Font collections", "pulse", win._open_font_collection)),
            "voice": (
                ("Listen once", "mic", self._capture), ("Audio devices", "settings", win._open_audio_devices),
                ("Engine & voice", "pulse", win._open_providers), ("Always-on mic settings", "mic", win._open_desktop_preferences),
                ("Wake word controls", "mic", lambda: self._show_controls()),
                ("Pause speech", "pause", lambda: self.command("pause speech", show_chat=False)),
                ("Resume speech", "play", lambda: self.command("resume speech", show_chat=False)),
                ("Desktop preferences", "settings", win._open_desktop_preferences),
            ),
            "pc": (
                ("Windows Settings catalog", "settings", lambda: self.command("list windows settings", show_chat=False)),
                ("Background processes", "pc", lambda: self.command("show background processes", show_chat=False)),
                ("Volume", "pulse", lambda: self._adjust("volume")),
                ("Brightness", "settings", lambda: self._adjust("brightness")),
                ("Mouse and keyboard", "pc", lambda: self.command("pc tools input", show_chat=False)),
                ("Task Manager", "pc", lambda: self.command("pc tools processes", show_chat=False)),
                ("Hardware devices", "settings", lambda: self.command("pc tools hardware", show_chat=False)),
                ("Date and time", "settings", lambda: self.command("pc tools clock", show_chat=False)),
                ("Power controls", "power", self.open_actions),
                ("System status", "pc", lambda: self.command("pc status")),
                ("List windows", "pc", lambda: self.command("pc windows")),
                ("Connected monitors", "pulse", lambda: self.command("pc monitors")),
                ("Screen lock", "key", lambda: self.command("pc lock")),
                ("Permission settings", "settings", lambda: self.command("permissions")),
                ("Control help", "settings", lambda: self.command("pc control help")),
            ),
            "monitor": (
                ("Resource usage", "pulse", lambda: self.command("pc metrics")),
                ("Monitor history", "flow", lambda: self.command("monitor history")),
                ("Resource alerts", "bell", lambda: self.command("monitor alerts")),
                ("Monitor status", "pc", lambda: self.command("monitor status")),
            ),
            "tools": (
                ("Open app", "grid", self._open_app), ("Open website", "globe", self._open_website),
                ("Remote companion", "remote", win._open_remote), ("Screenshot", "shot", lambda: self.command("pc screenshot")),
                ("Internet speed", "globe", lambda: self.command("pc tools network", show_chat=False)),
                ("Plugins", "grid", win._open_plugin_manager), ("Plugin settings", "settings", win._open_plugin_settings),
            ),
            "files": (
                ("Windows Disk Management", "pc", lambda: self.command("open disk management", show_chat=False)),
                ("Find files", "search", self._find),
                ("Common directories", "folder", lambda: self.command("fm dirs")),
                ("File manager help", "folder", lambda: self.command("fm help")),
                ("Load a file in chat", "chat", lambda: self.go("chat")),
            ),
            "automation": (
                ("Task Console", "pc", win._open_task_console),
                ("Toggle Task Console popups", "pc", lambda: self.command("toggle task console", show_chat=False)),
                ("Workflows", "flow", lambda: self.command("workflows")),
                ("Workflow schedules", "flow", lambda: self.command("workflow studio schedules")),
                ("Create workflow", "flow", lambda: self._ask("Create workflow", "Name: step one; step two", "workflow studio add ")),
                ("Edit workflow", "flow", lambda: self._ask("Edit workflow", "Existing name: replacement steps", "workflow studio add ")),
                ("Delete workflow", "power", self._delete_workflow),
                ("Run workflow", "play", lambda: self._ask("Run workflow", "Workflow name", "workflow studio run ")),
                ("Schedule workflow", "bell", lambda: self._ask("Schedule", "Name in 10 minutes or Name every 10 minutes", "workflow studio schedule ")),
                ("Enable workflow", "play", lambda: self._ask("Enable workflow", "Workflow name", "workflow studio enable ")),
                ("Disable workflow", "pause", lambda: self._ask("Disable workflow", "Workflow name", "workflow studio disable ")),
                ("Cancel scheduled run", "stop", lambda: self._ask("Cancel workflow", "Schedule ID", "workflow studio cancel ")),
                ("Execution history", "pulse", lambda: self.command("workflow studio history")),
                ("Activity log", "pulse", lambda: self.command("activity log")),
                ("Calendar settings", "bell", win._open_calendar_settings),
            ),
            "reminders": (
                ("List reminders", "bell", lambda: self.command("reminders")),
                ("Open tasks", "folder", lambda: self.command("tasks list")),
                ("Daily briefing", "pulse", lambda: self.command("briefing", show_chat=False)),
                ("Calendar", "bell", lambda: self.command("calendar today", show_chat=False)),
            ),
        }
        _, heading, glyph = next(item for item in _NAV if item[0] == page)
        view = QWidget()
        layout = QVBoxLayout(view)
        layout.setContentsMargins(0, 0, 0, 0)
        frame, inner = panel(heading, glyph, emphasis=True)
        grid = QGridLayout()
        grid.setSpacing(10)
        actions = []
        for caption, symbol, callback in tabs[page]:
            action = button(caption, symbol, callback, tone="standard")
            action.setMinimumHeight(49)
            actions.append(action)
        self._workspace_grids[page] = grid, actions
        self._place_workspace_actions(grid, actions)
        inner.addLayout(grid)
        if page == "monitor":
            self._metric_detail = label("Sampling system metrics…", 10, SOFT)
            self._metric_detail.setWordWrap(True)
            self._metric_history = TelemetryGraph()
            inner.addWidget(self._metric_history)
            inner.addWidget(self._metric_detail)
            self._write_metric_details()
        if page == "reminders":
            self._task_history = QListWidget()
            self._task_history.setAccessibleName("Task execution history")
            inner.addWidget(self._task_history)
            self._update_task_history()
        if page == "files":
            self.drive_browser = DriveBrowser(paused=lambda: self.window_owner._hud_work_paused)
            self.drive_browser.operation_finished.connect(lambda report: self.window_owner._log_sig.emit("FILES: " + report))
            inner.addWidget(self.drive_browser, 1)
        elif page == "tools":
            apps = QTabWidget()
            apps.addTab(InstalledAppsBrowser(getattr(win, "installed_app_names", None),
                                             lambda name: self.command("launch " + name, show_chat=False)), "Installed apps")
            if getattr(win, "app_window_action", None):
                running = InstalledAppsBrowser(win.running_apps, None, window_action=win.app_window_action)
                apps.addTab(running, "Open apps")
                apps.currentChanged.connect(lambda _: running.reload(False) if apps.currentWidget() is running else None)
            inner.addWidget(apps, 1)
        layout.addWidget(frame, int(page in {"files", "tools"}))
        if page not in {"files", "tools"}:
            layout.addStretch(1)
        return view

    def open_provider_usage(self):
        from provider_dashboard import ProviderDashboard
        dialog = ProviderDashboard(self, getattr(self.window_owner, "provider_usage", None))
        try:
            dialog.exec()
        finally:
            dialog.deleteLater()

    def open_command_palette(self):
        from desktop_command_palette import CommandPalette
        entries = [("Provider latency and cost", "Analytics", self.open_provider_usage)]
        entries.extend((name, "Page", lambda page=page: self.go(page)) for page, name, _ in _NAV)
        entries.extend((title, "Quick action", lambda key=key: self._run_action(key))
                       for key, _, title, _, _ in self._ACTIONS)
        dialog = CommandPalette(self, entries, self.command)
        try:
            if dialog.exec() and dialog.selected_action:
                dialog.selected_action()
        finally:
            dialog.deleteLater()

    def _place_workspace_actions(self, grid, actions):
        for index, action in enumerate(actions):
            grid.removeWidget(action)
            grid.addWidget(action, index // self._workspace_columns, index % self._workspace_columns)

    def command(self, text, *, show_chat=True):
        if show_chat:
            self.go("chat")
        self.window_owner._log.append_log(f"You: {text}")
        self.window_owner._command_sig.emit(text)

    def _ask(self, heading, prompt, prefix):
        value, accepted = QInputDialog.getText(self.window_owner, heading, prompt)
        value = value.strip().replace("\n", " ").replace("\r", " ")
        if accepted and value:
            self.command(prefix + value)

    def _open_app(self):
        self._ask("Open app", "Installed application name", "open ")

    def _open_website(self):
        self._ask("Open website", "Website name or address", "open ")

    def _find(self):
        self._ask("Find files", "File or search term", "find ")

    def _show_controls(self):
        win = self.window_owner
        win._ctrl_btn.setChecked(True)
        win._toggle_controls(True)

    def _capture(self):
        win = self.window_owner
        if win._muted:
            return
        if self._state == "LISTENING" and win.on_cancel_listening:
            win.on_cancel_listening()
        elif win.ptt_hold:
            win.ptt_hold(True)

    def _chat_toggle(self):
        self.window_owner._toggle_voice_chat()

    def set_state(self, state):
        state = state if state in STATE_TEXT else "READY"
        if state == self._state and hasattr(self, "_core_status"):
            return
        self._state = state
        if hasattr(self, "_core_status"):
            self._core_status.setText(STATE_TEXT[state])
            self._core_status.setStyleSheet(f"color:{self._state_colour()}; background:transparent;")
            self._listen.setEnabled(state not in {"MUTED", "PROCESSING", "SPEAKING"})
            self._listen.setAccessibleName("Cancel listening" if state == "LISTENING" else "Listen for a voice command")
            if hasattr(self, "_mode"):
                self._mode.setText(STATE_TEXT[state])
            self._style_microphone()

    def refresh_voice(self):
        from providers.registry import speech_order
        provider, settings = speech_order()[0]
        names = {"studio-tts": "Studio voice", "elevenlabs-tts": "ElevenLabs", "system-tts": "System voice"}
        voice = settings.get("voice_id") or settings.get("voice_name") or ""
        name = names.get(provider, "System voice") + (f" · {voice}" if voice else "")
        self._engine.setText(name)
        callback = self.window_owner.voice_chat_enabled
        active = bool(callback and callback())
        self._voice_chat.setText("Always-on mic: On" if active else "Always-on mic: Off")

    def refresh(self):
        self._greeting.setText(local_greeting(self.preferences.address, zone=self.preferences.timezone))
        self._greeting_name.setText("I’m " + self.window_owner._assistant_name)
        self._show_providers(provider_details())
        self.refresh_weather()
        self.refresh_voice()
        task_provider = getattr(self.window_owner, "dashboard_tasks", None)
        empty_notice = "No open tasks"
        try:
            tasks = task_provider() if task_provider else []
        except OperationalError:
            return  # Retain the last task list while a background writer holds the database.
        except DatabaseError:
            tasks = []
            empty_notice = "Task list unavailable · database could not be read"
        for index, line in enumerate(self._task_lines):
            value = f"○  {tasks[index][:72]}" if index < len(tasks) else (empty_notice if index == 0 else "")
            line.setText(value)
            line.setVisible(bool(value))

    def update_metrics(self, snapshot):
        for name, gauge in self._gauges.items():
            gauge.set_value(snapshot.get(name))
        ram = snapshot.get("ram_gb")
        self._hardware.setText(f"{platform.system()}  ·  {ram:.0f} GB RAM" if ram else platform.system())
        self._last_metrics = snapshot
        link = snapshot.get("link") or "No active network link"
        down, up = snapshot.get("download"), snapshot.get("upload")
        rate = f" · ↓{down / 1024:.0f} ↑{up / 1024:.0f} KB/s" if down is not None and up is not None else ""
        self._network.setText(link + rate)
        self._network.setToolTip(link + rate)
        self._network_detail.setText(link + (f"\n↓ {down * 8 / 1_000_000:.1f} Mbps   ↑ {up * 8 / 1_000_000:.1f} Mbps"
                                            if down is not None and up is not None else ""))
        battery = snapshot.get("battery")
        if battery:
            charge, plugged = battery
            self._power_detail.setText(f"{'Plugged in' if plugged else 'On battery'} · {charge:.0f}%")
            self._battery_meter.setValue(round(charge))
            self._battery_meter.show()
        else:
            self._power_detail.setText("Battery information unavailable")
            self._battery_meter.hide()
        self._write_metric_details()
        self._update_dock_status(snapshot.get("running", ()))
        if hasattr(self, "_metric_history"):
            self._metric_history.record(snapshot)


    def _apply_layout(self):
        spec = self._theme.layout
        self._body.removeWidget(self._rail)
        self._body.removeWidget(self._stack)
        for index in (0, 1):
            self._body.setRowStretch(index, 0)
            self._body.setColumnStretch(index, 0)
        horizontal = spec.navigation == "top"
        self._rail_layout.setDirection(QBoxLayout.Direction.LeftToRight if horizontal
                                       else QBoxLayout.Direction.TopToBottom)
        if horizontal:
            self._body.addWidget(self._rail, 0, 0)
            self._body.addWidget(self._stack, 1, 0)
            self._body.setRowStretch(1, 1)
        else:
            rail_column = int(spec.navigation == "right")
            self._body.addWidget(self._rail, 0, rail_column)
            self._body.addWidget(self._stack, 0, 1 - rail_column)
            self._body.setColumnStretch(1 - rail_column, 1)
        self._root.removeWidget(self._dock)
        self._root.insertWidget(1 if spec.dock_on_top else self._root.count(), self._dock)

        placements = ((self._left_panels, spec.left), (self._right_panels, spec.right),
                      (self._center_panels, spec.below_reactor))
        for frame in self._home_panels.values():
            for layout, _ in placements:
                layout.removeWidget(frame)
            frame.hide()
        for layout, roles in placements:
            for role in roles:
                frame = self._home_panels[role]
                frame.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Maximum)
                layout.addWidget(frame)
                frame.show()
        for column in (self._left_column, self._right_column, self._center_column):
            self._home_layout.removeWidget(column)
        side_columns = [index for index in range(3) if index != spec.reactor_column]
        for index, column in zip(side_columns, (self._left_column, self._right_column)):
            self._home_layout.addWidget(column, 0, index)
            self._home_layout.setColumnStretch(index, 28)
        self._home_layout.addWidget(self._center_column, 0, spec.reactor_column)
        self._home_layout.setColumnStretch(spec.reactor_column, 45)

        self._place_shortcuts()

    def _dashboard_shortcuts(self):
        spec = self._theme.layout
        return self._current_page == "home" and "shortcuts" in (*spec.left, *spec.right)

    def _place_shortcuts(self):
        for control in (self._dock_apps, self._dock_add):
            self._dock_row.removeWidget(control)
            self._shortcut_box.removeWidget(control)
        if self._dashboard_shortcuts():
            self._shortcut_box.addWidget(self._dock_apps)
            self._shortcut_box.addWidget(self._dock_add, 0, Qt.AlignmentFlag.AlignRight)
        else:
            self._dock_row.insertWidget(2, self._dock_apps)
            self._dock_row.insertWidget(3, self._dock_add)
        self._dock_apps.show()
        self._dock_add.show()

    def apply_preferences(self, preferences):
        self.preferences = preferences
        self._theme = THEMES[preferences.theme]
        if self._layout_key != preferences.theme:
            self._layout_key = preferences.theme
            artwork = self.assets / self._theme.artwork
            self._backdrop = QPixmap(str(artwork)) if self._theme.artwork and artwork.is_file() else QPixmap()
            self._backdrop_scaled = QPixmap()
            self._backdrop_key = None
            self._apply_layout()
        accent, _ = preferences.colours
        surface = QColor(preferences.background).lighter(160).name() if preferences.theme == "custom" else self._theme.surface
        style_panels(accent, preferences.opacity, preferences.glow, surface, self._theme.corner)
        edge, material = QColor(accent), QColor(surface)
        css = self._visual_css
        for token, colour in {
            "#44c3e3": accent, "#52d9f3": accent, "#2da0be": accent, "#4ad9f7": accent,
            "#75e9ff": edge.lighter(145).name(), "#0a344b": material.lighter(150).name(),
            "#28647d": edge.darker(290).name(), "#235b75": edge.darker(270).name(),
            "#409abd": accent, "#124f68": edge.darker(340).name(), "#0a2639": material.name(),
            "#104157": material.lighter(180).name(), "#123947": material.lighter(200).name(),
            "rgba(5, 25, 37, 218)": material.name(), "rgba(6, 32, 46, 220)": material.name(),
        }.items():
            css = css.replace(token, colour)
        self.setStyleSheet(css)
        self._brand_mark.setPixmap(icon("reactor", accent).pixmap(34, 34))
        if preferences.theme == "neon":
            badge = QPixmap(156, 156)
            badge.fill(Qt.GlobalColor.transparent)
            painter = QPainter(badge)
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            painter.translate(78, 78)
            painter.setPen(edge)
            painter.drawEllipse(QRectF(-69, -69, 138, 138))
            painter.drawEllipse(QRectF(-61, -61, 122, 122))
            painter.scale(.76, .76)
            paint_core_emblem(painter, "triangle", accent)
            painter.end()
            badge.setDevicePixelRatio(2)
            self._signature.setPixmap(badge)
        for (control, _, _), (_, _, symbol) in zip(self._rail_buttons, _NAV):
            control.setIcon(nav_icon(symbol, edge.lighter(138).name()))
        self._greeting_name.setStyleSheet(f"color:{accent}; background:transparent;")
        self._core_status.setStyleSheet(f"color:{self._state_colour()}; background:transparent;")
        self.window_owner.chat_workspace.apply_theme(surface, accent)
        self._top_indicator.setStyleSheet(f"background:{accent};border:0")
        appearance_font = self.font()
        appearance_font.setPointSize(preferences.font_size)
        self.setFont(appearance_font)
        for control in self.findChildren(QWidget):
            if isinstance(control, (QLabel, QPushButton)):
                base = control.property("hudBaseFont")
                if base is None:
                    base = control.font().pointSizeF()
                    control.setProperty("hudBaseFont", base)
                widget_font = control.font()
                widget_font.setPointSizeF(max(7, base + preferences.font_size - 10))
                control.setFont(widget_font)
        self._portrait.accent = accent
        self._greeting_wave.accent = accent
        self._portrait.setVisible(preferences.theme != "minimal")
        self._hud.hud_style = "face" if preferences.theme == "classic" else self.window_owner.preferred_hud_style
        self._hud._accent = accent
        self._hud._core_shape = self._theme.core
        self._hud._reactor_frame = QPixmap()
        self._gauge_layout.setDirection(QBoxLayout.Direction.TopToBottom if self._theme.bars
                                        else QBoxLayout.Direction.LeftToRight)
        for gauge in self._gauges.values():
            gauge.set_bar_style(self._theme.bars)
        self._network.setVisible("network" not in self._theme.layout.left and "network" not in self._theme.layout.right)
        self._hud._particles = preferences.animation[1]
        self._hud._render_scale = {"Balanced": .77, "Low": .67, "Performance": .6}.get(preferences.quality, 1.0)
        self._hud._tmr.stop()
        self._hud._shared_clock = True
        self._clock.configure(preferences.animation[0])
        self._populate_tiles()
        self._populate_dock()
        self._resize_navigation()
        self.position_microphone()
        self.refresh()
        self.update()

    def open_theme_gallery(self):
        if self._theme_gallery is not None:
            self._theme_gallery.raise_()
            self._theme_gallery.activateWindow()
            return
        dialog = ThemeGallery(self.assets, self.preferences, self)
        self._theme_gallery = dialog
        dialog.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        dialog.theme_selected.connect(self._choose_theme)
        dialog.finished.connect(lambda _: setattr(self, "_theme_gallery", None))
        dialog.show()

    def _choose_theme(self, key):
        try:
            preferences = replace(self.preferences, theme=key)
            preferences.save()
        except OSError:
            self._theme_gallery.status.setText("The theme could not be saved. Check the settings folder permissions.")
            return
        self.apply_preferences(preferences)
        self._theme_gallery.accept()

    def open_preferences(self):
        routes = [(key, name) for key, name, _ in _NAV if key not in {"home", "settings"}]
        settings = HudSettings(self.preferences, routes, [(row[0], row[2]) for row in self._ACTIONS],
                               [(row[0], row[1]) for row in self._dock_sources()], self)
        settings.accepted.connect(lambda: self.apply_preferences(settings.preferences))
        settings.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        settings.open()

    def show_startup(self):
        if self.preferences.startup and self.preferences.animation[0]:
            self._boot = BootOverlay(self)
            self._boot.dismissed.connect(self._dismiss_boot)
            self.boot_status("desktop", "Dashboard assembled")

    def boot_status(self, name, status):
        if self._boot is not None:
            self._boot.set_status(name, status)

    def _dismiss_boot(self):
        self._boot = None
        if self.preferences.animation[0]:
            fade(self._stack, 240)

    def _animate(self, dt):
        if self._boot:
            self._boot.step(dt)
        enabled, _ = self.preferences.animation
        for gauge in self._gauges.values():
            if gauge.isVisible():
                gauge.animate(dt, animated=bool(enabled))
        if self._current_page != "home" or not self.isVisible():
            return
        speed = {"LISTENING": 1.5, "THINKING": 2.2, "PROCESSING": 2.2, "SPEAKING": 1.38,
                 "EXECUTING": 1.85, "OFFLINE": .25, "ERROR": .44, "PAUSED": 0.0, "MUTED": 0.0}
        self._hud.advance(dt, speed.get(self._state, .62) * self.preferences.reactor_speed if enabled else 0, enabled)
        lane = "output" if self._state == "SPEAKING" else "input" if self._state == "LISTENING" else ""
        self._greeting_wave.update_frame(self._hud._frames.get(lane))
        if not enabled:
            return
        self._phase += dt
        self._decor_dt += dt
        interval = .105 if self._state in {"LISTENING", "THINKING", "SPEAKING", "EXECUTING"} else .245
        if self._decor_dt >= interval:
            self._decor_dt = 0.0
            self._portrait.phase = self._phase
            self._portrait.update()
            self.update(0, round(self.height() * .70), self.width(), round(self.height() * .30))
            self.update(round(self.width() * .57), round(self.height() * .08),
                        round(self.width() * .25), round(self.width() * .29))

    def _run_action(self, key):
        win = self.window_owner
        callbacks = {
            "apps": self._open_app, "web": self._open_website, "files": self._find,
            "record": win._toggle_hud_recording,
            "volume": lambda: self._adjust("volume"), "brightness": lambda: self._adjust("brightness"),
            "clipboard": lambda: win._show_clipboard_panel(win._clipboard_text()),
        }
        if key in callbacks:
            callbacks[key]()
        else:
            item = next(row for row in self._ACTIONS if row[0] == key)
            self.command(item[4], show_chat=False)

    def _adjust(self, control):
        value, ok = QInputDialog.getInt(self, control.capitalize(), "Percentage", 50, 0, 100)
        if ok:
            self.command(f"pc {control} set {value}", show_chat=False)

    def _delete_workflow(self):
        name, ok = QInputDialog.getText(self, "Delete workflow", "Workflow name")
        if ok and name.strip() and QMessageBox.question(self, "Delete workflow", f"Delete “{name.strip()}”?") == QMessageBox.StandardButton.Yes:
            self.command("workflow studio delete " + name.strip())

    def open_actions(self):
        menu = QMenu(self)
        for key, _, title, glyph, _ in self._ACTIONS:
            action = menu.addAction(icon(glyph), title)
            action.triggered.connect(lambda _, action_key=key: self._run_action(action_key))
        menu.exec(self.mapToGlobal(self.rect().center()))

    @staticmethod
    def _clear_layout(layout):
        while layout.count():
            item = layout.takeAt(0)
            if item.widget():
                item.widget().hide()
                item.widget().deleteLater()

    def _populate_tiles(self):
        self._clear_layout(self._tiles)
        choices = self.preferences.actions or tuple(row[0] for row in self._ACTIONS[:8])
        actions = {row[0]: row for row in self._ACTIONS}
        for index, key in enumerate(key for key in choices[:8] if key in actions):
            _, caption, title, glyph, _ = actions[key]
            tile = QToolButton()
            tile.setProperty("quickTile", True)
            tile.setProperty("critical", glyph == "power")
            tile.setFont(font(8, True))
            tile.setText(caption)
            tile.setAccessibleName(title)
            tile.setToolTip(title)
            tile.setIcon(icon(glyph, RED if glyph == "power" else self.preferences.colours[0]))
            tile.setIconSize(QSize(22, 22))
            tile.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextUnderIcon)
            tile.setMinimumHeight(64)
            tile.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            tile.clicked.connect(lambda _, action=key: self._run_action(action))
            self._tiles.addWidget(tile, index // 4, index % 4)

    def _populate_dock(self):
        self._clear_layout(self._dock_items)
        self._dock_buttons = {}
        choices = self.preferences.shortcuts or tuple(row[0] for row in self._DOCK[:8])
        shortcuts = {row[0]: row for row in self._dock_sources()}
        custom_icons = {key: image for key, _, _, image in self.preferences.custom_dock}
        on_dashboard = self._dashboard_shortcuts()
        columns = 4 if on_dashboard else max(1, len(choices))
        for key in choices:
            if key not in shortcuts:
                continue
            _, title, glyph, command, process = shortcuts[key]
            callback = (lambda _, cmd=command: self.command(cmd, show_chat=False)
                        ) if command else self.window_owner._open_remote
            if on_dashboard:
                item = QToolButton()
                item.setProperty("quickTile", True)
                item.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextUnderIcon)
                short_titles = {"explorer": "Explorer", "edge": "Edge", "chrome": "Chrome",
                                "code": "VS Code", "settings": "Settings"}
                colours = {"explorer": "#FFD36B", "edge": "#42D6CF", "chrome": "#F4B65C", "code": "#59C7FF",
                           "youtube": "#FF626F", "telegram": "#63C6FF", "whatsapp": "#49E69A"}
                item.setText(short_titles.get(key, title[:12]))
                item.setIcon(icon(glyph, colours.get(key, self.preferences.colours[0])))
                item.setIconSize(QSize(22, 22))
                item.setCursor(Qt.CursorShape.PointingHandCursor)
                item.clicked.connect(callback)
            else:
                item = button("", glyph, callback, compact=True)
            if custom_icons.get(key) and Path(custom_icons[key]).is_file():
                image = QIcon(custom_icons[key])
                if not image.isNull():
                    item.setIcon(image)
            item.setToolTip(title)
            item.setAccessibleName(title)
            if on_dashboard:
                item.setMinimumHeight(49)
                item.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
            else:
                item.setFixedWidth(36)
            item.setProperty("dockShortcut", True)
            item.installEventFilter(self)
            item.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
            item.customContextMenuRequested.connect(lambda _, key=key: self._dock_menu(key))
            index = len(self._dock_buttons)
            self._dock_buttons[key] = (item, title, process)
            self._dock_items.addWidget(item, index // columns, index % columns)

    def _dock_sources(self):
        return (*self._DOCK, *((key, title, "grid", "open " + target, "")
                               for key, title, target, _ in self.preferences.custom_dock))

    def _add_dock_shortcut(self):
        from dataclasses import replace
        from uuid import uuid4
        target, ok = QInputDialog.getText(self, "Pin shortcut", "Installed application name or website address")
        target = target.strip()
        if not ok or not target or len(target) > 250:
            return
        title, ok = QInputDialog.getText(self, "Pin shortcut", "Dock label", text=target[:40])
        if not ok or not title.strip():
            return
        image, _ = QFileDialog.getOpenFileName(self, "Choose icon (optional)", "",
                                               "Icons and images (*.ico *.png *.svg *.jpg)")
        key = "custom-" + uuid4().hex[:12]
        data = self.preferences.custom_dock + ((key, title.strip()[:48], target, image),)
        pins = (key, *self._dock_buttons)
        settings = replace(self.preferences, shortcuts=pins, custom_dock=data[-30:])
        settings.save()
        self.apply_preferences(settings)

    def _dock_menu(self, key):
        from dataclasses import replace
        widget, title, _ = self._dock_buttons[key]
        menu = QMenu(self)
        unpin = menu.addAction(f"Unpin {title}")
        edit = menu.addAction("Edit dock shortcuts")
        add = menu.addAction("Pin a custom shortcut")
        selected = menu.exec(widget.mapToGlobal(widget.rect().bottomLeft()))
        if selected == edit:
            self.open_preferences()
        elif selected == add:
            self._add_dock_shortcut()
        elif selected == unpin:
            remaining = tuple(name for name in self._dock_buttons if name != key)
            preferences = replace(self.preferences, shortcuts=remaining or ("-",))
            preferences.save()
            self.apply_preferences(preferences)

    def _dock_compact(self):
        if hasattr(self, "_dock_buttons"):
            limit = 8 if self._dashboard_shortcuts() or self.width() >= 1060 else 6 if self.width() >= 920 else 4
            for index, (widget, _, _) in enumerate(self._dock_buttons.values()):
                widget.setVisible(index < limit)

    def _update_dock_status(self, running):
        self._dock_running = running
        names = set(running)
        for item, title, process in self._dock_buttons.values():
            active = bool(process and process in names)
            installed = any(title.casefold() in name for name in self._discovered)
            item.setToolTip(f"{title} · Running" if active else f"{title} · Installed" if installed else title)
            item.setStyleSheet("border-bottom:2px solid #00FF88" if active else "")

    def scan_dock(self):
        def worker():
            from jarvis_legacy import _start_apps_index
            try:
                records = _start_apps_index()
                self.installed_apps.emit(tuple(name.casefold() for name, _ in records))
            except (OSError, RuntimeError):
                pass
        Thread(target=worker, name="JarvisDockDiscovery", daemon=True).start()

    def _apply_installed(self, titles):
        self._discovered = set(titles)
        self._update_dock_status(self._dock_running)

    def _write_metric_details(self):
        snapshot = self._last_metrics
        def fmt(key, units="", scale=1):
            value = snapshot.get(key)
            return f"{value / scale:,.1f}{units}" if isinstance(value, (int, float)) and value >= 0 else "N/A"

        battery = snapshot.get("battery")
        caption = f"{battery[0]:.0f}%{' · plugged in' if battery[1] else ''}" if battery else "N/A"
        text = (f"CPU temperature {fmt('tmp', ' °C')}  ·  CPU {fmt('mhz', ' MHz')}\n"
                f"GPU temperature {fmt('gpu_temp', ' °C')}  ·  VRAM {fmt('vram', ' GB', 1024 ** 3)}\n"
                f"Disk ↓{fmt('read', ' MB/s', 1024 ** 2)}  ↑{fmt('write', ' MB/s', 1024 ** 2)}\n"
                f"Battery {caption}  ·  Uptime {fmt('uptime', ' h', 3600)}  ·  Processes {fmt('processes')}")
        self._hardware.setToolTip(text)
        if hasattr(self, "_metric_detail"):
            self._metric_detail.setText(text)
        if any(snapshot.get(key, -1) is not None and snapshot.get(key, -1) >= 90 for key in ("tmp", "gpu_temp")):
            size = snapshot.get("ram_gb")
            self._hardware.setText(f"High temperature · {size:.0f} GB RAM" if size else "High temperature")
            self._hardware.setStyleSheet("color:#FFC107;background:transparent")

    def refresh_weather(self, *, force=False):
        city = self.preferences.city
        selection = self.preferences.weather_provider
        providers = ("weatherapi", "openweather") if selection == "auto" else (selection,)
        pools = [(provider, get_api_keys(provider)[:3]) for provider in providers] if self.preferences.weather_enabled and city else []
        pools = [(provider, keys) for provider, keys in pools if keys]
        fingerprints = tuple((provider, sha256("\0".join(keys).encode()).digest()) for provider, keys in pools)
        identity = (city, selection, fingerprints) if pools else None
        if identity != self._weather_key:
            self._weather_key = identity
            self._weather_report = self._weather_stamp = None
            self._weather_status = ""
        if not identity:
            key_label = WEATHER_PROVIDERS[selection] if selection != "auto" else "OpenWeather or WeatherAPI.com"
            self._weather_status = ("Weather is off. Enable it in HUD appearance." if not self.preferences.weather_enabled
                                    else "Set a city in HUD appearance." if not city else f"Add a key for {key_label} in API Management.")
            self._display_weather()
            return
        interval = 10 if force else 300 if self._weather_status or (self._weather_report and self._weather_report.forecast_error) else 900
        if self._weather_pending or (self._weather_stamp is not None and monotonic() - self._weather_stamp < interval):
            return
        self._weather_pending = True
        self._weather_status = "Updating weather…"
        self._display_weather()

        def worker():
            report, errors = None, []
            for provider, keys in pools:
                fetch = fetch_weatherapi if provider == "weatherapi" else fetch_weather
                for key in keys:
                    try:
                        report = fetch(city, key)
                        break
                    except WeatherError as exc:
                        detail = str(exc)
                        if detail not in errors:
                            errors.append(detail)
                        if exc.code not in {401, 403, 429}:
                            break
                if report:
                    break
            try:
                self.weather_results.emit(identity, report, "" if report else " ".join(errors))
            except RuntimeError:
                pass

        Thread(target=worker, name="JarvisWeather", daemon=True).start()

    def _apply_weather(self, identity, report, error):
        self._weather_pending = False
        if identity != self._weather_key:
            self.refresh_weather()
            return
        self._weather_stamp = monotonic()
        self._weather_status = error
        if report is not None:
            self._weather_report = report
        self._display_weather()

    def _display_weather(self):
        report = self._weather_report
        status = self._weather_status
        if report and status and self._weather_stamp is not None:
            status = "Last available report · " + status
        summary = f"{report.temperature:.0f} °C · {report.condition}" if report else status
        self._weather.setText(summary)
        self._weather.setToolTip(" · ".join(filter(None, (report.city if report else "", status))))
        if self._forecast_dialog:
            self._forecast_dialog.set_report(report, status)

    def weather_snapshot(self):
        report = self._weather_report
        if not report:
            return None
        return {"city": report.city, "temperature": report.temperature, "condition": report.condition,
                "observed": report.observed.isoformat(), "provider": report.provider, "aqi": report.aqi_index,
                "feels_like": report.feels_like, "humidity": report.humidity, "wind_kmh": report.wind_kmh,
                "pm25": report.pm25, "stale": bool(self._weather_status),
                "hours": [{"time": point.time.strftime("%H:%M"), "temp": point.temperature} for point in report.next_day]}

    def _open_forecast(self):
        if self._forecast_dialog:
            self._forecast_dialog.raise_()
            return
        win = self.window_owner
        provider = self.preferences.weather_provider
        dialog = WeatherForecastDialog(win, win.on_weather_broadcast, self.open_preferences,
                                       lambda: win._open_api_key_settings(provider=provider if provider != "auto" else "weatherapi"),
                                       refresh=lambda: self.refresh_weather(force=True))
        self._forecast_dialog = dialog
        dialog.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        dialog.finished.connect(lambda _: setattr(self, "_forecast_dialog", None))
        self.refresh_weather()
        self._display_weather()
        dialog.show()

    def check_providers(self):
        if self._provider_busy:
            return
        self._provider_busy = True
        self._show_providers(provider_details())

        def worker():
            try:
                results = check_connections()
            except Exception:
                results = {}
            try:
                self.connection_results.emit(results)
            except RuntimeError:
                pass

        Thread(target=worker, name="JarvisHudHealth", daemon=True).start()

    def _apply_connection_results(self, results):
        self._provider_busy = False
        self._provider_last = monotonic()
        engine = self._provider_rows.get("system")
        self._provider_rows = results
        if engine:
            self._provider_rows["system"] = engine
        self._show_providers(provider_details())

    def note_voice_status(self, message):
        if message == "JARVIS voice output ready.":
            self._provider_rows["system"] = {"status": "VALID", "detail": "System speech engine initialized."}
            self.boot_status("voice", "Voice engine ready")
        elif message.startswith(("System speech unavailable", "Voice output initialization failed")):
            self._provider_rows["system"] = {"status": "FAILED", "detail": message}
            self.boot_status("voice", "System speech unavailable")
        elif message.startswith("Studio voice unavailable"):
            key = "elevenlabs" if "ElevenLabs" in self._engine.text() else "studio"
            source = provider_details()[key]
            self._provider_rows[key] = {"status": "FAILED", "detail": message,
                                        "fingerprint": source["fingerprint"]}
        elif message in {"Studio voice PCM playback complete.", "ElevenLabs voice PCM playback complete."}:
            key = "elevenlabs" if message.startswith("ElevenLabs") else "studio"
            source = provider_details()[key]
            self._provider_rows[key] = {"status": "VALID", "detail": message,
                                        "fingerprint": source["fingerprint"],
                                        "checked": datetime.now().strftime("%H:%M:%S")}
        else:
            return
        self._show_providers(provider_details())

    def _show_providers(self, configured):
        for key, (dot, status, caption) in self._providers.items():
            row = configured[key]
            checked = self._provider_rows.get(key, {})
            if key != "system" and checked.get("fingerprint") != row.get("fingerprint"):
                checked = {}
            if row.get("configured") or key == "system":
                value = checked.get("status", "")
            else:
                value = ""
            if self._provider_busy and row["configured"]:
                text = "Checking"
                colour = "#FFC107"
            elif value == "VALID":
                delay = checked.get("latency")
                text = f"{delay} ms" if delay is not None else "Ready"
                colour = "#00FF88"
            elif value == "AUTHENTICATED":
                text, colour = "Key verified", "#FFC107"
            elif value:
                text, colour = value.replace("_", " ").title(), "#FF304F"
            elif key == "system":
                text, colour = "Awaiting engine", SOFT
            else:
                text, colour = ("Disabled" if row["disabled"] else "Configured" if row["configured"] else "Set up"), SOFT
            status.setText(text)
            dot.setStyleSheet(f"background:transparent; color:{colour}")
            tip = " · ".join(str(item) for item in (row["model"], checked.get("detail"), checked.get("checked")) if item)
            caption.setToolTip(tip)
            status.setToolTip(tip)

    def task_event(self, key, name, state, detail=""):
        previous = self._event_lines.get(key, (name, state, monotonic(), ""))
        started = previous[2]
        self._event_lines[key] = (name, state, started, detail)
        while len(self._event_lines) > 12:
            self._event_lines.pop(next(iter(self._event_lines)))
        active = [value for value in self._event_lines.values() if value[1] == "running"]
        latest = (active or list(self._event_lines.values()))[-1]
        title, status, started, note = latest
        colour = {"running": CYAN, "complete": "#00FF88", "failed": RED, "cancelled": "#FFC107"}.get(status, SOFT)
        self._active_task.setStyleSheet(f"color:{colour};background:transparent")
        self._active_task.setText(f"{title} · {status.capitalize()}" + (f" · {monotonic() - started:.1f}s" if status != "running" else ""))
        self._active_task.setToolTip(note)
        self._active_task.show()
        self._task_progress.setVisible(status == "running")
        if status == "running":
            progress = re.fullmatch(r"Step (\d+) of (\d+)", note)
            if progress:
                self._task_progress.setRange(0, int(progress[2]))
                self._task_progress.setValue(int(progress[1]) - 1)
            else:
                self._task_progress.setRange(0, 0)
        self._update_task_history()

    def _update_task_history(self):
        if hasattr(self, "_task_history"):
            self._task_history.clear()
            for title, status, started, _ in reversed(tuple(self._event_lines.values())):
                duration = f" · started {monotonic() - started:.1f}s ago" if status == "running" else ""
                self._task_history.addItem(f"{title} · {status.capitalize()}{duration}")
