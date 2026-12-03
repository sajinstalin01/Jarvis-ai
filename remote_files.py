"""Read-only phone access to the folder explicitly selected at the desktop."""
from dataclasses import dataclass
from itertools import islice
from pathlib import Path, PurePosixPath
import os
import stat

MAX_FILE_SIZE = 32 * 1024 * 1024
MAX_ITEMS = 250


def _link_or_junction(info):
    return stat.S_ISLNK(info.st_mode) or bool(
        getattr(info, "st_file_attributes", 0) & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)
    )


def _verified_open_path(handle):
    if os.name == "nt":
        import ctypes
        import msvcrt
        from ctypes import wintypes

        get_path = ctypes.WinDLL("kernel32", use_last_error=True).GetFinalPathNameByHandleW
        get_path.argtypes = [wintypes.HANDLE, wintypes.LPWSTR, wintypes.DWORD, wintypes.DWORD]
        get_path.restype = wintypes.DWORD
        buffer = ctypes.create_unicode_buffer(32768)
        count = get_path(msvcrt.get_osfhandle(handle.fileno()), buffer, len(buffer), 0)
        if not 0 < count < len(buffer):
            raise OSError("The open file path cannot be verified.")
        value = buffer.value
        if value.startswith("\\\\?\\UNC\\"):
            value = "\\\\" + value[8:]
        elif value.startswith("\\\\?\\"):
            value = value[4:]
        return Path(value)
    try:
        return Path(os.readlink(f"/proc/self/fd/{handle.fileno()}"))
    except OSError as exc:
        raise OSError("The open file path cannot be verified on this system.") from exc


@dataclass(frozen=True)
class SharedFolder:
    root: Path

    @classmethod
    def select(cls, directory):
        if not directory:
            raise ValueError("Choose a folder.")
        root = Path(directory).expanduser().resolve(strict=True)
        if not root.is_dir():
            raise ValueError("Choose a folder.")
        if root == root.parent:
            raise ValueError("Choose a folder below the drive root.")
        return cls(root)

    def _resolve(self, relative):
        value = str(relative or "")
        if len(value) > 1800 or "\\" in value or ":" in value or "\x00" in value:
            raise ValueError("Invalid folder path.")
        if _link_or_junction(self.root.lstat()):
            raise ValueError("The shared folder changed.")
        path = PurePosixPath(value)
        if path.is_absolute() or ".." in path.parts:
            raise ValueError("Invalid folder path.")
        target = self.root
        for part in path.parts:
            target = target / part
            if _link_or_junction(target.lstat()):
                raise ValueError("Links and redirected locations are outside this share.")
        target.resolve(strict=True).relative_to(self.root)
        return target

    def listing(self, relative):
        folder = self._resolve(relative)
        if not folder.is_dir():
            raise ValueError("Choose a folder.")
        entries = []
        with os.scandir(folder) as stream:
            sampled = list(islice(stream, MAX_ITEMS + 1))
        for item in sampled[:MAX_ITEMS]:
            try:
                info = item.stat(follow_symlinks=False)
                if _link_or_junction(info) or not (stat.S_ISDIR(info.st_mode) or stat.S_ISREG(info.st_mode)):
                    continue
                directory = stat.S_ISDIR(info.st_mode)
                rel = Path(item.path).relative_to(self.root).as_posix()
                self._resolve(rel)
                entries.append({"name": item.name, "path": rel, "kind": "folder" if directory else "file",
                                "size": None if directory else info.st_size,
                                "download": not directory and info.st_size <= MAX_FILE_SIZE})
            except (OSError, ValueError):
                continue
        entries.sort(key=lambda row: (row["kind"] != "folder", row["name"].casefold()))
        rel = folder.relative_to(self.root)
        return {"folder": self.root.name if not rel.parts else folder.name, "parent": rel.parent.as_posix() if rel.parts else None,
                "entries": entries, "limited": len(sampled) > MAX_ITEMS}

    def open_download(self, relative):
        path = self._resolve(relative)
        info = path.stat()
        if not stat.S_ISREG(info.st_mode) or info.st_size > MAX_FILE_SIZE:
            raise ValueError("File is unavailable or exceeds the download limit.")
        flags = os.O_RDONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_NONBLOCK", 0) | getattr(os, "O_NOFOLLOW", 0)
        handle = os.fdopen(os.open(path, flags), "rb")
        try:
            checked = os.fstat(handle.fileno())
            _verified_open_path(handle).relative_to(self.root)
            if not stat.S_ISREG(checked.st_mode) or checked.st_size > MAX_FILE_SIZE:
                raise ValueError("File is unavailable or exceeds the download limit.")
            return handle, path.name, checked.st_size
        except BaseException:
            handle.close()
            raise
