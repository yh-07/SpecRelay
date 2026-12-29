from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
import warnings
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from relaylib import config
from relaylib.config import Workspace
from relaylib.lock import make_backend
from support import RELAY_DIR, git, init_repo, make_planning_root, write_text

HELPER = RELAY_DIR / "tests" / "lock_helper.py"
KEY = "add-x/T-01"


def claim_json() -> str:
    return json.dumps(
        {
            "key": KEY,
            "agent": "test",
            "role": "executor",
            "host": "test-host",
            "os": "windows",
            "claimed_at": "2026-12-29T10:00:00+00:00",
            "workdir": "",
            "isolation": "inplace",
            "branch": "",
            "snapshot": "",
            "blocked": "",
            "submitted_at": "",
        }
    )


def start(pr: Path, code: Path) -> subprocess.Popen[str]:
    env = dict(os.environ)
    env.pop("RELAY_PROJECT", None)
    return subprocess.Popen(
        [sys.executable, str(HELPER), str(pr), str(code), KEY, claim_json()],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=env,
    )


def finish(proc: subprocess.Popen[str]) -> dict:
    out, err = proc.communicate(timeout=180)
    lines = [line for line in out.splitlines() if line.strip()]
    if not lines:
        raise AssertionError(f"helper produced no output; stderr={err!r}")
    return json.loads(lines[-1])


class LockBackendTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.base = Path(self.tmp.name)

    def _backend(self, pr: Path, code: Path):
        cfg = config.load(pr)
        ws = Workspace(
            code_root=code,
            worktree_base=code,
            vcs=cfg.vcs,
            isolation=cfg.isolation,
            integrate=cfg.integrate,
        )
        return cfg, ws, make_backend(pr, cfg, ws)

    def test_i3_lockfile_concurrent_acquire(self) -> None:
        pr = make_planning_root(self.base)
        first = start(pr, pr)
        second = start(pr, pr)
        results = [finish(first), finish(second)]
        self.assertEqual(sum(1 for result in results if result.get("ok") is True), 1, results)
        self.assertEqual(sum(1 for result in results if result.get("ok") is False), 1, results)

        _, _, backend = self._backend(pr, pr)
        backend.release(KEY)
        self.assertTrue(backend.acquire(KEY, {"key": KEY, "claimed_at": "2026-12-29T11:00:00+00:00"}))

    def test_i1_git_branch_concurrent_and_release_keeps_branch(self) -> None:
        pr = make_planning_root(
            self.base,
            vcs="git",
            isolation="worktree",
            lock_backend="git-branch",
            commit=False,
        )
        init_repo(pr)
        code = self.base / "code"
        code.mkdir()
        git(["init", "-b", "main"], code)
        git(["config", "user.name", "Relay Test"], code)
        git(["config", "user.email", "relay-test@example.com"], code)
        write_text(code / "a.txt", "a\n")
        git(["add", "-A"], code)
        git(["commit", "-m", "init"], code)
        git(["branch", "task/add-x/T-01"], code)

        first = start(pr, code)
        second = start(pr, code)
        results = [finish(first), finish(second)]
        self.assertEqual(sum(1 for result in results if result.get("ok") is True), 1, results)

        ref = "refs/relay/locks/add-x/T-01"
        self.assertEqual(git(["show-ref", "--verify", ref], code, check=False).returncode, 0)
        _, _, backend = self._backend(pr, code)
        backend.release(KEY)
        self.assertNotEqual(git(["show-ref", "--verify", ref], code, check=False).returncode, 0)
        branches = git(["branch", "--list", "task/add-x/T-01"], code).stdout
        self.assertIn("task/add-x/T-01", branches)
        self.assertTrue(backend.acquire(KEY, {"key": KEY, "claimed_at": "2026-12-29T11:00:00+00:00"}))

    def test_i2_planning_git_two_clones_concurrent(self) -> None:
        bare = self.base / "remote.git"
        git(["init", "--bare", "-b", "main", str(bare)], self.base)
        seed = make_planning_root(self.base, lock_backend="planning-git", commit=False)
        init_repo(seed)
        git(["remote", "add", "origin", str(bare)], seed)

        hook = bare / "hooks" / "pre-receive"
        write_text(hook, "#!/bin/sh\nsleep 1\n")
        os.chmod(hook, 0o755)
        push = git(["push", "-u", "origin", "main"], seed, check=False)
        if push.returncode != 0:
            hook.unlink(missing_ok=True)
            warnings.warn("S-6 fallback: pre-receive hook is not executable; using the serialized race simulation")
            push = git(["push", "-u", "origin", "main"], seed, check=False)
            self.assertEqual(push.returncode, 0, push.stderr)

        clones = []
        for name in ("clone-a", "clone-b"):
            target = self.base / name
            git(["clone", str(bare), str(target)], self.base)
            git(["config", "user.name", "Relay Test"], target)
            git(["config", "user.email", "relay-test@example.com"], target)
            clones.append(target)

        first = start(clones[0], clones[0])
        second = start(clones[1], clones[1])
        results = [finish(first), finish(second)]
        self.assertEqual(sum(1 for result in results if result.get("ok") is True), 1, results)
        self.assertEqual(sum(1 for result in results if result.get("ok") is False), 1, results)

        remote_claim = git(["show", "main:claims/add-x__T-01.json"], bare, check=False)
        self.assertEqual(remote_claim.returncode, 0, remote_claim.stderr)
        for clone in clones:
            self.assertEqual(git(["status", "--porcelain"], clone).stdout.strip(), "")
            ahead = git(["rev-list", "--count", "@{u}..HEAD"], clone).stdout.strip()
            self.assertEqual(ahead, "0", f"{clone} has local commits after a failed acquire")

        winner = next(clone for clone in clones if results[clones.index(clone)].get("ok") is True)
        _, _, backend = self._backend(winner, winner)
        backend.release(KEY)
        loser = clones[1] if clones[0] == winner else clones[0]
        _, _, loser_backend = self._backend(loser, loser)
        self.assertTrue(loser_backend.acquire(KEY, {"key": KEY, "claimed_at": "2026-12-29T11:00:00+00:00"}))


if __name__ == "__main__":
    unittest.main()
