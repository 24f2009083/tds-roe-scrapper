"""Redaction helpers: nothing sensitive should reach logs or saved debug files."""

from __future__ import annotations

import json
import re
from typing import Any
from urllib.parse import parse_qsl, urlsplit, urlunsplit

_JWT_RE = re.compile(r"\beyJ[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\b")
_SK_KEY_RE = re.compile(r"\bsk-[A-Za-z0-9_-]{8,}\b")
_BEARER_RE = re.compile(r"(?i)\b(bearer\s+)[A-Za-z0-9._~+/=-]{8,}")
_SENSITIVE_PARAM_RE = re.compile(
    r"(?i)\b(launch_token|access_token|refresh_token|api_key|apikey|auth|authorization|session|jwt|secret|password|token|code)=([^&\s\"'<>#]+)"
)
_COOKIE_RE = re.compile(r"(?i)\b(cookie|set-cookie)\s*:\s*[^\r\n]+")
_AUTH_HEADER_RE = re.compile(r"(?i)\b(authorization)\s*:\s*([^\r\n]+)")
_ENCODED_PARAM_RE = re.compile(
    r"(?i)(launch[_-]?token|access[_-]?token|refresh[_-]?token|api[_-]?key|token|jwt|session|secret|password)(%3D|%253D|=)([^\s&\"'<>#]*)"
)
_ENCODED_JWT_RE = re.compile(r"eyJ[A-Za-z0-9%_\-]+\.[A-Za-z0-9%_\-]+\.[A-Za-z0-9%_\-]+")
_SENSITIVE_KEYS = {
    "api_key",
    "apikey",
    "authorization",
    "cookie",
    "launch_token",
    "token",
    "access_token",
    "refresh_token",
    "secret",
    "password",
    "jwt",
    "session",
    "code",
}


def _redact_param(match: re.Match[str]) -> str:
    value = match.group(2)
    if "REDACTED" in value:
        return f"{match.group(1)}={value}"
    return f"{match.group(1)}=[REDACTED]"


def _redact_encoded_param(match: re.Match[str]) -> str:
    separator = match.group(2)
    value = match.group(3)
    if separator == "=" and "REDACTED" in value:
        return match.group(0)
    return f"{match.group(1)}{separator}[REDACTED]"


def _redact_auth_header(match: re.Match[str]) -> str:
    value = match.group(2)
    if value.lower().startswith("bearer "):
        return match.group(0)
    return f"{match.group(1)}: [REDACTED]"


def _is_sensitive_key(key: str) -> bool:
    lowered = key.lower()
    if lowered in _SENSITIVE_KEYS:
        return True
    return any(
        marker in lowered
        for marker in ("api_key", "apikey", "token", "secret", "password", "cookie", "auth", "jwt", "session", "code")
    )


def redact_text(text: str) -> str:
    if not text:
        return text
    out = _ENCODED_JWT_RE.sub("[JWT_REDACTED]", text)
    out = _JWT_RE.sub("[JWT_REDACTED]", out)
    out = _ENCODED_PARAM_RE.sub(_redact_encoded_param, out)
    out = _SK_KEY_RE.sub("[API_KEY_REDACTED]", out)
    out = _BEARER_RE.sub(r"\1[TOKEN_REDACTED]", out)
    out = _SENSITIVE_PARAM_RE.sub(_redact_param, out)
    out = _COOKIE_RE.sub(r"\1: [REDACTED]", out)
    out = _AUTH_HEADER_RE.sub(_redact_auth_header, out)
    return out


def redact_url(url: str) -> str:
    if not url:
        return url
    try:
        parts = urlsplit(url)
    except ValueError:
        return redact_text(url)
    query = parse_qsl(parts.query, keep_blank_values=True)
    safe_query = [
        (k, "[REDACTED]" if _is_sensitive_key(k) else redact_text(v))
        for k, v in query
    ]
    fragment = redact_text(parts.fragment) if parts.fragment else ""
    # Re-encode manually to avoid urllib quote differences for blob:/data: URLs.
    encoded_query = "&".join(f"{k}={v}" for k, v in safe_query)
    return urlunsplit((parts.scheme, parts.netloc, parts.path, encoded_query, fragment))


def scrub(value: Any, key: str | None = None) -> Any:
    if key and _is_sensitive_key(key):
        if isinstance(value, str) and value in {"", "set", "not set", "[REDACTED]"}:
            return value
        return "[REDACTED]"
    if isinstance(value, str):
        if key and key.lower() in {"href", "url", "src", "link", "endpoint"}:
            return redact_url(value)
        return redact_text(value)
    if isinstance(value, dict):
        return {str(k): scrub(v, str(k)) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [scrub(v, key) for v in value]
    if isinstance(value, PathLike):
        return str(value)
    return value


try:  # pragma: no cover - PathLike is in pathlib/os on all supported Pythons
    from os import PathLike
except ImportError:  # pragma: no cover
    PathLike = ()  # type: ignore[assignment,misc]


def safe_json_dumps(value: Any, *, indent: int = 2) -> str:
    return json.dumps(scrub(value), ensure_ascii=False, indent=indent, default=str)


def truncated_redacted(text: str, limit: int = 300) -> str:
    result = redact_text(text or "")
    return result if len(result) <= limit else result[:limit] + "...[truncated]"
