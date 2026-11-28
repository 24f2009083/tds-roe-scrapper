"""Fallback solver for tasks that require human judgment or unavailable data."""

from __future__ import annotations

from ..models import Classification, QuestionRecord, SolutionDraft
from .base import BaseSolver, SolverContext


class HumanReviewSolver(BaseSolver):
    name = "human_review"

    def applies(self, classification: Classification, question: QuestionRecord) -> bool:
        return classification.needs_human_review

    def solve(
        self,
        question: QuestionRecord,
        classification: Classification,
        context: SolverContext,
    ) -> SolutionDraft | None:
        return SolutionDraft(
            solver=self.name,
            approach="Flag for human review instead of guessing.",
            proposed_answer=None,
            evidence="Question depends on unique/subjective data or explicitly unreviewable material.",
            confidence=0.0,
            missing_information=[
                "Human decision or unique personal artifact",
                "Verification that no answer is being inferred from instructions",
            ],
        )
