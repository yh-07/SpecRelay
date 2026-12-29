from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from relaylib.util import RelayError, atomic_write, atomic_write_json, now_iso, read_json


class UtilTests(unittest.TestCase):
    def test_atomic_write_and_json(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "nested" / "file.json"
            atomic_write(path, "hello\n")
            self.assertEqual(path.read_text(encoding="utf-8"), "hello\n")
            self.assertEqual(list(path.parent.glob("*.tmp*")), [])
            atomic_write_json(path, {"a": "相机"})
            self.assertEqual(read_json(path), {"a": "相机"})
            self.assertEqual(sorted(p.name for p in path.parent.iterdir()), ["file.json"])

    def test_relay_now_override(self) -> None:
        old = os.environ.get("RELAY_NOW")
        os.environ["RELAY_NOW"] = "2026-01-02T03:04:05+00:00"
        try:
            self.assertEqual(now_iso(), "2026-01-02T03:04:05+00:00")
        finally:
            if old is None:
                os.environ.pop("RELAY_NOW", None)
            else:
                os.environ["RELAY_NOW"] = old

    def test_missing_command_raises_exit_3(self) -> None:
        from relaylib.util import run

        with self.assertRaises(RelayError) as ctx:
            run(["definitely-not-a-real-command-specrelay"], timeout=10)
        self.assertEqual(ctx.exception.exit_code, 3)


if __name__ == "__main__":
    unittest.main()
