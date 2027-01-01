from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from relaylib import config, docs
from relaylib.lint import ERROR, WARN, Finding, Linter
from support import (
    delta_spec,
    design_text,
    git,
    packet_text,
    standard_project,
    write_config,
    write_text,
)


class LintTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.base = Path(self.tmp.name)
        self.pr = standard_project(self.base)
        self.change = docs.change_dir(self.pr, "add-x")
        self.packet = self.change / "packets" / "T-01.md"
        self.spec = self.pr / "openspec" / "specs" / "broker" / "spec.md"

    def lint(self) -> list[Finding]:
        cfg = config.load(self.pr)
        ws = config.resolve_workspace(cfg, self.pr, {})
        return Linter(self.pr, cfg, ws, "windows").run()

    def rules(self, rule: str, level: str | None = None) -> list[Finding]:
        return [item for item in self.lint() if item.rule == rule and (level is None or item.level == level)]

    def test_baseline_is_clean(self) -> None:
        findings = self.lint()
        self.assertEqual([item for item in findings if item.level == ERROR], [])
        self.assertEqual([item for item in findings if item.level == WARN], [])

    def set_cfg(self, **changes) -> None:
        raw = json.loads((self.pr / "tools/relay/config.json").read_text(encoding="utf-8"))
        raw.update(changes)
        write_config(self.pr, raw)

    def test_l1_unregistered_is_warning_and_registry_is_project_defined(self) -> None:
        write_text(self.pr / "docs" / "EXTRA.md", "# extra\n")
        self.assertEqual(self.rules("L1", ERROR), [])
        self.assertEqual(self.rules("L1", WARN)[0].path, "docs/EXTRA.md")
        self.set_cfg(docs={"registry": [{"glob": "docs/EXTRA.md", "class": "reference"}]})
        self.assertEqual(self.rules("L1"), [])

    def test_no_size_budget(self) -> None:
        write_text(self.pr / "docs" / "DESIGN.md", design_text() + "\nlong text " * 20000)
        self.assertEqual([item for item in self.lint() if item.level == ERROR], [])

    def test_l2_marked_retired_doc_must_leave_active_set(self) -> None:
        self.set_cfg(docs={"registry": [{"glob": "docs/interfaces/*.md", "class": "living"}]})
        write_text(self.pr / "docs" / "interfaces" / "cam.md", "---\nstatus: superseded\n---\n# cam\n")
        findings = self.rules("L2", ERROR)
        self.assertTrue(any("[marked-retired]" in item.message for item in findings), findings)

    def test_l2_dangling_and_archived_references(self) -> None:
        design = design_text().replace("## Purpose & scope", "## Purpose & scope\nSee `docs/old.md`.")
        write_text(self.pr / "docs" / "DESIGN.md", design)
        self.assertTrue(any("[dangling-ref]" in item.message for item in self.rules("L2", ERROR)))
        write_text(self.pr / "docs" / "archive" / "2026-01-01-old.md", "# old\n")
        design = design_text().replace(
            "## Purpose & scope", "## Purpose & scope\nSee [old](archive/2026-01-01-old.md)."
        )
        write_text(self.pr / "docs" / "DESIGN.md", design)
        findings = self.rules("L2", ERROR)
        self.assertTrue(any("[archived-ref]" in item.message for item in findings), findings)

    def test_l2_orphan_living_document(self) -> None:
        self.set_cfg(docs={"registry": [{"glob": "docs/interfaces/*.md", "class": "living"}]})
        write_text(self.pr / "docs" / "interfaces" / "cam.md", "# cam\n")
        self.assertTrue(any("[orphan]" in item.message for item in self.rules("L2", WARN)))
        design = design_text().replace("## Purpose & scope", "## Purpose & scope\nAPI: `docs/interfaces/cam.md`.")
        write_text(self.pr / "docs" / "DESIGN.md", design)
        self.assertFalse(any("[orphan]" in item.message for item in self.rules("L2")))

    def test_l2_packet_refs_requirement_removed_by_other_change(self) -> None:
        write_text(
            self.pr / "openspec" / "changes" / "rm-x" / "specs" / "broker" / "spec.md",
            delta_spec(removed=[("R-BRK-002", "The system SHALL add a bundler.", 1)]),
        )
        findings = self.rules("L2", ERROR)
        self.assertTrue(any("[removed-req-ref]" in item.message and "rm-x" in item.message for item in findings))

    def test_l22_tier_rules(self) -> None:
        text = self.packet.read_text(encoding="utf-8")
        write_text(self.packet, text.replace("id: T-01\n", "id: T-01\ntier: high\n"))
        self.assertTrue(any("tier_reason" in item.message for item in self.rules("L22", ERROR)))
        write_text(self.packet, text.replace("id: T-01\n", "id: T-01\ntier: high\ntier_reason: interface\n"))
        self.assertEqual(self.rules("L22", ERROR), [])
        write_text(self.packet, text.replace("id: T-01\n", "id: T-01\ntier: mid\n"))
        self.assertTrue(self.rules("L22", ERROR))
        other = self.change / "packets" / "T-02.md"
        write_text(self.packet, text.replace("id: T-01\n", "id: T-01\ntier: high\ntier_reason: interface\n"))
        text2 = other.read_text(encoding="utf-8")
        write_text(other, text2.replace("id: T-02\n", "id: T-02\ntier: high\ntier_reason: concurrency\n"))
        self.assertTrue(self.rules("L22", WARN))

    def test_l4_version_and_deltas(self) -> None:
        write_text(
            self.pr / "docs" / "DESIGN.md",
            design_text(deltas=[f"- v0.{index}.0 (2026-12-29): d{index}" for index in range(7)]),
        )
        self.assertTrue(self.rules("L4", ERROR))
        text = design_text().replace("version: 0.1.0\n", "")
        write_text(self.pr / "docs" / "DESIGN.md", text)
        self.assertTrue(any("version" in item.message for item in self.rules("L4", ERROR)))

    def test_l5_task_line(self) -> None:
        write_text(docs.tasks_file(self.pr, "add-x"), "## Tasks\n- [X] T-01 bad\n")
        self.assertTrue(self.rules("L5", ERROR))

    def test_l6_task_without_packet(self) -> None:
        write_text(
            docs.tasks_file(self.pr, "add-x"),
            "## Tasks\n- [ ] T-01 Add A\n- [ ] T-02 Add B\n- [ ] T-03 Add C\n",
        )
        self.assertTrue(any("T-03" in item.message for item in self.rules("L6", ERROR)))

    def test_l7_gate(self) -> None:
        write_text(self.change / "analysis.md", "# Analysis\n\nHUMAN: H1=APPROVED H2=APPROVED H3=APPROVED\n")
        self.assertTrue(self.rules("L7", ERROR))

    def test_l8_sections(self) -> None:
        text = self.packet.read_text(encoding="utf-8").replace("## Contract\n", "")
        write_text(self.packet, text)
        self.assertTrue(any("Contract" in item.message for item in self.rules("L8", ERROR)))

    def test_l8_verify_required(self) -> None:
        write_text(self.packet, packet_text("T-01", "Add A", verify=[]))
        self.assertTrue(any("verify" in item.message for item in self.rules("L8", ERROR)))

    def test_l9_unknown_spec_ref(self) -> None:
        write_text(self.packet, packet_text("T-01", "Add A", spec_refs=["R-NOPE-999"]))
        self.assertTrue(self.rules("L9", ERROR))

    def test_l10_missing_dependency_and_cycle(self) -> None:
        write_text(self.change / "packets" / "T-02.md", packet_text("T-02", "Add B", depends_on=["T-99"]))
        self.assertTrue(any("T-99" in item.message for item in self.rules("L10", ERROR)))

        write_text(self.change / "packets" / "T-01.md", packet_text("T-01", "Add A", depends_on=["T-02"]))
        write_text(self.change / "packets" / "T-02.md", packet_text("T-02", "Add B", depends_on=["T-01"]))
        self.assertTrue(any("cycle" in item.message for item in self.rules("L10", ERROR)))

    def test_l13_knowledge_card(self) -> None:
        card = self.pr / "docs" / "knowledge" / "cards" / "K-001.md"
        write_text(card, "---\nid: K-001\nstatus: DRAFT\n---\n# card\n")
        findings = self.rules("L13", ERROR)
        self.assertGreaterEqual(len(findings), 2)
        write_text(card, "---\nid: K-001\nstatus: VERIFIED\nsource: test\n---\n# card\n")
        self.assertEqual(self.rules("L13", ERROR), [])

    def test_l14_archive_warns(self) -> None:
        archived = self.pr / "openspec" / "changes" / "archive" / "2026-01-01-old"
        write_text(archived / "proposal.md", "# old\n")
        write_text(archived / "design.md", "# design\n")
        findings = self.rules("L14", WARN)
        self.assertEqual(len(findings), 1)
        self.assertTrue(findings[0].path.endswith("design.md"))

    def test_l15_frontmatter(self) -> None:
        text = self.packet.read_text(encoding="utf-8").replace("title: Add A", "metadata:\n  nested: yes\ntitle: Add A")
        write_text(self.packet, text)
        self.assertTrue(self.rules("L15", ERROR))

    def test_l16_claim_target(self) -> None:
        write_text(
            self.pr / "claims" / "add-x__T-99.json",
            json.dumps({"key": "add-x/T-99"}) + "\n",
        )
        self.assertTrue(self.rules("L16", ERROR))

    def test_l17_backticked_path(self) -> None:
        text = self.spec.read_text(encoding="utf-8") + "\nSee `src/missing.c`.\n"
        write_text(self.spec, text)
        self.assertEqual(len(self.rules("L17", WARN)), 1)
        write_text(self.pr / "src" / "missing.c", "int x;\n")
        self.assertEqual(self.rules("L17", WARN), [])

    def test_l18_packet_literal_names(self) -> None:
        write_text(self.packet, packet_text("T-01", "Add A", files=["src/CON.txt"]))
        self.assertTrue(self.rules("L18", ERROR))
        write_text(self.packet, packet_text("T-01", "Add A", files=["src/a:b.c"]))
        self.assertTrue(self.rules("L18", ERROR))
        write_text(self.packet, packet_text("T-01", "Add A", files=["src/*.c"]))
        self.assertFalse(any(item.rule == "L18" for item in self.rules("L18", ERROR)))

    def test_l19_missing_human(self) -> None:
        write_text(self.change / "analysis.md", "# Analysis\n\nGATE: PASS\n")
        self.assertTrue(any("HUMAN" in item.message for item in self.rules("L19", ERROR)))
        write_text(
            self.change / "analysis.md",
            "# Analysis\n\nGATE: PASS\n\nHUMAN: H1=APPROVED H2=PENDING H3=APPROVED\n",
        )
        self.assertTrue(any("H2" in item.message for item in self.rules("L19", ERROR)))

    def test_l19_human_approvers(self) -> None:
        raw = json.loads((self.pr / "tools/relay/config.json").read_text(encoding="utf-8"))
        raw["human_approvers"] = ["Someone <other@example.com>"]
        write_config(self.pr, raw)
        self.assertTrue(any("human_approvers" in item.message for item in self.rules("L19", ERROR)))
        raw["human_approvers"] = ["Relay Test <relay-test@example.com>"]
        write_config(self.pr, raw)
        self.assertEqual(self.rules("L19", ERROR), [])

    def test_l20_statement_and_scenarios(self) -> None:
        write_text(self.spec, "# Broker\n\n### Requirement: R-BRK-001 X\n\nFrames are bundled.\n")
        self.assertTrue(self.rules("L20", ERROR))
        write_text(
            self.spec,
            "# Broker\n\n### Requirement: R-BRK-001 X\n\n"
            "The system SHALL bundle.\n\n"
            + "\n".join(f"#### Scenario: {index}" for index in range(6))
            + "\n",
        )
        self.assertTrue(self.rules("L20", WARN))

    def test_l21_ticked_with_claim_and_missing_merge(self) -> None:
        write_text(
            docs.tasks_file(self.pr, "add-x"),
            "## Tasks\n- [x] T-01 Add A\n- [ ] T-02 Add B\n",
        )
        git(["add", "-A"], self.pr)
        git(["commit", "-m", "tick by hand"], self.pr)
        findings = self.rules("L21", WARN)
        self.assertTrue(any("merge add-x/T-01" in item.message for item in findings))
        write_text(
            self.pr / "claims" / "add-x__T-01.json",
            json.dumps({"key": "add-x/T-01", "submitted_at": ""}) + "\n",
        )
        self.assertTrue(self.rules("L21", ERROR))

        (self.pr / "claims" / "add-x__T-01.json").unlink()
        git(["commit", "--allow-empty", "-m", "merge add-x/T-01"], self.pr)
        self.assertEqual(self.rules("L21", WARN), [])

    def test_l21_approved_merge_history(self) -> None:
        write_text(
            docs.tasks_file(self.pr, "add-x"),
            "## Tasks\n- [x] T-01 Add A\n- [ ] T-02 Add B\n",
        )
        git(["add", "-A"], self.pr)
        git(["commit", "-m", "merge add-x/T-01"], self.pr)
        self.assertEqual(self.rules("L21", WARN), [])


    def test_l11_ready_packets_overlap(self) -> None:
        write_text(
            docs.tasks_file(self.pr, "add-x"),
            "## Tasks\n- [ ] T-01 A\n- [ ] T-02 B\n",
        )
        write_text(
            self.change / "packets" / "T-01.md",
            packet_text("T-01", "A", files=["src/*.c"]),
        )
        write_text(
            self.change / "packets" / "T-02.md",
            packet_text("T-02", "B", files=["src/a.c"]),
        )
        findings = self.rules("L11", ERROR)
        self.assertEqual(len(findings), 1)
        self.assertIn("add-x/T-01", findings[0].message)
        self.assertIn("add-x/T-02", findings[0].message)

    def test_l11_disjoint_packets_are_clean(self) -> None:
        write_text(
            docs.tasks_file(self.pr, "add-x"),
            "## Tasks\n- [ ] T-01 A\n- [ ] T-02 B\n",
        )
        write_text(
            self.change / "packets" / "T-01.md",
            packet_text("T-01", "A", files=["src/a.c"]),
        )
        write_text(
            self.change / "packets" / "T-02.md",
            packet_text("T-02", "B", files=["lib/b.c"]),
        )
        self.assertEqual(self.rules("L11", ERROR), [])

    def _repo_config(self) -> None:
        raw = json.loads((self.pr / "tools/relay/config.json").read_text(encoding="utf-8"))
        raw["workspace"]["vcs"] = "repo-multigit"
        raw["workspace"]["isolation"] = "repo-start"
        write_config(self.pr, raw)
        (self.pr / "claims" / "add-x__T-01.json").unlink(missing_ok=True)
        text = packet_text("T-02", "B", files=["vendor/b/src/b.c"])
        text = text.replace("depends_on: []\n", "depends_on: []\nprojects: [vendor/a, vendor/b]\n")
        write_text(self.change / "packets" / "T-02.md", text)

    def test_l12_missing_projects(self) -> None:
        self._repo_config()
        self.assertTrue(any("projects" in item.message for item in self.rules("L12", ERROR)))

    def test_l12_files_outside_projects(self) -> None:
        self._repo_config()
        text = packet_text("T-01", "A", files=["vendor/a/src/a.c", "outside/b.c"])
        text = text.replace("depends_on: []\n", "depends_on: []\nprojects: [vendor/a, vendor/b]\n")
        write_text(self.change / "packets" / "T-01.md", text)
        findings = self.rules("L12", ERROR)
        self.assertEqual(len(findings), 1)
        self.assertIn("outside/b.c", findings[0].message)

    def test_l12_files_inside_projects(self) -> None:
        self._repo_config()
        text = packet_text("T-01", "A", files=["vendor/a/src/a.c"])
        text = text.replace("depends_on: []\n", "depends_on: []\nprojects: [vendor/a, vendor/b]\n")
        write_text(self.change / "packets" / "T-01.md", text)
        self.assertEqual(self.rules("L12", ERROR), [])


if __name__ == "__main__":
    unittest.main()
