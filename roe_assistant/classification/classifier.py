"""Deterministic-first task classification with optional LLM refinement."""

from __future__ import annotations

import re

from ..llm import prompts
from ..llm.client import LLMClient, LLMError
from ..logging_setup import get_logger
from ..models import Classification, QuestionRecord, TASK_TYPES
from ..redaction import truncated_redacted

log = get_logger(__name__)

_PATTERNS: dict[str, list[str]] = {
    "python_or_calculation": [
        r"\bpython\b", r"\bcode\b", r"calculat", r"\bcompute\b", r"\bmatrix\b", r"\bjson\b",
        r"\bcsv\b", r"\brank correlation\b", r"\bspearman\b", r"\bformula\b", r"\bmetric\b",
        r"\bsum\b", r"\baverage\b", r"\bcount\b", r"\bquorum\b", r"\bscore\b",
    ],
    "web_research": [
        r"\bresearch\b", r"\bsearch the web\b", r"\bweb research\b", r"\bfind (?:a|the) (?:paper|source|link)\b",
        r"\bdiscuss\b", r"\bposter", r"\bsurvey\b", r"\blatest\b", r"\bwebsite\b",
    ],
    "api_request": [
        r"\bPOST\b", r"\bGET\b", r"\bHTTP\b", r"\bendpoint\b", r"\bAPI\b", r"\bCORS\b",
        r"\bbase URL\b", r"\bcontent-type\b", r"\bJSON response\b", r"\bwebhook\b",
    ],
    "rag_and_embeddings": [
        r"\bRAG\b", r"\bembedding", r"\bFAISS\b", r"\bvector\b", r"\bretriev", r"\bpassage",
        r"\bknowledge base\b", r"\bsimilarity\b", r"\bsemantic\b",
    ],
    "image_or_chart_analysis": [
        r"\bimage\b", r"\bchart", r"\bposter", r"\bscreenshot", r"\bvisual\b", r"\bgraph\b",
        r"\bOCR\b", r"\bfigure\b", r"\bplot\b",
    ],
    "video_analysis_or_tracking": [
        r"\bvideo\b", r"\bframe", r"\btrack", r"\bball\b", r"\bobject\b", r"\bmp4\b", r"\bwebm\b",
    ],
    "browser_interaction": [
        r"\bclick\b", r"\bbrowser\b", r"\bDOM\b", r"\bpage\b", r"\blogin\b", r"\bform\b",
        r"\btab\b", r"\bJavaScript-rendered\b", r"\bcurrent page\b",
    ],
    "deployment_or_server": [
        r"\bdeploy", r"\bpublic HTTPS\b", r"\bserver\b", r"\btunnel", r"\bHuggingFace Spaces\b",
        r"\bngrok\b", r"\bhost\b", r"\breachable\b",
    ],
    "human_review": [
        r"\byour (?:video|ball|team|posters) (?:is|are) unique\b", r"\bcan't judge\b", r"\bbroken\b",
        r"\bunreviewable\b", r"\bsubjective\b", r"\bwould you rather share\b", r"\bhuman\b",
    ],
}


def _question_blob(question: QuestionRecord) -> str:
    parts = [question.title, question.text]
    parts.extend(link.text for link in question.links)
    parts.extend(table.caption for table in question.tables)
    parts.extend(media.note for media in question.media)
    parts.extend(file.name for file in question.files)
    return "\n".join(parts)


def heuristic_classify(question: QuestionRecord) -> Classification:
    blob = _question_blob(question)
    evidence: dict[str, list[str]] = {}
    for task, patterns in _PATTERNS.items():
        for pattern in patterns:
            match = re.search(pattern, blob, re.I)
            if match:
                evidence.setdefault(task, []).append(match.group(0))
                break

    media_kinds = {m.kind for m in question.media}
    if "video" in media_kinds:
        evidence.setdefault("video_analysis_or_tracking", []).append("video element detected")
    if media_kinds & {"img", "canvas", "svg", "picture"}:
        evidence.setdefault("image_or_chart_analysis", []).append("visual media element detected")
    if question.tables:
        evidence.setdefault("python_or_calculation", []).append("table detected")
    if question.files:
        evidence.setdefault("human_review", []).append("downloadable file detected")

    task_types = [t for t in TASK_TYPES if t in evidence]
    classification = Classification(
        task_types=task_types,
        needs_python_or_calculation="python_or_calculation" in task_types,
        needs_web_research="web_research" in task_types,
        needs_api_request="api_request" in task_types,
        needs_rag_embeddings="rag_and_embeddings" in task_types,
        needs_image_analysis="image_or_chart_analysis" in task_types,
        needs_video_analysis="video_analysis_or_tracking" in task_types,
        needs_browser_interaction="browser_interaction" in task_types,
        needs_deployment="deployment_or_server" in task_types,
        needs_human_review="human_review" in task_types,
        needs_downloadable_file=bool(question.files) or bool(re.search(r"download|dataset\.json|knowledge base", blob, re.I)),
        needs_external_service=bool(re.search(r"https?://|deploy|public endpoint|external service", blob, re.I)),
        confidence=0.65 if task_types else 0.35,
        rationale="Keyword/structure heuristics from question text and attached media.",
        evidence=[f"{k}: {', '.join(v[:3])}" for k, v in evidence.items()],
        source="heuristic",
    )
    return classification


class TaskClassifier:
    def __init__(self, llm: LLMClient | None):
        self.llm = llm

    def classify(self, question: QuestionRecord) -> Classification:
        base = heuristic_classify(question)
        if self.llm is None or not self.llm.ready:
            return base
        payload = {
            "title": question.title,
            "text": question.text[:12000],
            "links": [link.text for link in question.links],
            "media": [m.kind for m in question.media],
            "files": [f.name for f in question.files],
            "tables": len(question.tables),
        }
        import json

        try:
            obj = self.llm.ask_json(
                prompts.CLASSIFY_SYSTEM,
                json.dumps(payload, ensure_ascii=False),
                max_tokens=500,
            )
        except (LLMError, Exception) as exc:
            log.warning("LLM classification unavailable; using heuristics: %s", truncated_redacted(str(exc), 200))
            return base

        merged = set(base.task_types) | {
            t for t in obj.get("task_types", []) if t in TASK_TYPES
        }
        bool_map = {
            "needs_python_or_calculation": "needs_python_or_calculation",
            "needs_web_research": "needs_web_research",
            "needs_api_request": "needs_api_request",
            "needs_rag_embeddings": "needs_rag_embeddings",
            "needs_image_analysis": "needs_image_analysis",
            "needs_video_analysis": "needs_video_analysis",
            "needs_browser_interaction": "needs_browser_interaction",
            "needs_deployment": "needs_deployment",
            "needs_human_review": "needs_human_review",
            "needs_downloadable_file": "needs_downloadable_file",
            "needs_external_service": "needs_external_service",
        }
        for out_key, in_key in bool_map.items():
            base_val = getattr(base, out_key)
            llm_val = bool(obj.get(in_key, False))
            setattr(base, out_key, base_val or llm_val)
        base.task_types = [t for t in TASK_TYPES if t in merged]
        try:
            base.confidence = max(base.confidence, min(1.0, float(obj.get("confidence", 0.0))))
        except (TypeError, ValueError):
            pass
        base.rationale = (base.rationale + " LLM refinement: " + str(obj.get("rationale", ""))).strip()
        base.evidence.extend(str(x) for x in obj.get("evidence", [])[:5])
        base.source = "heuristic+llm"
        return base
