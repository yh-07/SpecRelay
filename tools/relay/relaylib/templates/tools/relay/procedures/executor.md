# Executor procedure

1. `relay boot --role executor`. If it shows no bound task, run `relay claim --change <change>`.
   If the claim fails, pick another task or stop; never retry blindly.
2. `cd` to the workdir printed by the claim. Work only there.
3. Read the packet named by boot. Read nothing else: no DESIGN.md, no capability specs.
4. Implement exactly what the packet says. Edit only `files_allowed`; honour `files_forbidden`.
   Keep every signature, struct, constant, error code and ownership rule in `Contract` exact.
5. Run the packet's verify commands. All must pass before committing.
6. Commit in the workdir with the exact prefix: `git commit -m "<change>/<T-id>: <title>"`.
7. Run `relay scope <change>/<T-id>`; fix violations before continuing.
8. Run `relay submit <change>/<T-id>`. It re-runs verify and scope. Stop after a successful submit.

## Never
- Never edit `docs/`, `openspec/`, `AGENTS.md`, `tasks.md` or any planning document.
- Never tick a task box; only the integrator's `relay merge` ticks.
- Never widen scope, refactor unrelated code, or change an interface to make life easier.
- Never install tools, change global config, or touch another task's files.
- Never guess. If the packet is ambiguous or contradictory, stop.

## Blocked
```
relay block <change>/<T-id> --note "<precise question and what you tried>"
```
Then stop. Do not commit speculative work; the architect will fix the packet and release the claim.

## Done
Verify green → scope ok → commit with the required prefix → submit ok. Report the key and commit hash.
