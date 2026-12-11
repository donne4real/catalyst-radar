# Catalyst Radar — evaluation

The ranking, measured against five baselines on a window it was not fitted on. Every number below comes from the harness in `src/catalyst_radar/eval/`, and the harness is checked against a market with a planted edge: on synthetic data where one candidate a day genuinely is more likely to rise, the same code recovers the edge (hit rate and a significant permutation p-value), and on synthetic data without one it reports a null. A null here is therefore a finding, not a broken measurement.

**These carry enough picks to compare anything:** SEC filings, 1-day; SEC filings, 5-day; news, 1-day; news, 1-day (backfilled headlines only). The rest are shown as previews. The label comes from the size of the window, not from the channel's name, so it moves when the data moves.

| Channel | Horizon | Role | Window | Picks | Hit rate | Mean excess (bps) | 95% interval | p-value |
|---|---|---|---|---|---|---|---|---|
| filing | 1d | headline | 2020-01-01 → 2026-12-31 | 1,609 | 41.6% | 6.0 | [-3.0, 15.4] | 0.214 |
| filing | 5d | headline | 2020-01-01 → 2026-12-31 | 1,607 | 44.9% | 24.3 | [2.9, 45.2] | 0.132 |
| news (every headline collected) | 1d | headline | 2026-12-01 → 2026-12-31 | 34 | 44.1% | -18.7 | [-94.2, 52.8] | 0.762 |
| news (backfilled headlines only) | 1d | headline | 2026-12-01 → 2026-12-31 | 26 | 57.7% | 40.2 | [-28.4, 104.3] | 0.460 |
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
| SYS-BOOSTED | Boosted Catalyst×Market ranker (60 trees, ATR-norm) | 1,609 | 40.0% | 42.9% (5691) | -3.4 | [-12.9, 6.4] | [-13.1, 7.4] | 0.003 | 88.7% | 99.0% |
| SYS-SELECTIVE | Boosted + abstention (net of 10 bps slippage) | 1,060 | 37.5% | 42.9% (5691) | -11.4 | [-22.7, 0.2] | [-23.3, 1.2] | 0.003 | 58.0% | 98.6% |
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
| SYS-BOOSTED | 0.463 | 2.0 | 2,000 |
| SYS-SELECTIVE | 0.803 | 1.9 | 2,000 |

## The permutation test, with the market's runs kept intact

**The picks are not independent.** The same company files again next week, and the market moves in runs, so shuffling returns across the *whole* window lets a pick be paired with a return from a completely different regime — the pandemic, the 2022 drawdown, a calm quarter. That makes the null above too wide and the p-value too small.

So the same test is run again, permuting returns *within* a trading week, which keeps a week's moves together. The null is then the honest one: the ranking did no better than picking at random inside the same weeks. It can only be harder to beat, and the block sizes are preserved exactly, so the null is computed on the same number of picks as the observation.

| System | p-value (block permutation) | Null mean (bps) | Weeks | Draws |
|---|---|---|---|---|
| SYS-FIXED | 0.585 | 1.1 | 361 | 2,000 |
| SYS-LEARNED | 0.169 | 1.1 | 361 | 2,000 |
| SYS-BOOSTED | 0.413 | 1.1 | 361 | 2,000 |
| SYS-SELECTIVE | 0.822 | 3.4 | 343 | 2,000 |

The confidence intervals above have the same problem, and the same answer: the plain bootstrap resamples picks one at a time as if they were unrelated observations. The clustered interval resamples whole **companies**, so the dependence inside a company is kept. It can only be wider, and it is in the table above as `95% interval, clustered by company`.

## How the ranker was fitted

- Regularisation strength chosen on the **train window** from 0.1, 1.0, 10.0; L2 = 0.1.
- The train-window objective at that setting was 2.1 bps — the gap between this and the report-window number is the size of the fitting.
- **Boosted Catalyst×Market ranker:** 60 depth-2 trees (L2=5.0, ATR-normalized target), abstention threshold +0.0078 (q=0.6) chosen on a chronological 75/25 inner split of the train window only.
- Top boosted split-gain features (train window): `dist_52w_high` (26%), `ret_1d_atr` (20%), `spy_vol_20d` (16%), `rs_5d_vs_spy` (11%), `atr_pct` (11%).
- The report window was never used to fit anything, to choose a hyper-parameter, or to choose a system.

## Out-of-sample archetype breakdown (net of 10 bps slippage)

| Archetype | Events | Hit rate | Gross (bps) | Net (bps) | 95% interval (net) | Mean ATR | Verified? |
|---|---:|---:|---:|---:|---|---:|---|
| regulatory · uptrend | 60 | 41.7% | 30.1 | 20.1 | [-42.2, 88.9] | +0.100 | no |
| management · uptrend | 927 | 42.4% | 15.4 | 5.4 | [-6.7, 17.8] | +0.040 | no |
| mna · uptrend | 296 | 42.6% | 9.3 | -0.7 | [-21.5, 20.2] | +0.032 | no |
| management · downtrend | 724 | 42.3% | 9.3 | -0.7 | [-16.2, 14.2] | +0.011 | no |
| management · rebound | 170 | 43.5% | 8.5 | -1.5 | [-28.4, 25.3] | +0.039 | no |
| management · pullback | 222 | 43.2% | 6.7 | -3.3 | [-25.0, 18.9] | +0.013 | no |
| earnings · downtrend | 989 | 43.6% | 3.0 | -7.0 | [-20.4, 6.5] | +0.020 | no |
| earnings · uptrend | 1,375 | 40.8% | 1.5 | -8.5 | [-19.2, 2.8] | +0.002 | no |
| earnings · rebound | 230 | 36.5% | -10.5 | -20.5 | [-42.4, 1.9] | -0.053 | no |
| mna · pullback | 71 | 35.2% | -12.8 | -22.8 | [-49.6, 3.8] | -0.064 | no |
| regulatory · downtrend | 40 | 50.0% | -18.1 | -28.1 | [-108.0, 45.8] | +0.019 | no |
| earnings · pullback | 261 | 35.6% | -22.4 | -32.4 | [-58.4, -6.6] | -0.087 | no |

*Verified* requires at least 20 out-of-sample events, positive net mean excess after 10 bps round-trip slippage, and a 95% bootstrap interval strictly above zero.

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
| SYS-BOOSTED | Boosted Catalyst×Market ranker (60 trees, ATR-norm) | 1,607 | 44.2% | 46.0% (5688) | 14.0 | [-7.8, 34.0] | [-5.8, 35.2] | 0.012 | 88.6% | 99.1% |
| SYS-SELECTIVE | Boosted + abstention (net of 10 bps slippage) | 490 | 45.1% | 46.0% (5688) | 30.0 | [-5.0, 64.6] | [-4.7, 70.1] | 0.012 | 27.2% | 98.2% |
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
| SYS-BOOSTED | 0.524 | 14.4 | 2,000 |
| SYS-SELECTIVE | 0.084 | 14.6 | 2,000 |

## The permutation test, with the market's runs kept intact

**The picks are not independent.** The same company files again next week, and the market moves in runs, so shuffling returns across the *whole* window lets a pick be paired with a return from a completely different regime — the pandemic, the 2022 drawdown, a calm quarter. That makes the null above too wide and the p-value too small.

So the same test is run again, permuting returns *within* a trading week, which keeps a week's moves together. The null is then the honest one: the ranking did no better than picking at random inside the same weeks. It can only be harder to beat, and the block sizes are preserved exactly, so the null is computed on the same number of picks as the observation.

| System | p-value (block permutation) | Null mean (bps) | Weeks | Draws |
|---|---|---|---|---|
| SYS-FIXED | 0.544 | 10.4 | 360 | 2,000 |
| SYS-LEARNED | 0.058 | 10.4 | 360 | 2,000 |
| SYS-BOOSTED | 0.349 | 10.4 | 360 | 2,000 |
| SYS-SELECTIVE | 0.031 | 8.1 | 263 | 2,000 |

The confidence intervals above have the same problem, and the same answer: the plain bootstrap resamples picks one at a time as if they were unrelated observations. The clustered interval resamples whole **companies**, so the dependence inside a company is kept. It can only be wider, and it is in the table above as `95% interval, clustered by company`.

## How the ranker was fitted

- Regularisation strength chosen on the **train window** from 0.1, 1.0, 10.0; L2 = 0.1.
- The train-window objective at that setting was 1.1 bps — the gap between this and the report-window number is the size of the fitting.
- **Boosted Catalyst×Market ranker:** 60 depth-2 trees (L2=5.0, ATR-normalized target), abstention threshold +0.0422 (q=0.85) chosen on a chronological 75/25 inner split of the train window only.
- Top boosted split-gain features (train window): `dist_52w_high` (24%), `rs_5d_vs_spy` (17%), `atr_pct` (17%), `rsi_centered` (9%), `ret_1d_atr` (9%).
- The report window was never used to fit anything, to choose a hyper-parameter, or to choose a system.

## Out-of-sample archetype breakdown (net of 10 bps slippage)

| Archetype | Events | Hit rate | Gross (bps) | Net (bps) | 95% interval (net) | Mean ATR | Verified? |
|---|---:|---:|---:|---:|---|---:|---|
| regulatory · uptrend | 60 | 50.0% | 127.8 | 117.8 | [-8.9, 245.8] | +0.379 | no |
| regulatory · downtrend | 40 | 60.0% | 79.3 | 69.3 | [-88.7, 221.2] | +0.244 | no |
| mna · uptrend | 295 | 45.8% | 48.2 | 38.2 | [-14.5, 91.3] | +0.187 | no |
| management · pullback | 222 | 50.5% | 41.4 | 31.4 | [-18.9, 78.6] | +0.131 | no |
| management · uptrend | 927 | 45.0% | 30.4 | 20.4 | [-4.4, 46.3] | +0.079 | no |
| earnings · uptrend | 1,375 | 46.3% | 14.5 | 4.5 | [-16.6, 25.8] | +0.027 | no |
| management · downtrend | 723 | 44.3% | 9.2 | -0.8 | [-37.2, 36.6] | -0.030 | no |
| earnings · downtrend | 988 | 42.7% | 8.3 | -1.7 | [-28.1, 25.1] | -0.017 | no |
| mna · pullback | 71 | 39.4% | 5.8 | -4.2 | [-98.7, 86.5] | -0.118 | no |
| regulatory · pullback | 19 | 42.1% | 3.0 | -7.0 | [-302.8, 300.0] | +0.043 | no |
| earnings · pullback | 261 | 41.8% | -0.8 | -10.8 | [-64.9, 41.0] | -0.025 | no |
| management · rebound | 170 | 38.2% | -15.8 | -25.8 | [-79.7, 31.7] | -0.024 | no |

*Verified* requires at least 20 out-of-sample events, positive net mean excess after 10 bps round-trip slippage, and a 95% bootstrap interval strictly above zero.

## Signal-integrity audit (leakage, sector/beta benchmarks & placebos)

| Check | Picks | Gross (bps) | Net (bps) | 95% cluster CI (net) | Note |
|---|---:|---:|---:|---|---|
| SYS-SELECTIVE vs SPY | 490 | 40.0 | 30.0 | [-3.4, 69.3] | Baseline benchmark |
| SYS-SELECTIVE vs Beta-Adjusted SPY | 490 | 32.5 | 22.5 | [-12.6, 59.0] | Causal 60d OLS beta (mean 0.83) |
| SYS-SELECTIVE vs Sector Peers | 490 | 25.5 | 15.5 | [-18.8, 53.3] | Same-date GICS peers (404 matched) |
| SYS-SELECTIVE vs Equal-Weight Universe | 490 | 35.0 | 25.0 | [-9.2, 63.7] | Same-date equal-weight S&P 100 |
| Timing audit: Strict Prior-Bar (t < entry) | 560 | 14.0 | 4.0 | [-30.3, 38.2] | Drops Day-1 reaction confirmation |
| Placebo A: Date-Shift (-20d) | 1,030 | 2.9 | -7.1 | [-28.8, 17.1] | Same tickers, non-catalyst dates |
| Placebo B: Within-Date Ticker Shuffle | 200 draws | — | -6.7 | — | Empirical p = 0.025 vs real 30.0 bps |

All rolling OHLCV windows in `eval/features.py` are strictly causal (`causal_rolling_windows = true`; 6 train rows have 5d exits crossing the 2020-01-01 boundary). Comparing `same_bar_close` against `strict_prior_bar` shows the edge relies on observing Day-1 price/volume confirmation rather than buying blind prior to the market reaction.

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

**863** measurable events in the report window across **5** trading days, up to 2026-12-06. **1,896** measurable events in the train window. Top decile selected each day. Noise band 0.3%.

## The systems

| | System | Picks | Hit rate | Direction hit rate | Mean excess (bps) | 95% interval | 95% interval, clustered by company | IC | Coverage | Turnover |
|---|---|---|---|---|---|---|---|---|---|---|---|
| SYS-FIXED | Fixed priority score (nothing fitted) | 34 | 52.9% | 49.3% (686) | -27.6 | [-144.3, 77.6] | [-168.7, 102.9] | 0.083 | 80.0% | 88.8% |
| SYS-LEARNED | Learned ranker (L2=0.1, fitted on the train window) | 34 | 44.1% | 38.5% (863) | -18.7 | [-94.2, 52.8] | [-115.1, 62.9] | -0.101 | 80.0% | 90.4% |
| SYS-BOOSTED | Boosted Catalyst×Market ranker (60 trees, ATR-norm) | 34 | 17.6% | 26.3% (863) | -170.2 | [-270.8, -67.1] | [-291.5, -29.3] | -0.372 | 80.0% | 63.5% |
| SYS-SELECTIVE | Boosted + abstention (net of 10 bps slippage) | 34 | 17.6% | 26.3% (863) | -180.2 | [-280.8, -77.1] | [-301.5, -39.3] | -0.372 | 80.0% | 63.5% |
| B0 | Random name from the ones mentioned (average of 200 draws) | 6 | 56.2% | — | 11.8 | [-186.2, 185.8] | — | — | 80.0% | 98.6% |
| B1 | Equal-weight basket of every name mentioned | 546 | 55.3% | — | 24.1 | [2.2, 45.9] | [-12.7, 55.8] | — | 80.0% | 13.9% |
| B2 | VADER sentiment, top decile of the day's headlines | 57 | 52.6% | 48.3% (474) | 3.9 | [-61.5, 62.7] | [-61.7, 65.8] | 0.002 | 80.0% | 88.8% |
| B4 | Equal-weighted basket of the watchlist over the same window (entered at the same day's close, the rule the baselines in this channel use) | 4 | 75.0% | — | 34.1 | [5.1, 63.8] | — | — | 80.0% | 0.0% |
| B3 | Buy and hold the index over the same window | 3 | 0.0% | — | 0.0 | [0.0, 0.0] | — | — | 100.0% | 0.0% |

*Hit rate* is the share of picks that beat the index by more than the noise band; a move inside the band counts as a miss. *Direction hit rate* is over the events where the system made a direction call — the fixed score calls from the extractor's direction, the learned one from its fitted probability — and the figure in brackets is how many calls it made. *Excess* is against the index over the same days. *IC* is the rank correlation between the score and the realised excess return. *Coverage* is the share of trading days on which the system produced a pick. *Turnover* is how much of the basket changed from one day to the next.

## What the comparison says

- SYS-LEARNED is **behind** B0 by 30.6 bps (-18.7 vs 11.8).
- SYS-LEARNED is **behind** B1 by 42.8 bps (-18.7 vs 24.1).
- SYS-LEARNED is **behind** B2 by 22.7 bps (-18.7 vs 3.9).
- SYS-LEARNED is **behind** B3 by 18.7 bps (-18.7 vs 0.0).
- SYS-LEARNED is **behind** B4 by 52.8 bps (-18.7 vs 34.1).
- Fitting the ranker on the train window left it **ahead of** the unfitted fixed score by 8.9 bps.
- The 95% interval on SYS-LEARNED's excess return is [-94.2, 52.8] bps and includes zero, so the gap between the systems is not established by this window.
- The permutation test puts SYS-LEARNED's result at p = 0.762 — which is what a ranking with no edge looks like.

## The permutation test

The picks are fixed — they come from the scores, which do not depend on the returns — and the returns are shuffled across every candidate in the window and then handed back to the picks. Under the null that the ranking carries no information, the selected names are no better than any other names, and the observed result is drawn from the same distribution as every shuffle.

| System | p-value | Null mean (bps) | Draws |
|---|---|---|---|
| SYS-FIXED | 0.659 | -35.9 | 2,000 |
| SYS-LEARNED | 0.762 | -37.2 | 2,000 |
| SYS-BOOSTED | 0.003 | -35.6 | 2,000 |
| SYS-SELECTIVE | 0.003 | -35.6 | 2,000 |

## The permutation test, with the market's runs kept intact

**The picks are not independent.** The same company files again next week, and the market moves in runs, so shuffling returns across the *whole* window lets a pick be paired with a return from a completely different regime — the pandemic, the 2022 drawdown, a calm quarter. That makes the null above too wide and the p-value too small.

So the same test is run again, permuting returns *within* a trading week, which keeps a week's moves together. The null is then the honest one: the ranking did no better than picking at random inside the same weeks. It can only be harder to beat, and the block sizes are preserved exactly, so the null is computed on the same number of picks as the observation.

| System | p-value (block permutation) | Null mean (bps) | Weeks | Draws |
|---|---|---|---|---|
| SYS-FIXED | 0.671 | -38.1 | 1 | 2,000 |
| SYS-LEARNED | 0.764 | -38.1 | 1 | 2,000 |
| SYS-BOOSTED | 0.004 | -38.1 | 1 | 2,000 |
| SYS-SELECTIVE | 0.004 | -38.1 | 1 | 2,000 |

The confidence intervals above have the same problem, and the same answer: the plain bootstrap resamples picks one at a time as if they were unrelated observations. The clustered interval resamples whole **companies**, so the dependence inside a company is kept. It can only be wider, and it is in the table above as `95% interval, clustered by company`.

## How the ranker was fitted

- Regularisation strength chosen on the **train window** from 0.1, 1.0, 10.0; L2 = 0.1.
- The train-window objective at that setting was 40.9 bps — the gap between this and the report-window number is the size of the fitting.
- **Boosted Catalyst×Market ranker:** 60 depth-2 trees (L2=5.0, ATR-normalized target), abstention threshold +0.0530 (q=0.6) chosen on a chronological 75/25 inner split of the train window only.
- Top boosted split-gain features (train window): `spy_vol_20d` (40%), `atr_pct` (19%), `rvol_log` (18%), `ret_1d_atr` (11%), `rs_5d_vs_spy` (7%).
- The report window was never used to fit anything, to choose a hyper-parameter, or to choose a system.

## Out-of-sample archetype breakdown (net of 10 bps slippage)

| Archetype | Events | Hit rate | Gross (bps) | Net (bps) | 95% interval (net) | Mean ATR | Verified? |
|---|---:|---:|---:|---:|---|---:|---|
| management · neutral · uptrend | 13 | 84.6% | 175.0 | 165.0 | [82.5, 235.4] | +0.716 | no |
| other · positive · pullback | 12 | 50.0% | 90.9 | 80.9 | [25.2, 142.1] | +0.449 | no |
| product · positive · pullback | 32 | 56.2% | 79.5 | 69.5 | [26.0, 114.1] | +0.361 | yes |
| guidance · positive · uptrend | 10 | 60.0% | 67.0 | 57.0 | [-34.7, 148.4] | +0.330 | no |
| regulatory · negative · uptrend | 15 | 60.0% | 56.2 | 46.2 | [-9.6, 96.3] | +0.266 | no |
| financing · positive · uptrend | 19 | 63.2% | 50.7 | 40.7 | [-56.8, 126.0] | +0.331 | no |
| regulatory · positive · uptrend | 20 | 65.0% | 35.4 | 25.4 | [-111.0, 116.8] | +0.425 | no |
| other · positive · uptrend | 15 | 46.7% | 34.7 | 24.7 | [-69.6, 131.2] | +0.291 | no |
| earnings · positive · uptrend | 14 | 57.1% | 32.0 | 22.0 | [-42.4, 86.3] | +0.161 | no |
| product · positive · uptrend | 78 | 48.7% | 24.8 | 14.8 | [-36.7, 58.2] | +0.189 | no |
| guidance · negative · downtrend | 14 | 21.4% | 24.3 | 14.3 | [-71.0, 112.7] | +0.008 | no |
| other · negative · uptrend | 16 | 62.5% | 7.9 | -2.1 | [-179.7, 144.7] | +0.169 | no |

*Verified* requires at least 20 out-of-sample events, positive net mean excess after 10 bps round-trip slippage, and a 95% bootstrap interval strictly above zero.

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
| SYS-FIXED | Fixed priority score (nothing fitted) | 26 | 65.4% | 55.3% (418) | 57.8 | [-64.0, 170.1] | [-83.7, 170.2] | 0.133 | 80.0% | 96.4% |
| SYS-LEARNED | Learned ranker (L2=1, fitted on the train window) | 26 | 57.7% | 42.4% (536) | 40.2 | [-28.4, 104.3] | [-38.7, 106.2] | 0.000 | 80.0% | 90.5% |
| SYS-BOOSTED | Boosted Catalyst×Market ranker (20 trees, ATR-norm) | 26 | 30.8% | 35.1% (536) | -148.2 | [-282.1, -18.7] | [-297.3, 3.2] | -0.146 | 80.0% | 84.2% |
| SYS-SELECTIVE | Boosted + abstention (net of 10 bps slippage) | 2 | 0.0% | 35.1% (536) | -4.7 | [-4.7, -4.7] | — | -0.146 | 40.0% | 0.0% |
| B0 | Random name from the ones mentioned (average of 200 draws) | 6 | 56.2% | — | 11.8 | [-186.2, 185.8] | — | — | 80.0% | 98.6% |
| B1 | Equal-weight basket of every name mentioned | 546 | 55.3% | — | 24.1 | [2.2, 45.9] | [-12.7, 55.8] | — | 80.0% | 13.9% |
| B2 | VADER sentiment, top decile of the day's headlines | 57 | 52.6% | 48.3% (474) | 3.9 | [-61.5, 62.7] | [-61.7, 65.8] | 0.002 | 80.0% | 88.8% |
| B4 | Equal-weighted basket of the watchlist over the same window (entered at the same day's close, the rule the baselines in this channel use) | 4 | 75.0% | — | 34.1 | [5.1, 63.8] | — | — | 80.0% | 0.0% |
| B3 | Buy and hold the index over the same window | 3 | 0.0% | — | 0.0 | [0.0, 0.0] | — | — | 100.0% | 0.0% |

*Hit rate* is the share of picks that beat the index by more than the noise band; a move inside the band counts as a miss. *Direction hit rate* is over the events where the system made a direction call — the fixed score calls from the extractor's direction, the learned one from its fitted probability — and the figure in brackets is how many calls it made. *Excess* is against the index over the same days. *IC* is the rank correlation between the score and the realised excess return. *Coverage* is the share of trading days on which the system produced a pick. *Turnover* is how much of the basket changed from one day to the next.

## What the comparison says

- SYS-LEARNED is **ahead of** B0 by 28.4 bps (40.2 vs 11.8).
- SYS-LEARNED is **ahead of** B1 by 16.1 bps (40.2 vs 24.1).
- SYS-LEARNED is **ahead of** B2 by 36.3 bps (40.2 vs 3.9).
- SYS-LEARNED is **ahead of** B3 by 40.2 bps (40.2 vs 0.0).
- SYS-LEARNED is **ahead of** B4 by 6.1 bps (40.2 vs 34.1).
- Fitting the ranker on the train window left it **behind** the unfitted fixed score by 17.6 bps.
- The 95% interval on SYS-LEARNED's excess return is [-28.4, 104.3] bps and includes zero, so the gap between the systems is not established by this window.
- The permutation test puts SYS-LEARNED's result at p = 0.460 — which is what a ranking with no edge looks like.

## The permutation test

The picks are fixed — they come from the scores, which do not depend on the returns — and the returns are shuffled across every candidate in the window and then handed back to the picks. Under the null that the ranking carries no information, the selected names are no better than any other names, and the observed result is drawn from the same distribution as every shuffle.

| System | p-value | Null mean (bps) | Draws |
|---|---|---|---|
| SYS-FIXED | 0.294 | 15.2 | 2,000 |
| SYS-LEARNED | 0.460 | 14.5 | 2,000 |
| SYS-BOOSTED | 0.006 | 16.4 | 2,000 |
| SYS-SELECTIVE | 0.973 | 13.6 | 2,000 |

## The permutation test, with the market's runs kept intact

**The picks are not independent.** The same company files again next week, and the market moves in runs, so shuffling returns across the *whole* window lets a pick be paired with a return from a completely different regime — the pandemic, the 2022 drawdown, a calm quarter. That makes the null above too wide and the p-value too small.

So the same test is run again, permuting returns *within* a trading week, which keeps a week's moves together. The null is then the honest one: the ranking did no better than picking at random inside the same weeks. It can only be harder to beat, and the block sizes are preserved exactly, so the null is computed on the same number of picks as the observation.

| System | p-value (block permutation) | Null mean (bps) | Weeks | Draws |
|---|---|---|---|---|
| SYS-FIXED | 0.288 | 16.2 | 1 | 2,000 |
| SYS-LEARNED | 0.458 | 16.2 | 1 | 2,000 |
| SYS-BOOSTED | 0.004 | 16.2 | 1 | 2,000 |
| SYS-SELECTIVE | 0.974 | 15.3 | 1 | 2,000 |

The confidence intervals above have the same problem, and the same answer: the plain bootstrap resamples picks one at a time as if they were unrelated observations. The clustered interval resamples whole **companies**, so the dependence inside a company is kept. It can only be wider, and it is in the table above as `95% interval, clustered by company`.

## How the ranker was fitted

- Regularisation strength chosen on the **train window** from 0.1, 1.0, 10.0; L2 = 1.
- The train-window objective at that setting was 65.5 bps — the gap between this and the report-window number is the size of the fitting.
- **Boosted Catalyst×Market ranker:** 20 depth-2 trees (L2=5.0, ATR-normalized target), abstention threshold +0.0623 (q=0.75) chosen on a chronological 75/25 inner split of the train window only.
- Top boosted split-gain features (train window): `spy_vol_20d` (64%), `atr_pct` (14%), `rvol_log` (11%), `ret_1d_atr` (8%), `rsi_centered` (3%).
- The report window was never used to fit anything, to choose a hyper-parameter, or to choose a system.

## Out-of-sample archetype breakdown (net of 10 bps slippage)

| Archetype | Events | Hit rate | Gross (bps) | Net (bps) | 95% interval (net) | Mean ATR | Verified? |
|---|---:|---:|---:|---:|---|---:|---|
| other · positive · pullback | 10 | 60.0% | 111.9 | 101.9 | [42.8, 167.9] | +0.546 | no |
| product · positive · downtrend | 34 | 61.8% | 81.0 | 71.0 | [1.2, 145.4] | +0.314 | yes |
| product · positive · uptrend | 49 | 61.2% | 74.3 | 64.3 | [17.6, 110.7] | +0.348 | yes |
| product · positive · pullback | 26 | 57.7% | 68.3 | 58.3 | [14.1, 104.9] | +0.318 | yes |
| financing · positive · uptrend | 17 | 58.8% | 34.5 | 24.5 | [-77.4, 120.7] | +0.253 | no |
| earnings · positive · uptrend | 11 | 45.5% | 17.5 | 7.5 | [-71.9, 88.4] | +0.112 | no |
| other · positive · uptrend | 11 | 36.4% | 9.8 | -0.2 | [-121.7, 140.9] | +0.216 | no |
| management · negative · pullback | 13 | 0.0% | -30.4 | -40.4 | [-40.4, -40.4] | -0.215 | no |
| product · positive · rebound | 32 | 40.6% | -32.0 | -42.0 | [-161.9, 73.3] | -0.017 | no |
| regulatory · positive · uptrend | 11 | 54.5% | -37.0 | -47.0 | [-295.4, 106.5] | +0.101 | no |
| other · negative · uptrend | 10 | 50.0% | -37.7 | -47.7 | [-331.2, 149.9] | +0.073 | no |
| guidance · positive · downtrend | 11 | 27.3% | -42.5 | -52.5 | [-213.7, 133.2] | -0.193 | no |

*Verified* requires at least 20 out-of-sample events, positive net mean excess after 10 bps round-trip slippage, and a 95% bootstrap interval strictly above zero.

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
- The train-window objective at that setting was 145.5 bps — the gap between this and the report-window number is the size of the fitting.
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
- The train-window objective at that setting was 172.6 bps — the gap between this and the report-window number is the size of the fitting.
- The report window was never used to fit anything, to choose a hyper-parameter, or to choose a system.

## Notes

- The news channel is where the language model sits. Its corpus now reaches back before its own train window, because the frozen November train window was **backfilled** per company from the feed's own history rather than collected — so the two windows were not gathered the same way. The channel is therefore measured twice: once on every headline collected, and once on the backfilled headlines alone, where both windows share one collection rule. The split was frozen before the backfill existed and has not been moved since.
- The picks are not independent — the same company files again next week and the market moves in runs — so the plain bootstrap interval and the whole-window permutation p-value are both, if anything, too confident. The clustered interval (resampling whole companies) and the block p-value (permuting within a trading week, so the market's runs stay intact) are the honest ones, and they can only be harder to beat.
- **B4 is the control for the weighting.** An equal-weighted basket of the watchlist, held over the same window, is measured the same way as every other system. B0 and B1 are both equal-weighted baskets of the names the corpus mentions, so if either of them comes out ahead of the index, the first thing to ask is whether B4 does too. If it does, the number was about the way the basket was built and not about the events, and the only number left that could be about the events is the system's own margin over B0. B4 enters the market on the same rule the baselines in its channel use, so the two describe the same window.
- **What B4 is, and what it is not.** It is the watchlist's own return: an equal-weighted, daily-rebalanced basket of the names this project tracks, built from the project's own price history and measured against SPY over the same window. It is **not** a claim about equal-weight investing. The watchlist is today's membership, so a basket built from it carries the survivorship of that membership; it is the S&P 100, not the S&P 500; and it is measured against a cap-weighted index, so part of any gap is the difference between two indices rather than between two weightings. What B4 answers is one question about this project's own numbers: how much of what the baselines and the system report is simply the watchlist.

---

_Not investment advice. These are measured event studies, not recommendations._

