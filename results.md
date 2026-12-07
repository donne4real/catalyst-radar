# Catalyst Radar — evaluation

The ranking, measured against four baselines on a window it was not fitted on. Every number below comes from the harness in `src/catalyst_radar/eval/`, and the harness is checked against a market with a planted edge: on synthetic data where one candidate a day genuinely is more likely to rise, the same code recovers the edge (hit rate and a significant permutation p-value), and on synthetic data without one it reports a null. A null here is therefore a finding, not a broken measurement.

**The headline result is the SEC filings channel** — the one with enough history for a real train/report split. The other channel is shown as a preview: its corpus is too young to carry a measurement yet, and its window is re-cut as the corpus grows.

| Channel | Horizon | Role | Window | Picks | Hit rate | Mean excess (bps) | 95% interval | p-value |
|---|---|---|---|---|---|---|---|---|
| filing | 1d | headline | 2020-01-01 → 2026-12-31 | 1,609 | 41.6% | 6.0 | [-3.0, 15.4] | 0.214 |
| filing | 5d | headline | 2020-01-01 → 2026-12-31 | 1,607 | 44.9% | 24.3 | [2.9, 45.2] | 0.132 |
| news | 1d | preview | 2026-12-01 → 2026-12-31 | 3 | 0.0% | -213.0 | [-518.0, -36.0] | 0.177 |
| news | 5d | preview | 2026-12-01 → 2026-12-31 | 0 | — | — | — | — |

*Headline* means the window produced enough picks to compare anything. *Preview* means it did not — the numbers are shown because they are what the pipeline currently produces, not because they are a measurement.

---

## Catalyst Radar — evaluation: SEC filings, 1-day horizon

_Train window 2004-01-01 → 2019-12-31 · report window 2020-01-01 → 2026-12-31_

Sixteen years of tuning, seven years of reporting. The report window covers the pandemic, the 2022 drawdown and the rate shock, so the number is not read off a quiet market.

**5,691** measurable events in the report window across **1,741** trading days, up to 2026-12-02. **12,147** measurable events in the train window. Top decile selected each day. Noise band 0.3%.

## The systems

| | System | Picks | Hit rate | Direction hit rate | Mean excess (bps) | 95% interval | IC | Coverage | Turnover |
|---|---|---|---|---|---|---|---|---|---|
| SYS-FIXED | Fixed priority score (nothing fitted) | 1,609 | 40.3% | — | -2.3 | [-12.1, 7.4] | -0.035 | 88.8% | 99.1% |
| SYS-LEARNED | Learned ranker (L2=0.1, fitted on the train window) | 1,609 | 41.6% | 43.1% (5691) | 6.0 | [-3.0, 15.4] | 0.029 | 88.8% | 98.8% |
| B0 | Random name from the ones mentioned (average of 200 draws) | 1,551 | 41.4% | — | 1.1 | [-8.9, 11.2] | — | 88.8% | 99.2% |
| B1 | Equal-weight basket of every name mentioned | 5,691 | 41.3% | — | 2.1 | [-3.0, 7.5] | — | 88.8% | 98.7% |
| B3 | Buy and hold the index over the same window | 1,739 | 39.6% | — | 0.0 | [0.0, 0.0] | — | 100.0% | 0.0% |

*Hit rate* is the share of picks that beat the index by more than the noise band; a move inside the band counts as a miss. *Direction hit rate* is over the events where the system made a direction call — the fixed score calls from the extractor's direction, the learned one from its fitted probability — and the figure in brackets is how many calls it made. *Excess* is against the index over the same days. *IC* is the rank correlation between the score and the realised excess return. *Coverage* is the share of trading days on which the system produced a pick. *Turnover* is how much of the basket changed from one day to the next.

## What the comparison says

- SYS-LEARNED is **ahead of** B1 by 3.9 bps (6.0 vs 2.1).
- SYS-LEARNED is **ahead of** B3 by 6.0 bps (6.0 vs 0.0).
- Fitting the ranker on the train window left it **ahead of** the unfitted fixed score by 8.2 bps.
- The 95% interval on SYS-LEARNED's excess return is [-3.0, 15.4] bps and includes zero, so the gap between the systems is not established by this window.
- The permutation test puts SYS-LEARNED's result at p = 0.214 — which is what a ranking with no edge looks like.

## The permutation test

The picks are fixed — they come from the scores, which do not depend on the returns — and the returns are shuffled across every candidate in the window and then handed back to the picks. Under the null that the ranking carries no information, the selected names are no better than any other names, and the observed result is drawn from the same distribution as every shuffle.

| System | p-value | Null mean (bps) | Draws |
|---|---|---|---|
| SYS-FIXED | 0.630 | 2.1 | 2,000 |
| SYS-LEARNED | 0.214 | 2.1 | 2,000 |

## How the ranker was fitted

- Regularisation strength chosen on the **train window** from 0.1, 1.0, 10.0; L2 = 0.1.
- The train-window objective at that setting was 2.1 bps — the gap between this and the report-window number is the size of the fitting.
- The report window was never used to fit anything, to choose a hyper-parameter, or to choose a system.

## Notes

- The filings channel's events come from the SEC's own item codes, not from the language model. What this table measures is a statistical model over event types — it is **not** a measurement of the extraction.
- The picks are not independent — the same company files again next week and the market moves in runs — so the bootstrap interval and the permutation p-value are both, if anything, too confident.

---

_Not investment advice. These are measured event studies, not recommendations._

---

## Catalyst Radar — evaluation: SEC filings, 5-day horizon

_Train window 2004-01-01 → 2019-12-31 · report window 2020-01-01 → 2026-12-31_

Sixteen years of tuning, seven years of reporting. The report window covers the pandemic, the 2022 drawdown and the rate shock, so the number is not read off a quiet market.

**5,688** measurable events in the report window across **1,741** trading days, up to 2026-11-25. **12,147** measurable events in the train window. Top decile selected each day. Noise band 0.3%.

## The systems

| | System | Picks | Hit rate | Direction hit rate | Mean excess (bps) | 95% interval | IC | Coverage | Turnover |
|---|---|---|---|---|---|---|---|---|---|
| SYS-FIXED | Fixed priority score (nothing fitted) | 1,607 | 43.6% | — | 9.6 | [-11.2, 30.6] | -0.015 | 88.7% | 99.1% |
| SYS-LEARNED | Learned ranker (L2=0.1, fitted on the train window) | 1,607 | 44.9% | 46.9% (5688) | 24.3 | [2.9, 45.2] | 0.026 | 88.7% | 99.0% |
| B0 | Random name from the ones mentioned (average of 200 draws) | 1,549 | 44.2% | — | 13.7 | [-7.9, 35.2] | — | 88.7% | 99.2% |
| B1 | Equal-weight basket of every name mentioned | 5,688 | 44.3% | — | 14.2 | [3.2, 25.9] | — | 88.7% | 98.7% |
| B3 | Buy and hold the index over the same window | 1,735 | 53.0% | — | 0.0 | [0.0, 0.0] | — | 100.0% | 0.0% |

*Hit rate* is the share of picks that beat the index by more than the noise band; a move inside the band counts as a miss. *Direction hit rate* is over the events where the system made a direction call — the fixed score calls from the extractor's direction, the learned one from its fitted probability — and the figure in brackets is how many calls it made. *Excess* is against the index over the same days. *IC* is the rank correlation between the score and the realised excess return. *Coverage* is the share of trading days on which the system produced a pick. *Turnover* is how much of the basket changed from one day to the next.

## What the comparison says

- SYS-LEARNED is **ahead of** B1 by 10.1 bps (24.3 vs 14.2).
- SYS-LEARNED is **ahead of** B3 by 24.3 bps (24.3 vs 0.0).
- Fitting the ranker on the train window left it **ahead of** the unfitted fixed score by 14.7 bps.
- The 95% interval on SYS-LEARNED's excess return is [2.9, 45.2] bps and does not include zero.
- The permutation test puts SYS-LEARNED's result at p = 0.132 — which is what a ranking with no edge looks like.

## The permutation test

The picks are fixed — they come from the scores, which do not depend on the returns — and the returns are shuffled across every candidate in the window and then handed back to the picks. Under the null that the ranking carries no information, the selected names are no better than any other names, and the observed result is drawn from the same distribution as every shuffle.

| System | p-value | Null mean (bps) | Draws |
|---|---|---|---|
| SYS-FIXED | 0.709 | 14.5 | 2,000 |
| SYS-LEARNED | 0.132 | 14.3 | 2,000 |

## How the ranker was fitted

- Regularisation strength chosen on the **train window** from 0.1, 1.0, 10.0; L2 = 0.1.
- The train-window objective at that setting was 1.1 bps — the gap between this and the report-window number is the size of the fitting.
- The report window was never used to fit anything, to choose a hyper-parameter, or to choose a system.

## Notes

- The filings channel's events come from the SEC's own item codes, not from the language model. What this table measures is a statistical model over event types — it is **not** a measurement of the extraction.
- The picks are not independent — the same company files again next week and the market moves in runs — so the bootstrap interval and the permutation p-value are both, if anything, too confident.

---

_Not investment advice. These are measured event studies, not recommendations._

---

## Catalyst Radar — evaluation: news, 1-day horizon — preview

_Train window 2026-11-01 → 2026-11-30 · report window 2026-12-01 → 2026-12-31_

November is tuned on, December is reported on. Six weeks of corpus is the most a month boundary can honestly carry; the window is frozen and re-cut as the corpus grows.

**87** measurable events in the report window across **4** trading days, up to 2026-12-03. **32** measurable events in the train window. Top decile selected each day. Noise band 0.3%.

## The systems

| | System | Picks | Hit rate | Direction hit rate | Mean excess (bps) | 95% interval | IC | Coverage | Turnover |
|---|---|---|---|---|---|---|---|---|---|
| SYS-FIXED | Fixed priority score (nothing fitted) | 3 | 0.0% | 40.0% (70) | -213.0 | [-518.0, -36.0] | 0.106 | 75.0% | 50.0% |
| B0 | Random name from the ones mentioned (average of 200 draws) | 3 | 46.5% | — | 59.1 | [-198.5, 326.0] | — | 75.0% | 94.8% |
| B1 | Equal-weight basket of every name mentioned | 39 | 48.7% | — | 76.8 | [-24.9, 181.4] | — | 75.0% | 47.5% |
| B2 | VADER sentiment, top decile of the day's headlines | 5 | 60.0% | 53.3% (30) | 84.3 | [-55.1, 222.1] | 0.032 | 75.0% | 100.0% |
| B3 | Buy and hold the index over the same window | 2 | 0.0% | — | 0.0 | [0.0, 0.0] | — | 100.0% | 0.0% |

*Hit rate* is the share of picks that beat the index by more than the noise band; a move inside the band counts as a miss. *Direction hit rate* is over the events where the system made a direction call — the fixed score calls from the extractor's direction, the learned one from its fitted probability — and the figure in brackets is how many calls it made. *Excess* is against the index over the same days. *IC* is the rank correlation between the score and the realised excess return. *Coverage* is the share of trading days on which the system produced a pick. *Turnover* is how much of the basket changed from one day to the next.

## What the comparison says

- SYS-FIXED is **behind** B1 by 289.8 bps (-213.0 vs 76.8).
- SYS-FIXED is **behind** B2 by 297.3 bps (-213.0 vs 84.3).
- SYS-FIXED is **behind** B3 by 213.0 bps (-213.0 vs 0.0).
- The 95% interval on SYS-FIXED's excess return is [-518.0, -36.0] bps and does not include zero.
- The permutation test puts SYS-FIXED's result at p = 0.177 — which is what a ranking with no edge looks like.
- **SYS-FIXED made 3 picks in this window.** A comparison at that size is not a measurement — it is a placeholder until the corpus grows, and no conclusion should be drawn from it either way.

## The permutation test

The picks are fixed — they come from the scores, which do not depend on the returns — and the returns are shuffled across every candidate in the window and then handed back to the picks. Under the null that the ranking carries no information, the selected names are no better than any other names, and the observed result is drawn from the same distribution as every shuffle.

| System | p-value | Null mean (bps) | Draws |
|---|---|---|---|
| SYS-FIXED | 0.177 | -72.0 | 2,000 |

## How the ranker was fitted

Nothing was fitted: the train window does not hold enough measurable events to fit a ranker honestly. The table above therefore holds the unfitted fixed score and the baselines only.
- The report window was never used to fit anything, to choose a hyper-parameter, or to choose a system.

## Notes

- The news channel is where the language model sits. Its corpus is six weeks old, so its train window is far too small to fit anything and its report window holds too few picks to compare anything. The window is re-cut as the corpus grows.
- The picks are not independent — the same company files again next week and the market moves in runs — so the bootstrap interval and the permutation p-value are both, if anything, too confident.
- The train window holds only 32 measurable events, below the 200 needed to fit anything. Nothing was fitted, so there is no learned system in this table — only the fixed score and the baselines.

---

_Not investment advice. These are measured event studies, not recommendations._

---

## Catalyst Radar — evaluation: news, 5-day horizon — preview

_Train window 2026-11-01 → 2026-11-30 · report window 2026-12-01 → 2026-12-31_

November is tuned on, December is reported on. Six weeks of corpus is the most a month boundary can honestly carry; the window is frozen and re-cut as the corpus grows.

**0** measurable events in the report window across **4** trading days. **22** measurable events in the train window. Top decile selected each day. Noise band 0.3%.

## The systems

| | System | Picks | Hit rate | Direction hit rate | Mean excess (bps) | 95% interval | IC | Coverage | Turnover |
|---|---|---|---|---|---|---|---|---|---|
| SYS-FIXED | Fixed priority score (nothing fitted) | 0 | — | — | — | — | — | 0.0% | — |
| B0 | Random name from the ones mentioned (average of 200 draws) | 0 | — | — | — | — | — | 0.0% | — |
| B1 | Equal-weight basket of every name mentioned | 0 | — | — | — | — | — | 0.0% | — |
| B2 | VADER sentiment, top decile of the day's headlines | 0 | — | — | — | — | — | 0.0% | — |
| B3 | Buy and hold the index over the same window | 0 | — | — | 0.0 | [0.0, 0.0] | — | — | 0.0% |

*Hit rate* is the share of picks that beat the index by more than the noise band; a move inside the band counts as a miss. *Direction hit rate* is over the events where the system made a direction call — the fixed score calls from the extractor's direction, the learned one from its fitted probability — and the figure in brackets is how many calls it made. *Excess* is against the index over the same days. *IC* is the rank correlation between the score and the realised excess return. *Coverage* is the share of trading days on which the system produced a pick. *Turnover* is how much of the basket changed from one day to the next.

## What the comparison says

- **SYS-FIXED made 0 picks in this window.** A comparison at that size is not a measurement — it is a placeholder until the corpus grows, and no conclusion should be drawn from it either way.

## The permutation test

The picks are fixed — they come from the scores, which do not depend on the returns — and the returns are shuffled across every candidate in the window and then handed back to the picks. Under the null that the ranking carries no information, the selected names are no better than any other names, and the observed result is drawn from the same distribution as every shuffle.

| System | p-value | Null mean (bps) | Draws |
|---|---|---|---|
| SYS-FIXED | — | — | 0 |

## How the ranker was fitted

Nothing was fitted: the train window does not hold enough measurable events to fit a ranker honestly. The table above therefore holds the unfitted fixed score and the baselines only.
- The report window was never used to fit anything, to choose a hyper-parameter, or to choose a system.

## Notes

- The news channel is where the language model sits. Its corpus is six weeks old, so its train window is far too small to fit anything and its report window holds too few picks to compare anything. The window is re-cut as the corpus grows.
- The picks are not independent — the same company files again next week and the market moves in runs — so the bootstrap interval and the permutation p-value are both, if anything, too confident.
- The train window holds only 22 measurable events, below the 200 needed to fit anything. Nothing was fitted, so there is no learned system in this table — only the fixed score and the baselines.

---

_Not investment advice. These are measured event studies, not recommendations._

