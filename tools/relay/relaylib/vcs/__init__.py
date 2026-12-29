"""VCS isolation backends (SR-VCS)."""
from __future__ import annotations

from .base import VcsBackend
from .git import GitVcs
from .none import NoneVcs
from .repo import RepoVcs

__all__ = ["VcsBackend", "GitVcs", "NoneVcs", "RepoVcs", "make_vcs"]


def make_vcs(pr, cfg, ws) -> VcsBackend:
    if cfg.vcs == "git":
        return GitVcs(pr, cfg, ws)
    if cfg.vcs == "none":
        return NoneVcs(pr, cfg, ws)
    if cfg.vcs == "repo-multigit":
        return RepoVcs(pr, cfg, ws)
    from ..util import RelayError

    raise RelayError(3, f"vcs '{cfg.vcs}' is not available yet")
