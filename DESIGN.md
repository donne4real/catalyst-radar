# Catalyst Radar — Design & Decision Record

**Owner:** Leye Ajibola · **Status:** Full market-wide discovery, Personal Trading Cockpit, Stage-2 Deep
Catalyst Briefs, paper-trade ledger, and walk-forward evaluation harness are live.
**Written:** 5 Dec 2026 · **Last updated:** 13 Dec 2026 (review sync) · **Repo owner:** `donne4real`
**Start condition:** build begins after Project Aso Oke ships (13 Dec 2026) — *overridden by the
owner on 5 Dec 2026, who asked for the build to start now*

---

## 1. Purpose

**Plain English (for the portfolio hub):**
> Reads the previous day's financial news and SEC filings, works out what happened and which
> company it affects, then checks on a backtest whether the stocks it flagged actually moved.

**Technical:** A daily batch pipeline that ingests financial news headlines (GDELT DOC 2.0) and
SEC filings (EDGAR), extracts structured events with two interchangeable LLMs, ranks them by a
tunable score, and publishes a watchlist of news-derived candidates — with an offline evaluation
harness that measures the ranking against five baselines on a held-out window.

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
                  06:17 UTC cron  (GitHub Actions)
                            │
      ┌─────────────────────┴─────────────────────┐
      │  Google News RSS       EDGAR (8-K)         │
      │  primary news source   32 yr history       │
      │  keyless               keyless             │
      └─────────────────────┬─────────────────────┘
                            ▼
    ingest → normalize → dedupe (exact + near-duplicate + widget filter)
                            ▼
    corpus/headlines.jsonl  ← the durable record, committed to the repo
                            ▼
    candidate match (watchlist names + aliases) → which companies are named
                            ▼
    extract ─── A: Gemini free tier ──┐
              B: local HF / ZeroGPU ──┤ one Pydantic schema; both write to one table
                                       ▼
    guards: ticker on the watchlist · quotation verbatim in the source
                                       ▼
    score: severity × direction × source_weight × log(1 + distinct_outlets)
                                       ▼
    SQLite ──▶ dashboard (Cloudflare Pages) + JSON feed
      │
      └─▶ eval harness: backtest vs B0–B4 baselines, train/report split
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

### What the second build measured (5 Dec 2026)

The extraction stage was built and then measured against the real corpus before any model was run
on it (`scripts/measure_candidates.py`).

**802 of 868 headlines (92.4%) name at least one watched company. 66 name none.** The named ones are
mostly noise:

| Headline | Watchlist match | What it actually is |
|---|---|---|
| "Amazon Listed a 2-story Tiny Home With a Bright, Airy Layout—Plus a Full Kitchen and 2 Balconies Under $45K" | AMZN | a house listing *on* Amazon |
| "Lamoni residents want answers after Amazon packages go undelivered" | AMZN | a local delivery complaint |
| "'Vought Rising' Trailer: 'The Boys' Prequel Sets Amazon Release Date and Drops Super-Charged Footage" | AMZN | a streaming trailer |
| "Why Did Accenture Stock Jump?" | ACN | a real catalyst that names no cause |

So the matching step is **candidate generation, not judgement** — it is cheap, deterministic and
auditable, and it produces false candidates on purpose. The model's job is the part that cannot be
written as a rule: is this a *mention* or an *event*, and what did it say?

Three consequences for the design:

1. **The LLM stage is load-bearing, with a measured number behind it.** A regex pipeline that
   filtered on company names would flag the first three headlines above as catalysts.
2. **A headline can be a catalyst without naming a cause** (the Accenture line). The model has to
   cope with low information, and its own confidence has to be allowed to be low — which is why
   `confidence` is recorded but never used as a gate.
3. **The 66 headlines that name nobody are not wasted.** They are the market-wide channel: index
   moves, rates, macro shocks. They get their own prompt, which can only answer "macro event" or
   "not an event" — and the guard requires `ticker: null` for a macro answer.

### What the backfill changed (8 Dec 2026)

The corpus was **not** six weeks old. It was eight dense days: 3,336 of its 3,405 headlines were
December, 65 were November and 4 were earlier. The daily collector asks Google News for `when:1d`,
so the corpus begins on the day the job starts — and the job started in December.

That mattered because the evaluation's news split is frozen at **November 2026 (train) and
December 2026 (report)**, and the harness refuses to fit a ranker below 200 measurable train
events. The November train window held 32. It could never have reached 200, because the window is
in the past and nothing collects history. So the channel where the language model actually does
the work was not measurable, and the published result was the filings channel alone — a
statistical model over the SEC's own item codes, with no model in the loop.

**What the feed can actually reach.** The `when:` operator takes `7d`, `14d`, `30d`, `45d`, `60d`,
`1y` — but **not `1m`**, which returns an empty feed. And the RSS feed caps each query at 100
items, so the collector's batching is the real limit: ~25 company names OR'd into one query share
one 100-item cap. Asking **per company** gives each company its own 100 items across the window.
Measured on ten companies: `when:30d` returned ~49 November headlines each, `when:45d` ~44 each
and reached back past 1 November, which is the window the split actually needs.

**The backfill.** `scripts/backfill_news.py --when 45d` asks one query per company and stores what
comes back with `collection = 'backfill'`, so the corpus records which rule each headline came
under and the CI's rebuild from the file keeps that record. The November train window went from
**65 headlines to 5,191**. The split was not moved, and nothing was tuned: the window was
pre-registered before any of this data existed.

**What a backfill is not.** It is a *sample*, not a complete history — Google returns its most
relevant 100 items per company per window. So the news measurement is reported twice: once on the
backfilled corpus alone, where the train and report windows share one collection rule, and once on
the whole corpus. If the two disagree, the disagreement is the finding.

---

## 5. Module layout

```
catalyst-radar/
├── pyproject.toml
├── README.md
├── USER-GUIDE.md                plain-English morning routine, verdict/metric guide & push setup
├── DESIGN.md                    ← this document
├── LICENSE                      (MIT)
├── config/
│   ├── universe.txt             S&P 100 tickers (101), versioned with an as-of date
│   ├── universe-sp400.txt       S&P 400 MidCap tickers (400), swept daily in CI
│   ├── universe-sp900.txt       Combined S&P 900 tickers (903), selectable via CATALYST_UNIVERSE_FILE
│   ├── my_watchlist.txt         personal priority tickers tracked alongside active universe
│   ├── universe-snapshots/      archived watchlists, one per as-of date
│   ├── source_tiers.txt         publisher tier weights (SEO/retail-churn domains demoted to 0.2)
│   └── settings.yaml            rates, windows, form list, source list
├── src/catalyst_radar/
│   ├── config.py                settings + universe/personal-watchlist loading + cap-tier tagging
│   ├── storage.py               SQLite schema, migrations, insert helpers (incl. insider_trades, sec_signals, paper_trades)
│   ├── dedupe.py                exact + near-duplicate detection, widget filter
│   ├── triage.py                deterministic upstream pre-LLM noise triage (with high-signal FDA/M&A/offering override)
│   ├── entities.py              SEC ticker → CIK map + O(1) reverse CIK lookup
│   ├── candidates.py            which watched companies a headline names
│   ├── corpus.py                durable JSONL corpus (headlines, extractions, returns, sec_signals, paper_trades)
│   ├── filing_text.py           EDGAR HTML → plain text + Exhibit 99.1 press-release discovery, cached on disk
│   ├── secrets.py               key from the environment or a key file
│   ├── market.py                OHLCV technical context, SPY regime, $3/$2M/$150M liquidity floor & active-ticker lookup
│   ├── premarket.py             keyless Yahoo range=1d live quotes (--live-quotes) + session-aware ATR-relative gap guards
│   ├── setups.py                Morning Action Board: 1 dossier/ticker, offering veto, Buy/Wait/Avoid verdicts, sector warnings
│   ├── brief.py                 Stage-2 disk-cached Gemini Deep Catalyst Briefs (Grade A/B/C) on shortlisted setups only
│   ├── notify.py                silence-by-default mobile push alerts (ntfy.sh / Discord / Telegram)
│   ├── paper.py                 zero-lookahead Paper-Trade Ledger (cap-tier & signal-source breakdowns)
│   ├── ingest/
│   │   ├── edgar.py             submissions + 8-K items, User-Agent, <10 req/s
│   │   ├── edgar_signals.py     Form 4 open-market buys (issuer-CIK guarded), Schedule 13D, S-3/424B5/424B3/S-1/F-3 dilution
│   │   ├── sec_firehose.py      market-wide SEC EDGAR EFTS firehose (all ~6,000+ US issuers)
│   │   ├── wires.py             GlobeNewswire + FDA primary press-release RSS feeds with [TICKER] tagging
│   │   ├── google_news.py       RSS headlines, publisher-prefix stripping
│   │   └── gdelt.py             ArtList, fail-fast on 429
│   ├── extract/                 ← M4/M5, built 5 Dec 2026; actionability fields added 9 Dec 2026
│   │   ├── schema.py            Pydantic Extraction model (incl. is_recap, materiality, surprise, time_horizon), lenient JSON parsing
│   │   ├── prompts.py           news prompt + filing prompt (8-K + Exhibit 99.1)
│   │   ├── guards.py            ticker whitelist + verbatim quote checks
│   │   ├── runner.py            the loop over the corpus, one per channel
│   │   └── providers/
│   │       ├── gemini.py        extractor A — Gemini on the AI Studio free tier
│   │       └── hf_zero.py       extractor B — local model or a ZeroGPU space
│   ├── score.py                 the fixed priority score + the fitted ranker
│   ├── prices.py                daily bars + forward-return join
│   ├── pipeline.py              daily run orchestration
│   ├── report.py                Morning Action Board + Markdown digest (`digest.md`)
│   ├── publish.py               static dashboard exporter (7 JSON feeds: board, paper, events, summary, evaluation, extraction, features)
│   ├── sources.py               publisher tier → source weight
│   ├── coverage.py              how many outlets carried the same story
│   ├── mentions.py              which companies a headline names, and when
│   ├── eval/                    ← M6/M7, built 7 Dec 2026; Phase 3 boosted/selective added 9 Dec 2026
│   │   ├── splits.py            train / report windows, and why they are there
│   │   ├── metrics.py           hit rate, excess return, IC, coverage, turnover
│   │   ├── baselines.py         B0 random, B1 mentioned-basket, B2 VADER, B3 index, B4 equal-weight watchlist
│   │   ├── features.py          vectorised zero-lookahead 34-feature Catalyst × OHLCV × SPY Regime cache
│   │   ├── boosted.py           pure-NumPy O(N) Histogram Depth-2 GBDT (ATR-norm target) + inner-train abstention
│   │   ├── backtest.py          walk-forward loop, permutation tests, out-of-sample archetype breakdown
│   │   ├── prices.py            price lookups for the baseline baskets
│   │   ├── runner.py            fit on train, report on report (SYS-FIXED, SYS-LEARNED, SYS-BOOSTED, SYS-SELECTIVE)
│   │   ├── decompose.py         what each feature is worth — train window only
│   │   └── report.py            render results.md
│   └── cli.py                   discover / collect / sec-signals / extract / prices / board / paper / notify / corpus / report / publish / eval / features / ablate / counts
├── corpus/
│   ├── headlines.jsonl          durable headline record, committed
│   ├── extractions.jsonl        durable extraction record, committed
│   ├── returns.jsonl            durable event-return record, committed
│   ├── sec_signals.jsonl        durable Form 4 / 13D / dilution signal record, committed
│   └── paper_trades.jsonl       durable Paper-Trade Ledger record, committed
├── site/                        ← Cloudflare Pages static dashboard (no build step)
│   ├── index.html, app.js, styles.css
│   └── data/                    board.json, paper.json, events.json, summary.json, evaluation.json, extraction.json, features.json
├── data/                        ← git-ignored except data/labeled/
│   ├── catalyst.sqlite          the store: articles, filings, extractions, sec_signals, paper_trades, runs
│   ├── cache/                   cached API responses and filing text
│   └── labeled/                 hand-labeled extraction sample (~200 articles, committed)
├── labels/                      ← the hand-labelled sample and the shared A/B sample
│   ├── labelled.jsonl           50 headlines labelled by hand against a stated protocol
│   ├── sample.txt               the shared sample both extractors read
│   └── ab_sample.txt            the 300-headline sample the ablation runs on
├── tests/                       349 tests (347 offline/sandbox + 2 home-dir key tests)
├── scripts/
│   ├── snapshot_universe.py     refresh S&P 100 / S&P 400 / S&P 500 / S&P 900 watchlists
│   ├── run_premarket.py         zero-delay local 08:15 ET / 09:45 ET pre-market runner
│   ├── measure_candidates.py    how many headlines name a watched company
│   ├── backfill_news.py         per-company news history, for the frozen train window
│   ├── run_extractor_b.py       extractor B's pilot and full run
│   ├── run_daily.py             collect, without installing
│   └── cr.py                    any command, without installing
└── .github/workflows/
    ├── daily-collect.yml        Mon–Fri market-aligned crons (13:05, 14:45, 21:15 UTC) — collect, signals, extract, paper, publish, deploy
    ├── eval.yml                 on demand + twice a week
    └── deploy.yml               manual Cloudflare Pages deploy for hand edits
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

**As built (5 Dec 2026; extended with optional actionability fields 9 Dec 2026)** — `src/catalyst_radar/extract/schema.py`:

```python
class Extraction(BaseModel):
    relevant: bool = False
    ticker: Optional[str] = None        # must exist in the active watchlist whitelist
    company: Optional[str] = None
    event_type: Literal["earnings", "guidance", "mna", "management", "regulatory",
                        "product", "litigation", "financing", "macro", "other"]
    direction: Literal["positive", "negative", "neutral", "unclear"]
    confidence: float = 0.0             # the model's own, recorded but not trusted
    quoted_sentence: str = ""           # must be a verbatim span of the source
    summary: str = ""
    # Optional actionability metadata (backward-compatible defaults for older rows)
    is_recap: Optional[bool] = None     # true if backward-looking recap / "why X moved"
    materiality: Optional[Literal["high", "medium", "low"]] = None
    surprise: Optional[Literal["beat", "miss", "in_line", "none", "unclear"]] = None
    time_horizon: Optional[Literal["immediate", "near_term", "long_term", "unclear"]] = None
```

**Two hard guards, both deterministic and cheap — applied after the model returns:**

1. **Ticker whitelist.** Any `ticker` not in the S&P 100 file is rejected outright.
2. **Verbatim quote check.** `quoted_sentence` must appear in the source text. A quote that does not
   appear is a fabrication — fail the row. A quote that is the whole source is also rejected, unless
   the source is under 40 characters and there is nothing shorter to select.

These two checks catch hallucinated tickers and invented quotes at the gate, without trusting the
model's own confidence score. "Not relevant to this company" is expressed as `relevant: false`,
which is a valid, expected outcome — not an error.

**The guards are not a safety net bolted on afterwards; the prompt asks for the quotation on
purpose.** A model that has to produce a verbatim span of the source is much harder to hallucinate
with, because the span has to exist. The guard then checks that it does.

**A rejected row is still stored**, with the guard that rejected it and why. How often each extractor
trips a guard is one of the numbers the ablation reports.

**Extraction runs on headlines, not article bodies.** The RSS feed gives a headline and a
`news.google.com` redirect; the publisher's own text is not fetched. A quotation is therefore
checked against the headline. The consequence is honest and worth stating: **a story whose company
is named only in the body is not attributed**, because the headline does not name it. See §4 for the
size of that effect.

**Extractor A — Gemini on the Google AI Studio free tier** (decided 5 Dec 2026). Free tier publishes
200 requests/minute and 10,000 requests/day, which covers ~900 headlines a day with room to spare, and
needs no card. The key is read from `GEMINI_API_KEY` or from `~/.catalyst-radar/gemini_api_key.txt`,
sent in the `x-goog-api-key` header, and never appears in a URL, a log line or an error message.
Model: `gemini-3.8-flash` (or `gemini-3.5-flash-lite`). The deprecated `gemini-2.5-flash` and
`gemini-2.5-pro` are not used — they silently re-route, which would make the ablation a comparison
of two models other than the one named.

**Extractor B** (a second model): an instruction-tuned model run either through a local
`transformers` pipeline or, as chosen on 7 Dec 2026, on a Hugging Face ZeroGPU Space
(`space/`) reached with `gradio_client`. The Space default is `Qwen/Qwen2.5-7B-Instruct`,
set by the `MODEL_ID` Space variable — a 7B model rather than a 1.5B one, because a
frontier model compared with a very small one would confound model family with model
capability. Exercised live on 8 Dec 2026 (`donne4real/catalyst-radar-extractor`, private,
`zero-a10g`) over the full 300-headline shared sample (299 paired with Extractor A; see
`reports/ablation.md`).

**8-K filing extraction includes Exhibit 99.1** (added 9 Dec 2026): `filing_text.py` inspects the
filing's EDGAR `index.json` directory to locate and append **Exhibit 99.1** earnings/guidance press
releases to the cover 8-K text before LLM extraction, because Item 2.02 / 7.01 cover sheets rarely
contain the actual financial numbers. Extracted 8-K filings feed directly into `setups.py` alongside
news and SEC structural signals.

**The extractor does not depend on native structured output.** JSON is prompted for, parsed leniently
(fenced blocks and surrounding prose are tolerated), validated with Pydantic, and then handed to the
guards. Gemini's `responseSchema` is available behind a flag, but the pipeline does not require it.

### What the first live run changed (5 Dec 2026, 30 real headlines)

The first call to the real model found three things that no amount of reading the documentation would
have. All three are now fixed and covered by tests.

**1. `maxOutputTokens` covers the model's *thinking*, not just its answer.** Gemini 3.8 Flash spent
**397 thinking tokens** on a single one-headline judgement — more than the answer itself. With the
cap at 500, the budget ran out mid-JSON and the reply came back unparseable:

```
{"relevant": false, "ticker": null, "event_type": "other", "direction
```

`usageMetadata` tells the whole story: `promptTokenCount 422`, `thoughtsTokenCount 397`,
`candidatesTokenCount 84`, `totalTokenCount 903`. The cap is now **2048**, and thinking tokens are
counted and reported separately rather than being invisible.

**2. "Unsure" arrives as `null`, and Pydantic's validators run *after* type checking.** A model that
answers `"event_type": null, "direction": null, "quoted_sentence": null` is not being ill-formed — it
is being unsure, and "unsure" has a value in this vocabulary (`other`, `unclear`, an empty quotation).
But a `str` field with the value `null` fails validation *before* a default-mode validator ever runs,
so those replies were being counted as `invalid_schema`. The validators moved to `mode="before"`, and
`_coerce` maps `null` onto the fallback values.

**3. The model quotes the whole headline 73% of the time — and that is an honest quote.** The first
design rejected a quotation as long as the source, on the reasoning that a model echoing everything
has quoted nothing in particular. Against the live model that rule was wrong: 22 of 30 replies quoted
the entire headline, and every one of them was genuinely in the source. The rule was inverted. A
whole-source quotation now **passes**, and is **counted** (`echo_whole`) instead of rejected. The
guard keeps the one job it is actually good at: catching a quotation that is *not* in the source.

**The live numbers, 30 headlines from the last three days:**

| | |
|---|---|
| Requests | 30, no retries, no errors |
| Replies that would not parse | **0** (was 1 in 3 before the fixes) |
| Flagged as events | **8** (26.7%) |
| Rows rejected by a guard | **0** |
| Fabricated quotations | **0** |
| Quoted the whole headline | 22 (73%) |

Eight events, read by hand: Boeing's 737 Max fuselage delays (product/negative, 0.95), an Intel
Hyper-Threading bug affecting 12th–14th Gen chips (product/negative, 0.75), Nvidia under regulatory
scrutiny (regulatory/negative, 0.75), Amazon slowing two NYC warehouses under a council bill
(regulatory/negative, 0.75), Qualcomm's Firewheel coprocessor hitting thermal limits in 86 seconds
(product/negative, 0.85). Each quotation is verbatim in its headline, and each classification is one
a reader would agree with.

### Incremental persistence — the daily job must read only what is new

**The problem this solves.** A headline window of one day means roughly 900 new headlines a day.
Reading every headline every day would be ~900 requests a day *per day of history* — against a
free tier that allows **10,000 requests a day**. By the end of the month the daily run would be
asking for hundreds of thousands of requests a day, and the key would simply stop working.

**The fix.** The extraction row is keyed by `(source key, extractor)`: the headline's `title_hash`
for news, the accession number for filings. Row ids are *not* usable as the key — they differ
between the local store and a fresh checkout, so a file keyed on them would re-read everything.

| File | Holds | Keyed on |
|---|---|---|
| `corpus/headlines.jsonl` | the headline record | `title_hash` |
| `corpus/extractions.jsonl` | the extraction record | `source_key` + `extractor` |

Both are append-only, both are committed, and the SQLite store is rebuilt from them at the start of
every run. The daily job is then:

```
restore headlines + extractions → collect → extract → export → commit
```

After the restore, a headline **with** an extraction row is not pending. Only the headlines that
have never been read are.

**Verified against the live model, on a store rebuilt from the two files alone:**

| Check | Result |
|---|---|
| Headlines restored from the file | 933 |
| Extraction rows restored | 50 (**0 orphans** — every row found its headline) |
| Already-read headlines offered again | **0** of 50 |
| A full rerun over a settled store | **0 attempted, 0 requests** |
| One new headline arrives | **1 attempted, 1 request, 1 usable** |
| The run after that | **0 attempted, 0 requests** |
| The file grew by | exactly **1** row |

The first scheduled run backfills the backlog that has not been read yet; every run after that
reads only the day's new headlines.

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

## 8. Scoring, Morning Action Board, and Paper-Trade Ledger

Four backtest scorers are built and reported side by side, plus a conviction-ranked daily
**Morning Action Board** and simulated **Paper-Trade Ledger** for live operation.

**1. The fixed score (`SYS-FIXED`)** — the formula the design starts from (unfitted control):

```
priority = severity × direction_score × source_weight × log(1 + distinct_outlets)
```

| Term | Values |
|---|---|
| `severity` | 1, 2, 3, **derived from the event type** (earnings / a deal / regulatory → 3; guidance / management / product / financing → 2; macro / other → 1) |
| `direction_score` | bullish `+1`, bearish `−1`, neutral `0`, uncertain `0.2` (discounted) |
| `source_weight` | SEC 8-K `1.0`, tier-1 press release `0.9`, major outlet `0.7`, aggregator `0.3`, demoted SEO/retail-churn outlets (`Motley Fool`, `Benzinga`, `Simply Wall St`, `TipRanks`, `Stocktwits`, `24/7 Wall St`, `Zacks`, `Trefis`, etc.) `0.2` — from `config/source_tiers.txt` |
| `coverage` | `log(1 + n)` where n = distinct outlets covering the same story — clustered by title overlap, a shared company and a three-day window |

**Severity is derived, not asked for.** The design originally had the extractor supply it. Deriving
it from the event type costs nothing, is identical on both channels, and — the deciding argument —
keeps the corpus stable, so the measurement does not move when the prompt changes. Asking the model
for optional `materiality` / `surprise` / `is_recap` metadata augments the daily Action Board
without breaking backward compatibility on historical rows.

**2. The linear learned score (`SYS-LEARNED`)** — an L2-regularised logistic regression over the 18
catalyst/source features, fitted on the train window only, estimating the chance the stock beats
the index by more than the noise band. The regularisation strength is chosen from `{0.1, 1, 10}` on
the train window.

**3. The boosted Catalyst × Market ranker (`SYS-BOOSTED`)** *(added 9 Dec 2026)* — a pure-NumPy
O(N) Histogram Depth-2 GBDT (`eval/boosted.py`, 60 trees, L2 = 5.0) trained on **34 zero-lookahead
features** (`eval/features.py`: catalyst fields × daily OHLCV indicators × SPY broad-market regime
× pairwise interactions) predicting **ATR-normalized excess returns** instead of raw bps.

**4. Selective abstention (`SYS-SELECTIVE`)** *(built 9 Dec 2026)* — pairs `SYS-BOOSTED` with a
conviction threshold tuned strictly on a chronological 75/25 inner split of the train window. Days
where no candidate clears the threshold are skipped, and every executed pick is evaluated **net of
10 bps round-trip slippage**. On the 2020–2026 5-day filings window, `SYS-SELECTIVE` trades 27.2%
of days (490 picks) for **+30.0 bps net** (+40.0 bps gross, 95% CI [−5.0, +64.6], weekly
block-permutation **p = 0.031** vs null mean +8.1 bps); on 1-day filings it remains a null
(−11.4 bps net, p = 0.822). Every scorer is fitted, tuned, and thresholded on the train window
only; the report window is never touched.

**5. Morning Action Board (`setups.py`) & Paper-Trade Ledger (`paper.py`)** *(added 9 Dec 2026)* —
for live daily decisions, headlines, extracted 8-K/Exhibit 99.1 filings, and SEC structural signals
(Form 4 buys, 13D activists, S-3/424B5 dilution alerts) are clustered into **one dossier per
ticker**, scrubbed by deterministic recap/transcript/ex-dividend/distant-rumor/chatter filters,
joined with OHLCV technical context (`market.py`) and live pre-market quotes (`premarket.py`), and
assigned to 4 buckets: `actionable_long` (0–8 max market-wide, each with plain-English Buy verdict, entry trigger, `1.5× ATR` stop, `2:1` target, Stage-2 Deep Catalyst Brief, and ATR-relative gap guard), `watchlist`, `avoid`, and `filtered_noise`. Every actionable setup is audited forward in `paper.py` (`next-open` +5 bps
entry, intraday `1.5× ATR` stop-outs, `2:1` target exits, 5-day time exit -5 bps, persisted in
`corpus/paper_trades.jsonl` and `site/data/paper.json`).

---

## 9. Evaluation design

### Baselines

| | Baseline | What it proves |
|---|---|---|
| B0 | Random pick from the tickers mentioned that day | The floor |
| B1 | Equal-weight basket of every ticker mentioned | "Mentioned" ≠ "opportunity" |
| B2 | VADER headline sentiment, top decile | The naive-sentiment bar |
| B3 | Buy-and-hold SPY across the same window | "Is this better than the index?" |
| B4 | Equal-weight basket of the whole watchlist, held | "Is this about the events, or about the weighting?" |
| SYS-A | Full system, extractor A | |
| SYS-B | Full system, extractor B | |

**B4 is the control for the weighting question.** B0 and B1 are both equal-weighted baskets of the
names the corpus mentions, so both come out ahead of a cap-weighted index over the same years
whether or not the events chose well. B4 measures that explanation on its own: an equal-weighted
basket of the whole watchlist, built from the store's own bars, held over the same window and
entered on the same rule the baselines in that channel use. If B4 lands near B0 and B1, their
number was about the way the basket was built and not about the events, and the only number left
that could be about the events is the system's own margin over B0.

**What B4 is not.** It is not a claim about equal-weight investing. The watchlist is today's
membership, so a basket built from it carries that survivorship; it is the S&P 100, not the
S&P 500; and it is measured against a cap-weighted index. It answers one question about this
project's own numbers — how much of what the baselines and the system report is simply the
watchlist — and the basket's own volatility, its correlation with the index and its daily member
count are published beside it so the series can be checked rather than trusted.

### Metrics

- Top-decile **directional hit rate** at 1-day and 5-day horizons
- Mean **excess return** of the top decile vs SPY, in bps, with bootstrap confidence intervals
- **Information coefficient** — rank correlation between priority score and next-day return
- **Coverage** — share of days producing at least one signal
- **Turnover** of the recommended basket (high turnover means the signal is noise)
- Extraction quality — precision/recall on the committed hand-labeled sample; A vs B
  agreement rate; schema-validity rate; cost and latency per extractor

### Four details that separate a rigorous harness from a convincing-looking one

1. **Noise band.** A 0.3% move is not a directional call. Moves inside the band count as misses.
   Without this the hit rate is inflated by noise.
2. **Train / report split.** Weights tuned on the train window, results reported on a disjoint
   window. Never tune and report on the same months.
3. **The permutation test.** The bootstrap interval asks whether the result differs from zero. The
   permutation test asks the harder question: whether the *selection* beats a random selection of
   the same size. The picks are fixed — they come from the scores, which do not depend on the
   returns — and the returns are shuffled across every candidate in the window and handed back to
   the picks. (Shuffling among the picks alone would leave their mean unchanged and prove nothing;
   the first version of this harness did exactly that, and the p-value it produced was 0.998 on a
   result of 6.0 bps — a number that looks significant until you notice the null mean was also
   6.0.)
4. **The power check.** The harness is run against synthetic data with a planted edge and against
   synthetic data without one. On the planted market the same select → evaluate → permute code
   recovers the edge (hit rate above 55%, p below 0.05); on the empty market it reports a null.
   This is in the test suite, so "no edge found" is a measurement rather than an untested guess.

### The splits as they are

| Channel | Train | Report | Why |
|---|---|---|---|
| Filings | 2004-01-01 → 2019-12-31 | 2020-01-01 → 2026-12-31 | Sixteen years to tune, seven to report. The report window covers the pandemic, the 2022 drawdown and the rate shock, so the number is not read off a quiet market. |
| News | 2026-11-01 → 2026-11-30 | 2026-12-01 → 2026-12-31 | The split was frozen before the corpus existed. The daily collector asks Google News for `when:1d`, so the corpus starts on the day the job starts — it began in December, and the November train window held **65 headlines and 32 measurable events**, which could never reach the 200 the harness needs because nothing collects history. November was therefore **backfilled** on 8 Dec — the same per-company queries with a wider `when:` window, which took it to 5,191 headlines. The window itself was not moved. |

**The filings channel carries the evaluation, because it is the one with the history.** The news
channel's train window held 32 measurable events before the backfill; the harness refuses to fit
anything below 200 (a regression with eighteen features fitted on thirty rows is a memory, not a
ranker) and says so in the report rather than publishing a number that would move every time the
corpus grew. The label is derived from the size of the window rather than from the channel's
name, so it changes by itself when the corpus grows: a window that produced fewer than twenty
picks is a preview, whatever channel it is.

**The two news windows are not collected the same way, and the report says so.** November was
backfilled — one `when:45d` query per company, which returns Google's most relevant 100 items for
that company over the window, so it is a *sample* of November rather than the complete flow. The
report window (December) was collected the way the system actually collects: `when:1d`, every
day, committed. So the corpus now records which rule each headline came under
(`collection = 'daily'` or `'backfill'`), and the news measurement is reported twice: once on the
backfilled corpus alone, where both windows share one collection rule, and once on the whole
corpus. If the two disagree, the disagreement is the finding.

**The picks are not independent, and the statistics now admit it.** The same company files again
next week and the market moves in runs, so a bootstrap that resamples picks one at a time and a
permutation that shuffles returns across the whole window both treat a thousand picks as a
thousand unrelated observations. Two dependence-aware statistics are published next to the plain
ones, and both can only be harder to beat: a **clustered bootstrap** that resamples whole
companies, and a **block permutation** that permutes returns *within* a trading week, so the
market's runs stay intact.

### The entry rule is the same for the system and the baselines

The baselines get the **earliest mention time** for each name on the day, and the same rule the
system's own events get: a name mentioned before 16:00 Eastern is tradable at that day's close, a
name first mentioned later is not. Neither side is advantaged by the rule, and the baselines are
not measured on names the system never looked at — they are measured on everything the corpus
mentions, which is the harder comparison.

### Honest reporting

Whatever the outcome, it goes in the README — including the case where SYS-A does not beat B2.
The Aso Oke precedent (a fine-tune that failed its pre-registered gate, published as a field
report) is the credibility pattern this project should match.

**What the harness does not do.** It does not chart anything (`eval/report.py` writes markdown,
not images). And it does not abstain: there is no score floor below which the system declines to
publish a pick.

**What the ranker itself is doing.** `catalyst-radar features` answers a question the harness
cannot: not "does the ranking beat the baselines" but "which of its features is doing the work".
Each of the eighteen features is measured by **leaving it out** and refitting the whole model,
and the train window's top-decile objective is measured before and after. The report window is
never touched by it — a decomposition on the held-out window would be a second look at the only
window that counts, spent on a picture instead of on a measurement. Each contribution carries a
paired, day-level interval, because the difference between two selections is not a number
without one. The measurement is checked against planted data the same way the harness is checked:
the same code finds a feature that was planted and reports null when there is nothing to find.

**What the harness measures about the model itself.** The "extraction quality" row of the metrics
table is filled in. `catalyst-radar score-labels` scores one extractor against the 50 hand-labelled
headlines, and `catalyst-radar publish` writes the result to `site/data/extraction.json`, so the
dashboard carries the model's own accuracy and not only the ranking's. Extractor A measures
precision **90.9%** (10/11), recall **90.9%** (10/11) and the right company **90.9%** (10/11).
Eleven true events is a small sample — one headline being judged differently moves the rate by
several points — so the counts are published next to the rates.

**Why that matters for reading the headline result.** The filings channel's events come from the
SEC's own item codes, so the published null is a statistical model over event types and **the
language model is not in that loop**. Without the extraction-quality number the page would show a
null about a model that never ran.

### What the first measurement says (7 Dec 2026)

The price join went live and the event channel was measured for the first time. **The headline
number is a null result, and it is the right first result.**

**The filings channel.** The SEC's item codes start in **2004** — earlier 8-Ks carry no items, so
the window is 22 years, not 32. Material filings (`earnings`, `mna`, `management`, `regulatory`),
1-day horizon, entry at the close of the next trading day after the filing:

| Event type | n | Mean move | Excess over SPY | Beat SPY |
|---|---:|---:|---:|---:|
| earnings | 8,553 | **+2.8 bps** | −1.3 bps | 48.2% |
| management | 6,195 | +7.2 bps | +4.6 bps | 49.7% |
| mna | 2,823 | +5.9 bps | +0.3 bps | 49.2% |
| regulatory | 356 | −4.3 bps | −7.0 bps | 48.0% |

**No event type carries a directional edge.** A share of these filings beating the index, at
48–50%, is a coin flip.

**But the market does move.** 82% of these filings were followed by a move larger than the 0.3%
noise band — a median absolute move of ~1%. The dispersion is enormous; the *average* is not
predictable. And that is close to mechanical: good news and bad news of the same type cancel out,
so an event *type* on its own cannot carry direction. This is exactly why the project's value has
to come from the extraction — which reads the direction out of the text — and then from the
*ranking*, measured against the baselines on a held-out window. That is M6/M7, and it is not done.

**The news channel.** 359 events flagged so far, of which **121 are measurable** — the rest need
the market to close on the days they point at. On that small sample the directional hit rate is
**48/103 = 46.6%**, below a coin flip. That is reported rather than buried: the sample is days
old and far too small to mean anything, but it is also not evidence of an edge.

**What this does not say.** None of these numbers are the system's performance. They are the
event channel measured on its own, with no ranking, no train/report split and no baselines. The
project's claim is not "events move stocks" — it is "this pipeline's ranking beats B0–B4 on a
window it was not tuned on". That measurement does not exist yet.

---

## 10. Build order — 12–14 sessions at ≤3 hrs/wk

### Build status (5 Dec 2026, second increment)

**M0, M1, M3-ingest and M4 are built. M5 is written but not exercised against a live endpoint.**

| # | Milestone | Sessions | Status |
|---|---|---|---|
| M0 | Repo skeleton, LICENSE, settings, versioned S&P 100 snapshot | 1 | ✅ **Done** — 101 securities, as-of 2026-12-05, snapshot archived |
| M1 | EDGAR ingestion → SQLite. No LLM. 8-K events only. | 1 | ✅ **Done** — 35,982 filings, 100 companies, 1994-01-10 → 2026-12-04 |
| M2 | Price join + forward-return builder | 1 | ✅ **Done** — 103 tickers, 1,026,850 daily bars (1970 → 2026-12-07), keyless Yahoo chart API; the first measurement is in §9 |
| M3 | News ingestion + dedupe + headline extraction | 2 | ◐ **Ingest done** — two sources, dedupe built and measured; the extraction half is M4 |
| M4 | Extraction schema, Pydantic validation, verbatim guard, extractor A | 2 | ✅ **Done** — schema, prompts, guards, Gemini client, runner, CLI, 119 tests |
| M5 | Extractor B + A/B agreement report ← the ablation | 1 | ◐ **The report and the Space are written; the model has not run.** `catalyst-radar ablate` measures schema-validity, guard-acceptance, agreement on company / event type / direction (with κ) and precision/recall against the hand-labelled sample; `catalyst-radar score-labels` scores one extractor against those 50 labels with no second model needed (extractor A: precision 90.9%, recall 90.9%, right company 90.9% — 10/11 each, on 11 true events). The Space (`space/`) is a Gradio app on ZeroGPU answering the same prompt with the same JSON contract, with the model on CUDA at module level, and the two halves are checked against each other by a contract test that reads the Space's own source (and is itself mutation-checked). **Not yet run against a live endpoint** — creating the Space needs a Hugging Face write token, and no token is on this machine |
| M6 | Scoring + backtest over the stored window | 2 | ✅ **Done** — the fixed priority score and the fitted ranker (an L2 logistic regression), the walk-forward loop, `catalyst-radar eval`, 200 tests |
| M7 | Baselines + metrics + train/report split | 2 | ✅ **Done** — B0–B4, the noise band, the split (filings 2004–2019 / 2020–2026; news Nov / Dec 2026), a bootstrap interval, a permutation test and a power check. **The result is a null and it is published** |
| M8 | Dashboard + daily cron | 2 | ✅ **Done** — the dashboard is live at `radar.leyesapps.com` (static Cloudflare Pages, no server, no build step); the daily job publishes the day's events and the counts, the weekly job writes the measurement, and a deploy workflow puts the site up |
| M9 | README, results.md, limitations, hub card, demo | 1 | ✅ **Done** — the README, the results and the hub card are all up; the hub card carries the measured result, which is a null published as one |

**What the corpus holds right now:** 35,982 8-K filings (32 years, full SEC history, every one
carrying its item codes) and 1,336 distinct news headlines, with 35 syndicated copies flagged and
25 generated quote pages filtered out. 270 tests pass.

**What the evaluation stage adds:** the fixed score and the fitted ranker, the walk-forward
selection loop, five baselines, the metrics, the train/report split, the permutation test, the
power check — and `results.md`.

**The next milestone is M5's live exercise** — the extractor B Space is written but has never been
run against a live endpoint, because creating it needs a Hugging Face write token. When the token
arrives the order is fixed: create the Space, run the 10-headline pilot, read the measured
seconds-per-headline and JSON-validity rate, size the full run against the 40 GPU-min/day PRO
quota from that measurement, then run the full sample and produce the real ablation report.

**What is already measured, and needs no quota.** `python scripts/run_extractor_b.py --dry-run`
resolves the shared sample against the real store and prints what a run would read, without a
single call. On the current store: the 300 sample keys resolve to **300 real headlines** — none
lost to duplicates — and all **50** of the hand labels are inside them, so the ablation's
precision and recall will be computable on the same 50 headlines extractor A was scored on. The
dry run also showed that the **newest** ten headlines contain **none** of the hand labels, which
is why a pilot can be pointed at the labelled ones instead (`--labelled 12`: twelve headlines,
three of them real events). The pilot **measures** — time, JSON validity, quota — and does not
**choose**: the model is picked from the timing and the validity rate, never from the pilot's
accuracy against the labels, because those labels are the evaluation set and choosing on them
would be choosing on the answer.

| # | Milestone | Sessions | Depends on Aso Oke? |
|---|---|---|---|
| M0 | Repo skeleton, LICENSE, settings, versioned S&P 100 snapshot | 1 | No |
| M1 | EDGAR ingestion → SQLite. No LLM. 8-K events only. | 1 | No |
| M2 | Price join + forward-return builder | 1 | No |
| M3 | News ingestion + dedupe + headline extraction | 2 | No |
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
| Aso Oke slips past 13 Dec | Medium | The build was started early at the owner's request; the scope cap still holds — ≤3 hrs/wk of leftover effort |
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

## 14. Open items — status & remaining decisions

- **Repo name** — *decided:* `donne4real/catalyst-radar`, live at `radar.leyesapps.com`.
- **API provider for extractor A** — *resolved 5 Dec 2026:* Google AI Studio free tier (`GEMINI_API_KEY` live locally and in GitHub Actions secrets).
- **Extractor B's model and endpoint** — *resolved 8 Dec 2026:* private HF ZeroGPU Space (`donne4real/catalyst-radar-extractor`, `zero-a10g`, default `Qwen/Qwen2.5-7B-Instruct`) created and run over the full 300-headline shared sample (`reports/ablation.md`).
- **Where the collector's store lives** — *resolved local-first:* committed JSONL corpus files (`corpus/{headlines,extractions,returns,sec_signals,paper_trades}.jsonl`) rebuilt into SQLite per CI run. Cloudflare D1 remains an optional future upgrade if multi-writer persistence is ever needed.
- **Abstention & slippage** — *resolved 9 Dec 2026:* `SYS-SELECTIVE` built with inner-train conviction-threshold abstention and 10 bps round-trip slippage in `eval/boosted.py` and `eval/backtest.py`, plus live Paper-Trade Ledger in `paper.py`.
- **Watchlist expansion** — *snapshots ready 9 Dec 2026:* S&P 100 (`101`) remains default; S&P 400 MidCap (`config/universe-sp400.txt`, 400) and combined S&P 900 (`config/universe-sp900.txt`, 903) are committed and selectable via `CATALYST_UNIVERSE_FILE`. *Open:* whether to switch the scheduled CI run to S&P 400/900 once news-channel quota and run-time budgets are measured.
- **Actual free-tier quota** for Finnhub — not currently needed (Google News RSS + SEC EDGAR + Yahoo chart API cover the pipeline keyless).
- **Whether to ever pay for deeper news history**, once the live multi-month news window accumulates enough trading days for a real held-out news backtest.
- **Google News link resolution** — the RSS feed gives `news.google.com` redirect URLs, not the publisher's own URL. Resolving them (one request each, with caching) remains an open quality-of-life improvement.

---

## 15. Change log

| Date | Change |
|---|---|
| 5 Dec 2026 | Initial design. Decisions D1–D9 locked through discussion. Nothing built. |
| 5 Dec 2026 | **D10 added** — hosting policy: Cloudflare only. Netlify is legacy; the dashboard is a Cloudflare Pages project and the pipeline runs on GitHub Actions with repo secrets. |
| 5 Dec 2026 | Project moved to `OneDrive\Documents\Vibe Coding\Minimax\catalyst-radar\`, alongside the other Minimax projects. All 37 files verified hash-identical; `git fsck` clean; history and remote unchanged. |
| 5 Dec 2026 | **First working increment shipped.** M0 (skeleton, settings, versioned S&P 100 snapshot), M1 (EDGAR 8-K ingestion with full SEC history and item-code classification) and the ingest half of M3 (two news sources, exact + near-duplicate detection, market-data widget filter). D2 amended — Google News RSS added as the primary news source because GDELT throttles this address with HTTP 429. 55 tests pass. Corpus: 35,982 filings and 868 headlines. |
| 5 Dec 2026 | **Second increment: the extraction stage (M4) and the durable corpus.** The extraction schema, prompts, the two deterministic guards, the watchlist matcher, the Gemini free-tier client, the runner and the CLI commands `extract` / `extract-status` / `corpus export\|import` are written and tested — **119 tests pass**. The collector now runs daily on GitHub Actions and commits `corpus/headlines.jsonl`, so the news history no longer decays. Measured on the real corpus before any model ran on it: **92.4% of headlines name a watched company, and most of those are mentions rather than events** — the number that makes the model stage load-bearing rather than optional. The Gemini key is the one outstanding input. |
| 5 Dec 2026 | **Provider decided:** Google AI Studio free tier for extractor A (200 req/min, 10,000 req/day, no card). Extractor B's model and endpoint are still open. |
| 5 Dec 2026 | **First live extraction run.** The Gemini key arrived (saved outside the repo, then set as the `GEMINI_API_KEY` repo secret via stdin, never in argv). 30 real headlines: 30 requests, 0 errors, 0 unparseable replies, 8 events flagged, **0 guard rejections, 0 fabricated quotations**. The live run found three real bugs, now fixed and covered by tests: `maxOutputTokens` counts the model's *thinking* tokens (397 of them on one headline) and a 500-token cap truncated the answer mid-JSON; `null` for a `str` field failed Pydantic validation because the validators ran after type checking; and the anti-echo rule wrongly rejected the model's whole-headline quotations (22 of 30 replies), which are honest — a whole-source quotation now passes and is counted instead. |
| 5 Dec 2026 | **Incremental extraction persistence.** The extraction row is keyed by `(source key, extractor)` — `title_hash` for news, accession number for filings — because row ids differ between the local store and a fresh checkout. `corpus/extractions.jsonl` holds the record; `catalyst-radar extractions export\|import` reads and writes it; the daily job restores it before extracting, so a headline that has been read is never offered again. Verified on a store rebuilt from the two files alone: 933 headlines and 50 rows restored, **0 orphans**, **0** already-read headlines offered again, a full rerun **0 requests**, one new headline **1 request**, the next rerun **0 requests**, the file grew by exactly 1 row. Without this the daily job would ask for ~900 requests × every day of history against a 10,000-request daily ceiling. 125 tests pass. |
| 7 Dec 2026 | **The price join (M2), and the project's first measurement.** Prices come from the Yahoo chart API — keyless, no account, one request per ticker returns the whole history (103 tickers, 1,026,850 daily bars, 1970 → 2026-12-07). The entry rule is chosen from the publication timestamp: news before 16:00 ET is tradable at that day's close, later news at the next trading day's close, filings at the next trading day's close. Today's unfinished session is excluded from every measurement. **The first result is a null one, published as such: across 17,838 material SEC filings (the item codes start in 2004, so 22 years), no event type beats the index — earnings +2.8 bps mean / −1.3 bps excess / 48.2% beat SPY, management +7.2 / +4.6 / 49.7%, mna +5.9 / +0.3 / 49.2%, regulatory −4.3 / −7.0 / 48.0%. 82% of filings were still followed by a move beyond the 0.3% noise band, so the market moves a lot; the direction just is not predictable from the event type, which is close to mechanical (good and bad news of the same type cancel) and is exactly why the ranking has to be measured against the baselines on a held-out window — M6/M7, not done. The news channel has 121 measurable events so far and a 46.6% directional hit rate, reported rather than buried. The daily job now fetches a price window that follows the corpus, measures what the flagged stocks did, and commits `corpus/returns.jsonl`. |
| 7 Dec 2026 | **M5: the second extractor, written and checked but not yet run.** Extractor B is a Hugging Face **ZeroGPU Space** (`space/`) — a Gradio app that answers the same prompt as extractor A with the same JSON contract, reached with `gradio_client`. Three decisions are recorded in the code: the **model is a Space variable**, so the pilot can change it without a rebuild; the **default is `Qwen/Qwen2.5-7B-Instruct`**, because a frontier model compared with a very small one would confound model family with model capability — two competent models that disagree is a finding about the task, a weak model that disagrees is a finding about the weak model; and the **Space is private**, because an evaluation endpoint should not be open to callers. The **system prompt is its own argument**, so the small model gets a real system role exactly as extractor A gets — otherwise the ablation would be measuring the nudge rather than the model. The **sample is shared**: 300 headlines drawn with a fixed seed from extractor A's *read set*, so both models answer the same sources and the draw cannot favour either. Two live-call bugs were found by reading the client library rather than by running it: `gradio_client` renamed `hf_token` to `token` in 2.x (the old call would have raised `TypeError` on the first paid request), and Gradio stores `api_name` verbatim while the client asks for `"/" + name`, so the Space must declare the bare name `predict` or the client looks for `//predict` and finds nothing. Both are now covered by **a contract test that reads the Space's own source with `ast`** — the endpoint name the Space declares is the one the client asks for, the components are wired in the order the client sends them, the model is loaded at module level and never inside the `@spaces.GPU` call, and the model default in the code is the one the docs name. The contract test is itself **mutation-checked**: `scripts/mutation_check.py` breaks the Space four ways on purpose and confirms the suite notices each one (it caught one test that could not fail, which was fixed). The Space **has never run**: creating it needs a Hugging Face **write** token, and none is on this machine. **266 tests pass.** |
| 7 Dec 2026 | **M6 and M7: the ranking and the evaluation harness.** The fixed priority score from §8 and a fitted ranker — an L2-regularised logistic regression over the same features — sit side by side, and the harness measures both against B0 (a random name mentioned that day, averaged over 200 draws), B1 (every name mentioned, equally weighted), B2 (VADER sentiment, top decile) and B3 (the index over the same window). The split is 2004–2019 to tune on and 2020–2026 to report on for filings — the report window deliberately covers the pandemic, the 2022 drawdown and the rate shock — and November to December 2026 for news. Two decisions were forced by the data and are now policy: **the harness refuses to fit anything below 200 measurable events in the train window** (the news channel has 32, and a regression with eighteen features fitted on thirty rows is a memory, not a ranker), and **the permutation test shuffles the returns across the whole window rather than among the picks** — the first version shuffled among the picks, which cannot change their mean, and returned p = 0.998 on a 6.0 bps result whose null mean was also 6.0. A **power check** is part of the test suite: on synthetic data with a planted edge the same code recovers it (hit rate > 55%, p < 0.05), and on synthetic data without one it reports a null. **The result is a null, published as such:** on seven held-out years the learned ranking returned +6.0 bps against the index over one day (95% interval [−3.0, +15.4], permutation p = 0.21) while the mentioned-basket returned +2.1 bps and a random pick +1.1 bps; over five days +24.3 bps against the basket's +14.2 bps (interval [2.9, 45.2], permutation p = 0.13). The ranking is ahead of every baseline and none of it is established. **What the null is about matters:** the filings channel's events come from the SEC's item codes, so the model that was measured is a statistical model over event types — the language model sits in the news channel, whose corpus was **[corrected 8 Dec 2026: not six weeks old — it was eight dense days, 3,336 of its 3,405 headlines from December; the figure was wrong when written]** and whose report window produced 3 top-decile picks, a placeholder rather than a measurement. The extractor's own direction calls were right 40% of the time on 70 measurable news events — below a coin flip on a sample too small to mean anything, published now rather than later. 200 tests pass. |
| 7 Dec 2026 | **The dashboard: two structural bugs found and fixed.** The page at `radar.leyesapps.com` was live and looked right, and that was luck rather than design. **First, the automated jobs never deployed it.** The daily collection commits the day's events and pushes with `GITHUB_TOKEN`, and GitHub does not start a workflow run for a push made with `GITHUB_TOKEN` — so the deploy workflow was never triggered by the commit that carried the data. The page had only ever been refreshed when someone pushed from a laptop: the live data was a snapshot from 16:56 UTC while the pipeline had already moved on, and the commit the daily job made at 19:55 UTC would have published a *worse* view of the project had a deploy ever fired. The fix is structural rather than a workaround: **the job that produces the data deploys it**, at the end of the same run, and the separate deploy workflow is now manual only, for a change made by hand. **Second, the counts a runner published were the runner's counts, not the project's.** Only the headlines, the extractions and the returns are in the durable corpus; the filing history and the full price history are pulled locally and are not in the repository. A runner that restores the corpus therefore holds **9,613 filings, 6,283 price bars and 147 measured outcomes** against the project's **35,982 / 1,026,850 / 35,820** — and the store-behind-corpus guard watched only the headline count, so it never saw it. The published summary is now the **floor**: each count is published as the larger of the runner's and the one already published, which is true either way because these counts only grow; the headline triple is taken whole from one side so `unique + syndicated == articles` still holds; and the runner's own view is recorded in the file beside the difference rather than hidden. Verified on the real store: the published summary reads 35,982 filings, 1,026,850 price bars, 35,820 measured outcomes and 2,515 headlines, with the five news-side counts carried over from the runner that had the fuller view. **275 tests pass** |

| 8 Dec 2026 | **The news corpus was eight days old, not six weeks — and the frozen train window could never have been filled by waiting.** Measured on the real store: 3,336 of the corpus's 3,405 headlines were December 2026, 65 were November and 4 were earlier, because the daily collector asks Google News for `when:1d` and so the corpus begins on the day the job starts. The evaluation's news split is frozen at November (train) and December (report) and the harness refuses to fit below 200 measurable train events, so the train window held 32 and **could never reach 200** — the window is in the past and nothing collects history. The channel where the language model actually does the work was therefore unmeasurable, and the published result was the filings channel alone: a statistical model over the SEC's own item codes, with no model in the loop. **Three measured findings about the feed:** `when:1m` is not a valid value and returns an empty feed (the earlier reading that the feed could not reach past a week was wrong); the RSS caps each query at 100 items, so the collector's batching of ~25 company names into one OR-query is the real limit; and **asking per company** gives each company its own 100 items across the window. `scripts/backfill_news.py --when 45d` did exactly that — 101 queries, 9,820 headlines seen, **November went from 65 headlines to 5,191**, and the corpus is now 11,726 (3,405 daily + 8,321 backfilled). **The split was not moved and nothing was tuned**: the window was pre-registered before any of this data existed. Each headline now records the collection rule it came under (`collection = 'daily'` or `'backfill'`) in the corpus file itself, so the rule survives the CI's rebuild from the file and the news measurement can be reported twice — once on the backfilled corpus alone, where both windows share one rule, and once on the whole corpus. **The statistics now admit their own dependence:** the published notes said the picks are not independent ("the same company files again next week and the market moves in runs") while the bootstrap resampled picks one at a time and the permutation shuffled returns across the whole window — so two dependence-aware statistics were added, both of which can only be harder to beat: a **clustered bootstrap** that resamples whole companies, and a **block permutation** that permutes returns *within* a trading week so the market's runs stay intact. **And the extraction's own accuracy is now published** (`site/data/extraction.json`): precision 90.9% (10/11), recall 90.9% (10/11), right company 90.9% (10/11) against the 50 hand-labelled headlines — the one measurement that *is* about the model, which the dashboard was not showing. The extraction runner now **batches its commits**, so the write stays off the critical path and the row count a reader watches moves every 200 headlines rather than every headline. **The first explanation of why was wrong, and is corrected here:** the run was called disk-bound, on the reasoning that the store sits in a OneDrive-synced folder so every commit pays for a sync round-trip. Measured on this machine, **a commit costs about 6 ms** — 200 rows written one commit at a time take 1.1 s, under one per cent of the wall clock at the rate the run actually goes. **The run is model-bound.** The free tier's own 0.35 s spacing would allow 171 headlines a minute; the measured rate is **72 a minute with six workers and 102 a minute with twelve**, so the run waits on the model, not on the quota and not on the disk. The batching is still right — it keeps the write off the critical path and it makes progress visible, because a reader watching the store saw the count move every 200 headlines and read it as a stall — and it is safe because the run is resumable: a headline with no extraction row is simply read again. **289 tests pass** |

| 8 Dec 2026 | **The news channel was measured for the first time, and the measurement is a null.** The backfill filled the frozen November train window — **1,896** measurable events, above the 200 the harness needs before it will fit anything — so a ranker was fitted for the first time on the channel where the language model actually sits. On the held-out December window, one day after the event: the learned ranker returned **−39.3 bps** on 33 picks (95% interval [−120.5, +42.7], permutation p = 0.515), behind the mentioned-basket's **+24.1 bps** on 546 picks. Measured on the backfilled headlines alone, so that the train window and the report window were gathered under one rule, the same ranking returns **+52.0 bps** on 26 picks (interval [−27.8, +123.9], p = 0.346). **The sign flips between the two collection rules and neither is established** — both intervals include zero, and the dependence-aware versions (clustering whole companies, permuting returns inside a trading week) are wider still. The honest reading is that a five-day report window cannot tell a ranking from a coin flip, and that the collection rule is not a detail. The news channel's 5-day horizon is empty for a stated reason: the report window is five trading days old and a five-day exit needs five trading days to exist, so this is the market not having got there yet rather than the pipeline producing nothing. **A second bug surfaced while publishing it: `eval --json-out` returned before writing `--out`, and the weekly job passes both** — so `results.md` had never been regenerated by the job that produces it, and the document a reader finds in the repository was months behind the numbers on the dashboard. Both are now written, with a regression test for each, and the published JSON carries the size of the train window so a reader can see *why* nothing was fitted. The corpus was exported in full: **11,726 headlines, 10,536 extractions, 41,014 measured returns**. |

| 8 Dec 2026 (later) | **Extractor B ran. The Space is live, and the two extractors are not close.** The Space `donne4real/catalyst-radar-extractor` is **private**, on `zero-a10g`, running `Qwen/Qwen2.5-7B-Instruct`. **The pilot measured, and the sample size came from the measurement:** 12 hand-labelled headlines in 34.9 s (2.91 s a headline), 0 errors, 0 unusable replies; the remaining 288 headlines of the shared 300-headline sample in 873 s (**3.03 s a headline**), 0 errors, 1 unusable reply. The quota arithmetic is an upper bound — 14.6 minutes of wall clock against 40 GPU-minutes a day, and not every wall-clock second is billed as GPU time. **The ablation, over the 299 sources both answered:** they agree 73.2% on whether there is an event at all, 93.9% on which company (46 of 49), 70.9% on what kind of event, and 97.6% on the direction (40 of 41), with κ = 0.949 on the direction. **Against the same 50 hand labels, extractor A scores 90.9% precision and 90.9% recall and extractor B 44.4% and 36.4%** — both contract-perfect (99.8% and 99.7% schema-valid), both fast enough to run the sample. The report measures the gap and **does not declare a winner**; the choice has to follow from the measurement. Two bugs were found on the way: the Space was created **public**, because `main()` passed `private=args.private` to a `--private` flag that defaults to False — the flag is now `--public` and the privacy is verified after creation rather than assumed; and the measurement recorded `"model": null`, because the model was a command-line argument nobody passed, so it is now read from the Space's own `MODEL_ID` variable and cannot claim a model the Space was not running. One detail is worth not misreading: extractor B quotes the whole headline in 89% of its rows, and so does extractor A in 89% of the rows it passes — a property of single-line headlines, not a defect of one model. The reports are in `reports/ablation.md` and `measurement/`. |
| 9 Dec 2026 (Phase 1) | **Morning Action Board & OHLCV Market Context (`f124a24`).** Transformed the daily output from a passive headline dump into an actionable ticker-level setup board. Added `market.py` (`SMA20/50/200`, `ATR-14`, `RVOL` with `<20%` partial-intraday-bar fallback to prior completed session, `RSI-14`, 52w high proximity, 5d RS vs SPY, SPY broad-market regime: `Risk-On` / `Selective` / `Defensive`) and `setups.py` (1 dossier per ticker from primary extractor, deterministic filters for recaps, transcripts, ex-dividends, distant rumors, and analyst chatter, `0–100` conviction scoring, 4 buckets: `actionable_long` 0–5 max with entry trigger / `1.5× ATR` stop / `2:1` target, `watchlist`, `avoid`, `filtered_noise`). Extended `Extraction` with backward-compatible `is_recap`, `materiality`, `surprise`, `time_horizon`; demoted SEO/retail-churn outlets (`Motley Fool`, `Benzinga`, `Simply Wall St`, `TipRanks`, `Stocktwits`, `24/7 Wall St`, `Zacks`, `Trefis`, etc.) to `0.2` in `config/source_tiers.txt`. Updated `digest.md`, `publish.py` (`board.json`), CLI (`catalyst-radar board`), and redesigned the Cloudflare Pages dashboard to lead with the SPY Regime Banner and Morning Action Board. |
| 9 Dec 2026 (Phase 2) | **SEC Structural Signals, Exhibit 99.1, Pre-Market Gap Guard & Watchlist Expansion (`8462395`).** Added `ingest/edgar_signals.py` for Form 4 open-market insider purchases (`transactionCode == 'P'`, with `<issuerCik>`/`<issuerTradingSymbol>` guard preventing bank/institution 10%-owner filings for closed-end funds from attributing to the bank), Schedule 13D activist stakes, and active dilution alerts (`S-3`, `424B5`, `F-3`, excluding routine WKSI `S-3ASR` renewals), persisted to SQLite and `corpus/sec_signals.jsonl`. Updated `filing_text.py` to discover and include **Exhibit 99.1** earnings/guidance press releases on 8-K filings and wired extracted 8-K filings into `setups.py`. Added `premarket.py` for keyless Yahoo Finance pre-market/intraday quotes (`--live-quotes`) and gap guards (`breakaway_gap`, `gap_extended`, `sell_the_news` blocking longs on `<= -2.5%` drops). Expanded `scripts/snapshot_universe.py` to generate `config/universe-sp400.txt` (400 MidCaps) and `config/universe-sp900.txt` (903 combined) selectable via `CATALYST_UNIVERSE_FILE`. Shifted `.github/workflows/daily-collect.yml` to Mon–Fri market-aligned crons (`13:05`, `14:45`, `21:15 UTC`) and added `scripts/run_premarket.py` for zero-delay local runs. |
| 9 Dec 2026 (Phase 3 & Live CI) | **Boosted Catalyst × Market Model, Selective Abstention, Archetype Audit, Paper-Trade Ledger & Live Verification (`726c170`, `f4e912f`).** Built vectorised zero-lookahead 34-feature `eval/features.py` and pure-NumPy O(N) Histogram Depth-2 GBDT `eval/boosted.py` predicting ATR-normalized excess returns with chronological 75/25 inner-train abstention tuning (`SYS-BOOSTED` and `SYS-SELECTIVE`, evaluated net of 10 bps round-trip slippage), plus Out-of-Sample Archetype Breakdown (`event_type × trend_state`). Full 22-year walk-forward run: 1-day filings remain a null (`SYS-LEARNED` +6.0 bps, p = 0.214; `SYS-SELECTIVE` −11.4 bps net); **5-day `SYS-SELECTIVE` returned +30.0 bps net (+40.0 bps gross, 490 picks, 27.2% coverage, 95% CI [−5.0, +64.6], whole-window p = 0.084, weekly block-permutation p = 0.031 vs +8.1 bps null)**, with every uptrend archetype beating its downtrend counterpart (`regulatory · uptrend` +117.8 bps net, `mna · uptrend` +38.2 bps vs pullback −4.2 bps). Added `paper.py` (`paper_trades` + `corpus/paper_trades.jsonl` + `site/data/paper.json`) for simulated forward auditing (`next-open` +5 bps, intraday `1.5× ATR` stop, `2:1` target, 5d exit -5 bps). Optimized `candidates.py`, `market.py`, and `eval/runner.py`. Triggered live CI workflow `daily-collect.yml` (Run `48296529064`, green in 8m 36s, commit `f4e912f`) and verified `https://radar.leyesapps.com/` serving all 7 JSON feeds: live Morning Action Board (5 Actionable Longs with live quotes under `Defensive` regime), Paper-Trade Ledger (68 trades: 55 closed, 13 open, +55.4 bps avg net excess vs SPY), and 8-system `evaluation.json`. **340 tests total** (338 offline/sandbox + 2 home-dir key tests). |
| 9 Dec 2026 (Phase 4A–4C & UX) | **Market-Wide Event-First Discovery, Personal Trading Cockpit, Stage-2 Deep Catalyst Brief, Mobile Push Alerts & Plain-English Verdicts (`79cf956`, `83cc1d8`, `23808d4`, `ffb3148`, `462714b`, `827da97`).** Expanded beyond S&P 100 to the entire US equity market while keeping CI runs under 12 minutes and free: added `triage.py` (upstream deterministic pre-LLM noise filter with high-materiality FDA/Phase 3/M&A/guidance/offering override), `ingest/sec_firehose.py` (market-wide SEC EFTS discovery for 8-Ks, Form 4 open-market buys, 13D activists, and `424B5`/`424B3`/`S-3`/`S-1`/`F-3` dilution), `ingest/wires.py` (GlobeNewswire + FDA RSS with `[TICKER]` injection and wire-first extraction priority), `config/my_watchlist.txt`, on-demand `prices fetch --active`, small-cap/biotech liquidity floor (`$3 / $2M avg dollar vol / $150M cap`), hard offering-headline veto, ATR-relative gap guard (fixing a live Yahoo 2-day `chartPreviousClose` bug by anchoring after-hours quotes to `regularMarketPrice` on `range=1d`), `0.5×` volatility/regime sizing multiplier, sector concentration warnings, `brief.py` (disk-cached Stage-2 Gemini Deep Catalyst Briefs on shortlisted setups only), `notify.py` (silence-by-default `ntfy.sh` / Discord / Telegram alerts), browser-private `localStorage` Position Size Calculator & My Holdings Risk Alerts, cap-tier/signal Paper-Trade Ledger breakdowns, plain-English Buy/Wait/Avoid verdict boxes, and `USER-GUIDE.md` + on-site quick guide. Verified live in CI Run `48410242248` (11m 37s, 0 errors): 169 unique tickers (83 Mega, 65 Mid S&P 400, 8 Large, 13 Discovery), 10 live Form 4 insider purchase clusters (`LUMN`, `BHVN` $10.97M, `TEAM`, `BULL`, `BBW`), 8/8 Stage-2 Deep Briefs, and 76 paper trades (56 closed, `+57.3 bps` avg net excess vs SPY). **349 tests total.** |
| 10 Dec 2026 | **Cloudflare Worker Cron Trigger (`cron-worker/`, `catalyst-radar-cron`).** Observed GitHub Actions `schedule` crons firing 12–15 hours late on Dec 10 (`10:58 PM`, `12:18 AM`, `4:40 AM ET` — zero runs during pre-market or regular hours). Deployed a DST-aware Cloudflare Worker (`cron-worker/src/index.js`, `wrangler.toml`, 6 `node --test` checks) that triggers `daily-collect.yml` via GitHub `workflow_dispatch` at exact **08:30, 09:10, and 16:20 `America/New_York`** Mon–Fri across both EST and EDT. |
| 10 Dec 2026 (Hardening & Signal-Integrity Audit) | **Kill Rule, Freshness/Failure Alerts, Static Prerendering, Robustness Audit & Override Journal.** Added pre-registered [`TRADING-RULES.md`](TRADING-RULES.md) (100-trade forward kill rule, max 5 open / max 2 per sector / 5% portfolio heat caps, `-5%/-8%/-10%` drawdown circuit breakers); UI stale-feed banner (`>4h` during `08:45–17:00 ET`) + `notify --failure` urgent CI failure alerts; idempotent static HTML prerendering of headline metrics into `site/index.html` during `publish`; browser-private **My Actual Trades & Override Journal** (`localStorage`, live cap gauges, one-click card logging, CSV/JSON export); and `eval/robustness.py` wired into `eval/runner.py`, `results.md`, `evaluation.json`, and the dashboard. Full 22-year 5d filing audit (`12,147` train / `5,688` report): zero causal rolling-window leakage, `SYS-SELECTIVE` **`+30.0 bps`** net vs SPY, **`+22.5 bps`** net vs causal 60d beta-adjusted SPY (mean beta `0.83`), **`+15.5 bps`** net vs same-date GICS sector peers, **`+25.0 bps`** net vs equal-weight universe; `-20d` date-shift placebo collapsed to **`-7.1 bps`** net and 200-draw within-date ticker-shuffle averaged **`-6.7 bps`** net (`p = 0.025`); strict prior-bar (`t < entry_date`) dropped to **`+4.0 bps`** net, demonstrating the edge depends on observing Day-1 price/volume reaction confirmation. **355 pytest + 6 Node tests.** |
