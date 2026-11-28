"""Configuration loaded from environment / .env without leaking secrets."""

from __future__ import annotations

import os
import re
import stat
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit, urlunsplit

PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_CDP_URL = "http://127.0.0.1:9222"


def _as_bool(value: str | bool | None, default: bool = False) -> bool:
    if value is None:
        return default
    if isinstance(value, bool):
        return value
    return value.strip().lower() in {"1", "true", "yes", "on"}


def _as_int(value: str | int | None, default: int) -> int:
    try:
        return int(value) if value not in (None, "") else default
    except (TypeError, ValueError):
        return default


def _as_float(value: str | float | None, default: float) -> float:
    try:
        return float(value) if value not in (None, "") else default
    except (TypeError, ValueError):
        return default


def normalize_config_path(raw: str, default: Path) -> Path:
    """Resolve a configured path against PROJECT_ROOT, not the current directory.

    Backslashes are accepted for compatibility with older .env files copied from
    Windows; on Linux they are treated as separators. Relative paths, ``~``, and
    absolute paths are all resolved to a clean absolute Linux path.
    """
    if not raw:
        return default.resolve()
    path = Path(raw.replace("\\", "/")).expanduser()
    resolved = path if path.is_absolute() else PROJECT_ROOT / path
    return resolved.resolve()


def ensure_env_permissions(env_path: Path) -> None:
    """Keep sensitive configuration owner-only (0600) on POSIX systems."""
    if os.name != "posix" or not env_path.is_file():
        return
    try:
        target = stat.S_IRUSR | stat.S_IWUSR
        if env_path.stat().st_mode != target:
            env_path.chmod(target)
    except OSError:
        pass


def resolve_cdp_endpoint(cdp_url: str, cdp_host: str = "") -> str:
    """Return the CDP endpoint, applying the optional CDP_HOST override.

    CDP_HOST may be a hostname/IP or a full URL. When it is a host only, the
    scheme, port, and path of CDP_URL are preserved.
    """
    url = (cdp_url or DEFAULT_CDP_URL).strip()
    host = (cdp_host or "").strip()
    if not host or any(char.isspace() for char in host):
        return url
    if "://" in host:
        override = urlsplit(host)
        if override.scheme in {"http", "https"} and override.hostname:
            return host.rstrip("/")
        return url
    try:
        parts = urlsplit(url)
    except ValueError:
        return url
    if not parts.scheme or not parts.hostname:
        return url
    candidate = host
    if ":" in host and not host.startswith("[") and not re.fullmatch(r"[^\s:]+:\d+", host):
        candidate = f"[{host}]"
    try:
        override = urlsplit(f"http://{candidate}")
        override_host = override.hostname or ""
        override_port = override.port
    except ValueError:
        return url
    if not override_host:
        return url
    if ":" not in override_host and not re.fullmatch(r"[A-Za-z0-9._-]+", override_host):
        return url
    if ":" in override_host and not override_host.startswith("["):
        override_host = f"[{override_host}]"
    netloc = override_host
    port = override_port if override_port is not None else parts.port
    if port is not None:
        netloc = f"{netloc}:{port}"
    return urlunsplit((parts.scheme, netloc, parts.path, parts.query, parts.fragment))


@dataclass
class Settings:
    llm_api_key: str = ""
    llm_model: str = "gpt-4o-mini"
    llm_base_url: str = "https://api.openai.com/v1"
    cdp_url: str = DEFAULT_CDP_URL
    cdp_host: str = ""
    request_timeout_s: int = 60
    temperature: float = 0.0
    max_retries: int = 2
    verify_threshold: float = 0.75
    allow_auto_submit: bool = False
    output_dir: Path = field(default_factory=lambda: PROJECT_ROOT / "output")
    raw_dir: Path = field(default_factory=lambda: PROJECT_ROOT / "data" / "raw")
    log_dir: Path = field(default_factory=lambda: PROJECT_ROOT / "logs")

    @classmethod
    def load(cls, env_path: Path | None = None) -> "Settings":
        env_path = env_path or PROJECT_ROOT / ".env"
        try:
            from dotenv import load_dotenv

            load_dotenv(dotenv_path=env_path, override=False)
        except Exception:
            # A tiny fallback keeps the project usable if python-dotenv is absent.
            if env_path.exists():
                for raw in env_path.read_text(encoding="utf-8", errors="replace").splitlines():
                    line = raw.strip()
                    if not line or line.startswith("#") or "=" not in line:
                        continue
                    key, value = line.split("=", 1)
                    os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))
        ensure_env_permissions(env_path)

        def resolve_dir(name: str, default: Path) -> Path:
            return normalize_config_path(os.getenv(name, ""), default)

        return cls(
            llm_api_key=os.getenv("LLM_API_KEY") or os.getenv("OPENAI_API_KEY") or "",
            llm_model=os.getenv("LLM_MODEL") or "gpt-4o-mini",
            llm_base_url=os.getenv("LLM_BASE_URL") or "https://api.openai.com/v1",
            cdp_url=os.getenv("CDP_URL") or DEFAULT_CDP_URL,
            cdp_host=os.getenv("CDP_HOST") or "",
            request_timeout_s=_as_int(os.getenv("REQUEST_TIMEOUT_S"), 60),
            temperature=_as_float(os.getenv("LLM_TEMPERATURE"), 0.0),
            max_retries=_as_int(os.getenv("LLM_MAX_RETRIES"), 2),
            verify_threshold=_as_float(os.getenv("VERIFY_THRESHOLD"), 0.75),
            allow_auto_submit=_as_bool(os.getenv("ALLOW_AUTO_SUBMIT"), False),
            output_dir=resolve_dir("OUTPUT_DIR", PROJECT_ROOT / "output"),
            raw_dir=resolve_dir("RAW_DIR", PROJECT_ROOT / "data" / "raw"),
            log_dir=resolve_dir("LOG_DIR", PROJECT_ROOT / "logs"),
        )

    def cdp_endpoint(self) -> str:
        return resolve_cdp_endpoint(self.cdp_url, self.cdp_host)

    def llm_ready(self) -> tuple[bool, list[str]]:
        missing: list[str] = []
        if not self.llm_api_key.strip():
            missing.append("LLM_API_KEY")
        if not self.llm_base_url.strip():
            missing.append("LLM_BASE_URL")
        if not self.llm_model.strip():
            missing.append("LLM_MODEL")
        return (not missing), missing

    def config_errors(self, scope: str | None = None) -> list[str]:
        values: list[tuple[str, str]] = []
        if scope in (None, "llm"):
            values.append(("LLM_BASE_URL", self.llm_base_url))
        if scope in (None, "cdp"):
            values.append(("CDP_URL", self.cdp_url))
            values.append(("CDP_ENDPOINT", self.cdp_endpoint()))
        errors: list[str] = []
        for name, value in values:
            try:
                parts = urlsplit(value)
            except ValueError:
                errors.append(f"{name} is not a valid URL")
                continue
            if parts.scheme not in {"http", "https"} or not parts.hostname:
                errors.append(f"{name} must be an http(s) URL with a host")
            if parts.username or parts.password:
                errors.append(f"{name} must not contain embedded credentials")
        return errors

    def redacted_summary(self) -> dict[str, Any]:
        from .redaction import redact_url

        ready, missing = self.llm_ready()
        return {
            "llm_configured": ready,
            "llm_missing": missing,
            "llm_model": self.llm_model,
            "llm_base_url": redact_url(self.llm_base_url),
            "llm_api_key": "set" if self.llm_api_key else "not set",
            "cdp_url": redact_url(self.cdp_url),
            "cdp_host": redact_url(self.cdp_host),
            "cdp_endpoint": redact_url(self.cdp_endpoint()),
            "config_errors": self.config_errors(),
            "allow_auto_submit": self.allow_auto_submit,
            "output_dir": str(self.output_dir),
            "raw_dir": str(self.raw_dir),
            "log_dir": str(self.log_dir),
        }

    def __repr__(self) -> str:  # pragma: no cover - defensive
        s = self.redacted_summary()
        return f"Settings({s})"
