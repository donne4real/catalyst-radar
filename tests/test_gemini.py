import json

import pytest
import requests

from catalyst_radar.extract.providers.gemini import GeminiExtractor

GOOD_REPLY = {
    "candidates": [
        {
            "content": {"parts": [{"text": '{"relevant": true, "ticker": "AAPL"}'}]},
            "finishReason": "STOP",
        }
    ],
    "usageMetadata": {"promptTokenCount": 120, "candidatesTokenCount": 30},
}


class FakeResponse:
    def __init__(self, status_code=200, payload=None, headers=None, text=""):
        self.status_code = status_code
        self._payload = payload if payload is not None else {}
        self.headers = headers or {}
        self.text = text

    def json(self):
        return self._payload


class FakeSession:
    """Stands in for a requests.Session."""

    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []

    def post(self, url, headers=None, json=None, timeout=None):
        self.calls.append({"url": url, "headers": headers or {}, "json": json or {}})
        if not self.responses:
            response = FakeResponse()
        elif len(self.responses) == 1:
            response = self.responses[0]
        else:
            response = self.responses.pop(0)
        if isinstance(response, Exception):
            raise response
        return response


@pytest.fixture(autouse=True)
def no_sleeping(monkeypatch):
    monkeypatch.setattr("catalyst_radar.extract.providers.gemini.time.sleep", lambda s: None)


def build(session, **kwargs):
    kwargs.setdefault("api_key", "test-key")
    kwargs.setdefault("min_interval", 0)
    return GeminiExtractor(session=session, **kwargs)


def test_the_key_travels_in_a_header_and_not_in_the_url():
    session = FakeSession([FakeResponse(200, GOOD_REPLY)])
    extractor = build(session)

    result = extractor.extract("headline", system="be exact")

    assert result.ok
    call = session.calls[0]
    assert "test-key" not in call["url"]
    assert call["headers"]["x-goog-api-key"] == "test-key"
    assert call["url"].endswith("/models/gemini-3.8-flash:generateContent")


def test_the_prompt_and_the_system_instruction_are_sent():
    session = FakeSession([FakeResponse(200, GOOD_REPLY)])
    extractor = build(session)

    extractor.extract("the headline", system="be exact")

    body = session.calls[0]["json"]
    assert body["contents"][0]["parts"][0]["text"] == "the headline"
    assert body["systemInstruction"]["parts"][0]["text"] == "be exact"
    assert body["generationConfig"]["responseMimeType"] == "application/json"
    assert body["generationConfig"]["temperature"] == 0.0


def test_the_reply_and_its_usage_are_returned():
    session = FakeSession([FakeResponse(200, GOOD_REPLY)])
    extractor = build(session)

    result = extractor.extract("headline")

    assert result.ok
    assert json.loads(result.text)["ticker"] == "AAPL"
    assert result.prompt_tokens == 120
    assert result.output_tokens == 30


def test_a_missing_key_is_an_error_and_no_request_is_made():
    session = FakeSession([FakeResponse(200, GOOD_REPLY)])
    extractor = GeminiExtractor(session=session, api_key=None)
    extractor.api_key = None  # no key in the environment either

    result = extractor.extract("headline")

    assert not result.ok
    assert "GEMINI_API_KEY" in result.error
    assert session.calls == []


def test_a_throttled_reply_is_retried():
    session = FakeSession([
        FakeResponse(429, headers={"Retry-After": "0"}),
        FakeResponse(200, GOOD_REPLY),
    ])
    extractor = build(session)

    result = extractor.extract("headline")

    assert result.ok
    assert len(session.calls) == 2


def test_a_throttled_reply_that_never_clears_is_an_error():
    session = FakeSession([FakeResponse(429, headers={"Retry-After": "0"})])
    extractor = build(session, max_retries=2)

    result = extractor.extract("headline")

    assert not result.ok
    assert "429" in result.error


def test_a_blocked_reply_is_an_error():
    payload = {"promptFeedback": {"blockReason": "SAFETY"}}
    session = FakeSession([FakeResponse(200, payload)])
    extractor = build(session)

    result = extractor.extract("headline")

    assert not result.ok
    assert "blocked" in result.error


def test_an_empty_reply_is_an_error():
    payload = {"candidates": [{"content": {"parts": []}, "finishReason": "MAX_TOKENS"}]}
    session = FakeSession([FakeResponse(200, payload)])
    extractor = build(session)

    result = extractor.extract("headline")

    assert not result.ok
    assert "empty" in result.error


def test_a_network_failure_is_an_error():
    session = FakeSession([requests.RequestException("boom")])
    extractor = build(session, max_retries=2)

    result = extractor.extract("headline")

    assert not result.ok
    assert "request failed" in result.error


def test_the_native_schema_is_off_by_default_and_can_be_switched_on():
    session = FakeSession([FakeResponse(200, GOOD_REPLY)])
    extractor = build(session)
    extractor.extract("headline")
    assert "responseSchema" not in session.calls[0]["json"]["generationConfig"]

    session = FakeSession([FakeResponse(200, GOOD_REPLY)])
    extractor = build(session, native_schema=True)
    extractor.extract("headline")
    schema = session.calls[0]["json"]["generationConfig"]["responseSchema"]
    assert schema["properties"]["event_type"]["enum"]
