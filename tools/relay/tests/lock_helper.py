"""Subprocess helper: acquire one lock and print a JSON result."""
from __future__ import annotations

import json
import sys
from pathlib import Path

RELAY_DIR = Path(__file__).resolve().parents[1]
if str(RELAY_DIR) not in sys.path:
    sys.path.insert(0, str(RELAY_DIR))

from relaylib import config as config_mod  # noqa: E402
from relaylib.config import Workspace  # noqa: E402
from relaylib.lock import make_backend  # noqa: E402
from relaylib.util import RelayError  # noqa: E402


def main(argv: list[str]) -> int:
    pr = Path(argv[0])
    code_root = Path(argv[1])
    key = argv[2]
    claim = json.loads(argv[3])
    cfg = config_mod.load(pr)
    ws = Workspace(
        code_root=code_root,
        worktree_base=code_root,
        vcs=cfg.vcs,
        isolation=cfg.isolation,
        integrate=cfg.integrate,
    )
    try:
        acquired = make_backend(pr, cfg, ws).acquire(key, claim)
    except RelayError as exc:
        print(json.dumps({"error": exc.message, "exit_code": exc.exit_code}, ensure_ascii=False))
        return exc.exit_code
    print(json.dumps({"ok": acquired}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
