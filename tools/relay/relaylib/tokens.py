"""Token estimation (SR-LINT-3)."""
from __future__ import annotations


def estimate(text: str) -> int:
    """ASCII characters count as 1/4 token; non-ASCII as 1 token each."""
    ascii_count = sum(1 for ch in text if ord(ch) < 128)
    return ascii_count // 4 + (len(text) - ascii_count)
