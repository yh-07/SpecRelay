"""repo-multigit backend: repo-start/copy, merge or gerrit (V-5/V-6/V-7)."""
from __future__ import annotations

import shutil
import sys
from pathlib import Path
from typing import Any

from ..util import RelayError, current_os, run, run_git
from . import base


def branch_name(key: str) -> str:
    return "task-" + key.replace("/", "-")


def _norm_project(value: str) -> str:
    name = value.replace("\\", "/").strip().strip("/")
    if not name or name == "." or name == ".." or name.startswith("../") or "/../" in name:
        raise RelayError(2, f"invalid project path '{value}'")
    return name


class RepoVcs:
    def __init__(self, pr: Path, cfg: Any, ws: Any) -> None:
        if current_os() == "windows":
            raise RelayError(3, "repo-multigit is only supported on Linux; run relay on the Linux side")
        self.pr = Path(pr)
        self.cfg = cfg
        self.ws = ws
        self.cr = Path(ws.code_root)
        # project -> commit the task started from (recorded in claim["base"]).
        self.base: dict[str, str] = {}
        self.last_base: dict[str, str] = {}

    def _head(self, root: Path) -> str:
        result = run_git(["rev-parse", "--verify", "--quiet", "HEAD"], root)
        return result.stdout.strip() if result.returncode == 0 else ""

    def _projects(self, packet: Any) -> list[str]:
        projects = [_norm_project(item) for item in (getattr(packet, "projects", []) or [])]
        if not projects:
            raise RelayError(2, "repo-multigit packet must declare projects")
        for project in projects:
            if not (self.cr / project).is_dir():
                raise RelayError(3, f"repo project does not exist: {self.cr / project}")
        return projects

    def _branch_exists(self, root: Path, branch: str) -> bool:
        result = run_git(["show-ref", "--verify", "--quiet", f"refs/heads/{branch}"], root)
        return result.returncode == 0

    def _checkout_branch(self, root: Path, branch: str) -> None:
        args = ["checkout", branch] if self._branch_exists(root, branch) else ["checkout", "-b", branch]
        result = run_git(args, root)
        if result.returncode != 0:
            raise RelayError(3, f"git {' '.join(args)} failed in {root}: {(result.stderr or result.stdout).strip()}")

    def prepare(self, key: str, packet: Any) -> Path:
        projects = self._projects(packet)
        branch = branch_name(key)
        self.last_base = {project: self._head(self.cr / project) for project in projects}
        if self.cfg.isolation == "copy":
            workdir = Path(self.ws.worktree_base) / key.replace("/", "-")
            if workdir.exists():
                raise RelayError(1, f"copy workdir already exists: {workdir}")
            workdir.parent.mkdir(parents=True, exist_ok=True)
            for project in projects:
                source = self.cr / project
                target = workdir / project
                target.parent.mkdir(parents=True, exist_ok=True)
                try:
                    shutil.copytree(source, target, ignore=shutil.ignore_patterns(".repo"))
                except OSError as exc:
                    raise RelayError(3, f"cannot copy project {project}: {exc}") from None
                self._checkout_branch(target, branch)
            return workdir

        all_exist = all(self._branch_exists(self.cr / project, branch) for project in projects)
        if all_exist:
            for project in projects:
                self._checkout_branch(self.cr / project, branch)
        else:
            result = run(["repo", "start", branch, *projects], self.cr, timeout=120)
            if result.returncode != 0:
                detail = (result.stderr or result.stdout).strip()
                raise RelayError(3, f"repo start failed: {detail}")
        return self.cr

    def changed_files(self, workdir: Path, packet: Any) -> list[str]:
        projects = self._projects(packet)
        root = Path(workdir)
        changed: list[str] = []
        for project in projects:
            repo_root = root / project
            result = run_git(["status", "--porcelain=v1", "-z", "-uall"], repo_root)
            if result.returncode != 0:
                detail = (result.stderr or result.stdout).strip()
                raise RelayError(3, f"git status failed in {repo_root}: {detail}")
            for name in base.parse_status_z(result.stdout):
                changed.append(project + "/" + name)
            start = (self.base or {}).get(project, "") if isinstance(self.base, dict) else ""
            if start:
                diff = run_git(["diff", "--name-only", "-z", "--no-renames", start, "HEAD"], repo_root)
                if diff.returncode != 0:
                    detail = (diff.stderr or diff.stdout).strip()
                    raise RelayError(3, f"git diff failed in {repo_root}: {detail}")
                changed.extend(project + "/" + name for name in diff.stdout.split("\0") if name)
        return sorted(dict.fromkeys(changed))

    def last_message(self, workdir: Path) -> str | None:
        return None

    def messages(self, workdir: Path, packet: Any) -> list[str]:
        messages: list[str] = []
        for project in self._projects(packet):
            result = run_git(["log", "-1", "--format=%s"], Path(workdir) / project, timeout=60)
            if result.returncode != 0:
                messages.append("")
            else:
                messages.append(result.stdout.strip())
        return messages

    def check_merge(self, workdir: Path, packet: Any) -> None:
        if self.cfg.isolation == "copy":
            return
        for project in self._projects(packet):
            root = self.cr / project
            branch = run_git(["rev-parse", "--abbrev-ref", "HEAD"], root).stdout.strip()
            expected = _main_branch(root, self.cfg.remote)
            if expected is not None and branch != expected:
                raise RelayError(2, f"repo project {project} must be on '{expected}' (currently '{branch}')")
            status = run_git(["status", "--porcelain=v1", "-z", "-uall"], root)
            if status.returncode != 0:
                raise RelayError(3, f"git status failed in {root}")
            if status.stdout.strip("\0"):
                raise RelayError(1, f"repo project {project} has uncommitted changes")

    def integrate(self, key: str, workdir: Path, packet: Any) -> None:
        projects = self._projects(packet)
        if self.cfg.isolation == "copy":
            for name in self.changed_files(Path(workdir), packet):
                print(f"copy back: {name}")
            return
        if self.cfg.integrate == "gerrit":
            for project in projects:
                print(f"repo upload {project}")
            return
        branch = branch_name(key)
        for project in projects:
            root = self.cr / project
            result = run_git(["merge", "--no-ff", "--no-edit", branch], root)
            if result.returncode != 0:
                detail = (result.stderr or result.stdout).strip()
                raise RelayError(1, f"git merge failed in {project}: {detail}")

    def cleanup(self, key: str, workdir: Path) -> None:
        if self.cfg.isolation != "copy":
            return
        path = Path(workdir)
        if path.exists() and path != self.cr:
            shutil.rmtree(path)

    def _roots(self, workdir: Path) -> list[Path]:
        root = Path(workdir)
        roots: set[Path] = set()
        if (root / ".git").exists():
            roots.add(root)
        for marker in root.rglob(".git"):
            if marker.parent != root:
                roots.add(marker.parent)
        return sorted(roots)

    def commit_blocked(self, workdir: Path, note: str) -> None:
        branch = branch_name(self._key or "")
        committed = False
        for root in self._roots(Path(workdir)):
            current = run_git(["rev-parse", "--abbrev-ref", "HEAD"], root).stdout.strip()
            if current != branch:
                continue
            result = run_git(["commit", "--allow-empty", "-m", f"BLOCKED: {note}"], root)
            if result.returncode != 0:
                detail = (result.stderr or result.stdout).strip()
                raise RelayError(3, f"cannot create BLOCKED commit in {root}: {detail}")
            committed = True
        if not committed:
            print("warning: no repo project is on the task branch; BLOCKED stored in the claim", file=sys.stderr)

    _key = ""

    def use_key(self, key: str) -> None:
        self._key = key

    def delete_branch(self, key: str, workdir: Path) -> None:
        branch = branch_name(key)
        for root in self._roots(Path(workdir)):
            if not self._branch_exists(root, branch):
                continue
            current = run_git(["rev-parse", "--abbrev-ref", "HEAD"], root).stdout.strip()
            if current == branch:
                continue
            result = run_git(["branch", "-D", branch], root)
            if result.returncode != 0:
                detail = (result.stderr or result.stdout).strip()
                raise RelayError(3, f"cannot delete branch {branch} in {root}: {detail}")


def _main_branch(root: Path, remote: str) -> str | None:
    result = run_git(["symbolic-ref", "--short", f"refs/remotes/{remote}/HEAD"], root)
    if result.returncode != 0:
        return None
    value = result.stdout.strip()
    return value.rsplit("/", 1)[-1] if value else None
