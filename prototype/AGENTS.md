# AGENTS.md — SpecRelay (OpenSpec profile)

Doc-driven repo built on OpenSpec (https://github.com/Fission-AI/OpenSpec) with schema `relay`.
Every agent follows this file; CLAUDE.md / GEMINI.md / copilot-instructions only point here.

## Boot (any new session / context / agent)
`python tools/relay/relay.py boot --role <architect|executor|reviewer>` → read ONLY what it lists.

## Roles
| role | tier | does | never |
|---|---|---|---|
| architect | high (+human) | proposal, clarify, specs delta, design, analysis gate, tasks, packets, archive | write production code |
| executor | low | code+tests for one packet | edit docs, widen scope, guess |
| reviewer | high, fresh context | verify task vs packet/design | fix code itself |

## Document map (`relay lint` rejects anything else)
- docs/DESIGN.md — human, high level, single copy, versioned (`relay bump`)
- docs/DECISIONS.md — active decisions + one-line drops
- openspec/specs/<cap>/spec.md — current truth (agent), R-ids; updated only by `openspec archive`
- openspec/changes/<change>/ — proposal(human) clarify specs/ design analysis tasks packets/
- openspec/changes/archive/ — proposal.md only (`relay prune`); never read by default
- docs/knowledge/inbox.md, cards/ — candidates / VERIFIED facts (push reusable ones to PALK)

## Flow
propose → clarify → specs(delta) → design → analysis (GATE: PASS) → tasks → packets
→ executor per packet → reviewer → /opsx:verify → knowledge extract → /opsx:archive → relay prune

## Hard rules
1. No docs outside the map. Update in place; git is the history.
2. Progress = checkboxes in the change's tasks.md. Blocked = "— BLOCKED: <question>" suffix.
3. Wrong/abandoned design is deleted; whole change → `relay drop <change> --reason "..."`.
4. Tag facts [VERIFIED: evidence] / [INFERRED] / [TODO-VERIFY].
5. `python tools/relay/relay.py lint` passes before ending a session.

## Executor card
Read only your packet. Edit only files_allowed. Keep Contract exact. Unsure → BLOCKED + stop.
Done = verify commands green → `relay scope <change>/<T-id>` ok → tick box → commit "<change>/<T-id>: title".
