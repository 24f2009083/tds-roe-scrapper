"""Command-line interface for the Ubuntu/WSL2 ROE LLM assistant."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from . import storage
from .browser.connection import BrowserSession, check_browser_connection
from .browser.extractor import extract_from_page
from .browser.html_extractor import extract_from_html
from .config import PROJECT_ROOT, Settings
from .llm.client import LLMClient
from .logging_setup import setup_logging
from .pipeline import Pipeline
from .redaction import redact_url, safe_json_dumps, truncated_redacted


def _print(payload: Any) -> None:
    print(safe_json_dumps(payload))


def _settings(args: argparse.Namespace) -> Settings:
    settings = Settings.load()
    cdp = getattr(args, "cdp_url", None)
    if cdp:
        settings.cdp_url = cdp
        settings.cdp_host = ""
    host = getattr(args, "cdp_host", None)
    if host:
        settings.cdp_host = host
    storage.ensure_dirs(settings)
    setup_logging(settings)
    return settings


def _llm(settings: Settings, *, require: bool = False) -> LLMClient | None:
    client = LLMClient(settings)
    if require and not client.ready:
        raise SystemExit("LLM not configured. Copy .env.example to .env and set LLM_API_KEY.")
    return client if client.ready else None


def _read_html(path: str) -> str:
    p = Path(path)
    if not p.is_absolute():
        p = PROJECT_ROOT / p
    return p.read_text(encoding="utf-8", errors="replace")


def cmd_check_browser(args: argparse.Namespace) -> None:
    settings = _settings(args)
    summary = check_browser_connection(settings.cdp_endpoint())
    if not summary.get("ok"):
        _print(summary)
        raise SystemExit(1)
    try:
        with BrowserSession(settings.cdp_endpoint()) as session:
            page = session.current_page()
            extraction = extract_from_page(page, settings)
        summary["extraction"] = {
            "title": extraction.title,
            "url": extraction.url,
            "questions": len(extraction.questions),
            "links": len(extraction.links),
            "tables": len(extraction.tables),
            "media": len(extraction.media),
            "notes": extraction.notes,
            "raw_paths": extraction.raw_paths,
        }
    except Exception as exc:
        summary["extraction_error"] = truncated_redacted(str(exc), 300)
    _print(summary)


def cmd_check_llm(args: argparse.Namespace) -> None:
    settings = _settings(args)
    client = LLMClient(settings)
    result = client.test_connection()
    result["config"] = settings.redacted_summary()
    _print(result)
    if not result.get("ok"):
        raise SystemExit(1)


def cmd_extract(args: argparse.Namespace) -> None:
    settings = _settings(args)
    if args.html:
        extraction = extract_from_html(_read_html(args.html), settings, url=args.url or "saved-html://practice")
        if not extraction.raw_paths:
            extraction.raw_paths = storage.save_raw_extraction(extraction, settings)
    else:
        with BrowserSession(settings.cdp_endpoint()) as session:
            extraction = extract_from_page(session.current_page(), settings)
    _print(
        {
            "ok": True,
            "source": extraction.source_kind,
            "title": extraction.title,
            "url": extraction.url,
            "questions": [{"id": q.id, "title": q.title} for q in extraction.questions],
            "links": len(extraction.links),
            "tables": len(extraction.tables),
            "media": len(extraction.media),
            "files": len(extraction.files),
            "notes": extraction.notes,
            "raw_paths": extraction.raw_paths,
        }
    )


def cmd_solve(args: argparse.Namespace) -> None:
    settings = _settings(args)
    llm = _llm(settings)
    if args.html:
        extraction = extract_from_html(_read_html(args.html), settings, url=args.url or "saved-html://practice")
    else:
        with BrowserSession(settings.cdp_endpoint()) as session:
            extraction = extract_from_page(session.current_page(), settings)
    result = Pipeline(settings, llm).run(
        extraction,
        allow_browser_actions=args.allow_browser_actions,
    )
    paths = storage.save_outputs(result.outputs, settings, source=extraction.source_kind)
    _print(
        {
            "ok": True,
            "source": extraction.source_kind,
            "solved": len(result.outputs),
            "skipped": result.skipped,
            "verification": [
                {"id": o.question_id, "status": o.verification_status.get("status")} for o in result.outputs
            ],
            "output_paths": paths,
            "submission_performed": False,
        }
    )


def cmd_test(args: argparse.Namespace) -> None:
    settings = _settings(args)
    html_path = args.html or "tests/fixtures/practice_assignment.html"
    extraction = extract_from_html(_read_html(html_path), settings, url="saved-html://practice")
    result = Pipeline(settings, llm=None).run(extraction)
    paths = storage.save_outputs(result.outputs, settings, source="test-mode")
    ok = len(result.outputs) >= 1 and not result.skipped
    _print(
        {
            "ok": ok,
            "mode": "offline-saved-html",
            "fixture": html_path,
            "questions": len(result.outputs),
            "classification": [o.classification.get("task_types") for o in result.outputs],
            "output_paths": paths,
            "submission_performed": False,
        }
    )
    if not ok:
        raise SystemExit(1)


def cmd_submit(args: argparse.Namespace) -> None:
    _print(
        {
            "ok": False,
            "error": "Submission is disabled. It must be explicitly enabled and tested before use.",
            "submission_performed": False,
        }
    )
    raise SystemExit(2)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="roe-assistant", description="ROE LLM assistant (Ubuntu/WSL2)")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("check-browser", help="Test CDP connection and read current Chrome tab")
    p.add_argument("--cdp-url", default=None, help="Override CDP_URL from .env")
    p.add_argument("--cdp-host", default=None, help="Override CDP_HOST from .env")
    p.set_defaults(func=cmd_check_browser)

    p = sub.add_parser("check-llm", help="Test LLM connection with a strict JSON ping")
    p.set_defaults(func=cmd_check_llm)

    p = sub.add_parser("extract", help="Extract page content and save raw debug files")
    p.add_argument("--cdp-url", default=None, help="Override CDP_URL from .env")
    p.add_argument("--cdp-host", default=None, help="Override CDP_HOST from .env")
    p.add_argument("--html", help="Use saved HTML instead of Chrome")
    p.add_argument("--url", help="Logical URL to record with saved HTML")
    p.set_defaults(func=cmd_extract)

    p = sub.add_parser("solve", help="Extract, classify, solve, and verify (no submission)")
    p.add_argument("--cdp-url", default=None, help="Override CDP_URL from .env")
    p.add_argument("--cdp-host", default=None, help="Override CDP_HOST from .env")
    p.add_argument("--html", help="Use saved HTML instead of Chrome")
    p.add_argument("--url", help="Logical URL to record with saved HTML")
    p.add_argument("--allow-browser-actions", action="store_true", help="Allow planner to consider actions; still gated by .env")
    p.set_defaults(func=cmd_solve)

    p = sub.add_parser("test", help="Offline test with saved practice HTML")
    p.add_argument("--html", help="Path to a saved HTML fixture")
    p.set_defaults(func=cmd_test)

    p = sub.add_parser("submit", help="Disabled submission stub")
    p.set_defaults(func=cmd_submit)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    args.func(args)
    return 0


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
