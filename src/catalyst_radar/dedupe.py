"""Duplicate and syndicated-copy detection for headlines.

Two levels:

* `title_hash` — exact duplicate after normalisation. Enforced by a UNIQUE
  index in the store, so an exact re-run costs nothing and inserts nothing.
* `token_signature` — an order-independent signature over the significant
  tokens, used to detect the *same story* carried by different outlets with
  slightly different wording.
"""
from __future__ import annotations

import hashlib
import re
import unicodedata

_PUNCT = re.compile(r"[^\w\s]", re.UNICODE)
_WS = re.compile(r"\s+")

# Words that carry no identifying signal in a financial headline.
STOPWORDS = frozenset(
    """
    a an and are as at be been but by for from has have had he her his i in is it its
    of on or our that the their them they this to was were will with amid via
    after before over under more most new says say said could would should
    inc corp co company ltd llc plc holdings group
    """.split()
)

# Below this Jaccard overlap two headlines are treated as different stories.
NEAR_DUPLICATE_THRESHOLD = 0.6

# Market-data widget pages — options chains, quote pages, bond profiles. They
# are not news, they are generated quote pages that Google News surfaces, and
# because they all share one template they look near-identical to each other.
#
# Measured on the first real collection (36 flagged pairs): every false
# positive was one of these, and every true positive was a genuine story from
# a second outlet. No Jaccard threshold separates the two groups — false
# positives scored as high as 0.833 and true positives as low as 0.600 — so
# the genre is filtered instead of the threshold being tuned.
MARKET_DATA_WIDGET_PATTERNS = (
    re.compile(r"\boptions chain\b", re.I),
    re.compile(r"\bstock price\b.*\bnews\b.*\bquote\b", re.I),
    re.compile(r"\binteractive stock chart\b", re.I),
    re.compile(r"\bbond (profile|yield and price)\b", re.I),
    re.compile(r"\bmarket data\s*&\s*trends\b", re.I),
    re.compile(r"\b(stock|quote|chart) (page|widget)\b", re.I),
)


def is_market_data_widget(title: str) -> bool:
    """True for generated quote/chart pages rather than news articles."""
    text = title or ""
    return any(pattern.search(text) for pattern in MARKET_DATA_WIDGET_PATTERNS)


def normalize_title(title: str) -> str:
    """Lowercase, strip punctuation, collapse whitespace."""
    t = unicodedata.normalize("NFKC", title or "")
    t = t.lower()
    t = _PUNCT.sub(" ", t)
    return _WS.sub(" ", t).strip()


def title_hash(title: str) -> str:
    """Stable hash of the normalised title — the exact-duplicate key."""
    return hashlib.sha256(normalize_title(title).encode("utf-8")).hexdigest()[:32]


def significant_tokens(title: str, min_len: int = 4) -> list[str]:
    """Content-bearing tokens, order preserved."""
    return [
        t
        for t in normalize_title(title).split()
        if len(t) >= min_len and t not in STOPWORDS
    ]


def token_signature(title: str, min_len: int = 4) -> str:
    """Order-independent signature — two headlines with the same token set share it."""
    tokens = sorted(set(significant_tokens(title, min_len)))
    return hashlib.sha256(" ".join(tokens).encode("utf-8")).hexdigest()[:32]


def jaccard(a: str, b: str) -> float:
    """Token overlap between two normalised headlines."""
    sa, sb = set(a.split()), set(b.split())
    if not sa or not sb:
        return 0.0
    return len(sa & sb) / len(sa | sb)


def is_near_duplicate(tokens_a: str, tokens_b: str, threshold: float = NEAR_DUPLICATE_THRESHOLD) -> bool:
    """True when two headlines are the same story told differently."""
    return jaccard(tokens_a, tokens_b) >= threshold
