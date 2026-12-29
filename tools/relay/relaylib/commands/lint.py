"""relay lint (SR-LINT)."""
from __future__ import annotations

import argparse
import json

from ..lint import ERROR, WARN, Linter
from ..util import current_os
from .common import load_project


def run(args: argparse.Namespace) -> int:
    project, cfg, ws = load_project(args)
    findings = Linter(project.planning_root, cfg, ws, current_os()).run()
    errors = sum(1 for finding in findings if finding.level == ERROR)
    warnings = sum(1 for finding in findings if finding.level == WARN)
    if args.json:
        print(
            json.dumps(
                {
                    "relay_output": 1,
                    "findings": [finding.as_json() for finding in findings],
                    "errors": errors,
                    "warnings": warnings,
                    "ok": errors == 0,
                },
                ensure_ascii=False,
            )
        )
    else:
        for finding in findings:
            location = finding.path + (f":{finding.line}" if finding.line else "")
            print(f"{finding.level:<5} {finding.rule} {location} {finding.message}")
        print(f"lint: {errors} error(s), {warnings} warning(s)")
    return 1 if errors else 0
