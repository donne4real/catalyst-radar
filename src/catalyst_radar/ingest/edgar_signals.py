"""SEC EDGAR structural catalyst signals: Form 4 insider buys, 13D activists, and dilution alerts.

Unlike noisy headline chatter, three official SEC filing streams carry clean,
verifiable economic intent at zero API cost:

1. **Form 4 open-market purchases (`transactionCode == 'P'`)**: insiders putting
   personal cash into stock on the open market (ignoring grants, option
   exercises, tax withholdings, and sales). Cluster buys (2+ insiders within 14
   days) or >= $250k C-suite purchases are high-conviction confirmation signals.
2. **Schedule 13D / 13D-A**: activist investors crossing 5% ownership with
   intent to influence management or unlock value.
3. **S-3 / S-3ASR / 424B5**: shelf registrations and prospectus supplements —
   an automatic dilution warning so buyers do not step in front of supply.
"""
from __future__ import annotations

import re
import time
import xml.etree.ElementTree as ET
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta, timezone

import requests

from ..config import Settings, UniverseEntry
from ..entities import TickerMap
from ..storage import InsiderTrade, SecSignal, Store
from .edgar import ARCHIVE_BASE, RateLimiter, _get_json, _rows_from_columns

FORM4_FORMS = frozenset({"4", "4/A"})
ACTIVIST_FORMS = frozenset({"SC 13D", "SC 13D/A", "SCHEDULE 13D", "SCHEDULE 13D/A"})
# Active equity offering / non-WKSI shelf filings (excludes routine WKSI S-3ASR renewals).
DILUTION_FORMS = frozenset({"S-3", "424B5", "424B3", "S-1", "F-3"})

_CSUITE_RE = re.compile(
    r"\b(ceo|chief\s+executive|cfo|chief\s+financial|president|coo|chief\s+operating|"
    r"chairman|founder|chief\s+investment|general\s+counsel)\b",
    re.I,
)

# Minimum open-market dollar purchase to store (filters out tiny DRIP/noise buys).
MIN_PURCHASE_USD = 10_000.0


@dataclass(frozen=True)
class InsiderClusterSummary:
    ticker: str
    distinct_insiders: int
    trade_count: int
    total_shares: float
    total_value_usd: float
    has_c_suite: bool
    is_cluster: bool
    latest_date: str
    insiders: list[str]
    titles: list[str]
    source_url: str | None = None

    def as_dict(self) -> dict:
        return asdict(self)


def raw_form4_document(primary_document: str) -> str:
    """Strip SEC's XSLT rendering folder (e.g. `xslF345X05/form4.xml` -> `form4.xml`)."""
    doc = (primary_document or "").strip()
    if "/" in doc:
        return doc.rsplit("/", 1)[-1]
    return doc


def _text(elem: ET.Element | None, path: str) -> str:
    if elem is None:
        return ""
    found = elem.find(path)
    if found is None or found.text is None:
        return ""
    return found.text.strip()


def _flag(elem: ET.Element | None, path: str) -> bool:
    val = _text(elem, path).lower()
    return val in ("1", "true", "y", "yes")


def _float(value: str) -> float | None:
    if not value:
        return None
    cleaned = value.replace(",", "").replace("$", "").strip()
    try:
        num = float(cleaned)
    except ValueError:
        return None
    return num if num > 0 else None


def parse_form4_xml(
    xml_text: str,
    *,
    accession_number: str,
    cik: str,
    ticker: str,
    filing_date: str,
    source_url: str | None = None,
    min_value_usd: float = MIN_PURCHASE_USD,
) -> list[InsiderTrade]:
    """Parse open-market purchases (`transactionCode == 'P'`) from a Form 4 XML."""
    if not xml_text or "<ownershipDocument" not in xml_text:
        return []
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError:
        return []

    # Guard against banks/institutions (e.g. BAC, JPM, GS) filing Form 4 as a
    # 10% owner of an unrelated closed-end fund or third-party issuer.
    issuer_cik = _text(root, "issuer/issuerCik")
    issuer_sym = _text(root, "issuer/issuerTradingSymbol").upper()
    if issuer_cik:
        try:
            if int(issuer_cik) != int(cik):
                return []
        except ValueError:
            pass
    if issuer_sym and issuer_sym != ticker.upper():
        return []

    owner = root.find("reportingOwner")
    insider_name = _text(owner, "reportingOwnerId/rptOwnerName") or "Unknown Insider"
    rel = owner.find("reportingOwnerRelationship") if owner is not None else None
    is_director = _flag(rel, "isDirector")
    is_officer = _flag(rel, "isOfficer")
    is_ten_pct = _flag(rel, "isTenPercentOwner")
    title = _text(rel, "officerTitle")
    if not title:
        roles = []
        if is_officer:
            roles.append("Officer")
        if is_director:
            roles.append("Director")
        if is_ten_pct:
            roles.append("10% Owner")
        title = ", ".join(roles) or "Insider"

    # Aggregate multiple partial fills from the same filing/owner/date into one clean trade row.
    by_date: dict[str, list[tuple[float, float]]] = {}
    for txn in root.findall(".//nonDerivativeTable/nonDerivativeTransaction"):
        code = _text(txn, "transactionCoding/transactionCode").upper()
        acq_disp = _text(txn, "transactionAmounts/transactionAcquiredDisposedCode/value").upper()
        if code != "P":
            continue
        if acq_disp and acq_disp != "A":
            continue
        shares = _float(_text(txn, "transactionAmounts/transactionShares/value"))
        price = _float(_text(txn, "transactionAmounts/transactionPricePerShare/value"))
        if shares is None or price is None:
            continue
        tdate = _text(txn, "transactionDate/value") or filing_date
        by_date.setdefault(tdate, []).append((shares, price))

    trades: list[InsiderTrade] = []
    for tdate, fills in sorted(by_date.items()):
        total_shares = sum(sh for sh, _ in fills)
        total_value = sum(sh * pr for sh, pr in fills)
        if total_value < min_value_usd or total_shares <= 0:
            continue
        avg_price = total_value / total_shares
        trades.append(
            InsiderTrade(
                accession_number=accession_number,
                cik=str(int(cik)),
                ticker=ticker.upper(),
                filing_date=filing_date,
                trade_date=tdate,
                insider_name=insider_name,
                insider_title=title,
                is_officer=is_officer,
                is_director=is_director,
                shares=round(total_shares, 2),
                price=round(avg_price, 4),
                value_usd=round(total_value, 2),
                source_url=source_url,
            )
        )
    return trades


def _fetch_text(
    session: requests.Session,
    url: str,
    headers: dict,
    limiter: RateLimiter,
    retries: int = 3,
) -> str:
    for attempt in range(retries):
        limiter.wait()
        try:
            resp = session.get(url, headers=headers, timeout=45)
            if resp.status_code == 200:
                return resp.text
            if resp.status_code in (403, 429, 500, 502, 503, 504):
                time.sleep(2 ** attempt)
                continue
            return ""
        except requests.RequestException:
            time.sleep(2 ** attempt)
    return ""


def ingest_edgar_signals(
    universe: list[UniverseEntry],
    ticker_map: TickerMap,
    settings: Settings,
    store: Store,
    run_id: str,
    *,
    since_days: int = 14,
    max_form4_per_company: int = 8,
    session: requests.Session | None = None,
    limit: int | None = None,
    progress=None,
) -> dict:
    """Ingest recent Form 4 open-market purchases, 13D activists, and S-3/424B5 dilution filings."""
    session = session or requests.Session()
    limiter = RateLimiter(settings.sec.get("min_interval_seconds", 0.15))
    headers = {"User-Agent": settings.user_agent, "Accept-Encoding": "gzip, deflate"}
    sub_url_tpl = settings.sec.get(
        "submissions_url", "https://data.sec.gov/submissions/CIK{cik:010d}.json"
    )
    cutoff = (datetime.now(timezone.utc) - timedelta(days=int(since_days))).date().isoformat()

    stats: dict = {
        "companies": 0,
        "missing_cik": 0,
        "form4_checked": 0,
        "insider_buys_new": 0,
        "activist_13d_new": 0,
        "dilution_new": 0,
        "errors": [],
    }

    existing_form4 = {
        row["accession_number"]
        for row in store.conn.execute("SELECT DISTINCT accession_number FROM insider_trades")
    }

    for entry in (universe[:limit] if limit else universe):
        cik = ticker_map.cik_for(entry.ticker)
        if cik is None:
            stats["missing_cik"] += 1
            continue
        try:
            payload = _get_json(session, sub_url_tpl.format(cik=int(cik)), headers, limiter)
        except Exception as exc:
            stats["errors"].append(f"{entry.ticker}: {exc}")
            continue

        stats["companies"] += 1
        recent = (payload.get("filings") or {}).get("recent") or {}
        rows = _rows_from_columns(recent)
        form4_count = 0

        for row in rows:
            filing_date = (row.get("filingDate") or "").strip()
            if not filing_date or filing_date < cutoff:
                continue
            form = (row.get("form") or "").strip().upper()
            accession = (row.get("accessionNumber") or "").strip()
            primary_doc = (row.get("primaryDocument") or "").strip()
            if not accession:
                continue

            if form in ACTIVIST_FORMS:
                url = (
                    ARCHIVE_BASE.format(
                        cik=int(cik),
                        accession=accession.replace("-", ""),
                        document=primary_doc,
                    )
                    if primary_doc
                    else None
                )
                _, is_new = store.insert_sec_signal(
                    SecSignal(
                        accession_number=accession,
                        cik=str(int(cik)),
                        ticker=entry.ticker,
                        form=form,
                        signal_kind="activist_13d",
                        filing_date=filing_date,
                        source_url=url,
                        summary=f"Activist ownership filing ({form}) filed on {filing_date}.",
                    ),
                    run_id=run_id,
                    commit=False,
                )
                if is_new:
                    stats["activist_13d_new"] += 1
                continue

            if form in DILUTION_FORMS:
                url = (
                    ARCHIVE_BASE.format(
                        cik=int(cik),
                        accession=accession.replace("-", ""),
                        document=primary_doc,
                    )
                    if primary_doc
                    else None
                )
                _, is_new = store.insert_sec_signal(
                    SecSignal(
                        accession_number=accession,
                        cik=str(int(cik)),
                        ticker=entry.ticker,
                        form=form,
                        signal_kind="dilution_offering",
                        filing_date=filing_date,
                        source_url=url,
                        summary=f"Potential equity supply / dilution filing ({form}) on {filing_date}.",
                    ),
                    run_id=run_id,
                    commit=False,
                )
                if is_new:
                    stats["dilution_new"] += 1
                continue

            if form in FORM4_FORMS and form4_count < max_form4_per_company:
                if accession in existing_form4:
                    continue
                raw_doc = raw_form4_document(primary_doc)
                if not raw_doc.lower().endswith(".xml"):
                    continue
                form4_count += 1
                stats["form4_checked"] += 1
                xml_url = ARCHIVE_BASE.format(
                    cik=int(cik),
                    accession=accession.replace("-", ""),
                    document=raw_doc,
                )
                xml_text = _fetch_text(session, xml_url, headers, limiter)
                trades = parse_form4_xml(
                    xml_text,
                    accession_number=accession,
                    cik=str(int(cik)),
                    ticker=entry.ticker,
                    filing_date=filing_date,
                    source_url=xml_url,
                )
                for trade in trades:
                    _, is_new = store.insert_insider_trade(trade, run_id=run_id, commit=False)
                    if is_new:
                        stats["insider_buys_new"] += 1
                existing_form4.add(accession)

        store.conn.commit()
        if progress and stats["companies"] % 20 == 0:
            progress(
                f"  EDGAR signals: {stats['companies']} companies, "
                f"{stats['insider_buys_new']} insider buys, "
                f"{stats['activist_13d_new']} 13D, {stats['dilution_new']} dilution"
            )

    return stats


def summarize_insider_clusters(
    store: Store,
    *,
    lookback_days: int = 14,
    as_of_date: str | None = None,
) -> dict[str, InsiderClusterSummary]:
    """Group recent open-market Form 4 purchases by ticker and flag clusters."""
    ref = (
        datetime.strptime(as_of_date, "%Y-%m-%d").replace(tzinfo=timezone.utc)
        if as_of_date
        else datetime.now(timezone.utc)
    )
    cutoff = (ref - timedelta(days=int(lookback_days))).date().isoformat()
    end_cap = ref.date().isoformat()

    rows = store.conn.execute(
        "SELECT * FROM insider_trades"
        " WHERE filing_date >= ? AND filing_date <= ?"
        " ORDER BY filing_date DESC, value_usd DESC",
        (cutoff, end_cap),
    ).fetchall()

    grouped: dict[str, list] = {}
    for row in rows:
        grouped.setdefault(row["ticker"], []).append(row)

    out: dict[str, InsiderClusterSummary] = {}
    for ticker, items in grouped.items():
        insiders = list(dict.fromkeys(r["insider_name"] for r in items if r["insider_name"]))
        titles = list(dict.fromkeys(r["insider_title"] for r in items if r["insider_title"]))
        total_value = sum(float(r["value_usd"] or 0.0) for r in items)
        total_shares = sum(float(r["shares"] or 0.0) for r in items)
        has_c_suite = any(
            bool(_CSUITE_RE.search(r["insider_title"] or "")) for r in items
        )
        is_cluster = (
            (len(insiders) >= 2 and total_value >= 75_000.0)
            or (has_c_suite and total_value >= 100_000.0)
            or (total_value >= 1_000_000.0)
        )
        out[ticker] = InsiderClusterSummary(
            ticker=ticker,
            distinct_insiders=len(insiders),
            trade_count=len(items),
            total_shares=round(total_shares, 2),
            total_value_usd=round(total_value, 2),
            has_c_suite=has_c_suite,
            is_cluster=is_cluster,
            latest_date=items[0]["filing_date"],
            insiders=insiders[:5],
            titles=titles[:5],
            source_url=items[0]["source_url"],
        )
    return out


def recent_sec_signals(
    store: Store,
    *,
    lookback_days: int = 14,
    as_of_date: str | None = None,
) -> dict[str, list[dict]]:
    """Recent Schedule 13D and S-3/424B5 dilution signals grouped by ticker."""
    ref = (
        datetime.strptime(as_of_date, "%Y-%m-%d").replace(tzinfo=timezone.utc)
        if as_of_date
        else datetime.now(timezone.utc)
    )
    cutoff = (ref - timedelta(days=int(lookback_days))).date().isoformat()
    end_cap = ref.date().isoformat()

    rows = store.conn.execute(
        "SELECT * FROM sec_signals"
        " WHERE filing_date >= ? AND filing_date <= ?"
        " ORDER BY filing_date DESC",
        (cutoff, end_cap),
    ).fetchall()

    out: dict[str, list[dict]] = {}
    for row in rows:
        out.setdefault(row["ticker"], []).append(
            {
                "accession_number": row["accession_number"],
                "form": row["form"],
                "signal_kind": row["signal_kind"],
                "filing_date": row["filing_date"],
                "source_url": row["source_url"],
                "summary": row["summary"],
            }
        )
    return out
