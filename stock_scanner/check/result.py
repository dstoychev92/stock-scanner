"""A check as it is stored and shown.

`StockCheck` is what code found out, `WrittenCheck` what a model, or the stand-in, wrote about it.
Both are stored whole, so that a check can be shown again without computing anything.
"""

from dataclasses import dataclass
from datetime import date, datetime
from enum import StrEnum

from pydantic import AliasChoices, Field

from stock_scanner.chance.score import StockChance
from stock_scanner.check.reaction import Reaction
from stock_scanner.explain.explanation import Explanation, NewsSource, Record
from stock_scanner.invalidation import InvalidationSource


class Topic(Record):
    """What happened in one matter, with the news items that say so."""

    title: str
    text: str
    sources: list[NewsSource]


class ReactionStatement(Record):
    """What is said about the price reaction, and the news sessions that it is about."""

    text: str
    sessions: list[date]


class CheckParts(Record):
    """What a check has beyond an explanation."""

    what_happened: list[Topic]
    price_reaction: list[ReactionStatement]
    what_to_watch: list[str]


class WrittenCheck(Record):
    """The checked answer: an explanation like that of a daily run, and the parts of a check."""

    explanation: Explanation
    parts: CheckParts


class LatestQuote(Record):
    """The latest price, for display only.

    Attributes:
        price: The price.
        time: When it is from. Free quotes can be delayed.
        change: The move since the close of the as-of session as a fraction; None if the price
            is not from a later session.
    """

    price: float
    time: datetime
    change: float | None


class CheckedNews(Record):
    """A news item of a check. `session` is its news session."""

    id: str
    published_at: datetime
    session: date
    headline: str
    source: str
    link: str | None


class CheckedRating(Record):
    """One rating, without a news adjustment.

    In a check stored before the strategies the parts have the names of the two ratings of then.
    """

    signs: float = Field(validation_alias=AliasChoices("signs", "timing"))
    rating: float = Field(validation_alias=AliasChoices("rating", "buy"))
    signs_only: bool = Field(validation_alias=AliasChoices("signs_only", "timing_only"))


class CheckedLevel(Record):
    """The invalidation level, what it comes from and what that is called."""

    price: float
    source: InvalidationSource
    name: str


class CheckedStock(Record):
    """The rating of the stock on the as-of date and what belongs to it.

    Attributes:
        ratings: The ratings by strategy; in checks stored before the strategies by the id of a
            retired rating (`RETIRED_RATINGS`).
        best_strategy: The strategy that fits it best; None if none does, and in such old checks.
        group_scores: Score per signal group.
        signals: Ids of the active signals.
        invalidation: The invalidation level; None if there is none.
        quality: The quality rating; None without one.
        quality_from: When the company figures were downloaded; None without usable ones.
        no_quality_reason: Why there is no quality rating; None if there is one.
        earnings: Date of the next report; None if none is known.
        earnings_sessions: Sessions to it from the as-of date.
        earnings_soon: The flag `EARN`.
        chance: The chance of gain; None if there is no model, and in checks stored before it
            existed.
        warnings: Ids of the active warning signs; None in checks stored before there were any.
    """

    ratings: dict[str, CheckedRating]
    best_strategy: str | None = None
    group_scores: dict[str, float]
    signals: list[str]
    invalidation: CheckedLevel | None
    quality: float | None
    quality_from: datetime | None
    no_quality_reason: str | None = Field(
        validation_alias=AliasChoices("no_quality_reason", "timing_only_reason")
    )
    earnings: date | None
    earnings_sessions: int | None
    earnings_soon: bool
    chance: StockChance | None = None
    warnings: list[str] | None = None


class StockCheck(Record):
    """What code found out about one stock.

    Attributes:
        ticker: Canonical ticker.
        name: Company name, for a stock in no member list from its company profile; the ticker if it
            is unknown.
        sector: Its sector, from the same place; a text saying so if it is unknown.
        checked_at: When the data was downloaded.
        as_of: The last finished session with a price of the stock. All figures are as of it.
        close: The price at which it traded at that close.
        scan_date: The date of the market conditions, and the newest one on which the other
            stocks are compared with this one.
        backtest_as_of: The date of the backtest behind the statistics and base rates.
        market_score: The market conditions number; None if it is unknown.
        market_text: The market conditions in words.
        benchmark: The index fund that the reactions are compared with.
        reaction_sessions: How many sessions the following move covers.
        volume_sessions: How many sessions the mean volume covers.
        news_days: How many calendar days the news goes back.
        news_downloaded: Whether earnings date and news were both downloaded for this check. If
            not, what earlier runs stored is used.
        news: The items used, newest first.
        news_left_out: How many further items the sessions had.
        reactions: One per news session, the newest first.
        rated: The rating; None for a stock that has none.
        not_rated_because: Why it has none, as sentences; empty if it has one.
        quote: The latest price; None if it could not be downloaded.
        notices: What was skipped or failed, in plain words.
        weights_version: Version of the weights in the rating; 0 for those of the settings files,
            and in checks stored before there were versions.
    """

    ticker: str
    name: str
    sector: str
    checked_at: datetime
    as_of: date
    close: float
    scan_date: date
    backtest_as_of: date
    market_score: float | None
    market_text: str
    benchmark: str
    reaction_sessions: int
    volume_sessions: int
    news_days: int
    news_downloaded: bool
    news: list[CheckedNews]
    news_left_out: int
    reactions: list[Reaction]
    rated: CheckedStock | None
    not_rated_because: list[str]
    quote: LatestQuote | None
    notices: list[str]
    weights_version: int = 0


class CheckState(StrEnum):
    """How far a check came. Code computed its part in every state.

    `unrated`: the stock has no rating, so no model was asked. `not_written`: the cost limit is
    reached, or there is no model. `failed`: the model gave no usable answer.
    """

    WRITTEN = "written"
    UNRATED = "unrated"
    NOT_WRITTEN = "not_written"
    FAILED = "failed"


class CheckOrigin(StrEnum):
    """Where a result comes from.

    `new`: made now. `cached`: a recent check, nothing was downloaded. `unchanged`: the data is
    new, but says the same as at the time of the stored answer, which was kept.
    """

    NEW = "new"
    CACHED = "cached"
    UNCHANGED = "unchanged"


@dataclass(frozen=True)
class Author:
    """Who wrote an answer: the provider, the model asked for, and the one that answered."""

    provider: str
    model: str
    answered_by: str | None


@dataclass(frozen=True)
class CheckResult:
    """The outcome of asking for a check.

    Attributes:
        check: What code found out.
        state: Whether there is a written part.
        origin: Whether it is new.
        answer: The written part; None unless the state is `written`.
        author: Who wrote it, or failed to; None if nobody was asked.
        written_at: When the answer was written; None without one. If the origin is
            `unchanged`, nothing has changed since then.
        problem: Why there is no written part; None if there is one or the stock is unrated.
    """

    check: StockCheck
    state: CheckState
    origin: CheckOrigin
    answer: WrittenCheck | None = None
    author: Author | None = None
    written_at: datetime | None = None
    problem: str | None = None
