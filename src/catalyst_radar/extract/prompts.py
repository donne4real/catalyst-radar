"""Prompts for the extractors.

One prompt per channel, one JSON contract for both. The wording does real
work: a model that has to produce a *verbatim* span of the source is much
harder to hallucinate with, because the span has to exist. The guards check
that span afterwards, so a model that cannot quote honestly does not get to
speak for the company it invented.
"""
from __future__ import annotations

from ..candidates import Candidate

EVENT_TYPES = (
    "earnings",
    "guidance",
    "mna",
    "management",
    "regulatory",
    "product",
    "litigation",
    "financing",
    "macro",
    "other",
)
DIRECTIONS = ("positive", "negative", "neutral", "unclear")

NEWS_SYSTEM = (
    "You are a financial news event extractor. You are exacting: you never "
    "invent a company, a number or a quotation, and you reply with JSON only."
)

FILING_SYSTEM = (
    "You are an SEC filing interpreter. You are exacting: you never invent a "
    "company, a number or a quotation, and you reply with JSON only."
)

_NEWS_BODY = """\
HEADLINE:
{headline}

CANDIDATE COMPANIES (companies this headline names):
{candidates}

TASK
Decide whether this headline reports an event that could move the share price
of a specific company, and if so which one.

RULES
- "relevant" is true only when the headline reports something about one of
  the candidate companies that a trader would care about: results or guidance,
  a deal, a leadership change, a regulatory or legal problem, a product or
  financing event.
- A headline that merely mentions a company is NOT relevant: local crime,
  sport, lifestyle, opinion, marketing, product reviews, personal finance
  advice, or market commentary that names no company.
- "ticker" must be exactly one of the candidate tickers. Never use a ticker
  that is not listed above, and never guess. Use null if none applies.
- "quoted_sentence" must be copied VERBATIM from the headline as one
  continuous span of the headline text. Never paraphrase it, never extend it,
  never invent it.
- "summary" is one short sentence, in your own words, saying what happened.
- "confidence" is your own confidence, from 0.0 to 1.0.
- "event_type" is one of: {event_types}.
- "direction" is one of: {directions}.
- "is_recap" is true if the headline merely recaps a stock price move that already
  happened (e.g. "shares fell 3%", "Why X stock jumped") or routine analyst
  commentary, rather than reporting a fresh primary business catalyst.
- "materiality" is "high" (earnings/guidance beat or cut, FDA Phase 3/approval,
  major M&A >5% of value, major DOJ/SEC enforcement or contract), "medium"
  (meaningful product, management or regional deal), or "low" (minor startup
  investment, routine ex-dividend date, vague opinion or small test).
- "surprise" is one of: beat_and_raise, positive_surprise, inline,
  negative_surprise, unscheduled, unknown.
- "time_horizon" is "immediate" (impacts earnings/shares now), "multi_quarter"
  (next 1-4 quarters), or "distant_rumor" (speculation, "considering/weighs",
  or 2027+ product roadmap rumor).

OUTPUT - a single JSON object and nothing else:
{{"relevant": true, "ticker": "AAPL", "event_type": "earnings",
 "direction": "positive", "confidence": 0.82, "is_recap": false,
 "materiality": "high", "surprise": "beat_and_raise", "time_horizon": "immediate",
 "quoted_sentence": "the words you copied", "summary": "one sentence"}}
"""

_NO_CANDIDATE_BODY = """\
HEADLINE:
{headline}

TASK
No company on the watchlist is named in this headline. Decide whether the
headline reports a market-wide event - interest rates, inflation, an index
move, a macro shock, a market-wide sell-off - or nothing that belongs to a
single company.

RULES
- Market-wide event: "relevant" true, "ticker" null, "event_type" "macro".
- Otherwise: "relevant" false, "ticker" null, "event_type" "other",
  "direction" "neutral", "summary" empty.
- "quoted_sentence" must be copied VERBATIM from the headline as one
  continuous span of the headline text.
- "confidence" is your own confidence, from 0.0 to 1.0.

OUTPUT - a single JSON object and nothing else:
{{"relevant": true, "ticker": null, "event_type": "macro",
 "direction": "negative", "confidence": 0.7,
 "quoted_sentence": "the words you copied", "summary": "one sentence"}}
"""

_FILING_BODY = """\
COMPANY: {company} ({ticker})
SEC 8-K ITEM CODES: {items}
EVENT TYPE FROM THE ITEM CODES: {event_type}

FILING EXCERPT:
{text}

TASK
Say in one sentence what this filing reports that could move the share price.
The item codes already classify the event; do not contradict them.

RULES
- "ticker" is {ticker}. Use it exactly.
- "event_type" is one of: {event_types}. Keep the one given above unless the
  text clearly contradicts it.
- "direction" is one of: {directions}.
- "quoted_sentence" must be copied VERBATIM from the filing excerpt as one
  continuous span of that text. Never paraphrase it, never invent it.
- "summary" is one short sentence, in your own words, saying what happened.
- "confidence" is your own confidence, from 0.0 to 1.0.
- "is_recap" is false for primary SEC filings.
- "materiality" is "high", "medium", or "low" based on financial impact.
- "surprise" is one of: beat_and_raise, positive_surprise, inline,
  negative_surprise, unscheduled, unknown.
- "time_horizon" is "immediate", "multi_quarter", or "distant_rumor".
- If the excerpt contains nothing that could move the price, set "relevant"
  false and leave "summary" empty.

OUTPUT - a single JSON object and nothing else:
{{"relevant": true, "ticker": "{ticker}", "event_type": "{event_type}",
 "direction": "positive", "confidence": 0.8, "is_recap": false,
 "materiality": "high", "surprise": "positive_surprise", "time_horizon": "immediate",
 "quoted_sentence": "the words you copied", "summary": "one sentence"}}
"""


def _candidate_lines(candidates: list[Candidate]) -> str:
    if not candidates:
        return "(none)"
    return "\n".join(f"- {c.ticker} — {c.name}" for c in candidates)


def build_news_prompt(headline: str, candidates: list[Candidate]) -> str:
    """The prompt for one headline."""
    if candidates:
        return _NEWS_BODY.format(
            headline=headline,
            candidates=_candidate_lines(candidates),
            event_types=", ".join(EVENT_TYPES),
            directions=", ".join(DIRECTIONS),
        )
    return _NO_CANDIDATE_BODY.format(headline=headline)


def build_filing_prompt(
    ticker: str,
    company: str,
    items: str,
    event_type: str,
    text: str,
) -> str:
    """The prompt for one SEC filing."""
    return _FILING_BODY.format(
        ticker=ticker,
        company=company,
        items=items or "none",
        event_type=event_type or "other",
        text=text,
        event_types=", ".join(EVENT_TYPES),
        directions=", ".join(DIRECTIONS),
    )
