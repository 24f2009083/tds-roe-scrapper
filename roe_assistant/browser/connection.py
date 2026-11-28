"""Connect to an already-running Chrome over CDP. Never launches or modifies Chrome."""

from __future__ import annotations

from typing import Any
from urllib.parse import urlsplit, urlunsplit

import requests
from playwright.sync_api import Browser, Page, Playwright, sync_playwright

from ..config import DEFAULT_CDP_URL, resolve_cdp_endpoint
from ..redaction import redact_text, redact_url, truncated_redacted

_CDP_HINT = (
    "Chrome must already be running on Windows with --remote-debugging-port=9222 "
    "and remote debugging enabled. "
    "On WSL2, 127.0.0.1 usually reaches a Windows listener via localhost forwarding; "
    "if it does not, set CDP_HOST to the Windows host IP from /etc/resolv.conf "
    "(nameserver) and start Chrome with --remote-debugging-address=0.0.0.0. "
    "Check the Windows firewall if the port is still unreachable."
)


def _safe_endpoint(cdp_url: str) -> str:
    """Strip credentials/query data before probing or reporting a CDP endpoint."""
    try:
        parts = urlsplit((cdp_url or DEFAULT_CDP_URL).strip())
        if parts.scheme not in {"http", "https"} or not parts.hostname:
            return ""
        hostname = parts.hostname
        netloc = f"[{hostname}]" if ":" in hostname else hostname
        if parts.port is not None:
            netloc = f"{netloc}:{parts.port}"
        return urlunsplit((parts.scheme, netloc, parts.path.rstrip("/"), "", ""))
    except ValueError:
        return ""


def cdp_http_probe(cdp_url: str, timeout: float = 3.0) -> dict[str, Any]:
    """Read-only HTTP check of the CDP endpoint; sends no cookies or auth headers."""
    endpoint = _safe_endpoint(cdp_url)
    result: dict[str, Any] = {"ok": False, "endpoint": redact_url(endpoint)}
    if not endpoint:
        result["error"] = "CDP_URL must be an http(s) URL with a host"
        return result
    probe_url = f"{endpoint}/json/version"
    result["probe_url"] = redact_url(probe_url)
    try:
        response = requests.get(probe_url, timeout=timeout, headers={"Accept": "application/json"})
    except requests.RequestException as exc:
        result["error"] = truncated_redacted(str(exc))
        return result
    result["http_status"] = response.status_code
    if response.status_code >= 400:
        result["error"] = f"CDP endpoint returned HTTP {response.status_code}"
        return result
    result["ok"] = True
    return result


class BrowserSession:
    def __init__(self, cdp_url: str, cdp_host: str = ""):
        self.cdp_url = resolve_cdp_endpoint(cdp_url, cdp_host)
        self.playwright: Playwright | None = None
        self.browser: Browser | None = None

    def __enter__(self) -> "BrowserSession":
        self.playwright = sync_playwright().start()
        try:
            self.browser = self.playwright.chromium.connect_over_cdp(self.cdp_url)
        except Exception:
            self.playwright.stop()
            self.playwright = None
            raise
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        # For connect_over_cdp, stopping Playwright disconnects without closing Chrome.
        if self.playwright is not None:
            self.playwright.stop()
        self.browser = None
        self.playwright = None

    def pages(self) -> list[Page]:
        if self.browser is None:
            raise RuntimeError("BrowserSession is not connected")
        pages: list[Page] = []
        for context in self.browser.contexts:
            pages.extend(context.pages)
        return pages

    def current_page(self) -> Page:
        pages = self.pages()
        if not pages:
            raise RuntimeError("No open Chrome tabs found over CDP")
        usable = [
            p
            for p in pages
            if p.url and not p.url.startswith(("chrome://", "about:", "devtools://"))
        ]
        return (usable or pages)[0]

    def summary(self) -> dict[str, Any]:
        pages = self.pages()
        current = self.current_page()
        return {
            "ok": True,
            "cdp_url": redact_url(self.cdp_url),
            "page_count": len(pages),
            "current_title": redact_text(current.title()),
            "current_url": redact_url(current.url),
            "pages": [
                {"title": redact_text(p.title()), "url": redact_url(p.url)} for p in pages[:20]
            ],
        }


def check_browser_connection(
    cdp_url: str, cdp_host: str = "", *, probe_timeout: float = 3.0
) -> dict[str, Any]:
    endpoint = resolve_cdp_endpoint(cdp_url, cdp_host)
    probe = cdp_http_probe(endpoint, timeout=probe_timeout)
    if not probe.get("ok"):
        return {
            "ok": False,
            "cdp_url": redact_url(endpoint),
            "probe": probe,
            "error": probe.get("error", "CDP HTTP probe failed"),
            "hint": _CDP_HINT,
        }
    try:
        with BrowserSession(endpoint) as session:
            summary = session.summary()
    except Exception as exc:
        error = truncated_redacted(str(exc))
        if probe.get("error"):
            error = f"{probe['error']} | {error}"
        return {
            "ok": False,
            "cdp_url": redact_url(endpoint),
            "probe": probe,
            "error": error,
            "hint": _CDP_HINT,
        }
    summary["probe"] = probe
    return summary
