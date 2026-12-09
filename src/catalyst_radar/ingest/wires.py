"""Primary press-release wire RSS ingestion (GlobeNewswire + FDA).

Google News RSS is great for mega-caps, but small-cap contracts, Phase 2/3
clinical readouts, and FDA approvals break first on primary newswires — often
carrying the exact exchange ticker tag right in the title or description
(e.g. `(NASDAQ: HIMS)`, `(NYSE: RKLB)`).

Every feed here is free and keyless. Items are deduplicated and stored into
`articles` alongside Google News so the standard extraction and Action Board
pipelines process them seamlessly.
"""
from __future__ import annotations

import email.utils
import re
import time
import xml.etree.ElementTree as ET
from dataclasses import asdict, dataclass
from datetime import datetime, timezone

import requests

from ..config import Settings
from ..dedupe import is_market_data_widget
from ..entities import TickerMap
from ..storage import Article, Store

DEFAULT_WIRE_FEEDS: tuple[tuple[str, str, str], ...] = (
    (
        "globenewswire_earnings",
        "GlobeNewswire",
        "https://www.globenewswire.com/RssFeed/subjectcode/13-Earnings%20Releases%20And%20Operating%20Results/feedTitle/GlobeNewswire%20-%20Earnings%20Releases%20And%20Operating%20Results",
    ),
    (
        "globenewswire_mna",
        "GlobeNewswire",
        "https://www.globenewswire.com/RssFeed/subjectcode/27-Mergers%20and%20Acquisitions/feedTitle/GlobeNewswire%20-%20Mergers%20and%20Acquisitions",
    ),
    (
        "globenewswire_clinical",
        "GlobeNewswire",
        "https://www.globenewswire.com/RssFeed/subjectcode/25-Clinical%20Study/feedTitle/GlobeNewswire%20-%20Clinical%20Study",
    ),
    (
        "globenewswire_contracts",
        "GlobeNewswire",
        "https://www.globenewswire.com/RssFeed/subjectcode/14-Contracts/feedTitle/GlobeNewswire%20-%20Contracts",
    ),
    (
        "fda_press",
        "FDA",
        "https://www.fda.gov/about-fda/contact-fda/stay-informed/rss-feeds/press-releases/rss.xml",
    ),
)

# Match `(NASDAQ: HIMS)`, `(NYSE: RKLB)`, `(NYSE American: XYZ)`, `Nasdaq: ABCD`
_EXCHANGE_TICKER_RE = re.compile(
    r"\b(?:NASDAQ|NYSE(?:\s+American|\s+Arca)?|AMEX|CBOE)\s*[:\-]\s*([A-Z]{1,5}(?:[.-][A-Z])?)\b",
    re.I,
)


@dataclass
class WireStats:
    feeds_ok: int = 0
    feeds_failed: int = 0
    seen: int = 0
    inserted: int = 0
    duplicates: int = 0
    tickers_tagged: int = 0

    def as_dict(self) -> dict:
        return asdict(self)


def extract_exchange_tickers(text: str, ticker_map: TickerMap | None = None) -> list[str]:
    """Pull explicit US exchange ticker mentions like `(NASDAQ: HIMS)` from wire text."""
    found: list[str] = []
    seen: set[str] = set()
    for match in _EXCHANGE_TICKER_RE.finditer(text or ""):
        sym = match.group(1).upper()
        if sym in seen:
            continue
        if ticker_map is not None and sym not in ticker_map:
            continue
        seen.add(sym)
        found.append(sym)
    return found


def _parse_pubdate(value: str | None) -> str | None:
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


def parse_wire_feed(
    xml_text: str,
    *,
    publisher: str,
    source_name: str,
    ticker_map: TickerMap | None = None,
) -> list[dict]:
    """Parse an RSS/Atom press-release feed into clean article dicts."""
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError:
        return []

    out: list[dict] = []
    for item in root.findall(".//item"):
        title = (item.findtext("title") or "").strip()
        link = (item.findtext("link") or "").strip()
        desc = (item.findtext("description") or "").strip()
        if not title or not link or is_market_data_widget(title):
            continue
        tickers = extract_exchange_tickers(f"{title} {desc}", ticker_map=ticker_map)
        # If the ticker was only in the description (not already tagged in the title),
        # prefix it cleanly so headline-only extraction and verbatim guards see it.
        title_tickers = extract_exchange_tickers(title, ticker_map=ticker_map)
        enriched_title = title
        if tickers and not title_tickers and f"[{tickers[0]}]" not in title.upper():
            enriched_title = f"[{tickers[0]}] {title}"
        out.append(
            {
                "title": enriched_title,
                "url": link,
                "publisher": publisher,
                "source": source_name,
                "published_at": _parse_pubdate(item.findtext("pubDate")),
                "tickers": tickers,
            }
        )
    return out


def collect_wire_feeds(
    settings: Settings,
    store: Store,
    *,
    feeds: tuple[tuple[str, str, str], ...] = DEFAULT_WIRE_FEEDS,
    ticker_map: TickerMap | None = None,
    session: requests.Session | None = None,
    run_id: str | None = None,
    timeout: int = 25,
) -> WireStats:
    """Fetch primary press-release RSS feeds and insert new articles into SQLite."""
    sess = session or requests.Session()
    headers = {"User-Agent": settings.user_agent, "Accept": "application/rss+xml, application/xml, text/xml"}
    stats = WireStats()

    for source_name, publisher, url in feeds:
        try:
            resp = sess.get(url, headers=headers, timeout=timeout)
            if resp.status_code != 200:
                stats.feeds_failed += 1
                continue
            items = parse_wire_feed(
                resp.text,
                publisher=publisher,
                source_name=source_name,
                ticker_map=ticker_map,
            )
            stats.feeds_ok += 1
        except requests.RequestException:
            stats.feeds_failed += 1
            continue

        for item in items:
            stats.seen += 1
            if item["tickers"]:
                stats.tickers_tagged += 1
            article = Article(
                title=item["title"],
                url=item["url"],
                domain=item["publisher"],
                source=item["source"],
                published_at=item["published_at"],
                collection="wire",
            )
            _, status = store.insert_article(article, run_id=run_id or "wires")
            if status == "new":
                stats.inserted += 1
            else:
                stats.duplicates += 1
        store.conn.commit()
        time.sleep(0.3)

    return stats
