import pytest

from catalyst_radar.extract.guards import (
    apply_guards,
    normalise_ticker,
    quote_is_verbatim,
    quote_is_whole_source,
    ticker_on_watchlist,
)
from catalyst_radar.extract.schema import Extraction

WATCHLIST = ["AAPL", "MSFT", "BRK.B"]

HEADLINE = "Apple beats earnings estimates as iPhone sales rise"


def test_a_ticker_on_the_watchlist_passes():
    assert ticker_on_watchlist("AAPL", WATCHLIST)
    assert ticker_on_watchlist("aapl", WATCHLIST)


def test_a_ticker_that_is_not_watched_is_rejected():
    assert not ticker_on_watchlist("TSLA", WATCHLIST)
    assert not ticker_on_watchlist("", WATCHLIST)
    assert not ticker_on_watchlist(None, WATCHLIST)


def test_the_dot_and_hyphen_spellings_are_the_same_company():
    assert normalise_ticker("BRK.B") == "BRK-B"
    assert ticker_on_watchlist("BRK.B", WATCHLIST)


def test_a_verbatim_quotation_is_recognised():
    assert quote_is_verbatim("Apple beats earnings estimates", HEADLINE)
    assert quote_is_verbatim("apple beats EARNINGS estimates", HEADLINE)


def test_a_paraphrased_quotation_is_not():
    assert not quote_is_verbatim("Apple surprised investors", HEADLINE)


def test_a_quotation_that_quotes_the_whole_source_is_allowed():
    # The live model quotes whole headlines often. The quotation is still
    # honest, so it passes — but it is counted, not silently accepted.
    assert quote_is_verbatim(HEADLINE, HEADLINE)
    assert quote_is_whole_source(HEADLINE, HEADLINE)
    assert not quote_is_whole_source("Apple beats earnings estimates", HEADLINE)


def test_a_quotation_that_is_too_short_is_rejected():
    assert not quote_is_verbatim("Apple", HEADLINE)


def test_a_relevant_event_with_a_watched_ticker_passes():
    extraction = Extraction(
        relevant=True,
        ticker="AAPL",
        event_type="earnings",
        direction="positive",
        quoted_sentence="Apple beats earnings estimates",
    )
    outcome = apply_guards(extraction, HEADLINE, WATCHLIST)
    assert outcome.ok
    assert outcome.status == "pass"


def test_an_invented_ticker_is_rejected():
    extraction = Extraction(
        relevant=True,
        ticker="TSLA",
        event_type="earnings",
        quoted_sentence="Apple beats earnings estimates",
    )
    outcome = apply_guards(extraction, HEADLINE, WATCHLIST)
    assert not outcome.ok
    assert outcome.status == "ticker_rejected"
    assert "TSLA" in outcome.reason


def test_a_missing_ticker_is_rejected():
    extraction = Extraction(
        relevant=True,
        ticker=None,
        event_type="earnings",
        quoted_sentence="Apple beats earnings estimates",
    )
    outcome = apply_guards(extraction, HEADLINE, WATCHLIST)
    assert outcome.status == "ticker_rejected"


def test_a_quote_that_is_not_in_the_source_is_rejected():
    extraction = Extraction(
        relevant=True,
        ticker="AAPL",
        event_type="earnings",
        quoted_sentence="Nvidia beats earnings estimates",
    )
    outcome = apply_guards(extraction, HEADLINE, WATCHLIST)
    assert outcome.status == "quote_rejected"


def test_an_irrelevant_item_is_not_a_guard_failure():
    extraction = Extraction(relevant=False, ticker=None, quoted_sentence="")
    outcome = apply_guards(extraction, HEADLINE, WATCHLIST)
    assert outcome.status == "not_relevant"
    assert not outcome.ok


def test_a_macro_event_may_have_no_ticker():
    extraction = Extraction(
        relevant=True,
        ticker=None,
        event_type="macro",
        direction="negative",
        quoted_sentence="Wall Street tumbles as yields climb",
    )
    outcome = apply_guards(extraction, "Wall Street tumbles as yields climb", WATCHLIST)
    assert outcome.ok


def test_the_reason_is_readable():
    extraction = Extraction(relevant=True, ticker="TSLA", quoted_sentence="x y z long enough")
    outcome = apply_guards(extraction, HEADLINE, WATCHLIST)
    assert "not on the watchlist" in outcome.reason
