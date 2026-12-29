# End-to-end verification transcript

Date: 2026-12-29. Windows 11, Python 3.13.14, git 2.50.0.windows.2, pwsh 7.7.1,
OpenSpec 2.5.0. Fresh temporary planning and code repositories under the system temp
directory; `RELAY_HOME`, `HOME` and `USERPROFILE` pointed at the temporary tree.
The transcript is verbatim CLI output from one run (`transcript.txt` of that run). It
includes the complete boot output for architect, reviewer, integrator, executor unbound,
and executor bound (after `claim`).

Linux verification: the full suite was also run under WSL Ubuntu (Python 3.12.3,
git 2.43.0): `Ran 146 tests ... OK (skipped=3)`. The skips were the Windows-only repo
guard and the two OpenSpec tests (the inherited Windows `openspec` shim had no Linux
`node`). The repo-multigit Linux execution tests passed. GitHub Actions installs Node
and OpenSpec and runs the suite on both platforms.

```text
$ relay init --project demo
created  .gitattributes
created  .github/copilot-instructions.md
created  AGENTS.md
created  CLAUDE.md
created  docs/DECISIONS.md
created  docs/DESIGN.md
created  docs/knowledge/cards/.gitkeep
created  docs/knowledge/inbox.md
created  GEMINI.md
created  openspec/changes/archive/.gitkeep
created  openspec/config.yaml
created  openspec/schemas/relay/schema.yaml
created  openspec/schemas/relay/templates/analysis.md
created  openspec/schemas/relay/templates/clarify.md
created  openspec/schemas/relay/templates/design.md
created  openspec/schemas/relay/templates/packet.md
created  openspec/schemas/relay/templates/proposal.md
created  openspec/schemas/relay/templates/spec.md
created  openspec/schemas/relay/templates/tasks.md
created  openspec/specs/.gitkeep
created  tools/relay/procedures/architect.md
created  tools/relay/procedures/archive.md
created  tools/relay/procedures/executor.md
created  tools/relay/procedures/integrator.md
created  tools/relay/procedures/knowledge.md
created  tools/relay/procedures/reviewer.md
created  tools/relay/relay
created  tools/relay/relay.cmd
created  tools/relay/relay.ps1
created  tools/relay/config.json
next: run `openspec init --tools <tools>` and edit tools/relay/config.json

$ relay register demo --planning-root ... --code-root ... --worktree-base ...
registered demo -> C:\Users\hangyao\AppData\Local\Temp\specrelay-e2e-run-6\planning

$ openspec new change add-demo --schema relay
Created change 'add-demo' at openspec\changes\add-demo/
Schema: relay
Next: openspec status --change add-demo

$ relay lint
lint: 0 error(s), 0 warning(s)

$ relay digest --change add-demo
add-demo delta: ADDED 2 · MODIFIED 0 · REMOVED 0
  + R-DEM-001  The system SHALL store the label A in src/a.txt.
  + R-DEM-002  The system SHALL store the label B in src/b.txt.

$ relay boot --role architect
# SpecRelay BOOT role=architect tier=high
PLANNING_ROOT=C:\Users\hangyao\AppData\Local\Temp\specrelay-e2e-run-6\planning CODE_ROOT=C:\Users\hangyao\AppData\Local\Temp\specrelay-e2e-run-6\code (vcs=git, os=windows, host=QCOM-o71kSTJl7x)
DESIGN v0.1.0 | active changes: add-demo
READY 2 | CLAIMED 0 | BLOCKED 0 | SUBMITTED 0 | AWAITING-HUMAN 0
BLOCKERS: none
READ ONLY: AGENTS.md; tools/relay/procedures/architect.md; docs/DESIGN.md; openspec/specs/ (only capabilities touched); <change>/ (proposal, clarify, design, analysis); <change>/packets/T-xx.md
RULES: Run human gates H1 (proposal), H2 (spec delta), H3 (design); record HUMAN: in analysis.md.; Use the OpenSpec flow; write packets only after GATE: PASS.; Never tick tasks.md; integrator ticks via relay merge.; Delete wrong/abandoned design; relay drop <change> --reason for whole changes.
WHEN DONE: relay digest --change <change>; relay lint; commit and push

$ relay boot --role reviewer
# SpecRelay BOOT role=reviewer tier=high
PLANNING_ROOT=C:\Users\hangyao\AppData\Local\Temp\specrelay-e2e-run-6\planning CODE_ROOT=C:\Users\hangyao\AppData\Local\Temp\specrelay-e2e-run-6\code (vcs=git, os=windows, host=QCOM-o71kSTJl7x)
DESIGN v0.1.0 | active changes: add-demo
READY 2 | CLAIMED 0 | BLOCKED 0 | SUBMITTED 0 | AWAITING-HUMAN 0
READ ONLY: tools/relay/procedures/reviewer.md; <change>/packets/T-xx.md; <change>/design.md; git show <task commit>
RULES: Default FAIL; pass only with evidence.; Do not edit code; change the packet in the planning repo and relay release <key>.
WHEN DONE: relay release <change>/<T-id> (on FAIL); relay merge <change>/<T-id> (integrator, on PASS)

$ relay boot --role integrator
# SpecRelay BOOT role=integrator tier=high
PLANNING_ROOT=C:\Users\hangyao\AppData\Local\Temp\specrelay-e2e-run-6\planning CODE_ROOT=C:\Users\hangyao\AppData\Local\Temp\specrelay-e2e-run-6\code (vcs=git, os=windows, host=QCOM-o71kSTJl7x)
DESIGN v0.1.0 | active changes: add-demo
READY 2 | CLAIMED 0 | BLOCKED 0 | SUBMITTED 0 | AWAITING-HUMAN 0
BLOCKERS: none
READ ONLY: tools/relay/procedures/integrator.md; relay board; <change>/packets/T-xx.md; git log --oneline
RULES: Merge only SUBMITTED tasks; relay merge performs scope + integrate + tick.; Never edit code; stop on any failed merge step.
WHEN DONE: relay lint; push the planning repo

$ relay boot --role executor
# SpecRelay BOOT role=executor tier=low
PLANNING_ROOT=C:\Users\hangyao\AppData\Local\Temp\specrelay-e2e-run-6\planning CODE_ROOT=C:\Users\hangyao\AppData\Local\Temp\specrelay-e2e-run-6\code (vcs=git, os=windows, host=QCOM-o71kSTJl7x)
DESIGN v0.1.0 | active changes: add-demo
[executor, unbound] NO TASK BOUND -> run 'relay claim' (ready here: 2)
READ ONLY: AGENTS.md section 'Executor card'; tools/relay/procedures/executor.md; <change>/packets/T-xx.md (nothing else)
RULES: Implement exactly the packet; edit only files_allowed; keep Contract exact.; Never tick tasks.md; integrator ticks via relay merge.; Ambiguity -> relay block <key> --note "<question>" and stop.
WHEN DONE: run packet verify commands; commit "<key>: <title>"; relay submit <change>/<T-id>

$ RELAY_AGENT=exec-1 relay claim --change add-demo --json
{"relay_output": 1, "role": "executor", "tier": "low", "planning_root": "C:\\Users\\hangyao\\AppData\\Local\\Temp\\specrelay-e2e-run-6\\planning", "code_root": "C:\\Users\\hangyao\\AppData\\Local\\Temp\\specrelay-e2e-run-6\\code", "vcs": "git", "isolation": "worktree", "os": "windows", "host": "QCOM-o71kSTJl7x", "design_version": "0.1.0", "active_changes": ["add-demo"], "count": {"READY": 1, "PENDING": 0, "CLAIMED": 1, "BLOCKED": 0, "SUBMITTED": 0, "DONE": 0, "STALE": 0}, "ready_here": 1, "awaiting_human": [], "binding": "add-demo/T-01", "blockers": [], "read": ["AGENTS.md section 'Executor card'", "tools/relay/procedures/executor.md", "openspec/changes/add-demo/packets/T-01.md (nothing else)"], "rules": ["Implement exactly the packet; edit only files_allowed; keep Contract exact.", "Never tick tasks.md; integrator ticks via relay merge.", "Ambiguity -> relay block <key> --note \"<question>\" and stop."], "on_done": ["run packet verify commands", "commit \"<key>: <title>\"", "relay submit add-demo/T-01"], "states": [{"key": "add-demo/T-01", "status": "CLAIMED", "reason": "", "host": "QCOM-o71kSTJl7x", "os": "windows", "agent": "exec-1", "workdir": "C:\\Users\\hangyao\\AppData\\Local\\Temp\\specrelay-e2e-run-6\\wt\\add-demo-T-01", "depends_on": [], "os_list": []}, {"key": "add-demo/T-02", "status": "READY", "reason": "", "host": "", "os": "", "agent": "", "workdir": "", "depends_on": [], "os_list": []}], "key": "add-demo/T-01", "workdir": "C:\\Users\\hangyao\\AppData\\Local\\Temp\\specrelay-e2e-run-6\\wt\\add-demo-T-01", "branch": "task/add-demo/T-01"}

$ RELAY_AGENT=exec-2 relay claim --change add-demo --json
{"relay_output": 1, "role": "executor", "tier": "low", "planning_root": "C:\\Users\\hangyao\\AppData\\Local\\Temp\\specrelay-e2e-run-6\\planning", "code_root": "C:\\Users\\hangyao\\AppData\\Local\\Temp\\specrelay-e2e-run-6\\code", "vcs": "git", "isolation": "worktree", "os": "windows", "host": "QCOM-o71kSTJl7x", "design_version": "0.1.0", "active_changes": ["add-demo"], "count": {"READY": 0, "PENDING": 0, "CLAIMED": 2, "BLOCKED": 0, "SUBMITTED": 0, "DONE": 0, "STALE": 0}, "ready_here": 0, "awaiting_human": [], "binding": "add-demo/T-02", "blockers": [], "read": ["AGENTS.md section 'Executor card'", "tools/relay/procedures/executor.md", "openspec/changes/add-demo/packets/T-02.md (nothing else)"], "rules": ["Implement exactly the packet; edit only files_allowed; keep Contract exact.", "Never tick tasks.md; integrator ticks via relay merge.", "Ambiguity -> relay block <key> --note \"<question>\" and stop."], "on_done": ["run packet verify commands", "commit \"<key>: <title>\"", "relay submit add-demo/T-02"], "states": [{"key": "add-demo/T-01", "status": "CLAIMED", "reason": "", "host": "QCOM-o71kSTJl7x", "os": "windows", "agent": "exec-1", "workdir": "C:\\Users\\hangyao\\AppData\\Local\\Temp\\specrelay-e2e-run-6\\wt\\add-demo-T-01", "depends_on": [], "os_list": []}, {"key": "add-demo/T-02", "status": "CLAIMED", "reason": "", "host": "QCOM-o71kSTJl7x", "os": "windows", "agent": "exec-2", "workdir": "C:\\Users\\hangyao\\AppData\\Local\\Temp\\specrelay-e2e-run-6\\wt\\add-demo-T-02", "depends_on": [], "os_list": []}], "key": "add-demo/T-02", "workdir": "C:\\Users\\hangyao\\AppData\\Local\\Temp\\specrelay-e2e-run-6\\wt\\add-demo-T-02", "branch": "task/add-demo/T-02"}

$ cd ../wt/add-demo-T-01   # RELAY_AGENT=exec-1
$ relay boot --role executor --project demo
# SpecRelay BOOT role=executor tier=low
PLANNING_ROOT=C:\Users\hangyao\AppData\Local\Temp\specrelay-e2e-run-6\planning CODE_ROOT=C:\Users\hangyao\AppData\Local\Temp\specrelay-e2e-run-6\code (vcs=git, os=windows, host=QCOM-o71kSTJl7x)
DESIGN v0.1.0 | active changes: add-demo
[executor, bound] TASK=add-demo/T-01 "Add label A" status=CLAIMED WORKDIR=C:\Users\hangyao\AppData\Local\Temp\specrelay-e2e-run-6\wt\add-demo-T-01
READ ONLY: AGENTS.md section 'Executor card'; tools/relay/procedures/executor.md; openspec/changes/add-demo/packets/T-01.md (nothing else)
RULES: Implement exactly the packet; edit only files_allowed; keep Contract exact.; Never tick tasks.md; integrator ticks via relay merge.; Ambiguity -> relay block <key> --note "<question>" and stop.
WHEN DONE: run packet verify commands; commit "<key>: <title>"; relay submit add-demo/T-01

$ relay board
KEY | STATUS | HOST/OS | AGENT | WORKDIR | BLOCKED | DEPENDS | OS-LIMIT
add-demo/T-01 | CLAIMED | QCOM-o71kSTJl7x/windows | exec-1 | C:\Users\hangyao\AppData\Local\Temp\specrelay-e2e-run-6\wt\add-demo-T-01 | - | - | -
add-demo/T-02 | CLAIMED | QCOM-o71kSTJl7x/windows | exec-2 | C:\Users\hangyao\AppData\Local\Temp\specrelay-e2e-run-6\wt\add-demo-T-02 | - | - | -
AWAITING-HUMAN: (none)

$ relay submit add-demo/T-01
submitted add-demo/T-01 at 2026-12-29T15:55:53+08:00

$ relay submit add-demo/T-02
submitted add-demo/T-02 at 2026-12-29T15:55:54+08:00

$ relay merge add-demo/T-01
merged add-demo/T-01
- preconditions
- scope
- integrate
- tasks.md ticked and committed
- claim released
- workdir cleaned

$ relay merge add-demo/T-02
merged add-demo/T-02
- preconditions
- scope
- integrate
- tasks.md ticked and committed
- claim released
- workdir cleaned

$ cat ../code/src/a.txt ../code/src/b.txt
A
B

$ cat openspec/changes/add-demo/tasks.md
# Tasks

- [x] T-01 Add label A
- [x] T-02 Add label B

$ openspec validate add-demo
Change 'add-demo' is valid

$ openspec archive add-demo -y

Proposal warnings in proposal.md (non-blocking):
  ⚠ Change must have a Why section. Missing required sections. Expected headers: "## Why" and "## What Changes". Ensure deltas are documented in specs/ using delta headers.
Task status: ✓ Complete

Specs to update:
  demo: create
Applying changes to openspec/specs/demo/spec.md:
  + 2 added
Totals: + 2, ~ 0, - 0, → 0
Specs updated successfully.
Change 'add-demo' archived as '2026-12-29-add-demo'.

$ relay lint (archived)
WARN  L14 openspec/changes/archive/2026-12-29-add-demo/.openspec.yaml only proposal.md should remain in an archived change; run relay prune
WARN  L14 openspec/changes/archive/2026-12-29-add-demo/analysis.md only proposal.md should remain in an archived change; run relay prune
WARN  L14 openspec/changes/archive/2026-12-29-add-demo/clarify.md only proposal.md should remain in an archived change; run relay prune
WARN  L14 openspec/changes/archive/2026-12-29-add-demo/design.md only proposal.md should remain in an archived change; run relay prune
WARN  L14 openspec/changes/archive/2026-12-29-add-demo/packets/T-01.md only proposal.md should remain in an archived change; run relay prune
WARN  L14 openspec/changes/archive/2026-12-29-add-demo/packets/T-02.md only proposal.md should remain in an archived change; run relay prune
WARN  L14 openspec/changes/archive/2026-12-29-add-demo/specs/demo/spec.md only proposal.md should remain in an archived change; run relay prune
WARN  L14 openspec/changes/archive/2026-12-29-add-demo/tasks.md only proposal.md should remain in an archived change; run relay prune
lint: 0 error(s), 8 warning(s)

$ relay prune
pruned 11 entries

$ relay lint
lint: 0 error(s), 0 warning(s)

$ relay doctor
OK   python: 3.13.14 (>=3.10)
OK   git: git version 2.50.0.windows.2 (>=2.25)
OK   openspec: 2.5.0 (pinned 2.5.0)
OK   openspec-schema: Schema: relay
Source: project
Path: C:\Users\hangyao\AppData\Local\Temp\specrelay-e2e-run-6\planning\openspec\schemas\relay
N/A  repo: vcs=git
OK   pwsh: 7
OK   code-root: C:\Users\hangyao\AppData\Local\Temp\specrelay-e2e-run-6\code (reachable)
OK   lock-backend: lockfile backend on a local path
OK   core.autocrlf: false
N/A  core.longpaths: unset (enable with: git config core.longpaths true)
OK   console-encoding: utf-8
doctor: 0 failure(s), 11 check(s)
```
