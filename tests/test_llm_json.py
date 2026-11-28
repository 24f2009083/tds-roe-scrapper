import unittest

from roe_assistant.llm.json_utils import LLMJsonError, extract_json, parse_strict_json


class JsonUtilsTests(unittest.TestCase):
    def test_fenced_json(self):
        raw = '```json\n{"ok": true, "n": 2}\n```'
        self.assertEqual(extract_json(raw), {"ok": True, "n": 2})

    def test_prose_before_json(self):
        raw = 'Here is the result: {"verified": false} thanks'
        self.assertEqual(parse_strict_json(raw), {"verified": False})

    def test_array(self):
        self.assertEqual(extract_json("[[1,2,3],[4,5,6]]"), [[1, 2, 3], [4, 5, 6]])

    def test_invalid(self):
        with self.assertRaises(LLMJsonError):
            parse_strict_json("no json here")


if __name__ == "__main__":
    unittest.main()
