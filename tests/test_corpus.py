import json

import pytest

from catalyst_radar.config import load_settings
from catalyst_radar.corpus import export_corpus, import_corpus
from catalyst_radar.storage import Article, Store

HEADLINE = "Apple beats earnings estimates as iPhone sales rise"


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
