# Catalyst Radar

> **Status: the collector, the extraction, the price join and the evaluation harness are built.**
> As of 7 Dec 2026 the project holds a real corpus — 35,982 SEC filings going back to 1994, and
> the last day's news headlines for every S&P 100 company. It reads those headlines with a language
> model, checks what the model says against two deterministic rules, ranks what it finds, and
> measures that ranking against five baselines on a window it was never tuned on.
>
> **The result is a null, and it is published as such.** On seven held-out years of filings
> (2020–2026: 5,691 measurable events, 1,609 top-decile picks) the learned ranking returned
> **+6.0 basis points** against the index over one day — inside its own confidence interval
> [−3.0, +15.4] — while the naive "every name mentioned" basket returned +2.1 bps and a random
> pick returned +1.1 bps. A permutation test puts the learned system's result at **p = 0.21**
> against a random selection of the same size. The market moves; the ranking does not yet know
> which way. Full numbers in [`results.md`](results.md).
>
> **And a control says most of what looked like a lead was the watchlist.** The fifth baseline,
> B4, is the watchlist's own return: an equal-weighted basket of the same 101 names, held over
> the same window. On the five-day filings horizon the learned ranking returned +24.3 bps —
> and B4, which reads nothing and picks no names, returned **+9.7 bps** over the same window.
> What is left that could be about event selection is the ranking's **+10.5 bps over a random
> mentioned name**, at a block-permutation p of 0.058 — not established. Both numbers are
> published side by side.
>
> What is *not* built yet: nothing in the measurement. Extractor B has run — the Space answered
> 300 headlines, and the ablation is in [`reports/ablation.md`](reports/ablation.md).
>
> The dashboard is live at [radar.leyesapps.com](https://radar.leyesapps.com).
>
> The design and every decision behind it are in [`DESIGN.md`](DESIGN.md).

**What it will do:** read the previous day's financial news and SEC filings, work out what
happened and which company it affects, then check on a backtest whether the stocks it flagged
actually moved.

Three things in that sentence do the work:

1. **It reads two kinds of source.** Financial news headlines (Google News RSS, with GDELT as a
   backup), and official SEC filings (EDGAR). Filings are free, official, precisely timestamped, and
   — importantly — the SEC already classifies what each filing is about, so the system only has to
   *interpret* them, not classify them.
2. **It turns prose into structured data.** A language model pulls out which company is involved,
   what kind of event it is, whether it looks good or bad for the business, and how serious it
   is. Two different models do this so they can be compared against each other.
3. **It measures itself.** The part that makes it trustworthy: a backtest harness that checks the
   system's top picks against five baselines, on a window the scoring was never tuned on.

## What is built right now

The **collector**, the **extraction stage**, the **price join**, the **evaluation harness** and the
**dashboard** are built. **Extractor B's Space** is written; it has not been run yet.

| Piece | State |
|---|---|
| Watchlist | 101 S&P 100 securities, snapshotted with an as-of date, refreshed by a script |
| SEC filings | **35,982** 8-K filings, 100 companies, **1994-01-10 → 2026-12-04**, every one carrying its item codes |
| News headlines | **11,726** distinct headlines — 3,405 collected daily, 8,321 backfilled per company so the frozen November train window has data in it — with syndicated copies flagged and generated quote pages filtered out |
| Dedupe | Exact-duplicate hashing plus near-duplicate detection, tuned against real pairs from the first collection |
| Durable corpus | `corpus/headlines.jsonl` and `corpus/extractions.jsonl` — committed, rebuilt into the store on demand, so the collection survives between runs |
| Daily collection | GitHub Actions, 06:17 UTC: restore both files → collect → extract the new headlines → measure → export → commit |
| Incremental extraction | A headline that has already been read is never read again — verified: a full rerun over a settled store costs **0 requests**, one new headline costs **1** |
| Extraction | One schema, two extractors (a hosted model on the Gemini free tier, and a small open model locally or on ZeroGPU), two deterministic guards, one row per source per extractor so the two can be compared. **Running against the live model** — the whole corpus has now been read: **10,536 unique headlines, 0 errors, 0 guard rejections**; the last run read 5,274 of them and flagged 2,264 events |
| Price join | 103 tickers, **1,026,850** daily bars, 1970 → 2026-12-07, from a keyless endpoint; the entry is chosen from the publication timestamp |
| Measured | **41,014** event-returns — what each flagged stock did next, against the index over the same window |
| Ranking | A fixed priority score (the design's formula) **and** a fitted ranker — an L2-regularised logistic regression over the same features, fitted on the train window only |
| Evaluation harness | B0–B4 baselines, a walk-forward loop, a bootstrap interval, a permutation test, **and two dependence-aware versions of both** — a clustered bootstrap that resamples whole companies, and a block permutation that shuffles returns inside a trading week so the market's runs stay intact. Both are harder to beat than the plain versions, and both are published beside them. **Plus a power check**: the same harness recovers a planted edge in synthetic data and reports a null when there is not one |
| Feature decomposition | `catalyst-radar features` — each of the ranker's eighteen features measured by **leaving it out** and refitting, on the **train window only**, with a paired day-level interval on every contribution. The report window is never touched. It is checked against planted data the same way the harness is: the same code recovers a feature it planted, and reports null when there is nothing to find |
| Daily digest | The one thing a reader meets every day, so it is the part that has to say something: the flagged events **ranked by the system's own score**, the events the market has **already answered** with their one-day and five-day move against the index, and a **scorecard** that counts how many beat the index by more than the noise band. The scorecard's own limits are printed with it — every flagged event counts separately, so a story several headlines carried is counted several times |
| Dashboard | **Live** at [radar.leyesapps.com](https://radar.leyesapps.com) — a static Cloudflare Pages site with no server, no database and no build step. It reads three JSON files the pipeline writes and **computes nothing itself**: the events and the counts come from the daily job, the measurement from the weekly one. The verdict it shows is read off the interval and the p-value, so the page cannot claim a result the numbers do not support. **The published counts never go down**: only the headlines, the extractions and the returns are in the durable corpus, so a runner that restores it holds a fraction of the filing history and the price history — the published summary is the floor, and the difference between the runner's own view and the project's is recorded in the file rather than hidden |
| Deploy | The daily job and the weekly evaluation **each deploy the site themselves**, at the end of the job that produced the data. A push made with `GITHUB_TOKEN` does not start a workflow run, so the commits these jobs make never reached the deploy workflow — the page was only ever refreshed when someone pushed from a laptop. The separate deploy workflow is manual, for a change made by hand |
| Ablation report | `catalyst-radar ablate` — two extractors on the sources they both read: schema-validity rate, guard-acceptance rate, agreement on company / event type / direction (with κ, the agreement beyond chance), and precision and recall against the hand-labelled sample. **Run against the live Space.** Over the 299 sources both extractors answered, they agree on 73.2% on whether there is an event at all, 93.9% on which company (46 of 49), 70.9% on what kind of event, and 97.6% on the direction (40 of 41), with κ = 0.949 on the direction. Against the same 50 hand labels, extractor A scores 90.9% precision and 90.9% recall, and extractor B 44.4% and 36.4%. **The report does not declare a winner** — it measures the gap |
| Hand-labelled sample | **50 headlines, hand-labelled** against a stated protocol — a discrete event about exactly one watchlist company, specific enough to plausibly move that stock. 11 are events. The draw was seeded and taken from headline text alone, so the labelling could not be anchored on what any model had said |
| Label score | `catalyst-radar score-labels` — one extractor against those 50 labels: precision, recall and whether it named the right company, with the count behind every rate. **Needs no second model**, so extractor A's own accuracy is measurable now: precision **90.9%** (10/11), recall **90.9%** (10/11), right company **90.9%** (10/11). Eleven true events is a small sample — one headline moves the rate by several points. Extractor B is scored on the same 50 labels: precision **44.4%** (4/9), recall **36.4%** (4/11), right company **36.4%** (4/11). Both are published side by side on the dashboard |
| Tests | **322 passing** |
| Extractor B | **The Space is written** (`space/`) — a Gradio app on Hugging Face ZeroGPU that answers the same prompt as extractor A with the same JSON contract, with the model placed on CUDA at module level, which is where ZeroGPU wants it. **And it has now run against the live endpoint**: `donne4real/catalyst-radar-extractor`, private, on `zero-a10g`, running `Qwen/Qwen2.5-7B-Instruct`. It read the whole 300-headline shared sample — 288 headlines, **0 errors, 1 unusable reply**, and 3.03 seconds a headline, which is 14.6 minutes against a 40 GPU-minute-a-day quota |
| Pilot | `python scripts/run_extractor_b.py --dry-run` shows exactly which headlines a run would read, with no call and no quota spent. Measured on the real store: the 300-headline sample resolves to **300 real headlines**, all **50** of the hand labels are inside it, so the ablation's precision and recall are computable on the same 50. The pilot itself is sized from a measurement — seconds per headline, JSON-validity rate and quota use — never from an estimate. **Measured on the live Space**: 12 hand-labelled headlines in **34.9 s (2.91 s a headline)**, 0 errors, 0 unusable replies; the full run of the remaining 288 took 873 s (**3.03 s a headline**) |
| Space contract | The two halves are checked against each other in the test suite, by reading the Space's own source: the endpoint name the Space declares is the one the client asks for, the components are wired in the order the client sends them, the model is loaded at module level and never inside the GPU call, and the model default in the code is the one the docs name. `python scripts/mutation_check.py` breaks the Space four ways on purpose and confirms the suite notices each one |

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
| | **Learned ranker** (fitted on November) | 33 | 42.4% | **−39.3 bps** | [−120.5, +42.7] | 0.515 |
| | Fixed priority score (nothing fitted) | 33 | 51.5% | −39.6 bps | [−161.2, +73.7] | 0.520 |
| B1 | Every name mentioned, equally weighted | 546 | 55.3% | +24.1 bps | [2.2, 45.9] | — |
| B2 | VADER sentiment, top decile | 57 | 52.6% | +3.9 bps | [−61.5, +62.7] | — |
| B4 | The watchlist itself, equally weighted, held | 4 | 75.0% | +34.1 bps | [5.1, 63.8] | — |

B4's four picks are a placeholder, not a measurement: the news channel's report window is five
trading days long, so a basket held over it has four measurable days in it. The number is shown
because it is what the pipeline produces, and it will grow into a measurement as the window does.

The learned ranking is **behind** the mentioned-basket by 63.4 bps, its interval includes zero, and
the permutation test puts it at p = 0.515. On 33 picks over five trading days that is a placeholder
for a measurement rather than a measurement — and it is the first number published for this channel,
so it is published rather than withheld.

**The two collection rules disagree, and that disagreement is the finding.** The channel is
measured twice: once on every headline collected, and once on the backfilled headlines alone, so
that the train window and the report window were gathered the same way. On the whole corpus the
ranking returns −39.3 bps; on the backfilled headlines alone it returns **+52.0 bps** (26 picks,
interval [−27.8, +123.9], p = 0.346). **The sign flips.** Neither version is established — both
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

## How it will work

```
06:17 UTC cron (GitHub Actions)
     │
     ├── Google News RSS   → headlines        (free, no key)  ← primary
     ├── GDELT DOC 2.0     → headlines        (free, no key)  ← backup
     └── SEC EDGAR         → 8-K filings      (free, no key)
              │
     ingest → dedupe → filter quote pages → match company names
              │
     corpus/headlines.jsonl  ← the durable record, committed to the repo
              │
     extract (two models, one schema, compared head-to-head)
              │   guards: ticker on the watchlist · quotation verbatim
              │
     corpus/extractions.jsonl  ← the extraction record, committed
              │
     score: severity × direction × source weight × coverage
     │          + the fitted ranker (logistic regression, train window only)
              │
     prices → join: what did the flagged stock do next, and the index?
              │
     SQLite → dashboard (Cloudflare Pages) + JSON feed          ← live
              │
     eval harness: backtest vs B0–B4, train/report split      ← built
```

Two guards stop the model from making things up, and both are deterministic rather than
trust-based: a ticker must exist in the S&P 100 list the system holds, and any sentence the model
quotes must appear **verbatim** in the source text. The prompt asks for that quotation on purpose —
a model that has to produce a span of the source has to have read it.

**Why the extraction record matters.** A headline window of one day means roughly 900 new headlines a
day. Reading every headline every day would mean asking for ~900 requests a day *per day of
history* — against a free tier that allows 10,000 a day. So each extraction row is filed against
the headline's `title_hash` and the extractor's name, and the daily job restores that record before
it starts. A headline that has already been read is not offered again: a full rerun over a settled
store costs **zero** requests, and one new headline costs exactly one.

## Data sources (all free, no API key required)

| Source | Provides | Limit |
|---|---|---|
| **Google News RSS** | Headlines, publisher, timestamp | Links are `news.google.com` redirects, not the publisher's own URL; titles carry a publisher prefix that is stripped |
| GDELT DOC 2.0 | Headlines, URLs, timestamps, source domain | No article body; history reaches back ~3 months; **currently refuses this address with HTTP 429** |
| GDELT Context 2.0 | The sentence matching the query | Rolling 72 hours |
| SEC `data.sec.gov` | Filing history, 8-K item codes, ticker mapping | Needs a `User-Agent` with a contact; under 10 req/s |
| SEC full-text search | Full text of filings since 2001 | 2001 onward |
| `company_tickers.json` | Company name → ticker → CIK | Updated periodically, not guaranteed complete |
| Yahoo chart API | Daily bars: open, high, low, close, volume | **Unofficial and keyless.** One request per ticker returns the whole history; the day's bar is published as the session runs, so an unfinished bar must be excluded from a measurement |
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
