"""Solver for deployment/server tasks: propose a plan, never deploy automatically."""

from __future__ import annotations

from ..models import Classification, QuestionRecord, SolutionDraft
from .base import BaseSolver, SolverContext, llm_solution


class DeploymentSolver(BaseSolver):
    name = "deployment"

    def applies(self, classification: Classification, question: QuestionRecord) -> bool:
        return classification.needs_deployment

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
            extra_instruction="Propose a minimal public HTTPS deployment plan with CORS, health check, and endpoint contract. Do not deploy or invent a public URL.",
        )
        if draft:
            return draft
        return SolutionDraft(
            solver=self.name,
            approach="Package the handler as a small FastAPI service, add CORS and a health check, deploy behind HTTPS, then verify with a local smoke test.",
            proposed_answer=None,
            evidence="Question requires a reachable public HTTPS endpoint.",
            confidence=0.2,
            missing_information=["Hosting account or tunnel", "Public HTTPS URL", "Endpoint contract details"],
        )
