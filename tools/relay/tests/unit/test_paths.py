from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from relaylib import paths


class PathTests(unittest.TestCase):
    def test_match_is_case_sensitive(self) -> None:
        self.assertTrue(paths.match("src/Foo.c", "src/Foo.c"))
        self.assertFalse(paths.match("src/Foo.c", "src/foo.c"))
        self.assertFalse(paths.match("src/foo.c", "src/Foo.c"))

    def test_glob_prefix(self) -> None:
        self.assertEqual(paths.glob_prefix("src/broker/*.c"), "src/broker/")
        self.assertEqual(paths.glob_prefix("src/a.c"), "src/a.c")

    def test_scope_dirs(self) -> None:
        self.assertEqual(paths.scope_dirs("src/broker/a.c"), ["src/broker", "src"])
        self.assertEqual(paths.scope_dirs("src/broker/*.c"), ["src/broker", "src"])
        self.assertEqual(paths.scope_dirs("a.c"), ["."])

    def test_windows_reserved(self) -> None:
        for name in ("CON", "con.txt", "src/NUL", "COM1.c", "lpt9.md"):
            self.assertTrue(paths.is_windows_reserved(name), name)
        self.assertFalse(paths.is_windows_reserved("console.md"))
        self.assertFalse(paths.is_windows_reserved("src/com10.c"))

    def test_bad_windows_chars(self) -> None:
        self.assertTrue(paths.bad_windows_chars("a:b"))
        self.assertTrue(paths.bad_windows_chars('a"b'))
        self.assertFalse(paths.bad_windows_chars("src/a.c"))

    def test_case_collisions(self) -> None:
        pairs = paths.case_collisions(["src/Foo.c", "src/foo.c", "src/bar.c"])
        self.assertEqual(pairs, [("src/Foo.c", "src/foo.c")])

    def test_network_path(self) -> None:
        self.assertTrue(paths.is_network_path(Path(r"\\server\share\claims")))
        self.assertFalse(paths.is_network_path(Path.cwd()))


if __name__ == "__main__":
    unittest.main()
