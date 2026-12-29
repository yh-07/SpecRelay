"""planning-git backend: the remote rejects non-fast-forward pushes (SR-LOCK-1/5)."""
from __future__ import annotations

from pathlib import Path
from typing import Any

from ..util import RelayError, run_git
from . import base

REJECT_MARKERS = ("rejected", "non-fast-forward", "fetch first", "failed to push")


class PlanningGitLock:
    def __init__(self, pr: Path, cfg: Any, ws: Any) -> None:
        self.pr = Path(pr)
        self.cfg = cfg
        self.ws = ws

    def _git(self, args: list[str], timeout: float = 120) -> Any:
        return run_git(args, self.pr, timeout=timeout)

    def _pull(self) -> None:
        base.ensure_main(self.pr, self.cfg)
        result = self._git(["pull", "--ff-only"])
        if result.returncode != 0:
            detail = (result.stderr or result.stdout).strip()
            raise RelayError(
                3,
                f"planning-git: cannot pull from '{self.cfg.remote}' ({detail}); "
                "check the network/upstream or use lock.backend=lockfile",
            )

    def _rollback(self) -> None:
        fetch = self._git(["fetch"], timeout=120)
        reset = self._git(["reset", "--hard", "@{u}"], timeout=120)
        if fetch.returncode != 0 or reset.returncode != 0:
            detail = (fetch.stderr or fetch.stdout or reset.stderr or reset.stdout).strip()
            raise RelayError(3, f"planning-git: cannot roll back after a rejected push ({detail})")

    def _commit_claim(self, key: str, message: str) -> None:
        rel = base.claim_relpath(self.pr, key)
        add = self._git(["add", "-A", "--", rel])
        if add.returncode != 0:
            raise RelayError(3, f"planning-git: git add failed: {(add.stderr or add.stdout).strip()}")
        commit = self._git(["commit", "-m", message, "--", rel])
        if commit.returncode != 0:
            raise RelayError(3, f"planning-git: git commit failed: {(commit.stderr or commit.stdout).strip()}")

    def acquire(self, key: str, claim: dict[str, Any]) -> bool:
        base.validate_key(key)
        self._pull()
        path = base.claim_path(self.pr, key)
        if path.exists():
            return False
        if not base.write_claim_exclusive(self.pr, key, claim):
            return False
        try:
            self._commit_claim(key, f"claim {key}")
        except BaseException:
            path.unlink(missing_ok=True)
            raise
        push = self._git(["push"], timeout=120)
        if push.returncode != 0:
            detail = (push.stderr or push.stdout).strip()
            rejected = any(marker in detail.lower() for marker in REJECT_MARKERS)
            self._rollback()
            if rejected:
                return False
            raise RelayError(
                3,
                f"planning-git: push failed ({detail}); check the network/remote or use lockfile",
            )
        return True

    def release(self, key: str) -> None:
        base.validate_key(key)
        self._pull()
        if not base.delete_claim(self.pr, key):
            return
        self._commit_claim(key, f"release {key}")
        push = self._git(["push"], timeout=120)
        if push.returncode != 0:
            detail = (push.stderr or push.stdout).strip()
            raise RelayError(3, f"planning-git: release push failed ({detail})")

    def get(self, key: str) -> dict[str, Any] | None:
        return base.read_claim_file(base.claim_path(self.pr, key))

    def list(self) -> dict[str, dict[str, Any]]:
        return base.list_claim_files(self.pr)

    def update(self, key: str, **fields: Any) -> None:
        self._pull()
        path = base.claim_path(self.pr, key)
        if not path.exists():
            raise RelayError(1, f"no claim for {key}")
        base.update_claim_file(self.pr, key, fields)
        self._commit_claim(key, f"update {key}")
        push = self._git(["push"], timeout=120)
        if push.returncode != 0:
            detail = (push.stderr or push.stdout).strip()
            raise RelayError(3, f"planning-git: update push failed ({detail})")
