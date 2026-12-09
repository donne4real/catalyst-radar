"""Stage-2 Deep Catalyst Brief — focused LLM synthesis for shortlisted setups only.

Rather than spending tokens summarizing hundreds of noisy headlines, this
module runs ONLY on the final shortlisted `actionable_long` setups (typically
3-8 tickers/day) plus any `in_my_watchlist` risk alerts.

Each call synthesizes the ticker's clustered headlines, SEC 8-K/Exhibit 99.1
summaries, Form 4/13D signals, OHLCV technicals, and live pre-market gap into a
tight 3-part trader brief:
  - `why_now`: 1-2 concrete sentences grounded strictly in the provided evidence
  - `main_risk`: key trap or invalidation risk (dilution, resistance, regime)
  - `open_confirmation`: specific price/volume behavior to confirm at 09:30-10:00 ET
  - `catalyst_quality`: A | B | C

Results are disk-cached by `(ticker, evidence_hash, model)` so repeated
`report` / `publish` invocations on the same day cost 0 API requests.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
from pathlib import Path

from .extract.providers.gemini import DEFAULT_MODEL, GeminiExtractor

BRIEF_SYSTEM = (
    "You are a disciplined equity event-driven analyst preparing a concise pre-market "
    "decision brief for a swing trader. Stay strictly grounded in the facts provided; "
    "never invent financial figures, price targets, or dates not present in the input. "
    "Return ONLY valid JSON with keys: why_now, main_risk, open_confirmation, catalyst_quality."
)

_JSON_BLOCK_RE = re.compile(r"\{.*\}", re.S)


def build_brief_prompt(setup: dict, regime: dict) -> str:
    """Build a compact, strictly factual synthesis prompt for one ticker setup."""
    market = setup.get("market") or {}
    quote = setup.get("live_quote") or {}
    plan = setup.get("trade_plan") or {}
    insider = setup.get("insider_cluster") or {}
    supporting = setup.get("supporting") or []

    lines = [
        f"Ticker: {setup.get('ticker')} ({setup.get('company')})",
        f"Cap Tier: {setup.get('cap_tier', 'unknown')} | Sector: {setup.get('sector', 'Other')} | Bucket: {setup.get('bucket')}",
        f"Archetype: {setup.get('archetype')} | Materiality: {setup.get('materiality')} | Conviction: {setup.get('conviction')}/100",
        f"SPY Regime: {regime.get('stance_label', 'Unknown')} ({regime.get('stance', 'unknown')})",
    ]
    if market:
        lines.append(
            f"OHLCV: Close=${market.get('last_close')} | Trend={market.get('trend_state')} | "
            f"ATR%={(market.get('atr_pct') or 0) * 100:.1f}% | RVOL={market.get('rvol')} | "
            f"RSI={market.get('rsi_14')} | 5d RS vs SPY={(market.get('rs_5d_vs_spy') or 0) * 100:+.1f}%"
        )
    if quote:
        lines.append(
            f"Live Quote: ${quote.get('live_price')} (gap {(quote.get('gap_pct') or 0) * 100:+.1f}%, "
            f"session={quote.get('session_state')}, guard={quote.get('gap_guard')})"
        )
    if plan:
        lines.append(
            f"Trade Plan: Entry={plan.get('entry_trigger')} | Stop=${plan.get('stop_level')} | Target=${plan.get('target_level')}"
        )
    if insider:
        lines.append(
            f"Form 4 Insider Cluster: {insider.get('distinct_insiders')} insider(s), "
            f"${insider.get('total_value_usd', 0):,.0f} open-market purchase"
        )
    if setup.get("why_now"):
        lines.append("Deterministic Reasons: " + "; ".join(setup["why_now"][:5]))
    if setup.get("risk_flags"):
        lines.append("Risk Flags: " + "; ".join(setup["risk_flags"][:5]))

    lines.append("Primary Sources:")
    for item in supporting[:4]:
        lines.append(
            f"- [{item.get('publisher') or 'source'}] {item.get('headline')} — {item.get('summary')}"
        )

    lines.append(
        "\nReturn JSON only:\n"
        "{\n"
        '  "why_now": "1-2 concrete sentences explaining the catalyst and why it can re-rate the stock.",\n'
        '  "main_risk": "1 crisp sentence naming the biggest risk or trap.",\n'
        '  "open_confirmation": "1 short sentence on what price/volume behavior confirms entry at the open.",\n'
        '  "catalyst_quality": "A" | "B" | "C"\n'
        "}"
    )
    return "\n".join(lines)


def parse_brief_json(text: str) -> dict | None:
    """Leniently parse a Stage-2 brief JSON reply."""
    if not text:
        return None
    raw = text.strip()
    if raw.startswith("```"):
        raw = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw, flags=re.S).strip()
    match = _JSON_BLOCK_RE.search(raw)
    if not match:
        return None
    try:
        data = json.loads(match.group(0))
    except json.JSONDecodeError:
        return None
    if not isinstance(data, dict):
        return None

    why_now = str(data.get("why_now") or "").strip()
    main_risk = str(data.get("main_risk") or "").strip()
    open_conf = str(data.get("open_confirmation") or "").strip()
    quality = str(data.get("catalyst_quality") or "B").strip().upper()[:1]
    if quality not in ("A", "B", "C"):
        quality = "B"
    if not why_now:
        return None
    return {
        "why_now": why_now[:500],
        "main_risk": main_risk[:350],
        "open_confirmation": open_conf[:300],
        "catalyst_quality": quality,
    }


def _cache_key(setup: dict, model: str) -> str:
    payload = {
        "ticker": setup.get("ticker"),
        "bucket": setup.get("bucket"),
        "lead": setup.get("lead_headline"),
        "pub": setup.get("latest_published_at"),
        "stories": setup.get("story_count"),
        "model": model,
    }
    raw = json.dumps(payload, sort_keys=True, default=str).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()[:20]


def enrich_board_with_briefs(
    board: dict,
    *,
    extractor=None,
    model: str | None = None,
    cache_dir: Path | None = None,
    max_briefs: int = 10,
) -> dict:
    """Attach `deep_brief` dicts to shortlisted Actionable Longs and Watchlist Risk Alerts.

    Mutates and returns `board`. Fails gracefully (returns board untouched) if
    no Gemini API key is configured or the network call fails.
    """
    chosen_model = model or os.environ.get("CATALYST_BRIEF_MODEL") or DEFAULT_MODEL
    targets: list[dict] = list(board.get("actionable_long") or [])
    for card in board.get("avoid") or []:
        if card.get("in_my_watchlist"):
            targets.append(card)
    targets = targets[:max_briefs]
    if not targets:
        return board

    brief_cache = (Path(cache_dir) / "briefs") if cache_dir else None
    if brief_cache:
        brief_cache.mkdir(parents=True, exist_ok=True)

    provider = extractor
    regime = board.get("regime") or {}
    generated = 0
    cached = 0

    for card in targets:
        key = _cache_key(card, chosen_model)
        cache_file = (brief_cache / f"{key}.json") if brief_cache else None
        if cache_file and cache_file.exists():
            try:
                stored = json.loads(cache_file.read_text(encoding="utf-8"))
                if isinstance(stored, dict) and stored.get("why_now"):
                    card["deep_brief"] = stored
                    cached += 1
                    continue
            except (OSError, json.JSONDecodeError):
                pass

        if provider is None:
            try:
                provider = GeminiExtractor(model=chosen_model, max_output_tokens=1024)
            except Exception:
                # No API key configured — degrade cleanly.
                break

        prompt = build_brief_prompt(card, regime)
        try:
            res = provider.extract(prompt, system=BRIEF_SYSTEM)
        except Exception:
            continue
        if not res.ok:
            continue
        parsed = parse_brief_json(res.text)
        if not parsed:
            continue
        parsed["model"] = chosen_model
        card["deep_brief"] = parsed
        generated += 1
        if cache_file:
            try:
                cache_file.write_text(json.dumps(parsed, indent=2), encoding="utf-8")
            except OSError:
                pass

    board["brief_stats"] = {
        "model": chosen_model,
        "generated": generated,
        "cached": cached,
        "targets": len(targets),
    }
    return board
