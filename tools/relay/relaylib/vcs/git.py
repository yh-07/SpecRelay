"""git isolation: worktree or inplace (V-1/V-2/V-3)."""
from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

from ..util import RelayError, run_git
from . import base


def branch_name(key: str) -> str:
    return "task/" + key


def workdir_name(key: str) -> str:
    return key.replace("/", "-")


class GitVcs:
    def __init__(self, pr: Path, cfg: Any, ws: Any) -> None:
        self.pr = Path(pr)
        self.cfg = cfg
        self.ws = ws
        self.cr = Path(ws.code_root)
        # Commit the task started from; set by prepare() or by the caller from claim["base"].
        self.base: str = ""
        self.last_base: str = ""

    def _rev(self, ref: str, cwd: Path) -> str:
        result = self._git(["rev-parse", "--verify", "--quiet", ref], cwd)
        return result.stdout.strip() if result.returncode == 0 else ""

    def _task_base(self, workdir: Path) -> str:
        """Start point of the task: recorded base, else merge-base with the code root HEAD."""
        if self.base:
            return self.base
        if self.cfg.isolation == "inplace":
            return ""
        main_tip = self._rev(self._integration_ref(), self.cr)
        if not main_tip:
            return ""
        result = self._git(["merge-base", "HEAD", main_tip], workdir)
        return result.stdout.strip() if result.returncode == 0 else ""

    def _integration_ref(self) -> str:
        """Branch tasks start from and merge into: workspace.base_branch, else code root HEAD."""
        return getattr(self.ws, "base_branch", "") or "HEAD"

    def _committed(self, workdir: Path, base_sha: str) -> list[str]:
        if not base_sha:
            return []
        result = self._git(["diff", "--name-only", "-z", "--no-renames", base_sha, "HEAD"], workdir)
        if result.returncode != 0:
            raise RelayError(3, f"git diff failed in {workdir}: {(result.stderr or result.stdout).strip()}")
        return [name.replace("\\", "/") for name in result.stdout.split("\0") if name]

    def _git(self, args: list[str], cwd: Path | None = None) -> Any:
        return run_git(args, cwd or self.cr, timeout=120)

    def _require_repo(self) -> None:
        if self._git(["rev-parse", "--git-dir"]).returncode != 0:
            raise RelayError(3, f"code root is not a git repository: {self.cr}")

    def _status(self, workdir: Path) -> list[str]:
        result = self._git(["status", "--porcelain=v1", "-z", "-uall"], workdir)
        if result.returncode != 0:
            raise RelayError(3, f"git status failed in {workdir}: {(result.stderr or result.stdout).strip()}")
        return base.parse_status_z(result.stdout)

    def prepare(self, key: str, packet: Any) -> Path:
        self._require_repo()
        if self.cfg.isolation == "inplace":
            if self._status(self.cr):
                raise RelayError(1, "inplace isolation requires a clean code root")
            wanted = getattr(self.ws, "base_branch", "")
            if wanted:
                current = self._git(["rev-parse", "--abbrev-ref", "HEAD"]).stdout.strip()
                if current != wanted:
                    raise RelayError(2, f"code root must be on workspace.base_branch '{wanted}' (currently '{current}')")
            self.last_base = self._rev("HEAD", self.cr)
            return self.cr

        branch = branch_name(key)
        workdir = Path(self.ws.worktree_base) / workdir_name(key)
        workdir.parent.mkdir(parents=True, exist_ok=True)
        if workdir.exists():
            current = self._git(["rev-parse", "--abbrev-ref", "HEAD"], workdir)
            if current.returncode == 0 and current.stdout.strip() == branch:
                return workdir
            raise RelayError(3, f"worktree path already exists and is not '{branch}': {workdir}")

        exists = self._git(["show-ref", "--verify", "--quiet", f"refs/heads/{branch}"])
        if exists.returncode == 0:
            print(f"reusing existing branch {branch}", file=sys.stderr)
            result = self._git(["worktree", "add", str(workdir), branch])
        else:
            start = self._integration_ref()
            if start != "HEAD" and not self._rev(f"refs/heads/{start}", self.cr):
                raise RelayError(2, f"workspace.base_branch '{start}' does not exist in {self.cr}")
            result = self._git(["worktree", "add", "-b", branch, str(workdir), start])
        if result.returncode != 0:
            detail = (result.stderr or result.stdout).strip()
            raise RelayError(3, f"git worktree add failed: {detail}")
        self.last_base = self._task_base(workdir)
        return workdir

    def changed_files(self, workdir: Path, packet: Any) -> list[str]:
        """Committed changes since the task base plus uncommitted changes (review B1).

        `git status` alone misses everything the executor already committed, which is
        the required flow (commit -> submit), and silently bypassed scope checks.
        """
        workdir = Path(workdir)
        names = self._committed(workdir, self._task_base(workdir)) + self._status(workdir)
        return sorted(dict.fromkeys(names))

    def last_message(self, workdir: Path) -> str | None:
        result = self._git(["log", "-1", "--format=%s"], Path(workdir))
        if result.returncode != 0:
            return None
        message = result.stdout.strip()
        return message or None

    def integrate(self, key: str, workdir: Path, packet: Any) -> None:
        if self.cfg.isolation == "inplace":
            return
        branch = branch_name(key)
        result = self._git(["merge", "--no-ff", "--no-edit", branch])
        if result.returncode != 0:
            detail = (result.stderr or result.stdout).strip()
            raise RelayError(1, f"git merge failed for {branch}: {detail}")

    def cleanup(self, key: str, workdir: Path) -> None:
        if self.cfg.isolation == "inplace":
            return
        path = Path(workdir)
        if not path.exists():
            self._git(["worktree", "prune"])
            return
        result = self._git(["worktree", "remove", "--force", str(path)])
        if result.returncode != 0:
            detail = (result.stderr or result.stdout).strip()
            raise RelayError(3, f"git worktree remove failed: {detail}")

    def commit_blocked(self, workdir: Path, note: str) -> None:
        result = self._git(["commit", "--allow-empty", "-m", f"BLOCKED: {note}"], Path(workdir))
        if result.returncode != 0:
            detail = (result.stderr or result.stdout).strip()
            raise RelayError(3, f"cannot create BLOCKED commit in {workdir}: {detail}")

    def delete_branch(self, key: str, workdir: Path) -> None:
        branch = branch_name(key)
        exists = self._git(["show-ref", "--verify", "--quiet", f"refs/heads/{branch}"])
        if exists.returncode != 0:
            return
        result = self._git(["branch", "-D", branch])
        if result.returncode != 0:
            detail = (result.stderr or result.stdout).strip()
            raise RelayError(3, f"cannot delete branch {branch}: {detail}")
