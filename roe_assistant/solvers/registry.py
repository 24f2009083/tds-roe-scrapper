"""Solver registry and selection."""

from __future__ import annotations

from ..models import Classification, QuestionRecord
from .api import APISolver
from .base import BaseSolver
from .browser_interaction import BrowserInteractionSolver
from .coding import CodingSolver
from .deployment import DeploymentSolver
from .deterministic import DeterministicSolver
from .human_review import HumanReviewSolver
from .image import ImageSolver
from .rag import RAGSolver
from .research import ResearchSolver
from .video import VideoSolver


def default_solvers() -> list[BaseSolver]:
    return [
        DeterministicSolver(),
        CodingSolver(),
        APISolver(),
        RAGSolver(),
        ImageSolver(),
        VideoSolver(),
        BrowserInteractionSolver(),
        DeploymentSolver(),
        ResearchSolver(),
        HumanReviewSolver(),
    ]


class SolverRegistry:
    def __init__(self, solvers: list[BaseSolver] | None = None):
        self.solvers = solvers or default_solvers()

    def applicable(
        self, classification: Classification, question: QuestionRecord
    ) -> list[BaseSolver]:
        return [s for s in self.solvers if s.applies(classification, question)]

    def names(self) -> list[str]:
        return [s.name for s in self.solvers]
