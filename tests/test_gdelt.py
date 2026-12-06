from catalyst_radar.entities import sec_ticker_candidates
from catalyst_radar.ingest.gdelt import build_query, pack_batches, parse_seendate, search_terms


def test_search_terms_use_the_name_and_the_ticker():
    assert search_terms("Apple Inc.", "AAPL") == ['"Apple Inc"', '"AAPL"']


def test_search_terms_drop_a_trailing_period():
    assert search_terms("Apple Inc.", "AAPL")[0] == '"Apple Inc"'


def test_search_terms_skip_ambiguous_single_word_tickers():
    terms = search_terms("Illumina Inc.", "IT")
    assert terms == ['"Illumina Inc"']


def test_pack_batches_respects_the_character_budget():
    per_company = [[f'"Company Number {i}"'] for i in range(60)]
    batches = pack_batches(per_company, max_chars=200)
    assert len(batches) > 1
    for batch in batches:
        assert len(" OR ".join(batch)) <= 200


def test_pack_batches_keeps_every_company():
    per_company = [[f'"Company {i}"'] for i in range(20)]
    batches = pack_batches(per_company, max_chars=100)
    flattened = [chunk for batch in batches for chunk in batch]
    assert len(flattened) == 20


def test_build_query_wraps_the_or_group_and_filters_language():
    query = build_query(['"Apple Inc"', '"AAPL"'], sourcelang="english")
    assert query.startswith('("Apple Inc" OR "AAPL")')
    assert query.endswith("sourcelang:english")


def test_build_query_without_a_language_filter():
    query = build_query(['"Apple Inc"'], sourcelang="")
    assert query == '("Apple Inc")'


def test_parse_seendate_converts_to_iso():
    assert parse_seendate("20261025T111500Z") == "2026-10-25T11:15:00+00:00"


def test_parse_seendate_handles_junk():
    assert parse_seendate("nonsense") is None
    assert parse_seendate(None) is None
    assert parse_seendate("") is None


def test_sec_ticker_candidates_cover_the_dot_and_hyphen_spellings():
    assert sec_ticker_candidates("BRK.B") == ["BRK.B", "BRK-B"]
    assert sec_ticker_candidates("AAPL") == ["AAPL"]
    assert sec_ticker_candidates("") == []
