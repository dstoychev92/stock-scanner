"""One review: how the parts and the outlooks did, and what follows from it by the rules. Pure."""

from collections.abc import Sequence
from dataclasses import dataclass, field, replace
from datetime import UTC, date, datetime, timedelta

from stock_scanner.config import Settings
from stock_scanner.history.entry import LogEntry
from stock_scanner.history.outcomes import Outcome
from stock_scanner.learning.lessons import (
    ApprovedLesson,
    LessonFlag,
    LessonProposal,
    lesson_flag,
    pattern_is_gone,
)
from stock_scanner.learning.parts import (
    BacktestParts,
    LiveFigures,
    PartHistory,
    first_live_day,
    live_entries,
    live_figures,
    live_part_figures,
    outcomes_known_on,
    part_horizon,
    quality_is_on,
)
from stock_scanner.learning.proposals import StoredProposal
from stock_scanner.learning.summary import LearningSummary, summarise_outlooks
from stock_scanner.learning.weights import (
    PartVerdict,
    WeightProposal,
    WeightsVersion,
    judge_part,
)
from stock_scanner.market_calendar import MarketCalendar
from stock_scanner.numeric import without_rounding_errors
from stock_scanner.strategies import Strategy
from stock_scanner.track_record.cases import model_outlooks
from stock_scanner.track_record.record import AdjustmentRecord, adjustment_record

# In the place of the id of a part, for the share of company quality in a strategy.
QUALITY_PART = "quality"


@dataclass(frozen=True)
class PartReview:
    """What a review says about a part of a strategy.

    Attributes:
        strategy: The strategy.
        part: Id of its component, or `QUALITY_PART`.
        horizon: Sessions over which the returns are measured.
        weight: The weight in effect; None for company quality.
        live: What followed the logged stocks.
        backtest: What followed on past prices; None for company quality, whose past is not known.
        verdict: Whether a change is proposed, or why not.
        new_weight: The proposed weight, also that of an earlier proposal that still waits.
        good_years: Years of the backtest with the same sign as its difference over everything.
        years: Its years with cases on both sides.
        other_part: For `OTHER_PART_FIRST` the part whose change is proposed or waits, for
            `CHANGED_RECENTLY` the one whose weight was changed, also if it is this one; else None.
    """

    strategy: Strategy
    part: str
    horizon: int
    weight: float | None
    live: LiveFigures
    backtest: PartHistory | None
    verdict: PartVerdict
    new_weight: float | None = None
    good_years: int = 0
    years: int = 0
    other_part: str | None = None


@dataclass(frozen=True)
class Review:
    """A review as it is stored.

    Attributes:
        reviewed_at: When it was made.
        first_day: The scan date of the oldest logged case with a known outcome; None without any.
        last_day: The day of the review: later outcomes are not in it.
        weights_version: Version of the weights in effect.
        lessons_version: Version of the lessons in effect.
        backtest_as_of: The date of the prices behind the backtest figures.
        parts: Every part of every strategy, then company quality where it counts.
        adjustment: What the news adjustments of all AI models were worth.
        summary: The summary of the scored outlooks.
        flags: How the categories of the approved lessons do now.
        lessons_text: Where the lesson proposals come from, or why there are none.
        id: Its number in the store; None before it is stored.
    """

    reviewed_at: datetime
    first_day: date | None
    last_day: date
    weights_version: int
    lessons_version: int
    backtest_as_of: date
    parts: tuple[PartReview, ...]
    adjustment: AdjustmentRecord
    summary: LearningSummary
    flags: tuple[LessonFlag, ...]
    lessons_text: str = ""
    id: int | None = field(default=None, compare=False)


@dataclass(frozen=True)
class ReviewDraft:
    """A review before the lessons, and what it does to proposals.

    Attributes:
        review: The review.
        proposals: The changes of weights that it proposes.
        outdated: Ids of earlier open proposals that no longer hold.
    """

    review: Review
    proposals: tuple[WeightProposal, ...]
    outdated: tuple[int, ...]


def is_due(last: datetime | None, has_outcomes: bool, settings: Settings, moment: datetime) -> bool:
    """Return whether a scan run has to make a review.

    Args:
        last: When the last one with a live case was made; None if there is none. One without any
            case could say nothing, so it does not put off the next.
        has_outcomes: Whether there is a live case now (`first_live_day`).
        settings: How long a review counts.
        moment: The current time.
    """
    if last is None:
        return has_outcomes
    return moment >= next_review(last, settings)


def next_review(last: datetime, settings: Settings) -> datetime:
    """Return from when on a scan run makes the next review."""
    return last + timedelta(days=settings.learning.review_days)


def pausing_change(
    versions: Sequence[WeightsVersion], strategy: Strategy, settings: Settings, moment: datetime
) -> WeightsVersion | None:
    """Return the change after which a strategy gets no other one yet; None if there is none.

    A change that was taken back counts like an approved one: the weights moved in both cases.

    Args:
        versions: All versions of the weights, in any order.
        strategy: The strategy.
        settings: How long the pause is.
        moment: The current time.
    """
    own = [version for version in versions if version.strategy is strategy]
    newest = max(own, key=lambda version: version.version, default=None)
    if newest is None or moment >= next_review(newest.created_at, settings):
        return None
    return newest


def make_review(
    entries: Sequence[LogEntry],
    outcomes: Sequence[Outcome],
    backtest: BacktestParts,
    versions: Sequence[WeightsVersion],
    lessons: Sequence[ApprovedLesson],
    lessons_version: int,
    waiting: Sequence[StoredProposal],
    settings: Settings,
    calendar: MarketCalendar,
    moment: datetime,
) -> ReviewDraft:
    """Return the review of a moment, without lesson proposals.

    Args:
        entries: The entries about rated stocks, in the order of the log
            (`HistoryStore.rated_entries`).
        outcomes: The stored outcomes. Those decided after the day of the review are ignored.
        backtest: The figures of the parts on past prices.
        versions: All versions of the weights.
        lessons: The approved lessons in effect.
        lessons_version: Their version.
        waiting: The earlier proposals without a decision.
        settings: The settings in effect.
        calendar: The sessions of the exchange.
        moment: The current time.
    """
    day = moment.astimezone(UTC).date()
    known = outcomes_known_on(day, outcomes)
    cases = live_entries(entries)
    explained = [entry for entry in entries if entry.explanation is not None]
    summary = summarise_outlooks(explained, known, day, settings, calendar)
    parts, proposals, outdated = _review_weights(
        cases, known, backtest, versions, waiting, settings, moment
    )
    review = Review(
        reviewed_at=moment,
        first_day=first_live_day(cases, known),
        last_day=day,
        weights_version=settings.strategies.weights_version,
        lessons_version=lessons_version,
        backtest_as_of=backtest.as_of,
        parts=(*parts, *_review_quality(cases, known, settings)),
        adjustment=adjustment_record(
            model_outlooks(explained, settings.track_record, calendar), known, settings, calendar
        ),
        summary=summary,
        flags=tuple(lesson_flag(lesson, summary, settings.learning) for lesson in lessons),
    )
    return ReviewDraft(
        review, tuple(proposals), (*outdated, *_outdated_lessons(waiting, summary, settings))
    )


def _review_weights(
    cases: Sequence[LogEntry],
    outcomes: Sequence[Outcome],
    backtest: BacktestParts,
    versions: Sequence[WeightsVersion],
    waiting: Sequence[StoredProposal],
    settings: Settings,
    moment: datetime,
) -> tuple[list[PartReview], list[WeightProposal], list[int]]:
    """Return what the rule says about every weight, the new proposals and the outdated ones."""
    open_weights = {
        (stored.content.strategy, stored.content.part): stored
        for stored in waiting
        if isinstance(stored.content, WeightProposal)
    }
    parts, proposals, still_waiting = [], [], set()
    for strategy in Strategy:
        own = []
        changed = pausing_change(versions, strategy, settings, moment)
        for part, live in live_part_figures(cases, outcomes, strategy, settings).items():
            history = backtest.parts[strategy][part]
            weight = settings.strategies.of(strategy).weights[part]
            judged = judge_part(weight, live, history, settings.learning)
            verdict = judged.verdict
            if verdict is PartVerdict.PROPOSED:
                earlier = open_weights.get((strategy, part))
                # Nothing can be approved in the pause, so nothing goes on waiting either.
                if changed is not None:
                    verdict = PartVerdict.CHANGED_RECENTLY
                elif earlier is not None and (weight, judged.new_weight) == (
                    earlier.content.old_weight,
                    earlier.content.new_weight,
                ):
                    verdict = PartVerdict.WAITING
                    still_waiting.add(earlier.id)
            has_weight = verdict in (PartVerdict.PROPOSED, PartVerdict.WAITING)
            own.append(
                PartReview(
                    strategy=strategy,
                    part=part,
                    horizon=part_horizon(strategy, settings),
                    weight=weight,
                    live=live,
                    backtest=history,
                    verdict=verdict,
                    new_weight=judged.new_weight if has_weight else None,
                    good_years=judged.good_years,
                    years=judged.years,
                    other_part=changed.part if verdict is PartVerdict.CHANGED_RECENTLY else None,
                )
            )
        own = _one_change(own)
        parts += own
        proposals += [_proposal(part) for part in own if part.verdict is PartVerdict.PROPOSED]
    outdated = [stored.id for stored in open_weights.values() if stored.id not in still_waiting]
    return parts, proposals, outdated


def _one_change(parts: list[PartReview]) -> list[PartReview]:
    """Return the parts of one strategy with one change at most.

    That is the one that waits for the user already, else the one with the clearest live
    difference; of equal ones the first.
    """
    passing = [part for part in parts if part.verdict is PartVerdict.PROPOSED]
    waiting = [part for part in parts if part.verdict is PartVerdict.WAITING]
    if not passing:
        return parts
    clearest = max(passing, key=lambda part: without_rounding_errors(part.live.by_date.clearness))
    first = waiting[0] if waiting else clearest
    return [
        replace(
            part,
            verdict=PartVerdict.OTHER_PART_FIRST,
            new_weight=None,
            other_part=first.part,
        )
        if part.verdict is PartVerdict.PROPOSED and part is not first
        else part
        for part in parts
    ]


def _proposal(part: PartReview) -> WeightProposal:
    return WeightProposal(
        strategy=part.strategy,
        part=part.part,
        horizon=part.horizon,
        old_weight=part.weight,
        new_weight=part.new_weight,
        live=part.live,
        backtest=part.backtest,
        good_years=part.good_years,
        years=part.years,
    )


def _review_quality(
    cases: Sequence[LogEntry], outcomes: Sequence[Outcome], settings: Settings
) -> list[PartReview]:
    """Return the live figures of company quality for the strategies in which it counts."""
    return [
        PartReview(
            strategy=strategy,
            part=QUALITY_PART,
            horizon=part_horizon(strategy, settings),
            weight=None,
            live=live_figures(
                cases, outcomes, part_horizon(strategy, settings), quality_is_on(settings)
            ),
            backtest=None,
            verdict=PartVerdict.LIVE_ONLY,
        )
        for strategy in Strategy
        if settings.strategies.of(strategy).quality_weight > 0
    ]


def _outdated_lessons(
    waiting: Sequence[StoredProposal], summary: LearningSummary, settings: Settings
) -> list[int]:
    """Return the open lessons that end with this review.

    Those are the ones that could never be approved, which are shown for one review only, and the
    ones whose pattern no longer holds.
    """
    return [
        stored.id
        for stored in waiting
        if isinstance(stored.content, LessonProposal)
        and (
            not stored.actionable
            or pattern_is_gone(
                stored.content,
                summary.category(stored.content.kind, stored.content.value),
                settings.learning,
            )
        )
    ]
