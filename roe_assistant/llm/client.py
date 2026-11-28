"""OpenAI-compatible LLM client with strict JSON and secret-safe logging."""

from __future__ import annotations

from typing import Any

import requests

from ..config import Settings
from ..logging_setup import get_logger
from ..redaction import truncated_redacted
from .json_utils import LLMJsonError, parse_strict_json

log = get_logger(__name__)


class LLMError(RuntimeError):
    pass


class LLMClient:
    def __init__(self, settings: Settings):
        self.settings = settings
        self.ready, self.missing = settings.llm_ready()
        self._session = requests.Session()

    def _endpoint(self) -> str:
        base = self.settings.llm_base_url.rstrip("/")
        return base if base.endswith("/chat/completions") else base + "/chat/completions"

    def _require_ready(self) -> None:
        problems = []
        if not self.ready:
            problems.append("missing: " + ", ".join(self.missing))
        problems.extend(self.settings.config_errors(scope="llm"))
        if problems:
            raise LLMError("LLM is not configured; " + "; ".join(problems))

    def chat(self, messages: list[dict[str, str]], *, json_mode: bool = True, max_tokens: int | None = None) -> str:
        self._require_ready()
        endpoint = self._endpoint()
        payload: dict[str, Any] = {
            "model": self.settings.llm_model,
            "messages": messages,
            "temperature": self.settings.temperature,
        }
        if max_tokens:
            payload["max_tokens"] = max_tokens
        if json_mode:
            payload["response_format"] = {"type": "json_object"}

        attempts = max(1, self.settings.max_retries + 1)
        use_response_format = json_mode
        last_error = "unknown error"
        for attempt in range(1, attempts + 1):
            request_payload = dict(payload)
            if not use_response_format:
                request_payload.pop("response_format", None)
            try:
                response = self._session.post(
                    endpoint,
                    json=request_payload,
                    headers={
                        "Authorization": "Bearer " + self.settings.llm_api_key,
                        "Content-Type": "application/json",
                    },
                    timeout=self.settings.request_timeout_s,
                )
            except requests.RequestException as exc:
                last_error = truncated_redacted(str(exc), 300)
                log.warning("LLM request attempt %d failed: %s", attempt, last_error)
                continue

            if response.status_code == 400 and use_response_format:
                log.info("Provider rejected response_format; retrying without it.")
                use_response_format = False
                continue
            if response.status_code >= 400:
                last_error = f"HTTP {response.status_code}: {truncated_redacted(response.text, 300)}"
                log.warning("LLM request attempt %d failed: %s", attempt, last_error)
                continue
            try:
                data = response.json()
                return str(data["choices"][0]["message"]["content"] or "")
            except (ValueError, KeyError, IndexError, TypeError) as exc:
                last_error = truncated_redacted(f"Malformed response: {exc}", 300)
                log.warning("LLM response parse failed on attempt %d: %s", attempt, last_error)

        raise LLMError(last_error)

    def ask_json(
        self,
        system: str,
        user: str,
        *,
        expected: type = dict,
        max_tokens: int | None = None,
    ) -> Any:
        messages = [
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ]
        last_error = "no response"
        for attempt in range(2):
            raw = self.chat(messages, json_mode=True, max_tokens=max_tokens)
            try:
                return parse_strict_json(raw, expected=expected)
            except LLMJsonError as exc:
                last_error = str(exc)
                log.warning("Strict JSON parse failed (attempt %d): %s", attempt + 1, last_error)
                messages.append(
                    {
                        "role": "user",
                        "content": "Your previous reply was not strict JSON. Return ONLY a valid JSON object matching the requested shape.",
                    }
                )
        raise LLMError(last_error)

    def test_connection(self) -> dict[str, Any]:
        problems = list(self.settings.config_errors(scope="llm"))
        if not self.ready:
            problems.append("missing configuration: " + ", ".join(self.missing))
        if problems:
            return {"ok": False, "error": "; ".join(problems)}
        try:
            obj = self.ask_json(
                system="Return ONLY JSON: {\"ok\": true, \"ping\": \"pong\"}",
                user="Connection test.",
                max_tokens=80,
            )
            return {"ok": bool(obj.get("ok")), "model": self.settings.llm_model, "ping": obj.get("ping")}
        except Exception as exc:
            return {"ok": False, "model": self.settings.llm_model, "error": truncated_redacted(str(exc), 300)}
