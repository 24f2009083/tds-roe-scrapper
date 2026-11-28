"""End-to-end pipeline: extract requirements, solve, verify, and format output."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Any

from .classification.classifier import TaskClassifier
from .config import Settings
from .llm import prompts
from .llm.client import LLMClient, LLMError
from .logging_setup import get_logger
from .models import (
    Classification,
    ExtractionResult,
    QuestionOutput,
    QuestionRecord,
    SolutionDraft,
)
from .redaction import truncated_redacted
from .solvers.base import SolverContext
from .solvers.registry import SolverRegistry
from .solvers.verifier import VerificationService

log = get_logger(__name__)

_NON_QUESTION_RE = re.compile(r"^(instructions?|recent saves?|best of luck|questions? list)", re.I)
_OUTPUT_HINT_RE = re.compile(
    r"(submit|return|paste|provide|write|answer|format|matrix|receipt|endpoint URL)", re.I
)


@dataclass
class PipelineResult:
    outputs: list[QuestionOutput] = field(default_factory=list)
    skipped: list[str] = field(default_factory=list)
    source: str = "run"


def heuristic_requirements(question: QuestionRecord, classification: Classification) -> dict[str, Any]:
    inputs = [link.text for link in question.links if link.text]
    inputs.extend(f.name for f in question.files)
    missing: list[str] = []
    if classification.needs_video_analysis and not any(m.kind == "video" for m in question.media):
        missing.append("Video file or generated video URL")
    if classification.needs_image_analysis and not any(
        m.kind in {"img", "canvas", "svg", "picture"} for m in question.media
    ):
        missing.append("Image/screenshot or chart data")
    if classification.needs_downloadable_file and not question.files:
        missing.append("Downloadable dataset or knowledge-base file")
    if classification.needs_deployment and not re.search(r"https://\S+", question.text):
        missing.append("Public HTTPS endpoint URL")
    if classification.needs_browser_interaction:
        missing.append("Explicit permission before any browser action")

    sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+|\n+", question.text) if s.strip()]
    output_hints = [s for s in sentences if _OUTPUT_HINT_RE.search(s)][:4]
    return {
        "summary": f"{question.title}: {classification.rationale}",
        "required_output": " | ".join(output_hints) if output_hints else "unspecified",
        "inputs_available": inputs[:20],
        "missing_inputs": missing,
        "constraints": [
            f"Task types: {', '.join(classification.task_types) or 'unclassified'}",
            f"Tables detected: {len(question.tables)}",
            f"Media detected: {', '.join(sorted({m.kind for m in question.media})) or 'none'}",
        ],
        "steps": [
            "Confirm the question text is not page-level instruction text.",
            "Gather every referenced file, media item, and external service.",
            "Choose deterministic calculation where possible.",
            "Produce the exact requested answer format only when evidence is sufficient.",
            "Run independent verification before any submission.",
        ],
        "evidence": [question.title],
        "source": "heuristic",
    }


def extract_requirements(
    question: QuestionRecord,
    classification: Classification,
    llm: LLMClient | None,
) -> dict[str, Any]:
    base = heuristic_requirements(question, classification)
    if llm is None or not llm.ready:
        return base
    payload = {
        "title": question.title,
        "question": question.text[:12000],
        "classification": classification.to_dict(),
        "links": [link.text for link in question.links],
        "files": [f.name for f in question.files],
        "media": [m.kind for m in question.media],
    }
    try:
        obj = llm.ask_json(
            prompts.REQUIREMENTS_SYSTEM,
            json.dumps(payload, ensure_ascii=False),
            max_tokens=700,
        )
    except LLMError as exc:
        log.warning("Requirement extraction failed: %s", truncated_redacted(str(exc), 200))
        return base
    for key in ("summary", "required_output"):
        if obj.get(key):
            base[key] = str(obj[key])
    for key in ("inputs_available", "missing_inputs", "constraints", "steps", "evidence"):
        base[key] = list(dict.fromkeys(base[key] + [str(x) for x in obj.get(key, [])]))[:20]
    base["source"] = "heuristic+llm"
    return base


class Pipeline:
    def __init__(self, settings: Settings, llm: LLMClient | None = None):
        self.settings = settings
        self.llm = llm
        self.classifier = TaskClassifier(llm)
        self.registry = SolverRegistry()
        self.verifier = VerificationService(llm, self.registry)

    def run(self, extraction: ExtractionResult, *, allow_browser_actions: bool = False) -> PipelineResult:
        context = SolverContext(
            self.settings,
            self.llm,
            allow_browser_actions=allow_browser_actions and self.settings.allow_auto_submit,
        )
        result = PipelineResult(source=extraction.source_kind)
        for question in extraction.questions:
            if _NON_QUESTION_RE.match(question.title or "") or _NON_QUESTION_RE.match(question.id or ""):
                result.skipped.append(question.id)
                continue
            try:
                output = self._solve_one(question, context)
                result.outputs.append(output)
            except Exception as exc:
                from . import storage

                storage.append_error(str(exc), self.settings, context=f"pipeline:{question.id}")
                log.warning("Solver failed for %s: %s", question.id, truncated_redacted(str(exc), 200))
                result.skipped.append(question.id)
        return result

    def _solve_one(self, question: QuestionRecord, context: SolverContext) -> QuestionOutput:
        from . import storage

        classification = self.classifier.classify(question)
        requirements = extract_requirements(question, classification, self.llm)
        applicable = self.registry.applicable(classification, question)
        drafts: list[SolutionDraft] = []
        tried: list[str] = []
        for solver in applicable:
            tried.append(solver.name)
            try:
                draft = solver.solve(question, classification, context)
                if draft:
                    drafts.append(draft)
            except Exception as exc:
                storage.append_error(str(exc), self.settings, context=f"{solver.name}:{question.id}")
                log.warning("%s failed on %s: %s", solver.name, question.id, truncated_redacted(str(exc), 200))

        if not drafts:
            drafts.append(
                SolutionDraft(
                    solver="fallback",
                    approach="No solver was applicable; flag for human review.",
                    proposed_answer=None,
                    evidence="No matching solver module found.",
                    confidence=0.0,
                    missing_information=["Human review", "More specific question requirements"],
                )
            )

        best = max(
            drafts,
            key=lambda d: (d.proposed_answer is not None, d.confidence),
        )
        verification = self.verifier.verify(question, best, classification, context, tried)
        missing = list(
            dict.fromkeys(
                requirements.get("missing_inputs", []) + best.missing_information
            )
        )
        notes: list[str] = []
        if verification.status == "conflict":
            notes.append("Do not submit: verification found a conflict.")
        if best.proposed_answer is None:
            notes.append("No answer produced; missing evidence was not invented.")

        return QuestionOutput(
            question_id=question.id,
            original_question=question.to_dict(),
            extracted_requirements=requirements,
            proposed_solution={
                "solver": best.solver,
                "approach": best.approach,
                "alternatives": [
                    {"solver": d.solver, "confidence": d.confidence} for d in drafts if d.solver != best.solver
                ],
                "artifacts": best.artifacts,
            },
            proposed_answer=best.proposed_answer,
            evidence_or_calculation=best.evidence,
            confidence=best.confidence,
            missing_information=missing[:20],
            verification_status=verification.to_dict(),
            classification=classification.to_dict(),
            solvers_tried=tried,
            chosen_solver=best.solver,
            notes=notes,
        )
