import json

import pytest

from catalyst_radar.config import load_settings
from catalyst_radar.corpus import (
    export_corpus,
    export_extractions,
    import_corpus,
    import_extractions,
)
from catalyst_radar.storage import Article, ExtractionRecord, Store

HEADLINE = "Apple beats earnings estimates as iPhone sales rise"
EXTRACTOR = "gemini:gemini-3.8-flash"


@pytest.fixture
def settings(tmp_path):
    (tmp_path / "config").mkdir()
    (tmp_path / "config" / "settings.yaml").write_text(
        "user_agent: test\n"
        "universe_file: config/universe.txt\n"
        "corpus_file: corpus/headlines.jsonl\n"
        "storage:\n"
        "  db_path: data/catalyst.sqlite\n",
        encoding="utf-8",
    )
    (tmp_path / "config" / "universe.txt").write_text(
        "# as-of: 2026-12-05\nAAPL\tApple Inc.\n", encoding="utf-8"
    )
    return load_settings(tmp_path / "config" / "settings.yaml")


def test_the_corpus_round_trips(settings):
    path = settings.root / "corpus" / "headlines.jsonl"

    with Store(settings.db_path()) as store:
        run_id = store.start_run()
        store.insert_article(
            Article(
                title=HEADLINE,
                url="https://news.google.com/rss/articles/x",
                domain="Reuters",
                source="google_news",
                published_at="2026-12-05T10:00:00+00:00",
            ),
            run_id,
        )
        first = export_corpus(store, path)

    assert first["written"] == 1
    assert path.exists()

    # A fresh store, rebuilt from the file.
    with Store(settings.db_path()) as store:
        store.conn.execute("DELETE FROM articles")
        store.conn.commit()
        second = import_corpus(store, path)

        assert second["imported"] == 1
        row = store.conn.execute("SELECT * FROM articles").fetchone()
        assert row["title"] == HEADLINE
        assert row["domain"] == "Reuters"
        assert row["published_at"] == "2026-12-05T10:00:00+00:00"


def test_exporting_twice_does_not_duplicate(settings):
    path = settings.root / "corpus" / "headlines.jsonl"

    with Store(settings.db_path()) as store:
        run_id = store.start_run()
        store.insert_article(
            Article(title=HEADLINE, url="https://x", source="google_news"), run_id
        )
        export_corpus(store, path)
        again = export_corpus(store, path)

    assert again["written"] == 0
    lines = [line for line in path.read_text(encoding="utf-8").splitlines() if line]
    assert len(lines) == 1


def test_a_syndicated_copy_keeps_its_link_to_the_original(settings):
    path = settings.root / "corpus" / "headlines.jsonl"

    with Store(settings.db_path()) as store:
        run_id = store.start_run()
        store.insert_article(
            Article(title=HEADLINE, url="https://x", source="google_news"), run_id
        )
        store.insert_article(
            Article(
                title="Apple beats earnings estimates as iPhone sales jump",
                url="https://y",
                source="google_news",
            ),
            run_id,
        )
        export_corpus(store, path)

    records = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]
    syndicated = [r for r in records if r["duplicate_of"]]
    assert len(syndicated) == 1
    assert syndicated[0]["duplicate_of"] != syndicated[0]["title_hash"]


def test_importing_a_missing_file_is_harmless(settings):
    path = settings.root / "corpus" / "missing.jsonl"
    with Store(settings.db_path()) as store:
        result = import_corpus(store, path)
    assert result["imported"] == 0


# --------------------------------------------------------------- extractions


def seed_extraction(store, run_id, title, ticker="AAPL"):
    """One headline, one extraction row."""
    _, _ = store.insert_article(
        Article(title=title, url="https://x", source="google_news"), run_id
    )
    article = store.conn.execute(
        "SELECT id FROM articles ORDER BY id DESC LIMIT 1"
    ).fetchone()
    store.insert_extraction(
        ExtractionRecord(
            source_kind="news",
            source_id=article["id"],
            extractor=EXTRACTOR,
            relevant=True,
            ticker=ticker,
            event_type="earnings",
            direction="positive",
            confidence=0.8,
            quoted_sentence="Apple beats earnings estimates",
            summary="Apple beat expectations.",
        )
    )
    return article["id"]


def test_the_extraction_record_round_trips(settings):
    path = settings.root / "corpus" / "extractions.jsonl"

    with Store(settings.db_path()) as store:
        run_id = store.start_run()
        seed_extraction(store, run_id, HEADLINE)
        first = export_extractions(store, path)

    assert first["written"] == 1

    with Store(settings.db_path()) as store:
        store.conn.execute("DELETE FROM extractions")
        store.conn.commit()
        second = import_extractions(store, path)

    assert second["imported"] == 1
    with Store(settings.db_path()) as store:
        row = store.conn.execute("SELECT * FROM extractions").fetchone()
        assert row["ticker"] == "AAPL"
        assert row["event_type"] == "earnings"
        assert row["direction"] == "positive"
        assert row["confidence"] == pytest.approx(0.8)
        assert row["quoted_sentence"] == "Apple beats earnings estimates"


def test_the_extraction_record_is_keyed_by_source_and_extractor(settings):
    path = settings.root / "corpus" / "extractions.jsonl"

    with Store(settings.db_path()) as store:
        run_id = store.start_run()
        seed_extraction(store, run_id, HEADLINE)
        export_extractions(store, path)
        again = export_extractions(store, path)

    assert again["written"] == 0
    lines = [line for line in path.read_text(encoding="utf-8").splitlines() if line]
    assert len(lines) == 1
    record = json.loads(lines[0])
    assert record["extractor"] == EXTRACTOR
    assert record["source_key"] == record["source_key"].strip()
    assert record["source_kind"] == "news"


def test_a_row_for_a_headline_that_is_not_in_the_store_is_skipped(settings):
    path = settings.root / "corpus" / "extractions.jsonl"

    with Store(settings.db_path()) as store:
        run_id = store.start_run()
        seed_extraction(store, run_id, HEADLINE)
        export_extractions(store, path)

    # A fresh store that has never seen the headline.
    with Store(settings.db_path()) as store:
        store.conn.execute("DELETE FROM articles")
        store.conn.execute("DELETE FROM extractions")
        store.conn.commit()
        result = import_extractions(store, path)

    assert result["imported"] == 0
    assert result["orphans"] == 1


def test_a_rerun_skips_the_headlines_that_were_already_read(settings):
    """The point of the whole file: a second run must not re-read old news."""
    path = settings.root / "corpus" / "extractions.jsonl"

    with Store(settings.db_path()) as store:
        run_id = store.start_run()
        seed_extraction(store, run_id, HEADLINE)
        export_extractions(store, path)

    # A different store, as a fresh checkout would have: different row ids,
    # the same headlines.
    with Store(settings.db_path()) as store:
        store.conn.execute("DELETE FROM articles")
        store.conn.execute("DELETE FROM extractions")
        store.conn.commit()
        import_corpus(store, settings.root / "corpus" / "headlines.jsonl")
        import_extractions(store, path)

        pending = store.pending_articles(EXTRACTOR)
        assert pending == [], "a headline with an extraction row must not be pending"

        # A headline that arrived after the last run is pending.
        store.insert_article(
            Article(
                title="Nvidia announces a new chip for data centres",
                url="https://y",
                source="google_news",
            ),
            store.start_run(),
        )
        pending = store.pending_articles(EXTRACTOR)
        assert len(pending) == 1
        assert pending[0]["title"] == "Nvidia announces a new chip for data centres"


def test_the_two_extractors_produce_two_records_for_one_headline(settings):
    path = settings.root / "corpus" / "extractions.jsonl"

    with Store(settings.db_path()) as store:
        run_id = store.start_run()
        article_id = seed_extraction(store, run_id, HEADLINE)
        store.insert_extraction(
            ExtractionRecord(
                source_kind="news",
                source_id=article_id,
                extractor="hf-local:Qwen",
                relevant=False,
                guard_status="not_relevant",
            )
        )
        export_extractions(store, path)

    records = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]
    assert len(records) == 2
    assert {record["extractor"] for record in records} == {EXTRACTOR, "hf-local:Qwen"}
