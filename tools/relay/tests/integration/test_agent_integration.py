"""relay init/update/deinit agent integration (SR-INST) and workspace.base_branch."""
from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from relaylib import config, integration  # noqa: E402
from relaylib.util import RelayError  # noqa: E402
from relaylib.vcs import make_vcs  # noqa: E402
from support import git, init_repo, make_planning_root, parse_json, run_relay, write_config, write_text  # noqa: E402
from types import SimpleNamespace  # noqa: E402

SKILLS = integration.skill_names()


class AgentIntegrationTests(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.home = self.base / "home"
        self.home.mkdir()
        self.env = {"HOME": str(self.home), "USERPROFILE": str(self.home)}
        self.pr = self.base / "plan"
        self.cr = self.base / "code"
        write_text(self.cr / "src" / "a.c", "a\n")
        init_repo(self.cr)
        git(["branch", "dev"], self.cr)

    def relay(self, *args: str, cwd: Path | None = None, ok: bool = True):
        result = run_relay(list(args), cwd or self.base, self.home / ".relay", self.env)
        if ok:
            self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
        return result

    def init(self, *extra: str):
        return self.relay("init", "--project", "demo", "--planning-root", str(self.pr),
                          "--code-root", str(self.cr), "--tools", "claude,codex", *extra)

    def skill_files(self, root: Path) -> list[Path]:
        return [root / d / name / "SKILL.md" for d in (".claude/skills", ".agents/skills") for name in SKILLS]

    def test_init_is_one_command_and_idempotent(self) -> None:
        self.init("--base-branch", "dev")
        cfg = json.loads((self.pr / "tools/relay/config.json").read_text(encoding="utf-8"))
        self.assertEqual(cfg["workspace"]["vcs"], "git")
        self.assertEqual(cfg["workspace"]["isolation"], "worktree")
        self.assertEqual(cfg["workspace"]["base_branch"], "dev")
        registry = json.loads((self.home / ".relay" / "projects.json").read_text(encoding="utf-8"))
        self.assertEqual(Path(registry["projects"]["demo"]["code_root"]), self.cr.resolve())
        self.assertTrue((self.pr / ".git").exists())
        for root in (self.pr, self.cr):
            for path in self.skill_files(root):
                self.assertTrue(path.is_file(), path)
        manifest = json.loads((self.pr / integration.MANIFEST_REL).read_text(encoding="utf-8"))
        self.assertEqual(manifest["tools"], ["claude", "codex"])
        self.assertEqual(len(manifest["files"]), 2 * 2 * len(SKILLS))
        again = parse_json(self.init("--json"))
        statuses = {item["status"] for item in again["files"] if ":" in item["path"] and "skills" in item["path"]}
        self.assertEqual(statuses, {"unchanged"})
        # code root stays clean for relay merge / inplace claims; nothing tracked was edited
        self.assertEqual(git(["status", "--porcelain"], self.cr).stdout.strip(), "")
        exclude = (self.cr / ".git/info/exclude").read_text(encoding="utf-8")
        self.assertIn("/.claude/skills/relay/", exclude)
        doctor = parse_json(self.relay("doctor", "--json", "--project", "demo", ok=False))
        check = [c for c in doctor["checks"] if c["name"] == "agent-skills"][0]
        self.assertEqual(check["status"], "OK")

    def test_update_respects_hand_edits_and_deinit_keeps_planning_data(self) -> None:
        self.init()
        edited = self.cr / ".claude/skills/relay/SKILL.md"
        edited.write_text("my own version\n", encoding="utf-8")
        stale = self.pr / ".agents/skills/relay-docs/SKILL.md"
        stale.write_text("old shipped text\n", encoding="utf-8")
        # simulate an older install: the manifest hash matches the stale file
        mpath = self.pr / integration.MANIFEST_REL
        manifest = json.loads(mpath.read_text(encoding="utf-8"))
        for item in manifest["files"]:
            if item["root"] == "planning" and item["path"] == ".agents/skills/relay-docs/SKILL.md":
                item["sha256"] = integration.sha256("old shipped text\n")
        mpath.write_text(json.dumps(manifest), encoding="utf-8")

        out = self.relay("update", "--project", "demo").stdout
        self.assertIn("skipped", out)
        self.assertEqual(edited.read_text(encoding="utf-8"), "my own version\n")
        self.assertNotEqual(stale.read_text(encoding="utf-8"), "old shipped text\n")

        out = self.relay("deinit", "--project", "demo").stdout
        self.assertIn("kept", out)
        self.assertTrue(edited.is_file())
        self.assertFalse((self.cr / ".agents").exists())
        self.assertFalse((self.pr / ".claude/skills").exists())
        self.assertTrue((self.pr / "tools/relay/config.json").is_file())
        self.assertTrue((self.pr / "openspec").is_dir())
        self.assertTrue(mpath.is_file())  # still records the kept file

        self.relay("deinit", "--project", "demo", "--force", "--unregister")
        self.assertFalse(edited.exists())
        self.assertFalse((self.cr / ".claude").exists())
        self.assertFalse(mpath.exists())
        self.assertNotIn("specrelay", (self.cr / ".git/info/exclude").read_text(encoding="utf-8"))
        registry = json.loads((self.home / ".relay" / "projects.json").read_text(encoding="utf-8"))
        self.assertNotIn("demo", registry["projects"])

    def test_user_scope_installs_into_home(self) -> None:
        self.relay("init", "--project", "demo", "--planning-root", str(self.pr), "--code-root", str(self.cr),
                   "--tools", "codex", "--scope", "user")
        self.assertTrue((self.home / ".agents/skills/relay/SKILL.md").is_file())
        self.assertFalse((self.cr / ".agents").exists())
        self.relay("deinit", "--project", "demo", "--scope", "user")
        self.assertFalse((self.home / ".agents").exists())

    def test_init_refuses_other_project_config_and_registry_clash(self) -> None:
        self.init()
        other = self.base / "plan2"
        result = self.relay("init", "--project", "demo", "--planning-root", str(other), "--tools", "none", ok=False)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("--force", result.stderr + result.stdout)
        result = self.relay("init", "--project", "other", "--planning-root", str(self.pr), "--tools", "none", ok=False)
        self.assertIn("belongs to project 'demo'", result.stderr + result.stdout)

    def test_unknown_tool_rejected(self) -> None:
        with self.assertRaises(RelayError):
            integration.parse_tools("claude,vim")
        self.assertEqual(integration.parse_tools("all"), ["claude", "codex"])
        self.assertEqual(integration.parse_tools("none"), [])


class BaseBranchTests(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)

    def setup_git(self, isolation: str, base_branch: str | None = "dev"):
        pr = make_planning_root(self.base, vcs="git", isolation=isolation, commit=False)
        raw = config.default_config("demo")
        raw["workspace"].update(vcs="git", isolation=isolation, code_root="../code")
        if base_branch:
            raw["workspace"]["base_branch"] = base_branch
        write_config(pr, raw)
        init_repo(pr)
        cr = self.base / "code"
        write_text(cr / "src" / "a.c", "a\n")
        init_repo(cr)
        git(["checkout", "-b", "dev"], cr)
        write_text(cr / "src" / "dev.c", "dev\n")
        git(["add", "-A"], cr)
        git(["commit", "-m", "dev"], cr)
        git(["checkout", "main"], cr)
        cfg = config.load(pr)
        ws = config.resolve_workspace(cfg, pr, {})
        return make_vcs(pr, cfg, ws), cr, ws

    def test_worktree_starts_from_base_branch(self) -> None:
        vcs, cr, ws = self.setup_git("worktree")
        self.assertEqual(ws.base_branch, "dev")
        workdir = vcs.prepare("c1/T-01", SimpleNamespace(files_allowed=["src/x.c"]))
        self.assertTrue((Path(workdir) / "src" / "dev.c").is_file())

    def test_missing_base_branch_is_an_error(self) -> None:
        vcs, cr, ws = self.setup_git("worktree", base_branch="nope")
        with self.assertRaises(RelayError):
            vcs.prepare("c1/T-01", SimpleNamespace(files_allowed=["src/x.c"]))

    def test_inplace_requires_code_root_on_base_branch(self) -> None:
        vcs, cr, ws = self.setup_git("inplace")
        with self.assertRaises(RelayError):
            vcs.prepare("c1/T-01", SimpleNamespace(files_allowed=["src/x.c"]))
        git(["checkout", "dev"], cr)
        self.assertEqual(Path(vcs.prepare("c1/T-01", SimpleNamespace(files_allowed=["src/x.c"]))), cr)

    def test_base_branch_requires_git(self) -> None:
        pr = make_planning_root(self.base, commit=False)
        raw = config.default_config("demo")
        raw["workspace"]["base_branch"] = "dev"
        write_config(pr, raw)
        with self.assertRaises(RelayError):
            config.load(pr)


if __name__ == "__main__":
    unittest.main()
