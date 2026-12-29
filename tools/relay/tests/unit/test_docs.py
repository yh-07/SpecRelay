from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from relaylib import docs


class DocsTests(unittest.TestCase):
    def test_tasks_strict_parsing(self) -> None:
        text = "## Tasks\n\n- [ ] T-01 one\n- [x] T-02 two\n- [X] T-03 bad\n- [ ] t-04 lower\n"
        entries = docs.parse_tasks(text)
        self.assertEqual([entry.id for entry in entries], ["T-01", "T-02"])
        self.assertFalse(entries[0].done)
        self.assertTrue(entries[1].done)
        self.assertEqual(entries[1].title, "two")

    def test_requirements_and_scenarios(self) -> None:
        text = (
            "## ADDED Requirements\n\n"
            "### Requirement: R-BRK-001 Frames\n"
            "The system SHALL bundle frames.\n\n"
            "#### Scenario: a\n"
            "#### Scenario: b\n\n"
            "## REMOVED Requirements\n"
            "### Requirement: R-BRK-009 Old\n"
            "The system SHALL be old.\n"
        )
        requirements = docs.parse_requirements(text)
        self.assertEqual([req.id for req in requirements], ["R-BRK-001", "R-BRK-009"])
        self.assertEqual(requirements[0].statement, "The system SHALL bundle frames.")
        self.assertEqual(requirements[0].scenarios, 2)
        self.assertEqual(docs.delta_section(requirements[0].section), "ADDED")
        self.assertEqual(docs.delta_section(requirements[1].section), "REMOVED")

    def test_requirement_statement_stops_at_heading(self) -> None:
        text = "### Requirement: R-X-001 Missing\n\n#### Scenario: a\n"
        requirements = docs.parse_requirements(text)
        self.assertEqual(requirements[0].statement, "")
        self.assertEqual(requirements[0].scenarios, 1)

    def test_human_line(self) -> None:
        human = docs.parse_human_line(
            "# a\nHUMAN: H1=APPROVED H2=PENDING H3=APPROVED by A <a@x> 2026-12-29\n"
        )
        assert human is not None
        self.assertEqual(human.line_no, 2)
        self.assertTrue(human.approved("H1"))
        self.assertFalse(human.approved("H2"))
        self.assertIsNone(docs.parse_human_line("no human line\n"))

    def test_gate_pass(self) -> None:
        self.assertTrue(docs.gate_passed("GATE: PASS\n"))
        self.assertFalse(docs.gate_passed("GATE: FAIL\n"))
        self.assertFalse(docs.gate_passed("GATE: PASSED\n"))

    def test_split_key(self) -> None:
        self.assertEqual(docs.split_key("add-x/T-01"), ("add-x", "T-01"))
        self.assertIsNone(docs.split_key("add-x/T-1"))
        self.assertIsNone(docs.split_key("T-01"))


if __name__ == "__main__":
    unittest.main()
