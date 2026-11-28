"""Strict JSON extraction from LLM responses."""

from __future__ import annotations

import json
from typing import Any

from ..redaction import truncated_redacted


class LLMJsonError(ValueError):
    pass


def strip_code_fences(text: str) -> str:
    out = (text or "").strip()
    if out.startswith("```"):
        out = re_sub_fence(out)
    return out.strip()


def re_sub_fence(text: str) -> str:
    lines = text.splitlines()
    if lines and lines[0].lstrip().startswith("```"):
        lines = lines[1:]
    if lines and lines[-1].strip() == "```":
        lines = lines[:-1]
    return "\n".join(lines)


def extract_json(text: str) -> Any:
    cleaned = strip_code_fences(text)
    decoder = json.JSONDecoder()
    starts = [i for i, ch in enumerate(cleaned) if ch in "{["]
    if not starts:
        raise LLMJsonError("No JSON object or array found: " + truncated_redacted(cleaned, 160))
    errors: list[str] = []
    for start in starts:
        try:
            obj, _ = decoder.raw_decode(cleaned[start:])
            return obj
        except json.JSONDecodeError as exc:
            errors.append(str(exc))
    raise LLMJsonError("Invalid JSON: " + truncated_redacted("; ".join(errors), 240))


def parse_strict_json(text: str, *, expected: type = dict) -> Any:
    obj = extract_json(text)
    if not isinstance(obj, expected):
        raise LLMJsonError(f"Expected {expected.__name__}, got {type(obj).__name__}")
    return obj
