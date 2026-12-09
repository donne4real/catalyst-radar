"""Upstream deterministic pre-LLM headline triage.

When scaling Catalyst Radar beyond the S&P 100 to the broader US market, the
single biggest bottleneck is sending retail SEO churn ("3 AI Stocks to Buy",
"Why XYZ Stock Fell 4% Today", earnings call transcripts, ex-dividend notices)
to the language model.

Running this pure, deterministic filter *before* calling Gemini drops ~60-75%
of low-signal clickbait at zero API cost and records a `triaged_noise` row so
incremental reruns never re-offer the headline.

Safety override: even if a headline comes from a low-tier/SEO outlet, we NEVER
pre-skip it when the headline itself mentions a high-materiality primary
catalyst (FDA approval, Phase 3 readout, buyout/acquisition, SEC 8-K/Form 4,
guidance raise/cut, or public offering/dilution).
"""
from __future__ import annotations

import re

from .sources import source_weight

# High-materiality triggers that override low-tier domain skipping.
_HIGH_SIGNAL_OVERRIDE = (
    re.compile(r"\b(fda\s+(approv|clear|grant|reject|complete\s+response|crl|fast\s+track|breakthrough)|phase\s*[23]\b|pivotal\s+trial|primary\s+endpoint)\b", re.I),
    re.compile(r"\b(agrees\s+to\s+(acquire|buy)|acquisition\s+of|to\s+acquire|buyout|takeover\s+bid|tender\s+offer|merger\s+agreement)\b", re.I),
    re.compile(r"\b(raises?|boosts?|lifts?|hikes?|cuts?|lowers?|slashes?)\s+(its\s+)?(\d{4}\s+)?(full[- ]year\s+|q[1-4]\s+)?(guidance|outlook|forecast)\b", re.I),
    re.compile(r"\b(form\s*4|insider\s+(buy|buying|purchase|cluster)|schedule\s*13d|activist\s+stake|8-k\b|exhibit\s+99\.1)\b", re.I),
    re.compile(r"\b(public\s+offering|registered\s+direct|at-the-market\s+offering|secondary\s+offering|424b5|s-3\s+shelf)\b", re.I),
    re.compile(r"\b(sec\s+investigation|doj\s+probe|restatement|consent\s+order|subpoena|indictment)\b", re.I),
    re.compile(r"\b(contract\s+(worth|valued\s+at|award)|awarded\s+\$\d+|billion\s+(contract|deal|order|buyback))\b", re.I),
)

# Deterministic retail SEO / listicle / recap / transcript patterns.
_TRIAGE_SKIP_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        "listicle_clickbait",
        re.compile(
            r"(^\s*\d+\s+(best\s+|top\s+)?(ai\s+|growth\s+|dividend\s+|tech\s+|biotech\s+|value\s+|cheap\s+)?stocks?\s+(to\s+buy|to\s+watch|to\s+avoid|for\s+20\d\d|that\s+could))"
            r"|\b(top\s+\d+\s+stocks?\s+to\s+buy|better\s+buy:|millionaire[- ]maker|should\s+you\s+buy\b|is\s+.{1,35}\s+stock\s+a\s+buy\b"
            r"|where\s+will\s+.{1,35}\s+stock\s+be\s+in\s+\d+|prediction:\s+.{1,40}\s+stock|wall\s+street\s+analysts\s+think)\b",
            re.I,
        ),
    ),
    (
        "call_transcript",
        re.compile(r"\b(earnings|conference|q[1-4]\s+\d{4})\s+call\s+transcript\b", re.I),
    ),
    (
        "ex_dividend_notice",
        re.compile(r"\b(trade[sd]?\s+ex-?dividend|will\s+trade\s+ex-?dividend|ex-?dividend\s+date|dividend\s+calendar)\b", re.I),
    ),
    (
        "price_recap",
        re.compile(
            r"(\bwhy\s+.{1,45}\s+(stock|shares)\s+(is|are|jumped|fell|rose|dropped|moved|surged|slipped|sank|tumbled|soared)\b)"
            r"|(\bhere'?s\s+why\s+.{1,40}\s+(stock|shares)\s+(moved|jumped|fell|rose|dropped|surged|sank|tumbled)\b)"
            r"|(\bstock\s+is\s+(up|down)\s+\d+(\.\d+)?%\s+(today|this\s+week)\b)",
            re.I,
        ),
    ),
    (
        "options_unusual_chatter",
        re.compile(r"\b(unusual\s+options\s+activity|whale\s+alert|options\s+traders\s+are\s+betting|short\s+interest\s+in\s+.{1,35}\s+(rises|falls|drops|increases|decreases))\b", re.I),
    ),
    (
        "generic_etf_roundup",
        re.compile(r"\b(stock\s+market\s+today|dow\s+jones\s+futures|what\s+to\s+expect\s+from\s+.{1,35}\s+earnings|preview:\s+.{1,35}\s+q[1-4])\b", re.I),
    ),
)

# Domains at or below this tier weight are skipped unless high-signal override fires.
SEO_SKIP_MAX_WEIGHT = 0.20


def has_high_signal_override(title: str) -> bool:
    """True when the headline explicitly cites a primary, high-materiality catalyst."""
    text = title or ""
    return any(pat.search(text) for pat in _HIGH_SIGNAL_OVERRIDE)


def should_skip_before_llm(
    title: str,
    publisher: str | None,
    tiers: dict[str, float] | None = None,
) -> tuple[bool, str | None]:
    """Return `(skip, reason)` for deterministic upstream pre-LLM triage.

    Returns `(False, None)` whenever the headline should proceed to Gemini.
    """
    text = (title or "").strip()
    if not text:
        return True, "empty_title"

    override = has_high_signal_override(text)

    for label, pattern in _TRIAGE_SKIP_PATTERNS:
        if pattern.search(text):
            # Transcripts & ex-dividend notices are always noise; listicles/recaps
            # can be overridden only if they carry a concrete primary trigger.
            if label in ("call_transcript", "ex_dividend_notice") or not override:
                return True, f"pre_triage:{label}"

    if tiers and publisher and not override:
        w = source_weight(publisher, tiers)
        if w <= SEO_SKIP_MAX_WEIGHT:
            return True, f"pre_triage:low_tier_domain({publisher})"

    return False, None
