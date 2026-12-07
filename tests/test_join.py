import pytest

from catalyst_radar.config import load_settings
from catalyst_radar.join import entry_rule, join_events, publication_et
from catalyst_radar.prices import PriceBar
from catalyst_radar.storage import Article, ExtractionRecord, Store


@pytest.fixture
def settings(tmp_path):
    (tmp_path / "config").mkdir()
    (tmp_path / "config" / "settings.yaml").write_text(
        "user_agent: test\n"
        "universe_file: config/universe.txt\n"
        "storage:\n"
        "  db_path: data/catalyst.sqlite\n",
        encoding="utf-8",
    )
    (tmp_path / "config" / "universe.txt").write_text(
        "# as-of: 2026-12-05\nAAPL\tApple Inc.\n", encoding="utf-8"
    )
    return load_settings(tmp_path / "config" / "settings.yaml")


def test_a_utc_stamp_is_dated_in_eastern_time():
    # 02:07 UTC is still the previous evening in New York.
    assert publication_et("2026-12-06T02:07:00+00:00") == ("2026-12-05", "21:07")
    assert publication_et("2026-12-06T14:30:00+00:00") == ("2026-12-06", "09:30")


def test_a_bad_stamp_gives_nothing():
    assert publication_et("not a timestamp") == (None, None)
    assert publication_et(None) == (None, None)


def test_news_before_the_close_is_tradable_that_day():
    assert entry_rule("2026-01-02", "09:30", "news") == "same"
    assert entry_rule("2026-01-02", "15:59", "news") == "same"


def test_news_after_the_close_is_tradable_the_next_day():
    assert entry_rule("2026-01-02", "16:00", "news") == "next"
    assert entry_rule("2026-01-02", "21:07", "news") == "next"


def test_a_filing_is_tradable_the_next_day():
    # No time is known for a filing, so the conservative reading stands.
    assert entry_rule("2026-01-02", None, "filing") == "next"
    assert entry_rule("2026-01-02", "09:00", "filing") == "next"


def bars(store, ticker, closes):
    dates = ["2026-01-02", "2026-01-05", "2026-01-06", "2026-01-07"]
    store.upsert_prices(
        ticker,
        [PriceBar(date=day, close=close) for day, close in zip(dates, closes)],
    )


def test_the_join_measures_what_the_stock_did(settings):
    with Store(settings.db_path()) as store:
        run_id = store.start_run()
        _, _ = store.insert_article(
            Article(
                title="Apple beats earnings estimates",
                url="https://x",
                source="google_news",
                published_at="2026-01-02T14:00:00+00:00",   # 09:00 ET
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
                relevant=True,
                ticker="AAPL",
                event_type="earnings",
                direction="positive",
                quoted_sentence="Apple beats earnings estimates",
            )
        )
        bars(store, "AAPL", [100.0, 101.0, 103.0, 104.0])
        bars(store, "SPY", [200.0, 202.0, 203.0, 205.0])

        stats = join_events(settings, store, extractor="gemini:test", horizons=(1,))

        assert stats.events == 1
        assert stats.measured == 1

        row = store.event_returns(extractor="gemini:test")[0]
        assert row["ticker"] == "AAPL"
        assert row["event_date"] == "2026-01-02"
        # Published at 09:00 ET, so the entry is that day's close.
        assert row["entry_date"] == "2026-01-02"
        assert row["entry_close"] == 100.0
        assert row["exit_date"] == "2026-01-05"
        assert row["ret"] == pytest.approx(0.01)
        assert row["benchmark"] == "SPY"
        assert row["benchmark_ret"] == pytest.approx(202.0 / 200.0 - 1.0)


def test_the_join_skips_events_with_no_price(settings):
    with Store(settings.db_path()) as store:
        run_id = store.start_run()
        _, _ = store.insert_article(
            Article(
                title="Nvidia announces something",
                url="https://x",
                source="google_news",
                published_at="2026-01-02T14:00:00+00:00",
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
                relevant=True,
                ticker="NVDA",
                quoted_sentence="Nvidia announces something",
            )
        )

        stats = join_events(settings, store, extractor="gemini:test")

        assert stats.events == 1
        assert stats.measured == 0
        assert stats.no_price == 1


def test_a_rejected_event_is_not_measured(settings):
    with Store(settings.db_path()) as store:
        run_id = store.start_run()
        _, _ = store.insert_article(
            Article(
                title="Apple beats earnings estimates",
                url="https://x",
                source="google_news",
                published_at="2026-01-02T14:00:00+00:00",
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
                relevant=True,
                ticker="TSLA",          # not on the watchlist
                guard_status="ticker_rejected",
                quoted_sentence="Apple beats earnings estimates",
            )
        )
        bars(store, "AAPL", [100.0, 101.0, 103.0, 104.0])

        stats = join_events(settings, store, extractor="gemini:test")

        assert stats.events == 0
        assert store.event_returns() == []
