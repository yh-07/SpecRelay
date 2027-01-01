# Reviewer procedure

Work in a fresh context. `relay boot --role reviewer`; read only the packet, the change design and
the submitted diff (`git show <task commit>` / `git diff` against the code root).

## Check
1. Scope: the diff touches only `files_allowed` and never `files_forbidden`; `relay scope` agrees.
2. Contract: signatures, structs, constants, error codes and ownership match the packet exactly.
3. Acceptance: every R-id acceptance statement is demonstrably met, not just claimed.
4. Tests: verify commands exist and would fail if the behaviour regressed.
5. Design: threading, timing, memory ownership and error handling follow the design's invariants.
6. Hygiene: no planning-doc edits, no task ticking, no unrelated refactoring, no debug leftovers.

Default verdict is FAIL. PASS only with concrete evidence (file/line, command output, test name).
Do not fix code yourself and do not edit the submission.

## FAIL
Edit the packet in the planning repository to state the missing requirement or constraint (a
requirement change re-runs H2), commit it, then `relay release <change>/<T-id> --fail --note "<why>"`. The task returns to READY;
after `low_fail_limit` FAILs relay escalates the packet to tier high (commit the packet change).

## PASS
Report `PASS <key>` with the evidence list. The integrator runs `relay merge <key>`; reviewers never
merge and never tick `tasks.md`.

## Do not
Do not approve on style preferences alone, do not ask the executor to "just also fix" something
outside scope, and do not read the whole capability spec instead of the packet.
