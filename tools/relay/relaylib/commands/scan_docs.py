"""relay scan-docs: periodic scan for outdated / superseded / orphan documents (SR-SCAN).

Read-only. Exit 0 when nothing needs attention, 1 when there are candidates, so a
scheduled job (cron, CI schedule) can notify the architect.
"""
from __future__ import annotations

import json

from .. import lifecycle
from .common import load_project

ORDER = {"ERROR": 0, "WARN": 1, "INFO": 2}


def run(args) -> int:
    project, cfg, _ws = load_project(args)
    pr = project.planning_root
    items = lifecycle.structural(pr, cfg) + lifecycle.periodic(pr, cfg)
    items.sort(key=lambda item: (ORDER.get(item.level, 3), item.kind, item.path, item.line))
    if getattr(args, "json", False):
        print(json.dumps({
            "relay_output": 1,
            "candidates": [item.__dict__ for item in items],
        }, ensure_ascii=False))
    else:
        for item in items:
            where = f"{item.path}:{item.line}" if item.line else item.path
            print(f"{item.level} {item.kind} {where}: {item.message}")
        print(f"{len(items)} candidate(s)" if items else "documents are current")
    return 1 if items else 0
