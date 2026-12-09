"""Tests for Phase 4A: market-wide discovery, pre-LLM triage, small-cap guards, and Stage-2 briefs."""
from __future__ import annotations

import json
from datetime import date, datetime, timedelta, timezone

import pytest

from catalyst_radar.brief import enrich_board_with_briefs, parse_brief_json
from catalyst_radar.config import cap_tier_for, load_my_watchlist, load_settings
from catalyst_radar.entities import TickerMap
from catalyst_radar.extract.providers.base import ProviderResult
from catalyst_radar.extract.runner import extract_news
from catalyst_radar.ingest.sec_firehose import parse_efts_hits
from catalyst_radar.ingest.wires import extract_exchange_tickers, parse_wire_feed
from catalyst_radar.market import (
    LiquidityFloor,
    active_catalyst_tickers,
    check_liquidity,
    compute_ticker_context,
)
from catalyst_radar.premarket import LiveQuote, evaluate_gap_guard
from catalyst_radar.prices import PriceBar
from catalyst_radar.setups import build_action_board, detect_offering_headline, infer_sector
from catalyst_radar.sources import load_tiers
from catalyst_radar.storage import Article, ExtractionRecord, Store
from catalyst_radar.triage import should_skip_before_llm


def _seed_bars(
    store: Store,
    ticker: str,
    *,
    start_price: float = 50.0,
    daily_step: float = 0.25,
    volume: float = 1_000_000.0,
    swing_pct: float = 0.015,
    n_days: int = 60,
):
    day = date(2026, 9, 1)
    bars = []
    for i in range(n_days):
        while day.weekday() >= 5:
            day += timedelta(days=1)
        close = max(0.5, start_price + i * daily_step)
        bars.append(
            PriceBar(
                date=day.isoformat(),
                open=close * (1.0 - swing_pct * 0.25),
                high=close * (1.0 + swing_pct),
                low=close * (1.0 - swing_pct),
                close=close,
                volume=volume,
            )
        )
        day += timedelta(days=1)
    store.upsert_prices(ticker, bars)


class _CountingStubExtractor:
    name = "stub:triage"

    def __init__(self, reply_text: str):
        self.calls = 0
        self.reply_text = reply_text

    def extract(self, prompt: str, system: str = "") -> ProviderResult:
        self.calls += 1
        return ProviderResult(ok=True, text=self.reply_text, prompt_tokens=10, output_tokens=10)


def test_pre_llm_triage_skips_seo_noise_but_preserves_high_signal_overrides(tmp_path):
    settings = load_settings()
    tiers = load_tiers(settings.root / "config" / "source_tiers.txt")

    skip1, reason1 = should_skip_before_llm("3 AI Stocks to Buy Before 2027", "The Motley Fool", tiers)
    assert skip1 is True and "listicle" in (reason1 or "")

    skip2, reason2 = should_skip_before_llm("Why Apple Stock Fell 3% Today", "Benzinga", tiers)
    assert skip2 is True and "recap" in (reason2 or "")

    skip3, _ = should_skip_before_llm("Acme Corp Q3 2026 Earnings Call Transcript", "Reuters", tiers)
    assert skip3 is True

    # Low-tier SEO domain with generic opinion -> skipped
    skip4, reason4 = should_skip_before_llm("Is Nvidia Stock Overvalued Here?", "Simply Wall St", tiers)
    assert skip4 is True and "low_tier_domain" in (reason4 or "")

    # High-materiality FDA override MUST NOT be skipped even from Benzinga
    skip5, _ = should_skip_before_llm(
        "BioTechX Receives FDA Approval for Pivotal Phase 3 Oncology Therapy", "Benzinga", tiers
    )
    assert skip5 is False

    # End-to-end inside extract_news(pre_triage=True): 0 LLM calls for noise, 1 for real catalyst
    now_iso = datetime.now(timezone.utc).isoformat(timespec="seconds")
    with Store(tmp_path / "triage.sqlite") as store:
        run_id = store.start_run()
        store.insert_article(
            Article(
                title="3 Best Growth Stocks to Buy Right Now",
                url="https://example.com/1",
                domain="The Motley Fool",
                source="google_news",
                published_at=now_iso,
            ),
            run_id,
        )
        store.insert_article(
            Article(
                title="Apple raises full-year revenue guidance after record quarter",
                url="https://example.com/2",
                domain="Reuters",
                source="google_news",
                published_at=now_iso,
            ),
            run_id,
        )
        store.conn.commit()

        stub = _CountingStubExtractor(
            json.dumps(
                {
                    "relevant": True,
                    "ticker": "AAPL",
                    "company": "Apple",
                    "event_type": "guidance",
                    "direction": "positive",
                    "confidence": 0.92,
                    "quoted_sentence": "Apple raises full-year revenue guidance after record quarter",
                    "summary": "Apple raised full-year revenue guidance.",
                }
            )
        )
        stats = extract_news(settings, store, stub, pre_triage=True, max_workers=1)
        assert stats.triaged_noise == 1
        assert stats.requests == 1
        assert stats.usable == 1
        assert stub.calls == 1

        # Incremental rerun costs 0 requests because triaged_noise row is stored
        stats2 = extract_news(settings, store, stub, pre_triage=True, max_workers=1)
        assert stats2.attempted == 0
        assert stub.calls == 1


def test_sec_firehose_parser_resolves_ciks_and_deduplicates():
    tmap = TickerMap(
        {
            "RKLB": {"cik": 1819994, "title": "Rocket Lab USA, Inc."},
            "HIMS": {"cik": 1773751, "title": "Hims & Hers Health, Inc."},
        }
    )
    assert tmap.lookup_cik("0001819994") == ("RKLB", "Rocket Lab USA, Inc.")

    payload = {
        "hits": {
            "hits": [
                {
                    "_id": "0001819994-26-000111:rklb-20261209.htm",
                    "_source": {
                        "adsh": "0001819994-26-000111",
                        "ciks": ["0001819994"],
                        "form": "8-K",
                        "file_date": "2026-12-09",
                        "items": ["1.01", "9.01"],
                    },
                },
                {
                    # Unknown private CIK -> ignored cleanly
                    "_id": "0009999999-26-000001:priv.htm",
                    "_source": {
                        "adsh": "0009999999-26-000001",
                        "ciks": ["0009999999"],
                        "form": "8-K",
                        "file_date": "2026-12-09",
                        "items": ["2.02"],
                    },
                },
                {
                    "_id": "0001773751-26-000222:form4.xml",
                    "_source": {
                        "adsh": "0001773751-26-000222",
                        "ciks": ["0001773751"],
                        "form": "4",
                        "file_date": "2026-12-09",
                    },
                },
            ]
        }
    }
    hits = parse_efts_hits(payload, tmap)
    assert len(hits) == 2
    assert hits[0].ticker == "RKLB"
    assert hits[0].items == ["1.01", "9.01"]
    assert "rklb-20261209.htm" in hits[0].source_url
    assert hits[1].ticker == "HIMS"
    assert hits[1].primary_document == "form4.xml"


def test_wire_rss_parser_extracts_exchange_tickers():
    tmap = TickerMap({"BIOX": {"cik": 10001, "title": "BioX Therapeutics"}})
    xml = """<?xml version="1.0" encoding="UTF-8"?>
    <rss version="2.0"><channel>
      <item>
        <title>BioX Therapeutics Announces FDA Approval of Pivotal Oncology Drug</title>
        <link>https://www.globenewswire.com/news-release/biox-fda</link>
        <description>BioX Therapeutics, Inc. (NASDAQ: BIOX) today announced FDA approval.</description>
        <pubDate>Wed, 09 Dec 2026 12:00:00 GMT</pubDate>
      </item>
    </channel></rss>"""
    items = parse_wire_feed(xml, publisher="GlobeNewswire", source_name="globenewswire_clinical", ticker_map=tmap)
    assert len(items) == 1
    assert items[0]["tickers"] == ["BIOX"]
    assert items[0]["title"].startswith("[BIOX] ")
    assert extract_exchange_tickers("Covered on (NYSE: RKLB) and (NASDAQ: BIOX)") == ["RKLB", "BIOX"]


def test_small_cap_liquidity_offering_veto_high_vol_and_sector_warnings(tmp_path):
    now_iso = datetime.now(timezone.utc).isoformat(timespec="seconds")

    # ATR-relative gap guard check: high-ATR (9%) biotech tolerates -3% noise, blocks -6.5%
    state_ok, _ = evaluate_gap_guard(-0.03, direction="positive", atr_pct=0.09)
    assert state_ok == "normal"
    state_bad, _ = evaluate_gap_guard(-0.065, direction="positive", atr_pct=0.09)
    assert state_bad == "sell_the_news"
    # Large-cap (2% ATR) still blocks at -3.0%
    state_lc, _ = evaluate_gap_guard(-0.03, direction="positive", atr_pct=0.02)
    assert state_lc == "sell_the_news"

    assert detect_offering_headline("BioDilute Announces Proposed Public Offering of Common Stock") is True
    assert infer_sector("Rocket Lab USA") == "Defense / Aerospace"

    with Store(tmp_path / "p4a.sqlite") as store:
        _seed_bars(store, "SPY", start_price=500.0, daily_step=0.5, volume=50_000_000.0, swing_pct=0.006)
        # 1. Penny stock ($1.50) -> must be filtered out by $3 liquidity floor
        _seed_bars(store, "PENNY", start_price=1.2, daily_step=0.005, volume=2_000_000.0, swing_pct=0.02)
        # 2. High-volatility biotech ($12, ATR > 10%, liquid $12M/day) -> actionable with 0.5x size
        _seed_bars(store, "BIOA", start_price=10.0, daily_step=0.08, volume=1_200_000.0, swing_pct=0.065)
        # 3. Second biotech -> triggers sector concentration warning
        _seed_bars(store, "BIOB", start_price=25.0, daily_step=0.15, volume=800_000.0, swing_pct=0.02)
        # 4. Direct offering headline -> hard routed to avoid
        _seed_bars(store, "OFFR", start_price=18.0, daily_step=0.1, volume=500_000.0, swing_pct=0.02)

        run_id = store.start_run()
        cases = [
            ("PENNY", "Penny Pharma", "Penny Pharma receives FDA approval for new therapy", "positive", "regulatory"),
            ("BIOA", "BioA Therapeutics", "BioA Therapeutics receives FDA approval for Phase 3 oncology drug", "positive", "regulatory"),
            ("BIOB", "BioB Biosciences", "BioB Biosciences Phase 3 pivotal trial met primary endpoint", "positive", "regulatory"),
            ("OFFR", "OfferCo Therapeutics", "OfferCo Therapeutics announces $75 million public offering of common stock", "positive", "financing"),
        ]
        for idx, (sym, comp, title, direction, etype) in enumerate(cases):
            art_id, _ = store.insert_article(
                Article(
                    title=title,
                    url=f"https://example.com/{idx}",
                    domain="GlobeNewswire",
                    source="globenewswire_clinical",
                    published_at=now_iso,
                ),
                run_id,
            )
            store.insert_extraction(
                ExtractionRecord(
                    source_kind="news",
                    source_id=art_id,
                    extractor="gemini:test",
                    relevant=True,
                    ticker=sym,
                    company=comp,
                    event_type=etype,
                    direction=direction,
                    confidence=0.95,
                    quoted_sentence=title,
                    summary=title,
                    guard_status="pass",
                )
            )
        store.conn.commit()

        active = active_catalyst_tickers(store, since_days=3, extra_tickers=["RKLB"])
        assert {"SPY", "BIOA", "BIOB", "OFFR", "PENNY", "RKLB"}.issubset(set(active))

        board = build_action_board(
            store,
            since_days=3,
            liquidity_floor=LiquidityFloor(min_price=3.0, min_avg_dollar_vol=2_000_000.0, min_market_cap=150_000_000.0),
            my_watchlist={"BIOA"},
        )

    long_map = {s["ticker"]: s for s in board["actionable_long"]}
    avoid_tickers = {s["ticker"] for s in board["avoid"]}
    noise_tickers = {s["ticker"] for s in board["filtered_noise"]}

    assert "PENNY" in noise_tickers
    assert "OFFR" in avoid_tickers and "OFFR" not in long_map
    assert "BIOA" in long_map and "BIOB" in long_map
    assert long_map["BIOA"]["in_my_watchlist"] is True
    assert long_map["BIOA"]["size_multiplier"] == pytest.approx(0.5)
    assert long_map["BIOA"]["signal_source"] == "wire"
    assert long_map["BIOA"]["cap_tier"] == "discovery"
    assert any(w["sector"] == "Biotech / Healthcare" and w["count"] == 2 for w in board["sector_warnings"])


def test_stage2_deep_brief_parses_and_caches(tmp_path):
    raw = """```json
    {
      "why_now": "FDA approval unlocks commercial launch with clean balance sheet.",
      "main_risk": "High 12% daily ATR requires 0.5x sizing to absorb open swings.",
      "open_confirmation": "Hold above VWAP on >1.5x opening volume.",
      "catalyst_quality": "A"
    }
    ```"""
    parsed = parse_brief_json(raw)
    assert parsed is not None
    assert parsed["catalyst_quality"] == "A"

    board = {
        "regime": {"stance": "risk_on", "stance_label": "Risk-On"},
        "actionable_long": [
            {
                "ticker": "BIOA",
                "company": "BioA Therapeutics",
                "bucket": "actionable_long",
                "cap_tier": "discovery",
                "sector": "Biotech / Healthcare",
                "archetype": "Regulatory / Clinical Catalyst",
                "materiality": "high",
                "conviction": 88,
                "lead_headline": "BioA receives FDA approval",
                "latest_published_at": "2026-12-09T12:00:00+00:00",
                "story_count": 1,
                "supporting": [{"publisher": "GlobeNewswire", "headline": "BioA receives FDA approval", "summary": "Approved."}],
            }
        ],
        "avoid": [],
    }
    stub = _CountingStubExtractor(raw)
    enrich_board_with_briefs(board, extractor=stub, model="gemini-3.8-flash", cache_dir=tmp_path)
    assert stub.calls == 1
    assert board["actionable_long"][0]["deep_brief"]["catalyst_quality"] == "A"
    assert board["brief_stats"]["generated"] == 1

    # Second run hits disk cache -> 0 new LLM calls!
    board["actionable_long"][0]["deep_brief"] = None
    enrich_board_with_briefs(board, extractor=stub, model="gemini-3.8-flash", cache_dir=tmp_path)
    assert stub.calls == 1
    assert board["brief_stats"]["cached"] == 1
    assert board["actionable_long"][0]["deep_brief"]["why_now"].startswith("FDA approval")


def test_my_watchlist_loader_and_cap_tier_index(tmp_path):
    wl = tmp_path / "my_watchlist.txt"
    wl.write_text("# comment\nPLTR\tPalantir\nRKLB\n", encoding="utf-8")
    entries = load_my_watchlist(wl)
    assert [(e.ticker, e.name) for e in entries] == [("PLTR", "Palantir"), ("RKLB", "RKLB")]

    idx = {"sp100": {"AAPL"}, "sp400": {"RKLB"}, "sp900": {"AAPL", "RKLB", "PLTR"}}
    assert cap_tier_for("AAPL", idx) == "mega"
    assert cap_tier_for("RKLB", idx) == "mid"
    assert cap_tier_for("PLTR", idx) == "large"
    assert cap_tier_for("BIOX", idx, market_cap_usd=400_000_000) == "small"
    assert cap_tier_for("BIOX", idx) == "discovery"


def test_wire_ticker_candidate_injection_and_wire_first_ordering(tmp_path):
    settings = load_settings()
    now_iso = datetime.now(timezone.utc).isoformat(timespec="seconds")
    earlier_iso = (datetime.now(timezone.utc) - timedelta(hours=2)).isoformat(timespec="seconds")

    class _CapturePromptExtractor:
        name = "stub:wire_inject"

        def __init__(self):
            self.prompts: list[str] = []

        def extract(self, prompt: str, system: str = "") -> ProviderResult:
            self.prompts.append(prompt)
            return ProviderResult(
                ok=True,
                text=json.dumps(
                    {
                        "relevant": True,
                        "ticker": "BIOX",
                        "company": "BioX Therapeutics",
                        "event_type": "regulatory",
                        "direction": "positive",
                        "confidence": 0.95,
                        "quoted_sentence": "[BIOX] BioX Receives FDA Approval",
                        "summary": "BioX received FDA approval.",
                    }
                ),
            )

    with Store(tmp_path / "wire_inj.sqlite") as store:
        run_id = store.start_run()
        # Newer regular Google News headline vs slightly older primary wire release
        store.insert_article(
            Article(
                title="Apple opens retail store in Europe",
                url="https://example.com/gn1",
                domain="Reuters",
                source="google_news",
                published_at=now_iso,
                collection="daily",
            ),
            run_id,
        )
        store.insert_article(
            Article(
                title="[BIOX] BioX Receives FDA Approval",
                url="https://example.com/wire1",
                domain="GlobeNewswire",
                source="globenewswire_clinical",
                published_at=earlier_iso,
                collection="wire",
            ),
            run_id,
        )
        store.conn.commit()

        stub = _CapturePromptExtractor()
        stats = extract_news(
            settings,
            store,
            stub,
            limit=1,
            max_workers=1,
            extra_tickers={"BIOX"},
            ticker_titles={"BIOX": "BioX Therapeutics"},
        )
        assert stats.usable == 1
        assert len(stub.prompts) == 1
        # Wire headline was processed FIRST despite earlier timestamp, and BIOX was injected as candidate!
        assert "[BIOX]" in stub.prompts[0]
        assert "BIOX" in stub.prompts[0] and "BioX Therapeutics" in stub.prompts[0]


def test_afterhours_quote_uses_regular_close_not_stale_chart_prev_close():
    from catalyst_radar.premarket import parse_live_quote

    # Exact LUMN bug regression: 2-day chartPreviousClose was $3.77, regular close $4.66, afterhours $4.64.
    payload = {
        "chart": {
            "result": [
                {
                    "meta": {
                        "chartPreviousClose": 3.77,
                        "previousClose": 4.27,
                        "regularMarketPrice": 4.66,
                        "currentTradingPeriod": {
                            "pre": {"start": 1000, "end": 2000},
                            "regular": {"start": 2001, "end": 3000},
                            "post": {"start": 3001, "end": 4000},
                        },
                    },
                    "timestamp": [3100, 3200],
                    "indicators": {"quote": [{"close": [4.65, 4.64], "volume": [5000, 8000]}]},
                }
            ]
        }
    }
    q = parse_live_quote("LUMN", payload, now_ts=3500)
    assert q is not None
    assert q.session_state == "afterhours"
    assert q.prev_close == pytest.approx(4.66)
    assert q.gap_pct == pytest.approx(-0.0043, abs=0.0005)
    state, _ = evaluate_gap_guard(q.gap_pct, direction="positive", atr_pct=0.071)
    assert state == "normal"

    # Premarket session compares against previousClose ($4.27), not stale chartPreviousClose ($3.77)
    q_pre = parse_live_quote("LUMN", payload, now_ts=1500)
    assert q_pre is not None
    assert q_pre.session_state == "premarket"
    assert q_pre.prev_close == pytest.approx(4.27)
