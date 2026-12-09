"""The extraction contract — one schema, shared by both extractors.

Both extractors are asked for the same JSON object, so their answers can be
compared row for row in the ablation. The schema is deliberately small: a
judgement (is this an event?), a name (which company?), a type, a direction,
and a quotation that proves the answer.

The parsing is lenient on purpose. A model that answers with a fenced code
block, or with an event type outside the vocabulary, or with a confidence as
a string, has still answered — the guards downstream do the rejecting, and
they reject for reasons a human can read.
"""
from __future__ import annotations

import json
import re
from typing import Literal, Optional

from pydantic import BaseModel, ValidationError, field_validator

EVENT_TYPES: tuple[str, ...] = (
    "earnings",
    "guidance",
    "mna",
    "management",
    "regulatory",
    "product",
    "litigation",
    "financing",
    "macro",
    "other",
)

DIRECTIONS: tuple[str, ...] = ("positive", "negative", "neutral", "unclear")
MATERIALITIES: tuple[str, ...] = ("high", "medium", "low")
SURPRISES: tuple[str, ...] = (
    "beat_and_raise",
    "positive_surprise",
    "inline",
    "negative_surprise",
    "unscheduled",
    "unknown",
)
TIME_HORIZONS: tuple[str, ...] = ("immediate", "multi_quarter", "distant_rumor")

EventType = Literal[
    "earnings",
    "guidance",
    "mna",
    "management",
    "regulatory",
    "product",
    "litigation",
    "financing",
    "macro",
    "other",
]
Direction = Literal["positive", "negative", "neutral", "unclear"]
Materiality = Literal["high", "medium", "low"]
Surprise = Literal[
    "beat_and_raise",
    "positive_surprise",
    "inline",
    "negative_surprise",
    "unscheduled",
    "unknown",
]
TimeHorizon = Literal["immediate", "multi_quarter", "distant_rumor"]

_FENCE = re.compile(r"```(?:json)?", re.IGNORECASE)
_BRACES = re.compile(r"\{.*\}", re.DOTALL)
_TRUEISH = {"true", "yes", "1"}


class Extraction(BaseModel):
    """One extracted event."""

    relevant: bool = False
    ticker: Optional[str] = None
    company: Optional[str] = None
    event_type: EventType = "other"
    direction: Direction = "unclear"
    confidence: float = 0.0
    quoted_sentence: str = ""
    summary: str = ""
    # Actionability metadata (optional on legacy records, populated by updated prompts).
    is_recap: bool = False
    materiality: Materiality = "medium"
    surprise: Surprise = "unknown"
    time_horizon: TimeHorizon = "immediate"

    @field_validator("ticker", mode="before")
    @classmethod
    def _clean_ticker(cls, value):
        if value is None:
            return None
        ticker = str(value).strip().upper()
        return ticker or None

    @field_validator("confidence", mode="before")
    @classmethod
    def _clamp_confidence(cls, value):
        if value is None:
            return 0.0
        try:
            number = float(value)
        except (TypeError, ValueError):
            return 0.0
        return max(0.0, min(1.0, number))

    @field_validator("quoted_sentence", "summary", mode="before")
    @classmethod
    def _clean_text(cls, value):
        return str(value or "").strip()


def json_object_from_text(text: str) -> Optional[dict]:
    """Pull the first JSON object out of a model reply."""
    if not text:
        return None
    cleaned = _FENCE.sub("", text).strip()
    try:
        payload = json.loads(cleaned)
    except json.JSONDecodeError:
        match = _BRACES.search(cleaned)
        if not match:
            return None
        try:
            payload = json.loads(match.group(0))
        except json.JSONDecodeError:
            return None
    return payload if isinstance(payload, dict) else None


def _coerce(payload: dict) -> dict:
    """One lenient pass over the payload before validation.

    A model that answers `"event_type": null` is not being ill-formed, it is
    being unsure — and "unsure" has a value in this vocabulary: `other` for
    the event, `unclear` for the direction.
    """
    data = dict(payload)
    if isinstance(data.get("relevant"), str):
        data["relevant"] = data["relevant"].strip().casefold() in _TRUEISH
    if isinstance(data.get("is_recap"), str):
        data["is_recap"] = data["is_recap"].strip().casefold() in _TRUEISH
    elif data.get("is_recap") is None:
        data["is_recap"] = False
    if data.get("event_type") not in EVENT_TYPES:
        data["event_type"] = "other"
    if data.get("direction") not in DIRECTIONS:
        data["direction"] = "unclear"
    if data.get("materiality") not in MATERIALITIES:
        data["materiality"] = "medium"
    if data.get("surprise") not in SURPRISES:
        data["surprise"] = "unknown"
    if data.get("time_horizon") not in TIME_HORIZONS:
        data["time_horizon"] = "immediate"
    return data


def parse_extraction(text: str) -> tuple[Optional[Extraction], str]:
    """Parse a model reply.

    Returns `(extraction, status)` where status is `ok`, `invalid_json` or
    `invalid_schema`.
    """
    payload = json_object_from_text(text)
    if payload is None:
        return None, "invalid_json"
    try:
        return Extraction.model_validate(_coerce(payload)), "ok"
    except ValidationError:
        return None, "invalid_schema"


def gemini_response_schema() -> dict:
    """The schema in the OpenAPI subset Gemini accepts.

    Not required — the extractor prompts for JSON and validates with Pydantic
    either way — but it makes the reply stricter when it is switched on.
    """
    return {
        "type": "object",
        "properties": {
            "relevant": {"type": "boolean"},
            "ticker": {"type": "string", "nullable": True},
            "company": {"type": "string", "nullable": True},
            "event_type": {"type": "string", "enum": list(EVENT_TYPES)},
            "direction": {"type": "string", "enum": list(DIRECTIONS)},
            "confidence": {"type": "number"},
            "quoted_sentence": {"type": "string"},
            "summary": {"type": "string"},
            "is_recap": {"type": "boolean"},
            "materiality": {"type": "string", "enum": list(MATERIALITIES)},
            "surprise": {"type": "string", "enum": list(SURPRISES)},
            "time_horizon": {"type": "string", "enum": list(TIME_HORIZONS)},
        },
        "required": [
            "relevant",
            "event_type",
            "direction",
            "confidence",
            "quoted_sentence",
            "summary",
        ],
    }
