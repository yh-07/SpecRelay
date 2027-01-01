#!/usr/bin/env python3
"""Export the repository to plain-text bundles (and restore them).

Use this when only .txt/.md uploads are allowed (e.g. sharing code for review).
Stdlib only; works on Windows and Linux.

Export (default: all git-tracked text files, ~300 KB per part):
    python scripts/export_src_txt.py
    python scripts/export_src_txt.py --out-dir out --limit-kb 200 --include "tools/relay/*" --include "docs/*"

Restore bundles into a directory (round trip):
    python scripts/export_src_txt.py --restore specrelay-src-part1.txt specrelay-src-part2.txt --dest restored

Bundle format (one block per file):
    ===== FILE: <posix path> =====
    <content>
    ===== END: <posix path> =====
"""
from __future__ import annotations

import argparse
import fnmatch
import re
import subprocess
import sys
from pathlib import Path

BINARY_SUFFIXES = {
    ".png", ".jpg", ".jpeg", ".gif", ".bmp", ".ico", ".pdf", ".zip", ".gz", ".tar", ".7z",
    ".pyc", ".pyo", ".so", ".dll", ".exe", ".bin", ".whl", ".docx", ".xlsx", ".pptx",
}
BLOCK_RE = re.compile(r"\n===== FILE: (.+?) =====\n(.*?)\n===== END: \1 =====\n", re.S)


def tracked_files(root: Path) -> list[str]:
    try:
        result = subprocess.run(
            ["git", "-C", str(root), "ls-files", "-z"],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120,
        )
    except (OSError, subprocess.TimeoutExpired):
        result = None
    if result is not None and result.returncode == 0:
        return sorted(name for name in result.stdout.split("\0") if name)
    # Not a git checkout: walk the tree, skipping VCS/cache directories.
    skip = {".git", "__pycache__", ".venv", "node_modules"}
    return sorted(
        path.relative_to(root).as_posix()
        for path in root.rglob("*")
        if path.is_file() and not (skip & set(path.relative_to(root).parts))
    )


def is_text(path: Path) -> bool:
    if path.suffix.lower() in BINARY_SUFFIXES:
        return False
    try:
        chunk = path.read_bytes()[:8192]
    except OSError:
        return False
    if b"\0" in chunk:
        return False
    try:
        chunk.decode("utf-8")
    except UnicodeDecodeError:
        return False
    return True


def select(files: list[str], includes: list[str], excludes: list[str]) -> list[str]:
    chosen = [f for f in files if not includes or any(fnmatch.fnmatchcase(f, p) for p in includes)]
    return [f for f in chosen if not any(fnmatch.fnmatchcase(f, p) for p in excludes)]


def export(root: Path, out_dir: Path, prefix: str, limit: int, includes: list[str], excludes: list[str]) -> list[Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    for old in out_dir.glob(f"{prefix}-part*.txt"):
        old.unlink()
    parts: list[Path] = []
    buffer: list[str] = []
    size = 0
    skipped: list[str] = []

    def flush() -> None:
        nonlocal buffer, size
        if not buffer:
            return
        path = out_dir / f"{prefix}-part{len(parts) + 1}.txt"
        path.write_text("".join(buffer), encoding="utf-8", newline="\n")
        parts.append(path)
        buffer, size = [], 0

    for name in select(tracked_files(root), includes, excludes):
        path = root / name
        if not path.is_file() or not is_text(path):
            skipped.append(name)
            continue
        text = path.read_text(encoding="utf-8").replace("\r\n", "\n")
        block = f"\n===== FILE: {name} =====\n{text}\n===== END: {name} =====\n"
        length = len(block.encode("utf-8"))
        if size and size + length > limit:
            flush()
        buffer.append(block)
        size += length
    flush()
    for path in parts:
        print(f"{path}  {path.stat().st_size} bytes")
    if skipped:
        print(f"skipped {len(skipped)} binary/missing file(s): {', '.join(skipped[:10])}", file=sys.stderr)
    return parts


def restore(bundles: list[Path], dest: Path) -> int:
    count = 0
    for bundle in bundles:
        text = bundle.read_text(encoding="utf-8-sig")
        if not text.startswith("\n"):
            text = "\n" + text
        for match in BLOCK_RE.finditer(text):
            name = match.group(1)
            target = (dest / name).resolve()
            if dest.resolve() not in target.parents:
                raise SystemExit(f"refusing to write outside {dest}: {name}")
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(match.group(2), encoding="utf-8", newline="\n")
            count += 1
    print(f"restored {count} file(s) into {dest}")
    return count


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--root", default=".", help="repository root (default: .)")
    ap.add_argument("--out-dir", default=".", help="where to write bundles (default: .)")
    ap.add_argument("--prefix", default="specrelay-src", help="bundle file prefix")
    ap.add_argument("--limit-kb", type=int, default=300, help="max size per bundle in KB (default: 300)")
    ap.add_argument("--include", action="append", default=[], help="glob to include (repeatable)")
    ap.add_argument("--exclude", action="append", default=[], help="glob to exclude (repeatable)")
    ap.add_argument("--restore", nargs="+", type=Path, help="bundle files to restore instead of exporting")
    ap.add_argument("--dest", default="restored", help="destination for --restore")
    args = ap.parse_args(argv)
    if args.restore:
        restore(args.restore, Path(args.dest))
        return 0
    parts = export(Path(args.root).resolve(), Path(args.out_dir), args.prefix,
                   max(1, args.limit_kb) * 1024, args.include, args.exclude)
    return 0 if parts else 1


if __name__ == "__main__":
    raise SystemExit(main())
