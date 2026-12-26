"""One entry of the history log: what the app knew and said about one stock at one time.

An entry is a snapshot. It repeats everything it needs instead of pointing to records, so that
nothing that is stored or changed later can alter it.
"""

from dataclasses import dataclass, field, replace
from datetime import date, datetime
from enum import StrEnum

from stock_scanner.chance.horizons import TimeSpan
from stock_scanner.chance.score import HorizonChance
from stock_scanner.check.reaction import Reaction
from stock_scanner.check.result import CheckParts
from stock_scanner.explain.base_rate import BaseRate
from stock_scanner.explain.explanation import Explanation
from stock_scanner.explain.selection import SAMPLE_PROVIDER
from stock_scanner.invalidation import InvalidationSource


class LogSource(StrEnum):
    """What made the app assess the stock."""

    DAILY_RUN = "daily_run"
    CHECK_ON_DEMAND = "check_on_demand"


class Track(StrEnum):
    """Which set of rating weights and instructions an assessment used. There is one so far."""

    MAIN = "main"


# In place of the scan's exclusion reasons, for a stock that the scan does not have at all.
NOT_IN_SCAN = "not_in_scan"


@dataclass(frozen=True)
class LoggedRating:
    """One rating of a stock. The parts are kept apart, never only the final number.

    Attributes:
        signs: The part from the price signals; of a retired rating its timing rating.
        base: The rating that the code computed.
        final: The rating after the news adjustment; `base` if there was none.
        signs_only: Whether company quality has a weight in it but was missing.
    """

    signs: float
    base: float
    final: float
    signs_only: bool


@dataclass(frozen=True)
class LoggedChance:
    """The chance of gain as it was stated.

    Attributes:
        model_id: Id of the stored model.
        span: Its time span; None if the chance stood out at no horizon.
        horizons: The chances at every horizon.
    """

    model_id: int
    span: TimeSpan | None
    horizons: tuple[HorizonChance, ...]


@dataclass(frozen=True)
class LoggedLevel:
    """The invalidation level and what it came from."""

    price: float
    source: InvalidationSource


@dataclass(frozen=True)
class Headline:
    """A news item that was available. `id` is the one that the explanation cites."""

    id: str
    published_at: datetime
    headline: str
    source: str
    link: str | None


@dataclass(frozen=True)
class LoggedExplanation:
    """The explanation, who wrote it, and the base rates that stood beside it.

    Attributes:
        record_id: Id of the stored explanation that this is a copy of; in an entry of a check
            on demand the id of the stored check.
        provider: Who was asked: `sample` or the provider of an AI model.
        model: Id of the model that was asked for.
        answered_by: Id of the model that answered.
        effort: How much the model was asked to think.
        prompt_version: Version of the instructions.
        content: The checked explanation in full.
        base_rates: The base rate of every horizon that had one, as the writer was given them.
    """

    record_id: int
    provider: str
    model: str
    answered_by: str | None
    effort: str
    prompt_version: str
    content: Explanation
    base_rates: tuple[BaseRate, ...]

    @property
    def is_sample(self) -> bool:
        """Whether code wrote it as a stand-in, and no AI model."""
        return self.provider == SAMPLE_PROVIDER


@dataclass(frozen=True)
class LoggedCheck:
    """What a check on demand has beyond an explanation.

    Attributes:
        parts: What was written about the news and the price reactions.
        reactions: The reaction figures that the writer was given.
    """

    parts: CheckParts
    reactions: tuple[Reaction, ...]


@dataclass(frozen=True)
class LogEntry:
    """One stock as it was assessed.

    Attributes:
        logged_at: When the entry was made.
        scan_date: Date of the prices that the assessment rests on.
        ticker: Canonical ticker.
        source: What made the app assess it.
        track: Which weights and instructions were used.
        run_id: Id of the stored scan; None for an assessment without one.
        top_group: Whether it was one of the top stocks of the scan. If not, it is logged
            because the user held it, because it was one recently, or because of a check on demand.
        name: Company name.
        sector: Its sector.
        close: The price at which it traded at the close; None without one on the scan date.
        ratings: The ratings by strategy, or by the id of a retired rating (`RETIRED_RATINGS`) in
            entries made before there were strategies; empty if it was not rated.
        best_strategy: The strategy that fitted it best; None if none did, or in such old entries.
        quality: The quality rating; None without one.
        adjustment: The points of the news adjustment; None without an explanation.
        group_scores: Score per signal group; empty if it was not rated.
        signals: Ids of the active signals.
        exclusion_reasons: Why it was not rated: reasons of the scan, or `NOT_IN_SCAN`.
        invalidation: The invalidation level; None if there was none.
        market_score: The market conditions number.
        headlines: The news items that were there for the explanation, newest first.
        explanation: The explanation; None if there was none for this assessment.
        check: The further parts of a check on demand; None for any other source.
        chance: The chance of gain; None without one, and in entries made before it existed.
        warnings: Ids of the active warning signs; None if it was not rated, and in entries made
            before there were any.
        held: Whether the user held it. Nothing else about the holding is logged.
        held_only: Whether a daily run logged it for no other reason than that.
        weights_version: Version of the weights in the ratings; 0 for those of the settings files.
        lessons_version: Version of the approved lessons that the writer of the explanation was
            given; 0 without any lesson, and without an explanation.
        own_record_given: Whether that writer was given its own record (`explain/guidance.py`).
        id: Its number in the store; None before it is stored. It is not compared.
    """

    logged_at: datetime
    scan_date: date
    ticker: str
    source: LogSource
    track: Track
    run_id: int | None
    top_group: bool
    name: str
    sector: str
    close: float | None
    ratings: dict[str, LoggedRating]
    best_strategy: str | None
    quality: float | None
    adjustment: int | None
    group_scores: dict[str, float]
    signals: tuple[str, ...]
    exclusion_reasons: tuple[str, ...]
    invalidation: LoggedLevel | None
    market_score: float | None
    headlines: tuple[Headline, ...]
    explanation: LoggedExplanation | None
    check: LoggedCheck | None = None
    chance: LoggedChance | None = None
    warnings: tuple[str, ...] | None = None
    held: bool = False
    held_only: bool = False
    weights_version: int = 0
    lessons_version: int = 0
    own_record_given: bool = False
    id: int | None = field(default=None, compare=False)

    def says_the_same(self, other: "LogEntry") -> bool:
        """Return whether two entries differ in nothing but the run and the time."""
        return replace(self, logged_at=other.logged_at, run_id=other.run_id) == other
