"""relay claim [--change c] [--task T] (SR-CLAIM, V-10)."""
from __future__ import annotations

import json

from .. import models, state
from ..lock import make_backend
from ..project import require_main_branch
from ..util import RelayError, agent_name, current_os, hostname, now_iso
from ..vcs import make_vcs
from . import session
from .common import load_project


def _branch_for(key: str, cfg) -> str:
    if cfg.vcs == "git" and cfg.isolation != "inplace":
        return "task/" + key
    if cfg.vcs == "repo-multigit" and cfg.isolation != "inplace":
        return "task-" + key.replace("/", "-")
    return ""


def _snapshot_for(key: str, cfg) -> str:
    if cfg.vcs == "none":
        return "snapshots/" + key.replace("/", "__") + ".json"
    return ""


def _candidates(states: list[state.TaskState], args) -> list[state.TaskState]:
    selected = states
    change = getattr(args, "change", None)
    task = getattr(args, "task", None)
    if change:
        selected = [item for item in selected if item.change == change]
    if task:
        selected = [item for item in selected if task in (item.task_id, item.key)]
    return selected


def run(args) -> int:
    project, cfg, ws = load_project(args)
    pr = project.planning_root
    require_main_branch(pr, cfg.remote)

    states = state.build_states(pr, cfg, current_os(), ws)
    selected = _candidates(states, args)
    candidates = [
        item
        for item in selected
        if item.status == state.READY and session.gates_ok(pr, cfg, item.change)
    ]

    occupying = (state.CLAIMED, state.BLOCKED, state.SUBMITTED, state.STALE)
    if cfg.isolation == "inplace" and candidates:
        active = next((item for item in states if item.status in occupying), None)
        if active is not None:
            raise RelayError(1, f"inplace isolation: serial only ({active.key} is {active.status})")

    if not candidates:
        reasons: list[str] = []
        for item in selected:
            if item.status == state.READY and not session.gates_ok(pr, cfg, item.change):
                reasons.append(f"{item.key}: waiting for human approval")
            elif item.status != state.READY:
                reasons.append(f"{item.key}: {item.reason or item.status}")
        if not reasons:
            reasons.append("no matching tasks")
        raise RelayError(1, "no claimable task: " + "; ".join(reasons))

    lock = make_backend(pr, cfg, ws)
    vcs = make_vcs(pr, cfg, ws)
    routing = models.load(pr)
    won = None
    workdir = None
    for candidate in candidates:
        claim = {
            "key": candidate.key,
            "agent": agent_name(),
            "role": "executor",
            "host": hostname(),
            "os": current_os(),
            "claimed_at": now_iso(),
            "workdir": "",
            "isolation": ws.isolation,
            "branch": _branch_for(candidate.key, cfg),
            "snapshot": _snapshot_for(candidate.key, cfg),
            "blocked": "",
            "submitted_at": "",
            "tier": candidate.packet.tier if candidate.packet is not None else "low",
            "model": routing.model_for(
                candidate.packet.tier if candidate.packet is not None else "low", agent_name()
            ),
        }
        if not lock.acquire(candidate.key, claim):
            continue
        if cfg.isolation == "inplace":
            # Two claims may pass the pre-check concurrently; back off if another exists.
            others = [key for key in lock.list() if key != candidate.key]
            if others:
                lock.release(candidate.key)
                raise RelayError(1, f"inplace isolation: serial only ({others[0]} claimed concurrently)")
        try:
            workdir = vcs.prepare(candidate.key, candidate.packet)
        except BaseException:
            lock.release(candidate.key)
            raise
        lock.update(
            candidate.key,
            workdir=str(workdir),
            branch=claim["branch"],
            snapshot=claim["snapshot"],
            base=getattr(vcs, "last_base", "") or "",
        )
        won = candidate
        break

    if won is None or workdir is None:
        raise RelayError(1, "no claimable task: all candidates were claimed concurrently")

    payload = session.boot_payload(
        pr, cfg, ws, "executor", cwd=workdir, bound=won.key
    )
    if getattr(args, "json", False):
        data = session.payload_json(payload)
        data.update({"key": won.key, "workdir": str(workdir), "branch": _branch_for(won.key, cfg)})
        print(json.dumps({"relay_output": 1, **data}, ensure_ascii=False))
    else:
        for line in session.render_lines(payload):
            print(line)
        print(f"cd {workdir}")
    return 0
