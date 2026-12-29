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


def init_repo(pr: Path) -> None:
    git(["init", "-b", "main"], pr)
    git(["config", "user.name", "Relay Test"], pr)
    git(["config", "user.email", "relay-test@example.com"], pr)
    git(["add", "-A"], pr)
    git(["commit", "-m", "init"], pr)


def write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")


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
        init_repo(pr)
    return pr


VALID_ANALYSIS = (
    "# Analysis\n\nGATE: PASS\n\n"
    "HUMAN: H1=APPROVED H2=APPROVED H3=APPROVED by Relay Test <relay-test@example.com> 2026-12-29\n"
)


def design_text(version: str = "0.1.0", deltas: list[str] | None = None) -> str:
    entries = deltas if deltas is not None else [f"- v{version} (2026-12-29): initial"]
    return "\n".join(
        [
            "---",
            "doc: design",
            "audience: human",
            f"version: {version}",
            "updated: 2026-12-29",
            "---",
            "# Demo — Design",
            "",
            "## Purpose & scope",
            "",
            "## Recent deltas",
            *entries,
            "",
        ]
    )


def requirement_block(rid: str, statement: str = "The system SHALL work.", scenarios: int = 1) -> str:
    lines = [f"### Requirement: {rid} {rid} rule", "", statement, ""]
    for index in range(scenarios):
        lines += [f"#### Scenario: s{index + 1}", "- WHEN x", "- THEN y", ""]
    return "\n".join(lines)


def capability_spec(requirements: list[tuple[str, str, int]] | None = None) -> str:
    items = requirements or [("R-BRK-001", "The system SHALL bundle frames.", 1)]
    return "# Broker\n\n" + "\n".join(requirement_block(*item) for item in items)


def delta_spec(
    added: list[tuple[str, str, int]] | None = None,
    modified: list[tuple[str, str, int]] | None = None,
    removed: list[tuple[str, str, int]] | None = None,
) -> str:
    blocks: list[str] = ["# Broker delta", ""]
    for title, items in (("ADDED", added), ("MODIFIED", modified), ("REMOVED", removed)):
        if not items:
            continue
        blocks.append(f"## {title} Requirements")
        blocks.append("")
        blocks.extend(requirement_block(*item) for item in items)
    return "\n".join(blocks)


def packet_text(
    task_id: str,
    title: str = "",
    spec_refs: list[str] | None = None,
    depends_on: list[str] | None = None,
    files: list[str] | None = None,
    forbidden: list[str] | None = None,
    verify: list[str] | None = None,
    os_list: list[str] | None = None,
    sections: list[str] | None = None,
) -> str:
    refs = spec_refs or ["R-BRK-001"]
    deps = depends_on or []
    allowed = files or [f"src/{task_id.lower()}.c"]
    checks = verify if verify is not None else ["echo ok"]
    heading = f"# {task_id} {title or 'task'}"
    body_sections = sections or [
        "Goal", "Context", "Contract", "Steps", "Do not", "Acceptance", "Verify", "If blocked"
    ]
    lines = [
        "---",
        f"id: {task_id}",
        f"title: {title or 'task'}",
        "spec_refs: [" + ", ".join(refs) + "]",
        "depends_on: [" + ", ".join(deps) + "]",
    ]
    if os_list:
        lines.append("os: [" + ", ".join(os_list) + "]")
    lines.append("files_allowed:")
    lines.extend(f"  - {item}" for item in allowed)
    if forbidden:
        lines.append("files_forbidden:")
        lines.extend(f"  - {item}" for item in forbidden)
    if checks:
        lines.append("verify:")
        lines.extend(f"  - {item}" for item in checks)
    lines += ["---", heading, ""]
    for section in body_sections:
        lines += [f"## {section}", "text", ""]
    return "\n".join(lines)


def add_change(
    pr: Path,
    change: str = "add-x",
    cap: str = "broker",
    added: list[tuple[str, str, int]] | None = None,
    tasks: list[tuple[str, str, bool]] | None = None,
    packets: dict[str, str] | None = None,
    human: bool = True,
    gate: bool = True,
    design: bool = True,
    proposal: bool = True,
) -> Path:
    root = pr / "openspec" / "changes" / change
    root.mkdir(parents=True, exist_ok=True)
    if proposal:
        write_text(root / "proposal.md", "# Proposal\n\nDo the change.\n")
    if design:
        write_text(root / "design.md", "# Design\n\nNo implementation details.\n")
    analysis = "# Analysis\n\n"
    if gate:
        analysis += "GATE: PASS\n\n"
    if human:
        analysis += (
            "HUMAN: H1=APPROVED H2=APPROVED H3=APPROVED by Relay Test <relay-test@example.com> 2026-12-29\n"
        )
    write_text(root / "analysis.md", analysis)
    entries = tasks if tasks is not None else [("T-01", "Add A", False), ("T-02", "Add B", False)]
    write_text(root / "tasks.md", "## Tasks\n" + "\n".join(
        f"- [{'x' if done else ' '}] {task_id} {title}" for task_id, title, done in entries
    ) + "\n")
    if added:
        write_text(root / "specs" / cap / "spec.md", delta_spec(added=added))
    if packets is None:
        refs = [added[0][0]] if added else ["R-BRK-001"]
        packets = {}
        previous = ""
        for task_id, title, _ in entries:
            deps = [previous] if previous else []
            packets[task_id] = packet_text(task_id, title, spec_refs=refs, depends_on=deps)
            previous = task_id
    for task_id, text in packets.items():
        write_text(root / "packets" / f"{task_id}.md", text)
    return root


def standard_project(base: Path, *, commit: bool = True) -> Path:
    pr = make_planning_root(base, commit=False)
    write_text(pr / "docs" / "DESIGN.md", design_text())
    write_text(pr / "openspec" / "specs" / "broker" / "spec.md", capability_spec())
    add_change(pr, added=[("R-BRK-002", "The system SHALL add a bundler.", 1)])
    if commit:
        init_repo(pr)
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
