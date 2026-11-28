import json
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from types import SimpleNamespace
from unittest.mock import patch

import requests

from roe_assistant.browser.connection import check_browser_connection, cdp_http_probe


class _CDPHandler(BaseHTTPRequestHandler):
    seen_headers: list[dict[str, str]] = []

    def do_GET(self):
        type(self).seen_headers.append({k.lower(): v for k, v in self.headers.items()})
        if self.path == "/json/version":
            body = json.dumps({"Browser": "mock-chrome/1.0"}).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        self.send_error(404)

    def log_message(self, *args):
        return


class _FakePage:
    url = "http://assignment.invalid/task?launch_token=abc123"

    def title(self):
        return "Practice Page"


class _FakeContext:
    def __init__(self):
        self.pages = [_FakePage()]


class _FakeBrowser:
    def __init__(self):
        self.contexts = [_FakeContext()]


class _FakeChromium:
    def __init__(self, calls: list[str]):
        self.calls = calls

    def connect_over_cdp(self, url: str):
        self.calls.append(url)
        return _FakeBrowser()


class _FakePlaywright:
    def __init__(self, calls: list[str]):
        self.chromium = _FakeChromium(calls)

    def start(self):
        return self

    def stop(self):
        return None


class CDPIntegrationTests(unittest.TestCase):
    def test_local_cdp_endpoint_is_read_only_and_redacted(self):
        server = ThreadingHTTPServer(("127.0.0.1", 0), _CDPHandler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        endpoint = f"http://127.0.0.1:{server.server_port}"

        calls: list[str] = []
        with patch(
            "roe_assistant.browser.connection.sync_playwright",
            return_value=_FakePlaywright(calls),
        ):
            summary = check_browser_connection(endpoint)

        self.assertTrue(summary["ok"])
        self.assertEqual(calls, [endpoint])
        self.assertTrue(summary["probe"]["ok"])
        self.assertEqual(summary["current_title"], "Practice Page")
        self.assertIn("[REDACTED]", summary["current_url"])
        self.assertNotIn("abc123", str(summary))
        headers = _CDPHandler.seen_headers[-1]
        self.assertNotIn("cookie", headers)
        self.assertNotIn("authorization", headers)

    def test_host_override_targets_local_endpoint(self):
        server = ThreadingHTTPServer(("127.0.0.1", 0), _CDPHandler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        endpoint = f"http://127.0.0.1:{server.server_port}"

        calls: list[str] = []
        with patch(
            "roe_assistant.browser.connection.sync_playwright",
            return_value=_FakePlaywright(calls),
        ):
            summary = check_browser_connection("http://127.0.0.1:9222", f"127.0.0.1:{server.server_port}")

        self.assertTrue(summary["ok"])
        self.assertEqual(calls, [endpoint])

    def test_probe_strips_credentials_and_query_values(self):
        with patch(
            "roe_assistant.browser.connection.requests.get",
            return_value=SimpleNamespace(status_code=200),
        ) as get:
            probe = cdp_http_probe("http://user:secret@127.0.0.1:9222/path?token=abc")

        self.assertTrue(probe["ok"])
        called_url = get.call_args.args[0]
        self.assertNotIn("user", called_url)
        self.assertNotIn("secret", called_url)
        self.assertNotIn("token=abc", called_url)

    def test_unreachable_endpoint_gives_wsl2_diagnostics_without_secrets(self):
        with patch(
            "roe_assistant.browser.connection.requests.get",
            side_effect=requests.ConnectionError("token=secret123"),
        ), patch(
            "roe_assistant.browser.connection.sync_playwright",
            side_effect=RuntimeError("Authorization: Bearer abcdef123456"),
        ):
            summary = check_browser_connection("http://127.0.0.1:9222")

        self.assertFalse(summary["ok"])
        self.assertIn("WSL2", summary["hint"])
        self.assertIn("CDP_HOST", summary["hint"])
        self.assertIn("--remote-debugging-port=9222", summary["hint"])
        self.assertNotIn("secret123", str(summary))
        self.assertNotIn("abcdef123456", str(summary))
        self.assertIn("[REDACTED]", str(summary))


if __name__ == "__main__":
    unittest.main()
