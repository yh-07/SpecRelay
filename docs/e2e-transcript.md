# End-to-end verification transcript

Date: 2026-12-29. Windows 11, Python 3.13.14, git 2.50.0.windows.2, pwsh 7.7.1,
OpenSpec 2.5.0. Temporary planning and code repositories under the system temp directory;
`RELAY_HOME`, `HOME` and `USERPROFILE` pointed at the temporary tree.

```text
$ relay init --project demo
created  tools/relay/config.json
next: run `openspec init --tools <tools>` and edit tools/relay/config.json

$ openspec new change add-demo --schema relay
Created change 'add-demo'
Schema: relay

# proposal (H1), clarify, spec delta (H2), design (H3), analysis GATE: PASS + HUMAN line,
# tasks.md and two packets were written; lint before execution:
$ relay lint
lint: 0 error(s), 0 warning(s)

$ relay digest --change add-demo
add-demo delta: ADDED 2 · MODIFIED 0 · REMOVED 0
  + R-DEM-001  The system SHALL store the label A in src/a.txt.
  + R-DEM-002  The system SHALL store the label B in src/b.txt.

$ RELAY_AGENT=exec-1 relay claim --change add-demo --json
# binding add-demo/T-01, workdir .../wt/add-demo-T-01
$ RELAY_AGENT=exec-2 relay claim --change add-demo --json
# binding add-demo/T-02, workdir .../wt/add-demo-T-02

$ relay board
add-demo/T-01 | CLAIMED | .../windows | exec-1 | .../wt/add-demo-T-01 | - | - | -
add-demo/T-02 | CLAIMED | .../windows | exec-2 | .../wt/add-demo-T-02 | - | - | -

# each executor edited only its packet file and committed:
#   add-demo/T-01: Add label A
#   add-demo/T-02: Add label B
$ relay submit add-demo/T-01
submitted add-demo/T-01 at 2026-12-29T14:51:12+08:00
$ relay submit add-demo/T-02
submitted add-demo/T-02 at 2026-12-29T14:51:13+08:00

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
- [x] T-01 Add label A
- [x] T-02 Add label B

$ openspec validate add-demo
Change 'add-demo' is valid
$ openspec archive add-demo -y
Change 'add-demo' archived as '2026-12-29-add-demo'.
  + 2 added

$ relay lint                 # before prune: 0 errors, 8 L14 warnings
$ relay prune
pruned 11 entries
$ relay lint
lint: 0 error(s), 0 warning(s)

$ relay doctor
OK   openspec: 2.5.0 (pinned 2.5.0)
OK   openspec-schema: Schema: relay (project)
doctor: 0 failure(s), 11 check(s)
```

Linux verification: the full suite was also run under WSL Ubuntu (Python 3.12.3, git 2.43.0):
`Ran 146 tests ... OK (skipped=3)`. The skips were the Windows-only repo guard and the two
OpenSpec tests (the inherited Windows `openspec` shim had no Linux `node`). The repo-multigit
Linux execution tests passed. CI installs Node and OpenSpec and runs the suite on both platforms.
