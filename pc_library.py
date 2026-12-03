"""Native drive browser and installed-app picker for the JARVIS desktop."""
import os
from pathlib import Path
from threading import Thread

from PyQt6.QtCore import QDir, QModelIndex, QUrl, pyqtSignal
from PyQt6.QtGui import QDesktopServices, QFileSystemModel
from PyQt6.QtWidgets import (
    QApplication, QCheckBox, QHBoxLayout, QLabel, QLineEdit, QListWidget, QPushButton,
    QTreeView, QVBoxLayout, QWidget,
)


class DriveBrowser(QWidget):
    def __init__(self):
        super().__init__()
        self.model = QFileSystemModel(self)
        self.model.setReadOnly(True)
        self.show_hidden(False)
        self.path = QLineEdit()
        self.path.setAccessibleName("Folder path")
        self.path.returnPressed.connect(lambda: self.navigate(self.path.text()))
        self.notice = QLabel()
        self.notice.setWordWrap(True)
        self.tree = QTreeView()
        self.tree.setModel(self.model)
        self.tree.setRootIsDecorated(False)
        self.tree.setAlternatingRowColors(True)
        self.tree.doubleClicked.connect(self.open_item)
        self.tree.setColumnWidth(0, 360)
        bar = QHBoxLayout()

        def button(text, callback):
            control = QPushButton(text)
            control.clicked.connect(callback)
            bar.addWidget(control)

        button("Drives", self.show_drives)
        button("Home", lambda: self.navigate(Path.home()))
        button("Up", self.up)
        bar.addWidget(self.path, 1)
        button("Go", lambda: self.navigate(self.path.text()))

        footer = QHBoxLayout()
        for title, callback in (("Open selected", self.open_selected), ("Copy path", self.copy_selected)):
            control = QPushButton(title)
            control.clicked.connect(callback)
            footer.addWidget(control)
        hidden = QCheckBox("Show hidden files")
        hidden.toggled.connect(self.show_hidden)
        footer.addWidget(hidden)
        footer.addStretch(1)
        layout = QVBoxLayout(self)
        layout.addLayout(bar)
        layout.addWidget(self.tree, 1)
        layout.addLayout(footer)
        layout.addWidget(self.notice)
        self.navigate(Path.home())

    def show_drives(self):
        self.model.setRootPath("")
        self.tree.setRootIndex(QModelIndex())
        self.path.clear()
        self.path.setPlaceholderText("Choose a drive or enter a folder")
        self.notice.setText("Select a drive to browse it.")

    def show_hidden(self, enabled):
        flags = QDir.Filter.AllEntries | QDir.Filter.NoDotAndDotDot
        if enabled:
            flags |= QDir.Filter.Hidden | QDir.Filter.System
        self.model.setFilter(flags)

    def navigate(self, value):
        try:
            path = Path(str(value)).expanduser().resolve(strict=True)
            if not path.is_dir():
                self.notice.setText("Enter a folder path or select a file in the list.")
                return
            with os.scandir(path):
                pass
        except (OSError, RuntimeError, ValueError):
            self.notice.setText("This folder is unavailable for your current Windows account.")
            return
        self.path.setText(str(path))
        self.tree.setRootIndex(self.model.setRootPath(str(path)))
        self.notice.clear()

    def up(self):
        if not self.path.text():
            return
        location = Path(self.path.text())
        if location.parent == location:
            self.show_drives()
        else:
            self.navigate(location.parent)

    def open_selected(self):
        self.open_item(self.tree.currentIndex())

    def open_item(self, index):
        if not index.isValid():
            return
        path = self.model.filePath(index)
        if self.model.isDir(index):
            self.navigate(path)
        elif not QDesktopServices.openUrl(QUrl.fromLocalFile(path)):
            self.notice.setText("Windows could not open the selected file.")

    def copy_selected(self):
        index = self.tree.currentIndex()
        if index.isValid():
            QApplication.clipboard().setText(QDir.toNativeSeparators(self.model.filePath(index)))
            self.notice.setText("Copied the path.")


class InstalledAppsBrowser(QWidget):
    ready = pyqtSignal(object, str)

    def __init__(self, scan, launch):
        super().__init__()
        self.scan = scan
        self.launch = launch
        self.names = []
        self.running = False
        self.search = QLineEdit()
        self.search.setPlaceholderText("Filter installed desktop and Store apps")
        self.search.textChanged.connect(self.render)
        self.apps = QListWidget()
        self.apps.itemActivated.connect(lambda _: self.launch_selected())
        self.notice = QLabel()
        self.notice.setWordWrap(True)
        self.refresh = QPushButton("Refresh apps")
        self.refresh.clicked.connect(lambda: self.reload(True))
        go = QPushButton("Launch selected")
        go.clicked.connect(self.launch_selected)
        toolbar = QHBoxLayout()
        toolbar.addWidget(self.search, 1)
        toolbar.addWidget(self.refresh)
        toolbar.addWidget(go)
        layout = QVBoxLayout(self)
        layout.addLayout(toolbar)
        layout.addWidget(self.apps, 1)
        layout.addWidget(self.notice)
        self.ready.connect(self.loaded)
        self.reload(False)

    def reload(self, force):
        if self.running or not self.scan:
            return
        self.running = True
        self.refresh.setEnabled(False)
        self.notice.setText("Reading Windows' installed apps…")

        def worker():
            try:
                names = self.scan(force)
                message = "" if names else "Windows returned no registered applications."
            except (PermissionError, OSError, RuntimeError) as exc:
                names, message = [], str(exc)
            try:
                self.ready.emit(names, message)
            except RuntimeError:
                pass

        Thread(target=worker, name="JarvisInstalledApps", daemon=True).start()

    def loaded(self, names, message):
        self.running = False
        self.refresh.setEnabled(True)
        self.names = list(names)
        self.render()
        self.notice.setText(message or f"{len(self.names):,} registered apps.")

    def render(self):
        query = self.search.text().casefold().strip()
        self.apps.clear()
        self.apps.addItems([text for text in self.names if query in text.casefold()])

    def launch_selected(self):
        entry = self.apps.currentItem()
        if entry:
            name = " ".join(entry.text().split())
            self.launch(name)
