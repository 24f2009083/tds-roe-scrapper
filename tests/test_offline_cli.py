import io
import json
import os
import stat
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from roe_assistant import cli
from roe_assistant.config import PROJECT_ROOT, Settings

FIXTURE = PROJECT_ROOT / "tests" / "fixtures" / "practice_assignment.html"
REQUIRED_QUESTION_KEYS = {
    "original_question",
    "extracted_requirements",
    "proposed_solution",
    "proposed_answer",
    "evidence_or_calculation",
    "confidence",
    "missing_information",
    "verification_status",
    "classification",
    "solvers_tried",
    "chosen_solver",
    "notes",
}


class OfflineCliTests(unittest.TestCase):
    @staticmethod
    def _settings(tmp: str) -> Settings:
        base = Path(tmp)
        return Settings(
            output_dir=base / "out",
            raw_dir=base / "raw",
            log_dir=base / "logs",
        )

    def test_offline_test_command_from_another_working_directory(self):
        with tempfile.TemporaryDirectory() as tmp:
            settings = self._settings(tmp)
            buffer = io.StringIO()
            previous = os.getcwd()
            try:
                os.chdir(tmp)
                with patch("roe_assistant.cli.Settings.load", return_value=settings), patch(
                    "roe_assistant.cli.setup_logging"
                ), redirect_stdout(buffer):
                    cli.main(["test"])
            finally:
                os.chdir(previous)

            payload = json.loads(buffer.getvalue())
            self.assertTrue(payload["ok"])
            self.assertEqual(payload["mode"], "offline-saved-html")
            self.assertEqual(payload["questions"], 2)
            self.assertFalse(payload["submission_performed"])
            saved_path = Path(payload["output_paths"]["json"])
            self.assertTrue(saved_path.is_file())
            saved = json.loads(saved_path.read_text(encoding="utf-8"))
            self.assertEqual(
                set(saved), {"generated_at", "source", "submission_enabled", "questions"}
            )
            self.assertFalse(saved["submission_enabled"])
            self.assertEqual(len(saved["questions"]), 2)
            for question in saved["questions"]:
                self.assertTrue(REQUIRED_QUESTION_KEYS.issubset(question))
                self.assertIsInstance(question["missing_information"], list)
                self.assertIsInstance(question["verification_status"], dict)
            if os.name == "posix":
                self.assertEqual(stat.S_IMODE(saved_path.stat().st_mode), 0o600)

    def test_extract_saved_html_stays_offline_and_redacts_secrets(self):
        with tempfile.TemporaryDirectory() as tmp:
            settings = self._settings(tmp)
            buffer = io.StringIO()
            with patch("roe_assistant.cli.Settings.load", return_value=settings), patch(
                "roe_assistant.cli.setup_logging"
            ), redirect_stdout(buffer):
                cli.main(["extract", "--html", str(FIXTURE)])

            payload = json.loads(buffer.getvalue())
            self.assertTrue(payload["ok"])
            self.assertEqual(payload["source"], "html")
            self.assertEqual(
                payload["questions"],
                [
                    {"id": "hq-calc", "title": "1 Calculate the total (2 marks)"},
                    {"id": "hq-ball", "title": "2 Track the red ball (2 marks)"},
                ],
            )
            raw_path = Path(payload["raw_paths"]["json"])
            raw = raw_path.read_text(encoding="utf-8")
            self.assertNotIn("eyJhbGciOiJIUzI1NiJ9", raw)
            self.assertIn("[REDACTED]", raw)


if __name__ == "__main__":
    unittest.main()
