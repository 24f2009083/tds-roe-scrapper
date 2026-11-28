"""Solver for research/lookup tasks (plans only; no invented facts)."""

from __future__ import annotations

from ..models import Classification, QuestionRecord, SolutionDraft
from .base import BaseSolver, SolverContext, llm_solution


class ResearchSolver(BaseSolver):
    name = "research"

    def applies(self, classification: Classification, question: QuestionRecord) -> bool:
        return classification.needs_web_research or classification.needs_external_service

    def solve(
        self,
        question: QuestionRecord,
        classification: Classification,
        context: SolverContext,
    ) -> SolutionDraft | None:
        draft = llm_solution(
            context,
            question,
            classification,
            solver_name=self.name,
            extra_instruction="Identify authoritative sources needed. Do not state facts unless they appear in the provided question evidence.",
        )
        if draft:
            return draft
        return SolutionDraft(
            solver=self.name,
            approach="Research plan only: identify primary sources, then verify each claim against them.",
            proposed_answer=None,
            evidence="Question references external sources or web research.",
            confidence=0.15,
            missing_information=["Authoritative source URLs or documents", "Verified facts from those sources"],
        )
