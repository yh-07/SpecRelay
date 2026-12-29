# Integrator procedure

1. `relay boot --role integrator`; read the board and recent history.
2. `relay board` — merge only tasks in SUBMITTED state. Never merge READY, CLAIMED or BLOCKED work.
3. Review that the task has a reviewer PASS for this submission. A stale PASS does not count.
4. Run `relay merge <change>/<T-id>` from the planning root on its main branch. It performs:
   scope recheck → integrate (merge/copy) → tick `tasks.md` → release claim → clean workdir → push.
5. If any step fails, STOP. Read the `completed:` line and the error. Do not hand-edit state or
   retry a partially completed merge without understanding what remains.
6. `relay lint` must be clean after merging. Push the planning repo if the merge did not.
7. When all tasks of a change are DONE, hand off to archive; do not archive mid-change.

## Hard rules
- `relay merge` is the ONLY operation that ticks `tasks.md`. Never edit checkboxes by hand.
- Never edit code, packets or specs during integration.
- Never merge a task whose claim is missing `submitted_at`.
- Never force a dirty planning root or dirty code root clean; report it to the architect.
- If the planning root is a linked worktree, relay resolves the main worktree; still run all
  planning git operations through relay, never on a task worktree copy.
