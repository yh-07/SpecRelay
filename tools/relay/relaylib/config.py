"""Load, validate and resolve tools/relay/config.json (SR-CFG-1)."""
from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .paths import is_absolute_any
from .util import RelayError, read_text

DEFAULT_BUDGETS: dict[str, int] = {
    "AGENTS.md": 1500,
    "docs/DESIGN.md": 3000,
    "docs/DECISIONS.md": 2500,
    "openspec/specs/*/spec.md": 4000,
    "openspec/changes/*/proposal.md": 900,
    "openspec/changes/*/design.md": 5000,
    "openspec/changes/*/packets/T-*.md": 2500,
    "docs/knowledge/inbox.md": 1500,
    "docs/knowledge/cards/*.md": 700,
}

DEFAULT_ALLOWED_DOCS: list[str] = [
    "docs/DESIGN.md",
    "docs/DECISIONS.md",
    "docs/knowledge/inbox.md",
    "docs/knowledge/cards/*.md",
    "openspec/specs/*/spec.md",
    "openspec/changes/*/proposal.md",
    "openspec/changes/*/clarify.md",
    "openspec/changes/*/design.md",
    "openspec/changes/*/analysis.md",
    "openspec/changes/*/tasks.md",
    "openspec/changes/*/specs/*/spec.md",
    "openspec/changes/*/packets/T-*.md",
]

DEFAULT_PACKET: dict[str, Any] = {
    "required_keys": ["id", "title", "spec_refs", "files_allowed"],
    "required_sections": [
        "Goal",
        "Context",
        "Contract",
        "Steps",
        "Do not",
        "Acceptance",
        "Verify",
        "If blocked",
    ],
    "max_files_allowed": 5,
}

DEFAULT_HUMAN_GATES = ["H1", "H2", "H3"]

OPENSPEC_VERSION = "2.5.0"

DEFAULT_ROLES: dict[str, dict[str, Any]] = {
    "architect": {
        "tier": "high",
        "read": [
            "AGENTS.md",
            "tools/relay/procedures/architect.md",
            "docs/DESIGN.md",
            "openspec/specs/ (only capabilities touched)",
            "{change}/ (proposal, clarify, design, analysis)",
            "{packet}",
        ],
        "rules": [
            "Run human gates H1 (proposal), H2 (spec delta), H3 (design); record HUMAN: in analysis.md.",
            "Use the OpenSpec flow; write packets only after GATE: PASS.",
            "Never tick tasks.md; integrator ticks via relay merge.",
            "Delete wrong/abandoned design; relay drop <change> --reason for whole changes.",
        ],
        "on_done": ["relay digest --change {change}", "relay lint", "commit and push"],
    },
    "executor": {
        "tier": "low",
        "read": [
            "AGENTS.md section 'Executor card'",
            "tools/relay/procedures/executor.md",
            "{packet} (nothing else)",
        ],
        "rules": [
            "Implement exactly the packet; edit only files_allowed; keep Contract exact.",
            "Never tick tasks.md; integrator ticks via relay merge.",
            "Ambiguity -> relay block <key> --note \"<question>\" and stop.",
        ],
        "on_done": [
            "run packet verify commands",
            "commit \"<key>: <title>\"",
            "relay submit {key}",
        ],
    },
    "reviewer": {
        "tier": "high",
        "read": [
            "tools/relay/procedures/reviewer.md",
            "{packet}",
            "{change}/design.md",
            "git show <task commit>",
        ],
        "rules": [
            "Default FAIL; pass only with evidence.",
            "Do not edit code; change the packet in the planning repo and relay release <key>.",
        ],
        "on_done": ["relay release {key} (on FAIL)", "relay merge {key} (integrator, on PASS)"],
    },
    "integrator": {
        "tier": "high",
        "read": [
            "tools/relay/procedures/integrator.md",
            "relay board",
            "{packet}",
            "git log --oneline",
        ],
        "rules": [
            "Merge only SUBMITTED tasks; relay merge performs scope + integrate + tick.",
            "Never edit code; stop on any failed merge step.",
        ],
        "on_done": ["relay lint", "push the planning repo"],
    },
}

_TOP_KEYS = {
    "schema_version",
    "project",
    "openspec_version",
    "workspace",
    "lock",
    "recent_deltas",
    "human_gates",
    "human_approvers",
    "budgets",
    "allowed_docs",
    "packet",
    "scope_ignore",
    "roles",
    "knowledge",
}
_WORKSPACE_KEYS = {"code_root", "vcs", "isolation", "worktree_base", "integrate"}
_LOCK_KEYS = {"backend", "remote", "stale_hours"}
_PACKET_KEYS = {"required_keys", "required_sections", "max_files_allowed"}
_KNOWLEDGE_KEYS = {"backend", "push_cmd", "note"}
_ROLE_KEYS = {"tier", "read", "rules", "on_done"}
_VCS_VALUES = {"git", "repo-multigit", "none"}
_ISOLATION_VALUES = {"worktree", "repo-start", "copy", "inplace"}
_VCS_ISOLATION = {
    "git": {"worktree", "inplace"},
    "repo-multigit": {"repo-start", "copy", "inplace"},
    "none": {"copy", "inplace"},
}
_LOCK_VALUES = {"planning-git", "lockfile", "git-branch"}
_GATE_VALUES = {"H1", "H2", "H3"}


@dataclass
class Config:
    data: dict[str, Any]
    warnings: list[str]

    @property
    def project(self) -> str:
        return str(self.data["project"])

    @property
    def schema_version(self) -> int:
        return int(self.data["schema_version"])

    @property
    def openspec_version(self) -> str:
        return str(self.data.get("openspec_version", ""))

    @property
    def workspace(self) -> dict[str, Any]:
        return self.data["workspace"]

    @property
    def lock(self) -> dict[str, Any]:
        return self.data["lock"]

    @property
    def vcs(self) -> str:
        return str(self.workspace["vcs"])

    @property
    def isolation(self) -> str:
        return str(self.workspace["isolation"])

    @property
    def integrate(self) -> str:
        return str(self.workspace.get("integrate", "gerrit" if self.vcs == "repo-multigit" else "merge"))

    @property
    def lock_backend(self) -> str:
        return str(self.lock["backend"])

    @property
    def remote(self) -> str:
        return str(self.lock.get("remote", "origin"))

    @property
    def stale_hours(self) -> float:
        return float(self.lock.get("stale_hours", 24))

    @property
    def recent_deltas(self) -> int:
        return int(self.data.get("recent_deltas", 5))

    @property
    def human_gates(self) -> list[str]:
        return list(self.data.get("human_gates", DEFAULT_HUMAN_GATES))

    @property
    def human_approvers(self) -> list[str]:
        return list(self.data.get("human_approvers", []))

    @property
    def budgets(self) -> dict[str, int]:
        return dict(self.data["budgets"])

    @property
    def allowed_docs(self) -> list[str]:
        return list(self.data["allowed_docs"])

    @property
    def packet(self) -> dict[str, Any]:
        return dict(self.data["packet"])

    @property
    def roles(self) -> dict[str, dict[str, Any]]:
        return dict(self.data["roles"])

    @property
    def knowledge(self) -> dict[str, Any]:
        return dict(self.data["knowledge"])

    @property
    def scope_ignore(self) -> list[str]:
        return list(self.data.get("scope_ignore", []))


@dataclass
class Workspace:
    code_root: Path
    worktree_base: Path
    vcs: str
    isolation: str
    integrate: str


def _warn_unknown(mapping: dict[str, Any], known: set[str], prefix: str, warnings: list[str]) -> None:
    for key in mapping:
        if key not in known:
            warnings.append(f"unknown config key {prefix}{key}")


def _as_list(value: Any) -> list[Any]:
    if value is None:
        return []
    if isinstance(value, list):
        return value
    raise RelayError(2, f"config value must be a list: {value!r}")


def load(pr: Path | str) -> Config:
    planning_root = Path(pr)
    path = planning_root / "tools/relay/config.json"
    if not path.exists():
        raise RelayError(2, f"not a SpecRelay planning root (missing {path.as_posix()})")
    try:
        raw = json.loads(read_text(path))
    except json.JSONDecodeError as exc:
        raise RelayError(2, f"invalid config.json: {exc}") from None
    if not isinstance(raw, dict):
        raise RelayError(2, "config.json must contain a JSON object")
    return validate(raw)


def validate(raw: dict[str, Any]) -> Config:
    warnings: list[str] = []
    _warn_unknown(raw, _TOP_KEYS, "", warnings)

    for key in ("schema_version", "project", "workspace", "lock", "roles"):
        if key not in raw:
            raise RelayError(2, f"config.json is missing required key '{key}'")
    if raw.get("schema_version") != 1:
        raise RelayError(2, "config.json schema_version must be 1")
    if not isinstance(raw.get("project"), str) or not raw["project"].strip():
        raise RelayError(2, "config.json project must be a non-empty string")

    workspace = raw.get("workspace")
    if not isinstance(workspace, dict):
        raise RelayError(2, "config.json workspace must be an object")
    _warn_unknown(workspace, _WORKSPACE_KEYS, "workspace.", warnings)
    vcs = workspace.get("vcs")
    isolation = workspace.get("isolation")
    if vcs not in _VCS_VALUES:
        raise RelayError(2, f"invalid workspace.vcs: {vcs!r}")
    if isolation not in _ISOLATION_VALUES:
        raise RelayError(2, f"invalid workspace.isolation: {isolation!r}")
    if isolation not in _VCS_ISOLATION[str(vcs)]:
        raise RelayError(2, f"invalid vcs/isolation combination: {vcs}/{isolation}")
    integrate = workspace.get("integrate", "gerrit" if vcs == "repo-multigit" else "merge")
    if integrate not in {"merge", "gerrit"}:
        raise RelayError(2, f"invalid workspace.integrate: {integrate!r}")
    for key in ("code_root", "worktree_base"):
        value = workspace.get(key)
        if value is None:
            continue
        if not isinstance(value, str) or not value.strip():
            raise RelayError(2, f"workspace.{key} must be a non-empty string")
        if is_absolute_any(value):
            raise RelayError(
                2,
                f"workspace.{key} must be relative; absolute per-machine paths belong in ~/.relay/projects.json",
            )

    lock = raw.get("lock")
    if not isinstance(lock, dict):
        raise RelayError(2, "config.json lock must be an object")
    _warn_unknown(lock, _LOCK_KEYS, "lock.", warnings)
    backend = lock.get("backend")
    if backend not in _LOCK_VALUES:
        raise RelayError(2, f"invalid lock.backend: {backend!r}")
    stale_hours = lock.get("stale_hours", 24)
    if not isinstance(stale_hours, (int, float)) or stale_hours <= 0:
        raise RelayError(2, "lock.stale_hours must be a positive number")

    gates = raw.get("human_gates", DEFAULT_HUMAN_GATES)
    if not isinstance(gates, list) or not gates:
        raise RelayError(2, "human_gates must be a non-empty list")
    unknown_gates = [gate for gate in gates if gate not in _GATE_VALUES]
    if unknown_gates:
        raise RelayError(2, f"invalid human gate(s): {', '.join(map(str, unknown_gates))}")
    if "H2" not in gates:
        raise RelayError(2, "human_gates must include H2")

    approvers = raw.get("human_approvers", [])
    if not isinstance(approvers, list) or any(not isinstance(item, str) for item in approvers):
        raise RelayError(2, "human_approvers must be a list of strings")
    for approver in approvers:
        if "<" not in approver or "@" not in approver or ">" not in approver:
            raise RelayError(2, f"human_approvers entry must look like 'Name <email>': {approver!r}")

    budgets = raw.get("budgets", DEFAULT_BUDGETS)
    if not isinstance(budgets, dict):
        raise RelayError(2, "budgets must be an object")
    merged_budgets = dict(DEFAULT_BUDGETS)
    for glob, limit in budgets.items():
        if not isinstance(limit, int) or limit <= 0:
            raise RelayError(2, f"budget for {glob!r} must be a positive integer")
        merged_budgets[str(glob)] = limit

    allowed_docs = raw.get("allowed_docs", DEFAULT_ALLOWED_DOCS)
    if not isinstance(allowed_docs, list) or any(not isinstance(item, str) for item in allowed_docs):
        raise RelayError(2, "allowed_docs must be a list of strings")

    packet = raw.get("packet", DEFAULT_PACKET)
    if not isinstance(packet, dict):
        raise RelayError(2, "packet must be an object")
    _warn_unknown(packet, _PACKET_KEYS, "packet.", warnings)
    merged_packet = dict(DEFAULT_PACKET)
    merged_packet.update(packet)
    if not isinstance(merged_packet.get("required_keys"), list):
        raise RelayError(2, "packet.required_keys must be a list")
    if not isinstance(merged_packet.get("required_sections"), list):
        raise RelayError(2, "packet.required_sections must be a list")
    if not isinstance(merged_packet.get("max_files_allowed"), int):
        raise RelayError(2, "packet.max_files_allowed must be an integer")

    roles = raw.get("roles")
    if not isinstance(roles, dict) or not roles:
        raise RelayError(2, "config.json roles must be a non-empty object")
    for role_name, role in roles.items():
        if not isinstance(role, dict):
            raise RelayError(2, f"role {role_name!r} must be an object")
        _warn_unknown(role, _ROLE_KEYS, f"roles.{role_name}.", warnings)
        if role.get("tier") not in {"high", "low"}:
            raise RelayError(2, f"role {role_name!r} tier must be high or low")
        for field in ("read", "rules", "on_done"):
            if not isinstance(role.get(field, []), list):
                raise RelayError(2, f"roles.{role_name}.{field} must be a list")

    knowledge = raw.get("knowledge", {})
    if not isinstance(knowledge, dict):
        raise RelayError(2, "knowledge must be an object")
    _warn_unknown(knowledge, _KNOWLEDGE_KEYS, "knowledge.", warnings)
    if knowledge.get("backend", "none") not in {"palk", "none"}:
        raise RelayError(2, "knowledge.backend must be palk or none")

    data = dict(raw)
    data["workspace"] = dict(workspace)
    data["workspace"]["integrate"] = integrate
    data["lock"] = {"remote": "origin", "stale_hours": 24, **lock}
    data["human_gates"] = list(gates)
    data["human_approvers"] = list(approvers)
    data["budgets"] = merged_budgets
    data["allowed_docs"] = list(allowed_docs)
    data["packet"] = merged_packet
    data.setdefault("recent_deltas", 5)
    data["knowledge"] = {"backend": "none", "push_cmd": "", "note": "", **knowledge}
    data.setdefault("scope_ignore", [])
    if not isinstance(data["scope_ignore"], list):
        raise RelayError(2, "scope_ignore must be a list")
    return Config(data=data, warnings=warnings)


def resolve_workspace(cfg: Config, pr: Path, registry_entry: dict[str, Any] | None) -> Workspace:
    entry = registry_entry or {}
    pr = Path(pr).resolve()
    code_raw = entry.get("code_root") or cfg.workspace.get("code_root")
    if code_raw:
        code_root = Path(code_raw)
        if not code_root.is_absolute():
            code_root = pr / code_root
    else:
        code_root = pr
    wt_raw = entry.get("worktree_base") or cfg.workspace.get("worktree_base") or "../wt"
    worktree_base = Path(wt_raw)
    if not worktree_base.is_absolute():
        worktree_base = pr / worktree_base
    return Workspace(
        code_root=code_root.resolve(),
        worktree_base=worktree_base.resolve(),
        vcs=cfg.vcs,
        isolation=cfg.isolation,
        integrate=cfg.integrate,
    )


def default_config(project: str) -> dict[str, Any]:
    """Config.json content used by `relay init` (N-2 defaults)."""
    return {
        "schema_version": 1,
        "project": project,
        "openspec_version": OPENSPEC_VERSION,
        "workspace": {
            "vcs": "none",
            "isolation": "inplace",
            "worktree_base": "../wt",
            "integrate": "merge",
        },
        "lock": {"backend": "lockfile", "remote": "origin", "stale_hours": 24},
        "recent_deltas": 5,
        "human_gates": list(DEFAULT_HUMAN_GATES),
        "human_approvers": [],
        "budgets": dict(DEFAULT_BUDGETS),
        "allowed_docs": list(DEFAULT_ALLOWED_DOCS),
        "packet": {
            "required_keys": list(DEFAULT_PACKET["required_keys"]),
            "required_sections": list(DEFAULT_PACKET["required_sections"]),
            "max_files_allowed": DEFAULT_PACKET["max_files_allowed"],
        },
        "scope_ignore": [],
        "roles": {name: dict(role) for name, role in DEFAULT_ROLES.items()},
        "knowledge": {"backend": "none", "push_cmd": "", "note": ""},
    }
