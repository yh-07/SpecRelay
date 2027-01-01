"""relay merge <key>: scope, integrate, tick tasks.md, release claim (SR-MERGE)."""
from __future__ import annotations

import json
import sys
from pathlib import Path

from .. import docs, state
from ..lock import make_backend
from ..project import current_branch, default_branch, require_main_branch
from ..util import RelayError, atomic_write, read_text, run_git
from ..vcs import make_vcs
from . import scope, session
from .common import load_project


def _status_paths(root: Path) -> list[str]:
    result = run_git(["status", "--porcelain=v1", "-z", "-uall"], root)
    if result.returncode != 0:
        raise RelayError(3, f"git status failed in {root}: {(result.stderr or result.stdout).strip()}")
    paths: list[str] = []
    fields = result.stdout.split("\0")
    index = 0
    while index < len(fields):
        entry = fields[index]
        index += 1
        if not entry:
            continue
        status = entry[:2]
        path = entry[3:] if len(entry) > 3 else ""
        if "R" in status or "C" in status:
            index += 1
        if path:
            paths.append(path.replace("\\", "/"))
    return paths


def _operational(path: str) -> bool:
    return path.startswith("claims/") or path.startswith("snapshots/")


def _require_clean(root: Path, label: str, ignore_operational: bool = False) -> None:
    dirty = [
        path for path in _status_paths(root)
        if not (ignore_operational and _operational(path))
    ]
    if dirty:
        listed = ", ".join(dirty[:5])
        more = "" if len(dirty) <= 5 else f" (+{len(dirty) - 5} more)"
        raise RelayError(1, f"{label} has uncommitted changes: {listed}{more}")


def _require_git_state(root: Path, cfg, label: str, ignore_operational: bool = False, expected: str | None = None) -> None:
    branch = current_branch(root)
    expected = expected or default_branch(root, cfg.remote)
    if expected is not None and branch != expected:
        raise RelayError(2, f"{label} must be on its main branch '{expected}' (currently '{branch}')")
    _require_clean(root, label, ignore_operational)


def _tick(pr: Path, key: str) -> Path:
    parts = docs.split_key(key)
    if parts is None:
        raise RelayError(2, f"invalid task key '{key}'")
    change, task_id = parts
    path = docs.tasks_file(pr, change)
    if not path.is_file():
        raise RelayError(2, f"tasks.md is missing for {change}")
    lines = read_text(path).splitlines()
    found = False
    for index, line in enumerate(lines):
        match = docs.TASK_RE.match(line)
        if match and match.group(2) == task_id:
            if match.group(1) == "x":
                raise RelayError(1, f"{key} is already ticked in tasks.md")
            lines[index] = f"- [x] {task_id} {match.group(3)}"
            found = True
            break
    if not found:
        raise RelayError(2, f"task {task_id} is missing from tasks.md")
    atomic_write(path, "\n".join(lines) + "\n")
    return path


def run(args) -> int:
    project, cfg, ws = load_project(args)
    pr = project.planning_root
    steps: list[str] = []
    try:
        require_main_branch(pr, cfg.remote)
        _require_clean(pr, "planning root", ignore_operational=True)

        lock = make_backend(pr, cfg, ws)
        claim = lock.get(args.key)
        if claim is None:
            raise RelayError(1, f"no claim for {args.key}")
        if not claim.get("submitted_at"):
            raise RelayError(1, f"{args.key} is not SUBMITTED")
        steps.append("preconditions")

        packet = session.packet_for(pr, args.key)
        violations = scope.scope_violations(pr, cfg, ws, args.key, packet)
        if violations:
            raise RelayError(1, "scope violations: " + "; ".join(violations))
        steps.append("scope")

        workdir = Path(str(claim.get("workdir") or ""))
        if cfg.vcs in ("git", "repo-multigit") and not workdir.is_dir():
            raise RelayError(3, f"claim workdir does not exist: {workdir}")
        if cfg.vcs == "git":
            _require_clean(workdir, "task workdir")
            if workdir.resolve() != pr.resolve():
                same_repo = Path(ws.code_root).resolve() == pr.resolve()
                _require_git_state(ws.code_root, cfg, "code root", ignore_operational=same_repo,
                                  expected=ws.base_branch or None)
        vcs = make_vcs(pr, cfg, ws)
        check_merge = getattr(vcs, "check_merge", None)
        if callable(check_merge):
            check_merge(workdir, packet)
        vcs.integrate(args.key, workdir, packet)
        steps.append("integrate")

        tasks_path = _tick(pr, args.key)
        rel = tasks_path.relative_to(pr).as_posix()
        added = run_git(["add", "--", rel], pr)
        if added.returncode != 0:
            raise RelayError(3, f"git add failed: {(added.stderr or added.stdout).strip()}")
        committed = run_git(["commit", "-m", f"merge {args.key}"], pr)
        if committed.returncode != 0:
            detail = (committed.stderr or committed.stdout).strip()
            raise RelayError(3, f"git commit failed: {detail}")
        steps.append("tasks.md ticked and committed")

        lock.release(args.key)
        steps.append("claim released")
        if workdir:
            vcs.cleanup(args.key, workdir)
        steps.append("workdir cleaned")

        if cfg.lock_backend == "planning-git":
            pushed = run_git(["push"], pr, timeout=120)
            if pushed.returncode != 0:
                detail = (pushed.stderr or pushed.stdout).strip()
                raise RelayError(3, f"git push failed: {detail}")
            steps.append("pushed")
    except RelayError as exc:
        if steps:
            print("completed: " + ", ".join(steps), file=sys.stderr)
        raise

    if getattr(args, "json", False):
        print(
            json.dumps(
                {"relay_output": 1, "key": args.key, "merged": True, "steps": steps},
                ensure_ascii=False,
            )
        )
    else:
        print(f"merged {args.key}")
        for step in steps:
            print(f"- {step}")
    return 0
