"""relay retire <path> --reason "<text>" [--by <new>] [--delete] [--rewrite-refs] (SR-RETIRE).

Removes superseded, deprecated or wrong documents from the active set: either moves
them to docs.archive_dir (marked status: superseded|deprecated) or deletes them, and
logs one line under '## Retired' in docs/DECISIONS.md. Requirements are never
retired here: they change through an OpenSpec delta (MODIFIED/REMOVED).
"""
from __future__ import annotations

import json
import os
import shutil
from pathlib import Path

from .. import docs, fm, lifecycle
from ..util import RelayError, atomic_write, today
from .common import load_project
from .drop import append_log

PROTECTED = {
    "AGENTS.md": "AGENTS.md is the protocol; edit it in place",
    "CLAUDE.md": "pointer file; edit in place",
    "GEMINI.md": "pointer file; edit in place",
    "docs/DESIGN.md": "update docs/DESIGN.md in place and relay bump",
    "docs/DECISIONS.md": "edit docs/DECISIONS.md in place",
}
PROTECTED_PREFIXES = {
    "tools/": "tool files are not documents",
    "claims/": "use relay release",
    "snapshots/": "managed by relay",
    "openspec/schemas/": "schema templates are tool files",
    "openspec/specs/": "requirements change through an OpenSpec delta (MODIFIED/REMOVED) and archive",
    ".git/": "not a document",
}


def _resolve(pr: Path, raw: str) -> str:
    candidate = Path(raw)
    for path in ([candidate] if candidate.is_absolute() else [pr / candidate, Path.cwd() / candidate]):
        if path.exists():
            try:
                return path.resolve().relative_to(pr).as_posix()
            except ValueError:
                raise RelayError(2, f"{raw} is outside the planning root {pr}") from None
    raise RelayError(2, f"no such document: {raw}")


def _check_target(rel: str, archive_dir: str, delete: bool) -> None:
    if rel in PROTECTED:
        raise RelayError(2, f"cannot retire {rel}: {PROTECTED[rel]}")
    for prefix, why in PROTECTED_PREFIXES.items():
        if rel.startswith(prefix) or rel + "/" == prefix:
            raise RelayError(2, f"cannot retire {rel}: {why}")
    archived = rel.startswith("openspec/changes/archive/") or rel.startswith(archive_dir + "/")
    if rel.startswith("openspec/changes/") and not archived:
        raise RelayError(
            2,
            f"cannot retire {rel}: active change documents are edited in place; "
            "abandon the whole change with relay drop <change> --reason",
        )
    if archived and not delete:
        raise RelayError(2, f"{rel} is already archived; use --delete to remove it")


def _archive_name(pr: Path, rel: str, archive_dir: str) -> str:
    flat = rel[len("docs/"):] if rel.startswith("docs/") else rel
    base = f"{today()}-{flat.replace('/', '__')}"
    stem, dot, ext = base.rpartition(".") if "." in base and not (pr / rel).is_dir() else (base, "", "")
    name = base
    counter = 2
    while (pr / archive_dir / name).exists():
        name = f"{stem}-{counter}{dot}{ext}" if dot else f"{base}-{counter}"
        counter += 1
    return f"{archive_dir}/{name}"


def _referrers(pr: Path, cfg, rel: str) -> list[tuple[str, int]]:
    entries = lifecycle.registry(cfg)
    sources = [doc for doc in lifecycle.document_files(pr)
               if lifecycle.classify(doc, entries) != lifecycle.ARCHIVED and doc != "docs/DECISIONS.md"]
    if (pr / "AGENTS.md").is_file():
        sources.insert(0, "AGENTS.md")
    hits: list[tuple[str, int]] = []
    for source in sources:
        if source == rel:
            continue
        for target, line in lifecycle.references(pr, source):
            if target == rel or target.startswith(rel + "/"):
                hits.append((source, line))
    return hits


def run(args) -> int:
    project, cfg, _ws = load_project(args)
    pr = project.planning_root.resolve()
    archive_dir = cfg.docs["archive_dir"].strip("/")
    rel = _resolve(pr, args.path)
    _check_target(rel, archive_dir, bool(args.delete))
    reason = args.reason.strip()
    if not reason:
        raise RelayError(2, "--reason must not be empty")

    new_rel = ""
    if args.by:
        new_rel = _resolve(pr, args.by)
        if new_rel == rel:
            raise RelayError(2, "--by must name a different document")
        if lifecycle.classify(new_rel, lifecycle.registry(cfg)) == lifecycle.ARCHIVED:
            raise RelayError(2, f"--by {new_rel} is archived; point to the current document")
    if args.rewrite_refs and not new_rel:
        raise RelayError(2, "--rewrite-refs needs --by <new document>")

    referrers = _referrers(pr, cfg, rel)
    rewritten: list[str] = []
    if args.rewrite_refs:
        for source in sorted({source for source, _ in referrers}):
            path = pr / source
            text = docs.read_text(path)
            updated = text.replace(rel, new_rel)
            if updated != text:
                atomic_write(path, updated)
                rewritten.append(source)
        referrers = _referrers(pr, cfg, rel)

    source_path = pr / rel
    if args.delete:
        if source_path.is_dir():
            shutil.rmtree(source_path)
        else:
            source_path.unlink()
        destination = "deleted"
    else:
        destination = _archive_name(pr, rel, archive_dir)
        target = pr / destination
        target.parent.mkdir(parents=True, exist_ok=True)
        if source_path.is_file() and rel.endswith(".md"):
            status = "superseded" if new_rel else "deprecated"
            updates = {"status": status, "retired": today(), "retired_reason": reason}
            if new_rel:
                updates["superseded_by"] = new_rel
            try:
                text = fm.set_scalars(docs.read_text(source_path), updates)
            except fm.FmError as exc:
                raise RelayError(1, f"{rel}: cannot mark frontmatter ({exc}); fix it or use --delete") from None
            atomic_write(target, text)
            source_path.unlink()
        elif source_path.is_file():
            os.replace(source_path, target)
        else:
            shutil.move(str(source_path), str(target))

    arrow = new_rel or "(none)"
    line = f"- {today()} RETIRED {rel} -> {arrow} [{destination}]: {reason}"
    append_log(pr, "Retired", line)

    if getattr(args, "json", False):
        print(json.dumps({
            "relay_output": 1, "retired": rel, "by": new_rel, "destination": destination,
            "decision": line, "rewritten": rewritten,
            "references": [{"path": source, "line": number} for source, number in referrers],
        }, ensure_ascii=False))
    else:
        print(f"retired {rel} -> {destination}" + (f" (superseded by {new_rel})" if new_rel else ""))
        for source in rewritten:
            print(f"rewrote references in {source}")
        if referrers:
            print("fix these references (relay lint reports them as L2 errors):")
            for source, number in referrers:
                print(f"- {source}:{number}")
        print("next: relay lint, then commit the new and retired documents together")
    return 0
