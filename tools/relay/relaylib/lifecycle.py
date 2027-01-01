"""Document registry and lifecycle checks (SR-DOCLC, lint L1/L2, relay scan-docs).

No size limits and no fixed whitelist: projects register their own documents by
class, and SpecRelay checks that superseded/abandoned/wrong design does not stay
in the active document set.
"""
from __future__ import annotations

import datetime as dt
import os
import re
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import unquote

from . import docs, fm, paths
from .config import Config
from .util import now, run_git

LIVING = "living"
CHANGE = "change"
KNOWLEDGE = "knowledge"
REFERENCE = "reference"
ARCHIVED = "archived"
DOC_CLASSES = (LIVING, CHANGE, KNOWLEDGE, REFERENCE, ARCHIVED)
RETIRED_STATUSES = ("superseded", "deprecated")
DEFAULT_LIVING = ("docs/DESIGN.md", "docs/DECISIONS.md", "openspec/specs/*/spec.md")

LINK_RE = re.compile(r"\]\(([^)\s]+)\)")
TICK_RE = re.compile(r"`([^`\n]+)`")
DATE_PREFIX_RE = re.compile(r"^(\d{4}-\d{2}-\d{2})")
LOG_LINE_RE = re.compile(r"^- (\d{4}-\d{2}-\d{2}) ")


@dataclass
class Item:
    level: str  # ERROR | WARN | INFO
    kind: str
    path: str
    message: str
    line: int = 0


def registry(cfg: Config) -> list[tuple[str, str]]:
    """Effective (glob, class) list; first match wins. Archives are matched first."""
    archive_dir = cfg.docs["archive_dir"].strip("/")
    entries: list[tuple[str, str]] = [
        (f"{archive_dir}/*", ARCHIVED),
        ("openspec/changes/archive/*", ARCHIVED),
    ]
    entries.extend((str(item["glob"]), str(item["class"])) for item in cfg.docs["registry"])
    entries.extend((glob, LIVING) for glob in DEFAULT_LIVING)
    entries.append(("openspec/changes/*", CHANGE))
    entries.append(("docs/knowledge/*", KNOWLEDGE))
    return entries


def classify(rel: str, entries: list[tuple[str, str]]) -> str | None:
    for glob, klass in entries:
        if paths.match(rel, glob):
            return klass
    return None


def document_files(pr: Path) -> list[str]:
    """All markdown documents under docs/ and openspec/ (schemas are tool templates)."""
    result: list[str] = []
    for root_name in ("docs", "openspec"):
        root = pr / root_name
        if not root.is_dir():
            continue
        prefix = len(str(pr)) + 1
        for path in root.rglob("*.md"):
            rel = str(path)[prefix:].replace(os.sep, "/")
            if rel.startswith("openspec/schemas/"):
                continue
            result.append(rel)
    return sorted(result)


def _looks_like_doc(value: str, *, spaces: bool = False) -> bool:
    return (
        value.endswith(".md")
        and (spaces or " " not in value)
        and "://" not in value
        and not any(ch in value for ch in "<>{}$*?")
    )


def references(pr: Path, rel: str) -> list[tuple[str, int]]:
    """PR-relative .md paths referenced by a document (links and backticked paths)."""
    source = pr / rel
    found: list[tuple[str, int]] = []
    for index, line in enumerate(docs.read_text(source).splitlines(), start=1):
        for target in LINK_RE.findall(line):
            target = unquote(target.split("#", 1)[0])
            if not _looks_like_doc(target, spaces=True):
                continue
            candidate = (source.parent / target).resolve()
            try:
                resolved = candidate.relative_to(pr.resolve()).as_posix()
            except ValueError:
                continue
            if not candidate.exists() and (pr / target).exists():
                resolved = paths.to_posix(target)
            found.append((resolved, index))
        for fragment in TICK_RE.findall(line):
            value = fragment.strip()
            if _looks_like_doc(value) and value.startswith(("docs/", "openspec/")):
                found.append((paths.to_posix(value), index))
    return found


def _status(pr: Path, rel: str) -> str:
    try:
        return fm.scalar(fm.parse(docs.read_text(pr / rel)), "status").strip().lower()
    except fm.FmError:
        return ""


def _parse_date(value: str) -> dt.date | None:
    try:
        return dt.date.fromisoformat(value[:10])
    except ValueError:
        return None


def _today() -> dt.date:
    return now().date()


def _last_changed(pr: Path, rel: str) -> dt.date | None:
    try:
        data = fm.parse(docs.read_text(pr / rel)) if (pr / rel).is_file() else {}
    except fm.FmError:
        data = {}
    updated = _parse_date(fm.scalar(data, "updated"))
    if updated is not None:
        return updated
    result = run_git(["log", "-1", "--format=%cs", "--", rel], pr, timeout=30)
    if result.returncode == 0 and result.stdout.strip():
        return _parse_date(result.stdout.strip())
    return None


def structural(pr: Path, cfg: Config) -> list[Item]:
    """Checks used by both `relay lint` (L1/L2) and `relay scan-docs`."""
    pr = Path(pr).resolve()
    entries = registry(cfg)
    files = document_files(pr)
    classes = {rel: classify(rel, entries) for rel in files}
    items: list[Item] = []

    for rel, klass in classes.items():
        if klass is None:
            items.append(Item("WARN", "unregistered", rel,
                              "document is not registered in config docs.registry; register it with a class or retire it"))

    for rel, klass in classes.items():
        if klass in (None, ARCHIVED):
            continue
        status = _status(pr, rel)
        if status in RETIRED_STATUSES:
            items.append(Item("ERROR", "marked-retired", rel,
                              f"status: {status} but still in the active document set; run relay retire {rel}"))

    sources = [rel for rel, klass in classes.items() if klass not in (ARCHIVED,) and rel != "docs/DECISIONS.md"]
    if (pr / "AGENTS.md").is_file():
        sources.insert(0, "AGENTS.md")
    referenced: set[str] = set()
    for rel in sources:
        for target, line in references(pr, rel):
            if target == rel:
                continue
            referenced.add(target)
            if not (pr / target).exists():
                items.append(Item("ERROR", "dangling-ref", rel, f"reference to missing document {target}", line))
            elif classify(target, entries) == ARCHIVED:
                items.append(Item("ERROR", "archived-ref", rel,
                                  f"reference to archived document {target}; point to the current document", line))

    for rel, klass in classes.items():
        if klass == LIVING and not any(paths.match(rel, glob) for glob in DEFAULT_LIVING) and rel not in referenced:
            items.append(Item("WARN", "orphan", rel,
                              "living document is not referenced from AGENTS.md or another active document"))

    items.extend(_requirement_refs(pr))
    return items


def _requirement_refs(pr: Path) -> list[Item]:
    removed: dict[str, str] = {}
    modified: dict[str, str] = {}
    changes = docs.active_changes(pr)
    for change in changes:
        for path in docs.change_specs(pr, change).values():
            for req in docs.parse_requirements(docs.read_text(path)):
                section = docs.delta_section(req.section)
                if section == "REMOVED":
                    removed[req.id] = change
                elif section == "MODIFIED":
                    modified[req.id] = change
    items: list[Item] = []
    for change in changes:
        done = {entry.id for entry in docs.read_tasks(pr, change) if entry.done}
        for path in docs.packet_paths(pr, change):
            if not removed and not modified:
                break
            try:
                packet = docs.load_packet(path)
            except fm.FmError:
                continue
            rel = path.relative_to(pr).as_posix()
            if (packet.id or path.stem) in done:
                continue
            for ref in packet.spec_refs:
                if removed.get(ref, change) != change:
                    items.append(Item("ERROR", "removed-req-ref", rel,
                                      f"{ref} is REMOVED by change '{removed[ref]}'; update or drop this packet"))
                elif modified.get(ref, change) != change:
                    items.append(Item("WARN", "modified-req-ref", rel,
                                      f"{ref} is MODIFIED by change '{modified[ref]}'; re-check this packet"))
    return items


def periodic(pr: Path, cfg: Config) -> list[Item]:
    """Time-based candidates for `relay scan-docs` (never fail lint)."""
    pr = Path(pr).resolve()
    entries = registry(cfg)
    today = _today()
    review_days = int(cfg.docs["review_days"])
    keep_days = int(cfg.docs["archive_keep_days"])
    items: list[Item] = []

    if review_days > 0:
        for rel in document_files(pr):
            if classify(rel, entries) != LIVING:
                continue
            changed = _last_changed(pr, rel)
            if changed is not None and (today - changed).days > review_days:
                items.append(Item("INFO", "review-due", rel,
                                  f"not updated for {(today - changed).days} days; confirm it is current "
                                  "(update in place) or relay retire it"))
        from .state import load_claims

        claimed = {claim.change for claim in load_claims(pr).values()}
        for change in docs.active_changes(pr):
            if change in claimed:
                continue
            rel = docs.change_dir(pr, change).relative_to(pr).as_posix()
            changed = _last_changed(pr, rel)
            if changed is not None and (today - changed).days > review_days:
                items.append(Item("INFO", "idle-change", rel,
                                  f"no planning commit for {(today - changed).days} days; finish it or relay drop {change}"))

    if keep_days > 0:
        archive_roots = [cfg.docs["archive_dir"].strip("/"), "openspec/changes/archive"]
        for root_rel in archive_roots:
            root = pr / root_rel
            if not root.is_dir():
                continue
            for child in sorted(root.iterdir()):
                if child.name.startswith("."):
                    continue
                match = DATE_PREFIX_RE.match(child.name)
                when = _parse_date(match.group(1)) if match else None
                if when is not None and (today - when).days > keep_days:
                    rel = child.relative_to(pr).as_posix()
                    items.append(Item("INFO", "archive-expired", rel,
                                      f"archived {(today - when).days} days ago (> {keep_days}); "
                                      f"relay retire {rel} --delete --reason \"expired\""))
        decisions = pr / "docs" / "DECISIONS.md"
        if decisions.is_file():
            section = ""
            for index, line in enumerate(docs.read_text(decisions).splitlines(), start=1):
                if line.startswith("## "):
                    section = line[3:].strip().lower()
                    continue
                match = LOG_LINE_RE.match(line)
                if section in ("dropped", "retired") and match:
                    when = _parse_date(match.group(1))
                    if when is not None and (today - when).days > keep_days:
                        items.append(Item("INFO", "log-expired", "docs/DECISIONS.md",
                                          f"{section} entry older than {keep_days} days can be deleted (git keeps it)",
                                          index))
    return items
