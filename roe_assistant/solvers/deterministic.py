"""Deterministic arithmetic and safe expression evaluation."""

from __future__ import annotations

import ast
import math
import operator
import re
from typing import Any

from ..models import Classification, QuestionRecord, SolutionDraft
from .base import BaseSolver, SolverContext

_BINOPS = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.FloorDiv: operator.floordiv,
    ast.Mod: operator.mod,
    ast.Pow: operator.pow,
}
_UNARY = {ast.UAdd: operator.pos, ast.USub: operator.neg}
_FUNCS = {
    "abs": abs,
    "round": round,
    "min": min,
    "max": max,
    "sqrt": math.sqrt,
    "floor": math.floor,
    "ceil": math.ceil,
    "sin": math.sin,
    "cos": math.cos,
    "tan": math.tan,
    "log": math.log,
    "exp": math.exp,
}
_EXPR_RE = re.compile(
    r"\(?\s*\d+(?:\.\d+)?(?:\s*(?:[+\-*/]|\*\*|×|÷)\s*\(?\s*\d+(?:\.\d+)?\s*\)?)+"
)
_CALC_INTENT_RE = re.compile(
    r"\b(calculate|compute|what is|what are|how many|total|equals|value of|sum|average|mean|difference|product)\b",
    re.I,
)
_FORMAT_DESCRIPTOR_RE = re.compile(
    r"\b(matrix|dimension|dimensions|rows?|columns?|shape|size|format|array)\b",
    re.I,
)


def safe_eval(expression: str) -> float | int:
    expr = expression.replace("×", "*").replace("÷", "/").strip()
    tree = ast.parse(expr, mode="eval")

    def visit(node: ast.AST) -> Any:
        if isinstance(node, ast.Expression):
            return visit(node.body)
        if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
            return node.value
        if isinstance(node, ast.BinOp) and type(node.op) in _BINOPS:
            return _BINOPS[type(node.op)](visit(node.left), visit(node.right))
        if isinstance(node, ast.UnaryOp) and type(node.op) in _UNARY:
            return _UNARY[type(node.op)](visit(node.operand))
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in _FUNCS:
            return _FUNCS[node.func.id](*[visit(a) for a in node.args])
        raise ValueError("unsupported expression")

    value = visit(tree)
    if isinstance(value, float) and value.is_integer():
        return int(value)
    return value


def find_expressions(text: str) -> list[str]:
    return [m.group(0).strip() for m in _EXPR_RE.finditer(text or "")]


class DeterministicSolver(BaseSolver):
    name = "deterministic"

    def applies(self, classification: Classification, question: QuestionRecord) -> bool:
        return classification.needs_python_or_calculation or bool(find_expressions(question.text))

    def solve(
        self,
        question: QuestionRecord,
        classification: Classification,
        context: SolverContext,
    ) -> SolutionDraft | None:
        expressions = find_expressions(question.text)
        if not expressions:
            return SolutionDraft(
                solver=self.name,
                approach="No safely evaluable arithmetic expression found.",
                proposed_answer=None,
                evidence="",
                confidence=0.0,
                missing_information=["Numeric inputs or a precise calculation request"],
            )

        results: list[str] = []
        answerable: list[tuple[str, float | int]] = []
        for expr in expressions:
            try:
                value = safe_eval(expr)
            except (ValueError, SyntaxError, ZeroDivisionError, OverflowError):
                continue
            result = f"{expr} = {value}"
            if result not in results:
                results.append(result)
            position = question.text.find(expr)
            context = question.text[max(0, position - 100) : position + len(expr) + 100]
            if _CALC_INTENT_RE.search(context) and not _FORMAT_DESCRIPTOR_RE.search(context):
                answerable.append((expr, value))
        if not results:
            return None
        evidence = "; ".join(results)
        has_answer = bool(answerable)
        return SolutionDraft(
            solver=self.name,
            approach="Evaluated arithmetic directly with a Python AST-safe evaluator.",
            proposed_answer=str(answerable[0][1]) if has_answer else None,
            evidence=evidence,
            confidence=0.95 if has_answer else 0.3,
            missing_information=[] if has_answer else ["Confirmation that this arithmetic is the requested answer"],
            artifacts={"expressions": expressions},
        )
