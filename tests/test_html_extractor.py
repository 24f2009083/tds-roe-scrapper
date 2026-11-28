import unittest
from pathlib import Path

from roe_assistant.browser.html_extractor import extract_from_html
from roe_assistant.config import Settings

FIXTURE = Path(__file__).parent / "fixtures" / "practice_assignment.html"


class HtmlExtractorTests(unittest.TestCase):
    def test_extracts_questions_and_excludes_preview(self):
        result = extract_from_html(FIXTURE.read_text(encoding="utf-8"), Settings())
        self.assertEqual(result.title, "Practice ROE")
        self.assertEqual(len(result.questions), 2)
        self.assertIn("12 * (3 + 4)", result.questions[0].text)
        self.assertNotIn("SECRET PREVIEW TEXT", result.questions[0].text)
        self.assertTrue(result.questions[0].tables)
        self.assertTrue(result.questions[1].media)
        self.assertTrue(any(m.kind == "video" for m in result.questions[1].media))

    def test_redacts_token_in_link(self):
        result = extract_from_html(FIXTURE.read_text(encoding="utf-8"), Settings())
        links = " ".join(link.href for link in result.questions[1].links)
        self.assertIn("[REDACTED]", links)
        self.assertNotIn("launch_token=abc123", links)


if __name__ == "__main__":
    unittest.main()
