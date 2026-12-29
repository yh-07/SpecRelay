from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from relaylib import tokens  # noqa: E402
from support import RELAY_PY, write_text  # noqa: E402

TEMPLATES = Path(__file__).resolve().parents[2] / "relaylib" / "templates"
POINTER = "If the current directory has no AGENTS.md"


class InitTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.base = Path(self.tmp.name)
        self.root = self.base / "planning"
        self.root.mkdir()
        self.home = self.base / "home"
        self.home.mkdir()

    def env(self) -> dict[str, str]:
        env = dict(os.environ)
        env["HOME"] = str(self.home)
        env["USERPROFILE"] = str(self.home)
        env["RELAY_HOME"] = str(self.home / ".relay")
        return env

    def run_relay(self, *args: str, stdin: str | None = None) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, str(RELAY_PY), *args],
            cwd=str(self.root),
            env=self.env(),
            input=stdin,
            text=True,
            encoding="utf-8",
            errors="replace",
            capture_output=True,
            timeout=60,
        )

    def test_creates_skeleton_with_lint_clean(self) -> None:
        result = self.run_relay("init", "--project", "demo")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("created  tools/relay/config.json", result.stdout)
        for rel in (
            "AGENTS.md",
            "CLAUDE.md",
            "GEMINI.md",
            ".github/copilot-instructions.md",
            ".gitattributes",
            "docs/DESIGN.md",
            "docs/DECISIONS.md",
            "docs/knowledge/inbox.md",
            "openspec/config.yaml",
            "openspec/schemas/relay/schema.yaml",
            "openspec/schemas/relay/templates/packet.md",
            "tools/relay/procedures/architect.md",
            "tools/relay/procedures/knowledge.md",
            "tools/relay/relay",
            "tools/relay/relay.cmd",
            "tools/relay/relay.ps1",
        ):
            self.assertTrue((self.root / rel).is_file(), rel)
        self.assertTrue((self.root / "claims").is_dir())
        self.assertTrue((self.root / "snapshots").is_dir())

        cfg = json.loads((self.root / "tools/relay/config.json").read_text(encoding="utf-8"))
        self.assertEqual(cfg["workspace"]["vcs"], "none")
        self.assertEqual(cfg["workspace"]["isolation"], "inplace")
        self.assertEqual(cfg["lock"]["backend"], "lockfile")
        agents = (self.root / "AGENTS.md").read_text(encoding="utf-8")
        self.assertIn("demo", agents)
        self.assertNotIn("{{PROJECT}}", agents)

        lint = self.run_relay("lint")
        self.assertEqual(lint.returncode, 0, lint.stdout + lint.stderr)

        gitattrs = (self.root / ".gitattributes").read_text(encoding="utf-8")
        self.assertEqual(gitattrs, "* text=auto eol=lf\n*.cmd text eol=crlf\n*.ps1 text eol=crlf\n")

    def test_never_overwrites_existing_files(self) -> None:
        write_text(self.root / "AGENTS.md", "custom agents\n")
        first = self.run_relay("init", "--project", "demo")
        self.assertEqual(first.returncode, 0, first.stderr)
        self.assertEqual((self.root / "AGENTS.md").read_text(encoding="utf-8"), "custom agents\n")
        self.assertIn("skipped  AGENTS.md", first.stdout)

        config = self.root / "tools/relay/config.json"
        data = json.loads(config.read_text(encoding="utf-8"))
        data["project"] = "custom"
        write_text(config, json.dumps(data) + "\n")
        second = self.run_relay("init", "--project", "demo")
        self.assertEqual(second.returncode, 0, second.stderr)
        self.assertEqual(json.loads(config.read_text(encoding="utf-8"))["project"], "custom")
        self.assertIn("skipped  tools/relay/config.json", second.stdout)

    def test_requires_project_name(self) -> None:
        result = self.run_relay("init")
        self.assertEqual(result.returncode, 2)
        self.assertIn("--project", result.stderr)

    def test_global_pointer_requires_confirmation(self) -> None:
        result = self.run_relay("init", "--project", "demo", "--global-pointer")
        self.assertEqual(result.returncode, 2)
        self.assertIn("not confirmed", result.stderr)
        self.assertFalse((self.home / ".claude/CLAUDE.md").exists())
        self.assertFalse((self.home / ".codex/AGENTS.md").exists())
        self.assertFalse((self.root / "AGENTS.md").exists())

    def test_global_pointer_appends_and_is_idempotent(self) -> None:
        write_text(self.home / ".claude/CLAUDE.md", "# existing\n")
        result = self.run_relay("init", "--project", "demo", "--global-pointer", "--yes")
        self.assertEqual(result.returncode, 0, result.stderr)
        claude = (self.home / ".claude/CLAUDE.md").read_text(encoding="utf-8")
        codex = (self.home / ".codex/AGENTS.md").read_text(encoding="utf-8")
        self.assertTrue(claude.startswith("# existing\n"))
        self.assertEqual(claude.count(POINTER), 1)
        self.assertEqual(codex.count(POINTER), 1)
        self.assertIn(POINTER, claude)
        self.assertIn("--project", codex)

        again = self.run_relay("init", "--project", "demo", "--global-pointer", "--yes")
        self.assertEqual(again.returncode, 0, again.stderr)
        self.assertEqual((self.home / ".claude/CLAUDE.md").read_text(encoding="utf-8").count(POINTER), 1)
        self.assertEqual((self.home / ".codex/AGENTS.md").read_text(encoding="utf-8").count(POINTER), 1)

    def test_global_pointer_accepts_stdin_yes(self) -> None:
        result = self.run_relay(
            "init", "--project", "demo", "--global-pointer", stdin="yes\n"
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue((self.home / ".claude/CLAUDE.md").is_file())

    def test_template_limits(self) -> None:
        agents = (TEMPLATES / "AGENTS.md").read_text(encoding="utf-8")
        self.assertLessEqual(tokens.estimate(agents), 1500)
        for name in ("architect", "executor", "reviewer", "integrator", "archive", "knowledge"):
            text = (TEMPLATES / "tools/relay/procedures" / f"{name}.md").read_text(encoding="utf-8")
            self.assertLessEqual(len(text.splitlines()), 60, name)

    def test_json_output_lists_files(self) -> None:
        result = self.run_relay("init", "--project", "demo", "--json")
        self.assertEqual(result.returncode, 0, result.stderr)
        payload = json.loads(result.stdout)
        statuses = {entry["path"]: entry["status"] for entry in payload["files"]}
        self.assertEqual(statuses["tools/relay/config.json"], "created")
        self.assertEqual(statuses["AGENTS.md"], "created")


if __name__ == "__main__":
    unittest.main()
