import pytest

from catalyst_radar.ingest.google_news import (
    build_query,
    parse_feed,
    parse_pubdate,
    split_title,
)

FEED = """<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0"><channel>
  <title>News</title>
  <item>
    <title>Apple Fans Wish Company Went Further With New Product Line - Bloomberg.com</title>
    <link>https://news.google.com/rss/articles/abc123</link>
    <pubDate>Sat, 05 Dec 2026 20:00:00 GMT</pubDate>
    <source url="https://www.bloomberg.com">Bloomberg.com</source>
    <description>Some summary text</description>
  </item>
  <item>
    <title>Interest rates - what they mean for you</title>
    <link>https://news.google.com/rss/articles/def456</link>
    <pubDate>Sat, 05 Dec 2026 19:30:00 GMT</pubDate>
    <source url="https://www.ft.com">Financial Times</source>
  </item>
</channel></rss>"""


def test_build_query_wraps_the_or_group_and_adds_the_window():
    query = build_query(['"Apple Inc"', '"AAPL"'], when="1d")
    assert query == '("Apple Inc" OR "AAPL") when:1d'


def test_split_title_removes_a_publisher_prefix():
    headline, publisher = split_title(
        "Apple Fans Wish Company Went Further - Bloomberg.com", "Bloomberg.com"
    )
    assert headline == "Apple Fans Wish Company Went Further"
    assert publisher == "Bloomberg.com"


def test_split_title_keeps_a_hyphen_that_is_not_the_publisher():
    headline, publisher = split_title(
        "Interest rates - what they mean for you", "Financial Times"
    )
    assert headline == "Interest rates - what they mean for you"
    assert publisher == "Financial Times"


def test_split_title_handles_a_title_with_no_suffix():
    headline, publisher = split_title("Plain headline", "Reuters")
    assert headline == "Plain headline"
    assert publisher == "Reuters"


def test_parse_pubdate_converts_to_iso():
    assert parse_pubdate("Sat, 05 Dec 2026 20:00:00 GMT") == "2026-12-05T20:00:00+00:00"


def test_parse_pubdate_handles_junk():
    assert parse_pubdate("not a date") is None
    assert parse_pubdate(None) is None


def test_parse_feed_extracts_items():
    items = parse_feed(FEED)
    assert len(items) == 2
    assert items[0]["title"] == "Apple Fans Wish Company Went Further With New Product Line"
    assert items[0]["publisher"] == "Bloomberg.com"
    assert items[0]["url"].startswith("https://news.google.com/")
    assert items[0]["published_at"] == "2026-12-05T20:00:00+00:00"


def test_parse_feed_survives_broken_xml():
    assert parse_feed("not xml at all <<<") == []
