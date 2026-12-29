"""relay prune (SR-PRUNE)."""
from __future__ import annotations

import argparse
import json
import shutil
from pathlib import Path

from .common import load_project


def _remove(path: Path) -> int:
    if path.is_dir() and not path.is_symlink():
        count = 1
        for child in path.iterdir():
            count += _remove(child)
        path.rmdir()
        return count
    path.unlink()
    return 1


def run(args: argparse.Namespace) -> int:
    project, _, _ = load_project(args)
    archive = project.planning_root / "openspec" / "changes" / "archive"
    removed = 0
    changes: list[str] = []
    if archive.is_dir():
        for change_root in sorted(archive.iterdir()):
            if not change_root.is_dir() or change_root.is_symlink():
                continue
            for child in sorted(change_root.iterdir()):
                if child.name == "proposal.md" and child.is_file() and not child.is_symlink():
                    continue
                removed += _remove(child)
            if not change_root.is_dir():
                continue
            if not any(change_root.iterdir()):
                change_root.rmdir()
                removed += 1
            changes.append(change_root.name)
    if args.json:
        print(json.dumps({"relay_output": 1, "removed": removed, "changes": changes}, ensure_ascii=False))
    else:
        print(f"pruned {removed} entr{'y' if removed == 1 else 'ies'}")
    return 0
