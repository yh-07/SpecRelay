from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from relaylib.tokens import estimate


class TokenTests(unittest.TestCase):
    def test_ascii(self) -> None:
        self.assertEqual(estimate("a" * 400), 100)

    def test_non_ascii_counts_one_each(self) -> None:
        self.assertEqual(estimate("中文"), 2)

    def test_mixed(self) -> None:
        self.assertEqual(estimate("abcd中文"), 1 + 2)


if __name__ == "__main__":
    unittest.main()
