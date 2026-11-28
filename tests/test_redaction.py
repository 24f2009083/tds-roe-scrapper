import unittest

from roe_assistant.redaction import redact_text, redact_url, safe_json_dumps


class RedactionTests(unittest.TestCase):
    def test_jwt_and_key(self):
        text = "token=eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiJ0ZXN0In0.sig key=sk-abcdefgh1234"
        out = redact_text(text)
        self.assertIn("[JWT_REDACTED]", out)
        self.assertIn("[API_KEY_REDACTED]", out)
        self.assertNotIn("abcdefgh1234", out)

    def test_url_encoded_token(self):
        text = "q=Watch%20launch_token%3DeyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiJ0ZXN0In0.sig%255Fend"
        out = redact_text(text)
        self.assertIn("launch_token%3D[REDACTED]", out)
        self.assertNotIn("dVR40Xa", out)
        self.assertNotIn("sig%255Fend", out)

    def test_bearer_and_cookie(self):
        text = "Authorization: Bearer abcdef1234567890; Cookie: session=abcdef; x=1"
        out = redact_text(text)
        self.assertIn("[TOKEN_REDACTED]", out)
        self.assertIn("[REDACTED]", out)
        self.assertNotIn("abcdef1234567890", out)

    def test_url_query_redaction(self):
        url = "https://x.invalid/p?launch_token=abc123&page=2"
        out = redact_url(url)
        self.assertIn("launch_token=[REDACTED]", out)
        self.assertIn("page=2", out)

    def test_json_scrub(self):
        out = safe_json_dumps({"api_key": "secret", "href": "https://x.invalid/?token=abc", "ok": 1})
        self.assertNotIn("secret", out)
        self.assertNotIn("abc", out)
        self.assertIn("[REDACTED]", out)

    def test_cookie_header_redacts_all_pairs(self):
        out = redact_text("Cookie: a=one; session=abcdef; x=two")
        self.assertNotIn("one", out)
        self.assertNotIn("abcdef", out)
        self.assertNotIn("two", out)
        self.assertIn("[REDACTED]", out)

    def test_non_bearer_authorization_header(self):
        out = redact_text("Authorization: Basic YWJjZGVmZ2g=")
        self.assertNotIn("YWJjZGVmZ2g", out)
        self.assertIn("[REDACTED]", out)

    def test_encoded_token_inside_query_value(self):
        out = redact_url("https://x.invalid/p?q=watch%20launch_token%3Dsupersecret123")
        self.assertNotIn("supersecret123", out)
        self.assertIn("[REDACTED]", out)


    def test_cookie_headers_are_fully_redacted(self):
        text = "Cookie: session=COOKIESECRET; other=OTHERSECRET\nSet-Cookie: token=SETSECRET; Path=/"
        out = redact_text(text)
        self.assertNotIn("COOKIESECRET", out)
        self.assertNotIn("OTHERSECRET", out)
        self.assertNotIn("SETSECRET", out)
        self.assertEqual(out.count("[REDACTED]"), 2)

    def test_sensitive_dict_keys_are_redacted(self):
        out = safe_json_dumps(
            {"LLM_API_KEY": "PLAINSECRET", "authorization_header": "HEADERSECRET", "ok": 1}
        )
        self.assertNotIn("PLAINSECRET", out)
        self.assertNotIn("HEADERSECRET", out)
        self.assertIn("[REDACTED]", out)

    def test_token_bearing_url_keys_and_fragment(self):
        url = "https://x.invalid/p?code=CODESECRET&apikey=KEYSECRET&page=2#access_token=FRAGSECRET"
        out = redact_url(url)
        self.assertNotIn("CODESECRET", out)
        self.assertNotIn("KEYSECRET", out)
        self.assertNotIn("FRAGSECRET", out)
        self.assertIn("page=2", out)


if __name__ == "__main__":
    unittest.main()
