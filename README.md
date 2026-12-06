# Catalyst Radar

> **Status: design locked, nothing built yet.** The design and every decision behind it were
> settled on 5 Dec 2026. Build starts after Project Aso Oke ships on 13 Dec 2026.
> This repository currently contains [`DESIGN.md`](DESIGN.md) and nothing else.

---

## What it will do

**In plain English:** It reads the previous day's financial news and SEC filings, works out what
happened and which company it affects, then checks on a backtest whether the stocks it flagged
actually moved.

Three things in that sentence do the work:

1. **It reads two kinds of source.** Financial news headlines (GDELT), and official SEC filings
   (EDGAR). Filings are free, official, precisely timestamped, and — importantly — the SEC already
   classifies what each filing is about, so the system only has to *interpret* them, not classify
   them.
2. **It turns prose into structured data.** A language model pulls out which company is involved,
   what kind of event it is, whether it looks good or bad for the business, and how serious it
   is. Two different models do this so they can be compared against each other.
3. **It measures itself.** The part that makes it trustworthy: a backtest harness that checks the
   system's top picks against four baselines, on a window the scoring was never tuned on.

## Why the evaluation is the actual product

A news-to-stocks pipeline that just produces a list of tickers is a weekend project. The same
pipeline with a committed baseline, a held-out test window and published numbers — including the
numbers where it loses — is an engineering artifact.

So the design commits to comparing against:

| | Baseline | What it tests |
|---|---|---|
| B0 | A random pick from the stocks mentioned that day | The floor |
| B1 | An equal-weight basket of every stock mentioned | "Mentioned" is not "opportunity" |
| B2 | Plain sentiment scoring on the headline | The naive baseline |
| B3 | Buy-and-hold SPY over the same window | "Is this better than the index?" |

plus two decisions the harness makes for itself:

- **A noise band.** A 0.3% move is not a directional call. Moves that small count as misses,
  because counting them as wins inflates the hit rate.
- **A train / report split.** Scoring weights are tuned on one set of months and measured on a
  completely different set. Tuning and reporting on the same months is the easiest way to
  manufacture a result that isn't real.

If the system does not beat the naive baseline, that gets published too.

## How it will work

```
06:00 ET cron (GitHub Actions)
     │
     ├── GDELT DOC 2.0   → headlines        (free, no key)
     └── SEC EDGAR       → 8-K / 10-Q filings (free, no key)
              │
     ingest → dedupe → resolve company name → ticker
              │
     extract (two LLMs, one schema, compared head-to-head)
              │
     score: severity × direction × source weight × coverage
              │
     SQLite → dashboard (Cloudflare Pages) + JSON feed
              │
     eval harness: backtest vs B0–B3, train/report split
```

Two guards stop the model from making things up, and both are deterministic rather than
trust-based: a ticker must exist in the S&P 100 list the system holds, and any sentence the model
quotes must appear **verbatim** in the source text.

## Data sources (all free, no API key required)

| Source | Provides | Limit |
|---|---|---|
| GDELT DOC 2.0 | Headlines, URLs, timestamps, source domain | No article body; history reaches back ~3 months |
| GDELT Context 2.0 | The sentence matching the query | Rolling 72 hours |
| SEC `data.sec.gov` | Filing history, 8-K item codes, ticker mapping | Needs a `User-Agent` with a contact; under 10 req/s |
| SEC full-text search | Full text of filings since 2001 | 2001 onward |
| `company_tickers.json` | Company name → ticker → CIK | Updated periodically, not guaranteed complete |
| yfinance | Daily price bars | Unofficial |

## What it will not do

- It is **not investment advice** and will not print buy or sell calls. Output is a ranked list of
  news-derived candidates, each one linking to its source so a human can check it in seconds.
- It will not redistribute article text — only titles, links, and the system's own extraction.
- It will not claim to produce returns. The published numbers are what the ranking actually
  achieved, whatever they are.

## Scope

S&P 100 · US equities · news plus filings · daily batch · two LLMs · one evaluation harness ·
hosted on **Cloudflare Pages** (no Netlify).

## Further reading

[`DESIGN.md`](DESIGN.md) — the full design and decision record: locked decisions with rationale
and the three rejected alternatives, module layout, the extraction schema, the 8-K item mapping,
the scoring formula, the evaluation design, a session-by-session build order, and the risk
register.

## Licence

MIT.
