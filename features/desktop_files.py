"""Explicit, local file requests shared by the Windows HUD and its command input."""
import os
import re
from dataclasses import dataclass
from pathlib import Path

from PyQt6.QtCore import QFile, QStandardPaths


@dataclass(frozen=True)
class FileRequest:
    action: str
    source: str = ""
    destination: str = ""
    kind: str = ""


def parse_file_request(text):
    text = text.strip()
    if text.casefold() in {"open file manager", "open file explorer", "open folder options"}:
        return None
    if text.casefold().rstrip(".!?") in {"show drives", "show my drives", "list drives", "list my drives",
                                         "open my drives", "manage drives", "show all drives", "fm drives"}:
        return FileRequest("drives")
    drive = re.fullmatch(r"(?:open|browse|show) (?:drive ([a-z])|([a-z]) drive)[:.!?]?", text, re.I)
    if drive:
        return FileRequest("browse", (drive[1] or drive[2]).upper() + ":\\", kind="folder")
    # Quotes let paths include connector words such as 'to' and 'in'.
    atom = r'("[^"\r\n]+"|[^"\r\n]+?)'
    create = re.fullmatch(r"(?:create|make) (?:a |an )?(file|folder) " + atom + r" in " + atom, text, re.I)
    if create:
        return FileRequest("create", create[2], create[3], create[1].lower())
    pair = re.fullmatch(r"(copy|move|rename) (?:the )?(file|folder) " + atom + r" (?:to|into) " + atom, text, re.I)
    if pair:
        return FileRequest(pair[1].lower(), pair[3], pair[4], pair[2].lower())
    single = re.fullmatch(r"(open|browse|show|recycle|delete) (?:the )?(file|folder) " + atom, text, re.I)
    if single:
        verb, kind, value = single.groups()
        if verb.lower() in {"delete", "recycle"}:
            action = "recycle"
        elif kind.lower() == "folder":
            action = "browse"
        else:
            action = "open" if verb.lower() == "open" else "reveal"
        return FileRequest(action, value, kind=kind.lower())
    return None


def unquote(value):
    return value.strip().removeprefix('"').removesuffix('"')


def location(value, base=None):
    raw = unquote(value)
    if not raw or "\x00" in raw or raw.startswith(("\\\\?\\", "\\\\.\\", "//?/", "//./")):
        raise ValueError("Choose a regular file or folder path.")
    path = Path(raw).expanduser()
    if path.is_absolute():
        return path
    if path.drive or path.root:
        raise ValueError("Use the complete drive path.")
    known = {"downloads": "DownloadLocation", "documents": "DocumentsLocation", "desktop": "DesktopLocation",
             "pictures": "PicturesLocation", "music": "MusicLocation", "videos": "MoviesLocation", "home": "HomeLocation"}
    if path.parts and path.parts[0].casefold() in known:
        key = known[path.parts[0].casefold()]
        folder = QStandardPaths.writableLocation(getattr(QStandardPaths.StandardLocation, key))
        if folder:
            return Path(folder).joinpath(*path.parts[1:])
    if base is None:
        raise ValueError("Open a folder first or give an absolute path.")
    return Path(base) / path


def item_name(value):
    name = unquote(value)
    if (not name or name in {".", ".."} or any(c in name for c in '<>:"/\\|?*')
            or any(ord(c) < 32 for c in name) or name.endswith((".", " "))
            or re.fullmatch(r"(?:con|prn|aux|nul|com[1-9]|lpt[1-9])(?:\..*)?", name, re.I)):
        raise ValueError("Enter a single Windows file or folder name.")
    return name


def shell_transfer(source, destination, move):
    """Ask Windows Explorer to perform a cross-volume copy/move with its progress UI."""
    import ctypes
    from ctypes import wintypes
    if os.name != "nt":
        raise OSError("Windows Explorer is required for this operation.")
    class Operation(ctypes.Structure):
        if ctypes.sizeof(ctypes.c_void_p) == 4:
            _pack_ = 1
        _fields_ = [("hwnd", wintypes.HWND), ("wFunc", wintypes.UINT), ("pFrom", wintypes.LPCWSTR),
                    ("pTo", wintypes.LPCWSTR), ("fFlags", wintypes.WORD), ("aborted", wintypes.BOOL),
                    ("mapping", wintypes.HANDLE), ("title", wintypes.LPCWSTR)]
    origin = ctypes.create_unicode_buffer(str(source) + "\0")
    dest = ctypes.create_unicode_buffer(str(destination) + "\0")
    op = Operation()
    op.wFunc = 1 if move else 2  # FO_MOVE or FO_COPY
    op.pFrom = ctypes.cast(origin, wintypes.LPCWSTR)
    op.pTo = ctypes.cast(dest, wintypes.LPCWSTR)
    op.fFlags = 0x40 | 0x08  # Allow Explorer undo and preserve collisions with a new name.
    shell = ctypes.windll.shell32.SHFileOperationW
    shell.argtypes = [ctypes.POINTER(Operation)]
    shell.restype = ctypes.c_int
    # This function runs on a fresh worker thread.
    ole = ctypes.windll.ole32
    hr = ole.CoInitializeEx(None, 2)
    if hr < 0:
        raise OSError(f"Windows Shell initialization failed ({hr}).")
    try:
        code = shell(ctypes.byref(op))
    finally:
        ole.CoUninitialize()
    if op.aborted:
        raise OSError("Windows stopped the transfer. Check the destination for completed items.")
    if code:
        raise OSError(f"Windows reported a transfer error ({code}). Check the source and destination.")


def apply_file_request(request, base):
    """Run one approved filesystem operation, keeping the selected path literal."""
    action = request.action
    if action == "create":
        dest = location(request.destination, base) / item_name(request.source)
        if request.kind == "folder":
            dest.mkdir()
        else:
            dest.touch(exist_ok=False)
        return f"Created {dest}"
    src = location(request.source, base)
    if src.is_symlink() or getattr(src.lstat(), "st_reparse_tag", 0) == 0xA0000003:  # Windows junction
        raise ValueError("Manage this link or junction in File Explorer.")
    if not src.exists() or (request.kind and src.is_dir() != (request.kind == "folder")):
        raise ValueError("The selected file or folder no longer matches the request.")
    actual = src.resolve(strict=True)
    if actual == Path(actual.anchor) or actual in {Path.home().resolve(), Path.cwd().resolve()}:
        raise ValueError("Choose an item inside this folder or drive.")
    if action == "rename":
        target = src.with_name(item_name(request.destination))
        if os.path.lexists(target):
            raise FileExistsError(f"The name already exists: {target}")
        src.rename(target)
        return f"Renamed to {target}"
    if action == "recycle":
        result = QFile.moveToTrash(str(src))
        if not (result[0] if isinstance(result, tuple) else result):
            raise OSError("The Recycle Bin is unavailable for this item.")
        return f"Moved to the Recycle Bin: {src}"
    if action not in {"copy", "move"}:
        raise ValueError("Unknown file operation.")
    folder = location(request.destination, base).resolve(strict=True)
    if not folder.is_dir() or folder == actual or actual in folder.parents:
        raise ValueError("Choose a destination folder outside the source.")
    if os.path.lexists(folder / src.name):
        raise FileExistsError(f"The destination already contains {src.name}.")
    shell_transfer(src, folder, action == "move")
    return f"{'Moved' if action == 'move' else 'Copied'} {src.name} to {folder}"
