from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from relaylib import config, fm, lifecycle, models, yamlsub
from relaylib.util import RelayError
from support import write_text

TEMPLATE = Path(__file__).resolve().parents[2] / "relaylib" / "templates" / "tools" / "relay" / "models.yaml"


class YamlSubsetTests(unittest.TestCase):
    def test_nested_mapping_lists_and_comments(self) -> None:
        data = yamlsub.parse("a: 1 # c\nt:\n  high:\n    x: \"\"\nl: [a, \"{b}\"]\nc:\n  - p\n  - \"{q}\"\n")
        self.assertEqual(data, {"a": "1", "t": {"high": {"x": ""}}, "l": ["a", "{b}"], "c": ["p", "{q}"]})

    def test_rejects_unsupported_syntax(self) -> None:
        for text in ("a: |\n  x\n", "a: &x 1\n", "a:\n\t- x\n", "a: {b: 1}\n", "a: 1\n  b: 2\n"):
            with self.subTest(text=text), self.assertRaises(yamlsub.YamlError):
                yamlsub.parse(text)


class ModelsTests(unittest.TestCase):
    def test_template_parses(self) -> None:
        routing = models.validate(yamlsub.parse(TEMPLATE.read_text(encoding="utf-8")))
        self.assertEqual(routing.role_tier("architect"), "high")
        self.assertEqual(routing.role_tier("executor"), "low")
        self.assertEqual(routing.model_for("low", "claude-code"), "sonnet")
        self.assertEqual(routing.low_fail_limit, 2)
        self.assertIn("{prompt}", routing.dispatch["codex"])

    def test_defaults_without_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            routing = models.load(Path(tmp))
        self.assertFalse(routing.present)
        self.assertEqual(routing.role_tier("integrator"), "low")
        self.assertEqual(routing.model_for("high", "claude-code"), "")

    def test_invalid_values(self) -> None:
        for raw in ({"roles": {"executor": "mid"}}, {"tiers": {"mid": {}}},
                    {"dispatch": {"x": ["run"]}}, {"high_task_max_ratio": "2"},
                    {"escalation": {"low_fail_limit": "0"}}):
            with self.subTest(raw=raw), self.assertRaises(RelayError):
                models.validate(raw)


class ConfigDocsTests(unittest.TestCase):
    def test_removed_keys_warn_and_registry_validated(self) -> None:
        raw = config.default_config("demo")
        raw["budgets"] = {"docs/DESIGN.md": 10}
        raw["allowed_docs"] = []
        cfg = config.validate(raw)
        self.assertTrue(any("budgets" in item for item in cfg.warnings))
        self.assertNotIn("budgets", cfg.data)
        bad = config.default_config("demo")
        bad["docs"] = {"registry": [{"glob": "docs/x.md", "class": "misc"}]}
        with self.assertRaises(RelayError):
            config.validate(bad)

    def test_default_roles_have_no_tier(self) -> None:
        raw = config.default_config("demo")
        self.assertTrue(all("tier" not in role for role in raw["roles"].values()))


class LifecycleReferenceTests(unittest.TestCase):
    def test_percent_encoded_markdown_link_resolves(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            pr = Path(tmp)
            write_text(pr / "docs" / "a b.md", "# target\n")
            write_text(pr / "docs" / "x.md", "see [a](a%20b.md)\n")
            self.assertEqual(lifecycle.references(pr, "docs/x.md"), [("docs/a b.md", 1)])


class SetScalarsTests(unittest.TestCase):
    def test_replaces_and_adds_keys(self) -> None:
        text = "---\nid: T-01\nfiles_allowed:\n  - a\ntier: low\n---\n# body\n"
        out = fm.set_scalars(text, {"tier": "high", "last_fail": "2026-12-29 missing: test"})
        data = fm.parse(out)
        self.assertEqual(data["tier"], "high")
        self.assertEqual(data["files_allowed"], ["a"])
        self.assertEqual(data["last_fail"], "2026-12-29 missing: test")
        self.assertTrue(out.endswith("# body\n"))

    def test_adds_frontmatter(self) -> None:
        out = fm.set_scalars("# plain\n", {"status": "deprecated"})
        self.assertEqual(fm.parse(out), {"status": "deprecated"})


if __name__ == "__main__":
    unittest.main()
