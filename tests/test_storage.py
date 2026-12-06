from catalyst_radar.storage import Article, Filing, Store


def make_store(tmp_path):
    return Store(tmp_path / "test.sqlite")


def test_article_is_new_then_exact_duplicate(tmp_path):
    with make_store(tmp_path) as store:
        article = Article(title="Acme Corp agrees to acquire Beta Ltd", url="https://x.test/1")
        row_id, status = store.insert_article(article, "run-1")
        assert status == "new"
        again, status_again = store.insert_article(article, "run-1")
        assert status_again == "exact_duplicate"
        assert again == row_id


def test_exact_duplicate_is_caught_across_punctuation(tmp_path):
    with make_store(tmp_path) as store:
        store.insert_article(Article(title="Acme Corp wins", url="https://x.test/1"), "r")
        _, status = store.insert_article(
            Article(title="acme  corp, wins.", url="https://y.test/2"), "r"
        )
        assert status == "exact_duplicate"


def test_syndicated_copy_is_stored_but_flagged(tmp_path):
    with make_store(tmp_path) as store:
        store.insert_article(
            Article(
                title="Acme Corp agrees to acquire Beta Ltd for 2.5 billion",
                url="https://a.test/1",
            ),
            "r",
        )
        row_id, status = store.insert_article(
            Article(
                title="Acme Corp agrees to acquire Beta Ltd in 2.5 billion cash",
                url="https://b.test/2",
            ),
            "r",
        )
        assert status == "near_duplicate"

        counts = store.counts()
        assert counts["articles"] == 2
        assert counts["articles_unique"] == 1
        assert counts["articles_syndicated"] == 1

        row = store.conn.execute(
            "SELECT duplicate_of FROM articles WHERE id = ?", (row_id,)
        ).fetchone()
        assert row["duplicate_of"] is not None


def test_unrelated_headline_is_not_a_duplicate(tmp_path):
    with make_store(tmp_path) as store:
        store.insert_article(
            Article(
                title="Acme Corp agrees to acquire Beta Ltd for 2.5 billion",
                url="https://a.test/1",
            ),
            "r",
        )
        _, status = store.insert_article(
            Article(
                title="Cox Industries reports quarterly revenue decline",
                url="https://b.test/2",
            ),
            "r",
        )
        assert status == "new"


def test_filing_insert_is_idempotent(tmp_path):
    with make_store(tmp_path) as store:
        filing = Filing(
            accession_number="0000320193-25-000123",
            cik="320193",
            form="8-K",
            filing_date="2025-06-01",
            ticker="AAPL",
            items="1.01",
            event_type="mna",
        )
        _, is_new = store.insert_filing(filing, "r")
        assert is_new
        _, is_new_again = store.insert_filing(filing, "r")
        assert not is_new_again
        assert store.counts()["filings"] == 1


def test_market_data_widget_is_filtered_before_it_is_stored(tmp_path):
    with make_store(tmp_path) as store:
        row_id, status = store.insert_article(
            Article(
                title="IBM Dec 2026 247.500 put (IBM261211P00247500) Stock Price, News, Quote & History",
                url="https://finance.yahoo.com/quote/IBM",
            ),
            "r",
        )
        assert status == "filtered"
        assert row_id == 0
        assert store.counts()["articles"] == 0


def test_run_lifecycle_is_recorded(tmp_path):
    with make_store(tmp_path) as store:
        run_id = store.start_run("run-x")
        store.finish_run(run_id, articles_new=5, articles_dupes=2, filings_new=3, notes="test")
        row = store.conn.execute(
            "SELECT * FROM runs WHERE run_id = ?", (run_id,)
        ).fetchone()
        assert row["articles_new"] == 5
        assert row["articles_dupes"] == 2
        assert row["filings_new"] == 3
        assert row["finished_at"]
        assert row["notes"] == "test"


def test_recent_reads_exclude_syndicated_copies(tmp_path):
    with make_store(tmp_path) as store:
        store.insert_article(Article(title="Acme Corp Beta Ltd acquisition", url="https://a.test/1"), "r")
        store.insert_article(Article(title="Acme Corp Beta Ltd acquisition deal", url="https://b.test/2"), "r")
        recent = store.recent_articles()
        assert len(recent) == 1
