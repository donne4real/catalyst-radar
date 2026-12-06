import json

import pytest

from catalyst_radar.config import load_settings
from catalyst_radar.extract.providers.base import ProviderResult
from catalyst_radar.extract.runner import extract_news, extraction_status
from catalyst_radar.storage import Article, Store

HEADLINE = "Apple beats earnings estimates as iPhone sales rise"
NOISE = "Framingham Uber driver charged with kidnapping"


class FakeExtractor:
    """Answers with a canned reply per headline."""

    name = "fake:test"

    def __init__(self, replies):
        self.replies = replies
        self.prompts = []

    def extract(self, prompt, system=None):
        self.prompts.append(prompt)
        for marker, payload in self.replies.items():
            if marker in prompt:
                return ProviderResult(ok=True, text=json.dumps(payload))
        return ProviderResult(ok=False, error="no canned reply")


@pytest.fixture
def settings(tmp_path):
    (tmp_path / "config").mkdir()
    (tmp_path / "config" / "settings.yaml").write_text(
        "user_agent: test\n"
        "universe_file: config/universe.txt\n"
        "storage:\n"
        "  db_path: data/catalyst.sqlite\n",
        encoding="utf-8",
    )
    (tmp_path / "config" / "universe.txt").write_text(
        "# as-of: 2026-12-05\nAAPL\tApple Inc.\nAMZN\tAmazon\nUBER\tUber\n",
        encoding="utf-8",
    )
    return load_settings(tmp_path / "config" / "settings.yaml")


def seed(store, run_id, *titles):
    for title in titles:
        store.insert_article(
            Article(
                title=title,
                url="https://news.google.com/rss/articles/x",
                source="google_news",
                published_at="2026-12-05T10:00:00+00:00",
            ),
            run_id,
        )


def test_a_relevant_headline_becomes_a_usable_row(settings):
    replies = {
        "Apple beats": {
            "relevant": True,
            "ticker": "AAPL",
            "event_type": "earnings",
            "direction": "positive",
            "confidence": 0.9,
            "quoted_sentence": "Apple beats earnings estimates",
            "summary": "Apple beat expectations.",
        }
    }
    with Store(settings.db_path()) as store:
        run_id = store.start_run()
        seed(store, run_id, HEADLINE)

        stats = extract_news(settings, store, FakeExtractor(replies))

        assert stats.attempted == 1
        assert stats.relevant == 1
        assert stats.usable == 1
        assert stats.guard_rejected == 0

        row = store.conn.execute("SELECT * FROM extractions").fetchone()
        assert row["ticker"] == "AAPL"
        assert row["event_type"] == "earnings"
        assert row["direction"] == "positive"
        assert row["guard_status"] == "pass"
        assert row["source_kind"] == "news"


def test_an_invented_ticker_is_rejected_by_the_guard(settings):
    replies = {
        "Apple beats": {
            "relevant": True,
            "ticker": "TSLA",
            "event_type": "earnings",
            "quoted_sentence": "Apple beats earnings estimates",
            "summary": "s",
        }
    }
    with Store(settings.db_path()) as store:
        run_id = store.start_run()
        seed(store, run_id, HEADLINE)

        stats = extract_news(settings, store, FakeExtractor(replies))

        assert stats.usable == 0
        assert stats.guard_rejected == 1
        row = store.conn.execute("SELECT * FROM extractions").fetchone()
        assert row["guard_status"] == "ticker_rejected"
        assert "TSLA" in row["guard_reason"]


def test_a_quotation_that_is_not_in_the_source_is_rejected(settings):
    replies = {
        "Apple beats": {
            "relevant": True,
            "ticker": "AAPL",
            "event_type": "earnings",
            "quoted_sentence": "Nvidia beats earnings estimates",
            "summary": "s",
        }
    }
    with Store(settings.db_path()) as store:
        run_id = store.start_run()
        seed(store, run_id, HEADLINE)

        stats = extract_news(settings, store, FakeExtractor(replies))

        assert stats.usable == 0
        assert stats.guard_rejected == 1
        row = store.conn.execute("SELECT * FROM extractions").fetchone()
        assert row["guard_status"] == "quote_rejected"


def test_the_candidate_companies_are_put_in_the_prompt(settings):
    replies = {
        "Apple beats": {
            "relevant": True,
            "ticker": "AAPL",
            "quoted_sentence": "Apple beats earnings estimates",
            "summary": "s",
        }
    }
    with Store(settings.db_path()) as store:
        run_id = store.start_run()
        seed(store, run_id, HEADLINE)
        extractor = FakeExtractor(replies)

        extract_news(settings, store, extractor)

        prompt = extractor.prompts[0]
        assert "AAPL" in prompt
        assert "Apple Inc." in prompt
        assert HEADLINE in prompt


def test_a_headline_with_no_candidate_gets_the_market_wide_prompt(settings):
    with Store(settings.db_path()) as store:
        run_id = store.start_run()
        seed(store, run_id, "Fed raises interest rates again")
        extractor = FakeExtractor({
            "Fed raises": {
                "relevant": True,
                "ticker": None,
                "event_type": "macro",
                "direction": "negative",
                "confidence": 0.7,
                "quoted_sentence": "Fed raises interest rates",
                "summary": "Rates up.",
            }
        })

        stats = extract_news(settings, store, extractor)

        assert stats.usable == 1
        assert "market-wide" in extractor.prompts[0]


def test_running_twice_does_not_duplicate_rows(settings):
    replies = {
        "Apple beats": {
            "relevant": True,
            "ticker": "AAPL",
            "quoted_sentence": "Apple beats earnings estimates",
            "summary": "s",
        }
    }
    with Store(settings.db_path()) as store:
        run_id = store.start_run()
        seed(store, run_id, HEADLINE)

        extract_news(settings, store, FakeExtractor(replies))
        stats = extract_news(settings, store, FakeExtractor(replies))

        assert stats.attempted == 0
        count = store.conn.execute("SELECT COUNT(*) FROM extractions").fetchone()[0]
        assert count == 1


def test_two_extractors_produce_two_rows_for_the_same_headline(settings):
    replies = {
        "Apple beats": {
            "relevant": True,
            "ticker": "AAPL",
            "quoted_sentence": "Apple beats earnings estimates",
            "summary": "s",
        }
    }

    class Second(FakeExtractor):
        name = "fake:second"

    with Store(settings.db_path()) as store:
        run_id = store.start_run()
        seed(store, run_id, HEADLINE)

        extract_news(settings, store, FakeExtractor(replies))
        extract_news(settings, store, Second(replies))

        rows = store.conn.execute(
            "SELECT extractor FROM extractions ORDER BY extractor"
        ).fetchall()
        assert [r["extractor"] for r in rows] == ["fake:second", "fake:test"]


def test_a_syndicated_copy_is_not_read_twice(settings):
    replies = {
        "Apple beats": {
            "relevant": True,
            "ticker": "AAPL",
            "quoted_sentence": "Apple beats earnings estimates",
            "summary": "s",
        }
    }
    with Store(settings.db_path()) as store:
        run_id = store.start_run()
        seed(store, run_id, HEADLINE)
        # A syndicated copy of the same story.
        store.insert_article(
            Article(
                title="Apple beats earnings estimates as iPhone sales jump",
                url="https://news.google.com/rss/articles/y",
                source="google_news",
                published_at="2026-12-05T11:00:00+00:00",
            ),
            run_id,
        )

        stats = extract_news(settings, store, FakeExtractor(replies))

        assert stats.attempted == 1


def test_a_failed_attempt_does_not_stop_the_item_being_tried_again(settings):
    replies = {
        "Apple beats": {
            "relevant": True,
            "ticker": "AAPL",
            "quoted_sentence": "Apple beats earnings estimates",
            "summary": "s",
        }
    }
    with Store(settings.db_path()) as store:
        run_id = store.start_run()
        seed(store, run_id, HEADLINE)

        first = extract_news(settings, store, FakeExtractor({}))
        assert first.errors == 1

        second = extract_news(settings, store, FakeExtractor(replies))
        assert second.attempted == 1
        assert second.usable == 1

        row = store.conn.execute("SELECT * FROM extractions").fetchone()
        assert row["guard_status"] == "pass"
        assert row["ticker"] == "AAPL"


def test_the_status_view_counts_each_extractor(settings):
    replies = {
        "Apple beats": {
            "relevant": True,
            "ticker": "AAPL",
            "quoted_sentence": "Apple beats earnings estimates",
            "summary": "s",
        }
    }
    with Store(settings.db_path()) as store:
        run_id = store.start_run()
        seed(store, run_id, HEADLINE)
        extract_news(settings, store, FakeExtractor(replies))

        rows = extraction_status(store)

        assert len(rows) == 1
        assert rows[0]["extractor"] == "fake:test"
        assert rows[0]["rows"] == 1
        assert rows[0]["passed"] == 1
