from __future__ import annotations

import json
import os
import shutil
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from relaylib import config, fm
from relaylib.util import today
from support import design_text, git, parse_json, run_relay, write_config, write_text
from integration.test_workflow import WorkflowBase

MODELS = Path(__file__).resolve().parents[2] / "relaylib" / "templates" / "tools" / "relay" / "models.yaml"


class RetireScanTests(WorkflowBase):
    def project_with_docs(self) -> Path:
        pr = self.make_project()
        raw = json.loads((pr / "tools/relay/config.json").read_text(encoding="utf-8"))
        raw["docs"] = {"registry": [{"glob": "docs/interfaces/*.md", "class": "living"}]}
        write_config(pr, raw)
        write_text(pr / "docs" / "interfaces" / "old.md", "# old api\n")
        write_text(pr / "docs" / "interfaces" / "new.md", "# new api\n")
        design = design_text().replace(
            "## Purpose & scope", "## Purpose & scope\nAPI: `docs/interfaces/old.md`, `docs/interfaces/new.md`."
        )
        write_text(pr / "docs" / "DESIGN.md", design)
        git(["add", "-A"], pr)
        git(["commit", "-m", "docs"], pr)
        return pr

    def test_retire_archives_rewrites_and_logs(self) -> None:
        pr = self.project_with_docs()
        result = run_relay(["retire", "docs/interfaces/old.md", "--by", "docs/interfaces/new.md",
                            "--reason", "bug: BRK-12 wrong ownership", "--rewrite-refs", "--json"], pr, self.home)
        self.assertEqual(result.returncode, 0, result.stderr)
        payload = parse_json(result)
        archived = pr / payload["destination"]
        self.assertEqual(payload["destination"], f"docs/archive/{today()}-interfaces__old.md")
        self.assertFalse((pr / "docs/interfaces/old.md").exists())
        data = fm.parse(archived.read_text(encoding="utf-8"))
        self.assertEqual(data["status"], "superseded")
        self.assertEqual(data["superseded_by"], "docs/interfaces/new.md")
        self.assertNotIn("interfaces/old.md", (pr / "docs/DESIGN.md").read_text(encoding="utf-8"))
        decisions = (pr / "docs/DECISIONS.md").read_text(encoding="utf-8")
        self.assertIn("RETIRED docs/interfaces/old.md -> docs/interfaces/new.md", decisions)
        lint = run_relay(["lint"], pr, self.home)
        self.assertEqual(lint.returncode, 0, lint.stdout + lint.stderr)

    def test_retire_without_rewrite_leaves_lint_error(self) -> None:
        pr = self.project_with_docs()
        result = run_relay(["retire", "docs/interfaces/old.md", "--reason", "deprecated", "--delete"], pr, self.home)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("fix these references", result.stdout)
        lint = run_relay(["lint"], pr, self.home)
        self.assertEqual(lint.returncode, 1)
        self.assertIn("dangling-ref", lint.stdout)

    def test_retire_refuses_specs_active_changes_and_undeleted_archives(self) -> None:
        pr = self.project_with_docs()
        spec = run_relay(["retire", "openspec/specs/broker/spec.md", "--reason", "x"], pr, self.home)
        self.assertEqual(spec.returncode, 2)
        self.assertIn("OpenSpec delta", spec.stderr)
        change = run_relay(["retire", "openspec/changes/add-x/design.md", "--reason", "x"], pr, self.home)
        self.assertEqual(change.returncode, 2)
        self.assertIn("relay drop", change.stderr)
        archived = pr / "openspec/changes/archive/2026-01-01-old"
        write_text(archived / "proposal.md", "# old\n")
        keep = run_relay(["retire", "openspec/changes/archive/2026-01-01-old", "--reason", "x"], pr, self.home)
        self.assertEqual(keep.returncode, 2)
        gone = run_relay(["retire", "openspec/changes/archive/2026-01-01-old", "--reason", "wrong design",
                          "--delete"], pr, self.home)
        self.assertEqual(gone.returncode, 0, gone.stderr)
        self.assertFalse(archived.exists())

    def test_scan_docs_reports_time_based_candidates(self) -> None:
        pr = self.project_with_docs()
        clean = run_relay(["scan-docs"], pr, self.home)
        self.assertEqual(clean.returncode, 0, clean.stdout + clean.stderr)
        write_text(pr / "docs/archive/2026-01-01-x.md", "# x\n")
        later = run_relay(["scan-docs", "--json"], pr, self.home, extra_env={"RELAY_NOW": "2028-06-01T00:00:00+08:00"})
        self.assertEqual(later.returncode, 1)
        kinds = {item["kind"] for item in parse_json(later)["candidates"]}
        self.assertTrue({"review-due", "archive-expired", "idle-change"} <= kinds, kinds)


class ModelRoutingTests(WorkflowBase):
    def project_with_models(self, **kwargs) -> Path:
        pr = self.make_project(**kwargs)
        shutil.copyfile(MODELS, pr / "tools/relay/models.yaml")
        git(["add", "-A"], pr)
        git(["commit", "-m", "models"], pr)
        return pr

    def submit(self, pr: Path) -> None:
        self.claim_json(pr, "--task", "T-01")
        write_text(pr / "src" / "t-01.c", "code\n")
        result = run_relay(["submit", "add-x/T-01"], pr, self.home)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_boot_and_claim_record_tier_and_model(self) -> None:
        pr = self.project_with_models()
        env = {"RELAY_AGENT": "claude-code"}
        boot = run_relay(["boot", "--role", "architect"], pr, self.home, extra_env=env)
        self.assertIn("tier=high model=opus", boot.stdout)
        self.assertIn("DELEGATE:", boot.stdout)
        self.claim_json(pr, "--task", "T-01", env=env)
        claim = self.read_claim(pr, "add-x/T-01")
        self.assertEqual((claim["tier"], claim["model"]), ("low", "sonnet"))

    def test_reviewer_fail_escalates_after_limit(self) -> None:
        pr = self.project_with_models()
        not_submitted = self.make_project(subdir="other")
        self.claim_json(not_submitted, "--task", "T-01")
        early = run_relay(["release", "add-x/T-01", "--fail"], not_submitted, self.home)
        self.assertEqual(early.returncode, 1)
        self.assertIn("not SUBMITTED", early.stderr)

        packet = pr / "openspec/changes/add-x/packets/T-01.md"
        for attempt in (1, 2):
            self.submit(pr)
            result = run_relay(["release", "add-x/T-01", "--fail", "--note", f"missing test {attempt}"],
                               pr, self.home, extra_env={"RELAY_AGENT": "reviewer-agent"})
            self.assertEqual(result.returncode, 0, result.stderr)
            data = fm.parse(packet.read_text(encoding="utf-8"))
            self.assertEqual(data["fail_count"], str(attempt))
            (pr / "src" / "t-01.c").unlink()
        self.assertEqual((data["tier"], data["tier_reason"]), ("high", "escalated"))
        lint = run_relay(["lint"], pr, self.home)
        self.assertNotIn("L22 ERROR", lint.stdout)

    def test_sync_agents_writes_claude_subagents(self) -> None:
        pr = self.project_with_models()
        first = parse_json(run_relay(["sync-agents", "--json"], pr, self.home))
        files = {item["path"]: item["status"] for item in first["files"]}
        self.assertEqual(files[".claude/agents/relay-executor.md"], "created")
        self.assertNotIn(".claude/agents/relay-architect.md", files)
        executor = (pr / ".claude/agents/relay-executor.md").read_text(encoding="utf-8")
        self.assertIn("model: sonnet", executor)
        self.assertIn("model: opus", (pr / ".claude/agents/relay-reviewer.md").read_text(encoding="utf-8"))
        write_text(pr / ".claude/agents/relay-tester.md", "hand written\n")
        second = parse_json(run_relay(["sync-agents", "--json"], pr, self.home))
        files = {item["path"]: item["status"] for item in second["files"]}
        self.assertEqual(files[".claude/agents/relay-executor.md"], "unchanged")
        self.assertEqual(files[".claude/agents/relay-tester.md"], "skipped")
        codex = run_relay(["sync-agents", "--agent", "codex"], pr, self.home)
        self.assertEqual(codex.returncode, 2)
        self.assertIn("relay dispatch", codex.stderr)

    def test_dispatch_uses_packet_tier(self) -> None:
        pr = self.project_with_models()
        dry = parse_json(run_relay(["dispatch", "--task", "add-x/T-01", "--agent", "claude-code", "--dry-run",
                                    "--json"], pr, self.home))
        self.assertEqual((dry["tier"], dry["model"]), ("low", "sonnet"))
        self.assertEqual(dry["argv"][:4], ["claude", "-p", "--model", "sonnet"])
        self.assertIn("relay claim --change add-x --task T-01", dry["argv"][4])
        missing = run_relay(["dispatch", "--role", "explorer", "--agent", "codex", "--dry-run"], pr, self.home)
        self.assertEqual(missing.returncode, 2)
        self.assertIn("tiers.low.codex", missing.stderr)

    @unittest.skipIf(os.name == "nt", "POSIX stub executable")
    def test_dispatch_runs_one_shot_process(self) -> None:
        pr = self.project_with_models()
        bin_dir = self.base / "bin"
        out = self.base / "dispatch.txt"
        write_text(bin_dir / "claude", f"#!/bin/sh\necho \"$RELAY_AGENT $3\" > '{out}'\n")
        (bin_dir / "claude").chmod(0o755)
        env = {"PATH": f"{bin_dir}{os.pathsep}{os.environ.get('PATH', '')}"}
        result = run_relay(["dispatch", "--role", "explorer", "--agent", "claude-code", "--prompt", "where is X?"],
                           pr, self.home, extra_env=env)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(out.read_text(encoding="utf-8").strip(), "claude-code sonnet")


if __name__ == "__main__":
    unittest.main()
