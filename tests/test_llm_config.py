import argparse
import io
import json
import os
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from roe_assistant.cli import cmd_check_llm
from roe_assistant.config import Settings
from roe_assistant.llm.client import LLMClient


class LLMConfigTests(unittest.TestCase):
    def test_missing_api_key_is_reported_without_secrets(self):
        with tempfile.TemporaryDirectory() as tmp:
            env_path = Path(tmp) / ".env"
            env_path.write_text("LLM_BASE_URL=https://api.example.invalid/v1\n", encoding="utf-8")
            with patch.dict(os.environ, {"PATH": os.environ.get("PATH", "")}, clear=True):
                settings = Settings.load(env_path)
            result = LLMClient(settings).test_connection()
            self.assertFalse(result["ok"])
            self.assertIn("LLM_API_KEY", result["error"])
            self.assertNotIn("sk-", str(result))

    def test_invalid_base_url_is_reported(self):
        settings = Settings(llm_api_key="fake-key-value", llm_base_url="ftp://bad-host")
        self.assertTrue(settings.config_errors(scope="llm"))
        result = LLMClient(settings).test_connection()
        self.assertFalse(result["ok"])
        self.assertIn("LLM_BASE_URL", result["error"])
        self.assertNotIn("fake-key-value", str(result))

    def test_environment_configuration_is_honoured(self):
        with tempfile.TemporaryDirectory() as tmp:
            env_path = Path(tmp) / ".env"
            env_path.write_text("", encoding="utf-8")
            env = {
                "PATH": os.environ.get("PATH", ""),
                "LLM_API_KEY": "placeholder-not-a-real-key",
                "LLM_BASE_URL": "https://llm.example.invalid/v1",
                "LLM_MODEL": "local-model",
            }
            with patch.dict(os.environ, env, clear=True):
                settings = Settings.load(env_path)
                client = LLMClient(settings)
                self.assertTrue(client.ready)
                self.assertEqual(settings.llm_model, "local-model")
                self.assertEqual(client._endpoint(), "https://llm.example.invalid/v1/chat/completions")
                self.assertNotIn("placeholder-not-a-real-key", str(settings))
                self.assertNotIn("placeholder-not-a-real-key", str(settings.redacted_summary()))

    def test_check_llm_command_reports_missing_key_from_ubuntu(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            settings = Settings(
                output_dir=base / "out",
                raw_dir=base / "raw",
                log_dir=base / "logs",
            )
            args = argparse.Namespace(cdp_url=None, cdp_host=None)
            buffer = io.StringIO()
            with patch("roe_assistant.cli.Settings.load", return_value=settings), redirect_stdout(buffer):
                with self.assertRaises(SystemExit) as caught:
                    cmd_check_llm(args)
            self.assertEqual(caught.exception.code, 1)
            payload = json.loads(buffer.getvalue())
            self.assertFalse(payload["ok"])
            self.assertEqual(payload["config"]["llm_api_key"], "not set")
            self.assertIn("LLM_API_KEY", payload["error"])


if __name__ == "__main__":
    unittest.main()
