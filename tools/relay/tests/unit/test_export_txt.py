from __future__ import annotations

import contextlib
import importlib.util
import io
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[4] / "scripts" / "export_src_txt.py"


def load():
    spec = importlib.util.spec_from_file_location("export_src_txt", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class ExportTxtTests(unittest.TestCase):
    def test_round_trip_split_and_binary_skip(self) -> None:
        mod = load()
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "src"
            (root / "a").mkdir(parents=True)
            (root / "a" / "x.py").write_text("print('中文')\n", encoding="utf-8")
            (root / "b.md").write_text("# doc\n" + "y" * 3000 + "\n", encoding="utf-8")
            (root / "img.png").write_bytes(b"\x89PNG\0\0")
            out = Path(tmp) / "out"
            with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                parts = mod.export(root, out, "t", 2048, [], [])
            self.assertGreaterEqual(len(parts), 2)
            dest = Path(tmp) / "back"
            with contextlib.redirect_stdout(io.StringIO()):
                restored = mod.restore(parts, dest)
            self.assertEqual(restored, 2)
            self.assertEqual((dest / "a" / "x.py").read_text(encoding="utf-8"), "print('中文')\n")
            self.assertFalse((dest / "img.png").exists())

    def test_restore_rejects_path_escape(self) -> None:
        mod = load()
        with tempfile.TemporaryDirectory() as tmp:
            bundle = Path(tmp) / "evil.txt"
            bundle.write_text("\n===== FILE: ../x =====\nz\n===== END: ../x =====\n", encoding="utf-8")
            with self.assertRaises(SystemExit):
                mod.restore([bundle], Path(tmp) / "d")


if __name__ == "__main__":
    unittest.main()
