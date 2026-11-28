import tempfile
import unittest
from pathlib import Path

from roe_assistant.browser.html_extractor import extract_from_html
from roe_assistant.config import Settings
from roe_assistant.pipeline import Pipeline

FIXTURE = Path(__file__).parent / "fixtures" / "practice_assignment.html"


class PipelineTests(unittest.TestCase):
    def test_offline_pipeline(self):
        with tempfile.TemporaryDirectory() as tmp:
            settings = Settings()
            base = Path(tmp)
            settings.output_dir = base / "output"
            settings.raw_dir = base / "raw"
            settings.log_dir = base / "logs"
            extraction = extract_from_html(FIXTURE.read_text(encoding="utf-8"), settings)
            result = Pipeline(settings, llm=None).run(extraction)

            self.assertEqual(len(result.outputs), 2)
            by_id = {o.question_id: o for o in result.outputs}
            self.assertEqual(by_id["hq-calc"].proposed_answer, "84")
            self.assertIsNone(by_id["hq-ball"].proposed_answer)
            self.assertTrue(by_id["hq-ball"].missing_information)
            for output in result.outputs:
                self.assertIn("original_question", output.to_dict())
                self.assertIn("extracted_requirements", output.to_dict())
                self.assertIn("verification_status", output.to_dict())
                self.assertFalse(output.to_dict()["verification_status"]["status"] == "submitted")


if __name__ == "__main__":
    unittest.main()
