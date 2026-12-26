"""Reads everything about the learning step for the screens and commands. Changes nothing."""

from collections.abc import Sequence
from contextlib import closing
from dataclasses import dataclass
from datetime import UTC, date, datetime

from stock_scanner.config import Settings
from stock_scanner.explain.guidance import OwnRecord
from stock_scanner.explain.selection import ANTHROPIC_PROVIDER
from stock_scanner.explain.texts import SWITCHED_OFF_TEXT
from stock_scanner.history.entry import Track
from stock_scanner.learning.calibration import outlooks_of_model, own_record
from stock_scanner.learning.lessons import ApprovedLesson, LessonsVersion
from stock_scanner.learning.proposals import StoredProposal
from stock_scanner.learning.review import Review, next_review
from stock_scanner.learning.texts import (
    SAMPLE_RECORD_TEXT,
    next_review_text,
    record_text,
    too_few_scored_text,
)
from stock_scanner.learning.weights import WeightsVersion, standing_changes, with_weights
from stock_scanner.market_calendar import MarketCalendar
from stock_scanner.storage.app_store import AppStore
from stock_scanner.storage.history_store import HistoryStore
from stock_scanner.storage.learning_store import LearningStore
from stock_scanner.strategies import Strategy


@dataclass(frozen=True)
class WeightInEffect:
    """The weight of a part, and the one of the settings file."""

    strategy: Strategy
    part: str
    weight: float
    default: float

    @property
    def is_changed(self) -> bool:
        """Whether an approved change makes the two differ."""
        return self.weight != self.default


@dataclass(frozen=True)
class ShownWeightsVersion:
    """A version of the weights, and whether its change can be taken back now."""

    version: WeightsVersion
    can_be_undone: bool


@dataclass(frozen=True)
class RecordView:
    """What the chosen model is told about its record today.

    Attributes:
        as_of: The date that a text written now would be about.
        text: The record over all, or why the model is told nothing.
        record: The record; None if it is told nothing.
    """

    as_of: date
    text: str
    record: OwnRecord | None


@dataclass(frozen=True)
class LearningView:
    """Everything about the learning step.

    Attributes:
        review: The newest review; None before the first one.
        proposals: Its proposals, whatever became of them, and earlier ones that still wait.
        weights: The weight of every part.
        weights_version: Their version.
        weights_versions: All versions of the weights, the newest first.
        lessons: The lessons in use.
        lessons_version: Their version.
        lessons_versions: All versions of the lessons, the newest first.
        record: What the model is told about its record.
        next_review: From when on a scan run makes the next review; None before the first
            one with a live case.
        next_review_text: That as a sentence.
        waiting: How many proposals the user can decide about.
    """

    review: Review | None
    proposals: list[StoredProposal]
    weights: list[WeightInEffect]
    weights_version: int
    weights_versions: list[ShownWeightsVersion]
    lessons: Sequence[ApprovedLesson]
    lessons_version: int
    lessons_versions: list[LessonsVersion]
    record: RecordView
    next_review: datetime | None
    next_review_text: str
    waiting: int


def learning_view(settings: Settings, moment: datetime) -> LearningView:
    """Return everything about the learning step.

    Args:
        settings: The settings of the application. Their weights are shown as the defaults.
        moment: The current time.
    """
    with closing(LearningStore(settings.storage.app_db)) as store:
        review = store.newest_review()
        waiting = [stored for stored in store.open_proposals() if stored.is_waiting]
        own = [] if review is None else store.proposals_of(review.id)
        last = store.newest_counted_review_time()
        versions, lessons = store.weights_versions(), store.lessons_versions()
    newest = versions[0] if versions else None
    in_effect = with_weights(settings, newest)
    standing = {change.version for change in standing_changes(versions).values()}
    known = {stored.id for stored in own}
    return LearningView(
        review=review,
        proposals=[*(stored for stored in waiting if stored.id not in known), *own],
        weights=[
            WeightInEffect(strategy, part, weight, settings.strategies.of(strategy).weights[part])
            for strategy in Strategy
            for part, weight in in_effect.strategies.of(strategy).weights.items()
        ],
        weights_version=in_effect.strategies.weights_version,
        weights_versions=[
            ShownWeightsVersion(version, version.version in standing) for version in versions
        ],
        lessons=lessons[0].lessons if lessons else (),
        lessons_version=lessons[0].version if lessons else 0,
        lessons_versions=lessons,
        record=record_view(settings, moment),
        next_review=None if last is None else next_review(last, settings),
        next_review_text=next_review_text(last, settings, moment),
        waiting=len(waiting),
    )


def record_view(settings: Settings, moment: datetime) -> RecordView:
    """Return what the model that the settings choose is told about its record today.

    As of the newest scan, because the next text would be about that. No model and no key is needed.
    """
    with closing(AppStore(settings.storage.app_db)) as store:
        run = store.find_run()
    day = moment.astimezone(UTC).date() if run is None else run.scan_date
    explain = settings.explain
    if explain.provider != ANTHROPIC_PROVIDER:
        text = SWITCHED_OFF_TEXT if explain.provider == "off" else SAMPLE_RECORD_TEXT
        return RecordView(day, text, None)
    with closing(HistoryStore(settings.storage.app_db)) as log:
        entries, outcomes = log.explained_entries(Track.MAIN), log.outcomes()
    outlooks = outlooks_of_model(
        ANTHROPIC_PROVIDER,
        explain.model,
        entries,
        outcomes,
        day,
        settings,
        MarketCalendar(settings.market),
    )
    record = own_record(outlooks, day, settings)
    if record is None:
        name = explain.models[explain.model].name
        text = too_few_scored_text(name, len(outlooks), settings.learning.min_scored)
        return RecordView(day, text, None)
    return RecordView(day, record_text(record), record)


def waiting_count(settings: Settings) -> int:
    """Return how many proposals the user can decide about. Cheap enough for every page."""
    with closing(LearningStore(settings.storage.app_db)) as store:
        return store.waiting_count()
