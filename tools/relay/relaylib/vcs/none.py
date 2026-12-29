"""vcs=none: SHA-256 snapshots; copy or inplace isolation (V-4)."""
from __future__ import annotations

import shutil
from pathlib import Path
from typing import Any

from ..util import RelayError
from . import base


def _ignore(_directory: str, names: list[str]) -> set[str]:
    return {name for name in names if name == ".git"}


class NoneVcs:
    def __init__(self, pr: Path, cfg: Any, ws: Any) -> None:
        self.pr = Path(pr)
        self.cfg = cfg
        self.ws = ws
        self.cr = Path(ws.code_root)
        self._key = ""

    def use_key(self, key: str) -> None:
        self._key = key

    def prepare(self, key: str, packet: Any) -> Path:
        self._key = key
        if not self.cr.is_dir():
            raise RelayError(3, f"code root does not exist: {self.cr}")
        if self.cfg.isolation == "copy":
            workdir = Path(self.ws.worktree_base) / key.replace("/", "-")
            if workdir.exists():
                raise RelayError(1, f"copy workdir already exists: {workdir}")
            workdir.parent.mkdir(parents=True, exist_ok=True)
            try:
                shutil.copytree(self.cr, workdir, ignore=_ignore)
            except OSError as exc:
                raise RelayError(3, f"cannot copy code root to {workdir}: {exc}") from None
        else:
            workdir = self.cr
        base.write_snapshot(self.pr, key, self.cr, packet)
        return workdir

    def changed_files(self, workdir: Path, packet: Any) -> list[str]:
        if not self._key:
            raise RelayError(3, "no snapshot key selected")
        previous = base.read_snapshot(self.pr, self._key)
        current = base.scan_scope(Path(workdir), packet)
        changed: list[str] = []
        for name in sorted(set(previous) | set(current)):
            if previous.get(name) != current.get(name):
                changed.append(name)
        return changed

    def last_message(self, workdir: Path) -> str | None:
        return None

    def integrate(self, key: str, workdir: Path, packet: Any) -> None:
        if self.cfg.isolation != "copy":
            return
        for name in self.changed_files(Path(workdir), packet):
            print(f"copy back: {name}")

    def cleanup(self, key: str, workdir: Path) -> None:
        if self.cfg.isolation != "copy":
            return
        path = Path(workdir)
        if path.exists() and path != self.cr:
            shutil.rmtree(path)
