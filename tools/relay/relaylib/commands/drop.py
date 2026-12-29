"""relay drop (SR-DROP)."""
from __future__ import annotations

import argparse
import json
import shutil
from pathlib import Path

from .. import docs
from ..state import load_claims
from ..util import RelayError, atomic_write, today
from .common import load_project

DECISIONS_TEMPLATE = "# Decisions\n\n## Active\n\n## Dropped\n"


def _append_dropped(pr: Path, line: str) -> None:
    path = pr / "docs" / "DECISIONS.md"
    text = docs.read_text(path) if path.is_file() else DECISIONS_TEMPLATE
    lines = text.splitlines()
    heading = next((index for index, item in enumerate(lines) if item.strip().lower() == "## dropped"), None)
    if heading is None:
        lines.extend(["", "## Dropped"])
        heading = len(lines) - 1
    end = next((index for index in range(heading + 1, len(lines)) if lines[index].startswith("## ")), len(lines))
    insert_at = end
    while insert_at > heading + 1 and not lines[insert_at - 1].strip():
        insert_at -= 1
    lines.insert(insert_at, line)
    atomic_write(path, "\n".join(lines).rstrip("\n") + "\n")


def run(args: argparse.Namespace) -> int:
    project, cfg, _ = load_project(args)
    pr = project.planning_root
    change = args.change
    root = docs.change_dir(pr, change)
    if not root.is_dir():
        raise RelayError(2, f"unknown change '{change}'")
    claims = [claim for claim in load_claims(pr).values() if claim.change == change]
    if claims and not args.force:
        keys = ", ".join(sorted(claim.key for claim in claims))
        raise RelayError(1, f"change '{change}' has active claims: {keys}; use --force to drop and release")
    if claims:
        # Lockfile claims are the lock itself. The other backends are wired to
        # relaylib.lock when those backends land (M3).
        if cfg.lock_backend != "lockfile":
            raise RelayError(
                3,
                f"drop --force cannot release '{cfg.lock_backend}' locks yet; run relay release for each claim first",
            )
        for claim in claims:
            claim.path.unlink(missing_ok=True)
    shutil.rmtree(root)
    line = f"- {today()} DROPPED {change}: {args.reason}"
    _append_dropped(pr, line)
    if args.json:
        print(
            json.dumps(
                {"relay_output": 1, "dropped": change, "released": len(claims), "decision": line},
                ensure_ascii=False,
            )
        )
    else:
        print(f"dropped {change} (released {len(claims)} claim(s))")
    return 0
