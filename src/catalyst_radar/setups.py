"""Ticker-level catalyst clustering and daily Action Board setup engine.

Turns a flat stream of headline extractions into an actionable pre-market /
daily decision board with four explicit buckets:

1. `actionable_long` — 0 to 5 highest-conviction positive catalysts confirmed
   by source quality, materiality, and OHLCV market structure, each paired
   with rules-based entry, 1.5x ATR stop, and 2:1 R:R reference levels.
2. `watchlist` — positive catalysts missing confirmation (e.g., downtrend,
   distant timeline, single low-tier outlet, or mixed headlines), with an
   explicit reason telling the reader what would promote them.
3. `avoid` — negative catalysts (regulatory probes, guidance cuts, delivery
   misses, litigation) clustered per ticker to prevent buying falling knives.
4. `filtered_noise` — retrospective price-move recaps ("shares fell 3%"),
   routine ex-dividend notices, and non-directional chatter removed from the
   main decision buckets.
"""
from __future__ import annotations

import json
import re
from collections import defaultdict
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime, timedelta

from .config import (
    cap_tier_for,
    load_cap_tier_index,
    load_my_watchlist,
    load_settings,
    load_universe,
)
from .ingest.edgar_signals import (
    InsiderClusterSummary,
    recent_sec_signals,
    summarize_insider_clusters,
)
from .market import (
    LiquidityFloor,
    MarketRegime,
    TickerContext,
    check_liquidity,
    compute_market_regime,
    ticker_context_from_store,
)
from .premarket import LiveQuote, evaluate_gap_guard, fetch_live_quotes
from .score import EventFeatures, severity_for
from .sources import load_tiers, source_weight
from .storage import Store

MAX_ACTIONABLE_LONGS = 5

# ---------------------------------------------------- deterministic text filters

_RECAP_PATTERNS = (
    re.compile(
        r"\b(shares|stock)\s+(fell|dropped|slid|slipped|tumbled|plunged|sank|retreated|pulled\s+back|"
        r"jumped|surged|soared|rallied|rose|gained|climbed|dipped|edged)\b",
        re.I,
    ),
    re.compile(r"\bwhy\s+.{1,45}\s+(stock|shares)\s+(is|are|jumped|fell|rose|dropped|moved|surged|slipped)\b", re.I),
    re.compile(r"\bstock\s+is\s+(up|down)\s+\d", re.I),
    re.compile(r"\bshares\s+(up|down)\s+\d", re.I),
    re.compile(r"\b(earnings|conference)\s+call\s+transcript\b", re.I),
    re.compile(r"\btrade[sd]?\s+ex-?dividend\b", re.I),
    re.compile(r"\bwill\s+trade\s+ex-?dividend\b", re.I),
    re.compile(r"\bex-?dividend\s+date\b", re.I),
)

_DISTANT_RUMOR_PATTERNS = (
    re.compile(r"\b(202[7-9]|203\d)\s+(release|launch|target|roadmap|model|speaker|vehicle)\b", re.I),
    re.compile(r"\b(launch|release|debut|unveil|ship|targeting)\b.{0,50}\b(202[7-9]|203\d)\b", re.I),
    re.compile(r"\b(weighs|weighing|considering\s+a\s+potential|reportedly\s+eyeing|mulls|exploring\s+a\s+possible)\b", re.I),
    re.compile(r"\bleaked\s+report\b", re.I),
)

_ANALYST_OPINION_PATTERNS = (
    re.compile(r"\b(expressed\s+a\s+favorable\s+view|reiterated|price\s+target|calling\s+it\s+worth|analyst\s+says|wall\s+street\s+bullish)\b", re.I),
)

_LOW_MATERIALITY_PATTERNS = (
    re.compile(r"\b(conducting\s+tests|testing|pilot\s+program|trial\s+in\s+[a-z]+,\s+[a-z]+)\b", re.I),
    re.compile(r"\b(funding\s+round|invested\s+\$\d+\s*million|led\s+a\s+\$\d+\s*million|become\s+a\s+shareholder\s+in)\b", re.I),
    re.compile(r"\b(announced\s+a\s+dividend\s+of|quarterly\s+dividend\s+of)\b", re.I),
)

_HIGH_MATERIALITY_PATTERNS = (
    re.compile(r"\b(phase\s*3|fda\s+approv|breakthrough\s+therapy|pivotal\s+trial)\b", re.I),
    re.compile(r"\b(raised?\s+(its\s+)?(\d{4}\s+)?(full[- ]year\s+)?guidance|beats?\s+earnings|earnings\s+beat|blowout)\b", re.I),
    re.compile(r"\b(acquiring|agrees\s+to\s+(acquire|buy)|acquisition\s+of)\b.*\$\d+(\.\d+)?\s*billion\b", re.I),
    re.compile(r"\b(consent\s+order|indictment|doj\s+probe|sec\s+investigation|delay\s+in\s+filing|10-[qk]\s+delay|restatement)\b", re.I),
    re.compile(r"\b(cuts?\s+(its\s+)?guidance|revenue\s+down\s+\d+%|delivery\s+(miss|low|slump)|fewest\s+.+\s+deliveries)\b", re.I),
    re.compile(r"\b(billion\s+(contract|deal|order|buyback)|agreement\s+to\s+deliver\s+\d+\s+.*aircraft)\b", re.I),
)

# Direct share-offering / dilution headlines (small-cap & biotech trap guard).
_OFFERING_PATTERNS = (
    re.compile(r"\b(announces?|prices?|launches?|commences?|closes?)\s+.{0,40}\b(public\s+offering|registered\s+direct|secondary\s+offering|underwritten\s+offering|at-the-market\s+offering|atm\s+offering)\b", re.I),
    re.compile(r"\b(pricing\s+of\s+\$[\d.,]+\s*(million|m|billion|b)?\s*(public|registered\s+direct|common\s+stock|secondary)\s+offering)\b", re.I),
    re.compile(r"\b(proposed\s+public\s+offering\s+of\s+common\s+stock|files?\s+(for\s+)?(an?\s+)?s-3\s+shelf|424b5\s+prospectus)\b", re.I),
)

# High-alpha small-cap/biotech primary catalyst boosters.
_FDA_CLINICAL_BOOST_RE = re.compile(
    r"\b(fda\s+(approv|clear|grant)|breakthrough\s+therapy|phase\s*3\s+.{0,40}(met|positive|primary\s+endpoint|succeed)|pivotal\s+trial\s+.{0,30}(met|positive))\b",
    re.I,
)
_MAJOR_CONTRACT_BOOST_RE = re.compile(
    r"\b(awarded\s+\$[\d.,]+\s*(million|billion|m|b)|contract\s+(worth|valued\s+at)\s+\$[\d.,]+\s*(million|billion|m|b)|dod\s+contract|pentagon\s+contract|nasa\s+contract|multi-year\s+contract)\b",
    re.I,
)

# Lightweight sector/theme classifier for Action Board concentration checks.
_SECTOR_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("Biotech / Healthcare", re.compile(r"\b(therapeutics|biotech|pharma|pharmaceutical|biosciences|oncology|medical|health|clinical|fda|phase\s*[123]|drug|lilly|pfizer|merck|abbvie|amgen|gilead|moderna|hims)\b", re.I)),
    ("Semiconductors / AI", re.compile(r"\b(semiconductor|chip|chips|gpu|nvidia|amd|intel|broadcom|qualcomm|micron|tsmc|arm\s+holdings|ai\s+infrastructure|data\s+center)\b", re.I)),
    ("Defense / Aerospace", re.compile(r"\b(aerospace|defense|rocket|space|boeing|lockheed|raytheon|rtx|northrop|general\s+dynamics|missile|pentagon|dod|nasa)\b", re.I)),
    ("Energy", re.compile(r"\b(oil|gas|energy|petroleum|exxon|chevron|conocophillips|solar|nuclear|uranium|pipeline|refining)\b", re.I)),
    ("Financials", re.compile(r"\b(bank|bancorp|financial|capital|insurance|jpmorgan|goldman|morgan\s+stanley|citigroup|wells\s+fargo|visa|mastercard|american\s+express|blackrock|berkshire)\b", re.I)),
    ("Software / Cloud", re.compile(r"\b(software|cloud|saas|cybersecurity|microsoft|oracle|salesforce|palantir|servicenow|adobe|snowflake|crowdstrike|datadog|meta|alphabet|google|apple)\b", re.I)),
    ("Consumer / Retail", re.compile(r"\b(retail|consumer|restaurant|apparel|walmart|costco|target|amazon|home\s+depot|nike|starbucks|mcdonald|coca-cola|pepsi|procter|disney|netflix)\b", re.I)),
    ("Industrials / Transport", re.compile(r"\b(industrial|logistics|freight|fedex|ups|caterpillar|deere|union\s+pacific|honeywell|ge\s+aerospace|3m|manufacturing)\b", re.I)),
    ("Telecom / Utilities", re.compile(r"\b(telecom|wireless|verizon|at&t|t-mobile|comcast|utility|utilities|electric|power\s+grid)\b", re.I)),
)


def detect_offering_headline(title: str, summary: str = "") -> bool:
    """True when a headline/summary directly announces a dilutive stock offering."""
    blob = f"{title or ''} {summary or ''}"
    return any(pat.search(blob) for pat in _OFFERING_PATTERNS)


def infer_sector(company: str, title: str = "", summary: str = "") -> str:
    """Lightweight deterministic sector/theme tag for concentration alerts."""
    blob = f"{company or ''} {title or ''} {summary or ''}"
    for label, pattern in _SECTOR_PATTERNS:
        if pattern.search(blob):
            return label
    return "Other"

ARCHETYPE_LABELS = {
    "earnings": "Earnings / Guidance Catalyst",
    "guidance": "Guidance Revision",
    "mna": "M&A / Strategic Deal",
    "regulatory": "Regulatory / Clinical Catalyst",
    "litigation": "Legal / Enforcement Catalyst",
    "product": "Product / Commercial Catalyst",
    "management": "Leadership / Governance Shift",
    "financing": "Capital / Financing Catalyst",
    "insider_cluster": "Form 4 Insider Cluster Buy",
    "activist_13d": "Schedule 13D Activist Stake",
    "macro": "Macro Catalyst",
    "other": "Corporate Catalyst",
}


def detect_recap(title: str, summary: str = "", explicit_flag: bool = False) -> bool:
    """True when the item merely recaps a prior price move or ex-dividend date."""
    if explicit_flag:
        return True
    blob = f"{title or ''} {summary or ''}"
    return any(pat.search(blob) for pat in _RECAP_PATTERNS)


def detect_distant_rumor(title: str, summary: str = "", explicit_horizon: str | None = None) -> bool:
    """True when the item is multi-year roadmap speculation or vague 'weighs/considering'."""
    if explicit_horizon == "distant_rumor":
        return True
    blob = f"{title or ''} {summary or ''}"
    return any(pat.search(blob) for pat in _DISTANT_RUMOR_PATTERNS)


def detect_analyst_chatter(title: str, summary: str = "") -> bool:
    blob = f"{title or ''} {summary or ''}"
    return any(pat.search(blob) for pat in _ANALYST_OPINION_PATTERNS)


def infer_materiality(
    event_type: str | None,
    title: str,
    summary: str = "",
    explicit: str | None = None,
) -> str:
    """Classify materiality into high | medium | low, respecting model output when present."""
    blob = f"{title or ''} {summary or ''}"
    if any(pat.search(blob) for pat in _HIGH_MATERIALITY_PATTERNS):
        return "high"
    if any(pat.search(blob) for pat in _LOW_MATERIALITY_PATTERNS):
        return "low"
    if explicit in ("high", "medium", "low"):
        return explicit
    etype = (event_type or "other").lower()
    if etype in ("earnings", "guidance", "regulatory", "litigation"):
        return "high"
    if etype in ("mna", "management", "financing"):
        return "medium"
    return "medium"


@dataclass
class SupportingItem:
    published_at: str | None
    headline: str
    summary: str
    publisher: str | None
    url: str | None
    direction: str
    event_type: str
    confidence: float
    source_weight: float
    is_recap: bool = False


@dataclass
class TradePlan:
    setup_type: str
    horizon: str
    entry_trigger: str
    stop_level: float | None
    stop_pct: float | None
    stop_label: str
    target_level: float | None
    target_pct: float | None
    target_label: str
    rr_ratio: str = "2.0:1"

    def as_dict(self) -> dict:
        return asdict(self)


@dataclass
class TickerSetup:
    ticker: str
    company: str
    bucket: str                        # actionable_long | watchlist | avoid | filtered_noise
    conviction: int                    # 0..100
    net_direction: str                 # positive | negative | mixed | neutral
    event_type: str
    archetype: str
    materiality: str                   # high | medium | low
    lead_summary: str
    lead_headline: str
    lead_publisher: str | None
    lead_url: str | None
    latest_published_at: str | None
    story_count: int
    outlet_count: int
    max_confidence: float
    best_source_weight: float
    priority_score: float
    has_sec_filing: bool = False
    has_insider_cluster: bool = False
    has_activist_13d: bool = False
    has_dilution_risk: bool = False
    is_recap_only: bool = False
    is_distant_rumor: bool = False
    cap_tier: str = "mega"             # mega | large | mid | small | discovery
    sector: str = "Other"
    signal_source: str = "news"        # news | 8k_ex99 | form4_cluster | activist_13d | wire
    in_my_watchlist: bool = False
    size_multiplier: float = 1.0       # 0.5 when Defensive SPY regime or high-ATR (>10%) biotech/small-cap
    action_verdict: dict | None = None  # Plain-English verdict: {code, label, summary}
    why_now: list[str] = field(default_factory=list)
    missing_confirmations: list[str] = field(default_factory=list)
    risk_flags: list[str] = field(default_factory=list)
    market: dict | None = None
    live_quote: dict | None = None
    insider_cluster: dict | None = None
    trade_plan: dict | None = None
    deep_brief: dict | None = None
    supporting: list[dict] = field(default_factory=list)

    def as_dict(self) -> dict:
        return asdict(self)


def _primary_news_extractor(store: Store) -> str | None:
    """The busiest news extractor (avoids mixing Extractor B ablation rows into the board)."""
    row = store.conn.execute(
        "SELECT extractor FROM extractions WHERE source_kind = 'news'"
        " GROUP BY extractor ORDER BY COUNT(*) DESC, extractor LIMIT 1"
    ).fetchone()
    return row["extractor"] if row else None


def _fetch_window_extractions(
    store: Store,
    since_days: int | None,
    extractor: str | None = None,
    as_of_date: str | None = None,
) -> list:
    """All passing news extractions in the active window, with optional metadata columns."""
    cols = {
        row["name"] for row in store.conn.execute("PRAGMA table_info(extractions)")
    }
    extra_select = ""
    extra_select += ", e.is_recap" if "is_recap" in cols else ", 0 AS is_recap"
    extra_select += ", e.materiality" if "materiality" in cols else ", NULL AS materiality"
    extra_select += ", e.surprise" if "surprise" in cols else ", NULL AS surprise"
    extra_select += ", e.time_horizon" if "time_horizon" in cols else ", NULL AS time_horizon"

    chosen_extractor = extractor or _primary_news_extractor(store)

    sql = (
        "SELECT e.source_id AS source_id, e.ticker, e.company, e.event_type, e.direction,"
        " e.confidence, e.quoted_sentence, e.summary, e.extractor,"
        " a.title, a.url, a.domain, a.published_at, a.first_seen_at"
        f"{extra_select}"
        " FROM extractions e"
        " JOIN articles a ON a.id = e.source_id AND e.source_kind = 'news'"
        " WHERE e.relevant = 1 AND e.guard_status = 'pass' AND e.ticker IS NOT NULL"
    )
    params: list = []
    if chosen_extractor:
        sql += " AND e.extractor = ?"
        params.append(chosen_extractor)
    if as_of_date:
        end_dt = datetime.strptime(as_of_date, "%Y-%m-%d").replace(tzinfo=UTC)
        end_iso = f"{as_of_date}T23:59:59+00:00"
        sql += " AND COALESCE(a.published_at, a.first_seen_at) <= ?"
        params.append(end_iso)
        if since_days:
            cutoff = (end_dt - timedelta(days=int(since_days))).isoformat()
            sql += " AND COALESCE(a.published_at, a.first_seen_at) >= ?"
            params.append(cutoff)
    elif since_days:
        cutoff = (datetime.now(UTC) - timedelta(days=int(since_days))).isoformat()
        sql += " AND COALESCE(a.published_at, a.first_seen_at) >= ?"
        params.append(cutoff)
    sql += " ORDER BY COALESCE(a.published_at, a.first_seen_at) DESC"
    return store.conn.execute(sql, params).fetchall()


def _fetch_window_filing_extractions(
    store: Store,
    since_days: int | None,
    as_of_date: str | None = None,
) -> list:
    """Passing LLM extractions of SEC 8-K filings (including Exhibit 99.1) in the window."""
    cols = {
        row["name"] for row in store.conn.execute("PRAGMA table_info(extractions)")
    }
    extra_select = ""
    extra_select += ", e.materiality" if "materiality" in cols else ", NULL AS materiality"
    extra_select += ", e.surprise" if "surprise" in cols else ", NULL AS surprise"
    extra_select += ", e.time_horizon" if "time_horizon" in cols else ", NULL AS time_horizon"

    sql = (
        "SELECT e.source_id AS source_id, e.ticker, e.company, e.event_type, e.direction,"
        " e.confidence, e.quoted_sentence, e.summary, e.extractor,"
        " f.form, f.items, f.filing_date, f.source_url"
        f"{extra_select}"
        " FROM extractions e"
        " JOIN filings f ON f.id = e.source_id AND e.source_kind = 'filing'"
        " WHERE e.relevant = 1 AND e.guard_status = 'pass' AND e.ticker IS NOT NULL"
    )
    params: list = []
    if as_of_date:
        end_dt = datetime.strptime(as_of_date, "%Y-%m-%d").replace(tzinfo=UTC)
        sql += " AND f.filing_date <= ?"
        params.append(as_of_date)
        if since_days:
            cutoff = (end_dt - timedelta(days=int(since_days))).date().isoformat()
            sql += " AND f.filing_date >= ?"
            params.append(cutoff)
    elif since_days:
        cutoff = (datetime.now(UTC) - timedelta(days=int(since_days))).date().isoformat()
        sql += " AND f.filing_date >= ?"
        params.append(cutoff)
    sql += " ORDER BY f.filing_date DESC, e.id DESC"
    return store.conn.execute(sql, params).fetchall()


def _recent_material_filing_tickers(
    store: Store, since_days: int | None, as_of_date: str | None = None
) -> set[str]:
    sql = (
        "SELECT DISTINCT ticker FROM filings"
        " WHERE ticker IS NOT NULL"
        " AND event_type IN ('earnings', 'guidance', 'mna', 'management', 'regulatory')"
    )
    params: list = []
    if as_of_date:
        end_dt = datetime.strptime(as_of_date, "%Y-%m-%d").replace(tzinfo=UTC)
        sql += " AND filing_date <= ?"
        params.append(as_of_date)
        if since_days:
            cutoff = (end_dt - timedelta(days=int(since_days))).date().isoformat()
            sql += " AND filing_date >= ?"
            params.append(cutoff)
    elif since_days:
        cutoff = (datetime.now(UTC) - timedelta(days=int(since_days))).date().isoformat()
        sql += " AND filing_date >= ?"
        params.append(cutoff)
    return {row["ticker"] for row in store.conn.execute(sql, params).fetchall()}


def _build_trade_plan(
    event_type: str,
    archetype: str,
    ctx: TickerContext | None,
    *,
    live_quote: LiveQuote | None = None,
    gap_state: str = "normal",
) -> TradePlan:
    """Rules-based execution checklist derived from ATR, prior session levels, and live gap."""
    horizon = (
        "5–15 trading days"
        if event_type in ("insider_cluster", "activist_13d")
        else ("3–5 trading days" if event_type in ("earnings", "guidance", "mna", "regulatory") else "1–3 trading days")
    )

    ref_price = (
        live_quote.live_price
        if (live_quote and live_quote.live_price > 0)
        else (ctx.last_close if ctx else None)
    )
    if ref_price is None or ref_price <= 0:
        return TradePlan(
            setup_type=archetype,
            horizon=horizon,
            entry_trigger="Wait for live price/volume confirmation (daily bars not loaded).",
            stop_level=None,
            stop_pct=None,
            stop_label="N/A (no price history)",
            target_level=None,
            target_pct=None,
            target_label="N/A",
        )

    atr = (
        ctx.atr_14
        if (ctx and ctx.atr_14 and ctx.atr_14 > 0)
        else round(ref_price * 0.02, 2)
    )
    stop_dist = max(ref_price * 0.015, min(ref_price * 0.08, 1.5 * atr))
    stop_level = round(ref_price - stop_dist, 2)
    stop_pct = round(stop_dist / ref_price, 4)

    target_dist = 2.0 * stop_dist
    target_level = round(ref_price + target_dist, 2)
    target_pct = round(target_dist / ref_price, 4)

    ref_high = (
        ctx.last_high
        if (ctx and ctx.last_high and ctx.last_high >= ref_price)
        else ref_price
    )
    if gap_state == "gap_extended":
        entry_trigger = (
            f"Extended live gap — do NOT chase open; wait for VWAP test or pullback near ${ref_price:.2f}."
        )
    elif gap_state == "sell_the_news":
        entry_trigger = (
            f"Live sell-the-news drop — wait for full reclaim above prior close (${ctx.last_close:.2f}) on volume."
            if ctx
            else "Live sell-the-news drop — stand aside until buyers reclaim opening range."
        )
    elif ctx and ctx.extension_state == "overextended":
        entry_trigger = (
            f"Do not chase open; wait for pullback/hold near VWAP or prior close (${ctx.last_close:.2f})."
        )
    elif ctx and ctx.trend_state == "uptrend":
        entry_trigger = (
            f"Enter on hold above prior high (${ref_high:.2f}) or 15m Opening Range High with RVOL >= 1.5x."
        )
    else:
        sma_ref = f" / 20-SMA (${ctx.sma_20:.2f})" if (ctx and ctx.sma_20) else ""
        entry_trigger = (
            f"Enter on confirmed reclaim above prior high (${ref_high:.2f}){sma_ref} with RVOL >= 1.5x."
        )

    return TradePlan(
        setup_type=archetype,
        horizon=horizon,
        entry_trigger=entry_trigger,
        stop_level=stop_level,
        stop_pct=stop_pct,
        stop_label=f"Below ${stop_level:.2f} (-{stop_pct * 100:.1f}%, ~1.5x ATR)",
        target_level=target_level,
        target_pct=target_pct,
        target_label=f"${target_level:.2f} (+{target_pct * 100:.1f}%, 2:1 R:R)",
        rr_ratio="2.0:1",
    )


def _load_company_names(settings) -> dict[str, str]:
    """Load Ticker -> Company Name from cached SEC company_tickers.json + S&P snapshots."""
    names: dict[str, str] = {}
    cache_file = settings.cache_dir() / "company_tickers.json"
    if cache_file.exists():
        try:
            raw = json.loads(cache_file.read_text(encoding="utf-8"))
            for row in (raw.values() if isinstance(raw, dict) else []):
                sym = (row.get("ticker") or "").strip().upper()
                title = (row.get("title") or "").strip()
                if sym and title:
                    # Convert ALL-CAPS SEC names ("LUMEN TECHNOLOGIES, INC.") to clean Title Case.
                    names[sym] = title.title() if title.isupper() else title
        except (OSError, json.JSONDecodeError, AttributeError):
            pass
    for fname in ("universe-sp900.txt", "universe-sp400.txt", "universe.txt"):
        p = settings.root / "config" / fname
        if p.exists():
            try:
                for entry in load_universe(p):
                    names[entry.ticker.upper()] = entry.name
            except OSError:
                pass
    return names


def _build_action_verdict(
    *,
    bucket: str,
    gap_state: str,
    size_multiplier: float,
    trade_plan: dict | None,
    missing: list[str],
    risk_flags: list[str],
    has_dilution_risk: bool,
    liq_ok: bool,
    ctx: TickerContext | None,
) -> dict:
    """Translate the setup bucket and risk guards into a plain-English trader verdict."""
    if bucket == "actionable_long":
        stop_lvl = (trade_plan or {}).get("stop_level")
        tgt_lvl = (trade_plan or {}).get("target_level")
        stop_txt = f"stop below ${stop_lvl:.2f}" if stop_lvl else "tight stop"
        tgt_txt = f"target ${tgt_lvl:.2f}" if tgt_lvl else "2:1 target"
        size_txt = "Half Size (0.5×)" if size_multiplier < 1.0 else "Standard Size"
        if gap_state == "gap_extended":
            return {
                "code": "buy_pullback",
                "label": f"BUY ON PULLBACK ONLY · {size_txt}",
                "summary": (
                    f"Strong catalyst, but the stock already jumped sharply — do not chase the open. "
                    f"Wait for a dip to hold support before buying ({stop_txt}, {tgt_txt})."
                ),
            }
        entry_hint = ""
        if ctx is not None and ctx.last_close:
            entry_hint = f" if it holds near ${ctx.last_close:.2f} after the open"
        return {
            "code": "buy_candidate",
            "label": f"BUY CANDIDATE · {size_txt}",
            "summary": (
                f"Qualifies as a buy setup{entry_hint}. "
                f"Use {size_txt.lower()}, set a {stop_txt}, and aim for {tgt_txt}."
            ),
        }

    if bucket == "watchlist":
        blocker = missing[0] if missing else "Waiting for stronger price/volume confirmation."
        return {
            "code": "wait_watch",
            "label": "WAIT / WATCH — Not Ready to Buy Yet",
            "summary": f"Hold off on buying right now. What is missing: {blocker}",
        }

    if bucket == "avoid":
        if has_dilution_risk:
            return {
                "code": "avoid",
                "label": "STAY AWAY — Dilution / Share Offering",
                "summary": "Do not buy into new share supply. If you already own this stock, review your position and stop-loss.",
            }
        return {
            "code": "avoid",
            "label": "STAY AWAY — Negative Catalyst",
            "summary": "Bearish news or filing risk — avoid buying. If you already own it, review your stop-loss.",
        }

    if not liq_ok:
        reason = missing[0] if missing else "Below minimum price or volume floor."
        return {
            "code": "skip",
            "label": "SKIP — Too Small / Illiquid",
            "summary": f"Filtered out automatically for safety: {reason}",
        }
    return {
        "code": "skip",
        "label": "SKIP — Recap / Routine Noise",
        "summary": "No fresh actionable catalyst (already-priced-in move, transcript, or routine notice).",
    }


def _score_and_classify(
    ticker: str,
    company: str,
    items: list[dict],
    ctx: TickerContext | None,
    regime: MarketRegime,
    has_sec_filing: bool,
    *,
    insider: InsiderClusterSummary | None = None,
    sec_sigs: list[dict] | None = None,
    live_quote: LiveQuote | None = None,
    cap_tier: str = "mega",
    in_my_watchlist: bool = False,
    liquidity_floor: LiquidityFloor | None = None,
) -> TickerSetup:
    """Aggregate one ticker's headlines into a single scored setup."""
    # Sort items so primary (non-recap), highest-weight, highest-confidence leads.
    ranked_items = sorted(
        items,
        key=lambda it: (
            0 if not it["is_recap"] else 1,
            {"high": 0, "medium": 1, "low": 2}.get(it["materiality"], 1),
            -it["source_weight"],
            -it["confidence"],
            -(abs(it["priority"])),
        ),
    )
    primary = [it for it in ranked_items if not it["is_recap"]]
    active = primary if primary else ranked_items

    publishers = {it["publisher"] for it in items if it["publisher"]}
    outlet_count = max(1, len(publishers))
    story_count = len(items)
    max_conf = max(it["confidence"] for it in active)
    best_weight = max(it["source_weight"] for it in active)
    best_source_item = max(active, key=lambda it: (it["source_weight"], it["confidence"]))

    pos_weight = sum(
        it["source_weight"] * it["confidence"]
        for it in active
        if it["direction"] == "positive"
    )
    neg_weight = sum(
        it["source_weight"] * it["confidence"]
        for it in active
        if it["direction"] == "negative"
    )

    if pos_weight > 0 and neg_weight == 0:
        net_direction = "positive"
    elif neg_weight > 0 and pos_weight == 0:
        net_direction = "negative"
    elif pos_weight > 0 and neg_weight > 0:
        if neg_weight >= 1.5 * pos_weight:
            net_direction = "negative"
        elif pos_weight >= 2.2 * neg_weight:
            net_direction = "positive"
        else:
            net_direction = "mixed"
    else:
        net_direction = "neutral"

    # Lead headline must match the cluster's net direction when directional,
    # so a positive setup never displays a stray bearish headline as its thesis.
    aligned = [it for it in active if it["direction"] == net_direction]
    lead = aligned[0] if aligned else active[0]

    # Overall materiality = best materiality among aligned/active items.
    mat_rank = {"high": 3, "medium": 2, "low": 1}
    mat_pool = aligned if aligned else active
    best_mat = max(mat_pool, key=lambda it: mat_rank.get(it["materiality"], 2))["materiality"]
    is_recap_only = len(primary) == 0
    is_distant_rumor = all(it["is_distant_rumor"] for it in mat_pool)
    is_analyst_only = all(it["is_analyst_chatter"] for it in mat_pool)

    # Signed cluster priority (preserving the core formula spirit at cluster level).
    features = EventFeatures(
        event_type=lead["event_type"],
        direction=net_direction if net_direction in ("positive", "negative") else "neutral",
        confidence=max_conf,
        severity=severity_for(lead["event_type"]),
        source_weight=best_weight,
        outlets=outlet_count,
    )
    priority_score = round(features.priority, 2)
    archetype = ARCHETYPE_LABELS.get(lead["event_type"], "Corporate Catalyst")

    why_now: list[str] = []
    missing: list[str] = []
    risk_flags: list[str] = []

    # ---- Compute transparent 0-100 Conviction Score ----
    score = 35.0
    if best_mat == "high":
        score += 20.0
        why_now.append("High-materiality catalyst")
    elif best_mat == "medium":
        score += 8.0
    else:
        score -= 15.0
        missing.append("Low financial materiality relative to company scale")

    if best_weight >= 0.85:
        score += 12.0
        why_now.append(f"Tier-1 primary source ({best_source_item['publisher'] or 'wire'})")
    elif best_weight >= 0.65:
        score += 6.0
        why_now.append(f"Major outlet ({best_source_item['publisher'] or 'press'})")
    else:
        score -= 10.0
        missing.append("No Tier-1 wire or major outlet confirmation yet")

    if outlet_count >= 2:
        score += 6.0
        why_now.append(f"Confirmed across {outlet_count} outlets")
    if has_sec_filing:
        score += 10.0
        why_now.append("Backed by recent SEC 8-K filing")
    if max_conf >= 0.85:
        score += 6.0
    elif max_conf < 0.70:
        score -= 8.0
        missing.append("Low extraction confidence (<0.70)")

    if is_distant_rumor:
        score -= 22.0
        missing.append("Distant timeline / speculative rumor (not immediate)")
    if is_analyst_only:
        score -= 15.0
        missing.append("Analyst opinion chatter rather than company catalyst")
    if net_direction == "mixed":
        score -= 15.0
        missing.append("Conflicting positive and negative headlines")

    # Market structure contribution (if OHLCV bars exist)
    if ctx is not None:
        if ctx.trend_state == "uptrend":
            score += 14.0
            why_now.append("Constructive uptrend (above 20 & 50 SMA)")
        elif ctx.trend_state == "pullback":
            score += 8.0
            why_now.append("Healthy pullback above 50 SMA")
        elif ctx.trend_state == "rebound":
            score += 3.0
            why_now.append("Reclaiming 20 SMA")
        elif ctx.trend_state == "downtrend":
            score -= 14.0
            if ctx.sma_20:
                missing.append(f"Stock in downtrend (below 20 SMA ${ctx.sma_20:.2f} & 50 SMA)")
            else:
                missing.append("Stock trading below 20/50 SMA trend")

        if ctx.rvol is not None:
            if ctx.rvol >= 1.5:
                score += 8.0
                why_now.append(f"Elevated volume participation (RVOL {ctx.rvol:.1f}x)")
            elif ctx.rvol < 0.7:
                risk_flags.append(f"Light recent volume (RVOL {ctx.rvol:.2f}x) — wait for open surge")

        if ctx.extension_state == "overextended":
            score -= 12.0
            risk_flags.append("Short-term overextended (high RSI or >2.2x ATR move) — do not chase")
        if ctx.rs_5d_vs_spy is not None and ctx.rs_5d_vs_spy >= 0.02:
            score += 4.0
            why_now.append(f"Outperforming SPY (+{ctx.rs_5d_vs_spy * 100:.1f}% 5d RS)")
        if ctx.dist_52w_high_pct is not None and ctx.dist_52w_high_pct >= -0.03:
            why_now.append("Near 52-week high (minimal overhead supply)")
    else:
        risk_flags.append("Daily price bars unavailable — verify trend and volume before entering")

    has_insider_cluster = bool(insider and insider.is_cluster)
    sig_list = sec_sigs or []
    has_activist_13d = any(s.get("signal_kind") == "activist_13d" for s in sig_list)
    has_sec_dilution = any(s.get("signal_kind") == "dilution_offering" for s in sig_list)
    has_offering_headline = any(
        detect_offering_headline(it["headline"], it["summary"]) for it in active
    )
    has_dilution_risk = has_sec_dilution or has_offering_headline

    if has_insider_cluster and insider:
        score += 12.0
        why_now.append(
            f"Form 4 insider cluster buy: {insider.distinct_insiders} insider(s) bought "
            f"${insider.total_value_usd:,.0f} on open market"
        )
    if has_activist_13d:
        score += 10.0
        why_now.append("Recent Schedule 13D activist ownership filing")
    if has_dilution_risk:
        score -= 22.0
        missing.append("Recent SEC S-3/424B5/S-1 dilution or offering blocks long entry")
        risk_flags.append("DILUTION RISK: Recent SEC S-3 / 424B5 / offering filing")

    # Small-cap & biotech primary catalyst boosters (FDA/Phase 3 or major contract wins).
    lead_blob = f"{lead['headline']} {lead['summary']}"
    if net_direction == "positive":
        if _FDA_CLINICAL_BOOST_RE.search(lead_blob):
            score += 8.0
            why_now.append("Primary clinical / FDA regulatory catalyst")
        elif _MAJOR_CONTRACT_BOOST_RE.search(lead_blob):
            score += 6.0
            why_now.append("Material commercial / government contract award")

    gap_state = "normal"
    live_quote_dict = None
    if live_quote is not None:
        gap_state, gap_note = evaluate_gap_guard(
            live_quote.gap_pct,
            direction=net_direction,
            atr_pct=ctx.atr_pct if ctx else None,
        )
        live_quote_dict = {**live_quote.as_dict(), "gap_guard": gap_state, "gap_note": gap_note}
        if gap_state == "breakaway_gap" and gap_note:
            score += 5.0
            why_now.append(gap_note)
        elif gap_state == "gap_extended" and gap_note:
            score -= 10.0
            risk_flags.append(gap_note)
        elif gap_state == "sell_the_news" and gap_note:
            score -= 18.0
            missing.append(gap_note)
            risk_flags.append(gap_note)

    size_multiplier = 1.0
    if regime.stance == "defensive":
        size_multiplier = 0.5
        risk_flags.append("Defensive SPY regime — cut position size (0.5x) and tighten stops")
    elif regime.stance == "selective":
        risk_flags.append("Selective SPY regime — favor confirmed breakouts only")
    if ctx is not None and ctx.high_volatility:
        size_multiplier = 0.5
        risk_flags.append(
            f"High volatility small-cap/biotech (ATR {(ctx.atr_pct or 0) * 100:.1f}% > 10%) — cap position size at 0.5x"
        )

    # Liquidity & market-cap guard (blocks penny stocks and illiquid micro-caps).
    liq_ok, liq_reason = (True, None)
    if liquidity_floor is not None:
        liq_ok, liq_reason = check_liquidity(
            ctx,
            floor=liquidity_floor,
            market_cap_usd=live_quote.market_cap_usd if live_quote else None,
        )
        if not liq_ok and liq_reason:
            risk_flags.append(f"LIQUIDITY FILTER: {liq_reason}")
            missing.append(liq_reason)

    conviction = int(max(0, min(100, round(score))))

    # ---- Bucket Assignment ----
    min_actionable = 70 if regime.stance == "defensive" else 62

    if not liq_ok:
        bucket = "filtered_noise"
    elif is_recap_only or net_direction == "neutral":
        bucket = "filtered_noise"
        if is_recap_only:
            missing.append("Retrospective price recap or ex-dividend notice, not a new catalyst")
    elif net_direction == "negative" or has_offering_headline:
        bucket = "avoid"
        if ctx is not None and ctx.trend_state == "downtrend":
            risk_flags.append("Catalyst aligns with technical breakdown")
    elif (
        net_direction == "positive"
        and not is_distant_rumor
        and not is_analyst_only
        and not has_dilution_risk
        and gap_state != "sell_the_news"
        and best_mat != "low"
        and max_conf >= 0.75
        and (best_weight >= 0.65 or outlet_count >= 2 or has_sec_filing or has_insider_cluster or has_activist_13d)
        and conviction >= min_actionable
        and (
            ctx is None
            or ctx.trend_state != "downtrend"
            or (best_mat == "high" and ((ctx.rvol or 0) >= 1.3 or has_insider_cluster))
        )
    ):
        bucket = "actionable_long"
    else:
        bucket = "watchlist"
        if not missing:
            missing.append(
                f"Conviction {conviction}/100 below {min_actionable} threshold for {regime.stance_label} regime"
            )

    # Classify primary signal source for dashboard filters & paper-trade attribution.
    lead_pub_low = (lead.get("publisher") or "").lower()
    if lead["event_type"] == "insider_cluster":
        signal_source = "form4_cluster"
    elif lead["event_type"] == "activist_13d":
        signal_source = "activist_13d"
    elif "sec edgar 8-k" in lead_pub_low:
        signal_source = "8k_ex99"
    elif any(w in lead_pub_low for w in ("globenewswire", "pr newswire", "business wire", "fda")):
        signal_source = "wire"
    else:
        signal_source = "news"

    sector = infer_sector(company or ticker, lead["headline"], lead["summary"])

    trade_plan = (
        _build_trade_plan(
            lead["event_type"], archetype, ctx, live_quote=live_quote, gap_state=gap_state
        ).as_dict()
        if bucket in ("actionable_long", "watchlist")
        else None
    )

    action_verdict = _build_action_verdict(
        bucket=bucket,
        gap_state=gap_state,
        size_multiplier=size_multiplier,
        trade_plan=trade_plan,
        missing=missing,
        risk_flags=risk_flags,
        has_dilution_risk=has_dilution_risk,
        liq_ok=liq_ok,
        ctx=ctx,
    )

    supporting = [
        asdict(
            SupportingItem(
                published_at=it["published_at"],
                headline=it["headline"],
                summary=it["summary"],
                publisher=it["publisher"],
                url=it["url"],
                direction=it["direction"],
                event_type=it["event_type"],
                confidence=round(it["confidence"], 2),
                source_weight=round(it["source_weight"], 2),
                is_recap=it["is_recap"],
            )
        )
        for it in ranked_items[:5]
    ]

    latest_pub = max((it["published_at"] or "" for it in items), default="") or None

    return TickerSetup(
        ticker=ticker,
        company=company or ticker,
        bucket=bucket,
        conviction=conviction,
        net_direction=net_direction,
        event_type=lead["event_type"],
        archetype=archetype,
        materiality=best_mat,
        lead_summary=lead["summary"],
        lead_headline=lead["headline"],
        lead_publisher=lead["publisher"],
        lead_url=lead["url"],
        latest_published_at=latest_pub,
        story_count=story_count,
        outlet_count=outlet_count,
        max_confidence=round(max_conf, 2),
        best_source_weight=round(best_weight, 2),
        priority_score=priority_score,
        has_sec_filing=has_sec_filing,
        has_insider_cluster=has_insider_cluster,
        has_activist_13d=has_activist_13d,
        has_dilution_risk=has_dilution_risk,
        is_recap_only=is_recap_only,
        is_distant_rumor=is_distant_rumor,
        cap_tier=cap_tier,
        sector=sector,
        signal_source=signal_source,
        in_my_watchlist=in_my_watchlist,
        size_multiplier=size_multiplier,
        action_verdict=action_verdict,
        why_now=why_now,
        missing_confirmations=missing,
        risk_flags=risk_flags,
        market=ctx.as_dict() if ctx else None,
        live_quote=live_quote_dict,
        insider_cluster=insider.as_dict() if insider else None,
        trade_plan=trade_plan,
        supporting=supporting,
    )


def build_action_board(
    store: Store,
    *,
    since_days: int | None = 2,
    as_of_date: str | None = None,
    max_actionable: int = MAX_ACTIONABLE_LONGS,
    live_quotes: dict[str, LiveQuote] | None = None,
    fetch_quotes: bool = False,
    liquidity_floor: LiquidityFloor | None = None,
    my_watchlist: set[str] | None = None,
) -> dict:
    """Build the complete daily Action Board from the SQLite store.

    Combines news extractions, primary wire releases, SEC 8-K LLM extractions,
    Form 4 open-market insider clusters, Schedule 13D activist stakes,
    S-3/424B5/S-1 dilution alerts, OHLCV market structure, liquidity/cap
    guards, and optional live pre-market/intraday quotes.
    """
    settings = load_settings()
    tiers = load_tiers(settings.root / "config" / "source_tiers.txt")
    tier_index = load_cap_tier_index(settings.root)
    company_names = _load_company_names(settings)
    personal_wl = (
        {t.upper() for t in my_watchlist}
        if my_watchlist is not None
        else {e.ticker.upper() for e in load_my_watchlist(settings.my_watchlist_path())}
    )
    active_floor = liquidity_floor if liquidity_floor is not None else LiquidityFloor()
    regime = compute_market_regime(store, as_of_date=as_of_date)
    filing_tickers = _recent_material_filing_tickers(store, since_days=since_days, as_of_date=as_of_date)
    insider_clusters = summarize_insider_clusters(store, lookback_days=14, as_of_date=as_of_date)
    sec_sigs = recent_sec_signals(store, lookback_days=14, as_of_date=as_of_date)
    rows = _fetch_window_extractions(store, since_days=since_days, as_of_date=as_of_date)
    filing_ext_rows = _fetch_window_filing_extractions(store, since_days=since_days, as_of_date=as_of_date)

    grouped: dict[str, list[dict]] = defaultdict(list)
    companies: dict[str, str] = {}

    for row in rows:
        ticker = row["ticker"]
        if not ticker:
            continue
        if row["company"] and ticker not in companies:
            companies[ticker] = row["company"]

        title = row["title"] or ""
        summary = row["summary"] or title
        event_type = (row["event_type"] or "other").lower()
        direction = (row["direction"] or "unclear").lower()
        confidence = float(row["confidence"] or 0.0)
        publisher = row["domain"]
        weight = source_weight(publisher or "", tiers)

        is_recap = detect_recap(title, summary, explicit_flag=bool(row["is_recap"]))
        is_rumor = detect_distant_rumor(title, summary, explicit_horizon=row["time_horizon"])
        is_analyst = detect_analyst_chatter(title, summary)
        materiality = infer_materiality(event_type, title, summary, explicit=row["materiality"])

        feat = EventFeatures(
            event_type=event_type,
            direction=direction,
            confidence=confidence,
            severity=severity_for(event_type),
            source_weight=weight,
            outlets=1,
        )

        grouped[ticker].append(
            {
                "published_at": row["published_at"] or row["first_seen_at"],
                "headline": title,
                "summary": summary,
                "publisher": publisher,
                "url": row["url"],
                "event_type": event_type,
                "direction": direction,
                "confidence": confidence,
                "source_weight": weight,
                "priority": feat.priority,
                "is_recap": is_recap,
                "is_distant_rumor": is_rumor,
                "is_analyst_chatter": is_analyst,
                "materiality": materiality,
            }
        )

    # Fold in LLM-extracted SEC 8-K filings (including Exhibit 99.1 earnings/guidance).
    for row in filing_ext_rows:
        ticker = row["ticker"]
        if not ticker:
            continue
        filing_tickers.add(ticker)
        if row["company"] and ticker not in companies:
            companies[ticker] = row["company"]
        event_type = (row["event_type"] or "other").lower()
        direction = (row["direction"] or "unclear").lower()
        confidence = float(row["confidence"] or 0.85)
        summary = row["summary"] or f"SEC {row['form']} filing ({row['items'] or event_type})"
        headline = f"SEC {row['form']} ({row['items'] or event_type}): {summary}"
        materiality = infer_materiality(event_type, headline, summary, explicit=row["materiality"])
        feat = EventFeatures(
            event_type=event_type,
            direction=direction,
            confidence=confidence,
            severity=severity_for(event_type),
            source_weight=0.95,
            outlets=1,
        )
        grouped[ticker].append(
            {
                "published_at": row["filing_date"],
                "headline": headline,
                "summary": summary,
                "publisher": "SEC EDGAR 8-K",
                "url": row["source_url"],
                "event_type": event_type,
                "direction": direction,
                "confidence": confidence,
                "source_weight": 0.95,
                "priority": feat.priority,
                "is_recap": False,
                "is_distant_rumor": False,
                "is_analyst_chatter": False,
                "materiality": materiality,
            }
        )

    # Surface standalone Form 4 insider clusters & 13D activist stakes even on zero-news days.
    for ticker, cluster in insider_clusters.items():
        if not cluster.is_cluster:
            continue
        if ticker not in grouped:
            summary = (
                f"{cluster.distinct_insiders} insider(s) ({', '.join(cluster.titles[:2])}) "
                f"purchased ${cluster.total_value_usd:,.0f} on the open market (Form 4)."
            )
            grouped[ticker].append(
                {
                    "published_at": cluster.latest_date,
                    "headline": f"SEC Form 4 cluster purchase: ${cluster.total_value_usd:,.0f}",
                    "summary": summary,
                    "publisher": "SEC EDGAR Form 4",
                    "url": cluster.source_url,
                    "event_type": "insider_cluster",
                    "direction": "positive",
                    "confidence": 0.95,
                    "source_weight": 0.95,
                    "priority": 2.85,
                    "is_recap": False,
                    "is_distant_rumor": False,
                    "is_analyst_chatter": False,
                    "materiality": "high",
                }
            )

    for ticker, sigs in sec_sigs.items():
        activists = [s for s in sigs if s.get("signal_kind") == "activist_13d"]
        if activists and ticker not in grouped:
            top = activists[0]
            grouped[ticker].append(
                {
                    "published_at": top["filing_date"],
                    "headline": f"SEC {top['form']} activist stake disclosure",
                    "summary": top["summary"],
                    "publisher": "SEC EDGAR 13D",
                    "url": top["source_url"],
                    "event_type": "activist_13d",
                    "direction": "positive",
                    "confidence": 0.90,
                    "source_weight": 0.95,
                    "priority": 2.70,
                    "is_recap": False,
                    "is_distant_rumor": False,
                    "is_analyst_chatter": False,
                    "materiality": "high",
                }
            )

    quotes_map: dict[str, LiveQuote] = dict(live_quotes or {})
    if fetch_quotes and grouped:
        missing_tickers = [t for t in grouped if t not in quotes_map]
        if missing_tickers:
            quotes_map.update(fetch_live_quotes(missing_tickers))

    setups: list[TickerSetup] = []
    for ticker, items in grouped.items():
        ctx = ticker_context_from_store(
            store, ticker, as_of_date=as_of_date, spy_ret_5d=regime.spy_ret_5d
        )
        lq = quotes_map.get(ticker)
        tier = cap_tier_for(
            ticker,
            tier_index,
            market_cap_usd=lq.market_cap_usd if lq else None,
        )
        resolved_company = companies.get(ticker) or company_names.get(ticker.upper()) or ticker
        setup = _score_and_classify(
            ticker=ticker,
            company=resolved_company,
            items=items,
            ctx=ctx,
            regime=regime,
            has_sec_filing=(ticker in filing_tickers),
            insider=insider_clusters.get(ticker),
            sec_sigs=sec_sigs.get(ticker),
            live_quote=lq,
            cap_tier=tier,
            in_my_watchlist=(ticker.upper() in personal_wl),
            liquidity_floor=active_floor,
        )
        setups.append(setup)

    actionable = sorted(
        [s for s in setups if s.bucket == "actionable_long"],
        key=lambda s: (-s.conviction, -abs(s.priority_score), s.ticker),
    )
    overflow = actionable[max_actionable:]
    actionable = actionable[:max_actionable]

    # Sector concentration warnings across Actionable Longs.
    by_sector: dict[str, list[str]] = defaultdict(list)
    for s in actionable:
        if s.sector and s.sector != "Other":
            by_sector[s.sector].append(s.ticker)
    sector_warnings = [
        {
            "sector": sec,
            "tickers": tks,
            "count": len(tks),
            "warning": f"Correlated exposure: {len(tks)} actionable setups in {sec} ({', '.join(tks)}) — split risk budget.",
        }
        for sec, tks in sorted(by_sector.items(), key=lambda kv: (-len(kv[1]), kv[0]))
        if len(tks) >= 2
    ]

    watchlist = [s for s in setups if s.bucket == "watchlist"]
    for extra in overflow:
        extra.bucket = "watchlist"
        extra.missing_confirmations.append(f"Ranked outside top {max_actionable} actionable setups today")
        watchlist.append(extra)
    watchlist.sort(key=lambda s: (-s.conviction, -abs(s.priority_score), s.ticker))

    avoid = sorted(
        [s for s in setups if s.bucket == "avoid"],
        key=lambda s: (-s.conviction, -abs(s.priority_score), s.ticker),
    )
    filtered = sorted(
        [s for s in setups if s.bucket == "filtered_noise"],
        key=lambda s: (s.ticker,),
    )

    sec_summary = {
        "insider_clusters": [c.as_dict() for c in insider_clusters.values() if c.is_cluster],
        "activist_13d": [
            {"ticker": t, **s}
            for t, sigs in sec_sigs.items()
            for s in sigs
            if s.get("signal_kind") == "activist_13d"
        ],
        "dilution_alerts": [
            {"ticker": t, **s}
            for t, sigs in sec_sigs.items()
            for s in sigs
            if s.get("signal_kind") == "dilution_offering"
        ],
    }

    cap_tier_counts: dict[str, int] = defaultdict(int)
    for s in setups:
        cap_tier_counts[s.cap_tier] += 1

    actionable_heat = sum(s.size_multiplier for s in actionable) * 5.0
    risk_summary = {
        "heat_cap_pct_per_trade": 5.0,
        "max_positions": 5,
        "actionable_count": len(actionable),
        "estimated_heat_pct": round(actionable_heat, 2),
        "heat_warning": len(actionable) > 5 or actionable_heat > 25.0,
    }

    return {
        "generated_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "since_days": since_days,
        "regime": regime.as_dict(),
        "liquidity_floor": asdict(active_floor),
        "sector_warnings": sector_warnings,
        "my_watchlist": sorted(personal_wl),
        "counts": {
            "raw_headlines": len(rows) + len(filing_ext_rows),
            "unique_tickers": len(setups),
            "actionable_long": len(actionable),
            "watchlist": len(watchlist),
            "avoid": len(avoid),
            "filtered_noise": len(filtered),
            "insider_clusters": len(sec_summary["insider_clusters"]),
            "activist_13d": len(sec_summary["activist_13d"]),
            "dilution_alerts": len(sec_summary["dilution_alerts"]),
            "by_cap_tier": dict(cap_tier_counts),
        },
        "sec_signals": sec_summary,
        "actionable_long": [s.as_dict() for s in actionable],
        "watchlist": [s.as_dict() for s in watchlist],
        "avoid": [s.as_dict() for s in avoid],
        "filtered_noise": [s.as_dict() for s in filtered],
        "risk_summary": risk_summary,
    }
