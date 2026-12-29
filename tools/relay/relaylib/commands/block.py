"""relay block <key> --note "<question>" (R-3, L-6)."""
from __future__ import annotations

import json
from pathlib import Path

from ..lock import make_backend
from ..project import require_main_branch
from ..util import RelayError
from ..vcs import make_vcs
from .common import load_project


def run(args) -> int:
    note = (args.note or "").strip()
    if not note:
        raise RelayError(2, "--note must not be empty")
    project, cfg, ws = load_project(args)
    pr = project.planning_root
    require_main_branch(pr, cfg.remote)
    lock = make_backend(pr, cfg, ws)
    claim = lock.get(args.key)
    if claim is None:
        raise RelayError(1, f"no claim for {args.key}")
    workdir = Path(str(claim.get("workdir") or ""))
    if not workdir.is_dir():
        raise RelayError(3, f"claim workdir does not exist: {workdir}")

    vcs = make_vcs(pr, cfg, ws)
    use_key = getattr(vcs, "use_key", None)
    if callable(use_key):
        use_key(args.key)
    commit_blocked = getattr(vcs, "commit_blocked", None)
    if callable(commit_blocked):
        commit_blocked(workdir, note)
    lock.update(args.key, blocked=note)

    if getattr(args, "json", False):
        print(json.dumps({"relay_output": 1, "key": args.key, "blocked": note}, ensure_ascii=False))
    else:
        print(f"blocked {args.key}: {note}")
    return 0
