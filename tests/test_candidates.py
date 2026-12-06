from catalyst_radar.candidates import (
    AMBIGUOUS_TICKERS,
    fold,
    load_aliases,
    match_candidates,
    name_forms,
)
from catalyst_radar.config import UniverseEntry

UNIVERSE = [
    UniverseEntry(ticker="AAPL", name="Apple Inc."),
    UniverseEntry(ticker="AMZN", name="Amazon"),
    UniverseEntry(ticker="GOOGL", name="Alphabet Inc."),
    UniverseEntry(ticker="GOOG", name="Alphabet Inc."),
    UniverseEntry(ticker="KO", name="Coca-Cola Company"),
    UniverseEntry(ticker="LOW", name="Lowe's"),
    UniverseEntry(ticker="MMM", name="3M"),
    UniverseEntry(ticker="T", name="AT&T"),
    UniverseEntry(ticker="TSLA", name="Tesla, Inc."),
    UniverseEntry(ticker="UBER", name="Uber"),
    UniverseEntry(ticker="V", name="Visa Inc."),
]

ALIASES = {"GOOGL": ["Google"], "GOOG": ["Google"]}


def test_a_company_name_is_matched():
    candidates = match_candidates("Apple beats earnings estimates", UNIVERSE)
    assert [c.ticker for c in candidates] == ["AAPL"]


def test_the_legal_suffix_is_dropped():
    assert "apple" in name_forms("Apple Inc.")
    assert "coca cola" in name_forms("Coca-Cola Company")


def test_an_alias_is_matched():
    candidates = match_candidates("Google unveils a new model", UNIVERSE, ALIASES)
    assert {c.ticker for c in candidates} == {"GOOG", "GOOGL"}


def test_both_share_classes_are_kept():
    candidates = match_candidates("Google unveils a new model", UNIVERSE, ALIASES)
    assert len(candidates) == 2


def test_an_ambiguous_ticker_is_not_matched_on_its_own():
    # "low" is a common word and LOW is Lowe's.
    candidates = match_candidates("Oil hits a low on Wall Street", UNIVERSE)
    assert candidates == []
    assert "LOW" in AMBIGUOUS_TICKERS


def test_a_two_letter_ticker_is_not_matched_on_its_own():
    # "C" is Citigroup, "V" is Visa, "T" is AT&T — none of them is matched
    # from a stray letter in the text.
    assert match_candidates("C V T were mentioned", UNIVERSE) == []


def test_a_name_that_merges_with_a_word_still_matches():
    candidates = match_candidates("Amazon's quarterly profit doubles", UNIVERSE)
    assert [c.ticker for c in candidates] == ["AMZN"]


def test_a_company_name_with_an_aposthrope_matches_without_it():
    candidates = match_candidates("Lowes opens a new store", UNIVERSE)
    assert [c.ticker for c in candidates] == ["LOW"]


def test_a_false_candidate_is_still_a_candidate():
    # The point of the split: matching finds Uber, the extractor decides that
    # a kidnapping story is not a catalyst for Uber.
    candidates = match_candidates(
        "Framingham Uber driver charged with kidnapping", UNIVERSE
    )
    assert [c.ticker for c in candidates] == ["UBER"]


def test_a_number_is_not_split():
    candidates = match_candidates("3M settles environmental claims", UNIVERSE)
    assert [c.ticker for c in candidates] == ["MMM"]


def test_an_ampersand_name_matches():
    candidates = match_candidates("AT&T adds millions of subscribers", UNIVERSE)
    assert [c.ticker for c in candidates] == ["T"]


def test_text_with_no_company_returns_nothing():
    assert match_candidates("Interest rates are going up", UNIVERSE) == []
    assert match_candidates("", UNIVERSE) == []


def test_fold_drops_accents_and_punctuation():
    assert fold("Mondelēz International") == "mondelez international"
    assert fold("AT&T") == "at t"
    assert fold("Lowe's") == "lowes"


def test_aliases_are_read_from_a_file(tmp_path):
    path = tmp_path / "aliases.txt"
    path.write_text(
        "# a comment\nAAPL\tApple Computer\n\nTSLA\tTesla Motors\n",
        encoding="utf-8",
    )
    aliases = load_aliases(path)
    assert aliases["AAPL"] == ["Apple Computer"]
    assert aliases["TSLA"] == ["Tesla Motors"]
