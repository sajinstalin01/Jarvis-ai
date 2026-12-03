"""Layout and interaction for the JARVIS command dashboard."""
from datetime import datetime
from sqlite3 import OperationalError
from pathlib import Path
import os
import platform

from PyQt6.QtCore import QEvent, QSize, Qt, QTimer
from PyQt6.QtGui import QColor, QLinearGradient, QPainter, QPixmap
from PyQt6.QtWidgets import (
    QGridLayout, QHBoxLayout, QInputDialog, QLabel, QPushButton,
    QSizeGrip, QSizePolicy, QStackedWidget, QToolButton, QVBoxLayout, QWidget,
)

from hud_graphics import CYAN, RED, SOFT, TEXT, Panel, Gauge, STATE_COLOURS, STATE_TEXT, font, icon, reactor_geometry


_NAV = (
    ("home", "Dashboard", "home"), ("chat", "AI Chat", "chat"), ("voice", "Voice Mode", "mic"),
    ("pc", "PC Control", "pc"), ("monitor", "System Monitor", "pulse"), ("tools", "Apps & Tools", "grid"),
    ("files", "File Manager", "folder"), ("automation", "Automation", "flow"),
    ("reminders", "Reminders", "bell"), ("memory", "Memory Brain", "memory"),
    ("keys", "API Management", "key"), ("settings", "Settings", "settings"),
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
    widget.setFont(font(9, tone in {"nav", "accent"}))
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
    def __init__(self, window, backdrop: Path):
        super().__init__(window)
        self.window_owner = window
        self._backdrop = QPixmap(str(backdrop))
        self._backdrop_scaled = QPixmap()
        self._backdrop_key = None
        self._buttons = {}
        self._state = "INITIALISING"
        self._current_page = "home"
        self._root = QVBoxLayout(self)
        self._root.setContentsMargins(12, 10, 12, 9)
        self._root.setSpacing(10)
        self.setStyleSheet("""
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
        """)

    def populate(self, stage, chat, composer):
        self._root.addWidget(self._build_header())
        body = QHBoxLayout()
        body.setSpacing(12)
        self._rail = self._build_rail()
        body.addWidget(self._rail)
        self._stack = QStackedWidget()
        self._stack.setMinimumWidth(0)
        self._pages = {"home": self._build_home(stage), "chat": chat}
        for page in self._pages.values():
            self._stack.addWidget(page)
        body.addWidget(self._stack, 1)
        self._root.addLayout(body, 1)
        self._root.addWidget(self._build_dock(composer))
        self.go("home")
        self.refresh()
        timer = QTimer(self)
        timer.timeout.connect(self.refresh)
        timer.start(8000)

    def paintEvent(self, event):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor("#02080f"))
        if not self._backdrop.isNull():
            key = self.size()
            if key != self._backdrop_key:
                self._backdrop_scaled = self._backdrop.scaled(key, Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                                                              Qt.TransformationMode.SmoothTransformation)
                self._backdrop_key = key
            x = (self.width() - self._backdrop_scaled.width()) // 2
            y = (self.height() - self._backdrop_scaled.height()) // 2
            p.drawPixmap(x, y, self._backdrop_scaled)
            shade = QLinearGradient(0, 0, 0, self.height())
            shade.setColorAt(0, QColor(2, 7, 13, 72))
            shade.setColorAt(.63, QColor(2, 8, 13, 10))
            shade.setColorAt(1, QColor(2, 8, 13, 10))
            p.fillRect(self.rect(), shade)

    def _build_header(self):
        win = self.window_owner
        frame = TitlePanel(emphasis=True)
        row = QHBoxLayout(frame)
        row.setContentsMargins(14, 6, 14, 7)
        row.setSpacing(8)
        mark = label("")
        mark.setPixmap(icon("reactor", CYAN).pixmap(34, 34))
        row.addWidget(mark)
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
        top = QHBoxLayout(self._top_tabs)
        top.setSpacing(5)
        top.setContentsMargins(0, 0, 0, 0)
        for key, name, glyph in _NAV:
            if key in {"home", "chat", "pc", "automation", "tools", "memory"}:
                tab = button(name, glyph, lambda _, dest=key: self.go(dest), tone="nav", compact=True)
                tab.setCheckable(True)
                self._buttons.setdefault(key, []).append(tab)
                top.addWidget(tab)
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
        box = QVBoxLayout(frame)
        box.setContentsMargins(10, 11, 10, 11)
        box.setSpacing(7)
        self._rail_buttons = []
        for key, title, symbol in _NAV:
            nav = button(title, symbol, lambda _, dest=key: self.go(dest), tone="nav", compact=True)
            nav.setCheckable(True)
            nav.setMinimumHeight(33)
            nav.setAccessibleName(title)
            nav.setToolTip(title)
            self._rail_buttons.append((nav, title))
            self._buttons.setdefault(key, []).append(nav)
            box.addWidget(nav)
        box.addStretch(1)
        self._rail_credit = label("RolexSir", 9, SOFT)
        box.addWidget(self._rail_credit)
        return frame

    def _build_home(self, stage):
        home = QWidget()
        columns = QHBoxLayout(home)
        columns.setContentsMargins(0, 0, 0, 0)
        columns.setSpacing(12)
        left = QWidget()
        left.setMinimumWidth(238)
        left.setMaximumWidth(380)
        left_col = QVBoxLayout(left)
        left_col.setContentsMargins(0, 0, 0, 0)
        left_col.setSpacing(11)
        welcome = Panel(emphasis=True)
        welcome_body = QVBoxLayout(welcome)
        welcome_body.setContentsMargins(16, 14, 16, 15)
        welcome_body.setSpacing(7)
        self._greeting = label("Good evening.", 17, "#effaff", True)
        self._greeting.setWordWrap(True)
        welcome_body.addWidget(self._greeting)
        hint = label("Use the microphone or type a command below.", 10, SOFT)
        hint.setWordWrap(True)
        welcome_body.addWidget(hint)
        launch_chat = button("Open AI Chat", "chat", lambda: self.go("chat"), tone="accent", compact=True)
        welcome_body.addWidget(launch_chat, 0, Qt.AlignmentFlag.AlignLeft)
        left_col.addWidget(welcome)

        monitor, stats = panel("System Monitor", "pulse")
        rings = QHBoxLayout()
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
        left_col.addWidget(monitor)

        actions, action_box = panel("Quick Actions", "grid", emphasis=True)
        tiles = QGridLayout()
        tiles.setSpacing(7)
        quick = (
            ("Apps", "Open app", "grid", self._open_app),
            ("Web", "Open website", "globe", self._open_website),
            ("Files", "Find files", "search", self._find),
            ("Capture", "Take screenshot", "shot", lambda: self.command("pc screenshot")),
            ("Audio", "Audio devices", "mic", self.window_owner._open_audio_devices),
            ("Display", "Display settings", "settings", lambda: self.command("pc settings display")),
            ("Power", "Shut down", "power", lambda: self.command("pc power shutdown")),
            ("Restart", "Restart PC", "restart", lambda: self.command("pc power restart")),
        )
        for index, (caption, title, name, callback) in enumerate(quick):
            tile = QToolButton()
            tile.setProperty("quickTile", True)
            tile.setProperty("critical", name == "power")
            tile.setFont(font(7.6, True))
            tile.setText(caption)
            tile.setAccessibleName(title)
            tile.setToolTip(title)
            tile.setIcon(icon(name, RED if name == "power" else CYAN))
            tile.setIconSize(QSize(22, 22))
            tile.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextUnderIcon)
            tile.setCursor(Qt.CursorShape.PointingHandCursor)
            tile.setMinimumHeight(66)
            tile.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            tile.clicked.connect(callback)
            tiles.addWidget(tile, index // 4, index % 4)
        action_box.addLayout(tiles)
        left_col.addWidget(actions)
        left_col.addStretch(1)
        columns.addWidget(left, 29)

        center = QWidget()
        middle = QVBoxLayout(center)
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
        columns.addWidget(center, 46)

        right = QWidget()
        right.setMinimumWidth(212)
        right.setMaximumWidth(352)
        right_col = QVBoxLayout(right)
        right_col.setContentsMargins(0, 0, 0, 0)
        right_col.setSpacing(11)
        clock = Panel(emphasis=True)
        time_box = QVBoxLayout(clock)
        time_box.setContentsMargins(15, 9, 15, 9)
        time_box.setSpacing(1)
        self.window_owner._clock_lbl = label("", 23, "#effaff", True)
        self.window_owner._date_lbl = label("", 9.5, SOFT)
        time_box.addWidget(self.window_owner._clock_lbl)
        time_box.addWidget(self.window_owner._date_lbl)
        right_col.addWidget(clock)

        manage = button("Manage", "key", self.window_owner._open_api_key_settings, compact=True)
        models, model_box = panel("AI Models", "memory", emphasis=True, action=manage)
        self._providers = {}
        for key, title in (("gemini", "Google Gemini"), ("groq", "Groq"), ("studio", "Studio Voice")):
            row = QHBoxLayout()
            dot = label("●", 8, CYAN)
            row.addWidget(dot)
            provider_name = label(title, 10)
            provider_name.setMinimumHeight(20)
            row.addWidget(provider_name, 1)
            status = label("Checking", 8.2, SOFT)
            row.addWidget(status)
            self._providers[key] = (dot, status)
            model_box.addLayout(row)
        right_col.addWidget(models)

        voice, voice_box = panel("Voice & Mode", "mic")
        self._engine = label("", 9.5, SOFT)
        self._engine.setWordWrap(True)
        voice_box.addWidget(self._engine)
        row = QHBoxLayout()
        row.addWidget(button("Voice settings", "pulse", self.window_owner._open_providers, compact=True))
        self._voice_chat = button("Start chat", "chat", self._chat_toggle, tone="accent", compact=True)
        row.addWidget(self._voice_chat)
        voice_box.addLayout(row)
        right_col.addWidget(voice)

        view = button("View", "bell", lambda: self.command("tasks list"), compact=True)
        tasks, tasks_box = panel("Current Tasks", "bell", action=view, emphasis=True)
        self._task_lines = []
        for _ in range(3):
            line = label("", 9.2, SOFT)
            line.setWordWrap(True)
            line.setMinimumHeight(21)
            tasks_box.addWidget(line)
            self._task_lines.append(line)
        right_col.addWidget(tasks)
        right_col.addStretch(1)
        columns.addWidget(right, 28)
        return home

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
        for name, glyph, callback in (
            ("File Manager", "folder", lambda: self.go("files")),
            ("Browser", "globe", lambda: self.command("open google", show_chat=False)),
            ("Remote Access", "remote", win._open_remote),
            ("Briefing", "bell", lambda: self.command("briefing", show_chat=False)),
        ):
            item = button("", glyph, callback, compact=True)
            item.setAccessibleName(name)
            item.setToolTip(name)
            row.addWidget(item)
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
        if hasattr(self, "_top_tabs"):
            wide = event.size().width() >= 1120
            self._top_tabs.setVisible(wide)
            self._rail.setFixedWidth(169 if wide else 55)
            self._rail_credit.setVisible(wide)
            for control, title in self._rail_buttons:
                control.setText(title.replace("&", "&&") if wide else "")

    def eventFilter(self, target, event):
        if target is getattr(self, "_hud", None) and event.type() == QEvent.Type.Resize:
            self.position_microphone()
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

    def _style_microphone(self):
        colour = STATE_COLOURS[self._state]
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
        if page in {"memory", "keys", "settings"}:
            {"memory": win._open_memory_panel, "keys": win._open_api_key_settings,
             "settings": win._open_settings_hub}[page]()
            return
        if page not in self._pages:
            widget = self._workspace(page)
            self._pages[page] = widget
            self._stack.addWidget(widget)
        self._current_page = page
        self._stack.setCurrentWidget(self._pages[page])
        for key, controls in self._buttons.items():
            for control in controls:
                control.setChecked(key == page)
        if page == "chat":
            win._input.setFocus(Qt.FocusReason.OtherFocusReason)

    def _workspace(self, page):
        win = self.window_owner
        tabs = {
            "voice": (
                ("Listen once", "mic", self._capture), ("Audio devices", "settings", win._open_audio_devices),
                ("Engine & voice", "pulse", win._open_providers), ("Voice chat", "chat", self._chat_toggle),
                ("Wake word controls", "mic", lambda: self._show_controls()),
                ("Desktop preferences", "settings", win._open_desktop_preferences),
            ),
            "pc": (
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
                ("Plugins", "grid", win._open_plugin_manager), ("Plugin settings", "settings", win._open_plugin_settings),
            ),
            "files": (
                ("Find files", "search", self._find),
                ("Common directories", "folder", lambda: self.command("fm dirs")),
                ("File manager help", "folder", lambda: self.command("fm help")),
                ("Load a file in chat", "chat", lambda: self.go("chat")),
            ),
            "automation": (
                ("Workflows", "flow", lambda: self.command("workflows")),
                ("Workflow schedules", "flow", lambda: self.command("workflow studio schedules")),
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
        for index, (caption, symbol, callback) in enumerate(tabs[page]):
            action = button(caption, symbol, callback, tone="standard")
            action.setMinimumHeight(49)
            grid.addWidget(action, index // 2, index % 2)
        inner.addLayout(grid)
        layout.addWidget(frame)
        layout.addStretch(1)
        return view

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
        if win.ptt_hold and not win._muted:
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
            self._core_status.setStyleSheet(f"color:{STATE_COLOURS[state]}; background:transparent;")
            self._listen.setEnabled(state not in {"MUTED", "LISTENING", "PROCESSING", "SPEAKING"})
            self._style_microphone()

    def refresh_voice(self):
        from providers.registry import selected
        provider, settings = selected("tts")
        if not provider and os.getenv("JARVIS_TTS_PROVIDER", "").casefold() == "studio":
            provider = "studio-tts"
        name = f"Studio voice · {settings.get('voice_id') or 'Gemini'}" if provider == "studio-tts" else "System voice"
        self._engine.setText(name)
        callback = self.window_owner.voice_chat_enabled
        active = bool(callback and callback())
        self._voice_chat.setText("Stop chat" if active else "Start chat")

    def refresh(self):
        from core.api_key_manager import get_api_keys

        now = datetime.now()
        greeting = "Good morning" if now.hour < 12 else "Good afternoon" if now.hour < 18 else "Good evening"
        self._greeting.setText(greeting)
        for key, (dot, status) in self._providers.items():
            configured = bool(get_api_keys("gemini" if key == "studio" else key))
            status.setText("Configured" if configured else "Set up")
            dot.setStyleSheet(f"background:transparent; color:{'#45e6ae' if configured else '#728898'};")
        self.refresh_voice()
        task_provider = getattr(self.window_owner, "dashboard_tasks", None)
        try:
            tasks = task_provider() if task_provider else []
        except OperationalError:
            return  # Retain the last task list while a background writer holds the database.
        for index, line in enumerate(self._task_lines):
            value = f"○  {tasks[index][:72]}" if index < len(tasks) else ("No open tasks" if index == 0 else "")
            line.setText(value)
            line.setVisible(bool(value))

    def update_metrics(self, snapshot):
        for name, gauge in self._gauges.items():
            gauge.set_value(snapshot.get(name))
        ram = snapshot.get("ram_gb")
        self._hardware.setText(f"{platform.system()}  ·  {ram:.0f} GB RAM" if ram else platform.system())
        self._network.setText(f"Network  {max(0, snapshot.get('net', 0) * 1024):,.0f} KB/s")
