"""Document parsing shared by lint, digest and state (SR-FMT-2/3/4, SR-DIGEST)."""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from . import fm

CHANGE_DOCS = ("proposal", "clarify", "design", "analysis", "tasks")
TASK_RE = re.compile(r"^- \[( |x)\] (T-\d{2,3}) (.+)$")
REQUIREMENT_RE = re.compile(r"^###\s+Requirement:\s*(R-[A-Z0-9]+-\d{3})\b(.*)$")
SCENARIO_RE = re.compile(r"^####\s+Scenario:")
HUMAN_RE = re.compile(r"^HUMAN:\s*(.*)$")
GATE_PASS_RE = re.compile(r"^GATE:\s*PASS\s*$")
SECTION_RE = re.compile(r"^##\s+(.+?)\s*$")
HUMAN_STATUS_RE = re.compile(r"(H[123])=([A-Z-]+)")
TASK_ID_RE = re.compile(r"^T-\d{2,3}$")
KEY_RE = re.compile(r"^([^/]+)/(T-\d{2,3})$")
DELTA_SECTIONS = ("ADDED", "MODIFIED", "REMOVED")


@dataclass
class TaskEntry:
    id: str
    title: str
    done: bool
    line_no: int


@dataclass
class Packet:
    path: Path
    data: dict[str, Any] = field(default_factory=dict)
    sections: list[str] = field(default_factory=list)
    body: str = ""

    @property
    def id(self) -> str:
        return fm.scalar(self.data, "id")

    @property
    def title(self) -> str:
        return fm.scalar(self.data, "title")

    @property
    def spec_refs(self) -> list[str]:
        return fm.list_value(self.data, "spec_refs")

    @property
    def files_allowed(self) -> list[str]:
        return fm.list_value(self.data, "files_allowed")

    @property
    def files_forbidden(self) -> list[str]:
        return fm.list_value(self.data, "files_forbidden")

    @property
    def depends_on(self) -> list[str]:
        return fm.list_value(self.data, "depends_on")

    @property
    def os_list(self) -> list[str]:
        return fm.list_value(self.data, "os")

    @property
    def projects(self) -> list[str]:
        return fm.list_value(self.data, "projects")

    @property
    def tier(self) -> str:
        """Model tier for this task (SR-MODEL-3); low unless the architect justifies high."""
        return (fm.scalar(self.data, "tier") or "low").strip()

    @property
    def tier_reason(self) -> str:
        return fm.scalar(self.data, "tier_reason").strip()

    @property
    def fail_count(self) -> int:
        raw = fm.scalar(self.data, "fail_count").strip()
        try:
            return max(0, int(raw)) if raw else 0
        except ValueError:
            return -1

    @property
    def verify_commands(self) -> list[str]:
        commands: list[str] = []
        for key in ("verify", "verify_linux", "verify_windows"):
            commands.extend(fm.list_value(self.data, key))
        return commands

    def verify_for(self, os_name: str) -> list[str]:
        commands = fm.list_value(self.data, "verify")
        commands.extend(fm.list_value(self.data, f"verify_{os_name}"))
        return commands

    @property
    def verify_timeout(self) -> int:
        raw = fm.scalar(self.data, "verify_timeout")
        try:
            return max(1, int(raw)) if raw else 1800
        except ValueError:
            return 1800


@dataclass
class Requirement:
    id: str
    statement: str
    scenarios: int
    line_no: int
    section: str = ""
    name: str = ""


@dataclass
class HumanLine:
    line_no: int
    raw: str
    statuses: dict[str, str]

    def approved(self, gate: str) -> bool:
        return self.statuses.get(gate) == "APPROVED"


def change_dir(pr: Path, change: str) -> Path:
    return pr / "openspec" / "changes" / change


def active_changes(pr: Path) -> list[str]:
    root = pr / "openspec" / "changes"
    if not root.is_dir():
        return []
    return sorted(
        child.name
        for child in root.iterdir()
        if child.is_dir() and child.name != "archive" and not child.name.startswith(".")
    )


def capability_specs(pr: Path) -> dict[str, Path]:
    root = pr / "openspec" / "specs"
    if not root.is_dir():
        return {}
    return {
        child.name: child / "spec.md"
        for child in sorted(root.iterdir())
        if child.is_dir() and (child / "spec.md").is_file()
    }


def change_specs(pr: Path, change: str) -> dict[str, Path]:
    root = change_dir(pr, change) / "specs"
    if not root.is_dir():
        return {}
    return {
        child.name: child / "spec.md"
        for child in sorted(root.iterdir())
        if child.is_dir() and (child / "spec.md").is_file()
    }


def read_text(path: Path) -> str:
    return path.read_text(encoding="utf-8", errors="replace")


def parse_tasks(text: str) -> list[TaskEntry]:
    entries: list[TaskEntry] = []
    for index, line in enumerate(text.splitlines(), start=1):
        match = TASK_RE.match(line)
        if match:
            entries.append(
                TaskEntry(
                    id=match.group(2),
                    title=match.group(3).strip(),
                    done=match.group(1) == "x",
                    line_no=index,
                )
            )
    return entries


def tasks_file(pr: Path, change: str) -> Path:
    return change_dir(pr, change) / "tasks.md"


def read_tasks(pr: Path, change: str) -> list[TaskEntry]:
    path = tasks_file(pr, change)
    if not path.is_file():
        return []
    return parse_tasks(read_text(path))


def packet_paths(pr: Path, change: str) -> list[Path]:
    root = change_dir(pr, change) / "packets"
    if not root.is_dir():
        return []
    return sorted(root.glob("T-*.md"))


_PACKET_CACHE: dict[tuple[str, int, int], Packet] = {}


def load_packet(path: Path) -> Packet:
    """Parse a packet; cached per (path, mtime, size) within one process (NFR-2)."""
    try:
        stat = path.stat()
        key = (str(path), stat.st_mtime_ns, stat.st_size)
    except OSError:
        key = None
    if key is not None and key in _PACKET_CACHE:
        return _PACKET_CACHE[key]
    packet = _load_packet(path)
    if key is not None:
        _PACKET_CACHE[key] = packet
    return packet


def _load_packet(path: Path) -> Packet:
    text = read_text(path)
    data = fm.parse(text)
    sections = [match.group(1).strip() for match in (SECTION_RE.match(line) for line in text.splitlines()) if match]
    return Packet(path=path, data=data, sections=sections, body=text)


def load_packets(pr: Path, change: str) -> list[Packet]:
    return [load_packet(path) for path in packet_paths(pr, change)]


def parse_requirements(text: str, section: str = "") -> list[Requirement]:
    """Extract requirement headings, first statements and scenario counts.

    The current ``##`` section is kept so change deltas can be classified as
    ADDED/MODIFIED/REMOVED (DG-2).
    """
    requirements: list[Requirement] = []
    current: Requirement | None = None
    current_section = section
    waiting_statement = False

    def finish() -> None:
        nonlocal current, waiting_statement
        if current is not None:
            requirements.append(current)
        current = None
        waiting_statement = False

    for index, line in enumerate(text.splitlines(), start=1):
        section_match = SECTION_RE.match(line)
        if section_match:
            finish()
            current_section = section_match.group(1).strip()
            continue
        heading = REQUIREMENT_RE.match(line)
        if heading:
            finish()
            current = Requirement(
                id=heading.group(1),
                statement="",
                scenarios=0,
                line_no=index,
                section=current_section,
                name=heading.group(2).strip(),
            )
            waiting_statement = True
            continue
        if current is None:
            continue
        if SCENARIO_RE.match(line):
            current.scenarios += 1
            waiting_statement = False
            continue
        if waiting_statement and line.strip():
            if line.lstrip().startswith("#"):
                waiting_statement = False
            else:
                current.statement = line.strip()
                waiting_statement = False

    finish()
    return requirements


def delta_section(section: str) -> str:
    for name in DELTA_SECTIONS:
        if section.upper().startswith(name):
            return name
    return ""


def parse_human_line(text: str) -> HumanLine | None:
    for index, line in enumerate(text.splitlines(), start=1):
        match = HUMAN_RE.match(line)
        if match:
            raw = match.group(1).strip()
            statuses = dict(HUMAN_STATUS_RE.findall(raw))
            return HumanLine(line_no=index, raw=raw, statuses=statuses)
    return None


def gate_passed(text: str) -> bool:
    return any(GATE_PASS_RE.match(line) for line in text.splitlines())


def analyze(pr: Path, change: str) -> Path:
    return change_dir(pr, change) / "analysis.md"


def human_status(pr: Path, change: str) -> HumanLine | None:
    path = analyze(pr, change)
    if not path.is_file():
        return None
    return parse_human_line(read_text(path))


def sections(path: Path) -> list[str]:
    if not path.is_file():
        return []
    return [
        match.group(1).strip()
        for match in (SECTION_RE.match(line) for line in read_text(path).splitlines())
        if match
    ]


def claim_key(change: str, task_id: str) -> str:
    return f"{change}/{task_id}"


def split_key(key: str) -> tuple[str, str] | None:
    match = KEY_RE.match(key)
    return (match.group(1), match.group(2)) if match else None
