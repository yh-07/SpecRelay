"""VCS backend protocol, porcelain parsing and none-backend snapshots (V-1/V-4)."""
from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any, Protocol, runtime_checkable

from .. import paths
from ..util import RelayError, atomic_write_json, now_iso, read_json


@runtime_checkable
class VcsBackend(Protocol):
    def prepare(self, key: str, packet: Any) -> Path: ...

    def changed_files(self, workdir: Path, packet: Any) -> list[str]: ...

    def last_message(self, workdir: Path) -> str | None: ...

    def integrate(self, key: str, workdir: Path, packet: Any) -> None: ...

    def cleanup(self, key: str, workdir: Path) -> None: ...


def parse_status_z(output: str) -> list[str]:
    """Parse ``git status --porcelain=v1 -z -uall`` into POSIX paths (V-1)."""
    fields = output.split("\0")
    result: list[str] = []
    index = 0
    while index < len(fields):
        entry = fields[index]
        index += 1
        if not entry:
            continue
        status = entry[:2]
        path = entry[3:] if len(entry) > 3 else ""
        if "R" in status or "C" in status:
            index += 1  # the next NUL field is the original path; keep the new one
        if path:
            result.append(path.replace("\\", "/"))
    return result


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def snapshot_path(pr: Path, key: str) -> Path:
    return Path(pr) / "snapshots" / (key.replace("/", "__") + ".json")


def scan_scope(root: Path, packet: Any) -> dict[str, str]:
    """Snapshot files allowed by the packet's directories (one level each, V-4)."""
    files_allowed = list(getattr(packet, "files_allowed", []) or [])
    directories: list[str] = []
    for pattern in files_allowed:
        for directory in paths.scope_dirs(pattern):
            if directory not in directories:
                directories.append(directory)
    result: dict[str, str] = {}
    for directory in directories:
        base = root if directory == "." else root / directory
        if not base.is_dir():
            continue
        try:
            children = list(base.iterdir())
        except OSError:
            continue
        for child in children:
            if not child.is_file() or ".git" in child.parts:
                continue
            try:
                rel = child.resolve().relative_to(root.resolve()).as_posix()
                result[rel] = sha256_file(child)
            except (OSError, ValueError):
                continue
    return result


def write_snapshot(pr: Path, key: str, root: Path, packet: Any) -> Path:
    path = snapshot_path(pr, key)
    atomic_write_json(
        path,
        {
            "key": key,
            "root": str(Path(root).resolve()),
            "created_at": now_iso(),
            "files": scan_scope(Path(root), packet),
        },
    )
    return path


def read_snapshot(pr: Path, key: str) -> dict[str, str]:
    path = snapshot_path(pr, key)
    if not path.is_file():
        raise RelayError(3, f"missing snapshot for {key}: {path}")
    try:
        data = read_json(path)
    except (OSError, ValueError) as exc:
        raise RelayError(3, f"invalid snapshot {path}: {exc}") from None
    files = data.get("files") if isinstance(data, dict) else None
    if not isinstance(files, dict):
        raise RelayError(3, f"invalid snapshot {path}: missing files map")
    return {str(name): str(digest) for name, digest in files.items()}
