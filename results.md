# Catalyst Radar — evaluation

The ranking, measured against five baselines on a window it was not fitted on. Every number below comes from the harness in `src/catalyst_radar/eval/`, and the harness is checked against a market with a planted edge: on synthetic data where one candidate a day genuinely is more likely to rise, the same code recovers the edge (hit rate and a significant permutation p-value), and on synthetic data without one it reports a null. A null here is therefore a finding, not a broken measurement.

**These carry enough picks to compare anything:** news, 1-day; news, 1-day (backfilled headlines only). The rest are shown as previews. The label comes from the size of the window, not from the channel's name, so it moves when the data moves.

| Channel | Horizon | Role | Window | Picks | Hit rate | Mean excess (bps) | 95% interval | p-value |
|---|---|---|---|---|---|---|---|---|
| filing | 1d | preview | 2020-01-01 → 2026-12-31 | 0 | — | — | — | — |
| filing | 5d | preview | 2020-01-01 → 2026-12-31 | 0 | — | — | — | — |
| news (every headline collected) | 1d | headline | 2026-12-01 → 2026-12-31 | 53 | 37.7% | -29.7 | [-84.8, 23.0] | 0.546 |
| news (backfilled headlines only) | 1d | headline | 2026-12-01 → 2026-12-31 | 35 | 42.9% | -38.8 | [-112.0, 29.0] | 0.373 |
| news (every headline collected) | 5d | preview | 2026-12-01 → 2026-12-31 | 12 | 75.0% | 31.4 | [-285.0, 255.6] | 0.866 |
| news (backfilled headlines only) | 5d | preview | 2026-12-01 → 2026-12-31 | 12 | 75.0% | 127.7 | [-5.2, 255.9] | 0.428 |

*Headline* means the window produced enough picks to compare anything. *Preview* means it did not — the numbers are shown because they are what the pipeline currently produces, not because they are a measurement.

---

## Catalyst Radar — evaluation: SEC filings, 1-day horizon — preview

_Train window 2004-01-01 → 2019-12-31 · report window 2020-01-01 → 2026-12-31_

Sixteen years of tuning, seven years of reporting. The report window covers the pandemic, the 2022 drawdown and the rate shock, so the number is not read off a quiet market.

**0** measurable events in the report window across **1,745** trading days. **0** measurable events in the train window. Top decile selected each day. Noise band 0.3%.

## The systems

| | System | Picks | Hit rate | Direction hit rate | Mean excess (bps) | 95% interval | 95% interval, clustered by company | IC | Coverage | Turnover |
|---|---|---|---|---|---|---|---|---|---|---|---|
| SYS-FIXED | Fixed priority score (nothing fitted) | 0 | — | — | — | — | — | — | 0.0% | — |
| B0 | Random name from the ones mentioned (average of 200 draws) | 0 | — | — | — | — | — | — | 0.0% | — |
| B1 | Equal-weight basket of every name mentioned | 0 | — | — | — | — | — | — | 0.0% | — |
| B4 | Equal-weighted basket of the watchlist over the same window (entered at the next close, the rule the baselines in this channel use) | 1,743 | 13.8% | — | 1.9 | [0.6, 3.3] | — | — | 99.9% | 0.0% |
| B3 | Buy and hold the index over the same window | 1,743 | 39.5% | — | 0.0 | [0.0, 0.0] | — | — | 100.0% | 0.0% |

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
- The basket itself, measured: its annualised volatility is 20.0% against the index's 20.1%, it moves with the index at a correlation of 0.974, and 98–101 of the 101 names are present on every one of the 1,757 days the series covers. The basket is measured on 1,743 of the 1,745 trading days in the window. The series behaves like the basket it claims to be.

---

_Not investment advice. These are measured event studies, not recommendations._

---

## Catalyst Radar — evaluation: SEC filings, 5-day horizon — preview

_Train window 2004-01-01 → 2019-12-31 · report window 2020-01-01 → 2026-12-31_

Sixteen years of tuning, seven years of reporting. The report window covers the pandemic, the 2022 drawdown and the rate shock, so the number is not read off a quiet market.

**0** measurable events in the report window across **1,745** trading days. **0** measurable events in the train window. Top decile selected each day. Noise band 0.3%.

## The systems

| | System | Picks | Hit rate | Direction hit rate | Mean excess (bps) | 95% interval | 95% interval, clustered by company | IC | Coverage | Turnover |
|---|---|---|---|---|---|---|---|---|---|---|---|
| SYS-FIXED | Fixed priority score (nothing fitted) | 0 | — | — | — | — | — | — | 0.0% | — |
| B0 | Random name from the ones mentioned (average of 200 draws) | 0 | — | — | — | — | — | — | 0.0% | — |
| B1 | Equal-weight basket of every name mentioned | 0 | — | — | — | — | — | — | 0.0% | — |
| B4 | Equal-weighted basket of the watchlist over the same window (entered at the next close, the rule the baselines in this channel use) | 1,739 | 34.2% | — | 9.8 | [6.9, 12.7] | — | — | 99.7% | 0.0% |
| B3 | Buy and hold the index over the same window | 1,739 | 52.9% | — | 0.0 | [0.0, 0.0] | — | — | 100.0% | 0.0% |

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
- The basket itself, measured: its annualised volatility is 20.0% against the index's 20.1%, it moves with the index at a correlation of 0.974, and 98–101 of the 101 names are present on every one of the 1,757 days the series covers. The basket is measured on 1,739 of the 1,745 trading days in the window. The series behaves like the basket it claims to be.

---

_Not investment advice. These are measured event studies, not recommendations._

---

## Catalyst Radar — evaluation: news, 1-day horizon — every headline collected

_Train window 2026-11-01 → 2026-11-30 · report window 2026-12-01 → 2026-12-31_

November is tuned on, December is reported on. The split was frozen before the backfill existed and has not been moved since; the backfill filled November under the same collection rule the report window is measured under, and the channel is published twice — once on every headline collected and once on the backfilled ones alone.

**1,749** measurable events in the report window across **8** trading days, up to 2026-12-08. **1,897** measurable events in the train window. Top decile selected each day. Noise band 0.3%.

## The systems

| | System | Picks | Hit rate | Direction hit rate | Mean excess (bps) | 95% interval | 95% interval, clustered by company | IC | Coverage | Turnover |
|---|---|---|---|---|---|---|---|---|---|---|---|
| SYS-FIXED | Fixed priority score (nothing fitted) | 53 | 45.3% | 45.6% (1356) | -25.3 | [-102.5, 49.4] | [-119.2, 64.2] | 0.088 | 75.0% | 90.1% |
| SYS-LEARNED | Learned ranker (L2=10, fitted on the train window) | 53 | 37.7% | 36.5% (1749) | -29.7 | [-84.8, 23.0] | [-88.0, 31.5] | -0.111 | 75.0% | 86.2% |
| SYS-BOOSTED | Boosted Catalyst×Market ranker (20 trees, ATR-norm) | 53 | 34.0% | 36.4% (1749) | -58.4 | [-131.2, 13.4] | [-124.0, 13.7] | -0.150 | 75.0% | 71.0% |
| SYS-SELECTIVE | Boosted + abstention (net of 10 bps slippage) | 5 | 0.0% | 36.4% (1749) | -90.4 | [-147.6, -33.3] | [-147.6, -4.7] | -0.150 | 50.0% | 25.0% |
| B0 | Random name from the ones mentioned (average of 200 draws) | 9 | 44.6% | — | 1.1 | [-130.7, 126.6] | — | — | 87.5% | 99.2% |
| B1 | Equal-weight basket of every name mentioned | 854 | 45.3% | — | 10.0 | [-6.5, 25.5] | [-10.7, 30.3] | — | 87.5% | 10.1% |
| B2 | VADER sentiment, top decile of the day's headlines | 88 | 46.6% | 42.9% (749) | -0.6 | [-44.7, 42.6] | [-49.0, 45.8] | 0.002 | 87.5% | 89.5% |
| B4 | Equal-weighted basket of the watchlist over the same window (entered at the same day's close, the rule the baselines in this channel use) | 7 | 42.9% | — | 18.2 | [-3.0, 41.2] | — | — | 87.5% | 0.0% |
| B3 | Buy and hold the index over the same window | 6 | 16.7% | — | 0.0 | [0.0, 0.0] | — | — | 100.0% | 0.0% |

*Hit rate* is the share of picks that beat the index by more than the noise band; a move inside the band counts as a miss. *Direction hit rate* is over the events where the system made a direction call — the fixed score calls from the extractor's direction, the learned one from its fitted probability — and the figure in brackets is how many calls it made. *Excess* is against the index over the same days. *IC* is the rank correlation between the score and the realised excess return. *Coverage* is the share of trading days on which the system produced a pick. *Turnover* is how much of the basket changed from one day to the next.

## What the comparison says

- SYS-LEARNED is **behind** B0 by 30.8 bps (-29.7 vs 1.1).
- SYS-LEARNED is **behind** B1 by 39.7 bps (-29.7 vs 10.0).
- SYS-LEARNED is **behind** B2 by 29.1 bps (-29.7 vs -0.6).
- SYS-LEARNED is **behind** B3 by 29.7 bps (-29.7 vs 0.0).
- SYS-LEARNED is **behind** B4 by 47.9 bps (-29.7 vs 18.2).
- Fitting the ranker on the train window left it **behind** the unfitted fixed score by 4.3 bps.
- The 95% interval on SYS-LEARNED's excess return is [-84.8, 23.0] bps and includes zero, so the gap between the systems is not established by this window.
- The permutation test puts SYS-LEARNED's result at p = 0.546 — which is what a ranking with no edge looks like.

## The permutation test

The picks are fixed — they come from the scores, which do not depend on the returns — and the returns are shuffled across every candidate in the window and then handed back to the picks. Under the null that the ranking carries no information, the selected names are no better than any other names, and the observed result is drawn from the same distribution as every shuffle.

| System | p-value | Null mean (bps) | Draws |
|---|---|---|---|
| SYS-FIXED | 0.627 | -28.4 | 2,000 |
| SYS-LEARNED | 0.546 | -25.9 | 2,000 |
| SYS-BOOSTED | 0.205 | -26.8 | 2,000 |
| SYS-SELECTIVE | 0.429 | -26.8 | 2,000 |

## The permutation test, with the market's runs kept intact

**The picks are not independent.** The same company files again next week, and the market moves in runs, so shuffling returns across the *whole* window lets a pick be paired with a return from a completely different regime — the pandemic, the 2022 drawdown, a calm quarter. That makes the null above too wide and the p-value too small.

So the same test is run again, permuting returns *within* a trading week, which keeps a week's moves together. The null is then the honest one: the ranking did no better than picking at random inside the same weeks. It can only be harder to beat, and the block sizes are preserved exactly, so the null is computed on the same number of picks as the observation.

| System | p-value (block permutation) | Null mean (bps) | Weeks | Draws |
|---|---|---|---|---|
| SYS-FIXED | 0.646 | -31.1 | 2 | 2,000 |
| SYS-LEARNED | 0.583 | -31.1 | 2 | 2,000 |
| SYS-BOOSTED | 0.244 | -31.1 | 2 | 2,000 |
| SYS-SELECTIVE | 0.473 | -32.1 | 2 | 2,000 |

The confidence intervals above have the same problem, and the same answer: the plain bootstrap resamples picks one at a time as if they were unrelated observations. The clustered interval resamples whole **companies**, so the dependence inside a company is kept. It can only be wider, and it is in the table above as `95% interval, clustered by company`.

## How the ranker was fitted

- Regularisation strength chosen on the **train window** from 0.1, 1.0, 10.0; L2 = 10.
- The train-window objective at that setting was 52.6 bps — the gap between this and the report-window number is the size of the fitting.
- **Boosted Catalyst×Market ranker:** 20 depth-2 trees (L2=5.0, ATR-normalized target), abstention threshold +0.0588 (q=0.75) chosen on a chronological 75/25 inner split of the train window only.
- Top boosted split-gain features (train window): `spy_vol_20d` (42%), `rvol_log` (24%), `atr_pct` (21%), `ret_1d_atr` (12%), `rsi_centered` (1%).
- The report window was never used to fit anything, to choose a hyper-parameter, or to choose a system.

## Out-of-sample archetype breakdown (net of 10 bps slippage)

| Archetype | Events | Hit rate | Gross (bps) | Net (bps) | 95% interval (net) | Mean ATR | Verified? |
|---|---:|---:|---:|---:|---|---:|---|
| product · positive · unknown | 14 | 78.6% | 587.5 | 577.5 | [91.1, 1,270.4] | +2.937 | no |
| financing · neutral · uptrend | 11 | 54.5% | 105.5 | 95.5 | [10.7, 175.8] | +0.483 | no |
| earnings · unclear · downtrend | 12 | 50.0% | 71.9 | 61.9 | [-30.7, 156.1] | +0.151 | no |
| mna · positive · downtrend | 12 | 41.7% | 62.8 | 52.8 | [-9.0, 128.2] | +0.183 | no |
| other · positive · pullback | 17 | 35.3% | 48.2 | 38.2 | [-14.5, 98.3] | +0.269 | no |
| product · positive · pullback | 50 | 36.0% | 45.0 | 35.0 | [3.3, 68.2] | +0.210 | yes |
| management · negative · uptrend | 27 | 77.8% | 41.3 | 31.3 | [-30.9, 85.6] | +0.087 | no |
| product · positive · uptrend | 160 | 37.5% | 33.6 | 23.6 | [-12.5, 57.6] | +0.141 | no |
| mna · positive · uptrend | 27 | 22.2% | 33.0 | 23.0 | [-14.8, 66.7] | +0.123 | no |
| financing · neutral · downtrend | 12 | 50.0% | 28.4 | 18.4 | [-79.2, 133.6] | +0.054 | no |
| other · positive · uptrend | 42 | 31.0% | 27.7 | 17.7 | [-48.7, 87.0] | +0.113 | no |
| regulatory · negative · pullback | 13 | 30.8% | 27.6 | 17.6 | [-1.7, 38.3] | +0.120 | no |

*Verified* requires at least 20 out-of-sample events, positive net mean excess after 10 bps round-trip slippage, and a 95% bootstrap interval strictly above zero.

## Notes

- The news channel is where the language model sits. Its corpus now reaches back before its own train window, because the frozen November train window was **backfilled** per company from the feed's own history rather than collected — so the two windows were not gathered the same way. The channel is therefore measured twice: once on every headline collected, and once on the backfilled headlines alone, where both windows share one collection rule. The split was frozen before the backfill existed and has not been moved since.
- The picks are not independent — the same company files again next week and the market moves in runs — so the plain bootstrap interval and the whole-window permutation p-value are both, if anything, too confident. The clustered interval (resampling whole companies) and the block p-value (permuting within a trading week, so the market's runs stay intact) are the honest ones, and they can only be harder to beat.
- **B4 is the control for the weighting.** An equal-weighted basket of the watchlist, held over the same window, is measured the same way as every other system. B0 and B1 are both equal-weighted baskets of the names the corpus mentions, so if either of them comes out ahead of the index, the first thing to ask is whether B4 does too. If it does, the number was about the way the basket was built and not about the events, and the only number left that could be about the events is the system's own margin over B0. B4 enters the market on the same rule the baselines in its channel use, so the two describe the same window.
- **What B4 is, and what it is not.** It is the watchlist's own return: an equal-weighted, daily-rebalanced basket of the names this project tracks, built from the project's own price history and measured against SPY over the same window. It is **not** a claim about equal-weight investing. The watchlist is today's membership, so a basket built from it carries the survivorship of that membership; it is the S&P 100, not the S&P 500; and it is measured against a cap-weighted index, so part of any gap is the difference between two indices rather than between two weightings. What B4 answers is one question about this project's own numbers: how much of what the baselines and the system report is simply the watchlist.
- The basket itself, measured: its annualised volatility is 23.2% against the index's 27.6%, it moves with the index at a correlation of 0.976, and 101–101 of the 101 names are present on every one of the 20 days the series covers. The basket is measured on 7 of the 8 trading days in the window. The series behaves like the basket it claims to be.

---

_Not investment advice. These are measured event studies, not recommendations._

---

## Catalyst Radar — evaluation: news, 1-day horizon — one collection rule (backfilled headlines only)

_Train window 2026-11-01 → 2026-11-30 · report window 2026-12-01 → 2026-12-31_

November is tuned on, December is reported on. The split was frozen before the backfill existed and has not been moved since; the backfill filled November under the same collection rule the report window is measured under, and the channel is published twice — once on every headline collected and once on the backfilled ones alone.

**723** measurable events in the report window across **8** trading days, up to 2026-12-08. **1,864** measurable events in the train window. Top decile selected each day. Noise band 0.3%.

## The systems

| | System | Picks | Hit rate | Direction hit rate | Mean excess (bps) | 95% interval | 95% interval, clustered by company | IC | Coverage | Turnover |
|---|---|---|---|---|---|---|---|---|---|---|---|
| SYS-FIXED | Fixed priority score (nothing fitted) | 35 | 51.4% | 53.5% (553) | -5.6 | [-129.5, 96.5] | [-146.3, 114.6] | 0.142 | 75.0% | 97.4% |
| SYS-LEARNED | Learned ranker (L2=10, fitted on the train window) | 35 | 42.9% | 43.8% (723) | -38.8 | [-112.0, 29.0] | [-102.5, 25.3] | -0.071 | 75.0% | 87.6% |
| SYS-BOOSTED | Boosted Catalyst×Market ranker (20 trees, ATR-norm) | 35 | 28.6% | 39.1% (723) | -108.2 | [-207.2, -7.3] | [-213.5, -7.8] | -0.075 | 75.0% | 87.4% |
| SYS-SELECTIVE | Boosted + abstention (net of 10 bps slippage) | 5 | 0.0% | 39.1% (723) | -90.4 | [-147.6, -33.3] | [-147.6, -4.7] | -0.075 | 50.0% | 25.0% |
| B0 | Random name from the ones mentioned (average of 200 draws) | 9 | 44.6% | — | 1.1 | [-130.7, 126.6] | — | — | 87.5% | 99.2% |
| B1 | Equal-weight basket of every name mentioned | 854 | 45.3% | — | 10.0 | [-6.5, 25.5] | [-10.7, 30.3] | — | 87.5% | 10.1% |
| B2 | VADER sentiment, top decile of the day's headlines | 88 | 46.6% | 42.9% (749) | -0.6 | [-44.7, 42.6] | [-49.0, 45.8] | 0.002 | 87.5% | 89.5% |
| B4 | Equal-weighted basket of the watchlist over the same window (entered at the same day's close, the rule the baselines in this channel use) | 7 | 42.9% | — | 18.2 | [-3.0, 41.2] | — | — | 87.5% | 0.0% |
| B3 | Buy and hold the index over the same window | 6 | 16.7% | — | 0.0 | [0.0, 0.0] | — | — | 100.0% | 0.0% |

*Hit rate* is the share of picks that beat the index by more than the noise band; a move inside the band counts as a miss. *Direction hit rate* is over the events where the system made a direction call — the fixed score calls from the extractor's direction, the learned one from its fitted probability — and the figure in brackets is how many calls it made. *Excess* is against the index over the same days. *IC* is the rank correlation between the score and the realised excess return. *Coverage* is the share of trading days on which the system produced a pick. *Turnover* is how much of the basket changed from one day to the next.

## What the comparison says

- SYS-LEARNED is **behind** B0 by 39.9 bps (-38.8 vs 1.1).
- SYS-LEARNED is **behind** B1 by 48.8 bps (-38.8 vs 10.0).
- SYS-LEARNED is **behind** B2 by 38.2 bps (-38.8 vs -0.6).
- SYS-LEARNED is **behind** B3 by 38.8 bps (-38.8 vs 0.0).
- SYS-LEARNED is **behind** B4 by 57.1 bps (-38.8 vs 18.2).
- Fitting the ranker on the train window left it **behind** the unfitted fixed score by 33.2 bps.
- The 95% interval on SYS-LEARNED's excess return is [-112.0, 29.0] bps and includes zero, so the gap between the systems is not established by this window.
- The permutation test puts SYS-LEARNED's result at p = 0.373 — which is what a ranking with no edge looks like.

## The permutation test

The picks are fixed — they come from the scores, which do not depend on the returns — and the returns are shuffled across every candidate in the window and then handed back to the picks. Under the null that the ranking carries no information, the selected names are no better than any other names, and the observed result is drawn from the same distribution as every shuffle.

| System | p-value | Null mean (bps) | Draws |
|---|---|---|---|
| SYS-FIXED | 0.901 | -5.0 | 2,000 |
| SYS-LEARNED | 0.373 | -5.3 | 2,000 |
| SYS-BOOSTED | 0.013 | -4.4 | 2,000 |
| SYS-SELECTIVE | 0.458 | -4.2 | 2,000 |

## The permutation test, with the market's runs kept intact

**The picks are not independent.** The same company files again next week, and the market moves in runs, so shuffling returns across the *whole* window lets a pick be paired with a return from a completely different regime — the pandemic, the 2022 drawdown, a calm quarter. That makes the null above too wide and the p-value too small.

So the same test is run again, permuting returns *within* a trading week, which keeps a week's moves together. The null is then the honest one: the ranking did no better than picking at random inside the same weeks. It can only be harder to beat, and the block sizes are preserved exactly, so the null is computed on the same number of picks as the observation.

| System | p-value (block permutation) | Null mean (bps) | Weeks | Draws |
|---|---|---|---|---|
| SYS-FIXED | 0.887 | -4.2 | 2 | 2,000 |
| SYS-LEARNED | 0.361 | -4.2 | 2 | 2,000 |
| SYS-BOOSTED | 0.011 | -4.2 | 2 | 2,000 |
| SYS-SELECTIVE | 0.454 | -0.2 | 2 | 2,000 |

The confidence intervals above have the same problem, and the same answer: the plain bootstrap resamples picks one at a time as if they were unrelated observations. The clustered interval resamples whole **companies**, so the dependence inside a company is kept. It can only be wider, and it is in the table above as `95% interval, clustered by company`.

## How the ranker was fitted

- Regularisation strength chosen on the **train window** from 0.1, 1.0, 10.0; L2 = 10.
- The train-window objective at that setting was 50.9 bps — the gap between this and the report-window number is the size of the fitting.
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
- The basket itself, measured: its annualised volatility is 23.2% against the index's 27.6%, it moves with the index at a correlation of 0.976, and 101–101 of the 101 names are present on every one of the 20 days the series covers. The basket is measured on 7 of the 8 trading days in the window. The series behaves like the basket it claims to be.

---

_Not investment advice. These are measured event studies, not recommendations._

---

## Catalyst Radar — evaluation: news, 5-day horizon — preview — every headline collected

_Train window 2026-11-01 → 2026-11-30 · report window 2026-12-01 → 2026-12-31_

November is tuned on, December is reported on. The split was frozen before the backfill existed and has not been moved since; the backfill filled November under the same collection rule the report window is measured under, and the channel is published twice — once on every headline collected and once on the backfilled ones alone.

**331** measurable events in the report window across **8** trading days, up to 2026-12-02. **1,897** measurable events in the train window. Top decile selected each day. Noise band 0.3%.

## The systems

| | System | Picks | Hit rate | Direction hit rate | Mean excess (bps) | 95% interval | 95% interval, clustered by company | IC | Coverage | Turnover |
|---|---|---|---|---|---|---|---|---|---|---|---|
| SYS-FIXED | Fixed priority score (nothing fitted) | 12 | 66.7% | 60.6% (259) | 225.1 | [-153.1, 616.1] | [-153.1, 616.1] | 0.231 | 25.0% | 100.0% |
| SYS-LEARNED | Learned ranker (L2=10, fitted on the train window) | 12 | 75.0% | 59.2% (331) | 31.4 | [-285.0, 255.6] | [-305.8, 250.2] | 0.081 | 25.0% | 80.0% |
| SYS-BOOSTED | Boosted Catalyst×Market ranker (60 trees, ATR-norm) | 12 | 83.3% | 60.1% (331) | 199.3 | [100.2, 299.8] | [96.7, 322.8] | 0.299 | 25.0% | 50.0% |
| SYS-SELECTIVE | Boosted + abstention (net of 10 bps slippage) | 12 | 66.7% | 60.1% (331) | 189.3 | [90.2, 289.8] | [86.7, 312.8] | 0.299 | 25.0% | 50.0% |
| B0 | Random name from the ones mentioned (average of 200 draws) | 3 | 55.8% | — | 72.9 | [-345.0, 484.8] | — | — | 37.5% | 98.5% |
| B1 | Equal-weight basket of every name mentioned | 286 | 57.3% | — | 79.5 | [22.7, 140.0] | [-14.9, 170.0] | — | 37.5% | 9.9% |
| B2 | VADER sentiment, top decile of the day's headlines | 30 | 63.3% | 55.0% (251) | 105.0 | [-87.7, 316.9] | [-118.6, 328.9] | 0.025 | 37.5% | 94.7% |
| B4 | Equal-weighted basket of the watchlist over the same window (entered at the same day's close, the rule the baselines in this channel use) | 3 | 100.0% | — | 82.2 | [59.1, 114.5] | — | — | 37.5% | 0.0% |
| B3 | Buy and hold the index over the same window | 2 | 0.0% | — | 0.0 | [0.0, 0.0] | — | — | 100.0% | 0.0% |

*Hit rate* is the share of picks that beat the index by more than the noise band; a move inside the band counts as a miss. *Direction hit rate* is over the events where the system made a direction call — the fixed score calls from the extractor's direction, the learned one from its fitted probability — and the figure in brackets is how many calls it made. *Excess* is against the index over the same days. *IC* is the rank correlation between the score and the realised excess return. *Coverage* is the share of trading days on which the system produced a pick. *Turnover* is how much of the basket changed from one day to the next.

## What the comparison says

- SYS-LEARNED is **behind** B0 by 41.5 bps (31.4 vs 72.9).
- SYS-LEARNED is **behind** B1 by 48.0 bps (31.4 vs 79.5).
- SYS-LEARNED is **behind** B2 by 73.6 bps (31.4 vs 105.0).
- SYS-LEARNED is **ahead of** B3 by 31.4 bps (31.4 vs 0.0).
- SYS-LEARNED is **behind** B4 by 50.8 bps (31.4 vs 82.2).
- Fitting the ranker on the train window left it **behind** the unfitted fixed score by 193.6 bps.
- The 95% interval on SYS-LEARNED's excess return is [-285.0, 255.6] bps and includes zero, so the gap between the systems is not established by this window.
- The permutation test puts SYS-LEARNED's result at p = 0.866 — which is what a ranking with no edge looks like.
- **SYS-LEARNED made 12 picks in this window.** A comparison at that size is not a measurement — it is a placeholder until the corpus grows, and no conclusion should be drawn from it either way.

## The permutation test

The picks are fixed — they come from the scores, which do not depend on the returns — and the returns are shuffled across every candidate in the window and then handed back to the picks. Under the null that the ranking carries no information, the selected names are no better than any other names, and the observed result is drawn from the same distribution as every shuffle.

| System | p-value | Null mean (bps) | Draws |
|---|---|---|---|
| SYS-FIXED | 0.249 | -73.8 | 2,000 |
| SYS-LEARNED | 0.866 | -61.5 | 2,000 |
| SYS-BOOSTED | 0.289 | -65.1 | 2,000 |
| SYS-SELECTIVE | 0.289 | -65.1 | 2,000 |

## The permutation test, with the market's runs kept intact

**The picks are not independent.** The same company files again next week, and the market moves in runs, so shuffling returns across the *whole* window lets a pick be paired with a return from a completely different regime — the pandemic, the 2022 drawdown, a calm quarter. That makes the null above too wide and the p-value too small.

So the same test is run again, permuting returns *within* a trading week, which keeps a week's moves together. The null is then the honest one: the ranking did no better than picking at random inside the same weeks. It can only be harder to beat, and the block sizes are preserved exactly, so the null is computed on the same number of picks as the observation.

| System | p-value (block permutation) | Null mean (bps) | Weeks | Draws |
|---|---|---|---|---|
| SYS-FIXED | 0.238 | -69.1 | 1 | 2,000 |
| SYS-LEARNED | 0.874 | -69.1 | 1 | 2,000 |
| SYS-BOOSTED | 0.295 | -69.1 | 1 | 2,000 |
| SYS-SELECTIVE | 0.295 | -69.1 | 1 | 2,000 |

The confidence intervals above have the same problem, and the same answer: the plain bootstrap resamples picks one at a time as if they were unrelated observations. The clustered interval resamples whole **companies**, so the dependence inside a company is kept. It can only be wider, and it is in the table above as `95% interval, clustered by company`.

## How the ranker was fitted

- Regularisation strength chosen on the **train window** from 0.1, 1.0, 10.0; L2 = 10.
- The train-window objective at that setting was 149.4 bps — the gap between this and the report-window number is the size of the fitting.
- **Boosted Catalyst×Market ranker:** 60 depth-2 trees (L2=5.0, ATR-normalized target), abstention threshold +0.2689 (q=0.75) chosen on a chronological 75/25 inner split of the train window only.
- Top boosted split-gain features (train window): `rs_5d_vs_spy` (23%), `rsi_centered` (20%), `atr_pct` (19%), `rvol_log` (15%), `spy_vol_20d` (12%).
- The report window was never used to fit anything, to choose a hyper-parameter, or to choose a system.

## Out-of-sample archetype breakdown (net of 10 bps slippage)

| Archetype | Events | Hit rate | Gross (bps) | Net (bps) | 95% interval (net) | Mean ATR | Verified? |
|---|---:|---:|---:|---:|---|---:|---|
| product · positive · pullback | 16 | 81.2% | 298.3 | 288.3 | [199.0, 369.3] | +1.357 | no |
| management · negative · pullback | 13 | 100.0% | 113.4 | 103.4 | [103.4, 103.4] | +0.801 | no |
| product · positive · uptrend | 32 | 62.5% | 60.0 | 50.0 | [-92.1, 167.3] | +0.321 | no |
| product · positive · rebound | 21 | 38.1% | 29.9 | 19.9 | [-260.1, 372.7] | +0.064 | no |
| product · positive · downtrend | 21 | 33.3% | -265.6 | -275.6 | [-507.1, -55.1] | -0.251 | no |
| regulatory · negative · downtrend | 23 | 0.0% | -1,132.2 | -1,142.2 | [-1,283.7, -980.8] | -1.246 | no |

*Verified* requires at least 20 out-of-sample events, positive net mean excess after 10 bps round-trip slippage, and a 95% bootstrap interval strictly above zero.

## Notes

- The news channel is where the language model sits. Its corpus now reaches back before its own train window, because the frozen November train window was **backfilled** per company from the feed's own history rather than collected — so the two windows were not gathered the same way. The channel is therefore measured twice: once on every headline collected, and once on the backfilled headlines alone, where both windows share one collection rule. The split was frozen before the backfill existed and has not been moved since.
- The picks are not independent — the same company files again next week and the market moves in runs — so the plain bootstrap interval and the whole-window permutation p-value are both, if anything, too confident. The clustered interval (resampling whole companies) and the block p-value (permuting within a trading week, so the market's runs stay intact) are the honest ones, and they can only be harder to beat.
- **B4 is the control for the weighting.** An equal-weighted basket of the watchlist, held over the same window, is measured the same way as every other system. B0 and B1 are both equal-weighted baskets of the names the corpus mentions, so if either of them comes out ahead of the index, the first thing to ask is whether B4 does too. If it does, the number was about the way the basket was built and not about the events, and the only number left that could be about the events is the system's own margin over B0. B4 enters the market on the same rule the baselines in its channel use, so the two describe the same window.
- **What B4 is, and what it is not.** It is the watchlist's own return: an equal-weighted, daily-rebalanced basket of the names this project tracks, built from the project's own price history and measured against SPY over the same window. It is **not** a claim about equal-weight investing. The watchlist is today's membership, so a basket built from it carries the survivorship of that membership; it is the S&P 100, not the S&P 500; and it is measured against a cap-weighted index, so part of any gap is the difference between two indices rather than between two weightings. What B4 answers is one question about this project's own numbers: how much of what the baselines and the system report is simply the watchlist.
- The basket itself, measured: its annualised volatility is 23.2% against the index's 27.6%, it moves with the index at a correlation of 0.976, and 101–101 of the 101 names are present on every one of the 20 days the series covers. The basket is measured on 3 of the 8 trading days in the window. The series behaves like the basket it claims to be.

---

_Not investment advice. These are measured event studies, not recommendations._

---

## Catalyst Radar — evaluation: news, 5-day horizon — preview — one collection rule (backfilled headlines only)

_Train window 2026-11-01 → 2026-11-30 · report window 2026-12-01 → 2026-12-31_

November is tuned on, December is reported on. The split was frozen before the backfill existed and has not been moved since; the backfill filled November under the same collection rule the report window is measured under, and the channel is published twice — once on every headline collected and once on the backfilled ones alone.

**272** measurable events in the report window across **8** trading days, up to 2026-12-02. **1,864** measurable events in the train window. Top decile selected each day. Noise band 0.3%.

## The systems

| | System | Picks | Hit rate | Direction hit rate | Mean excess (bps) | 95% interval | 95% interval, clustered by company | IC | Coverage | Turnover |
|---|---|---|---|---|---|---|---|---|---|---|---|
| SYS-FIXED | Fixed priority score (nothing fitted) | 12 | 75.0% | 58.5% (217) | 265.6 | [-108.3, 639.4] | [-108.3, 639.4] | 0.180 | 25.0% | 100.0% |
| SYS-LEARNED | Learned ranker (L2=0.1, fitted on the train window) | 12 | 75.0% | 56.2% (272) | 127.7 | [-5.2, 255.9] | [-6.3, 250.7] | 0.032 | 25.0% | 80.0% |
| SYS-BOOSTED | Boosted Catalyst×Market ranker (40 trees, ATR-norm) | 12 | 83.3% | 65.1% (272) | 168.4 | [18.6, 297.3] | [2.2, 317.5] | 0.147 | 25.0% | 50.0% |
| SYS-SELECTIVE | Boosted + abstention (net of 10 bps slippage) | 12 | 66.7% | 65.1% (272) | 158.4 | [8.6, 287.3] | [-7.8, 307.5] | 0.147 | 25.0% | 50.0% |
| B0 | Random name from the ones mentioned (average of 200 draws) | 3 | 55.8% | — | 72.9 | [-345.0, 484.8] | — | — | 37.5% | 98.5% |
| B1 | Equal-weight basket of every name mentioned | 286 | 57.3% | — | 79.5 | [22.7, 140.0] | [-14.9, 170.0] | — | 37.5% | 9.9% |
| B2 | VADER sentiment, top decile of the day's headlines | 30 | 63.3% | 55.0% (251) | 105.0 | [-87.7, 316.9] | [-118.6, 328.9] | 0.025 | 37.5% | 94.7% |
| B4 | Equal-weighted basket of the watchlist over the same window (entered at the same day's close, the rule the baselines in this channel use) | 3 | 100.0% | — | 82.2 | [59.1, 114.5] | — | — | 37.5% | 0.0% |
| B3 | Buy and hold the index over the same window | 2 | 0.0% | — | 0.0 | [0.0, 0.0] | — | — | 100.0% | 0.0% |

*Hit rate* is the share of picks that beat the index by more than the noise band; a move inside the band counts as a miss. *Direction hit rate* is over the events where the system made a direction call — the fixed score calls from the extractor's direction, the learned one from its fitted probability — and the figure in brackets is how many calls it made. *Excess* is against the index over the same days. *IC* is the rank correlation between the score and the realised excess return. *Coverage* is the share of trading days on which the system produced a pick. *Turnover* is how much of the basket changed from one day to the next.

## What the comparison says

- SYS-LEARNED is **ahead of** B0 by 54.8 bps (127.7 vs 72.9).
- SYS-LEARNED is **ahead of** B1 by 48.2 bps (127.7 vs 79.5).
- SYS-LEARNED is **ahead of** B2 by 22.7 bps (127.7 vs 105.0).
- SYS-LEARNED is **ahead of** B3 by 127.7 bps (127.7 vs 0.0).
- SYS-LEARNED is **ahead of** B4 by 45.5 bps (127.7 vs 82.2).
- Fitting the ranker on the train window left it **behind** the unfitted fixed score by 137.8 bps.
- The 95% interval on SYS-LEARNED's excess return is [-5.2, 255.9] bps and includes zero, so the gap between the systems is not established by this window.
- The permutation test puts SYS-LEARNED's result at p = 0.428 — which is what a ranking with no edge looks like.
- **SYS-LEARNED made 12 picks in this window.** A comparison at that size is not a measurement — it is a placeholder until the corpus grows, and no conclusion should be drawn from it either way.

## The permutation test

The picks are fixed — they come from the scores, which do not depend on the returns — and the returns are shuffled across every candidate in the window and then handed back to the picks. Under the null that the ranking carries no information, the selected names are no better than any other names, and the observed result is drawn from the same distribution as every shuffle.

| System | p-value | Null mean (bps) | Draws |
|---|---|---|---|
| SYS-FIXED | 0.095 | 69.1 | 2,000 |
| SYS-LEARNED | 0.428 | 68.8 | 2,000 |
| SYS-BOOSTED | 0.311 | 70.9 | 2,000 |
| SYS-SELECTIVE | 0.311 | 70.9 | 2,000 |

## The permutation test, with the market's runs kept intact

**The picks are not independent.** The same company files again next week, and the market moves in runs, so shuffling returns across the *whole* window lets a pick be paired with a return from a completely different regime — the pandemic, the 2022 drawdown, a calm quarter. That makes the null above too wide and the p-value too small.

So the same test is run again, permuting returns *within* a trading week, which keeps a week's moves together. The null is then the honest one: the ranking did no better than picking at random inside the same weeks. It can only be harder to beat, and the block sizes are preserved exactly, so the null is computed on the same number of picks as the observation.

| System | p-value (block permutation) | Null mean (bps) | Weeks | Draws |
|---|---|---|---|---|
| SYS-FIXED | 0.109 | 68.8 | 1 | 2,000 |
| SYS-LEARNED | 0.438 | 68.8 | 1 | 2,000 |
| SYS-BOOSTED | 0.304 | 68.8 | 1 | 2,000 |
| SYS-SELECTIVE | 0.304 | 68.8 | 1 | 2,000 |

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
| product · positive · pullback | 16 | 81.2% | 298.3 | 288.3 | [199.0, 369.3] | +1.357 | no |
| management · negative · pullback | 13 | 100.0% | 113.4 | 103.4 | [103.4, 103.4] | +0.801 | no |
| product · positive · uptrend | 21 | 61.9% | 63.2 | 53.2 | [-167.7, 229.9] | +0.418 | no |
| product · positive · rebound | 18 | 38.9% | -40.8 | -50.8 | [-299.2, 255.9] | -0.092 | no |
| product · positive · downtrend | 19 | 36.8% | -235.9 | -245.9 | [-506.8, -6.3] | -0.140 | no |

*Verified* requires at least 20 out-of-sample events, positive net mean excess after 10 bps round-trip slippage, and a 95% bootstrap interval strictly above zero.

## Notes

- The news channel is where the language model sits. Its corpus now reaches back before its own train window, because the frozen November train window was **backfilled** per company from the feed's own history rather than collected — so the two windows were not gathered the same way. The channel is therefore measured twice: once on every headline collected, and once on the backfilled headlines alone, where both windows share one collection rule. The split was frozen before the backfill existed and has not been moved since.
- The picks are not independent — the same company files again next week and the market moves in runs — so the plain bootstrap interval and the whole-window permutation p-value are both, if anything, too confident. The clustered interval (resampling whole companies) and the block p-value (permuting within a trading week, so the market's runs stay intact) are the honest ones, and they can only be harder to beat.
- **B4 is the control for the weighting.** An equal-weighted basket of the watchlist, held over the same window, is measured the same way as every other system. B0 and B1 are both equal-weighted baskets of the names the corpus mentions, so if either of them comes out ahead of the index, the first thing to ask is whether B4 does too. If it does, the number was about the way the basket was built and not about the events, and the only number left that could be about the events is the system's own margin over B0. B4 enters the market on the same rule the baselines in its channel use, so the two describe the same window.
- **What B4 is, and what it is not.** It is the watchlist's own return: an equal-weighted, daily-rebalanced basket of the names this project tracks, built from the project's own price history and measured against SPY over the same window. It is **not** a claim about equal-weight investing. The watchlist is today's membership, so a basket built from it carries the survivorship of that membership; it is the S&P 100, not the S&P 500; and it is measured against a cap-weighted index, so part of any gap is the difference between two indices rather than between two weightings. What B4 answers is one question about this project's own numbers: how much of what the baselines and the system report is simply the watchlist.
- The basket itself, measured: its annualised volatility is 23.2% against the index's 27.6%, it moves with the index at a correlation of 0.976, and 101–101 of the 101 names are present on every one of the 20 days the series covers. The basket is measured on 3 of the 8 trading days in the window. The series behaves like the basket it claims to be.

---

_Not investment advice. These are measured event studies, not recommendations._

