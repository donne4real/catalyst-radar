# Catalyst Radar — evaluation

The ranking, measured against five baselines on a window it was not fitted on. Every number below comes from the harness in `src/catalyst_radar/eval/`, and the harness is checked against a market with a planted edge: on synthetic data where one candidate a day genuinely is more likely to rise, the same code recovers the edge (hit rate and a significant permutation p-value), and on synthetic data without one it reports a null. A null here is therefore a finding, not a broken measurement.

**These carry enough picks to compare anything:** news, 1-day; news, 1-day (backfilled headlines only); news, 5-day; news, 5-day (backfilled headlines only). The rest are shown as previews. The label comes from the size of the window, not from the channel's name, so it moves when the data moves.

| Channel | Horizon | Role | Window | Picks | Hit rate | Mean excess (bps) | 95% interval | p-value |
|---|---|---|---|---|---|---|---|---|
| filing | 1d | preview | 2020-01-01 → 2026-12-31 | 0 | — | — | — | — |
| filing | 5d | preview | 2020-01-01 → 2026-12-31 | 0 | — | — | — | — |
| news (every headline collected) | 1d | headline | 2026-12-01 → 2026-12-31 | 294 | 37.1% | -33.3 | [-58.9, -6.4] | 0.137 |
| news (backfilled headlines only) | 1d | headline | 2026-12-01 → 2026-12-31 | 35 | 40.0% | -20.9 | [-87.0, 48.9] | 0.640 |
| news (every headline collected) | 5d | headline | 2026-12-01 → 2026-12-31 | 207 | 39.6% | -123.1 | [-193.4, -54.8] | 0.091 |
| news (backfilled headlines only) | 5d | headline | 2026-12-01 → 2026-12-31 | 35 | 54.3% | 69.6 | [-98.0, 237.4] | 0.444 |

*Headline* means the window produced enough picks to compare anything. *Preview* means it did not — the numbers are shown because they are what the pipeline currently produces, not because they are a measurement.

---

## Catalyst Radar — evaluation: SEC filings, 1-day horizon — preview

_Train window 2004-01-01 → 2019-12-31 · report window 2020-01-01 → 2026-12-31_

Sixteen years of tuning, seven years of reporting. The report window covers the pandemic, the 2022 drawdown and the rate shock, so the number is not read off a quiet market.

**0** measurable events in the report window across **1,758** trading days. **0** measurable events in the train window. Top decile selected each day. Noise band 0.3%.

## The systems

| | System | Picks | Hit rate | Direction hit rate | Mean excess (bps) | 95% interval | 95% interval, clustered by company | IC | Coverage | Turnover |
|---|---|---|---|---|---|---|---|---|---|---|---|
| SYS-FIXED | Fixed priority score (nothing fitted) | 0 | — | — | — | — | — | — | 0.0% | — |
| B0 | Random name from the ones mentioned (average of 200 draws) | 0 | — | — | — | — | — | — | 0.0% | — |
| B1 | Equal-weight basket of every name mentioned | 0 | — | — | — | — | — | — | 0.0% | — |
| B4 | Equal-weighted basket of the watchlist over the same window (entered at the next close, the rule the baselines in this channel use) | 1,756 | 13.7% | — | 1.9 | [0.6, 3.3] | — | — | 99.9% | 0.0% |
| B3 | Buy and hold the index over the same window | 1,756 | 39.6% | — | 0.0 | [0.0, 0.0] | — | — | 100.0% | 0.0% |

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
- The basket itself, measured: its annualised volatility is 20.0% against the index's 20.1%, it moves with the index at a correlation of 0.974, and 98–101 of the 101 names are present on every one of the 1,770 days the series covers. The basket is measured on 1,756 of the 1,758 trading days in the window. The series behaves like the basket it claims to be.

---

_Not investment advice. These are measured event studies, not recommendations._

---

## Catalyst Radar — evaluation: SEC filings, 5-day horizon — preview

_Train window 2004-01-01 → 2019-12-31 · report window 2020-01-01 → 2026-12-31_

Sixteen years of tuning, seven years of reporting. The report window covers the pandemic, the 2022 drawdown and the rate shock, so the number is not read off a quiet market.

**0** measurable events in the report window across **1,758** trading days. **0** measurable events in the train window. Top decile selected each day. Noise band 0.3%.

## The systems

| | System | Picks | Hit rate | Direction hit rate | Mean excess (bps) | 95% interval | 95% interval, clustered by company | IC | Coverage | Turnover |
|---|---|---|---|---|---|---|---|---|---|---|---|
| SYS-FIXED | Fixed priority score (nothing fitted) | 0 | — | — | — | — | — | — | 0.0% | — |
| B0 | Random name from the ones mentioned (average of 200 draws) | 0 | — | — | — | — | — | — | 0.0% | — |
| B1 | Equal-weight basket of every name mentioned | 0 | — | — | — | — | — | — | 0.0% | — |
| B4 | Equal-weighted basket of the watchlist over the same window (entered at the next close, the rule the baselines in this channel use) | 1,752 | 34.0% | — | 9.5 | [6.7, 12.5] | — | — | 99.7% | 0.0% |
| B3 | Buy and hold the index over the same window | 1,752 | 53.0% | — | 0.0 | [0.0, 0.0] | — | — | 100.0% | 0.0% |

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
- The basket itself, measured: its annualised volatility is 20.0% against the index's 20.1%, it moves with the index at a correlation of 0.974, and 98–101 of the 101 names are present on every one of the 1,770 days the series covers. The basket is measured on 1,752 of the 1,758 trading days in the window. The series behaves like the basket it claims to be.

---

_Not investment advice. These are measured event studies, not recommendations._

---

## Catalyst Radar — evaluation: news, 1-day horizon — every headline collected

_Train window 2026-11-01 → 2026-11-30 · report window 2026-12-01 → 2026-12-31_

November is tuned on, December is reported on. The split was frozen before the backfill existed and has not been moved since; the backfill filled November under the same collection rule the report window is measured under, and the channel is published twice — once on every headline collected and once on the backfilled ones alone.

**9,139** measurable events in the report window across **21** trading days, up to 2026-12-29. **1,897** measurable events in the train window. Top decile selected each day. Noise band 0.3%.

## The systems

| | System | Picks | Hit rate | Direction hit rate | Mean excess (bps) | 95% interval | 95% interval, clustered by company | IC | Coverage | Turnover |
|---|---|---|---|---|---|---|---|---|---|---|---|
| SYS-FIXED | Fixed priority score (nothing fitted) | 294 | 44.2% | 43.0% (6996) | -11.0 | [-36.3, 13.3] | [-41.0, 14.5] | 0.063 | 95.2% | 87.9% |
| SYS-LEARNED | Learned ranker (L2=0.1, fitted on the train window) | 294 | 37.1% | 40.3% (9139) | -33.3 | [-58.9, -6.4] | [-64.1, -3.7] | -0.006 | 95.2% | 87.0% |
| SYS-BOOSTED | Boosted Catalyst×Market ranker (20 trees, ATR-norm) | 294 | 41.5% | 41.6% (9139) | 15.5 | [-11.1, 42.9] | [-15.6, 42.7] | -0.069 | 95.2% | 80.7% |
| SYS-SELECTIVE | Boosted + abstention (net of 10 bps slippage) | 38 | 31.6% | 41.6% (9139) | -90.5 | [-159.2, -27.6] | [-169.1, -9.4] | -0.069 | 76.2% | 57.4% |
| B0 | Random name from the ones mentioned (average of 200 draws) | 29 | 38.9% | — | 9.2 | [-58.3, 77.6] | — | — | 95.2% | 98.8% |
| B1 | Equal-weight basket of every name mentioned | 2,329 | 39.5% | — | 2.9 | [-4.7, 10.8] | [-5.8, 11.9] | — | 95.2% | 27.8% |
| B2 | VADER sentiment, top decile of the day's headlines | 244 | 38.1% | 38.6% (2030) | -8.9 | [-30.7, 12.6] | [-33.8, 16.4] | 0.005 | 95.2% | 89.2% |
| B4 | Equal-weighted basket of the watchlist over the same window (entered at the same day's close, the rule the baselines in this channel use) | 20 | 15.0% | — | 3.6 | [-10.0, 16.3] | — | — | 95.2% | 0.0% |
| B3 | Buy and hold the index over the same window | 19 | 36.8% | — | 0.0 | [0.0, 0.0] | — | — | 100.0% | 0.0% |

*Hit rate* is the share of picks that beat the index by more than the noise band; a move inside the band counts as a miss. *Direction hit rate* is over the events where the system made a direction call — the fixed score calls from the extractor's direction, the learned one from its fitted probability — and the figure in brackets is how many calls it made. *Excess* is against the index over the same days. *IC* is the rank correlation between the score and the realised excess return. *Coverage* is the share of trading days on which the system produced a pick. *Turnover* is how much of the basket changed from one day to the next.

## What the comparison says

- SYS-LEARNED is **behind** B0 by 42.5 bps (-33.3 vs 9.2).
- SYS-LEARNED is **behind** B1 by 36.2 bps (-33.3 vs 2.9).
- SYS-LEARNED is **behind** B2 by 24.5 bps (-33.3 vs -8.9).
- SYS-LEARNED is **behind** B3 by 33.3 bps (-33.3 vs 0.0).
- SYS-LEARNED is **behind** B4 by 36.9 bps (-33.3 vs 3.6).
- Fitting the ranker on the train window left it **behind** the unfitted fixed score by 22.3 bps.
- The 95% interval on SYS-LEARNED's excess return is [-58.9, -6.4] bps and does not include zero.
- The permutation test puts SYS-LEARNED's result at p = 0.137 — which is what a ranking with no edge looks like.

## The permutation test

The picks are fixed — they come from the scores, which do not depend on the returns — and the returns are shuffled across every candidate in the window and then handed back to the picks. Under the null that the ranking carries no information, the selected names are no better than any other names, and the observed result is drawn from the same distribution as every shuffle.

| System | p-value | Null mean (bps) | Draws |
|---|---|---|---|
| SYS-FIXED | 0.703 | -17.5 | 2,000 |
| SYS-LEARNED | 0.137 | -17.1 | 2,000 |
| SYS-BOOSTED | 0.583 | -17.5 | 2,000 |
| SYS-SELECTIVE | 0.059 | -16.2 | 2,000 |

## The permutation test, with the market's runs kept intact

**The picks are not independent.** The same company files again next week, and the market moves in runs, so shuffling returns across the *whole* window lets a pick be paired with a return from a completely different regime — the pandemic, the 2022 drawdown, a calm quarter. That makes the null above too wide and the p-value too small.

So the same test is run again, permuting returns *within* a trading week, which keeps a week's moves together. The null is then the honest one: the ranking did no better than picking at random inside the same weeks. It can only be harder to beat, and the block sizes are preserved exactly, so the null is computed on the same number of picks as the observation.

| System | p-value (block permutation) | Null mean (bps) | Weeks | Draws |
|---|---|---|---|---|
| SYS-FIXED | 0.709 | -17.5 | 5 | 2,000 |
| SYS-LEARNED | 0.126 | -17.5 | 5 | 2,000 |
| SYS-BOOSTED | 0.569 | -17.5 | 5 | 2,000 |
| SYS-SELECTIVE | 0.035 | -16.8 | 5 | 2,000 |

The confidence intervals above have the same problem, and the same answer: the plain bootstrap resamples picks one at a time as if they were unrelated observations. The clustered interval resamples whole **companies**, so the dependence inside a company is kept. It can only be wider, and it is in the table above as `95% interval, clustered by company`.

## How the ranker was fitted

- Regularisation strength chosen on the **train window** from 0.1, 1.0, 10.0; L2 = 0.1.
- The train-window objective at that setting was 51.9 bps — the gap between this and the report-window number is the size of the fitting.
- **Boosted Catalyst×Market ranker:** 20 depth-2 trees (L2=5.0, ATR-normalized target), abstention threshold +0.0588 (q=0.75) chosen on a chronological 75/25 inner split of the train window only.
- Top boosted split-gain features (train window): `spy_vol_20d` (42%), `rvol_log` (24%), `atr_pct` (21%), `ret_1d_atr` (12%), `rsi_centered` (1%).
- The report window was never used to fit anything, to choose a hyper-parameter, or to choose a system.

## Out-of-sample archetype breakdown (net of 10 bps slippage)

| Archetype | Events | Hit rate | Gross (bps) | Net (bps) | 95% interval (net) | Mean ATR | Verified? |
|---|---:|---:|---:|---:|---|---:|---|
| earnings · neutral · downtrend | 17 | 64.7% | 243.5 | 233.5 | [73.7, 416.2] | +0.418 | no |
| earnings · positive · downtrend | 81 | 56.8% | 226.5 | 216.5 | [134.0, 302.4] | +0.336 | yes |
| mna · positive · pullback | 18 | 38.9% | 104.0 | 94.0 | [-29.3, 232.4] | +0.154 | no |
| management · neutral · pullback | 11 | 54.5% | 103.0 | 93.0 | [37.0, 149.0] | +0.514 | no |
| management · positive · uptrend | 12 | 66.7% | 101.1 | 91.1 | [12.2, 172.0] | +0.371 | no |
| guidance · positive · downtrend | 81 | 44.4% | 97.3 | 87.3 | [14.0, 163.8] | +0.104 | yes |
| litigation · positive · uptrend | 20 | 50.0% | 94.7 | 84.7 | [2.9, 170.1] | +0.326 | yes |
| earnings · unclear · downtrend | 30 | 46.7% | 92.9 | 82.9 | [-36.9, 208.4] | +0.140 | no |
| macro · positive · unknown | 18 | 55.6% | 85.9 | 75.9 | [-26.6, 182.0] | +0.430 | no |
| management · unclear · uptrend | 11 | 63.6% | 84.1 | 74.1 | [6.7, 142.3] | +0.317 | no |
| litigation · neutral · uptrend | 23 | 43.5% | 83.0 | 73.0 | [23.7, 123.6] | +0.301 | yes |
| litigation · negative · uptrend | 87 | 54.0% | 77.7 | 67.7 | [37.3, 97.0] | +0.300 | yes |

*Verified* requires at least 20 out-of-sample events, positive net mean excess after 10 bps round-trip slippage, and a 95% bootstrap interval strictly above zero.

## Notes

- The news channel is where the language model sits. Its corpus now reaches back before its own train window, because the frozen November train window was **backfilled** per company from the feed's own history rather than collected — so the two windows were not gathered the same way. The channel is therefore measured twice: once on every headline collected, and once on the backfilled headlines alone, where both windows share one collection rule. The split was frozen before the backfill existed and has not been moved since.
- The picks are not independent — the same company files again next week and the market moves in runs — so the plain bootstrap interval and the whole-window permutation p-value are both, if anything, too confident. The clustered interval (resampling whole companies) and the block p-value (permuting within a trading week, so the market's runs stay intact) are the honest ones, and they can only be harder to beat.
- **B4 is the control for the weighting.** An equal-weighted basket of the watchlist, held over the same window, is measured the same way as every other system. B0 and B1 are both equal-weighted baskets of the names the corpus mentions, so if either of them comes out ahead of the index, the first thing to ask is whether B4 does too. If it does, the number was about the way the basket was built and not about the events, and the only number left that could be about the events is the system's own margin over B0. B4 enters the market on the same rule the baselines in its channel use, so the two describe the same window.
- **What B4 is, and what it is not.** It is the watchlist's own return: an equal-weighted, daily-rebalanced basket of the names this project tracks, built from the project's own price history and measured against SPY over the same window. It is **not** a claim about equal-weight investing. The watchlist is today's membership, so a basket built from it carries the survivorship of that membership; it is the S&P 100, not the S&P 500; and it is measured against a cap-weighted index, so part of any gap is the difference between two indices rather than between two weightings. What B4 answers is one question about this project's own numbers: how much of what the baselines and the system report is simply the watchlist.
- The basket itself, measured: its annualised volatility is 21.1% against the index's 24.9%, it moves with the index at a correlation of 0.977, and 101–101 of the 101 names are present on every one of the 33 days the series covers. The basket is measured on 20 of the 21 trading days in the window. The series behaves like the basket it claims to be.

---

_Not investment advice. These are measured event studies, not recommendations._

---

## Catalyst Radar — evaluation: news, 1-day horizon — one collection rule (backfilled headlines only)

_Train window 2026-11-01 → 2026-11-30 · report window 2026-12-01 → 2026-12-31_

November is tuned on, December is reported on. The split was frozen before the backfill existed and has not been moved since; the backfill filled November under the same collection rule the report window is measured under, and the channel is published twice — once on every headline collected and once on the backfilled ones alone.

**723** measurable events in the report window across **21** trading days, up to 2026-12-08. **1,864** measurable events in the train window. Top decile selected each day. Noise band 0.3%.

## The systems

| | System | Picks | Hit rate | Direction hit rate | Mean excess (bps) | 95% interval | 95% interval, clustered by company | IC | Coverage | Turnover |
|---|---|---|---|---|---|---|---|---|---|---|---|
| SYS-FIXED | Fixed priority score (nothing fitted) | 35 | 54.3% | 53.5% (553) | 28.1 | [-78.0, 115.2] | [-88.8, 118.6] | 0.143 | 28.6% | 97.4% |
| SYS-LEARNED | Learned ranker (L2=10, fitted on the train window) | 35 | 40.0% | 43.8% (723) | -20.9 | [-87.0, 48.9] | [-90.6, 40.9] | -0.071 | 28.6% | 93.9% |
| SYS-BOOSTED | Boosted Catalyst×Market ranker (20 trees, ATR-norm) | 35 | 28.6% | 39.1% (723) | -108.2 | [-207.2, -7.3] | [-213.5, -7.8] | -0.075 | 28.6% | 87.4% |
| SYS-SELECTIVE | Boosted + abstention (net of 10 bps slippage) | 5 | 0.0% | 39.1% (723) | -90.4 | [-147.6, -33.3] | [-147.6, -4.7] | -0.075 | 19.0% | 25.0% |
| B0 | Random name from the ones mentioned (average of 200 draws) | 29 | 38.9% | — | 9.2 | [-58.3, 77.6] | — | — | 95.2% | 98.8% |
| B1 | Equal-weight basket of every name mentioned | 2,329 | 39.5% | — | 2.9 | [-4.7, 10.8] | [-5.8, 11.9] | — | 95.2% | 27.8% |
| B2 | VADER sentiment, top decile of the day's headlines | 244 | 38.1% | 38.6% (2030) | -8.9 | [-30.7, 12.6] | [-33.8, 16.4] | 0.005 | 95.2% | 89.2% |
| B4 | Equal-weighted basket of the watchlist over the same window (entered at the same day's close, the rule the baselines in this channel use) | 20 | 15.0% | — | 3.6 | [-10.0, 16.3] | — | — | 95.2% | 0.0% |
| B3 | Buy and hold the index over the same window | 19 | 36.8% | — | 0.0 | [0.0, 0.0] | — | — | 100.0% | 0.0% |

*Hit rate* is the share of picks that beat the index by more than the noise band; a move inside the band counts as a miss. *Direction hit rate* is over the events where the system made a direction call — the fixed score calls from the extractor's direction, the learned one from its fitted probability — and the figure in brackets is how many calls it made. *Excess* is against the index over the same days. *IC* is the rank correlation between the score and the realised excess return. *Coverage* is the share of trading days on which the system produced a pick. *Turnover* is how much of the basket changed from one day to the next.

## What the comparison says

- SYS-LEARNED is **behind** B0 by 30.1 bps (-20.9 vs 9.2).
- SYS-LEARNED is **behind** B1 by 23.9 bps (-20.9 vs 2.9).
- SYS-LEARNED is **behind** B2 by 12.1 bps (-20.9 vs -8.9).
- SYS-LEARNED is **behind** B3 by 20.9 bps (-20.9 vs 0.0).
- SYS-LEARNED is **behind** B4 by 24.5 bps (-20.9 vs 3.6).
- Fitting the ranker on the train window left it **behind** the unfitted fixed score by 49.0 bps.
- The 95% interval on SYS-LEARNED's excess return is [-87.0, 48.9] bps and includes zero, so the gap between the systems is not established by this window.
- The permutation test puts SYS-LEARNED's result at p = 0.640 — which is what a ranking with no edge looks like.

## The permutation test

The picks are fixed — they come from the scores, which do not depend on the returns — and the returns are shuffled across every candidate in the window and then handed back to the picks. Under the null that the ranking carries no information, the selected names are no better than any other names, and the observed result is drawn from the same distribution as every shuffle.

| System | p-value | Null mean (bps) | Draws |
|---|---|---|---|
| SYS-FIXED | 0.517 | -4.8 | 2,000 |
| SYS-LEARNED | 0.640 | -5.6 | 2,000 |
| SYS-BOOSTED | 0.013 | -4.4 | 2,000 |
| SYS-SELECTIVE | 0.458 | -4.2 | 2,000 |

## The permutation test, with the market's runs kept intact

**The picks are not independent.** The same company files again next week, and the market moves in runs, so shuffling returns across the *whole* window lets a pick be paired with a return from a completely different regime — the pandemic, the 2022 drawdown, a calm quarter. That makes the null above too wide and the p-value too small.

So the same test is run again, permuting returns *within* a trading week, which keeps a week's moves together. The null is then the honest one: the ranking did no better than picking at random inside the same weeks. It can only be harder to beat, and the block sizes are preserved exactly, so the null is computed on the same number of picks as the observation.

| System | p-value (block permutation) | Null mean (bps) | Weeks | Draws |
|---|---|---|---|---|
| SYS-FIXED | 0.509 | -4.2 | 2 | 2,000 |
| SYS-LEARNED | 0.630 | -4.2 | 2 | 2,000 |
| SYS-BOOSTED | 0.011 | -4.2 | 2 | 2,000 |
| SYS-SELECTIVE | 0.454 | -0.2 | 2 | 2,000 |

The confidence intervals above have the same problem, and the same answer: the plain bootstrap resamples picks one at a time as if they were unrelated observations. The clustered interval resamples whole **companies**, so the dependence inside a company is kept. It can only be wider, and it is in the table above as `95% interval, clustered by company`.

## How the ranker was fitted

- Regularisation strength chosen on the **train window** from 0.1, 1.0, 10.0; L2 = 10.
- The train-window objective at that setting was 63.7 bps — the gap between this and the report-window number is the size of the fitting.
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
- The basket itself, measured: its annualised volatility is 21.1% against the index's 24.9%, it moves with the index at a correlation of 0.977, and 101–101 of the 101 names are present on every one of the 33 days the series covers. The basket is measured on 20 of the 21 trading days in the window. The series behaves like the basket it claims to be.

---

_Not investment advice. These are measured event studies, not recommendations._

---

## Catalyst Radar — evaluation: news, 5-day horizon — every headline collected

_Train window 2026-11-01 → 2026-11-30 · report window 2026-12-01 → 2026-12-31_

November is tuned on, December is reported on. The split was frozen before the backfill existed and has not been moved since; the backfill filled November under the same collection rule the report window is measured under, and the channel is published twice — once on every headline collected and once on the backfilled ones alone.

**7,196** measurable events in the report window across **21** trading days, up to 2026-12-22. **1,897** measurable events in the train window. Top decile selected each day. Noise band 0.3%.

## The systems

| | System | Picks | Hit rate | Direction hit rate | Mean excess (bps) | 95% interval | 95% interval, clustered by company | IC | Coverage | Turnover |
|---|---|---|---|---|---|---|---|---|---|---|---|
| SYS-FIXED | Fixed priority score (nothing fitted) | 207 | 44.9% | 47.3% (5592) | -6.0 | [-78.1, 65.2] | [-103.7, 99.3] | 0.073 | 76.2% | 86.8% |
| SYS-LEARNED | Learned ranker (L2=10, fitted on the train window) | 207 | 39.6% | 40.9% (7196) | -123.1 | [-193.4, -54.8] | [-203.8, -47.3] | 0.057 | 76.2% | 87.7% |
| SYS-BOOSTED | Boosted Catalyst×Market ranker (60 trees, ATR-norm) | 207 | 48.8% | 55.6% (7196) | -27.6 | [-80.7, 25.0] | [-104.3, 49.3] | 0.164 | 76.2% | 77.5% |
| SYS-SELECTIVE | Boosted + abstention (net of 10 bps slippage) | 130 | 53.1% | 55.6% (7196) | 20.0 | [-42.8, 82.0] | [-64.4, 107.3] | 0.164 | 71.4% | 82.2% |
| B0 | Random name from the ones mentioned (average of 200 draws) | 22 | 45.2% | — | -3.9 | [-182.9, 183.2] | — | — | 76.2% | 99.1% |
| B1 | Equal-weight basket of every name mentioned | 1,824 | 44.3% | — | -8.0 | [-29.1, 13.5] | [-49.3, 34.1] | — | 76.2% | 25.4% |
| B2 | VADER sentiment, top decile of the day's headlines | 191 | 45.0% | 46.9% (1604) | -43.2 | [-96.9, 13.4] | [-111.9, 32.4] | 0.012 | 76.2% | 88.0% |
| B4 | Equal-weighted basket of the watchlist over the same window (entered at the same day's close, the rule the baselines in this channel use) | 16 | 31.2% | — | -4.7 | [-33.0, 24.1] | — | — | 76.2% | 0.0% |
| B3 | Buy and hold the index over the same window | 15 | 53.3% | — | 0.0 | [0.0, 0.0] | — | — | 100.0% | 0.0% |

*Hit rate* is the share of picks that beat the index by more than the noise band; a move inside the band counts as a miss. *Direction hit rate* is over the events where the system made a direction call — the fixed score calls from the extractor's direction, the learned one from its fitted probability — and the figure in brackets is how many calls it made. *Excess* is against the index over the same days. *IC* is the rank correlation between the score and the realised excess return. *Coverage* is the share of trading days on which the system produced a pick. *Turnover* is how much of the basket changed from one day to the next.

## What the comparison says

- SYS-LEARNED is **behind** B0 by 119.2 bps (-123.1 vs -3.9).
- SYS-LEARNED is **behind** B1 by 115.1 bps (-123.1 vs -8.0).
- SYS-LEARNED is **behind** B2 by 79.9 bps (-123.1 vs -43.2).
- SYS-LEARNED is **behind** B3 by 123.1 bps (-123.1 vs 0.0).
- SYS-LEARNED is **behind** B4 by 118.5 bps (-123.1 vs -4.7).
- Fitting the ranker on the train window left it **behind** the unfitted fixed score by 117.2 bps.
- The 95% interval on SYS-LEARNED's excess return is [-193.4, -54.8] bps and does not include zero.
- The permutation test puts SYS-LEARNED's result at p = 0.091 — which is what a ranking with no edge looks like.

## The permutation test

The picks are fixed — they come from the scores, which do not depend on the returns — and the returns are shuffled across every candidate in the window and then handed back to the picks. Under the null that the ranking carries no information, the selected names are no better than any other names, and the observed result is drawn from the same distribution as every shuffle.

| System | p-value | Null mean (bps) | Draws |
|---|---|---|---|
| SYS-FIXED | 0.988 | -74.7 | 2,000 |
| SYS-LEARNED | 0.091 | -75.8 | 2,000 |
| SYS-BOOSTED | 0.919 | -77.1 | 2,000 |
| SYS-SELECTIVE | 0.855 | -77.6 | 2,000 |

## The permutation test, with the market's runs kept intact

**The picks are not independent.** The same company files again next week, and the market moves in runs, so shuffling returns across the *whole* window lets a pick be paired with a return from a completely different regime — the pandemic, the 2022 drawdown, a calm quarter. That makes the null above too wide and the p-value too small.

So the same test is run again, permuting returns *within* a trading week, which keeps a week's moves together. The null is then the honest one: the ranking did no better than picking at random inside the same weeks. It can only be harder to beat, and the block sizes are preserved exactly, so the null is computed on the same number of picks as the observation.

| System | p-value (block permutation) | Null mean (bps) | Weeks | Draws |
|---|---|---|---|---|
| SYS-FIXED | 0.987 | -76.7 | 4 | 2,000 |
| SYS-LEARNED | 0.104 | -76.7 | 4 | 2,000 |
| SYS-BOOSTED | 0.919 | -76.7 | 4 | 2,000 |
| SYS-SELECTIVE | 0.791 | -64.9 | 4 | 2,000 |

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
| earnings · neutral · downtrend | 16 | 56.2% | 563.6 | 553.6 | [126.1, 987.3] | +0.825 | no |
| earnings · positive · downtrend | 70 | 62.9% | 539.8 | 529.8 | [324.6, 743.6] | +0.730 | yes |
| earnings · unclear · downtrend | 29 | 58.6% | 495.9 | 485.9 | [184.6, 812.8] | +0.651 | yes |
| litigation · positive · uptrend | 14 | 85.7% | 430.4 | 420.4 | [159.4, 725.0] | +1.433 | no |
| mna · negative · downtrend | 15 | 100.0% | 386.7 | 376.7 | [263.1, 490.2] | +0.627 | no |
| macro · negative · downtrend | 10 | 60.0% | 373.0 | 363.0 | [-53.7, 815.7] | +0.418 | no |
| management · unclear · uptrend | 11 | 72.7% | 280.3 | 270.3 | [55.5, 547.8] | +0.839 | no |
| guidance · positive · downtrend | 77 | 49.4% | 252.7 | 242.7 | [72.6, 408.2] | +0.271 | yes |
| product · negative · uptrend | 56 | 75.0% | 221.0 | 211.0 | [102.0, 304.6] | +0.581 | yes |
| litigation · negative · uptrend | 68 | 77.9% | 184.1 | 174.1 | [116.7, 229.9] | +0.695 | yes |
| mna · positive · uptrend | 32 | 75.0% | 180.8 | 170.8 | [80.8, 259.0] | +0.756 | yes |
| regulatory · negative · uptrend | 131 | 87.8% | 179.8 | 169.8 | [142.1, 196.9] | +0.671 | yes |

*Verified* requires at least 20 out-of-sample events, positive net mean excess after 10 bps round-trip slippage, and a 95% bootstrap interval strictly above zero.

## Notes

- The news channel is where the language model sits. Its corpus now reaches back before its own train window, because the frozen November train window was **backfilled** per company from the feed's own history rather than collected — so the two windows were not gathered the same way. The channel is therefore measured twice: once on every headline collected, and once on the backfilled headlines alone, where both windows share one collection rule. The split was frozen before the backfill existed and has not been moved since.
- The picks are not independent — the same company files again next week and the market moves in runs — so the plain bootstrap interval and the whole-window permutation p-value are both, if anything, too confident. The clustered interval (resampling whole companies) and the block p-value (permuting within a trading week, so the market's runs stay intact) are the honest ones, and they can only be harder to beat.
- **B4 is the control for the weighting.** An equal-weighted basket of the watchlist, held over the same window, is measured the same way as every other system. B0 and B1 are both equal-weighted baskets of the names the corpus mentions, so if either of them comes out ahead of the index, the first thing to ask is whether B4 does too. If it does, the number was about the way the basket was built and not about the events, and the only number left that could be about the events is the system's own margin over B0. B4 enters the market on the same rule the baselines in its channel use, so the two describe the same window.
- **What B4 is, and what it is not.** It is the watchlist's own return: an equal-weighted, daily-rebalanced basket of the names this project tracks, built from the project's own price history and measured against SPY over the same window. It is **not** a claim about equal-weight investing. The watchlist is today's membership, so a basket built from it carries the survivorship of that membership; it is the S&P 100, not the S&P 500; and it is measured against a cap-weighted index, so part of any gap is the difference between two indices rather than between two weightings. What B4 answers is one question about this project's own numbers: how much of what the baselines and the system report is simply the watchlist.
- The basket itself, measured: its annualised volatility is 21.1% against the index's 24.9%, it moves with the index at a correlation of 0.977, and 101–101 of the 101 names are present on every one of the 33 days the series covers. The basket is measured on 16 of the 21 trading days in the window. The series behaves like the basket it claims to be.

---

_Not investment advice. These are measured event studies, not recommendations._

---

## Catalyst Radar — evaluation: news, 5-day horizon — one collection rule (backfilled headlines only)

_Train window 2026-11-01 → 2026-11-30 · report window 2026-12-01 → 2026-12-31_

November is tuned on, December is reported on. The split was frozen before the backfill existed and has not been moved since; the backfill filled November under the same collection rule the report window is measured under, and the channel is published twice — once on every headline collected and once on the backfilled ones alone.

**723** measurable events in the report window across **21** trading days, up to 2026-12-08. **1,864** measurable events in the train window. Top decile selected each day. Noise band 0.3%.

## The systems

| | System | Picks | Hit rate | Direction hit rate | Mean excess (bps) | 95% interval | 95% interval, clustered by company | IC | Coverage | Turnover |
|---|---|---|---|---|---|---|---|---|---|---|---|
| SYS-FIXED | Fixed priority score (nothing fitted) | 35 | 51.4% | 54.1% (553) | 82.4 | [-123.5, 285.6] | [-122.1, 278.4] | 0.131 | 28.6% | 97.4% |
| SYS-LEARNED | Learned ranker (L2=1, fitted on the train window) | 35 | 54.3% | 53.3% (723) | 69.6 | [-98.0, 237.4] | [-73.8, 233.1] | 0.102 | 28.6% | 88.9% |
| SYS-BOOSTED | Boosted Catalyst×Market ranker (40 trees, ATR-norm) | 35 | 71.4% | 59.1% (723) | 151.3 | [65.1, 231.9] | [48.6, 238.6] | 0.233 | 28.6% | 83.2% |
| SYS-SELECTIVE | Boosted + abstention (net of 10 bps slippage) | 35 | 68.6% | 59.1% (723) | 141.3 | [55.1, 221.9] | [38.6, 228.6] | 0.233 | 28.6% | 83.2% |
| B0 | Random name from the ones mentioned (average of 200 draws) | 22 | 45.2% | — | -3.9 | [-182.9, 183.2] | — | — | 76.2% | 99.1% |
| B1 | Equal-weight basket of every name mentioned | 1,824 | 44.3% | — | -8.0 | [-29.1, 13.5] | [-49.3, 34.1] | — | 76.2% | 25.4% |
| B2 | VADER sentiment, top decile of the day's headlines | 191 | 45.0% | 46.9% (1604) | -43.2 | [-96.9, 13.4] | [-111.9, 32.4] | 0.012 | 76.2% | 88.0% |
| B4 | Equal-weighted basket of the watchlist over the same window (entered at the same day's close, the rule the baselines in this channel use) | 16 | 31.2% | — | -4.7 | [-33.0, 24.1] | — | — | 76.2% | 0.0% |
| B3 | Buy and hold the index over the same window | 15 | 53.3% | — | 0.0 | [0.0, 0.0] | — | — | 100.0% | 0.0% |

*Hit rate* is the share of picks that beat the index by more than the noise band; a move inside the band counts as a miss. *Direction hit rate* is over the events where the system made a direction call — the fixed score calls from the extractor's direction, the learned one from its fitted probability — and the figure in brackets is how many calls it made. *Excess* is against the index over the same days. *IC* is the rank correlation between the score and the realised excess return. *Coverage* is the share of trading days on which the system produced a pick. *Turnover* is how much of the basket changed from one day to the next.

## What the comparison says

- SYS-LEARNED is **ahead of** B0 by 73.5 bps (69.6 vs -3.9).
- SYS-LEARNED is **ahead of** B1 by 77.6 bps (69.6 vs -8.0).
- SYS-LEARNED is **ahead of** B2 by 112.7 bps (69.6 vs -43.2).
- SYS-LEARNED is **ahead of** B3 by 69.6 bps (69.6 vs 0.0).
- SYS-LEARNED is **ahead of** B4 by 74.2 bps (69.6 vs -4.7).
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
- The basket itself, measured: its annualised volatility is 21.1% against the index's 24.9%, it moves with the index at a correlation of 0.977, and 101–101 of the 101 names are present on every one of the 33 days the series covers. The basket is measured on 16 of the 21 trading days in the window. The series behaves like the basket it claims to be.

---

_Not investment advice. These are measured event studies, not recommendations._

