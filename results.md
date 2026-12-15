# Catalyst Radar — evaluation

The ranking, measured against five baselines on a window it was not fitted on. Every number below comes from the harness in `src/catalyst_radar/eval/`, and the harness is checked against a market with a planted edge: on synthetic data where one candidate a day genuinely is more likely to rise, the same code recovers the edge (hit rate and a significant permutation p-value), and on synthetic data without one it reports a null. A null here is therefore a finding, not a broken measurement.

**These carry enough picks to compare anything:** news, 1-day; news, 1-day (backfilled headlines only); news, 5-day; news, 5-day (backfilled headlines only). The rest are shown as previews. The label comes from the size of the window, not from the channel's name, so it moves when the data moves.

| Channel | Horizon | Role | Window | Picks | Hit rate | Mean excess (bps) | 95% interval | p-value |
|---|---|---|---|---|---|---|---|---|
| filing | 1d | preview | 2020-01-01 → 2026-12-31 | 0 | — | — | — | — |
| filing | 5d | preview | 2020-01-01 → 2026-12-31 | 0 | — | — | — | — |
| news (every headline collected) | 1d | headline | 2026-12-01 → 2026-12-31 | 82 | 36.6% | -22.4 | [-74.1, 31.4] | 0.464 |
| news (backfilled headlines only) | 1d | headline | 2026-12-01 → 2026-12-31 | 35 | 42.9% | -27.7 | [-92.6, 35.1] | 0.530 |
| news (every headline collected) | 5d | headline | 2026-12-01 → 2026-12-31 | 34 | 52.9% | 23.5 | [-149.7, 192.1] | 0.848 |
| news (backfilled headlines only) | 5d | headline | 2026-12-01 → 2026-12-31 | 26 | 57.7% | 35.4 | [-119.7, 173.6] | 0.732 |

*Headline* means the window produced enough picks to compare anything. *Preview* means it did not — the numbers are shown because they are what the pipeline currently produces, not because they are a measurement.

---

## Catalyst Radar — evaluation: SEC filings, 1-day horizon — preview

_Train window 2004-01-01 → 2019-12-31 · report window 2020-01-01 → 2026-12-31_

Sixteen years of tuning, seven years of reporting. The report window covers the pandemic, the 2022 drawdown and the rate shock, so the number is not read off a quiet market.

**0** measurable events in the report window across **1,746** trading days. **0** measurable events in the train window. Top decile selected each day. Noise band 0.3%.

## The systems

| | System | Picks | Hit rate | Direction hit rate | Mean excess (bps) | 95% interval | 95% interval, clustered by company | IC | Coverage | Turnover |
|---|---|---|---|---|---|---|---|---|---|---|---|
| SYS-FIXED | Fixed priority score (nothing fitted) | 0 | — | — | — | — | — | — | 0.0% | — |
| B0 | Random name from the ones mentioned (average of 200 draws) | 0 | — | — | — | — | — | — | 0.0% | — |
| B1 | Equal-weight basket of every name mentioned | 0 | — | — | — | — | — | — | 0.0% | — |
| B4 | Equal-weighted basket of the watchlist over the same window (entered at the next close, the rule the baselines in this channel use) | 1,744 | 13.8% | — | 1.9 | [0.5, 3.3] | — | — | 99.9% | 0.0% |
| B3 | Buy and hold the index over the same window | 1,744 | 39.5% | — | 0.0 | [0.0, 0.0] | — | — | 100.0% | 0.0% |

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
- The basket itself, measured: its annualised volatility is 20.0% against the index's 20.1%, it moves with the index at a correlation of 0.974, and 98–101 of the 101 names are present on every one of the 1,758 days the series covers. The basket is measured on 1,744 of the 1,746 trading days in the window. The series behaves like the basket it claims to be.

---

_Not investment advice. These are measured event studies, not recommendations._

---

## Catalyst Radar — evaluation: SEC filings, 5-day horizon — preview

_Train window 2004-01-01 → 2019-12-31 · report window 2020-01-01 → 2026-12-31_

Sixteen years of tuning, seven years of reporting. The report window covers the pandemic, the 2022 drawdown and the rate shock, so the number is not read off a quiet market.

**0** measurable events in the report window across **1,746** trading days. **0** measurable events in the train window. Top decile selected each day. Noise band 0.3%.

## The systems

| | System | Picks | Hit rate | Direction hit rate | Mean excess (bps) | 95% interval | 95% interval, clustered by company | IC | Coverage | Turnover |
|---|---|---|---|---|---|---|---|---|---|---|---|
| SYS-FIXED | Fixed priority score (nothing fitted) | 0 | — | — | — | — | — | — | 0.0% | — |
| B0 | Random name from the ones mentioned (average of 200 draws) | 0 | — | — | — | — | — | — | 0.0% | — |
| B1 | Equal-weight basket of every name mentioned | 0 | — | — | — | — | — | — | 0.0% | — |
| B4 | Equal-weighted basket of the watchlist over the same window (entered at the next close, the rule the baselines in this channel use) | 1,740 | 34.1% | — | 9.7 | [6.9, 12.7] | — | — | 99.7% | 0.0% |
| B3 | Buy and hold the index over the same window | 1,740 | 52.9% | — | 0.0 | [0.0, 0.0] | — | — | 100.0% | 0.0% |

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
- The basket itself, measured: its annualised volatility is 20.0% against the index's 20.1%, it moves with the index at a correlation of 0.974, and 98–101 of the 101 names are present on every one of the 1,758 days the series covers. The basket is measured on 1,740 of the 1,746 trading days in the window. The series behaves like the basket it claims to be.

---

_Not investment advice. These are measured event studies, not recommendations._

---

## Catalyst Radar — evaluation: news, 1-day horizon — every headline collected

_Train window 2026-11-01 → 2026-11-30 · report window 2026-12-01 → 2026-12-31_

November is tuned on, December is reported on. The split was frozen before the backfill existed and has not been moved since; the backfill filled November under the same collection rule the report window is measured under, and the channel is published twice — once on every headline collected and once on the backfilled ones alone.

**2,798** measurable events in the report window across **9** trading days, up to 2026-12-10. **1,897** measurable events in the train window. Top decile selected each day. Noise band 0.3%.

## The systems

| | System | Picks | Hit rate | Direction hit rate | Mean excess (bps) | 95% interval | 95% interval, clustered by company | IC | Coverage | Turnover |
|---|---|---|---|---|---|---|---|---|---|---|---|
| SYS-FIXED | Fixed priority score (nothing fitted) | 82 | 46.3% | 45.7% (2163) | -5.8 | [-69.9, 53.2] | [-83.2, 71.3] | 0.079 | 88.9% | 89.0% |
| SYS-LEARNED | Learned ranker (L2=0.1, fitted on the train window) | 82 | 36.6% | 41.1% (2798) | -22.4 | [-74.1, 31.4] | [-75.8, 33.9] | -0.023 | 88.9% | 86.9% |
| SYS-BOOSTED | Boosted Catalyst×Market ranker (20 trees, ATR-norm) | 82 | 43.9% | 35.7% (2798) | -12.3 | [-66.0, 38.3] | [-68.3, 43.8] | -0.171 | 88.9% | 72.9% |
| SYS-SELECTIVE | Boosted + abstention (net of 10 bps slippage) | 7 | 28.6% | 35.7% (2798) | -37.8 | [-106.9, 31.2] | [-147.6, 93.8] | -0.171 | 66.7% | 33.3% |
| B0 | Random name from the ones mentioned (average of 200 draws) | 10 | 44.2% | — | 6.2 | [-121.1, 132.3] | — | — | 88.9% | 98.9% |
| B1 | Equal-weight basket of every name mentioned | 935 | 43.5% | — | 6.9 | [-8.0, 21.9] | [-11.8, 25.2] | — | 88.9% | 11.0% |
| B2 | VADER sentiment, top decile of the day's headlines | 96 | 43.8% | 42.1% (825) | -7.1 | [-49.4, 32.6] | [-51.2, 34.5] | 0.003 | 88.9% | 89.2% |
| B4 | Equal-weighted basket of the watchlist over the same window (entered at the same day's close, the rule the baselines in this channel use) | 8 | 37.5% | — | 11.1 | [-11.9, 36.0] | — | — | 88.9% | 0.0% |
| B3 | Buy and hold the index over the same window | 7 | 14.3% | — | 0.0 | [0.0, 0.0] | — | — | 100.0% | 0.0% |

*Hit rate* is the share of picks that beat the index by more than the noise band; a move inside the band counts as a miss. *Direction hit rate* is over the events where the system made a direction call — the fixed score calls from the extractor's direction, the learned one from its fitted probability — and the figure in brackets is how many calls it made. *Excess* is against the index over the same days. *IC* is the rank correlation between the score and the realised excess return. *Coverage* is the share of trading days on which the system produced a pick. *Turnover* is how much of the basket changed from one day to the next.

## What the comparison says

- SYS-LEARNED is **behind** B0 by 28.6 bps (-22.4 vs 6.2).
- SYS-LEARNED is **behind** B1 by 29.4 bps (-22.4 vs 6.9).
- SYS-LEARNED is **behind** B2 by 15.3 bps (-22.4 vs -7.1).
- SYS-LEARNED is **behind** B3 by 22.4 bps (-22.4 vs 0.0).
- SYS-LEARNED is **behind** B4 by 33.5 bps (-22.4 vs 11.1).
- Fitting the ranker on the train window left it **behind** the unfitted fixed score by 16.6 bps.
- The 95% interval on SYS-LEARNED's excess return is [-74.1, 31.4] bps and includes zero, so the gap between the systems is not established by this window.
- The permutation test puts SYS-LEARNED's result at p = 0.464 — which is what a ranking with no edge looks like.

## The permutation test

The picks are fixed — they come from the scores, which do not depend on the returns — and the returns are shuffled across every candidate in the window and then handed back to the picks. Under the null that the ranking carries no information, the selected names are no better than any other names, and the observed result is drawn from the same distribution as every shuffle.

| System | p-value | Null mean (bps) | Draws |
|---|---|---|---|
| SYS-FIXED | 0.843 | 2.5 | 2,000 |
| SYS-LEARNED | 0.464 | 2.6 | 2,000 |
| SYS-BOOSTED | 0.688 | 2.8 | 2,000 |
| SYS-SELECTIVE | 0.775 | 1.8 | 2,000 |

## The permutation test, with the market's runs kept intact

**The picks are not independent.** The same company files again next week, and the market moves in runs, so shuffling returns across the *whole* window lets a pick be paired with a return from a completely different regime — the pandemic, the 2022 drawdown, a calm quarter. That makes the null above too wide and the p-value too small.

So the same test is run again, permuting returns *within* a trading week, which keeps a week's moves together. The null is then the honest one: the ranking did no better than picking at random inside the same weeks. It can only be harder to beat, and the block sizes are preserved exactly, so the null is computed on the same number of picks as the observation.

| System | p-value (block permutation) | Null mean (bps) | Weeks | Draws |
|---|---|---|---|---|
| SYS-FIXED | 0.848 | -2.5 | 2 | 2,000 |
| SYS-LEARNED | 0.462 | -2.5 | 2 | 2,000 |
| SYS-BOOSTED | 0.680 | -2.5 | 2 | 2,000 |
| SYS-SELECTIVE | 0.766 | -9.6 | 2 | 2,000 |

The confidence intervals above have the same problem, and the same answer: the plain bootstrap resamples picks one at a time as if they were unrelated observations. The clustered interval resamples whole **companies**, so the dependence inside a company is kept. It can only be wider, and it is in the table above as `95% interval, clustered by company`.

## How the ranker was fitted

- Regularisation strength chosen on the **train window** from 0.1, 1.0, 10.0; L2 = 0.1.
- The train-window objective at that setting was 48.0 bps — the gap between this and the report-window number is the size of the fitting.
- **Boosted Catalyst×Market ranker:** 20 depth-2 trees (L2=5.0, ATR-normalized target), abstention threshold +0.0588 (q=0.75) chosen on a chronological 75/25 inner split of the train window only.
- Top boosted split-gain features (train window): `spy_vol_20d` (42%), `rvol_log` (24%), `atr_pct` (21%), `ret_1d_atr` (12%), `rsi_centered` (1%).
- The report window was never used to fit anything, to choose a hyper-parameter, or to choose a system.

## Out-of-sample archetype breakdown (net of 10 bps slippage)

| Archetype | Events | Hit rate | Gross (bps) | Net (bps) | 95% interval (net) | Mean ATR | Verified? |
|---|---:|---:|---:|---:|---|---:|---|
| earnings · positive · downtrend | 35 | 71.4% | 491.9 | 481.9 | [333.2, 619.2] | +0.833 | yes |
| financing · unclear · unknown | 11 | 100.0% | 224.5 | 214.5 | [170.5, 243.7] | +1.122 | no |
| earnings · unclear · downtrend | 19 | 63.2% | 208.0 | 198.0 | [27.5, 354.6] | +0.398 | no |
| guidance · positive · unknown | 19 | 78.9% | 165.7 | 155.7 | [61.1, 237.3] | +0.828 | no |
| guidance · positive · downtrend | 49 | 51.0% | 149.2 | 139.2 | [35.9, 246.6] | +0.222 | yes |
| management · neutral · pullback | 10 | 60.0% | 113.3 | 103.3 | [43.9, 163.3] | +0.566 | no |
| earnings · unclear · unknown | 21 | 61.9% | 109.7 | 99.7 | [17.7, 186.6] | +0.548 | yes |
| product · positive · unknown | 86 | 44.2% | 95.4 | 85.4 | [-6.0, 205.8] | +0.477 | no |
| earnings · positive · unknown | 70 | 74.3% | 89.5 | 79.5 | [35.9, 122.1] | +0.448 | yes |
| mna · positive · unknown | 20 | 65.0% | 88.2 | 78.2 | [19.3, 139.1] | +0.441 | yes |
| financing · neutral · uptrend | 12 | 50.0% | 83.8 | 73.8 | [-8.4, 159.6] | +0.384 | no |
| financing · positive · unknown | 23 | 56.5% | 73.1 | 63.1 | [-10.1, 140.9] | +0.365 | no |

*Verified* requires at least 20 out-of-sample events, positive net mean excess after 10 bps round-trip slippage, and a 95% bootstrap interval strictly above zero.

## Notes

- The news channel is where the language model sits. Its corpus now reaches back before its own train window, because the frozen November train window was **backfilled** per company from the feed's own history rather than collected — so the two windows were not gathered the same way. The channel is therefore measured twice: once on every headline collected, and once on the backfilled headlines alone, where both windows share one collection rule. The split was frozen before the backfill existed and has not been moved since.
- The picks are not independent — the same company files again next week and the market moves in runs — so the plain bootstrap interval and the whole-window permutation p-value are both, if anything, too confident. The clustered interval (resampling whole companies) and the block p-value (permuting within a trading week, so the market's runs stay intact) are the honest ones, and they can only be harder to beat.
- **B4 is the control for the weighting.** An equal-weighted basket of the watchlist, held over the same window, is measured the same way as every other system. B0 and B1 are both equal-weighted baskets of the names the corpus mentions, so if either of them comes out ahead of the index, the first thing to ask is whether B4 does too. If it does, the number was about the way the basket was built and not about the events, and the only number left that could be about the events is the system's own margin over B0. B4 enters the market on the same rule the baselines in its channel use, so the two describe the same window.
- **What B4 is, and what it is not.** It is the watchlist's own return: an equal-weighted, daily-rebalanced basket of the names this project tracks, built from the project's own price history and measured against SPY over the same window. It is **not** a claim about equal-weight investing. The watchlist is today's membership, so a basket built from it carries the survivorship of that membership; it is the S&P 100, not the S&P 500; and it is measured against a cap-weighted index, so part of any gap is the difference between two indices rather than between two weightings. What B4 answers is one question about this project's own numbers: how much of what the baselines and the system report is simply the watchlist.
- The basket itself, measured: its annualised volatility is 22.7% against the index's 27.0%, it moves with the index at a correlation of 0.975, and 101–101 of the 101 names are present on every one of the 21 days the series covers. The basket is measured on 8 of the 9 trading days in the window. The series behaves like the basket it claims to be.

---

_Not investment advice. These are measured event studies, not recommendations._

---

## Catalyst Radar — evaluation: news, 1-day horizon — one collection rule (backfilled headlines only)

_Train window 2026-11-01 → 2026-11-30 · report window 2026-12-01 → 2026-12-31_

November is tuned on, December is reported on. The split was frozen before the backfill existed and has not been moved since; the backfill filled November under the same collection rule the report window is measured under, and the channel is published twice — once on every headline collected and once on the backfilled ones alone.

**723** measurable events in the report window across **9** trading days, up to 2026-12-08. **1,864** measurable events in the train window. Top decile selected each day. Noise band 0.3%.

## The systems

| | System | Picks | Hit rate | Direction hit rate | Mean excess (bps) | 95% interval | 95% interval, clustered by company | IC | Coverage | Turnover |
|---|---|---|---|---|---|---|---|---|---|---|---|
| SYS-FIXED | Fixed priority score (nothing fitted) | 35 | 54.3% | 53.5% (553) | 28.1 | [-74.6, 119.0] | [-85.5, 119.6] | 0.141 | 66.7% | 97.4% |
| SYS-LEARNED | Learned ranker (L2=10, fitted on the train window) | 35 | 42.9% | 43.6% (723) | -27.7 | [-92.6, 35.1] | [-92.3, 35.6] | -0.072 | 66.7% | 90.4% |
| SYS-BOOSTED | Boosted Catalyst×Market ranker (20 trees, ATR-norm) | 35 | 28.6% | 39.1% (723) | -108.2 | [-207.2, -7.3] | [-213.5, -7.8] | -0.075 | 66.7% | 87.4% |
| SYS-SELECTIVE | Boosted + abstention (net of 10 bps slippage) | 5 | 0.0% | 39.1% (723) | -90.4 | [-147.6, -33.3] | [-147.6, -4.7] | -0.075 | 44.4% | 25.0% |
| B0 | Random name from the ones mentioned (average of 200 draws) | 10 | 44.2% | — | 6.2 | [-121.1, 132.3] | — | — | 88.9% | 98.9% |
| B1 | Equal-weight basket of every name mentioned | 935 | 43.5% | — | 6.9 | [-8.0, 21.9] | [-11.8, 25.2] | — | 88.9% | 11.0% |
| B2 | VADER sentiment, top decile of the day's headlines | 96 | 43.8% | 42.1% (825) | -7.1 | [-49.4, 32.6] | [-51.2, 34.5] | 0.003 | 88.9% | 89.2% |
| B4 | Equal-weighted basket of the watchlist over the same window (entered at the same day's close, the rule the baselines in this channel use) | 8 | 37.5% | — | 11.1 | [-11.9, 36.0] | — | — | 88.9% | 0.0% |
| B3 | Buy and hold the index over the same window | 7 | 14.3% | — | 0.0 | [0.0, 0.0] | — | — | 100.0% | 0.0% |

*Hit rate* is the share of picks that beat the index by more than the noise band; a move inside the band counts as a miss. *Direction hit rate* is over the events where the system made a direction call — the fixed score calls from the extractor's direction, the learned one from its fitted probability — and the figure in brackets is how many calls it made. *Excess* is against the index over the same days. *IC* is the rank correlation between the score and the realised excess return. *Coverage* is the share of trading days on which the system produced a pick. *Turnover* is how much of the basket changed from one day to the next.

## What the comparison says

- SYS-LEARNED is **behind** B0 by 33.9 bps (-27.7 vs 6.2).
- SYS-LEARNED is **behind** B1 by 34.7 bps (-27.7 vs 6.9).
- SYS-LEARNED is **behind** B2 by 20.6 bps (-27.7 vs -7.1).
- SYS-LEARNED is **behind** B3 by 27.7 bps (-27.7 vs 0.0).
- SYS-LEARNED is **behind** B4 by 38.8 bps (-27.7 vs 11.1).
- Fitting the ranker on the train window left it **behind** the unfitted fixed score by 55.8 bps.
- The 95% interval on SYS-LEARNED's excess return is [-92.6, 35.1] bps and includes zero, so the gap between the systems is not established by this window.
- The permutation test puts SYS-LEARNED's result at p = 0.530 — which is what a ranking with no edge looks like.

## The permutation test

The picks are fixed — they come from the scores, which do not depend on the returns — and the returns are shuffled across every candidate in the window and then handed back to the picks. Under the null that the ranking carries no information, the selected names are no better than any other names, and the observed result is drawn from the same distribution as every shuffle.

| System | p-value | Null mean (bps) | Draws |
|---|---|---|---|
| SYS-FIXED | 0.517 | -4.8 | 2,000 |
| SYS-LEARNED | 0.530 | -5.1 | 2,000 |
| SYS-BOOSTED | 0.013 | -4.4 | 2,000 |
| SYS-SELECTIVE | 0.458 | -4.2 | 2,000 |

## The permutation test, with the market's runs kept intact

**The picks are not independent.** The same company files again next week, and the market moves in runs, so shuffling returns across the *whole* window lets a pick be paired with a return from a completely different regime — the pandemic, the 2022 drawdown, a calm quarter. That makes the null above too wide and the p-value too small.

So the same test is run again, permuting returns *within* a trading week, which keeps a week's moves together. The null is then the honest one: the ranking did no better than picking at random inside the same weeks. It can only be harder to beat, and the block sizes are preserved exactly, so the null is computed on the same number of picks as the observation.

| System | p-value (block permutation) | Null mean (bps) | Weeks | Draws |
|---|---|---|---|---|
| SYS-FIXED | 0.509 | -4.2 | 2 | 2,000 |
| SYS-LEARNED | 0.515 | -4.2 | 2 | 2,000 |
| SYS-BOOSTED | 0.011 | -4.2 | 2 | 2,000 |
| SYS-SELECTIVE | 0.454 | -0.2 | 2 | 2,000 |

The confidence intervals above have the same problem, and the same answer: the plain bootstrap resamples picks one at a time as if they were unrelated observations. The clustered interval resamples whole **companies**, so the dependence inside a company is kept. It can only be wider, and it is in the table above as `95% interval, clustered by company`.

## How the ranker was fitted

- Regularisation strength chosen on the **train window** from 0.1, 1.0, 10.0; L2 = 10.
- The train-window objective at that setting was 65.7 bps — the gap between this and the report-window number is the size of the fitting.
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
- The basket itself, measured: its annualised volatility is 22.7% against the index's 27.0%, it moves with the index at a correlation of 0.975, and 101–101 of the 101 names are present on every one of the 21 days the series covers. The basket is measured on 8 of the 9 trading days in the window. The series behaves like the basket it claims to be.

---

_Not investment advice. These are measured event studies, not recommendations._

---

## Catalyst Radar — evaluation: news, 5-day horizon — every headline collected

_Train window 2026-11-01 → 2026-11-30 · report window 2026-12-01 → 2026-12-31_

November is tuned on, December is reported on. The split was frozen before the backfill existed and has not been moved since; the backfill filled November under the same collection rule the report window is measured under, and the channel is published twice — once on every headline collected and once on the backfilled ones alone.

**863** measurable events in the report window across **9** trading days, up to 2026-12-06. **1,897** measurable events in the train window. Top decile selected each day. Noise band 0.3%.

## The systems

| | System | Picks | Hit rate | Direction hit rate | Mean excess (bps) | 95% interval | 95% interval, clustered by company | IC | Coverage | Turnover |
|---|---|---|---|---|---|---|---|---|---|---|---|
| SYS-FIXED | Fixed priority score (nothing fitted) | 34 | 41.2% | 53.1% (686) | -82.0 | [-295.1, 142.8] | [-353.3, 190.6] | 0.111 | 44.4% | 90.6% |
| SYS-LEARNED | Learned ranker (L2=10, fitted on the train window) | 34 | 52.9% | 48.0% (863) | 23.5 | [-149.7, 192.1] | [-178.3, 190.2] | 0.008 | 44.4% | 93.0% |
| SYS-BOOSTED | Boosted Catalyst×Market ranker (60 trees, ATR-norm) | 34 | 76.5% | 59.0% (863) | 194.7 | [107.6, 290.3] | [95.8, 297.4] | 0.290 | 44.4% | 75.6% |
| SYS-SELECTIVE | Boosted + abstention (net of 10 bps slippage) | 32 | 75.0% | 59.0% (863) | 214.7 | [140.0, 302.3] | [125.2, 320.3] | 0.290 | 44.4% | 74.9% |
| B0 | Random name from the ones mentioned (average of 200 draws) | 6 | 45.0% | — | 13.4 | [-333.7, 373.5] | — | — | 44.4% | 98.6% |
| B1 | Equal-weight basket of every name mentioned | 546 | 47.4% | — | 24.0 | [-17.8, 66.7] | [-54.2, 104.3] | — | 44.4% | 13.9% |
| B2 | VADER sentiment, top decile of the day's headlines | 57 | 52.6% | 51.4% (475) | 9.9 | [-105.0, 138.2] | [-130.8, 166.9] | 0.049 | 44.4% | 88.8% |
| B4 | Equal-weighted basket of the watchlist over the same window (entered at the same day's close, the rule the baselines in this channel use) | 4 | 75.0% | — | 48.9 | [-20.0, 100.7] | — | — | 44.4% | 0.0% |
| B3 | Buy and hold the index over the same window | 3 | 0.0% | — | 0.0 | [0.0, 0.0] | — | — | 100.0% | 0.0% |

*Hit rate* is the share of picks that beat the index by more than the noise band; a move inside the band counts as a miss. *Direction hit rate* is over the events where the system made a direction call — the fixed score calls from the extractor's direction, the learned one from its fitted probability — and the figure in brackets is how many calls it made. *Excess* is against the index over the same days. *IC* is the rank correlation between the score and the realised excess return. *Coverage* is the share of trading days on which the system produced a pick. *Turnover* is how much of the basket changed from one day to the next.

## What the comparison says

- SYS-LEARNED is **ahead of** B0 by 10.1 bps (23.5 vs 13.4).
- SYS-LEARNED is **behind** B1 by 0.6 bps (23.5 vs 24.0).
- SYS-LEARNED is **ahead of** B2 by 13.6 bps (23.5 vs 9.9).
- SYS-LEARNED is **ahead of** B3 by 23.5 bps (23.5 vs 0.0).
- SYS-LEARNED is **behind** B4 by 25.4 bps (23.5 vs 48.9).
- Fitting the ranker on the train window left it **ahead of** the unfitted fixed score by 105.4 bps.
- The 95% interval on SYS-LEARNED's excess return is [-149.7, 192.1] bps and includes zero, so the gap between the systems is not established by this window.
- The permutation test puts SYS-LEARNED's result at p = 0.848 — which is what a ranking with no edge looks like.

## The permutation test

The picks are fixed — they come from the scores, which do not depend on the returns — and the returns are shuffled across every candidate in the window and then handed back to the picks. Under the null that the ranking carries no information, the selected names are no better than any other names, and the observed result is drawn from the same distribution as every shuffle.

| System | p-value | Null mean (bps) | Draws |
|---|---|---|---|
| SYS-FIXED | 0.491 | -67.5 | 2,000 |
| SYS-LEARNED | 0.848 | -65.3 | 2,000 |
| SYS-BOOSTED | 0.099 | -70.9 | 2,000 |
| SYS-SELECTIVE | 0.065 | -70.8 | 2,000 |

## The permutation test, with the market's runs kept intact

**The picks are not independent.** The same company files again next week, and the market moves in runs, so shuffling returns across the *whole* window lets a pick be paired with a return from a completely different regime — the pandemic, the 2022 drawdown, a calm quarter. That makes the null above too wide and the p-value too small.

So the same test is run again, permuting returns *within* a trading week, which keeps a week's moves together. The null is then the honest one: the ranking did no better than picking at random inside the same weeks. It can only be harder to beat, and the block sizes are preserved exactly, so the null is computed on the same number of picks as the observation.

| System | p-value (block permutation) | Null mean (bps) | Weeks | Draws |
|---|---|---|---|---|
| SYS-FIXED | 0.495 | -67.0 | 1 | 2,000 |
| SYS-LEARNED | 0.859 | -67.0 | 1 | 2,000 |
| SYS-BOOSTED | 0.099 | -67.0 | 1 | 2,000 |
| SYS-SELECTIVE | 0.060 | -66.9 | 1 | 2,000 |

The confidence intervals above have the same problem, and the same answer: the plain bootstrap resamples picks one at a time as if they were unrelated observations. The clustered interval resamples whole **companies**, so the dependence inside a company is kept. It can only be wider, and it is in the table above as `95% interval, clustered by company`.

## How the ranker was fitted

- Regularisation strength chosen on the **train window** from 0.1, 1.0, 10.0; L2 = 10.
- The train-window objective at that setting was 143.5 bps — the gap between this and the report-window number is the size of the fitting.
- **Boosted Catalyst×Market ranker:** 60 depth-2 trees (L2=5.0, ATR-normalized target), abstention threshold +0.2687 (q=0.75) chosen on a chronological 75/25 inner split of the train window only.
- Top boosted split-gain features (train window): `rs_5d_vs_spy` (24%), `rsi_centered` (20%), `atr_pct` (20%), `rvol_log` (15%), `spy_vol_20d` (12%).
- The report window was never used to fit anything, to choose a hyper-parameter, or to choose a system.

## Out-of-sample archetype breakdown (net of 10 bps slippage)

| Archetype | Events | Hit rate | Gross (bps) | Net (bps) | 95% interval (net) | Mean ATR | Verified? |
|---|---:|---:|---:|---:|---|---:|---|
| product · positive · pullback | 32 | 81.2% | 279.0 | 269.0 | [185.9, 356.8] | +1.256 | yes |
| management · neutral · uptrend | 13 | 69.2% | 266.4 | 256.4 | [63.7, 456.3] | +0.978 | no |
| other · positive · pullback | 12 | 91.7% | 216.4 | 206.4 | [124.9, 288.1] | +1.023 | no |
| regulatory · positive · uptrend | 20 | 70.0% | 139.9 | 129.9 | [-66.7, 309.5] | +0.887 | no |
| other · positive · uptrend | 15 | 73.3% | 129.8 | 119.8 | [-16.4, 251.3] | +0.555 | no |
| other · positive · downtrend | 19 | 52.6% | 124.2 | 114.2 | [-95.5, 352.0] | +0.309 | no |
| management · negative · pullback | 15 | 100.0% | 112.7 | 102.7 | [101.8, 103.4] | +0.759 | no |
| product · positive · uptrend | 78 | 65.4% | 105.6 | 95.6 | [3.5, 181.2] | +0.532 | yes |
| guidance · positive · uptrend | 10 | 60.0% | 59.3 | 49.3 | [-134.9, 220.1] | +0.455 | no |
| earnings · positive · uptrend | 14 | 35.7% | 50.5 | 40.5 | [-280.5, 420.4] | -0.002 | no |
| financing · positive · uptrend | 19 | 57.9% | 42.8 | 32.8 | [-80.8, 137.8] | +0.421 | no |
| regulatory · negative · uptrend | 15 | 60.0% | 34.4 | 24.4 | [-127.0, 172.9] | +0.299 | no |

*Verified* requires at least 20 out-of-sample events, positive net mean excess after 10 bps round-trip slippage, and a 95% bootstrap interval strictly above zero.

## Notes

- The news channel is where the language model sits. Its corpus now reaches back before its own train window, because the frozen November train window was **backfilled** per company from the feed's own history rather than collected — so the two windows were not gathered the same way. The channel is therefore measured twice: once on every headline collected, and once on the backfilled headlines alone, where both windows share one collection rule. The split was frozen before the backfill existed and has not been moved since.
- The picks are not independent — the same company files again next week and the market moves in runs — so the plain bootstrap interval and the whole-window permutation p-value are both, if anything, too confident. The clustered interval (resampling whole companies) and the block p-value (permuting within a trading week, so the market's runs stay intact) are the honest ones, and they can only be harder to beat.
- **B4 is the control for the weighting.** An equal-weighted basket of the watchlist, held over the same window, is measured the same way as every other system. B0 and B1 are both equal-weighted baskets of the names the corpus mentions, so if either of them comes out ahead of the index, the first thing to ask is whether B4 does too. If it does, the number was about the way the basket was built and not about the events, and the only number left that could be about the events is the system's own margin over B0. B4 enters the market on the same rule the baselines in its channel use, so the two describe the same window.
- **What B4 is, and what it is not.** It is the watchlist's own return: an equal-weighted, daily-rebalanced basket of the names this project tracks, built from the project's own price history and measured against SPY over the same window. It is **not** a claim about equal-weight investing. The watchlist is today's membership, so a basket built from it carries the survivorship of that membership; it is the S&P 100, not the S&P 500; and it is measured against a cap-weighted index, so part of any gap is the difference between two indices rather than between two weightings. What B4 answers is one question about this project's own numbers: how much of what the baselines and the system report is simply the watchlist.
- The basket itself, measured: its annualised volatility is 22.7% against the index's 27.0%, it moves with the index at a correlation of 0.975, and 101–101 of the 101 names are present on every one of the 21 days the series covers. The basket is measured on 4 of the 9 trading days in the window. The series behaves like the basket it claims to be.

---

_Not investment advice. These are measured event studies, not recommendations._

---

## Catalyst Radar — evaluation: news, 5-day horizon — one collection rule (backfilled headlines only)

_Train window 2026-11-01 → 2026-11-30 · report window 2026-12-01 → 2026-12-31_

November is tuned on, December is reported on. The split was frozen before the backfill existed and has not been moved since; the backfill filled November under the same collection rule the report window is measured under, and the channel is published twice — once on every headline collected and once on the backfilled ones alone.

**536** measurable events in the report window across **9** trading days, up to 2026-12-06. **1,864** measurable events in the train window. Top decile selected each day. Noise band 0.3%.

## The systems

| | System | Picks | Hit rate | Direction hit rate | Mean excess (bps) | 95% interval | 95% interval, clustered by company | IC | Coverage | Turnover |
|---|---|---|---|---|---|---|---|---|---|---|---|
| SYS-FIXED | Fixed priority score (nothing fitted) | 26 | 57.7% | 56.5% (418) | 140.6 | [-98.4, 377.2] | [-92.8, 368.0] | 0.139 | 44.4% | 96.4% |
| SYS-LEARNED | Learned ranker (L2=0.1, fitted on the train window) | 26 | 57.7% | 54.3% (536) | 35.4 | [-119.7, 173.6] | [-127.7, 174.6] | 0.054 | 44.4% | 92.5% |
| SYS-BOOSTED | Boosted Catalyst×Market ranker (40 trees, ATR-norm) | 26 | 80.8% | 61.6% (536) | 232.4 | [136.9, 315.3] | [137.6, 319.7] | 0.213 | 44.4% | 82.4% |
| SYS-SELECTIVE | Boosted + abstention (net of 10 bps slippage) | 26 | 76.9% | 61.6% (536) | 222.4 | [126.9, 305.3] | [127.6, 309.7] | 0.213 | 44.4% | 82.4% |
| B0 | Random name from the ones mentioned (average of 200 draws) | 6 | 45.0% | — | 13.4 | [-333.7, 373.5] | — | — | 44.4% | 98.6% |
| B1 | Equal-weight basket of every name mentioned | 546 | 47.4% | — | 24.0 | [-17.8, 66.7] | [-54.2, 104.3] | — | 44.4% | 13.9% |
| B2 | VADER sentiment, top decile of the day's headlines | 57 | 52.6% | 51.4% (475) | 9.9 | [-105.0, 138.2] | [-130.8, 166.9] | 0.049 | 44.4% | 88.8% |
| B4 | Equal-weighted basket of the watchlist over the same window (entered at the same day's close, the rule the baselines in this channel use) | 4 | 75.0% | — | 48.9 | [-20.0, 100.7] | — | — | 44.4% | 0.0% |
| B3 | Buy and hold the index over the same window | 3 | 0.0% | — | 0.0 | [0.0, 0.0] | — | — | 100.0% | 0.0% |

*Hit rate* is the share of picks that beat the index by more than the noise band; a move inside the band counts as a miss. *Direction hit rate* is over the events where the system made a direction call — the fixed score calls from the extractor's direction, the learned one from its fitted probability — and the figure in brackets is how many calls it made. *Excess* is against the index over the same days. *IC* is the rank correlation between the score and the realised excess return. *Coverage* is the share of trading days on which the system produced a pick. *Turnover* is how much of the basket changed from one day to the next.

## What the comparison says

- SYS-LEARNED is **ahead of** B0 by 22.0 bps (35.4 vs 13.4).
- SYS-LEARNED is **ahead of** B1 by 11.3 bps (35.4 vs 24.0).
- SYS-LEARNED is **ahead of** B2 by 25.5 bps (35.4 vs 9.9).
- SYS-LEARNED is **ahead of** B3 by 35.4 bps (35.4 vs 0.0).
- SYS-LEARNED is **behind** B4 by 13.5 bps (35.4 vs 48.9).
- Fitting the ranker on the train window left it **behind** the unfitted fixed score by 105.3 bps.
- The 95% interval on SYS-LEARNED's excess return is [-119.7, 173.6] bps and includes zero, so the gap between the systems is not established by this window.
- The permutation test puts SYS-LEARNED's result at p = 0.732 — which is what a ranking with no edge looks like.

## The permutation test

The picks are fixed — they come from the scores, which do not depend on the returns — and the returns are shuffled across every candidate in the window and then handed back to the picks. Under the null that the ranking carries no information, the selected names are no better than any other names, and the observed result is drawn from the same distribution as every shuffle.

| System | p-value | Null mean (bps) | Draws |
|---|---|---|---|
| SYS-FIXED | 0.189 | 35.9 | 2,000 |
| SYS-LEARNED | 0.732 | 38.6 | 2,000 |
| SYS-BOOSTED | 0.021 | 39.7 | 2,000 |
| SYS-SELECTIVE | 0.021 | 39.7 | 2,000 |

## The permutation test, with the market's runs kept intact

**The picks are not independent.** The same company files again next week, and the market moves in runs, so shuffling returns across the *whole* window lets a pick be paired with a return from a completely different regime — the pandemic, the 2022 drawdown, a calm quarter. That makes the null above too wide and the p-value too small.

So the same test is run again, permuting returns *within* a trading week, which keeps a week's moves together. The null is then the honest one: the ranking did no better than picking at random inside the same weeks. It can only be harder to beat, and the block sizes are preserved exactly, so the null is computed on the same number of picks as the observation.

| System | p-value (block permutation) | Null mean (bps) | Weeks | Draws |
|---|---|---|---|---|
| SYS-FIXED | 0.191 | 39.8 | 1 | 2,000 |
| SYS-LEARNED | 0.750 | 39.8 | 1 | 2,000 |
| SYS-BOOSTED | 0.032 | 39.8 | 1 | 2,000 |
| SYS-SELECTIVE | 0.032 | 39.8 | 1 | 2,000 |

The confidence intervals above have the same problem, and the same answer: the plain bootstrap resamples picks one at a time as if they were unrelated observations. The clustered interval resamples whole **companies**, so the dependence inside a company is kept. It can only be wider, and it is in the table above as `95% interval, clustered by company`.

## How the ranker was fitted

- Regularisation strength chosen on the **train window** from 0.1, 1.0, 10.0; L2 = 0.1.
- The train-window objective at that setting was 183.4 bps — the gap between this and the report-window number is the size of the fitting.
- **Boosted Catalyst×Market ranker:** 40 depth-2 trees (L2=5.0, ATR-normalized target), abstention threshold +0.1262 (q=0.6) chosen on a chronological 75/25 inner split of the train window only.
- Top boosted split-gain features (train window): `rs_5d_vs_spy` (27%), `rsi_centered` (24%), `rvol_log` (17%), `atr_pct` (17%), `spy_vol_20d` (7%).
- The report window was never used to fit anything, to choose a hyper-parameter, or to choose a system.

## Out-of-sample archetype breakdown (net of 10 bps slippage)

| Archetype | Events | Hit rate | Gross (bps) | Net (bps) | 95% interval (net) | Mean ATR | Verified? |
|---|---:|---:|---:|---:|---|---:|---|
| product · positive · pullback | 26 | 76.9% | 278.1 | 268.1 | [188.1, 345.1] | +1.307 | yes |
| other · positive · pullback | 10 | 90.0% | 231.9 | 221.9 | [126.7, 316.7] | +1.158 | no |
| product · positive · uptrend | 49 | 65.3% | 168.5 | 158.5 | [30.5, 261.6] | +0.768 | yes |
| other · positive · uptrend | 11 | 72.7% | 167.6 | 157.6 | [-17.7, 324.3] | +0.657 | no |
| regulatory · positive · uptrend | 11 | 72.7% | 152.3 | 142.3 | [-227.5, 467.0] | +0.943 | no |
| earnings · positive · uptrend | 11 | 45.5% | 133.2 | 123.2 | [-272.2, 593.1] | +0.271 | no |
| management · negative · pullback | 13 | 100.0% | 113.4 | 103.4 | [103.4, 103.4] | +0.801 | no |
| management · neutral · downtrend | 10 | 60.0% | 52.3 | 42.3 | [-124.1, 186.0] | +0.156 | no |
| financing · positive · uptrend | 17 | 58.8% | 51.3 | 41.3 | [-85.5, 150.2] | +0.452 | no |
| product · positive · downtrend | 34 | 58.8% | -21.1 | -31.1 | [-210.7, 132.5] | +0.281 | no |
| other · positive · downtrend | 14 | 42.9% | -30.5 | -40.5 | [-195.0, 123.7] | +0.115 | no |
| other · negative · uptrend | 10 | 60.0% | -36.3 | -46.3 | [-367.9, 228.1] | +0.181 | no |

*Verified* requires at least 20 out-of-sample events, positive net mean excess after 10 bps round-trip slippage, and a 95% bootstrap interval strictly above zero.

## Notes

- The news channel is where the language model sits. Its corpus now reaches back before its own train window, because the frozen November train window was **backfilled** per company from the feed's own history rather than collected — so the two windows were not gathered the same way. The channel is therefore measured twice: once on every headline collected, and once on the backfilled headlines alone, where both windows share one collection rule. The split was frozen before the backfill existed and has not been moved since.
- The picks are not independent — the same company files again next week and the market moves in runs — so the plain bootstrap interval and the whole-window permutation p-value are both, if anything, too confident. The clustered interval (resampling whole companies) and the block p-value (permuting within a trading week, so the market's runs stay intact) are the honest ones, and they can only be harder to beat.
- **B4 is the control for the weighting.** An equal-weighted basket of the watchlist, held over the same window, is measured the same way as every other system. B0 and B1 are both equal-weighted baskets of the names the corpus mentions, so if either of them comes out ahead of the index, the first thing to ask is whether B4 does too. If it does, the number was about the way the basket was built and not about the events, and the only number left that could be about the events is the system's own margin over B0. B4 enters the market on the same rule the baselines in its channel use, so the two describe the same window.
- **What B4 is, and what it is not.** It is the watchlist's own return: an equal-weighted, daily-rebalanced basket of the names this project tracks, built from the project's own price history and measured against SPY over the same window. It is **not** a claim about equal-weight investing. The watchlist is today's membership, so a basket built from it carries the survivorship of that membership; it is the S&P 100, not the S&P 500; and it is measured against a cap-weighted index, so part of any gap is the difference between two indices rather than between two weightings. What B4 answers is one question about this project's own numbers: how much of what the baselines and the system report is simply the watchlist.
- The basket itself, measured: its annualised volatility is 22.7% against the index's 27.0%, it moves with the index at a correlation of 0.975, and 101–101 of the 101 names are present on every one of the 21 days the series covers. The basket is measured on 4 of the 9 trading days in the window. The series behaves like the basket it claims to be.

---

_Not investment advice. These are measured event studies, not recommendations._

