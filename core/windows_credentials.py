"""Windows user-scoped DPAPI protection for API keys saved in the desktop app."""
from base64 import b64decode, b64encode
import ctypes
import sys

_PREFIX = "dpapi:user:v1:"


def _crypt(value, *, encrypt):
    from ctypes import wintypes

    class Blob(ctypes.Structure):
        _fields_ = [("size", wintypes.DWORD), ("data", ctypes.c_void_p)]

    source = ctypes.create_string_buffer(value)
    incoming = Blob(len(value), ctypes.cast(source, ctypes.c_void_p))
    outgoing = Blob()
    dll = ctypes.WinDLL("crypt32.dll", use_last_error=True)
    action = dll.CryptProtectData if encrypt else dll.CryptUnprotectData
    action.argtypes = [ctypes.POINTER(Blob), ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p,
                       ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(Blob)]
    action.restype = wintypes.BOOL
    if not action(ctypes.byref(incoming), None, None, None, None, 1, ctypes.byref(outgoing)):
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        return ctypes.string_at(outgoing.data, outgoing.size)
    finally:
        release = ctypes.WinDLL("kernel32", use_last_error=True).LocalFree
        release.argtypes = [ctypes.c_void_p]
        release.restype = ctypes.c_void_p
        release(outgoing.data)


def protect(value):
    if sys.platform != "win32":
        return value
    return _PREFIX + b64encode(_crypt(value.encode(), encrypt=True)).decode("ascii")


def reveal(value):
    if not value.startswith(_PREFIX):
        return value
    if sys.platform != "win32":
        return ""
    try:
        return _crypt(b64decode(value[len(_PREFIX):], validate=True), encrypt=False).decode()
    except (OSError, ValueError):
        return ""


def is_locked(value):
    return value.startswith(_PREFIX) and not reveal(value)
