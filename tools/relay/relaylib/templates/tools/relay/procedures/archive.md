# Archive procedure

Run only when every task of the change is DONE (ticked by `relay merge`) and no claim remains.

1. `relay lint` and `relay board`; resolve anything open.
2. Knowledge extract: move reusable `[VERIFIED: evidence]` facts to `docs/knowledge/inbox.md`
   (cards later), per `procedures/knowledge.md`.
3. OpenSpec archive the change (`/opsx:archive`). The capability specs become current truth;
   the change directory moves under `openspec/changes/archive/<date>-<change>/`.
4. `relay prune` — archived changes keep only `proposal.md`; merged specs live in `openspec/specs/`.
5. `relay bump patch --note "<change>: archived"` if the archive changed the high-level design.
6. `relay scan-docs`: retire superseded/orphan documents, delete expired archives (`relay retire
   <path> --delete`), confirm or update review-due documents. Also run it on a schedule.
7. `relay lint` must be clean. Commit and push the planning repository.

## Never
- Never archive a change with an unticked task or an active claim.
- Never copy the archived delta into a second document; `openspec/specs/` plus git history is enough.
- Never read archived changes by default in later sessions; `relay digest` is the index.
- Never leave `docs/knowledge/inbox.md` with unprocessed VERIFIED facts after archiving.
