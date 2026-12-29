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

Put `tools/relay/` at the root of the repository that will hold the planning documents
(copy it from this repository), then initialize the planning skeleton:

```sh
python tools/relay/relay.py init --project my-project
openspec init --tools none          # OpenSpec 2.5.0; keeps the relay config/schema
python tools/relay/relay.py register my-project --code-root ../code
python tools/relay/relay.py doctor
```

`relay init` never overwrites existing files and prints `created`/`skipped` per file. Defaults are
deliberately portable: `workspace.vcs=none`, `isolation=inplace`, `lock.backend=lockfile`
(serial per code root). Edit `tools/relay/config.json` for your workspace:

| Choice | Recommended when |
|---|---|
| `vcs=git`, `isolation=worktree` | code root is a git repository; per-task branches and worktrees |
| `vcs=none`, `isolation=copy` | no VCS; SHA-256 snapshots and copied workdirs |
| `vcs=repo-multigit` | Linux only, Android-style multi-project `repo` trees |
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

# Reviewer (fresh context): inspect packet + design + diff; PASS or release
# Integrator:
python tools/relay/relay.py merge add-feature/T-01
python tools/relay/relay.py lint
```

`relay merge` is the only operation that ticks `tasks.md`. Executors never tick, never edit planning
documents, and call `relay block <key> --note "<question>"` on ambiguity.

After all tasks merge: extract reusable VERIFIED facts, `openspec archive add-feature`,
`relay prune`, `relay lint`.

## Commands

`init`, `register`, `doctor`, `boot`, `claim`, `release`, `block`, `scope`, `submit`, `board`,
`merge`, `kb push`, `lint`, `digest`, `prune`, `drop`, `bump`. Every command accepts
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

CI (`.github/workflows/ci.yml`) runs the full suite on `ubuntu-latest` and `windows-latest`,
installing the pinned OpenSpec. Windows skips only real `repo` execution (SR-VCS-7 guard is tested;
Linux-only execution is reported as SKIPPED there, never PASSED).

## Tests

```sh
python -m unittest discover -s tools/relay/tests
```

Tests use `tempfile`, `RELAY_HOME` and `RELAY_NOW`; they never write this repository or the real
user home. The OpenSpec integration test is skipped with a reason when the CLI is not installed.

## Verification

Traceability, I-2/X-7 methodology, and the NFR-2 scale benchmark are in
[`docs/verification.md`](docs/verification.md); the temporary end-to-end run (including boot
output for every role) is in [`docs/e2e-transcript.md`](docs/e2e-transcript.md). The scale
benchmark currently fails NFR-2 for `board` and `lint` (see the evidence file).
