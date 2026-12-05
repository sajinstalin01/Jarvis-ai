"""Contact search and draft controls for the desktop and web versions of WhatsApp."""
from threading import Event, Thread

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import QApplication, QDialog, QFormLayout, QHBoxLayout, QLabel, QLineEdit, QPlainTextEdit, QPushButton, QVBoxLayout

from whatsapp_control import fill_desktop_search, international_number


class WhatsAppComposer(QDialog):
    search_finished = pyqtSignal(object, str)
    send_finished = pyqtSignal(str)

    def __init__(self, owner, open_app, open_chat, can_search, can_draft, type_draft, send_message=None):
        super().__init__(owner)
        self.setWindowTitle("WhatsApp · Search and draft")
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.resize(545, 315)
        self.open_app = open_app
        self.open_chat = open_chat
        self.can_search = can_search
        self.can_draft = can_draft
        self.type_draft = type_draft
        self.send_message = send_message
        self.send_finished.connect(self.set_feedback)
        self._search_cancel = Event()
        self.finished.connect(lambda _: self._search_cancel.set())
        self.search_finished.connect(self._search_complete)

        layout = QVBoxLayout(self)
        search = QFormLayout()
        self.contact = QLineEdit()
        self.contact.setMaxLength(500)
        self.contact.setAccessibleName("WhatsApp contact name or international number")
        self.contact.setPlaceholderText("Contact name or +country code and number")
        self.contact.textChanged.connect(lambda _: self._search_cancel.set())
        self.contact.returnPressed.connect(self.search_contact)
        search.addRow("Contact", self.contact)
        self.message = QPlainTextEdit()
        self.message.setAccessibleName("WhatsApp message draft")
        self.message.setPlaceholderText("Type here or say “draft message …”")
        self.message.setReadOnly(not can_draft())
        search.addRow("Message", self.message)
        layout.addLayout(search)

        for actions in (
            (("Search WhatsApp", self.search_contact), ("Copy contact", lambda: self.copy(self.contact.text())),
             ("Open WhatsApp", self.launch)),
            (("Open selected chat", self.open_selected), ("Copy draft", self.copy_draft),
             ("Type in selected chat", self.type_selected)),
        ):
            row = QHBoxLayout()
            for caption, callback in actions:
                button = QPushButton(caption)
                button.setAutoDefault(False)
                button.clicked.connect(callback)
                row.addWidget(button)
            layout.addLayout(row)
        if send_message:
            send = QPushButton("Confirm and send")
            send.setAutoDefault(False)
            send.clicked.connect(self.send_selected)
            layout.addWidget(send)
        self.feedback = QLabel()
        self.feedback.setTextFormat(Qt.TextFormat.PlainText)
        self.feedback.setWordWrap(True)
        layout.addWidget(self.feedback)

    def set_feedback(self, text):
        try:
            self.feedback.setText(text)
        except RuntimeError:
            pass  # Stop may have closed the composer while confirmation was open.
        return text

    def launch(self):
        _, status = self.open_app()
        return self.set_feedback(status)

    def copy(self, value):
        if value.strip():
            QApplication.clipboard().setText(value)
            return self.set_feedback("Copied. Paste it into the intended WhatsApp field.")
        return self.set_feedback("Enter a contact or message first.")

    def _draft_value(self):
        message = self.message.toPlainText()
        if len(message) > 2000:
            return "", "Keep the draft to 2,000 characters or fewer."
        if message.strip() and not self.can_draft():
            return "", "Enable Prepare message drafts in JARVIS permissions."
        return message, ""

    def copy_draft(self):
        message, error = self._draft_value()
        return self.set_feedback(error) if error else self.copy(message)

    def set_draft(self, message):
        self.message.setReadOnly(not self.can_draft())
        if self.message.isReadOnly():
            return self.set_feedback("Enable Prepare message drafts in JARVIS permissions.")
        if not message.strip() or len(message) > 2000 or any(ord(char) < 32 and char not in "\n\r\t" for char in message):
            return self.set_feedback("Enter a message between 1 and 2,000 characters.")
        self.message.setPlainText(message)
        return self.set_feedback("Draft ready. Verify the contact in WhatsApp before sending.")

    def select_number(self, value):
        number = international_number(value)
        if not number:
            return self.set_feedback("Give the full phone number, including the country code.")
        self.contact.setText(number)
        return self.set_feedback("Number selected. Choose Open selected chat to confirm and open it.")

    def open_selected(self):
        number = self.contact.text().strip()
        if not number.casefold().startswith(("+", "plus ")) or not international_number(number):
            return self.set_feedback("For a name, choose Search WhatsApp. To open a direct chat, enter + and the full international number.")
        message, error = self._draft_value()
        return self.set_feedback(error or self.open_chat(self, international_number(number), message))

    def type_selected(self):
        message, error = self._draft_value()
        if error or not message.strip():
            return self.set_feedback(error or "Enter a message first.")
        return self.set_feedback(self.type_draft(self, self.contact.text().strip(), message))

    def send_selected(self):
        return self.set_feedback(self.send_message(self.contact.text(), self.message.toPlainText()))

    def search_contact(self):
        query = self.contact.text().strip()
        if not query:
            return self.set_feedback("Enter or say the contact name.")
        self._search_cancel.set()
        native, status = self.open_app()
        if not native or not self.can_search():
            return self.set_feedback(status + (" Use Copy contact to search manually." if native else ""))
        cancelled = self._search_cancel = Event()

        def search():
            try:
                result = fill_desktop_search(query, lambda: cancelled.is_set() or not self.can_search())
                if not cancelled.is_set():
                    self.search_finished.emit(cancelled, result)
            except RuntimeError:
                pass

        Thread(target=search, daemon=True, name="JarvisWhatsAppSearch").start()
        return self.set_feedback("Searching in WhatsApp…")

    def _search_complete(self, cancelled, result):
        if cancelled is self._search_cancel and not cancelled.is_set():
            self.set_feedback(result)
