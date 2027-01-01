"""relay doctor (SR-DOCTOR)."""
from __future__ import annotations

import argparse
import json
import shutil
import sys
from pathlib import Path
from typing import Any

from ..paths import is_network_path
from ..project import Project, resolve_project
from ..util import RelayError, current_os, run as run_external, run_git


def _check(checks: list[dict[str, Any]], name: str, status: str, detail: str) -> None:
    checks.append({"name": name, "status": status, "detail": detail})


def _version_tuple(text: str) -> tuple[int, ...]:
    digits: list[int] = []
    current = ""
    for ch in text:
        if ch.isdigit():
            current += ch
        elif current:
            digits.append(int(current))
            current = ""
    if current:
        digits.append(int(current))
    return tuple(digits)


def _openspec(checks: list[dict[str, Any]], project: Project, pinned: str) -> None:
    binary = shutil.which("openspec") or "openspec"
    try:
        result = run_external([binary, "--version"], cwd=project.planning_root, timeout=30)
    except RelayError as exc:
        _check(checks, "openspec", "FAIL", f"not runnable: {exc.message}")
        _check(checks, "openspec-schema", "FAIL", "openspec CLI is required")
        return
    version = (result.stdout or result.stderr).strip()
    if result.returncode != 0:
        _check(checks, "openspec", "FAIL", version or "openspec --version failed")
        _check(checks, "openspec-schema", "FAIL", "openspec CLI is required")
        return
    if pinned:
        status = "OK" if pinned in version else "FAIL"
        _check(checks, "openspec", status, f"{version} (pinned {pinned})")
    else:
        _check(checks, "openspec", "OK", f"{version} (no version pinned)")
    schema = run_external([binary, "schema", "which", "relay"], cwd=project.planning_root, timeout=30)
    detail = (schema.stdout or schema.stderr).strip()
    _check(checks, "openspec-schema", "OK" if schema.returncode == 0 else "FAIL", detail or "relay schema not found")


def _models(checks: list[dict[str, Any]], project: Project) -> None:
    from .. import models
    from ..util import agent_name

    try:
        routing = models.load(project.planning_root)
    except RelayError as exc:
        _check(checks, "models", "FAIL", exc.message)
        return
    if not routing.present:
        _check(checks, "models", "WARN", f"{models.MODELS_REL} missing; built-in role tiers, no model ids")
        return
    agent = agent_name()
    high = routing.model_for("high", agent) or "-"
    low = routing.model_for("low", agent) or "-"
    status = "OK" if agent == "unknown" or (high != "-" and low != "-") else "WARN"
    _check(checks, "models", status, f"agent={agent} high={high} low={low}")


def _lock_backend(checks: list[dict[str, Any]], project: Project, cfg: Any, code_root: Path) -> None:
    backend = cfg.lock_backend
    if backend == "planning-git":
        result = run_git(["ls-remote", cfg.remote], project.planning_root, timeout=30)
        _check(
            checks,
            "lock-backend",
            "OK" if result.returncode == 0 else "FAIL",
            f"planning-git remote '{cfg.remote}' reachable"
            if result.returncode == 0
            else f"remote '{cfg.remote}' not reachable: {(result.stderr or result.stdout).strip()}",
        )
    elif backend == "lockfile":
        claims = project.planning_root / "claims"
        if is_network_path(claims):
            _check(checks, "lock-backend", "FAIL", "claims/ is on a network path; switch to planning-git")
        else:
            _check(checks, "lock-backend", "OK", "lockfile backend on a local path")
    else:
        result = run_git(["rev-parse", "--git-dir"], code_root)
        _check(
            checks,
            "lock-backend",
            "OK" if result.returncode == 0 else "FAIL",
            "git-branch backend: code root is a git repository"
            if result.returncode == 0
            else f"code root is not a git repository: {code_root}",
        )


def run(args: argparse.Namespace) -> int:
    project = resolve_project(args.project)
    cfg = project.config()
    for warning in cfg.warnings:
        print(f"relay: warning: {warning}", file=sys.stderr)
    ws = project.workspace(cfg)
    checks: list[dict[str, Any]] = []

    py_version = sys.version_info
    py_text = f"{py_version.major}.{py_version.minor}.{py_version.micro}"
    _check(checks, "python", "OK" if py_version >= (3, 10) else "FAIL", f"{py_text} (>=3.10)")

    git_result = run_external(["git", "--version"], timeout=30)
    git_text = (git_result.stdout or "").strip()
    git_ver = _version_tuple(git_text)
    _check(checks, "git", "OK" if git_ver >= (2, 25) else "FAIL", f"{git_text} (>=2.25)")

    _openspec(checks, project, cfg.openspec_version)
    _models(checks, project)

    if cfg.vcs == "repo-multigit":
        if current_os() == "windows":
            _check(checks, "repo", "N/A", "repo-multigit is Linux-only (SR-VCS-7)")
        else:
            repo_path = shutil.which("repo")
            _check(checks, "repo", "OK" if repo_path else "FAIL", repo_path or "repo tool not found")
    else:
        _check(checks, "repo", "N/A", f"vcs={cfg.vcs}")

    if current_os() == "windows":
        try:
            pwsh = run_external(["pwsh", "-NoProfile", "-Command", "$PSVersionTable.PSVersion.Major"], timeout=30)
            value = (pwsh.stdout or "").strip()
            ok = pwsh.returncode == 0 and value.isdigit() and int(value) >= 7
            _check(checks, "pwsh", "OK" if ok else "FAIL", value or "pwsh not found")
        except RelayError as exc:
            _check(checks, "pwsh", "FAIL", exc.message)

    _check(
        checks,
        "code-root",
        "OK" if ws.code_root.exists() else "FAIL",
        f"{ws.code_root} ({'reachable' if ws.code_root.exists() else 'missing'})",
    )

    _lock_backend(checks, project, cfg, ws.code_root)

    autocrlf = run_git(["config", "--get", "core.autocrlf"], project.planning_root)
    autocrlf_value = (autocrlf.stdout or "").strip().lower()
    _check(
        checks,
        "core.autocrlf",
        "FAIL" if autocrlf_value == "true" else "OK",
        autocrlf_value or "unset",
    )

    if current_os() == "windows":
        longpaths = run_git(["config", "--get", "core.longpaths"], project.planning_root)
        value = (longpaths.stdout or "").strip().lower()
        _check(
            checks,
            "core.longpaths",
            "OK" if value == "true" else "N/A",
            value or "unset (enable with: git config core.longpaths true)",
        )

    from .. import integration  # local import keeps doctor importable without skills

    manifest_file = integration.manifest_path("project", project.planning_root)
    if manifest_file.is_file():
        cr = ws.code_root if ws.code_root.resolve() != project.planning_root.resolve() else None
        stale = integration.outdated(manifest_file, integration.scope_roots("project", project.planning_root, cr))
        tools = ", ".join(integration.load_manifest(manifest_file)["tools"]) or "none"
        _check(checks, "agent-skills", "WARN" if stale else "OK",
               f"{tools}; {len(stale)} outdated (run `relay update`)" if stale else tools)
    else:
        _check(checks, "agent-skills", "N/A", "not installed (relay init --tools claude,codex)")

    encoding = (getattr(sys.stdout, "encoding", "") or "").lower()
    _check(checks, "console-encoding", "OK" if encoding == "utf-8" else "FAIL", encoding or "unknown")

    failed = [check for check in checks if check["status"] == "FAIL"]
    if args.json:
        print(
            json.dumps(
                {
                    "relay_output": 1,
                    "project": project.name,
                    "planning_root": str(project.planning_root),
                    "code_root": str(ws.code_root),
                    "checks": checks,
                    "failed": len(failed),
                },
                ensure_ascii=False,
            )
        )
    else:
        for check in checks:
            print(f"{check['status']:<4} {check['name']}: {check['detail']}")
        print(f"doctor: {len(failed)} failure(s), {len(checks)} check(s)")
    return 1 if failed else 0
