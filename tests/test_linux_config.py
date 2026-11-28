import os
import stat
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from roe_assistant.config import (
    DEFAULT_CDP_URL,
    PROJECT_ROOT,
    Settings,
    ensure_env_permissions,
    normalize_config_path,
    resolve_cdp_endpoint,
)

CONFIG_KEYS = (
    "LLM_API_KEY",
    "OPENAI_API_KEY",
    "LLM_MODEL",
    "LLM_BASE_URL",
    "CDP_URL",
    "CDP_HOST",
    "REQUEST_TIMEOUT_S",
    "LLM_TEMPERATURE",
    "LLM_MAX_RETRIES",
    "VERIFY_THRESHOLD",
    "ALLOW_AUTO_SUBMIT",
    "OUTPUT_DIR",
    "RAW_DIR",
    "LOG_DIR",
)


def clean_environment():
    return {"PATH": os.environ.get("PATH", ""), "HOME": str(Path.home())}


class LinuxConfigTests(unittest.TestCase):
    def test_paths_resolve_against_project_root_not_cwd(self):
        with tempfile.TemporaryDirectory() as tmp:
            env_path = Path(tmp) / ".env"
            env_path.write_text(
                "OUTPUT_DIR=custom/output\nRAW_DIR=custom\\raw\nLOG_DIR=logs\n",
                encoding="utf-8",
            )
            with patch.dict(os.environ, clean_environment(), clear=True):
                settings = Settings.load(env_path=env_path)

            self.assertEqual(settings.output_dir, (PROJECT_ROOT / "custom" / "output").resolve())
            self.assertEqual(settings.raw_dir, (PROJECT_ROOT / "custom" / "raw").resolve())
            self.assertEqual(settings.log_dir, (PROJECT_ROOT / "logs").resolve())
            for path in (settings.output_dir, settings.raw_dir, settings.log_dir):
                self.assertTrue(path.is_absolute())
                self.assertNotIn("\\", str(path))
            if os.name == "posix":
                self.assertEqual(stat.S_IMODE(env_path.stat().st_mode), 0o600)

    def test_default_dirs_when_env_vars_absent(self):
        with tempfile.TemporaryDirectory() as tmp:
            env_path = Path(tmp) / ".env"
            env_path.write_text("# intentionally empty\n", encoding="utf-8")
            with patch.dict(os.environ, clean_environment(), clear=True):
                settings = Settings.load(env_path=env_path)

            self.assertEqual(settings.output_dir, (PROJECT_ROOT / "output").resolve())
            self.assertEqual(settings.raw_dir, (PROJECT_ROOT / "data" / "raw").resolve())
            self.assertEqual(settings.log_dir, (PROJECT_ROOT / "logs").resolve())
            self.assertEqual(settings.cdp_url, DEFAULT_CDP_URL)

    def test_ensure_env_permissions_sets_owner_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            env_path = Path(tmp) / ".env"
            env_path.write_text("X=1\n", encoding="utf-8")
            env_path.chmod(0o644)
            ensure_env_permissions(env_path)
            if os.name == "posix":
                self.assertEqual(stat.S_IMODE(env_path.stat().st_mode), 0o600)

    def test_normalize_config_path_accepts_absolute_and_backslash_forms(self):
        default = PROJECT_ROOT / "output"
        self.assertEqual(normalize_config_path("", default), default.resolve())
        self.assertEqual(
            normalize_config_path("data/raw", default),
            (PROJECT_ROOT / "data" / "raw").resolve(),
        )
        self.assertEqual(
            normalize_config_path("data\\raw", default),
            (PROJECT_ROOT / "data" / "raw").resolve(),
        )
        absolute = Path(tempfile.gettempdir()) / "roe-output"
        self.assertEqual(normalize_config_path(str(absolute), default), absolute.resolve())

    def test_cdp_host_override(self):
        settings = Settings(cdp_url=DEFAULT_CDP_URL, cdp_host="windows-host")
        self.assertEqual(settings.cdp_endpoint(), "http://windows-host:9222")
        self.assertEqual(
            resolve_cdp_endpoint(DEFAULT_CDP_URL, "http://192.0.2.10:9333/"),
            "http://192.0.2.10:9333",
        )
        self.assertEqual(
            resolve_cdp_endpoint(DEFAULT_CDP_URL, "not a url with spaces"),
            DEFAULT_CDP_URL,
        )
        with tempfile.TemporaryDirectory() as tmp:
            env_path = Path(tmp) / ".env"
            env_path.write_text("", encoding="utf-8")
            with patch.dict(os.environ, clean_environment(), clear=True):
                loaded = Settings.load(env_path=env_path)
        self.assertEqual(loaded.cdp_endpoint(), DEFAULT_CDP_URL)

    def test_config_validation_without_real_key(self):
        settings = Settings(llm_base_url="not-a-url", cdp_url="ftp://example.invalid")
        errors = settings.config_errors()
        self.assertTrue(any("LLM_BASE_URL" in error for error in errors))
        self.assertTrue(any("CDP_URL" in error for error in errors))

        unsafe = Settings(
            llm_api_key="dummy-not-a-real-key",
            llm_base_url="https://user:password@example.invalid/v1",
        )
        self.assertTrue(any("credentials" in error for error in unsafe.config_errors(scope="llm")))

    def test_llm_ready_and_redacted_summary_without_key(self):
        with tempfile.TemporaryDirectory() as tmp:
            env_path = Path(tmp) / ".env"
            env_path.write_text("", encoding="utf-8")
            with patch.dict(os.environ, clean_environment(), clear=True):
                settings = Settings.load(env_path=env_path)

            ready, missing = settings.llm_ready()
            self.assertFalse(ready)
            self.assertIn("LLM_API_KEY", missing)
            summary = settings.redacted_summary()
            self.assertEqual(summary["llm_api_key"], "not set")
            self.assertEqual(summary["cdp_endpoint"], DEFAULT_CDP_URL)
            self.assertNotIn("dummy", repr(settings))


if __name__ == "__main__":
    unittest.main()
