"""Persistence for raw captures, solver outputs, and sanitized errors."""

from __future__ import annotations

import os
import re
import stat
from datetime import datetime
from pathlib import Path
from typing import Any

from .config import Settings
from .models import ExtractionResult, QuestionOutput
from .redaction import redact_text, safe_json_dumps, truncated_redacted


def run_stamp() -> str:
    return datetime.now().strftime("%Y%m%d_%H%M%S")


def slugify(text: str, limit: int = 60) -> str:
    slug = re.sub(r"[^A-Za-z0-9]+", "-", text or "page").strip("-").lower()
    return (slug or "page")[:limit]


def _secure_file(path: Path) -> None:
    if os.name == "posix" and path.exists():
        try:
            path.chmod(stat.S_IRUSR | stat.S_IWUSR)
        except OSError:
            pass


def _write_private_text(path: Path, text: str) -> None:
    path.write_text(text, encoding="utf-8")
    _secure_file(path)


def ensure_dirs(settings: Settings) -> None:
    for path in (settings.output_dir, settings.raw_dir, settings.log_dir):
        path.mkdir(parents=True, exist_ok=True, mode=0o700)
        if os.name == "posix":
            try:
                path.chmod(0o700)
            except OSError:
                pass


def save_raw_extraction(result: ExtractionResult, settings: Settings) -> dict[str, str]:
    ensure_dirs(settings)
    stamp = run_stamp()
    base = f"{stamp}_{slugify(result.title or result.url)}"
    json_path = settings.raw_dir / f"{base}.json"
    text_path = settings.raw_dir / f"{base}.txt"
    html_path = settings.raw_dir / f"{base}.html"

    payload = result.to_dict()
    payload["_redaction"] = "Secrets, tokens, cookies, and auth params are redacted."
    _write_private_text(json_path, safe_json_dumps(payload))

    text = [
        f"Title: {result.title}",
        f"URL: {result.url}",
        f"Source: {result.source_kind}",
        "",
        "NOTES:",
        *[f"- {n}" for n in result.notes],
        "",
        "RENDERED TEXT:",
        result.rendered_text,
        "",
        "QUESTIONS:",
    ]
    for q in result.questions:
        text.extend(
            [
                f"\n[{q.id}] {q.title}",
                q.text,
                f"Links: {len(q.links)} | Tables: {len(q.tables)} | Media: {len(q.media)} | Files: {len(q.files)}",
            ]
        )
    _write_private_text(text_path, redact_text("\n".join(text)))
    if result.raw_html:
        _write_private_text(html_path, redact_text(result.raw_html))

    return {"json": str(json_path), "text": str(text_path), "html": str(html_path) if result.raw_html else ""}


def save_outputs(outputs: list[QuestionOutput], settings: Settings, *, source: str = "run") -> dict[str, str]:
    ensure_dirs(settings)
    stamp = run_stamp()
    payload: dict[str, Any] = {
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "source": source,
        "submission_enabled": False,
        "questions": [q.to_dict() for q in outputs],
    }
    json_path = settings.output_dir / f"{stamp}_solutions.json"
    _write_private_text(json_path, safe_json_dumps(payload))

    md: list[str] = ["# ROE LLM Assistant Solutions", "", f"Generated: {payload['generated_at']}", ""]
    for q in outputs:
        md.extend(
            [
                f"## {q.question_id}",
                "",
                f"**Verification:** {q.verification_status.get('status', 'unknown')}",
                "",
                "### Original question",
                q.original_question.get("text", ""),
                "",
                "### Requirements",
                safe_json_dumps(q.extracted_requirements),
                "",
                "### Proposed solution",
                str(q.proposed_solution.get("approach", "")),
                "",
                "### Proposed answer",
                safe_json_dumps(q.proposed_answer),
                "",
                "### Evidence / calculation",
                q.evidence_or_calculation or "None",
                "",
                "### Missing information",
                "\n".join(f"- {m}" for m in q.missing_information) or "- None",
                "",
                "---",
                "",
            ]
        )
    md_path = settings.output_dir / f"{stamp}_solutions.md"
    _write_private_text(md_path, redact_text("\n".join(md)))
    return {"json": str(json_path), "markdown": str(md_path)}


def append_error(message: str, settings: Settings, *, context: str = "solver") -> None:
    ensure_dirs(settings)
    path = settings.log_dir / "solver_errors.log"
    stamp = datetime.now().isoformat(timespec="seconds")
    line = f"{stamp} [{context}] {truncated_redacted(message, 1000)}\n"
    with path.open("a", encoding="utf-8") as fh:
        fh.write(redact_text(line))
    _secure_file(path)
