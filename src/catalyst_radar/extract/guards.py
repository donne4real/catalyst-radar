"""Deterministic guards.

The model proposes; this module disposes. Two checks that no amount of model
confidence can buy its way past:

* the ticker must be on the watchlist, and
* the quoted sentence must appear verbatim in the source text.

A row that trips either check is still stored — marked as rejected, with the
reason — because the rate of guard rejections is one of the things the
ablation measures. A rejected row is simply never used as an event.
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass

# A quotation shorter than this is not evidence of anything.
MIN_QUOTE_CHARS = 12

_WS = re.compile(r"\s+")


@dataclass(frozen=True)
class GuardOutcome:
    status: str
    reason: str = ""

    @property
    def ok(self) -> bool:
        return self.status == "pass"


def normalise(text: str) -> str:
    """Case-fold and collapse whitespace, leaving punctuation alone."""
    return _WS.sub(" ", unicodedata.normalize("NFKC", text or "").casefold()).strip()


def normalise_ticker(ticker: str) -> str:
    """`BRK.B` and `BRK-B` are the same company."""
    return (ticker or "").strip().upper().replace(".", "-")


def ticker_on_watchlist(ticker: str, watchlist) -> bool:
    """True when the ticker is in the active watchlist (or market-wide SEC map)."""
    if not ticker:
        return False
    wanted = normalise_ticker(ticker)
    if isinstance(watchlist, (set, frozenset)):
        if wanted in watchlist or wanted.replace("-", ".") in watchlist:
            return True
    return any(normalise_ticker(item) == wanted for item in watchlist)


def quote_is_verbatim(quote: str, source: str, min_chars: int = MIN_QUOTE_CHARS) -> bool:
    """True when the quotation really is a span of the source text.

    The live model often quotes the entire headline — for a short headline
    there is no shorter span to select, and the quote is still honest. So a
    whole-source quotation passes. It is counted separately
    (`quote_is_whole_source`) rather than rejected, because the thing this
    guard exists to catch is a *fabricated* quote, not a lazy one.
    """
    quoted = normalise(quote)
    text = normalise(source)
    if len(quoted) < min_chars or len(quoted) > len(text):
        return False
    return quoted in text


def quote_is_whole_source(quote: str, source: str) -> bool:
    """True when the quotation is the entire source — honest, but uninformative."""
    quoted = normalise(quote)
    text = normalise(source)
    return bool(quoted) and quoted == text


def apply_guards(extraction, source_text: str, watchlist) -> GuardOutcome:
    """Run every guard over one extraction."""
    if not extraction.relevant:
        return GuardOutcome("not_relevant", "the model judged this item to be not an event")

    if extraction.event_type != "macro":
        if not extraction.ticker:
            return GuardOutcome("ticker_rejected", "no ticker was assigned")
        if not ticker_on_watchlist(extraction.ticker, watchlist):
            return GuardOutcome(
                "ticker_rejected", f"{extraction.ticker} is not on the watchlist"
            )

    if not quote_is_verbatim(extraction.quoted_sentence, source_text):
        return GuardOutcome(
            "quote_rejected", "the quotation is not a verbatim span of the source"
        )

    return GuardOutcome("pass")
