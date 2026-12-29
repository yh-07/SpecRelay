from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from relaylib import config, docs, state
from support import (
    add_change,
    design_text,
    git,
    make_planning_root,
    packet_text,
    standard_project,
    write_text,
)


class StateTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.base = Path(self.tmp.name)
        self.pr = standard_project(self.base)
        self.cfg = config.load(self.pr)

    def _claim(self, key: str, **extra: object) -> None:
        data = {
            "key": key,
            "agent": "tester",
            "role": "executor",
            "host": "host",
            "os": "windows",
            "claimed_at": "2026-12-29T10:00:00+00:00",
            "workdir": "",
            "isolation": "inplace",
            "branch": "",
            "snapshot": "",
            "blocked": "",
            "submitted_at": "",
        }
        data.update(extra)
        write_text(
            self.pr / "claims" / (key.replace("/", "__") + ".json"),
            json.dumps(data) + "\n",
        )

    def test_ready_and_pending(self) -> None:
        states = state.state_by_key(state.build_states(self.pr, self.cfg, "windows"))
        self.assertEqual(states["add-x/T-01"].status, state.READY)
        self.assertEqual(states["add-x/T-02"].status, state.PENDING)
        self.assertIn("T-01", states["add-x/T-02"].reason)

    def test_done_unblocks_dependent(self) -> None:
        write_text(
            docs.tasks_file(self.pr, "add-x"),
            "## Tasks\n- [x] T-01 Add A\n- [ ] T-02 Add B\n",
        )
        states = state.state_by_key(state.build_states(self.pr, self.cfg, "windows"))
        self.assertEqual(states["add-x/T-01"].status, state.DONE)
        self.assertEqual(states["add-x/T-02"].status, state.READY)

    def test_claim_states(self) -> None:
        self._claim("add-x/T-01")
        states = state.state_by_key(state.build_states(self.pr, self.cfg, "windows"))
        self.assertEqual(states["add-x/T-01"].status, state.CLAIMED)

        self._claim("add-x/T-01", submitted_at="2026-12-29T11:00:00+00:00")
        states = state.state_by_key(state.build_states(self.pr, self.cfg, "windows"))
        self.assertEqual(states["add-x/T-01"].status, state.SUBMITTED)

        self._claim("add-x/T-01", blocked="which API?")
        states = state.state_by_key(state.build_states(self.pr, self.cfg, "windows"))
        self.assertEqual(states["add-x/T-01"].status, state.BLOCKED)
        self.assertEqual(states["add-x/T-01"].reason, "which API?")

    def test_os_filter(self) -> None:
        packet = packet_text("T-01", "Add A", os_list=["linux"])
        write_text(docs.change_dir(self.pr, "add-x") / "packets" / "T-01.md", packet)
        states = state.state_by_key(state.build_states(self.pr, self.cfg, "windows"))
        self.assertEqual(states["add-x/T-01"].status, state.PENDING)
        self.assertIn("linux", states["add-x/T-01"].reason)

    def test_missing_packet_is_pending(self) -> None:
        (docs.change_dir(self.pr, "add-x") / "packets" / "T-02.md").unlink()
        states = state.state_by_key(state.build_states(self.pr, self.cfg, "windows"))
        self.assertEqual(states["add-x/T-02"].status, state.PENDING)
        self.assertEqual(states["add-x/T-02"].reason, "packet missing")

    def test_blocked_from_newer_commit_wins(self) -> None:
        workdir = self.base / "work"
        workdir.mkdir()
        git(["init", "-b", "main"], workdir)
        git(["config", "user.name", "Relay Test"], workdir)
        git(["config", "user.email", "relay-test@example.com"], workdir)
        write_text(workdir / "a.txt", "a\n")
        git(["add", "-A"], workdir)
        git(["commit", "-m", "BLOCKED: which API?"], workdir)
        claim = state.Claim(
            path=self.pr / "claims" / "add-x__T-01.json",
            key="add-x/T-01",
            data={"claimed_at": "2000-01-01T00:00:00+00:00", "blocked": "stale note", "workdir": str(workdir)},
        )
        self.assertEqual(state.blocked_reason(claim), "which API?")

        write_text(workdir / "b.txt", "b\n")
        git(["add", "-A"], workdir)
        git(["commit", "-m", "add-x/T-01: add A"], workdir)
        self.assertEqual(state.blocked_reason(claim), "")

    def test_future_claim_uses_claim_blocked(self) -> None:
        workdir = self.base / "work2"
        workdir.mkdir()
        git(["init", "-b", "main"], workdir)
        git(["config", "user.name", "Relay Test"], workdir)
        git(["config", "user.email", "relay-test@example.com"], workdir)
        write_text(workdir / "a.txt", "a\n")
        git(["add", "-A"], workdir)
        git(["commit", "-m", "init"], workdir)
        claim = state.Claim(
            path=self.pr / "claims" / "add-x__T-01.json",
            key="add-x/T-01",
            data={"claimed_at": "2099-01-01T00:00:00+00:00", "blocked": "note", "workdir": str(workdir)},
        )
        self.assertEqual(state.blocked_reason(claim), "note")


if __name__ == "__main__":
    unittest.main()
