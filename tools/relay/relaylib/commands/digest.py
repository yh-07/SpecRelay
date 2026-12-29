"""relay digest (SR-DIGEST)."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from .. import docs
from ..util import RelayError
from .common import load_project


def _cap_requirements(pr: Path, cap: str) -> list[docs.Requirement]:
    specs = docs.capability_specs(pr)
    if cap not in specs:
        raise RelayError(2, f"unknown capability '{cap}'")
    return docs.parse_requirements(docs.read_text(specs[cap]))


def _change_requirements(pr: Path, change: str) -> list[dict[str, object]]:
    if not docs.change_dir(pr, change).is_dir():
        raise RelayError(2, f"unknown change '{change}'")
    rows: list[dict[str, object]] = []
    caps = docs.capability_specs(pr)
    for cap, path in docs.change_specs(pr, change).items():
        old: dict[str, str] = {}
        if cap in caps:
            old = {req.id: req.statement for req in docs.parse_requirements(docs.read_text(caps[cap]))}
        for requirement in docs.parse_requirements(docs.read_text(path)):
            section = docs.delta_section(requirement.section) or requirement.section
            row: dict[str, object] = {
                "id": requirement.id,
                "statement": requirement.statement,
                "scenarios": requirement.scenarios,
                "section": section,
                "cap": cap,
            }
            if section == "MODIFIED":
                row["old"] = old.get(requirement.id, "")
            rows.append(row)
    return rows


def _counts(rows: list[dict[str, object]]) -> dict[str, int]:
    return {name: sum(1 for row in rows if row["section"] == name) for name in docs.DELTA_SECTIONS}


def _render_cap(cap: str, requirements: list[docs.Requirement]) -> str:
    lines = [f"{cap} ({len(requirements)} requirements)"]
    for requirement in requirements:
        lines.append(
            f"  {requirement.id}  {requirement.statement or '(no statement)'}   [{requirement.scenarios} scenarios]"
        )
    return "\n".join(lines)


def _render_change(change: str, rows: list[dict[str, object]]) -> str:
    counts = _counts(rows)
    lines = [
        f"{change} delta: ADDED {counts['ADDED']} · MODIFIED {counts['MODIFIED']} · REMOVED {counts['REMOVED']}"
    ]
    for row in rows:
        section = row["section"]
        if section == "ADDED":
            lines.append(f"  + {row['id']}  {row['statement']}")
        elif section == "MODIFIED":
            lines.append(f"  ~ {row['id']}  old: {row['old']}")
            lines.append(f"               new: {row['statement']}")
        elif section == "REMOVED":
            lines.append(f"  - {row['id']}  {row['statement']}")
    return "\n".join(lines)


def run(args: argparse.Namespace) -> int:
    project, _, _ = load_project(args)
    pr = project.planning_root
    if args.cap:
        requirements = _cap_requirements(pr, args.cap)
        if args.json:
            print(
                json.dumps(
                    {
                        "relay_output": 1,
                        "cap": args.cap,
                        "requirements": [
                            {
                                "id": requirement.id,
                                "statement": requirement.statement,
                                "scenarios": requirement.scenarios,
                                "section": "CURRENT",
                            }
                            for requirement in requirements
                        ],
                    },
                    ensure_ascii=False,
                )
            )
        else:
            print(_render_cap(args.cap, requirements))
        return 0

    if args.change:
        rows = _change_requirements(pr, args.change)
        if args.json:
            print(
                json.dumps(
                    {
                        "relay_output": 1,
                        "change": args.change,
                        "counts": _counts(rows),
                        "requirements": rows,
                    },
                    ensure_ascii=False,
                )
            )
        else:
            print(_render_change(args.change, rows))
        return 0

    caps = docs.capability_specs(pr)
    changes = docs.active_changes(pr)
    if not caps and not changes:
        raise RelayError(2, "no openspec/specs or active changes found")
    blocks: list[str] = []
    cap_blocks: list[dict[str, object]] = []
    for cap in sorted(caps):
        requirements = docs.parse_requirements(docs.read_text(caps[cap]))
        cap_blocks.append(
            {
                "cap": cap,
                "requirements": [
                    {
                        "id": requirement.id,
                        "statement": requirement.statement,
                        "scenarios": requirement.scenarios,
                        "section": "CURRENT",
                    }
                    for requirement in requirements
                ],
            }
        )
        blocks.append(_render_cap(cap, requirements))
    change_blocks: list[dict[str, object]] = []
    for change in changes:
        rows = _change_requirements(pr, change)
        change_blocks.append({"change": change, "counts": _counts(rows), "requirements": rows})
        blocks.append(_render_change(change, rows))
    if args.json:
        print(
            json.dumps(
                {"relay_output": 1, "caps": cap_blocks, "changes": change_blocks},
                ensure_ascii=False,
            )
        )
    else:
        print("\n\n".join(blocks))
    return 0
