from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from relaylib import config as config_mod
from relaylib.config import Config, validate
from relaylib.util import RelayError


class ConfigTests(unittest.TestCase):
    def test_default_config_is_valid(self) -> None:
        cfg = validate(config_mod.default_config("demo"))
        self.assertEqual(cfg.project, "demo")
        self.assertEqual(cfg.vcs, "none")
        self.assertEqual(cfg.isolation, "inplace")
        self.assertEqual(cfg.lock_backend, "lockfile")
        self.assertEqual(cfg.warnings, [])
        self.assertIn("H2", cfg.human_gates)

    def test_unknown_key_warns(self) -> None:
        raw = config_mod.default_config("demo")
        raw["mystery"] = True
        raw["workspace"]["mystery2"] = True
        cfg = validate(raw)
        self.assertIn("unknown config key mystery", cfg.warnings)
        self.assertIn("unknown config key workspace.mystery2", cfg.warnings)

    def test_missing_required_key(self) -> None:
        raw = config_mod.default_config("demo")
        del raw["roles"]
        with self.assertRaises(RelayError) as ctx:
            validate(raw)
        self.assertEqual(ctx.exception.exit_code, 2)

    def test_invalid_vcs_isolation_combination(self) -> None:
        raw = config_mod.default_config("demo")
        raw["workspace"]["vcs"] = "git"
        raw["workspace"]["isolation"] = "copy"
        with self.assertRaises(RelayError) as ctx:
            validate(raw)
        self.assertEqual(ctx.exception.exit_code, 2)

    def test_invalid_enum(self) -> None:
        raw = config_mod.default_config("demo")
        raw["lock"]["backend"] = "magic"
        with self.assertRaises(RelayError):
            validate(raw)

    def test_absolute_path_rejected(self) -> None:
        raw = config_mod.default_config("demo")
        raw["workspace"]["code_root"] = "/abs/tree"
        with self.assertRaises(RelayError) as ctx:
            validate(raw)
        self.assertIn("relative", ctx.exception.message)

    def test_human_gates_must_include_h2(self) -> None:
        raw = config_mod.default_config("demo")
        raw["human_gates"] = ["H1"]
        with self.assertRaises(RelayError):
            validate(raw)

    def test_human_approvers_format(self) -> None:
        raw = config_mod.default_config("demo")
        raw["human_approvers"] = ["Bad Format"]
        with self.assertRaises(RelayError):
            validate(raw)
        raw["human_approvers"] = ["Reviewer <reviewer@example.com>"]
        cfg = validate(raw)
        self.assertEqual(cfg.human_approvers, ["Reviewer <reviewer@example.com>"])

    def test_registry_overrides_workspace(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp).resolve()
            raw = config_mod.default_config("demo")
            raw["workspace"]["code_root"] = "../code"
            cfg = validate(raw)
            pr = base / "plans/demo"
            code = base / "code"
            worktrees = base / "wt"
            ws = config_mod.resolve_workspace(
                cfg, pr, {"code_root": str(code), "worktree_base": str(worktrees)}
            )
            self.assertEqual(ws.code_root, code.resolve())
            self.assertEqual(ws.worktree_base, worktrees.resolve())

    def test_integrate_default_for_multigit(self) -> None:
        raw = config_mod.default_config("demo")
        raw["workspace"]["vcs"] = "repo-multigit"
        raw["workspace"]["isolation"] = "repo-start"
        del raw["workspace"]["integrate"]
        cfg = validate(raw)
        self.assertEqual(cfg.integrate, "gerrit")


if __name__ == "__main__":
    unittest.main()
