from __future__ import annotations

import os
import random
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from relaylib import config
from relaylib.lint import Linter
from support import standard_project

TEMPLATES = Path(__file__).resolve().parents[2] / "relaylib" / "templates" / "tools" / "relay"
RELAY_DIR = Path(__file__).resolve().parents[2]


class L11IndexTests(unittest.TestCase):
    """The indexed L11 must find exactly the pairs of the original pairwise check."""

    def test_indexed_pairs_match_pairwise(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            pr = standard_project(Path(tmp), commit=False)
            (pr / "src" / "a").mkdir(parents=True)
            for name in ("x.c", "y.c", "z.h"):
                (pr / "src" / "a" / name).write_text("x\n", encoding="utf-8")
            cfg = config.load(pr)
            linter = Linter(pr, cfg, config.resolve_workspace(cfg, pr, {}), "linux")
            pool = ["src/a/x.c", "src/a/*.c", "src/a/z.h", "src/b/new.c", "src/b/*", "src/*",
                    "lib/q.c", "lib/qq*", "docs/n.md", "src/a/y.c", "src/bx/k.c"]
            rng = random.Random(7)
            for _ in range(40):
                allowed = [rng.sample(pool, rng.randint(1, 3)) for _ in range(8)]
                expected = sorted(
                    (i, j) for i in range(8) for j in range(i + 1, 8)
                    if linter._patterns_overlap(allowed[i], allowed[j])
                )
                self.assertEqual(linter._overlapping_pairs(allowed), expected, allowed)


@unittest.skipIf(os.name == "nt", "POSIX launcher")
class SharedLauncherTests(unittest.TestCase):
    def test_project_launcher_uses_relay_tool(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            launcher = Path(tmp) / "relay"
            shutil.copyfile(TEMPLATES / "relay", launcher)
            launcher.chmod(0o755)
            env = {k: v for k, v in os.environ.items() if k != "RELAY_TOOL"}
            missing = subprocess.run([str(launcher), "--version"], capture_output=True, text=True, env=env)
            self.assertEqual(missing.returncode, 3)
            self.assertIn("RELAY_TOOL", missing.stderr)
            env["RELAY_TOOL"] = str(RELAY_DIR)
            ok = subprocess.run([str(launcher), "--version"], capture_output=True, text=True, env=env)
            self.assertEqual(ok.returncode, 0, ok.stderr)
            self.assertIn("relay", ok.stdout)

    def test_repo_launchers_match_templates(self) -> None:
        for name in ("relay", "relay.cmd", "relay.ps1"):
            def norm(path: Path) -> bytes:
                return path.read_bytes().replace(b"\r\n", b"\n")

            self.assertEqual(norm(RELAY_DIR / name), norm(TEMPLATES / name), name)


if __name__ == "__main__":
    unittest.main()
