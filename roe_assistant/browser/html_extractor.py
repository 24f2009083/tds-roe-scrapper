"""Offline extraction from saved HTML (test mode, no browser required)."""

from __future__ import annotations

import re
from html.parser import HTMLParser
from typing import Any
from urllib.parse import urlparse

from ..config import Settings
from ..logging_setup import get_logger
from ..models import (
    ExtractionResult,
    FileInfo,
    LinkInfo,
    MediaInfo,
    QuestionRecord,
    TableInfo,
)
from ..redaction import redact_text, redact_url

log = get_logger(__name__)

_QUESTION_RE = re.compile(r"^\s*\d+\s|question|task|problem|assignment", re.I)
_PREVIEW_RE = re.compile(r"preview|starter|dataset preview|policy|answer key|solution", re.I)
_FILE_RE = re.compile(r"\.(json|csv|tsv|txt|pdf|mp4|webm|zip|docx?|xlsx?|png|jpe?g)$", re.I)


def _clean(text: str) -> str:
    return re.sub(r"\s+", " ", text or "").strip()


class _AssignmentParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.title_parts: list[str] = []
        self.text_parts: list[str] = []
        self.links: list[LinkInfo] = []
        self.tables: list[TableInfo] = []
        self.media: list[MediaInfo] = []
        self.files: list[FileInfo] = []
        self.details_stack: list[dict[str, Any]] = []
        self.finished_details: list[dict[str, Any]] = []
        self.link_stack: list[dict[str, Any]] = []
        self.table_stack: list[dict[str, Any]] = []
        self.cell_stack: list[dict[str, Any]] = []
        self.stack: list[str] = []
        self.ignore_depth = 0

    def _attrs(self, attrs: list[tuple[str, str | None]]) -> dict[str, str]:
        return {k: (v or "") for k, v in attrs}

    def _current_detail(self) -> dict[str, Any] | None:
        return self.details_stack[-1] if self.details_stack else None

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        tag = tag.lower()
        a = self._attrs(attrs)
        self.stack.append(tag)
        if tag in {"script", "style", "noscript"}:
            self.ignore_depth += 1
        if self.ignore_depth:
            return

        if tag == "details":
            self.details_stack.append(
                {
                    "id": a.get("id", ""),
                    "title_parts": [],
                    "text_parts": [],
                    "children": [],
                    "links": [],
                    "tables": [],
                    "media": [],
                    "files": [],
                    "summary_depth": 0,
                }
            )
        elif tag == "summary" and self._current_detail():
            self._current_detail()["summary_depth"] += 1
        elif tag == "a":
            self.link_stack.append({"href": a.get("href", ""), "download": a.get("download", ""), "parts": []})
        elif tag == "table":
            self.table_stack.append({"caption": "", "rows": []})
        elif tag == "tr" and self.table_stack:
            self.table_stack[-1]["rows"].append([])
        elif tag in {"th", "td"} and self.table_stack:
            self.cell_stack.append({"parts": []})
        elif tag in {"img", "video", "canvas", "svg", "picture", "iframe"}:
            item = MediaInfo(
                kind=tag,
                src=redact_url(a.get("src", "") or a.get("data-src", "")),
                alt=redact_text(a.get("alt", "")),
                width=int(a["width"]) if a.get("width", "").isdigit() else None,
                height=int(a["height"]) if a.get("height", "").isdigit() else None,
                active=True,
                note="saved-HTML snapshot",
            )
            self.media.append(item)
            if self._current_detail():
                self._current_detail()["media"].append(item)

    def handle_endtag(self, tag: str) -> None:
        tag = tag.lower()
        if tag in {"script", "style", "noscript"} and self.ignore_depth:
            self.ignore_depth -= 1
        if self.ignore_depth and tag not in {"script", "style", "noscript"}:
            if self.stack and self.stack[-1] == tag:
                self.stack.pop()
            return

        if tag == "summary" and self._current_detail() and self._current_detail()["summary_depth"]:
            self._current_detail()["summary_depth"] -= 1
        elif tag == "a" and self.link_stack:
            ctx = self.link_stack.pop()
            href = ctx["href"]
            link = LinkInfo(
                text=redact_text(_clean(" ".join(ctx["parts"]))),
                href=redact_url(href),
                download=redact_text(ctx["download"]),
            )
            self.links.append(link)
            if self._current_detail():
                self._current_detail()["links"].append(link)
            if ctx["download"] or href.startswith(("blob:", "data:")) or _FILE_RE.search(href):
                ext = (ctx["download"] or href.split(".")[-1]).lower()
                self.files.append(FileInfo(name=link.text or href.split("/")[-1], href=link.href, kind=ext))
                if self._current_detail():
                    self._current_detail()["files"].append(self.files[-1])
        elif tag in {"th", "td"} and self.cell_stack and self.table_stack:
            cell = self.cell_stack.pop()["parts"]
            if self.table_stack[-1]["rows"]:
                self.table_stack[-1]["rows"][-1].append(redact_text(_clean(" ".join(cell))))
        elif tag == "table" and self.table_stack:
            table_ctx = self.table_stack.pop()
            table = TableInfo(rows=table_ctx["rows"], caption=redact_text(_clean(table_ctx["caption"])))
            self.tables.append(table)
            if self._current_detail():
                self._current_detail()["tables"].append(table)
        elif tag == "details" and self.details_stack:
            cand = self.details_stack.pop()
            if self.details_stack:
                self.details_stack[-1]["children"].append(cand)
            else:
                self.finished_details.append(cand)

        if self.stack and self.stack[-1] == tag:
            self.stack.pop()

    def handle_data(self, data: str) -> None:
        if self.ignore_depth:
            return
        text = data or ""
        if "title" in self.stack:
            self.title_parts.append(text)
        self.text_parts.append(text)
        for link in self.link_stack:
            link["parts"].append(text)
        for cell in self.cell_stack:
            cell["parts"].append(text)
        if self.table_stack and "caption" in self.stack and self.table_stack[-1]:
            self.table_stack[-1]["caption"] += text
        cand = self._current_detail()
        if cand:
            if cand["summary_depth"]:
                cand["title_parts"].append(text)
            else:
                cand["text_parts"].append(text)


def _candidate_text(cand: dict[str, Any]) -> str:
    text = _clean(" ".join(cand["text_parts"]))
    for child in cand.get("children", []):
        child_text = _candidate_text(child)
        if child_text:
            text = text.replace(child_text, " ")
    return _clean(text)


def extract_from_html(html: str, settings: Settings, *, url: str = "saved-html://practice", source_kind: str = "html") -> ExtractionResult:
    parser = _AssignmentParser()
    parser.feed(html)
    parser.close()

    title = _clean(" ".join(parser.title_parts))
    rendered = _clean(" ".join(parser.text_parts))

    questions: list[QuestionRecord] = []
    for i, cand in enumerate(parser.finished_details):
        cand_title = _clean(" ".join(cand["title_parts"]))
        ident = cand["id"] or f"q-{i + 1}"
        if not _QUESTION_RE.search(cand_title) and not re.match(r"^(q-|question|hq-)", ident, re.I):
            continue
        if _PREVIEW_RE.search(cand_title) and not re.match(r"^\s*\d+\s", cand_title):
            continue
        text = _candidate_text(cand)
        if len(text) < 20:
            continue
        questions.append(
            QuestionRecord(
                id=redact_text(ident),
                title=redact_text(cand_title),
                text=redact_text(text),
                index=i,
                links=cand["links"],
                tables=cand["tables"],
                media=cand["media"],
                files=cand["files"],
                metadata={"source": "saved-html-details"},
            )
        )

    notes: list[str] = []
    if not questions:
        notes.append("No question containers detected in saved HTML; captured whole page for human review.")
        questions.append(
            QuestionRecord(
                id="page-1",
                title=title or "Saved page",
                text=redact_text(rendered[:20000]),
                index=0,
                links=parser.links,
                tables=parser.tables,
                media=parser.media,
                files=parser.files,
                metadata={"source": "saved-html-fallback", "needs_human_review": True},
            )
        )
    if parser.media:
        notes.append(f"Saved HTML contains {len(parser.media)} media element(s); visual content may need screenshots.")

    result = ExtractionResult(
        title=redact_text(title),
        url=redact_url(url),
        rendered_text=redact_text(rendered),
        links=parser.links,
        tables=parser.tables,
        questions=questions,
        media=parser.media,
        files=parser.files,
        iframes=[{"name": "", "url": link.href, "text": ""} for link in parser.links if urlparse(link.href).scheme in {"http", "https"} and "iframe" in link.text.lower()],
        meta={"source_kind": source_kind, "question_count": len(questions)},
        raw_html=redact_text(html),
        source_kind=source_kind,
        notes=notes,
    )
    log.info("Parsed saved HTML with %d question(s)", len(questions))
    return result
