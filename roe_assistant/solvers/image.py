"""Solver for images, charts, posters, screenshots, and canvas content."""

from __future__ import annotations

from ..models import Classification, QuestionRecord, SolutionDraft
from .base import BaseSolver, SolverContext, llm_solution


class ImageSolver(BaseSolver):
    name = "image"

    def applies(self, classification: Classification, question: QuestionRecord) -> bool:
        return classification.needs_image_analysis

    def solve(
        self,
        question: QuestionRecord,
        classification: Classification,
        context: SolverContext,
    ) -> SolutionDraft | None:
        kinds = [m.kind for m in question.media]
        evidence = "Visual media detected: " + ", ".join(kinds) if kinds else "Question asks for visual/chart analysis."
        draft = llm_solution(
            context,
            question,
            classification,
            solver_name=self.name,
            extra_instruction="Describe what image/screenshot/chart evidence is required. Do not claim to have seen pixels that were not provided.",
        )
        if draft:
            draft.evidence = evidence + "\n" + draft.evidence
            return draft
        return SolutionDraft(
            solver=self.name,
            approach="Capture or load the image, run OCR/vision analysis, then cross-check labels against the question.",
            proposed_answer=None,
            evidence=evidence,
            confidence=0.15,
            missing_information=["Image file or screenshot", "Vision/OCR capability", "Chart labels if not machine-readable"],
        )
