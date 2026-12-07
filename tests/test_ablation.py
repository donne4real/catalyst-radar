"""The ablation — two extractors, one corpus, one schema.

The report's job is to measure the gap between two models reading the same
text. These tests check the things that would make that gap meaningless if
they were wrong: the denominators, the treatment of a model that declines to
answer, and the rule that an error is not a disagreement.
"""
from __future__ import annotations

import pytest

from catalyst_radar.config import load_settings
from catalyst_radar.eval.ablation import (
    ablation_report,
    agreement,
    cohen_kappa,
    extractor_stats,
    load_labels,
    precision_recall,
    render_ablation,
)
from catalyst_radar.storage import Article, ExtractionRecord, Store


@pytest.fixture
def settings(tmp_path):
    (tmp_path / "config").mkdir()
    (tmp_path / "config" / "settings.yaml").write_text(
        "user_agent: test\nuniverse_file: config/universe.txt\n",
        encoding="utf-8",
    )
    (tmp_path / "config" / "universe.txt").write_text(
        "# as-of: 2026-12-05\nAAPL\tApple Inc.\n", encoding="utf-8"
    )
    return load_settings(tmp_path / "config" / "settings.yaml")


def seed(store, title, extractor, *, ticker="AAPL", direction="positive",
         event_type="earnings", relevant=True, status="pass", source_kind="news"):
    """One extractor's answer about one headline."""
    run_id = store.start_run()
    store.insert_article(
        Article(
            title=title,
            url="https://news.google.com/rss/articles/x",
            domain="Example Wire",
            source="google_news",
            published_at="2026-12-06T14:00:00+00:00",
        ),
        run_id,
    )
    article = store.conn.execute(
        "SELECT id, title_hash FROM articles ORDER BY id DESC LIMIT 1"
    ).fetchone()
    store.insert_extraction(
        ExtractionRecord(
            source_kind=source_kind,
            source_id=article["id"],
            extractor=extractor,
            relevant=relevant,
            ticker=ticker,
            company="Apple Inc." if ticker == "AAPL" else None,
            event_type=event_type,
            direction=direction,
            confidence=0.9,
            quoted_sentence=title,
            summary="Something happened.",
            guard_status=status,
        )
    )
    return article["title_hash"]


def test_each_extractor_is_counted_on_its_own_rows(settings):
    with Store(settings.db_path()) as store:
        seed(store, "Apple beats earnings", "gemini:x")
        seed(store, "Apple beats earnings", "hf-zero:y")
        seed(store, "Tesla announces a plant", "gemini:x", ticker="TSLA")

        a = extractor_stats(store, "gemini:x")
        b = extractor_stats(store, "hf-zero:y")

    assert a.attempted == 2
    assert a.answered == 2
    assert a.usable == 2
    assert b.attempted == 1


def test_a_reply_that_could_not_be_parsed_is_not_an_answer(settings):
    with Store(settings.db_path()) as store:
        seed(store, "Broken reply", "gemini:x", status="invalid_json")

        stats = extractor_stats(store, "gemini:x")

    assert stats.attempted == 1
    assert stats.answered == 0
    assert stats.errors == 1
    assert stats.schema_validity_rate == 0.0
    assert stats.guard_acceptance_rate is None


def test_the_guard_outcomes_are_counted_by_reason(settings):
    with Store(settings.db_path()) as store:
        seed(store, "Passes", "gemini:x", status="pass")
        seed(store, "Set aside", "gemini:x", status="not_relevant", relevant=False)
        seed(store, "Wrong ticker", "gemini:x", status="ticker_rejected")
        seed(store, "Fabricated quote", "gemini:x", status="quote_rejected")

        stats = extractor_stats(store, "gemini:x")

    assert stats.usable == 1
    assert stats.not_relevant == 1
    assert stats.ticker_rejected == 1
    assert stats.quote_rejected == 1
    assert stats.guard_breakdown["quote_rejected"] == 1
    assert stats.guard_acceptance_rate == pytest.approx(1 / 4)


def test_agreement_is_measured_over_the_sources_both_answered(settings):
    with Store(settings.db_path()) as store:
        seed(store, "Shared", "gemini:x")
        seed(store, "Shared", "hf-zero:y")
        seed(store, "Only A read this", "gemini:x")

        gap = agreement(store, "gemini:x", "hf-zero:y")

    assert gap.pairs == 1


def test_an_error_is_not_a_disagreement(settings):
    """A model that failed to answer has not disagreed with anyone."""
    with Store(settings.db_path()) as store:
        seed(store, "Shared", "gemini:x")
        seed(store, "Shared", "hf-zero:y", status="invalid_schema")

        gap = agreement(store, "gemini:x", "hf-zero:y")

    assert gap.pairs == 0


def test_a_model_that_declines_a_direction_is_not_counted_as_a_disagreement(settings):
    with Store(settings.db_path()) as store:
        seed(store, "Shared", "gemini:x", direction="positive")
        seed(store, "Shared", "hf-zero:y", direction="unclear")

        gap = agreement(store, "gemini:x", "hf-zero:y")

    assert gap.pairs == 1
    assert gap.direction_both == 0
    assert gap.direction_rate is None


def test_the_ticker_agreement_denominator_is_the_sources_both_named_a_company(settings):
    with Store(settings.db_path()) as store:
        seed(store, "Same", "gemini:x", ticker="AAPL")
        seed(store, "Same", "hf-zero:y", ticker="AAPL")
        seed(store, "One only", "gemini:x", ticker="AAPL")
        seed(store, "One only", "hf-zero:y", ticker=None)

        gap = agreement(store, "gemini:x", "hf-zero:y")

    assert gap.pairs == 2
    assert gap.ticker_both == 1
    assert gap.ticker_agree == 1
    assert gap.ticker_one_only == 1
    assert gap.ticker_rate == pytest.approx(1.0)


def test_the_agreement_rate_is_never_reported_without_its_count(settings):
    with Store(settings.db_path()) as store:
        seed(store, "Shared", "gemini:x")
        seed(store, "Shared", "hf-zero:y")

        report = ablation_report(store, "gemini:x", "hf-zero:y")
        text = render_ablation(report)

    assert "1/1" in text
    assert "**Sources both answered:** 1" in text


def test_the_report_says_so_when_there_is_nothing_to_compare(settings):
    with Store(settings.db_path()) as store:
        seed(store, "Only A", "gemini:x")

        report = ablation_report(store, "gemini:x", "hf-zero:y")
        text = render_ablation(report)

    assert report["agreement"]["pairs"] == 0
    assert "nothing to compare" in text


def test_kappa_is_undefined_when_chance_agreement_is_total():
    """A statistic that cannot be defined must not be printed as a number.

    When both models gave the same label on every source, chance agreement
    is 1.0 and the denominator of the formula is zero.
    """
    assert cohen_kappa([("positive", "positive"), ("positive", "positive")]) is None
    assert cohen_kappa([]) is None


def test_kappa_is_zero_when_the_two_never_agree():
    pairs = [("positive", "negative"), ("negative", "positive")]
    assert cohen_kappa(pairs) == pytest.approx(-1.0)


def test_kappa_is_one_when_the_two_always_agree_and_split_evenly():
    pairs = [("positive", "positive"), ("negative", "negative")]
    assert cohen_kappa(pairs) == pytest.approx(1.0)


def test_precision_and_recall_are_scored_against_the_labels(settings):
    with Store(settings.db_path()) as store:
        key = seed(store, "Real event", "gemini:x", relevant=True)
        seed(store, "Not an event", "gemini:x", relevant=False)

        labels = {
            key: {"source_key": key, "relevant": True, "ticker": "AAPL"},
        }
        result = precision_recall(store, "gemini:x", labels)

    assert result["labelled"] == 1
    assert result["scored"] == 1
    assert result["precision"] == pytest.approx(1.0)
    assert result["recall"] == pytest.approx(1.0)
    assert result["ticker_accuracy"] == pytest.approx(1.0)


def test_without_a_labelled_sample_nothing_is_scored(settings):
    with Store(settings.db_path()) as store:
        seed(store, "Real event", "gemini:x")

        result = precision_recall(store, "gemini:x", {})

    assert result["labelled"] == 0
    assert "no hand-labelled sample" in result["note"]


def test_the_labels_file_is_read_and_bad_lines_are_skipped(tmp_path):
    path = tmp_path / "labels.jsonl"
    path.write_text(
        '{"source_key": "abc", "relevant": true}\n'
        "not json at all\n"
        "\n"
        '{"relevant": true}\n',
        encoding="utf-8",
    )

    labels = load_labels(path)

    assert list(labels) == ["abc"]


def test_the_report_does_not_pick_a_winner(settings):
    with Store(settings.db_path()) as store:
        seed(store, "Shared", "gemini:x")
        seed(store, "Shared", "hf-zero:y")

        text = render_ablation(ablation_report(store, "gemini:x", "hf-zero:y"))

    assert "does not pick a winner" in text
