"""Strict YAML subset for tools/relay/models.yaml (SR-MODEL-1).

Supported:
    key: scalar            (quoted or plain; trailing ' # comment' allowed)
    key: [a, b, "c d"]     (flow list of scalars)
    key:                   (followed by an indented mapping or '- item' list)
Indentation must be spaces. Anything else (block scalars, anchors, tags, flow
maps, tabs) raises YamlError, so a typo never silently changes model routing.
Values stay strings; callers convert numbers.
"""
from __future__ import annotations

from typing import Any

from .fm import _split_flow_list, _strip_comment, _unquote, _KEY_RE


class YamlError(Exception):
    def __init__(self, message: str, line_no: int = 0) -> None:
        super().__init__(message)
        self.message = message
        self.line_no = line_no

    def __str__(self) -> str:
        return f"line {self.line_no}: {self.message}" if self.line_no else self.message


def _scalar(value: str, line_no: int) -> Any:
    if value in ("|", ">") or value.startswith(("|", ">")):
        raise YamlError("block scalars are not supported", line_no)
    if value[0] in ("&", "*", "!"):
        raise YamlError("anchors, aliases and tags are not supported", line_no)
    if value.startswith("{"):
        raise YamlError("flow mappings are not supported", line_no)
    if value.startswith("["):
        if not value.endswith("]"):
            raise YamlError("unterminated flow list", line_no)
        return _split_flow_list(value[1:-1])
    return _unquote(value)


def parse(text: str) -> dict[str, Any]:
    rows: list[tuple[int, int, str]] = []
    for index, raw in enumerate(text.replace("\r\n", "\n").split("\n"), start=1):
        if "\t" in raw[: len(raw) - len(raw.lstrip())]:
            raise YamlError("tabs are not allowed for indentation", index)
        content = _strip_comment(raw).rstrip()
        if not content.strip():
            continue
        rows.append((index, len(content) - len(content.lstrip(" ")), content.strip()))

    pos = 0

    def block(indent: int) -> Any:
        nonlocal pos
        if pos >= len(rows):
            return {}
        is_list = rows[pos][2].startswith("- ") or rows[pos][2] == "-"
        result: Any = [] if is_list else {}
        while pos < len(rows):
            line_no, level, body = rows[pos]
            if level < indent:
                break
            if level > indent:
                raise YamlError("unexpected indentation", line_no)
            if is_list:
                if not body.startswith("- "):
                    raise YamlError("expected '- item'", line_no)
                item = body[2:].strip()
                if not item:
                    raise YamlError("empty list item", line_no)
                result.append(_scalar(item, line_no))
                pos += 1
                continue
            if body.startswith("- "):
                raise YamlError("list item where a key was expected", line_no)
            if ":" not in body:
                raise YamlError("expected 'key: value'", line_no)
            key, value = body.split(":", 1)
            key = _unquote(key.strip())
            if not _KEY_RE.match(key):
                raise YamlError(f"unsupported key {key!r}", line_no)
            if key in result:
                raise YamlError(f"duplicate key {key!r}", line_no)
            value = value.strip()
            pos += 1
            if value:
                result[key] = _scalar(value, line_no)
                continue
            if pos < len(rows) and rows[pos][1] > level:
                result[key] = block(rows[pos][1])
            else:
                result[key] = ""
        return result

    data = block(0) if rows else {}
    if pos != len(rows):
        raise YamlError("unexpected content", rows[pos][0])
    if not isinstance(data, dict):
        raise YamlError("top level must be a mapping")
    return data
