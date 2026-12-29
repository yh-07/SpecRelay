"""relay release <key> [--force] [--delete-branch] (SR-RELEASE, L-5)."""
from __future__ import annotations

import json
from pathlib import Path

from .. import state
from ..lock import make_backend
from ..project import require_main_branch
from ..util import RelayError, agent_name, hostname
from ..vcs import make_vcs
from .common import load_project


def run(args) -> int:
    project, cfg, ws = load_project(args)
    pr = project.planning_root
    require_main_branch(pr, cfg.remote)
    lock = make_backend(pr, cfg, ws)
    claim = lock.get(args.key)
    if claim is None:
        raise RelayError(1, f"no claim for {args.key}")

    if not args.force:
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
    lock.release(args.key)
    vcs = make_vcs(pr, cfg, ws)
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
                 "deleted_branch": bool(args.delete_branch)},
                ensure_ascii=False,
            )
        )
    else:
        print(f"released {args.key}")
    return 0
