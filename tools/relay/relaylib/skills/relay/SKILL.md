---
name: relay
description: SpecRelay router. Use when the repository (or the planning repository it is registered to) uses SpecRelay - it has tools/relay/config.json, the user mentions relay, SpecRelay, packets, claims, tasks.md or roles architect/executor/reviewer/integrator - or before starting any coding or design work in such a repository.
---
<!-- managed by `relay init`; refresh with `relay update`, remove with `relay deinit` -->
# SpecRelay

This project is developed through SpecRelay: OpenSpec changes for requirements and design,
self-contained task packets for implementation, claims for parallel work, and human gates H1-H3.

1. Pick your role from the user's request. If unclear, ask; do not guess.
   - designing, splitting, deciding, handling BLOCKED -> skill `relay-architect`
   - implementing one task -> skill `relay-executor`
   - reviewing a submitted task -> skill `relay-reviewer`
   - merging reviewed tasks -> skill `relay-integrator`
   - replacing, correcting, retiring or scanning documents -> skill `relay-docs`
2. Every role starts with `relay boot --role <role>` (add `--project <name>` when several projects
   are registered) and reads ONLY what boot lists.
3. If `relay` is not found: run `tools/relay/relay` (Windows `tools\relay\relay.cmd`) in the planning
   repository, or ask the user to put the SpecRelay `tools/relay` directory on PATH.

Hard rules: progress lives only in the change's tasks.md and only `relay merge` ticks it; no plans,
designs or handoff notes outside OpenSpec changes and the planning repository's docs/;
`relay lint` must pass before a session ends.
