"""relay bump (SR-BUMP)."""
from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

from .. import docs
from ..util import RelayError, atomic_write, today
from .common import load_project

VERSION_RE = re.compile(r"^(\d+)\.(\d+)\.(\d+)$")


def _next_version(version: str, part: str) -> str:
    match = VERSION_RE.match(version)
    if not match:
        raise RelayError(2, f"docs/DESIGN.md version is not MAJOR.MINOR.PATCH: {version!r}")
    major, minor, patch = (int(value) for value in match.groups())
    if part == "major":
        return f"{major + 1}.0.0"
    if part == "minor":
        return f"{major}.{minor + 1}.0"
    return f"{major}.{minor}.{patch + 1}"


def _replace_frontmatter_value(lines: list[str], key: str, value: str) -> bool:
    if not lines or lines[0].strip() != "---":
        return False
    for index in range(1, len(lines)):
        if lines[index].strip() == "---":
            return False
        match = re.match(rf"^(\s*{re.escape(key)}\s*:\s*)(.*)$", lines[index])
        if match:
            lines[index] = f"{key}: {value}"
            return True
    return False


def run(args: argparse.Namespace) -> int:
    project, cfg, _ = load_project(args)
    path = project.planning_root / "docs" / "DESIGN.md"
    if not path.is_file():
        raise RelayError(2, f"{path} does not exist")
    text = docs.read_text(path)
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        raise RelayError(2, "docs/DESIGN.md has no frontmatter")
    version = ""
    for line in lines[1:]:
        if line.strip() == "---":
            break
        match = re.match(r"^version\s*:\s*(.+?)\s*$", line)
        if match:
            version = match.group(1).strip().strip("'\"")
            break
    if not version:
        raise RelayError(2, "docs/DESIGN.md frontmatter has no version")
    new_version = _next_version(version, args.part)
    date = today()
    if not _replace_frontmatter_value(lines, "version", new_version):
        raise RelayError(2, "docs/DESIGN.md frontmatter has no version")
    if not _replace_frontmatter_value(lines, "updated", date):
        raise RelayError(2, "docs/DESIGN.md frontmatter has no updated field")

    heading = next((index for index, line in enumerate(lines) if line.strip().lower() == "## recent deltas"), None)
    if heading is None:
        raise RelayError(2, "docs/DESIGN.md has no '## Recent deltas' section")
    end = next((index for index in range(heading + 1, len(lines)) if lines[index].startswith("## ")), len(lines))
    section = lines[heading + 1 : end]
    if section and section[0].strip() == "":
        section = section[1:]
    entries = [line for line in section if line.startswith("- ")]
    entries = [f"- v{new_version} ({date}): {args.note}"] + entries
    entries = entries[: cfg.recent_deltas]
    rebuild = [lines[heading], "", *entries, ""]
    if end < len(lines):
        rebuild.append("")
    new_lines = lines[:heading] + rebuild + lines[end:]
    # collapse the blank line that may now precede the next section twice
    cleaned: list[str] = []
    for line in new_lines:
        if line == "" and cleaned and cleaned[-1] == "":
            continue
        cleaned.append(line)
    atomic_write(path, "\n".join(cleaned).rstrip("\n") + "\n")
    if args.json:
        print(
            json.dumps(
                {"relay_output": 1, "old": version, "new": new_version, "date": date},
                ensure_ascii=False,
            )
        )
    else:
        print(f"bumped {version} -> {new_version}")
    return 0
