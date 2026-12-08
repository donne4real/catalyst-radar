"""Train and report windows.

**The one rule: a window used for tuning is never used for reporting.** The
whole point of the split is that the report numbers are numbers nobody had
the chance to fit to.

The filings channel has twenty-two years of history, so its split is a real
one: sixteen years of tuning and seven years of reporting, with the report
window deliberately covering 2020 onward — the pandemic, the rate shock and
the 2022 drawdown — so the result is not read off a calm market.

The news channel's corpus now reaches back past its own train window, because the
frozen November train window was backfilled per company from the feed's own
history rather than collected. Its split is still a month boundary, and the
split has not been moved: it was frozen before any of that data existed, and
moving it now would be the one thing that would make the numbers unfalsifiable.
The window is frozen and re-cut as the corpus grows; the numbers in the report
are labelled with the window they came from so a later re-cut is visible rather
than silent.
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Split:
    """Two disjoint windows, and the reason they are where they are."""
    name: str
    train_start: str
    train_end: str
    report_start: str
    report_end: str
    rationale: str = ""

    def in_train(self, day: str) -> bool:
        return self.train_start <= day <= self.train_end

    def in_report(self, day: str) -> bool:
        return self.report_start <= day <= self.report_end

    def covers(self, day: str) -> bool:
        return self.in_train(day) or self.in_report(day)

    def window(self, which: str) -> tuple[str, str]:
        """`(start, end)` of the `train` or `report` window."""
        if which == "train":
            return self.train_start, self.train_end
        if which == "report":
            return self.report_start, self.report_end
        raise ValueError(f"unknown window: {which}")

    def describe(self) -> str:
        return (
            f"train {self.train_start} → {self.train_end} · "
            f"report {self.report_start} → {self.report_end}"
        )


# The filings split. The item codes start in 2004, so there is nothing before
# that to train on.
FILINGS_SPLIT = Split(
    name="filings",
    train_start="2004-01-01",
    train_end="2019-12-31",
    report_start="2020-01-01",
    report_end="2026-12-31",
    rationale=(
        "Sixteen years of tuning, seven years of reporting. The report window "
        "covers the pandemic, the 2022 drawdown and the rate shock, so the "
        "number is not read off a quiet market."
    ),
)

# The news split. The corpus runs from the start of November 2026, so the
# month boundary is the split. The window was frozen before the corpus was
# backfilled and it has not been moved since.
NEWS_SPLIT = Split(
    name="news",
    train_start="2026-11-01",
    train_end="2026-11-30",
    report_start="2026-12-01",
    report_end="2026-12-31",
    rationale=(
        "November is tuned on, December is reported on. The split was frozen "
        "before the backfill existed and has not been moved since; the backfill "
        "filled November under the same collection rule the report window is "
        "measured under, and the channel is published twice — once on every "
        "headline collected and once on the backfilled ones alone."
    ),
)

SPLITS = {"filings": FILINGS_SPLIT, "filing": FILINGS_SPLIT, "news": NEWS_SPLIT}


def split_for(channel: str) -> Split:
    """The split for a channel."""
    key = (channel or "").lower()
    if key in SPLITS:
        return SPLITS[key]
    raise KeyError(f"no split for channel {channel!r}; known: {sorted(SPLITS)}")
