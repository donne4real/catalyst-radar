"""Tests for Phase 2: SEC Form 4 insider clusters, 13D/dilution alerts,
Exhibit 99.1 extraction, pre-market live quote gap guards, and universe expansion.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

import pytest

from catalyst_radar.config import load_settings
from catalyst_radar.corpus import export_sec_signals, import_sec_signals
from catalyst_radar.filing_text import fetch_filing_text, find_exhibit_99_url
from catalyst_radar.ingest.edgar_signals import (
    parse_form4_xml,
    raw_form4_document,
    summarize_insider_clusters,
)
from catalyst_radar.premarket import LiveQuote, evaluate_gap_guard, parse_live_quote
from catalyst_radar.prices import PriceBar
from catalyst_radar.setups import build_action_board
from catalyst_radar.storage import (
    Article,
    ExtractionRecord,
    Filing,
    InsiderTrade,
    SecSignal,
    Store,
)


FORM4_SAMPLE_XML = """<?xml version="1.0"?>
<ownershipDocument>
  <issuer>
    <issuerCik>0000320193</issuerCik>
    <issuerTradingSymbol>ACME</issuerTradingSymbol>
  </issuer>
  <reportingOwner>
    <reportingOwnerId>
      <rptOwnerName>Jane Doe</rptOwnerName>
    </reportingOwnerId>
    <reportingOwnerRelationship>
      <isDirector>1</isDirector>
      <isOfficer>1</isOfficer>
      <officerTitle>Chief Executive Officer</officerTitle>
    </reportingOwnerRelationship>
  </reportingOwner>
  <nonDerivativeTable>
    <nonDerivativeTransaction>
      <transactionDate><value>2026-12-08</value></transactionDate>
      <transactionCoding><transactionCode>P</transactionCode></transactionCoding>
      <transactionAmounts>
        <transactionShares><value>5000</value></transactionShares>
        <transactionPricePerShare><value>62.50</value></transactionPricePerShare>
        <transactionAcquiredDisposedCode><value>A</value></transactionAcquiredDisposedCode>
      </transactionAmounts>
    </nonDerivativeTransaction>
    <nonDerivativeTransaction>
      <transactionDate><value>2026-12-08</value></transactionDate>
      <transactionCoding><transactionCode>A</transactionCode></transactionCoding>
      <transactionAmounts>
        <transactionShares><value>10000</value></transactionShares>
        <transactionPricePerShare><value>0</value></transactionPricePerShare>
        <transactionAcquiredDisposedCode><value>A</value></transactionAcquiredDisposedCode>
      </transactionAmounts>
    </nonDerivativeTransaction>
    <nonDerivativeTransaction>
      <transactionDate><value>2026-12-08</value></transactionDate>
      <transactionCoding><transactionCode>S</transactionCode></transactionCoding>
      <transactionAmounts>
        <transactionShares><value>2000</value></transactionShares>
        <transactionPricePerShare><value>63.00</value></transactionPricePerShare>
        <transactionAcquiredDisposedCode><value>D</value></transactionAcquiredDisposedCode>
      </transactionAmounts>
    </nonDerivativeTransaction>
  </nonDerivativeTable>
</ownershipDocument>
"""


def _seed_uptrend(store: Store, ticker: str, start_price: float = 100.0):
    day = date(2026, 9, 1)
    bars = []
    for i in range(60):
        while day.weekday() >= 5:
            day += timedelta(days=1)
        close = start_price + i * 0.4
        bars.append(
            PriceBar(
                date=day.isoformat(),
                open=close * 0.995,
                high=close * 1.01,
                low=close * 0.99,
                close=close,
                volume=1_500_000.0 if i == 59 else 1_000_000.0,
            )
        )
        day += timedelta(days=1)
    store.upsert_prices(ticker, bars)


def test_form4_parser_keeps_only_open_market_purchases():
    assert raw_form4_document("xslF345X05/form4.xml") == "form4.xml"
    trades = parse_form4_xml(
        FORM4_SAMPLE_XML,
        accession_number="0001-26-000001",
        cik="0000320193",
        ticker="ACME",
        filing_date="2026-12-08",
        source_url="https://www.sec.gov/Archives/edgar/data/320193/000126000001/form4.xml",
    )
    assert len(trades) == 1
    t = trades[0]
    assert t.insider_name == "Jane Doe"
    assert t.insider_title == "Chief Executive Officer"
    assert t.shares == pytest.approx(5000.0)
    assert t.price == pytest.approx(62.50)
    assert t.value_usd == pytest.approx(312_500.0)

    # Third-party issuer Form 4 filed under a bank's CIK must be ignored
    mismatch = parse_form4_xml(
        FORM4_SAMPLE_XML,
        accession_number="0001-26-000002",
        cik="0000070858",
        ticker="BAC",
        filing_date="2026-12-08",
    )
    assert mismatch == []


def test_insider_cluster_and_dilution_block_integrate_into_action_board(tmp_path):
    today = date.today().isoformat()
    with Store(tmp_path / "p2.sqlite") as store:
        _seed_uptrend(store, "SPY", 500.0)
        _seed_uptrend(store, "MIDX", 60.0)
        _seed_uptrend(store, "DILU", 40.0)

        # Standalone Form 4 CEO open-market buy ($312.5k) with ZERO news headlines
        store.insert_insider_trade(
            InsiderTrade(
                accession_number="0001-26-000001",
                cik="12345",
                ticker="MIDX",
                filing_date=today,
                trade_date=today,
                insider_name="Jane Doe",
                insider_title="Chief Executive Officer",
                is_officer=True,
                is_director=True,
                shares=5000,
                price=62.5,
                value_usd=312_500.0,
                source_url="https://www.sec.gov/form4.xml",
            )
        )

        # Positive news on DILU, but blocked by an S-3/424B5 dilution offering!
        run_id = store.start_run()
        store.insert_article(
            Article(
                title="DILU announces major Phase 3 breakthrough",
                url="https://example.com/dilu",
                domain="Reuters",
                source="google_news",
                published_at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
            ),
            run_id,
        )
        art_id = store.conn.execute("SELECT id FROM articles ORDER BY id DESC LIMIT 1").fetchone()["id"]
        store.insert_extraction(
            ExtractionRecord(
                source_kind="news",
                source_id=art_id,
                extractor="gemini:test",
                relevant=True,
                ticker="DILU",
                company="Diluted Corp",
                event_type="regulatory",
                direction="positive",
                confidence=0.95,
                quoted_sentence="DILU announces major Phase 3 breakthrough",
                summary="DILU announced positive Phase 3 trial results.",
                guard_status="pass",
            )
        )
        store.insert_sec_signal(
            SecSignal(
                accession_number="0001-26-999999",
                cik="67890",
                ticker="DILU",
                form="424B5",
                signal_kind="dilution_offering",
                filing_date=today,
                source_url="https://www.sec.gov/424b5.htm",
                summary="Prospectus supplement (424B5) offering.",
            )
        )

        # Export & re-import durability check
        jsonl_path = tmp_path / "sec_signals.jsonl"
        exp = export_sec_signals(store, jsonl_path)
        assert exp["written"] == 2

        board = build_action_board(store, since_days=3)

    with Store(tmp_path / "restored.sqlite") as restored:
        imp = import_sec_signals(restored, jsonl_path)
        assert imp["imported"] == 2
        clusters = summarize_insider_clusters(restored, lookback_days=14)
        assert "MIDX" in clusters and clusters["MIDX"].is_cluster is True

    long_tickers = [s["ticker"] for s in board["actionable_long"]]
    watch_tickers = [s["ticker"] for s in board["watchlist"]]
    assert "MIDX" in long_tickers
    assert "DILU" not in long_tickers
    assert "DILU" in watch_tickers
    dilu_card = next(s for s in board["watchlist"] if s["ticker"] == "DILU")
    assert dilu_card["has_dilution_risk"] is True
    assert any("DILUTION" in f for f in dilu_card["risk_flags"])


def test_premarket_quote_parser_and_sell_the_news_gap_guard(tmp_path):
    payload = {
        "chart": {
            "result": [
                {
                    "meta": {
                        "chartPreviousClose": 100.0,
                        "regularMarketPrice": 103.5,
                        "currentTradingPeriod": {
                            "pre": {"start": 1000, "end": 2000},
                            "regular": {"start": 2001, "end": 3000},
                            "post": {"start": 3001, "end": 4000},
                        },
                    },
                    "timestamp": [1500, 1800],
                    "indicators": {"quote": [{"close": [101.0, 103.5], "volume": [10000, 25000]}]},
                }
            ]
        }
    }
    quote = parse_live_quote("ABBV", payload, now_ts=1850)
    assert quote is not None
    assert quote.live_price == pytest.approx(103.5)
    assert quote.gap_pct == pytest.approx(0.035)
    assert quote.session_state == "premarket"

    state, note = evaluate_gap_guard(0.035, direction="positive", atr_pct=0.02)
    assert state == "breakaway_gap"
    assert note is not None

    ext_state, _ = evaluate_gap_guard(0.11, direction="positive", atr_pct=0.02)
    assert ext_state == "gap_extended"

    stn_state, _ = evaluate_gap_guard(-0.04, direction="positive", atr_pct=0.02)
    assert stn_state == "sell_the_news"

    # Verify sell-the-news live drop demotes an otherwise actionable long to watchlist
    today = date.today().isoformat()
    with Store(tmp_path / "stn.sqlite") as store:
        _seed_uptrend(store, "SPY", 500.0)
        _seed_uptrend(store, "GOOD", 100.0)
        store.insert_insider_trade(
            InsiderTrade(
                accession_number="0001-26-000777",
                cik="111",
                ticker="GOOD",
                filing_date=today,
                trade_date=today,
                insider_name="Alex CFO",
                insider_title="Chief Financial Officer",
                is_officer=True,
                shares=4000,
                price=100.0,
                value_usd=400_000.0,
            )
        )
        board = build_action_board(
            store,
            since_days=3,
            live_quotes={
                "GOOD": LiveQuote(
                    ticker="GOOD",
                    live_price=95.0,
                    prev_close=100.0,
                    gap_pct=-0.05,
                    session_state="premarket",
                )
            },
        )
    assert [s["ticker"] for s in board["actionable_long"]] == []
    assert [s["ticker"] for s in board["watchlist"]] == ["GOOD"]
    assert board["watchlist"][0]["live_quote"]["gap_guard"] == "sell_the_news"


def test_exhibit_99_1_is_discovered_and_appended_to_8k_text(tmp_path):
    (tmp_path / "config").mkdir()
    (tmp_path / "config" / "settings.yaml").write_text(
        "user_agent: TestAgent test@example.com\n", encoding="utf-8"
    )
    settings = load_settings(tmp_path / "config" / "settings.yaml")

    base_dir = "https://www.sec.gov/Archives/edgar/data/320193/000032019326000010"
    primary_url = f"{base_dir}/aapl-20261208.htm"
    index_url = f"{base_dir}/index.json"
    ex_url = f"{base_dir}/ex99-1.htm"

    class FakeResp:
        def __init__(self, status_code, text="", json_data=None):
            self.status_code = status_code
            self.text = text
            self._json = json_data

        def json(self):
            return self._json

    class FakeSession:
        def get(self, url, headers=None, timeout=None):
            if url == primary_url:
                return FakeResp(200, "<p>Item 2.02 Results furnished as Exhibit 99.1.</p>")
            if url == index_url:
                return FakeResp(
                    200,
                    json_data={
                        "directory": {
                            "item": [
                                {"name": "aapl-20261208.htm"},
                                {"name": "ex99-1.htm"},
                                {"name": "logo.jpg"},
                            ]
                        }
                    },
                )
            if url == ex_url:
                return FakeResp(200, "<p>Revenue jumped 24% YoY; raising FY2027 guidance.</p>")
            return FakeResp(404)

    sess = FakeSession()
    assert find_exhibit_99_url(primary_url, settings, sess) == ex_url
    text = fetch_filing_text(primary_url, settings, session=sess, cache_dir=tmp_path / "cache")
    assert "EXHIBIT 99.1" in text
    assert "raising FY2027 guidance" in text


def test_llm_extracted_8k_filing_surfaces_on_action_board(tmp_path):
    today = date.today().isoformat()
    with Store(tmp_path / "f8k.sqlite") as store:
        _seed_uptrend(store, "SPY", 500.0)
        _seed_uptrend(store, "BEAT", 80.0)
        run_id = store.start_run()
        fid, _ = store.insert_filing(
            Filing(
                accession_number="0001-26-888888",
                cik="55555",
                ticker="BEAT",
                form="8-K",
                filing_date=today,
                items="2.02,9.01",
                event_type="earnings",
                source_url="https://www.sec.gov/8k.htm",
            ),
            run_id,
        )
        store.insert_extraction(
            ExtractionRecord(
                source_kind="filing",
                source_id=fid,
                extractor="gemini:test",
                relevant=True,
                ticker="BEAT",
                company="Beat Corp",
                event_type="earnings",
                direction="positive",
                confidence=0.95,
                quoted_sentence="Revenue jumped 24% YoY; raising FY2027 guidance.",
                summary="Beat Corp beat quarterly estimates and raised full-year guidance.",
                guard_status="pass",
                materiality="high",
                surprise="beat_and_raise",
            )
        )
        board = build_action_board(store, since_days=3)

    assert [s["ticker"] for s in board["actionable_long"]] == ["BEAT"]
    assert board["actionable_long"][0]["has_sec_filing"] is True
    assert board["actionable_long"][0]["lead_publisher"] == "SEC EDGAR 8-K"
