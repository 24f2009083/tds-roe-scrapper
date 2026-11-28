import io
import json
import os
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from roe_assistant.browser.html_extractor import extract_from_html
from roe_assistant.cli import main
from roe_assistant.config import Settings
from roe_assistant import storage

FIXTURE = "tests/fixtures/practice_assignment.html"
QUESTION_KEYS = {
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


def temp_settings(root):
    base = Path(root)
    return Settings(
        llm_api_key="",
        output_dir=base / "output",
        raw_dir=base / "raw",
        log_dir=base / "logs",
    )


class CliSafetyTests(unittest.TestCase):
    def test_submit_always_refuses_even_when_env_enables_it(self):
        output = io.StringIO()
        with patch.dict(os.environ, {"ALLOW_AUTO_SUBMIT": "true"}):
            with redirect_stdout(output):
                with self.assertRaises(SystemExit) as ctx:
                    main(["submit"])
        self.assertEqual(ctx.exception.code, 2)
        payload = json.loads(output.getvalue())
        self.assertFalse(payload["ok"])
        self.assertFalse(payload["submission_performed"])
        self.assertIn("disabled", payload["error"].lower())

    def test_check_llm_without_key_reports_missing_config(self):
        with tempfile.TemporaryDirectory() as tmp:
            settings = temp_settings(tmp)
            output = io.StringIO()
            with patch("roe_assistant.cli.Settings.load", return_value=settings):
                with redirect_stdout(output):
                    with self.assertRaises(SystemExit) as ctx:
                        main(["check-llm"])
            self.assertEqual(ctx.exception.code, 1)
            payload = json.loads(output.getvalue())
            self.assertFalse(payload["ok"])
            self.assertIn("LLM_API_KEY", payload["config"]["llm_missing"])
            self.assertNotIn("sk-", output.getvalue())

    def test_offline_test_writes_schema_valid_output(self):
        with tempfile.TemporaryDirectory() as tmp:
            settings = temp_settings(tmp)
            output = io.StringIO()
            with patch("roe_assistant.cli.Settings.load", return_value=settings):
                with redirect_stdout(output):
                    main(["test"])
            payload = json.loads(output.getvalue())
            self.assertTrue(payload["ok"])
            self.assertEqual(payload["mode"], "offline-saved-html")
            self.assertFalse(payload["submission_performed"])

            json_path = Path(payload["output_paths"]["json"])
            document = json.loads(json_path.read_text(encoding="utf-8"))
            self.assertEqual(document["source"], "test-mode")
            self.assertFalse(document["submission_enabled"])
            self.assertTrue(document["questions"])
            for question in document["questions"]:
                self.assertTrue(QUESTION_KEYS.issubset(question))
            calc = next(q for q in document["questions"] if q["question_id"] == "hq-calc")
            self.assertEqual(calc["proposed_answer"], "84")
            self.assertTrue(calc["verification_status"]["status"])

    def test_solve_saved_html_works_offline(self):
        with tempfile.TemporaryDirectory() as tmp:
            settings = temp_settings(tmp)
            output = io.StringIO()
            with patch("roe_assistant.cli.Settings.load", return_value=settings):
                with redirect_stdout(output):
                    main(["solve", "--html", FIXTURE])
            payload = json.loads(output.getvalue())
            self.assertTrue(payload["ok"])
            self.assertEqual(payload["source"], "html")
            self.assertGreaterEqual(payload["solved"], 1)
            self.assertFalse(payload["submission_performed"])

            document = json.loads(
                Path(payload["output_paths"]["json"]).read_text(encoding="utf-8")
            )
            self.assertTrue(QUESTION_KEYS.issubset(document["questions"][0]))

    def test_raw_extraction_redacts_secrets_on_disk(self):
        with tempfile.TemporaryDirectory() as tmp:
            settings = temp_settings(tmp)
            html = (
                "<html><head><title>Secret check</title></head><body>"
                "<details id='q1'><summary>1 Calculate a total</summary>"
                "<p>Use token=supersecret123 and api_key=abcdefgh1234.</p>"
                "</details></body></html>"
            )
            extraction = extract_from_html(html, settings, source_kind="html")
            paths = storage.save_raw_extraction(extraction, settings)
            for value in paths.values():
                if not value:
                    continue
                text = Path(value).read_text(encoding="utf-8", errors="replace")
                self.assertNotIn("supersecret123", text)
                self.assertNotIn("abcdefgh1234", text)

    def test_check_browser_cli_uses_cdp_host_override(self):
        with tempfile.TemporaryDirectory() as tmp:
            settings = temp_settings(tmp)
            observed = {}

            def fake_check(endpoint, *args, **kwargs):
                observed["endpoint"] = endpoint
                return {"ok": False, "error": "not reachable"}

            output = io.StringIO()
            with patch("roe_assistant.cli.Settings.load", return_value=settings):
                with patch(
                    "roe_assistant.cli.check_browser_connection", fake_check
                ):
                    with redirect_stdout(output):
                        with self.assertRaises(SystemExit) as ctx:
                            main(
                                [
                                    "check-browser",
                                    "--cdp-url",
                                    "http://127.0.0.1:9222",
                                    "--cdp-host",
                                    "192.0.2.10",
                                ]
                            )
            self.assertEqual(ctx.exception.code, 1)
            self.assertEqual(observed["endpoint"], "http://192.0.2.10:9222")
            self.assertFalse(json.loads(output.getvalue())["ok"])


if __name__ == "__main__":
    unittest.main()
