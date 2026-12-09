"""Market-wide SEC EDGAR event firehose (EFTS full-text index).

Instead of polling 6,000+ tickers one by one (which would take 20+ minutes and
mostly hit quiet companies), SEC EDGAR's public EFTS endpoint
(`https://efts.sec.gov/LATEST/search-index`) returns every US public company
filing a given form within a date range in a handful of paginated JSON calls.

Four market-wide discovery streams run from this module:
1. **Material 8-K filings** (Items 1.01, 1.02, 2.01, 2.02, 4.02, 5.02, 7.01, 8.01)
   across the entire US equity market -> inserted into `filings`.
2. **Form 4 open-market purchases (`transactionCode == 'P'`)** -> fetches raw
   XML using the same issuer-CIK guard as `edgar_signals.py` -> `insider_trades`.
3. **Schedule 13D / 13D-A activist stakes** -> `sec_signals` (`activist_13d`).
4. **Active dilution / equity offerings (`424B5`, `424B3`, `S-3`, `S-1`, `F-3`)**
   -> `sec_signals` (`dilution_offering`), excluding routine WKSI `S-3ASR`.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime, timedelta, timezone

import requests

from ..config import Settings
from ..entities import TickerMap, fetch_ticker_map
from ..storage import Filing, SecSignal, Store
from .edgar import ARCHIVE_BASE, RateLimiter, map_items
from .edgar_signals import (
    ACTIVIST_FORMS,
    FORM4_FORMS,
    MIN_PURCHASE_USD,
    parse_form4_xml,
    raw_form4_document,
)

EFTS_SEARCH_URL = "https://efts.sec.gov/LATEST/search-index"

# Expanded dilution forms for small-cap / biotech offering detection.
FIREHOSE_DILUTION_FORMS = frozenset({"424B5", "424B3", "S-3", "S-1", "F-3"})
MATERIAL_8K_ITEMS = frozenset({"1.01", "1.02", "2.01", "2.02", "4.02", "5.02", "7.01", "8.01"})


@dataclass(frozen=True)
class FirehoseHit:
    accession_number: str
    cik: str
    ticker: str
    company: str
    form: str
    filing_date: str
    items: list[str]
    primary_document: str
    source_url: str


@dataclass
class FirehoseStats:
    filings_8k_inserted: int = 0
    insider_trades_inserted: int = 0
    activist_13d_inserted: int = 0
    dilution_alerts_inserted: int = 0
    form4_xml_fetched: int = 0
    discovered_tickers: list[str] | None = None
    errors: int = 0

    def as_dict(self) -> dict:
        d = asdict(self)
        d["discovered_tickers"] = sorted(set(self.discovered_tickers or []))
        d["discovered_count"] = len(d["discovered_tickers"])
        return d


def _parse_accession_and_doc(hit_id: str, source: dict) -> tuple[str, str]:
    """Extract `(accession_number, primary_document)` from an EFTS hit."""
    adsh = (source.get("adsh") or "").strip()
    doc = ""
    if hit_id and ":" in hit_id:
        left, right = hit_id.split(":", 1)
        if not adsh:
            adsh = left.strip()
        doc = right.strip()
    if not doc:
        files = source.get("file_name") or source.get("primary_document") or ""
        if isinstance(files, list) and files:
            doc = str(files[0]).strip()
        elif isinstance(files, str):
            doc = files.strip()
    return adsh, doc


def parse_efts_hits(payload: dict, ticker_map: TickerMap) -> list[FirehoseHit]:
    """Parse SEC EFTS search-index hits and map each CIK to an exchange ticker."""
    hits_block = (payload or {}).get("hits", {}).get("hits") or []
    out: list[FirehoseHit] = []
    seen_adsh: set[tuple[str, str]] = set()

    for hit in hits_block:
        source = hit.get("_source") or {}
        hit_id = str(hit.get("_id") or "")
        adsh, doc = _parse_accession_and_doc(hit_id, source)
        if not adsh:
            continue

        form = str(source.get("form") or source.get("root_form") or "").strip().upper()
        filing_date = str(source.get("file_date") or "").strip()[:10]
        if not form or not filing_date:
            continue

        raw_ciks = source.get("ciks") or []
        if isinstance(raw_ciks, (str, int)):
            raw_ciks = [raw_ciks]

        resolved: tuple[str, str, str] | None = None
        for raw_cik in raw_ciks:
            found = ticker_map.lookup_cik(raw_cik)
            if found is not None:
                ticker, company = found
                resolved = (str(int(str(raw_cik).strip())), ticker, company)
                break
        if resolved is None:
            continue

        cik_str, ticker, company = resolved
        key = (adsh, ticker)
        if key in seen_adsh:
            continue
        seen_adsh.add(key)

        raw_items = source.get("items") or []
        if isinstance(raw_items, str):
            items = [x.strip() for x in raw_items.split(",") if x.strip()]
        else:
            items = [str(x).strip() for x in raw_items if str(x).strip()]

        acc_nodash = adsh.replace("-", "")
        if doc:
            url = ARCHIVE_BASE.format(cik=int(cik_str), accession=acc_nodash, document=doc)
        else:
            url = f"https://www.sec.gov/Archives/edgar/data/{int(cik_str)}/{acc_nodash}/"

        out.append(
            FirehoseHit(
                accession_number=adsh,
                cik=cik_str,
                ticker=ticker,
                company=company or ticker,
                form=form,
                filing_date=filing_date,
                items=items,
                primary_document=doc,
                source_url=url,
            )
        )
    return out


def _efts_query(
    session: requests.Session,
    limiter: RateLimiter,
    user_agent: str,
    *,
    forms: str,
    start_date: str,
    end_date: str,
    query: str | None = None,
    max_pages: int = 3,
    page_size: int = 100,
    timeout: int = 30,
) -> list[dict]:
    """Fetch paginated SEC EFTS search-index responses."""
    headers = {"User-Agent": user_agent, "Accept": "application/json"}
    pages: list[dict] = []
    for page in range(max_pages):
        params: dict[str, str | int] = {
            "dateRange": "custom",
            "startdt": start_date,
            "enddt": end_date,
            "forms": forms,
            "from": page * page_size,
            "size": page_size,
        }
        if query:
            params["q"] = query
        limiter.wait()
        resp = session.get(EFTS_SEARCH_URL, params=params, headers=headers, timeout=timeout)
        if resp.status_code != 200:
            break
        data = resp.json()
        pages.append(data)
        hits = (data.get("hits") or {}).get("hits") or []
        if len(hits) < page_size:
            break
    return pages


def collect_market_wide_sec(
    settings: Settings,
    store: Store,
    *,
    since_days: int = 2,
    max_pages: int = 3,
    max_form4_xml: int = 80,
    min_purchase_usd: float = MIN_PURCHASE_USD,
    ticker_map: TickerMap | None = None,
    session: requests.Session | None = None,
    run_id: str | None = None,
) -> FirehoseStats:
    """Ingest market-wide 8-Ks, Form 4 open-market buys, 13Ds, and dilution filings."""
    limiter = RateLimiter(settings.sec.get("min_interval_seconds", 0.15))
    sess = session or requests.Session()
    tmap = ticker_map or fetch_ticker_map(
        settings.sec.get("ticker_map_url", "https://www.sec.gov/files/company_tickers.json"),
        settings.cache_dir(),
        settings.user_agent,
        session=sess,
        limiter=limiter,
    )

    today = datetime.now(timezone.utc).date()
    start_date = (today - timedelta(days=max(1, since_days))).isoformat()
    end_date = today.isoformat()

    stats = FirehoseStats(discovered_tickers=[])
    discovered: set[str] = set()
    xml_headers = {"User-Agent": settings.user_agent, "Accept-Encoding": "gzip, deflate"}

    # 1. Material 8-K filings across all US public companies
    try:
        pages_8k = _efts_query(
            sess, limiter, settings.user_agent,
            forms="8-K,8-K/A", start_date=start_date, end_date=end_date, max_pages=max_pages,
        )
        for page in pages_8k:
            for hit in parse_efts_hits(page, tmap):
                if hit.items and not (set(hit.items) & MATERIAL_8K_ITEMS):
                    continue
                items_str = ",".join(hit.items) if hit.items else None
                _, is_new = store.insert_filing(
                    Filing(
                        accession_number=hit.accession_number,
                        cik=hit.cik,
                        ticker=hit.ticker,
                        form=hit.form,
                        filing_date=hit.filing_date,
                        accepted_at=None,
                        items=items_str,
                        event_type=map_items(items_str),
                        primary_document=hit.primary_document or None,
                        source_url=hit.source_url,
                    ),
                    run_id=run_id or "firehose",
                )
                if is_new:
                    stats.filings_8k_inserted += 1
                discovered.add(hit.ticker)
        store.conn.commit()
    except Exception:
        stats.errors += 1

    # 2. Schedule 13D activist stakes
    try:
        pages_13d = _efts_query(
            sess, limiter, settings.user_agent,
            forms="SC 13D,SC 13D/A", start_date=start_date, end_date=end_date, max_pages=max(1, max_pages - 1),
        )
        for page in pages_13d:
            for hit in parse_efts_hits(page, tmap):
                if hit.form not in ACTIVIST_FORMS:
                    continue
                is_amend = hit.form.endswith("/A")
                summary = (
                    f"Schedule 13D amendment ({hit.form}) filed by >5% activist holder on {hit.filing_date}."
                    if is_amend
                    else f"New Schedule 13D ({hit.form}) activist stake (>5% ownership) filed on {hit.filing_date}."
                )
                _, is_new = store.insert_sec_signal(
                    SecSignal(
                        accession_number=hit.accession_number,
                        cik=hit.cik,
                        ticker=hit.ticker,
                        form=hit.form,
                        signal_kind="activist_13d",
                        filing_date=hit.filing_date,
                        source_url=hit.source_url,
                        summary=summary,
                    ),
                    run_id=run_id,
                    commit=False,
                )
                if is_new:
                    stats.activist_13d_inserted += 1
                discovered.add(hit.ticker)
        store.conn.commit()
    except Exception:
        stats.errors += 1

    # 3. Active dilution / equity offering alerts (424B5, 424B3, S-3, S-1, F-3)
    try:
        pages_dil = _efts_query(
            sess, limiter, settings.user_agent,
            forms="424B5,424B3,S-3,S-1,F-3", start_date=start_date, end_date=end_date, max_pages=max_pages,
        )
        for page in pages_dil:
            for hit in parse_efts_hits(page, tmap):
                if hit.form not in FIREHOSE_DILUTION_FORMS:
                    continue
                summary = (
                    f"Equity offering / shelf dilution filing ({hit.form}) on {hit.filing_date} — supply overhang risk."
                )
                _, is_new = store.insert_sec_signal(
                    SecSignal(
                        accession_number=hit.accession_number,
                        cik=hit.cik,
                        ticker=hit.ticker,
                        form=hit.form,
                        signal_kind="dilution_offering",
                        filing_date=hit.filing_date,
                        source_url=hit.source_url,
                        summary=summary,
                    ),
                    run_id=run_id,
                    commit=False,
                )
                if is_new:
                    stats.dilution_alerts_inserted += 1
                discovered.add(hit.ticker)
        store.conn.commit()
    except Exception:
        stats.errors += 1

    # 4. Form 4 open-market purchases (`transactionCode == 'P'`)
    # Note: SEC EFTS strips XML tags from full-text indexing, so we fetch recent
    # Form 4 filings without XML-tag queries and filter `transactionCode == 'P'`
    # directly inside `parse_form4_xml` (with issuer-CIK validation).
    try:
        pages_f4 = _efts_query(
            sess, limiter, settings.user_agent,
            forms="4",
            start_date=start_date,
            end_date=end_date,
            max_pages=max_pages,
        )
        seen_acc: set[str] = set()
        for page in pages_f4:
            for hit in parse_efts_hits(page, tmap):
                if stats.form4_xml_fetched >= max_form4_xml:
                    break
                if hit.form not in FORM4_FORMS or hit.accession_number in seen_acc:
                    continue
                seen_acc.add(hit.accession_number)
                raw_doc = raw_form4_document(hit.primary_document)
                if not raw_doc.lower().endswith(".xml"):
                    continue
                acc_nodash = hit.accession_number.replace("-", "")
                xml_url = ARCHIVE_BASE.format(cik=int(hit.cik), accession=acc_nodash, document=raw_doc)
                try:
                    limiter.wait()
                    resp = sess.get(xml_url, headers=xml_headers, timeout=20)
                    stats.form4_xml_fetched += 1
                    if resp.status_code != 200:
                        continue
                    trades = parse_form4_xml(
                        resp.text,
                        accession_number=hit.accession_number,
                        cik=hit.cik,
                        ticker=hit.ticker,
                        filing_date=hit.filing_date,
                        source_url=xml_url,
                        min_value_usd=min_purchase_usd,
                    )
                    for trade in trades:
                        _, is_new = store.insert_insider_trade(trade, run_id=run_id, commit=False)
                        if is_new:
                            stats.insider_trades_inserted += 1
                        discovered.add(trade.ticker)
                except requests.RequestException:
                    stats.errors += 1
        store.conn.commit()
    except Exception:
        stats.errors += 1

    stats.discovered_tickers = sorted(discovered)
    return stats
