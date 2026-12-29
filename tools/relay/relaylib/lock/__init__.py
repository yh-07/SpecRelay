"""Lock backends (SR-LOCK)."""
from __future__ import annotations

from typing import TYPE_CHECKING

from .base import LockBackend
from .git_branch import GitBranchLock
from .lockfile import LockfileLock
from .planning_git import PlanningGitLock

if TYPE_CHECKING:  # pragma: no cover
    from ..config import Config, Workspace

__all__ = ["LockBackend", "GitBranchLock", "LockfileLock", "PlanningGitLock", "make_backend"]


def make_backend(pr, cfg: "Config", ws: "Workspace") -> LockBackend:
    backend = cfg.lock_backend
    if backend == "planning-git":
        return PlanningGitLock(pr, cfg, ws)
    if backend == "lockfile":
        return LockfileLock(pr, cfg, ws)
    if backend == "git-branch":
        return GitBranchLock(pr, cfg, ws)
    raise ValueError(f"unknown lock backend: {backend}")
