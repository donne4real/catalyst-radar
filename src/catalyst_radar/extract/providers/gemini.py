"""Extractor A — Gemini through the Google AI Studio free tier.

Why this provider: the free tier allows 200 requests a minute and 10,000 a
day, which covers a day of headlines twice over, with no card and no spend.

The key is read from the environment or from a key file outside the project.
It is sent in the `x-goog-api-key` header, never in the URL, never in a log
line and never in an error message.

One thing the live API taught us: `maxOutputTokens` covers the model's
*thinking* as well as its answer. Gemini 3 Flash spent 397 thinking tokens on
a one-headline judgement, so a 500-token cap truncated the answer mid-JSON.
The default is 2048 for that reason.

Model choice: `gemini-3.8-flash` is the free-tier workhorse and
`gemini-3.5-flash-lite` is the cheaper, faster one. The deprecated
`gemini-2.5-flash` and `gemini-2.5-pro` are deliberately not used — they
silently re-route to other models, which would make the ablation a comparison
of two different models than the one named.
"""
from __future__ import annotations

import threading
import time

import requests

from ...secrets import read_secret
from ..schema import gemini_response_schema
from .base import ProviderResult

ENDPOINT = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"

DEFAULT_MODEL = "gemini-3.8-flash"
FAST_MODEL = "gemini-3.5-flash-lite"

_RETRY_STATUS = (429, 500, 502, 503, 504)
_BLOCKED_FINISH = ("SAFETY", "PROHIBITED_CONTENT", "BLOCKLIST", "SPII", "IMAGE_SAFETY")


class GeminiExtractor:
    """Extractor A — a hosted model on the Gemini free tier."""

    def __init__(
        self,
        model: str = DEFAULT_MODEL,
        api_key: str | None = None,
        *,
        temperature: float = 0.0,
        max_output_tokens: int = 2048,
        session=None,
        min_interval: float = 0.35,
        timeout: int = 90,
        max_retries: int = 3,
        native_schema: bool = False,
    ):
        self.model = model
        self.name = f"gemini:{model}"
        self.api_key = api_key or read_secret("GEMINI_API_KEY")
        self.temperature = temperature
        self.max_output_tokens = max_output_tokens
        self.session = session or requests.Session()
        self.min_interval = min_interval
        self.timeout = timeout
        self.max_retries = max_retries
        self.native_schema = native_schema
        self._last_call = 0.0
        self._lock = threading.Lock()

    # ------------------------------------------------------------------ body

    def _body(self, prompt: str, system: str | None, max_output_tokens: int | None) -> dict:
        generation = {
            "temperature": self.temperature,
            "maxOutputTokens": max_output_tokens or self.max_output_tokens,
            "responseMimeType": "application/json",
        }
        if self.native_schema:
            generation["responseSchema"] = gemini_response_schema()

        body: dict = {
            "contents": [{"role": "user", "parts": [{"text": prompt}]}],
            "generationConfig": generation,
        }
        if system:
            body["systemInstruction"] = {"parts": [{"text": system}]}
        return body

    def _wait_turn(self) -> None:
        """Keep the request rate under the free tier's per-minute cap."""
        with self._lock:
            delta = time.monotonic() - self._last_call
            if delta < self.min_interval:
                time.sleep(self.min_interval - delta)
            self._last_call = time.monotonic()

    # ----------------------------------------------------------------- call

    def extract(self, prompt: str, system: str | None = None,
                max_output_tokens: int | None = None) -> ProviderResult:
        if not self.api_key:
            return ProviderResult(ok=False, error="GEMINI_API_KEY is not set")

        body = self._body(prompt, system, max_output_tokens)
        headers = {"x-goog-api-key": self.api_key, "Content-Type": "application/json"}
        url = ENDPOINT.format(model=self.model)

        last_error = ""
        for attempt in range(self.max_retries):
            self._wait_turn()
            try:
                response = self.session.post(
                    url, headers=headers, json=body, timeout=self.timeout
                )
            except requests.RequestException as exc:
                last_error = f"request failed: {exc}"
                time.sleep(2 ** attempt)
                continue

            if response.status_code == 200:
                return self._parse(response.json())

            if response.status_code in _RETRY_STATUS:
                last_error = f"HTTP {response.status_code}"
                time.sleep(self._retry_delay(response, attempt))
                continue

            return ProviderResult(ok=False, error=f"HTTP {response.status_code}")

        return ProviderResult(ok=False, error=last_error or "request failed")

    @staticmethod
    def _retry_delay(response, attempt: int) -> float:
        headers = getattr(response, "headers", None) or {}
        header = headers.get("Retry-After") if hasattr(headers, "get") else None
        try:
            return min(60.0, float(header))
        except (TypeError, ValueError):
            return min(30.0, 2.0 ** attempt)

    @staticmethod
    def _parse(payload: dict) -> ProviderResult:
        usage = payload.get("usageMetadata") or {}
        prompt_tokens = int(usage.get("promptTokenCount") or 0)
        output_tokens = int(usage.get("candidatesTokenCount") or 0)
        # Gemini's reasoning tokens are billed separately from the answer and
        # are a real cost on a metered plan. They count against
        # `maxOutputTokens`, which is why the default cap is 2048.
        thought_tokens = int(usage.get("thoughtsTokenCount") or 0)

        candidates = payload.get("candidates") or []
        if not candidates:
            feedback = payload.get("promptFeedback") or {}
            reason = feedback.get("blockReason") or "no candidates in the response"
            return ProviderResult(ok=False, error=f"blocked: {reason}")

        candidate = candidates[0]
        finish = candidate.get("finishReason")
        if finish in _BLOCKED_FINISH:
            return ProviderResult(ok=False, error=f"blocked: {finish}")

        parts = (candidate.get("content") or {}).get("parts") or []
        text = "".join(part.get("text") or "" for part in parts)
        if not text.strip():
            return ProviderResult(ok=False, error=f"empty reply (finishReason={finish})")

        return ProviderResult(
            ok=True,
            text=text,
            prompt_tokens=prompt_tokens,
            output_tokens=output_tokens,
            thought_tokens=thought_tokens,
            raw=payload,
        )
