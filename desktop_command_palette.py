"""Search desktop pages and existing JARVIS actions using the keyboard."""
from PyQt6.QtCore import QEvent, Qt
from PyQt6.QtWidgets import QDialog, QLabel, QLineEdit, QListWidget, QVBoxLayout


class CommandPalette(QDialog):
    def __init__(self, parent, entries, submit):
        super().__init__(parent)
        self.setWindowTitle("Command Palette")
        self.resize(540, 410)
        self.entries = entries
        self.submit = submit
        self.selected_action = None
        layout = QVBoxLayout(self)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search actions or type a JARVIS command")
        self.search.setAccessibleName("Search desktop commands")
        layout.addWidget(self.search)
        self.results = QListWidget()
        self.results.setAccessibleName("Matching actions")
        layout.addWidget(self.results)
        layout.addWidget(QLabel("↑ ↓  Select      Enter  Run      Esc  Close"))
        self.matches = []
        self.search.textChanged.connect(self._filter)
        self.search.installEventFilter(self)
        self.search.returnPressed.connect(self.choose)
        self.results.itemActivated.connect(self.choose)
        self._filter("")
        self.search.setFocus()

    def _filter(self, text):
        query = text.strip()
        words = query.casefold().split()
        matches = [entry for entry in self.entries
                   if all(word in (entry[0] + " " + entry[1]).casefold() for word in words)]
        if words:
            matches.sort(key=lambda entry: (not entry[0].casefold().startswith(query.casefold()),
                                            entry[0].casefold()))
        if query:
            matches.append((query, "Run typed command", lambda: self.submit(query)))
        self.matches = matches
        self.results.clear()
        for name, group, _ in matches:
            self.results.addItem(f"{name}    ·    {group}")
        if matches:
            self.results.setCurrentRow(0)

    def eventFilter(self, obj, event):
        if obj is self.search and event.type() == QEvent.Type.KeyPress:
            if event.key() in (Qt.Key.Key_Up, Qt.Key.Key_Down):
                change = 1 if event.key() == Qt.Key.Key_Down else -1
                self.results.setCurrentRow(max(0, min(len(self.matches) - 1, self.results.currentRow() + change)))
                return True
        return super().eventFilter(obj, event)

    def choose(self, *_):
        index = self.results.currentRow()
        if 0 <= index < len(self.matches):
            self.selected_action = self.matches[index][2]
            self.accept()
