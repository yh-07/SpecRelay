"""relay init: set a project up for SpecRelay in one idempotent command (N-1/N-4, SR-INST).

Writes the planning skeleton (never overwriting), detects workspace settings for a new
config, registers this machine's paths, and installs SpecRelay's agent-native skills.
Re-running it is safe. `relay deinit` undoes the agent integration; planning data is kept.
"""
from __future__ import annotations

import json
import os
import sys
import threading
from pathlib import Path

from .. import config, integration
from ..project import load_registry, register_project
from ..util import RelayError, atomic_write, read_text, run_git, today
from . import sync_agents

TEMPLATE_ROOT = Path(__file__).resolve().parents[1] / "templates"

GLOBAL_POINTER = (
    "If the current directory has no AGENTS.md, run `relay boot --role <role>` "
    "(add --project <name> if known).\n"
    "If several projects are listed and none is specified, ask the user. Do not guess.\n"
)

GLOBAL_FILES = (".claude/CLAUDE.md", ".codex/AGENTS.md")
STDIN_TIMEOUT_S = 10.0


def _substitute(text: str, project: str) -> str:
    return text.replace("{{PROJECT}}", project).replace("{{DATE}}", today())


def _write_file(root: Path, rel: str, text: str) -> str:
    target = root / rel
    if target.exists():
        return "skipped"
    atomic_write(target, text)
    if os.name != "nt" and rel == "tools/relay/relay":
        target.chmod(0o755)  # POSIX entry script must be executable
    return "created"


def _confirm_pointer(home: Path, assume_yes: bool) -> bool:
    if assume_yes:
        return True
    targets = ", ".join(str(home / item) for item in GLOBAL_FILES)
    if sys.stdin is None:
        return False
    if sys.stdin.isatty():
        try:
            answer = input(f"Append the SpecRelay pointer to {targets}? Type yes: ")
        except EOFError:
            return False
        return answer.strip().lower() == "yes"
    # Non-interactive stdin (pipe from an agent): accept a piped "yes", but never block
    # forever on a pipe that is open and silent (review B3).
    print(f"Append the SpecRelay pointer to {targets}? Type yes: ", end="", flush=True)
    box: list[str] = []
    reader = threading.Thread(target=lambda: box.append(sys.stdin.readline()), daemon=True)
    reader.start()
    reader.join(STDIN_TIMEOUT_S)
    return bool(box) and box[0].strip().lower() == "yes"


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


def _is_git_repo(root: Path) -> bool:
    return run_git(["rev-parse", "--git-dir"], root).returncode == 0


def _ensure_planning_git(pr: Path) -> str:
    if _is_git_repo(pr):
        return "skipped"
    result = run_git(["init"], pr)
    if result.returncode != 0:
        raise RelayError(3, f"git init failed in {pr}: {(result.stderr or result.stdout).strip()}")
    run_git(["symbolic-ref", "HEAD", "refs/heads/main"], pr)
    return "created"


def detect_workspace(cr: Path | None, base_branch: str | None) -> dict[str, str]:
    """Workspace block for a new config: git worktrees when the code root is a git repo.

    PR=CR is the standard layout (planning documents live in the project root), so the
    detection must not depend on the two roots differing.
    """
    workspace = dict(config.default_config("x")["workspace"])
    if cr is not None:
        if (cr / ".repo").is_dir():
            workspace.update(vcs="repo-multigit", isolation="worktree", integrate="gerrit")
        elif _is_git_repo(cr):
            workspace.update(vcs="git", isolation="worktree")
    if base_branch:
        if workspace["vcs"] != "git":
            raise RelayError(2, "--base-branch needs a git code root")
        workspace["base_branch"] = base_branch
    return workspace


def _register(name: str, pr: Path, cr: Path | None, wt: Path | None, force: bool) -> str:
    entry = load_registry()["projects"].get(name)
    wanted = {"planning_root": str(pr.resolve())}
    if cr is not None:
        wanted["code_root"] = str(cr.resolve())
    if wt is not None:
        wanted["worktree_base"] = str(wt.resolve())
    if entry is not None:
        merged = dict(entry)
        merged.update(wanted)
        if merged == entry:
            return "unchanged"
        if entry.get("planning_root") != wanted["planning_root"] and not force:
            raise RelayError(
                2, f"project '{name}' is registered to {entry.get('planning_root')} (use --force to replace)"
            )
        wanted = merged
    register_project(
        name,
        Path(wanted["planning_root"]),
        code_root=Path(wanted["code_root"]) if wanted.get("code_root") else None,
        worktree_base=Path(wanted["worktree_base"]) if wanted.get("worktree_base") else None,
        force=True,
    )
    return "updated" if entry is not None else "created"


def install_agents(pr: Path, cr: Path | None, tools: list[str], scope: str, force: bool) -> list[tuple[str, str]]:
    """Install skills (+ Claude subagent files in project scope) and return (path, status)."""
    results: list[tuple[str, str]] = []
    roots = integration.scope_roots(scope, pr, cr)
    for change in integration.install(integration.manifest_path(scope, pr), roots, tools, force):
        label = f"{change.root}:{change.path}"
        results.append((label + (f"  ({change.detail})" if change.detail else ""), change.status))
    if scope == "project" and "claude" in tools:
        for item in sync_agents.write_agents(pr, pr):
            results.append((f"planning:{item['path']}", item["status"]))
    return results


def run(args) -> int:
    project = (getattr(args, "project", None) or "").strip()
    if not project:
        raise RelayError(2, "relay init requires --project <name>")
    raw_pr = getattr(args, "planning_root", None)
    root = Path(raw_pr).resolve() if raw_pr else Path.cwd().resolve()
    root.mkdir(parents=True, exist_ok=True)
    raw_cr = getattr(args, "code_root", None)
    code_root = Path(raw_cr).resolve() if raw_cr else None
    if code_root is not None and not code_root.is_dir():
        raise RelayError(2, f"code root does not exist: {code_root}")
    raw_wt = getattr(args, "worktree_base", None)
    worktree_base = Path(raw_wt).resolve() if raw_wt else None
    scope = getattr(args, "scope", None) or "project"
    force = bool(getattr(args, "force", False))
    raw_tools = getattr(args, "tools", None)
    tools = integration.parse_tools(raw_tools) if raw_tools is not None else integration.detect_tools(
        *(path for path in (root, code_root) if path is not None)
    )
    home = Path.home()

    want_pointer = bool(getattr(args, "global_pointer", False))
    if want_pointer and not _confirm_pointer(home, bool(getattr(args, "yes", False))):
        raise RelayError(2, "global pointer not confirmed (pass --yes for non-interactive use)")

    results: list[tuple[str, str]] = []
    if not getattr(args, "no_git", False):
        results.append((".git", _ensure_planning_git(root)))
    for source in sorted(TEMPLATE_ROOT.rglob("*")):
        if not source.is_file():
            continue
        rel = source.relative_to(TEMPLATE_ROOT).as_posix()
        results.append((rel, _write_file(root, rel, _substitute(read_text(source), project))))

    config_path = root / "tools/relay/config.json"
    if config_path.exists():
        existing = config.load(root)
        if existing.project != project:
            raise RelayError(2, f"{config_path} belongs to project '{existing.project}', not '{project}'")
        results.append(("tools/relay/config.json", "skipped"))
    else:
        data = config.default_config(project)
        data["workspace"] = detect_workspace(code_root, getattr(args, "base_branch", None))
        atomic_write(config_path, json.dumps(data, ensure_ascii=False, indent=2) + "\n")
        results.append(("tools/relay/config.json", "created"))

    for directory in ("claims", "snapshots", "openspec/changes"):
        (root / directory).mkdir(parents=True, exist_ok=True)

    results.append((f"registry:{project}", _register(project, root, code_root, worktree_base, force)))
    results.extend(install_agents(root, code_root, tools, scope, force))

    if want_pointer:
        results.extend(_append_pointer(home))

    if getattr(args, "json", False):
        print(
            json.dumps(
                {
                    "relay_output": 1,
                    "project": project,
                    "root": str(root),
                    "code_root": str(code_root) if code_root else None,
                    "tools": tools,
                    "scope": scope,
                    "files": [{"path": path, "status": status} for path, status in results],
                },
                ensure_ascii=False,
            )
        )
    else:
        for path, status in results:
            print(f"{status:8} {path}")
        print(f"tools: {', '.join(tools) or 'none'} ({scope} scope)")
        print("next: `relay doctor`; run `openspec init --tools none` in the planning root if openspec/ is new")
    return 0
