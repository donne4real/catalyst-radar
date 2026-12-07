"""Outlet coverage — how many publications carried the same story.

The priority score multiplies by `log(1 + distinct outlets)`: a story carried
by six outlets is likelier to be real than a one-off, and the outlets are the
cheapest evidence of that which is not the model's opinion.

Two articles belong to the same story when

* the store already linked them as near-duplicates (the syndicated copy), or
* their titles overlap on content words, they were published within a few days
  of each other, and they name the same watched company.

The result is a set of publishers per article. Clusters are found with
union-find, so a story that three outlets carried is one cluster with three
publishers, not three pairs.
"""
from __future__ import annotations

from dataclasses import dataclass, field

# Content-word overlap above which two headlines are treated as the same
# story. The store's own near-duplicate threshold is 0.6; this one is lower
# on purpose, because two outlets rewording the same news often share fewer
# words than a syndicated copy does.
STORY_THRESHOLD = 0.4

# How far apart two articles may be published and still be the same story.
STORY_WINDOW_DAYS = 3


@dataclass(frozen=True)
class StoryArticle:
    """One article, as the clustering sees it."""
    id: int
    day: str
    tokens: str = ""
    domain: str = ""
    tickers: frozenset[str] = frozenset()
    duplicate_of: int | None = None


@dataclass
class _Union:
    parent: dict[int, int] = field(default_factory=dict)

    def find(self, item: int) -> int:
        self.parent.setdefault(item, item)
        root = item
        while self.parent[root] != root:
            root = self.parent[root]
        while self.parent[item] != root:
            self.parent[item], item = root, self.parent[item]
        return root

    def union(self, left: int, right: int) -> None:
        a, b = self.find(left), self.find(right)
        if a != b:
            self.parent[b] = a


def _jaccard(left: str, right: str) -> float:
    a, b = set(left.split()), set(right.split())
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


def _days_between(first: str, second: str) -> int:
    """Days between two ISO dates, or a large number if either is unusable."""
    from datetime import date

    try:
        left = date.fromisoformat(first)
        right = date.fromisoformat(second)
    except (TypeError, ValueError):
        return 10 ** 6
    return abs((left - right).days)


def cluster_stories(
    articles: list[StoryArticle],
    *,
    threshold: float = STORY_THRESHOLD,
    window_days: int = STORY_WINDOW_DAYS,
) -> dict[int, set[str]]:
    """Map each article id to the publishers that carried its story.

    The article itself always counts, so a story nobody else repeated still
    has a coverage of one.
    """
    union = _Union()
    by_id = {article.id: article for article in articles}
    for article in articles:
        union.find(article.id)

    for article in articles:
        if article.duplicate_of is not None and article.duplicate_of in by_id:
            union.union(article.id, article.duplicate_of)

    # Comparisons are bucketed by ticker: two stories about different
    # companies are not the same story, however similar the wording.
    buckets: dict[str, list[StoryArticle]] = {}
    for article in articles:
        for ticker in article.tickers:
            buckets.setdefault(ticker, []).append(article)

    for group in buckets.values():
        if len(group) < 2:
            continue
        group.sort(key=lambda a: a.day)
        for index, left in enumerate(group):
            for right in group[index + 1:]:
                if left.id == right.id:
                    continue
                if _days_between(left.day, right.day) > window_days:
                    continue
                if not left.tickers & right.tickers:
                    continue
                if _jaccard(left.tokens, right.tokens) >= threshold:
                    union.union(left.id, right.id)

    clusters: dict[int, set[str]] = {}
    for article in articles:
        root = union.find(article.id)
        clusters.setdefault(root, set()).add(article.domain or "")
    # A blank domain is not a publisher.
    for publishers in clusters.values():
        publishers.discard("")

    result: dict[int, set[str]] = {}
    for article in articles:
        publishers = set(clusters.get(union.find(article.id), set()))
        publishers.add(article.domain or "")
        publishers.discard("")
        result[article.id] = publishers
    return result
