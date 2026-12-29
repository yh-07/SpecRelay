"""Shared command setup."""
from __future__ import annotations

import sys
from typing import Any

from .. import config as config_mod
from ..project import Project, resolve_project


def load_project(args: Any) -> tuple[Project, config_mod.Config, config_mod.Workspace]:
    project = resolve_project(getattr(args, "project", None))
    cfg = project.config()
    for warning in cfg.warnings:
        print(f"relay: warning: {warning}", file=sys.stderr)
    return project, cfg, project.workspace(cfg)
