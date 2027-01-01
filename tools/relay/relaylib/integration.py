"""Agent integration: install, refresh and remove SpecRelay skills (SR-INST, v1.5).

Mainstream pattern (as OpenSpec / Spec Kit): one global CLI, `relay init --tools ...` writes
agent-native skill files into the project, `relay update` refreshes them, `relay deinit`
removes exactly what was installed. Every installed file is recorded with its hash in
`tools/relay/install.json` (committed in the planning repository); files changed by a person are
never overwritten or deleted without --force. SpecRelay does not manage other plugins.
"""
from __future__ import annotations

import hashlib
import json
import shutil
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from . import __version__
from .util import RelayError, atomic_write, read_text, relay_home, run_git

SKILL_SOURCE = Path(__file__).resolve().parent / "skills"
MANIFEST_REL = "tools/relay/install.json"
# Agent-native project skill directories. Claude Code: .claude/skills; Codex and most other
# agents: .agents/skills. [TO-VERIFY per installed agent version]
TOOL_DIRS: dict[str, str] = {"claude": ".claude/skills", "codex": ".agents/skills"}
TOOL_ALIASES = {"claude-code": "claude", "agents": "codex"}
SCOPES = ("project", "user")


def manifest_path(scope: str, pr: Path | None) -> Path:
    """project: committed with the planning repository; user: per machine under ~/.relay."""
    if scope == "user":
        return relay_home() / "install.json"
    if pr is None:
        raise RelayError(2, "project scope needs a planning root")
    return Path(pr) / MANIFEST_REL


def scope_roots(scope: str, pr: Path | None = None, cr: Path | None = None) -> dict[str, Path]:
    if scope == "user":
        return {"home": Path.home().resolve()}
    roots = {"planning": Path(pr).resolve()}
    if cr is not None and Path(cr).resolve() != roots["planning"]:
        roots["code"] = Path(cr).resolve()
    return roots


@dataclass
class Change:
    root: str
    path: str
    status: str
    detail: str = ""

    def as_json(self) -> dict[str, str]:
        return {"root": self.root, "path": self.path, "status": self.status, "detail": self.detail}


def parse_tools(value: str | None) -> list[str]:
    if value is None or value.strip() in ("", "none"):
        return []
    if value.strip() == "all":
        return sorted(TOOL_DIRS)
    tools: list[str] = []
    for item in value.split(","):
        name = TOOL_ALIASES.get(item.strip().lower(), item.strip().lower())
        if not name:
            continue
        if name not in TOOL_DIRS:
            raise RelayError(2, f"unknown tool '{item.strip()}' (expected {', '.join(sorted(TOOL_DIRS))}, all or none)")
        if name not in tools:
            tools.append(name)
    return tools


def outdated(manifest_file: Path, roots: dict[str, Path]) -> list[str]:
    """Recorded files that differ from what this SpecRelay version ships (for doctor)."""
    manifest = load_manifest(manifest_file)
    wanted = desired_files([t for t in manifest["tools"] if t in TOOL_DIRS])
    stale: list[str] = []
    for item in manifest["files"]:
        root = roots.get(item["root"])
        if root is None:
            continue
        target = root / item["path"]
        if item["path"] not in wanted or not target.is_file() or read_text(target) != wanted[item["path"]]:
            stale.append(f"{item['root']}:{item['path']}")
    return stale


def detect_tools(*roots: Path) -> list[str]:
    """Tools whose project directories already exist, or whose CLI is on PATH."""
    found: list[str] = []
    for root in roots:
        if (root / ".claude").exists() or (root / "CLAUDE.md").exists():
            found.append("claude")
        if (root / ".codex").exists() or (root / ".agents").exists():
            found.append("codex")
    if shutil.which("claude"):
        found.append("claude")
    if shutil.which("codex"):
        found.append("codex")
    return [tool for tool in TOOL_DIRS if tool in found]


def skill_names() -> list[str]:
    return sorted(path.name for path in SKILL_SOURCE.iterdir() if (path / "SKILL.md").is_file())


def sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def desired_files(tools: list[str]) -> dict[str, str]:
    files: dict[str, str] = {}
    for tool in tools:
        for name in skill_names():
            files[f"{TOOL_DIRS[tool]}/{name}/SKILL.md"] = read_text(SKILL_SOURCE / name / "SKILL.md")
    return files


def load_manifest(path: Path) -> dict[str, Any]:
    path = Path(path)
    if not path.is_file():
        return {"schema_version": 1, "tools": [], "files": []}
    try:
        data = json.loads(read_text(path))
    except ValueError as exc:
        raise RelayError(2, f"invalid {path}: {exc}") from None
    if not isinstance(data, dict) or not isinstance(data.get("files", []), list):
        raise RelayError(2, f"invalid {path}: expected {{\"files\": [...]}}")
    data.setdefault("tools", [])
    data.setdefault("files", [])
    return data


def save_manifest(path: Path, data: dict[str, Any]) -> None:
    data["schema_version"] = 1
    data["relay_version"] = __version__
    data["files"] = sorted(data["files"], key=lambda item: (item["root"], item["path"]))
    atomic_write(Path(path), json.dumps(data, ensure_ascii=False, indent=2) + "\n")


def install(manifest_file: Path, roots: dict[str, Path], tools: list[str], force: bool = False) -> list[Change]:
    """Write/refresh skills for `tools` under every root; record each file and its hash."""
    manifest = load_manifest(manifest_file)
    recorded = {(item["root"], item["path"]): item for item in manifest["files"]}
    changes: list[Change] = []
    for root_name, root in roots.items():
        for rel, text in desired_files(tools).items():
            target = root / rel
            item = recorded.get((root_name, rel))
            digest = sha256(text)
            if target.is_file():
                current = read_text(target)
                if current == text:
                    changes.append(Change(root_name, rel, "unchanged"))
                elif force or (item is not None and sha256(current) == item.get("sha256")):
                    atomic_write(target, text)
                    changes.append(Change(root_name, rel, "updated"))
                else:
                    changes.append(Change(root_name, rel, "skipped", "edited by hand; use --force"))
                    continue
            else:
                atomic_write(target, text)
                changes.append(Change(root_name, rel, "created"))
            recorded[(root_name, rel)] = {"root": root_name, "path": rel, "sha256": digest}
    # Skills that no longer exist in this SpecRelay version: remove if untouched.
    wanted = set(desired_files(tools))
    for key, item in list(recorded.items()):
        root_name, rel = key
        root = roots.get(root_name)
        if rel in wanted or root is None or not any(rel.startswith(TOOL_DIRS[t] + "/") for t in tools):
            continue
        target = root / rel
        if target.is_file() and (force or sha256(read_text(target)) == item.get("sha256")):
            target.unlink()
            _prune_empty(target.parent, root)
            changes.append(Change(root_name, rel, "deleted", "no longer shipped"))
            del recorded[key]
    manifest["tools"] = sorted(set(manifest["tools"]) | set(tools))
    manifest["files"] = list(recorded.values())
    save_manifest(manifest_file, manifest)
    if "code" in roots:
        status = sync_exclude(roots["code"], _code_files(manifest))
        if status not in ("n/a", "unchanged"):
            changes.append(Change("code", ".git/info/exclude", status))
    return changes


def remove(manifest_file: Path, roots: dict[str, Path], force: bool = False) -> list[Change]:
    """Delete recorded files that are unchanged (or all with force); drop the manifest."""
    manifest = load_manifest(manifest_file)
    changes: list[Change] = []
    kept: list[dict[str, Any]] = []
    for item in manifest["files"]:
        root = roots.get(item["root"])
        rel = item["path"]
        if root is None:
            changes.append(Change(item["root"], rel, "skipped", "root is not known on this machine"))
            kept.append(item)
            continue
        target = root / rel
        if not target.is_file():
            changes.append(Change(item["root"], rel, "missing"))
            continue
        if not force and sha256(read_text(target)) != item.get("sha256"):
            changes.append(Change(item["root"], rel, "kept", "edited by hand; use --force"))
            kept.append(item)
            continue
        target.unlink()
        _prune_empty(target.parent, root)
        changes.append(Change(item["root"], rel, "deleted"))
    if kept:
        manifest["files"] = kept
        save_manifest(manifest_file, manifest)
    else:
        Path(manifest_file).unlink(missing_ok=True)
    if "code" in roots:
        status = sync_exclude(roots["code"], [item["path"] for item in kept if item["root"] == "code"])
        if status not in ("n/a", "unchanged"):
            changes.append(Change("code", ".git/info/exclude", status))
    return changes


EXCLUDE_BEGIN = "# >>> specrelay managed skills (relay init/deinit)"
EXCLUDE_END = "# <<< specrelay"


def sync_exclude(root: Path, files: list[str]) -> str:
    """Keep installed skills out of `git status` of a code repository without editing tracked files.

    Uses the clone-local .git/info/exclude, so `relay merge` / inplace claims still see a clean tree.
    An empty list removes the block. Returns created/updated/deleted/unchanged/n/a.
    """
    result = run_git(["rev-parse", "--git-path", "info/exclude"], root)
    if result.returncode != 0 or not result.stdout.strip():
        return "n/a"
    path = Path(result.stdout.strip().splitlines()[0])
    if not path.is_absolute():
        path = root / path
    existing = read_text(path) if path.is_file() else ""
    lines = existing.splitlines()
    if EXCLUDE_BEGIN in lines and EXCLUDE_END in lines[lines.index(EXCLUDE_BEGIN):]:
        start = lines.index(EXCLUDE_BEGIN)
        end = lines.index(EXCLUDE_END, start)
        outside = lines[:start] + lines[end + 1:]
        had_block = True
    else:
        outside = lines
        had_block = False
    dirs = sorted({"/" + rel.rsplit("/", 1)[0] + "/" for rel in files})
    block = [EXCLUDE_BEGIN, *dirs, EXCLUDE_END] if dirs else []
    while outside and not outside[-1].strip():
        outside.pop()
    new_lines = outside + ([""] if outside and block else []) + block
    text = "\n".join(new_lines) + ("\n" if new_lines else "")
    if text == existing:
        return "unchanged"
    atomic_write(path, text)
    if not dirs:
        return "deleted" if had_block else "unchanged"
    return "updated" if had_block else "created"


def _code_files(manifest: dict[str, Any]) -> list[str]:
    return [item["path"] for item in manifest["files"] if item["root"] == "code"]


def _prune_empty(directory: Path, stop: Path) -> None:
    directory = directory.resolve()
    stop = stop.resolve()
    while directory != stop and stop in directory.parents:
        try:
            directory.rmdir()
        except OSError:
            return
        directory = directory.parent
