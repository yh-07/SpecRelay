"""Shared utilities: errors, time, atomic writes, subprocesses."""
from __future__ import annotations

import datetime as dt
import json
import os
import socket
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any, Iterable, Sequence


class RelayError(Exception):
    """An error carrying the process exit code required by SR-CLI-0."""

    def __init__(self, exit_code: int, message: str) -> None:
        super().__init__(message)
        self.exit_code = exit_code
        self.message = message


def now() -> dt.datetime:
    """Current time, overridable with RELAY_NOW for deterministic tests."""
    raw = os.environ.get("RELAY_NOW")
    if raw:
        return dt.datetime.fromisoformat(raw)
    return dt.datetime.now().astimezone()


def now_iso() -> str:
    return now().isoformat(timespec="seconds")


def today() -> str:
    return now().date().isoformat()


def current_os() -> str:
    if sys.platform.startswith("win"):
        return "windows"
    if sys.platform == "darwin":
        return "darwin"
    return "linux"


def hostname() -> str:
    return socket.gethostname()


def agent_name() -> str:
    return os.environ.get("RELAY_AGENT", "unknown")


def relay_home() -> Path:
    raw = os.environ.get("RELAY_HOME")
    return Path(raw) if raw else Path.home() / ".relay"


def read_text(path: Path | str) -> str:
    return Path(path).read_text(encoding="utf-8")


def atomic_write(path: Path | str, text: str, newline: str = "\n") -> None:
    """Write text via a temporary file + os.replace (NFR-3)."""
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=target.name + ".", dir=str(target.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline=newline) as handle:
            handle.write(text)
        os.replace(tmp_name, target)
    except BaseException:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise


def atomic_write_json(path: Path | str, data: Any) -> None:
    atomic_write(path, json.dumps(data, ensure_ascii=False, indent=2) + "\n")


def read_json(path: Path | str) -> Any:
    return json.loads(read_text(path))


def run(
    args: Sequence[str],
    cwd: Path | str | None = None,
    timeout: float = 120,
    env: dict[str, str] | None = None,
) -> subprocess.CompletedProcess[str]:
    """Run an external command with a list of args and a timeout."""
    try:
        return subprocess.run(
            [str(a) for a in args],
            cwd=str(cwd) if cwd is not None else None,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            env=env,
            shell=False,
        )
    except FileNotFoundError:
        raise RelayError(3, f"command not found: {args[0]}") from None
    except subprocess.TimeoutExpired:
        raise RelayError(3, f"command timed out: {' '.join(str(a) for a in args)}") from None
    except OSError as exc:
        raise RelayError(3, f"cannot run {args[0]}: {exc}") from None


def run_git(args: Sequence[str], cwd: Path | str, timeout: float = 120) -> subprocess.CompletedProcess[str]:
    return run(["git", "-C", str(cwd), *args], timeout=timeout)


def git_output(args: Sequence[str], cwd: Path | str, timeout: float = 120) -> str:
    result = run_git(args, cwd, timeout=timeout)
    if result.returncode != 0:
        detail = (result.stderr or result.stdout).strip()
        raise RelayError(3, f"git {' '.join(args)} failed: {detail}")
    return result.stdout


def git_ok(args: Sequence[str], cwd: Path | str, timeout: float = 120) -> bool:
    result = run_git(args, cwd, timeout=timeout)
    return result.returncode == 0


def run_shell(cmd: str, cwd: Path | str, timeout: float, os_name: str | None = None) -> subprocess.CompletedProcess[str]:
    """Run a verify/kb command in the platform shell (XP-g exception)."""
    platform = os_name or current_os()
    if platform == "windows":
        return run(["pwsh", "-NoProfile", "-Command", cmd], cwd=cwd, timeout=timeout)
    return run(["/bin/sh", "-c", cmd], cwd=cwd, timeout=timeout)


def require_newline(text: str) -> str:
    return text if text.endswith("\n") else text + "\n"


def split_lines(text: str) -> list[str]:
    return text.replace("\r\n", "\n").replace("\r", "\n").split("\n")


def rel_posix(path: Path | str, root: Path | str) -> str:
    return Path(path).resolve().relative_to(Path(root).resolve()).as_posix()


def unique(items: Iterable[str]) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for item in items:
        if item not in seen:
            seen.add(item)
            out.append(item)
    return out
