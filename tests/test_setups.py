"""Tests for ticker-level catalyst clustering and Morning Action Board setups."""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

import pytest

from catalyst_radar.config import load_settings
from catalyst_radar.extract.schema import parse_extraction
from catalyst_radar.prices import PriceBar
from catalyst_radar.publish import publish
from catalyst_radar.report import render_digest
from catalyst_radar.setups import (
    build_action_board,
    detect_distant_rumor,
    detect_recap,
    infer_materiality,
)
from catalyst_radar.sources import load_tiers, source_weight
from catalyst_radar.storage import Article, ExtractionRecord, Store


def _seed_prices(store: Store, ticker: str, closes: list[float], last_rvol: float = 1.8):
    day = date(2026, 9, 1)
    bars = []
    for idx, close in enumerate(closes):
        while day.weekday() >= 5:
            day += timedelta(days=1)
        vol = 1_000_000.0 * (last_rvol if idx == len(closes) - 1 else 1.0)
        bars.append(
            PriceBar(
                date=day.isoformat(),
                open=close * 0.995,
                high=close * 1.012,
                low=close * 0.988,
                close=close,
                volume=vol,
            )
        )
        day += timedelta(days=1)
    store.upsert_prices(ticker, bars)


def _seed_event(
    store: Store,
    *,
    title: str,
    summary: str,
    ticker: str,
    company: str,
    event_type: str,
    direction: str,
    publisher: str = "Reuters",
    confidence: float = 0.92,
):
    run_id = store.start_run()
    now_iso = datetime.now(timezone.utc).isoformat(timespec="seconds")
    store.insert_article(
        Article(
            title=title,
            url=f"https://example.com/{ticker.lower()}/{abs(hash(title)) % 10000}",
            domain=publisher,
            source="google_news",
            published_at=now_iso,
        ),
        run_id,
    )
    row = store.conn.execute("SELECT id FROM articles ORDER BY id DESC LIMIT 1").fetchone()
    store.insert_extraction(
        ExtractionRecord(
            source_kind="news",
            source_id=row["id"],
            extractor="gemini:test",
            relevant=True,
            ticker=ticker,
            company=company,
            event_type=event_type,
            direction=direction,
            confidence=confidence,
            quoted_sentence=title,
            summary=summary,
            guard_status="pass",
        )
    )


def test_recap_and_rumor_filters_catch_noisy_headlines():
    assert detect_recap("Citigroup shares fell 2.8% after CFO reaffirmed 2026 target") is True
    assert detect_recap("AT&T shares slipped following fourth-quarter subscriber numbers") is True
    assert detect_recap("Procter & Gamble releases Q3 FY2026 earnings call transcript") is True
    assert detect_recap("UnitedHealth USD 2.32 dividend will trade ex-dividend on Dec 7") is True
    assert detect_recap("AbbVie announces positive Phase 3 migraine trial results") is False

    assert detect_distant_rumor("Apple pushes to launch robotic speaker in 2027") is True
    assert detect_distant_rumor("BNY weighs XRP Ledger role") is True
    assert detect_distant_rumor("Verizon agrees to acquire Fidium for $6.5 billion") is False

    assert infer_materiality("regulatory", "AbbVie positive Phase 3 trial results") == "high"
    assert infer_materiality("mna", "Uber invested $125 million in startup Mottu") == "low"


def test_seo_outlets_are_demoted_below_major_wires():
    from catalyst_radar.config import project_root

    tiers = load_tiers(project_root() / "config" / "source_tiers.txt")
    assert source_weight("Reuters", tiers) == pytest.approx(0.9)
    assert source_weight("Motley Fool", tiers) == pytest.approx(0.2)
    assert source_weight("Benzinga", tiers) == pytest.approx(0.2)
    assert source_weight("Simply Wall St", tiers) == pytest.approx(0.2)


def test_schema_parses_new_actionability_fields_and_defaults_legacy_replies():
    rich, status = parse_extraction(
        '{"relevant": true, "ticker": "ABBV", "event_type": "regulatory",'
        ' "direction": "positive", "confidence": 0.95, "is_recap": false,'
        ' "materiality": "high", "surprise": "positive_surprise", "time_horizon": "immediate",'
        ' "quoted_sentence": "AbbVie positive Phase 3", "summary": "Positive Phase 3."}'
    )
    assert status == "ok"
    assert rich.is_recap is False
    assert rich.materiality == "high"
    assert rich.surprise == "positive_surprise"
    assert rich.time_horizon == "immediate"

    legacy, status = parse_extraction(
        '{"relevant": true, "ticker": "AAPL", "event_type": "earnings",'
        ' "direction": "positive", "confidence": 0.8,'
        ' "quoted_sentence": "Apple beats", "summary": "Beat."}'
    )
    assert status == "ok"
    assert legacy.is_recap is False
    assert legacy.materiality == "medium"
    assert legacy.time_horizon == "immediate"


def test_action_board_clusters_tickers_and_separates_buckets(tmp_path):
    with Store(tmp_path / "board.sqlite") as store:
        # Healthy SPY + uptrending ABBV + downtrending NVDA + uptrending AAPL
        _seed_prices(store, "SPY", [500.0 + i * 0.4 for i in range(60)], last_rvol=1.1)
        _seed_prices(store, "ABBV", [170.0 + i * 0.5 for i in range(60)], last_rvol=2.1)
        _seed_prices(store, "NVDA", [140.0 - i * 0.5 for i in range(60)], last_rvol=1.8)
        _seed_prices(store, "AAPL", [220.0 + i * 0.3 for i in range(60)], last_rvol=1.0)
        _seed_prices(store, "UNH", [500.0 + i * 0.1 for i in range(60)], last_rvol=1.0)

        # Actionable Long: High-materiality Phase 3 win + Tier-1 wire + uptrend + RVOL
        _seed_event(
            store,
            title="AbbVie announces positive Phase 3 trial results for AQUIPTA",
            summary="AbbVie announced positive Phase 3 trial results showing reduced migraine days.",
            ticker="ABBV",
            company="AbbVie",
            event_type="regulatory",
            direction="positive",
            publisher="Reuters",
        )
        # Watchlist: Distant 2027 rumor
        _seed_event(
            store,
            title="Apple pushes to launch robotic smart home speaker in 2027",
            summary="Apple is reportedly targeting a 2027 release for a robotic smart home speaker.",
            ticker="AAPL",
            company="Apple Inc.",
            event_type="product",
            direction="positive",
            publisher="Bloomberg",
        )
        # Avoid: Three duplicate negative Nvidia headlines collapse into ONE avoid card
        for idx, headline in enumerate(
            [
                "Nvidia faces scrutiny following 10-Q filing delay",
                "US indictment alleges executive diverted Nvidia AI chips to China",
                "Nvidia customer had multiple contacts with Chinese intelligence",
            ]
        ):
            _seed_event(
                store,
                title=headline,
                summary=headline,
                ticker="NVDA",
                company="Nvidia",
                event_type="regulatory",
                direction="negative",
                publisher=["Reuters", "Bloomberg", "The New York Times"][idx],
            )
        # Filtered noise: ex-dividend notice
        _seed_event(
            store,
            title="UnitedHealth Group USD 2.32 dividend will trade ex-dividend on Dec 7",
            summary="UnitedHealth Group dividend will trade ex-dividend.",
            ticker="UNH",
            company="UnitedHealth Group",
            event_type="financing",
            direction="neutral",
            publisher="Yahoo Finance",
        )

        board = build_action_board(store, since_days=3)
        digest = render_digest(store, since_days=3)
        pub = publish(store, tmp_path / "site" / "data", since_days=3)

    assert board["regime"]["stance"] == "risk_on"
    assert board["counts"]["raw_headlines"] == 6
    assert board["counts"]["unique_tickers"] == 4

    longs = board["actionable_long"]
    assert [s["ticker"] for s in longs] == ["ABBV"]
    assert longs[0]["trade_plan"] is not None
    assert longs[0]["trade_plan"]["stop_level"] < longs[0]["market"]["last_close"]
    assert longs[0]["trade_plan"]["target_level"] > longs[0]["market"]["last_close"]

    watch = board["watchlist"]
    assert [s["ticker"] for s in watch] == ["AAPL"]
    assert any("Distant" in reason for reason in watch[0]["missing_confirmations"])

    avoid = board["avoid"]
    assert [s["ticker"] for s in avoid] == ["NVDA"]
    assert avoid[0]["story_count"] == 3
    assert avoid[0]["outlet_count"] == 3

    noise = board["filtered_noise"]
    assert [s["ticker"] for s in noise] == ["UNH"]

    assert "## Morning Action Board" in digest
    assert "### Actionable Long Setups" in digest
    assert "### Avoid / Negative Catalysts" in digest
    assert (tmp_path / "site" / "data" / "board.json").exists()
    assert pub["actionable_long"] == 1
