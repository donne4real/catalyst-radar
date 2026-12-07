"""The evaluation harness.

The pieces are deliberately separate:

* `splits` — which days are used for tuning and which for reporting.
* `metrics` — the numbers: hit rate, excess return, information coefficient,
  coverage, turnover.
* `baselines` — B0 to B3, the things the system has to beat.
* `backtest` — the walk-forward loop that turns candidates into a selection
  and then into metrics.
* `report` — the markdown the numbers end up in.

Nothing here tunes anything. The only fitted object in the whole harness is
the ranker, and it is fitted on the train window by `score.fit_ranker`.
"""
from __future__ import annotations

from .splits import Split, split_for
from .metrics import Metrics, NOISE_BAND

__all__ = ["Split", "split_for", "Metrics", "NOISE_BAND"]
