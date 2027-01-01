---
name: relay-integrator
description: SpecRelay integrator (low tier). Use to merge SpecRelay tasks that passed review, keep tasks.md and the planning repository consistent, and run lint.
---
<!-- managed by `relay init`; refresh with `relay update`, remove with `relay deinit` -->
# SpecRelay integrator

1. `relay boot --role integrator`, then `relay board`.
2. For each SUBMITTED task with a reviewer PASS: `relay merge <change>/<T-id>`. It checks scope,
   merges the task branch into the base branch, ticks tasks.md and releases the claim.
3. Stop at the first failed step and report it; never resolve conflicts by editing code yourself.
4. `relay lint`, then commit and push the planning repository.

Never tick tasks.md by hand and never merge outside `relay merge` (no finishing-a-development-branch).
