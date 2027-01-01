"""relay update: refresh SpecRelay-managed agent files after upgrading the CLI (SR-INST).

Only files recorded in the install manifest are rewritten, and only while unchanged since
install (else they are reported as skipped; --force overwrites). --tools adds integrations.
"""
from __future__ import annotations

import json

from .. import integration
from .common import load_project
from .init import install_agents


def run(args) -> int:
    project, _cfg, ws = load_project(args)
    pr = project.planning_root
    scope = args.scope or "project"
    manifest = integration.load_manifest(integration.manifest_path(scope, pr))
    tools = list(manifest["tools"])
    if args.tools is not None:
        tools = sorted(set(tools) | set(integration.parse_tools(args.tools)))
    cr = ws.code_root
    results = install_agents(pr, cr, tools, scope, bool(args.force))
    if args.json:
        print(json.dumps({"relay_output": 1, "project": project.name, "scope": scope, "tools": tools,
                          "files": [{"path": p, "status": s} for p, s in results]}, ensure_ascii=False))
    else:
        for path, status in results:
            print(f"{status:9} {path}")
        if not tools:
            print("no integrations installed; use `relay update --tools claude,codex`")
    return 0
