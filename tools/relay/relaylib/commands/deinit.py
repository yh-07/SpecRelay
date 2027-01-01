"""relay deinit: remove SpecRelay's agent integration from a project (SR-INST).

Deletes exactly the files recorded by init/update that are still unchanged, plus generated
subagent files; hand-edited files are kept unless --force. The planning repository (specs,
changes, docs, claims) is never deleted. --unregister also drops this machine's registry entry.
"""
from __future__ import annotations

import json

from .. import integration
from ..project import load_registry, save_registry
from .common import load_project
from .sync_agents import remove_agents


def run(args) -> int:
    project, cfg, ws = load_project(args)
    pr = project.planning_root
    scope = args.scope or "project"
    cr = ws.code_root
    roots = integration.scope_roots(scope, pr, cr)
    results = [
        (f"{c.root}:{c.path}" + (f"  ({c.detail})" if c.detail else ""), c.status)
        for c in integration.remove(integration.manifest_path(scope, pr), roots, bool(args.force))
    ]
    if scope == "project":
        results.extend((f"planning:{path}", "deleted") for path in remove_agents(pr))
    if args.unregister:
        registry = load_registry()
        if registry["projects"].pop(project.name, None) is not None:
            save_registry(registry)
            results.append((f"registry:{project.name}", "deleted"))
    if args.json:
        print(json.dumps({"relay_output": 1, "project": project.name, "scope": scope,
                          "files": [{"path": p, "status": s} for p, s in results]}, ensure_ascii=False))
    else:
        for path, status in results:
            print(f"{status:9} {path}")
        print(f"planning data kept in {pr}")
    return 0
