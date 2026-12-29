from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from relaylib import config
from relaylib.util import RelayError, current_os
from relaylib.vcs import make_vcs
from support import git, init_repo, make_planning_root, write_config, write_text


def packet() -> SimpleNamespace:
    return SimpleNamespace(
        projects=["vendor/a", "vendor/b"],
        files_allowed=["vendor/a/src/x.c", "vendor/b/src/y.c"],
    )


class RepoVcsTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.base = Path(self.tmp.name)

    def project(self, isolation: str):
        pr = make_planning_root(self.base, vcs="repo-multigit", isolation=isolation, commit=False)
        raw = config.default_config("demo")
        raw["workspace"]["vcs"] = "repo-multigit"
        raw["workspace"]["isolation"] = isolation
        raw["workspace"]["code_root"] = "../code"
        raw["workspace"]["integrate"] = "merge"
        write_config(pr, raw)
        code = self.base / "code"
        for name in ("vendor/a", "vendor/b"):
            write_text(code / name / "src" / "keep.c", "keep\n")
            init_repo(code / name)
        cfg = config.load(pr)
        ws = config.resolve_workspace(cfg, pr, {})
        return pr, code, cfg, ws

    @unittest.skipIf(current_os() != "windows", "Windows-only SR-VCS-7 guard")
    def test_windows_rejects_repo_multigit(self) -> None:
        pr, code, cfg, ws = self.project("repo-start")
        with self.assertRaises(RelayError) as ctx:
            make_vcs(pr, cfg, ws)
        self.assertEqual(ctx.exception.exit_code, 3)
        self.assertIn("Linux", ctx.exception.message)

    @unittest.skipIf(current_os() == "windows", "repo-multigit execution is Linux-only")
    def test_copy_changed_files_are_projects_prefixed(self) -> None:
        pr, code, cfg, ws = self.project("copy")
        vcs = make_vcs(pr, cfg, ws)
        workdir = vcs.prepare("add-x/T-01", packet())
        self.addCleanup(lambda: vcs.cleanup("add-x/T-01", workdir) if workdir.exists() else None)
        self.assertTrue((workdir / "vendor/a").is_dir())
        self.assertFalse((workdir / "other").exists())
        write_text(workdir / "vendor/a/src/x.c", "a\n")
        write_text(workdir / "vendor/b/src/y.c", "b\n")
        self.assertEqual(
            vcs.changed_files(workdir, packet()),
            ["vendor/a/src/x.c", "vendor/b/src/y.c"],
        )
        self.assertEqual(
            git(["rev-parse", "--abbrev-ref", "HEAD"], workdir / "vendor/a").stdout.strip(),
            "task-add-x-T-01",
        )
        vcs.cleanup("add-x/T-01", workdir)
        self.assertFalse(workdir.exists())

    @unittest.skipIf(current_os() == "windows", "repo-multigit execution is Linux-only")
    def test_repo_start_uses_repo_stub_and_prefixes(self) -> None:
        pr, code, cfg, ws = self.project("repo-start")
        bin_dir = self.base / "bin"
        bin_dir.mkdir()
        stub = bin_dir / "repo"
        stub.write_text(
            "#!/bin/sh\nbranch=\"$2\"\nshift 2\nfor project in \"$@\"; do\n"
            "  git -C \"$project\" checkout -b \"$branch\" >/dev/null 2>&1 || "
            "git -C \"$project\" checkout \"$branch\" >/dev/null 2>&1\ndone\n",
            encoding="utf-8",
            newline="\n",
        )
        stub.chmod(0o755)
        old_path = os.environ.get("PATH", "")
        os.environ["PATH"] = str(bin_dir) + os.pathsep + old_path
        self.addCleanup(lambda: os.environ.__setitem__("PATH", old_path))

        vcs = make_vcs(pr, cfg, ws)
        workdir = vcs.prepare("add-x/T-01", packet())
        self.assertEqual(workdir, code.resolve())
        self.assertEqual(
            git(["rev-parse", "--abbrev-ref", "HEAD"], code / "vendor/a").stdout.strip(),
            "task-add-x-T-01",
        )
        write_text(code / "vendor/a" / "src" / "x.c", "a\n")
        self.assertEqual(vcs.changed_files(code, packet()), ["vendor/a/src/x.c"])
        self.assertEqual(vcs.messages(code, packet()), ["init", "init"])


if __name__ == "__main__":
    unittest.main()
