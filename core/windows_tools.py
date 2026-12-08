"""Local Windows administration and bounded network measurements."""
from base64 import b64encode
from dataclasses import dataclass
from datetime import datetime
import ctypes
from ctypes import wintypes
import os
from pathlib import Path
import re
import subprocess
from time import monotonic, sleep
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

import psutil


@dataclass(frozen=True)
class ProcessRow:
    pid: int
    name: str
    created: float
    memory: int
    kind: str


@dataclass(frozen=True)
class DeviceRow:
    identifier: str
    name: str
    category: str
    problem: int | None

    @property
    def status(self):
        return {0: "Enabled", 22: "Disabled", None: "Unknown"}.get(self.problem, f"Problem {self.problem}")


def _windows():
    if os.name != "nt":
        raise OSError("This control requires Windows 10 or 11.")


def windows_program(name):
    _windows()
    return Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32" / name


def process_rows():
    from core.appidentity import desktop_apps

    _windows()
    windows = {entry.pid for entry in desktop_apps()}
    rows = []
    for process in psutil.process_iter(("pid", "name", "create_time", "memory_info")):
        info = process.info
        rows.append(ProcessRow(info["pid"], info["name"] or "Unknown", info["create_time"] or 0,
                               getattr(info["memory_info"], "rss", 0),
                               "App" if info["pid"] in windows else "Background"))
    return sorted(rows, key=lambda row: (row.kind, row.name.casefold(), row.pid))


def _process_is_critical(pid):
    api = ctypes.WinDLL("kernel32", use_last_error=True)
    api.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
    api.OpenProcess.restype = wintypes.HANDLE
    api.CloseHandle.argtypes = (wintypes.HANDLE,)
    api.IsProcessCritical.argtypes = (wintypes.HANDLE, ctypes.POINTER(wintypes.BOOL))
    handle = api.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
    if not handle:
        raise PermissionError("Windows denied access to the selected process.")
    try:
        critical = wintypes.BOOL()
        if not api.IsProcessCritical(handle, ctypes.byref(critical)):
            raise PermissionError("Windows could not verify the selected process.")
        return bool(critical.value)
    finally:
        api.CloseHandle(handle)


def find_process(rows, target):
    name = target.strip().casefold().removesuffix(".exe")
    matches = [row for row in rows if (str(row.pid) == name if name.isdecimal()
                                      else row.name.casefold().removesuffix(".exe") == name)]
    if len(matches) != 1:
        if matches:
            raise ValueError("Several processes match. Specify PID " + ", ".join(str(r.pid) for r in matches[:12]) + ".")
        raise ValueError("No running process matches that exact name or PID.")
    return matches[0]


def set_windows_switch(page, label, enabled, cancelled):
    """Change one named UI Automation toggle in the foreground Windows Settings app."""
    if not label or len(label) > 120 or type(enabled) is not bool:
        raise ValueError("Choose a switch and its desired state.")
    return _settings_switches(page, label, enabled, cancelled)


def list_windows_switches(page, cancelled):
    """Read named toggles from the verified Settings page without changing them."""
    return _settings_switches(page, None, None, cancelled)


def _visible_toggles(items, label, unsupported):
    from core.windows_settings import normalized
    for item in items:
        name = (item.element_info.name or "").strip()
        if not name or (label is not None and normalized(name) != normalized(label)) or not item.is_visible():
            continue
        try:
            toggle = item.iface_toggle
        except (AttributeError, NotImplementedError, unsupported):
            continue
        yield name, toggle, item.is_enabled()


def _settings_switches(page, label, enabled, cancelled):
    from core.windows_settings import ALIASES, PAGE_IDS, normalized

    _windows()
    if page not in PAGE_IDS:
        raise ValueError("Choose a Windows Settings page.")
    try:
        from comtypes import CoInitialize, CoUninitialize
        from pywinauto import Desktop
        from pywinauto.uia_defines import NoPatternInterfaceError
    except ImportError:
        raise RuntimeError("Run install.bat to install the Windows accessibility components for switch control.") from None

    if cancelled():
        raise InterruptedError("Cancelled.")
    os.startfile("ms-settings:" + page)
    api = ctypes.windll.user32
    api.GetForegroundWindow.restype = wintypes.HWND
    api.FindWindowExW.argtypes = (wintypes.HWND, wintypes.HWND, wintypes.LPCWSTR, wintypes.LPCWSTR)
    api.FindWindowExW.restype = wintypes.HWND
    expected = Path(os.environ["SystemRoot"]) / "ImmersiveControlPanel" / "SystemSettings.exe"
    page_names = {normalized(k) for k, v in ALIASES.items() if v == page} | {normalized(page)}
    def executable(hwnd):
        pid = wintypes.DWORD()
        if hwnd:
            api.GetWindowThreadProcessId(wintypes.HWND(hwnd), ctypes.byref(pid))
            try:
                return Path(psutil.Process(pid.value).exe())
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                pass
        return None

    def active_settings():
        hwnd = api.GetForegroundWindow()
        owner = executable(hwnd)
        if owner == expected:
            return hwnd
        if owner == Path(os.environ["SystemRoot"]) / "System32" / "ApplicationFrameHost.exe":
            child = api.FindWindowExW(hwnd, None, "Windows.UI.Core.CoreWindow", None)
            if child and executable(child) == expected:
                return child
        return None

    CoInitialize()
    try:
        desktop = Desktop(backend="uia")
        deadline = monotonic() + 6
        while monotonic() < deadline and not cancelled():
            hwnd = active_settings()
            if hwnd:
                window = desktop.window(handle=hwnd).wrapper_object()
                matches = []
                items = window.descendants()
                # Verify the current page. A previous Settings page can still be visible after launching the URI.
                has_heading = any(
                    item.is_visible() and normalized(item.element_info.name or "") in page_names and (
                        item.element_info.control_type in {"Header", "HeaderItem"}
                        or any(term in (item.element_info.automation_id or "").casefold()
                               for term in ("breadcrumb", "pagetitle", "pageheader"))
                        or (item.element_info.control_type == "Text"
                            and item.element_info.element.GetCurrentPropertyValue(30173) in range(80051, 80060))
                    ) for item in items
                )
                if not has_heading:
                    sleep(.18)
                    continue
                switches = []
                for name, toggle, available in _visible_toggles(items, label, NoPatternInterfaceError):
                    if label is None:
                        switches.append((name, {0: "Off", 1: "On"}.get(toggle.CurrentToggleState, "Mixed"), available))
                    elif available:
                        matches.append(toggle)
                if label is None and hwnd == active_settings() and not cancelled():
                    return switches
                if len(matches) > 1:
                    raise ValueError("Several switches have that name. Select the intended switch in Windows Settings.")
                if matches and hwnd == active_settings() and not cancelled():
                    toggle = matches[0]
                    state = toggle.CurrentToggleState
                    wanted = int(enabled)
                    if state == wanted:
                        return f"{label} is already {'on' if enabled else 'off'}."
                    if state not in (0, 1):
                        raise ValueError("Windows reports an indeterminate switch state.")
                    toggle.Toggle()
                    for _ in range(10):
                        if toggle.CurrentToggleState == wanted:
                            return f"{label} is now {'on' if enabled else 'off'}."
                        sleep(.08)
                    raise RuntimeError("Windows accepted the toggle request. Its final state could not be verified.")
            sleep(.18)
        if cancelled():
            raise InterruptedError("Cancelled.")
        if label is None:
            raise ValueError("Windows did not expose the selected Settings page. Open it manually and try again.")
        raise ValueError("Windows Settings did not expose that switch. Check the page, hardware and displayed label.")
    finally:
        CoUninitialize()


def process_action(row, action):
    _windows()
    if action not in {"End", "Suspend", "Resume"}:
        raise ValueError("Select End, Suspend, or Resume.")
    protected = {0, 4, os.getpid(), *(parent.pid for parent in psutil.Process().parents())}
    if row.pid in protected or not row.created:
        raise PermissionError("Select a process that Windows can identify and manage.")
    process = psutil.Process(row.pid)
    if process.create_time() != row.created or _process_is_critical(row.pid):
        raise PermissionError("The selected process changed or is critical to Windows.")
    if action == "End":
        process.terminate()
        process.wait(timeout=4)
        return f"{row.name} (PID {row.pid}) exited."
    getattr(process, {"Suspend": "suspend", "Resume": "resume"}[action])()
    return f"Windows accepted {action.lower()} for {row.name} (PID {row.pid})."


def _powershell(script, *, admin=False):
    """Run only scripts built by this module from a fixed operation and validated values."""
    path = windows_program(r"WindowsPowerShell\v1.0\powershell.exe")
    if admin and not ctypes.windll.shell32.IsUserAnAdmin():
        encoded = b64encode(script.encode("utf-16le")).decode("ascii")
        script = (
            "$ErrorActionPreference='Stop'; "
            "$ps=Join-Path $PSHOME 'powershell.exe'; "
            f"$p=Start-Process -FilePath $ps -ArgumentList '-NoProfile','-NonInteractive','-EncodedCommand','{encoded}' "
            "-Verb RunAs -WindowStyle Hidden -Wait -PassThru; exit $p.ExitCode"
        )
    encoded = b64encode(("$ErrorActionPreference='Stop';"
                         "[Console]::OutputEncoding=[Text.Encoding]::UTF8;" + script).encode("utf-16le")).decode("ascii")
    try:
        result = subprocess.run([str(path), "-NoProfile", "-NonInteractive", "-EncodedCommand", encoded],
                                capture_output=True, encoding="utf-8", errors="replace", timeout=90 if admin else 16,
                                creationflags=subprocess.CREATE_NO_WINDOW, check=False)
    except subprocess.TimeoutExpired:
        detail = "Windows did not return a result. Refresh the current state before retrying." if admin else "Windows took too long to respond."
        raise RuntimeError(detail) from None
    if result.returncode:
        detail = "Windows declined or could not complete this change. Check the UAC prompt and your account permissions." if admin else "Windows could not read the requested information."
        raise RuntimeError(detail)
    return result.stdout.strip()


def device_rows():
    _windows()
    api = ctypes.WinDLL("cfgmgr32")
    ulong, string = wintypes.ULONG, wintypes.LPWSTR
    pointer = ctypes.POINTER(ulong)
    api.CM_Get_Device_ID_List_SizeW.argtypes = (pointer, wintypes.LPCWSTR, ulong)
    api.CM_Get_Device_ID_ListW.argtypes = (wintypes.LPCWSTR, string, ulong, ulong)
    api.CM_Locate_DevNodeW.argtypes = (pointer, wintypes.LPCWSTR, ulong)
    api.CM_Get_DevNode_Status.argtypes = (pointer, pointer, ulong, ulong)
    api.CM_Get_DevNode_Registry_PropertyW.argtypes = (ulong, ulong, pointer, wintypes.LPVOID, pointer, ulong)
    flags, size = 0x100, ulong()  # CM_GETIDLIST_FILTER_PRESENT
    for _ in range(3):
        if api.CM_Get_Device_ID_List_SizeW(ctypes.byref(size), None, flags):
            raise RuntimeError("Windows could not enumerate Plug and Play devices.")
        buffer = ctypes.create_unicode_buffer(size.value)
        if api.CM_Get_Device_ID_ListW(None, buffer, size, flags) == 0:
            break
    else:
        raise RuntimeError("The device list changed during enumeration. Refresh and retry.")

    def property_text(node, code):
        text = ctypes.create_unicode_buffer(512)
        length = ulong(ctypes.sizeof(text))
        error = api.CM_Get_DevNode_Registry_PropertyW(node, code, None, text, ctypes.byref(length), 0)
        return text.value if not error else ""

    rows = []
    for identifier in filter(None, buffer[:].split("\0")):
        node, status, problem = ulong(), ulong(), ulong()
        if api.CM_Locate_DevNodeW(ctypes.byref(node), identifier, 0):
            continue  # Removed while enumeration was in flight.
        error = api.CM_Get_DevNode_Status(ctypes.byref(status), ctypes.byref(problem), node, 0)
        name = property_text(node, 13) or property_text(node, 1) or identifier
        category = property_text(node, 8) or "Other"
        rows.append(DeviceRow(identifier, name, category, None if error else problem.value))
    return sorted(rows, key=lambda row: (row.category.casefold(), row.name.casefold(), row.identifier))


def change_device(device, enable):
    identifier = device.identifier
    if not re.fullmatch(r"[A-Za-z0-9_.-]+\\[^*?\[\]\x00-\x1f]{1,480}", identifier):
        raise ValueError("Select an exact Windows device instance.")
    # Quoting keeps characters such as ampersands literal in device IDs.
    literal = "'" + identifier.replace("'", "''") + "'"
    action = "Enable" if enable else "Disable"
    _powershell(f"$id={literal}; $pnp=Join-Path $env:SystemRoot 'System32/pnputil.exe'; "
                f"& $pnp '/{action.lower()}-device' $id | Out-Null; "
                f"if ($LASTEXITCODE -notin 0, 3010) {{ "
                "$d=@(Get-PnpDevice -InstanceId $id | Where-Object InstanceId -EQ $id); "
                "if ($d.Count -ne 1) { throw 'Device changed' }; "
                f"{action}-PnpDevice -InputObject $d[0] -Confirm:$false | Out-Null }}",
                admin=True)
    current = next((item for item in device_rows() if item.identifier.casefold() == identifier.casefold()), None)
    if current and (current.problem == 0 if enable else current.problem == 22):
        return f"{current.name} · {current.status}."
    return f"Windows processed the request for {device.name}. Refresh to check the device state."


def parse_clock(text):
    raw = text.strip().replace("T", " ").upper().replace("A.M.", "AM").replace("P.M.", "PM")
    formats = ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%H:%M:%S", "%H:%M", "%I:%M %p", "%I %p")
    for pattern in formats:
        try:
            value = datetime.strptime(raw, pattern)
        except ValueError:
            continue
        if "%Y" not in pattern:
            value = datetime.combine(datetime.now().date(), value.time())
        if value.year >= 1601:
            return value
    raise ValueError("Use YYYY-MM-DD HH:MM or HH:MM with the Windows local time.")


def set_clock(value):
    args = ", ".join(str(part) for part in (value.year, value.month, value.day, value.hour, value.minute, value.second))
    _powershell(f"$d=[datetime]::new({args},[DateTimeKind]::Local); Set-Date -Date $d | Out-Null", admin=True)
    if abs((datetime.now() - value).total_seconds()) < 10:
        return f"Windows local clock set to {value:%Y-%m-%d %H:%M:%S}."
    return "Windows processed the request. Check Date & time for the current value and automatic synchronization."


def desktop_bounds():
    _windows()
    metric = ctypes.windll.user32.GetSystemMetrics
    return tuple(metric(index) for index in (76, 77, 78, 79))  # Virtual screen bounds.


def scroll_wheel(steps, horizontal=False):
    _windows()

    class MouseInput(ctypes.Structure):
        _fields_ = [
            ("x", wintypes.LONG), ("y", wintypes.LONG), ("data", wintypes.DWORD),
            ("flags", wintypes.DWORD), ("time", wintypes.DWORD), ("extra", ctypes.c_size_t),
        ]

    class Input(ctypes.Structure):
        _fields_ = [("kind", wintypes.DWORD), ("mouse", MouseInput)]

    api = ctypes.WinDLL("user32", use_last_error=True)
    api.SendInput.argtypes = (wintypes.UINT, ctypes.POINTER(Input), ctypes.c_int)
    api.SendInput.restype = wintypes.UINT
    event = Input(0, MouseInput(0, 0, steps * 120, 0x1000 if horizontal else 0x0800, 0, 0))
    if api.SendInput(1, ctypes.byref(event), ctypes.sizeof(event)) != 1:
        raise OSError("Windows declined the wheel input.")


def background_type(title, field_name, text, cancelled=lambda: False):
    """Append literal text through UI Automation to one named Windows edit field."""
    _windows()
    from app_permissions import validate_typing_text

    valid, detail = validate_typing_text(text)
    if not valid:
        raise ValueError(detail)
    try:
        from comtypes import CoInitialize, CoUninitialize
        from pywinauto import Desktop
        from pywinauto.uia_defines import NoPatternInterfaceError
    except ImportError:
        raise RuntimeError("Install the Windows requirements to enable background typing.") from None
    CoInitialize()
    try:
        desktop = Desktop(backend="uia")
        windows = [item for item in desktop.windows(title=title) if item.process_id() != os.getpid()]
        if len(windows) != 1:
            raise ValueError("Enter a unique, exact window title. Use List windows to find it.")
        fields = []
        for candidate in windows[0].descendants(control_type="Edit"):
            name = candidate.element_info.name.strip()
            if field_name and field_name.casefold() != name.casefold():
                continue
            if not candidate.is_enabled() or candidate.element_info.element.CurrentIsPassword:
                continue
            try:
                value = candidate.iface_value
            except (AttributeError, NotImplementedError, NoPatternInterfaceError):
                continue
            if not value.CurrentIsReadOnly:
                fields.append((name, value))
        if len(fields) != 1:
            names = ", ".join(dict.fromkeys(name for name, _ in fields if name))
            hint = f" Choose an exact field label from {names[:180]}." if names else " Use the on-screen keyboard for this window."
            raise RuntimeError("JARVIS needs one editable field exposed by the app." + hint)
        _, value = fields[0]
        before = value.CurrentValue or ""
        if cancelled():
            raise InterruptedError("Background typing cancelled.")
        if (value.CurrentValue or "") != before:
            raise RuntimeError("The text field changed. Retry when the app is idle.")
        wanted = before + text
        value.SetValue(wanted)
        if value.CurrentValue == wanted:
            return f"Text appended in {title}."
        raise RuntimeError("The app did not confirm the updated text. Check the selected field.")
    finally:
        CoUninitialize()


def internet_speed(cancelled, open_url=urlopen):
    """Estimate throughput with small HTTPS transfers to Cloudflare."""
    base = "https://speed.cloudflare.com"
    samples = []
    for direction, size in (("Download", 5_000_000), ("Upload", 1_000_000)):
        if cancelled():
            raise InterruptedError("Speed check cancelled.")
        path = f"/__down?bytes={size}" if direction == "Download" else "/__up"
        request = Request(base + path, data=bytes(size) if direction == "Upload" else None,
                          headers={"Cache-Control": "no-cache", "Content-Type": "application/octet-stream"})
        start = monotonic()
        try:
            response = open_url(request, timeout=7)
        except HTTPError as error:
            error.close()
            raise OSError(f"Cloudflare could not complete the {direction.lower()} test (HTTP {error.code}).") from None
        except URLError:
            raise OSError("Could not reach the Cloudflare speed-test service. Check your internet connection.") from None
        with response:
            ready = monotonic()
            count = 0
            if direction == "Download":
                while count < size:
                    if cancelled():
                        raise InterruptedError("Speed check cancelled.")
                    if monotonic() - start > 15:
                        raise TimeoutError("The download sample exceeded 15 seconds.")
                    chunk = response.read(min(64_000, size - count))
                    if not chunk:
                        break
                    count += len(chunk)
                if count != size:
                    raise OSError("The test server returned an incomplete download.")
            else:
                response.read(4096)
                count = size
        Mbps = count * 8 / max(monotonic() - start, .001) / 1_000_000
        samples.append(f"{direction} · {Mbps:.1f} Mbps")
        if direction == "Download":
            samples.append(f"HTTP response time · {(ready - start) * 1000:.0f} ms")
    return "\n".join([*samples, "Cloudflare · 5 MB down and 1 MB up · short transfer estimate"])


def network_activity(cancelled):
    """Measure the PC's current receive and transmit activity without a server."""
    before = psutil.net_io_counters()
    start = monotonic()
    for _ in range(10):
        if cancelled():
            raise InterruptedError("Network activity check cancelled.")
        sleep(.1)
    after = psutil.net_io_counters()
    if before is None or after is None:
        raise OSError("Windows did not provide network counters.")
    elapsed = monotonic() - start
    receive = max(0, after.bytes_recv - before.bytes_recv) * 8 / elapsed / 1_000_000
    transmit = max(0, after.bytes_sent - before.bytes_sent) * 8 / elapsed / 1_000_000
    return f"Current network activity\nReceive · {receive:.2f} Mbps\nTransmit · {transmit:.2f} Mbps"
