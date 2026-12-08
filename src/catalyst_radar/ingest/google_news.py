"""Google News RSS ingestion — a second headline source.

Why a second source: GDELT's DOC API enforces a rate limit that is stricter
and less predictable than its documentation suggests — a run of a few hundred
queries from one address reliably starts getting HTTP 429 even at a
respectful request spacing. A collector that depends on one free endpoint is
one throttle away from collecting nothing, so this source exists to keep the
corpus growing.

Differences from GDELT worth knowing:

* It is RSS, not JSON, and returns a redirect link rather than the publisher's
  own URL.
* Its titles are prefixed with the publisher ("Headline text - Reuters"), so
  the prefix is stripped before the title is stored.
* Its history is bounded by the `when:` operator, not by an API limit.
"""
from __future__ import annotations

import email.utils
import re
import time
import xml.etree.ElementTree as ET
from datetime import datetime, timezone

import requests

from ..config import Settings, UniverseEntry
from ..storage import Article, Store

GOOGLE_NEWS_RSS = "https://news.google.com/rss/search"

# "Headline text - Publisher" — the publisher suffix is stripped when it
# matches the feed's own <source> element.
TITLE_SUFFIX_RE = re.compile(r"\s+-\s+(?P<publisher>[^-]{2,60})$")


def build_query(terms: list[str], when: str = "1d") -> str:
    """A Google News query string for one batch of search terms."""
    joined = " OR ".join(terms)
    return f"({joined}) when:{when}"


def split_title(title: str, source: str | None) -> tuple[str, str | None]:
    """Return `(headline, publisher)` with the publisher prefix removed."""
    match = TITLE_SUFFIX_RE.search(title or "")
    if not match:
        return (title or "").strip(), source
    publisher = match.group("publisher").strip()
    headline = title[: match.start()].strip()
    # Only strip when it really is the publisher — a headline may legitimately
    # contain a hyphen ("Interest rates - what they mean for you").
    if source and publisher.lower() != source.lower():
        return (title or "").strip(), source
    return headline, source or publisher


def parse_pubdate(value: str | None) -> str | None:
    if not value:
        return None
    try:
        dt = email.utils.parsedate_to_datetime(value)
    except (TypeError, ValueError):
        return None
    if dt is None:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc).isoformat()


def parse_feed(xml_text: str) -> list[dict]:
    """Parse a Google News RSS document into article dicts."""
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError:
        return []

    out: list[dict] = []
    for item in root.findall(".//item"):
        raw_title = (item.findtext("title") or "").strip()
        link = (item.findtext("link") or "").strip()
        if not raw_title or not link:
            continue
        source_el = item.find("source")
        publisher = (source_el.text or "").strip() if source_el is not None else None
        headline, publisher = split_title(raw_title, publisher)
        out.append(
            {
                "title": headline,
                "url": link,
                "publisher": publisher,
                "published_at": parse_pubdate(item.findtext("pubDate")),
            }
        )
    return out


def fetch_feed(query: str, session: requests.Session, when: str = "1d",
               retries: int = 3) -> list[dict]:
    """Fetch and parse one Google News RSS query."""
    params = {"q": query, "hl": "en-US", "gl": "US", "ceid": "US:en"}
    headers = {"User-Agent": "CatalystRadar/0.1 (leyeajibola@gmail.com)"}
    last_error = "unknown"
    for attempt in range(retries):
        try:
            resp = session.get(GOOGLE_NEWS_RSS, params=params, headers=headers, timeout=60)
            if resp.status_code == 200:
                articles = parse_feed(resp.text)
                if articles:
                    return articles
                last_error = "feed parsed but contained no items"
            else:
                last_error = f"HTTP {resp.status_code}"
        except requests.RequestException as exc:
            last_error = str(exc)
        time.sleep(3 * (attempt + 1))
    raise RuntimeError(f"Google News query failed after {retries} attempts: {last_error}")


def ingest_google_news(
    universe: list[UniverseEntry],
    settings: Settings,
    store: Store,
    run_id: str,
    session: requests.Session | None = None,
    limit: int | None = None,
    when: str | None = None,
    collection: str = "daily",
    progress=None,
) -> dict:
    """Collect headlines for every watched company from Google News."""
    session = session or requests.Session()
    google_news = settings.raw.get("google_news", {})
    when = when or google_news.get("when", "1d")
    max_chars = int(google_news.get("query_max_chars", 200))
    min_interval = float(google_news.get("min_interval_seconds", 1.0))

    entries = universe[:limit] if limit else universe
    seen_names: set[str] = set()
    per_company: list[list[str]] = []
    for entry in entries:
        terms = [f'"{entry.name}"'] if entry.name else [f'"{entry.ticker}"']
        key = terms[0]
        if key in seen_names:
            continue
        seen_names.add(key)
        per_company.append(terms)

    from .gdelt import pack_batches  # same packing rule as the GDELT source

    stats = {"queries": 0, "articles_seen": 0, "articles_new": 0, "syndicated": 0}
    last_request = 0.0
    for batch in pack_batches(per_company, max_chars):
        query = build_query(batch, when=when)
        gap = time.monotonic() - last_request
        if gap < min_interval:
            time.sleep(min_interval - gap)
        last_request = time.monotonic()
        try:
            articles = fetch_feed(query, session, when=when)
        except Exception as exc:
            stats.setdefault("errors", []).append(str(exc)[:200])
            continue
        stats["queries"] += 1
        stats["articles_seen"] += len(articles)
        for raw in articles:
            article = Article(
                title=raw["title"],
                url=raw["url"],
                domain=raw.get("publisher"),
                source="google_news",
                language="english",
                published_at=raw.get("published_at"),
                collection=collection,
            )
            _, status = store.insert_article(article, run_id)
            if status == "new":
                stats["articles_new"] += 1
            elif status == "near_duplicate":
                stats["syndicated"] += 1
            elif status == "filtered":
                stats["filtered"] = stats.get("filtered", 0) + 1
        if progress:
            progress(f"  Google News query {stats['queries']}: {len(articles)} headlines "
                     f"({stats['articles_new']} new)")
    return stats
