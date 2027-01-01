"""Regression tests for the 2026-12-29 code review (B1-B3, S1-S5)."""
from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from relaylib import config as config_mod  # noqa: E402
from relaylib.config import Workspace  # noqa: E402
from relaylib.lock import make_backend  # noqa: E402
from relaylib.util import RelayError  # noqa: E402
from support import RELAY_PY, git, init_repo, make_planning_root, run_relay, write_text  # noqa: E402
from test_workflow import WorkflowBase, packets_for, task_list  # noqa: E402

KEY = "add-x/T-01"


class ScopeCommittedTests(WorkflowBase):
    """B1: committed out-of-scope files must be caught by submit and merge."""

    def test_worktree_committed_out_of_scope_is_rejected(self) -> None:
        pr = self.make_project(vcs="git", isolation="worktree")
        workdir = Path(self.claim_json(pr)["workdir"])
        self.assertTrue(self.read_claim(pr, KEY).get("base"), "claim must record the task base commit")
        write_text(workdir / "src" / "t-01.c", "ok\n")
        write_text(workdir / "src" / "evil.c", "nope\n")
        git(["add", "-A"], workdir)
        git(["commit", "-m", f"{KEY}: Do T-01"], workdir)
        result = run_relay(["submit", KEY], pr, self.home)
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("src/evil.c", result.stderr)

    def test_worktree_committed_in_scope_passes(self) -> None:
        pr = self.make_project(vcs="git", isolation="worktree")
        workdir = Path(self.claim_json(pr)["workdir"])
        write_text(workdir / "src" / "t-01.c", "ok\n")
        git(["add", "-A"], workdir)
        git(["commit", "-m", f"{KEY}: Do T-01"], workdir)
        result = run_relay(["submit", KEY], pr, self.home)
        self.assertEqual(result.returncode, 0, result.stderr)


class InplaceSerialTests(WorkflowBase):
    """S1: a SUBMITTED/BLOCKED claim still occupies an inplace code root."""

    def test_submitted_claim_blocks_next_inplace_claim(self) -> None:
        ids = ("T-01", "T-02")
        pr = self.make_project(tasks=task_list(*ids), packets=packets_for(*ids))
        self.claim_json(pr, "--task", "T-01")
        write_text(pr / "src" / "t-01.c", "x\n")
        submitted = run_relay(["submit", KEY], pr, self.home)
        self.assertEqual(submitted.returncode, 0, submitted.stderr)
        second = self.claim(pr, "--task", "T-02")
        self.assertEqual(second.returncode, 1, second.stdout)
        self.assertIn("serial only", second.stderr)


class ReleaseDirtyTests(WorkflowBase):
    """S2: release must not silently delete uncommitted work in a worktree."""

    def test_release_refuses_dirty_worktree_without_force(self) -> None:
        pr = self.make_project(vcs="git", isolation="worktree")
        workdir = Path(self.claim_json(pr)["workdir"])
        write_text(workdir / "src" / "t-01.c", "work in progress\n")
        refused = run_relay(["release", KEY], pr, self.home)
        self.assertEqual(refused.returncode, 1, refused.stdout)
        self.assertIn("uncommitted", refused.stderr)
        self.assertTrue(workdir.exists())
        forced = run_relay(["release", KEY, "--force"], pr, self.home)
        self.assertEqual(forced.returncode, 0, forced.stderr)


class InitStdinTests(unittest.TestCase):
    """B3: --global-pointer must not block on a non-interactive stdin."""

    def test_global_pointer_without_tty_fails_fast(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            home = base / "home"
            home.mkdir()
            env = dict(os.environ, HOME=str(home), USERPROFILE=str(home), RELAY_HOME=str(home / ".relay"))
            reader, writer = os.pipe()  # an open pipe that never reaches EOF
            try:
                result = subprocess.run(
                    [sys.executable, str(RELAY_PY), "init", "--project", "demo", "--global-pointer"],
                    cwd=str(base), stdin=reader, capture_output=True, text=True, timeout=60, env=env,
                )
            finally:
                os.close(reader)
                os.close(writer)
            self.assertEqual(result.returncode, 2, result.stderr)
            self.assertFalse((home / ".claude" / "CLAUDE.md").exists())


class PlanningGitSafetyTests(unittest.TestCase):
    """B2: no destructive rollback; unrelated pushes are not reported as 'taken'."""

    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.base = Path(self.tmp.name)
        bare = self.base / "remote.git"
        git(["init", "--bare", "-b", "main", str(bare)], self.base)
        seed = make_planning_root(self.base, lock_backend="planning-git", commit=False)
        init_repo(seed)
        git(["remote", "add", "origin", str(bare)], seed)
        git(["push", "-u", "origin", "main"], seed)
        self.clones = []
        for name in ("a", "b"):
            target = self.base / name
            git(["clone", str(bare), str(target)], self.base)
            git(["config", "user.name", "Relay Test"], target)
            git(["config", "user.email", "relay-test@example.com"], target)
            self.clones.append(target)

    def backend(self, pr: Path):
        cfg = config_mod.load(pr)
        ws = Workspace(code_root=pr, worktree_base=pr, vcs=cfg.vcs, isolation=cfg.isolation, integrate=cfg.integrate)
        return make_backend(pr, cfg, ws)

    def test_dirty_planning_root_is_refused_not_reset(self) -> None:
        pr = self.clones[0]
        write_text(pr / "docs" / "DESIGN.md", "architect work in progress\n")
        with self.assertRaises(RelayError) as ctx:
            self.backend(pr).acquire(KEY, {"key": KEY})
        self.assertEqual(ctx.exception.exit_code, 1)
        self.assertEqual((pr / "docs" / "DESIGN.md").read_text(encoding="utf-8"), "architect work in progress\n")

    def test_rejected_push_is_retried_not_reported_as_taken(self) -> None:
        """A push rejected for an unrelated reason must be retried, not mean 'taken'."""
        a = self.clones[0]
        bare = self.base / "remote.git"
        marker = self.base / "rejected-once"
        hook = bare / "hooks" / "pre-receive"
        # Reject exactly the first push, as if another agent had pushed first.
        write_text(hook, f'#!/bin/sh\nif [ ! -f "{marker.as_posix()}" ]; then touch "{marker.as_posix()}"; exit 1; fi\nexit 0\n')
        os.chmod(hook, 0o755)
        self.assertTrue(self.backend(a).acquire(KEY, {"key": KEY}))
        self.assertTrue(marker.exists(), "the hook did not run; cannot exercise the retry path")
        self.assertEqual(git(["show", "main:claims/add-x__T-01.json"], bare, check=False).returncode, 0)

if __name__ == "__main__":
    unittest.main()
