"""Solver for Python coding and non-arithmetic calculations."""

from __future__ import annotations

from ..models import Classification, QuestionRecord, SolutionDraft
from .base import BaseSolver, SolverContext, llm_solution


class CodingSolver(BaseSolver):
    name = "coding"

    def applies(self, classification: Classification, question: QuestionRecord) -> bool:
        return classification.needs_python_or_calculation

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
            extra_instruction="If code is needed, include a short Python snippet inside the approach string. Do not claim execution results that were not computed.",
            max_tokens=900,
        )
        if draft:
            return draft
        return SolutionDraft(
            solver=self.name,
            approach="Write deterministic Python for parsing/calculation; use an LLM only for reasoning and extraction.",
            proposed_answer=None,
            evidence="Question requires code or structured calculation.",
            confidence=0.15,
            missing_information=["Input data", "Exact output format", "Execution environment"],
        )
