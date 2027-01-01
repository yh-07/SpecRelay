"""relay drop (SR-DROP)."""
from __future__ import annotations

import argparse
import json
import shutil
from pathlib import Path

from .. import docs
from ..lock import make_backend
from ..state import load_claims
from ..util import RelayError, atomic_write, today
from .common import load_project

DECISIONS_TEMPLATE = "# Decisions\n\n## Active\n\n## Dropped\n\n## Retired\n"


def _append_dropped(pr: Path, line: str) -> None:
    append_log(pr, "Dropped", line)


def append_log(pr: Path, section: str, line: str) -> None:
    """Append a one-line record under '## <section>' of docs/DECISIONS.md."""
    path = pr / "docs" / "DECISIONS.md"
    text = docs.read_text(path) if path.is_file() else DECISIONS_TEMPLATE
    lines = text.splitlines()
    wanted = f"## {section}".lower()
    heading = next((index for index, item in enumerate(lines) if item.strip().lower() == wanted), None)
    if heading is None:
        lines.extend(["", f"## {section}"])
        heading = len(lines) - 1
    end = next((index for index in range(heading + 1, len(lines)) if lines[index].startswith("## ")), len(lines))
    insert_at = end
    while insert_at > heading + 1 and not lines[insert_at - 1].strip():
        insert_at -= 1
    lines.insert(insert_at, line)
    atomic_write(path, "\n".join(lines).rstrip("\n") + "\n")


def run(args: argparse.Namespace) -> int:
    project, cfg, ws = load_project(args)
    pr = project.planning_root
    change = args.change
    root = docs.change_dir(pr, change)
    if not root.is_dir():
        raise RelayError(2, f"unknown change '{change}'")
    claims = sorted(
        (claim for claim in load_claims(pr).values() if claim.change == change),
        key=lambda claim: claim.key,
    )
    if claims and not args.force:
        keys = ", ".join(claim.key for claim in claims)
        raise RelayError(1, f"change '{change}' has active claims: {keys}; use --force to drop and release")
    if claims:
        backend = make_backend(pr, cfg, ws)
        for claim in claims:
            backend.release(claim.key)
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
