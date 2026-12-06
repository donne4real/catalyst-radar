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


def fetch_filing_text(
    url: str | None,
    settings: Settings,
    session: requests.Session | None = None,
    cache_dir: Path | None = None,
    max_chars: int = 4000,
) -> str:
    """Fetch a filing's text. Cached, so a re-run costs no request."""
    if not url:
        return ""

    cache_path = cache_path_for(url, cache_dir) if cache_dir else None
    if cache_path and cache_path.exists():
        return cache_path.read_text(encoding="utf-8")[:max_chars]

    session = session or requests.Session()
    headers = {"User-Agent": settings.user_agent, "Accept-Encoding": "gzip, deflate"}
    for attempt in range(3):
        try:
            response = session.get(url, headers=headers, timeout=60)
            if response.status_code == 200:
                text = html_to_text(response.text)[:max_chars]
                if cache_path:
                    cache_path.parent.mkdir(parents=True, exist_ok=True)
                    cache_path.write_text(text, encoding="utf-8")
                return text
        except requests.RequestException:
            pass
        time.sleep(2 ** attempt)
    return ""
