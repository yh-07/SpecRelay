from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from support import RELAY_PY, git, make_planning_root, parse_json, run_relay


class CliTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.base = Path(self.tmp.name)
        self.home = self.base / "home"
        self.pr = make_planning_root(self.base)

    def test_version(self) -> None:
        result = run_relay(["--version"], self.base, self.home)
        self.assertEqual(result.returncode, 0, result.stderr)
        from relaylib import __version__
        self.assertEqual(__version__, "1.5.0")
        self.assertIn(f"relay {__version__}", result.stdout)

    def test_register_then_duplicate_requires_force(self) -> None:
        first = run_relay(["register", "demo", "--planning-root", str(self.pr)], self.base, self.home)
        self.assertEqual(first.returncode, 0, first.stderr)
        self.assertIn("registered demo", first.stdout)

        again = run_relay(["register", "demo", "--planning-root", str(self.pr)], self.base, self.home)
        self.assertEqual(again.returncode, 2)
        self.assertIn("already registered", again.stderr)
        self.assertIn("--force", again.stderr)

        forced = run_relay(
            ["register", "demo", "--planning-root", str(self.pr), "--force"], self.base, self.home
        )
        self.assertEqual(forced.returncode, 0, forced.stderr)

    def test_register_outside_planning_root_errors(self) -> None:
        empty = self.base / "empty"
        empty.mkdir()
        result = run_relay(["register", "demo"], empty, self.home)
        self.assertEqual(result.returncode, 2)
        self.assertIn("planning root", result.stderr)

    def test_doctor_json_and_project_resolution(self) -> None:
        code = self.base / "code"
        code.mkdir()
        reg = run_relay(
            ["register", "demo", "--planning-root", str(self.pr), "--code-root", str(code)],
            self.base,
            self.home,
        )
        self.assertEqual(reg.returncode, 0, reg.stderr)
        result = run_relay(["doctor", "--json"], code, self.home)
        payload = parse_json(result)
        self.assertEqual(payload["relay_output"], 1)
        self.assertEqual(payload["project"], "demo")
        self.assertEqual(Path(payload["planning_root"]), self.pr.resolve())
        # OpenSpec is not installed in this environment, so doctor must report a failure.
        self.assertGreaterEqual(payload["failed"], 1)
        self.assertEqual(result.returncode, 1)

    def test_unknown_project_exit_code(self) -> None:
        result = run_relay(["doctor", "--project", "nope", "--json"], self.base, self.home)
        self.assertEqual(result.returncode, 2)
        payload = parse_json(result)
        self.assertEqual(payload["exit_code"], 2)
        self.assertIn("unknown project", payload["error"])

    def test_doctor_inside_linked_worktree_uses_main_planning_root(self) -> None:
        main = self.pr.resolve()
        wt = self.base / "wt"
        git(["worktree", "add", "-b", "task/T-01", str(wt), "main"], main)
        result = run_relay(["doctor", "--json"], wt, self.home)
        payload = parse_json(result)
        self.assertEqual(Path(payload["planning_root"]), main)

    def test_utf8_output(self) -> None:
        name = "相机—✓"
        env = dict(os.environ)
        env["RELAY_HOME"] = str(self.home)
        env.pop("RELAY_PROJECT", None)
        result = subprocess.run(
            [sys.executable, str(RELAY_PY), "register", name, "--planning-root", str(self.pr)],
            cwd=str(self.base),
            capture_output=True,
            timeout=180,
            env=env,
        )
        self.assertEqual(result.returncode, 0, result.stderr.decode("utf-8", "replace"))
        stdout = result.stdout.decode("utf-8")  # strict: must be valid UTF-8
        self.assertIn(name, stdout)
        registry = json.loads((self.home / "projects.json").read_text(encoding="utf-8"))
        self.assertIn(name, registry["projects"])


if __name__ == "__main__":
    unittest.main()
