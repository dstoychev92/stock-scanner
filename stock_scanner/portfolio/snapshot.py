"""What the app showed about a stock when a purchase of it was recorded.

It is made once, from what is stored at that moment, and never computed again. The same reading of
the newest scan gives the ratings of today beside it.
"""

from collections.abc import Mapping
from contextlib import closing
from dataclasses import dataclass
from datetime import date, datetime
from enum import StrEnum

from pydantic import AwareDatetime

from stock_scanner.assessment import Assessment, newest_assessment
from stock_scanner.config import Settings
from stock_scanner.explain.explanation import Outlook, Record
from stock_scanner.explain.selection import SAMPLE_PROVIDER
from stock_scanner.history.entry import LogSource
from stock_scanner.invalidation import InvalidationSource, invalidation_level
from stock_scanner.plans.on_demand import PlanError, stock_plans
from stock_scanner.plans.plan import LevelId, Plan
from stock_scanner.rating import adjusted_rating
from stock_scanner.scan import ExcludedStock, ScanRow
from stock_scanner.storage.app_store import AppStore, ScanRun
from stock_scanner.storage.check_store import CheckStore
from stock_scanner.storage.explanation_store import ExplanationStore
from stock_scanner.strategies import Strategy

# Raise it with every change to the shape of `PurchaseSnapshot`. Stored ones keep theirs, so a new
# part needs a default that means "not stored then".
SNAPSHOT_VERSION = 1


class SnapshotState(StrEnum):
    """What the newest stored scan had about the stock."""

    RATED = "rated"
    EXCLUDED = "excluded"
    NOT_IN_SCAN = "not_in_scan"
    NO_SCAN = "no_scan"


class ShownRating(Record):
    """A strategy rating with its parts.

    Attributes:
        base: The rating that the code computed.
        adjustment: The points of the news; None if nothing was written about the stock.
        final: The rating after them.
    """

    base: float
    adjustment: int | None
    final: float


class ShownOutlook(Record):
    """The outlook of the newest written text.

    Attributes:
        outlook: The outlook as it is stored, with the base rate beside it.
        is_sample: Whether code wrote the text as a stand-in, and no AI model.
        source: What made the app write it.
        as_of: The date of the prices it is about.
        written_at: When it was asked for.
    """

    outlook: Outlook
    is_sample: bool
    source: LogSource
    as_of: date
    written_at: AwareDatetime


class ShownLevel(Record):
    """The invalidation level in dollars as traded on the scan date."""

    price: float
    source: InvalidationSource
    name: str


class ShownMarket(Record):
    """The market conditions of the scan; `score` is None if they were not known."""

    score: float | None
    text: str


class ShownPlanLevel(Record):
    """One price of a plan, as `PlanLevel`."""

    id: LevelId
    price: float
    change: float
    rule: str


class ShownPlan(Record):
    """The plan of the strategy that the user named, as it was shown.

    `problem` says why there were no levels; the rest is empty then.
    """

    day: date | None = None
    reference_price: float | None = None
    levels: tuple[ShownPlanLevel, ...] = ()
    max_sessions: int | None = None
    time_limit_rule: str | None = None
    problem: str | None = None


class PurchaseSnapshot(Record):
    """What the app showed when a purchase was recorded.

    Attributes:
        version: The shape of this document.
        taken_at: When the purchase was recorded.
        state: What the newest scan had about the stock. Unless it is `rated`, all that follows is
            empty but the scan date, the market and the plan.
        scan_date: The date of that scan; None without one.
        close: The close of the stock on it.
        ratings: The ratings by strategy.
        best_strategy: The strategy that fitted best; None if none did.
        signals: Ids of the active good signs.
        warnings: Ids of the active warning signs; None if they were not known.
        quality: The company quality rating; None without one.
        invalidation: The invalidation level; None without a support below the close.
        market: The market conditions; None without a scan.
        outlook: The outlook of the newest written text; None without one.
        strategy: The strategy that the user named; None if none was.
        plan: Its plan; None if no strategy was named.
        track: Which track the user was viewing. There are none yet.
    """

    version: int
    taken_at: AwareDatetime
    state: SnapshotState
    scan_date: date | None = None
    close: float | None = None
    ratings: dict[Strategy, ShownRating] = {}
    best_strategy: Strategy | None = None
    signals: tuple[str, ...] = ()
    warnings: tuple[str, ...] | None = None
    quality: float | None = None
    invalidation: ShownLevel | None = None
    market: ShownMarket | None = None
    outlook: ShownOutlook | None = None
    strategy: Strategy | None = None
    plan: ShownPlan | None = None
    track: str | None = None


@dataclass(frozen=True)
class ScannedStock:
    """What the newest stored scan has about a stock.

    Attributes:
        run: The scan; None if none is stored.
        stock: The rated or excluded stock; None if it is not in the scan.
        assessment: The newest written text about it; None without one.
    """

    run: ScanRun | None
    stock: ScanRow | ExcludedStock | None
    assessment: Assessment | None

    @property
    def row(self) -> ScanRow | None:
        """The stock if it is rated."""
        return self.stock if isinstance(self.stock, ScanRow) else None

    @property
    def state(self) -> SnapshotState:
        """What the scan has about it, in a word."""
        if self.run is None:
            return SnapshotState.NO_SCAN
        if self.stock is None:
            return SnapshotState.NOT_IN_SCAN
        return SnapshotState.EXCLUDED if self.row is None else SnapshotState.RATED

    @property
    def ratings(self) -> dict[Strategy, ShownRating]:
        """Its strategy ratings with the news adjustment; empty if it is not rated."""
        if self.row is None:
            return {}
        written = None if self.assessment is None else self.assessment.explanation
        points = None if written is None else written.news_adjustment.points
        return {
            Strategy(name): shown_rating(rating.rating, points)
            for name, rating in self.row.ratings.items()
        }


def scanned_stock(ticker: str, settings: Settings) -> ScannedStock:
    """Read what the newest stored scan has about a stock, and the newest text about it."""
    path = settings.storage.app_db
    with closing(AppStore(path)) as store:
        run = store.find_run()
        stock = None if run is None else store.stock(run.id, ticker)
    if run is None or not isinstance(stock, ScanRow):
        return ScannedStock(run, stock, None)
    with (
        closing(ExplanationStore(path)) as explanations,
        closing(CheckStore(path)) as checks,
    ):
        assessment = newest_assessment(ticker, run.scan_date, explanations, checks)
    return ScannedStock(run, stock, assessment)


def take_snapshot(
    ticker: str, strategy: Strategy | None, settings: Settings, moment: datetime
) -> PurchaseSnapshot:
    """Return what the app shows about a stock now. Reads only what is stored.

    Args:
        ticker: Canonical ticker.
        strategy: The strategy that the user names for the purchase; None for none.
        settings: Application settings.
        moment: The current time.
    """
    found = scanned_stock(ticker, settings)
    market = None if found.run is None else found.run.market
    return PurchaseSnapshot(
        version=SNAPSHOT_VERSION,
        taken_at=moment,
        state=found.state,
        scan_date=None if found.run is None else found.run.scan_date,
        close=None if found.stock is None else found.stock.close,
        market=None if market is None else ShownMarket(score=market.score, text=market.text),
        outlook=_outlook(found.assessment),
        strategy=strategy,
        plan=None if strategy is None else _plan(ticker, strategy, settings),
        **_of_row(found, settings),
    )


def _of_row(found: ScannedStock, settings: Settings) -> Mapping[str, object]:
    """Return the parts of a snapshot that only a rated stock has."""
    row = found.row
    if row is None:
        return {}
    level = invalidation_level(row.close, row.signals, row.details, settings.signals)
    return {
        "ratings": found.ratings,
        "best_strategy": row.best_strategy,
        "signals": tuple(row.signals),
        "warnings": None if row.warnings is None else tuple(row.warnings),
        "quality": None if row.quality is None else row.quality.quality.rating,
        "invalidation": None
        if level is None
        else ShownLevel(price=level.price, source=level.source, name=level.name),
    }


def shown_rating(base: float, points: int | None) -> ShownRating:
    """Return a rating with the points of the news; `points` is None if nothing was written."""
    # The limits of an adjustment were checked when the text was written.
    final = base if points is None else adjusted_rating(base, points, points, points).final
    return ShownRating(base=base, adjustment=points, final=final)


def _outlook(assessment: Assessment | None) -> ShownOutlook | None:
    if assessment is None or assessment.explanation is None:
        return None
    return ShownOutlook(
        outlook=assessment.explanation.outlook,
        is_sample=assessment.provider == SAMPLE_PROVIDER,
        source=assessment.source,
        as_of=assessment.as_of,
        written_at=assessment.created_at,
    )


def _plan(ticker: str, strategy: Strategy, settings: Settings) -> ShownPlan:
    try:
        plan: Plan = stock_plans(ticker, settings).plans[strategy].plan
    except PlanError as error:
        return ShownPlan(problem=str(error))
    return ShownPlan(
        day=plan.day,
        reference_price=plan.reference_price,
        levels=tuple(
            ShownPlanLevel(id=level, price=price.price, change=price.change, rule=price.rule)
            for level, price in plan.levels.items()
        ),
        max_sessions=plan.max_sessions,
        time_limit_rule=plan.time_limit_rule,
        problem=plan.no_plan_text,
    )
