# Knowledge procedure

Facts learned during a change are candidates, not truth. Promote only what a future task needs.

## Inbox
Append one line per fact to `docs/knowledge/inbox.md`:
`- [VERIFIED|INFERRED] <fact> — source: <evidence>`
Keep the inbox small; it is not a diary.

## Cards
A card is `docs/knowledge/cards/K-<NNN>.md` with frontmatter:
```
---
id: K-001
status: VERIFIED
source: <commit, test or doc>
---
```
Lint requires `status: VERIFIED` and a non-empty `source`. Put one reusable fact per card.
Delete cards that are wrong or superseded; git keeps the history.

## Extract at archive
1. Scan the change's packets, analysis and review evidence for reusable facts.
2. Inline task-specific details stay in the packet/history; only cross-task facts are promoted.
3. Verify each fact before marking VERIFIED. Uncertain → INFERRED or TODO-VERIFY, never VERIFIED.
4. Remove promoted lines from the inbox (the card is now the source).

## Push
When `tools/relay/config.json` sets `knowledge.backend = "palk"`, run `relay kb push` after
extracting. It expands `{inbox}` and `{cards}` in the configured `push_cmd` and passes the exit
code through. On Windows use a PowerShell-compatible command; on Linux a shell command. If no
command is configured, relay prints the paths to push manually. Never push secrets or customer data.
