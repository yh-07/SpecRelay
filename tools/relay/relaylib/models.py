"""Model tiers and delegation config: tools/relay/models.yaml (SR-MODEL).

Cost/budget is controlled by company mechanisms, not by SpecRelay. This file only
decides *who* does the work: the high tier handles complex decisions, low-tier
subagents do most of the work.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from . import yamlsub
from .util import RelayError, read_text

MODELS_REL = "tools/relay/models.yaml"
TIERS = ("high", "low")
DEFAULT_TIER_REASONS = ["interface", "concurrency", "ambiguity", "escalated", "review-risk"]
DEFAULT_ROLE_TIERS: dict[str, str] = {
    "architect": "high",
    "reviewer": "high",
    "executor": "low",
    "explorer": "low",
    "tester": "low",
    "integrator": "low",
    "knowledge": "low",
}
DEFAULT_DISPATCH: dict[str, list[str]] = {
    "claude-code": ["claude", "-p", "--model", "{model}", "{prompt}"],
    "codex": ["codex", "exec", "-m", "{model}", "{prompt}"],
}
_TOP_KEYS = {
    "schema_version", "tiers", "roles", "escalation", "high_task_max_ratio",
    "tier_reasons", "dispatch", "dispatch_timeout",
}


@dataclass
class Models:
    tiers: dict[str, dict[str, str]]
    roles: dict[str, str]
    low_fail_limit: int = 2
    high_task_max_ratio: float = 0.3
    tier_reasons: list[str] = field(default_factory=lambda: list(DEFAULT_TIER_REASONS))
    dispatch: dict[str, list[str]] = field(default_factory=lambda: dict(DEFAULT_DISPATCH))
    dispatch_timeout: int = 3600
    warnings: list[str] = field(default_factory=list)
    present: bool = False

    def role_tier(self, role: str, fallback: str = "low") -> str:
        return self.roles.get(role, fallback)

    def model_for(self, tier: str, agent: str) -> str:
        return str(self.tiers.get(tier, {}).get(agent, ""))


def _int(value: Any, name: str, minimum: int) -> int:
    try:
        number = int(str(value))
    except ValueError:
        raise RelayError(2, f"models.yaml {name} must be an integer") from None
    if number < minimum:
        raise RelayError(2, f"models.yaml {name} must be >= {minimum}")
    return number


def validate(raw: dict[str, Any], present: bool = True) -> Models:
    warnings = [f"unknown models.yaml key {key}" for key in raw if key not in _TOP_KEYS]
    if str(raw.get("schema_version", "1")) != "1":
        raise RelayError(2, "models.yaml schema_version must be 1")

    tiers_raw = raw.get("tiers", {}) or {}
    if not isinstance(tiers_raw, dict):
        raise RelayError(2, "models.yaml tiers must be a mapping")
    tiers: dict[str, dict[str, str]] = {name: {} for name in TIERS}
    for name, agents in tiers_raw.items():
        if name not in TIERS:
            raise RelayError(2, f"models.yaml tier {name!r} must be high or low")
        if not isinstance(agents, dict):
            raise RelayError(2, f"models.yaml tiers.{name} must map agent -> model")
        for agent, model in agents.items():
            if not isinstance(model, str):
                raise RelayError(2, f"models.yaml tiers.{name}.{agent} must be a string")
            tiers[name][agent] = model

    roles = dict(DEFAULT_ROLE_TIERS)
    roles_raw = raw.get("roles", {}) or {}
    if not isinstance(roles_raw, dict):
        raise RelayError(2, "models.yaml roles must map role -> high|low")
    for role, tier in roles_raw.items():
        if tier not in TIERS:
            raise RelayError(2, f"models.yaml roles.{role} must be high or low")
        roles[role] = tier

    escalation = raw.get("escalation", {}) or {}
    if not isinstance(escalation, dict):
        raise RelayError(2, "models.yaml escalation must be a mapping")
    low_fail_limit = _int(escalation.get("low_fail_limit", 2), "escalation.low_fail_limit", 1)

    try:
        ratio = float(str(raw.get("high_task_max_ratio", 0.3)))
    except ValueError:
        raise RelayError(2, "models.yaml high_task_max_ratio must be a number") from None
    if not 0 <= ratio <= 1:
        raise RelayError(2, "models.yaml high_task_max_ratio must be between 0 and 1")

    reasons = raw.get("tier_reasons", DEFAULT_TIER_REASONS)
    if not isinstance(reasons, list) or not reasons:
        raise RelayError(2, "models.yaml tier_reasons must be a non-empty list")
    if "escalated" not in reasons:
        reasons = [*reasons, "escalated"]

    dispatch = dict(DEFAULT_DISPATCH)
    dispatch_raw = raw.get("dispatch", {}) or {}
    if not isinstance(dispatch_raw, dict):
        raise RelayError(2, "models.yaml dispatch must map agent -> argv list")
    for agent, argv in dispatch_raw.items():
        if not isinstance(argv, list) or not argv:
            raise RelayError(2, f"models.yaml dispatch.{agent} must be a non-empty list")
        if not any("{prompt}" in str(item) for item in argv):
            raise RelayError(2, f"models.yaml dispatch.{agent} must contain {{prompt}}")
        dispatch[agent] = [str(item) for item in argv]

    timeout = _int(raw.get("dispatch_timeout", 3600), "dispatch_timeout", 1)
    return Models(
        tiers=tiers,
        roles=roles,
        low_fail_limit=low_fail_limit,
        high_task_max_ratio=ratio,
        tier_reasons=[str(item) for item in reasons],
        dispatch=dispatch,
        dispatch_timeout=timeout,
        warnings=warnings,
        present=present,
    )


def load(pr: Path | str) -> Models:
    path = Path(pr) / MODELS_REL
    if not path.is_file():
        return validate({}, present=False)
    try:
        raw = yamlsub.parse(read_text(path))
    except yamlsub.YamlError as exc:
        raise RelayError(2, f"invalid {MODELS_REL}: {exc}") from None
    return validate(raw)
