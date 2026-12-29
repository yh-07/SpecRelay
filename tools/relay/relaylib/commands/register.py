"""relay register (SR-PROJ-1, S-7)."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .. import config as config_mod
from ..project import find_upward_root, register_project
from ..util import RelayError


def run(args: argparse.Namespace) -> int:
    cwd = Path.cwd().resolve()
    if args.planning_root:
        planning_root = Path(args.planning_root).resolve()
    else:
        planning_root = find_upward_root(cwd) or (cwd if (cwd / "tools/relay/config.json").is_file() else None)
        if planning_root is None:
            raise RelayError(2, "run `relay register` inside a planning root or pass --planning-root")
    cfg = config_mod.load(planning_root)
    for warning in cfg.warnings:
        print(f"relay: warning: {warning}", file=sys.stderr)

    code_root = Path(args.code_root).resolve() if args.code_root else None
    worktree_base = Path(args.worktree_base).resolve() if args.worktree_base else None
    entry = register_project(
        args.name,
        planning_root,
        code_root=code_root,
        worktree_base=worktree_base,
        force=bool(args.force),
    )
    if args.json:
        print(json.dumps({"relay_output": 1, "project": args.name, "entry": entry}, ensure_ascii=False))
    else:
        print(f"registered {args.name} -> {entry['planning_root']}")
    return 0
