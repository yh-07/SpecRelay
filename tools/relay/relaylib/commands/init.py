"""relay init --project <name>: write the planning skeleton without overwriting (N-1/N-4)."""
from __future__ import annotations

import json
from pathlib import Path

from .. import config
from ..util import RelayError, atomic_write, read_text, today

TEMPLATE_ROOT = Path(__file__).resolve().parents[1] / "templates"

GLOBAL_POINTER = (
    "If the current directory has no AGENTS.md, run `relay boot --role <role>` "
    "(add --project <name> if known).\n"
    "If several projects are listed and none is specified, ask the user. Do not guess.\n"
)

GLOBAL_FILES = (".claude/CLAUDE.md", ".codex/AGENTS.md")


def _substitute(text: str, project: str) -> str:
    return text.replace("{{PROJECT}}", project).replace("{{DATE}}", today())


def _write_file(root: Path, rel: str, text: str) -> str:
    target = root / rel
    if target.exists():
        return "skipped"
    atomic_write(target, text)
    return "created"


def _confirm_pointer(home: Path, assume_yes: bool) -> bool:
    if assume_yes:
        return True
    targets = ", ".join(str(home / item) for item in GLOBAL_FILES)
    try:
        answer = input(f"Append the SpecRelay pointer to {targets}? Type yes: ")
    except EOFError:
        return False
    return answer.strip().lower() == "yes"


def _append_pointer(home: Path) -> list[tuple[str, str]]:
    results: list[tuple[str, str]] = []
    for rel in GLOBAL_FILES:
        path = home / rel
        existing = read_text(path) if path.is_file() else ""
        if GLOBAL_POINTER in existing:
            results.append((rel, "skipped"))
            continue
        prefix = existing.rstrip("\n")
        text = (prefix + "\n\n" if prefix else "") + GLOBAL_POINTER
        atomic_write(path, text)
        results.append((rel, "created" if not existing else "appended"))
    return results


def run(args) -> int:
    project = (getattr(args, "project", None) or "").strip()
    if not project:
        raise RelayError(2, "relay init requires --project <name>")
    root = Path.cwd().resolve()
    home = Path.home()

    want_pointer = bool(getattr(args, "global_pointer", False))
    if want_pointer and not _confirm_pointer(home, bool(getattr(args, "yes", False))):
        raise RelayError(2, "global pointer not confirmed (pass --yes for non-interactive use)")

    results: list[tuple[str, str]] = []
    for source in sorted(TEMPLATE_ROOT.rglob("*")):
        if not source.is_file():
            continue
        rel = source.relative_to(TEMPLATE_ROOT).as_posix()
        results.append((rel, _write_file(root, rel, _substitute(read_text(source), project))))

    config_path = root / "tools/relay/config.json"
    if config_path.exists():
        results.append(("tools/relay/config.json", "skipped"))
    else:
        atomic_write(config_path, json.dumps(config.default_config(project), ensure_ascii=False, indent=2) + "\n")
        results.append(("tools/relay/config.json", "created"))

    for directory in ("claims", "snapshots", "openspec/changes"):
        (root / directory).mkdir(parents=True, exist_ok=True)

    if want_pointer:
        results.extend(_append_pointer(home))

    if getattr(args, "json", False):
        print(
            json.dumps(
                {
                    "relay_output": 1,
                    "project": project,
                    "root": str(root),
                    "files": [{"path": path, "status": status} for path, status in results],
                },
                ensure_ascii=False,
            )
        )
    else:
        for path, status in results:
            print(f"{status:8} {path}")
        print("next: run `openspec init --tools <tools>` and edit tools/relay/config.json")
    return 0
