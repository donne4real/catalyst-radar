"""The A/B agreement report — the ablation.

Two extractors read the same sources. This measures how far apart they are
and reports it per extractor:

* how many sources each attempted, how many it answered, how many the guards
  accepted, and why the rest were set aside;
* over the sources **both** answered: how often they named the same company,
  the same kind of event and the same direction;
* how often each model declined to call a direction. A model that says
  "unclear" is not the same as a model that is wrong, and the two are counted
  apart rather than lumped together as a disagreement;
* precision and recall against the hand-labelled sample — when there is one.

**Every rate carries the count it is a rate of.** An agreement rate over
three sources is not an agreement rate, so the report prints the count next
to it and nobody has to guess the denominator.

**The report does not declare a winner.** Two models that agree closely and
two models that agree barely are both worth knowing. The harness's job is to
measure the gap; the choice of extractor has to follow from that measurement
rather than from a preference.

**The denominators are the ones that make the numbers mean something.**
Agreement is only defined where both models answered, so the comparison runs
over the sources they both read. A model that answered nothing is not
"disagreeing" with a model that answered everything — it is missing, and the
report says so.
"""
from __future__ import annotations

import json
from collections import Counter
from dataclasses import asdict, dataclass, field
from pathlib import Path

from ..extract.guards import normalise_ticker
from ..storage import ERROR_STATUSES, Store

# A direction the model actually called. "neutral" and "unclear" are declines,
# not calls, so they are excluded from the direction agreement.
DIRECTIONAL = ("positive", "negative")


@dataclass
class ExtractorStats:
    """What one extractor did, over the sources it touched."""
    extractor: str
    channel: str
    attempted: int = 0
    answered: int = 0
    usable: int = 0
    relevant: int = 0
    not_relevant: int = 0
    ticker_rejected: int = 0
    quote_rejected: int = 0
    errors: int = 0
    unclear_direction: int = 0
    guard_breakdown: dict = field(default_factory=dict)

    @property
    def schema_validity_rate(self) -> float | None:
        """The share of attempts that produced a usable answer at all."""
        if not self.attempted:
            return None
        return self.answered / self.attempted

    @property
    def guard_acceptance_rate(self) -> float | None:
        """The share of answers the guards let through as events."""
        if not self.answered:
            return None
        return self.usable / self.answered

    @property
    def relevant_rate(self) -> float | None:
        """The share of answers the model judged to be events."""
        if not self.answered:
            return None
        return self.relevant / self.answered

    def as_dict(self) -> dict:
        data = asdict(self)
        data["schema_validity_rate"] = self.schema_validity_rate
        data["guard_acceptance_rate"] = self.guard_acceptance_rate
        data["relevant_rate"] = self.relevant_rate
        return data


@dataclass
class Agreement:
    """How far apart the two extractors are."""
    pairs: int = 0
    relevance_agree: int = 0
    ticker_both: int = 0
    ticker_agree: int = 0
    ticker_one_only: int = 0
    event_type_both: int = 0
    event_type_agree: int = 0
    direction_both: int = 0
    direction_agree: int = 0
    direction_kappa: float | None = None
    full_agree: int = 0
    full_comparable: int = 0

    @property
    def relevance_rate(self) -> float | None:
        if not self.pairs:
            return None
        return self.relevance_agree / self.pairs

    @property
    def ticker_rate(self) -> float | None:
        if not self.ticker_both:
            return None
        return self.ticker_agree / self.ticker_both

    @property
    def event_type_rate(self) -> float | None:
        if not self.event_type_both:
            return None
        return self.event_type_agree / self.event_type_both

    @property
    def direction_rate(self) -> float | None:
        if not self.direction_both:
            return None
        return self.direction_agree / self.direction_both

    @property
    def full_rate(self) -> float | None:
        if not self.full_comparable:
            return None
        return self.full_agree / self.full_comparable

    def as_dict(self) -> dict:
        data = asdict(self)
        data["relevance_rate"] = self.relevance_rate
        data["ticker_rate"] = self.ticker_rate
        data["event_type_rate"] = self.event_type_rate
        data["direction_rate"] = self.direction_rate
        data["full_rate"] = self.full_rate
        return data


def _rows(store: Store, extractor: str, channel: str) -> list[dict]:
    """Every stored row for one extractor on one channel, with its source key."""
    rows = store.conn.execute(
        "SELECT e.*, a.title_hash AS article_key, f.accession_number AS filing_key"
        " FROM extractions e"
        " LEFT JOIN articles a ON a.id = e.source_id AND e.source_kind = 'news'"
        " LEFT JOIN filings f ON f.id = e.source_id AND e.source_kind = 'filing'"
        " WHERE e.extractor = ? AND e.source_kind = ?",
        (extractor, channel),
    ).fetchall()
    return [dict(row) for row in rows]


def extractor_stats(store: Store, extractor: str, channel: str = "news") -> ExtractorStats:
    """What one extractor produced."""
    rows = _rows(store, extractor, channel)
    stats = ExtractorStats(extractor=extractor, channel=channel, attempted=len(rows))
    breakdown: Counter = Counter()

    for row in rows:
        status = row["guard_status"]
        if status in ERROR_STATUSES:
            stats.errors += 1
            breakdown[f"error:{status}"] += 1
            continue
        stats.answered += 1
        if status == "pass":
            stats.usable += 1
        elif status == "not_relevant":
            stats.not_relevant += 1
            breakdown["not_relevant"] += 1
        elif status == "ticker_rejected":
            stats.ticker_rejected += 1
            breakdown["ticker_rejected"] += 1
        elif status == "quote_rejected":
            stats.quote_rejected += 1
            breakdown["quote_rejected"] += 1
        else:
            breakdown[status] += 1
        if row["relevant"]:
            stats.relevant += 1
        if row["direction"] == "unclear":
            stats.unclear_direction += 1

    stats.guard_breakdown = dict(breakdown)
    return stats


def cohen_kappa(pairs: list[tuple[str, str]]) -> float | None:
    """Agreement beyond chance, for two categorical labels.

    `None` when chance agreement is 1.0 — the statistic is undefined there,
    and a number that cannot be defined must not be printed as one.
    """
    if not pairs:
        return None
    total = len(pairs)
    observed = sum(1 for a, b in pairs if a == b) / total
    a_counts = Counter(a for a, _ in pairs)
    b_counts = Counter(b for _, b in pairs)
    expected = sum(
        (a_counts[label] / total) * (b_counts[label] / total) for label in a_counts
    )
    if abs(1.0 - expected) < 1e-12:
        return None
    return (observed - expected) / (1.0 - expected)


def agreement(
    store: Store,
    extractor_a: str,
    extractor_b: str,
    channel: str = "news",
) -> Agreement:
    """How far apart two extractors are, over the sources both answered."""
    rows_a = _rows(store, extractor_a, channel)
    rows_b = _rows(store, extractor_b, channel)

    def by_key(rows: list[dict]) -> dict[str, dict]:
        keyed = {}
        for row in rows:
            key = row["article_key"] or row["filing_key"]
            if key:
                keyed[key] = row
        return keyed

    a = by_key(rows_a)
    b = by_key(rows_b)
    shared = sorted(set(a) & set(b))

    result = Agreement()
    directional_pairs: list[tuple[str, str]] = []

    for key in shared:
        row_a, row_b = a[key], b[key]

        # An error is not an answer, so it is not a disagreement.
        if row_a["guard_status"] in ERROR_STATUSES or row_b["guard_status"] in ERROR_STATUSES:
            continue

        result.pairs += 1
        if bool(row_a["relevant"]) == bool(row_b["relevant"]):
            result.relevance_agree += 1

        ticker_a = normalise_ticker(row_a["ticker"] or "")
        ticker_b = normalise_ticker(row_b["ticker"] or "")
        if ticker_a and ticker_b:
            result.ticker_both += 1
            if ticker_a == ticker_b:
                result.ticker_agree += 1
        elif ticker_a or ticker_b:
            result.ticker_one_only += 1

        type_a = row_a["event_type"]
        type_b = row_b["event_type"]
        if type_a and type_b:
            result.event_type_both += 1
            if type_a == type_b:
                result.event_type_agree += 1

        direction_a = row_a["direction"]
        direction_b = row_b["direction"]
        if direction_a in DIRECTIONAL and direction_b in DIRECTIONAL:
            result.direction_both += 1
            directional_pairs.append((direction_a, direction_b))
            if direction_a == direction_b:
                result.direction_agree += 1

        if (ticker_a and ticker_b and type_a and type_b
                and direction_a in DIRECTIONAL and direction_b in DIRECTIONAL):
            result.full_comparable += 1
            if (ticker_a == ticker_b and type_a == type_b
                    and direction_a == direction_b):
                result.full_agree += 1

    result.direction_kappa = cohen_kappa(directional_pairs)
    return result


def load_labels(path: Path | str) -> dict[str, dict]:
    """The hand-labelled sample, keyed by source key.

    One JSON object per line: `{"source_key": ..., "relevant": true,
    "ticker": "AAPL"}`. A line without a source key is ignored.
    """
    path = Path(path)
    if not path.exists():
        return {}
    labels: dict[str, dict] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            record = json.loads(line)
        except json.JSONDecodeError:
            continue
        key = record.get("source_key")
        if key:
            labels[key] = record
    return labels


def precision_recall(
    store: Store,
    extractor: str,
    labels: dict[str, dict],
    channel: str = "news",
) -> dict:
    """Precision and recall against the hand-labelled sample.

    Two judgements are scored: is this an event at all, and — when it is —
    which company. A model that calls everything an event scores well on
    recall and badly on precision; the two numbers are what show that.
    """
    if not labels:
        return {
            "labelled": 0,
            "scored": 0,
            "note": "no hand-labelled sample committed yet — nothing to score against",
        }

    rows = {r["article_key"] or r["filing_key"]: r for r in _rows(store, extractor, channel)}

    labelled = 0
    scored = 0
    true_positive = false_positive = false_negative = 0
    ticker_hits = ticker_total = 0
    for key, label in labels.items():
        labelled += 1
        row = rows.get(key)
        if row is None or row["guard_status"] in ERROR_STATUSES:
            continue
        scored += 1
        truth = bool(label.get("relevant"))
        said = bool(row["relevant"])
        if truth and said:
            true_positive += 1
        elif said and not truth:
            false_positive += 1
        elif truth and not said:
            false_negative += 1
        if truth:
            ticker_total += 1
            wanted = normalise_ticker(label.get("ticker") or "")
            if wanted and normalise_ticker(row["ticker"] or "") == wanted:
                ticker_hits += 1

    precision = true_positive / (true_positive + false_positive) if (true_positive + false_positive) else None
    recall = true_positive / (true_positive + false_negative) if (true_positive + false_negative) else None
    ticker_accuracy = ticker_hits / ticker_total if ticker_total else None

    return {
        "labelled": labelled,
        "scored": scored,
        "true_positive": true_positive,
        "false_positive": false_positive,
        "false_negative": false_negative,
        "precision": precision,
        "recall": recall,
        "ticker_accuracy": ticker_accuracy,
        "ticker_hits": ticker_hits,
        "ticker_labelled": ticker_total,
    }


def ablation_report(
    store: Store,
    extractor_a: str,
    extractor_b: str,
    channel: str = "news",
    labels: dict[str, dict] | None = None,
) -> dict:
    """The whole ablation: both extractors' numbers and the gap between them."""
    labels = labels or {}
    stats_a = extractor_stats(store, extractor_a, channel)
    stats_b = extractor_stats(store, extractor_b, channel)
    gap = agreement(store, extractor_a, extractor_b, channel)

    return {
        "channel": channel,
        "extractors": {
            extractor_a: stats_a.as_dict(),
            extractor_b: stats_b.as_dict(),
        },
        "agreement": gap.as_dict(),
        "labelled": {
            extractor_a: precision_recall(store, extractor_a, labels, channel),
            extractor_b: precision_recall(store, extractor_b, labels, channel),
        },
    }


def _percent(value: float | None) -> str:
    return "—" if value is None else f"{value * 100:.1f}%"


def _count(value: int, total: int) -> str:
    return f"{value}/{total}"


def render_label_score(report: dict) -> str:
    """One extractor against the hand-labelled sample, as a document.

    This is the half of the ablation that does not need a second model: a
    hand label says what a headline is, and the extractor is scored against
    it. The counts are printed next to every rate, because a rate over
    eleven labelled headlines is a different kind of number from a rate over
    eleven hundred and has to be read as one.
    """
    channel = report.get("channel", "news")
    extractor = report.get("extractor", "the extractor")
    scored = report.get("labelled", {})

    lines: list[str] = []
    add = lines.append

    add("# Catalyst Radar — extractor against the hand-labelled sample")
    add("")
    add(f"**Extractor:** {extractor}")
    add("")
    add(f"**Channel:** {channel}")
    add("")

    if not scored.get("labelled"):
        add(
            "No hand-labelled sample is committed yet, so precision and recall "
            "cannot be computed and are not reported."
        )
        add("")
        return "\n".join(lines) + "\n"

    labelled = scored["labelled"]
    positives = scored["true_positive"] + scored["false_negative"]

    add("## How it scored")
    add("")
    add("| | |")
    add("|---|---|")
    add(f"| Headlines labelled | {labelled} |")
    add(f"| Headlines scored | {scored['scored']} |")
    add(f"| True events in the sample | {positives} |")
    add("")
    add("| Judgement | Result |")
    add("|---|---|")
    add(f"| Precision — of the ones it called events, how many were | "
        f"{_percent(scored.get('precision'))} "
        f"({scored['true_positive']}/{scored['true_positive'] + scored['false_positive']}) |")
    add(f"| Recall — of the true events, how many it caught | "
        f"{_percent(scored.get('recall'))} "
        f"({scored['true_positive']}/{positives}) |")
    add(f"| Right company, when it is an event | "
        f"{_percent(scored.get('ticker_accuracy'))} "
        f"({_count(scored.get('ticker_hits', 0), scored.get('ticker_labelled', 0))}) |")
    add("")
    add(
        f"**Read the counts, not the percentages.** {positives} true events is a "
        "small sample: one headline being judged differently moves the rate by "
        "several points, so these numbers say whether the extractor is roughly "
        "right, not that it is right to the decimal place."
    )
    add("")
    return "\n".join(lines) + "\n"


def render_ablation(report: dict) -> str:
    """The ablation as a document."""
    channel = report["channel"]
    extractors = report["extractors"]
    names = list(extractors.keys())
    gap = report["agreement"]

    lines: list[str] = []
    add = lines.append

    add("# Catalyst Radar — extraction ablation")
    add("")
    add(
        "Two extractors, one corpus, one schema. This is what they do with the same "
        "text: how often they answered at all, how often the guards let them through, "
        "and how far apart they are on the sources both of them read."
    )
    add("")
    add(
        "Every rate is printed with the count it is a rate of. An agreement rate over "
        "three sources is not an agreement rate, and the denominators are shown so that "
        "nobody has to guess them."
    )
    add("")

    add(f"**Channel:** {channel}")
    add("")

    add("## What each extractor did")
    add("")
    add("| | " + " | ".join(names) + " |")
    add("|---|" + "---|" * len(names))
    rows = [
        ("Sources attempted", "attempted"),
        ("Answered", "answered"),
        ("Usable as events", "usable"),
        ("Judge: not an event", "not_relevant"),
        ("Rejected: ticker", "ticker_rejected"),
        ("Rejected: quotation", "quote_rejected"),
        ("Unusable reply", "errors"),
        ("Said 'unclear' about the direction", "unclear_direction"),
    ]
    for label, key in rows:
        add(f"| {label} | " + " | ".join(str(extractors[n][key]) for n in names) + " |")
    add("| Schema-validity rate | " + " | ".join(
        _percent(extractors[n]["schema_validity_rate"]) for n in names) + " |")
    add("| Guard-acceptance rate | " + " | ".join(
        _percent(extractors[n]["guard_acceptance_rate"]) for n in names) + " |")
    add("")

    add("## How far apart they are")
    add("")
    if not gap["pairs"]:
        add(
            "There is nothing to compare yet: the two extractors have not both answered "
            "the same sources. The ablation needs at least one source that both read."
        )
        add("")
        add(
            "**This report does not pick a winner.** It measures the gap between two "
            "models reading the same text. Which one the system uses has to follow from "
            "that measurement — and if the gap is small, that is a finding about the "
            "task, not a reason to pick the one that scored higher."
        )
        add("")
        return "\n".join(lines) + "\n"

    add(f"**Sources both answered:** {gap['pairs']}")
    add("")
    add("| Judgement | Agreement | Count |")
    add("|---|---|---|")
    add(f"| Is this an event at all | {_percent(gap['relevance_rate'])} | "
        f"{_count(gap['relevance_agree'], gap['pairs'])} |")
    add(f"| Which company | {_percent(gap['ticker_rate'])} | "
        f"{_count(gap['ticker_agree'], gap['ticker_both'])} |")
    add(f"| What kind of event | {_percent(gap['event_type_rate'])} | "
        f"{_count(gap['event_type_agree'], gap['event_type_both'])} |")
    add(f"| Which direction | {_percent(gap['direction_rate'])} | "
        f"{_count(gap['direction_agree'], gap['direction_both'])} |")
    add(f"| All three at once | {_percent(gap['full_rate'])} | "
        f"{_count(gap['full_agree'], gap['full_comparable'])} |")
    add("")

    if gap["ticker_one_only"]:
        add(
            f"On {gap['ticker_one_only']} of the {gap['pairs']} shared sources, exactly one "
            "of the two named a company. Those are counted separately above rather than "
            "folded into the agreement rate, because agreement is not defined where only "
            "one model answered."
        )
        add("")

    if gap["direction_kappa"] is None:
        add(
            "The agreement-beyond-chance figure is undefined here: the two models split "
            "the sources in a way where chance agreement is 1.0. There is nothing to "
            "correct for, and nothing to report."
        )
    else:
        add(
            f"Agreement beyond chance on the direction call: κ = {gap['direction_kappa']:.3f}. "
            "Chance agreement is what two models that know nothing of each other would "
            "produce on the same split; the gap between the two numbers is the part of "
            "the agreement that means something."
        )
    add("")

    add("## Against the hand-labelled sample")
    add("")
    labelled = report["labelled"]
    any_labels = any(entry.get("labelled") for entry in labelled.values())
    if not any_labels:
        add(
            "No hand-labelled sample is committed yet, so precision and recall cannot be "
            "computed and are not reported. They are scored automatically as soon as one "
            "exists — a JSONL file of `{\"source_key\": ..., \"relevant\": true, "
            "\"ticker\": \"AAPL\"}` lines."
        )
        add("")
    else:
        add("| | " + " | ".join(names) + " |")
        add("|---|" + "---|" * len(names))
        add("| Labelled sources | " + " | ".join(
            str(labelled[n]["labelled"]) for n in names) + " |")
        add("| Scored | " + " | ".join(str(labelled[n]["scored"]) for n in names) + " |")
        add("| Precision | " + " | ".join(
            _percent(labelled[n].get("precision")) for n in names) + " |")
        add("| Recall | " + " | ".join(
            _percent(labelled[n].get("recall")) for n in names) + " |")
        add("| Right company, when it is an event | " + " | ".join(
            _percent(labelled[n].get("ticker_accuracy")) for n in names) + " |")
        add("")

    add(
        "**This report does not pick a winner.** It measures the gap between two models "
        "reading the same text. Which one the system uses has to follow from that "
        "measurement — and if the gap is small, that is a finding about the task, not a "
        "reason to pick the one that scored higher."
    )
    add("")
    return "\n".join(lines) + "\n"
