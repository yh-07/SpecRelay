"""Shared helpers for SpecRelay tests."""
from __future__ import annotations

import contextlib
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any, Iterator

RELAY_DIR = Path(__file__).resolve().parents[1]
RELAY_PY = RELAY_DIR / "relay.py"
REPO_ROOT = RELAY_DIR.parents[1]

if str(RELAY_DIR) not in sys.path:
    sys.path.insert(0, str(RELAY_DIR))

from relaylib import config as config_mod  # noqa: E402


def git(args: list[str], cwd: Path, check: bool = True) -> subprocess.CompletedProcess[str]:
    result = subprocess.run(
        ["git", "-C", str(cwd), *args],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=120,
    )
    if check and result.returncode != 0:
        raise AssertionError(f"git {' '.join(args)} failed: {result.stderr or result.stdout}")
    return result


def write_config(pr: Path, cfg: dict[str, Any]) -> None:
    path = pr / "tools/relay/config.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(cfg, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")


def make_planning_root(
    base: Path,
    name: str = "demo",
    vcs: str = "none",
    isolation: str = "inplace",
    lock_backend: str = "lockfile",
    cfg_extra: dict[str, Any] | None = None,
    commit: bool = True,
) -> Path:
    pr = base / "planning"
    for directory in (
        "tools/relay",
        "openspec/changes",
        "openspec/specs",
        "docs/knowledge/cards",
        "claims",
        "snapshots",
    ):
        (pr / directory).mkdir(parents=True, exist_ok=True)
    cfg = config_mod.default_config(name)
    cfg["workspace"]["vcs"] = vcs
    cfg["workspace"]["isolation"] = isolation
    cfg["lock"]["backend"] = lock_backend
    if cfg_extra:
        cfg.update(cfg_extra)
    write_config(pr, cfg)
    if commit:
        git(["init", "-b", "main"], pr)
        git(["config", "user.name", "Relay Test"], pr)
        git(["config", "user.email", "relay-test@example.com"], pr)
        git(["add", "-A"], pr)
        git(["commit", "-m", "init"], pr)
    return pr


@contextlib.contextmanager
def relay_env(home: Path | None = None) -> Iterator[Path]:
    """Isolate ~/.relay via RELAY_HOME."""
    base = home or Path(tempfile.mkdtemp(prefix="relay-home-"))
    old = {key: os.environ.get(key) for key in ("RELAY_HOME", "RELAY_PROJECT", "RELAY_NOW", "RELAY_AGENT")}
    os.environ["RELAY_HOME"] = str(base)
    os.environ.pop("RELAY_PROJECT", None)
    os.environ.pop("RELAY_NOW", None)
    os.environ.pop("RELAY_AGENT", None)
    try:
        yield base
    finally:
        for key, value in old.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value


def run_relay(args: list[str], cwd: Path, home: Path, extra_env: dict[str, str] | None = None) -> subprocess.CompletedProcess[str]:
    env = dict(os.environ)
    env["RELAY_HOME"] = str(home)
    env.pop("RELAY_PROJECT", None)
    env.pop("RELAY_NOW", None)
    if extra_env:
        env.update(extra_env)
    return subprocess.run(
        [sys.executable, str(RELAY_PY), *args],
        cwd=str(cwd),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=180,
        env=env,
    )


def parse_json(result: subprocess.CompletedProcess[str]) -> dict[str, Any]:
    try:
        return json.loads(result.stdout)
    except json.JSONDecodeError as exc:
        raise AssertionError(f"stdout is not JSON: {result.stdout!r} stderr={result.stderr!r}") from exc
