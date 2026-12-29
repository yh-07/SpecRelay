from __future__ import annotations

import contextlib
import io
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from relaylib import config
from relaylib.util import RelayError
from relaylib.vcs import make_vcs
from relaylib.vcs.base import snapshot_path
from support import git, init_repo, make_planning_root, write_config, write_text


def packet(*files: str) -> SimpleNamespace:
    return SimpleNamespace(files_allowed=list(files))


class VcsTestBase(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.base = Path(self.tmp.name)

    def project(self, vcs: str, isolation: str) -> tuple[Path, Path, object, object]:
        pr = make_planning_root(self.base, vcs=vcs, isolation=isolation, commit=False)
        raw = config.default_config("demo")
        raw["workspace"]["vcs"] = vcs
        raw["workspace"]["isolation"] = isolation
        raw["workspace"]["code_root"] = "../code"
        write_config(pr, raw)
        init_repo(pr)
        cr = self.base / "code"
        write_text(cr / "src" / "a.c", "a\n")
        write_text(cr / "src" / "b.c", "b\n")
        init_repo(cr)
        cfg = config.load(pr)
        ws = config.resolve_workspace(cfg, pr, {})
        return pr, cr, cfg, ws

    def backend(self, vcs: str, isolation: str):
        pr, cr, cfg, ws = self.project(vcs, isolation)
        return make_vcs(pr, cfg, ws), pr, cr, cfg, ws


class GitVcsTests(VcsTestBase):
    def test_worktree_prepare_commit_and_cleanup(self) -> None:
        vcs, pr, cr, cfg, ws = self.backend("git", "worktree")
        key = "add-x/T-01"
        workdir = vcs.prepare(key, packet("src/a.c"))
        self.assertTrue(workdir.is_dir())
        self.assertNotEqual(workdir, cr)
        branch = git(["rev-parse", "--abbrev-ref", "HEAD"], workdir).stdout.strip()
        self.assertEqual(branch, "task/add-x/T-01")

        write_text(workdir / "src" / "a.c", "changed\n")
        write_text(workdir / "src" / "new.c", "new\n")
        self.assertEqual(vcs.changed_files(workdir, packet("src/a.c")), ["src/a.c", "src/new.c"])
        git(["add", "-A"], workdir)
        git(["commit", "-m", "task work"], workdir)
        self.assertEqual(vcs.last_message(workdir), "task work")

        vcs.integrate(key, workdir, packet("src/a.c"))
        self.assertEqual((cr / "src" / "a.c").read_text(encoding="utf-8"), "changed\n")
        vcs.cleanup(key, workdir)
        self.assertFalse(workdir.exists())
        self.assertEqual(git(["branch", "--list", "task/add-x/T-01"], cr).stdout.strip(), "task/add-x/T-01")
        vcs.delete_branch(key, workdir)
        self.assertEqual(git(["branch", "--list", "task/add-x/T-01"], cr).stdout.strip(), "")

    def test_worktree_rename_takes_new_path(self) -> None:
        vcs, pr, cr, cfg, ws = self.backend("git", "worktree")
        workdir = vcs.prepare("add-x/T-02", packet("src/*.c"))
        git(["mv", "src/a.c", "src/renamed.c"], workdir)
        changed = vcs.changed_files(workdir, packet("src/*.c"))
        self.assertEqual(changed, ["src/renamed.c"])

    def test_worktree_reuses_existing_branch(self) -> None:
        vcs, pr, cr, cfg, ws = self.backend("git", "worktree")
        key = "add-x/T-03"
        workdir = vcs.prepare(key, packet("src/*.c"))
        vcs.cleanup(key, workdir)
        out = io.StringIO()
        err = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            again = vcs.prepare(key, packet("src/*.c"))
        self.assertTrue(again.is_dir())
        self.assertIn("reusing existing branch", err.getvalue())
        self.assertEqual(git(["rev-parse", "--abbrev-ref", "HEAD"], again).stdout.strip(), "task/" + key)

    def test_inplace_requires_clean_code_root(self) -> None:
        vcs, pr, cr, cfg, ws = self.backend("git", "inplace")
        self.assertEqual(vcs.prepare("add-x/T-04", packet("src/*.c")), cr.resolve())
        write_text(cr / "src" / "dirty.c", "dirty\n")
        with self.assertRaises(RelayError) as ctx:
            vcs.prepare("add-x/T-05", packet("src/*.c"))
        self.assertEqual(ctx.exception.exit_code, 1)
        self.assertIn("clean", ctx.exception.message)


class NoneVcsTests(VcsTestBase):
    def test_inplace_snapshot_detects_in_scope_and_out_of_scope_files(self) -> None:
        vcs, pr, cr, cfg, ws = self.backend("none", "inplace")
        key = "add-x/T-01"
        workdir = vcs.prepare(key, packet("src/*.c"))
        self.assertEqual(workdir, cr.resolve())
        self.assertTrue(snapshot_path(pr, key).is_file())

        self.assertEqual(vcs.changed_files(workdir, packet("src/*.c")), [])
        write_text(cr / "src" / "a.c", "changed\n")
        write_text(cr / "src" / "new.c", "new\n")
        write_text(cr / "src" / "out-of-scope.txt", "nope\n")
        self.assertEqual(
            vcs.changed_files(workdir, packet("src/*.c")),
            ["src/a.c", "src/new.c", "src/out-of-scope.txt"],
        )
        vcs.cleanup(key, workdir)
        self.assertTrue(cr.is_dir())

    def test_copy_prepare_edit_integrate_cleanup(self) -> None:
        vcs, pr, cr, cfg, ws = self.backend("none", "copy")
        key = "add-x/T-02"
        workdir = vcs.prepare(key, packet("src/*.c"))
        self.assertTrue(workdir.is_dir())
        self.assertNotEqual(workdir, cr)
        self.assertTrue((workdir / "src" / "a.c").is_file())
        self.addCleanup(lambda: vcs.cleanup(key, workdir) if workdir.exists() else None)

        write_text(workdir / "src" / "a.c", "copy edit\n")
        self.assertEqual(vcs.changed_files(workdir, packet("src/*.c")), ["src/a.c"])
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            vcs.integrate(key, workdir, packet("src/*.c"))
        self.assertIn("copy back: src/a.c", out.getvalue())
        self.assertEqual((cr / "src" / "a.c").read_text(encoding="utf-8"), "a\n")

        vcs.cleanup(key, workdir)
        self.assertFalse(workdir.exists())

    def test_copy_refuses_existing_workdir(self) -> None:
        vcs, pr, cr, cfg, ws = self.backend("none", "copy")
        key = "add-x/T-03"
        workdir = vcs.prepare(key, packet("src/*.c"))
        self.addCleanup(lambda: vcs.cleanup(key, workdir) if workdir.exists() else None)
        with self.assertRaises(RelayError) as ctx:
            vcs.prepare(key, packet("src/*.c"))
        self.assertEqual(ctx.exception.exit_code, 1)


if __name__ == "__main__":
    unittest.main()
