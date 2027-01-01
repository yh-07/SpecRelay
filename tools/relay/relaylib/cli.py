"""argparse dispatch and exit-code handling (SR-CLI-0)."""
from __future__ import annotations

import argparse
import json
import sys
from typing import Sequence

from . import __version__
from .commands import (
    block,
    board,
    boot,
    bump,
    claim,
    digest,
    doctor,
    dispatch,
    drop,
    deinit,
    init,
    kb,
    lint,
    merge,
    prune,
    register,
    release,
    retire,
    scan_docs,
    scope,
    submit,
    sync_agents,
    update,
)
from .util import RelayError


def _configure_stdio() -> None:
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None:
            try:
                reconfigure(encoding="utf-8", errors="replace")
            except (ValueError, OSError):
                pass


def _common() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("--project", help="registered project name")
    parser.add_argument("--json", action="store_true", help="machine-readable output")
    return parser


def build_parser() -> argparse.ArgumentParser:
    common = _common()
    parser = argparse.ArgumentParser(prog="relay", description="SpecRelay CLI")
    parser.add_argument("--version", action="version", version=f"relay {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("register", parents=[common], help="register a project on this machine")
    p.add_argument("name")
    p.add_argument("--planning-root")
    p.add_argument("--code-root")
    p.add_argument("--worktree-base")
    p.add_argument("--force", action="store_true")
    p.set_defaults(func=register.run)

    p = sub.add_parser("init", parents=[common], help="set up a project: planning skeleton, registry, agent skills")
    p.add_argument("--planning-root", help="planning repository (default: current directory)")
    p.add_argument("--code-root", help="existing code repository/workspace")
    p.add_argument("--worktree-base", help="where task worktrees are created")
    p.add_argument("--base-branch", help="code branch tasks start from and merge into (git only)")
    p.add_argument("--tools", help="agent integrations: claude,codex | all | none (default: detect)")
    p.add_argument("--scope", choices=("project", "user"), default="project",
                   help="install skills into the project roots or the user's home")
    p.add_argument("--no-git", action="store_true", help="do not git-init the planning root")
    p.add_argument("--force", action="store_true", help="replace registry entry / overwrite edited skills")
    p.add_argument("--global-pointer", action="store_true", help="append pointers to user-level agent files")
    p.add_argument("--yes", action="store_true", help="confirm the global pointer non-interactively")
    p.set_defaults(func=init.run)

    p = sub.add_parser("update", parents=[common], help="refresh SpecRelay-managed agent files")
    p.add_argument("--tools", help="add integrations: claude,codex | all")
    p.add_argument("--scope", choices=("project", "user"), default="project")
    p.add_argument("--force", action="store_true", help="overwrite files edited by hand")
    p.set_defaults(func=update.run)

    p = sub.add_parser("deinit", parents=[common], help="remove SpecRelay's agent integration (keeps planning data)")
    p.add_argument("--scope", choices=("project", "user"), default="project")
    p.add_argument("--unregister", action="store_true", help="also drop this machine's registry entry")
    p.add_argument("--force", action="store_true", help="also delete files edited by hand")
    p.set_defaults(func=deinit.run)

    p = sub.add_parser("doctor", parents=[common], help="check the environment")
    p.set_defaults(func=doctor.run)

    p = sub.add_parser("boot", parents=[common], help="print the role briefing")
    p.add_argument("--role", required=True, choices=["architect", "executor", "reviewer", "integrator"])
    p.add_argument("--change")
    p.set_defaults(func=boot.run)

    p = sub.add_parser("claim", parents=[common], help="claim a ready task")
    p.add_argument("--change")
    p.add_argument("--task")
    p.set_defaults(func=claim.run)

    p = sub.add_parser("release", parents=[common], help="release a claim")
    p.add_argument("key")
    p.add_argument("--force", action="store_true")
    p.add_argument("--delete-branch", action="store_true")
    p.add_argument("--fail", action="store_true", help="reviewer FAIL: count it and escalate the tier at the limit")
    p.add_argument("--note", default="", help="short reason recorded with --fail")
    p.set_defaults(func=release.run)

    p = sub.add_parser("block", parents=[common], help="mark a claimed task blocked")
    p.add_argument("key")
    p.add_argument("--note", required=True)
    p.set_defaults(func=block.run)

    p = sub.add_parser("scope", parents=[common], help="check changed files against the packet")
    p.add_argument("key")
    p.set_defaults(func=scope.run)

    p = sub.add_parser("submit", parents=[common], help="verify, check scope and submit")
    p.add_argument("key")
    p.set_defaults(func=submit.run)

    p = sub.add_parser("board", parents=[common], help="show the task board")
    p.set_defaults(func=board.run)

    p = sub.add_parser("merge", parents=[common], help="merge a submitted task")
    p.add_argument("key")
    p.set_defaults(func=merge.run)

    p = sub.add_parser("kb", parents=[common], help="knowledge base operations")
    kb_sub = p.add_subparsers(dest="kb_command", required=True)
    push = kb_sub.add_parser("push", parents=[common], help="push inbox/cards")
    push.set_defaults(func=kb.run)

    p = sub.add_parser("lint", parents=[common], help="check planning documents")
    p.set_defaults(func=lint.run)

    p = sub.add_parser("digest", parents=[common], help="print a human spec digest")
    group = p.add_mutually_exclusive_group(required=True)
    group.add_argument("--cap")
    group.add_argument("--change")
    group.add_argument("--all", action="store_true")
    p.set_defaults(func=digest.run)

    p = sub.add_parser("prune", parents=[common], help="prune archived changes")
    p.set_defaults(func=prune.run)

    p = sub.add_parser("drop", parents=[common], help="drop a change")
    p.add_argument("change")
    p.add_argument("--reason", required=True)
    p.add_argument("--force", action="store_true")
    p.set_defaults(func=drop.run)

    p = sub.add_parser("bump", parents=[common], help="bump docs/DESIGN.md")
    p.add_argument("part", choices=["major", "minor", "patch"])
    p.add_argument("--note", required=True)
    p.set_defaults(func=bump.run)

    p = sub.add_parser("retire", parents=[common], help="archive or delete a superseded/wrong document")
    p.add_argument("path")
    p.add_argument("--reason", required=True)
    p.add_argument("--by", help="the document that replaces it")
    p.add_argument("--delete", action="store_true", help="delete instead of moving to docs.archive_dir")
    p.add_argument("--rewrite-refs", action="store_true", help="replace references to path with --by")
    p.set_defaults(func=retire.run)

    p = sub.add_parser("scan-docs", parents=[common], help="list outdated/superseded/orphan documents")
    p.set_defaults(func=scan_docs.run)

    p = sub.add_parser("sync-agents", parents=[common], help="generate subagent files from models.yaml")
    p.add_argument("--agent", default="claude-code")
    p.add_argument("--target", help="directory to write into (default: planning root)")
    p.add_argument("--dry-run", action="store_true")
    p.set_defaults(func=sync_agents.run)

    p = sub.add_parser("dispatch", parents=[common], help="run a role/task on its tier in a fresh agent process")
    p.add_argument("--role")
    p.add_argument("--task", help="<change>/<T-id>")
    p.add_argument("--agent", help="agent key in models.yaml dispatch (default: $RELAY_AGENT)")
    p.add_argument("--prompt", help="extra request text")
    p.add_argument("--dry-run", action="store_true")
    p.set_defaults(func=dispatch.run)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    _configure_stdio()
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return int(args.func(args))
    except RelayError as exc:
        if getattr(args, "json", False):
            print(
                json.dumps(
                    {"relay_output": 1, "error": exc.message, "exit_code": exc.exit_code},
                    ensure_ascii=False,
                )
            )
        else:
            print(f"relay: {exc.message}", file=sys.stderr)
        return exc.exit_code
    except KeyboardInterrupt:
        return 130
