"""Solver for RAG, embeddings, retrieval, and vector-index tasks."""

from __future__ import annotations

from ..models import Classification, QuestionRecord, SolutionDraft
from .base import BaseSolver, SolverContext, llm_solution


class RAGSolver(BaseSolver):
    name = "rag"

    def applies(self, classification: Classification, question: QuestionRecord) -> bool:
        return classification.needs_rag_embeddings

    def solve(
        self,
        question: QuestionRecord,
        classification: Classification,
        context: SolverContext,
    ) -> SolutionDraft | None:
        file_names = [f.name for f in question.files]
        evidence = "Attached data files: " + ", ".join(file_names) if file_names else "Question mentions retrieval/embeddings."
        draft = llm_solution(
            context,
            question,
            classification,
            solver_name=self.name,
            extra_instruction="Propose embeddings, normalization, indexing, retrieval, abstention, and scoring steps. Never fabricate corpus contents.",
        )
        if draft:
            draft.evidence = evidence + "\n" + draft.evidence
            return draft
        return SolutionDraft(
            solver=self.name,
            approach="Embed corpus with a local model, normalize vectors, build a flat inner-product index, retrieve top-k, and abstain when evidence is insufficient.",
            proposed_answer=None,
            evidence=evidence,
            confidence=0.2,
            missing_information=["Corpus/dataset file", "Embedding model", "Deployed query endpoint"],
        )
