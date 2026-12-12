"""Shared tokenizer and token-budget implementation for all methods."""
from __future__ import annotations

import re
import unicodedata


TOKEN_PATTERN = re.compile(r"[A-Za-z0-9]+|[\u3400-\u4dbf\u4e00-\u9fff]", re.UNICODE)


def normalize_text(text: str) -> str:
    return unicodedata.normalize("NFKC", str(text or ""))


def tokenize(text: str) -> list[str]:
    return [token.lower() for token in TOKEN_PATTERN.findall(normalize_text(text))]


def token_count(text: str) -> int:
    return len(tokenize(text))


def stable_join(parts: list[str]) -> str:
    return "\n".join(part.rstrip() for part in parts if str(part or "").strip())
