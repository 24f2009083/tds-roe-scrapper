"""Solver interfaces and shared LLM helper."""

from __future__ import annotations

import json
from abc import ABC, abstractmethod
from typing import Any

from ..config import Settings
from ..llm import prompts
from ..llm.client import LLMClient, LLMError
from ..logging_setup import get_logger
from ..models import Classification, QuestionRecord, SolutionDraft
from ..redaction import truncated_redacted

log = get_logger(__name__)


class SolverContext:
    def __init__(self, settings: Settings, llm: LLMClient | None, *, allow_browser_actions: bool = False):
        self.settings = settings
        self.llm = llm
        self.allow_browser_actions = allow_browser_actions


class BaseSolver(ABC):
    name = "base"

    @abstractmethod
    def applies(self, classification: Classification, question: QuestionRecord) -> bool:
        raise NotImplementedError

    @abstractmethod
    def solve(
        self,
        question: QuestionRecord,
        classification: Classification,
        context: SolverContext,
    ) -> SolutionDraft | None:
        raise NotImplementedError


def llm_solution(
    context: SolverContext,
    question: QuestionRecord,
    classification: Classification,
    *,
    solver_name: str,
    extra_instruction: str = "",
    max_tokens: int = 700,
) -> SolutionDraft | None:
    if context.llm is None or not context.llm.ready:
        return None
    payload = {
        "title": question.title,
        "question": question.text[:12000],
        "classification": classification.to_dict(),
        "links": [link.text for link in question.links],
        "tables": [t.rows[:8] for t in question.tables[:3]],
        "media": [m.kind for m in question.media],
        "files": [f.name for f in question.files],
    }
    user = json.dumps(payload, ensure_ascii=False)
    if extra_instruction:
        user += "\n\nAdditional instruction: " + extra_instruction
    try:
        obj = context.llm.ask_json(prompts.SOLVER_SYSTEM, user, max_tokens=max_tokens)
    except LLMError as exc:
        log.warning("%s solver LLM call failed: %s", solver_name, truncated_redacted(str(exc), 200))
        return None
    return SolutionDraft(
        solver=solver_name,
        approach=str(obj.get("approach", "LLM-proposed approach")),
        proposed_answer=obj.get("proposed_answer"),
        evidence=str(obj.get("evidence", "")),
        confidence=_safe_float(obj.get("confidence", 0.0)),
        missing_information=[str(x) for x in obj.get("missing_information", [])[:8]],
        artifacts={"source": "llm"},
    )


def _safe_float(value: Any) -> float:
    try:
        return max(0.0, min(1.0, float(value)))
    except (TypeError, ValueError):
        return 0.0
