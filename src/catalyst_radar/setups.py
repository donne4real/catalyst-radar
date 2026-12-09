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

import re
from collections import defaultdict
from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta, timezone

from .config import load_settings
from .market import MarketRegime, TickerContext, compute_market_regime, ticker_context_from_store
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

ARCHETYPE_LABELS = {
    "earnings": "Earnings / Guidance Catalyst",
    "guidance": "Guidance Revision",
    "mna": "M&A / Strategic Deal",
    "regulatory": "Regulatory / Clinical Catalyst",
    "litigation": "Legal / Enforcement Catalyst",
    "product": "Product / Commercial Catalyst",
    "management": "Leadership / Governance Shift",
    "financing": "Capital / Financing Catalyst",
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
    is_recap_only: bool = False
    is_distant_rumor: bool = False
    why_now: list[str] = field(default_factory=list)
    missing_confirmations: list[str] = field(default_factory=list)
    risk_flags: list[str] = field(default_factory=list)
    market: dict | None = None
    trade_plan: dict | None = None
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
    if since_days:
        cutoff = (datetime.now(timezone.utc) - timedelta(days=int(since_days))).isoformat()
        sql += " AND COALESCE(a.published_at, a.first_seen_at) >= ?"
        params.append(cutoff)
    sql += " ORDER BY COALESCE(a.published_at, a.first_seen_at) DESC"
    return store.conn.execute(sql, params).fetchall()


def _recent_material_filing_tickers(store: Store, since_days: int | None) -> set[str]:
    sql = (
        "SELECT DISTINCT ticker FROM filings"
        " WHERE ticker IS NOT NULL"
        " AND event_type IN ('earnings', 'guidance', 'mna', 'management', 'regulatory')"
    )
    params: list = []
    if since_days:
        cutoff = (datetime.now(timezone.utc) - timedelta(days=int(since_days))).date().isoformat()
        sql += " AND filing_date >= ?"
        params.append(cutoff)
    return {row["ticker"] for row in store.conn.execute(sql, params).fetchall()}


def _build_trade_plan(
    event_type: str,
    archetype: str,
    ctx: TickerContext | None,
) -> TradePlan:
    """Rules-based execution checklist derived from ATR and prior session levels."""
    horizon = "3–5 trading days" if event_type in ("earnings", "guidance", "mna", "regulatory") else "1–3 trading days"

    if ctx is None or not ctx.last_close:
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

    close = ctx.last_close
    atr = ctx.atr_14 if (ctx.atr_14 and ctx.atr_14 > 0) else round(close * 0.02, 2)
    stop_dist = max(close * 0.015, min(close * 0.08, 1.5 * atr))
    stop_level = round(close - stop_dist, 2)
    stop_pct = round(stop_dist / close, 4)

    target_dist = 2.0 * stop_dist
    target_level = round(close + target_dist, 2)
    target_pct = round(target_dist / close, 4)

    ref_high = ctx.last_high if (ctx.last_high and ctx.last_high >= close) else close
    if ctx.extension_state == "overextended":
        entry_trigger = (
            f"Do not chase open; wait for pullback/hold near VWAP or prior close (${close:.2f})."
        )
    elif ctx.trend_state == "uptrend":
        entry_trigger = (
            f"Enter on hold above prior high (${ref_high:.2f}) or 15m Opening Range High with RVOL >= 1.5x."
        )
    else:
        sma_ref = f" / 20-SMA (${ctx.sma_20:.2f})" if ctx.sma_20 else ""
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


def _score_and_classify(
    ticker: str,
    company: str,
    items: list[dict],
    ctx: TickerContext | None,
    regime: MarketRegime,
    has_sec_filing: bool,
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

    if regime.stance == "defensive":
        risk_flags.append("Defensive SPY regime — cut position size and tighten stops")
    elif regime.stance == "selective":
        risk_flags.append("Selective SPY regime — favor confirmed breakouts only")

    conviction = int(max(0, min(100, round(score))))

    # ---- Bucket Assignment ----
    min_actionable = 70 if regime.stance == "defensive" else 62

    if is_recap_only or net_direction == "neutral":
        bucket = "filtered_noise"
        if is_recap_only:
            missing.append("Retrospective price recap or ex-dividend notice, not a new catalyst")
    elif net_direction == "negative":
        bucket = "avoid"
        if ctx is not None and ctx.trend_state == "downtrend":
            risk_flags.append("Catalyst aligns with technical breakdown")
    elif (
        net_direction == "positive"
        and not is_distant_rumor
        and not is_analyst_only
        and best_mat != "low"
        and max_conf >= 0.75
        and (best_weight >= 0.65 or outlet_count >= 2 or has_sec_filing)
        and conviction >= min_actionable
        and (ctx is None or ctx.trend_state != "downtrend" or (best_mat == "high" and (ctx.rvol or 0) >= 1.3))
    ):
        bucket = "actionable_long"
    else:
        bucket = "watchlist"
        if not missing:
            missing.append(
                f"Conviction {conviction}/100 below {min_actionable} threshold for {regime.stance_label} regime"
            )

    trade_plan = (
        _build_trade_plan(lead["event_type"], archetype, ctx).as_dict()
        if bucket in ("actionable_long", "watchlist")
        else None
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
        is_recap_only=is_recap_only,
        is_distant_rumor=is_distant_rumor,
        why_now=why_now,
        missing_confirmations=missing,
        risk_flags=risk_flags,
        market=ctx.as_dict() if ctx else None,
        trade_plan=trade_plan,
        supporting=supporting,
    )


def build_action_board(
    store: Store,
    *,
    since_days: int | None = 2,
    as_of_date: str | None = None,
    max_actionable: int = MAX_ACTIONABLE_LONGS,
) -> dict:
    """Build the complete daily Action Board from the SQLite store.

    Returns a JSON-safe dictionary containing `regime`, `counts`, and the four
    deduplicated ticker buckets: `actionable_long`, `watchlist`, `avoid`, and
    `filtered_noise`.
    """
    tiers = load_tiers(load_settings().root / "config" / "source_tiers.txt")
    regime = compute_market_regime(store, as_of_date=as_of_date)
    filing_tickers = _recent_material_filing_tickers(store, since_days=since_days)
    rows = _fetch_window_extractions(store, since_days=since_days)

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

    setups: list[TickerSetup] = []
    for ticker, items in grouped.items():
        ctx = ticker_context_from_store(
            store, ticker, as_of_date=as_of_date, spy_ret_5d=regime.spy_ret_5d
        )
        setup = _score_and_classify(
            ticker=ticker,
            company=companies.get(ticker, ticker),
            items=items,
            ctx=ctx,
            regime=regime,
            has_sec_filing=(ticker in filing_tickers),
        )
        setups.append(setup)

    actionable = sorted(
        [s for s in setups if s.bucket == "actionable_long"],
        key=lambda s: (-s.conviction, -abs(s.priority_score), s.ticker),
    )
    overflow = actionable[max_actionable:]
    actionable = actionable[:max_actionable]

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

    return {
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "since_days": since_days,
        "regime": regime.as_dict(),
        "counts": {
            "raw_headlines": len(rows),
            "unique_tickers": len(setups),
            "actionable_long": len(actionable),
            "watchlist": len(watchlist),
            "avoid": len(avoid),
            "filtered_noise": len(filtered),
        },
        "actionable_long": [s.as_dict() for s in actionable],
        "watchlist": [s.as_dict() for s in watchlist],
        "avoid": [s.as_dict() for s in avoid],
        "filtered_noise": [s.as_dict() for s in filtered],
    }
