import pytest

from catalyst_radar.dedupe import (
    is_market_data_widget,
    is_near_duplicate,
    jaccard,
    normalize_title,
    significant_tokens,
    title_hash,
    token_signature,
)


def test_normalize_strips_punctuation_and_case():
    assert normalize_title("Acme Corp. Announces $2.5B Deal!") == "acme corp announces 2 5b deal"


def test_title_hash_ignores_punctuation_and_case():
    assert title_hash("Acme Corp wins") == title_hash("acme  corp, wins.")


def test_title_hash_differs_for_different_headlines():
    assert title_hash("Acme Corp wins") != title_hash("Beta Ltd loses")


def test_significant_tokens_drop_stopwords_and_short_words():
    tokens = significant_tokens("The Acme Corp is up on Wall Street")
    assert "the" not in tokens
    assert "is" not in tokens
    assert "acme" in tokens
    assert "wall" in tokens


def test_token_signature_is_order_independent():
    a = token_signature("Acme Corp Beta Ltd acquisition")
    b = token_signature("Beta Ltd acquisition Acme Corp")
    assert a == b


def test_token_signature_differs_for_different_stories():
    assert token_signature("Acme Corp Beta Ltd") != token_signature("Cox Industries revenue")


def test_jaccard_is_symmetric_and_bounded():
    a = "acme corp beta"
    b = "acme corp gamma"
    assert jaccard(a, b) == jaccard(b, a)
    assert 0.0 <= jaccard(a, b) <= 1.0
    assert jaccard(a, "") == 0.0


def test_near_duplicate_detects_a_syndicated_copy():
    a = " ".join(significant_tokens("Acme Corp agrees to acquire Beta Ltd for 2.5 billion"))
    b = " ".join(significant_tokens("Acme Corp agrees to acquire Beta Ltd in 2.5 billion cash"))
    assert is_near_duplicate(a, b)


def test_near_duplicate_does_not_fire_on_unrelated_stories():
    a = " ".join(significant_tokens("Acme Corp agrees to acquire Beta Ltd for 2.5 billion"))
    b = " ".join(significant_tokens("Cox Industries reports quarterly revenue decline"))
    assert not is_near_duplicate(a, b)


# Every one of these was a real false positive from the first collection: a
# generated quote page that shares a template with every other quote page.
@pytest.mark.parametrize(
    "title",
    [
        "Visa Inc. (V) Options Chain - Yahoo Finance",
        "IBM Dec 2026 247.500 put (IBM261211P00247500) Stock Price, News, Quote & History",
        "C6587944 Bond Profile: Coupon and Redemption",
        "WFC6587962 Bond Yield and Price — FINRA:WFC6587962",
        "UBER Dec 2026 62.000 call (UBER261204C00062000) Interactive Stock Chart - Yahoo Finance",
        "PlebDreke | Market Data & Trends | Blockworks Intel",
    ],
)
def test_market_data_widgets_are_recognised(title):
    assert is_market_data_widget(title)


@pytest.mark.parametrize(
    "title",
    [
        "Bank of America investors question Moynihan's future as CEO - WSJ",
        "3M Expands AWS Partnership to Accelerate Enterprise AI Transformation",
        "California attorney general issues subpoena to Nvidia over chip sales to China",
        "Nvidia CEO Jensen Huang tells lawmakers he didn't believe Alice Huang was Chinese spy",
        "Form 4 Intel Corporation For: 5 December By Investing.com",
    ],
)
def test_real_news_is_not_mistaken_for_a_widget(title):
    assert not is_market_data_widget(title)
