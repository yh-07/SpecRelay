"""argparse dispatch and exit-code handling (SR-CLI-0)."""
from __future__ import annotations

import argparse
import json
import sys
from typing import Sequence

from . import __version__
from .commands import doctor, register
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

    p = sub.add_parser("doctor", parents=[common], help="check the environment")
    p.set_defaults(func=doctor.run)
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
