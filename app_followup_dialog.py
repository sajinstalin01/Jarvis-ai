"""Desktop controls for an app search and a message draft."""
from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QApplication, QDialog, QHBoxLayout, QLabel, QLineEdit, QPlainTextEdit, QPushButton, QVBoxLayout


class AppFollowupDialog(QDialog):
    def __init__(self, owner, request, app, launch_status, open_app, open_chat=None, type_draft=None):
        super().__init__(owner)
        self.setWindowTitle(f"{app} · {'Message draft' if request.message else 'In-app search'}")
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.resize(490, 280 if request.message else 190)
        self._layout = QVBoxLayout(self)
        self._status = QLabel(launch_status)
        self._status.setTextFormat(Qt.TextFormat.PlainText)
        self._status.setWordWrap(True)
        self._layout.addWidget(self._status)
        instruction = ("Paste the contact name in the app's search box. Verify the result, "
                       "then paste the draft in the chat." if request.message else
                       "Paste the search text in the app's search box.")
        note = QLabel(instruction)
        note.setWordWrap(True)
        self._layout.addWidget(note)
        field = QLineEdit(request.query)
        field.setReadOnly(True)
        field.setAccessibleName("Contact" if request.contact else "Search text")
        self._add_row(field, "Copy contact" if request.contact else "Copy search", request.query)
        if request.message:
            draft = QPlainTextEdit(request.message)
            draft.setReadOnly(True)
            draft.setAccessibleName("Message draft")
            self._add_row(draft, "Copy draft", request.message)
        self._feedback = QLabel()
        self._feedback.setTextFormat(Qt.TextFormat.PlainText)
        self._feedback.setWordWrap(True)
        self._layout.addWidget(self._feedback)
        actions = QHBoxLayout()
        for caption, callback in (("Open app", open_app), ("Open chat with draft", open_chat),
                                  ("Type in selected chat", type_draft), ("Done", None)):
            if callback or caption == "Done":
                button = QPushButton(caption)
                button.setAutoDefault(False)
                if callback:
                    button.clicked.connect(lambda _, run=callback: self._complete(run))
                else:
                    button.clicked.connect(self.close)
                actions.addWidget(button)
        self._layout.addLayout(actions)

    def _add_row(self, field, caption, value):
        row = QHBoxLayout()
        row.addWidget(field, 1)
        copy = QPushButton(caption)
        copy.setAutoDefault(False)
        copy.clicked.connect(lambda: self._copy(value))
        row.addWidget(copy)
        self._layout.addLayout(row)

    def _copy(self, value):
        QApplication.clipboard().setText(value)
        self.set_feedback("Copied. Paste it into the intended field.")

    def _complete(self, action):
        result = action()
        try:
            self.set_feedback(result)
        except RuntimeError:
            pass  # The session can be stopped while a confirmation is open.

    def set_feedback(self, text):
        self._feedback.setText(text)
