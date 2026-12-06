"""Native drive browser and installed-app picker for the JARVIS desktop."""
import os
from pathlib import Path
from threading import Thread

from PyQt6.QtCore import QDir, QModelIndex, Qt, QUrl, pyqtSignal
from PyQt6.QtGui import QDesktopServices, QFileSystemModel
from PyQt6.QtWidgets import (
    QApplication, QCheckBox, QFileDialog, QHBoxLayout, QInputDialog, QLabel, QLineEdit, QListWidget, QMenu, QMessageBox, QPushButton,
    QTreeView, QVBoxLayout, QWidget,
)


class DriveBrowser(QWidget):
    operation_finished = pyqtSignal(str)

    def __init__(self, paused=lambda: False):
        super().__init__()
        self.paused = paused
        self.busy = False
        self.operation_finished.connect(self._finished)
        self.model = QFileSystemModel(self)
        self.model.setReadOnly(True)
        self.show_hidden(False)
        self.path = QLineEdit()
        self.path.setAccessibleName("Folder path")
        self.path.returnPressed.connect(lambda: self.navigate(self.path.text()))
        self.notice = QLabel()
        self.notice.setTextFormat(Qt.TextFormat.PlainText)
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
        manage = QPushButton("Manage files")
        menu = QMenu(manage)
        for title, action in (("New file…", "file"), ("New folder…", "folder"), ("Rename…", "rename"),
                              ("Copy to folder…", "copy"), ("Move to folder…", "move"),
                              ("Move to Recycle Bin…", "recycle")):
            menu.addAction(title, lambda checked=False, key=action: self._menu_request(key))
        manage.setMenu(menu)
        footer.addWidget(manage)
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

    def _menu_request(self, action):
        from features.desktop_files import FileRequest
        base = self.model.filePath(self.tree.rootIndex()) if self.tree.rootIndex().isValid() else ""
        if action in {"file", "folder"}:
            if not base:
                self.notice.setText("Open the destination folder first.")
                return
            name, ok = QInputDialog.getText(self, "Create " + action, "Name")
            if ok and name:
                self.run_request(FileRequest("create", name, base, action))
            return
        index = self.tree.currentIndex()
        if not index.isValid():
            self.notice.setText("Select a file or folder first.")
            return
        source = Path(self.model.filePath(index))
        target = ""
        if action == "rename":
            target, ok = QInputDialog.getText(self, "Rename", "New name", text=source.name)
            if not ok or not target:
                return
        if action in {"copy", "move"}:
            target = QFileDialog.getExistingDirectory(self, "Destination folder", base)
            if not target:
                return
        self.run_request(FileRequest(action, str(source), target, "folder" if self.model.isDir(index) else "file"))

    def run_request(self, request, on_complete=None):
        from features.desktop_files import apply_file_request, location
        index = self.tree.rootIndex()
        base = Path(self.model.filePath(index)) if index.isValid() else None
        try:
            if self.paused():
                raise ValueError("Resume JARVIS commands to manage files.")
            if request.action == "drives":
                self.show_drives()
                roots = ", ".join(d.absolutePath() for d in QDir.drives())
                return "Available drives: " + roots
            if request.action == "browse":
                folder = location(request.source, base)
                if not self.navigate(folder):
                    return self.notice.text()
                return f"Browsing {folder}"
            if request.action in {"open", "reveal"}:
                path = location(request.source, base)
                if not path.is_file():
                    raise ValueError("The requested file could not be found.")
                if request.action == "reveal":
                    if not self.navigate(path.parent):
                        return self.notice.text()
                    item = self.model.index(str(path))
                    self.tree.setCurrentIndex(item)
                    self.tree.scrollTo(item)
                    return f"Showing {path.name}"
                documents = {".txt", ".md", ".pdf", ".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp",
                             ".wav", ".mp3", ".mp4", ".flac"}
                if path.suffix.casefold() not in documents and QMessageBox.question(
                        self, "Open with Windows", f"Open {path} using its Windows file association?",
                        QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                        QMessageBox.StandardButton.No) != QMessageBox.StandardButton.Yes:
                    return "Opening the file was cancelled."
                if self.paused() or not QDesktopServices.openUrl(QUrl.fromLocalFile(str(path))):
                    raise ValueError("Windows could not open the requested file.")
                return f"Requested opening {path.name}"
            if self.busy:
                raise ValueError("Wait for the current file operation to finish.")
            if request.action == "recycle":
                path = location(request.source, base)
                if QMessageBox.question(self, "Recycle selected item", f"Move {path} to the Recycle Bin?",
                                        QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                                        QMessageBox.StandardButton.No) != QMessageBox.StandardButton.Yes:
                    self.notice.setText("Recycling cancelled.")
                    return self.notice.text()
                if self.paused():
                    raise ValueError("File operation cancelled while JARVIS was paused.")
        except (OSError, ValueError, RuntimeError) as error:
            self.notice.setText(str(error))
            return self.notice.text()
        self.busy = True
        self._on_complete = on_complete
        self.notice.setText(f"File operation in progress: {request.action}")
        def work():
            try:
                report = apply_file_request(request, base)
            except Exception as error:
                report = f"File operation failed: {error}"
            try:
                self.operation_finished.emit(report)
            except RuntimeError:
                pass  # The desktop closed.
        Thread(target=work, daemon=True, name="JarvisFileOperation").start()
        return self.notice.text()

    def _finished(self, report):
        self.busy = False
        self.notice.setText(report)
        callback, self._on_complete = self._on_complete, None
        if callback:
            callback(report)

    def show_drives(self):
        self.model.setRootPath("")
        self.tree.setRootIndex(QModelIndex())
        self.tree.setCurrentIndex(QModelIndex())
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
        self.tree.setCurrentIndex(QModelIndex())
        self.notice.clear()
        return True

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
    action_complete = pyqtSignal(str)

    def __init__(self, scan, launch, *, window_action=None):
        super().__init__()
        self.scan = scan
        self.launch = launch
        self.window_action = window_action
        self._action_pending = False
        self._visible = []
        self.names = []
        self.running = False
        self.search = QLineEdit()
        self.search.setPlaceholderText("Filter open apps" if window_action else "Filter installed desktop and Store apps")
        self.search.textChanged.connect(self.render)
        self.apps = QListWidget()
        self.apps.itemActivated.connect(lambda _: self.launch_selected())
        self.notice = QLabel()
        self.notice.setWordWrap(True)
        self.refresh = QPushButton("Refresh apps")
        self.refresh.clicked.connect(lambda: self.reload(True))
        go = QPushButton("Bring forward" if window_action else "Open selected")
        go.clicked.connect(self.launch_selected)
        toolbar = QHBoxLayout()
        toolbar.addWidget(self.search, 1)
        toolbar.addWidget(self.refresh)
        toolbar.addWidget(go)
        layout = QVBoxLayout(self)
        layout.addLayout(toolbar)
        if window_action:
            controls = QHBoxLayout()
            for title, action in (("Minimize", "minimize"), ("Maximize", "maximize"), ("Restore", "restore"), ("Close", "close")):
                button = QPushButton(title)
                button.clicked.connect(lambda _, value=action: self._window_request(value))
                controls.addWidget(button)
            layout.addLayout(controls)
        layout.addWidget(self.apps, 1)
        layout.addWidget(self.notice)
        self.ready.connect(self.loaded)
        self.action_complete.connect(self._action_finished)
        self.reload(False)

    def reload(self, force):
        if self.running or not self.scan:
            return
        self.running = True
        self.refresh.setEnabled(False)
        self.notice.setText("Checking open apps…" if self.window_action else "Reading Windows' installed apps…")

        def worker():
            try:
                names = self.scan(force)
                message = "" if names else ("No visible apps found." if self.window_action else "Windows returned no registered applications.")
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
        self.notice.setText(message or f"{len(self.names):,} {'open apps' if self.window_action else 'registered apps'}.")

    def render(self):
        query = self.search.text().casefold().strip()
        self.apps.clear()
        if self.window_action:
            self._visible = [row for row in self.names if query in row["name"].casefold()]
            self.apps.addItems([f"{row['name']} · {row['windows']} open" for row in self._visible])
        else:
            self.apps.addItems([text for text in self.names if query in text.casefold()])

    def launch_selected(self):
        if self.window_action:
            self._window_request("focus")
            return
        entry = self.apps.currentItem()
        if entry:
            name = " ".join(entry.text().split())
            self.launch(name)

    def _window_request(self, action):
        index = self.apps.currentRow()
        if self._action_pending or index < 0:
            return
        row = self._visible[index]
        if action == "close" and QMessageBox.question(
                self, "Close app windows", f"Ask {row['name']} to close its visible windows? It may ask you to save.",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No) != QMessageBox.StandardButton.Yes:
            return
        self._action_pending = True

        def work():
            try:
                _, message = self.window_action(row["id"], action, confirmed=action == "close")
            except (PermissionError, ValueError, OSError, RuntimeError) as exc:
                message = str(exc)
            try:
                self.action_complete.emit(message)
            except RuntimeError:
                pass

        Thread(target=work, name="JarvisWindowAction", daemon=True).start()

    def _action_finished(self, message):
        self._action_pending = False
        self.notice.setText(message)
