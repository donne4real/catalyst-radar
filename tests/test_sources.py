"""Source weights and outlet coverage."""
from __future__ import annotations

from pathlib import Path

from catalyst_radar.config import project_root
from catalyst_radar.coverage import StoryArticle, cluster_stories
from catalyst_radar.sources import (
    AGGREGATOR,
    MAJOR_OUTLET,
    PRESS_RELEASE,
    load_tiers,
    normalise,
    source_weight,
)


def test_a_publisher_name_is_normalised():
    assert normalise("Yahoo! Finance Canada") == "yahoo finance canada"
    assert normalise("24/7 Wall St.") == "24 7 wall st"
    assert normalise("") == ""


def test_an_unknown_publisher_gets_the_aggregator_weight():
    assert source_weight("Shattered.io", {}) == AGGREGATOR
    assert source_weight("", {}) == AGGREGATOR


def test_a_listed_publisher_matches_exactly():
    tiers = {"reuters": PRESS_RELEASE, "cnbc": MAJOR_OUTLET}
    assert source_weight("Reuters", tiers) == PRESS_RELEASE
    assert source_weight("CNBC", tiers) == MAJOR_OUTLET


def test_a_listed_publisher_matches_inside_a_longer_one():
    tiers = {"yahoo finance": MAJOR_OUTLET, "investing com": MAJOR_OUTLET}
    assert source_weight("Yahoo Finance UK", tiers) == MAJOR_OUTLET
    assert source_weight("Investing.com Nigeria", tiers) == MAJOR_OUTLET


def test_the_longest_match_wins():
    tiers = {"reuters": AGGREGATOR, "reuters supply": PRESS_RELEASE}
    assert source_weight("Reuters Supply Chain", tiers) == PRESS_RELEASE


def test_the_shipped_tier_file_loads_and_covers_the_outlets():
    tiers = load_tiers(project_root() / "config" / "source_tiers.txt")
    assert tiers, "the tier file should not be empty"
    assert source_weight("Reuters", tiers) == PRESS_RELEASE
    assert source_weight("CNBC", tiers) == MAJOR_OUTLET
    assert source_weight("Yahoo Finance", tiers) == MAJOR_OUTLET
    # Something nobody has checked stays at the aggregator weight.
    assert source_weight("A Blog Nobody Vetted", tiers) == AGGREGATOR


def test_a_missing_tier_file_is_not_an_error(tmp_path: Path):
    assert load_tiers(tmp_path / "nope.txt") == {}


# --------------------------------------------------------------- coverage

def _article(identifier, day, tokens, domain, tickers=("AAPL",), duplicate_of=None):
    return StoryArticle(
        id=identifier,
        day=day,
        tokens=tokens,
        domain=domain,
        tickers=frozenset(tickers),
        duplicate_of=duplicate_of,
    )


def test_the_same_story_from_two_outlets_is_one_story():
    articles = [
        _article(1, "2026-12-01", "apple beats earnings estimates", "Wire One"),
        _article(2, "2026-12-01", "apple beats earnings estimates", "Wire Two"),
    ]
    clusters = cluster_stories(articles)
    assert clusters[1] == {"Wire One", "Wire Two"}
    assert clusters[2] == {"Wire One", "Wire Two"}


def test_different_stories_stay_apart():
    articles = [
        _article(1, "2026-12-01", "apple beats earnings estimates", "Wire One"),
        _article(2, "2026-12-01", "nvidia unveils a new chip", "Wire Two"),
    ]
    clusters = cluster_stories(articles)
    assert clusters[1] == {"Wire One"}
    assert clusters[2] == {"Wire Two"}


def test_stories_about_different_companies_stay_apart():
    articles = [
        _article(1, "2026-12-01", "beats earnings estimates profit", "Wire One", ("AAPL",)),
        _article(2, "2026-12-01", "beats earnings estimates profit", "Wire Two", ("MSFT",)),
    ]
    clusters = cluster_stories(articles)
    assert clusters[1] == {"Wire One"}
    assert clusters[2] == {"Wire Two"}


def test_a_story_outside_the_window_is_not_merged():
    articles = [
        _article(1, "2026-12-01", "apple beats earnings estimates", "Wire One"),
        _article(2, "2026-12-20", "apple beats earnings estimates", "Wire Two"),
    ]
    clusters = cluster_stories(articles)
    assert clusters[1] == {"Wire One"}
    assert clusters[2] == {"Wire Two"}


def test_a_syndicated_copy_is_merged_even_with_different_words():
    articles = [
        _article(1, "2026-12-01", "apple beats earnings estimates", "Wire One"),
        _article(2, "2026-12-01", "totally different wording here", "Wire Two", duplicate_of=1),
    ]
    clusters = cluster_stories(articles)
    assert clusters[1] == {"Wire One", "Wire Two"}


def test_a_story_nobody_repeated_still_counts_itself():
    articles = [_article(1, "2026-12-01", "solo story", "Wire One")]
    clusters = cluster_stories(articles)
    assert clusters[1] == {"Wire One"}
