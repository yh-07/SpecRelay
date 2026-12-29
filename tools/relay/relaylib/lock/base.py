"""Shared claim-file helpers and the lock backend protocol (SR-ARCH-2)."""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any, Protocol, runtime_checkable

from .. import docs, paths, project
from ..util import RelayError, atomic_write_json, read_json


@runtime_checkable
class LockBackend(Protocol):
    def acquire(self, key: str, claim: dict[str, Any]) -> bool: ...

    def release(self, key: str) -> None: ...

    def get(self, key: str) -> dict[str, Any] | None: ...

    def list(self) -> dict[str, dict[str, Any]]: ...

    def update(self, key: str, **fields: Any) -> None: ...


def validate_key(key: str) -> tuple[str, str]:
    parts = docs.split_key(key)
    if parts is None:
        raise RelayError(2, f"invalid task key '{key}' (expected <change>/<T-id>)")
    change, task_id = parts
    if "/" in change or "\\" in change or change in (".", ".."):
        raise RelayError(2, f"invalid change name in key '{key}'")
    return change, task_id


def claim_path(pr: Path, key: str) -> Path:
    validate_key(key)
    return Path(pr) / "claims" / (key.replace("/", "__") + ".json")


def ensure_claim_dir(pr: Path) -> Path:
    root = Path(pr) / "claims"
    root.mkdir(parents=True, exist_ok=True)
    return root


def read_claim_file(path: Path) -> dict[str, Any] | None:
    if not path.is_file():
        return None
    try:
        data = read_json(path)
    except (OSError, ValueError) as exc:
        raise RelayError(3, f"cannot read claim {path}: {exc}") from None
    if not isinstance(data, dict):
        raise RelayError(3, f"invalid claim {path}: expected an object")
    return data


def write_claim_exclusive(pr: Path, key: str, claim: dict[str, Any]) -> bool:
    """Create a claim file atomically; False when it already exists."""
    ensure_claim_dir(pr)
    path = claim_path(pr, key)
    data = dict(claim)
    data.setdefault("key", key)
    payload = json.dumps(data, ensure_ascii=False, indent=2) + "\n"
    try:
        fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o644)
    except FileExistsError:
        return False
    except OSError as exc:
        raise RelayError(3, f"cannot create claim {path}: {exc}") from None
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(payload)
    except BaseException:
        try:
            path.unlink(missing_ok=True)
        except OSError:
            pass
        raise
    return True


def write_claim(pr: Path, key: str, claim: dict[str, Any]) -> None:
    data = dict(claim)
    data.setdefault("key", key)
    atomic_write_json(claim_path(pr, key), data)


def delete_claim(pr: Path, key: str) -> bool:
    path = claim_path(pr, key)
    if not path.exists():
        return False
    try:
        path.unlink()
    except OSError as exc:
        raise RelayError(3, f"cannot remove claim {path}: {exc}") from None
    return True


def list_claim_files(pr: Path) -> dict[str, dict[str, Any]]:
    root = Path(pr) / "claims"
    result: dict[str, dict[str, Any]] = {}
    if not root.is_dir():
        return result
    for path in sorted(root.glob("*.json")):
        data = read_claim_file(path)
        if data is None:
            continue
        key = str(data.get("key") or path.stem.replace("__", "/", 1))
        result[key] = data
    return result


def update_claim_file(pr: Path, key: str, fields: dict[str, Any]) -> None:
    data = read_claim_file(claim_path(pr, key))
    if data is None:
        raise RelayError(1, f"no claim for {key}")
    data.update(fields)
    data.setdefault("key", key)
    write_claim(pr, key, data)


def ensure_main(pr: Path, cfg: Any) -> None:
    """Reject claim/lock writes unless the planning root is on its main branch (G-11)."""
    project.require_main_branch(Path(pr), cfg.remote)


def ensure_claims_local(pr: Path) -> None:
    if paths.is_network_path(Path(pr) / "claims"):
        raise RelayError(3, "claims/ is on a network path; use lock.backend=planning-git")


def claim_relpath(pr: Path, key: str) -> str:
    return claim_path(pr, key).relative_to(Path(pr)).as_posix()
