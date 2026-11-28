"""Solver for HTTP/API tasks: extract the contract and propose a request template."""

from __future__ import annotations

import re

from ..models import Classification, QuestionRecord, SolutionDraft
from .base import BaseSolver, SolverContext, llm_solution

_METHOD_RE = re.compile(r"\b(POST|GET|PUT|PATCH|DELETE)\s+(/[A-Za-z0-9_/{}.\-]+)", re.I)


class APISolver(BaseSolver):
    name = "api"

    def applies(self, classification: Classification, question: QuestionRecord) -> bool:
        return classification.needs_api_request or bool(_METHOD_RE.search(question.text))

    def solve(
        self,
        question: QuestionRecord,
        classification: Classification,
        context: SolverContext,
    ) -> SolutionDraft | None:
        methods = [f"{m.group(1).upper()} {m.group(2)}" for m in _METHOD_RE.finditer(question.text)]
        evidence = "Detected endpoint(s): " + ", ".join(methods) if methods else "API-like contract detected."
        draft = llm_solution(
            context,
            question,
            classification,
            solver_name=self.name,
            extra_instruction="Produce an exact request/response JSON template from the stated contract. Do not call any API.",
        )
        if draft:
            draft.evidence = evidence + "\n" + draft.evidence
            return draft
        return SolutionDraft(
            solver=self.name,
            approach="Parse the endpoint contract; build and validate request JSON locally before any network call.",
            proposed_answer=None,
            evidence=evidence,
            confidence=0.25 if methods else 0.1,
            missing_information=["Base URL", "Authentication", "Concrete request payload values"],
        )
