# Catalyst Radar — Design & Decision Record

**Owner:** Leye Ajibola · **Status:** DESIGN ONLY — nothing built yet
**Written:** 5 Dec 2026 · **Repo owner:** `donne4real`
**Start condition:** build begins after Project Aso Oke ships (13 Dec 2026)

---

## 1. Purpose

**Plain English (for the portfolio hub):**
> Reads the previous day's financial news and SEC filings, works out what happened and which
> company it affects, then checks on a backtest whether the stocks it flagged actually moved.

**Technical:** A daily batch pipeline that ingests financial news headlines (GDELT DOC 2.0) and
SEC filings (EDGAR), extracts structured events with two interchangeable LLMs, ranks them by a
tunable score, and publishes a watchlist of news-derived candidates — with an offline evaluation
harness that measures the ranking against four baselines on a held-out window.

**What it is not:** not a trading system, not a signal that produces alpha, not advice. It is a
measured, reproducible pipeline whose ranking quality is reported honestly.

---

## 2. Locked decisions

| # | Decision | Value | Rationale |
|---|---|---|---|
| D1 | Goal | **Public portfolio project** (job-facing) | The pivot from BI Architect to ML/AI Engineer needs artifacts showing engineering judgment under measurement, not more app shells. |
| D2 | Signal channels | **SEC EDGAR filings + Google News RSS** (GDELT retained as a backup) | Two noise profiles. Filings are official, free, keyless and precisely timestamped; news adds breadth and volume. **Amended 5 Dec 2026** — GDELT throttles this address with HTTP 429 on every query, so Google News RSS became the primary news source. |
| D3 | Evaluation | **Backtest harness, included** | The single highest-value component. Without it the project is a dashboard; with it, it's defensible. |
| D4 | Universe | **S&P 100** | Large enough for a meaningful cross-section and a real top-decile; small enough to stay per-ticker-queryable on free tiers. |
| D5 | History depth | **Free sources only** | News backtest ~3 months at launch and growing monthly; filings backtest 2+ years immediately. No new spend. |
| D6 | Extraction model | **Two extractors, head-to-head ablation** | An ablation (A vs B) is a stronger artifact than one model. Let the harness pick the winner. |
| D7 | Repo | `donne4real/catalyst-radar` (name not final) | Separate repo + shared library beats merging into MarketSage. |
| D8 | Local path | `OneDrive\Documents\Vibe Coding\Minimax\catalyst-radar\` | Durable location per `portfolio-ops\README.md` §1, alongside the other Minimax projects. Never a session workspace. Moved here from `OneDrive\Documents\catalyst-radar\` on 5 Dec 2026. |
| D9 | Effort cap | ≤3 hrs/wk | Master Development Plan rule: Aso Oke first, everything else ≤3 leftover hrs/wk, zero in high-intensity weeks. |
| D10 | Hosting | **Cloudflare only** | Standing policy from 5 Dec 2026: every new deployment goes to Cloudflare Pages / Workers. Netlify is legacy. |

**Deliberately rejected:**

- *Merge into MarketSage* (`donne4real/MarketSage-Analyzer`) — compositional story is good, but
  merging a batch ETL pipeline with an eval harness into a no-test Streamlit screener means two
  architectures in one repo and two failure modes in one deployment.
- *Personal-only tool* — no public artifact, and the eval harness loses the reason it exists.
- *Paying for historical news now* — defer; revisit if the 3-month news window proves too thin.

---

## 3. Architecture

```
                  06:00 ET cron  (GitHub Actions)
                            │
      ┌─────────────────────┴─────────────────────┐
      │  GDELT DOC 2.0        EDGAR (8-K / 10-Q)  │
      │  broad crawl          2+ yr history        │
      │  3-mo window          keyless              │
      └─────────────────────┬─────────────────────┘
                            ▼
    ingest → normalize → dedupe (title simhash + canonical URL)
                            ▼
    entity resolve (SEC company_tickers.json whitelist + alias table)
                            ▼
    extract ─── A: API small model ──┐
              B: local HF model ────┤ same Pydantic schema; both write to one table
                                    ▼
    score: severity × direction × source_weight × log(1 + distinct_outlets)
                                    ▼
    SQLite ──▶ dashboard (Cloudflare Pages) + JSON feed
      │
      └─▶ eval harness: backtest vs B0–B3 baselines, train/report split
```

### The design insight

**The SEC already classifies the event.** 8-K filings carry item codes in their metadata — 1.01
material agreement, 2.02 results of operations, 5.02 officer/director change, 8.01 other events.
The filings channel therefore needs **no LLM for classification**. Only the *interpretation*
(bullish or bearish, how material) needs one. This roughly halves LLM spend on the filings side
and is a genuine design decision, not an implementation detail.

---

## 4. Data sources (verified 5 Dec 2026)

| Source | Cost | Provides | Limits / gotchas |
|---|---|---|---|
| GDELT DOC 2.0 (`api.gdeltproject.org/api/v2/doc/doc`) | Free, no key | Headline, URL, timestamp, domain; global, 65 languages machine-translated | **No body text.** 75 default / 250 max records per query; 1 request / 5 s; `timespan` min 15 min; ArtList reaches back ~3 months only |
| GDELT Context 2.0 | Free, no key | The *sentence* that matched the query | Rolling 72 h only |
| SEC `data.sec.gov/submissions/CIK##########.json` | Free, no key | Filing history incl. 8-K item codes, ticker↔exchange | Requires `User-Agent: <name> <email>`; stay under 10 req/s |
| SEC full-text search (`efts.sec.gov/LATEST/search-index`) | Free, no key | Full text of filings since 2001 | 2001+ only |
| `sec.gov/files/company_tickers.json` | Free | Authoritative name → ticker → CIK map | "Periodically update, no guarantee of accuracy or scope" |
| Finnhub `/company-news` | Free tier | Ticker-scoped news + summary | North American companies only; published free-tier limits conflict across sources — **verify with a live key** |
| Finnhub `/news-sentiment` | **Premium** | Per-ticker sentiment | Returns `{}` on the free tier (confirmed independently) |
| Alpha Vantage `NEWS_SENTIMENT` | **Premium** | News + sentiment | Free tier is 25 req/day total; endpoint is premium |
| yfinance `.news` / `.history` | Free (unofficial) | Headlines + daily price bars | No body text; unofficial, breaks without warning |

**Consequence:** the two APIs one would naturally reach for are both premium-gated. Sentiment and
event extraction are done here, with our own LLM — which is the ML part of the project anyway,
rather than a wrapper around somebody else's endpoint.

**The one hard constraint that drives scheduling:** GDELT's article list only reaches back three
months. Every day without a collector running is a day of news history permanently unrecoverable.
The filings channel has no such limit, so the filings backtest is available in full from day one
and the news backtest grows month by month from launch.

### What the first build changed (5 Dec 2026)

Two findings from the first real collection, both of which amended the design:

**1. GDELT is throttled harder than documented, so a second news source was added.**
Every GDELT query — every syntax, at 5.5 s and at 12 s spacing, after a 60-second cooldown —
returns HTTP 429: *"Please limit requests to one every 5 seconds."* The endpoint is keyless and
free, but this address is being refused. A collector that depends on one free endpoint is one
throttle away from collecting nothing, so **Google News RSS** (`news.google.com/rss/search`) was
added as a second source and is now the one the corpus depends on. GDELT stays configured and
runs when it is not throttled, because it adds breadth — global outlets, 65 languages.

The GDELT client now **fails fast**: a 429 stops the source for the rest of the run rather than
burning minutes retrying every remaining query.

| Source | Status (5 Dec 2026) | Notes |
|---|---|---|
| SEC EDGAR | Working | 35,982 filings across 100 companies, 1994 → 2026-12-04 |
| Google News RSS | Working | 970 headlines per run across 10 batched queries |
| GDELT DOC 2.0 | **Throttled** (HTTP 429) | Circuit-breaker stops it on the first refusal |

**2. The near-duplicate detector needed a genre filter, not a better threshold.**
The first collection flagged 36 headline pairs as syndicated copies. Reading all 36 showed that
**every false positive was a generated market-data page** — options chains, quote pages, bond
profiles, chart widgets — which share one template and therefore look near-identical to each
other. No overlap threshold separates the two groups: false positives scored as high as 0.833 while
true positives went as low as 0.600. So the fix is a **genre filter** that drops quote pages
before they enter the store, not a tuned threshold.

Measured effect: flagged pairs fell from 36 to 20, and 25 non-news quote pages were dropped. Of
the 20 remaining pairs, all but one are the same story carried by two outlets — near-duplicate
precision rose from roughly 47% to roughly 95%.

This is also the clearest evidence yet that the LLM extraction stage is load-bearing rather than
optional: the raw headline feed contains local crime reports, consumer-lifestyle pieces and
retail stories that merely mention a watched company, and only a relevance filter can tell them
apart from "this company just agreed to be acquired".

---

## 5. Module layout

```
catalyst-radar/
├── pyproject.toml
├── README.md
├── DESIGN.md                    ← this document
├── LICENSE                      (MIT)
├── config/
│   ├── universe.txt             S&P 100 tickers, versioned with an as-of date
│   ├── universe-snapshots/      archived watchlists, one per as-of date
│   └── settings.yaml            rates, windows, form list, source list
├── src/catalyst_radar/
│   ├── config.py                settings + universe loading
│   ├── storage.py               SQLite schema, migrations, insert helpers
│   ├── dedupe.py                exact + near-duplicate detection, widget filter
│   ├── entities.py              SEC ticker → CIK map, ticker spelling variants
│   ├── ingest/
│   │   ├── edgar.py             submissions + 8-K items, User-Agent, <10 req/s
│   │   ├── google_news.py       RSS headlines, publisher-prefix stripping
│   │   └── gdelt.py             ArtList, fail-fast on 429
│   ├── extract/                 ← M4/M5, not built yet
│   │   ├── schema.py            Pydantic Extraction model
│   │   ├── prompt.py            versioned prompts + few-shot examples
│   │   ├── api_extractor.py     extractor A
│   │   ├── hf_extractor.py      extractor B (local model, constrained decoding)
│   │   └── compare.py           A/B agreement report
│   ├── score.py                 severity × direction × source_weight × coverage
│   ├── prices.py                daily bars + forward-return join
│   ├── pipeline.py              daily run orchestration
│   ├── report.py                Markdown digest + JSON feed
│   └── cli.py                   collect / report / counts / universe
├── eval/                        ← M6/M7, not built yet
│   ├── backtest.py              walk the stored window, compute metrics
│   ├── baselines.py             B0 random, B1 mentioned-basket, B2 VADER, B3 SPY
│   ├── metrics.py               hit rate, excess return, IC, coverage, turnover
│   ├── splits.py                train / report window split
│   └── report.py                regenerate results.md + charts
├── data/                        ← git-ignored except data/labeled/
│   ├── catalyst.sqlite          the store: articles, filings, runs
│   ├── cache/                   cached API responses
│   └── labeled/                 hand-labeled extraction sample (~200 articles, committed)
├── tests/                       55 tests
├── scripts/
│   ├── snapshot_universe.py     refresh the S&P 100 watchlist
│   ├── run_daily.py             collect, without installing
│   └── cr.py                    any command, without installing
└── .github/workflows/
    ├── daily.yml                cron 06:00 ET
    └── eval.yml                 on demand + weekly
```

### Hosting — Cloudflare only

Standing policy from 5 Dec 2026: **every deployment for this project goes to Cloudflare.** No
Netlify anywhere.

| Piece | Host | Why |
|---|---|---|
| Dashboard | **Cloudflare Pages** (`catalyst-radar` project) | Static HTML/JS, no build step — matches the portfolio's no-build convention, and `_headers` / `_redirects` cover cache rules and 301s |
| Daily pipeline | **GitHub Actions cron** | The scheduled run writes to the repo; it does not need a host of its own |
| Secrets | **GitHub repo secrets** (`CLOUDFLARE_API_TOKEN`, `CLOUDFLARE_ACCOUNT_ID`, the LLM provider key) | Same pattern as the seven sibling repos — no `NETLIFY_*` secrets, and no key in the repo or in any OneDrive folder |
| Data store | **SQLite in the repo workflow** for the published snapshot; the collector's own store stays local | A Cloudflare Pages site is static — it serves the exported dashboard, not a live database |

A Pages project must exist before the deploy workflow can target it:
`wrangler pages project create catalyst-radar --production-branch=main`.

---

## 6. Extraction contract

```python
class Extraction(BaseModel):
    ticker: str | None            # must exist in the S&P 100 whitelist
    company_name: str | None
    event_type: Literal["mna", "earnings", "guidance", "regulatory",
                        "product", "litigation", "management",
                        "dividend", "other"]
    direction: Literal["bullish", "bearish", "neutral", "uncertain"]
    severity: Literal[1, 2, 3]    # 3 = material
    quoted_sentence: str          # must be a verbatim substring of the source
    source_url: str
    published_at: datetime
    confidence: float             # 0..1
```

**Two hard guards, both deterministic and cheap — applied after the model returns:**

1. **Ticker whitelist.** Any `ticker` not in the S&P 100 file is rejected outright.
2. **Verbatim quote check.** `quoted_sentence` must be a substring of the source text. A quote
   that does not appear is a fabrication — fail the row.

These two checks catch hallucinated tickers and invented quotes at the gate, without trusting the
model's own confidence score. "Not relevant to this company" is expressed as `ticker: null`, which
is a valid, expected outcome — not an error.

**Extractor B** (local model): a small instruction-tuned model (Qwen3-8B or Llama-3.1-8B class)
running on the existing HF ZeroGPU setup, with JSON-schema-constrained decoding (Outlines) so it
emits the schema natively instead of hoping for valid JSON.

---

## 7. 8-K item codes → event_type (deterministic, no LLM)

| Item | Meaning | Maps to |
|---|---|---|
| 1.01 | Entry into a material definitive agreement | `mna` / `other` |
| 2.02 | Results of operations and financial condition | `earnings` |
| 3.01 | Notice of delisting or failure to satisfy listing rules | `regulatory` |
| 5.02 | Departure / election of directors and officers | `management` |
| 7.01 | Regulation FD disclosure | `other` |
| 8.01 | Other events | `other` |

---

## 8. Scoring

```
priority = severity × direction_score × source_weight × log(1 + distinct_outlets)
```

| Term | Values |
|---|---|
| `severity` | 1, 2, 3 from the extractor (8-K materiality maps to 3) |
| `direction_score` | bullish `+1`, bearish `−1`, neutral `0`, uncertain `0.2` (discounted) |
| `source_weight` | SEC 8-K `1.0`, tier-1 press release `0.9`, major outlet `0.7`, aggregator `0.3` |
| `coverage` | `log(1 + n)` where n = distinct outlets covering the same event — a story carried by six outlets is likelier real than a one-off |

**Abstention.** Rows below a floor are dropped, not displayed. A system that says "nothing
material happened today" is more credible than one that always returns ten names. Coverage rate is
reported as a metric, because a system that abstains 90% of the time is honest but useless.

Weights are tuned **only on the train window**.

---

## 9. Evaluation design

### Baselines

| | Baseline | What it proves |
|---|---|---|
| B0 | Random pick from the tickers mentioned that day | The floor |
| B1 | Equal-weight basket of every ticker mentioned | "Mentioned" ≠ "opportunity" |
| B2 | VADER headline sentiment, top decile | The naive-sentiment bar |
| B3 | Buy-and-hold SPY across the same window | "Is this better than the index?" |
| SYS-A | Full system, extractor A | |
| SYS-B | Full system, extractor B | |

### Metrics

- Top-decile **directional hit rate** at 1-day and 5-day horizons
- Mean **excess return** of the top decile vs SPY, in bps, with bootstrap confidence intervals
- **Information coefficient** — rank correlation between priority score and next-day return
- **Coverage** — share of days producing at least one signal
- **Turnover** of the recommended basket (high turnover means the signal is noise)
- **Extraction quality** — precision/recall on the committed hand-labeled sample; A vs B
  agreement rate; schema-validity rate; cost and latency per extractor

### Two details that separate a rigorous harness from a convincing-looking one

1. **Noise band.** A 0.3% move is not a directional call. Moves inside the band count as misses.
   Without this the hit rate is inflated by noise.
2. **Train / report split.** Weights tuned on the train window (e.g. Jan–Aug 2026), results
   reported on a disjoint window (e.g. Sep–Nov 2026). Never tune and report on the same months.

### Honest reporting

Whatever the outcome, it goes in the README — including the case where SYS-A does not beat B2.
The Aso Oke precedent (a fine-tune that failed its pre-registered gate, published as a field
report) is the credibility pattern this project should match.

---

## 10. Build order — 12–14 sessions at ≤3 hrs/wk

### Build status (5 Dec 2026)

**M0, M1 and the ingest half of M3 are built and working.** The corpus exists and is growing.

| # | Milestone | Sessions | Status |
|---|---|---|---|
| M0 | Repo skeleton, LICENSE, settings, versioned S&P 100 snapshot | 1 | ✅ **Done** — 101 securities, as-of 2026-12-05, snapshot archived |
| M1 | EDGAR ingestion → SQLite. No LLM. 8-K events only. | 1 | ✅ **Done** — 35,982 filings, 100 companies, 1994-01-10 → 2026-12-04 |
| M2 | Price join + forward-return builder | 1 | ⬜ Not started |
| M3 | GDELT ingestion + dedupe + headline extraction | 2 | ◐ **Half done** — dedupe built and measured; extraction is M4 |
| M4 | Extraction schema, Pydantic validation, verbatim guard, extractor A | 2 | ⬜ Not started — **next** |
| M5 | Extractor B + A/B agreement report ← the ablation | 1 | ⬜ Not started |
| M6 | Scoring + backtest over the stored window | 2 | ⬜ Not started |
| M7 | Baselines + metrics + train/report split | 2 | ⬜ Not started |
| M8 | Dashboard + daily cron | 2 | ⬜ Not started |
| M9 | README, results.md, limitations, hub card, demo | 1 | ⬜ Not started |

**What the corpus holds right now:** 35,982 8-K filings (32 years, full SEC history, every one
carrying its item codes) and 868 distinct news headlines from the last day, with 20 syndicated
copies flagged and 25 generated quote pages filtered out. 55 tests pass.

**The next milestone is M2 + M4** — the price join, then the extraction contract and extractor A.
Extraction is the first stage that needs an LLM, so it needs an API key decision (D6: extractor A
is a small API model, extractor B a local model on the existing ZeroGPU setup).

| # | Milestone | Sessions | Depends on Aso Oke? |
|---|---|---|---|
| M0 | Repo skeleton, LICENSE, settings, versioned S&P 100 snapshot | 1 | No |
| M1 | EDGAR ingestion → SQLite. No LLM. 8-K events only. | 1 | No |
| M2 | Price join + forward-return builder | 1 | No |
| M3 | GDELT ingestion + dedupe + headline extraction | 2 | No |
| M4 | Extraction schema, Pydantic validation, verbatim guard, extractor A | 2 | Partly |
| M5 | Extractor B + A/B agreement report ← the ablation | 1 | Partly |
| M6 | Scoring + backtest over the stored window | 2 | Yes |
| M7 | Baselines + metrics + train/report split | 2 | Yes |
| M8 | Dashboard + daily cron | 2 | No |
| M9 | README, results.md, limitations, hub card, demo deploy | 1 | Yes |

Started 15 Dec 2026 → roughly **mid-January 2027**.

**M0–M2 have no dependency on the LLM work and no dependency on the Aso Oke freeze.** They are the
opportunity-cost-sensitive part, because the news history they collect decays and cannot be
recovered later. M1–M2 also deliver a working 8-K event tracker as a standalone shippable
sub-project.

**Protect M6 and M7.** They look the most deferrable and are the highest-value — which is exactly
why time pressure kills them. A shipped dashboard with no evaluation is worth less than a plain
repo with one.

---

## 11. Risk register

| Risk | Likelihood | Mitigation |
|---|---|---|
| Backtest shows no real signal | **High** | A finding, not a failure. Publish it with the ablation showing where (if anywhere) the LLM layer beats B2 |
| GDELT throttles or returns non-JSON | High | Cache responses to disk; retry with backoff; treat as an expected failure mode |
| Entity resolution errors | High | Whitelist constraint + verbatim quote check + explicit `null` |
| Free-tier quota changes mid-run | Medium | Every source sits behind an interface; all free tiers have paid equivalents |
| LLM cost overrun | Low–Med | Cache by content hash; ~100 tickers × ~50 articles/day; batch API where available |
| Scope overrun | High | Ship M0–M4 + a minimal M8 before touching eval; publish incrementally |
| Aso Oke slips past 13 Dec | Medium | The project does not start until Aso Oke ships, regardless |
| Universe drift (S&P 100 membership changes) | Medium | Snapshot with an as-of date in `config/universe.txt`; never silently change mid-backtest |

---

## 12. Compliance (required for any public build)

- Call them **news-derived watchlist candidates**, never buy or sell signals.
- Every row links to its source; a human must be able to verify each one in seconds.
- Store title, URL, our own extraction and the quoted sentence. **Do not redistribute article
  bodies.**
- Visible "not investment advice" line on the dashboard and in the README.
- Respect `robots.txt` and each publisher's terms when fetching anything.
- EDGAR requires a descriptive `User-Agent` with a contact address, and under 10 req/s.

---

## 13. Portfolio placement

Per `portfolio-ops\README.md` §3 and §3a: plain language changes the **label**, never the
**value**; a project that has not launched must not be `live`.

**Draft hub card** (`assets/js/projects.js`) — status is `soon`, not `live`, until the dashboard
is deployed:

```js
{
  id: "catalyst-radar",
  kind: "Reads yesterday's news and SEC filings",
  desc: "Works out what happened and which company it affects, then checks on a backtest whether the stocks it flagged actually moved.",
  tags: ["LLM structured extraction", "ablation", "information coefficient",
         "baseline comparison", "EDGAR", "GDELT", "Python", "SQLite", "Cloudflare Pages"],
  status: "soon",
  statusLabel: "Building — starts after Aso Oke ships",
  links: { repo: "https://github.com/donne4real/catalyst-radar" }
}
```

Metrics labels on the hub must use plain words — "did the flagged stocks actually move", not
"directional hit rate" — while the precise numbers stay in the repo and the results document.

**Order of operations for the hub:** the project is added to `PROJECT-INDEX.md` and
`DEPLOYMENT-PLAN.md` only once the repo exists; the hub card goes live only when the dashboard is
deployed. Bump the `?v=` cache string whenever `projects.js` changes, including copy-only changes.

---

## 14. Open items — not yet decided

- **Repo name**: `catalyst-radar` vs `news-signal` (working title is Catalyst Radar).
- **Local model for extractor B**: Qwen3-8B vs Llama-3.1-8B — decided by the M5 ablation, not now.
- **API provider for extractor A** — *resolved 5 Dec 2026 as an open decision for the owner.*
  The desktop app's `minimax` provider cannot be used from a standalone script: its configured
  `apiKey` is a 6-character placeholder and the real credential is injected at runtime by the
  `agent.minimax.io/mavis` gateway, so the built-in `llm-call` skill and any project script get
  `HTTP 401 — token is required`. A real provider key is needed.
  **Recommendation: Google AI Studio** — the free tier publishes 200 requests/minute and
  10,000 requests/day, which comfortably covers ~900 headlines a day, needs no card, and
  supports native JSON schema output. Gemini 2.5 Flash and 2.5 Pro are deprecated and now route
  to Gemini 3.8 Flash and 3.5 Flash-Lite respectively, so target the current Flash model rather
  than the 2.5 name in older examples. The key goes in as a GitHub repo secret, never in the repo.
  *The extractor does not depend on native structured output either way* — prompt for JSON,
  validate with Pydantic, and let the two deterministic guards do the rest.
- **Where the collector's store lives** — the run is scheduled but the SQLite file has to survive
  between runs. Options: keep it local and push a compressed copy, or move the store to Cloudflare
  D1 (the account and the `bible-app` pattern already exist, and it matches the Cloudflare-only
  hosting policy). D1 is the better answer once the dashboard ships; local-first is the right
  answer until then.
- **Actual free-tier quota** for Finnhub — published limits conflict across sources; verify with a
  live key before relying on it. (Not currently needed — GDELT is the source that would have used
  it, and it is throttled.)
- **S&P 100 snapshot date** — taken at M0 and versioned. Current: 2026-12-05.
- Whether to ever pay for deeper news history, once the 3-month window's results are known.
- **Google News link resolution** — the RSS feed gives `news.google.com` redirect URLs, not the
  publisher's own URL. Resolving them (one request each, with caching) would make the published
  links land on the source article rather than a redirect.

---

## 15. Change log

| Date | Change |
|---|---|
| 5 Dec 2026 | Initial design. Decisions D1–D9 locked through discussion. Nothing built. |
| 5 Dec 2026 | **D10 added** — hosting policy: Cloudflare only. Netlify is legacy; the dashboard is a Cloudflare Pages project and the pipeline runs on GitHub Actions with repo secrets. |
| 5 Dec 2026 | Project moved to `OneDrive\Documents\Vibe Coding\Minimax\catalyst-radar\`, alongside the other Minimax projects. All 37 files verified hash-identical; `git fsck` clean; history and remote unchanged. |
| 5 Dec 2026 | **First working increment shipped.** M0 (skeleton, settings, versioned S&P 100 snapshot), M1 (EDGAR 8-K ingestion with full SEC history and item-code classification) and the ingest half of M3 (two news sources, exact + near-duplicate detection, market-data widget filter). D2 amended — Google News RSS added as the primary news source because GDELT throttles this address with HTTP 429. 55 tests pass. Corpus: 35,982 filings and 868 headlines. |
