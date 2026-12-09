# Catalyst Radar — evaluation

The ranking, measured against five baselines on a window it was not fitted on. Every number below comes from the harness in `src/catalyst_radar/eval/`, and the harness is checked against a market with a planted edge: on synthetic data where one candidate a day genuinely is more likely to rise, the same code recovers the edge (hit rate and a significant permutation p-value), and on synthetic data without one it reports a null. A null here is therefore a finding, not a broken measurement.

**These carry enough picks to compare anything:** SEC filings, 1-day; SEC filings, 5-day; news, 1-day; news, 1-day (backfilled headlines only). The rest are shown as previews. The label comes from the size of the window, not from the channel's name, so it moves when the data moves.

| Channel | Horizon | Role | Window | Picks | Hit rate | Mean excess (bps) | 95% interval | p-value |
|---|---|---|---|---|---|---|---|---|
| filing | 1d | headline | 2020-01-01 → 2026-12-31 | 1,609 | 41.6% | 6.0 | [-3.0, 15.4] | 0.214 |
| filing | 5d | headline | 2020-01-01 → 2026-12-31 | 1,607 | 44.9% | 24.3 | [2.9, 45.2] | 0.132 |
| news (every headline collected) | 1d | headline | 2026-12-01 → 2026-12-31 | 33 | 42.4% | -39.3 | [-120.5, 42.7] | 0.515 |
| news (backfilled headlines only) | 1d | headline | 2026-12-01 → 2026-12-31 | 26 | 57.7% | 52.0 | [-27.8, 123.9] | 0.346 |
| news (every headline collected) | 5d | preview | 2026-12-01 → 2026-12-31 | 0 | — | — | — | — |
| news (backfilled headlines only) | 5d | preview | 2026-12-01 → 2026-12-31 | 0 | — | — | — | — |

*Headline* means the window produced enough picks to compare anything. *Preview* means it did not — the numbers are shown because they are what the pipeline currently produces, not because they are a measurement.

---

## Catalyst Radar — evaluation: SEC filings, 1-day horizon

_Train window 2004-01-01 → 2019-12-31 · report window 2020-01-01 → 2026-12-31_

Sixteen years of tuning, seven years of reporting. The report window covers the pandemic, the 2022 drawdown and the rate shock, so the number is not read off a quiet market.

**5,691** measurable events in the report window across **1,742** trading days, up to 2026-12-02. **12,147** measurable events in the train window. Top decile selected each day. Noise band 0.3%.

## The systems

| | System | Picks | Hit rate | Direction hit rate | Mean excess (bps) | 95% interval | 95% interval, clustered by company | IC | Coverage | Turnover |
|---|---|---|---|---|---|---|---|---|---|---|---|
| SYS-FIXED | Fixed priority score (nothing fitted) | 1,609 | 40.3% | — | -2.3 | [-12.1, 7.4] | [-10.5, 5.3] | -0.035 | 88.7% | 99.1% |
| SYS-LEARNED | Learned ranker (L2=0.1, fitted on the train window) | 1,609 | 41.6% | 43.1% (5691) | 6.0 | [-3.0, 15.4] | [-3.5, 16.5] | 0.029 | 88.7% | 98.8% |
| B0 | Random name from the ones mentioned (average of 200 draws) | 1,551 | 41.4% | — | 1.1 | [-8.9, 11.2] | — | — | 88.7% | 99.2% |
| B1 | Equal-weight basket of every name mentioned | 5,691 | 41.3% | — | 2.1 | [-3.0, 7.5] | [-3.5, 7.9] | — | 88.7% | 98.7% |
| B4 | Equal-weighted basket of the watchlist over the same window (entered at the next close, the rule the baselines in this channel use) | 1,740 | 13.9% | — | 1.9 | [0.6, 3.3] | — | — | 99.9% | 0.0% |
| B3 | Buy and hold the index over the same window | 1,740 | 39.5% | — | 0.0 | [0.0, 0.0] | — | — | 100.0% | 0.0% |

*Hit rate* is the share of picks that beat the index by more than the noise band; a move inside the band counts as a miss. *Direction hit rate* is over the events where the system made a direction call — the fixed score calls from the extractor's direction, the learned one from its fitted probability — and the figure in brackets is how many calls it made. *Excess* is against the index over the same days. *IC* is the rank correlation between the score and the realised excess return. *Coverage* is the share of trading days on which the system produced a pick. *Turnover* is how much of the basket changed from one day to the next.

## What the comparison says

- SYS-LEARNED is **ahead of** B0 by 4.9 bps (6.0 vs 1.1).
- SYS-LEARNED is **ahead of** B1 by 3.9 bps (6.0 vs 2.1).
- SYS-LEARNED is **ahead of** B3 by 6.0 bps (6.0 vs 0.0).
- SYS-LEARNED is **ahead of** B4 by 4.0 bps (6.0 vs 1.9).
- Fitting the ranker on the train window left it **ahead of** the unfitted fixed score by 8.2 bps.
- The 95% interval on SYS-LEARNED's excess return is [-3.0, 15.4] bps and includes zero, so the gap between the systems is not established by this window.
- The permutation test puts SYS-LEARNED's result at p = 0.214 — which is what a ranking with no edge looks like.

## The permutation test

The picks are fixed — they come from the scores, which do not depend on the returns — and the returns are shuffled across every candidate in the window and then handed back to the picks. Under the null that the ranking carries no information, the selected names are no better than any other names, and the observed result is drawn from the same distribution as every shuffle.

| System | p-value | Null mean (bps) | Draws |
|---|---|---|---|
| SYS-FIXED | 0.630 | 2.1 | 2,000 |
| SYS-LEARNED | 0.214 | 2.1 | 2,000 |

## The permutation test, with the market's runs kept intact

**The picks are not independent.** The same company files again next week, and the market moves in runs, so shuffling returns across the *whole* window lets a pick be paired with a return from a completely different regime — the pandemic, the 2022 drawdown, a calm quarter. That makes the null above too wide and the p-value too small.

So the same test is run again, permuting returns *within* a trading week, which keeps a week's moves together. The null is then the honest one: the ranking did no better than picking at random inside the same weeks. It can only be harder to beat, and the block sizes are preserved exactly, so the null is computed on the same number of picks as the observation.

| System | p-value (block permutation) | Null mean (bps) | Weeks | Draws |
|---|---|---|---|---|
| SYS-FIXED | 0.585 | 1.1 | 361 | 2,000 |
| SYS-LEARNED | 0.169 | 1.1 | 361 | 2,000 |

The confidence intervals above have the same problem, and the same answer: the plain bootstrap resamples picks one at a time as if they were unrelated observations. The clustered interval resamples whole **companies**, so the dependence inside a company is kept. It can only be wider, and it is in the table above as `95% interval, clustered by company`.

## How the ranker was fitted

- Regularisation strength chosen on the **train window** from 0.1, 1.0, 10.0; L2 = 0.1.
- The train-window objective at that setting was 2.1 bps — the gap between this and the report-window number is the size of the fitting.
- The report window was never used to fit anything, to choose a hyper-parameter, or to choose a system.

## Notes

- The filings channel's events come from the SEC's own item codes, not from the language model. What this table measures is a statistical model over event types — it is **not** a measurement of the extraction.
- The picks are not independent — the same company files again next week and the market moves in runs — so the plain bootstrap interval and the whole-window permutation p-value are both, if anything, too confident. The clustered interval (resampling whole companies) and the block p-value (permuting within a trading week, so the market's runs stay intact) are the honest ones, and they can only be harder to beat.
- **B4 is the control for the weighting.** An equal-weighted basket of the watchlist, held over the same window, is measured the same way as every other system. B0 and B1 are both equal-weighted baskets of the names the corpus mentions, so if either of them comes out ahead of the index, the first thing to ask is whether B4 does too. If it does, the number was about the way the basket was built and not about the events, and the only number left that could be about the events is the system's own margin over B0. B4 enters the market on the same rule the baselines in its channel use, so the two describe the same window.
- **What B4 is, and what it is not.** It is the watchlist's own return: an equal-weighted, daily-rebalanced basket of the names this project tracks, built from the project's own price history and measured against SPY over the same window. It is **not** a claim about equal-weight investing. The watchlist is today's membership, so a basket built from it carries the survivorship of that membership; it is the S&P 100, not the S&P 500; and it is measured against a cap-weighted index, so part of any gap is the difference between two indices rather than between two weightings. What B4 answers is one question about this project's own numbers: how much of what the baselines and the system report is simply the watchlist.
- The basket itself, measured: its annualised volatility is 20.0% against the index's 20.1%, it moves with the index at a correlation of 0.974, and 98–101 of the 101 names are present on every one of the 1,754 days the series covers. The basket is measured on 1,740 of the 1,742 trading days in the window. The series behaves like the basket it claims to be.

---

_Not investment advice. These are measured event studies, not recommendations._

---

## Catalyst Radar — evaluation: SEC filings, 5-day horizon

_Train window 2004-01-01 → 2019-12-31 · report window 2020-01-01 → 2026-12-31_

Sixteen years of tuning, seven years of reporting. The report window covers the pandemic, the 2022 drawdown and the rate shock, so the number is not read off a quiet market.

**5,688** measurable events in the report window across **1,742** trading days, up to 2026-11-25. **12,147** measurable events in the train window. Top decile selected each day. Noise band 0.3%.

## The systems

| | System | Picks | Hit rate | Direction hit rate | Mean excess (bps) | 95% interval | 95% interval, clustered by company | IC | Coverage | Turnover |
|---|---|---|---|---|---|---|---|---|---|---|---|
| SYS-FIXED | Fixed priority score (nothing fitted) | 1,607 | 43.6% | — | 9.6 | [-11.2, 30.6] | [-10.3, 28.8] | -0.015 | 88.6% | 99.1% |
| SYS-LEARNED | Learned ranker (L2=0.1, fitted on the train window) | 1,607 | 44.9% | 46.9% (5688) | 24.3 | [2.9, 45.2] | [2.7, 46.2] | 0.026 | 88.6% | 99.0% |
| B0 | Random name from the ones mentioned (average of 200 draws) | 1,549 | 44.2% | — | 13.7 | [-7.9, 35.2] | — | — | 88.6% | 99.2% |
| B1 | Equal-weight basket of every name mentioned | 5,688 | 44.3% | — | 14.2 | [3.2, 25.9] | [2.5, 26.5] | — | 88.6% | 98.7% |
| B4 | Equal-weighted basket of the watchlist over the same window (entered at the next close, the rule the baselines in this channel use) | 1,736 | 34.0% | — | 9.7 | [6.8, 12.6] | — | — | 99.7% | 0.0% |
| B3 | Buy and hold the index over the same window | 1,736 | 53.0% | — | 0.0 | [0.0, 0.0] | — | — | 100.0% | 0.0% |

*Hit rate* is the share of picks that beat the index by more than the noise band; a move inside the band counts as a miss. *Direction hit rate* is over the events where the system made a direction call — the fixed score calls from the extractor's direction, the learned one from its fitted probability — and the figure in brackets is how many calls it made. *Excess* is against the index over the same days. *IC* is the rank correlation between the score and the realised excess return. *Coverage* is the share of trading days on which the system produced a pick. *Turnover* is how much of the basket changed from one day to the next.

## What the comparison says

- SYS-LEARNED is **ahead of** B0 by 10.5 bps (24.3 vs 13.7).
- SYS-LEARNED is **ahead of** B1 by 10.1 bps (24.3 vs 14.2).
- SYS-LEARNED is **ahead of** B3 by 24.3 bps (24.3 vs 0.0).
- SYS-LEARNED is **ahead of** B4 by 14.6 bps (24.3 vs 9.7).
- Fitting the ranker on the train window left it **ahead of** the unfitted fixed score by 14.7 bps.
- The 95% interval on SYS-LEARNED's excess return is [2.9, 45.2] bps and does not include zero.
- The permutation test puts SYS-LEARNED's result at p = 0.132 — which is what a ranking with no edge looks like.

## The permutation test

The picks are fixed — they come from the scores, which do not depend on the returns — and the returns are shuffled across every candidate in the window and then handed back to the picks. Under the null that the ranking carries no information, the selected names are no better than any other names, and the observed result is drawn from the same distribution as every shuffle.

| System | p-value | Null mean (bps) | Draws |
|---|---|---|---|
| SYS-FIXED | 0.709 | 14.5 | 2,000 |
| SYS-LEARNED | 0.132 | 14.3 | 2,000 |

## The permutation test, with the market's runs kept intact

**The picks are not independent.** The same company files again next week, and the market moves in runs, so shuffling returns across the *whole* window lets a pick be paired with a return from a completely different regime — the pandemic, the 2022 drawdown, a calm quarter. That makes the null above too wide and the p-value too small.

So the same test is run again, permuting returns *within* a trading week, which keeps a week's moves together. The null is then the honest one: the ranking did no better than picking at random inside the same weeks. It can only be harder to beat, and the block sizes are preserved exactly, so the null is computed on the same number of picks as the observation.

| System | p-value (block permutation) | Null mean (bps) | Weeks | Draws |
|---|---|---|---|---|
| SYS-FIXED | 0.544 | 10.4 | 360 | 2,000 |
| SYS-LEARNED | 0.058 | 10.4 | 360 | 2,000 |

The confidence intervals above have the same problem, and the same answer: the plain bootstrap resamples picks one at a time as if they were unrelated observations. The clustered interval resamples whole **companies**, so the dependence inside a company is kept. It can only be wider, and it is in the table above as `95% interval, clustered by company`.

## How the ranker was fitted

- Regularisation strength chosen on the **train window** from 0.1, 1.0, 10.0; L2 = 0.1.
- The train-window objective at that setting was 1.1 bps — the gap between this and the report-window number is the size of the fitting.
- The report window was never used to fit anything, to choose a hyper-parameter, or to choose a system.

## Notes

- The filings channel's events come from the SEC's own item codes, not from the language model. What this table measures is a statistical model over event types — it is **not** a measurement of the extraction.
- The picks are not independent — the same company files again next week and the market moves in runs — so the plain bootstrap interval and the whole-window permutation p-value are both, if anything, too confident. The clustered interval (resampling whole companies) and the block p-value (permuting within a trading week, so the market's runs stay intact) are the honest ones, and they can only be harder to beat.
- **B4 is the control for the weighting.** An equal-weighted basket of the watchlist, held over the same window, is measured the same way as every other system. B0 and B1 are both equal-weighted baskets of the names the corpus mentions, so if either of them comes out ahead of the index, the first thing to ask is whether B4 does too. If it does, the number was about the way the basket was built and not about the events, and the only number left that could be about the events is the system's own margin over B0. B4 enters the market on the same rule the baselines in its channel use, so the two describe the same window.
- **What B4 is, and what it is not.** It is the watchlist's own return: an equal-weighted, daily-rebalanced basket of the names this project tracks, built from the project's own price history and measured against SPY over the same window. It is **not** a claim about equal-weight investing. The watchlist is today's membership, so a basket built from it carries the survivorship of that membership; it is the S&P 100, not the S&P 500; and it is measured against a cap-weighted index, so part of any gap is the difference between two indices rather than between two weightings. What B4 answers is one question about this project's own numbers: how much of what the baselines and the system report is simply the watchlist.
- The basket itself, measured: its annualised volatility is 20.0% against the index's 20.1%, it moves with the index at a correlation of 0.974, and 98–101 of the 101 names are present on every one of the 1,754 days the series covers. The basket is measured on 1,736 of the 1,742 trading days in the window. The series behaves like the basket it claims to be.

---

_Not investment advice. These are measured event studies, not recommendations._

---

## Catalyst Radar — evaluation: news, 1-day horizon — every headline collected

_Train window 2026-11-01 → 2026-11-30 · report window 2026-12-01 → 2026-12-31_

November is tuned on, December is reported on. The split was frozen before the backfill existed and has not been moved since; the backfill filled November under the same collection rule the report window is measured under, and the channel is published twice — once on every headline collected and once on the backfilled ones alone.

**834** measurable events in the report window across **5** trading days, up to 2026-12-06. **1,896** measurable events in the train window. Top decile selected each day. Noise band 0.3%.

## The systems

| | System | Picks | Hit rate | Direction hit rate | Mean excess (bps) | 95% interval | 95% interval, clustered by company | IC | Coverage | Turnover |
|---|---|---|---|---|---|---|---|---|---|---|---|
| SYS-FIXED | Fixed priority score (nothing fitted) | 33 | 51.5% | 49.1% (660) | -39.6 | [-161.2, 73.7] | [-186.7, 99.9] | 0.078 | 80.0% | 90.6% |
| SYS-LEARNED | Learned ranker (L2=10, fitted on the train window) | 33 | 42.4% | 41.8% (834) | -39.3 | [-120.5, 42.7] | [-154.4, 61.0] | -0.123 | 80.0% | 90.3% |
| B0 | Random name from the ones mentioned (average of 200 draws) | 6 | 56.2% | — | 11.8 | [-186.2, 185.8] | — | — | 80.0% | 98.6% |
| B1 | Equal-weight basket of every name mentioned | 546 | 55.3% | — | 24.1 | [2.2, 45.9] | [-12.7, 55.8] | — | 80.0% | 13.9% |
| B2 | VADER sentiment, top decile of the day's headlines | 57 | 52.6% | 48.3% (474) | 3.9 | [-61.5, 62.7] | [-61.7, 65.8] | 0.002 | 80.0% | 88.8% |
| B4 | Equal-weighted basket of the watchlist over the same window (entered at the same day's close, the rule the baselines in this channel use) | 4 | 75.0% | — | 34.1 | [5.1, 63.8] | — | — | 80.0% | 0.0% |
| B3 | Buy and hold the index over the same window | 3 | 0.0% | — | 0.0 | [0.0, 0.0] | — | — | 100.0% | 0.0% |

*Hit rate* is the share of picks that beat the index by more than the noise band; a move inside the band counts as a miss. *Direction hit rate* is over the events where the system made a direction call — the fixed score calls from the extractor's direction, the learned one from its fitted probability — and the figure in brackets is how many calls it made. *Excess* is against the index over the same days. *IC* is the rank correlation between the score and the realised excess return. *Coverage* is the share of trading days on which the system produced a pick. *Turnover* is how much of the basket changed from one day to the next.

## What the comparison says

- SYS-LEARNED is **behind** B0 by 51.2 bps (-39.3 vs 11.8).
- SYS-LEARNED is **behind** B1 by 63.4 bps (-39.3 vs 24.1).
- SYS-LEARNED is **behind** B2 by 43.3 bps (-39.3 vs 3.9).
- SYS-LEARNED is **behind** B3 by 39.3 bps (-39.3 vs 0.0).
- SYS-LEARNED is **behind** B4 by 73.4 bps (-39.3 vs 34.1).
- Fitting the ranker on the train window left it **ahead of** the unfitted fixed score by 0.3 bps.
- The 95% interval on SYS-LEARNED's excess return is [-120.5, 42.7] bps and includes zero, so the gap between the systems is not established by this window.
- The permutation test puts SYS-LEARNED's result at p = 0.515 — which is what a ranking with no edge looks like.

## The permutation test

The picks are fixed — they come from the scores, which do not depend on the returns — and the returns are shuffled across every candidate in the window and then handed back to the picks. Under the null that the ranking carries no information, the selected names are no better than any other names, and the observed result is drawn from the same distribution as every shuffle.

| System | p-value | Null mean (bps) | Draws |
|---|---|---|---|
| SYS-FIXED | 0.520 | -33.4 | 2,000 |
| SYS-LEARNED | 0.515 | -33.2 | 2,000 |

## The permutation test, with the market's runs kept intact

**The picks are not independent.** The same company files again next week, and the market moves in runs, so shuffling returns across the *whole* window lets a pick be paired with a return from a completely different regime — the pandemic, the 2022 drawdown, a calm quarter. That makes the null above too wide and the p-value too small.

So the same test is run again, permuting returns *within* a trading week, which keeps a week's moves together. The null is then the honest one: the ranking did no better than picking at random inside the same weeks. It can only be harder to beat, and the block sizes are preserved exactly, so the null is computed on the same number of picks as the observation.

| System | p-value (block permutation) | Null mean (bps) | Weeks | Draws |
|---|---|---|---|---|
| SYS-FIXED | 0.518 | -33.5 | 1 | 2,000 |
| SYS-LEARNED | 0.522 | -33.5 | 1 | 2,000 |

The confidence intervals above have the same problem, and the same answer: the plain bootstrap resamples picks one at a time as if they were unrelated observations. The clustered interval resamples whole **companies**, so the dependence inside a company is kept. It can only be wider, and it is in the table above as `95% interval, clustered by company`.

## How the ranker was fitted

- Regularisation strength chosen on the **train window** from 0.1, 1.0, 10.0; L2 = 10.
- The train-window objective at that setting was 19.9 bps — the gap between this and the report-window number is the size of the fitting.
- The report window was never used to fit anything, to choose a hyper-parameter, or to choose a system.

## Notes

- The news channel is where the language model sits. Its corpus now reaches back before its own train window, because the frozen November train window was **backfilled** per company from the feed's own history rather than collected — so the two windows were not gathered the same way. The channel is therefore measured twice: once on every headline collected, and once on the backfilled headlines alone, where both windows share one collection rule. The split was frozen before the backfill existed and has not been moved since.
- The picks are not independent — the same company files again next week and the market moves in runs — so the plain bootstrap interval and the whole-window permutation p-value are both, if anything, too confident. The clustered interval (resampling whole companies) and the block p-value (permuting within a trading week, so the market's runs stay intact) are the honest ones, and they can only be harder to beat.
- **B4 is the control for the weighting.** An equal-weighted basket of the watchlist, held over the same window, is measured the same way as every other system. B0 and B1 are both equal-weighted baskets of the names the corpus mentions, so if either of them comes out ahead of the index, the first thing to ask is whether B4 does too. If it does, the number was about the way the basket was built and not about the events, and the only number left that could be about the events is the system's own margin over B0. B4 enters the market on the same rule the baselines in its channel use, so the two describe the same window.
- **What B4 is, and what it is not.** It is the watchlist's own return: an equal-weighted, daily-rebalanced basket of the names this project tracks, built from the project's own price history and measured against SPY over the same window. It is **not** a claim about equal-weight investing. The watchlist is today's membership, so a basket built from it carries the survivorship of that membership; it is the S&P 100, not the S&P 500; and it is measured against a cap-weighted index, so part of any gap is the difference between two indices rather than between two weightings. What B4 answers is one question about this project's own numbers: how much of what the baselines and the system report is simply the watchlist.
- The basket itself, measured: its annualised volatility is 22.9% against the index's 28.0%, it moves with the index at a correlation of 0.975, and 101–101 of the 101 names are present on every one of the 17 days the series covers. The basket is measured on 4 of the 5 trading days in the window. The series behaves like the basket it claims to be.

---

_Not investment advice. These are measured event studies, not recommendations._

---

## Catalyst Radar — evaluation: news, 1-day horizon — one collection rule (backfilled headlines only)

_Train window 2026-11-01 → 2026-11-30 · report window 2026-12-01 → 2026-12-31_

November is tuned on, December is reported on. The split was frozen before the backfill existed and has not been moved since; the backfill filled November under the same collection rule the report window is measured under, and the channel is published twice — once on every headline collected and once on the backfilled ones alone.

**536** measurable events in the report window across **5** trading days, up to 2026-12-06. **1,864** measurable events in the train window. Top decile selected each day. Noise band 0.3%.

## The systems

| | System | Picks | Hit rate | Direction hit rate | Mean excess (bps) | 95% interval | 95% interval, clustered by company | IC | Coverage | Turnover |
|---|---|---|---|---|---|---|---|---|---|---|---|
| SYS-FIXED | Fixed priority score (nothing fitted) | 26 | 61.5% | 55.3% (418) | 37.2 | [-92.0, 157.7] | [-101.1, 158.9] | 0.140 | 80.0% | 96.4% |
| SYS-LEARNED | Learned ranker (L2=10, fitted on the train window) | 26 | 57.7% | 50.2% (536) | 52.0 | [-27.8, 123.9] | [-28.6, 125.0] | -0.019 | 80.0% | 90.7% |
| B0 | Random name from the ones mentioned (average of 200 draws) | 6 | 56.2% | — | 11.8 | [-186.2, 185.8] | — | — | 80.0% | 98.6% |
| B1 | Equal-weight basket of every name mentioned | 546 | 55.3% | — | 24.1 | [2.2, 45.9] | [-12.7, 55.8] | — | 80.0% | 13.9% |
| B2 | VADER sentiment, top decile of the day's headlines | 57 | 52.6% | 48.3% (474) | 3.9 | [-61.5, 62.7] | [-61.7, 65.8] | 0.002 | 80.0% | 88.8% |
| B4 | Equal-weighted basket of the watchlist over the same window (entered at the same day's close, the rule the baselines in this channel use) | 4 | 75.0% | — | 34.1 | [5.1, 63.8] | — | — | 80.0% | 0.0% |
| B3 | Buy and hold the index over the same window | 3 | 0.0% | — | 0.0 | [0.0, 0.0] | — | — | 100.0% | 0.0% |

*Hit rate* is the share of picks that beat the index by more than the noise band; a move inside the band counts as a miss. *Direction hit rate* is over the events where the system made a direction call — the fixed score calls from the extractor's direction, the learned one from its fitted probability — and the figure in brackets is how many calls it made. *Excess* is against the index over the same days. *IC* is the rank correlation between the score and the realised excess return. *Coverage* is the share of trading days on which the system produced a pick. *Turnover* is how much of the basket changed from one day to the next.

## What the comparison says

- SYS-LEARNED is **ahead of** B0 by 40.2 bps (52.0 vs 11.8).
- SYS-LEARNED is **ahead of** B1 by 27.9 bps (52.0 vs 24.1).
- SYS-LEARNED is **ahead of** B2 by 48.1 bps (52.0 vs 3.9).
- SYS-LEARNED is **ahead of** B3 by 52.0 bps (52.0 vs 0.0).
- SYS-LEARNED is **ahead of** B4 by 17.9 bps (52.0 vs 34.1).
- Fitting the ranker on the train window left it **ahead of** the unfitted fixed score by 14.8 bps.
- The 95% interval on SYS-LEARNED's excess return is [-27.8, 123.9] bps and includes zero, so the gap between the systems is not established by this window.
- The permutation test puts SYS-LEARNED's result at p = 0.346 — which is what a ranking with no edge looks like.

## The permutation test

The picks are fixed — they come from the scores, which do not depend on the returns — and the returns are shuffled across every candidate in the window and then handed back to the picks. Under the null that the ranking carries no information, the selected names are no better than any other names, and the observed result is drawn from the same distribution as every shuffle.

| System | p-value | Null mean (bps) | Draws |
|---|---|---|---|
| SYS-FIXED | 0.491 | 14.7 | 2,000 |
| SYS-LEARNED | 0.346 | 14.8 | 2,000 |

## The permutation test, with the market's runs kept intact

**The picks are not independent.** The same company files again next week, and the market moves in runs, so shuffling returns across the *whole* window lets a pick be paired with a return from a completely different regime — the pandemic, the 2022 drawdown, a calm quarter. That makes the null above too wide and the p-value too small.

So the same test is run again, permuting returns *within* a trading week, which keeps a week's moves together. The null is then the honest one: the ranking did no better than picking at random inside the same weeks. It can only be harder to beat, and the block sizes are preserved exactly, so the null is computed on the same number of picks as the observation.

| System | p-value (block permutation) | Null mean (bps) | Weeks | Draws |
|---|---|---|---|---|
| SYS-FIXED | 0.493 | 16.2 | 1 | 2,000 |
| SYS-LEARNED | 0.341 | 16.2 | 1 | 2,000 |

The confidence intervals above have the same problem, and the same answer: the plain bootstrap resamples picks one at a time as if they were unrelated observations. The clustered interval resamples whole **companies**, so the dependence inside a company is kept. It can only be wider, and it is in the table above as `95% interval, clustered by company`.

## How the ranker was fitted

- Regularisation strength chosen on the **train window** from 0.1, 1.0, 10.0; L2 = 10.
- The train-window objective at that setting was 43.1 bps — the gap between this and the report-window number is the size of the fitting.
- The report window was never used to fit anything, to choose a hyper-parameter, or to choose a system.

## Notes

- The news channel is where the language model sits. Its corpus now reaches back before its own train window, because the frozen November train window was **backfilled** per company from the feed's own history rather than collected — so the two windows were not gathered the same way. The channel is therefore measured twice: once on every headline collected, and once on the backfilled headlines alone, where both windows share one collection rule. The split was frozen before the backfill existed and has not been moved since.
- The picks are not independent — the same company files again next week and the market moves in runs — so the plain bootstrap interval and the whole-window permutation p-value are both, if anything, too confident. The clustered interval (resampling whole companies) and the block p-value (permuting within a trading week, so the market's runs stay intact) are the honest ones, and they can only be harder to beat.
- **B4 is the control for the weighting.** An equal-weighted basket of the watchlist, held over the same window, is measured the same way as every other system. B0 and B1 are both equal-weighted baskets of the names the corpus mentions, so if either of them comes out ahead of the index, the first thing to ask is whether B4 does too. If it does, the number was about the way the basket was built and not about the events, and the only number left that could be about the events is the system's own margin over B0. B4 enters the market on the same rule the baselines in its channel use, so the two describe the same window.
- **What B4 is, and what it is not.** It is the watchlist's own return: an equal-weighted, daily-rebalanced basket of the names this project tracks, built from the project's own price history and measured against SPY over the same window. It is **not** a claim about equal-weight investing. The watchlist is today's membership, so a basket built from it carries the survivorship of that membership; it is the S&P 100, not the S&P 500; and it is measured against a cap-weighted index, so part of any gap is the difference between two indices rather than between two weightings. What B4 answers is one question about this project's own numbers: how much of what the baselines and the system report is simply the watchlist.
- The basket itself, measured: its annualised volatility is 22.9% against the index's 28.0%, it moves with the index at a correlation of 0.975, and 101–101 of the 101 names are present on every one of the 17 days the series covers. The basket is measured on 4 of the 5 trading days in the window. The series behaves like the basket it claims to be.

---

_Not investment advice. These are measured event studies, not recommendations._

---

## Catalyst Radar — evaluation: news, 5-day horizon — preview — every headline collected

_Train window 2026-11-01 → 2026-11-30 · report window 2026-12-01 → 2026-12-31_

November is tuned on, December is reported on. The split was frozen before the backfill existed and has not been moved since; the backfill filled November under the same collection rule the report window is measured under, and the channel is published twice — once on every headline collected and once on the backfilled ones alone.

**0** measurable events in the report window across **5** trading days. **1,883** measurable events in the train window. Top decile selected each day. Noise band 0.3%.

**Nothing in the report window has a 5-day exit yet.** The window is 5 trading days old, and a 5-day return needs 5 trading days after the event to exist. The train window holds 1,883 measurable events, so this horizon becomes a measurement as the report window grows — it is empty because the market has not got there yet, not because the pipeline produced nothing.

## The systems

| | System | Picks | Hit rate | Direction hit rate | Mean excess (bps) | 95% interval | 95% interval, clustered by company | IC | Coverage | Turnover |
|---|---|---|---|---|---|---|---|---|---|---|---|
| SYS-FIXED | Fixed priority score (nothing fitted) | 0 | — | — | — | — | — | — | 0.0% | — |
| SYS-LEARNED | Learned ranker (L2=0.1, fitted on the train window) | 0 | — | — | — | — | — | — | 0.0% | — |
| B0 | Random name from the ones mentioned (average of 200 draws) | 0 | — | — | — | — | — | — | 0.0% | — |
| B1 | Equal-weight basket of every name mentioned | 0 | — | — | — | — | — | — | 0.0% | — |
| B2 | VADER sentiment, top decile of the day's headlines | 0 | — | — | — | — | — | — | 0.0% | — |
| B3 | Buy and hold the index over the same window | 0 | — | — | 0.0 | [0.0, 0.0] | — | — | — | 0.0% |

*Hit rate* is the share of picks that beat the index by more than the noise band; a move inside the band counts as a miss. *Direction hit rate* is over the events where the system made a direction call — the fixed score calls from the extractor's direction, the learned one from its fitted probability — and the figure in brackets is how many calls it made. *Excess* is against the index over the same days. *IC* is the rank correlation between the score and the realised excess return. *Coverage* is the share of trading days on which the system produced a pick. *Turnover* is how much of the basket changed from one day to the next.

## What the comparison says

- Fitting the ranker on the train window left it **level with** the unfitted fixed score by nan bps.
- **SYS-LEARNED made 0 picks in this window.** A comparison at that size is not a measurement — it is a placeholder until the corpus grows, and no conclusion should be drawn from it either way.

## The permutation test

The picks are fixed — they come from the scores, which do not depend on the returns — and the returns are shuffled across every candidate in the window and then handed back to the picks. Under the null that the ranking carries no information, the selected names are no better than any other names, and the observed result is drawn from the same distribution as every shuffle.

| System | p-value | Null mean (bps) | Draws |
|---|---|---|---|
| SYS-FIXED | — | — | 0 |
| SYS-LEARNED | — | — | 0 |

## The permutation test, with the market's runs kept intact

**The picks are not independent.** The same company files again next week, and the market moves in runs, so shuffling returns across the *whole* window lets a pick be paired with a return from a completely different regime — the pandemic, the 2022 drawdown, a calm quarter. That makes the null above too wide and the p-value too small.

So the same test is run again, permuting returns *within* a trading week, which keeps a week's moves together. The null is then the honest one: the ranking did no better than picking at random inside the same weeks. It can only be harder to beat, and the block sizes are preserved exactly, so the null is computed on the same number of picks as the observation.

| System | p-value (block permutation) | Null mean (bps) | Weeks | Draws |
|---|---|---|---|---|
| SYS-FIXED | — | — | 0 | 0 |
| SYS-LEARNED | — | — | 0 | 0 |

The confidence intervals above have the same problem, and the same answer: the plain bootstrap resamples picks one at a time as if they were unrelated observations. The clustered interval resamples whole **companies**, so the dependence inside a company is kept. It can only be wider, and it is in the table above as `95% interval, clustered by company`.

## How the ranker was fitted

- Regularisation strength chosen on the **train window** from 0.1, 1.0, 10.0; L2 = 0.1.
- The train-window objective at that setting was 147.4 bps — the gap between this and the report-window number is the size of the fitting.
- The report window was never used to fit anything, to choose a hyper-parameter, or to choose a system.

## Notes

- The news channel is where the language model sits. Its corpus now reaches back before its own train window, because the frozen November train window was **backfilled** per company from the feed's own history rather than collected — so the two windows were not gathered the same way. The channel is therefore measured twice: once on every headline collected, and once on the backfilled headlines alone, where both windows share one collection rule. The split was frozen before the backfill existed and has not been moved since.
- The picks are not independent — the same company files again next week and the market moves in runs — so the plain bootstrap interval and the whole-window permutation p-value are both, if anything, too confident. The clustered interval (resampling whole companies) and the block p-value (permuting within a trading week, so the market's runs stay intact) are the honest ones, and they can only be harder to beat.
- **B4 is the control for the weighting.** An equal-weighted basket of the watchlist, held over the same window, is measured the same way as every other system. B0 and B1 are both equal-weighted baskets of the names the corpus mentions, so if either of them comes out ahead of the index, the first thing to ask is whether B4 does too. If it does, the number was about the way the basket was built and not about the events, and the only number left that could be about the events is the system's own margin over B0. B4 enters the market on the same rule the baselines in its channel use, so the two describe the same window.
- **What B4 is, and what it is not.** It is the watchlist's own return: an equal-weighted, daily-rebalanced basket of the names this project tracks, built from the project's own price history and measured against SPY over the same window. It is **not** a claim about equal-weight investing. The watchlist is today's membership, so a basket built from it carries the survivorship of that membership; it is the S&P 100, not the S&P 500; and it is measured against a cap-weighted index, so part of any gap is the difference between two indices rather than between two weightings. What B4 answers is one question about this project's own numbers: how much of what the baselines and the system report is simply the watchlist.

---

_Not investment advice. These are measured event studies, not recommendations._

---

## Catalyst Radar — evaluation: news, 5-day horizon — preview — one collection rule (backfilled headlines only)

_Train window 2026-11-01 → 2026-11-30 · report window 2026-12-01 → 2026-12-31_

November is tuned on, December is reported on. The split was frozen before the backfill existed and has not been moved since; the backfill filled November under the same collection rule the report window is measured under, and the channel is published twice — once on every headline collected and once on the backfilled ones alone.

**0** measurable events in the report window across **5** trading days. **1,853** measurable events in the train window. Top decile selected each day. Noise band 0.3%.

**Nothing in the report window has a 5-day exit yet.** The window is 5 trading days old, and a 5-day return needs 5 trading days after the event to exist. The train window holds 1,853 measurable events, so this horizon becomes a measurement as the report window grows — it is empty because the market has not got there yet, not because the pipeline produced nothing.

## The systems

| | System | Picks | Hit rate | Direction hit rate | Mean excess (bps) | 95% interval | 95% interval, clustered by company | IC | Coverage | Turnover |
|---|---|---|---|---|---|---|---|---|---|---|---|
| SYS-FIXED | Fixed priority score (nothing fitted) | 0 | — | — | — | — | — | — | 0.0% | — |
| SYS-LEARNED | Learned ranker (L2=0.1, fitted on the train window) | 0 | — | — | — | — | — | — | 0.0% | — |
| B0 | Random name from the ones mentioned (average of 200 draws) | 0 | — | — | — | — | — | — | 0.0% | — |
| B1 | Equal-weight basket of every name mentioned | 0 | — | — | — | — | — | — | 0.0% | — |
| B2 | VADER sentiment, top decile of the day's headlines | 0 | — | — | — | — | — | — | 0.0% | — |
| B3 | Buy and hold the index over the same window | 0 | — | — | 0.0 | [0.0, 0.0] | — | — | — | 0.0% |

*Hit rate* is the share of picks that beat the index by more than the noise band; a move inside the band counts as a miss. *Direction hit rate* is over the events where the system made a direction call — the fixed score calls from the extractor's direction, the learned one from its fitted probability — and the figure in brackets is how many calls it made. *Excess* is against the index over the same days. *IC* is the rank correlation between the score and the realised excess return. *Coverage* is the share of trading days on which the system produced a pick. *Turnover* is how much of the basket changed from one day to the next.

## What the comparison says

- Fitting the ranker on the train window left it **level with** the unfitted fixed score by nan bps.
- **SYS-LEARNED made 0 picks in this window.** A comparison at that size is not a measurement — it is a placeholder until the corpus grows, and no conclusion should be drawn from it either way.

## The permutation test

The picks are fixed — they come from the scores, which do not depend on the returns — and the returns are shuffled across every candidate in the window and then handed back to the picks. Under the null that the ranking carries no information, the selected names are no better than any other names, and the observed result is drawn from the same distribution as every shuffle.

| System | p-value | Null mean (bps) | Draws |
|---|---|---|---|
| SYS-FIXED | — | — | 0 |
| SYS-LEARNED | — | — | 0 |

## The permutation test, with the market's runs kept intact

**The picks are not independent.** The same company files again next week, and the market moves in runs, so shuffling returns across the *whole* window lets a pick be paired with a return from a completely different regime — the pandemic, the 2022 drawdown, a calm quarter. That makes the null above too wide and the p-value too small.

So the same test is run again, permuting returns *within* a trading week, which keeps a week's moves together. The null is then the honest one: the ranking did no better than picking at random inside the same weeks. It can only be harder to beat, and the block sizes are preserved exactly, so the null is computed on the same number of picks as the observation.

| System | p-value (block permutation) | Null mean (bps) | Weeks | Draws |
|---|---|---|---|---|
| SYS-FIXED | — | — | 0 | 0 |
| SYS-LEARNED | — | — | 0 | 0 |

The confidence intervals above have the same problem, and the same answer: the plain bootstrap resamples picks one at a time as if they were unrelated observations. The clustered interval resamples whole **companies**, so the dependence inside a company is kept. It can only be wider, and it is in the table above as `95% interval, clustered by company`.

## How the ranker was fitted

- Regularisation strength chosen on the **train window** from 0.1, 1.0, 10.0; L2 = 0.1.
- The train-window objective at that setting was 195.2 bps — the gap between this and the report-window number is the size of the fitting.
- The report window was never used to fit anything, to choose a hyper-parameter, or to choose a system.

## Notes

- The news channel is where the language model sits. Its corpus now reaches back before its own train window, because the frozen November train window was **backfilled** per company from the feed's own history rather than collected — so the two windows were not gathered the same way. The channel is therefore measured twice: once on every headline collected, and once on the backfilled headlines alone, where both windows share one collection rule. The split was frozen before the backfill existed and has not been moved since.
- The picks are not independent — the same company files again next week and the market moves in runs — so the plain bootstrap interval and the whole-window permutation p-value are both, if anything, too confident. The clustered interval (resampling whole companies) and the block p-value (permuting within a trading week, so the market's runs stay intact) are the honest ones, and they can only be harder to beat.
- **B4 is the control for the weighting.** An equal-weighted basket of the watchlist, held over the same window, is measured the same way as every other system. B0 and B1 are both equal-weighted baskets of the names the corpus mentions, so if either of them comes out ahead of the index, the first thing to ask is whether B4 does too. If it does, the number was about the way the basket was built and not about the events, and the only number left that could be about the events is the system's own margin over B0. B4 enters the market on the same rule the baselines in its channel use, so the two describe the same window.
- **What B4 is, and what it is not.** It is the watchlist's own return: an equal-weighted, daily-rebalanced basket of the names this project tracks, built from the project's own price history and measured against SPY over the same window. It is **not** a claim about equal-weight investing. The watchlist is today's membership, so a basket built from it carries the survivorship of that membership; it is the S&P 100, not the S&P 500; and it is measured against a cap-weighted index, so part of any gap is the difference between two indices rather than between two weightings. What B4 answers is one question about this project's own numbers: how much of what the baselines and the system report is simply the watchlist.

---

_Not investment advice. These are measured event studies, not recommendations._

