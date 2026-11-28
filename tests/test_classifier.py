import unittest

from roe_assistant.classification.classifier import TaskClassifier, heuristic_classify
from roe_assistant.models import QuestionRecord


class _FakeLLM:
    ready = True

    def ask_json(self, system, user, **kwargs):
        return {
            "task_types": ["python_or_calculation"],
            "needs_python_or_calculation": True,
            "confidence": 0.9,
            "rationale": "refined",
            "evidence": ["refined evidence"],
        }


class ClassifierTests(unittest.TestCase):
    def test_video_flags(self):
        q = QuestionRecord(
            id="q1",
            title="2 Track the red ball",
            text="Give your ball's centre x,y in video frames after collisions.",
        )
        c = heuristic_classify(q)
        self.assertIn("video_analysis_or_tracking", c.task_types)
        self.assertTrue(c.needs_video_analysis)

    def test_rag_and_api_flags(self):
        q = QuestionRecord(
            id="q2",
            title="1 RAG endpoint",
            text="Deploy a public HTTPS POST /query endpoint with CORS over 50 passages and FAISS embeddings.",
        )
        c = heuristic_classify(q)
        self.assertIn("rag_and_embeddings", c.task_types)
        self.assertIn("api_request", c.task_types)
        self.assertIn("deployment_or_server", c.task_types)
        self.assertTrue(c.needs_external_service)

    def test_downloadable_file_detected(self):
        q = QuestionRecord(id="q3", title="3 Dataset", text="Download dataset.json and compute a matrix.")
        self.assertTrue(heuristic_classify(q).needs_downloadable_file)

    def test_llm_refinement_uses_prompts(self):
        q = QuestionRecord(id="q4", title="1 Calculate", text="Compute 40 + 44.")
        c = TaskClassifier(_FakeLLM()).classify(q)
        self.assertEqual(c.source, "heuristic+llm")
        self.assertIn("python_or_calculation", c.task_types)
        self.assertIn("LLM refinement: refined", c.rationale)


if __name__ == "__main__":
    unittest.main()
