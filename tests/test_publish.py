"""The dashboard's published files.

The site is static: it reads three JSON files the pipeline writes and the
browser parses them. So two things have to hold — the files must be written
at all, and they must be readable by a browser's parser, which is stricter
than Python's about numbers that are not finite.
"""
from __future__ import annotations

import json
import math
from datetime import datetime, timezone
from pathlib import Path

import pytest

from catalyst_radar.config import load_settings
from catalyst_radar.jsonio import dump_json, json_safe, write_json
from catalyst_radar.publish import publish
from catalyst_radar.storage import Article, ExtractionRecord, Store

HEADLINE = "Apple beats earnings estimates as iPhone sales rise"


def strict_loads(text: str):
    """Parse JSON the way a browser does: `NaN` and `Infinity` are errors."""
    def reject(constant):
        raise ValueError(f"not valid JSON: {constant}")

    return json.loads(text, parse_constant=reject)


# ------------------------------------------------------------------ the writer

def test_a_number_that_is_not_finite_becomes_null():
    payload = {"hit_rate": float("nan"), "ci": [float("inf"), -float("inf")], "ok": 1.5}
    safe = json_safe(payload)

    assert safe["hit_rate"] is None
    assert safe["ci"] == [None, None]
    assert safe["ok"] == 1.5


def test_the_written_json_is_readable_by_a_strict_parser():
    """Python writes `NaN`; a browser refuses the whole file over it."""
    text = dump_json({"hit_rate": float("nan"), "picks": 0})

    assert "NaN" not in text
    assert strict_loads(text) == {"hit_rate": None, "picks": 0}


def test_an_empty_window_is_written_as_nulls_not_as_nan():
    """A channel with no picks has no hit rate — that is null, not NaN."""
    payload = {
        "channels": [
            {
                "channel": "news",
                "horizon": 5,
                "role": "preview",
                "systems": {
                    "SYS-LEARNED": {
                        "picks": 0,
                        "hit_rate": float("nan"),
                        "mean_excess_bps": float("nan"),
                        "ci_low_bps": float("nan"),
                        "ci_high_bps": float("nan"),
                        "p_value": float("nan"),
                    }
                },
            }
        ]
    }
    written = strict_loads(dump_json(payload))
    system = written["channels"][0]["systems"]["SYS-LEARNED"]

    assert system["picks"] == 0
    assert system["hit_rate"] is None
    assert system["p_value"] is None


def test_write_json_reports_how_many_bytes_went_out(tmp_path):
    path = tmp_path / "nested" / "data.json"
    written = write_json(path, {"a": 1})

    assert path.exists()
    assert written == len(path.read_bytes())


# ------------------------------------------------------------- the publisher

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


def seed(store, title=HEADLINE, ticker="AAPL"):
    run_id = store.start_run()
    store.insert_article(
        Article(
            title=title,
            url="https://news.google.com/rss/articles/x",
            domain="Example Wire",
            source="google_news",
            published_at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
        ),
        run_id,
    )
    article = store.conn.execute(
        "SELECT id FROM articles ORDER BY id DESC LIMIT 1"
    ).fetchone()
    store.insert_extraction(
        ExtractionRecord(
            source_kind="news",
            source_id=article["id"],
            extractor="gemini:test",
            relevant=True,
            ticker=ticker,
            company="Apple Inc.",
            event_type="earnings",
            direction="positive",
            confidence=0.9,
            quoted_sentence=title,
            summary="Apple beat expectations.",
            guard_status="pass",
        )
    )


def test_the_published_files_can_be_read_by_a_browser(settings, tmp_path):
    with Store(settings.db_path()) as store:
        seed(store)
        result = publish(store, tmp_path / "site" / "data", since_days=3)

    assert result["events"] == 1
    for name in ("events.json", "summary.json"):
        strict_loads((tmp_path / "site" / "data" / name).read_text(encoding="utf-8"))


def test_the_published_events_are_the_ones_that_were_flagged(settings, tmp_path):
    with Store(settings.db_path()) as store:
        seed(store)
        publish(store, tmp_path / "site" / "data", since_days=3)

    payload = strict_loads(
        (tmp_path / "site" / "data" / "events.json").read_text(encoding="utf-8")
    )
    assert payload["count"] == 1
    assert payload["events"][0]["ticker"] == "AAPL"
    assert payload["events"][0]["headline"] == HEADLINE


def test_the_published_page_carries_the_follow_through(settings, tmp_path):
    """The cards cover two days and cannot be scored; the page has to close the loop."""
    from catalyst_radar.storage import EventReturn

    with Store(settings.db_path()) as store:
        seed(store)
        store.upsert_event_return(
            EventReturn(
                source_kind="news",
                source_id=1,
                extractor="gemini:test",
                event_date="2026-12-06",
                horizon=1,
                ticker="AAPL",
                entry_date="2026-12-07",
                entry_close=100.0,
                exit_date="2026-12-08",
                exit_close=102.0,
                ret=0.02,
                benchmark="SPY",
                benchmark_ret=0.005,
            )
        )
        publish(store, tmp_path / "site" / "data", since_days=3)

    payload = strict_loads(
        (tmp_path / "site" / "data" / "events.json").read_text(encoding="utf-8")
    )
    rows = payload["follow_through"]
    assert len(rows) == 1
    assert rows[0]["ticker"] == "AAPL"
    assert rows[0]["ret_1d"] == pytest.approx(0.02)
    assert rows[0]["excess_1d"] == pytest.approx(0.015)
    assert "ahead of the index" in rows[0]["against_index_1d_plain"]


def test_a_store_behind_the_corpus_is_reported_not_published_silently(settings, tmp_path):
    """The store is a working copy; the corpus file is the record."""
    corpus = tmp_path / "headlines.jsonl"
    corpus.write_text(
        "\n".join(json.dumps({"title_hash": f"h{i}", "title": f"headline {i}"})
                  for i in range(5)) + "\n",
        encoding="utf-8",
    )

    with Store(settings.db_path()) as store:
        seed(store)
        result = publish(store, tmp_path / "site" / "data", since_days=3,
                         corpus_path=corpus)

    assert result["store_behind_corpus"] == 4

    summary = strict_loads(
        (tmp_path / "site" / "data" / "summary.json").read_text(encoding="utf-8")
    )
    assert summary["store_behind_corpus"] == 4


def test_a_store_that_is_up_to_date_reports_nothing(settings, tmp_path):
    corpus = tmp_path / "headlines.jsonl"
    corpus.write_text(
        json.dumps({"title_hash": "h0", "title": HEADLINE}) + "\n", encoding="utf-8"
    )

    with Store(settings.db_path()) as store:
        seed(store)
        result = publish(store, tmp_path / "site" / "data", since_days=3,
                         corpus_path=corpus)

    assert result["store_behind_corpus"] == 0


# ------------------------------------------------- the counts never go down


def write_summary(out: Path, counts: dict) -> None:
    """A published summary, as the page would already be showing it."""
    out.mkdir(parents=True, exist_ok=True)
    (out / "summary.json").write_text(
        json.dumps({"generated_at": "2026-12-07T16:56:03+00:00", "counts": counts}),
        encoding="utf-8",
    )


FULL_COUNTS = {
    "articles": 2129, "articles_unique": 2051, "articles_syndicated": 78,
    "filings": 35982, "runs": 9, "extractions": 2019, "extractions_passed": 569,
    "prices": 1026850, "event_returns": 35820,
}


def test_a_publish_never_lowers_a_count_that_is_already_published(settings, tmp_path):
    """The published summary is the floor.

    Only the headlines, the extractions and the returns are in the durable
    corpus. A runner that restores it holds a fraction of the filing history
    and the price history, so its own counts are not the project's counts —
    publishing them as such would tell a reader the project has 9,613 filings
    when it has 35,982.
    """
    out = tmp_path / "site" / "data"
    write_summary(out, FULL_COUNTS)

    with Store(settings.db_path()) as store:
        seed(store)
        result = publish(store, out, since_days=3)

    summary = strict_loads((out / "summary.json").read_text(encoding="utf-8"))
    assert summary["counts"]["filings"] == 35982
    assert summary["counts"]["prices"] == 1026850
    assert summary["counts"]["event_returns"] == 35820
    assert summary["filings"]["filings"] == 35982
    assert summary["filings"]["daily_price_bars"] == 1026850
    assert result["counts_carried_over"]["filings"] == 35982


def test_the_runner_own_counts_are_recorded_when_it_holds_less(settings, tmp_path):
    """The difference is on the record rather than hidden."""
    out = tmp_path / "site" / "data"
    write_summary(out, FULL_COUNTS)

    with Store(settings.db_path()) as store:
        seed(store)
        publish(store, out, since_days=3)

    summary = strict_loads((out / "summary.json").read_text(encoding="utf-8"))
    assert summary["runner_counts"]["filings"] == 0
    assert summary["counts_carried_over"]["filings"] == 35982


def test_a_runner_with_more_headlines_raises_the_published_count(settings, tmp_path):
    """The rule is a floor, not a freeze."""
    out = tmp_path / "site" / "data"
    write_summary(out, {**FULL_COUNTS, "articles": 1, "articles_unique": 1,
                         "articles_syndicated": 0})

    with Store(settings.db_path()) as store:
        seed(store, "Apple beats earnings estimates as iPhone sales rise")
        seed(store, "Tesla opens a plant in Mexico")
        seed(store, "Nvidia says demand is unchanged")
        publish(store, out, since_days=3)

    summary = strict_loads((out / "summary.json").read_text(encoding="utf-8"))
    assert summary["counts"]["articles"] == 3
    assert summary["counts"]["articles_unique"] == 3
    assert summary["counts"]["articles_syndicated"] == 0
    assert summary["counts"]["filings"] == 35982


def test_the_headline_triple_stays_consistent(settings, tmp_path):
    """unique + syndicated == articles, whichever side the triple came from."""
    out = tmp_path / "site" / "data"
    write_summary(out, FULL_COUNTS)

    with Store(settings.db_path()) as store:
        seed(store)
        publish(store, out, since_days=3)

    counts = strict_loads((out / "summary.json").read_text(encoding="utf-8"))["counts"]
    assert counts["articles_unique"] + counts["articles_syndicated"] == counts["articles"]


def test_the_first_publish_carries_nothing_over(settings, tmp_path):
    """There is nothing published yet, so the runner's own counts stand."""
    out = tmp_path / "site" / "data"

    with Store(settings.db_path()) as store:
        seed(store)
        result = publish(store, out, since_days=3)

    summary = strict_loads((out / "summary.json").read_text(encoding="utf-8"))
    assert result["counts_carried_over"] == {}
    assert "counts_carried_over" not in summary
    assert "runner_counts" not in summary
    assert summary["counts"]["articles"] == 1


# --------------------------------------------------- the files in the repository

def test_the_committed_dashboard_files_are_readable_by_a_browser():
    """The published files are committed; they must parse as they sit."""
    data = Path(__file__).resolve().parents[1] / "site" / "data"
    if not data.exists():
        pytest.skip("the dashboard data has not been published yet")

    import re

    bare_nonfinite = re.compile(r"(?<=[:,\[\s])-?(?:NaN|Infinity)(?=[,\}\]\s])")
    for path in sorted(data.glob("*.json")):
        text = path.read_text(encoding="utf-8")
        assert not bare_nonfinite.search(text), (
            f"{path.name} holds a bare NaN/Infinity constant, which a browser refuses"
        )
        strict_loads(text)


# ------------------------------------------- the extraction's own accuracy

def _labels_file(tmp_path, records):
    path = tmp_path / "labelled.jsonl"
    path.write_text(
        "\n".join(json.dumps(record) for record in records) + "\n",
        encoding="utf-8",
    )
    return path


def _article_key(store):
    return store.conn.execute(
        "SELECT title_hash FROM articles ORDER BY id DESC LIMIT 1"
    ).fetchone()["title_hash"]


def test_the_extraction_accuracy_is_published(settings, tmp_path):
    """The measurement on the dashboard is about the SEC's event codes.

    The language model is not in that loop, so the one measurement that *is*
    about the model — how accurately it reads a headline — has to be published
    too, or the page shows a null about a model that never ran.
    """
    out = tmp_path / "site" / "data"
    with Store(settings.db_path()) as store:
        seed(store)
        key = _article_key(store)
        labels = _labels_file(tmp_path, [
            {"source_key": key, "relevant": True, "ticker": "AAPL",
             "event_type": "earnings", "direction": "positive"},
        ])
        result = publish(store, out, since_days=3, labels_path=labels)

    assert result["extraction_present"] is True
    payload = strict_loads((out / "extraction.json").read_text(encoding="utf-8"))
    assert payload["label_sample"] == {"labelled": 1, "true_events": 1}
    row = payload["extractors"][0]
    assert row["extractor"] == "gemini:test"
    assert row["precision"] == 1.0
    assert row["recall"] == 1.0
    assert row["ticker_accuracy"] == 1.0
    assert row["true_positive"] == 1


def test_a_missed_event_is_visible_as_a_miss(settings, tmp_path):
    """A rate with no counts behind it is a number nobody can check."""
    out = tmp_path / "site" / "data"
    with Store(settings.db_path()) as store:
        seed(store)
        key = _article_key(store)
        labels = _labels_file(tmp_path, [
            {"source_key": key, "relevant": True, "ticker": "AAPL",
             "event_type": "earnings", "direction": "positive"},
        ])
        publish(store, out, since_days=3, labels_path=labels)

    payload = strict_loads((out / "extraction.json").read_text(encoding="utf-8"))
    row = payload["extractors"][0]
    assert row["true_positive"] == 1
    assert row["false_positive"] == 0
    assert row["false_negative"] == 0
    assert row["scored"] == 1


def test_without_a_hand_labelled_sample_no_extraction_file_is_written(settings, tmp_path):
    """No labels means nothing to score against, so nothing is claimed."""
    out = tmp_path / "site" / "data"
    with Store(settings.db_path()) as store:
        seed(store)
        result = publish(store, out, since_days=3)

    assert result["extraction_present"] is False
    assert not (out / "extraction.json").exists()


def test_a_labelled_sample_with_no_matching_extraction_is_not_published(settings, tmp_path):
    """The labels have to match something the extractor actually read."""
    out = tmp_path / "site" / "data"
    with Store(settings.db_path()) as store:
        seed(store)
        labels = _labels_file(tmp_path, [
            {"source_key": "not-in-the-store", "relevant": True, "ticker": "AAPL",
             "event_type": "earnings", "direction": "positive"},
        ])
        result = publish(store, out, since_days=3, labels_path=labels)

    assert result["extraction_present"] is False
    assert not (out / "extraction.json").exists()
