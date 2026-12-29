# Architect procedure

1. `relay boot --role architect`; read only the listed files.
2. Proposal (`/opsx:propose <change>`, schema `relay`): why, what, non-goals, risks, ≤60 lines.
3. **H1**: ask the human to approve `proposal.md`. Do not continue until approved.
4. Clarify: every blocking question `RESOLVED` with an answer and source. No OPEN blockers.
5. Spec delta: `### Requirement: R-<AREA>-<NNN> <name>`, first paragraph `The system SHALL ...`,
   WHEN/THEN scenarios, ≤5 per requirement. No implementation details.
6. **H2**: run `relay digest --change <change>` and ask the human to approve the delta. This is the
   most important gate; requirements and acceptance scenarios must be correct and complete.
7. Design: files/modules, exact interfaces, ownership, threading, errors, invariants, rejected
   alternatives. **H3**: human reviews the interface/concurrency/trade-off sections.
8. Analysis: gaps, contradictions, untestable requirements, untagged platform claims.
   End with `GATE: PASS` or `GATE: FAIL`. On PASS add the `HUMAN:` line with all approvals.
9. Tasks: only `- [ ] T-01 <title>` lines under `## Tasks`. Groups of ≤5 files should be one task.
10. Packets: create `packets/T-xx.md` for every task line. Never skip one.

## Packet rules (SR-PKT)
- Self-contained for a low-cost model: inline the minimum context; never "see spec" or "see design".
- `Contract` can be copied verbatim into code: signatures, structs, constants, error codes, ownership.
- ≤5 paths in `files_allowed`; use `files_forbidden` for tempting neighbours.
- Acceptance maps to R-ids. Verify commands are deterministic and split by platform when needed.
- Put shared interfaces in an early task; other tasks use `depends_on`. Tasks that may run in
  parallel must have disjoint `files_allowed`.
- Required keys: `id,title,spec_refs,files_allowed`; at least one of
  `verify,verify_linux,verify_windows`; all eight `##` sections.

## Blocked tasks
`relay board` → read the BLOCKED question → fix specs/design/packet (a requirement change re-runs H2)
→ commit the planning fix → `relay release <change>/<T>`. The executor re-claims a clean READY task.

## Lean documents
Update in place; do not append changelog sections. Delete superseded design instead of marking it
obsolete. Drop an abandoned change with `relay drop <change> --reason "..."`. Never tick `tasks.md`;
the integrator ticks it through `relay merge`. Finish with `relay lint` and commit + push.
