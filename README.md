# SpecRelay

Doc-driven, multi-agent development on top of [OpenSpec](https://github.com/Fission-AI/OpenSpec):
a planning repository, self-contained executor packets, human gates H1–H3, and race-free claims
across parallel agent sessions. Python standard library only.

## Requirements

- Python ≥ 3.10 (tested on 3.13).
- git ≥ 2.25.
- OpenSpec **2.5.0** (pinned; `npm install -g @fission-ai/openspec@2.5.0`, or the standalone
  `openspec install 2.5.0`). `relay doctor` fails on a version mismatch.
- Linux: `/bin/sh`; Windows: PowerShell 7 (`pwsh`) for packet verify commands.

## Install

Full guide (shared tool on Linux + Windows, new and existing projects, roles, model tiers,
document lifecycle, troubleshooting): [`docs/USAGE.md`](docs/USAGE.md).

No installation is required: put this repository's `tools/relay` on `PATH` and set `RELAY_TOOL` to
it (one shared copy can serve Linux and Windows). The `tools/relay/relay`, `relay.cmd` and
`relay.ps1` launchers that `relay init` writes into a planning repository forward to
`$RELAY_TOOL/relay.py` when no local copy exists.

Set a project up, refresh it, or remove it — the same CLI pattern as OpenSpec/Spec Kit:

```sh
cd my-project
relay init --project my-project --code-root . --base-branch main --tools claude,codex
openspec init --tools none && relay doctor && git add -A && git commit -m "init specrelay"
relay update            # after upgrading SpecRelay: refresh managed skills (hand-edited files are kept)
relay deinit            # remove the agent integration; planning data is kept (--unregister, --force)
```

**The standard layout is PR=CR**: `openspec/`, `docs/` and `AGENTS.md` live in the project
repository itself. `--planning-root` defaults to the current directory and is only for explicitly
splitting the planning repository (multi-repository workspaces, strict permission separation).

`relay init` is idempotent and never overwrites existing files. It git-inits the planning root,
writes the skeleton, detects a git/`repo` code root for a new `config.json`, registers this
machine's paths, and installs six agent-native skills (`relay`, `relay-architect`,
`relay-executor`, `relay-reviewer`, `relay-integrator`, `relay-docs`) into `.claude/skills/`
(Claude Code) and `.agents/skills/` (Codex) of the planning and code roots, recorded with hashes in
`tools/relay/install.json`. Tracked files of the code repository are not touched; the skill
paths go into that clone's `.git/info/exclude`. `--scope user` installs into the home directory
instead. Other plugins (e.g. Superpowers) are managed by each agent's plugin manager, not by relay.

Further choices in `tools/relay/config.json`:

| Choice | Recommended when |
|---|---|
| `vcs=git`, `isolation=worktree` | code root is a git repository; per-task branches and worktrees (detected) |
| `workspace.base_branch` | tasks must start from and merge into a branch other than the default (`--base-branch`) |
| `vcs=none`, `isolation=copy` | no VCS; SHA-256 snapshots and copied workdirs |
| `vcs=repo-multigit` | Linux only, Android-style multi-project `repo` trees (detected via `.repo/`) |
| `lock.backend=planning-git` | several machines/clones; claims are pushed to the planning repo |
| `lock.backend=lockfile` | one machine, local filesystem (network paths are rejected) |

On Windows use `py -3 tools/relay/relay.py ...` if `relay.py` is not associated. The generated
`relay`, `relay.cmd`, `relay.ps1` entry scripts are alternatives to the full command.

## Quick start

```sh
# Architect + human: proposal -> H1 -> clarify -> spec delta -> H2 -> design -> H3
openspec new change add-feature --schema relay
# fill proposal.md, clarify.md, specs/<cap>/spec.md, design.md, analysis.md (GATE: PASS + HUMAN:)
python tools/relay/relay.py digest --change add-feature
# write tasks.md and packets/T-*.md, then:
python tools/relay/relay.py lint

# Executor (one context per task):
python tools/relay/relay.py boot --role executor
python tools/relay/relay.py claim --change add-feature
# cd to the printed workdir, read only the packet, implement, commit "<change>/<T-id>: <title>"
python tools/relay/relay.py submit add-feature/T-01

# Reviewer (fresh context): inspect packet + design + diff; PASS, or on FAIL:
python tools/relay/relay.py release add-feature/T-01 --fail --note "missing timeout test"
# Integrator:
python tools/relay/relay.py merge add-feature/T-01
python tools/relay/relay.py lint
```

`relay merge` is the only operation that ticks `tasks.md`. Executors never tick, never edit planning
documents, and call `relay block <key> --note "<question>"` on ambiguity.

After all tasks merge: extract reusable VERIFIED facts, `openspec archive add-feature`,
`relay prune`, `relay scan-docs`, `relay lint`.

## Model tiers and delegation

Budgets are governed by company policy; SpecRelay does not count tokens. `tools/relay/models.yaml`
decides who works: the high tier (architect, reviewer) decides, splits and reviews; low-tier
subagents (executor, explorer, tester, integrator, knowledge) do most of the work.

```sh
python tools/relay/relay.py sync-agents            # .claude/agents/relay-<role>.md with model per tier
python tools/relay/relay.py dispatch --task add-feature/T-01 --agent codex   # one-shot process on the packet tier
python tools/relay/relay.py dispatch --role explorer --agent claude-code --prompt "where is X set?" --dry-run
```

Packets are `tier: low` unless `tier: high` has a `tier_reason` (lint L22). After
`escalation.low_fail_limit` reviewer FAILs (`release --fail`), relay escalates the packet to high.
The CLI flags in the `dispatch` templates and Claude Code `model:` values must be checked against
your installed versions.

## Document lifecycle

No size budgets or fixed whitelist. Register project documents in `config.json` `docs.registry`
(`living`, `change`, `knowledge`, `reference`, `archived`). When a new design replaces an old one, a
bug shows a design was wrong, or something is deprecated, update the new document and retire the
old one in the same commit:

```sh
python tools/relay/relay.py retire docs/interfaces/old.md --by docs/interfaces/new.md --reason "bug BRK-12" --rewrite-refs
python tools/relay/relay.py retire docs/notes/obsolete.md --reason "feature dropped" --delete
python tools/relay/relay.py scan-docs    # periodic: superseded/orphan/dangling/review-due/expired archive
```

Requirements are never retired directly; change them with an OpenSpec delta (MODIFIED/REMOVED).

## Commands

`init`, `update`, `deinit`, `register`, `doctor`, `boot`, `claim`, `release`, `block`, `scope`, `submit`, `board`,
`merge`, `kb push`, `lint`, `digest`, `prune`, `drop`, `bump`, `retire`, `scan-docs`,
`sync-agents`, `dispatch`. Every command accepts
`--project <name>` and most accept `--json` (`relay_output: 1`).

## OpenSpec and packets

The `relay` schema is valid under OpenSpec 2.5.0 and has seven artifacts:
`proposal → clarify → specs → design → analysis → tasks → packets`.
`openspec schema which relay`, `openspec schema validate relay`, and
`openspec instructions packets --change <change>` all succeed; the packets artifact is **native**
(no SR-OS-3 fallback). `relay lint` still enforces one packet per task line.

## Verified platforms

| Platform | Status |
|---|---|
| Windows 11, Python 3.13.14, git 2.50.0.windows.2, pwsh 7.7.1, OpenSpec 2.5.0 | full test suite PASS (2 skips: real `repo` execution) |
| WSL Ubuntu, Python 3.12.3, git 2.43.0 | full test suite PASS (3 skips: Windows-only `repo` guard, OpenSpec CLI had no Linux Node); real `repo-multigit` copy/repo-start tests PASS |

v1.4 additions (lifecycle, model tiers, review fixes) pass the full suite on both Linux /
Python 3.12 and Windows 11 / Python 3.13. v1.5 additions (`init/update/deinit`, agent skills,
`workspace.base_branch`) pass the suite on Linux only; Windows and real skill discovery by
Claude Code / Codex are not yet verified. The real Claude Code and Codex CLIs were not exercised.

CI (`.github/workflows/ci.yml`) runs the full suite on `ubuntu-latest` and `windows-latest`,
installing the pinned OpenSpec. Windows skips only real `repo` execution (SR-VCS-7 guard is tested;
Linux-only execution is reported as SKIPPED there, never PASSED).

## Sharing the source as text

When only `.txt`/`.md` uploads are allowed (for example for an external review), export the
tracked text files into size-limited bundles and restore them on the other side:

```text
python scripts/export_src_txt.py                      # -> specrelay-src-part1.txt, part2.txt ...
python scripts/export_src_txt.py --limit-kb 200 --include "tools/relay/*" --include "docs/*"
python scripts/export_src_txt.py --restore specrelay-src-part*.txt --dest restored
pwsh scripts/export-src-txt.ps1 [same arguments]       # Windows wrapper
```

Binary files are skipped; restore refuses paths that escape `--dest`.

## Tests

```sh
python -m unittest discover -s tools/relay/tests
```

Tests use `tempfile`, `RELAY_HOME` and `RELAY_NOW`; they never write this repository or the real
user home. The OpenSpec integration test is skipped with a reason when the CLI is not installed.

## Verification

Traceability, I-2/X-7 methodology, and the NFR-2 scale benchmark are in
[`docs/verification.md`](docs/verification.md); the temporary end-to-end run (including boot
output for every role) is in [`docs/e2e-transcript.md`](docs/e2e-transcript.md). After the L11 index change
the 1000-packet benchmark meets NFR-2 on a Linux native filesystem (section E-4b); Windows was not
re-measured.
