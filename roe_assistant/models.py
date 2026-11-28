"""Shared data models for extraction, classification, solving, and output."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

TASK_TYPES = [
    "python_or_calculation",
    "web_research",
    "api_request",
    "rag_and_embeddings",
    "image_or_chart_analysis",
    "video_analysis_or_tracking",
    "browser_interaction",
    "deployment_or_server",
    "human_review",
]


def to_plain(value: Any) -> Any:
    if isinstance(value, Path):
        return str(value)
    if isinstance(value, dict):
        return {str(k): to_plain(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [to_plain(v) for v in value]
    return value


def as_plain_dict(value: Any) -> dict[str, Any]:
    return to_plain(asdict(value))


@dataclass
class LinkInfo:
    text: str
    href: str
    download: str = ""
    rel: str = ""


@dataclass
class TableInfo:
    rows: list[list[str]] = field(default_factory=list)
    caption: str = ""


@dataclass
class MediaInfo:
    kind: str
    src: str = ""
    alt: str = ""
    width: int | None = None
    height: int | None = None
    active: bool = False
    note: str = ""


@dataclass
class FileInfo:
    name: str
    href: str
    kind: str = ""


@dataclass
class QuestionRecord:
    id: str
    title: str
    text: str
    index: int = 0
    links: list[LinkInfo] = field(default_factory=list)
    tables: list[TableInfo] = field(default_factory=list)
    media: list[MediaInfo] = field(default_factory=list)
    files: list[FileInfo] = field(default_factory=list)
    html_snippet: str = ""
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return as_plain_dict(self)


@dataclass
class ExtractionResult:
    title: str
    url: str
    rendered_text: str
    links: list[LinkInfo] = field(default_factory=list)
    tables: list[TableInfo] = field(default_factory=list)
    questions: list[QuestionRecord] = field(default_factory=list)
    media: list[MediaInfo] = field(default_factory=list)
    files: list[FileInfo] = field(default_factory=list)
    iframes: list[dict[str, Any]] = field(default_factory=list)
    meta: dict[str, Any] = field(default_factory=dict)
    raw_html: str = ""
    source_kind: str = "browser"
    notes: list[str] = field(default_factory=list)
    raw_paths: dict[str, str] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return as_plain_dict(self)


@dataclass
class Classification:
    task_types: list[str] = field(default_factory=list)
    needs_python_or_calculation: bool = False
    needs_web_research: bool = False
    needs_api_request: bool = False
    needs_rag_embeddings: bool = False
    needs_image_analysis: bool = False
    needs_video_analysis: bool = False
    needs_browser_interaction: bool = False
    needs_deployment: bool = False
    needs_human_review: bool = False
    needs_downloadable_file: bool = False
    needs_external_service: bool = False
    confidence: float = 0.0
    rationale: str = ""
    evidence: list[str] = field(default_factory=list)
    source: str = "heuristic"

    def to_dict(self) -> dict[str, Any]:
        return as_plain_dict(self)


@dataclass
class SolutionDraft:
    solver: str
    approach: str
    proposed_answer: Any = None
    evidence: str = ""
    confidence: float = 0.0
    missing_information: list[str] = field(default_factory=list)
    artifacts: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return as_plain_dict(self)


@dataclass
class VerificationResult:
    status: str = "skipped"
    verified: bool = False
    agreement: float = 0.0
    notes: str = ""
    verifier: str = "none"
    checks: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return as_plain_dict(self)


@dataclass
class QuestionOutput:
    question_id: str
    original_question: dict[str, Any]
    extracted_requirements: dict[str, Any]
    proposed_solution: dict[str, Any]
    proposed_answer: Any
    evidence_or_calculation: str
    confidence: float
    missing_information: list[str]
    verification_status: dict[str, Any]
    classification: dict[str, Any]
    solvers_tried: list[str] = field(default_factory=list)
    chosen_solver: str = "none"
    notes: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return as_plain_dict(self)
