"""relay release <key> [--force] [--delete-branch] (SR-RELEASE, L-5)."""
from __future__ import annotations

import json
from pathlib import Path

from .. import docs, fm, models, state
from ..lock import make_backend
from ..project import require_main_branch
from ..util import RelayError, agent_name, atomic_write, hostname, run_git, today
from ..vcs import make_vcs
from . import session
from .common import load_project


def record_failure(pr: Path, key: str, note: str) -> dict[str, object]:
    """Reviewer FAIL: count it on the packet and escalate low -> high at the limit (SR-MODEL-6)."""
    packet = session.packet_for(pr, key)
    routing = models.load(pr)
    count = max(packet.fail_count, 0) + 1
    updates = {"fail_count": str(count)}
    if note:
        updates["last_fail"] = f"{today()} {note}"[:200]
    escalated = packet.tier == "low" and count >= routing.low_fail_limit
    if escalated:
        updates["tier"] = "high"
        updates["tier_reason"] = "escalated"
    atomic_write(packet.path, fm.set_scalars(docs.read_text(packet.path), updates))
    return {"fail_count": count, "escalated": escalated, "tier": "high" if escalated else packet.tier,
            "packet": packet.path.relative_to(pr).as_posix()}


def _dirty(workdir: Path) -> bool:
    result = run_git(["status", "--porcelain=v1", "-z", "-uall"], workdir)
    return result.returncode == 0 and bool(result.stdout.strip("\0"))


def run(args) -> int:
    project, cfg, ws = load_project(args)
    pr = project.planning_root
    require_main_branch(pr, cfg.remote)
    lock = make_backend(pr, cfg, ws)
    claim = lock.get(args.key)
    if claim is None:
        raise RelayError(1, f"no claim for {args.key}")

    failing = bool(getattr(args, "fail", False))
    if failing and not args.force and not str(claim.get("submitted_at") or ""):
        raise RelayError(1, f"{args.key} is not SUBMITTED; --fail is for reviewer verdicts (use --force otherwise)")
    if not args.force and not failing:  # a reviewer FAIL releases the executor's submitted claim
        claim_host = str(claim.get("host", ""))
        claim_agent = str(claim.get("agent", ""))
        if claim_host != hostname() or claim_agent != agent_name():
            raise RelayError(
                1,
                f"claim {args.key} belongs to {claim_agent}@{claim_host}; use --force to release it",
            )
        st = state.state_by_key(state.build_states(pr, cfg, None, ws)).get(args.key)
        if st is not None and st.status == state.STALE:
            raise RelayError(1, f"claim {args.key} is STALE; use --force to reclaim it")

    workdir = Path(str(claim.get("workdir") or ""))
    vcs = make_vcs(pr, cfg, ws)
    if (
        cfg.vcs == "git"
        and cfg.isolation == "worktree"
        and not args.force
        and str(claim.get("workdir") or "")
        and workdir.is_dir()
        and _dirty(workdir)
    ):
        raise RelayError(
            1,
            f"{args.key}: worktree {workdir} has uncommitted changes that release would delete; "
            "commit them or use --force",
        )
    if failing:
        session.packet_for(pr, args.key)  # fail fast on a missing packet before touching the lock
    lock.release(args.key)
    failure = record_failure(pr, args.key, getattr(args, "note", "") or "") if failing else None
    if workdir:
        vcs.cleanup(args.key, workdir)
    if args.delete_branch:
        delete = getattr(vcs, "delete_branch", None)
        if callable(delete):
            delete(args.key, workdir)

    if getattr(args, "json", False):
        print(
            json.dumps(
                {"relay_output": 1, "key": args.key, "released": True,
                 "deleted_branch": bool(args.delete_branch), "failure": failure},
                ensure_ascii=False,
            )
        )
    else:
        print(f"released {args.key}")
        if failure is not None:
            print(f"fail_count={failure['fail_count']} tier={failure['tier']}"
                  + (" (escalated to high tier)" if failure["escalated"] else ""))
            print(f"commit {failure['packet']} in the planning repository")
    return 0
