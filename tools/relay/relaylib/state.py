"""Derived task state (SR-STATE-1/2, R-3)."""
from __future__ import annotations

import datetime as dt
import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from . import docs
from .config import Config
from .lock.stale import is_stale
from .util import current_os, run_git

READY = "READY"
PENDING = "PENDING"
CLAIMED = "CLAIMED"
BLOCKED = "BLOCKED"
SUBMITTED = "SUBMITTED"
DONE = "DONE"
STALE = "STALE"
STATUS_ORDER = (READY, PENDING, CLAIMED, BLOCKED, SUBMITTED, DONE, STALE)


@dataclass
class Claim:
    path: Path
    key: str
    data: dict[str, Any] = field(default_factory=dict)

    @property
    def change(self) -> str:
        parts = docs.split_key(self.key)
        return parts[0] if parts else ""

    @property
    def task_id(self) -> str:
        parts = docs.split_key(self.key)
        return parts[1] if parts else ""

    @property
    def claimed_at(self) -> str:
        return str(self.data.get("claimed_at", ""))

    @property
    def submitted_at(self) -> str:
        return str(self.data.get("submitted_at", ""))

    @property
    def blocked(self) -> str:
        return str(self.data.get("blocked", ""))

    @property
    def host(self) -> str:
        return str(self.data.get("host", ""))

    @property
    def agent(self) -> str:
        return str(self.data.get("agent", ""))

    @property
    def workdir(self) -> str:
        return str(self.data.get("workdir", ""))


def claim_path(pr: Path, key: str) -> Path:
    return pr / "claims" / (key.replace("/", "__") + ".json")


def load_claims(pr: Path, errors: list[str] | None = None) -> dict[str, Claim]:
    root = pr / "claims"
    claims: dict[str, Claim] = {}
    if not root.is_dir():
        return claims
    for path in sorted(root.glob("*.json")):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            if errors is not None:
                errors.append(f"{path.name}: {exc}")
            continue
        if not isinstance(data, dict):
            if errors is not None:
                errors.append(f"{path.name}: claim is not an object")
            continue
        key = str(data.get("key") or path.stem.replace("__", "/", 1))
        claims[key] = Claim(path=path, key=key, data=data)
    return claims


def _claimed_datetime(raw: str) -> dt.datetime | None:
    try:
        return dt.datetime.fromisoformat(raw)
    except (TypeError, ValueError):
        return None


def blocked_reason(claim: Claim) -> str:
    """Derive BLOCKED from commits after claimed_at, falling back to claim.blocked (R-3)."""
    if not claim.blocked:
        return ""
    workdir = Path(claim.workdir) if claim.workdir else None
    claimed = _claimed_datetime(claim.claimed_at)
    if workdir is None or claimed is None or not workdir.is_dir():
        return claim.blocked
    result = run_git(["log", "-50", "--format=%ct%x09%s"], workdir, timeout=60)
    if result.returncode != 0:
        return claim.blocked
    claimed_epoch = claimed.timestamp()
    for line in result.stdout.splitlines():
        stamp, _, subject = line.partition("\t")
        try:
            epoch = float(stamp)
        except ValueError:
            continue
        if epoch + 1 < claimed_epoch:
            break  # commits are newest-first
        if subject.startswith("BLOCKED:"):
            return subject[len("BLOCKED:") :].strip()
        return ""  # a newer non-BLOCKED commit wins over claim.blocked (R-3)
    return claim.blocked


@dataclass
class TaskState:
    key: str
    change: str
    task_id: str
    title: str
    status: str
    reason: str = ""
    packet: docs.Packet | None = None
    claim: Claim | None = None
    depends_on: list[str] = field(default_factory=list)
    os_list: list[str] = field(default_factory=list)


def _task_number(task_id: str) -> int:
    try:
        return int(task_id.split("-", 1)[1])
    except (IndexError, ValueError):
        return 0


def os_allowed(os_list: list[str], platform: str | None = None) -> bool:
    if not os_list:
        return True
    return (platform or current_os()) in os_list


def build_states(
    pr: Path,
    cfg: Config,
    platform: str | None = None,
    ws: Any | None = None,
) -> list[TaskState]:
    claims = load_claims(pr)
    platform = platform or current_os()
    states: list[TaskState] = []
    for change in docs.active_changes(pr):
        tasks = docs.read_tasks(pr, change)
        if not tasks:
            continue
        packets: dict[str, docs.Packet] = {}
        for path in docs.packet_paths(pr, change):
            try:
                packet = docs.load_packet(path)
            except Exception:  # noqa: BLE001 - L15 reports malformed packets
                continue
            packets[packet.id or path.stem] = packet
        done_ids = {task.id for task in tasks if task.done}
        for task in tasks:
            key = docs.claim_key(change, task.id)
            packet = packets.get(task.id)
            claim = claims.get(key)
            state = TaskState(
                key=key,
                change=change,
                task_id=task.id,
                title=task.title,
                status=PENDING,
                packet=packet,
                claim=claim,
                depends_on=list(packet.depends_on) if packet else [],
                os_list=list(packet.os_list) if packet else [],
            )
            if task.done:
                state.status = DONE
            elif claim is not None:
                if claim.submitted_at:
                    state.status = SUBMITTED
                else:
                    reason = blocked_reason(claim)
                    if reason:
                        state.status = BLOCKED
                        state.reason = reason
                    elif ws is not None and is_stale(claim, cfg, ws, packet):
                        state.status = STALE
                    else:
                        state.status = CLAIMED
            elif packet is None:
                state.reason = "packet missing"
            else:
                missing = [dep for dep in packet.depends_on if dep not in done_ids]
                if missing:
                    state.reason = "waiting for " + ", ".join(missing)
                elif not os_allowed(packet.os_list, platform):
                    state.reason = "os " + ",".join(packet.os_list) + " does not include " + platform
                else:
                    state.status = READY
            states.append(state)
    states.sort(key=lambda item: (item.change, _task_number(item.task_id), item.key))
    return states


def ready_states(states: list[TaskState]) -> list[TaskState]:
    return [state for state in states if state.status == READY]


def state_by_key(states: list[TaskState]) -> dict[str, TaskState]:
    return {state.key: state for state in states}


def awaiting_human(pr: Path, cfg: Config) -> list[str]:
    """Changes that have specs or design but required human gates are not approved (H-4)."""
    awaiting: list[str] = []
    for change in docs.active_changes(pr):
        root = docs.change_dir(pr, change)
        has_review_docs = docs.change_specs(pr, change) or (root / "design.md").is_file()
        if not has_review_docs:
            continue
        human = docs.human_status(pr, change)
        if human is None or any(not human.approved(gate) for gate in cfg.human_gates):
            awaiting.append(change)
    return awaiting
