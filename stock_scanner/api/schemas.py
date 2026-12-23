"""The JSON shapes of the API. The only place that defines them.

The web app's types are generated from these models. Scores and ratings go from 0 to 100
and null always means "unknown". Colours are CSS colours.
"""

from datetime import date, datetime
from typing import Literal

from pydantic import AwareDatetime, BaseModel

from stock_scanner.backtest.result import BandMeasure, Regime
from stock_scanner.backtest.subjects import SubjectKind
from stock_scanner.backtest.validation import CheckOutcome, Verdict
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


# Backtest


class SubjectRef(BaseModel):
    """Names one subject of the backtest, in the statistics and in a scan's stocks."""

    kind: SubjectKind
    key: str


class SubjectInfo(SubjectRef):
    """Something the backtest has statistics for.

    `signal` is the id of the signal and `variant` the rating of a band; null for others.
    """

    name: str
    signal: str | None
    variant: TimingVariant | None


class BacktestDefinitionOut(BaseModel):
    """What a backtest was made with. Horizons are in sessions, `band_width` in points."""

    horizons: list[int]
    default_horizon: int
    band_width: int
    min_cases: int
    market_threshold: float
    benchmark: str


class RegimeInfo(BaseModel):
    """Which days count. `today_name` is for the regime that today's market belongs to."""

    id: Regime
    name: str
    today_name: str


class MeasureInfo(BaseModel):
    """What rating bands are ranked by."""

    id: BandMeasure
    name: str


class StatisticOut(BaseModel):
    """The figures of one subject; returns, drops and shares are fractions.

    All figures are null without enough cases. `mean_over_baseline` is against the
    baseline of the same horizon and regime. The comparisons with the benchmark are null
    for the benchmark itself, and in backtests stored before they were recorded.
    """

    subject: SubjectRef
    horizon: int
    regime: Regime
    cases: int
    stocks: int
    enough_cases: bool
    mean_return: float | None
    mean_over_baseline: float | None
    mean_excess_return: float | None
    median_return: float | None
    positive_share: float | None
    beat_benchmark_share: float | None
    mean_drop: float | None
    benchmark_mean_return: float | None


class ValidationOut(BaseModel):
    """The rank correlation of the rating bands with one measure, from -1 to 1."""

    measure: BandMeasure
    correlation: float | None
    verdict: Verdict
    sentence: str


class RatingCheckOut(BaseModel):
    """Whether the backtest confirms a rating, by all measures together."""

    variant: TimingVariant
    horizon: int
    regime: Regime
    outcome: CheckOutcome
    label: str
    sentence: str
    validations: list[ValidationOut]


class BacktestResponse(BaseModel):
    """A stored backtest. `too_few_cases` is shown in place of missing figures.

    `checks` holds every variant, horizon and regime; `notes` belong to every display.
    """

    as_of: date
    created_at: AwareDatetime
    preset: str
    definition: BacktestDefinitionOut
    notes: list[str]
    too_few_cases: str
    regimes: list[RegimeInfo]
    measures: list[MeasureInfo]
    subjects: list[SubjectInfo]
    statistics: list[StatisticOut]
    checks: list[RatingCheckOut]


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
    """A rated stock. `close` is the price at which it really traded.

    `backtest_subjects` are the subjects it belongs to: its combination of signal groups,
    its band in each rating, then its active signals.
    """

    ticker: str
    name: str
    sector: str
    close: float
    ratings: RatingsOut
    group_scores: dict[str, float | None]
    signals: list[str]
    details: dict[str, float | bool | None]
    backtest_subjects: list[SubjectRef]


class ExcludedStockOut(BaseModel):
    """A stock without a rating, and the ids of the reasons."""

    ticker: str
    name: str
    sector: str
    close: float | None
    reasons: list[str]


class ScanResponse(BaseModel):
    """A stored scan. `rows` are sorted by the default rating, highest first.

    `market_regime` is the backtest's regime that the scan date belongs to; null if the
    market conditions are unknown.
    """

    scan_date: date
    created_at: AwareDatetime
    preset: str
    counts: ScanCountsOut
    change_sessions: int
    timing_only: bool
    market: MarketOut
    market_regime: Regime | None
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
