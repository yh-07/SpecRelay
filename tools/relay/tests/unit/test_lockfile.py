from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from relaylib import config, state
from relaylib.lock.lockfile import LockfileLock
from relaylib.util import RelayError
from support import make_planning_root, standard_project


class LockfileTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.base = Path(self.tmp.name)
        self.pr = make_planning_root(self.base)
        self.cfg = config.load(self.pr)
        self.ws = config.resolve_workspace(self.cfg, self.pr, {})
        self.lock = LockfileLock(self.pr, self.cfg, self.ws)
        self.key = "add-x/T-01"
        self.claim = {"key": self.key, "claimed_at": "2026-12-29T10:00:00+00:00"}

    def test_acquire_once(self) -> None:
        self.assertTrue(self.lock.acquire(self.key, self.claim))
        self.assertFalse(self.lock.acquire(self.key, self.claim))
        data = self.lock.get(self.key)
        assert data is not None
        self.assertEqual(data["key"], self.key)
        self.assertEqual(list(self.lock.list()), [self.key])

    def test_update_and_release(self) -> None:
        self.assertTrue(self.lock.acquire(self.key, self.claim))
        self.lock.update(self.key, submitted_at="2026-12-29T11:00:00+00:00")
        data = self.lock.get(self.key)
        assert data is not None
        self.assertEqual(data["submitted_at"], "2026-12-29T11:00:00+00:00")
        self.lock.release(self.key)
        self.assertIsNone(self.lock.get(self.key))
        self.lock.release(self.key)  # idempotent
        self.assertTrue(self.lock.acquire(self.key, {"key": self.key, "blocked": ""}))

    def test_r3_blocked_release_reclaim_is_claimed(self) -> None:
        pr = standard_project(self.base / "r3")
        cfg = config.load(pr)
        ws = config.resolve_workspace(cfg, pr, {})
        lock = LockfileLock(pr, cfg, ws)
        key = "add-x/T-01"
        self.assertTrue(
            lock.acquire(
                key,
                {
                    "key": key,
                    "claimed_at": "2026-12-29T10:00:00+00:00",
                    "workdir": "",
                    "blocked": "which API?",
                },
            )
        )
        states = state.state_by_key(state.build_states(pr, cfg, "windows"))
        self.assertEqual(states[key].status, state.BLOCKED)

        lock.release(key)
        self.assertTrue(lock.acquire(key, {"key": key, "claimed_at": "2026-12-29T11:00:00+00:00", "blocked": ""}))
        states = state.state_by_key(state.build_states(pr, cfg, "windows"))
        self.assertEqual(states[key].status, state.CLAIMED)
        self.assertEqual(states[key].reason, "")

    def test_x7_network_path(self) -> None:
        lock = LockfileLock(Path(r"\\server\share\relay"), self.cfg, self.ws)
        with self.assertRaises(RelayError) as ctx:
            lock.acquire(self.key, self.claim)
        self.assertEqual(ctx.exception.exit_code, 3)
        self.assertIn("planning-git", ctx.exception.message)


if __name__ == "__main__":
    unittest.main()
