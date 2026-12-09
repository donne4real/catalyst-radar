"""Watchlist matching — which watched companies does this text mention?

This module only generates *candidates*; it never decides that a headline is
an event. That split is deliberate. Matching is cheap, deterministic and
auditable. Judgement — is "Framingham Uber driver charged with kidnapping" a
catalyst for Uber? — is not, and belongs to the extractor.
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from pathlib import Path

from .config import UniverseEntry

# Corporate suffixes dropped when building a shorter form of a company name.
SUFFIXES = frozenset(
    {
        "incorporated",
        "inc",
        "corporation",
        "corp",
        "company",
        "co",
        "plc",
        "holding",
        "holdings",
        "group",
        "international",
        "technologies",
        "labs",
        "pharmaceuticals",
        "industries",
        "research",
        "scientific",
        "laboratories",
        "sa",
        "nv",
        "ag",
    }
)

# Tickers that are ordinary English words as well. "SO", "NOW", "LOW" and
# "UPS" turn up in headlines for reasons that have nothing to do with the
# company, so they are never matched from the ticker alone.
AMBIGUOUS_TICKERS = frozenset({"SO", "NOW", "LOW", "UPS"})

_PUNCT = re.compile(r"[^0-9a-z]+")
_APOSTROPHE = re.compile(r"['’]")
_POSSESSIVE = re.compile(r"['’]s\b", re.IGNORECASE)


@dataclass(frozen=True)
class Candidate:
    """A watchlist company that a piece of text mentions."""

    ticker: str
    name: str
    matched_on: str = ""


def fold(text: str) -> str:
    """Lowercase, drop accents and punctuation, collapse whitespace.

    An apostrophe is dropped rather than replaced by a space, so "Lowe's"
    folds to "lowes" and still matches a headline that writes "Lowes".
    """
    decomposed = unicodedata.normalize("NFKD", text or "")
    plain = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    plain = _APOSTROPHE.sub("", plain)
    return " ".join(_PUNCT.sub(" ", plain.casefold()).split())


def fold_possessive(text: str) -> str:
    """Fold the text with a possessive "'s" removed.

    "Amazon's quarterly profit doubles" folds to "amazons ...", which does not
    match the name "Amazon". Stripping the possessive gives "amazon ...",
    which does. Both forms are tried, so a company whose name genuinely ends
    in "'s" — "Lowe's" — still matches.
    """
    return fold(_POSSESSIVE.sub("", text or ""))


def name_forms(name: str) -> list[str]:
    """The strings a company may be called by, longest first."""
    forms: set[str] = set()
    folded = fold(name)
    if folded:
        forms.add(folded)
    tokens = folded.split()
    while len(tokens) > 1 and tokens[-1] in SUFFIXES:
        tokens.pop()
        forms.add(" ".join(tokens))
    return sorted(forms)


def load_aliases(path: Path | str | None) -> dict[str, list[str]]:
    """Read `config/aliases.txt` — one `ticker<TAB>alias` per line."""
    aliases: dict[str, list[str]] = {}
    if path is None:
        return aliases
    p = Path(path)
    if not p.exists():
        return aliases
    for line in p.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        parts = line.split("\t") if "\t" in line else line.split(None, 1)
        if len(parts) < 2:
            continue
        ticker = parts[0].strip().upper()
        alias = parts[1].strip()
        if ticker and alias:
            aliases.setdefault(ticker, []).append(alias)
    return aliases


def _matches(text: str, phrase: str) -> bool:
    """Whole-word, whole-phrase match inside already-folded `text`."""
    if not phrase or not text:
        return False
    # `fold()` collapses all non-[0-9a-z] characters to single spaces, so
    # space-padded substring lookup is an exact O(N) whole-word match.
    padded = f" {text} "
    needle = f" {' '.join(phrase.split())} "
    if needle == "  ":
        return False
    return needle in padded


def match_candidates(
    text: str,
    entries: list[UniverseEntry],
    aliases: dict[str, list[str]] | None = None,
) -> list[Candidate]:
    """The watchlist companies named in `text`."""
    folded = fold(text)
    if not folded:
        return []
    variants = [folded]
    possessive = fold_possessive(text)
    if possessive and possessive != folded:
        variants.append(possessive)
    aliases = aliases or {}
    found: dict[str, Candidate] = {}

    for entry in entries:
        phrases = list(name_forms(entry.name))
        phrases += [fold(alias) for alias in aliases.get(entry.ticker, [])]
        if len(entry.ticker) >= 3 and entry.ticker not in AMBIGUOUS_TICKERS:
            phrases.append(fold(entry.ticker))

        hit = ""
        for phrase in phrases:
            if not phrase:
                continue
            for variant in variants:
                if _matches(variant, phrase):
                    hit = phrase
                    break
            if hit:
                break
        if hit:
            found[entry.ticker] = Candidate(
                ticker=entry.ticker, name=entry.name, matched_on=hit
            )

    # Alphabet appears twice in the watchlist (GOOG and GOOGL). Both tickers
    # are kept: the model picks the share class, not the company.
    return sorted(found.values(), key=lambda candidate: candidate.ticker)
