"""Desktop UI for Windows tools that need a specific local target."""
from functools import partial
import os
from threading import Event, Thread

import psutil
from PyQt6.QtCore import QDateTime, Qt, pyqtSignal
from PyQt6.QtWidgets import (
    QAbstractItemView, QComboBox, QDateTimeEdit, QDialog, QFormLayout, QHBoxLayout, QHeaderView, QInputDialog, QLabel,
    QLineEdit, QPushButton, QSpinBox, QTabWidget, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
)

from core import windows_tools as tools


class WindowsToolsDialog(QDialog):
    completed = pyqtSignal(object, bool, object)

    def __init__(self, parent, manager, operator, task_started, task_finished, paused):
        super().__init__(parent)
        self.manager = manager
        self.operator = operator
        self.task_started = task_started
        self.task_finished = task_finished
        self.paused = paused
        self.setWindowTitle("JARVIS Windows Tools")
        self.resize(770, 465)
        self._work = None
        self._pages = {}
        self._inventory = {}
        layout = QVBoxLayout(self)
        self._tabs = QTabWidget()
        layout.addWidget(self._tabs, 1)
        self._input_tab()
        self._inventory_tab("Processes", ("Process", "PID", "Kind", "RAM MiB"),
                            tools.process_rows, ("End", "Suspend", "Resume"))
        self._inventory_tab("Hardware", ("Device", "Class", "Status", "Instance ID"),
                            tools.device_rows, ("Enable", "Disable"))
        self._clock_tab()
        self._network_tab()
        self._settings_tab()
        self._tools_tab()
        self._feedback = QLabel()
        self._feedback.setTextFormat(Qt.TextFormat.PlainText)
        self._feedback.setWordWrap(True)
        self._feedback.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        layout.addWidget(self._feedback)
        self.completed.connect(self._complete)
        self.finished.connect(lambda _: self.cancel())
        self._tabs.currentChanged.connect(lambda _: self._load_inventory())

    def _page(self, name):
        widget = QWidget()
        layout = QVBoxLayout(widget)
        self._pages[name.casefold()] = widget
        self._tabs.addTab(widget, name)
        return layout

    @staticmethod
    def _buttons(layout, *actions):
        row = QHBoxLayout()
        for caption, action in actions:
            button = QPushButton(caption)
            button.clicked.connect(action)
            row.addWidget(button)
        row.addStretch()
        layout.addLayout(row)

    def _status(self, text):
        self._feedback.setText(text)
        return text

    def open_page(self, page, *, load_inventory=True):
        self._tabs.blockSignals(True)
        try:
            self._tabs.setCurrentWidget(self._pages[page])
        finally:
            self._tabs.blockSignals(False)
        self.show()
        self.raise_()
        if page == "tools":
            self._refresh_capability()
        if load_inventory:
            self._load_inventory()

    def _settings_tab(self):
        from core.windows_settings import ALIASES, PAGE_IDS

        layout = self._page("Settings")
        form = QFormLayout()
        self.setting_page = QComboBox()
        self.setting_page.setEditable(True)
        self.setting_page.addItems(["home", *sorted((set(ALIASES) | PAGE_IDS) - {"home"})])
        form.addRow("Windows Settings page", self.setting_page)
        self.setting_name = QComboBox()
        self.setting_name.setEditable(True)
        self.setting_name.lineEdit().setPlaceholderText("Exact switch label in Windows Settings")
        self.setting_page.currentTextChanged.connect(lambda _: self.setting_name.clear())
        form.addRow("Switch", self.setting_name)
        layout.addLayout(form)
        self._buttons(layout, ("Control Panel", lambda: self._launch_windows("control.exe")),
                      ("Open page", lambda: self._status(self.operator.settings(self.setting_page.currentText()))),
                      ("Read switches", lambda: self.read_switches(self.setting_page.currentText())),
                      ("Turn on", lambda: self.change_switch(self.setting_page.currentText(), self.setting_name.currentText(), True)),
                      ("Turn off", lambda: self.change_switch(self.setting_page.currentText(), self.setting_name.currentText(), False)))
        layout.addStretch()

    def read_switches(self, page):
        from core.windows_settings import page_id
        slug = page_id(page)
        if not slug:
            return self._status("Choose a specific Windows Settings page.")
        if self.paused() or not self.manager.permissions.has("system_settings"):
            return self._status("Resume commands and enable System settings to read switches.")
        self.setting_page.setCurrentText(page)

        def display(rows):
            if page_id(self.setting_page.currentText()) != slug:
                return "The selected Settings page changed. Read its switches again."
            self.setting_name.clear()
            for label, state, available in rows:
                if available and self.setting_name.findText(label) < 0:
                    self.setting_name.addItem(label)
            lines = [f"{name} — {state}" + ("" if available else " (disabled)") for name, state, available in rows]
            return "\n".join(lines) or "Windows exposed no named switches on this page."

        return self._run("Read Windows switches", lambda stop: tools.list_windows_switches(
            slug, lambda: stop() or not self.manager.permissions.has("system_settings")), display)

    def _tools_tab(self):
        from app_permissions import PERMISSION_INFO
        layout = self._page("Tools")
        self.capability = QComboBox()
        for key, info in PERMISSION_INFO.items():
            self.capability.addItem(info["label"], key)
        layout.addWidget(self.capability)
        detail = QLabel()
        detail.setWordWrap(True)
        layout.addWidget(detail)
        def refresh():
            key = self.capability.currentData()
            state = "On" if self.manager.permissions.has(key) else "Off"
            detail.setText(f"{state} · {PERMISSION_INFO[key]['description']}")
        def switch(enabled):
            verb = "enable" if enabled else "disable"
            self._status(self.manager.handle_command(f"{verb} permission {self.capability.currentData()}"))
            refresh()
        self.capability.currentIndexChanged.connect(refresh)
        self._tabs.currentChanged.connect(lambda _: refresh() if self._tabs.currentWidget() is self._pages["tools"] else None)
        self._refresh_capability = refresh
        self._buttons(layout, ("Enable tool", lambda: switch(True)), ("Disable tool", lambda: switch(False)))
        layout.addStretch()
        refresh()

    def change_switch(self, page, name, enabled):
        from core.windows_settings import page_id

        slug = page_id(page)
        if not slug or not name.strip() or len(name) > 120:
            return self._status("Choose a known page and enter the switch label displayed by Windows.")
        self.setting_page.setCurrentText(page)
        self.setting_name.setCurrentText(name)
        action = "on" if enabled else "off"
        if self._approve("system_settings", "Change Windows setting", f"Turn {name} {action} on the {page} page?"):
            return self._run(f"Set {name} {action}", lambda stop: tools.set_windows_switch(
                slug, name, enabled, lambda: stop() or not self.manager.permissions.has("system_settings")))
        return self._feedback.text()

    def _load_inventory(self):
        key = self._tabs.tabText(self._tabs.currentIndex()).casefold()
        if self._work is None and key in self._inventory and self._inventory[key][0].rowCount() == 0:
            self._refresh(key)

    def _launch_windows(self, name):
        if self.paused():
            return self._status("Resume commands to open Windows tools.")
        if not self.manager.permissions.has("app_launch"):
            return self._status("Enable Launch installed apps in JARVIS permissions.")
        try:
            os.startfile(str(tools.windows_program(name)))
        except (OSError, AttributeError) as error:
            return self._status(str(error))
        return self._status("Windows accepted the launch request.")

    def open_keyboard(self):
        return self._launch_windows("osk.exe")

    def _input_tab(self):
        layout = self._page("Input")
        fields = QFormLayout()
        coordinates = QHBoxLayout()
        self._x, self._y = QSpinBox(), QSpinBox()
        for axis, control in (("X ", self._x), ("Y ", self._y)):
            control.setRange(-65536, 65535)
            control.setPrefix(axis)
            coordinates.addWidget(control)
        fields.addRow("Desktop coordinates", coordinates)
        self._steps = QSpinBox()
        self._steps.setRange(1, 20)
        self._steps.setValue(3)
        fields.addRow("Wheel steps", self._steps)
        layout.addLayout(fields)
        self._buttons(layout, *((label, partial(self._mouse, action)) for label, action in (
            ("Move", "move"), ("Left click", "click"), ("Right click", "right click"),
            ("Double click", "double click"), ("Middle click", "middle click"))))
        self._buttons(layout, ("Scroll up", partial(self._scroll, 1)), ("Scroll down", partial(self._scroll, -1)),
                      ("Scroll left", partial(self._scroll, -1, True)), ("Scroll right", partial(self._scroll, 1, True)),
                      ("On-screen keyboard", self.open_keyboard))
        background = QFormLayout()
        self._target = QLineEdit()
        self._field = QLineEdit()
        self._text = QLineEdit()
        self._text.setMaxLength(1000)
        background.addRow("Exact background window title", self._target)
        background.addRow("Edit field label (optional)", self._field)
        background.addRow("Text to append", self._text)
        layout.addLayout(background)
        self._buttons(layout, ("Type in background", self._type_selected),
                      ("Choose window…", self._choose_window),
                      ("Enable typing", partial(self._grant, "type_text")))
        layout.addStretch()

    def _mouse(self, action):
        if self.paused():
            return self._status("Resume commands to use desktop input.")
        self._status(self.operator.mouse(action, self._x.value(), self._y.value()))

    def _scroll(self, direction, horizontal=False):
        if self.paused():
            return self._status("Resume commands to use desktop input.")
        try:
            if not self.manager.permissions.has("desktop_input"):
                raise PermissionError("Enable desktop input in JARVIS permissions.")
            x, y = self._x.value(), self._y.value()
            mouse = self.operator.gui()
            if not self.operator._screen_contains(mouse, x, y):
                raise ValueError("Coordinates must be inside the virtual desktop.")
            mouse.moveTo(x, y)
        except Exception as error:
            return self._status(str(error))
        return self._status(self.operator.scroll(direction * self._steps.value(), horizontal=horizontal))

    def _type_selected(self):
        return self.type_background(self._target.text(), self._field.text(), self._text.text())

    def _choose_window(self):
        try:
            titles = list(dict.fromkeys(window.title for window in self.operator.winlist()))
        except (RuntimeError, OSError, ImportError) as error:
            return self._status(str(error))
        if not titles:
            return self._status("No windows are available.")
        title, accepted = QInputDialog.getItem(self, "Background window", "Choose the target window", titles, editable=False)
        if accepted:
            self._target.setText(title)
            self._field.clear()

    def type_background(self, window, field, value):
        window, field = window.strip(), field.strip()
        if not window or not value.strip():
            return self._status("Enter a window title and the text to append.")
        if self._approve("type_text", "Type in background", f"Append {len(value)} characters in {window}?"):
            return self._run("Background typing", lambda stop: tools.background_type(window, field, value, stop))
        return self._feedback.text()

    def _inventory_tab(self, name, headers, reader, actions):
        key = name.casefold()
        layout = self._page(name)
        search = QLineEdit()
        search.setPlaceholderText(f"Filter {key}")
        table = QTableWidget(0, len(headers))
        table.setHorizontalHeaderLabels(headers)
        table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        search.textChanged.connect(partial(self._filter, table))
        layout.addWidget(search)
        layout.addWidget(table)
        self._inventory[key] = table, reader, search
        program = ("Open Task Manager", "Taskmgr.exe") if key == "processes" else ("Open Device Manager", "devmgmt.msc")
        self._buttons(layout, ("Refresh", partial(self._refresh, key)),
                      *((name, partial(self._inventory_action, key, name)) for name in actions),
                      (program[0], partial(self._launch_windows, program[1])),
                      ("Enable controls", partial(self._grant, self._inventory_permission(key))))
        if key == "processes":
            self._buttons(layout, ("Open installed app…", self._open_app))

    def _open_app(self):
        if self.paused():
            return self._status("Resume commands to open apps.")
        name, accepted = QInputDialog.getText(self, "Open installed app", "Application name")
        if accepted and name.strip():
            return self._status(self.manager.open_known_app(name.strip())[1])

    @staticmethod
    def _inventory_permission(key):
        return "process_control" if key == "processes" else "hardware_control"

    def _grant(self, permission):
        self._status(self.manager.handle_command(f"grant permission {permission}"))

    def _filter(self, table, value):
        needle = value.strip().casefold()
        table.clearSelection()
        for index in range(table.rowCount()):
            table.setRowHidden(index, not any(needle in table.item(index, col).text().casefold()
                                              for col in range(table.columnCount())))

    def _refresh(self, key):
        if key == "processes" and not self.manager.permissions.has("app_list"):
            self._inventory[key][0].setRowCount(0)
            return self._status("Enable Read Apps in JARVIS permissions to list processes.")
        _, reader, _ = self._inventory[key]
        self._run(f"List {key}", lambda _: reader(), partial(self._populate, key))

    def show_processes(self, group=""):
        _, _, search = self._inventory["processes"]
        search.setText(group)
        self._refresh("processes")
        return self._feedback.text()

    def request_process(self, action, target):
        if not self.manager.permissions.has("app_list"):
            return self._status("Enable Read Apps in JARVIS permissions to look up processes.")
        if not self.manager.permissions.has("process_control"):
            return self._status("Enable the process control tool in JARVIS first.")
        def select(row):
            self._apply_process(row, action)
            return self._feedback.text()
        return self._run("Identify process", lambda _: tools.find_process(tools.process_rows(), target), select)

    def _apply_process(self, row, action):
        detail = f"{action} {row.name} (PID {row.pid})? Save any open work first."
        if self._approve("process_control", action, detail):
            def apply(stop):
                if stop() or not self.manager.permissions.has("process_control"):
                    raise InterruptedError("Process control cancelled.")
                return tools.process_action(row, action)
            return self._run(f"{action} {row.name}", apply)
        return self._feedback.text()

    def _populate(self, key, rows):
        table, _, filter_field = self._inventory[key]
        table.setRowCount(len(rows))
        for index, entry in enumerate(rows):
            cells = ((entry.name, str(entry.pid), entry.kind, f"{entry.memory / 1048576:.1f}")
                     if key == "processes" else (entry.name, entry.category, entry.status, entry.identifier))
            for col, value in enumerate(cells):
                item = QTableWidgetItem(value)
                item.setData(Qt.ItemDataRole.UserRole, entry)
                item.setToolTip(value)
                table.setItem(index, col, item)
        self._filter(table, filter_field.text())
        return f"{len(rows)} {key} listed."

    def _inventory_action(self, key, action):
        table, _, _ = self._inventory[key]
        selection = table.selectedItems()
        if not selection:
            return self._status("Select a row first.")
        row = selection[0].data(Qt.ItemDataRole.UserRole)
        if key == "processes":
            return self._apply_process(row, action)
        else:
            detail = f"{action} {row.name}?\n\n{row.identifier}\n\nThis may affect connected apps or devices."
            operation = partial(tools.change_device, row, action == "Enable")
        if self._approve(self._inventory_permission(key), action, detail):
            return self._run(f"{action} {row.name}", lambda _: operation())
        return self._feedback.text()

    def _clock_tab(self):
        layout = self._page("Clock")
        self._clock = QDateTimeEdit(QDateTime.currentDateTime())
        self._clock.setDisplayFormat("yyyy-MM-dd HH:mm:ss")
        self._clock.setCalendarPopup(True)
        form = QFormLayout()
        form.addRow("Windows local date and time", self._clock)
        layout.addLayout(form)
        self._buttons(layout, ("Set Windows clock", lambda: self.change_clock(self._clock.dateTime().toPyDateTime())),
                      ("Use current time", lambda: self._clock.setDateTime(QDateTime.currentDateTime())),
                      ("Date and time settings", self._date_settings),
                      ("Enable controls", partial(self._grant, "system_clock")))
        layout.addStretch()

    def change_clock(self, value):
        if self._approve("system_clock", "Set Windows clock", f"Set local time to {value:%Y-%m-%d %H:%M:%S}?"):
            return self._run("Set Windows clock", lambda _: tools.set_clock(value))
        return self._feedback.text()

    def _date_settings(self):
        if self.paused() or not self.manager.permissions.has("system_settings"):
            return self._status("Resume commands and enable System settings in JARVIS permissions.")
        try:
            os.startfile("ms-settings:dateandtime")
        except (OSError, AttributeError) as error:
            return self._status(str(error))
        return self._status("Opened Windows Date & time settings.")

    def _network_tab(self):
        layout = self._page("Network")
        layout.addWidget(QLabel("Measure a 5 MB download and a 1 MB upload using Cloudflare."))
        self._buttons(layout, ("Check internet speed", self.test_network),
                      ("Current network activity", lambda: self._run("Current network activity", tools.network_activity)),
                      ("Cancel check", self.cancel))
        layout.addStretch()

    def test_network(self):
        return self._run("Internet speed", tools.internet_speed)

    def _approve(self, permission, title, detail):
        if self.paused():
            self._status("Resume commands to use Windows controls.")
            return False
        if self._work is not None:
            self._status("Wait for the current Windows tool to finish.")
            return False
        allowed, reason = self.operator.approve(permission, title, detail)
        if not allowed:
            self._status(reason)
        return allowed

    def cancel(self):
        if self._work is not None:
            self._work[0].set()

    def _run(self, title, operation, present=str):
        if self._work is not None:
            return self._status("Wait for the current Windows tool to finish.")
        stop = Event()
        key = self.task_started(title, "Waiting for Windows or the network.")
        self._work = (stop, key, title, present)
        self._status(f"{title} in progress…")

        def work():
            try:
                if stop.is_set():
                    raise InterruptedError("Cancelled.")
                ok, result = True, operation(stop.is_set)
            except (OSError, RuntimeError, ValueError, psutil.Error) as error:
                ok, result = False, str(error)
            except Exception as error:
                ok, result = False, f"The operation could not finish ({type(error).__name__})."
            try:
                self.completed.emit(stop, ok, result)
            except RuntimeError:
                pass  # The desktop closed while the worker was running.

        Thread(target=work, name="JarvisWindowsTool", daemon=True).start()
        return self._feedback.text()

    def _complete(self, stop, ok, result):
        if self._work is None or self._work[0] is not stop:
            return
        _, key, title, present = self._work
        self._work = None
        cancelled = stop.is_set()
        if cancelled and ok and not isinstance(result, str):
            # A cancelled inventory lookup must never schedule a follow-up mutation.
            state, feedback = "cancelled", "Request cancelled."
        elif ok:
            state, feedback = "complete", present(result)
        else:
            state, feedback = ("cancelled" if cancelled else "failed"), str(result)
        self._status(feedback)
        self.task_finished(key, title, state, feedback)
