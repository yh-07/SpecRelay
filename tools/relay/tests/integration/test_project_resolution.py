from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from relaylib.project import Project, main_worktree, register_project, resolve_project
from relaylib.util import RelayError
from support import git, make_planning_root, relay_env


class ResolutionTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.base = Path(self.tmp.name)
        self.home_ctx = relay_env(self.base / "home")
        self.home = self.home_ctx.__enter__()
        self.addCleanup(self.home_ctx.__exit__, None, None, None)
        self.pr = make_planning_root(self.base)

    def test_upward_resolution(self) -> None:
        sub = self.pr / "openspec" / "changes"
        project = resolve_project(None, sub)
        self.assertEqual(project.name, "demo")
        self.assertEqual(project.planning_root, self.pr.resolve())

    def test_explicit_unknown_project(self) -> None:
        with self.assertRaises(RelayError) as ctx:
            resolve_project("nope", self.base)
        self.assertEqual(ctx.exception.exit_code, 2)
        self.assertIn("Ask the user", ctx.exception.message)

    def test_registry_code_root_membership(self) -> None:
        code = self.base / "code"
        (code / "src").mkdir(parents=True)
        register_project("demo", self.pr, code_root=code)
        project = resolve_project(None, code / "src")
        self.assertEqual(project.name, "demo")
        self.assertEqual(project.planning_root, self.pr.resolve())
        self.assertEqual(project.registry_entry["code_root"], str(code.resolve()))

    def test_relay_project_env(self) -> None:
        register_project("demo", self.pr)
        old = os.environ.get("RELAY_PROJECT")
        os.environ["RELAY_PROJECT"] = "demo"
        try:
            project = resolve_project(None, self.base)
            self.assertEqual(project.planning_root, self.pr.resolve())
        finally:
            if old is None:
                os.environ.pop("RELAY_PROJECT", None)
            else:
                os.environ["RELAY_PROJECT"] = old

    def test_linked_worktree_resolves_to_main_worktree(self) -> None:
        main = self.pr.resolve()
        wt = self.base / "wt-task"
        git(["worktree", "add", "-b", "task/T-01", str(wt), "main"], main)
        self.assertEqual(main_worktree(wt), main)
        self.assertIsNone(main_worktree(main))
        (wt / "nested").mkdir(exist_ok=True)
        project = resolve_project(None, wt / "nested")
        self.assertEqual(project.planning_root, main)

    def test_registered_worktree_project_uses_registry_root(self) -> None:
        main = self.pr.resolve()
        wt = self.base / "wt-task2"
        git(["worktree", "add", "-b", "task/T-02", str(wt), "main"], main)
        register_project("demo", main)
        project = resolve_project(None, wt)
        self.assertEqual(project.planning_root, main)
        self.assertIsInstance(project, Project)

    def test_no_project_anywhere(self) -> None:
        empty = self.base / "empty"
        empty.mkdir()
        with self.assertRaises(RelayError) as ctx:
            resolve_project(None, empty)
        self.assertEqual(ctx.exception.exit_code, 2)


if __name__ == "__main__":
    unittest.main()
