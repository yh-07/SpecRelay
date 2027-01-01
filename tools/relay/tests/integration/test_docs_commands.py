from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from support import (
    add_change,
    capability_spec,
    delta_spec,
    parse_json,
    run_relay,
    standard_project,
    write_text,
)


class DocsCommandTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.base = Path(self.tmp.name)
        self.home = self.base / "home"
        self.pr = standard_project(self.base)
        self.change = self.pr / "openspec" / "changes" / "add-x"

    def relay(self, *args: str, extra_env: dict[str, str] | None = None) -> tuple[int, dict]:
        result = run_relay(list(args), self.pr, self.home, extra_env)
        payload = parse_json(result) if "--json" in args and result.stdout.strip() else {}
        return result.returncode, payload

    def test_digest_cap_text_and_json(self) -> None:
        code, payload = self.relay("digest", "--cap", "broker", "--json")
        self.assertEqual(code, 0)
        self.assertEqual(len(payload["requirements"]), 1)
        self.assertEqual(payload["requirements"][0]["id"], "R-BRK-001")
        result = run_relay(["digest", "--cap", "broker"], self.pr, self.home)
        self.assertIn("broker (1 requirements)", result.stdout)
        self.assertIn("[1 scenarios]", result.stdout)

    def test_d1_digest_count_matches_spec(self) -> None:
        write_text(
            self.pr / "openspec" / "specs" / "broker" / "spec.md",
            capability_spec(
                [
                    ("R-BRK-001", "The system SHALL bundle frames.", 2),
                    ("R-BRK-003", "The system SHALL flush frames.", 3),
                ]
            ),
        )
        code, payload = self.relay("digest", "--cap", "broker", "--json")
        self.assertEqual(code, 0)
        self.assertEqual(len(payload["requirements"]), 2)
        self.assertEqual(payload["requirements"][1]["scenarios"], 3)

    def test_d2_modified_old_and_new(self) -> None:
        write_text(
            self.change / "specs" / "broker" / "spec.md",
            delta_spec(
                added=[("R-BRK-002", "The system SHALL add a bundler.", 1)],
                modified=[("R-BRK-001", "The system SHALL bundle frames faster.", 1)],
                removed=[("R-BRK-009", "The system SHALL be old.", 1)],
            ),
        )
        result = run_relay(["digest", "--change", "add-x"], self.pr, self.home)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("ADDED 1 · MODIFIED 1 · REMOVED 1", result.stdout)
        self.assertIn("old: The system SHALL bundle frames.", result.stdout)
        self.assertIn("new: The system SHALL bundle frames faster.", result.stdout)
        code, payload = self.relay("digest", "--change", "add-x", "--json")
        self.assertEqual(code, 0)
        self.assertEqual(payload["counts"], {"ADDED": 1, "MODIFIED": 1, "REMOVED": 1})

    def test_digest_unknown_and_all(self) -> None:
        self.assertEqual(self.relay("digest", "--cap", "nope")[0], 2)
        self.assertEqual(self.relay("digest", "--change", "nope")[0], 2)
        result = run_relay(["digest", "--all"], self.pr, self.home)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("broker (1 requirements)", result.stdout)
        self.assertIn("add-x delta:", result.stdout)

    def test_g1_missing_human_is_lint_error(self) -> None:
        write_text(self.change / "analysis.md", "# Analysis\n\nGATE: PASS\n")
        code, payload = self.relay("lint", "--json")
        self.assertEqual(code, 1)
        self.assertTrue(any(item["rule"] == "L19" for item in payload["findings"]))

    def test_g2_bad_statement_is_lint_error(self) -> None:
        write_text(
            self.pr / "openspec" / "specs" / "broker" / "spec.md",
            "# Broker\n\n### Requirement: R-BRK-001 X\n\nFrames are bundled.\n",
        )
        code, payload = self.relay("lint", "--json")
        self.assertEqual(code, 1)
        self.assertTrue(any(item["rule"] == "L20" for item in payload["findings"]))

    def test_lint_clean(self) -> None:
        code, payload = self.relay("lint", "--json")
        self.assertEqual(code, 0)
        self.assertEqual(payload["errors"], 0)

    def test_i10_prune(self) -> None:
        archived = self.pr / "openspec" / "changes" / "archive" / "2026-01-01-old"
        write_text(archived / "proposal.md", "# old\n")
        write_text(archived / "design.md", "# design\n")
        write_text(archived / "specs" / "broker" / "spec.md", "# spec\n")
        (archived / "empty").mkdir()
        code, payload = self.relay("prune", "--json")
        self.assertEqual(code, 0)
        self.assertGreater(payload["removed"], 0)
        self.assertEqual(sorted(path.name for path in archived.iterdir()), ["proposal.md"])
        code, payload = self.relay("prune", "--json")
        self.assertEqual(payload["removed"], 0)

    def test_i10_drop_requires_force_and_records_decision(self) -> None:
        write_text(
            self.pr / "claims" / "add-x__T-01.json",
            json.dumps({"key": "add-x/T-01"}) + "\n",
        )
        code, payload = self.relay("drop", "add-x", "--reason", "obsolete", "--json")
        self.assertEqual(code, 1)
        self.assertIn("active claims", payload["error"])
        self.assertTrue(self.change.is_dir())

        code, payload = self.relay("drop", "add-x", "--reason", "obsolete", "--force", "--json")
        self.assertEqual(code, 0, payload)
        self.assertFalse(self.change.exists())
        self.assertFalse((self.pr / "claims" / "add-x__T-01.json").exists())
        decisions = (self.pr / "docs" / "DECISIONS.md").read_text(encoding="utf-8")
        self.assertIn("DROPPED add-x: obsolete", decisions)

    def test_bump_and_truncate(self) -> None:
        frozen = {"RELAY_NOW": "2026-12-29"}
        code, payload = self.relay("bump", "minor", "--note", "new flow", "--json", extra_env=frozen)
        self.assertEqual(code, 0, payload)
        self.assertEqual(payload["new"], "0.2.0")
        design = (self.pr / "docs" / "DESIGN.md").read_text(encoding="utf-8")
        self.assertIn("version: 0.2.0", design)
        self.assertIn("- v0.2.0 (2026-12-29): new flow", design)

        for index in range(6):
            code, _ = self.relay("bump", "patch", "--note", f"p{index}", "--json", extra_env=frozen)
            self.assertEqual(code, 0)
        text = (self.pr / "docs" / "DESIGN.md").read_text(encoding="utf-8")
        section = text.split("## Recent deltas", 1)[1].split("## ", 1)[0]
        entries = [line for line in section.splitlines() if line.startswith("- ")]
        self.assertEqual(len(entries), 5)
        self.assertNotIn("\n\n- ", section.lstrip("\n"))


if __name__ == "__main__":
    unittest.main()
