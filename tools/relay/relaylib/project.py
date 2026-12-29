"""Project resolution and the per-machine registry (SR-PROJ-1, SR-FMT-6, R-1)."""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from . import config as config_mod
from .util import RelayError, atomic_write_json, git_output, read_json, relay_home, run_git


@dataclass
class Project:
    name: str
    planning_root: Path
    registry_entry: dict[str, Any] = field(default_factory=dict)

    def config(self) -> config_mod.Config:
        return config_mod.load(self.planning_root)

    def workspace(self, cfg: config_mod.Config) -> config_mod.Workspace:
        return config_mod.resolve_workspace(cfg, self.planning_root, self.registry_entry)


def registry_path() -> Path:
    return relay_home() / "projects.json"


def load_registry() -> dict[str, Any]:
    path = registry_path()
    if not path.exists():
        return {"projects": {}}
    try:
        data = read_json(path)
    except Exception as exc:  # noqa: BLE001 - surface a config error
        raise RelayError(2, f"invalid registry {path}: {exc}") from None
    if not isinstance(data, dict) or not isinstance(data.get("projects", {}), dict):
        raise RelayError(2, f"invalid registry {path}: expected {{\"projects\": {{...}}}}")
    data.setdefault("projects", {})
    return data


def save_registry(data: dict[str, Any]) -> None:
    atomic_write_json(registry_path(), data)


def register_project(
    name: str,
    planning_root: Path,
    code_root: Path | None = None,
    worktree_base: Path | None = None,
    force: bool = False,
) -> dict[str, Any]:
    registry = load_registry()
    projects = registry["projects"]
    if name in projects and not force:
        raise RelayError(2, f"project '{name}' is already registered (use --force to replace)")
    entry: dict[str, Any] = {"planning_root": str(planning_root.resolve())}
    if code_root is not None:
        entry["code_root"] = str(code_root.resolve())
    if worktree_base is not None:
        entry["worktree_base"] = str(worktree_base.resolve())
    projects[name] = entry
    save_registry(registry)
    return entry


def find_upward_root(cwd: Path) -> Path | None:
    current = Path(cwd).resolve()
    for candidate in (current, *current.parents):
        if (candidate / "tools/relay/config.json").is_file():
            return candidate
    return None


def _rev_parse_dir(root: Path, flag: str) -> Path | None:
    result = run_git(["rev-parse", flag], root)
    if result.returncode != 0:
        return None
    lines = result.stdout.strip().splitlines()
    if not lines:
        return None
    value = Path(lines[0])
    if not value.is_absolute():
        value = root / value
    return value.resolve()


def main_worktree(root: Path) -> Path | None:
    """Return the main worktree for a linked worktree, or None if root is main."""
    git_dir = _rev_parse_dir(root, "--git-dir")
    common_dir = _rev_parse_dir(root, "--git-common-dir")
    if git_dir is None or common_dir is None:
        return None
    if os.path.normcase(str(git_dir)) == os.path.normcase(str(common_dir)):
        return None
    return common_dir.parent


def _resolve_planning_root(root: Path, entries: dict[str, Any]) -> Path:
    project_name = ""
    try:
        project_name = config_mod.load(root).project
    except RelayError:
        project_name = ""
    entry = entries.get(project_name) if project_name else None
    if entry and entry.get("planning_root"):
        candidate = Path(entry["planning_root"])
        if candidate.exists():
            return candidate.resolve()
    main = main_worktree(root)
    return main if main is not None else root


def _within(path: Path, parent: Path) -> bool:
    try:
        path.resolve().relative_to(parent.resolve())
        return True
    except ValueError:
        return False


def _registered_names(entries: dict[str, Any]) -> str:
    return ", ".join(sorted(entries)) or "(none)"


def resolve_project(explicit: str | None, cwd: Path | None = None) -> Project:
    cwd = Path(cwd or Path.cwd()).resolve()
    entries: dict[str, Any] = load_registry()["projects"]
    name = explicit or os.environ.get("RELAY_PROJECT")

    if name:
        entry = entries.get(name)
        if entry and entry.get("planning_root"):
            planning_root = Path(entry["planning_root"])
            if not planning_root.is_absolute():
                planning_root = cwd / planning_root
            if not planning_root.exists():
                raise RelayError(3, f"registered planning root for '{name}' does not exist: {planning_root}")
            return Project(name, _resolve_planning_root(planning_root, entries), entry)
        upward = find_upward_root(cwd)
        if upward is not None:
            try:
                upward_name = config_mod.load(upward).project
            except RelayError:
                upward_name = ""
            if upward_name == name:
                return Project(name, _resolve_planning_root(upward, entries), entries.get(name, {}))
        raise RelayError(
            2,
            f"unknown project '{name}'. Registered projects: {_registered_names(entries)}. Ask the user.",
        )

    upward = find_upward_root(cwd)
    if upward is not None:
        planning_root = _resolve_planning_root(upward, entries)
        cfg = config_mod.load(planning_root)
        entry = entries.get(cfg.project, {})
        return Project(cfg.project, planning_root, entry)

    matches: list[tuple[str, dict[str, Any]]] = []
    for project_name, entry in entries.items():
        code_root = entry.get("code_root")
        if code_root and _within(cwd, Path(code_root)):
            matches.append((project_name, entry))
    if len(matches) == 1:
        project_name, entry = matches[0]
        planning_root = Path(entry["planning_root"])
        return Project(project_name, _resolve_planning_root(planning_root, entries), entry)
    if len(matches) > 1:
        names = ", ".join(sorted(name for name, _ in matches))
        raise RelayError(2, f"cwd matches several registered projects: {names}. Use --project <name>.")
    raise RelayError(
        2,
        "cannot locate a SpecRelay project from this directory. "
        f"Registered projects: {_registered_names(entries)}. Ask the user.",
    )


def current_branch(pr: Path) -> str:
    result = run_git(["rev-parse", "--abbrev-ref", "HEAD"], pr)
    if result.returncode != 0:
        raise RelayError(2, f"planning root is not a git repository: {pr}")
    branch = result.stdout.strip()
    if branch == "HEAD":
        raise RelayError(2, f"planning root is on a detached HEAD: {pr}")
    return branch


def default_branch(pr: Path, remote: str) -> str | None:
    result = run_git(["symbolic-ref", "--short", f"refs/remotes/{remote}/HEAD"], pr)
    if result.returncode != 0:
        return None
    value = result.stdout.strip()
    return value.rsplit("/", 1)[-1] if value else None


def require_main_branch(pr: Path, remote: str) -> str:
    branch = current_branch(pr)
    expected = default_branch(pr, remote)
    if expected is not None and branch != expected:
        raise RelayError(
            2,
            f"planning root must be on its main branch '{expected}' for this operation (currently '{branch}')",
        )
    return branch


def git_history(pr: Path, limit: int = 200) -> list[str]:
    result = run_git(["log", f"-{limit}", "--format=%s"], pr)
    if result.returncode != 0:
        return []
    return [line.strip() for line in result.stdout.splitlines() if line.strip()]


def git_blame_author(pr: Path, rel_path: str, line_no: int) -> str | None:
    result = run_git(["blame", "--porcelain", "-L", f"{line_no},{line_no}", "--", rel_path], pr)
    if result.returncode != 0:
        return None
    for line in result.stdout.splitlines():
        if line.startswith("author-mail "):
            return line[len("author-mail ") :].strip().strip("<>")
    return None
