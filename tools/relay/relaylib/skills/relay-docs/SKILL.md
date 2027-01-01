---
name: relay-docs
description: SpecRelay document lifecycle. Use when a new design replaces an old one, a bug shows a design was wrong, something is deprecated or abandoned, or to scan for outdated planning documents.
---
<!-- managed by `relay init`; refresh with `relay update`, remove with `relay deinit` -->
# SpecRelay document lifecycle

One current document per subject. In the same commit as the new or updated document:

- Replaced: `relay retire <old> --by <new> --reason "<why>" --rewrite-refs` (archives the old one).
- Wrong or worthless: `relay retire <old> --reason "<why, bug id>" --delete`.
- Archived change proven wrong: `relay retire openspec/changes/archive/<dir> --delete --reason "..."`.
- Whole change abandoned: `relay drop <change> --reason "..."`.
- Requirements are never retired directly: open a change with a MODIFIED/REMOVED delta.
- High-level design changed: `relay bump minor|patch --note "<delta>"`.

Then `relay lint` (L2 reports dangling or archived references and packets that use removed
requirements). Periodically, and when archiving a change, run `relay scan-docs` and handle every
candidate: retire superseded/orphan documents, delete expired archives, confirm review-due documents.
