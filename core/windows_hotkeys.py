"""Windows-wide stop and pause shortcuts without a global keyboard hook."""
import ctypes
from ctypes import wintypes

from PyQt6.QtCore import QAbstractNativeEventFilter


class WindowsControlHotkeys(QAbstractNativeEventFilter):
    def __init__(self, app, stop, pause):
        super().__init__()
        self.app = app
        self.api = ctypes.WinDLL("user32", use_last_error=True)
        self.callbacks = {}
        for identifier, key, callback in ((0x4A31, 0x77, stop), (0x4A32, 0x78, pause)):
            if self.api.RegisterHotKey(None, identifier, 0x4003, key):  # Ctrl+Alt, no repeats.
                self.callbacks[identifier] = callback
        if self.callbacks:
            app.installNativeEventFilter(self)

    def nativeEventFilter(self, event_type, message):
        if event_type in (b"windows_dispatcher_MSG", b"windows_generic_MSG"):
            event = wintypes.MSG.from_address(int(message))
            if event.message == 0x0312:  # WM_HOTKEY
                callback = self.callbacks.get(event.wParam)
                if callback is not None:
                    callback()
                    return True, 0
        return False, 0

    def close(self):
        if self.callbacks:
            self.app.removeNativeEventFilter(self)
        for identifier in self.callbacks:
            self.api.UnregisterHotKey(None, identifier)
        self.callbacks.clear()
