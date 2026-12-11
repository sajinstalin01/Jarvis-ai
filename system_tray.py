"""System tray actions for the active desktop window."""
from PyQt6.QtCore import QObject, Qt
from PyQt6.QtWidgets import QApplication, QMenu, QSystemTrayIcon


class JarvisTray(QObject):
    def __init__(self, window, show_briefing, *, stop=None, pause=None):
        super().__init__(window)
        self.window = window
        self._icon = QSystemTrayIcon(window.windowIcon(), self)
        self._icon.setToolTip("JARVIS — RolexSir")
        menu = QMenu(window)
        self._visibility = menu.addAction("Hide JARVIS", self._toggle_window)
        self._mute = menu.addAction("Mute microphone and speech", window._toggle_mute)
        menu.addAction("Show daily briefing", self._briefing_action(show_briefing))
        if stop:
            menu.addAction("Stop pending work", stop)
        if pause:
            menu.addAction("Pause or resume commands", pause)
        menu.addSeparator()
        menu.addAction("Quit JARVIS", self._quit)
        menu.aboutToShow.connect(self._sync_actions)
        self._icon.setContextMenu(menu)
        self._icon.activated.connect(self._activated)
        self._icon.messageClicked.connect(self.show_window)
        self._icon.show()

    def _is_visible(self):
        return self.window.isVisible() and not self.window.isMinimized()

    def _sync_actions(self):
        self._visibility.setText("Hide JARVIS" if self._is_visible() else "Show JARVIS")
        self._mute.setText("Unmute microphone and speech" if self.window._muted else "Mute microphone and speech")

    def show_window(self):
        self.window.setWindowState(self.window.windowState() & ~Qt.WindowState.WindowMinimized)
        self.window.show()
        self.window.raise_()
        self.window.activateWindow()

    def _toggle_window(self):
        if self._is_visible():
            self.window.hide()
        else:
            self.show_window()

    def _activated(self, reason):
        if reason == QSystemTrayIcon.ActivationReason.Trigger:
            self.show_window()

    def _briefing_action(self, show_briefing):
        def show():
            self.show_window()
            show_briefing()
        return show

    def notify_briefing(self):
        if not self._is_visible() and QSystemTrayIcon.supportsMessages():
            self._icon.showMessage("J.A.R.V.I.S.", "Your daily briefing is ready.")

    def notify_topic_news(self):
        if not self._is_visible() and QSystemTrayIcon.supportsMessages():
            self._icon.showMessage("J.A.R.V.I.S.", "A watched topic has a new headline.")

    def hide(self):
        self._icon.hide()

    def _quit(self):
        self.hide()
        QApplication.instance().quit()


def install_system_tray(window, show_briefing, *, stop=None, pause=None):
    if QSystemTrayIcon.isSystemTrayAvailable() and not window.windowIcon().isNull():
        return JarvisTray(window, show_briefing, stop=stop, pause=pause)
    return None
