"""Builders for the tests of learning from results."""

from collections.abc import Iterable, Sequence
from contextlib import closing
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta

from stock_scanner.config import Settings
from stock_scanner.explain.schema import NewsKind
from stock_scanner.history.entry import LogEntry
from stock_scanner.history.outcomes import Outcome
from stock_scanner.learning.lessons import LessonProposal
from stock_scanner.learning.parts import (
    BacktestParts,
    DateDifferences,
    LiveFigures,
    PartFigures,
    PartHistory,
    SideFigures,
    YearFigures,
)
from stock_scanner.learning.proposals import Proposal, StoredProposal
from stock_scanner.learning.review import Review, make_review
from stock_scanner.learning.summary import CategoryKind
from stock_scanner.learning.weights import WeightProposal
from stock_scanner.market_calendar import MarketCalendar
from stock_scanner.storage.history_store import HistoryStore
from stock_scanner.storage.learning_store import LearningStore
from stock_scanner.strategies import Strategy
from tests.history_helpers import log_entry, outcome, written

NOW = datetime(2024, 9, 2, 12, tzinfo=UTC)
FIRST_DAY = date(2024, 6, 14)


def figures(on: int, off: int, difference: float) -> PartFigures:
    """Figures with these numbers of cases; a side without a case has no return."""

    def side(cases: int, mean: float) -> SideFigures:
        return SideFigures(cases, mean, 0.5) if cases else SideFigures(0, None, None)

    return PartFigures(side(on, difference), side(off, 0.0))


def live_figures_of(
    on: int, off: int, difference: float, deviation: float | None = 0.2, dates: int = 10
) -> LiveFigures:
    """Such figures of logged stocks, with the same difference per scan date.

    With the usual deviation over the usual ten dates a difference of 0.5 points is clear.
    """
    own = figures(on, off, difference)
    return LiveFigures(own.on, own.off, DateDifferences(dates, difference, deviation))


def past(difference: float, years: Sequence[float] = (0.2,) * 11) -> PartHistory:
    """A backtest with this difference overall and in each of its years."""
    return PartHistory(
        figures(500, 500, difference),
        tuple(YearFigures(2015 + n, figures(50, 50, own)) for n, own in enumerate(years)),
    )


def backtest_of(settings: Settings, difference: float = 0.2) -> BacktestParts:
    """The same backtest for every part."""
    return BacktestParts(
        FIRST_DAY,
        {
            strategy: {
                part: past(difference, (difference,) * 11)
                for part in settings.strategies.of(strategy).components
            }
            for strategy in Strategy
        },
    )


def weight_proposal(
    on: int = 40, off: int = 20, *, old: float = 2.0, new: float = 2.25, **changes: object
) -> WeightProposal:
    """A proposal for the entry trigger; with 20 cases on both sides the rule makes it."""
    proposal = WeightProposal(
        strategy=Strategy.SHORT_TERM,
        part="entry_trigger",
        horizon=5,
        old_weight=old,
        new_weight=new,
        live=live_figures_of(on, off, 0.5),
        backtest=past(0.2),
        good_years=11,
        years=11,
    )
    return replace(proposal, **changes)


def lesson_proposal(cases: int = 20, **changes: object) -> LessonProposal:
    """A lesson about outlooks after an analyst rating, which came true less often than stated."""
    lesson = LessonProposal(
        kind=CategoryKind.NEWS_KIND,
        value="analyst_rating",
        value_name="Analyst rating",
        text="Give a changed analyst rating less weight.",
        why="Such outlooks came true less often than stated.",
        cases=cases,
        true_share=0.4,
        mean_probability=0.6,
        gap=-0.2,
    )
    return replace(lesson, **changes)


def empty_review(settings: Settings, moment: datetime = NOW) -> Review:
    """A review of an empty log."""
    return make_review(
        [], [], backtest_of(settings), [], [], 0, [], settings, MarketCalendar(settings.market),
        moment,
    ).review  # fmt: skip


def propose(settings: Settings, *proposals: Proposal, moment: datetime = NOW) -> list[int]:
    """Store a review with these proposals and return their ids."""
    with closing(LearningStore(settings.storage.app_db)) as store:
        review = store.add_review(empty_review(settings, moment), proposals, [], settings.learning)
        return [stored.id for stored in store.proposals_of(review.id)]


def stored_proposal(settings: Settings, number: int) -> StoredProposal:
    """Read a proposal."""
    with closing(LearningStore(settings.storage.app_db)) as store:
        found = store.proposal(number)
    assert found is not None
    return found


def outlooks(
    count: int,
    true: int,
    *,
    probability: int = 70,
    news_kind: NewsKind | None = NewsKind.ANALYST_RATING,
    prefix: str = "S",
    model: str = "m",
    provider: str = "anthropic",
    **values: object,
) -> tuple[list[LogEntry], list[Outcome]]:
    """Return logged outlooks "above after 20 sessions" of one day; the first `true` come true."""
    entries, outcomes = [], []
    for number in range(count):
        explanation = written(probability, provider=provider, model=model, points=5)
        news = explanation.content.news_adjustment.model_copy(update={"news_kind": news_kind})
        explanation = replace(
            explanation,
            content=explanation.content.model_copy(update={"news_adjustment": news}),
        )
        ticker = f"{prefix}{number}"
        entries.append(log_entry(ticker, explanation=explanation, **values))
        change = 1.0 if number < true else -1.0 - number / 100
        outcomes.append(outcome(ticker, change=change))
    return entries, outcomes


def log(settings: Settings, entries: Iterable[LogEntry], outcomes: Iterable[Outcome]) -> None:
    """Store entries with their outcomes."""
    with closing(HistoryStore(settings.storage.app_db)) as store:
        store.add_entries(list(entries))
        store.add_outcomes(list(outcomes))


def later(days: int) -> datetime:
    """The usual moment of these tests, some days later."""
    return NOW + timedelta(days=days)
