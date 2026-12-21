# Catalyst Radar — evaluation

The ranking, measured against five baselines on a window it was not fitted on. Every number below comes from the harness in `src/catalyst_radar/eval/`, and the harness is checked against a market with a planted edge: on synthetic data where one candidate a day genuinely is more likely to rise, the same code recovers the edge (hit rate and a significant permutation p-value), and on synthetic data without one it reports a null. A null here is therefore a finding, not a broken measurement.

**These carry enough picks to compare anything:** news, 1-day; news, 1-day (backfilled headlines only); news, 5-day; news, 5-day (backfilled headlines only). The rest are shown as previews. The label comes from the size of the window, not from the channel's name, so it moves when the data moves.

| Channel | Horizon | Role | Window | Picks | Hit rate | Mean excess (bps) | 95% interval | p-value |
|---|---|---|---|---|---|---|---|---|
| filing | 1d | preview | 2020-01-01 → 2026-12-31 | 0 | — | — | — | — |
| filing | 5d | preview | 2020-01-01 → 2026-12-31 | 0 | — | — | — | — |
| news (every headline collected) | 1d | headline | 2026-12-01 → 2026-12-31 | 182 | 35.7% | -45.4 | [-82.8, -10.3] | 0.173 |
| news (backfilled headlines only) | 1d | headline | 2026-12-01 → 2026-12-31 | 35 | 42.9% | -18.0 | [-86.0, 50.8] | 0.700 |
| news (every headline collected) | 5d | headline | 2026-12-01 → 2026-12-31 | 96 | 42.7% | -100.7 | [-217.1, 11.2] | 0.519 |
| news (backfilled headlines only) | 5d | headline | 2026-12-01 → 2026-12-31 | 35 | 54.3% | 69.6 | [-98.0, 237.4] | 0.444 |

*Headline* means the window produced enough picks to compare anything. *Preview* means it did not — the numbers are shown because they are what the pipeline currently produces, not because they are a measurement.

---

## Catalyst Radar — evaluation: SEC filings, 1-day horizon — preview

_Train window 2004-01-01 → 2019-12-31 · report window 2020-01-01 → 2026-12-31_

Sixteen years of tuning, seven years of reporting. The report window covers the pandemic, the 2022 drawdown and the rate shock, so the number is not read off a quiet market.

**0** measurable events in the report window across **1,751** trading days. **0** measurable events in the train window. Top decile selected each day. Noise band 0.3%.

## The systems

| | System | Picks | Hit rate | Direction hit rate | Mean excess (bps) | 95% interval | 95% interval, clustered by company | IC | Coverage | Turnover |
|---|---|---|---|---|---|---|---|---|---|---|---|
| SYS-FIXED | Fixed priority score (nothing fitted) | 0 | — | — | — | — | — | — | 0.0% | — |
| B0 | Random name from the ones mentioned (average of 200 draws) | 0 | — | — | — | — | — | — | 0.0% | — |
| B1 | Equal-weight basket of every name mentioned | 0 | — | — | — | — | — | — | 0.0% | — |
| B4 | Equal-weighted basket of the watchlist over the same window (entered at the next close, the rule the baselines in this channel use) | 1,749 | 13.8% | — | 1.9 | [0.5, 3.3] | — | — | 99.9% | 0.0% |
| B3 | Buy and hold the index over the same window | 1,749 | 39.6% | — | 0.0 | [0.0, 0.0] | — | — | 100.0% | 0.0% |

*Hit rate* is the share of picks that beat the index by more than the noise band; a move inside the band counts as a miss. *Direction hit rate* is over the events where the system made a direction call — the fixed score calls from the extractor's direction, the learned one from its fitted probability — and the figure in brackets is how many calls it made. *Excess* is against the index over the same days. *IC* is the rank correlation between the score and the realised excess return. *Coverage* is the share of trading days on which the system produced a pick. *Turnover* is how much of the basket changed from one day to the next.

## What the comparison says

- **SYS-FIXED made 0 picks in this window.** A comparison at that size is not a measurement — it is a placeholder until the corpus grows, and no conclusion should be drawn from it either way.

## The permutation test

The picks are fixed — they come from the scores, which do not depend on the returns — and the returns are shuffled across every candidate in the window and then handed back to the picks. Under the null that the ranking carries no information, the selected names are no better than any other names, and the observed result is drawn from the same distribution as every shuffle.

| System | p-value | Null mean (bps) | Draws |
|---|---|---|---|
| SYS-FIXED | — | — | 0 |

## The permutation test, with the market's runs kept intact

**The picks are not independent.** The same company files again next week, and the market moves in runs, so shuffling returns across the *whole* window lets a pick be paired with a return from a completely different regime — the pandemic, the 2022 drawdown, a calm quarter. That makes the null above too wide and the p-value too small.

So the same test is run again, permuting returns *within* a trading week, which keeps a week's moves together. The null is then the honest one: the ranking did no better than picking at random inside the same weeks. It can only be harder to beat, and the block sizes are preserved exactly, so the null is computed on the same number of picks as the observation.

| System | p-value (block permutation) | Null mean (bps) | Weeks | Draws |
|---|---|---|---|---|
| SYS-FIXED | — | — | 0 | 0 |

The confidence intervals above have the same problem, and the same answer: the plain bootstrap resamples picks one at a time as if they were unrelated observations. The clustered interval resamples whole **companies**, so the dependence inside a company is kept. It can only be wider, and it is in the table above as `95% interval, clustered by company`.

## How the ranker was fitted

Nothing was fitted: the train window does not hold enough measurable events to fit a ranker honestly. The table above therefore holds the unfitted fixed score and the baselines only.
- The report window was never used to fit anything, to choose a hyper-parameter, or to choose a system.

## Notes

- The filings channel's events come from the SEC's own item codes, not from the language model. What this table measures is a statistical model over event types — it is **not** a measurement of the extraction.
- The picks are not independent — the same company files again next week and the market moves in runs — so the plain bootstrap interval and the whole-window permutation p-value are both, if anything, too confident. The clustered interval (resampling whole companies) and the block p-value (permuting within a trading week, so the market's runs stay intact) are the honest ones, and they can only be harder to beat.
- **B4 is the control for the weighting.** An equal-weighted basket of the watchlist, held over the same window, is measured the same way as every other system. B0 and B1 are both equal-weighted baskets of the names the corpus mentions, so if either of them comes out ahead of the index, the first thing to ask is whether B4 does too. If it does, the number was about the way the basket was built and not about the events, and the only number left that could be about the events is the system's own margin over B0. B4 enters the market on the same rule the baselines in its channel use, so the two describe the same window.
- **What B4 is, and what it is not.** It is the watchlist's own return: an equal-weighted, daily-rebalanced basket of the names this project tracks, built from the project's own price history and measured against SPY over the same window. It is **not** a claim about equal-weight investing. The watchlist is today's membership, so a basket built from it carries the survivorship of that membership; it is the S&P 100, not the S&P 500; and it is measured against a cap-weighted index, so part of any gap is the difference between two indices rather than between two weightings. What B4 answers is one question about this project's own numbers: how much of what the baselines and the system report is simply the watchlist.
- The train window holds only 0 measurable events, below the 200 needed to fit anything. Nothing was fitted, so there is no learned system in this table — only the fixed score and the baselines.
- The basket itself, measured: its annualised volatility is 20.0% against the index's 20.1%, it moves with the index at a correlation of 0.974, and 98–101 of the 101 names are present on every one of the 1,763 days the series covers. The basket is measured on 1,749 of the 1,751 trading days in the window. The series behaves like the basket it claims to be.

---

_Not investment advice. These are measured event studies, not recommendations._

---

## Catalyst Radar — evaluation: SEC filings, 5-day horizon — preview

_Train window 2004-01-01 → 2019-12-31 · report window 2020-01-01 → 2026-12-31_

Sixteen years of tuning, seven years of reporting. The report window covers the pandemic, the 2022 drawdown and the rate shock, so the number is not read off a quiet market.

**0** measurable events in the report window across **1,751** trading days. **0** measurable events in the train window. Top decile selected each day. Noise band 0.3%.

## The systems

| | System | Picks | Hit rate | Direction hit rate | Mean excess (bps) | 95% interval | 95% interval, clustered by company | IC | Coverage | Turnover |
|---|---|---|---|---|---|---|---|---|---|---|---|
| SYS-FIXED | Fixed priority score (nothing fitted) | 0 | — | — | — | — | — | — | 0.0% | — |
| B0 | Random name from the ones mentioned (average of 200 draws) | 0 | — | — | — | — | — | — | 0.0% | — |
| B1 | Equal-weight basket of every name mentioned | 0 | — | — | — | — | — | — | 0.0% | — |
| B4 | Equal-weighted basket of the watchlist over the same window (entered at the next close, the rule the baselines in this channel use) | 1,745 | 34.0% | — | 9.6 | [6.7, 12.6] | — | — | 99.7% | 0.0% |
| B3 | Buy and hold the index over the same window | 1,745 | 52.8% | — | 0.0 | [0.0, 0.0] | — | — | 100.0% | 0.0% |

*Hit rate* is the share of picks that beat the index by more than the noise band; a move inside the band counts as a miss. *Direction hit rate* is over the events where the system made a direction call — the fixed score calls from the extractor's direction, the learned one from its fitted probability — and the figure in brackets is how many calls it made. *Excess* is against the index over the same days. *IC* is the rank correlation between the score and the realised excess return. *Coverage* is the share of trading days on which the system produced a pick. *Turnover* is how much of the basket changed from one day to the next.

## What the comparison says

- **SYS-FIXED made 0 picks in this window.** A comparison at that size is not a measurement — it is a placeholder until the corpus grows, and no conclusion should be drawn from it either way.

## The permutation test

The picks are fixed — they come from the scores, which do not depend on the returns — and the returns are shuffled across every candidate in the window and then handed back to the picks. Under the null that the ranking carries no information, the selected names are no better than any other names, and the observed result is drawn from the same distribution as every shuffle.

| System | p-value | Null mean (bps) | Draws |
|---|---|---|---|
| SYS-FIXED | — | — | 0 |

## The permutation test, with the market's runs kept intact

**The picks are not independent.** The same company files again next week, and the market moves in runs, so shuffling returns across the *whole* window lets a pick be paired with a return from a completely different regime — the pandemic, the 2022 drawdown, a calm quarter. That makes the null above too wide and the p-value too small.

So the same test is run again, permuting returns *within* a trading week, which keeps a week's moves together. The null is then the honest one: the ranking did no better than picking at random inside the same weeks. It can only be harder to beat, and the block sizes are preserved exactly, so the null is computed on the same number of picks as the observation.

| System | p-value (block permutation) | Null mean (bps) | Weeks | Draws |
|---|---|---|---|---|
| SYS-FIXED | — | — | 0 | 0 |

The confidence intervals above have the same problem, and the same answer: the plain bootstrap resamples picks one at a time as if they were unrelated observations. The clustered interval resamples whole **companies**, so the dependence inside a company is kept. It can only be wider, and it is in the table above as `95% interval, clustered by company`.

## How the ranker was fitted

Nothing was fitted: the train window does not hold enough measurable events to fit a ranker honestly. The table above therefore holds the unfitted fixed score and the baselines only.
- The report window was never used to fit anything, to choose a hyper-parameter, or to choose a system.

## Notes

- The filings channel's events come from the SEC's own item codes, not from the language model. What this table measures is a statistical model over event types — it is **not** a measurement of the extraction.
- The picks are not independent — the same company files again next week and the market moves in runs — so the plain bootstrap interval and the whole-window permutation p-value are both, if anything, too confident. The clustered interval (resampling whole companies) and the block p-value (permuting within a trading week, so the market's runs stay intact) are the honest ones, and they can only be harder to beat.
- **B4 is the control for the weighting.** An equal-weighted basket of the watchlist, held over the same window, is measured the same way as every other system. B0 and B1 are both equal-weighted baskets of the names the corpus mentions, so if either of them comes out ahead of the index, the first thing to ask is whether B4 does too. If it does, the number was about the way the basket was built and not about the events, and the only number left that could be about the events is the system's own margin over B0. B4 enters the market on the same rule the baselines in its channel use, so the two describe the same window.
- **What B4 is, and what it is not.** It is the watchlist's own return: an equal-weighted, daily-rebalanced basket of the names this project tracks, built from the project's own price history and measured against SPY over the same window. It is **not** a claim about equal-weight investing. The watchlist is today's membership, so a basket built from it carries the survivorship of that membership; it is the S&P 100, not the S&P 500; and it is measured against a cap-weighted index, so part of any gap is the difference between two indices rather than between two weightings. What B4 answers is one question about this project's own numbers: how much of what the baselines and the system report is simply the watchlist.
- The train window holds only 0 measurable events, below the 200 needed to fit anything. Nothing was fitted, so there is no learned system in this table — only the fixed score and the baselines.
- The basket itself, measured: its annualised volatility is 20.0% against the index's 20.1%, it moves with the index at a correlation of 0.974, and 98–101 of the 101 names are present on every one of the 1,763 days the series covers. The basket is measured on 1,745 of the 1,751 trading days in the window. The series behaves like the basket it claims to be.

---

_Not investment advice. These are measured event studies, not recommendations._

---

## Catalyst Radar — evaluation: news, 1-day horizon — every headline collected

_Train window 2026-11-01 → 2026-11-30 · report window 2026-12-01 → 2026-12-31_

November is tuned on, December is reported on. The split was frozen before the backfill existed and has not been moved since; the backfill filled November under the same collection rule the report window is measured under, and the channel is published twice — once on every headline collected and once on the backfilled ones alone.

**6,152** measurable events in the report window across **14** trading days, up to 2026-12-17. **1,897** measurable events in the train window. Top decile selected each day. Noise band 0.3%.

## The systems

| | System | Picks | Hit rate | Direction hit rate | Mean excess (bps) | 95% interval | 95% interval, clustered by company | IC | Coverage | Turnover |
|---|---|---|---|---|---|---|---|---|---|---|---|
| SYS-FIXED | Fixed priority score (nothing fitted) | 182 | 46.2% | 45.1% (4747) | -17.6 | [-52.7, 16.6] | [-52.8, 17.0] | 0.085 | 92.9% | 88.1% |
| SYS-LEARNED | Learned ranker (L2=10, fitted on the train window) | 182 | 35.7% | 41.2% (6152) | -45.4 | [-82.8, -10.3] | [-91.0, 0.1] | -0.030 | 92.9% | 87.7% |
| SYS-BOOSTED | Boosted Catalyst×Market ranker (20 trees, ATR-norm) | 182 | 44.0% | 45.3% (6152) | 18.3 | [-22.0, 59.9] | [-20.9, 57.4] | -0.084 | 92.9% | 72.1% |
| SYS-SELECTIVE | Boosted + abstention (net of 10 bps slippage) | 17 | 35.3% | 45.3% (6152) | -146.3 | [-278.1, -20.2] | [-293.3, -9.0] | -0.084 | 78.6% | 45.1% |
| B0 | Random name from the ones mentioned (average of 200 draws) | 17 | 41.8% | — | 2.8 | [-97.4, 104.3] | — | — | 92.9% | 99.2% |
| B1 | Equal-weight basket of every name mentioned | 1,492 | 41.1% | — | 0.6 | [-10.4, 13.1] | [-11.0, 12.4] | — | 92.9% | 17.5% |
| B2 | VADER sentiment, top decile of the day's headlines | 155 | 40.6% | 40.4% (1324) | -18.1 | [-48.9, 13.8] | [-55.6, 15.9] | -0.012 | 92.9% | 87.1% |
| B4 | Equal-weighted basket of the watchlist over the same window (entered at the same day's close, the rule the baselines in this channel use) | 13 | 23.1% | — | 2.8 | [-16.9, 22.7] | — | — | 92.9% | 0.0% |
| B3 | Buy and hold the index over the same window | 12 | 33.3% | — | 0.0 | [0.0, 0.0] | — | — | 100.0% | 0.0% |

*Hit rate* is the share of picks that beat the index by more than the noise band; a move inside the band counts as a miss. *Direction hit rate* is over the events where the system made a direction call — the fixed score calls from the extractor's direction, the learned one from its fitted probability — and the figure in brackets is how many calls it made. *Excess* is against the index over the same days. *IC* is the rank correlation between the score and the realised excess return. *Coverage* is the share of trading days on which the system produced a pick. *Turnover* is how much of the basket changed from one day to the next.

## What the comparison says

- SYS-LEARNED is **behind** B0 by 48.2 bps (-45.4 vs 2.8).
- SYS-LEARNED is **behind** B1 by 46.0 bps (-45.4 vs 0.6).
- SYS-LEARNED is **behind** B2 by 27.3 bps (-45.4 vs -18.1).
- SYS-LEARNED is **behind** B3 by 45.4 bps (-45.4 vs 0.0).
- SYS-LEARNED is **behind** B4 by 48.2 bps (-45.4 vs 2.8).
- Fitting the ranker on the train window left it **behind** the unfitted fixed score by 27.8 bps.
- The 95% interval on SYS-LEARNED's excess return is [-82.8, -10.3] bps and does not include zero.
- The permutation test puts SYS-LEARNED's result at p = 0.173 — which is what a ranking with no edge looks like.

## The permutation test

The picks are fixed — they come from the scores, which do not depend on the returns — and the returns are shuffled across every candidate in the window and then handed back to the picks. Under the null that the ranking carries no information, the selected names are no better than any other names, and the observed result is drawn from the same distribution as every shuffle.

| System | p-value | Null mean (bps) | Draws |
|---|---|---|---|
| SYS-FIXED | 0.676 | -26.4 | 2,000 |
| SYS-LEARNED | 0.173 | -26.4 | 2,000 |
| SYS-BOOSTED | 0.662 | -26.0 | 2,000 |
| SYS-SELECTIVE | 0.062 | -26.3 | 2,000 |

## The permutation test, with the market's runs kept intact

**The picks are not independent.** The same company files again next week, and the market moves in runs, so shuffling returns across the *whole* window lets a pick be paired with a return from a completely different regime — the pandemic, the 2022 drawdown, a calm quarter. That makes the null above too wide and the p-value too small.

So the same test is run again, permuting returns *within* a trading week, which keeps a week's moves together. The null is then the honest one: the ranking did no better than picking at random inside the same weeks. It can only be harder to beat, and the block sizes are preserved exactly, so the null is computed on the same number of picks as the observation.

| System | p-value (block permutation) | Null mean (bps) | Weeks | Draws |
|---|---|---|---|---|
| SYS-FIXED | 0.677 | -26.2 | 3 | 2,000 |
| SYS-LEARNED | 0.181 | -26.2 | 3 | 2,000 |
| SYS-BOOSTED | 0.667 | -26.2 | 3 | 2,000 |
| SYS-SELECTIVE | 0.064 | -31.3 | 3 | 2,000 |

The confidence intervals above have the same problem, and the same answer: the plain bootstrap resamples picks one at a time as if they were unrelated observations. The clustered interval resamples whole **companies**, so the dependence inside a company is kept. It can only be wider, and it is in the table above as `95% interval, clustered by company`.

## How the ranker was fitted

- Regularisation strength chosen on the **train window** from 0.1, 1.0, 10.0; L2 = 10.
- The train-window objective at that setting was 53.9 bps — the gap between this and the report-window number is the size of the fitting.
- **Boosted Catalyst×Market ranker:** 20 depth-2 trees (L2=5.0, ATR-normalized target), abstention threshold +0.0588 (q=0.75) chosen on a chronological 75/25 inner split of the train window only.
- Top boosted split-gain features (train window): `spy_vol_20d` (42%), `rvol_log` (24%), `atr_pct` (21%), `ret_1d_atr` (12%), `rsi_centered` (1%).
- The report window was never used to fit anything, to choose a hyper-parameter, or to choose a system.

## Out-of-sample archetype breakdown (net of 10 bps slippage)

| Archetype | Events | Hit rate | Gross (bps) | Net (bps) | 95% interval (net) | Mean ATR | Verified? |
|---|---:|---:|---:|---:|---|---:|---|
| earnings · positive · downtrend | 62 | 64.5% | 305.4 | 295.4 | [192.5, 398.2] | +0.470 | yes |
| earnings · neutral · downtrend | 15 | 66.7% | 289.9 | 279.9 | [114.5, 460.8] | +0.522 | no |
| litigation · negative · uptrend | 32 | 75.0% | 128.7 | 118.7 | [56.5, 173.7] | +0.499 | yes |
| earnings · unclear · downtrend | 28 | 50.0% | 122.0 | 112.0 | [-16.4, 243.1] | +0.199 | no |
| management · positive · uptrend | 11 | 72.7% | 108.3 | 98.3 | [14.8, 182.9] | +0.400 | no |
| guidance · positive · downtrend | 75 | 44.0% | 103.7 | 93.7 | [11.6, 179.8] | +0.099 | yes |
| management · neutral · pullback | 11 | 54.5% | 103.0 | 93.0 | [37.0, 149.0] | +0.514 | no |
| regulatory · positive · unknown | 30 | 50.0% | 97.9 | 87.9 | [-11.3, 182.5] | +0.489 | no |
| mna · positive · downtrend | 43 | 58.1% | 94.9 | 84.9 | [-11.5, 176.5] | +0.201 | no |
| management · unclear · uptrend | 10 | 70.0% | 94.0 | 84.0 | [11.2, 156.0] | +0.352 | no |
| financing · neutral · uptrend | 16 | 43.8% | 80.6 | 70.6 | [-10.8, 148.4] | +0.314 | no |
| financing · unclear · unknown | 24 | 62.5% | 76.2 | 66.2 | [-29.0, 156.6] | +0.381 | no |

*Verified* requires at least 20 out-of-sample events, positive net mean excess after 10 bps round-trip slippage, and a 95% bootstrap interval strictly above zero.

## Notes

- The news channel is where the language model sits. Its corpus now reaches back before its own train window, because the frozen November train window was **backfilled** per company from the feed's own history rather than collected — so the two windows were not gathered the same way. The channel is therefore measured twice: once on every headline collected, and once on the backfilled headlines alone, where both windows share one collection rule. The split was frozen before the backfill existed and has not been moved since.
- The picks are not independent — the same company files again next week and the market moves in runs — so the plain bootstrap interval and the whole-window permutation p-value are both, if anything, too confident. The clustered interval (resampling whole companies) and the block p-value (permuting within a trading week, so the market's runs stay intact) are the honest ones, and they can only be harder to beat.
- **B4 is the control for the weighting.** An equal-weighted basket of the watchlist, held over the same window, is measured the same way as every other system. B0 and B1 are both equal-weighted baskets of the names the corpus mentions, so if either of them comes out ahead of the index, the first thing to ask is whether B4 does too. If it does, the number was about the way the basket was built and not about the events, and the only number left that could be about the events is the system's own margin over B0. B4 enters the market on the same rule the baselines in its channel use, so the two describe the same window.
- **What B4 is, and what it is not.** It is the watchlist's own return: an equal-weighted, daily-rebalanced basket of the names this project tracks, built from the project's own price history and measured against SPY over the same window. It is **not** a claim about equal-weight investing. The watchlist is today's membership, so a basket built from it carries the survivorship of that membership; it is the S&P 100, not the S&P 500; and it is measured against a cap-weighted index, so part of any gap is the difference between two indices rather than between two weightings. What B4 answers is one question about this project's own numbers: how much of what the baselines and the system report is simply the watchlist.
- The basket itself, measured: its annualised volatility is 23.4% against the index's 27.7%, it moves with the index at a correlation of 0.977, and 101–101 of the 101 names are present on every one of the 26 days the series covers. The basket is measured on 13 of the 14 trading days in the window. The series behaves like the basket it claims to be.

---

_Not investment advice. These are measured event studies, not recommendations._

---

## Catalyst Radar — evaluation: news, 1-day horizon — one collection rule (backfilled headlines only)

_Train window 2026-11-01 → 2026-11-30 · report window 2026-12-01 → 2026-12-31_

November is tuned on, December is reported on. The split was frozen before the backfill existed and has not been moved since; the backfill filled November under the same collection rule the report window is measured under, and the channel is published twice — once on every headline collected and once on the backfilled ones alone.

**723** measurable events in the report window across **14** trading days, up to 2026-12-08. **1,864** measurable events in the train window. Top decile selected each day. Noise band 0.3%.

## The systems

| | System | Picks | Hit rate | Direction hit rate | Mean excess (bps) | 95% interval | 95% interval, clustered by company | IC | Coverage | Turnover |
|---|---|---|---|---|---|---|---|---|---|---|---|
| SYS-FIXED | Fixed priority score (nothing fitted) | 35 | 54.3% | 53.5% (553) | 28.1 | [-78.0, 115.2] | [-88.8, 118.6] | 0.143 | 42.9% | 97.4% |
| SYS-LEARNED | Learned ranker (L2=10, fitted on the train window) | 35 | 42.9% | 44.0% (723) | -18.0 | [-86.0, 50.8] | [-85.4, 49.1] | -0.071 | 42.9% | 91.6% |
| SYS-BOOSTED | Boosted Catalyst×Market ranker (20 trees, ATR-norm) | 35 | 28.6% | 39.1% (723) | -108.2 | [-207.2, -7.3] | [-213.5, -7.8] | -0.075 | 42.9% | 87.4% |
| SYS-SELECTIVE | Boosted + abstention (net of 10 bps slippage) | 5 | 0.0% | 39.1% (723) | -90.4 | [-147.6, -33.3] | [-147.6, -4.7] | -0.075 | 28.6% | 25.0% |
| B0 | Random name from the ones mentioned (average of 200 draws) | 17 | 41.8% | — | 2.8 | [-97.4, 104.3] | — | — | 92.9% | 99.2% |
| B1 | Equal-weight basket of every name mentioned | 1,492 | 41.1% | — | 0.6 | [-10.4, 13.1] | [-11.0, 12.4] | — | 92.9% | 17.5% |
| B2 | VADER sentiment, top decile of the day's headlines | 155 | 40.6% | 40.4% (1324) | -18.1 | [-48.9, 13.8] | [-55.6, 15.9] | -0.012 | 92.9% | 87.1% |
| B4 | Equal-weighted basket of the watchlist over the same window (entered at the same day's close, the rule the baselines in this channel use) | 13 | 23.1% | — | 2.8 | [-16.9, 22.7] | — | — | 92.9% | 0.0% |
| B3 | Buy and hold the index over the same window | 12 | 33.3% | — | 0.0 | [0.0, 0.0] | — | — | 100.0% | 0.0% |

*Hit rate* is the share of picks that beat the index by more than the noise band; a move inside the band counts as a miss. *Direction hit rate* is over the events where the system made a direction call — the fixed score calls from the extractor's direction, the learned one from its fitted probability — and the figure in brackets is how many calls it made. *Excess* is against the index over the same days. *IC* is the rank correlation between the score and the realised excess return. *Coverage* is the share of trading days on which the system produced a pick. *Turnover* is how much of the basket changed from one day to the next.

## What the comparison says

- SYS-LEARNED is **behind** B0 by 20.8 bps (-18.0 vs 2.8).
- SYS-LEARNED is **behind** B1 by 18.6 bps (-18.0 vs 0.6).
- SYS-LEARNED is **ahead of** B2 by 0.1 bps (-18.0 vs -18.1).
- SYS-LEARNED is **behind** B3 by 18.0 bps (-18.0 vs 0.0).
- SYS-LEARNED is **behind** B4 by 20.8 bps (-18.0 vs 2.8).
- Fitting the ranker on the train window left it **behind** the unfitted fixed score by 46.1 bps.
- The 95% interval on SYS-LEARNED's excess return is [-86.0, 50.8] bps and includes zero, so the gap between the systems is not established by this window.
- The permutation test puts SYS-LEARNED's result at p = 0.700 — which is what a ranking with no edge looks like.

## The permutation test

The picks are fixed — they come from the scores, which do not depend on the returns — and the returns are shuffled across every candidate in the window and then handed back to the picks. Under the null that the ranking carries no information, the selected names are no better than any other names, and the observed result is drawn from the same distribution as every shuffle.

| System | p-value | Null mean (bps) | Draws |
|---|---|---|---|
| SYS-FIXED | 0.517 | -4.8 | 2,000 |
| SYS-LEARNED | 0.700 | -5.4 | 2,000 |
| SYS-BOOSTED | 0.013 | -4.4 | 2,000 |
| SYS-SELECTIVE | 0.458 | -4.2 | 2,000 |

## The permutation test, with the market's runs kept intact

**The picks are not independent.** The same company files again next week, and the market moves in runs, so shuffling returns across the *whole* window lets a pick be paired with a return from a completely different regime — the pandemic, the 2022 drawdown, a calm quarter. That makes the null above too wide and the p-value too small.

So the same test is run again, permuting returns *within* a trading week, which keeps a week's moves together. The null is then the honest one: the ranking did no better than picking at random inside the same weeks. It can only be harder to beat, and the block sizes are preserved exactly, so the null is computed on the same number of picks as the observation.

| System | p-value (block permutation) | Null mean (bps) | Weeks | Draws |
|---|---|---|---|---|
| SYS-FIXED | 0.509 | -4.2 | 2 | 2,000 |
| SYS-LEARNED | 0.681 | -4.2 | 2 | 2,000 |
| SYS-BOOSTED | 0.011 | -4.2 | 2 | 2,000 |
| SYS-SELECTIVE | 0.454 | -0.2 | 2 | 2,000 |

The confidence intervals above have the same problem, and the same answer: the plain bootstrap resamples picks one at a time as if they were unrelated observations. The clustered interval resamples whole **companies**, so the dependence inside a company is kept. It can only be wider, and it is in the table above as `95% interval, clustered by company`.

## How the ranker was fitted

- Regularisation strength chosen on the **train window** from 0.1, 1.0, 10.0; L2 = 10.
- The train-window objective at that setting was 45.2 bps — the gap between this and the report-window number is the size of the fitting.
- **Boosted Catalyst×Market ranker:** 20 depth-2 trees (L2=5.0, ATR-normalized target), abstention threshold +0.0623 (q=0.75) chosen on a chronological 75/25 inner split of the train window only.
- Top boosted split-gain features (train window): `spy_vol_20d` (64%), `atr_pct` (14%), `rvol_log` (11%), `ret_1d_atr` (8%), `rsi_centered` (3%).
- The report window was never used to fit anything, to choose a hyper-parameter, or to choose a system.

## Out-of-sample archetype breakdown (net of 10 bps slippage)

| Archetype | Events | Hit rate | Gross (bps) | Net (bps) | 95% interval (net) | Mean ATR | Verified? |
|---|---:|---:|---:|---:|---|---:|---|
| other · positive · pullback | 10 | 60.0% | 111.9 | 101.9 | [42.8, 167.9] | +0.546 | no |
| financing · positive · downtrend | 10 | 60.0% | 75.5 | 65.5 | [-56.5, 176.9] | +0.271 | no |
| product · positive · uptrend | 66 | 50.0% | 54.1 | 44.1 | [-4.9, 91.4] | +0.245 | no |
| product · positive · downtrend | 43 | 55.8% | 53.8 | 43.8 | [-19.8, 110.2] | +0.229 | no |
| product · positive · pullback | 30 | 50.0% | 50.0 | 40.0 | [-8.4, 83.9] | +0.242 | no |
| management · neutral · uptrend | 15 | 66.7% | 35.5 | 25.5 | [-113.5, 152.1] | +0.248 | no |
| guidance · positive · uptrend | 11 | 45.5% | 33.8 | 23.8 | [-53.5, 104.1] | +0.164 | no |
| guidance · negative · downtrend | 10 | 20.0% | 27.7 | 17.7 | [-102.0, 144.4] | -0.001 | no |
| financing · positive · uptrend | 21 | 52.4% | 15.6 | 5.6 | [-79.7, 92.8] | +0.157 | no |
| other · positive · uptrend | 14 | 35.7% | 7.1 | -2.9 | [-108.8, 111.1] | +0.152 | no |
| earnings · positive · uptrend | 13 | 38.5% | 5.4 | -4.6 | [-72.7, 67.2] | +0.041 | no |
| other · positive · downtrend | 16 | 43.8% | -5.3 | -15.3 | [-114.8, 85.2] | +0.009 | no |

*Verified* requires at least 20 out-of-sample events, positive net mean excess after 10 bps round-trip slippage, and a 95% bootstrap interval strictly above zero.

## Notes

- The news channel is where the language model sits. Its corpus now reaches back before its own train window, because the frozen November train window was **backfilled** per company from the feed's own history rather than collected — so the two windows were not gathered the same way. The channel is therefore measured twice: once on every headline collected, and once on the backfilled headlines alone, where both windows share one collection rule. The split was frozen before the backfill existed and has not been moved since.
- The picks are not independent — the same company files again next week and the market moves in runs — so the plain bootstrap interval and the whole-window permutation p-value are both, if anything, too confident. The clustered interval (resampling whole companies) and the block p-value (permuting within a trading week, so the market's runs stay intact) are the honest ones, and they can only be harder to beat.
- **B4 is the control for the weighting.** An equal-weighted basket of the watchlist, held over the same window, is measured the same way as every other system. B0 and B1 are both equal-weighted baskets of the names the corpus mentions, so if either of them comes out ahead of the index, the first thing to ask is whether B4 does too. If it does, the number was about the way the basket was built and not about the events, and the only number left that could be about the events is the system's own margin over B0. B4 enters the market on the same rule the baselines in its channel use, so the two describe the same window.
- **What B4 is, and what it is not.** It is the watchlist's own return: an equal-weighted, daily-rebalanced basket of the names this project tracks, built from the project's own price history and measured against SPY over the same window. It is **not** a claim about equal-weight investing. The watchlist is today's membership, so a basket built from it carries the survivorship of that membership; it is the S&P 100, not the S&P 500; and it is measured against a cap-weighted index, so part of any gap is the difference between two indices rather than between two weightings. What B4 answers is one question about this project's own numbers: how much of what the baselines and the system report is simply the watchlist.
- The basket itself, measured: its annualised volatility is 23.4% against the index's 27.7%, it moves with the index at a correlation of 0.977, and 101–101 of the 101 names are present on every one of the 26 days the series covers. The basket is measured on 13 of the 14 trading days in the window. The series behaves like the basket it claims to be.

---

_Not investment advice. These are measured event studies, not recommendations._

---

## Catalyst Radar — evaluation: news, 5-day horizon — every headline collected

_Train window 2026-11-01 → 2026-11-30 · report window 2026-12-01 → 2026-12-31_

November is tuned on, December is reported on. The split was frozen before the backfill existed and has not been moved since; the backfill filled November under the same collection rule the report window is measured under, and the channel is published twice — once on every headline collected and once on the backfilled ones alone.

**3,366** measurable events in the report window across **14** trading days, up to 2026-12-13. **1,897** measurable events in the train window. Top decile selected each day. Noise band 0.3%.

## The systems

| | System | Picks | Hit rate | Direction hit rate | Mean excess (bps) | 95% interval | 95% interval, clustered by company | IC | Coverage | Turnover |
|---|---|---|---|---|---|---|---|---|---|---|---|
| SYS-FIXED | Fixed priority score (nothing fitted) | 96 | 38.5% | 48.9% (2605) | -74.4 | [-184.8, 40.2] | [-193.7, 45.1] | 0.127 | 64.3% | 88.3% |
| SYS-LEARNED | Learned ranker (L2=10, fitted on the train window) | 96 | 42.7% | 37.3% (3366) | -100.7 | [-217.1, 11.2] | [-225.1, 27.5] | 0.038 | 64.3% | 88.6% |
| SYS-BOOSTED | Boosted Catalyst×Market ranker (60 trees, ATR-norm) | 96 | 44.8% | 53.5% (3366) | -90.2 | [-178.8, -4.6] | [-222.1, 41.1] | 0.091 | 64.3% | 77.7% |
| SYS-SELECTIVE | Boosted + abstention (net of 10 bps slippage) | 54 | 51.9% | 53.5% (3366) | 11.4 | [-94.0, 113.2] | [-133.2, 155.4] | 0.091 | 57.1% | 81.4% |
| B0 | Random name from the ones mentioned (average of 200 draws) | 13 | 40.7% | — | -34.4 | [-277.3, 224.0] | — | — | 64.3% | 99.2% |
| B1 | Equal-weight basket of every name mentioned | 1,116 | 41.9% | — | -10.9 | [-39.8, 19.8] | [-66.1, 43.7] | — | 64.3% | 18.6% |
| B2 | VADER sentiment, top decile of the day's headlines | 116 | 40.5% | 46.1% (978) | -81.5 | [-153.1, -1.4] | [-165.2, 13.7] | 0.000 | 64.3% | 88.0% |
| B4 | Equal-weighted basket of the watchlist over the same window (entered at the same day's close, the rule the baselines in this channel use) | 9 | 33.3% | — | -1.6 | [-43.7, 43.5] | — | — | 64.3% | 0.0% |
| B3 | Buy and hold the index over the same window | 8 | 25.0% | — | 0.0 | [0.0, 0.0] | — | — | 100.0% | 0.0% |

*Hit rate* is the share of picks that beat the index by more than the noise band; a move inside the band counts as a miss. *Direction hit rate* is over the events where the system made a direction call — the fixed score calls from the extractor's direction, the learned one from its fitted probability — and the figure in brackets is how many calls it made. *Excess* is against the index over the same days. *IC* is the rank correlation between the score and the realised excess return. *Coverage* is the share of trading days on which the system produced a pick. *Turnover* is how much of the basket changed from one day to the next.

## What the comparison says

- SYS-LEARNED is **behind** B0 by 66.3 bps (-100.7 vs -34.4).
- SYS-LEARNED is **behind** B1 by 89.8 bps (-100.7 vs -10.9).
- SYS-LEARNED is **behind** B2 by 19.2 bps (-100.7 vs -81.5).
- SYS-LEARNED is **behind** B3 by 100.7 bps (-100.7 vs 0.0).
- SYS-LEARNED is **behind** B4 by 99.1 bps (-100.7 vs -1.6).
- Fitting the ranker on the train window left it **behind** the unfitted fixed score by 26.3 bps.
- The 95% interval on SYS-LEARNED's excess return is [-217.1, 11.2] bps and includes zero, so the gap between the systems is not established by this window.
- The permutation test puts SYS-LEARNED's result at p = 0.519 — which is what a ranking with no edge looks like.

## The permutation test

The picks are fixed — they come from the scores, which do not depend on the returns — and the returns are shuffled across every candidate in the window and then handed back to the picks. Under the null that the ranking carries no information, the selected names are no better than any other names, and the observed result is drawn from the same distribution as every shuffle.

| System | p-value | Null mean (bps) | Draws |
|---|---|---|---|
| SYS-FIXED | 0.703 | -102.0 | 2,000 |
| SYS-LEARNED | 0.519 | -102.9 | 2,000 |
| SYS-BOOSTED | 0.580 | -102.8 | 2,000 |
| SYS-SELECTIVE | 0.905 | -103.6 | 2,000 |

## The permutation test, with the market's runs kept intact

**The picks are not independent.** The same company files again next week, and the market moves in runs, so shuffling returns across the *whole* window lets a pick be paired with a return from a completely different regime — the pandemic, the 2022 drawdown, a calm quarter. That makes the null above too wide and the p-value too small.

So the same test is run again, permuting returns *within* a trading week, which keeps a week's moves together. The null is then the honest one: the ranking did no better than picking at random inside the same weeks. It can only be harder to beat, and the block sizes are preserved exactly, so the null is computed on the same number of picks as the observation.

| System | p-value (block permutation) | Null mean (bps) | Weeks | Draws |
|---|---|---|---|---|
| SYS-FIXED | 0.671 | -98.2 | 2 | 2,000 |
| SYS-LEARNED | 0.484 | -98.2 | 2 | 2,000 |
| SYS-BOOSTED | 0.563 | -98.2 | 2 | 2,000 |
| SYS-SELECTIVE | 0.882 | -87.6 | 2 | 2,000 |

The confidence intervals above have the same problem, and the same answer: the plain bootstrap resamples picks one at a time as if they were unrelated observations. The clustered interval resamples whole **companies**, so the dependence inside a company is kept. It can only be wider, and it is in the table above as `95% interval, clustered by company`.

## How the ranker was fitted

- Regularisation strength chosen on the **train window** from 0.1, 1.0, 10.0; L2 = 10.
- The train-window objective at that setting was 149.8 bps — the gap between this and the report-window number is the size of the fitting.
- **Boosted Catalyst×Market ranker:** 60 depth-2 trees (L2=5.0, ATR-normalized target), abstention threshold +0.2687 (q=0.75) chosen on a chronological 75/25 inner split of the train window only.
- Top boosted split-gain features (train window): `rs_5d_vs_spy` (24%), `rsi_centered` (20%), `atr_pct` (20%), `rvol_log` (15%), `spy_vol_20d` (12%).
- The report window was never used to fit anything, to choose a hyper-parameter, or to choose a system.

## Out-of-sample archetype breakdown (net of 10 bps slippage)

| Archetype | Events | Hit rate | Gross (bps) | Net (bps) | 95% interval (net) | Mean ATR | Verified? |
|---|---:|---:|---:|---:|---|---:|---|
| earnings · positive · downtrend | 36 | 72.2% | 1,068.3 | 1,058.3 | [727.7, 1,357.4] | +1.760 | yes |
| earnings · unclear · downtrend | 19 | 68.4% | 723.7 | 713.7 | [297.9, 1,119.5] | +1.117 | no |
| earnings · neutral · downtrend | 11 | 63.6% | 683.0 | 673.0 | [156.3, 1,230.7] | +1.012 | no |
| mna · negative · downtrend | 15 | 100.0% | 386.7 | 376.7 | [263.1, 490.2] | +0.627 | no |
| guidance · positive · downtrend | 55 | 52.7% | 352.6 | 342.6 | [136.7, 546.1] | +0.558 | yes |
| financing · positive · rebound | 10 | 40.0% | 228.0 | 218.0 | [-301.5, 732.8] | +0.426 | no |
| mna · positive · uptrend | 29 | 75.9% | 172.9 | 162.9 | [69.9, 254.2] | +0.779 | yes |
| other · negative · pullback | 12 | 66.7% | 154.8 | 144.8 | [-27.1, 303.9] | +0.471 | no |
| financing · positive · downtrend | 38 | 50.0% | 141.9 | 131.9 | [-82.6, 370.0] | +0.254 | no |
| regulatory · negative · pullback | 19 | 78.9% | 129.2 | 119.2 | [5.9, 216.4] | +0.398 | no |
| product · negative · uptrend | 12 | 75.0% | 115.6 | 105.6 | [-314.4, 458.4] | +0.533 | no |
| management · negative · pullback | 15 | 100.0% | 112.7 | 102.7 | [101.8, 103.4] | +0.759 | no |

*Verified* requires at least 20 out-of-sample events, positive net mean excess after 10 bps round-trip slippage, and a 95% bootstrap interval strictly above zero.

## Notes

- The news channel is where the language model sits. Its corpus now reaches back before its own train window, because the frozen November train window was **backfilled** per company from the feed's own history rather than collected — so the two windows were not gathered the same way. The channel is therefore measured twice: once on every headline collected, and once on the backfilled headlines alone, where both windows share one collection rule. The split was frozen before the backfill existed and has not been moved since.
- The picks are not independent — the same company files again next week and the market moves in runs — so the plain bootstrap interval and the whole-window permutation p-value are both, if anything, too confident. The clustered interval (resampling whole companies) and the block p-value (permuting within a trading week, so the market's runs stay intact) are the honest ones, and they can only be harder to beat.
- **B4 is the control for the weighting.** An equal-weighted basket of the watchlist, held over the same window, is measured the same way as every other system. B0 and B1 are both equal-weighted baskets of the names the corpus mentions, so if either of them comes out ahead of the index, the first thing to ask is whether B4 does too. If it does, the number was about the way the basket was built and not about the events, and the only number left that could be about the events is the system's own margin over B0. B4 enters the market on the same rule the baselines in its channel use, so the two describe the same window.
- **What B4 is, and what it is not.** It is the watchlist's own return: an equal-weighted, daily-rebalanced basket of the names this project tracks, built from the project's own price history and measured against SPY over the same window. It is **not** a claim about equal-weight investing. The watchlist is today's membership, so a basket built from it carries the survivorship of that membership; it is the S&P 100, not the S&P 500; and it is measured against a cap-weighted index, so part of any gap is the difference between two indices rather than between two weightings. What B4 answers is one question about this project's own numbers: how much of what the baselines and the system report is simply the watchlist.
- The basket itself, measured: its annualised volatility is 23.4% against the index's 27.7%, it moves with the index at a correlation of 0.977, and 101–101 of the 101 names are present on every one of the 26 days the series covers. The basket is measured on 9 of the 14 trading days in the window. The series behaves like the basket it claims to be.

---

_Not investment advice. These are measured event studies, not recommendations._

---

## Catalyst Radar — evaluation: news, 5-day horizon — one collection rule (backfilled headlines only)

_Train window 2026-11-01 → 2026-11-30 · report window 2026-12-01 → 2026-12-31_

November is tuned on, December is reported on. The split was frozen before the backfill existed and has not been moved since; the backfill filled November under the same collection rule the report window is measured under, and the channel is published twice — once on every headline collected and once on the backfilled ones alone.

**723** measurable events in the report window across **14** trading days, up to 2026-12-08. **1,864** measurable events in the train window. Top decile selected each day. Noise band 0.3%.

## The systems

| | System | Picks | Hit rate | Direction hit rate | Mean excess (bps) | 95% interval | 95% interval, clustered by company | IC | Coverage | Turnover |
|---|---|---|---|---|---|---|---|---|---|---|---|
| SYS-FIXED | Fixed priority score (nothing fitted) | 35 | 51.4% | 54.1% (553) | 82.4 | [-123.5, 285.6] | [-122.1, 278.4] | 0.130 | 42.9% | 97.4% |
| SYS-LEARNED | Learned ranker (L2=1, fitted on the train window) | 35 | 54.3% | 53.3% (723) | 69.6 | [-98.0, 237.4] | [-73.8, 233.1] | 0.102 | 42.9% | 88.9% |
| SYS-BOOSTED | Boosted Catalyst×Market ranker (40 trees, ATR-norm) | 35 | 71.4% | 59.1% (723) | 151.3 | [65.1, 231.9] | [48.6, 238.6] | 0.233 | 42.9% | 83.2% |
| SYS-SELECTIVE | Boosted + abstention (net of 10 bps slippage) | 35 | 68.6% | 59.1% (723) | 141.3 | [55.1, 221.9] | [38.6, 228.6] | 0.233 | 42.9% | 83.2% |
| B0 | Random name from the ones mentioned (average of 200 draws) | 13 | 40.7% | — | -34.4 | [-277.3, 224.0] | — | — | 64.3% | 99.2% |
| B1 | Equal-weight basket of every name mentioned | 1,116 | 41.9% | — | -10.9 | [-39.8, 19.8] | [-66.1, 43.7] | — | 64.3% | 18.6% |
| B2 | VADER sentiment, top decile of the day's headlines | 116 | 40.5% | 46.1% (978) | -81.5 | [-153.1, -1.4] | [-165.2, 13.7] | 0.000 | 64.3% | 88.0% |
| B4 | Equal-weighted basket of the watchlist over the same window (entered at the same day's close, the rule the baselines in this channel use) | 9 | 33.3% | — | -1.6 | [-43.7, 43.5] | — | — | 64.3% | 0.0% |
| B3 | Buy and hold the index over the same window | 8 | 25.0% | — | 0.0 | [0.0, 0.0] | — | — | 100.0% | 0.0% |

*Hit rate* is the share of picks that beat the index by more than the noise band; a move inside the band counts as a miss. *Direction hit rate* is over the events where the system made a direction call — the fixed score calls from the extractor's direction, the learned one from its fitted probability — and the figure in brackets is how many calls it made. *Excess* is against the index over the same days. *IC* is the rank correlation between the score and the realised excess return. *Coverage* is the share of trading days on which the system produced a pick. *Turnover* is how much of the basket changed from one day to the next.

## What the comparison says

- SYS-LEARNED is **ahead of** B0 by 103.9 bps (69.6 vs -34.4).
- SYS-LEARNED is **ahead of** B1 by 80.5 bps (69.6 vs -10.9).
- SYS-LEARNED is **ahead of** B2 by 151.0 bps (69.6 vs -81.5).
- SYS-LEARNED is **ahead of** B3 by 69.6 bps (69.6 vs 0.0).
- SYS-LEARNED is **ahead of** B4 by 71.2 bps (69.6 vs -1.6).
- Fitting the ranker on the train window left it **behind** the unfitted fixed score by 12.9 bps.
- The 95% interval on SYS-LEARNED's excess return is [-98.0, 237.4] bps and includes zero, so the gap between the systems is not established by this window.
- The permutation test puts SYS-LEARNED's result at p = 0.444 — which is what a ranking with no edge looks like.

## The permutation test

The picks are fixed — they come from the scores, which do not depend on the returns — and the returns are shuffled across every candidate in the window and then handed back to the picks. Under the null that the ranking carries no information, the selected names are no better than any other names, and the observed result is drawn from the same distribution as every shuffle.

| System | p-value | Null mean (bps) | Draws |
|---|---|---|---|
| SYS-FIXED | 0.341 | 25.5 | 2,000 |
| SYS-LEARNED | 0.444 | 27.9 | 2,000 |
| SYS-BOOSTED | 0.095 | 29.1 | 2,000 |
| SYS-SELECTIVE | 0.095 | 29.1 | 2,000 |

## The permutation test, with the market's runs kept intact

**The picks are not independent.** The same company files again next week, and the market moves in runs, so shuffling returns across the *whole* window lets a pick be paired with a return from a completely different regime — the pandemic, the 2022 drawdown, a calm quarter. That makes the null above too wide and the p-value too small.

So the same test is run again, permuting returns *within* a trading week, which keeps a week's moves together. The null is then the honest one: the ranking did no better than picking at random inside the same weeks. It can only be harder to beat, and the block sizes are preserved exactly, so the null is computed on the same number of picks as the observation.

| System | p-value (block permutation) | Null mean (bps) | Weeks | Draws |
|---|---|---|---|---|
| SYS-FIXED | 0.341 | 28.9 | 2 | 2,000 |
| SYS-LEARNED | 0.415 | 28.9 | 2 | 2,000 |
| SYS-BOOSTED | 0.089 | 28.9 | 2 | 2,000 |
| SYS-SELECTIVE | 0.089 | 28.9 | 2 | 2,000 |

The confidence intervals above have the same problem, and the same answer: the plain bootstrap resamples picks one at a time as if they were unrelated observations. The clustered interval resamples whole **companies**, so the dependence inside a company is kept. It can only be wider, and it is in the table above as `95% interval, clustered by company`.

## How the ranker was fitted

- Regularisation strength chosen on the **train window** from 0.1, 1.0, 10.0; L2 = 1.
- The train-window objective at that setting was 180.4 bps — the gap between this and the report-window number is the size of the fitting.
- **Boosted Catalyst×Market ranker:** 40 depth-2 trees (L2=5.0, ATR-normalized target), abstention threshold +0.1262 (q=0.6) chosen on a chronological 75/25 inner split of the train window only.
- Top boosted split-gain features (train window): `rs_5d_vs_spy` (27%), `rsi_centered` (24%), `rvol_log` (17%), `atr_pct` (17%), `spy_vol_20d` (7%).
- The report window was never used to fit anything, to choose a hyper-parameter, or to choose a system.

## Out-of-sample archetype breakdown (net of 10 bps slippage)

| Archetype | Events | Hit rate | Gross (bps) | Net (bps) | 95% interval (net) | Mean ATR | Verified? |
|---|---:|---:|---:|---:|---|---:|---|
| mna · negative · downtrend | 14 | 100.0% | 356.3 | 346.3 | [244.4, 448.2] | +0.584 | no |
| mna · unclear · downtrend | 16 | 87.5% | 260.6 | 250.6 | [144.5, 350.1] | +0.577 | no |
| product · positive · pullback | 30 | 73.3% | 241.6 | 231.6 | [141.2, 315.7] | +1.145 | yes |
| other · positive · pullback | 10 | 90.0% | 231.9 | 221.9 | [126.7, 316.7] | +1.158 | no |
| other · positive · uptrend | 14 | 71.4% | 163.4 | 153.4 | [-3.2, 296.6] | +0.573 | no |
| regulatory · positive · uptrend | 13 | 69.2% | 124.1 | 114.1 | [-179.8, 383.6] | +0.780 | no |
| management · negative · pullback | 13 | 100.0% | 113.4 | 103.4 | [103.4, 103.4] | +0.801 | no |
| product · positive · uptrend | 66 | 54.5% | 107.4 | 97.4 | [-4.7, 194.9] | +0.490 | no |
| financing · positive · downtrend | 10 | 70.0% | 97.0 | 87.0 | [-333.6, 374.2] | +0.650 | no |
| earnings · positive · uptrend | 13 | 38.5% | 93.5 | 83.5 | [-253.6, 484.1] | +0.139 | no |
| regulatory · negative · uptrend | 12 | 66.7% | 82.3 | 72.3 | [-94.2, 231.0] | +0.481 | no |
| financing · positive · uptrend | 21 | 52.4% | 64.7 | 54.7 | [-62.8, 180.5] | +0.464 | no |

*Verified* requires at least 20 out-of-sample events, positive net mean excess after 10 bps round-trip slippage, and a 95% bootstrap interval strictly above zero.

## Notes

- The news channel is where the language model sits. Its corpus now reaches back before its own train window, because the frozen November train window was **backfilled** per company from the feed's own history rather than collected — so the two windows were not gathered the same way. The channel is therefore measured twice: once on every headline collected, and once on the backfilled headlines alone, where both windows share one collection rule. The split was frozen before the backfill existed and has not been moved since.
- The picks are not independent — the same company files again next week and the market moves in runs — so the plain bootstrap interval and the whole-window permutation p-value are both, if anything, too confident. The clustered interval (resampling whole companies) and the block p-value (permuting within a trading week, so the market's runs stay intact) are the honest ones, and they can only be harder to beat.
- **B4 is the control for the weighting.** An equal-weighted basket of the watchlist, held over the same window, is measured the same way as every other system. B0 and B1 are both equal-weighted baskets of the names the corpus mentions, so if either of them comes out ahead of the index, the first thing to ask is whether B4 does too. If it does, the number was about the way the basket was built and not about the events, and the only number left that could be about the events is the system's own margin over B0. B4 enters the market on the same rule the baselines in its channel use, so the two describe the same window.
- **What B4 is, and what it is not.** It is the watchlist's own return: an equal-weighted, daily-rebalanced basket of the names this project tracks, built from the project's own price history and measured against SPY over the same window. It is **not** a claim about equal-weight investing. The watchlist is today's membership, so a basket built from it carries the survivorship of that membership; it is the S&P 100, not the S&P 500; and it is measured against a cap-weighted index, so part of any gap is the difference between two indices rather than between two weightings. What B4 answers is one question about this project's own numbers: how much of what the baselines and the system report is simply the watchlist.
- The basket itself, measured: its annualised volatility is 23.4% against the index's 27.7%, it moves with the index at a correlation of 0.977, and 101–101 of the 101 names are present on every one of the 26 days the series covers. The basket is measured on 9 of the 14 trading days in the window. The series behaves like the basket it claims to be.

---

_Not investment advice. These are measured event studies, not recommendations._

