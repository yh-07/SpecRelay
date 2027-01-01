"""Role boot rendering and shared session helpers (SR-BOOT, SR-CLAIM)."""
from __future__ import annotations

from pathlib import Path
from typing import Any

from .. import docs, fm, models, state
from ..config import Config, Workspace
from ..util import RelayError, agent_name, current_os, hostname, run_git


def packet_for(pr: Path, key: str) -> docs.Packet:
    parts = docs.split_key(key)
    if parts is None:
        raise RelayError(2, f"invalid task key '{key}' (expected <change>/<T-id>)")
    change, task_id = parts
    path = docs.change_dir(pr, change) / "packets" / f"{task_id}.md"
    if not path.is_file():
        for candidate in docs.packet_paths(pr, change):
            try:
                packet = docs.load_packet(candidate)
            except Exception:  # noqa: BLE001 - malformed packets are reported by lint
                continue
            if packet.id == task_id:
                return packet
        raise RelayError(2, f"packet missing for {key}: {path}")
    return docs.load_packet(path)


def gates_ok(pr: Path, cfg: Config, change: str) -> bool:
    human = docs.human_status(pr, change)
    return human is not None and all(human.approved(gate) for gate in cfg.human_gates)


def design_version(pr: Path) -> str:
    path = pr / "docs" / "DESIGN.md"
    if not path.is_file():
        return "?"
    try:
        return fm.scalar(fm.parse_file(path), "version") or "?"
    except Exception:  # noqa: BLE001 - lint reports malformed frontmatter
        return "?"


def within(path: Path, parent: Path) -> bool:
    try:
        Path(path).resolve().relative_to(Path(parent).resolve())
        return True
    except ValueError:
        return False


def _branch_key(cwd: Path) -> str | None:
    result = run_git(["rev-parse", "--abbrev-ref", "HEAD"], cwd, timeout=30)
    if result.returncode != 0:
        return None
    branch = result.stdout.strip()
    if not branch.startswith("task/"):
        return None
    key = branch[len("task/") :]
    return key if docs.split_key(key) is not None else None


def find_binding(pr: Path, cwd: Path) -> str | None:
    host = hostname()
    for claim in state.load_claims(pr).values():
        if claim.host == host and claim.workdir and within(cwd, Path(claim.workdir)):
            return claim.key
    return _branch_key(cwd)


def _substitute(text: str, change: str, key: str, packet_rel: str) -> str:
    return (
        text.replace("{change}", change)
        .replace("{packet}", packet_rel)
        .replace("{key}", key)
    )


def boot_payload(
    pr: Path,
    cfg: Config,
    ws: Workspace,
    role: str,
    change: str | None = None,
    cwd: Path | None = None,
    bound: str | None = None,
) -> dict[str, Any]:
    roles = cfg.roles
    if role not in roles:
        raise RelayError(2, f"unknown role '{role}' (expected {', '.join(sorted(roles))})")
    cwd = Path(cwd or Path.cwd())
    all_changes = docs.active_changes(pr)
    if change is not None and change not in all_changes:
        raise RelayError(2, f"unknown change '{change}'")
    changes = [change] if change else all_changes
    states = state.build_states(pr, cfg, current_os(), ws)
    if change is not None:
        states = [item for item in states if item.change == change]

    binding = bound or find_binding(pr, cwd)
    bound_state = next((item for item in states if item.key == binding), None)
    by_key = state.state_by_key(states)
    entry = roles[role]
    routing = models.load(pr)
    tier = routing.role_tier(role, str(entry.get("tier", "low")))
    if role == "executor" and bound_state is not None and bound_state.packet is not None:
        tier = bound_state.packet.tier
    model = routing.model_for(tier, agent_name())
    context_change = change or (docs.split_key(binding)[0] if binding and docs.split_key(binding) else "")
    context_key = binding or "<change>/<T-id>"
    if bound_state is not None and bound_state.packet is not None:
        try:
            packet_rel = bound_state.packet.path.relative_to(pr).as_posix()
        except ValueError:
            packet_rel = bound_state.packet.path.as_posix()
    else:
        packet_rel = "<change>/packets/T-xx.md"

    def lines_for(name: str) -> list[str]:
        items = entry.get(name, [])
        if isinstance(items, str):
            items = [items]
        return [
            _substitute(str(item), context_change or "<change>", context_key, packet_rel)
            for item in items
        ]

    awaiting = [name for name in state.awaiting_human(pr, cfg) if name in changes]
    counts = {status: sum(1 for item in states if item.status == status) for status in state.STATUS_ORDER}
    ready_here = sum(
        1 for item in states if item.status == state.READY and gates_ok(pr, cfg, item.change)
    ) if role == "executor" else counts[state.READY]
    blockers = [
        f"{item.key}: {item.reason}" for item in states if item.status == state.BLOCKED
    ]
    return {
        "role": role,
        "tier": tier,
        "model": model,
        "planning_root": str(pr),
        "code_root": str(ws.code_root),
        "vcs": cfg.vcs,
        "isolation": cfg.isolation,
        "os": current_os(),
        "host": hostname(),
        "design_version": design_version(pr),
        "active_changes": changes,
        "states": states,
        "by_key": by_key,
        "count": counts,
        "ready_here": ready_here,
        "awaiting_human": awaiting,
        "binding": binding if bound_state is not None else None,
        "bound_state": bound_state,
        "blockers": blockers,
        "read": lines_for("read"),
        "rules": lines_for("rules"),
        "on_done": lines_for("on_done"),
    }


def render_lines(payload: dict[str, Any]) -> list[str]:
    role = payload["role"]
    state_by_key = payload["by_key"]
    lines = [
        f"# SpecRelay BOOT role={role} tier={payload['tier']} model={payload.get('model') or '-'}",
        f"PLANNING_ROOT={payload['planning_root']} CODE_ROOT={payload['code_root']} "
        f"(vcs={payload['vcs']}, os={payload['os']}, host={payload['host']})",
        f"DESIGN v{payload['design_version']} | active changes: {', '.join(payload['active_changes']) or '(none)'}",
    ]
    if role == "executor":
        bound: state.TaskState | None = payload["bound_state"]
        if bound is not None:
            workdir = bound.claim.workdir if bound.claim is not None else ""
            lines.append(
                f'[executor, bound] TASK={bound.key} "{bound.title}" status={bound.status} WORKDIR={workdir}'
            )
        else:
            lines.append(
                f"[executor, unbound] NO TASK BOUND -> run 'relay claim' (ready here: {payload['ready_here']})"
            )
    else:
        counts = payload["count"]
        lines.append(
            f"READY {counts[state.READY]} | CLAIMED {counts[state.CLAIMED]} | "
            f"BLOCKED {counts[state.BLOCKED]} | SUBMITTED {counts[state.SUBMITTED]} | "
            f"AWAITING-HUMAN {len(payload['awaiting_human'])}"
        )
        if role in ("architect", "integrator"):
            blockers = payload["blockers"]
            if not blockers:
                lines.append("BLOCKERS: none")
            else:
                lines.append("BLOCKERS:")
                for blocker in blockers[:6]:
                    lines.append(f"- {blocker}")
                if len(blockers) > 6:
                    lines.append(f"- ... {len(blockers) - 6} more")
    if role == "architect":
        lines.append(
            "DELEGATE: you are the high tier - decide, split, review. Send exploration, coding, tests, "
            "merges and knowledge drafts to low-tier subagents (relay sync-agents / relay dispatch)."
        )
    lines.append("READ ONLY: " + "; ".join(payload["read"]))
    lines.append("RULES: " + "; ".join(payload["rules"]))
    lines.append("WHEN DONE: " + "; ".join(payload["on_done"]))
    return lines[:25]


def payload_json(payload: dict[str, Any]) -> dict[str, Any]:
    result = {key: value for key, value in payload.items() if key not in ("states", "by_key", "bound_state")}
    result["states"] = [
        {
            "key": item.key,
            "status": item.status,
            "reason": item.reason,
            "host": item.claim.host if item.claim else "",
            "os": item.claim.data.get("os", "") if item.claim else "",
            "agent": item.claim.agent if item.claim else "",
            "workdir": item.claim.workdir if item.claim else "",
            "depends_on": item.depends_on,
            "os_list": item.os_list,
        }
        for item in payload["states"]
    ]
    bound = payload["bound_state"]
    result["binding"] = bound.key if bound is not None else ""
    return result
