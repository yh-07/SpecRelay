from __future__ import annotations

import datetime as dt
import os
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from relaylib.lock.stale import is_stale
from support import git, make_planning_root, write_text


class StaleTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.base = Path(self.tmp.name)

    def test_age_threshold(self) -> None:
        cfg = SimpleNamespace(stale_hours=24, vcs="none")
        ws = SimpleNamespace(code_root=self.base)
        claim = {"claimed_at": "2026-12-29T00:00:00+00:00", "workdir": ""}
        now = dt.datetime.fromisoformat("2026-12-29T12:00:00+00:00")
        self.assertFalse(is_stale(claim, cfg, ws, None, now))

    def test_none_uses_mtime(self) -> None:
        cfg = SimpleNamespace(stale_hours=24, vcs="none")
        code = self.base / "code"
        write_text(code / "src" / "a.c", "a\n")
        ws = SimpleNamespace(code_root=code)
        packet = SimpleNamespace(files_allowed=["src/*.c"])
        claim = {"claimed_at": "2026-12-29T00:00:00+00:00", "workdir": ""}
        now = dt.datetime.fromisoformat("2026-12-31T00:00:00+00:00")
        claimed_epoch = dt.datetime.fromisoformat("2026-12-29T00:00:00+00:00").timestamp()

        os.utime(code / "src" / "a.c", (claimed_epoch - 3600, claimed_epoch - 3600))
        self.assertTrue(is_stale(claim, cfg, ws, packet, now))

        os.utime(code / "src" / "a.c", (claimed_epoch + 3600, claimed_epoch + 3600))
        self.assertFalse(is_stale(claim, cfg, ws, packet, now))

        (code / "src" / "a.c").unlink()
        self.assertTrue(is_stale(claim, cfg, ws, packet, now))

    def test_git_uses_commit_time(self) -> None:
        cfg = SimpleNamespace(stale_hours=24, vcs="git")
        pr = make_planning_root(self.base, vcs="git", isolation="worktree")
        workdir = self.base / "work"
        workdir.mkdir()
        git(["init", "-b", "main"], workdir)
        git(["config", "user.name", "Relay Test"], workdir)
        git(["config", "user.email", "relay-test@example.com"], workdir)
        write_text(workdir / "a.txt", "a\n")
        git(["add", "-A"], workdir)
        git(["commit", "-m", "work"], workdir)
        ws = SimpleNamespace(code_root=workdir)
        now = dt.datetime.now(dt.timezone.utc) + dt.timedelta(days=3)
        claim = {"claimed_at": "2020-01-01T00:00:00+00:00", "workdir": str(workdir)}
        self.assertFalse(is_stale(claim, cfg, ws, None, now))

        missing = {"claimed_at": "2020-01-01T00:00:00+00:00", "workdir": str(self.base / "missing")}
        self.assertTrue(is_stale(missing, cfg, ws, None, now))


if __name__ == "__main__":
    unittest.main()
