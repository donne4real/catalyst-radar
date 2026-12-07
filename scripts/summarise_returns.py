"""What actually happened after these events.

The measured returns, summarised. These are descriptive statistics: how many
events, what the average move was, how much of it beat the benchmark, and
how often the move was big enough to count as a directional call at all.

**The noise band.** A move smaller than 0.3% is not a directional call. Moves
inside the band count as misses, because counting them as wins inflates the
hit rate — that is the difference between a measurement and a flattering
one.

    python scripts/summarise_returns.py --channel filing
    python scripts/summarise_returns.py --channel news --horizon 5
    python scripts/summarise_returns.py --group ticker --limit 15
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from catalyst_radar.config import load_settings  # noqa: E402
from catalyst_radar.storage import Store  # noqa: E402

NOISE_BAND = 0.003   # 0.3%


def rows_for(store, channel: str, horizon: int, extractor: str | None):
    if channel == "filing":
        sql = (
            "SELECT r.ret, r.benchmark_ret, r.event_date, r.ticker, f.event_type AS label"
            " FROM event_returns r JOIN filings f ON f.id = r.source_id"
            " WHERE r.source_kind = 'filing' AND r.horizon = ?"
        )
        params = [horizon]
    else:
        sql = (
            "SELECT r.ret, r.benchmark_ret, r.event_date, r.ticker, e.direction AS label,"
            " e.event_type AS event_type"
            " FROM event_returns r JOIN extractions e"
            "   ON e.source_id = r.source_id AND e.extractor = r.extractor"
            " WHERE r.source_kind = 'news' AND r.horizon = ?"
        )
        params = [horizon]
    if extractor:
        sql += " AND r.extractor = ?"
        params.append(extractor)
    return store.conn.execute(sql, params).fetchall()


def statistics(rows, band: float) -> dict:
    """The summary of one group."""
    returns = [row["ret"] for row in rows if row["ret"] is not None]
    if not returns:
        return {"n": 0}

    excess = [
        row["ret"] - row["benchmark_ret"]
        for row in rows
        if row["ret"] is not None and row["benchmark_ret"] is not None
    ]
    moved = [value for value in returns if abs(value) > band]
    positive = [value for value in returns if value > 0]

    summary = {
        "n": len(returns),
        "mean_bps": sum(returns) / len(returns) * 10_000,
        "median_bps": sorted(returns)[len(returns) // 2] * 10_000,
        "excess_bps": (sum(excess) / len(excess) * 10_000) if excess else None,
        "beat_benchmark": (sum(1 for value in excess if value > 0) / len(excess)) if excess else None,
        "moved_share": len(moved) / len(returns),
        "positive_share": len(positive) / len(returns),
        "mean_abs_bps": sum(abs(value) for value in returns) / len(returns) * 10_000,
    }
    return summary


def directional_hit_rate(rows, band: float) -> tuple[int, int, float | None]:
    """For the news channel: did the stock move the way the model said?

    The model gave a direction. A move inside the noise band is not a
    directional call, so it counts as a miss.
    """
    hits = 0
    decided = 0
    for row in rows:
        direction = row["label"]
        if direction not in ("positive", "negative"):
            continue
        ret = row["ret"]
        if ret is None:
            continue
        decided += 1
        if abs(ret) <= band:
            continue
        if (direction == "positive" and ret > 0) or (direction == "negative" and ret < 0):
            hits += 1
    return hits, decided, (hits / decided if decided else None)


def print_table(title: str, groups: dict) -> None:
    print(f"\n{title}")
    print(f"{'group':<14} {'n':>7} {'mean bps':>10} {'excess bps':>11} {'beat SPY':>9} "
          f"{'moved':>7} {'up':>6}")
    print("-" * 70)
    for label, summary in groups.items():
        if not summary["n"]:
            continue
        excess = summary["excess_bps"]
        beat = summary["beat_benchmark"]
        print(f"{label:<14} {summary['n']:>7} {summary['mean_bps']:>10.1f} "
              f"{(f'{excess:.1f}' if excess is not None else '—'):>11} "
              f"{(f'{beat:.1%}' if beat is not None else '—'):>9} "
              f"{summary['moved_share']:>6.1%} {summary['positive_share']:>6.1%}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--channel", default="filing", choices=["filing", "news"])
    parser.add_argument("--horizon", type=int, default=1)
    parser.add_argument("--extractor", default=None)
    parser.add_argument("--group", default=None,
                        choices=["event_type", "ticker", "direction"],
                        help="event_type for filings, direction for news, ticker for either.")
    parser.add_argument("--band", type=float, default=NOISE_BAND,
                        help="The noise band. Moves inside it count as misses.")
    parser.add_argument("--limit", type=int, default=20)
    args = parser.parse_args()

    settings = load_settings()
    with Store(settings.db_path()) as store:
        rows = rows_for(store, args.channel, args.horizon, args.extractor)

    if not rows:
        print("Nothing measured yet. Run: catalyst-radar prices join")
        return 1

    overall = statistics(rows, args.band)
    print(f"channel: {args.channel}   horizon: {args.horizon} day(s)   "
          f"noise band: {args.band:.1%}")
    print(f"events measured: {overall['n']}")

    groups: dict = {}
    if args.group == "ticker":
        buckets: dict = {}
        for row in rows:
            buckets.setdefault(row["ticker"], []).append(row)
        for ticker, bucket in sorted(buckets.items(), key=lambda kv: -len(kv[1]))[: args.limit]:
            groups[ticker] = statistics(bucket, args.band)
    elif args.channel == "news" and args.group != "event_type":
        buckets = {}
        for row in rows:
            buckets.setdefault(row["label"] or "unknown", []).append(row)
        for label, bucket in buckets.items():
            groups[label] = statistics(bucket, args.band)
    else:
        buckets = {}
        for row in rows:
            buckets.setdefault(row["label"] or "unknown", []).append(row)
        for label, bucket in sorted(buckets.items(), key=lambda kv: -len(kv[1])):
            groups[label] = statistics(bucket, args.band)

    print_table("By group", groups)
    print(f"\nAll events: mean {overall['mean_bps']:.1f} bps, "
          f"excess {overall['excess_bps']:.1f} bps, "
          f"{overall['moved_share']:.1%} moved beyond the band, "
          f"{overall['positive_share']:.1%} up")

    if args.channel == "news":
        hits, decided, rate = directional_hit_rate(rows, args.band)
        if decided:
            print(f"Directional hit rate (the model's own call): {hits}/{decided} = {rate:.1%}"
                  f"  — moves inside the {args.band:.1%} band count as misses")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
