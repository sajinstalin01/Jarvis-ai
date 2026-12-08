"""Use the documented desktop Windows Hello interop API, not webcam recognition."""
from __future__ import annotations

import ctypes
import sys
from uuid import UUID, uuid5

# Windows SDK userconsentverifierinterop.h and the WinRT type system.
INTEROP_IID = UUID("39e050c3-4e74-441a-8dc0-b81104df949c")
ASYNC_INFO_IID = UUID("00000036-0000-0000-c000-000000000046")
RESULT_IID = uuid5(
    UUID("11f47ad5-7b73-42c0-abae-878b1e16adee"),
    "pinterface({9fc2b0bb-e446-44e2-aa61-9cab8f636af2};"
    "enum(Windows.Security.Credentials.UI.UserConsentVerificationResult;i4))",
)
CLASS = "Windows.Security.Credentials.UI.UserConsentVerifier"
VERIFIED, CANCELED = 0, 6
RESULTS = {
    VERIFIED: "Windows verified your account.",
    1: "No Windows Hello method is available.",
    2: "Set up Windows Hello in Windows Settings → Accounts → Sign-in options.",
    3: "Windows policy does not allow verification.",
    4: "Windows Hello is busy. Close other authentication prompts and retry.",
    5: "Too many attempts. Follow the directions in Windows Hello.",
    CANCELED: "Verification was canceled. JARVIS did not unlock.",
}

HRESULT = ctypes.c_int32
UINT32 = ctypes.c_uint32
P = ctypes.c_void_p
GUID = ctypes.c_ubyte * 16


def supported():
    return sys.platform == "win32" and sys.getwindowsversion().build >= 22000


def _guid(value):
    # COM GUID layout is little-endian for its first three fields.
    return GUID.from_buffer_copy(value.bytes_le)


def _check(result):
    if result < 0:
        raise OSError(f"Windows Hello returned 0x{result & 0xffffffff:08X}")


def _call(pointer, slot, result, argtypes, *args):
    vtable = ctypes.cast(pointer, ctypes.POINTER(ctypes.POINTER(P))).contents
    return ctypes.WINFUNCTYPE(result, P, *argtypes)(vtable[slot])(pointer, *args)


def _release(pointer):
    if pointer:
        _call(pointer, 2, UINT32, ())


def _bind(dll, name, result, *argtypes):
    method = getattr(dll, name)
    method.argtypes = argtypes
    method.restype = result
    return method


class HelloOperation:
    """Own a single asynchronous operation; call from one GUI thread."""

    def __init__(self, hwnd, message):
        if not supported():
            raise RuntimeError("Startup verification requires Windows 11.")
        if not hwnd:
            raise ValueError("An active application window is required.")
        dll = ctypes.WinDLL("combase.dll", use_last_error=True)
        initialize = _bind(dll, "RoInitialize", HRESULT, UINT32)
        self._uninit = _bind(dll, "RoUninitialize", None)
        create_string = _bind(dll, "WindowsCreateString", HRESULT, ctypes.c_wchar_p, UINT32, ctypes.POINTER(P))
        delete_string = _bind(dll, "WindowsDeleteString", HRESULT, P)
        activate = _bind(dll, "RoGetActivationFactory", HRESULT, P, ctypes.POINTER(GUID), ctypes.POINTER(P))
        self._operation, self._info = P(), P()
        self._initialized = False
        self._finished = False
        cls, text, factory = P(), P(), P()
        try:
            try:
                _check(initialize(0))  # RO_INIT_SINGLETHREADED
                self._initialized = True
                _check(create_string(CLASS, len(CLASS), ctypes.byref(cls)))
                _check(create_string(message, len(message.encode("utf-16-le")) // 2, ctypes.byref(text)))
                _check(activate(cls, ctypes.byref(_guid(INTEROP_IID)), ctypes.byref(factory)))
                # IInspectable slots 0–5; the interop method is slot 6.
                _check(_call(factory, 6, HRESULT, (P, P, ctypes.POINTER(GUID), ctypes.POINTER(P)),
                             P(hwnd), text, ctypes.byref(_guid(RESULT_IID)), ctypes.byref(self._operation)))
                if not self._operation:
                    raise RuntimeError("Windows did not open a verification request.")
                _check(_call(self._operation, 0, HRESULT, (ctypes.POINTER(GUID), ctypes.POINTER(P)),
                             ctypes.byref(_guid(ASYNC_INFO_IID)), ctypes.byref(self._info)))
                if not self._info:
                    raise RuntimeError("Windows did not provide verification status.")
            finally:
                _release(factory)
                if text:
                    delete_string(text)
                if cls:
                    delete_string(cls)
        except Exception:
            self.close()
            raise

    def poll(self):
        """Return None when pending, otherwise the OS result. Only 0 is success."""
        if not self._info:
            raise RuntimeError("Verification request has closed.")
        status = ctypes.c_int32()
        _check(_call(self._info, 7, HRESULT, (ctypes.POINTER(ctypes.c_int32),), ctypes.byref(status)))
        if status.value == 0:  # Started
            return None
        self._finished = True
        if status.value == 2:  # Canceled
            return CANCELED
        if status.value != 1:  # Completed (otherwise Error/unknown)
            raise RuntimeError("Windows Hello could not complete verification.")
        result = ctypes.c_int32(-1)
        _check(_call(self._operation, 8, HRESULT, (ctypes.POINTER(ctypes.c_int32),),
                     ctypes.byref(result)))  # IAsyncOperation<T>::GetResults
        return result.value

    def close(self):
        info, operation = self._info, self._operation
        self._info, self._operation = P(), P()
        try:
            if info:
                if not self._finished:
                    _call(info, 9, HRESULT, ())  # Cancel
                else:
                    _call(info, 10, HRESULT, ())  # Close
        finally:
            _release(info)
            _release(operation)
            if self._initialized:
                self._initialized = False
                self._uninit()
