import pytest

from catalyst_radar.config import load_settings
from catalyst_radar.report import render_digest, report_events
from catalyst_radar.storage import Article, ExtractionRecord, Store

HEADLINE = "Apple beats earnings estimates as iPhone sales rise"


@pytest.fixture
def settings(tmp_path):
    (tmp_path / "config").mkdir()
    (tmp_path / "config" / "settings.yaml").write_text(
        "user_agent: test\nuniverse_file: config/universe.txt\n",
        encoding="utf-8",
    )
    (tmp_path / "config" / "universe.txt").write_text(
        "# as-of: 2026-12-05\nAAPL\tApple Inc.\n", encoding="utf-8"
    )
    return load_settings(tmp_path / "config" / "settings.yaml")


def seed(store, title, ticker, relevant, summary, status="pass"):
    run_id = store.start_run()
    store.insert_article(
        Article(
            title=title,
            url="https://news.google.com/rss/articles/x",
            domain="Example Wire",
            source="google_news",
            published_at="2026-12-06T14:00:00+00:00",
        ),
        run_id,
    )
    article = store.conn.execute(
        "SELECT id FROM articles ORDER BY id DESC LIMIT 1"
    ).fetchone()
    store.insert_extraction(
        ExtractionRecord(
            source_kind="news",
            source_id=article["id"],
            extractor="gemini:test",
            relevant=relevant,
            ticker=ticker,
            company="Apple Inc." if ticker == "AAPL" else None,
            event_type="earnings",
            direction="positive",
            confidence=0.9,
            quoted_sentence=title,
            summary=summary,
            guard_status=status,
        )
    )
    return article["id"]


def test_the_digest_leads_with_what_was_flagged(settings):
    with Store(settings.db_path()) as store:
        seed(store, HEADLINE, "AAPL", True, "Apple beat expectations.")
        text = render_digest(store, since_days=3)

    assert "## What the system flagged" in text
    assert "Apple beat expectations." in text
    assert "## Filings worth reading" in text
    # The headline must be a link back to its source.
    assert "(https://news.google.com/rss/articles/x)" in text


def test_the_digest_reports_what_was_set_aside(settings):
    with Store(settings.db_path()) as store:
        seed(store, HEADLINE, "AAPL", True, "Apple beat expectations.")
        seed(store, "How to Approach AAPL Stock Ahead of Earnings", "AAPL", False,
             "A preview piece, not an event.", status="not_relevant")
        text = render_digest(store, since_days=3)

    assert "## What was read and set aside" in text
    assert "A preview piece, not an event." not in text
    assert "How to Approach AAPL Stock Ahead of Earnings" in text


def test_the_digest_says_when_a_move_is_too_small_to_call(settings):
    with Store(settings.db_path()) as store:
        seed(store, HEADLINE, "AAPL", True, "Apple beat expectations.")
        store.upsert_event_return(
            _return("news", 1, "AAPL", 0.002)
        )
        text = render_digest(store, since_days=3)

    assert "too small to call" in text


def test_a_move_inside_the_band_is_not_called_a_direction():
    from catalyst_radar.report import _plain_money

    assert "too small to call" in _plain_money(0.002, None)
    assert "up 1.2%" in _plain_money(0.012, None)
    assert "down 0.8%" in _plain_money(-0.008, None)
    assert "waiting for the close" in _plain_money(None, None)


def test_the_json_view_carries_both_the_value_and_the_label(settings):
    with Store(settings.db_path()) as store:
        seed(store, HEADLINE, "AAPL", True, "Apple beat expectations.")
        events = report_events(store, since_days=3)

    assert len(events) == 1
    event = events[0]
    assert event["ticker"] == "AAPL"
    assert event["event_plain"] == "results, or a change to the financial outlook"
    assert event["direction_plain"] == "good news for the business"
    assert event["headline"] == HEADLINE
    assert event["outcome_plain"] == "waiting for the close"


def _return(source_kind, source_id, ticker, ret):
    from catalyst_radar.storage import EventReturn

    return EventReturn(
        source_kind=source_kind,
        source_id=source_id,
        extractor="gemini:test",
        event_date="2026-12-06",
        horizon=1,
        ticker=ticker,
        entry_date="2026-12-07",
        entry_close=100.0,
        exit_date="2026-12-08",
        exit_close=100.0 * (1 + ret),
        ret=ret,
        benchmark="SPY",
        benchmark_ret=0.0,
    )
