"""Strict frontmatter subset parser (SR-FMT-1, L15).

Supported syntax only:
    key: scalar
    key: [a, b, c]
    key:
      - item
Anything else (nested maps, block scalars, anchors, tags, flow maps) raises
FmError so lint can report L15 instead of silently ignoring content.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

_KEY_RE = re.compile(r"^[A-Za-z0-9_.-]+$")


class FmError(Exception):
    def __init__(self, message: str, line_no: int = 0) -> None:
        super().__init__(message)
        self.message = message
        self.line_no = line_no

    def __str__(self) -> str:
        if self.line_no:
            return f"line {self.line_no}: {self.message}"
        return self.message


def _strip_comment(value: str) -> str:
    quote: str | None = None
    for index, ch in enumerate(value):
        if quote:
            if ch == quote:
                quote = None
            continue
        if ch in ("'", '"'):
            quote = ch
        elif ch == "#" and (index == 0 or value[index - 1].isspace()):
            return value[:index]
    return value


def _unquote(value: str) -> str:
    value = value.strip()
    if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
        return value[1:-1]
    return value


def _split_flow_list(body: str) -> list[str]:
    items: list[str] = []
    current: list[str] = []
    quote: str | None = None
    for ch in body:
        if quote:
            current.append(ch)
            if ch == quote:
                quote = None
            continue
        if ch in ("'", '"'):
            quote = ch
            current.append(ch)
        elif ch == ",":
            item = "".join(current).strip()
            if item:
                items.append(_unquote(item))
            current = []
        else:
            current.append(ch)
    item = "".join(current).strip()
    if item:
        items.append(_unquote(item))
    return items


def parse(text: str) -> dict[str, Any]:
    """Parse the leading frontmatter block. No frontmatter -> empty dict."""
    normalized = text.replace("\r\n", "\n").replace("\r", "\n")
    lines = normalized.split("\n")
    if not lines or lines[0].strip() != "---":
        return {}
    end = None
    for index in range(1, len(lines)):
        if lines[index].strip() == "---":
            end = index
            break
    if end is None:
        raise FmError("frontmatter is not closed")

    data: dict[str, Any] = {}
    current_key: str | None = None
    for index in range(1, end):
        raw = lines[index]
        stripped = raw.strip()
        line_no = index + 1
        if not stripped or stripped.startswith("#"):
            continue
        if raw[:1] in (" ", "\t"):
            if current_key is None:
                raise FmError("indented value outside a key", line_no)
            if not stripped.startswith("- "):
                raise FmError("unsupported indented syntax", line_no)
            if isinstance(data.get(current_key), str):
                raise FmError("list item under a scalar value", line_no)
            item = _unquote(_strip_comment(stripped[2:]))
            if not item:
                raise FmError("empty list item", line_no)
            data.setdefault(current_key, [])
            data[current_key].append(item)
            continue

        current_key = None
        if ":" not in raw:
            raise FmError("expected 'key: value'", line_no)
        key, value = raw.split(":", 1)
        key = key.strip()
        if not _KEY_RE.match(key):
            raise FmError(f"unsupported key {key!r}", line_no)
        if key in data:
            raise FmError(f"duplicate key {key!r}", line_no)
        value = _strip_comment(value).strip()
        if value == "":
            data[key] = []
            current_key = key
            continue
        if value in ("|", ">") or value.startswith(("|", ">")):
            raise FmError("block scalars are not supported", line_no)
        if value[0] in ("&", "*", "!"):
            raise FmError("anchors, aliases and tags are not supported", line_no)
        if value.startswith("{"):
            raise FmError("flow mappings are not supported", line_no)
        if value.startswith("["):
            if not value.endswith("]"):
                raise FmError("unterminated flow list", line_no)
            data[key] = _split_flow_list(value[1:-1])
            continue
        data[key] = _unquote(value)
    return data


def parse_file(path: Path | str) -> dict[str, Any]:
    return parse(Path(path).read_text(encoding="utf-8"))


def scalar(data: dict[str, Any], key: str, default: str = "") -> str:
    value = data.get(key, default)
    if isinstance(value, list):
        return default
    return str(value)


def list_value(data: dict[str, Any], key: str) -> list[str]:
    value = data.get(key)
    if value is None:
        return []
    if isinstance(value, list):
        return [str(item) for item in value]
    return [str(value)]


def set_scalars(text: str, updates: dict[str, str]) -> str:
    """Set top-level scalar keys in the frontmatter, preserving every other line.

    Adds a frontmatter block when the document has none. Existing keys are replaced
    in place (including a following indented list); new keys go before the closing
    '---'. Values are written plain unless they need quoting.
    """
    def render(key: str, value: str) -> str:
        needs_quote = value == "" or any(ch in value for ch in ":#[]{}&*!|>'\"%@`") or value != value.strip()
        shown = '"' + value.replace('"', "'") + '"' if needs_quote else value
        return f"{key}: {shown}"

    normalized = text.replace("\r\n", "\n")
    lines = normalized.split("\n")
    if not lines or lines[0].strip() != "---":
        block = ["---", *(render(key, value) for key, value in updates.items()), "---"]
        return "\n".join(block) + "\n" + normalized
    end = next((index for index in range(1, len(lines)) if lines[index].strip() == "---"), None)
    if end is None:
        raise FmError("frontmatter is not closed")
    pending = dict(updates)
    out: list[str] = [lines[0]]
    index = 1
    while index < end:
        raw = lines[index]
        key = raw.split(":", 1)[0].strip() if ":" in raw and raw[:1] not in (" ", "\t") else None
        if key in pending:
            out.append(render(key, pending.pop(key)))
            index += 1
            while index < end and lines[index][:1] in (" ", "\t"):
                index += 1  # drop the old indented list under this key
            continue
        out.append(raw)
        index += 1
    out.extend(render(key, value) for key, value in pending.items())
    out.extend(lines[end:])
    return "\n".join(out)
