from __future__ import annotations

import json
import os
import shutil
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


def _runnable_openspec() -> str | None:
    binary = shutil.which("openspec")
    if not binary:
        return None
    try:
        result = subprocess.run(
            [binary, "--version"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=30,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    return binary if result.returncode == 0 else None


OPENSPEC_BIN = _runnable_openspec()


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

    def test_planning_root_equal_to_git_code_root_uses_worktrees(self) -> None:
        result = self.run_relay("init", "--project", "demo", "--code-root", str(self.root))
        self.assertEqual(result.returncode, 0, result.stderr)
        cfg = json.loads((self.root / "tools/relay/config.json").read_text(encoding="utf-8"))
        self.assertEqual(cfg["workspace"]["vcs"], "git")
        self.assertEqual(cfg["workspace"]["isolation"], "worktree")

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
        # SR-INST: init must not register "demo" against another project's planning root.
        second = self.run_relay("init", "--project", "demo")
        self.assertEqual(second.returncode, 2, second.stdout)
        self.assertIn("belongs to project 'custom'", second.stderr)
        self.assertEqual(json.loads(config.read_text(encoding="utf-8"))["project"], "custom")
        third = self.run_relay("init", "--project", "custom")
        self.assertEqual(third.returncode, 0, third.stderr)
        self.assertIn("skipped  tools/relay/config.json", third.stdout)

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

    @unittest.skipUnless(OPENSPEC_BIN, "openspec CLI is not installed or not runnable")
    def test_openspec_accepts_schema_and_packets(self) -> None:
        init = self.run_relay("init", "--project", "demo")
        self.assertEqual(init.returncode, 0, init.stderr)
        env = self.env()
        env["OPENSPEC_TELEMETRY"] = "0"
        binary = OPENSPEC_BIN or "openspec"

        def openspec(*args: str) -> subprocess.CompletedProcess[str]:
            return subprocess.run(
                [binary, *args],
                cwd=str(self.root),
                env=env,
                text=True,
                encoding="utf-8",
                errors="replace",
                capture_output=True,
                timeout=120,
            )

        which = openspec("schema", "which", "relay")
        self.assertEqual(which.returncode, 0, which.stderr)
        self.assertIn("relay", which.stdout)
        valid = openspec("schema", "validate", "relay")
        self.assertEqual(valid.returncode, 0, valid.stdout + valid.stderr)
        created = openspec("new", "change", "add-demo", "--schema", "relay")
        self.assertEqual(created.returncode, 0, created.stderr)
        instructions = openspec("instructions", "packets", "--change", "add-demo")
        self.assertEqual(instructions.returncode, 0, instructions.stderr)
        self.assertIn("packets", instructions.stdout)
        self.assertNotIn("could not parse", instructions.stdout + instructions.stderr)
        self.assertTrue((self.root / "openspec/changes/add-demo").is_dir())

    @unittest.skipUnless(OPENSPEC_BIN, "openspec CLI is not installed or not runnable")
    def test_doctor_finds_openspec_on_windows(self) -> None:
        init = self.run_relay("init", "--project", "demo")
        self.assertEqual(init.returncode, 0, init.stderr)
        result = self.run_relay("doctor", "--json")
        payload = json.loads(result.stdout)
        checks = {entry["name"]: entry for entry in payload["checks"]}
        self.assertEqual(checks["openspec"]["status"], "OK", checks["openspec"]["detail"])
        self.assertIn("2.5.0", checks["openspec"]["detail"])
        self.assertEqual(checks["openspec-schema"]["status"], "OK", checks["openspec-schema"]["detail"])

    def test_json_output_lists_files(self) -> None:
        result = self.run_relay("init", "--project", "demo", "--json")
        self.assertEqual(result.returncode, 0, result.stderr)
        payload = json.loads(result.stdout)
        statuses = {entry["path"]: entry["status"] for entry in payload["files"]}
        self.assertEqual(statuses["tools/relay/config.json"], "created")
        self.assertEqual(statuses["AGENTS.md"], "created")


if __name__ == "__main__":
    unittest.main()
