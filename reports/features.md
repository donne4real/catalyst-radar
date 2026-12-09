# Catalyst Radar — what the learned ranker is doing

The learned ranker has eighteen features. This is what each one is worth to it, measured by leaving the feature out and refitting on the **train window**. The report window is never touched: this is a description of the model, not a measurement of it.

---

## Catalyst Radar — what the learned ranker is doing (SEC filings, 1-day)

_Train window 2004-01-01 → 2019-12-31. The report window is not touched by this measurement._

**12,147** measurable events in the train window. The full model scores **2.09 bps** on the train window's top decile (L2 = 0.1, chosen on the train window, from the same grid the evaluation harness uses).

| | Feature | Coefficient | Train objective without it | Contribution (bps) | 95% interval | Established? |
|---|---|---:|---:|---:|---|---|
| | `type_earnings` | -0.009 | 1.74 | 0.35 | [-0.44, 1.23] | no |
| | `type_regulatory` | 0.002 | 1.74 | 0.35 | [-0.44, 1.23] | no |
| | `confidence` | 0.000 | 2.09 | 0.00 | [0.00, 0.00] | no |
| | `direction_negative` | 0.000 | 2.09 | 0.00 | [0.00, 0.00] | no |
| | `direction_positive` | 0.000 | 2.09 | 0.00 | [0.00, 0.00] | no |
| | `log_outlets` | -0.000 | 2.09 | 0.00 | [0.00, 0.00] | no |
| | `severity` | -0.004 | 2.09 | 0.00 | [0.00, 0.00] | no |
| | `source_weight` | 0.000 | 2.09 | 0.00 | [0.00, 0.00] | no |
| | `type_financing` | 0.000 | 2.09 | 0.00 | [0.00, 0.00] | no |
| | `type_guidance` | 0.000 | 2.09 | 0.00 | [0.00, 0.00] | no |
| | `type_litigation` | 0.000 | 2.09 | 0.00 | [0.00, 0.00] | no |
| | `type_macro` | 0.000 | 2.09 | 0.00 | [0.00, 0.00] | no |
| | `type_management` | 0.004 | 2.09 | 0.00 | [0.00, 0.00] | no |
| | `type_mna` | 0.006 | 2.09 | 0.00 | [0.00, 0.00] | no |
| | `type_other` | 0.000 | 2.09 | 0.00 | [0.00, 0.00] | no |
| | `type_product` | 0.000 | 2.09 | 0.00 | [0.00, 0.00] | no |
| | `type_unknown` | 0.000 | 2.09 | 0.00 | [0.00, 0.00] | no |

**How to read it.** The contribution is measured by **leaving the feature out**: the whole model is refitted on the train window without it, and the fall in the train window's top-decile excess return is the feature's contribution. A positive number means the model does worse without it; zero means the model was not using it. The coefficient says which way the feature pushes, in standardised units, so features on different scales can be compared.

**The interval is a paired one.** The two selections are scored on the same days, so the interval resamples whole days and scores both on the resampled days — picks within a day are not independent, because the same company appears twice in a week and the market moves in runs. **Established** means the interval sits on one side of zero.

**What this is not.** This is a picture of the model on the window it was fitted on — it describes what the ranker *does*, not whether it works. Two things follow. A **negative** contribution means the model does *better* without the feature on its own training data, which usually means the feature was helping it memorise rather than generalise; it does not mean the feature is useless on data the model has not seen. And the only window that answers whether the ranker works is the held-out report window, where the measurement in [`results.md`](../results.md) lives. Nothing here was computed on it, and nothing here was chosen with it.

---

## Catalyst Radar — what the learned ranker is doing (SEC filings, 5-day)

_Train window 2004-01-01 → 2019-12-31. The report window is not touched by this measurement._

**12,147** measurable events in the train window. The full model scores **1.08 bps** on the train window's top decile (L2 = 0.1, chosen on the train window, from the same grid the evaluation harness uses).

| | Feature | Coefficient | Train objective without it | Contribution (bps) | 95% interval | Established? |
|---|---|---:|---:|---:|---|---|
| | `type_regulatory` | 0.007 | -1.07 | 2.15 | [-0.62, 4.98] | no |
| | `confidence` | 0.000 | 1.08 | 0.00 | [0.00, 0.00] | no |
| | `direction_negative` | 0.000 | 1.08 | 0.00 | [0.00, 0.00] | no |
| | `direction_positive` | 0.000 | 1.08 | 0.00 | [0.00, 0.00] | no |
| | `log_outlets` | 0.000 | 1.08 | 0.00 | [0.00, 0.00] | no |
| | `severity` | -0.005 | 1.08 | 0.00 | [0.00, 0.00] | no |
| | `source_weight` | 0.000 | 1.08 | 0.00 | [0.00, 0.00] | no |
| | `type_earnings` | -0.008 | 1.08 | 0.00 | [0.00, 0.00] | no |
| | `type_financing` | 0.000 | 1.08 | 0.00 | [0.00, 0.00] | no |
| | `type_guidance` | 0.000 | 1.08 | 0.00 | [0.00, 0.00] | no |
| | `type_litigation` | 0.000 | 1.08 | 0.00 | [0.00, 0.00] | no |
| | `type_macro` | 0.000 | 1.08 | 0.00 | [0.00, 0.00] | no |
| | `type_management` | 0.005 | 1.08 | 0.00 | [0.00, 0.00] | no |
| | `type_mna` | 0.001 | 1.08 | 0.00 | [0.00, 0.00] | no |
| | `type_other` | 0.000 | 1.08 | 0.00 | [0.00, 0.00] | no |
| | `type_product` | 0.000 | 1.08 | 0.00 | [0.00, 0.00] | no |
| | `type_unknown` | 0.000 | 1.08 | 0.00 | [0.00, 0.00] | no |

**How to read it.** The contribution is measured by **leaving the feature out**: the whole model is refitted on the train window without it, and the fall in the train window's top-decile excess return is the feature's contribution. A positive number means the model does worse without it; zero means the model was not using it. The coefficient says which way the feature pushes, in standardised units, so features on different scales can be compared.

**The interval is a paired one.** The two selections are scored on the same days, so the interval resamples whole days and scores both on the resampled days — picks within a day are not independent, because the same company appears twice in a week and the market moves in runs. **Established** means the interval sits on one side of zero.

**What this is not.** This is a picture of the model on the window it was fitted on — it describes what the ranker *does*, not whether it works. Two things follow. A **negative** contribution means the model does *better* without the feature on its own training data, which usually means the feature was helping it memorise rather than generalise; it does not mean the feature is useless on data the model has not seen. And the only window that answers whether the ranker works is the held-out report window, where the measurement in [`results.md`](../results.md) lives. Nothing here was computed on it, and nothing here was chosen with it.

---

## Catalyst Radar — what the learned ranker is doing (news, 1-day)

_Train window 2026-11-01 → 2026-11-30. The report window is not touched by this measurement._

**1,896** measurable events in the train window. The full model scores **19.92 bps** on the train window's top decile (L2 = 10, chosen on the train window, from the same grid the evaluation harness uses).

| | Feature | Coefficient | Train objective without it | Contribution (bps) | 95% interval | Established? |
|---|---|---:|---:|---:|---|---|
| | `type_earnings` | 0.001 | 4.32 | 15.59 | [-28.12, 59.31] | no |
| | `direction_positive` | -0.001 | 7.61 | 12.31 | [1.58, 28.39] | yes |
| | `direction_negative` | 0.001 | 8.26 | 11.65 | [-14.09, 36.86] | no |
| | `type_macro` | 0.002 | 9.14 | 10.77 | [0.00, 25.91] | no |
| | `severity` | 0.001 | 15.30 | 4.62 | [-11.42, 21.97] | no |
| | `type_management` | -0.002 | 19.38 | 0.54 | [0.00, 1.81] | no |
| | `type_product` | -0.000 | 19.63 | 0.29 | [0.00, 0.91] | no |
| | `type_financing` | 0.000 | 19.92 | 0.00 | [0.00, 0.00] | no |
| | `type_guidance` | -0.001 | 19.92 | 0.00 | [0.00, 0.00] | no |
| | `type_mna` | -0.000 | 19.92 | 0.00 | [0.00, 0.00] | no |
| | `type_unknown` | 0.000 | 19.92 | 0.00 | [0.00, 0.00] | no |
| | `confidence` | 0.000 | 20.53 | -0.62 | [-15.69, 15.96] | no |
| | `log_outlets` | 0.002 | 20.98 | -1.06 | [-72.36, 47.37] | no |
| | `type_regulatory` | -0.000 | 43.22 | -23.30 | [-88.18, 13.83] | no |
| | `type_other` | 0.000 | 48.99 | -29.08 | [-92.98, 0.00] | no |
| | `type_litigation` | 0.001 | 52.77 | -32.85 | [-135.40, 47.46] | no |
| | `source_weight` | -0.001 | 55.85 | -35.94 | [-101.09, 2.73] | no |

**How to read it.** The contribution is measured by **leaving the feature out**: the whole model is refitted on the train window without it, and the fall in the train window's top-decile excess return is the feature's contribution. A positive number means the model does worse without it; zero means the model was not using it. The coefficient says which way the feature pushes, in standardised units, so features on different scales can be compared.

**The interval is a paired one.** The two selections are scored on the same days, so the interval resamples whole days and scores both on the resampled days — picks within a day are not independent, because the same company appears twice in a week and the market moves in runs. **Established** means the interval sits on one side of zero.

**What this is not.** This is a picture of the model on the window it was fitted on — it describes what the ranker *does*, not whether it works. Two things follow. A **negative** contribution means the model does *better* without the feature on its own training data, which usually means the feature was helping it memorise rather than generalise; it does not mean the feature is useless on data the model has not seen. And the only window that answers whether the ranker works is the held-out report window, where the measurement in [`results.md`](../results.md) lives. Nothing here was computed on it, and nothing here was chosen with it.

---

## Catalyst Radar — what the learned ranker is doing (news, 5-day)

_Train window 2026-11-01 → 2026-11-30. The report window is not touched by this measurement._

**1,883** measurable events in the train window. The full model scores **147.36 bps** on the train window's top decile (L2 = 0.1, chosen on the train window, from the same grid the evaluation harness uses).

| | Feature | Coefficient | Train objective without it | Contribution (bps) | 95% interval | Established? |
|---|---|---:|---:|---:|---|---|
| | `type_litigation` | 0.042 | 99.62 | 47.74 | [-30.31, 133.61] | no |
| | `type_macro` | 0.039 | 123.59 | 23.76 | [0.00, 54.02] | no |
| | `log_outlets` | 0.021 | 127.07 | 20.29 | [-10.72, 60.96] | no |
| | `type_mna` | 0.047 | 132.24 | 15.12 | [-42.29, 77.09] | no |
| | `type_regulatory` | -0.042 | 134.91 | 12.45 | [-12.44, 46.47] | no |
| | `source_weight` | -0.056 | 142.35 | 5.01 | [-50.15, 60.61] | no |
| | `direction_positive` | 0.017 | 146.65 | 0.71 | [-22.07, 28.93] | no |
| | `severity` | 0.019 | 147.36 | 0.00 | [0.00, 0.00] | no |
| | `type_earnings` | -0.000 | 147.36 | 0.00 | [0.00, 0.00] | no |
| | `type_financing` | -0.029 | 147.36 | 0.00 | [0.00, 0.00] | no |
| | `type_other` | -0.002 | 147.36 | 0.00 | [0.00, 0.00] | no |
| | `type_unknown` | 0.000 | 147.36 | 0.00 | [0.00, 0.00] | no |
| | `type_management` | -0.039 | 148.24 | -0.88 | [-14.33, 15.59] | no |
| | `type_product` | 0.027 | 149.72 | -2.37 | [-23.13, 19.43] | no |
| | `confidence` | 0.010 | 150.18 | -2.82 | [-40.43, 28.82] | no |
| | `type_guidance` | -0.046 | 151.99 | -4.63 | [-13.09, 0.00] | no |
| | `direction_negative` | 0.023 | 160.72 | -13.36 | [-57.47, 33.59] | no |

**How to read it.** The contribution is measured by **leaving the feature out**: the whole model is refitted on the train window without it, and the fall in the train window's top-decile excess return is the feature's contribution. A positive number means the model does worse without it; zero means the model was not using it. The coefficient says which way the feature pushes, in standardised units, so features on different scales can be compared.

**The interval is a paired one.** The two selections are scored on the same days, so the interval resamples whole days and scores both on the resampled days — picks within a day are not independent, because the same company appears twice in a week and the market moves in runs. **Established** means the interval sits on one side of zero.

**What this is not.** This is a picture of the model on the window it was fitted on — it describes what the ranker *does*, not whether it works. Two things follow. A **negative** contribution means the model does *better* without the feature on its own training data, which usually means the feature was helping it memorise rather than generalise; it does not mean the feature is useless on data the model has not seen. And the only window that answers whether the ranker works is the held-out report window, where the measurement in [`results.md`](../results.md) lives. Nothing here was computed on it, and nothing here was chosen with it.

