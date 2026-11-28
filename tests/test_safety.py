import io
import json
import os
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from roe_assistant import cli
from roe_assistant.config import Settings
from roe_assistant.models import Classification, QuestionRecord
from roe_assistant.solvers.base import SolverContext
from roe_assistant.solvers.browser_interaction import BrowserInteractionSolver
from roe_assistant.solvers.deployment import DeploymentSolver


class SafetyTests(unittest.TestCase):
    def test_submit_always_refuses_even_when_flag_is_enabled(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            env_path = base / ".env"
            env_path.write_text("ALLOW_AUTO_SUBMIT=true\n", encoding="utf-8")
            settings = Settings(
                allow_auto_submit=True,
                output_dir=base / "out",
                raw_dir=base / "raw",
                log_dir=base / "logs",
            )
            env = {"PATH": os.environ.get("PATH", ""), "ALLOW_AUTO_SUBMIT": "true"}
            buffer = io.StringIO()
            with patch.dict(os.environ, env, clear=True), patch(
                "roe_assistant.cli.Settings.load", return_value=settings
            ), redirect_stdout(buffer):
                with self.assertRaises(SystemExit) as caught:
                    cli.main(["submit"])
            self.assertEqual(caught.exception.code, 2)
            payload = json.loads(buffer.getvalue())
            self.assertFalse(payload["ok"])
            self.assertFalse(payload["submission_performed"])
            self.assertIn("disabled", payload["error"].lower())

    def test_browser_solver_plans_only_and_executes_nothing(self):
        settings = Settings(allow_auto_submit=True)
        context = SolverContext(settings, None, allow_browser_actions=True)
        question = QuestionRecord(id="q1", title="1 Browser", text="Click submit on the current page")
        classification = Classification(needs_browser_interaction=True)
        draft = BrowserInteractionSolver().solve(question, classification, context)
        self.assertIsNotNone(draft)
        self.assertIsNone(draft.proposed_answer)
        self.assertEqual(draft.artifacts["actions_executed"], 0)
        self.assertTrue(draft.missing_information)

    def test_deployment_solver_does_not_deploy(self):
        question = QuestionRecord(id="q2", title="2 Deployment", text="Deploy a public HTTPS endpoint")
        classification = Classification(needs_deployment=True)
        draft = DeploymentSolver().solve(
            question, classification, SolverContext(Settings(), None)
        )
        self.assertIsNotNone(draft)
        self.assertIsNone(draft.proposed_answer)
        self.assertTrue(draft.missing_information)


if __name__ == "__main__":
    unittest.main()
