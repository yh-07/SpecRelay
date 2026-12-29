"""git-branch backend: a dedicated create-only ref (SR-LOCK-7, R-2)."""
from __future__ import annotations

from pathlib import Path
from typing import Any

from ..util import RelayError, run_git
from . import base


class GitBranchLock:
    def __init__(self, pr: Path, cfg: Any, ws: Any) -> None:
        self.pr = Path(pr)
        self.cfg = cfg
        self.ws = ws
        self.cr = Path(ws.code_root)

    def _ref(self, key: str) -> str:
        change, task_id = base.validate_key(key)
        ref = f"refs/relay/locks/{change}/{task_id}"
        check = run_git(["check-ref-format", ref], self.pr, timeout=30)
        if check.returncode != 0:
            raise RelayError(2, f"invalid lock ref for key '{key}'")
        return ref

    def _head(self) -> str:
        result = run_git(["rev-parse", "HEAD"], self.cr, timeout=30)
        if result.returncode != 0:
            raise RelayError(3, f"git-branch: code root has no usable HEAD: {self.cr}")
        return result.stdout.strip()

    def acquire(self, key: str, claim: dict[str, Any]) -> bool:
        base.ensure_main(self.pr, self.cfg)
        ref = self._ref(key)
        sha = self._head()
        result = run_git(["update-ref", ref, sha, ""], self.cr, timeout=30)
        if result.returncode != 0:
            detail = (result.stderr or result.stdout).strip()
            if "already exists" in detail or "cannot lock ref" in detail:
                return False
            raise RelayError(3, f"git-branch: cannot create lock ref {ref}: {detail}")
        try:
            created = base.write_claim_exclusive(self.pr, key, claim)
        except BaseException:
            run_git(["update-ref", "-d", ref], self.cr, timeout=30)
            raise
        if not created:
            run_git(["update-ref", "-d", ref], self.cr, timeout=30)
            return False
        return True

    def release(self, key: str) -> None:
        """Delete only the lock ref and the claim file; the work branch is preserved."""
        base.ensure_main(self.pr, self.cfg)
        ref = self._ref(key)
        result = run_git(["update-ref", "-d", ref], self.cr, timeout=30)
        if result.returncode != 0:
            detail = (result.stderr or result.stdout).strip()
            raise RelayError(3, f"git-branch: cannot delete lock ref {ref}: {detail}")
        base.delete_claim(self.pr, key)

    def get(self, key: str) -> dict[str, Any] | None:
        return base.read_claim_file(base.claim_path(self.pr, key))

    def list(self) -> dict[str, dict[str, Any]]:
        return base.list_claim_files(self.pr)

    def update(self, key: str, **fields: Any) -> None:
        base.ensure_main(self.pr, self.cfg)
        base.update_claim_file(self.pr, key, fields)
