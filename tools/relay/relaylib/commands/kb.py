"""relay kb push: run the configured knowledge push command (SR-KB-3)."""
from __future__ import annotations

import json
import sys

from ..util import current_os, run_shell
from .common import load_project


def run(args) -> int:
    project, cfg, _ws = load_project(args)
    pr = project.planning_root
    inbox = (pr / "docs" / "knowledge" / "inbox.md").resolve()
    cards = (pr / "docs" / "knowledge" / "cards").resolve()
    knowledge = cfg.knowledge
    command = str(knowledge.get("push_cmd") or "").strip()

    if not command:
        if getattr(args, "json", False):
            print(
                json.dumps(
                    {
                        "relay_output": 1,
                        "pushed": False,
                        "manual": True,
                        "inbox": str(inbox),
                        "cards": str(cards),
                    },
                    ensure_ascii=False,
                )
            )
        else:
            print("knowledge push is manual (knowledge.push_cmd is empty)")
            print(f"inbox: {inbox}")
            print(f"cards: {cards}")
            note = str(knowledge.get("note") or "").strip()
            if note:
                print(f"note: {note}")
        return 0

    replaced = command.replace("{inbox}", str(inbox)).replace("{cards}", str(cards))
    result = run_shell(replaced, pr, 1800, current_os())
    if getattr(args, "json", False):
        print(
            json.dumps(
                {
                    "relay_output": 1,
                    "pushed": result.returncode == 0,
                    "exit_code": result.returncode,
                    "stdout": result.stdout,
                    "stderr": result.stderr,
                },
                ensure_ascii=False,
            )
        )
    else:
        if result.stdout:
            print(result.stdout, end="" if result.stdout.endswith("\n") else "\n")
        if result.stderr:
            print(result.stderr, file=sys.stderr, end="" if result.stderr.endswith("\n") else "\n")
    return int(result.returncode)
