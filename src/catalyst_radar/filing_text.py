"""Turning an EDGAR filing into plain text the extractor can quote.

The filing text is what the guard checks a quotation against, so it has to be
the same text the model saw. That is why the excerpt is cached on disk: a
re-run must see the identical bytes, or a quotation that passed yesterday
would fail today.
"""
from __future__ import annotations

import hashlib
import html as html_module
import re
import time
from pathlib import Path

import requests

from .config import Settings

_SCRIPT = re.compile(r"<(script|style)[^>]*>.*?</\1>", re.IGNORECASE | re.DOTALL)
_TAG = re.compile(r"<[^>]+>")
_BR = re.compile(r"<br\s*/?>", re.IGNORECASE)
_BLOCK_END = re.compile(r"</(p|div|tr|h[1-6]|li|table)>", re.IGNORECASE)
_SPACES = re.compile(r"[ \t\r\f\v]+")
_BLANKS = re.compile(r"\n{3,}")
_EX99_RE = re.compile(r"(ex[-_]?99|99[-_.]?1|exhibit[-_]?99)", re.IGNORECASE)
_DOC_EXT_RE = re.compile(r"\.(htm|html|txt)$", re.IGNORECASE)


def find_exhibit_99_url(
    filing_url: str,
    settings: Settings,
    session: requests.Session,
) -> str | None:
    """Locate an Exhibit 99.1 press release in the same EDGAR filing directory.

    For 8-K Item 2.02 (earnings) and 7.01 (Reg FD), the primary 8-K document
    is usually boilerplate pointing to Exhibit 99.1 where the actual revenue,
    EPS, and guidance numbers live.
    """
    if not filing_url or "/Archives/edgar/data/" not in filing_url or "/" not in filing_url:
        return None
    dir_url, primary_name = filing_url.rsplit("/", 1)
    index_url = f"{dir_url}/index.json"
    headers = {"User-Agent": settings.user_agent, "Accept-Encoding": "gzip, deflate"}
    try:
        resp = session.get(index_url, headers=headers, timeout=30)
        if resp.status_code != 200:
            return None
        payload = resp.json()
    except (requests.RequestException, ValueError):
        return None

    items = ((payload.get("directory") or {}).get("item")) or []
    candidates: list[str] = []
    for item in items:
        name = (item.get("name") or "").strip()
        if not name or name.lower() == primary_name.lower():
            continue
        if not _DOC_EXT_RE.search(name):
            continue
        if _EX99_RE.search(name):
            candidates.append(name)

    if not candidates:
        return None
    # Prefer 99.1 / 99-1 over 99.2, and shorter canonical filenames.
    candidates.sort(key=lambda n: (0 if "99.1" in n or "99-1" in n or "99_1" in n or "991" in n else 1, len(n)))
    return f"{dir_url}/{candidates[0]}"


def html_to_text(raw: str) -> str:
    """Plain text from an EDGAR HTML document."""
    text = _SCRIPT.sub(" ", raw or "")
    text = _BR.sub("\n", text)
    text = _BLOCK_END.sub("\n\n", text)
    text = _TAG.sub(" ", text)
    text = html_module.unescape(text)
    text = _SPACES.sub(" ", text)
    text = "\n".join(line.strip() for line in text.splitlines())
    return _BLANKS.sub("\n\n", text).strip()


def cache_path_for(url: str, cache_dir: Path) -> Path:
    """Where a filing's text is cached."""
    digest = hashlib.sha256(url.encode("utf-8")).hexdigest()[:16]
    return Path(cache_dir) / "filings" / f"{digest}.txt"


def _fetch_one_doc(url: str, headers: dict, session: requests.Session) -> str:
    for attempt in range(3):
        try:
            response = session.get(url, headers=headers, timeout=60)
            if response.status_code == 200:
                return html_to_text(response.text)
            if response.status_code == 404:
                return ""
        except requests.RequestException:
            pass
        time.sleep(2 ** attempt)
    return ""


def fetch_filing_text(
    url: str | None,
    settings: Settings,
    session: requests.Session | None = None,
    cache_dir: Path | None = None,
    max_chars: int = 6000,
    include_exhibit: bool = True,
) -> str:
    """Fetch a filing's text (and Exhibit 99.1 when present). Cached on disk."""
    if not url:
        return ""

    cache_path = cache_path_for(url, cache_dir) if cache_dir else None
    if cache_path and cache_path.exists():
        return cache_path.read_text(encoding="utf-8")[:max_chars]

    session = session or requests.Session()
    headers = {"User-Agent": settings.user_agent, "Accept-Encoding": "gzip, deflate"}
    primary_text = _fetch_one_doc(url, headers, session)
    if not primary_text:
        return ""

    combined = primary_text
    if include_exhibit and ("99.1" in primary_text or "Exhibit 99" in primary_text or "Item 2.02" in primary_text):
        ex_url = find_exhibit_99_url(url, settings, session)
        if ex_url:
            ex_text = _fetch_one_doc(ex_url, headers, session)
            if ex_text:
                # Keep concise 8-K header + full Exhibit 99.1 press release numbers.
                combined = primary_text[:1500] + "\n\n--- EXHIBIT 99.1 ---\n\n" + ex_text

    excerpt = combined[:max_chars]
    if cache_path:
        cache_path.parent.mkdir(parents=True, exist_ok=True)
        cache_path.write_text(excerpt, encoding="utf-8")
    return excerpt
