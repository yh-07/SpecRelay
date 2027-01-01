"""relay scope <key> (SR-SCOPE, V-9)."""
from __future__ import annotations

import json
from pathlib import Path

from .. import paths
from ..lock import make_backend
from ..util import RelayError
from ..vcs import make_vcs
from . import session
from .common import load_project


def _ignored(name: str, cfg) -> bool:
    if name.startswith("claims/") or name.startswith("snapshots/"):
        return True
    return any(paths.match(name, pattern) for pattern in cfg.scope_ignore)


def scope_violations(pr: Path, cfg, ws, key: str, packet=None) -> list[str]:
    packet = packet or session.packet_for(pr, key)
    lock = make_backend(pr, cfg, ws)
    claim = lock.get(key)
    if claim is None:
        raise RelayError(1, f"no claim for {key}")
    workdir = Path(str(claim.get("workdir") or ""))
    if not workdir.is_dir():
        raise RelayError(3, f"claim workdir does not exist: {workdir}")
    vcs = make_vcs(pr, cfg, ws)
    use_key = getattr(vcs, "use_key", None)
    if callable(use_key):
        use_key(key)
    recorded = claim.get("base")
    if recorded and hasattr(vcs, "base"):
        vcs.base = recorded
    changed = vcs.changed_files(workdir, packet)
    violations: list[str] = []
    for name in changed:
        if _ignored(name, cfg):
            continue
        if any(paths.match(name, pattern) for pattern in packet.files_forbidden):
            violations.append(f"forbidden: {name}")
        elif not any(paths.match(name, pattern) for pattern in packet.files_allowed):
            violations.append(f"not allowed: {name}")
    return violations


def run(args) -> int:
    project, cfg, ws = load_project(args)
    packet = session.packet_for(project.planning_root, args.key)
    violations = scope_violations(project.planning_root, cfg, ws, args.key, packet)
    if getattr(args, "json", False):
        print(
            json.dumps(
                {
                    "relay_output": 1,
                    "key": args.key,
                    "ok": not violations,
                    "violations": violations,
                },
                ensure_ascii=False,
            )
        )
    else:
        if violations:
            for violation in violations:
                print(violation)
        else:
            print(f"scope ok: {args.key}")
    return 1 if violations else 0
