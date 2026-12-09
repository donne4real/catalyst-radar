# Catalyst Radar

> **Status: the full daily setup pipeline, structural SEC signals, live pre-market gap guard,
> paper-trade ledger, and walk-forward evaluation harness are live.**
> As of 9 Dec 2026 the project holds 35,982 SEC 8-K filings going back to 1994, live Form 4
> insider purchases, Schedule 13D activist stakes, S-3/424B5 dilution alerts, Exhibit 99.1
> earnings press releases, and daily news headlines across the S&P 100 (with S&P 400 MidCap and
> S&P 900 snapshots ready via `CATALYST_UNIVERSE_FILE`). Every market session it extracts
> structured catalysts, joins OHLCV technical context and live pre-market quotes, builds a
> conviction-ranked **Morning Action Board** (capped at 0–5 actionable setups with explicit entry,
> `1.5× ATR` stop, and `2:1` target levels), tracks fills in a simulated **Paper-Trade Ledger**,
> and measures its rankers against five baselines on a window never touched during fitting.
>
> **The 1-day result is still a null, and the 5-day selective result is the first real signal —
> both are published with their limits.** On seven held-out years of filings (2020–2026: 5,691
> measurable events, 1,609 top-decile picks) the 1-day learned ranker returned **+6.0 bps** against
> SPY (95% CI [−3.0, +15.4], p = 0.214), while the boosted model (`SYS-BOOSTED`) returned −3.4 bps
> and selective abstention (`SYS-SELECTIVE`) returned −11.4 bps net of 10 bps slippage.
>
> **Over five days, combining catalysts with OHLCV market context and abstention changes the
> picture.** On 5,688 held-out 5-day filings, `SYS-SELECTIVE` (a 60-tree depth-2 GBDT trained on
> ATR-normalized excess returns that abstains on 72.8% of days → 490 picks) returned **+30.0 bps
> net of 10 bps round-trip slippage** (+40.0 bps gross, 95% CI [−5.0, +64.6], whole-window
> p = 0.084, **weekly block-permutation p = 0.031** against a +8.1 bps null mean) — ahead of the
> linear learned ranker (+24.3 bps gross, block p = 0.058), `B1` (+14.2 bps), `B0` (+13.7 bps),
> and the equal-weight watchlist control `B4` (+9.7 bps). The 95% confidence interval still crosses
> zero and abstention trades coverage (27.2%) for selectivity, so it is published as a measured
> finding rather than a guarantee. Full numbers in [`results.md`](results.md).
>
> **Extractor B has run** — the private ZeroGPU Space answered 300 shared headlines, and the
> ablation is in [`reports/ablation.md`](reports/ablation.md).
>
> The live Morning Action Board, Paper-Trade Ledger, and audit dashboard are at
> [radar.leyesapps.com](https://radar.leyesapps.com).
>
> The design and every decision behind it are in [`DESIGN.md`](DESIGN.md).

**What it does:** read the day's financial news, SEC 8-K filings (including Exhibit 99.1 press
releases), Form 4 open-market insider buys, Schedule 13D activist stakes, and dilution filings;
extract structured catalysts; join OHLCV technical context, SPY market regime, and live pre-market
quotes; surface a tight Morning Action Board with explicit trade plans; audit every setup in a
paper-trade ledger; and measure the ranking on a walk-forward backtest against five baselines.

Four things in that pipeline do the work:

1. **It reads primary filings and filtered news.** Official SEC filings (8-K item codes + Exhibit
   99.1 press releases, Form 4 open-market buys, 13D activist stakes, S-3/424B5 dilution alerts)
   paired with Google News RSS headlines (GDELT as backup), with SEO/retail-churn domains demoted
   and recap/transcript/ex-dividend chatter filtered out before scoring.
2. **It turns prose into structured data.** A language model pulls out which company is involved,
   event type, direction, materiality, surprise, time horizon, and whether the headline is a recap.
   Two deterministic guards check every reply, and two models are compared head-to-head.
3. **It joins market structure and pre-market tape.** Every candidate ticker gets daily OHLCV
   context (`SMA20/50/200`, `ATR-14`, `RVOL`, `RSI-14`, 52-week proximity, 5d relative strength vs
   SPY, broad SPY regime) plus live pre-market/intraday quotes (`--live-quotes`) to block extended
   gaps or sell-the-news drops (`<= -2.5%`).
4. **It measures itself.** A zero-lookahead Paper-Trade Ledger (`next-open` entry, intraday
   `1.5× ATR` stop, `2:1` target, `10 bps` slippage) plus a 22-year walk-forward backtest harness
   comparing four systems (`SYS-FIXED`, `SYS-LEARNED`, `SYS-BOOSTED`, `SYS-SELECTIVE`) against five
   baselines (`B0`–`B4`) on a held-out window.

## What is built right now

The **collector**, **SEC structural signals**, **extraction stage** (both Extractor A and Extractor
B), **OHLCV market context**, **pre-market gap guard**, **Morning Action Board**, **Paper-Trade
Ledger**, **evaluation harness**, and **dashboard** are all built and running live.

| Piece | State |
|---|---|
| Watchlists | Default S&P 100 (`config/universe.txt`, 101 securities), plus S&P 400 MidCap (`config/universe-sp400.txt`, 400) and combined S&P 900 (`config/universe-sp900.txt`, 903) selectable via `CATALYST_UNIVERSE_FILE` and refreshed by `scripts/snapshot_universe.py --index sp100\|sp400\|sp500\|sp900` |
| SEC filings & Exhibit 99.1 | **35,982** 8-K filings, 100 companies, **1994-01-10 → present**, with item codes plus automatic `index.json` discovery and extraction of **Exhibit 99.1** earnings/guidance press releases (`filing_text.py`) |
| SEC structural signals | `ingest/edgar_signals.py` — **Form 4** XML parser for open-market insider buys (`transactionCode == 'P'`, `<issuerCik>`/`<issuerTradingSymbol>` guarded against bank/institution 10%-owner filings for closed-end funds), **Schedule 13D** activist stakes, and **S-3 / 424B5 / F-3** dilution alerts (excluding routine WKSI `S-3ASR` renewals), persisted in `corpus/sec_signals.jsonl` |
| News headlines | **11,726+** distinct headlines — daily collection + November backfill — with syndicated copies flagged, generated quote pages filtered out, and SEO/retail-churn domains (`Motley Fool`, `Benzinga`, `Simply Wall St`, `TipRanks`, `Stocktwits`, `24/7 Wall St`, `Zacks`, `Trefis`, etc.) demoted to `0.2` in `config/source_tiers.txt` |
| Dedupe | Exact-duplicate hashing plus near-duplicate detection, tuned against real pairs from the first collection |
| Durable corpus | `corpus/headlines.jsonl`, `corpus/extractions.jsonl`, `corpus/returns.jsonl`, `corpus/sec_signals.jsonl`, and `corpus/paper_trades.jsonl` — committed and rebuilt into SQLite on demand so state survives across CI runs |
| Automated schedule | GitHub Actions Mon–Fri market-aligned crons (`13:05 UTC` pre-market, `14:45 UTC` post-open, `21:15 UTC` post-close): restore corpus → collect news, 8-Ks & SEC signals → extract new items → fetch prices & join returns → replay/mark paper trades → publish with live quotes → commit & deploy. Plus `scripts/run_premarket.py` for zero-delay local `08:15 ET` / `09:45 ET` runs |
| Incremental extraction | A headline or filing that has already been read is never read again — verified: a full rerun over a settled store costs **0 requests**, one new item costs **1** |
| Extraction | One schema (extended with optional `is_recap`, `materiality`, `surprise`, `time_horizon`), two extractors (Gemini on the AI Studio free tier + Qwen 7B on ZeroGPU), two deterministic guards, one row per source per extractor. **10,536+ unique headlines read with 0 guard rejections** |
| Market context & pre-market quotes | `market.py` computes daily OHLCV indicators (`SMA20/50/200`, `ATR-14`, `RVOL` with partial-intraday-bar `<20%` fallback, `RSI-14`, 52w high proximity, 5d RS vs SPY, trend/extension state) and broad **SPY regime** (`Risk-On` / `Selective` / `Defensive`). `premarket.py` fetches keyless Yahoo Finance pre-market/intraday quotes (`--live-quotes`) and applies gap guards (`breakaway_gap`, `gap_extended`, `sell_the_news` blocking longs on `<= -2.5%` drops) |
| Morning Action Board | `setups.py` / `catalyst-radar board` — clusters headlines, extracted 8-K filings, and SEC structural signals into **1 dossier per ticker**, filters recaps/transcripts/ex-dividends/distant rumors/analyst chatter, scores `0–100` conviction, and assigns 4 explicit buckets: `actionable_long` (0–5 max, each with entry trigger, `1.5× ATR` stop, `2:1` target, and sizing/regime notes), `watchlist`, `avoid`, and `filtered_noise` |
| Paper-Trade Ledger | `paper.py` / `catalyst-radar paper` — zero-lookahead simulated forward audit (`record`, `mark`, `replay`, `summary`, `export`, `import`): next-open entry (+5 bps), open-position cooldown, intraday `1.5× ATR` stop-outs, `2:1` target hits, 5-day time exits (-5 bps). Live ledger (9 Dec 2026): **68 trades (55 closed, 13 open), +55.4 bps avg net excess vs SPY after 10 bps slippage**, 50.9% beat-SPY rate |
| Price join | 103 tickers, **1,026,850+** daily bars, 1970 → present, from a keyless endpoint; entry chosen from publication timestamp with unfinished sessions excluded from measurements |
| Ranking & boosted models | Four systems compared side by side: `SYS-FIXED` (fixed priority formula), `SYS-LEARNED` (L2-regularised logistic regression), `SYS-BOOSTED` (pure-NumPy Histogram Depth-2 GBDT over 34 Catalyst × OHLCV × SPY Regime features predicting ATR-normalized excess returns), and `SYS-SELECTIVE` (inner-train conviction-threshold abstention, evaluated net of 10 bps round-trip slippage) |
| Evaluation harness | `B0`–`B4` baselines, walk-forward loop, plain & company-clustered bootstrap intervals, whole-window & weekly block-permutation tests, **Out-of-Sample Archetype Breakdown** (`event_type × trend_state`, net of 10 bps slippage), and planted-edge / planted-interaction synthetic power checks |
| Feature decomposition | `catalyst-radar features` — leave-one-out feature contribution on the **train window only** with paired day-level confidence intervals |
| Daily digest | [`digest.md`](digest.md) opens with the **Morning Action Board** (SPY regime, Actionable Longs with trade plans, Watchlist, Avoid/Risks), followed by the ranked event stream, realized market outcomes, and scorecard |
| Dashboard | **Live** at [radar.leyesapps.com](https://radar.leyesapps.com) — static Cloudflare Pages site with no server, no database, and no build step. Reads **seven** JSON files (`board.json`, `paper.json`, `events.json`, `summary.json`, `evaluation.json`, `extraction.json`, `features.json`) and computes nothing itself. Opens with the SPY Regime Banner, Morning Action Board, and Paper-Trade Ledger above the full audit log. Published corpus counts use a monotonic floor so ephemeral CI runners never regress project totals |
| Deploy | Both `daily-collect.yml` and `eval.yml` deploy directly to Cloudflare Pages at the end of the run that produced the data (`GITHUB_TOKEN` pushes do not trigger downstream workflows). Manual `deploy.yml` exists for hand edits |
| Ablation & hand labels | `catalyst-radar ablate` & `score-labels` over 299 shared headlines and 50 hand-labelled headlines: Extractor A **90.9% precision / 90.9% recall** (10/11); Extractor B **44.4% precision / 36.4% recall** (4/11); direction agreement **97.6% (κ = 0.949)** |
| Tests | **340 tests** (338 sandbox-runnable + 2 home-dir key tests), plus `scripts/mutation_check.py` checking the Space contract |
| Extractor B | Private Hugging Face ZeroGPU Space (`donne4real/catalyst-radar-extractor`, `zero-a10g`, `Qwen/Qwen2.5-7B-Instruct`). Measured on the live endpoint: 12-headline pilot at 2.91 s/headline (0 errors); remaining 288 headlines at 3.03 s/headline (0 errors, 1 unusable reply, 14.6 min vs 40 GPU-min/day quota) |
| Space contract | `tests/test_space_contract.py` parses `space/app.py` with `ast` to verify endpoint name (`predict`), parameter order, module-level model loading, and doc/code model-default parity |

**The daily output** is [`digest.md`](digest.md), regenerated by the scheduled job every day. It
leads with the events the system flagged, **ranked by the system's own score** so the material
ones are first, and it carries a **"What the stocks did"** section: the flagged events the market
has already answered, with the one-day and five-day move against the index, and a scorecard that
counts how many of them beat the index by more than the noise band. The digest is the only part of
the pipeline a reader meets every day, so it is the part that has to say something.

**The measured result** is [`results.md`](results.md), regenerated by `catalyst-radar eval`.

**What the learned ranker is doing** is [`reports/features.md`](reports/features.md), regenerated
by `catalyst-radar features`.

Run it yourself:

```bash
pip install -e .
catalyst-radar collect                       # pull 8-K filings and headlines into the store
catalyst-radar sec-signals collect           # pull Form 4 open-market buys, 13D activists & dilution alerts
catalyst-radar extract --channel news        # read headlines with materiality/recap/surprise metadata
catalyst-radar extract --channel filing      # read recent 8-K filings (including Exhibit 99.1)
catalyst-radar prices fetch --all --auto     # daily OHLCV bars (120+ day technical lookback)
catalyst-radar prices join --channel news    # measure forward returns
catalyst-radar board --live-quotes           # Morning Action Board (Actionable / Watch / Avoid + pre-market gaps)
catalyst-radar paper replay --days 30        # zero-lookahead paper-trade replay (next-open, 1.5x ATR stop, 10 bps slippage)
catalyst-radar report --since-days 2 --live-quotes --out digest.md
catalyst-radar publish --live-quotes --out site/data
catalyst-radar eval --channel both --horizon 1,5 --out results.md --json-out site/data/evaluation.json
catalyst-radar features --channel both --horizon 1,5 --out reports/features.md
python scripts/run_premarket.py              # local 08:15 ET / 09:45 ET pre-market runner
python scripts/snapshot_universe.py --index sp400 --out config/universe-sp400.txt
```

Or from a clone without installing: `python scripts/cr.py collect`.

The extractor reads its key from the `GEMINI_API_KEY` environment variable, or from
`~/.catalyst-radar/gemini_api_key.txt`. It is never stored in the repository.

## Two things the first build discovered

**GDELT throttles harder than it documents.** Every query — every syntax, at 5.5-second and
12-second spacing, after a 60-second cooldown — came back `HTTP 429`. The endpoint is free and
keyless, but this address is refused. A collector that depends on one free endpoint is one
throttle away from collecting nothing, so **Google News RSS** was added as a second source and is
now the one the corpus depends on. GDELT stays configured and runs when it is not throttled.

**The duplicate detector needed a genre filter, not a better threshold.** The first collection
flagged 36 pairs of headlines as the same story. Reading all 36 showed that *every* false positive
was a generated quote page — options chains, bond profiles, chart widgets — which all share one
template. No overlap threshold separates them: false positives scored as high as 0.833 while true
positives went as low as 0.600. Filtering that genre instead of tuning the number took flagged
pairs from 36 to 20, and the near-duplicate precision from roughly 47% to roughly 95%.

## What the second build discovered

**Almost every headline names a watched company, and almost none of them is an event.** Running the
watchlist matcher over the 868 collected headlines: **802 of them (92.4%) name at least one S&P 100
company.** Reading the matched set shows what that number actually means:

- *"Amazon Listed a 2-story Tiny Home With a Bright, Airy Layout—Plus a Full Kitchen and 2
  Balconies Under $45K"* — a house listing **on** Amazon.
- *"Lamoni residents want answers after Amazon packages go undelivered"* — a local delivery
  complaint.
- *"Why Did Accenture Stock Jump?"* — a genuine catalyst that names no cause at all.

So the model stage is not decoration. A rule that filtered on company names would call the first two
catalysts. The matcher only *proposes* candidates; the model decides whether each one is an event,
and the two guards check the answer afterwards.

This is also why the headline record is committed to the repository. The news window only reaches
back about three months, so a headline that is not collected today cannot be collected tomorrow.
The daily GitHub Actions job exists for exactly that reason.

## What the first live run found

The first call to the real model found three things that reading the documentation would not have.
All three are fixed, and all three are covered by tests.

**The model's *thinking* counts against the output limit.** Gemini 3 Flash spent **397 thinking
tokens** on a single one-headline judgement — more than the answer itself. With the answer cap set
at 500 tokens, the budget ran out mid-JSON and the reply came back unparseable. The cap is now
2048, and thinking tokens are counted and reported instead of being invisible.

**"Unsure" arrives as `null`, and the validator ran too late to catch it.** A model that answers
`"event_type": null` is not being ill-formed, it is being unsure — and "unsure" has a value in this
vocabulary. But a text field with the value `null` fails validation *before* a default-mode
validator runs, so those replies were being thrown away as malformed.

**The model quotes the whole headline 73% of the time, and that is an honest quote.** The original
design rejected a quotation as long as the source, on the reasoning that a model echoing everything
has quoted nothing in particular. Against the live model that rule was simply wrong: 22 of 30
replies quoted the entire headline, and every one was genuinely in the source. The rule was
inverted — a whole-headline quotation now passes and is counted, not rejected. The guard keeps the
one job it is actually good at: catching a quotation that is *not* in the source.

The eight events from that run, read by hand: Boeing's 737 Max fuselage delays (product/negative,
confidence 0.95), an Intel Hyper-Threading bug affecting 12th–14th Gen chips (product/negative,
0.75), Nvidia under regulatory scrutiny (regulatory/negative, 0.75), Amazon slowing two NYC
warehouses under a council bill (regulatory/negative, 0.75), Qualcomm's Firewheel coprocessor
hitting phone thermal limits in 86 seconds (product/negative, 0.85). Every quotation is verbatim
in its headline, and every classification is one a reader would agree with.

You can run the same check yourself: `python scripts/verify_extraction.py --limit 5`.

## What the first measurement says

The price join went live and the event channel was measured for the first time. **The result is
null, and it is the right first result.**

**Across 17,838 material SEC filings — 22 years, because the SEC's item codes start in 2004 — no
event type beats the index.** One day after the filing, with the entry at the close of the next
trading day:

| Filing type | How many | Average move | More than the index | Beat the index |
|---|---:|---:|---:|---:|
| earnings | 8,553 | +2.8 bps | −1.3 bps | 48.2% |
| management | 6,195 | +7.2 bps | +4.6 bps | 49.7% |
| a deal | 2,823 | +5.9 bps | +0.3 bps | 49.2% |
| regulatory | 356 | −4.3 bps | −7.0 bps | 48.0% |

A share of these filings beating the index, at 48–50%, is a coin flip.

**But the market does move.** 82% of them were followed by a move larger than the 0.3% noise band.
The moves are big; they are just not predictable *from the type of event*. And that is close to
mechanical — good news and bad news of the same type cancel out. So the value has to come from
reading the direction out of the text, and then from the ranking, measured against the baselines on
a window it was never tuned on. That measurement is the next section.

**The news channel** now holds **3,881** flagged events, of which **5,341** (event, horizon) pairs
are measurable — the rest need the market to close on the days they point at. On the held-out
December window the extractor's own direction calls were right **49.1%** of the time (660 calls) on
the whole corpus. It is reported rather than buried: 33 picks over five trading days is far too
small to mean anything, and it is not evidence of an edge either.

**None of these are the system's performance.** They are the event channel measured on its own, with
no ranking, no train/report split and no baselines. The project's claim is not "events move
stocks" — it is "this pipeline's ranking beats the naive baselines on a window it was not tuned
on".

Reproduce it yourself:

```bash
catalyst-radar prices fetch --all          # the price history
catalyst-radar prices join --channel filing --horizons 1,5
python scripts/summarise_returns.py --channel filing --horizon 1
```

## What the evaluation says

The harness is built and it has run. The full numbers are in [`results.md`](results.md); the short
version is this.

**Both channels now carry a measurement.** The filings channel is the headline: twenty-two years of
history give it a real train/report split. The news channel — the one the language model actually
sits in — was unmeasurable until the frozen November train window was backfilled; it now carries its
own one-day measurement, and **that measurement is a null**.

**The filings channel carries the evaluation, because it has the history.** The SEC's item codes
start in 2004, so there are sixteen years to tune on (2004–2019) and seven years to report on
(2020–2026 — deliberately covering the pandemic, the 2022 drawdown and the rate shock, so the
number is not read off a quiet market). On that held-out window:

| | System | Picks | Hit rate | Mean excess | 95% interval | p-value |
|---|---|---:|---:|---:|---|---:|
| | **Learned ranker** (fitted on the train window) | 1,609 | 41.6% | **+6.0 bps** | [−3.0, +15.4] | 0.21 |
| | Fixed priority score (nothing fitted) | 1,609 | 40.3% | −2.3 bps | [−12.1, +7.4] | 0.63 |
| B0 | A random name mentioned that day (200 draws) | 1,551 | 41.4% | +1.1 bps | [−8.9, +11.2] | — |
| B1 | Every name mentioned, equally weighted | 5,691 | 41.3% | +2.1 bps | [−3.0, +7.5] | — |
| B4 | The watchlist itself, equally weighted, held | 1,740 | 13.9% | +1.9 bps | [0.6, +3.3] | — |
| B3 | Buy and hold the index | — | 39.5% | 0.0 bps | — | — |

**The learned ranking is ahead of every baseline and behind nothing — and none of it is
established.** Its interval includes zero. The permutation test — which shuffles the returns across
the whole window and hands them back to the picks, so the null is "these names are no better than
any other names" — puts it at **p = 0.21**. The market moves; the ranking does not yet know which
way.

### Over five days — and what the equal-weight control changes

Over five days the same ranking returned +24.3 bps against the index, which is the largest number
the project has produced. It is also the number that most needed a control, so here it is with all
five baselines on the same window, the same entry rule and the same days:

| | System | Picks | Hit rate | Mean excess | 95% interval | p-value |
|---|---|---:|---:|---:|---|---:|
| | **Learned ranker** (fitted on the train window) | 1,607 | 44.9% | **+24.3 bps** | [2.9, +45.2] | 0.132 |
| | Fixed priority score (nothing fitted) | 1,607 | 43.6% | +9.6 bps | [−11.2, +30.6] | 0.709 |
| B0 | A random name mentioned that day (200 draws) | 1,549 | 44.2% | +13.7 bps | [−7.9, +35.2] | — |
| B1 | Every name mentioned, equally weighted | 5,688 | 44.3% | +14.2 bps | [3.2, +25.9] | — |
| B4 | The watchlist itself, equally weighted, held | 1,736 | 34.0% | +9.7 bps | [6.8, +12.6] | — |
| B3 | Buy and hold the index | — | 53.0% | 0.0 bps | — | — |

**Read down the table, the lead gets much smaller.** B0 — a *random* name from the ones mentioned
— returned +13.7 bps, and B1 — *every* name mentioned — returned +14.2. A random name beating every
name by the same margin is the signature of a **weighting** effect rather than an event effect,
because both of them are equal-weighted baskets of the same names. B4 measures that explanation on
its own: an equal-weighted basket of the whole watchlist, built from the project's own price
history, held over the same window, entered on the same rule the baselines in that channel use. It
returns **+9.7 bps** [6.8, +12.6] — statistically indistinguishable from B0 and B1.

So the decomposition of the +24.3 bps is:

| | | bps |
|---|---|---:|
| | The watchlist itself — B4 | +9.7 |
| | The margin of a random mentioned name over the watchlist — B0 − B4 | +4.1 |
| | The margin of the learned ranking over a random mentioned name | +10.5 |
| | **The learned ranking, five days** | **+24.3** |

Each row is a difference between two published numbers, rounded on its own, so the rows do not
add to the last one exactly. The underlying values are +9.655, +4.070 and +10.525, which sum to
the +24.250 the ranking returned.

**Only the last line could be about event selection, and it is not established.** The block
permutation test — the one that keeps the market's runs intact — puts the learned ranking at
**p = 0.058** on this horizon. The bootstrap interval [2.9, +45.2] does not include zero; the
block permutation p-value does not reach 0.05. The bootstrap interval and the permutation test
answer different questions, and the second one is the one that matters: **is the selection better
than a random selection of the same size?** The answer here is not yet.

**What B4 is, and what it is not.** It is the watchlist's own return — an equal-weighted,
daily-rebalanced basket of the names this project tracks, measured against SPY over the same
window. It is **not** a claim about equal-weight investing. The watchlist is today's membership, so
a basket built from it carries the survivorship of that membership; it is the S&P 100, not the
S&P 500; and it is measured against a cap-weighted index, so part of any gap is the difference
between two indices rather than between two weightings. What it answers is one question about this
project's own numbers: how much of what the baselines and the system report is simply the
watchlist. The answer is: most of it.

The basket's own profile is published with it, so the series can be checked rather than taken on
trust — its annualised volatility against the index's, its correlation with the index, and how many
of the 101 names are present on each day of the window.

### What adding OHLCV market context, boosted interactions, and abstention changed

The baseline learned ranker (`SYS-LEARNED`) is linear and blind to price structure — it sees event
type and source metadata, not whether the stock is breaking out near 52-week highs or falling below
its 50-day moving average, and it is forced to pick on every trading day.

Two models were added to test whether **Catalyst × Market Context** interactions and **selective
abstention** add real out-of-sample edge (`src/catalyst_radar/eval/features.py`, `boosted.py`):

- **`SYS-BOOSTED`**: a pure-NumPy Histogram Depth-2 GBDT (60 trees, L2 = 5.0) trained on 34
  zero-lookahead features (catalyst fields × daily OHLCV indicators × SPY regime × pairwise
  interactions) predicting **ATR-normalized excess returns** instead of raw bps.
- **`SYS-SELECTIVE`**: adds a conviction threshold tuned strictly on a chronological 75/25 inner
  split of the train window, declining to trade low-conviction days, and evaluates every pick
  **net of 10 bps round-trip slippage**.

On the 2020–2026 held-out filings window:

| Horizon | System | Picks | Coverage | Mean excess | 95% interval | Block-perm p |
|---|---|---:|---:|---:|---|---:|
| 1-day | `SYS-BOOSTED` | 1,609 | 88.7% | −3.4 bps | [−12.9, +6.4] | 0.413 |
| 1-day | `SYS-SELECTIVE` (net of 10 bps) | 1,060 | 58.0% | −11.4 bps | [−22.7, +0.2] | 0.822 |
| 5-day | `SYS-BOOSTED` | 1,607 | 88.6% | +14.0 bps | [−7.8, +34.0] | 0.349 |
| 5-day | **`SYS-SELECTIVE` (net of 10 bps)** | **490** | **27.2%** | **+30.0 bps** | **[−5.0, +64.6]** | **0.031** |

- **1-day filings remain a null.** Overnight filing drift is dominated by noise and slippage even
  with market features and abstention.
- **5-day filings respond to selectivity.** Trading only on the highest-conviction 27.2% of days
  delivers **+30.0 bps net** (+40.0 bps gross) with a weekly block-permutation **p = 0.031**
  (263 weeks, null mean +8.1 bps) and whole-window p = 0.084 — beating `SYS-LEARNED` (+24.3 bps
  gross, block p = 0.058), `B1` (+14.2 bps), `B0` (+13.7 bps), and `B4` (+9.7 bps). The 95%
  bootstrap interval still crosses zero ([−5.0, +64.6]), so it is reported transparently as a
  selective edge under continued forward verification rather than a proven guarantee.
- **Out-of-sample archetype breakdown (5-day, net of 10 bps slippage):** Every uptrend category
  outperformed its downtrend/pullback counterpart on the 2020–2026 held-out window —
  `regulatory · uptrend` **+117.8 bps** (+0.379 ATR, 60 events), `mna · uptrend` **+38.2 bps**
  (+0.187 ATR) vs `mna · pullback` −4.2 bps, `management · uptrend` **+20.4 bps** vs
  `management · downtrend` −0.8 bps, and `earnings · uptrend` **+4.5 bps** vs `earnings · downtrend`
  −1.7 bps.
- **Live Paper-Trade Ledger (`site/data/paper.json`):** Running the Morning Action Board's setups
  forward with next-open entry (+5 bps), intraday `1.5× ATR` stop-outs, `2:1` target exits, and
  5-day time exits (-5 bps) stands at **68 trades (55 closed, 13 open)** with **+55.4 bps average
  net excess vs SPY** and a **50.9% beat-SPY rate** as of 9 Dec 2026 (3 target hits, 19 stop-outs,
  33 time exits).

### What the learned ranker is actually doing

The learned ranker has eighteen features. `catalyst-radar features` decomposes them by **leaving
each one out**, refitting the whole model on the train window without it, and measuring how far
the train window's top decile falls. The report window is never touched — this is a description of
the model, not a measurement of it. The full table is in
[`reports/features.md`](reports/features.md), and the interval on each contribution is a paired
one: whole days are resampled and both selections are scored on the resampled days, because
picks within a day are not independent.

**On the filings channel, the ranker is not using its features at all.** Every feature's
contribution is **0.00 bps** — the selection comes out identical with or without them — except
`type_regulatory`, at **+2.15 bps** over five days with an interval of [−0.62, +4.98] that
straddles zero. A learned model that cannot tell you which of its features it relies on, because
removing any of them changes nothing, is a model whose numbers are a property of the *sample* it
was fitted on rather than of the features. That is the sharpest reading of the filings channel's
result: the +24.3 bps over five days is a stable selection, not a set of features doing work.

**On the news channel — the one where the language model actually sits — exactly one feature
carries the model: the direction the model gave the event.**

| | Feature | Contribution (bps) | 95% interval | Established? |
|---|---|---:|---|---|
| | `direction_positive` | **+12.31** | [+1.58, +28.39] | **yes** |
| | `type_earnings` | +15.59 | [−28.12, +59.31] | no |
| | `type_macro` | +10.77 | [0.00, +25.91] | no |
| | `severity` | +4.62 | [−11.42, +21.97] | no |
| | `confidence` | −0.62 | [−15.69, +15.96] | no |
| | `log_outlets` | −1.06 | [−72.36, +47.37] | no |
| | `source_weight` | −35.94 | [−101.09, +2.73] | no |

Three features have a **negative** contribution: the model does *better* without them on its own
training data, which is what overfitting looks like — the feature was helping the model memorise
rather than generalise. None of them is established, and on the news channel's five-day horizon
nothing is established at all.

**What the null is about, precisely.** The filings channel's events come from the SEC's own item
codes, so the ranking that was measured is a statistical model over event types. **The language
model is not in that loop.** The model sits in the news channel, and the news channel now has a
measurement of its own — the first one, made on 8 December 2026, after the frozen November train
window was backfilled per company from the feed's own history.

**The news channel's first measurement is a null, and it is published as one.** With the backfill,
the train window holds **1,896** measurable events — above the 200 the harness needs before it will
fit anything — so a ranker is fitted for the first time on the channel where the model actually
sits. On the held-out December window, one day after the event:

| | System | Picks | Hit rate | Mean excess | 95% interval | p-value |
|---|---|---:|---:|---:|---|---:|
| | **Learned ranker** (fitted on November) | 34 | 44.1% | **−18.7 bps** | [−94.2, +52.8] | 0.762 |
| | Fixed priority score (nothing fitted) | 34 | 52.9% | −27.6 bps | [−144.3, +77.6] | 0.785 |
| | Boosted Catalyst×Market (`SYS-BOOSTED`) | 34 | 17.6% | −170.2 bps | [−270.8, −67.1] | 0.996 |
| B1 | Every name mentioned, equally weighted | 546 | 55.3% | +24.1 bps | [2.2, 45.9] | — |
| B2 | VADER sentiment, top decile | 57 | 52.6% | +3.9 bps | [−61.5, +62.7] | — |
| B4 | The watchlist itself, equally weighted, held | 4 | 75.0% | +34.1 bps | [5.1, 63.8] | — |

B4's four picks are a placeholder, not a measurement: the news channel's report window is five
trading days long, so a basket held over it has four measurable days in it. The number is shown
because it is what the pipeline produces, and it will grow into a measurement as the window does.

The learned ranking is **behind** the mentioned-basket by 42.8 bps, its interval includes zero, and
the permutation test puts it at p = 0.762 (and the 60-tree boosted ranker overfits badly on just
one month of November training data: −170.2 bps). On 34 picks over five trading days that is a
placeholder for a measurement rather than a measurement — and it is the first number published for
this channel, so it is published rather than withheld.

**The two collection rules disagree, and that disagreement is the finding.** The channel is
measured twice: once on every headline collected, and once on the backfilled headlines alone, so
that the train window and the report window were gathered the same way. On the whole corpus the
ranking returns −18.7 bps; on the backfilled headlines alone it returns **+40.2 bps** (26 picks,
interval [−28.4, +104.3], p = 0.460). **The sign flips.** Neither version is established — both
intervals include zero, and the dependence-aware versions (clustering whole companies, permuting
returns inside a trading week) are wider still — so the honest reading is not that either number
is the answer, but that **a five-day window is too short to tell a ranking from a coin flip**, and
that the collection rule is not a detail. The report window is re-cut as the corpus grows.

**The 5-day news horizon has nothing in it yet, for a reason worth stating.** The December report
window is five trading days old, and a five-day return needs five trading days after the event to
exist. The train window holds 1,883 measurable events, so this is the market not having got there
yet, not the pipeline producing nothing.

**The harness can see an edge when there is one.** That check is part of the test suite, not a
promise: on synthetic data where one candidate a day genuinely is more likely to rise, the same
select → evaluate → permute code recovers it (hit rate above 55%, p below 0.05), and on synthetic
data without one it reports a null. A null in this report is therefore a finding rather than a
broken measurement.

**The extractor's own direction calls, measured on the held-out window, are close to a coin flip.** On
the news events in the December report window where the model made a call, the direction it called
was right **49.1%** of the time (660 calls) on the whole corpus and **55.3%** (418 calls) on the
backfilled headlines alone. The second figure is the one under the single collection rule, and it
is the one to watch. With a sample that size neither interval excludes 50%, so this is not evidence
of anything — it is a number to watch as the corpus grows, published now because publishing it
later would look like cherry-picking. (It is measured against the index with the noise band, which
is the harder test: a stock can rise and still fail to beat the market.)

Reproduce it yourself:

```bash
catalyst-radar eval --channel both --horizon 1,5 --out results.md
```

## What the two extractors do with the same headline

Extractor A is a hosted model on the Gemini free tier. Extractor B is a 7B open model on a **private** Hugging Face ZeroGPU Space. Both answer the same prompt, with the same JSON contract, and both are read by the same deterministic guards. The ablation measures the gap between them; it does not pick a winner.

Over the **299** headlines both of them answered:

| Judgement | Agreement | Count |
|---|---|---|
| Is this an event at all | 73.2% | 219/299 |
| Which company | 93.9% | 46/49 |
| What kind of event | 70.9% | 212/299 |
| Which direction | 97.6% | 40/41 |

Direction agreement runs at **κ = 0.949** — far above what two models that know nothing of each other would produce. Where the two models both call a direction, they call the same one.

**Where they differ is the finding.** Against the same 50 hand labels: extractor A catches **10 of the 11** real events and raises one false alarm; extractor B finds **4 of the 11** and raises five. Both are contract-perfect — 99.8% and 99.7% schema-valid — and both are fast enough to run the shared sample (3.03 seconds a headline on the Space, 14.6 minutes against a 40 GPU-minute-a-day quota). A smaller open model is not less useful in principle; **at this particular job it is less accurate, and the number says so** rather than the preference deciding it.

Two details that stop a wrong inference. Extractor B quotes the whole headline in 89% of its rows — and so does extractor A, in 89% of the rows it passes, so that is a property of single-line headlines rather than a defect of one model. And extractor B is *more* conservative, not noisier: its guard-acceptance rate is 21.4% against extractor A's 37.2%, which is the same gap showing up from the other side.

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
| B4 | An equal-weight basket of the whole watchlist, held | "Is this about the events, or about the weighting?" |

B4 is the **control for the weighting question**. B0 and B1 are both equal-weighted baskets, so
both of them come out ahead of a cap-weighted index over the same years whether or not the events
chose well. B4 measures that second explanation on its own: an equal-weighted basket of the whole
watchlist, built from the project's own price history, held over the same window and entered on
the same rule the baselines in that channel use. If B4 lands near B0 and B1, their number was
about the way the basket was built rather than about the events — and the only number left that
could be about the events is the system's own margin over B0.

plus two decisions the harness makes for itself:

- **A noise band.** A 0.3% move is not a directional call. Moves that small count as misses,
  because counting them as wins inflates the hit rate.
- **A train / report split.** Scoring weights are tuned on one set of months and measured on a
  completely different set. Tuning and reporting on the same months is the easiest way to
  manufacture a result that isn't real.
- **A permutation test.** The bootstrap interval asks whether the result differs from zero; the
  permutation test asks the harder question — whether the *selection* beats a random selection of
  the same size. The second one is the one the project is judged on.
- **A power check.** The harness is run against synthetic data with a planted edge and against
  synthetic data without one, so "no edge found" is a measurement rather than an untested guess.

If the system does not beat the naive baseline, that gets published too.

## How it works

```
Mon–Fri market-aligned crons (13:05, 14:45, 21:15 UTC) + local run_premarket.py
     │
     ├── Google News RSS   → headlines                    (free, no key)  ← primary
     ├── GDELT DOC 2.0     → headlines                    (free, no key)  ← backup
     ├── SEC EDGAR 8-K     → filings + Exhibit 99.1 text  (free, no key)
     └── SEC EDGAR signals → Form 4 buys, 13D, S-3/424B5  (free, no key)
              │
     ingest → dedupe → filter quote pages → demote SEO churn → match watchlist
              │
     corpus/{headlines,extractions,returns,sec_signals,paper_trades}.jsonl
              │
     extract (Gemini + Qwen 7B ZeroGPU, one schema with materiality/recap/surprise)
              │   guards: ticker on watchlist · quotation verbatim
              │
     market context (daily OHLCV: SMA20/50/200, ATR-14, RVOL, RSI-14, 5d RS, SPY regime)
     + live pre-market/intraday quotes (--live-quotes) & gap guards
              │
     Morning Action Board (1 dossier/ticker → Actionable Longs / Watchlist / Avoid / Noise)
     + Paper-Trade Ledger (next-open +5 bps, intraday 1.5× ATR stop, 2:1 target, 5d exit)
              │
     SQLite → Cloudflare Pages dashboard (7 JSON feeds) + digest.md        ← live
              │
     eval harness: SYS-FIXED / LEARNED / BOOSTED / SELECTIVE vs B0–B4      ← live
```

Two guards stop the model from making things up, and both are deterministic rather than
trust-based: a ticker must exist in the active watchlist (`config/universe.txt`, or `sp400`/`sp900`
via `CATALYST_UNIVERSE_FILE`), and any sentence the model quotes must appear **verbatim** in the
source text. The prompt asks for that quotation on purpose — a model that has to produce a span of
the source has to have read it.

**Why the extraction record matters.** A headline window of one day means roughly 900 new headlines a
day. Reading every headline every day would mean asking for ~900 requests a day *per day of
history* — against a free tier that allows 10,000 a day. So each extraction row is filed against
the headline's `title_hash` (or filing accession number) and the extractor's name, and every CI run
restores that record before it starts. A source that has already been read is not offered again: a
full rerun over a settled store costs **zero** requests, and one new item costs exactly one.

## Data sources (all free, no API key required)

| Source | Provides | Limit |
|---|---|---|
| **Google News RSS** | Headlines, publisher, timestamp | Links are `news.google.com` redirects, not the publisher's own URL; titles carry a publisher prefix that is stripped |
| GDELT DOC 2.0 | Headlines, URLs, timestamps, source domain | No article body; history reaches back ~3 months; **currently refuses this address with HTTP 429** |
| GDELT Context 2.0 | The sentence matching the query | Rolling 72 hours |
| SEC `data.sec.gov` | Filing history, 8-K item codes, **Exhibit 99.1** press releases, **Form 4** XML insider buys, **Schedule 13D** activist stakes, **S-3/424B5/F-3** dilution alerts, ticker mapping | Needs a `User-Agent` with a contact; under 10 req/s |
| SEC full-text search | Full text of filings since 2001 | 2001 onward |
| `company_tickers.json` | Company name → ticker → CIK | Updated periodically, not guaranteed complete |
| Yahoo chart API (`includePrePost=true`) | Daily OHLCV bars (1970 → present) **and live pre-market/intraday quotes** | **Unofficial and keyless.** One request per ticker returns the full daily history; unfinished daily bars are excluded from return measurements, and partial intraday volume bars (`<20%` of 20d avg) fall back to the prior completed session for RVOL |
| yfinance | Optional fallback for daily price bars | Unofficial |

## What it will not do

- It is **not investment advice** and does not place live trades. Output is a conviction-ranked
  research dossier (Morning Action Board + Paper-Trade Ledger) where every setup links to its
  primary source, technical context, and explicit invalidation level so a human can verify it in
  seconds.
- It will not redistribute article text — only titles, links, and the system's own extraction.
- It will not claim to guarantee returns. The published backtest numbers and simulated paper-trade
  ledger report what the system actually achieved — including nulls, slippage, stop-outs, and wide
  confidence intervals.

## Scope

S&P 100 default (S&P 400 MidCap & S&P 900 ready) · US equities · news + 8-K/Ex-99.1 + Form 4/13D/dilution ·
OHLCV technicals + live pre-market quotes · Morning Action Board + Paper-Trade Ledger · two LLMs ·
walk-forward evaluation harness (`SYS-FIXED`/`LEARNED`/`BOOSTED`/`SELECTIVE` vs `B0`–`B4`) ·
hosted on **Cloudflare Pages** (no Netlify).

## Further reading

[`DESIGN.md`](DESIGN.md) — the full design and decision record: locked decisions with rationale
and the three rejected alternatives, module layout, the extraction schema, the 8-K item mapping,
the scoring formula, the evaluation design, a session-by-session build order, and the risk
register.

## Licence

MIT.
