"""A checked explanation, as it is stored and shown.

Unlike the answer of the model it holds what belongs beside each statement: the news items
instead of their ids, the base rate of the outlook, and the ratings before and after the
news adjustment.
"""

from datetime import date
from enum import StrEnum

from pydantic import BaseModel, ConfigDict

from stock_scanner.explain.base_rate import BaseRate
from stock_scanner.explain.schema import Direction, NewsKind
from stock_scanner.rating import AdjustedRating


class ExplanationState(StrEnum):
    """Whether a stock has an explanation."""

    WRITTEN = "written"
    FAILED = "failed"
    NONE = "none"


class Record(BaseModel):
    """Base of what is stored as JSON: unknown keys are errors, values are read-only."""

    model_config = ConfigDict(extra="forbid", frozen=True)


class NewsSource(Record):
    """A news item that a statement relies on. `link` is None if it has no web address."""

    id: str
    headline: str
    source: str
    date: date
    link: str | None


class SourcedClaim(Record):
    """One statement about the news with the items it rests on."""

    text: str
    sources: list[NewsSource]


class News(Record):
    """What the news says; `relevant` is False if none of it is about the company."""

    relevant: bool
    summary: str
    claims: list[SourcedClaim]


class NewsAdjustment(Record):
    """The points that the news adds to every rating; `source` is None for 0 points.

    `news_kind` is None if it is not known: in what was written before it was asked for.
    """

    points: int
    reason: str
    source: NewsSource | None
    news_kind: NewsKind | None = None


class Outlook(Record):
    """An outlook that can be scored later, and the base rate it is to be compared with.

    `base_rate` is None if the backtest has too few cases of any kind.
    """

    direction: Direction
    probability_percent: int
    horizon_sessions: int
    difference_from_base_rate: str
    base_rate: BaseRate | None


class Invalidation(Record):
    """The text about the invalidation level, and the level, which code computed.

    `price` and `name` are None if there is no support below the close.
    """

    text: str
    price: float | None
    name: str | None


class Explanation(Record):
    """The explanation of one stock. `ratings` holds its ratings by strategy.

    In one from before the strategies they are retired ratings (`RETIRED_RATINGS`).
    """

    why_now: str
    company_quality: str
    what_to_expect: str
    outlook: Outlook
    risks: list[str]
    invalidation: Invalidation
    news: News
    news_adjustment: NewsAdjustment
    ratings: dict[str, AdjustedRating]
