"""Local lockfile backend (SR-LOCK-2/6)."""
from __future__ import annotations

from pathlib import Path
from typing import Any

from . import base


class LockfileLock:
    def __init__(self, pr: Path, cfg: Any, ws: Any) -> None:
        self.pr = Path(pr)
        self.cfg = cfg
        self.ws = ws

    def acquire(self, key: str, claim: dict[str, Any]) -> bool:
        base.validate_key(key)
        base.ensure_claims_local(self.pr)
        base.ensure_main(self.pr, self.cfg)
        return base.write_claim_exclusive(self.pr, key, claim)

    def release(self, key: str) -> None:
        base.ensure_main(self.pr, self.cfg)
        base.delete_claim(self.pr, key)

    def get(self, key: str) -> dict[str, Any] | None:
        return base.read_claim_file(base.claim_path(self.pr, key))

    def list(self) -> dict[str, dict[str, Any]]:
        return base.list_claim_files(self.pr)

    def update(self, key: str, **fields: Any) -> None:
        base.ensure_claims_local(self.pr)
        base.ensure_main(self.pr, self.cfg)
        base.update_claim_file(self.pr, key, fields)
