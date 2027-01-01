"""Cross-platform path helpers (SR-XP-3)."""
from __future__ import annotations

import fnmatch
import os
from pathlib import Path, PurePosixPath
from typing import Iterable

WINDOWS_RESERVED = {
    "CON",
    "PRN",
    "AUX",
    "NUL",
    *(f"COM{i}" for i in range(1, 10)),
    *(f"LPT{i}" for i in range(1, 10)),
}

WINDOWS_BAD_CHARS = set(':"<>|')

_GLOB_CHARS = "*?["


def to_posix(value: str) -> str:
    return value.replace("\\", "/")


def match(path: str, pattern: str) -> bool:
    """Case-sensitive fnmatch (XP-b)."""
    return fnmatch.fnmatchcase(to_posix(path), to_posix(pattern))


def has_glob(pattern: str) -> bool:
    return any(ch in pattern for ch in _GLOB_CHARS)


def glob_prefix(pattern: str) -> str:
    """Text before the first glob metacharacter."""
    value = to_posix(pattern)
    for index, ch in enumerate(value):
        if ch in _GLOB_CHARS:
            return value[:index]
    return value


def scope_dirs(pattern: str) -> list[str]:
    """Directories to snapshot for a files_allowed entry.

    For a glob: the directory containing it and that directory's parent.
    For a literal file: its directory and the parent of that directory.
    """
    value = to_posix(pattern)
    if has_glob(value):
        prefix = glob_prefix(value)
        base = prefix.rsplit("/", 1)[0] if "/" in prefix else ""
    else:
        base = value.rsplit("/", 1)[0] if "/" in value else ""
    base = base or "."
    dirs: list[str] = []
    for candidate in (base, _parent_dir(base)):
        if candidate not in dirs:
            dirs.append(candidate)
    return dirs


def _parent_dir(value: str) -> str:
    if not value:
        return "."
    if value == ".":
        return "."
    if "/" in value:
        parent = value.rsplit("/", 1)[0]
        return parent or "."
    return "."


def is_windows_reserved(name: str) -> bool:
    stem = to_posix(name).rsplit("/", 1)[-1].split(".", 1)[0]
    return stem.upper() in WINDOWS_RESERVED


def bad_windows_chars(value: str) -> bool:
    return any(ch in WINDOWS_BAD_CHARS or ord(ch) < 32 for ch in value)


def case_collisions(paths: Iterable[str]) -> list[tuple[str, str]]:
    """Return pairs of sibling paths that differ only by case."""
    seen: dict[tuple[str, str], str] = {}
    collisions: list[tuple[str, str]] = []
    for raw in paths:
        value = to_posix(raw)
        parent, _, name = value.rpartition("/")
        key = (parent.lower(), name.lower())
        previous = seen.get(key)
        if previous is not None and previous != value:
            collisions.append((previous, value))
        else:
            seen[key] = value
    return collisions


def is_network_path(path: Path | str) -> bool:
    """True for UNC paths / network filesystems (SR-LOCK-6)."""
    value = str(path)
    if os.name == "nt" or value.startswith("\\\\"):
        if value.replace("/", "\\").startswith("\\\\"):
            return True
        return _windows_remote_drive(value)
    try:
        mounts = Path("/proc/mounts").read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return False
    target = str(Path(path).resolve())
    best_mount = ""
    best_type = ""
    for line in mounts:
        parts = line.split()
        if len(parts) < 3:
            continue
        mount, fstype = parts[1], parts[2]
        if target == mount or target.startswith(mount.rstrip("/") + "/"):
            if len(mount) >= len(best_mount):
                best_mount, best_type = mount, fstype
    return best_type.lower() in {"nfs", "nfs4", "cifs", "smbfs", "smb3"}


def _windows_remote_drive(value: str) -> bool:
    """True when a drive letter is a mapped network drive (GetDriveTypeW == DRIVE_REMOTE)."""
    if os.name != "nt":
        return False
    drive = os.path.splitdrive(os.path.abspath(value))[0]
    if not drive:
        return False
    if drive.startswith("\\\\"):
        return True
    try:
        import ctypes  # stdlib; Windows only

        drive_remote = 4
        return ctypes.windll.kernel32.GetDriveTypeW(drive + "\\") == drive_remote
    except (AttributeError, OSError):
        return False


def relative_posix(path: Path | str, root: Path | str) -> str:
    return Path(path).resolve().relative_to(Path(root).resolve()).as_posix()


def is_absolute_any(value: str) -> bool:
    """Absolute on the host or in POSIX form (config portability check)."""
    return Path(value).is_absolute() or PurePosixPath(value).is_absolute()
