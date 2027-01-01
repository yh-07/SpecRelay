# AGENTS.md — {{PROJECT}} (SpecRelay)

Doc-driven repository built on OpenSpec (https://github.com/Fission-AI/OpenSpec) with schema `relay`.
Every agent follows this file. `CLAUDE.md`, `GEMINI.md` and `.github/copilot-instructions.md` only point here.

## Boot (every new session, context or agent)
Run `relay boot --role <architect|executor|reviewer|integrator>` and read ONLY the files it lists.
`relay` is the shared SpecRelay CLI on PATH. Otherwise run `tools/relay/relay` (Windows:
`tools\relay\relay.cmd`); it uses `$RELAY_TOOL` (the shared `tools/relay` directory).
Multi-project machines add `--project <name>`.

## Workspace
The planning root (PR, this repository) and the code root (CR) are normally the same repository
(PR=CR): planning documents live here. A separate PR is an explicit, exceptional setup; never
assume the current directory is the CR when they differ. Packet paths are relative to the CR.
Do all work in the claim's workdir; do not edit the main checkout while a task is claimed.

## Roles (tiers and models: `tools/relay/models.yaml`)
| role | default tier | does | never |
|---|---|---|---|
| architect | high (+ human) | decide, proposal, spec delta, design, gate, split tasks, review escalations | write production code, do work a low-tier subagent can do |
| executor | low | code and tests for exactly one packet | edit planning docs, widen scope, tick tasks.md, guess |
| explorer / tester | low | read code and summarise with evidence / write and run tests | edit planning docs |
| reviewer | high, fresh context | verify a submission against packet and design | fix code itself |
| integrator | low | `relay merge` submitted tasks, lint, push | edit code, tick tasks by hand |
The high tier delegates: `relay sync-agents` creates low-tier subagents; `relay dispatch` runs a role
or task in a fresh process on its tier. Packets are `tier: low` unless `tier_reason` justifies high.

## Document map (registered in `tools/relay/config.json` `docs.registry`)
- `docs/DESIGN.md` — human, high level, versioned (`relay bump`); written by architect + human.
- `docs/DECISIONS.md` — active decisions and one-line drops.
- `openspec/specs/<cap>/spec.md` — current truth with R-ids; changed only by archive.
- `openspec/changes/<change>/` — proposal (human), clarify, specs/ delta, design, analysis, tasks, packets/.
- `openspec/changes/archive/`, `docs/archive/` — retired material; never read unless asked.
- `docs/knowledge/inbox.md`, `docs/knowledge/cards/` — candidates and VERIFIED facts.
Humans own requirements: H1 approves the proposal, H2 approves the spec delta (most important),
H3 reviews the design. Executors must never be asked to read DESIGN.md or capability specs;
needed facts are inlined in the packet.

## Flow
propose →(H1)→ clarify → specs delta →(H2)→ design →(H3)→ analysis (GATE: PASS) → tasks → packets
→ claim → implement → submit → review → merge → verify → knowledge → archive → prune.

## Human gates
No tasks or packets while H1, H2 or H3 is unsigned. Record approvals in `analysis.md` as
`HUMAN: H1=APPROVED H2=APPROVED H3=APPROVED by <name> <date>`. Use `relay digest --change <change>`
to give the human a compact view of the delta; never maintain a second spec copy.

## Parallel work
One context works on one task. `relay claim` is the lock: if it fails, pick another task or stop.
On a task branch/workdir, never modify planning documents. On ambiguity run
`relay block <change>/<T> --note "<question>"` and stop. Only the integrator runs `relay merge`;
merge is the only operation that ticks `tasks.md`.

## Hard rules
1. One current document per subject; register new ones. Update in place; git is the history.
2. Progress lives only in the change's `tasks.md`; only `relay merge` ticks it.
3. New design, bug-revealed defect or deprecation: write/update the new document AND, in the same
   commit, `relay retire <old> --by <new> --reason "..."` (or `--delete`). Requirements change via an
   OpenSpec delta (MODIFIED/REMOVED). Drop a whole change with `relay drop <change> --reason "..."`.
4. Tag non-obvious facts `[VERIFIED: evidence]`, `[INFERRED]` or `[TODO-VERIFY]`.
5. `relay lint` must pass before ending a session; `relay scan-docs` lists outdated documents.

## Executor card
Read only your packet. Edit only `files_allowed`. Keep `Contract` exact.
Never edit docs or `tasks.md`; never guess. Unsure → `relay block` and stop.
Done = verify commands green → commit `"<change>/<T-id>: <title>"` → `relay submit <change>/<T-id>`.
