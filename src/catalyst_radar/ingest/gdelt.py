"""GDELT DOC 2.0 ingestion — global news headlines for the watched companies.

Three things worth knowing about this source:

* **No API key.** The endpoint is free and keyless.
* **No article body.** A record is title, URL, domain, language and a `seendate`
  timestamp. Whatever the system later claims about an article has to come from
  the headline, or from fetching the page separately.
* **History is short.** ArtList only reaches back about three months, so a
  backtest that depends on old news cannot be reconstructed later. The collector
  has to run continuously from the start — that is the single reason M0–M3 are
  worth doing before the rest of the project.

Retrieval here is deliberately **recall-oriented**: a company is looked up by its
name and by its ticker, so the same story can arrive from several outlets. The
store flags syndicated copies, and the extraction stage downstream is what
enforces precision against the ticker whitelist.
"""
from __future__ import annotations

import json
import time
from datetime import datetime, timezone

import requests

from ..config import Settings, UniverseEntry
from ..storage import Article, Store

GDELT_DOC_URL = "https://api.gdeltproject.org/api/v2/doc/doc"

# Tickers that are also ordinary English words are omitted from the search
# terms — they over-match far too much on their own.
AMBIGUOUS_TICKERS = {"IT", "ON", "ALL", "NOW", "T", "BE", "KEY", "HE", "DO", "SO", "GO"}


def search_terms(name: str, ticker: str) -> list[str]:
    """The terms that should retrieve articles about one company."""
    terms: list[str] = []
    clean = (name or "").strip().rstrip(".")
    if clean:
        terms.append(f'"{clean}"')
    t = (ticker or "").strip().upper()
    if len(t) >= 3 and t not in AMBIGUOUS_TICKERS:
        terms.append(f'"{t}"')
    return terms or [f'"{ticker}"']


def pack_batches(per_company_terms: list[list[str]], max_chars: int = 200) -> list[list[str]]:
    """Pack per-company terms into batches of OR-chunks inside a character budget.

    GDELT caps a single response at 250 records, so a 100-name watchlist has to
    be split across several queries anyway.
    """
    batches: list[list[str]] = []
    current: list[str] = []
    length = 0
    for terms in per_company_terms:
        chunk = " OR ".join(terms)
        if current and length + len(chunk) + 4 > max_chars:
            batches.append(current)
            current = []
            length = 0
        current.append(chunk)
        length += len(chunk) + (4 if len(current) > 1 else 0)
    if current:
        batches.append(current)
    return batches


def build_query(batch_terms: list[str], sourcelang: str = "english") -> str:
    """Combine one batch into a full GDELT query string."""
    q = "(" + " OR ".join(batch_terms) + ")"
    if sourcelang:
        q += f" sourcelang:{sourcelang}"
    return q


def parse_seendate(value: str | None) -> str | None:
    """GDELT uses `20261025T111500Z`; store ISO-8601."""
    if not value:
        return None
    try:
        dt = datetime.strptime(value.strip(), "%Y%m%dT%H%M%SZ").replace(tzinfo=timezone.utc)
        return dt.isoformat()
    except ValueError:
        return None


class RateLimiter:
    def __init__(self, min_interval: float):
        self.min_interval = float(min_interval)
        self._last = 0.0

    def wait(self) -> None:
        delta = time.monotonic() - self._last
        if delta < self.min_interval:
            time.sleep(self.min_interval - delta)
        self._last = time.monotonic()


class SourceThrottled(RuntimeError):
    """Raised when the source refuses requests with HTTP 429.

    Throttling is a property of the whole address for a while, not of one
    query, so the caller stops the whole source rather than retrying the rest.
    """


def fetch_articles(
    query: str,
    settings: Settings,
    session: requests.Session,
    limiter: RateLimiter,
    timespan: str | None = None,
    retries: int = 3,
) -> list[dict]:
    """Run one ArtList query.

    GDELT answers with plain text rather than JSON when it is busy or refusing,
    so the response is checked before it is parsed rather than trusted.
    """
    gdelt = settings.gdelt
    params = {
        "query": query,
        "mode": "artlist",
        "format": "json",
        "maxrecords": int(gdelt.get("max_records", 250)),
        "sort": "datedesc",
    }
    ts = timespan or gdelt.get("timespan", "24h")
    if ts:
        params["timespan"] = ts

    last_error = "unknown"
    for attempt in range(retries):
        limiter.wait()
        try:
            resp = session.get(GDELT_DOC_URL, params=params, timeout=90)
        except requests.RequestException as exc:
            last_error = str(exc)
            time.sleep(3 * (attempt + 1))
            continue
        if resp.status_code == 429:
            raise SourceThrottled(
                "GDELT returned HTTP 429 — this address is throttled. "
                "Stop the GDELT source and try again later."
            )
        if resp.status_code != 200:
            last_error = f"HTTP {resp.status_code}"
            time.sleep(3 * (attempt + 1))
            continue
        text = resp.text.strip()
        if not text.startswith("{"):
            last_error = f"non-JSON response: {text[:120]!r}"
            time.sleep(3 * (attempt + 1))
            continue
        try:
            payload = json.loads(text)
        except json.JSONDecodeError as exc:
            last_error = f"bad JSON: {exc}"
            time.sleep(3 * (attempt + 1))
            continue
        return payload.get("articles", []) or []
    raise RuntimeError(f"GDELT query failed after {retries} attempts: {last_error}")


def ingest_gdelt(
    universe: list[UniverseEntry],
    settings: Settings,
    store: Store,
    run_id: str,
    session: requests.Session | None = None,
    limit: int | None = None,
    timespan: str | None = None,
    progress=None,
) -> dict:
    """Collect headlines for every watched company and store the new ones."""
    session = session or requests.Session()
    limiter = RateLimiter(settings.gdelt.get("min_interval_seconds", 5.5))
    max_chars = int(settings.gdelt.get("query_max_chars", 200))
    sourcelang = settings.gdelt.get("sourcelang", "english")

    entries = universe[:limit] if limit else universe
    # Two share classes of one company (Alphabet GOOG / GOOGL) resolve to the
    # same company name — query them once.
    seen_names: set[str] = set()
    per_company: list[list[str]] = []
    for entry in entries:
        terms = search_terms(entry.name, entry.ticker)
        key = terms[0]
        if key in seen_names:
            continue
        seen_names.add(key)
        per_company.append(terms)
    batches = pack_batches(per_company, max_chars)

    stats = {"queries": 0, "articles_seen": 0, "articles_new": 0, "syndicated": 0}
    for batch in batches:
        query = build_query(batch, sourcelang)
        try:
            articles = fetch_articles(query, settings, session, limiter, timespan)
        except SourceThrottled as exc:
            # Throttling applies to the whole address — stop this source rather
            # than burning minutes on retries for every remaining query.
            stats["throttled"] = True
            stats.setdefault("errors", []).append(str(exc))
            break
        except Exception as exc:
            stats.setdefault("errors", []).append(str(exc)[:200])
            continue
        stats["queries"] += 1
        stats["articles_seen"] += len(articles)
        for raw in articles:
            title = (raw.get("title") or "").strip()
            url = (raw.get("url") or "").strip()
            if not title or not url:
                continue
            article = Article(
                title=title,
                url=url,
                domain=(raw.get("domain") or "").strip() or None,
                source="gdelt",
                language=(raw.get("language") or "").strip() or None,
                source_country=(raw.get("sourcecountry") or "").strip() or None,
                published_at=parse_seendate(raw.get("seendate")),
            )
            _, status = store.insert_article(article, run_id)
            if status == "new":
                stats["articles_new"] += 1
            elif status == "near_duplicate":
                stats["syndicated"] += 1
            elif status == "filtered":
                stats["filtered"] = stats.get("filtered", 0) + 1
        if progress:
            progress(f"  GDELT query {stats['queries']}: {len(articles)} headlines "
                     f"({stats['articles_new']} new)")
    return stats
