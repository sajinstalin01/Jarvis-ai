"""Persistent presentation settings, shared by the dashboard and its settings dialog."""
from dataclasses import asdict, dataclass, replace

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QColor
from PyQt6.QtWidgets import (
    QAbstractItemView, QCheckBox, QColorDialog, QComboBox, QDialog, QDialogButtonBox,
    QDoubleSpinBox, QFormLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem, QPushButton,
    QScrollArea, QSpinBox, QVBoxLayout, QWidget,
)

from memory.config_manager import get_state, save_all
from startup_greeting import DEFAULT_TEMPLATES, ENGINES, named_zone

THEMES = {
    "advanced": ("Advanced Holographic HUD", "#00E5FF", "#02060D"),
    "classic": ("Classic JARVIS UI", "#78D5ED", "#080E16"),
    "red": ("Iron Red HUD", "#FF304F", "#14070C"),
    "blue": ("Cyber Blue HUD", "#009DFF", "#020B19"),
    "purple": ("Purple Neural HUD", "#A855F7", "#10071A"),
    "minimal": ("Minimal Professional UI", "#80EFFF", "#102030"),
    "custom": ("Custom User Theme", "#00E5FF", "#02060D"),
}
QUALITY = {
    "Ultra": (60, 28), "High": (60, 16), "Balanced": (30, 12),
    "Low": (24, 5), "Performance": (15, 0), "Static": (0, 0),
}
WEATHER_PROVIDERS = {"auto": "Automatic", "openweather": "OpenWeather", "weatherapi": "WeatherAPI.com"}


@dataclass(frozen=True)
class HudPreferences:
    theme: str = "advanced"
    accent: str = "#00E5FF"
    background: str = "#02060D"
    quality: str = "Balanced"
    opacity: int = 87
    glow: int = 65
    particle_density: int = 75
    reactor_speed: float = 1.0
    font_size: int = 10
    reduce_motion: bool = False
    startup: bool = True
    startup_voice: bool = True
    startup_sound: bool = False
    startup_engine: str = "gemini"
    startup_morning: str = ""
    startup_afternoon: str = ""
    startup_evening: str = ""
    timezone: str = ""
    helmet: bool = True
    earth: bool = True
    clock_24h: bool = False
    address: str = "Sir"
    city: str = ""
    weather_enabled: bool = False
    task_console: bool = True
    task_console_external: bool = False
    weather_provider: str = "auto"
    style: str = "Polished and concise"
    hidden: tuple = ()
    shortcuts: tuple = ()
    actions: tuple = ()
    custom_dock: tuple = ()

    @property
    def colours(self):
        if self.theme == "custom":
            return self.accent, self.background
        _, accent, background = THEMES[self.theme]
        return accent, background

    @property
    def animation(self):
        if self.reduce_motion or self.theme == "minimal":
            return 0, 0
        fps, count = QUALITY[self.quality]
        return fps, round(count * self.particle_density / 100)

    @classmethod
    def load(cls):
        data = get_state().get("holographic_hud", {})
        if not isinstance(data, dict):
            return cls()
        base = cls()
        values = {}
        for key, default in asdict(base).items():
            value = data.get(key, default)
            if key == "custom_dock":
                rows = value if isinstance(value, (list, tuple)) else ()
                value = tuple(tuple(row) for row in rows[:30]
                              if isinstance(row, (list, tuple)) and len(row) == 4
                              and all(isinstance(item, str) for item in row))
            elif isinstance(default, tuple):
                value = tuple(x for x in value if isinstance(x, str)) if isinstance(value, (list, tuple)) else ()
            elif isinstance(default, str) and isinstance(value, str):
                value = value.strip()[:(180 if key in {"startup_morning", "startup_afternoon", "startup_evening"} else 70)]
            elif type(value) is not type(default):
                value = default
            values[key] = value
        if "weather_enabled" not in data:
            values["weather_enabled"] = bool(values["city"])
        for key, choices in (("theme", THEMES), ("quality", QUALITY), ("startup_engine", ENGINES),
                             ("weather_provider", WEATHER_PROVIDERS)):
            if values[key] not in choices:
                values[key] = getattr(base, key)
        for key in ("accent", "background"):
            if not QColor(values[key]).isValid():
                values[key] = getattr(base, key)
        for key, low, high in (("opacity", 35, 100), ("glow", 0, 100), ("particle_density", 0, 100),
                               ("font_size", 8, 14), ("reactor_speed", .2, 2.5)):
            values[key] = max(low, min(high, values[key]))
        return cls(**values)

    def save(self):
        save_all(holographic_hud=asdict(self))


class HudSettings(QDialog):
    def __init__(self, current, routes, actions, shortcuts, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Holographic HUD settings")
        self.resize(480, 668)
        self.preferences = current
        outer = QVBoxLayout(self)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        body = QWidget()
        self.form = QFormLayout(body)
        scroll.setWidget(body)
        outer.addWidget(scroll)
        self.options = {}

        def add(key, title, widget, read):
            self.options[key] = read
            self.form.addRow(title, widget)

        for key, title, choices in (("theme", "Interface", [(k, v[0]) for k, v in THEMES.items()]),
                                    ("quality", "Animation quality", [(k, k) for k in QUALITY]),
                                    ("startup_engine", "Startup speech engine", list(ENGINES.items())),
                                    ("weather_provider", "Weather provider", list(WEATHER_PROVIDERS.items()))):
            combo = QComboBox()
            for data, display in choices:
                combo.addItem(display, data)
            combo.setCurrentIndex(combo.findData(getattr(current, key)))
            add(key, title, combo, combo.currentData)
        for key, title in (("accent", "Custom accent"), ("background", "Custom background")):
            entry = QPushButton(getattr(current, key))

            def choose(_, target=entry):
                colour = QColorDialog.getColor(QColor(target.text()), self)
                if colour.isValid():
                    target.setText(colour.name().upper())

            entry.clicked.connect(choose)
            add(key, title, entry, entry.text)
        for key, title, low, high in (
            ("font_size", "Interface font size", 8, 14), ("opacity", "Panel opacity", 35, 100),
            ("glow", "Glow intensity", 0, 100), ("particle_density", "Particle density", 0, 100),
        ):
            field = QSpinBox()
            field.setRange(low, high)
            field.setValue(getattr(current, key))
            add(key, title, field, field.value)
        speed = QDoubleSpinBox()
        speed.setRange(.2, 2.5)
        speed.setSingleStep(.1)
        speed.setValue(current.reactor_speed)
        add("reactor_speed", "Reactor speed", speed, speed.value)
        for key, title in (("address", "Preferred form of address"), ("city", "Weather city"),
                           ("style", "Assistant speaking style")):
            field = QLineEdit(getattr(current, key))
            field.setMaxLength(70)
            if key == "city":
                field.setPlaceholderText("Kochi or 9.93,76.27")
            add(key, title, field, field.text)
        zone = QLineEdit(current.timezone)
        zone.setPlaceholderText("Windows local time, or Asia/Kolkata")
        zone.setMaxLength(70)
        add("timezone", "Clock and greeting time zone", zone, zone.text)
        for period, default in DEFAULT_TEMPLATES.items():
            entry = QLineEdit(getattr(current, "startup_" + period))
            entry.setPlaceholderText(default)
            entry.setMaxLength(180)
            add("startup_" + period, period.capitalize() + " startup message", entry, entry.text)
        hint = QLabel("Message variables: {greeting}, {assistant}, {address}, {time}, {timezone}.")
        hint.setWordWrap(True)
        self.form.addRow(hint)
        self.status = QLabel()
        self.status.setWordWrap(True)
        self.form.addRow(self.status)
        for key, title in (
            ("reduce_motion", "Reduced motion"), ("startup", "Show startup sequence"),
            ("startup_voice", "Speak a startup greeting"), ("startup_sound", "Play the startup chime"),
            ("helmet", "Show the holographic helmet"), ("earth", "Show the Earth horizon"),
            ("clock_24h", "Use a 24-hour clock"), ("weather_enabled", "Show weather forecast"),
            ("task_console", "Open Task Console for new requests"),
            ("task_console_external", "Open each completed report in a Windows console"),
        ):
            field = QCheckBox(title)
            field.setChecked(getattr(current, key))
            add(key, "", field, field.isChecked)
        self._checklist("Sidebar modules", "hidden", routes, current.hidden, invert=True)
        self._checklist("Quick actions", "actions", actions, current.actions)
        self._checklist("Dock shortcuts", "shortcuts", shortcuts, current.shortcuts)
        controls = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        controls.accepted.connect(self.accept)
        controls.rejected.connect(self.reject)
        outer.addWidget(controls)

    def _checklist(self, title, key, entries, selected, *, invert=False):
        view = QListWidget()
        if not invert:
            view.setDragDropMode(QAbstractItemView.DragDropMode.InternalMove)
        view.setMaximumHeight(120)
        rank = {value: i for i, value in enumerate(selected)}
        for name, text in sorted(entries, key=lambda row: rank.get(row[0], len(rank))):
            item = QListWidgetItem(text, view)
            item.setData(Qt.ItemDataRole.UserRole, name)
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable | Qt.ItemFlag.ItemIsDragEnabled)
            enabled = name not in selected if invert else name in selected or not selected
            item.setCheckState(Qt.CheckState.Checked if enabled else Qt.CheckState.Unchecked)
        self.form.addRow(title, view)

        def marks():
            selected = tuple(view.item(i).data(Qt.ItemDataRole.UserRole) for i in range(view.count())
                             if (view.item(i).checkState() == Qt.CheckState.Checked) != invert)
            return selected or (() if invert else ("-",))

        self.options[key] = marks

    def accept(self):
        values = {key: read() for key, read in self.options.items()}
        values["timezone"] = values["timezone"].strip()
        if values["timezone"] and not named_zone(values["timezone"]):
            self.status.setText("Use an IANA time zone such as Asia/Kolkata or leave it blank for Windows local time.")
            return
        updated = replace(self.preferences, **values)
        try:
            updated.save()
        except OSError:
            self.status.setText("Could not save HUD settings. Check the configuration folder permissions.")
            return
        self.preferences = updated
        super().accept()
