"""Simulated Paper-Trade Ledger for Morning Action Board setups.

Evaluates Action Board `actionable_long` setups with realistic execution:
1. Entry at the **next trading day's open** plus 5 bps entry slippage.
2. Intraday stop-out check on every bar (`bar.low <= stop_level`): if price
   gaps below the stop, filled at the worse open price minus 5 bps slippage.
3. Intraday target hit check (`bar.high >= target_level`): filled at
   `target_level` minus 5 bps slippage (2:1 R:R reference).
4. Time exit at `horizon_days` (default 5 trading days) close minus 5 bps.

Every trade is measured net of 10 bps round-trip slippage against SPY over the
exact `[entry_date, exit_date]` span, alongside its R-multiple.
"""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

from .prices import PriceBar
from .setups import build_action_board
from .storage import Store, utcnow

ENTRY_SLIPPAGE = 0.0005  # 5 bps
EXIT_SLIPPAGE = 0.0005   # 5 bps (10 bps round-trip)
DEFAULT_HORIZON = 5


def record_board_trades(
    store: Store,
    board: dict,
    *,
    signal_date: str | None = None,
    horizon_days: int = DEFAULT_HORIZON,
) -> dict:
    """Record every `actionable_long` setup from an Action Board into `paper_trades`."""
    sig_date = signal_date or (board.get("generated_at") or utcnow())[:10]
    regime = (board.get("regime") or {}).get("stance") or "unknown"
    actionable = board.get("actionable_long") or []

    inserted = skipped = 0
    for setup in actionable:
        ticker = setup.get("ticker")
        if not ticker:
            continue
        # Avoid overlapping duplicate entries while a prior position on this
        # ticker is still within its active holding window.
        recent_open = store.conn.execute(
            "SELECT id, signal_date, exit_date, status FROM paper_trades"
            " WHERE ticker = ? ORDER BY signal_date DESC LIMIT 1",
            (ticker,),
        ).fetchone()
        if recent_open:
            if recent_open["signal_date"] == sig_date:
                skipped += 1
                continue
            if recent_open["status"] in ("pending", "open"):
                skipped += 1
                continue
            if recent_open["exit_date"] and recent_open["exit_date"] >= sig_date:
                skipped += 1
                continue

        plan = setup.get("trade_plan") or {}
        stop_pct = plan.get("stop_pct")
        if stop_pct is None or stop_pct <= 0:
            stop_pct = 0.03

        store.conn.execute(
            "INSERT INTO paper_trades (signal_date, ticker, company, archetype, conviction,"
            " regime_stance, stop_pct, horizon_days, status, lead_summary, lead_url,"
            " cap_tier, sector, signal_source, created_at)"
            " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                sig_date,
                ticker,
                setup.get("company") or ticker,
                setup.get("archetype") or setup.get("event_type") or "Catalyst",
                int(setup.get("conviction") or 0),
                regime,
                float(stop_pct),
                int(horizon_days),
                "pending",
                setup.get("lead_summary") or "",
                setup.get("lead_url"),
                setup.get("cap_tier") or "mega",
                setup.get("sector") or "Other",
                setup.get("signal_source") or "news",
                utcnow(),
            ),
        )
        inserted += 1

    store.conn.commit()
    return {"signal_date": sig_date, "inserted": inserted, "skipped": skipped}


def _bars_map(store: Store, tickers: set[str]) -> dict[str, list[PriceBar]]:
    out: dict[str, list[PriceBar]] = {}
    for ticker in sorted(tickers):
        bars = [b for b in store.price_bars(ticker) if b.close is not None and b.close > 0]
        if bars:
            out[ticker] = bars
    return out


def _bench_return(bench_bars: list[PriceBar], entry_date: str, exit_date: str) -> float | None:
    by_date = {b.date: b for b in bench_bars}
    b_in = by_date.get(entry_date)
    b_out = by_date.get(exit_date)
    if not b_in or not b_out:
        return None
    p_in = b_in.open if (b_in.open and b_in.open > 0) else b_in.close
    p_out = b_out.close
    if not p_in or not p_out:
        return None
    return float(p_out / p_in - 1.0)


def mark_paper_trades(store: Store, *, benchmark: str = "SPY") -> dict:
    """Walk subsequent OHLC bars to mark entries, stop-outs, targets, and time exits."""
    rows = store.conn.execute(
        "SELECT * FROM paper_trades WHERE status IN ('pending', 'open')"
        " ORDER BY signal_date ASC, ticker ASC"
    ).fetchall()
    if not rows:
        return {"checked": 0, "closed": 0, "open": 0, "pending": 0}

    tickers = {r["ticker"] for r in rows} | {benchmark, "^GSPC"}
    bars_by_ticker = _bars_map(store, tickers)
    bench_bars = bars_by_ticker.get(benchmark) or bars_by_ticker.get("^GSPC") or []

    closed = still_open = still_pending = 0
    for row in rows:
        bars = bars_by_ticker.get(row["ticker"]) or []
        after = [b for b in bars if b.date > row["signal_date"]]
        if not after:
            still_pending += 1
            continue

        entry_bar = after[0]
        raw_open = entry_bar.open if (entry_bar.open and entry_bar.open > 0) else entry_bar.close
        if not raw_open or raw_open <= 0:
            still_pending += 1
            continue

        entry_price = round(float(raw_open) * (1.0 + ENTRY_SLIPPAGE), 4)
        stop_pct = float(row["stop_pct"] or 0.03)
        stop_dist = entry_price * stop_pct
        stop_level = round(entry_price - stop_dist, 2)
        target_level = round(entry_price + 2.0 * stop_dist, 2)
        horizon = max(1, int(row["horizon_days"] or DEFAULT_HORIZON))

        status = "open"
        exit_date = None
        exit_price = None

        window = after[:horizon]
        for idx, bar in enumerate(window):
            b_open = float(bar.open) if (bar.open and bar.open > 0) else float(bar.close)  # type: ignore[arg-type]
            b_low = float(bar.low) if (bar.low and bar.low > 0) else float(bar.close)  # type: ignore[arg-type]
            b_high = float(bar.high) if (bar.high and bar.high > 0) else float(bar.close)  # type: ignore[arg-type]
            b_close = float(bar.close)  # type: ignore[arg-type]

            # Conservative tie-breaker: check stop BEFORE target if both hit on same bar.
            if b_low <= stop_level:
                raw_exit = min(b_open, stop_level) if idx > 0 else min(b_open, stop_level)
                exit_price = round(raw_exit * (1.0 - EXIT_SLIPPAGE), 4)
                exit_date = bar.date
                status = "stop_hit"
                break
            if b_high >= target_level:
                raw_exit = max(b_open, target_level) if b_open >= target_level else target_level
                exit_price = round(raw_exit * (1.0 - EXIT_SLIPPAGE), 4)
                exit_date = bar.date
                status = "target_hit"
                break
            if idx == horizon - 1:
                exit_price = round(b_close * (1.0 - EXIT_SLIPPAGE), 4)
                exit_date = bar.date
                status = "time_exit"
                break

        gross_ret = net_ret = bench_ret = net_excess_bps = r_mult = None
        if status in ("stop_hit", "target_hit", "time_exit") and exit_price and exit_date:
            closed += 1
            gross_ret = round(float(exit_price / float(raw_open) - 1.0), 5)
            net_ret = round(float(exit_price / entry_price - 1.0), 5)
            bench_ret = _bench_return(bench_bars, entry_bar.date, exit_date)
            if bench_ret is not None:
                bench_ret = round(bench_ret, 5)
                net_excess_bps = round((net_ret - bench_ret) * 10_000.0, 1)
            r_mult = round((exit_price - entry_price) / max(stop_dist, 1e-6), 2)
        else:
            still_open += 1

        store.conn.execute(
            "UPDATE paper_trades SET status=?, entry_date=?, entry_price=?, stop_level=?,"
            " target_level=?, exit_date=?, exit_price=?, gross_ret=?, net_ret=?,"
            " benchmark_ret=?, net_excess_bps=?, r_multiple=? WHERE id=?",
            (
                status,
                entry_bar.date,
                round(entry_price, 2),
                stop_level,
                target_level,
                exit_date,
                round(exit_price, 2) if exit_price is not None else None,
                gross_ret,
                net_ret,
                bench_ret,
                net_excess_bps,
                r_mult,
                row["id"],
            ),
        )

    store.conn.commit()
    return {
        "checked": len(rows),
        "closed": closed,
        "open": still_open,
        "pending": still_pending,
    }


def replay_paper_trades(
    store: Store,
    *,
    max_days: int = 30,
    since_days: int = 2,
    horizon_days: int = DEFAULT_HORIZON,
) -> dict:
    """Zero-lookahead historical replay of Action Board setups over recent dates."""
    rows = store.conn.execute(
        "SELECT DISTINCT substr(COALESCE(a.published_at, a.first_seen_at), 1, 10) AS day"
        " FROM extractions e"
        " JOIN articles a ON a.id = e.source_id AND e.source_kind = 'news'"
        " WHERE e.relevant = 1 AND e.guard_status = 'pass' AND e.ticker IS NOT NULL"
        " AND COALESCE(a.published_at, a.first_seen_at) IS NOT NULL"
        " ORDER BY day DESC LIMIT ?",
        (int(max_days),),
    ).fetchall()
    days = sorted(r["day"] for r in rows if r["day"] and len(r["day"]) == 10)

    total_inserted = 0
    for day in days:
        board = build_action_board(store, since_days=since_days, as_of_date=day)
        res = record_board_trades(store, board, signal_date=day, horizon_days=horizon_days)
        total_inserted += res["inserted"]
        mark_paper_trades(store)

    mark_res = mark_paper_trades(store)
    return {
        "days_replayed": len(days),
        "trades_inserted": total_inserted,
        **mark_res,
    }


def paper_ledger_payload(store: Store, *, limit: int = 50) -> dict:
    """Summary stats and recent trades for the dashboard (`site/data/paper.json`)."""
    all_rows = store.conn.execute(
        "SELECT * FROM paper_trades ORDER BY signal_date DESC, conviction DESC, ticker ASC"
    ).fetchall()

    closed = [r for r in all_rows if r["status"] in ("target_hit", "stop_hit", "time_exit")]
    open_trades = [r for r in all_rows if r["status"] in ("open", "pending")]

    net_rets = [float(r["net_ret"]) for r in closed if r["net_ret"] is not None]
    excesses = [float(r["net_excess_bps"]) for r in closed if r["net_excess_bps"] is not None]
    r_mults = [float(r["r_multiple"]) for r in closed if r["r_multiple"] is not None]

    wins = sum(1 for r in net_rets if r > 0)
    beat_spy = sum(1 for ex in excesses if ex > 0)
    targets = sum(1 for r in closed if r["status"] == "target_hit")
    stops = sum(1 for r in closed if r["status"] == "stop_hit")
    time_exits = sum(1 for r in closed if r["status"] == "time_exit")

    summary = {
        "total_trades": len(all_rows),
        "closed_trades": len(closed),
        "open_trades": len(open_trades),
        "win_rate": round(wins / len(net_rets), 4) if net_rets else None,
        "beat_spy_rate": round(beat_spy / len(excesses), 4) if excesses else None,
        "avg_net_return_bps": round(sum(net_rets) / len(net_rets) * 10_000.0, 1) if net_rets else None,
        "avg_net_excess_bps": round(sum(excesses) / len(excesses), 1) if excesses else None,
        "avg_r_multiple": round(sum(r_mults) / len(r_mults), 2) if r_mults else None,
        "target_hits": targets,
        "stop_hits": stops,
        "time_exits": time_exits,
        "slippage_bps": 10.0,
    }

    def _bucket_stats(rows_in: list, key_name: str) -> list[dict]:
        grouped: dict[str, list] = {}
        for r in rows_in:
            val = (r[key_name] if key_name in r.keys() else None) or "unknown"
            grouped.setdefault(str(val), []).append(r)
        out_rows = []
        for label, group in sorted(grouped.items(), key=lambda kv: (-len(kv[1]), kv[0])):
            g_closed = [r for r in group if r["status"] in ("target_hit", "stop_hit", "time_exit")]
            g_ex = [float(r["net_excess_bps"]) for r in g_closed if r["net_excess_bps"] is not None]
            g_rets = [float(r["net_ret"]) for r in g_closed if r["net_ret"] is not None]
            out_rows.append(
                {
                    "label": label,
                    "total_trades": len(group),
                    "closed_trades": len(g_closed),
                    "win_rate": round(sum(1 for x in g_rets if x > 0) / len(g_rets), 4) if g_rets else None,
                    "beat_spy_rate": round(sum(1 for x in g_ex if x > 0) / len(g_ex), 4) if g_ex else None,
                    "avg_net_excess_bps": round(sum(g_ex) / len(g_ex), 1) if g_ex else None,
                }
            )
        return out_rows

    trades = [
        {
            "signal_date": r["signal_date"],
            "ticker": r["ticker"],
            "company": r["company"],
            "archetype": r["archetype"],
            "conviction": r["conviction"],
            "regime_stance": r["regime_stance"],
            "cap_tier": (r["cap_tier"] if "cap_tier" in r.keys() else None) or "mega",
            "sector": (r["sector"] if "sector" in r.keys() else None) or "Other",
            "signal_source": (r["signal_source"] if "signal_source" in r.keys() else None) or "news",
            "status": r["status"],
            "entry_date": r["entry_date"],
            "entry_price": r["entry_price"],
            "stop_level": r["stop_level"],
            "target_level": r["target_level"],
            "exit_date": r["exit_date"],
            "exit_price": r["exit_price"],
            "net_ret": r["net_ret"],
            "benchmark_ret": r["benchmark_ret"],
            "net_excess_bps": r["net_excess_bps"],
            "r_multiple": r["r_multiple"],
            "lead_summary": r["lead_summary"],
            "lead_url": r["lead_url"],
        }
        for r in all_rows[: int(limit)]
    ]

    return {
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "summary": summary,
        "by_cap_tier": _bucket_stats(all_rows, "cap_tier"),
        "by_signal_source": _bucket_stats(all_rows, "signal_source"),
        "trades": trades,
    }


def export_paper_trades(store: Store, path: Path) -> dict:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    rows = store.conn.execute(
        "SELECT * FROM paper_trades ORDER BY signal_date ASC, ticker ASC"
    ).fetchall()
    with path.open("w", encoding="utf-8") as handle:
        for r in rows:
            handle.write(json.dumps(dict(r), ensure_ascii=False) + "\n")
    return {"path": str(path), "total": len(rows)}


def import_paper_trades(store: Store, path: Path) -> dict:
    path = Path(path)
    if not path.exists():
        return {"path": str(path), "imported": 0, "skipped": 0}
    imported = skipped = 0
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            rec = json.loads(line)
        except json.JSONDecodeError:
            continue
        existing = store.conn.execute(
            "SELECT id FROM paper_trades WHERE signal_date=? AND ticker=?",
            (rec.get("signal_date"), rec.get("ticker")),
        ).fetchone()
        if existing:
            skipped += 1
            continue
        store.conn.execute(
            "INSERT INTO paper_trades (signal_date, ticker, company, archetype, conviction,"
            " regime_stance, stop_pct, horizon_days, status, entry_date, entry_price,"
            " stop_level, target_level, exit_date, exit_price, gross_ret, net_ret,"
            " benchmark_ret, net_excess_bps, r_multiple, lead_summary, lead_url,"
            " cap_tier, sector, signal_source, created_at)"
            " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                rec.get("signal_date"),
                rec.get("ticker"),
                rec.get("company"),
                rec.get("archetype"),
                rec.get("conviction"),
                rec.get("regime_stance"),
                rec.get("stop_pct"),
                rec.get("horizon_days", DEFAULT_HORIZON),
                rec.get("status", "pending"),
                rec.get("entry_date"),
                rec.get("entry_price"),
                rec.get("stop_level"),
                rec.get("target_level"),
                rec.get("exit_date"),
                rec.get("exit_price"),
                rec.get("gross_ret"),
                rec.get("net_ret"),
                rec.get("benchmark_ret"),
                rec.get("net_excess_bps"),
                rec.get("r_multiple"),
                rec.get("lead_summary"),
                rec.get("lead_url"),
                rec.get("cap_tier") or "mega",
                rec.get("sector") or "Other",
                rec.get("signal_source") or "news",
                rec.get("created_at") or utcnow(),
            ),
        )
        imported += 1
    store.conn.commit()
    return {"path": str(path), "imported": imported, "skipped": skipped}
