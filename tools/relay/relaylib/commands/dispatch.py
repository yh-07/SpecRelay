"""relay dispatch: run one role/task in a fresh CLI process on the configured tier (SR-MODEL-5).

One-shot: the child agent process exits when its work is done; relay never keeps a
daemon. The command line comes from models.yaml `dispatch.<agent>`.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys

from .. import docs, models
from ..util import RelayError
from . import session
from .common import load_project

BOOT_ROLES = ("architect", "executor", "reviewer", "integrator")


def build_prompt(project: str, role: str, tier: str, key: str, request: str) -> str:
    flag = f" --project {project}"
    lines = [f"You are the SpecRelay {role} (tier {tier}) for project {project}. AGENTS.md is the protocol."]
    if role in BOOT_ROLES:
        lines.append(f"First run `relay boot --role {role}{flag}` and read only what it lists.")
    else:
        lines.append(f"Follow tools/relay/procedures/{role}.md if it exists. Do not edit planning documents.")
    if key:
        change, task_id = docs.split_key(key) or ("", "")
        if role == "executor":
            lines.append(f"Your task is {key}: `relay claim --change {change} --task {task_id}{flag}`, "
                         "implement exactly the packet, then commit and `relay submit`.")
        else:
            lines.append(f"Your task is {key}.")
    if request:
        lines.append("Request: " + request)
    lines.append("Finish with a report of at most 15 lines.")
    return "\n".join(lines)


def run(args) -> int:
    project, _cfg, _ws = load_project(args)
    pr = project.planning_root
    routing = models.load(pr)
    agent = args.agent or os.environ.get("RELAY_AGENT", "")
    if not agent:
        raise RelayError(2, "pass --agent or set RELAY_AGENT")
    if agent not in routing.dispatch:
        raise RelayError(2, f"no dispatch command for agent {agent!r} in models.yaml")
    role = args.role or ("executor" if args.task else "")
    if not role:
        raise RelayError(2, "pass --role or --task")
    key = args.task or ""
    if key:
        packet = session.packet_for(pr, key)
        tier = packet.tier if role == "executor" else routing.role_tier(role)
    else:
        tier = routing.role_tier(role)
    if tier not in models.TIERS:
        raise RelayError(2, f"invalid tier {tier!r} for {role}")
    model = routing.model_for(tier, agent)
    if not model:
        raise RelayError(2, f"set tiers.{tier}.{agent} in tools/relay/models.yaml")
    prompt = build_prompt(project.name, role, tier, key, args.prompt or "")
    argv = [
        item.replace("{model}", model).replace("{prompt}", prompt).replace("{role}", role).replace("{task}", key)
        for item in routing.dispatch[agent]
    ]
    if args.dry_run:
        payload = {"relay_output": 1, "agent": agent, "role": role, "tier": tier, "model": model,
                   "cwd": str(pr), "argv": argv}
        print(json.dumps(payload, ensure_ascii=False) if getattr(args, "json", False)
              else json.dumps(payload, ensure_ascii=False, indent=2))
        return 0
    executable = shutil.which(argv[0])  # resolves Windows .cmd/.exe shims
    if executable is None:
        raise RelayError(3, f"command not found: {argv[0]}")
    env = dict(os.environ)
    env["RELAY_AGENT"] = agent
    env["RELAY_PROJECT"] = project.name
    print(f"dispatch {role} tier={tier} model={model} via {agent}", file=sys.stderr, flush=True)
    try:
        result = subprocess.run([executable, *argv[1:]], cwd=str(pr), env=env,
                                timeout=routing.dispatch_timeout, shell=False)
    except subprocess.TimeoutExpired:
        raise RelayError(3, f"dispatch timed out after {routing.dispatch_timeout}s") from None
    except OSError as exc:
        raise RelayError(3, f"cannot run {argv[0]}: {exc}") from None
    return 0 if result.returncode == 0 else 1
