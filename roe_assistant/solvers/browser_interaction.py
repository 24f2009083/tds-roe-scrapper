"""Planner for browser interaction. It never clicks, types, or submits."""

from __future__ import annotations

from ..models import Classification, QuestionRecord, SolutionDraft
from .base import BaseSolver, SolverContext


class BrowserInteractionSolver(BaseSolver):
    name = "browser_interaction"

    def applies(self, classification: Classification, question: QuestionRecord) -> bool:
        return classification.needs_browser_interaction

    def solve(
        self,
        question: QuestionRecord,
        classification: Classification,
        context: SolverContext,
    ) -> SolutionDraft | None:
        steps = [
            "Attach to the existing Chrome tab over CDP.",
            "Read DOM text, links, media, and frame content without modifying state.",
            "If interaction is required, list each selector and action for explicit human approval.",
        ]
        return SolutionDraft(
            solver=self.name,
            approach="; ".join(steps),
            proposed_answer=None,
            evidence="Question requires browser/DOM interaction.",
            confidence=0.2,
            missing_information=[
                "Explicit permission to perform browser actions",
                "Stable selectors for required controls",
                "A tested submission gate (auto-submit is disabled)",
            ],
            artifacts={"allow_browser_actions": context.allow_browser_actions, "actions_executed": 0},
        )
