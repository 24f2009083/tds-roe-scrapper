import unittest

from roe_assistant.config import Settings
from roe_assistant.models import Classification, QuestionRecord
from roe_assistant.solvers.base import SolverContext
from roe_assistant.solvers.deterministic import DeterministicSolver, find_expressions, safe_eval


class DeterministicTests(unittest.TestCase):
    def test_safe_eval(self):
        self.assertEqual(safe_eval("12*(3+4)"), 84)
        self.assertEqual(safe_eval("10 × 7"), 70)
        self.assertAlmostEqual(safe_eval("sqrt(16)+2"), 6.0)

    def test_find_expressions(self):
        self.assertEqual(find_expressions("What is 2 + 3 and 10×7?"), ["2 + 3", "10×7"])

    def test_matrix_dimension_is_not_an_answer(self):
        question = QuestionRecord(
            id="q1",
            title="1 Matrix",
            text="Submit a 10×7 JSON matrix of results.",
        )
        classification = Classification(needs_python_or_calculation=True)
        draft = DeterministicSolver().solve(question, classification, SolverContext(Settings(), None))
        self.assertIsNotNone(draft)
        self.assertIsNone(draft.proposed_answer)

    def test_rejects_unsafe(self):
        with self.assertRaises(ValueError):
            safe_eval("__import__('os').system('echo hi')")


if __name__ == "__main__":
    unittest.main()
