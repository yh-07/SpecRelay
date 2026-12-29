"""relay boot --role <r> [--change c] (SR-BOOT)."""
from __future__ import annotations

import json

from . import session
from .common import load_project


def run(args) -> int:
    project, cfg, ws = load_project(args)
    payload = session.boot_payload(
        project.planning_root,
        cfg,
        ws,
        args.role,
        change=getattr(args, "change", None),
    )
    if getattr(args, "json", False):
        print(json.dumps({"relay_output": 1, **session.payload_json(payload)}, ensure_ascii=False))
    else:
        for line in session.render_lines(payload):
            print(line)
    return 0
