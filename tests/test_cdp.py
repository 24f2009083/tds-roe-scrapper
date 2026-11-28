import json
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest.mock import patch

from roe_assistant.browser.connection import (
    BrowserSession,
    cdp_http_probe,
    check_browser_connection,
)
from roe_assistant.config import DEFAULT_CDP_URL


class _CDPHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path == "/json/version":
            body = json.dumps({"Browser": "MockChrome/1.0"}).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        self.send_error(404)

    def log_message(self, *args):
        return


class FakeBrowserSession:
    entered = 0
    exited = 0

    def __init__(self, cdp_url):
        self.cdp_url = cdp_url

    def __enter__(self):
        type(self).entered += 1
        return self

    def __exit__(self, exc_type, exc, tb):
        type(self).exited += 1
        return False

    def summary(self):
        return {
            "ok": True,
            "cdp_url": self.cdp_url,
            "page_count": 1,
            "current_title": "Mock page",
            "current_url": "https://example.invalid/task",
            "pages": [],
        }


class CDPConnectionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), _CDPHandler)
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.endpoint = f"http://127.0.0.1:{cls.server.server_port}"

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join(timeout=2)

    def test_http_probe_against_local_endpoint(self):
        result = cdp_http_probe(self.endpoint, timeout=2.0)
        self.assertTrue(result["ok"])
        self.assertEqual(result["http_status"], 200)
        self.assertIn("/json/version", result["probe_url"])

    def test_http_probe_unreachable_endpoint_is_redacted(self):
        result = cdp_http_probe(
            "http://127.0.0.1:1/?token=supersecretvalue", timeout=0.2
        )
        self.assertFalse(result["ok"])
        self.assertIn("error", result)
        self.assertNotIn("supersecretvalue", json.dumps(result))
        self.assertNotIn("token=", result["probe_url"])

    def test_check_browser_connection_with_mock_session(self):
        FakeBrowserSession.entered = 0
        FakeBrowserSession.exited = 0
        with patch(
            "roe_assistant.browser.connection.BrowserSession", FakeBrowserSession
        ):
            result = check_browser_connection(self.endpoint)
        self.assertTrue(result["ok"])
        self.assertTrue(result["probe"]["ok"])
        self.assertEqual(result["current_title"], "Mock page")
        self.assertEqual(FakeBrowserSession.entered, 1)
        self.assertEqual(FakeBrowserSession.exited, 1)

    def test_check_browser_connection_skips_playwright_when_probe_fails(self):
        with patch.object(BrowserSession, "__enter__") as entered:
            result = check_browser_connection(
                "http://127.0.0.1:1", probe_timeout=0.2
            )
        self.assertFalse(result["ok"])
        self.assertIn("hint", result)
        entered.assert_not_called()

    def test_check_browser_connection_applies_host_override(self):
        observed = {}

        def fake_probe(url, timeout=3.0):
            observed["url"] = url
            return {"ok": False, "endpoint": url, "error": "unreachable"}

        with patch("roe_assistant.browser.connection.cdp_http_probe", fake_probe):
            result = check_browser_connection(DEFAULT_CDP_URL, "192.0.2.10")
        self.assertFalse(result["ok"])
        self.assertEqual(observed["url"], "http://192.0.2.10:9222")


if __name__ == "__main__":
    unittest.main()
