"""Second independent verification for important answers."""

from __future__ import annotations

import json
from typing import Any

from ..llm import prompts
from ..llm.client import LLMClient, LLMError
from ..logging_setup import get_logger
from ..models import Classification, QuestionRecord, SolutionDraft, VerificationResult
from ..redaction import truncated_redacted
from .base import SolverContext
from .deterministic import DeterministicSolver
from .registry import SolverRegistry

log = get_logger(__name__)


def _normalize(value: Any) -> str:
    if isinstance(value, (dict, list)):
        return json.dumps(value, sort_keys=True, ensure_ascii=False).strip().lower()
    return str(value).strip().lower()


class VerificationService:
    def __init__(self, llm: LLMClient | None, registry: SolverRegistry | None = None):
        self.llm = llm
        self.registry = registry or SolverRegistry()

    def verify(
        self,
        question: QuestionRecord,
        draft: SolutionDraft,
        classification: Classification,
        context: SolverContext,
        tried_solvers: list[str],
    ) -> VerificationResult:
        important = draft.proposed_answer is not None or any(
            [
                classification.needs_deployment,
                classification.needs_video_analysis,
                classification.needs_image_analysis,
                classification.needs_external_service,
                classification.needs_api_request,
            ]
        )
        if draft.proposed_answer is None:
            return VerificationResult(
                status="needs_verification" if important else "skipped",
                verified=False,
                notes="No concrete answer was proposed; nothing to verify.",
                verifier="none",
            )

        checks: list[str] = []
        agreements: list[float] = []
        conflicts: list[str] = []
        notes: list[str] = []

        deterministic = DeterministicSolver()
        if deterministic.applies(classification, question):
            second = deterministic.solve(question, classification, context)
            if second and second.proposed_answer is not None:
                if _normalize(second.proposed_answer) == _normalize(draft.proposed_answer):
                    checks.append("Deterministic re-evaluation agreed")
                    agreements.append(1.0)
                else:
                    conflicts.append(
                        f"Deterministic re-check differs: {truncated_redacted(str(second.proposed_answer), 80)}"
                    )

        independents = [
            s
            for s in self.registry.applicable(classification, question)
            if s.name != draft.solver and s.name not in tried_solvers and s.name != "deterministic"
        ]
        if independents:
            second = independents[0].solve(question, classification, context)
            if second and second.proposed_answer is not None:
                if _normalize(second.proposed_answer) == _normalize(draft.proposed_answer):
                    checks.append(f"Independent solver {second.solver} agreed")
                    agreements.append(0.9)
                else:
                    conflicts.append(f"Independent solver {second.solver} disagreed")

        llm_verified = False
        llm_agreement = 0.0
        if self.llm is not None and self.llm.ready:
            payload = {
                "question": question.text[:8000],
                "candidate_answer": draft.proposed_answer,
                "evidence": draft.evidence[:4000],
                "missing_information": draft.missing_information,
            }
            try:
                obj = self.llm.ask_json(
                    prompts.VERIFIER_SYSTEM,
                    json.dumps(payload, ensure_ascii=False),
                    max_tokens=500,
                )
                llm_verified = bool(obj.get("verified", False))
                try:
                    llm_agreement = max(0.0, min(1.0, float(obj.get("agreement", 0.0))))
                except (TypeError, ValueError):
                    llm_agreement = 0.0
                checks.extend(str(x) for x in obj.get("checks", [])[:5])
                notes.append(str(obj.get("notes", "")))
                if obj.get("corrected_answer") is not None:
                    notes.append("Verifier suggested a correction; not applied automatically.")
            except LLMError as exc:
                log.warning("LLM verifier unavailable: %s", truncated_redacted(str(exc), 200))
                notes.append("LLM verifier unavailable.")

        if conflicts:
            status = "conflict"
            verified = False
        elif agreements or llm_verified:
            status = "verified"
            verified = True
        elif important:
            status = "needs_verification"
            verified = False
        else:
            status = "skipped"
            verified = False

        agreement = max([llm_agreement] + agreements) if (agreements or llm_agreement) else 0.0
        return VerificationResult(
            status=status,
            verified=verified,
            agreement=agreement,
            notes=" ".join(n for n in notes if n).strip() or "Checked against available evidence.",
            verifier="deterministic+independent+llm" if self.llm and self.llm.ready else "deterministic+independent",
            checks=checks,
        )
