"""The summary of the scored outlooks that lessons are drawn from. Pure and repeatable.

Only outlooks of AI models that count for the track record are in it, with outcomes known on the
day of the review. It is a plain document: what the model that proposes lessons is given, and what
every number of cases in a lesson is taken from.
"""

from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from datetime import date
from enum import StrEnum

from pydantic import BaseModel, ConfigDict

from stock_scanner.config import LearningSettings, Settings, TrackRecordSettings
from stock_scanner.explain.schema import Direction
from stock_scanner.explain.texts import NEWS_KIND_NAMES
from stock_scanner.history.entry import LogEntry
from stock_scanner.history.outcomes import Outcome
from stock_scanner.learning.parts import outcomes_known_on
from stock_scanner.market_calendar import MarketCalendar
from stock_scanner.numeric import without_rounding_errors
from stock_scanner.signals.definitions import GROUP_NAMES, SignalGroup
from stock_scanner.strategies import Strategy, rating_name
from stock_scanner.track_record.cases import (
    OutcomeKey,
    ScoredForecast,
    known_returns,
    model_forecast,
    model_outlooks,
    outlook_horizon,
    scored,
)
from stock_scanner.track_record.figures import AdjustedCase, forecast_figures, rating_correlations

# The value of a category for an entry that does not say.
UNKNOWN = "unknown"
# The strategy of a stock that none fits.
NO_STRATEGY = "none"


class CategoryKind(StrEnum):
    """What outlooks are put into groups by."""

    STRATEGY = "strategy"
    SIGNAL_GROUP = "signal_group"
    NEWS_KIND = "news_kind"
    SECTOR = "sector"
    MARKET_CONDITIONS = "market_conditions"
    DIRECTION = "direction"


CATEGORY_NAMES = {
    CategoryKind.STRATEGY: "Best strategy",
    CategoryKind.SIGNAL_GROUP: "Active signal group",
    CategoryKind.NEWS_KIND: "Kind of news",
    CategoryKind.SECTOR: "Sector",
    CategoryKind.MARKET_CONDITIONS: "Market conditions",
    CategoryKind.DIRECTION: "Direction of the outlook",
}


class SummaryPart(BaseModel):
    """Base of the parts of the document: unknown keys are errors, values are read-only."""

    model_config = ConfigDict(extra="forbid", frozen=True)


class AdjustmentFigures(SummaryPart):
    """Whether the news adjustment made a rating better at ranking the returns.

    Attributes:
        strategy: The strategy of the rating.
        cases: Number of cases with a known return over the default horizon.
        base: Rank correlation of the return with the rating before the news, from -1 to 1; None
            with fewer than three cases or without differences, like the next.
        adjusted: The same after the news.
        did_better: Whether the second is higher; None if one of them is not known.
    """

    strategy: Strategy
    cases: int
    base: float | None
    adjusted: float | None
    did_better: bool | None


class CategoryFigures(SummaryPart):
    """How the outlooks of one category did. Shares are fractions.

    Attributes:
        kind: What the category is about.
        value: Which one it is; `kind` and `value` together name it.
        name: The value in words.
        cases: Number of scored outlooks.
        true_share: Share of them that came true.
        mean_probability: The mean of the probabilities that were stated.
        adjustments: What the news adjustments were worth, per strategy.
    """

    kind: CategoryKind
    value: str
    name: str
    cases: int
    true_share: float
    mean_probability: float
    adjustments: list[AdjustmentFigures]

    @property
    def gap(self) -> float:
        """How much more often they came true than stated; below zero if less often."""
        return float(without_rounding_errors(self.true_share - self.mean_probability))


class Miss(SummaryPart):
    """An outlook with a high probability that did not come true.

    Attributes:
        scan_date: The date that it was about.
        ticker: The stock.
        direction: What was expected.
        probability_percent: How likely that was said to be.
        horizon_sessions: Over how many sessions.
        return_percent: What the price really did.
        outlook_reason: Why the probability was chosen, in the words of the model.
        news_adjustment: The points of the news adjustment.
        news_reason: The reason for them, in the words of the model.
    """

    scan_date: date
    ticker: str
    direction: Direction
    probability_percent: int
    horizon_sessions: int
    return_percent: float
    outlook_reason: str
    news_adjustment: int
    news_reason: str


class LearningSummary(SummaryPart):
    """The whole summary.

    Attributes:
        until: Only outcomes known on this day are in it.
        cases: Number of scored outlooks.
        true_share: Share of them that came true; None without a case, like the next.
        mean_probability: The mean of the probabilities that were stated.
        categories: The figures per category, those with a case only.
        largest_misses: The wrong outlooks with the highest probabilities.
    """

    until: date
    cases: int
    true_share: float | None
    mean_probability: float | None
    categories: list[CategoryFigures]
    largest_misses: list[Miss]

    def category(self, kind: CategoryKind, value: str) -> CategoryFigures | None:
        """Return a category; None if the summary does not have it."""
        return next(
            (entry for entry in self.categories if (entry.kind, entry.value) == (kind, value)), None
        )


@dataclass(frozen=True)
class ScoredOutlook:
    """An outlook that counts, with what the price did."""

    entry: LogEntry
    return_percent: float
    forecast: ScoredForecast


def scored_outlooks(
    entries: Iterable[LogEntry],
    outcomes: Iterable[Outcome],
    day: date,
    settings: TrackRecordSettings,
    calendar: MarketCalendar,
) -> list[ScoredOutlook]:
    """Return the outlooks of AI models that count and whose outcome was known on a day.

    What counts is decided by `model_outlooks`: no sample, nothing that was logged late, and the
    first outlook of a model for a stock and scan date. Beyond that, a stock that was logged only
    because the user holds it does not count: what the user holds must not reach a model this way.

    Args:
        entries: Entries with an explanation, in the order of the log.
        outcomes: The stored outcomes.
        day: The day; later outcomes are ignored.
        settings: When an outlook is late.
        calendar: The sessions of the exchange.
    """
    returns = known_returns(outcomes_known_on(day, outcomes))
    own = [entry for entry in entries if not entry.held_only]
    return [
        ScoredOutlook(entry, returns[key], scored(model_forecast(entry), returns[key]))
        for entry in model_outlooks(own, settings, calendar)
        if (key := (entry.ticker, entry.scan_date, outlook_horizon(entry))) in returns
    ]


def summarise_outlooks(
    entries: Sequence[LogEntry],
    outcomes: Sequence[Outcome],
    day: date,
    settings: Settings,
    calendar: MarketCalendar,
) -> LearningSummary:
    """Return the summary as of a day; the arguments are those of `scored_outlooks`."""
    outlooks = scored_outlooks(entries, outcomes, day, settings.track_record, calendar)
    returns = known_returns(outcomes_known_on(day, outcomes))
    rules = settings.learning
    overall = forecast_figures([own.forecast for own in outlooks], settings.track_record)
    categories = []
    for kind in CategoryKind:
        members: dict[str, list[ScoredOutlook]] = {}
        for outlook in outlooks:
            for value in _VALUES[kind](outlook.entry, rules):
                members.setdefault(value, []).append(outlook)
        for value in sorted(members):
            figures = forecast_figures(
                [own.forecast for own in members[value]], settings.track_record
            )
            categories.append(
                CategoryFigures(
                    kind=kind,
                    value=value,
                    name=category_value_name(kind, value),
                    cases=figures.cases,
                    true_share=figures.true_share,
                    mean_probability=figures.mean_probability,
                    adjustments=_adjustments(members[value], returns, settings),
                )
            )
    wrong = [own for own in outlooks if not own.forecast.came_true]
    wrong.sort(
        key=lambda own: (-own.forecast.probability_percent, own.entry.scan_date, own.entry.ticker)
    )
    return LearningSummary(
        until=day,
        cases=overall.cases,
        true_share=overall.true_share,
        mean_probability=overall.mean_probability,
        categories=categories,
        largest_misses=[_miss(own) for own in wrong[: rules.largest_misses]],
    )


def market_band(score: float | None, limits: Sequence[float]) -> str:
    """Return the band of a market conditions number, by the limits between the bands."""
    if score is None:
        return UNKNOWN
    if score < limits[0]:
        return f"below {limits[0]:g}"
    if score >= limits[-1]:
        return f"{limits[-1]:g} or more"
    lower = max(limit for limit in limits if limit <= score)
    upper = min(limit for limit in limits if limit > score)
    return f"{lower:g} to {upper:g}"


def category_value_name(kind: CategoryKind, value: str) -> str:
    """Return the value of a category in words."""
    if value == UNKNOWN:
        return "Not known"
    match kind:
        case CategoryKind.STRATEGY:
            return "No strategy fitted" if value == NO_STRATEGY else rating_name(value)
        case CategoryKind.SIGNAL_GROUP:
            return GROUP_NAMES[SignalGroup(value)]
        case CategoryKind.NEWS_KIND:
            return NEWS_KIND_NAMES[value]
        case CategoryKind.DIRECTION:
            return value.capitalize()
        case _:
            return value


def _news_kinds(entry: LogEntry, _: LearningSettings) -> list[str]:
    kind = entry.explanation.content.news_adjustment.news_kind
    return [UNKNOWN if kind is None else kind.value]


# The values of an entry per kind. Only signal groups can have several, or none.
_VALUES: dict[CategoryKind, Callable[[LogEntry, LearningSettings], list[str]]] = {
    CategoryKind.STRATEGY: lambda entry, _: [entry.best_strategy or NO_STRATEGY],
    CategoryKind.SIGNAL_GROUP: lambda entry, _: [
        group for group, score in entry.group_scores.items() if score > 0
    ],
    CategoryKind.NEWS_KIND: _news_kinds,
    CategoryKind.SECTOR: lambda entry, _: [entry.sector or UNKNOWN],
    CategoryKind.MARKET_CONDITIONS: lambda entry, settings: [
        market_band(entry.market_score, settings.market_bands)
    ],
    CategoryKind.DIRECTION: lambda entry, _: [entry.explanation.content.outlook.direction.value],
}


def _adjustments(
    outlooks: Sequence[ScoredOutlook], returns: dict[OutcomeKey, float], settings: Settings
) -> list[AdjustmentFigures]:
    horizon = settings.backtest.default_horizon
    cases = [
        AdjustedCase(
            own.entry.adjustment,
            returns[key],
            {name: (rating.base, rating.final) for name, rating in own.entry.ratings.items()},
        )
        for own in outlooks
        if (key := (own.entry.ticker, own.entry.scan_date, horizon)) in returns
    ]
    return [
        AdjustmentFigures(
            strategy=Strategy(own.rating),
            cases=own.cases,
            base=own.base,
            adjusted=own.final,
            did_better=None
            if own.base is None or own.final is None
            else bool(without_rounding_errors(own.final - own.base) > 0),
        )
        for own in rating_correlations(cases, list(map(str, Strategy)), settings.track_record)
    ]


def _miss(outlook: ScoredOutlook) -> Miss:
    content = outlook.entry.explanation.content
    return Miss(
        scan_date=outlook.entry.scan_date,
        ticker=outlook.entry.ticker,
        direction=content.outlook.direction,
        probability_percent=content.outlook.probability_percent,
        horizon_sessions=content.outlook.horizon_sessions,
        return_percent=outlook.return_percent,
        outlook_reason=content.outlook.difference_from_base_rate,
        news_adjustment=content.news_adjustment.points,
        news_reason=content.news_adjustment.reason,
    )
