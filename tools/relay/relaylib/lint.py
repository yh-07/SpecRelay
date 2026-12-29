"""relay lint rules L1-L10 and L13-L21 (SR-LINT)."""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable

from . import docs, fm, paths, project, tokens
from .config import Config, Workspace

ERROR = "ERROR"
WARN = "WARN"
BACKTICK_RE = re.compile(r"`([^`\n]+)`")
KNOWN_EXTENSIONS = {
    ".c", ".h", ".cc", ".cpp", ".hpp", ".py", ".md", ".json", ".yaml", ".yml",
    ".txt", ".sh", ".ps1", ".cmd", ".bat", ".js", ".ts", ".xml", ".cmake",
    ".mk", ".toml", ".ini", ".cfg",
}
SHALL_PREFIXES = ("The system SHALL", "The system MUST", "系统必须")


@dataclass
class Finding:
    level: str
    rule: str
    path: str
    line: int
    message: str

    def as_json(self) -> dict[str, object]:
        return {
            "level": self.level,
            "rule": self.rule,
            "path": self.path,
            "line": self.line,
            "message": self.message,
        }


class Linter:
    def __init__(self, pr: Path, cfg: Config, ws: Workspace, platform: str | None = None) -> None:
        self.pr = Path(pr).resolve()
        self.cfg = cfg
        self.ws = ws
        self.findings: list[Finding] = []
        self._files = self._actual_files()
        self._md = self._markdown_files()

    # -- helpers ---------------------------------------------------------
    def _rel(self, path: Path) -> str:
        try:
            return path.resolve().relative_to(self.pr).as_posix()
        except ValueError:
            return path.as_posix()

    def add(self, level: str, rule: str, path: Path | str, message: str, line: int = 0) -> None:
        rel = self._rel(Path(path)) if isinstance(path, Path) else path
        self.findings.append(Finding(level, rule, rel, line, message))

    def _actual_files(self) -> list[Path]:
        result: list[Path] = []
        for path in self.pr.rglob("*"):
            if not path.is_file() or ".git" in path.parts:
                continue
            result.append(path)
        return sorted(result)

    def _markdown_files(self) -> list[Path]:
        result: list[Path] = []
        for root_name in ("openspec", "docs"):
            root = self.pr / root_name
            if not root.is_dir():
                continue
            for path in root.rglob("*.md"):
                rel = self._rel(path)
                if rel.startswith("openspec/schemas/"):
                    continue
                if rel.startswith("openspec/changes/archive/"):
                    continue
                result.append(path)
        return sorted(result)

    def run(self) -> list[Finding]:
        self.rule_l1()
        self.rule_l2()
        self.rule_l4()
        self.rule_l5()
        self.rule_l6()
        self.rule_l7()
        self.rule_l8()
        self.rule_l9()
        self.rule_l10()
        self.rule_l11()
        self.rule_l12()
        self.rule_l13()
        self.rule_l14()
        self.rule_l15()
        self.rule_l16()
        self.rule_l17()
        self.rule_l18()
        self.rule_l19()
        self.rule_l20()
        self.rule_l21()
        return sorted(
            self.findings,
            key=lambda f: (int(f.rule[1:]) if f.rule[1:].isdigit() else 99, f.path, f.line, f.message),
        )

    # -- L1 documentation whitelist --------------------------------------
    def rule_l1(self) -> None:
        for path in self._md:
            rel = self._rel(path)
            if not any(paths.match(rel, pattern) for pattern in self.cfg.allowed_docs):
                self.add(ERROR, "L1", path, "document is outside the allowed whitelist; use relay digest instead")

    # -- L2 budgets ------------------------------------------------------
    def rule_l2(self) -> None:
        for path in self._files:
            rel = self._rel(path)
            limits = [limit for pattern, limit in self.cfg.budgets.items() if paths.match(rel, pattern)]
            if not limits:
                continue
            limit = min(limits)
            text = path.read_text(encoding="utf-8", errors="replace")
            used = tokens.estimate(text)
            if used > limit:
                self.add(ERROR, "L2", path, f"{used} tokens > budget {limit}")
            elif used > limit * 0.85:
                self.add(WARN, "L2", path, f"{used} tokens > 85% of budget {limit}")

    # -- L4 DESIGN.md ----------------------------------------------------
    def rule_l4(self) -> None:
        path = self.pr / "docs" / "DESIGN.md"
        if not path.is_file():
            self.add(ERROR, "L4", path, "docs/DESIGN.md is missing")
            return
        text = docs.read_text(path)
        try:
            data = fm.parse(text)
        except fm.FmError:
            return  # L15 reports the syntax error
        for key in ("version", "updated"):
            if not fm.scalar(data, key):
                self.add(ERROR, "L4", path, f"frontmatter is missing '{key}'")
        deltas = recent_deltas(text)
        if len(deltas) > self.cfg.recent_deltas:
            self.add(ERROR, "L4", path, f"{len(deltas)} recent deltas > limit {self.cfg.recent_deltas}")

    # -- L5 tasks.md format ----------------------------------------------
    def rule_l5(self) -> None:
        for change in docs.active_changes(self.pr):
            path = docs.tasks_file(self.pr, change)
            if not path.is_file():
                continue
            for index, line in enumerate(docs.read_text(path).splitlines(), start=1):
                if not line.strip() or line.startswith("#") or docs.TASK_RE.match(line):
                    continue
                self.add(ERROR, "L5", path, f"illegal tasks.md line: {line!r}", index)

    # -- L6 tasks <-> packets --------------------------------------------
    def rule_l6(self) -> None:
        for change in docs.active_changes(self.pr):
            task_ids = [entry.id for entry in docs.read_tasks(self.pr, change)]
            packet_paths = docs.packet_paths(self.pr, change)
            if not task_ids and not packet_paths:
                continue
            stems = {path.stem for path in packet_paths}
            for missing in sorted(set(task_ids) - stems):
                self.add(
                    ERROR,
                    "L6",
                    docs.tasks_file(self.pr, change),
                    f"task {missing} has no packet {missing}.md",
                )
            for extra in sorted(stems - set(task_ids)):
                self.add(
                    ERROR,
                    "L6",
                    docs.change_dir(self.pr, change) / "packets" / f"{extra}.md",
                    f"packet {extra} has no task in tasks.md",
                )
            for path in packet_paths:
                try:
                    packet = docs.load_packet(path)
                except fm.FmError:
                    continue
                if packet.id and packet.id != path.stem:
                    self.add(ERROR, "L6", path, f"packet id '{packet.id}' does not match file name")

    # -- L7 analysis gate ------------------------------------------------
    def rule_l7(self) -> None:
        for change in docs.active_changes(self.pr):
            tasks = docs.read_tasks(self.pr, change)
            if not tasks:
                continue
            path = docs.analyze(self.pr, change)
            if not path.is_file():
                self.add(ERROR, "L7", path, "analysis.md is required when tasks exist")
            elif not docs.gate_passed(docs.read_text(path)):
                self.add(ERROR, "L7", path, "analysis.md must contain 'GATE: PASS'")

    # -- L8 packet required content --------------------------------------
    def rule_l8(self) -> None:
        required_keys = list(self.cfg.packet.get("required_keys", []))
        required_sections = list(self.cfg.packet.get("required_sections", []))
        max_files = int(self.cfg.packet.get("max_files_allowed", 5))
        for change in docs.active_changes(self.pr):
            for path in docs.packet_paths(self.pr, change):
                try:
                    packet = docs.load_packet(path)
                except fm.FmError:
                    continue
                for key in required_keys:
                    value = packet.data.get(key)
                    empty = value is None or value == "" or value == []
                    if empty:
                        self.add(ERROR, "L8", path, f"missing required key '{key}'")
                if not packet.verify_commands:
                    self.add(ERROR, "L8", path, "at least one of verify/verify_linux/verify_windows is required")
                if len(packet.files_allowed) > max_files:
                    self.add(
                        ERROR,
                        "L8",
                        path,
                        f"files_allowed has {len(packet.files_allowed)} entries > max {max_files}",
                    )
                missing = [name for name in required_sections if name not in packet.sections]
                if missing:
                    self.add(ERROR, "L8", path, "missing sections: " + ", ".join(missing))

    # -- L9 spec_refs ----------------------------------------------------
    def rule_l9(self) -> None:
        known: set[str] = set()
        for path in docs.capability_specs(self.pr).values():
            known.update(req.id for req in docs.parse_requirements(docs.read_text(path)))
        for change in docs.active_changes(self.pr):
            for path in docs.change_specs(self.pr, change).values():
                known.update(req.id for req in docs.parse_requirements(docs.read_text(path)))
        for change in docs.active_changes(self.pr):
            for path in docs.packet_paths(self.pr, change):
                try:
                    packet = docs.load_packet(path)
                except fm.FmError:
                    continue
                for ref in packet.spec_refs:
                    if ref not in known:
                        self.add(ERROR, "L9", path, f"spec_ref {ref} is not defined in a capability spec or delta")

    # -- L10 dependencies ------------------------------------------------
    def rule_l10(self) -> None:
        for change in docs.active_changes(self.pr):
            task_ids = {entry.id for entry in docs.read_tasks(self.pr, change)}
            graph: dict[str, list[str]] = {}
            paths_by_id: dict[str, Path] = {}
            for path in docs.packet_paths(self.pr, change):
                try:
                    packet = docs.load_packet(path)
                except fm.FmError:
                    continue
                graph[packet.id or path.stem] = packet.depends_on
                paths_by_id[packet.id or path.stem] = path
            for task_id, deps in graph.items():
                for dep in deps:
                    if dep not in task_ids:
                        self.add(ERROR, "L10", paths_by_id[task_id], f"depends_on {dep} does not exist")
            seen: dict[str, int] = {}

            def visit(node: str, stack: list[str]) -> None:
                if seen.get(node) == 2:
                    return
                if seen.get(node) == 1:
                    cycle = " -> ".join(stack[stack.index(node) :] + [node])
                    self.add(ERROR, "L10", paths_by_id.get(node, Path(change)), f"dependency cycle: {cycle}")
                    return
                seen[node] = 1
                for dep in graph.get(node, []):
                    if dep in graph:
                        visit(dep, stack + [node])
                seen[node] = 2

            for node in sorted(graph):
                visit(node, [])

    # -- L11 parallel file overlap --------------------------------------
    def _expand(self, patterns: list[str]) -> tuple[set[str], list[str]]:
        actual: set[str] = set()
        unresolved: list[str] = []
        root = self.ws.code_root
        for pattern in patterns:
            matched = False
            if root.is_dir():
                try:
                    for path in root.glob(pattern):
                        if path.is_file():
                            try:
                                actual.add(path.resolve().relative_to(root.resolve()).as_posix())
                                matched = True
                            except (OSError, ValueError):
                                continue
                except (OSError, ValueError):
                    pass
            if not matched:
                unresolved.append(pattern)
        return actual, unresolved

    def _patterns_overlap(self, left: list[str], right: list[str]) -> bool:
        left_actual, left_open = self._expand(left)
        right_actual, right_open = self._expand(right)
        if left_actual & right_actual:
            return True
        for pattern in left_open:
            if any(paths.match(name, pattern) for name in right_actual):
                return True
        for pattern in right_open:
            if any(paths.match(name, pattern) for name in left_actual):
                return True
        for first in left_open:
            one = paths.glob_prefix(first)
            for second in right_open:
                two = paths.glob_prefix(second)
                if one == two or one.startswith(two) or two.startswith(one):
                    return True
        return False

    def rule_l11(self) -> None:
        ready: list[tuple[str, docs.Packet]] = []
        for change in docs.active_changes(self.pr):
            tasks = docs.read_tasks(self.pr, change)
            done = {entry.id for entry in tasks if entry.done}
            for path in docs.packet_paths(self.pr, change):
                try:
                    packet = docs.load_packet(path)
                except fm.FmError:
                    continue
                task_id = packet.id or path.stem
                if task_id in done:
                    continue
                if all(dep in done for dep in packet.depends_on):
                    ready.append((docs.claim_key(change, task_id), packet))
        for index, (key, first) in enumerate(ready):
            for other_key, second in ready[index + 1 :]:
                if self._patterns_overlap(first.files_allowed, second.files_allowed):
                    self.add(
                        ERROR,
                        "L11",
                        first.path,
                        f"{key} and {other_key} can be READY together and their files_allowed overlap",
                    )

    # -- L12 repo-multigit projects --------------------------------------
    def rule_l12(self) -> None:
        if self.cfg.vcs != "repo-multigit":
            return
        for change in docs.active_changes(self.pr):
            for path in docs.packet_paths(self.pr, change):
                try:
                    packet = docs.load_packet(path)
                except fm.FmError:
                    continue
                projects = [item.strip("/") for item in packet.projects if item.strip("/")]
                if not projects:
                    self.add(ERROR, "L12", path, "repo-multigit packet must declare projects")
                    continue
                for allowed in packet.files_allowed:
                    name = paths.to_posix(allowed)
                    if not any(name == project or name.startswith(project + "/") for project in projects):
                        self.add(ERROR, "L12", path, f"files_allowed '{allowed}' is outside projects")

    # -- L13 knowledge cards ---------------------------------------------
    def rule_l13(self) -> None:
        root = self.pr / "docs" / "knowledge" / "cards"
        if not root.is_dir():
            return
        for path in sorted(root.glob("*.md")):
            try:
                data = fm.parse(docs.read_text(path))
            except fm.FmError:
                continue
            if fm.scalar(data, "status") != "VERIFIED":
                self.add(ERROR, "L13", path, "knowledge card must have status: VERIFIED")
            if not fm.scalar(data, "source"):
                self.add(ERROR, "L13", path, "knowledge card must have a source")

    # -- L14 archived files ----------------------------------------------
    def rule_l14(self) -> None:
        for path in self._files:
            rel = self._rel(path)
            parts = rel.split("/")
            if parts[:3] != ["openspec", "changes", "archive"] or len(parts) < 5:
                continue
            if len(parts) == 5 and parts[4] == "proposal.md":
                continue
            self.add(WARN, "L14", path, "only proposal.md should remain in an archived change; run relay prune")

    # -- L15 frontmatter subset ------------------------------------------
    def rule_l15(self) -> None:
        candidates = list(self._md)
        schemas = self.pr / "openspec" / "schemas"
        if schemas.is_dir():
            candidates.extend(sorted(schemas.rglob("*.md")))
        for path in candidates:
            text = docs.read_text(path)
            first = text.splitlines()[0].strip() if text.splitlines() else ""
            if first != "---":
                continue
            try:
                fm.parse(text)
            except fm.FmError as exc:
                self.add(ERROR, "L15", path, str(exc), exc.line_no)

    # -- L16 claim targets -----------------------------------------------
    def rule_l16(self) -> None:
        errors: list[str] = []
        from .state import load_claims

        claims = load_claims(self.pr, errors)
        for message in errors:
            self.add(ERROR, "L16", self.pr / "claims", message)
        for key, claim in claims.items():
            parts = docs.split_key(key)
            if parts is None:
                self.add(ERROR, "L16", claim.path, f"claim key '{key}' is not <change>/<T-id>")
                continue
            change, task_id = parts
            if not docs.change_dir(self.pr, change).is_dir():
                self.add(ERROR, "L16", claim.path, f"claim targets missing change '{change}'")
                continue
            if task_id not in {entry.id for entry in docs.read_tasks(self.pr, change)}:
                self.add(ERROR, "L16", claim.path, f"claim targets missing task '{task_id}'")

    # -- L17 backticked paths --------------------------------------------
    def rule_l17(self) -> None:
        cr = self.ws.code_root
        if not cr.is_dir():
            return
        targets: list[Path] = list(docs.capability_specs(self.pr).values())
        for change in docs.active_changes(self.pr):
            targets.extend(docs.change_specs(self.pr, change).values())
            design = docs.change_dir(self.pr, change) / "design.md"
            if design.is_file():
                targets.append(design)
        for path in sorted(set(targets)):
            for index, line in enumerate(docs.read_text(path).splitlines(), start=1):
                for fragment in BACKTICK_RE.findall(line):
                    candidate = fragment.strip()
                    if not self._looks_like_path(candidate):
                        continue
                    if not (cr / candidate).exists():
                        self.add(WARN, "L17", path, f"backticked path does not exist under code root: {candidate}", index)

    @staticmethod
    def _looks_like_path(value: str) -> bool:
        if not value or " " in value or "\\" in value or "://" in value:
            return False
        if any(ch in value for ch in "<>{}$*"):
            return False
        suffix = Path(value).suffix.lower()
        return "/" in value or suffix in KNOWN_EXTENSIONS

    # -- L18 Windows file names ------------------------------------------
    def rule_l18(self) -> None:
        self._check_actual_names()
        self._check_packet_paths()
        groups: dict[tuple[str, str], list[str]] = {}
        for path in self._files:
            rel = self._rel(path)
            parent, _, name = rel.rpartition("/")
            groups.setdefault((parent, name.lower()), []).append(rel)
        for (_, _), names in sorted(groups.items()):
            distinct = sorted(set(names))
            if len(distinct) > 1:
                self.add(ERROR, "L18", distinct[0], "file names differ only by case: " + ", ".join(distinct))

    def _check_segment(self, segment: str, path: Path) -> None:
        if "*" in segment or "?" in segment:
            return
        if paths.is_windows_reserved(segment):
            self.add(ERROR, "L18", path, f"Windows reserved name: {segment}")
        if paths.bad_windows_chars(segment):
            self.add(ERROR, "L18", path, f"illegal Windows character in name: {segment}")

    def _check_actual_names(self) -> None:
        for path in self._files:
            rel = self._rel(path)
            for segment in rel.split("/"):
                self._check_segment(segment, path)

    def _check_packet_paths(self) -> None:
        for change in docs.active_changes(self.pr):
            for path in docs.packet_paths(self.pr, change):
                try:
                    packet = docs.load_packet(path)
                except fm.FmError:
                    continue
                for entry in packet.files_allowed + packet.files_forbidden:
                    for segment in entry.replace("\\", "/").split("/"):
                        self._check_segment(segment, path)

    # -- L19 human gates ------------------------------------------------
    def rule_l19(self) -> None:
        for change in docs.active_changes(self.pr):
            tasks = docs.read_tasks(self.pr, change)
            if not tasks:
                continue
            path = docs.analyze(self.pr, change)
            if not path.is_file():
                self.add(ERROR, "L19", path, "analysis.md with a HUMAN line is required when tasks exist")
                continue
            human = docs.parse_human_line(docs.read_text(path))
            if human is None:
                self.add(ERROR, "L19", path, "analysis.md is missing the HUMAN line")
                continue
            for gate in self.cfg.human_gates:
                if not human.approved(gate):
                    self.add(ERROR, "L19", path, f"{gate} is not APPROVED in the HUMAN line", human.line_no)
            if self.cfg.human_approvers and human is not None:
                approvers = {email.lower() for _, email in approvers_emails(self.cfg.human_approvers)}
                author = project.git_blame_author(self.pr, self._rel(path), human.line_no)
                rel = self._rel(path)
                if author is None:
                    self.add(ERROR, "L19", path, "cannot verify HUMAN approver with git blame", human.line_no)
                elif author.lower() not in approvers:
                    self.add(
                        ERROR,
                        "L19",
                        path,
                        f"HUMAN line author {author} is not in human_approvers",
                        human.line_no,
                    )

    # -- L20 requirement statements --------------------------------------
    def rule_l20(self) -> None:
        targets = list(docs.capability_specs(self.pr).values())
        for change in docs.active_changes(self.pr):
            targets.extend(docs.change_specs(self.pr, change).values())
        for path in sorted(set(targets)):
            for requirement in docs.parse_requirements(docs.read_text(path)):
                if not requirement.statement.startswith(SHALL_PREFIXES):
                    self.add(
                        ERROR,
                        "L20",
                        path,
                        f"{requirement.id} first statement must start with The system SHALL/MUST or 系统必须",
                        requirement.line_no,
                    )
                if requirement.scenarios > 5:
                    self.add(
                        WARN,
                        "L20",
                        path,
                        f"{requirement.id} has {requirement.scenarios} scenarios (max 5)",
                        requirement.line_no,
                    )

    # -- L21 only merge ticks tasks --------------------------------------
    def rule_l21(self) -> None:
        history = project.git_history(self.pr, 2000)
        for change in docs.active_changes(self.pr):
            tasks = docs.read_tasks(self.pr, change)
            if not tasks:
                continue
            for task in tasks:
                if not task.done:
                    continue
                key = docs.claim_key(change, task.id)
                from .state import claim_path

                claim_file = claim_path(self.pr, key)
                if claim_file.is_file():
                    detail = ""
                    try:
                        claim_data = json.loads(docs.read_text(claim_file))
                        if not str(claim_data.get("submitted_at", "")):
                            detail = " (claim has no submitted_at)"
                    except (ValueError, AttributeError):
                        detail = " (claim is unreadable)"
                    self.add(
                        ERROR,
                        "L21",
                        claim_file,
                        f"ticked task {key} still has a claim file; only relay merge may tick{detail}",
                    )
                if history and not any(subject.startswith(f"merge {key}") for subject in history):
                    self.add(
                        WARN,
                        "L21",
                        docs.tasks_file(self.pr, change),
                        f"ticked task {key} has no 'merge {key}' commit in planning history",
                        task.line_no,
                    )


def approvers_emails(values: Iterable[str]) -> list[tuple[str, str]]:
    result: list[tuple[str, str]] = []
    for value in values:
        match = re.match(r"^\s*(.*?)\s*<([^<>@\s]+@[^<>\s]+)>\s*$", value)
        if match:
            result.append((match.group(1), match.group(2)))
    return result


def recent_deltas(text: str) -> list[str]:
    lines = text.splitlines()
    entries: list[str] = []
    in_section = False
    for line in lines:
        if line.strip().lower() == "## recent deltas":
            in_section = True
            continue
        if in_section and line.startswith("## "):
            break
        if in_section and line.startswith("- "):
            entries.append(line)
    return entries
