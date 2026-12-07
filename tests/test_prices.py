import pytest

from catalyst_radar.prices import (
    PriceBar,
    fetch_bars,
    forward_return,
    forward_returns,
    parse_chart,
    yahoo_symbol,
)

# 2026-01-01 00:00 UTC, which is still 2025-12-31 in New York.
PAYLOAD = {
    "chart": {
        "result": [
            {
                "meta": {"exchangeTimezoneName": "America/New_York"},
                "timestamp": [1767225600, 1767312000, 1767398400],
                "indicators": {
                    "quote": [
                        {
                            "open": [10.0, 11.0, 12.0],
                            "high": [11.0, 12.0, 13.0],
                            "low": [9.0, 10.0, 11.0],
                            "close": [10.5, 11.5, 12.5],
                            "volume": [1000, 2000, 3000],
                        }
                    ]
                },
            }
        ]
    }
}


def test_the_dot_spelling_becomes_the_hyphen_spelling():
    assert yahoo_symbol("BRK.B") == "BRK-B"
    assert yahoo_symbol("aapl") == "AAPL"


def test_bars_are_dated_in_the_exchange_timezone():
    bars = parse_chart(PAYLOAD)
    assert [bar.date for bar in bars] == ["2025-12-31", "2026-01-01", "2026-01-02"]
    assert bars[0].close == 10.5
    assert bars[2].volume == 3000


def test_an_empty_response_gives_no_bars():
    assert parse_chart({"chart": {"result": []}}) == []
    assert parse_chart({"chart": {"error": {"code": "Not Found"}}}) == []


def bars():
    return [
        PriceBar(date="2026-01-02", close=100.0),
        PriceBar(date="2026-01-05", close=101.0),
        PriceBar(date="2026-01-06", close=103.0),
        PriceBar(date="2026-01-07", close=104.0),
    ]


def test_the_entry_is_the_next_trading_day_after_the_event():
    # 2026-01-03 is a Saturday; the news lands then, so the entry is Monday.
    measured = forward_return(bars(), "2026-01-03", horizon_days=1)
    assert measured["entry_date"] == "2026-01-05"
    assert measured["exit_date"] == "2026-01-06"
    assert measured["return"] == pytest.approx(103.0 / 101.0 - 1.0)


def test_the_same_day_entry_uses_the_event_day_close():
    measured = forward_return(bars(), "2026-01-02", horizon_days=1, entry="same")
    assert measured["entry_date"] == "2026-01-02"
    assert measured["exit_date"] == "2026-01-05"
    assert measured["return"] == pytest.approx(101.0 / 100.0 - 1.0)


def test_a_longer_horizon_waits_that_many_trading_days():
    measured = forward_return(bars(), "2026-01-02", horizon_days=3, entry="same")
    assert measured["entry_date"] == "2026-01-02"
    assert measured["exit_date"] == "2026-01-07"
    assert measured["return"] == pytest.approx(104.0 / 100.0 - 1.0)


def test_no_measurement_when_there_is_not_enough_history():
    assert forward_return(bars(), "2026-01-02", horizon_days=9) is None
    assert forward_return(bars(), "2026-12-01") is None
    assert forward_return([], "2026-01-02") is None


def test_bars_without_a_close_are_ignored():
    broken = [
        PriceBar(date="2026-01-02", close=None),
        PriceBar(date="2026-01-05", close=101.0),
        PriceBar(date="2026-01-06", close=103.0),
    ]
    measured = forward_return(broken, "2026-01-02", horizon_days=1)
    assert measured["entry_date"] == "2026-01-05"
    assert measured["exit_date"] == "2026-01-06"


def test_several_horizons_at_once():
    # The default entry is the next trading day after the event.
    measured = forward_returns(bars(), "2026-01-02", horizons=(1, 2))
    assert measured[1]["entry_date"] == "2026-01-05"
    assert measured[1]["exit_date"] == "2026-01-06"
    assert measured[2]["exit_date"] == "2026-01-07"


def test_the_fetch_reports_a_missing_symbol(monkeypatch):
    class FakeResponse:
        status_code = 404
        text = "not found"

    class FakeSession:
        def get(self, *args, **kwargs):
            return FakeResponse()

    assert fetch_bars("NOPE", session=FakeSession()) == []
