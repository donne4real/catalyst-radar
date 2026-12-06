"""Extraction: turning headlines and filings into structured, guard-checked events.

The stage has three parts and they are deliberately separate:

* **schema** — the JSON contract both extractors answer.
* **guards** — deterministic checks the model's own confidence cannot buy
  past. The ticker must be on the watchlist; the quotation must be a verbatim
  span of the source.
* **providers** — the two models being compared, and **runner** — the loop that
  drives them over the corpus.

The model proposes. The code disposes.
"""
from .guards import GuardOutcome, apply_guards, quote_is_verbatim, ticker_on_watchlist
from .schema import (
    DIRECTIONS,
    EVENT_TYPES,
    Direction,
    EventType,
    Extraction,
    json_object_from_text,
    parse_extraction,
)

__all__ = [
    "DIRECTIONS",
    "EVENT_TYPES",
    "Direction",
    "EventType",
    "Extraction",
    "GuardOutcome",
    "apply_guards",
    "json_object_from_text",
    "parse_extraction",
    "quote_is_verbatim",
    "ticker_on_watchlist",
]
