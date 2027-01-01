"""relay board: task table, L11 warnings and AWAITING-HUMAN (SR-BOARD)."""
from __future__ import annotations

import json

from .. import state
from ..lint import Linter
from ..util import current_os
from .common import load_project


def _cell(value: str) -> str:
    return value.replace("|", "/").replace("\n", " ") or "-"


def run(args) -> int:
    project, cfg, ws = load_project(args)
    pr = project.planning_root
    states = state.build_states(pr, cfg, current_os(), ws)
    awaiting = state.awaiting_human(pr, cfg)
    l11 = Linter(pr, cfg, ws, current_os()).run_only("L11")

    if getattr(args, "json", False):
        payload = {
            "relay_output": 1,
            "states": [
                {
                    "key": item.key,
                    "status": item.status,
                    "reason": item.reason,
                    "host": item.claim.host if item.claim else "",
                    "os": item.claim.data.get("os", "") if item.claim else "",
                    "agent": item.claim.agent if item.claim else "",
                    "workdir": item.claim.workdir if item.claim else "",
                    "blocked": item.reason if item.status == state.BLOCKED else (
                        item.claim.blocked if item.claim else ""
                    ),
                    "depends_on": item.depends_on,
                    "os_list": item.os_list,
                    "tier": item.packet.tier if item.packet is not None else "",
                }
                for item in states
            ],
            "awaiting_human": awaiting,
            "l11": [finding.as_json() for finding in l11],
        }
        print(json.dumps(payload, ensure_ascii=False))
        return 0

    print("KEY | STATUS | TIER | HOST/OS | AGENT | WORKDIR | BLOCKED | DEPENDS | OS-LIMIT")
    for item in states:
        host_os = ""
        agent = ""
        workdir = ""
        blocked = ""
        if item.claim is not None:
            host_os = f"{item.claim.host}/{item.claim.data.get('os', '')}"
            agent = item.claim.agent
            workdir = item.claim.workdir
            blocked = item.reason if item.status == state.BLOCKED else item.claim.blocked
        print(
            " | ".join(
                _cell(value)
                for value in (
                    item.key,
                    item.status,
                    item.packet.tier if item.packet is not None else "",
                    host_os,
                    agent,
                    workdir,
                    blocked,
                    ",".join(item.depends_on),
                    ",".join(item.os_list),
                )
            )
        )
    for finding in l11:
        print(f"L11 {finding.level}: {finding.path}:{finding.line}: {finding.message}")
    print("AWAITING-HUMAN: " + (", ".join(awaiting) if awaiting else "(none)"))
    return 0
