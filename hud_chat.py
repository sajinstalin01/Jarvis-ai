"""Conversation UI backed by the existing JARVIS message database."""
from html import escape
import re
from uuid import uuid4
from sqlite3 import DatabaseError

from PyQt6.QtCore import QSignalBlocker, QTimer
from PyQt6.QtGui import QColor, QTextDocument
from PyQt6.QtWidgets import (
    QApplication, QComboBox, QHBoxLayout, QLineEdit, QMessageBox, QPushButton,
    QTextBrowser, QVBoxLayout, QWidget,
)


class ChatTranscript(QTextBrowser):
    def loadResource(self, kind, url):
        if kind == QTextDocument.ResourceType.ImageResource.value:
            return None
        return super().loadResource(kind, url)


class ChatWorkspace(QWidget):
    def __init__(self, window):
        super().__init__(window)
        self.window = window
        self.store = None
        self.current = "legacy"
        self._drafts = {}
        self._history = []
        layout = QVBoxLayout(self)
        toolbar = QHBoxLayout()
        self.sessions = QComboBox()
        self.sessions.setMinimumContentsLength(12)
        self.sessions.currentIndexChanged.connect(self._select)
        toolbar.addWidget(self.sessions, 1)
        for title, callback in (("New", self.new_thread), ("Delete", self.delete_thread),
                                ("Voice", lambda: self.window._dashboard._capture()),
                                ("Stop", lambda: self.window._dashboard.command("stop", show_chat=False)),
                                ("Retry", self.regenerate), ("Provider", self.window._open_providers),
                                ("Copy code", self.copy_code)):
            button = QPushButton(title)
            button.clicked.connect(callback)
            toolbar.addWidget(button)
        layout.addLayout(toolbar)
        self.query = QLineEdit()
        self.query.setPlaceholderText("Search this conversation")
        self.query.returnPressed.connect(self.reload)
        layout.addWidget(self.query)
        self.transcript = ChatTranscript()
        self.transcript.setOpenExternalLinks(False)
        self.apply_theme("#061725", "#80EFFF")
        layout.addWidget(self.transcript, 1)
        self._render_timer = QTimer(self)
        self._render_timer.setSingleShot(True)
        self._render_timer.timeout.connect(self._render)
        self.reload()

    def apply_theme(self, surface, accent):
        panel = QColor(surface)
        edge = QColor(accent)
        self._speaker_colour = edge.lighter(145).name()
        self._bubble_colours = (panel.lighter(175).name(), panel.lighter(128).name())
        self.transcript.setStyleSheet(
            f"background:{panel.name()};color:#F0F8FF;border:1px solid {edge.darker(250).name()}"
        )
        self.transcript.document().setDefaultStyleSheet(
            "p, li, td, blockquote { color:#F0F8FF; } pre, code { color:#DAE9FA; } "
            f"a {{ color:{self._speaker_colour}; }}"
        )
        self._render()

    def attach_store(self, store):
        self.store = store
        self.refresh_sessions()
        self.reload()

    def refresh_sessions(self):
        try:
            rows = self.store.conversations() if self.store else []
        except DatabaseError:
            return
        with QSignalBlocker(self.sessions):
            self.sessions.clear()
            self.sessions.addItem("Earlier conversations", "legacy")
            for row in rows:
                self.sessions.addItem(row["title"], row["conversation"])
            idx = self.sessions.findData(self.current)
            if idx < 0:
                self.sessions.addItem("New conversation", self.current)
                idx = self.sessions.count() - 1
            self.sessions.setCurrentIndex(idx)

    def _select(self):
        key = self.sessions.currentData()
        if key:
            self.current = key
            self.query.clear()
            self.reload()

    def new_thread(self):
        self.current = uuid4().hex
        self.query.clear()
        self.refresh_sessions()
        self.reload()
        self.window._input.setFocus()

    def delete_thread(self):
        if not self.store or QMessageBox.question(self, "Delete conversation", "Delete saved messages in this conversation?") != QMessageBox.StandardButton.Yes:
            return
        if any(conversation == self.current for conversation, _ in self._drafts.values()):
            QMessageBox.information(self, "Conversation is active", "Stop the active response before deleting this conversation.")
            return
        try:
            self.store.delete_conversation(self.current)
        except DatabaseError:
            QMessageBox.warning(self, "Saved conversations", "The conversation database is unavailable. Try again after checking local storage.")
            return
        self.current = "legacy"
        self.refresh_sessions()
        self.reload()

    def regenerate(self):
        if not self.store:
            return
        try:
            rows = self.store.search_history(limit=50, conversation=self.current)
        except DatabaseError:
            QMessageBox.warning(self, "Saved conversations", "JARVIS could not read the conversation database.")
            return
        prompt = next((row["content"] for row in rows if row["speaker"].upper() in {"BOSS", "USER", "YOU"}), "")
        if prompt:
            self.window._dashboard.command(prompt)

    def copy_code(self):
        fence = chr(96) * 3
        for row in reversed(self._history):
            sections = row["content"].split(fence)
            blocks = [part.split("\n", 1)[-1].strip() for part in sections[1:-1:2] if part]
            if blocks:
                QApplication.clipboard().setText("\n\n".join(blocks))
                return
        QMessageBox.information(self, "Copy code", "The visible conversation has no fenced code blocks.")

    def reload(self):
        try:
            self._history = list(reversed(self.store.search_history(
                self.query.text(), limit=80, conversation=self.current,
            ))) if self.store else []
        except DatabaseError:
            return
        self._render()

    def stream(self, request, conversation, text, reset):
        _, current = self._drafts.get(request, (conversation, ""))
        self._drafts[request] = (conversation, (text if reset else current + text)[:20_000])
        if conversation == self.current and not self._render_timer.isActive():
            self._render_timer.start(85)

    def finished(self, request):
        self._drafts.pop(request, None)
        self.refresh_sessions()
        self.reload()

    @staticmethod
    def _markdown(text):
        document = QTextDocument()
        flags = QTextDocument.MarkdownFeature.MarkdownDialectGitHub | QTextDocument.MarkdownFeature.MarkdownNoHTML
        document.setMarkdown(text, flags)
        html = document.toHtml()
        start = html.find(">", html.lower().find("<body")) + 1
        inner = html[start:html.lower().rfind("</body>")]

        def highlight(match):
            source = match.group()
            return re.sub(r"\b(def|class|return|import|from|const|let|if|else|for|while|SELECT|FROM)\b",
                          r'<span style="color:#A855F7">\1</span>', source)

        return re.sub(r"<pre\b[^>]*>.*?</pre>", highlight, inner, flags=re.S)

    def _render(self):
        rows = list(self._history)
        for conversation, partial in self._drafts.values():
            if conversation == self.current and not self.query.text():
                rows.append({"speaker": "JARVIS", "content": partial or "Thinking…"})
        parts = []
        for row in rows:
            is_user = row["speaker"].upper() in {"BOSS", "USER", "YOU"}
            speaker = "You" if is_user else escape(self.window._assistant_name)
            background = self._bubble_colours[0 if is_user else 1]
            align = "right" if is_user else "left"
            content = self._markdown(row["content"])
            parts.append(f'<table width="88%" align="{align}" bgcolor="{background}" cellpadding="8">'
                         f'<tr><td style="color:{self._speaker_colour};font-weight:600">{speaker}</td></tr>'
                         f'<tr><td style="color:#F0F8FF">{content}</td></tr></table><p></p>')
        self.transcript.setHtml('<body style="color:#F0F8FF">' + "".join(parts) + "</body>")
        self.transcript.verticalScrollBar().setValue(self.transcript.verticalScrollBar().maximum())
