"""The JSON shapes of the API. The only place that defines them.

The web app's types are generated from these models. Scores and ratings go from 0 to 100
and null always means "unknown". Colours are CSS colours.
"""

from datetime import date, datetime
from typing import Literal

from pydantic import AwareDatetime, BaseModel

from stock_scanner.config import ChartInterval, ChartRangeId
from stock_scanner.jobs import JobPhase, JobState
from stock_scanner.market_conditions import FigureKind
from stock_scanner.rating import TimingVariant
from stock_scanner.signals.definitions import SignalGroup
from stock_scanner.signals.engine import DetailKind


class ErrorResponse(BaseModel):
    """Why a request could not be answered."""

    detail: str


class HealthResponse(BaseModel):
    """The API is up."""

    status: Literal["ok"]
    version: str


# Labels


class NamedItem(BaseModel):
    """Something with an id used in the data and a name for the screen."""

    id: str
    name: str


class VariantInfo(BaseModel):
    """One of the two ratings."""

    id: TimingVariant
    name: str
    description: str


class SignalGroupInfo(BaseModel):
    """A signal group. The `group_scores` of a stock use its id."""

    id: SignalGroup
    name: str


class EntryScoreInfo(BaseModel):
    """The extra group score that is the highest score of `groups`."""

    id: str
    name: str
    groups: list[SignalGroup]


class SignalInfo(BaseModel):
    """A buy signal."""

    id: str
    group: SignalGroup
    name: str
    description: str


class FigureInfo(BaseModel):
    """A raw figure of the market conditions."""

    id: str
    name: str
    kind: FigureKind


class DetailInfo(BaseModel):
    """A value behind the signals, in the `details` of a stock."""

    id: str
    name: str
    kind: DetailKind


class ChartRangeInfo(BaseModel):
    """A selectable range of the price chart."""

    id: ChartRangeId
    name: str


class MetaResponse(BaseModel):
    """Names and descriptions for everything the other endpoints refer to by id."""

    disclaimer: str
    variants: list[VariantInfo]
    default_variant: TimingVariant
    signal_groups: list[SignalGroupInfo]
    entry_score: EntryScoreInfo
    signals: list[SignalInfo]
    details: list[DetailInfo]
    exclusion_reasons: list[NamedItem]
    market_components: list[NamedItem]
    market_figures: list[FigureInfo]
    chart_ranges: list[ChartRangeInfo]


# Scans


class ScanCountsOut(BaseModel):
    """Totals of a scan. A stock excluded for two reasons counts under both."""

    members: int
    rated: int
    excluded: int
    excluded_by_reason: dict[str, int]


class MarketOut(BaseModel):
    """The market conditions on the scan date.

    `components` and `figures` are keyed by the ids in `MetaResponse`. `mkt` tells
    whether the index closed above its long-term average.
    """

    score: float | None
    color: str | None
    components: dict[str, float | None]
    figures: dict[str, float | bool | None]
    mkt: bool | None
    text: str


class RatingOut(BaseModel):
    """One variant of a stock's rating.

    `color` belongs to `buy`, and so does `rank`: 1 is the highest rating of the scan, and
    equal ratings share the better rank. The changes are over the scan's `change_sessions`.

    `contributions` are the points that each part adds to `timing`, by the id of a signal
    group or of the entry score; null in scans stored before they were recorded.
    `entry_group` is the group that gave the entry score, the first one if several are
    equal; null for a variant without an entry score.
    """

    rank: int

    timing: float
    buy: float
    color: str
    timing_only: bool
    timing_change: float | None
    buy_change: float | None
    contributions: dict[str, float] | None
    entry_group: SignalGroup | None


class RatingsOut(BaseModel):
    """Both ratings of a stock, by the id of the variant."""

    all_groups: RatingOut
    best_entry: RatingOut


class ScanRowOut(BaseModel):
    """A rated stock. `close` is the price at which it really traded."""

    ticker: str
    name: str
    sector: str
    close: float
    ratings: RatingsOut
    group_scores: dict[str, float | None]
    signals: list[str]
    details: dict[str, float | bool | None]


class ExcludedStockOut(BaseModel):
    """A stock without a rating, and the ids of the reasons."""

    ticker: str
    name: str
    sector: str
    close: float | None
    reasons: list[str]


class ScanResponse(BaseModel):
    """A stored scan. `rows` are sorted by the default rating, highest first."""

    scan_date: date
    created_at: AwareDatetime
    preset: str
    counts: ScanCountsOut
    change_sessions: int
    timing_only: bool
    market: MarketOut
    rows: list[ScanRowOut]
    excluded: list[ExcludedStockOut]


class ScanRunOut(BaseModel):
    """A stored scan without its stocks."""

    id: int
    scan_date: date
    created_at: AwareDatetime
    preset: str
    counts: ScanCountsOut


# The daily pipeline


class ScanRunRequest(BaseModel):
    """How to run the daily pipeline."""

    update_prices: bool


class ScanStatusResponse(BaseModel):
    """The running or last pipeline job; see `JobStatus` for the fields."""

    state: JobState
    phase: JobPhase | None
    done: int | None
    total: int | None
    run_id: int | None
    scan_date: date | None
    warning: str | None
    error: str | None
    started_at: datetime | None
    finished_at: datetime | None


# Charts


class BarOut(BaseModel):
    """One bar, adjusted for splits and dividends."""

    date: date
    open: float | None
    high: float | None
    low: float | None
    close: float
    volume: float | None


class MovingAverageOut(BaseModel):
    """A moving average with one value per bar of the chart, in the same order."""

    name: str
    values: list[float | None]


class LevelsOut(BaseModel):
    """The price levels known on the last bar."""

    breakout_level: float | None
    swing_low: float | None
    swing_high: float | None


class ChartResponse(BaseModel):
    """A price chart. A weekly bar has the date of the last session of its week."""

    ticker: str
    range: ChartRangeId
    interval: ChartInterval
    bars: list[BarOut]
    averages: list[MovingAverageOut]
    levels: LevelsOut
