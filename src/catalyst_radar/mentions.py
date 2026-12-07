"""Which watched companies a headline mentions — and when it first said so.

The matcher is the cheap, deterministic half of the pipeline. It decides
nothing: it produces the candidate set the extractor then judges, and the
basket the baselines are measured against.

Two things come out of it:

* `tickers_by_article` — the watchlist companies each headline names. A
  headline can name several.
* `first_seen` — for each (day, ticker), the **earliest** Eastern-time
  stamp at which any headline mentioned it. That is what decides the entry
  rule for the baselines: a name mentioned at 09:00 is tradable at that day's
  close, a name first mentioned at 21:00 is not. The baselines get the same
  rule the system's own events get, so neither is handicapped by it.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from .candidates import match_candidates
from .coverage import StoryArticle
from .join import publication_et


@dataclass
class MentionIndex:
    """The watchlist mentions across the corpus."""
    tickers_by_article: dict[int, set[str]] = field(default_factory=dict)
    first_seen: dict[tuple[str, str], str] = field(default_factory=dict)
    articles: list[StoryArticle] = field(default_factory=list)
    days: list[str] = field(default_factory=list)
    titles: dict[int, str] = field(default_factory=dict)

    def tickers_for(self, article_id: int) -> set[str]:
        return self.tickers_by_article.get(article_id, set())

    def mentioned_on(self, day: str) -> set[str]:
        """Every ticker mentioned on a day."""
        return {ticker for (day_key, ticker) in self.first_seen if day_key == day}


def build_index(store, universe, aliases=None) -> MentionIndex:
    """Match every stored headline against the watchlist."""
    index = MentionIndex()
    rows = store.conn.execute(
        "SELECT id, title, tokens, domain, published_at, first_seen_at, duplicate_of"
        " FROM articles"
    ).fetchall()

    for row in rows:
        candidates = match_candidates(row["title"], universe, aliases)
        tickers = {candidate.ticker for candidate in candidates}
        index.tickers_by_article[int(row["id"])] = tickers
        index.titles[int(row["id"])] = row["title"] or ""

        day, clock = publication_et(row["published_at"] or row["first_seen_at"])
        if not day:
            continue
        index.days.append(day)
        for ticker in tickers:
            key = (day, ticker)
            current = index.first_seen.get(key)
            if current is None or clock < current:
                index.first_seen[key] = clock

        index.articles.append(
            StoryArticle(
                id=int(row["id"]),
                day=day,
                tokens=row["tokens"] or "",
                domain=row["domain"] or "",
                tickers=frozenset(tickers),
                duplicate_of=row["duplicate_of"],
            )
        )

    index.days = sorted(set(index.days))
    return index
