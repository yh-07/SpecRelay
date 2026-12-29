"""relay submit <key>: verify -> scope -> commit prefix -> submitted_at (SR-SUBMIT)."""
from __future__ import annotations

import json
from pathlib import Path

from ..lock import make_backend
from ..util import RelayError, agent_name, current_os, now_iso, run_shell
from ..vcs import make_vcs
from . import scope, session
from .common import load_project


def _tail(text: str, limit: int = 400) -> str:
    text = text.strip()
    return text[-limit:] if len(text) > limit else text


def run(args) -> int:
    project, cfg, ws = load_project(args)
    pr = project.planning_root
    packet = session.packet_for(pr, args.key)
    lock = make_backend(pr, cfg, ws)
    claim = lock.get(args.key)
    if claim is None:
        raise RelayError(1, f"no claim for {args.key}")
    workdir = Path(str(claim.get("workdir") or ""))
    if not workdir.is_dir():
        raise RelayError(3, f"claim workdir does not exist: {workdir}")

    platform = current_os()
    for command in packet.verify_for(platform):
        result = run_shell(command, workdir, packet.verify_timeout, platform)
        if result.returncode != 0:
            detail = _tail((result.stdout or "") + "\n" + (result.stderr or ""))
            raise RelayError(1, f"verify failed: {command}\n{detail}")

    violations = scope.scope_violations(pr, cfg, ws, args.key, packet)
    if violations:
        raise RelayError(1, "scope violations: " + "; ".join(violations))

    if cfg.vcs == "git":
        message = make_vcs(pr, cfg, ws).last_message(workdir)
        if not message:
            raise RelayError(1, f"no commit found in {workdir}")
        if not message.startswith(args.key + ":"):
            raise RelayError(1, f"latest commit must start with '{args.key}:' (found: {message})")
    elif cfg.vcs == "repo-multigit":
        vcs = make_vcs(pr, cfg, ws)
        messages = vcs.messages(workdir, packet)
        for project, message in zip(packet.projects, messages):
            if not message:
                raise RelayError(1, f"no commit found in project {project}")
            if not message.startswith(args.key + ":"):
                raise RelayError(
                    1,
                    f"latest commit in {project} must start with '{args.key}:' (found: {message})",
                )

    submitted_at = now_iso()
    lock.update(args.key, submitted_at=submitted_at, agent=agent_name())
    if getattr(args, "json", False):
        print(
            json.dumps(
                {
                    "relay_output": 1,
                    "key": args.key,
                    "submitted_at": submitted_at,
                    "workdir": str(workdir),
                },
                ensure_ascii=False,
            )
        )
    else:
        print(f"submitted {args.key} at {submitted_at}")
    return 0
