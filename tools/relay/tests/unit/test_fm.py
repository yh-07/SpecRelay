from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from relaylib.fm import FmError, parse


class FmTests(unittest.TestCase):
    def test_scalar_and_inline_list(self) -> None:
        data = parse("---\nid: T-01\nspec_refs: [R-A-001, R-B-002]\nos: [linux]  # comment\n---\nbody\n")
        self.assertEqual(data["id"], "T-01")
        self.assertEqual(data["spec_refs"], ["R-A-001", "R-B-002"])
        self.assertEqual(data["os"], ["linux"])

    def test_indented_list(self) -> None:
        data = parse("---\nfiles_allowed:\n  - src/a.c\n  - 'src/b.c'\n---\n")
        self.assertEqual(data["files_allowed"], ["src/a.c", "src/b.c"])

    def test_no_frontmatter(self) -> None:
        self.assertEqual(parse("# title\n"), {})

    def test_nested_mapping_rejected(self) -> None:
        with self.assertRaises(FmError):
            parse("---\nkey:\n  sub: value\n---\n")

    def test_block_scalar_rejected(self) -> None:
        with self.assertRaises(FmError):
            parse("---\ntext: |\n  hello\n---\n")

    def test_anchor_rejected(self) -> None:
        with self.assertRaises(FmError):
            parse("---\nkey: &anchor value\n---\n")

    def test_unclosed_frontmatter_rejected(self) -> None:
        with self.assertRaises(FmError):
            parse("---\nkey: value\n")

    def test_duplicate_key_rejected(self) -> None:
        with self.assertRaises(FmError):
            parse("---\na: 1\na: 2\n---\n")

    def test_empty_key_becomes_list(self) -> None:
        data = parse("---\nfiles_allowed:\nverify:\n---\n")
        self.assertEqual(data["files_allowed"], [])
        self.assertEqual(data["verify"], [])


if __name__ == "__main__":
    unittest.main()
