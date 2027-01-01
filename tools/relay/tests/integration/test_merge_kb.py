from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from relaylib import config, state
from support import (
    add_change,
    capability_spec,
    design_text,
    git,
    init_repo,
    make_planning_root,
    packet_text,
    parse_json,
    run_relay,
    write_config,
    write_text,
)


class MergeKbBase(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.base = Path(self.tmp.name)
        self.home = self.base / "home"

    def make_project(self, *, vcs: str = "git", isolation: str = "worktree", base_branch: str | None = None) -> Path:
        root = self.base / "p"
        pr = make_planning_root(root, vcs=vcs, isolation=isolation, commit=False)
        if vcs == "git":
            raw = config.default_config("demo")
            raw["workspace"]["vcs"] = vcs
            raw["workspace"]["isolation"] = isolation
            raw["workspace"]["code_root"] = "../code"
            if base_branch:
                raw["workspace"]["base_branch"] = base_branch
            write_config(pr, raw)
            write_text(root / "code" / "src" / "keep.c", "keep\n")
            init_repo(root / "code")
            if base_branch:
                git(["checkout", "-b", base_branch], root / "code")
                write_text(root / "code" / "src" / "feature.c", "feature\n")
                git(["add", "-A"], root / "code")
                git(["commit", "-m", "feature work"], root / "code")
        write_text(pr / "docs" / "DESIGN.md", design_text())
        write_text(pr / "openspec" / "specs" / "broker" / "spec.md", capability_spec())
        add_change(
            pr,
            tasks=[("T-01", "Do T-01", False)],
            packets={"T-01": packet_text("T-01", "Do T-01", files=["src/t-01.c"])},
        )
        init_repo(pr)
        return pr

    def claim(self, pr: Path, *extra: str) -> dict:
        result = run_relay(["claim", *extra, "--json"], pr, self.home)
        self.assertEqual(result.returncode, 0, result.stderr)
        return parse_json(result)

    def prepare_submitted(self, pr: Path) -> Path:
        payload = self.claim(pr)
        workdir = Path(payload["workdir"])
        write_text(workdir / "src" / "t-01.c", "code\n")
        git(["add", "-A"], workdir)
        git(["commit", "-m", "add-x/T-01: Do T-01"], workdir)
        submitted = run_relay(["submit", "add-x/T-01"], pr, self.home)
        self.assertEqual(submitted.returncode, 0, submitted.stderr)
        return workdir

    def task_line(self, pr: Path) -> str:
        text = (pr / "openspec" / "changes" / "add-x" / "tasks.md").read_text(encoding="utf-8")
        return next(line for line in text.splitlines() if "T-01" in line)


class MergeTests(MergeKbBase):
    def test_merge_git_worktree_happy_path(self) -> None:
        pr = self.make_project()
        workdir = self.prepare_submitted(pr)
        result = run_relay(["merge", "add-x/T-01"], pr, self.home)
        self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
        self.assertIn("merged add-x/T-01", result.stdout)
        self.assertEqual(self.task_line(pr), "- [x] T-01 Do T-01")
        self.assertFalse((pr / "claims" / "add-x__T-01.json").exists())
        self.assertFalse(workdir.exists())
        self.assertEqual((pr.parent / "code" / "src" / "t-01.c").read_text(encoding="utf-8"), "code\n")
        self.assertEqual(git(["log", "-1", "--format=%s"], pr).stdout.strip(), "merge add-x/T-01")
        board = parse_json(run_relay(["board", "--json"], pr, self.home))
        statuses = {item["key"]: item["status"] for item in board["states"]}
        self.assertEqual(statuses["add-x/T-01"], state.DONE)

    def test_merge_into_base_branch_with_skills_installed(self) -> None:
        from relaylib import integration

        pr = self.make_project(base_branch="dev")
        code = pr.parent / "code"
        integration.install(integration.manifest_path("project", pr),
                            integration.scope_roots("project", pr, code), ["claude", "codex"])
        git(["add", "-A"], pr)
        git(["commit", "-m", "install skills"], pr)
        workdir = self.prepare_submitted(pr)
        self.assertTrue((workdir / "src" / "feature.c").is_file())  # started from dev
        git(["checkout", "main"], code)
        refused = run_relay(["merge", "add-x/T-01"], pr, self.home)
        self.assertEqual(refused.returncode, 2, refused.stdout)
        self.assertIn("'dev'", refused.stderr)
        git(["checkout", "dev"], code)
        result = run_relay(["merge", "add-x/T-01"], pr, self.home)
        self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
        self.assertEqual(git(["rev-parse", "--abbrev-ref", "HEAD"], code).stdout.strip(), "dev")
        self.assertTrue((code / "src" / "t-01.c").is_file())
        self.assertTrue((code / ".claude" / "skills" / "relay" / "SKILL.md").is_file())

    def test_merge_requires_submitted(self) -> None:
        pr = self.make_project()
        self.claim(pr)
        result = run_relay(["merge", "add-x/T-01"], pr, self.home)
        self.assertEqual(result.returncode, 1)
        self.assertIn("not SUBMITTED", result.stderr)
        self.assertTrue((pr / "claims" / "add-x__T-01.json").is_file())

    def test_merge_rejects_dirty_planning_root(self) -> None:
        pr = self.make_project()
        self.prepare_submitted(pr)
        write_text(pr / "docs" / "DESIGN.md", design_text() + "\ndirty\n")
        result = run_relay(["merge", "add-x/T-01"], pr, self.home)
        self.assertEqual(result.returncode, 1)
        self.assertIn("planning root has uncommitted changes", result.stderr)
        self.assertTrue((pr / "claims" / "add-x__T-01.json").is_file())

    def test_merge_rejects_dirty_code_root(self) -> None:
        pr = self.make_project()
        self.prepare_submitted(pr)
        write_text(pr.parent / "code" / "src" / "keep.c", "dirty\n")
        result = run_relay(["merge", "add-x/T-01"], pr, self.home)
        self.assertEqual(result.returncode, 1)
        self.assertIn("code root has uncommitted changes", result.stderr)
        self.assertTrue((pr / "claims" / "add-x__T-01.json").is_file())

    def test_merge_none_inplace_after_code_commit(self) -> None:
        pr = self.make_project(vcs="none", isolation="inplace")
        payload = self.claim(pr)
        self.assertEqual(Path(payload["workdir"]), pr.resolve())
        write_text(pr / "src" / "t-01.c", "code\n")
        git(["add", "src/t-01.c"], pr)
        git(["commit", "-m", "code"], pr)
        submitted = run_relay(["submit", "add-x/T-01"], pr, self.home)
        self.assertEqual(submitted.returncode, 0, submitted.stderr)
        result = run_relay(["merge", "add-x/T-01"], pr, self.home)
        self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
        self.assertEqual(self.task_line(pr), "- [x] T-01 Do T-01")
        self.assertEqual((pr / "src" / "t-01.c").read_text(encoding="utf-8"), "code\n")


class KbTests(MergeKbBase):
    def _set_knowledge(self, pr: Path, push_cmd: str) -> None:
        raw = config.default_config("demo")
        raw["knowledge"]["push_cmd"] = push_cmd
        write_config(pr, raw)

    def test_kb_manual_when_command_empty(self) -> None:
        pr = self.make_project(vcs="none", isolation="inplace")
        result = run_relay(["kb", "push", "--json"], pr, self.home)
        self.assertEqual(result.returncode, 0, result.stderr)
        payload = parse_json(result)
        self.assertTrue(payload["manual"])
        self.assertTrue(Path(payload["inbox"]).is_absolute())
        self.assertIn("docs", Path(payload["inbox"]).parts)

        text = run_relay(["kb", "push"], pr, self.home)
        self.assertEqual(text.returncode, 0)
        self.assertIn("knowledge push is manual", text.stdout)

    def test_kb_runs_shell_with_placeholders(self) -> None:
        pr = self.make_project(vcs="none", isolation="inplace")
        self._set_knowledge(pr, "echo kb-{inbox}")
        result = run_relay(["kb", "push"], pr, self.home)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("kb-", result.stdout)
        self.assertIn("inbox.md", result.stdout)

    def test_kb_passes_through_exit_code(self) -> None:
        pr = self.make_project(vcs="none", isolation="inplace")
        self._set_knowledge(pr, "exit 7")
        result = run_relay(["kb", "push"], pr, self.home)
        self.assertEqual(result.returncode, 7)


if __name__ == "__main__":
    unittest.main()
