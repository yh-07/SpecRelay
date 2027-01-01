---
name: relay-executor
description: SpecRelay executor (low tier). Use to implement exactly one SpecRelay task packet - claim it, code and test inside files_allowed, commit and submit. Use when asked to work on a task, a packet, a key like <change>/T-01, or "relay claim".
---
<!-- managed by `relay init`; refresh with `relay update`, remove with `relay deinit` -->
# SpecRelay executor

1. `relay boot --role executor`. No task bound -> `relay claim` (optionally `--change c --task T`).
   Claim fails -> pick another task or stop; never retry blindly.
2. Work only in the workdir the claim prints. Read only your packet.
3. Edit only `files_allowed`, never `files_forbidden`. Keep the packet's Contract exact.
4. Ambiguity or missing information -> `relay block <change>/<T-id> --note "<question>"` and stop.
5. Run the packet's verify commands, commit `"<change>/<T-id>: <title>"`, then
   `relay submit <change>/<T-id>`. Report the result in <=10 lines.

Never edit planning documents, never tick tasks.md, never merge, never create your own branches.

If Superpowers skills are installed: use test-driven-development, systematic-debugging and
verification-before-completion inside the packet scope only. Do not use brainstorming, writing-plans,
using-git-worktrees or finishing-a-development-branch here.
