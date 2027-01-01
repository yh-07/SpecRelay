"""STALE derivation (SR-LOCK-4, S-3)."""
from __future__ import annotations

import datetime as dt
from pathlib import Path
from typing import Any

from .. import paths, util


def _aware(value: dt.datetime) -> dt.datetime:
    if value.tzinfo is None:
        return value.astimezone()
    return value


def _get(claim: Any, name: str) -> str:
    if isinstance(claim, dict):
        return str(claim.get(name, ""))
    return str(getattr(claim, name, ""))


def _claimed_at(claim: Any) -> dt.datetime | None:
    raw = _get(claim, "claimed_at")
    try:
        return _aware(dt.datetime.fromisoformat(raw))
    except (TypeError, ValueError):
        return None


def _latest_mtime(claim: Any, ws: Any, packet: Any) -> float:
    if packet is None:
        return 0.0
    files = list(getattr(packet, "files_allowed", []) or [])
    root = Path(ws.code_root)
    if not files or not root.is_dir():
        return 0.0
    latest = 0.0
    directories: list[str] = []
    for pattern in files:
        prefix = paths.glob_prefix(pattern)
        directory = prefix.rsplit("/", 1)[0] if "/" in prefix else "."
        if directory not in directories:
            directories.append(directory)
    for directory in directories:
        start = root if directory == "." else root / directory
        if not start.is_dir():
            continue
        # Walk only below the static prefix of each files_allowed glob, never the whole
        # (possibly huge, e.g. Android) code root.
        for path in start.rglob("*"):
            if not path.is_file() or ".git" in path.parts:
                continue
            rel = path.relative_to(root).as_posix()
            if any(paths.match(rel, pattern) for pattern in files):
                try:
                    latest = max(latest, path.stat().st_mtime)
                except OSError:
                    continue
    return latest


def _latest_commit(claim: Any) -> float:
    workdir = _get(claim, "workdir")
    if not workdir:
        return 0.0
    root = Path(workdir)
    if not root.is_dir():
        return 0.0
    result = util.run_git(["log", "-1", "--format=%ct"], root, timeout=30)
    if result.returncode != 0:
        return 0.0
    try:
        return float(result.stdout.strip())
    except ValueError:
        return 0.0


def is_stale(claim: Any, cfg: Any, ws: Any, packet: Any = None, now: dt.datetime | None = None) -> bool:
    claimed = _claimed_at(claim)
    if claimed is None:
        return False
    current = _aware(now or util.now())
    if (current - claimed).total_seconds() <= float(cfg.stale_hours) * 3600:
        return False
    if cfg.vcs == "none":
        return _latest_mtime(claim, ws, packet) <= claimed.timestamp()
    return _latest_commit(claim) <= claimed.timestamp()
