"""The shared sample and the single-extractor label score.

Two things the A/B rests on: that both extractors read the *same* headlines,
and that one extractor can be scored against the hand labels without a second
model existing yet.
"""
from __future__ import annotations

import pytest

from catalyst_radar.config import load_settings
from catalyst_radar.eval.ablation import (
    load_labels,
    precision_recall,
    render_label_score,
)
from catalyst_radar.eval.sample import (
    draw_sample,
    labelled_subset,
    read_sample_keys,
    write_sample,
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


def seed(store, title, extractor, *, ticker="AAPL", relevant=True,
         status="pass"):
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
            source_kind="news",
            source_id=article["id"],
            extractor=extractor,
            relevant=relevant,
            ticker=ticker,
            company="Apple Inc." if ticker == "AAPL" else None,
            event_type="earnings",
            direction="positive",
            confidence=0.9,
            quoted_sentence=title,
            summary="Something happened.",
            guard_status=status,
        )
    )
    return article["title_hash"]


# --------------------------------------------------------------- the sample


def test_the_same_seed_draws_the_same_sample():
    keys = [f"hash-{i:04d}" for i in range(50)]

    first = draw_sample(keys, 10, seed=7)
    second = draw_sample(list(reversed(keys)), 10, seed=7)

    assert first == second


def test_a_different_seed_draws_a_different_sample():
    keys = [f"hash-{i:04d}" for i in range(50)]

    assert draw_sample(keys, 10, seed=7) != draw_sample(keys, 10, seed=8)


def test_the_sample_is_never_larger_than_the_pool():
    keys = [f"hash-{i:04d}" for i in range(5)]

    assert len(draw_sample(keys, 300, seed=1)) == 5


def test_a_sample_file_round_trips(tmp_path):
    rows = [("hash-1", "Apple beats earnings"), ("hash-2", "Tesla opens a plant")]
    path = tmp_path / "sample.txt"

    written = write_sample(path, rows)
    keys = read_sample_keys(path)

    assert written == 2
    assert keys == ["hash-1", "hash-2"]


def test_a_comment_line_in_a_sample_file_is_not_a_headline(tmp_path):
    path = tmp_path / "sample.txt"
    write_sample(path, [("hash-1", "Apple beats earnings")])
    with open(path, "a", encoding="utf-8") as handle:
        handle.write("# a note to the reader\n")

    assert read_sample_keys(path) == ["hash-1"]


def test_a_missing_sample_file_is_an_empty_sample_not_an_error(tmp_path):
    assert read_sample_keys(tmp_path / "nothing-here.txt") == []


def test_the_sample_is_drawn_from_what_the_extractor_actually_read(settings):
    """The pool is extractor A's readings, so both models answer the same text."""
    with Store(settings.db_path()) as store:
        seed(store, "Apple beats earnings", "gemini:x")
        seed(store, "Tesla opens a plant", "gemini:x")
        seed(store, "A headline nobody read", "gemini:other")

        read = store.read_articles("gemini:x")

    titles = {key: title for key, title in read}
    assert len(read) == 2
    assert "A headline nobody read" not in titles.values()


def test_a_failed_reading_is_not_part_of_the_pool(settings):
    """An error is not a reading, so it cannot be sampled."""
    with Store(settings.db_path()) as store:
        seed(store, "Broken reply", "gemini:x", status="invalid_json")
        seed(store, "A real answer", "gemini:x")

        read = store.read_articles("gemini:x")

    assert len(read) == 1
    assert read[0][1] == "A real answer"


def test_extracting_with_a_sample_reads_only_those_headlines(settings):
    """The second extractor reads the same headlines and no others."""
    with Store(settings.db_path()) as store:
        wanted = seed(store, "Apple beats earnings", "gemini:x")
        unwanted = seed(store, "Tesla opens a plant", "gemini:x")

        rows = store.pending_articles("hf-zero:y", article_keys=[wanted])

    assert [row["title_hash"] for row in rows] == [wanted]
    assert unwanted not in [row["title_hash"] for row in rows]


def test_a_sample_longer_than_the_binding_limit_still_works(settings):
    """SQLite caps how many parameters a statement may bind.

    A sample of a few thousand headlines would exceed the old limit of 999,
    so the keys are split into chunks and the results put back together.
    """
    with Store(settings.db_path()) as store:
        wanted = seed(store, "Apple beats earnings", "gemini:x")
        seed(store, "Tesla opens a plant", "gemini:x")

        # More keys than the chunk size, so the filter has to split.
        padding = [f"not-a-real-hash-{i:05d}" for i in range(1200)]
        rows = store.pending_articles(
            "hf-zero:y", article_keys=[wanted, *padding]
        )

    assert [row["title_hash"] for row in rows] == [wanted]


# ------------------------------------------------------- the labelled subset


def test_the_labelled_subset_keeps_the_sample_order():
    """The sample is already a seeded draw; drawing again inside it would not be."""
    keys = ["a", "b", "c", "d"]
    labels = {"b": {"relevant": True}, "d": {"relevant": False}}

    assert labelled_subset(keys, labels, 10) == ["b", "d"]


def test_a_headline_that_is_not_in_the_sample_is_not_picked():
    """A label for a headline outside the sample is not in this comparison."""
    keys = ["a", "b"]
    labels = {"a": {"relevant": True}, "zzz": {"relevant": True}}

    assert labelled_subset(keys, labels, 10) == ["a"]


def test_the_labelled_subset_is_never_larger_than_the_pool():
    keys = ["a", "b"]
    labels = {"a": {"relevant": True}, "b": {"relevant": True}}

    assert labelled_subset(keys, labels, 99) == ["a", "b"]


def test_a_labelled_subset_of_nothing_is_nothing():
    assert labelled_subset(["a"], {}, 10) == []
    assert labelled_subset(["a"], {"a": {}}, 0) == []


# ------------------------------------------------------- the label score


def test_an_extractor_is_scored_against_the_hand_labels(settings):
    with Store(settings.db_path()) as store:
        key = seed(store, "Apple beats earnings", "gemini:x")
        labels = {key: {"relevant": True, "ticker": "AAPL"}}

        scored = precision_recall(store, "gemini:x", labels)

    assert scored["labelled"] == 1
    assert scored["scored"] == 1
    assert scored["true_positive"] == 1
    assert scored["precision"] == pytest.approx(1.0)
    assert scored["recall"] == pytest.approx(1.0)


def test_a_false_positive_is_counted_as_one(settings):
    with Store(settings.db_path()) as store:
        key = seed(store, "Apple beats earnings", "gemini:x")
        labels = {key: {"relevant": False, "ticker": None}}

        scored = precision_recall(store, "gemini:x", labels)

    assert scored["false_positive"] == 1
    assert scored["precision"] == pytest.approx(0.0)


def test_the_label_score_carries_the_count_behind_every_rate(settings):
    with Store(settings.db_path()) as store:
        key = seed(store, "Apple beats earnings", "gemini:x")
        labels = {key: {"relevant": True, "ticker": "AAPL"}}

        report = {
            "channel": "news",
            "extractor": "gemini:x",
            "labelled": precision_recall(store, "gemini:x", labels),
        }
        text = render_label_score(report)

    assert "1/1" in text
    assert "Headlines labelled | 1" in text


def test_the_label_score_says_so_when_there_is_no_sample():
    report = {
        "channel": "news",
        "extractor": "gemini:x",
        "labelled": {},
    }
    text = render_label_score(report)

    assert "No hand-labelled sample" in text


def test_labels_are_read_from_a_jsonl_file(tmp_path):
    path = tmp_path / "labelled.jsonl"
    path.write_text(
        '{"source_key": "abc", "relevant": true, "ticker": "AAPL"}\n'
        "\n"
        '{"source_key": "def", "relevant": false}\n',
        encoding="utf-8",
    )

    labels = load_labels(path)

    assert set(labels) == {"abc", "def"}
    assert labels["abc"]["ticker"] == "AAPL"


def test_a_line_that_is_not_json_is_skipped_not_fatal(tmp_path):
    path = tmp_path / "labelled.jsonl"
    path.write_text('not json at all\n{"source_key": "abc"}\n', encoding="utf-8")

    assert set(load_labels(path)) == {"abc"}
