"""The JSON shapes of the API. The only place that defines them.

The web app's types are generated from these models. Scores and ratings go from 0 to 100
and null always means "unknown". Colours are CSS colours.
"""

from datetime import date, datetime
from decimal import Decimal
from typing import Literal

from pydantic import AwareDatetime, BaseModel, StrictBool

from stock_scanner.alerts.alert import EndReason
from stock_scanner.alerts.definitions import (
    ActionKind,
    AlertKind,
    AlertLevel,
    FactId,
    Occurrence,
    TriggerId,
)
from stock_scanner.alerts.definitions import FactKind as AlertFactKind
from stock_scanner.backtest.result import BandMeasure, Regime
from stock_scanner.backtest.subjects import SubjectKind
from stock_scanner.backtest.validation import CheckOutcome, Verdict
from stock_scanner.chance.base_breakout import DayGroup
from stock_scanner.chance.features import FeatureUnit
from stock_scanner.chance.horizons import TimeSpan
from stock_scanner.check.result import CheckOrigin, CheckState
from stock_scanner.company.figures import FigureScope, FigureUnit
from stock_scanner.company.summary import FactKind
from stock_scanner.config import ChartInterval, ChartRangeId, ComponentMode
from stock_scanner.explain.explanation import ExplanationState
from stock_scanner.explain.schema import Direction
from stock_scanner.history.entry import LogSource
from stock_scanner.jobs import JobState
from stock_scanner.learning.lessons import LessonAction
from stock_scanner.learning.proposals import DecisionKind
from stock_scanner.learning.summary import CategoryKind
from stock_scanner.learning.weights import PartVerdict, WeightAction
from stock_scanner.market_conditions import FigureKind
from stock_scanner.pipeline import JobPhase
from stock_scanner.plans.plan import LevelId
from stock_scanner.plans.rules import NoPlanReason, StopAdjustment
from stock_scanner.plans.simulation import ExitReason
from stock_scanner.portfolio.snapshot import SnapshotState
from stock_scanner.portfolio.transactions import TransactionKind
from stock_scanner.signals.definitions import SignalGroup, SignKind
from stock_scanner.signals.engine import DetailKind
from stock_scanner.strategies import ListOrder, Strategy
from stock_scanner.track_record.outlooks import NotCounted, OutlookState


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


class SignalGroupInfo(BaseModel):
    """A signal group. The `group_scores` of a stock use its id."""

    id: SignalGroup
    name: str


class SignalInfo(BaseModel):
    """A buy signal, which is a good sign, or a warning sign, which belongs to no group."""

    id: str
    kind: SignKind
    group: SignalGroup | None
    name: str
    description: str


class FigureInfo(BaseModel):
    """A raw figure of the market conditions."""

    id: str
    name: str
    kind: FigureKind


class CompanyFigureInfo(BaseModel):
    """A company figure of the quality rating.

    `scope` is what it is ranked among by default; a stock's figure has the one that counted.
    """

    id: str
    name: str
    description: str
    unit: FigureUnit
    higher_is_better: bool
    scope: FigureScope


class DescribedName(BaseModel):
    """Something with a name and an explanation."""

    name: str
    description: str


class FlagInfo(DescribedName):
    """A flag that is shown beside a rating and does not change it. `id` is its short form."""

    id: str


class ComponentInfo(DescribedName):
    """One part of the signs in a strategy rating.

    Its score is 100 as soon as one of the `signals` is active (`any`), or the share of them that
    is active (`share`). `weight` is its share in the signs part; the weights add up to 1.
    """

    id: str
    weight: float
    mode: ComponentMode
    signals: list[str]


class StrategyInfo(DescribedName):
    """A strategy and how it is rated.

    `quality_weight` is the share of company quality in the rating. The backtest checks the rating
    at the `check_horizons`, in sessions; the first one gives the mark beside a rating.
    """

    id: Strategy
    holding_time: str
    quality_weight: float
    check_horizons: list[int]
    components: list[ComponentInfo]


class SignKindInfo(DescribedName):
    """A kind of signs, with what they are called together and what holds for all of them."""

    id: SignKind


class OrderInfo(DescribedName):
    """What the list of stocks can be ordered by: the best strategy, or one of them."""

    id: ListOrder


class BestStrategyInfo(DescribedName):
    """The strategy that fits a stock best; `none` is for a stock that none fits."""

    none: str


class RatingInfo(BaseModel):
    """The fixed texts around the strategy ratings.

    `description` belongs to every display of them. `signs` names the part from the price signals,
    `change` explains the change of a rating, `signs_only` is the mark of one that lacks company
    quality, `all_signs_only` that of a scan without any. `check_scope` says what the check of a
    rating covers.
    """

    description: str
    parts: str
    signs: str
    change: str
    signs_only: DescribedName
    all_signs_only: str
    check_scope: str


class InvalidationInfo(DescribedName):
    """What the invalidation level is; `none` is for a stock without one."""

    none: str


class ExplanationInfo(BaseModel):
    """The fixed texts around the written explanations.

    `flag` and `sample_flag` mark a stock whose explanation is by the AI model or a sample.
    `no_adjustment` is for a news adjustment of 0 points.
    """

    name: str
    sample_notice: str
    flag: FlagInfo
    sample_flag: FlagInfo
    why: str
    outlook: str
    risks: str
    company_quality: str
    what_to_expect: str
    base_rate: DescribedName
    news_adjustment: DescribedName
    no_adjustment: str


class CheckInfo(BaseModel):
    """The fixed texts of a check on demand.

    `prices`, `market` and `statistics` name what a date of the check is about; `news_count` to
    `difference` are columns of the reaction figures. `quote_note` belongs to the latest price
    and `notes` to every display of the reaction figures.
    """

    name: str
    what_happened: str
    price_reaction: str
    what_to_watch: str
    prices: str
    market: str
    statistics: str
    news_count: str
    first_day: str
    stock: str
    difference: str
    quote_note: str
    no_news: str
    notes: list[str]


class TimeSpanInfo(DescribedName):
    """A time span of the chance of gain; `horizon` is its length in sessions."""

    id: TimeSpan
    horizon: int


class ChanceFeatureInfo(DescribedName):
    """A value that the chance of gain is estimated from.

    `percent` values are fractions, `flag` is 1 for yes and 0 for no.
    """

    id: str
    unit: FeatureUnit


class ChanceInfo(DescribedName):
    """The fixed texts of the chance of gain.

    `description` says that it is evidence and no rating: it belongs beside every chance.
    `span` names the time span and `no_span` a chance that stands out at none.
    `confirmed` and `not_confirmed` are the marks of a horizon. `figures` names those of the check
    by their field in `ChanceJudgementOut`. `too_few_cases` marks figures of `BaseBreakoutsOut`
    with `enough_cases` false. `notes` belong to every display of the check, and to the
    explanation of a chance.
    """

    span: DescribedName
    no_span: DescribedName
    base: DescribedName
    edge: str
    contributions: DescribedName
    confirmed: str
    not_confirmed: str
    spans: list[TimeSpanInfo]
    features: list[ChanceFeatureInfo]
    figures: list["FigureTextOut"]
    too_few_cases: DescribedName
    notes: list[str]


class PlanInfo(NamedItem):
    """The plan of a strategy. `test_notes` belong to every display of its test on past prices."""

    id: Strategy
    test_notes: list[str]


class PlansInfo(BaseModel):
    """The names and fixed texts of the plans.

    `levels` names the prices of a plan and `exit_reasons` how trades of the test ended.
    `notes` belong to every display of a plan, and `not_fitting` to that of a strategy that does
    not fit the stock.
    """

    plans: list[PlanInfo]
    levels: list[NamedItem]
    exit_reasons: list[NamedItem]
    not_fitting: str
    notes: list[str]


class PortfolioInfo(BaseModel):
    """What the forms for purchases and sales say.

    `record_note` belongs to each of them, `strategy_note` to the choice of a strategy. `edit_note`
    says what cannot be changed, `delete_note` what is lost.
    """

    record_note: str
    strategy_note: str
    edit_note: str
    delete_note: str


class DetailInfo(BaseModel):
    """A value behind the signals, in the `details` of a stock."""

    id: str
    name: str
    kind: DetailKind


class ChartRangeInfo(BaseModel):
    """A selectable range of the price chart."""

    id: ChartRangeId
    name: str


class HeldInfo(BaseModel):
    """The marks of held stocks: of all, and of those that are rated only for that reason."""

    held: FlagInfo
    outside_list: FlagInfo
    fails_filters: FlagInfo
    no_rank: str


class AlertLevelInfo(DescribedName):
    """A level of alerts, the most serious first; that of plan events is last."""

    id: AlertLevel


class MetaResponse(BaseModel):
    """Names and descriptions for everything the other endpoints refer to by id."""

    disclaimer: str
    strategies: list[StrategyInfo]
    best_strategy: BestStrategyInfo
    orders: list[OrderInfo]
    default_order: ListOrder
    rating: RatingInfo
    chance: ChanceInfo
    plans: PlansInfo
    portfolio: PortfolioInfo
    alert_levels: list[AlertLevelInfo]
    quality: DescribedName
    company_figures: list[CompanyFigureInfo]
    figure_scopes: list[NamedItem]
    earnings_flag: FlagInfo
    held: HeldInfo
    invalidation: InvalidationInfo
    company: str
    explanation: ExplanationInfo
    check: CheckInfo
    news: str
    news_shown: int
    signal_groups: list[SignalGroupInfo]
    sign_kinds: list[SignKindInfo]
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

    `signal` is the id of the signal or warning sign and `strategy` that of a rating band; null for
    others. `past` says in a sentence what followed the sign on average, at the default horizon.
    """

    name: str
    signal: str | None
    strategy: Strategy | None
    past: str | None


class BacktestDefinitionOut(BaseModel):
    """What a backtest was made with. Horizons are in sessions, `band_width` in points.

    `check_horizons` are those at which the rating of each strategy is checked. For one that is not
    in `horizons` there are only figures of the bands of these strategies and of the references.
    """

    horizons: list[int]
    check_horizons: dict[Strategy, list[int]]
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
    for the benchmark itself.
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
    """Whether the backtest confirms the rating of a strategy, by all measures together.

    `is_main` marks the horizon whose result stands beside the rating.
    """

    strategy: Strategy
    horizon: int
    is_main: bool
    regime: Regime
    outcome: CheckOutcome
    label: str
    sentence: str
    validations: list[ValidationOut]


class BacktestResponse(BaseModel):
    """A stored backtest. `too_few_cases` is shown in place of missing figures.

    `checks` holds every strategy at its check horizons and every regime; `notes` belong to
    every display.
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


class ComponentScoreOut(BaseModel):
    """The score of a component, 0 to 100, and the points that it adds to the rating."""

    score: float
    points: float


class RatingOut(BaseModel):
    """The rating of a stock for one strategy.

    `rank` is 1 for the highest rating of the scan, and equal ratings share the better rank. It is
    null for a stock without a rank (`UnrankedOut`), whose `position` is behind the ranked ones.
    `position` is the place in the list ordered by this rating, which no two stocks share: it also
    decides between equal ratings. `signs` is the part from the price signals on its own,
    `signs_only` tells that company quality should be in the rating but is missing. The changes are
    over the scan's `change_sessions`. `components` are by the ids in `StrategyInfo`. Their
    points and `quality_points` add up to `rating`.
    """

    rank: int | None
    position: int
    rating: float
    color: str
    signs: float
    signs_only: bool
    signs_change: float | None
    rating_change: float | None
    components: dict[str, ComponentScoreOut]
    quality_points: float


class FigureScoreOut(BaseModel):
    """One company figure of a stock. Without a value it has no score, except for a loss.

    `loss` marks a price to earnings that has no value because the company makes a loss.
    `scope` and `group_size` are the companies it was ranked among.
    """

    value: float | None
    score: float | None
    scope: FigureScope | None
    group_size: int | None
    loss: bool


class QualityOut(BaseModel):
    """The company quality of a stock. `figures` holds all of them, by id.

    `sector_pe` is the median price to earnings of the sector and `pe_to_sector` the
    company's own divided by it. `rating` is null with too few figures.
    `quarter` and `fiscal_year` are the ends of the newest reporting periods in the figures.
    """

    rating: float | None
    color: str | None
    available: int
    total: int
    figures: dict[str, FigureScoreOut]
    sector_pe: float | None
    pe_to_sector: float | None
    fetched_at: AwareDatetime
    quarter: date | None
    fiscal_year: date | None


class EarningsOut(BaseModel):
    """The next earnings report after the scan date; `date` is null if none is known.

    `sessions` counts from the scan date: 1 is the next session. `soon` is the earnings flag.
    """

    date: date | None
    sessions: int | None
    soon: bool


class InvalidationLevelOut(BaseModel):
    """The price below which a setup has failed, and the name of what it is taken from."""

    price: float
    name: str


class ExplanationSummaryOut(BaseModel):
    """What the list says about the newest assessment of a stock, which has its own endpoint.

    It is chosen as in `ExplanationResponse`. `state` is never `none` here. `points` is the news
    adjustment; null after a failure.
    """

    state: ExplanationState
    is_sample: bool
    points: int | None


class HorizonChanceOut(BaseModel):
    """The chance of a gain at one time span, in percent.

    `base` is the normal chance and `edge` the distance from it in points. `confirmed` tells
    whether the check on later years confirms this horizon.
    """

    span: TimeSpan
    horizon: int
    chance: float
    base: float
    edge: float
    confirmed: bool


class ChanceOut(BaseModel):
    """The chance of gain of a stock: evidence, no rating. See `MetaResponse.chance`.

    `span` is the time span at which the model puts the chance furthest above normal; null if it
    stands out at none.
    """

    span: TimeSpan | None
    span_name: str
    horizons: list[HorizonChanceOut]


class RatingsOut(BaseModel):
    """The ratings of a stock, by the id of the strategy."""

    short_term: RatingOut
    medium_term: RatingOut
    long_term: RatingOut


class BestStrategyOut(BaseModel):
    """The strategy that fits a stock best, with its rating; both and `color` null if none does.

    `rank` and `position` are those in the order by the best strategy, as in `RatingOut`.
    """

    strategy: Strategy | None
    rating: float | None
    color: str | None
    rank: int | None
    position: int


class UnrankedOut(BaseModel):
    """Why a rated stock has no rank: it is rated only because the user holds it.

    `failed_filters` are ids of `exclusion_reasons`.
    """

    outside_list: bool
    failed_filters: list[str]


class ScanRowOut(BaseModel):
    """A rated stock. `close` is the price at which it really traded.

    `backtest_subjects` are the subjects it belongs to: its combination of signal groups,
    the band of its signs for each strategy, then its active signals. `quality` is null without
    usable company figures. `no_quality_reason` is a sentence for stocks without a quality rating,
    else null. `warnings` are the active warning signs, which change no rating; null in a scan from
    before there were any.
    `invalidation` is null without a support below the close, `explanation` if none was ever
    asked for. `held_since` is the date since when the user holds the stock now, whenever the scan
    was made; null if the user does not. `unranked` is null for a ranked stock.
    """

    ticker: str
    name: str
    sector: str
    close: float
    best: BestStrategyOut
    ratings: RatingsOut
    group_scores: dict[str, float | None]
    signals: list[str]
    warnings: list[str] | None
    details: dict[str, float | bool | None]
    backtest_subjects: list[SubjectRef]
    quality: QualityOut | None
    no_quality_reason: str | None
    earnings: EarningsOut | None
    invalidation: InvalidationLevelOut | None
    explanation: ExplanationSummaryOut | None
    held_since: date | None
    unranked: UnrankedOut | None


class ExcludedStockOut(BaseModel):
    """A stock without a rating, and the ids of the reasons. `held_since` as in `ScanRowOut`."""

    ticker: str
    name: str
    sector: str
    close: float | None
    reasons: list[str]
    outside_list: bool
    held_since: date | None


class ScanResponse(BaseModel):
    """A stored scan. `rows` are in the default order, the stocks without a rank at the end.

    `counts` are those of the scanned list, whatever the user holds.

    `market_regime` is the backtest's regime that the scan date belongs to; null if the
    market conditions are unknown. `signs_only` tells that the ratings of all stocks lack company
    quality, `signs_only_count` of how many they do. `min_rating` is the rating from which on a
    strategy fitted a stock.
    """

    scan_date: date
    created_at: AwareDatetime
    preset: str
    counts: ScanCountsOut
    change_sessions: int
    min_rating: float
    signs_only: bool
    signs_only_count: int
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
    phase_name: str | None
    done: int | None
    total: int | None
    run_id: int | None
    scan_date: date | None
    backtest_run_id: int | None
    warning: str | None
    notices: list[str]
    explanations: str | None
    error: str | None
    started_at: datetime | None
    finished_at: datetime | None


# Company data


class NewsItemOut(BaseModel):
    """A news item. `link` is null if the source gave no web address."""

    headline: str
    source: str
    published_at: AwareDatetime
    link: str | None
    summary: str


class NewsResponse(BaseModel):
    """The newest stored news of a stock, newest first, and how many items are stored."""

    ticker: str
    total: int
    items: list[NewsItemOut]


# Written explanations


class NewsSourceOut(BaseModel):
    """A news item that a statement relies on. `link` is null if it has no web address."""

    headline: str
    source: str
    date: date
    link: str | None


class NewsClaimOut(BaseModel):
    """One statement about the news with the items it rests on."""

    text: str
    sources: list[NewsSourceOut]


class ExplainedNewsOut(BaseModel):
    """What the news says; `relevant` is false if none of it is about the company."""

    relevant: bool
    summary: str
    claims: list[NewsClaimOut]


class NewsAdjustmentOut(BaseModel):
    """The points that the news adds to every rating; `source` is null for 0 points."""

    points: int
    reason: str
    source: NewsSourceOut | None


class BaseRateOut(BaseModel):
    """How often past cases went the way of an outlook, in percent.

    `past_days` names the signal groups of these cases, or all stock-days if `fallback`.
    """

    percent: float
    cases: int
    past_days: str
    fallback: bool


class OutlookOut(BaseModel):
    """An outlook as a sentence and in its parts.

    `base_rate_text` goes behind the name of the base rate. `base_rate` is null if the
    backtest has too few cases; the text says so.
    """

    sentence: str
    direction: Direction
    probability_percent: int
    horizon_sessions: int
    base_rate_text: str
    base_rate: BaseRateOut | None
    difference_from_base_rate: str


class ExplainedInvalidationOut(BaseModel):
    """What is written about the invalidation level, and the level as it was then.

    `sentence` says what the level means. It and `level` are null without a level.
    """

    text: str
    sentence: str | None
    level: InvalidationLevelOut | None


class NamedRating(BaseModel):
    """A rating in a stored text or log entry.

    `id` is a strategy or, in old records, a rating that is retired; its `name` then says so.
    """

    id: str
    name: str


class AdjustedRatingOut(NamedRating):
    """A rating with the news adjustment. `color` belongs to `final`."""

    base: float
    adjustment: int
    final: float
    color: str


class ExplanationOut(BaseModel):
    """A written explanation and who wrote it.

    The texts of a sample come without the marker they are stored with, so whoever shows any
    of them must show `sample_notice`; it is null for the AI model. `model` is the name of the
    model that was asked for (null for a sample) and `answered_by` the id of the one that
    answered. `written_by` says it in words.
    """

    provider: str
    model: str | None
    answered_by: str | None
    written_by: str
    is_sample: bool
    sample_notice: str | None
    why_now: str
    company_quality: str
    what_to_expect: str
    outlook: OutlookOut
    risks: list[str]
    invalidation: ExplainedInvalidationOut
    news: ExplainedNewsOut
    news_adjustment: NewsAdjustmentOut
    ratings: list[AdjustedRatingOut]


class LogSourceOut(BaseModel):
    """What made the app assess a stock. `mark` is a short mark; null for a daily run."""

    id: LogSource
    name: str
    mark: str | None


class ExplanationResponse(BaseModel):
    """The newest written assessment of a stock for the scan of a date, if there is one.

    It is the explanation of the daily run for `scan_date`, or that of a check on demand as of
    that date or later, whichever was written last. `source` says which, and `as_of` is the date
    of its prices. `explanation` is set if `state` is `written`. Otherwise `message` says why there
    is none; after a failure, `source`, `as_of` and `created_at` belong to the newest try.
    `created_at` is when it was asked for. The three are null if it never was. `can_write` tells
    whether a check of the stock can write an assessment: not without a rating, and not while
    writing is switched off.
    """

    ticker: str
    scan_date: date
    state: ExplanationState
    message: str | None
    source: LogSourceOut | None
    as_of: date | None
    created_at: AwareDatetime | None
    can_write: bool
    explanation: ExplanationOut | None


# Checks on demand


class CheckRequest(BaseModel):
    """How to check a stock. `refresh` downloads again although there is a recent check."""

    refresh: bool = False


class LatestPriceOut(BaseModel):
    """The latest price, for display only.

    `change` is the move since the close of the check as a fraction; null if the price is not
    from a later session.
    """

    price: float
    time: AwareDatetime
    change: float | None


class CheckRatingOut(NamedRating):
    """A rating without a news adjustment, and its part from the price signals."""

    rating: float
    color: str
    signs: float
    signs_only: bool


class CheckQualityOut(BaseModel):
    """The quality rating; null with too few figures. `fetched_at` is when they were downloaded."""

    rating: float | None
    color: str | None
    fetched_at: AwareDatetime


class CheckedStockOut(BaseModel):
    """The ratings of a checked stock and what belongs to them, as in `ScanRowOut`.

    `best_strategy` is null if none fits, and in checks from before the strategies. `warnings` is
    null in checks from before the warning signs.
    """

    ratings: list[CheckRatingOut]
    best_strategy: Strategy | None
    chance: ChanceOut | None
    signals: list[str]
    warnings: list[str] | None
    invalidation: InvalidationLevelOut | None
    quality: CheckQualityOut | None
    no_quality_reason: str | None
    earnings: EarningsOut


class CheckNewsOut(BaseModel):
    """A news item of a check. `session` is the first session that closed after it."""

    id: str
    published_at: AwareDatetime
    session: date
    headline: str
    source: str
    link: str | None


class ReactionMoveOut(BaseModel):
    """Returns between the closes of two sessions, as fractions.

    `difference` is that of the stock minus that of the benchmark. `missing` says why one of
    them is null.
    """

    start: date
    end: date
    stock: float | None
    benchmark: float | None
    difference: float | None
    missing: str | None


class ReactionOut(BaseModel):
    """How the price reacted to the news of one session.

    `news_count` counts all items of the session, also those that the check does not use.
    `volume_ratio` is its volume divided by the mean of the sessions before; `volume_missing`
    says why it is null.
    """

    session: date
    news_count: int
    first_day: ReactionMoveOut
    following: ReactionMoveOut
    volume_ratio: float | None
    volume_missing: str | None


class CheckTopicOut(BaseModel):
    """What happened in one matter, with the news items that say so."""

    title: str
    text: str
    sources: list[NewsSourceOut]


class ReactionStatementOut(BaseModel):
    """What is written about the price reaction to the news of some sessions."""

    text: str
    sessions: list[date]


class WrittenCheckOut(BaseModel):
    """The written part of a check: an explanation and three more parts.

    As in an explanation, the texts of a sample come without their marker: whoever shows any of
    them must show the `sample_notice` of the explanation.
    """

    created_at: AwareDatetime
    explanation: ExplanationOut
    what_happened: list[CheckTopicOut]
    price_reaction: list[ReactionStatementOut]
    what_to_watch: list[str]


class CheckResponse(BaseModel):
    """What was found out about a stock on demand, and what is written about it.

    `written` is set if `state` is `written`. Otherwise `message` says why there is none.
    `origin_text` says whether the check is new. All figures are as of `as_of`, the last finished
    session, and its `close`; the market conditions are of `market_date` and the statistics of
    `backtest_date`. `news_text` says when the news was downloaded and `news_left_out` how many
    items were not used, null if all were. `following_name` and `volume_name` are columns of the
    reaction figures, whose newest session comes first. `rated` is null for a stock without a
    rating, for the reasons in `not_rated`.
    """

    ticker: str
    name: str
    sector: str
    state: CheckState
    message: str | None
    origin: CheckOrigin
    origin_text: str
    checked_at: AwareDatetime
    as_of: date
    close: float
    market_date: date
    backtest_date: date
    news_text: str
    latest_price: LatestPriceOut | None
    notices: list[str]
    news: list[CheckNewsOut]
    news_left_out: str | None
    benchmark: str
    following_name: str
    volume_name: str
    reactions: list[ReactionOut]
    rated: CheckedStockOut | None
    not_rated: list[str]
    written: WrittenCheckOut | None


class StoredCheckResponse(BaseModel):
    """The newest stored check of a stock. Without one, `empty` says so."""

    ticker: str
    check: CheckResponse | None
    empty: str | None


# History log and track record


class HorizonInfo(BaseModel):
    """A number of sessions with its name; `horizon` is null for all horizons together."""

    horizon: int | None
    name: str


class FigureTextOut(DescribedName):
    """What a figure of the track record is called and means. `id` is its field."""

    id: str


class MissingFiguresOut(BaseModel):
    """Why there are no figures yet. `due_text` goes before the date `due`; both can be null."""

    text: str
    due_text: str | None
    due: date | None


class OutlookCountsOut(BaseModel):
    """How far the scoring is: `scored`, `waiting` and `unavailable` add up to `logged`.

    `next_due` is the session at whose close the next waiting one is decided.
    """

    horizon: int | None
    logged: int
    scored: int
    waiting: int
    unavailable: int
    next_due: date | None


class CalibrationBandOut(BaseModel):
    """The forecasts whose stated probability is in a band.

    `lower` and `upper` are in percent; `true_share` is a fraction, null without a case.
    """

    name: str
    lower: int
    upper: int
    cases: int
    true_share: float | None
    enough_cases: bool


class ForecastFiguresOut(BaseModel):
    """How good some forecasts were. Shares and probabilities are fractions.

    The figures are null only without any case. If `enough_cases` is false they are too few
    to judge by, and whoever shows them must say so.
    """

    cases: int
    true_share: float | None
    mean_probability: float | None
    brier_score: float | None
    enough_cases: bool
    bands: list[CalibrationBandOut]


class OutlookComparisonOut(BaseModel):
    """The outlooks of a model and the base rate alone on the same ones.

    `missing` is set if none of them is scored.
    """

    horizon: int | None
    model: ForecastFiguresOut
    base_rate: ForecastFiguresOut
    missing: MissingFiguresOut | None


class ModelRecordOut(BaseModel):
    """The record of one AI model or of all. One comparison for each of the `horizons`."""

    id: str
    name: str
    comparisons: list[OutlookComparisonOut]


class BaseRateRecordOut(BaseModel):
    """The base rate alone for one horizon. `missing` is set if none is scored."""

    horizon: int | None
    figures: ForecastFiguresOut
    missing: MissingFiguresOut | None


class AdjustmentGroupOut(BaseModel):
    """What followed news adjustments of one sign; the return and the share are fractions."""

    name: str
    cases: int
    mean_return: float | None
    gain_share: float | None
    enough_cases: bool


class RatingCorrelationOut(NamedRating):
    """The rank correlation of the return with a rating before and after the news.

    From -1 to 1; null with too few cases to compute it.
    """

    cases: int
    base: float | None
    final: float | None
    enough_cases: bool


class AdjustmentRecordOut(BaseModel):
    """What the news adjustments were worth. `missing` is set if no return is known."""

    horizon_name: str
    groups: list[AdjustmentGroupOut]
    correlations: list[RatingCorrelationOut]
    correlation_text: str
    missing: MissingFiguresOut | None


class TrackRecordTexts(BaseModel):
    """The names and explanations of the sections, and what the columns are about."""

    status: DescribedName
    comparison: DescribedName
    calibration: DescribedName
    base_rate_alone: DescribedName
    adjustment: DescribedName
    logged: DescribedName
    outlook_counts: str
    base_rate_counts: str
    model: str
    base_rate: DescribedName
    too_few_cases: DescribedName


class TrackRecordResponse(BaseModel):
    """How good the logged outlooks were. `notes` belong to every display.

    `models` has all AI models together first, then each that has outlooks. `late` is a
    sentence on the outlooks that were logged too late to count; null if there are none.
    """

    horizons: list[HorizonInfo]
    figures: list[FigureTextOut]
    texts: TrackRecordTexts
    notes: list[str]
    outlook_counts: list[OutlookCountsOut]
    base_rate_counts: list[OutlookCountsOut]
    late: str | None
    models: list[ModelRecordOut]
    base_rate_alone: list[BaseRateRecordOut]
    adjustment: AdjustmentRecordOut


class NotCountedOut(BaseModel):
    """Why an outlook does not count for an AI model: a short mark and a sentence."""

    reason: NotCounted
    mark: str
    text: str


class LoggedOutlookOut(BaseModel):
    """An outlook as it was logged, and how it ended.

    `decided_on` is the session at whose close it is decided. `result` says `state` in words;
    `price_return` is the return until then, a fraction, null while it is unknown.
    `not_counted` is null for the outlook that counts for its model. `model` is the name of the
    model that was asked for; null for a sample.
    """

    id: int
    scan_date: date
    logged_at: AwareDatetime
    ticker: str
    name: str
    source: LogSourceOut
    model: str | None
    is_sample: bool
    outlook: OutlookOut
    decided_on: date
    state: OutlookState
    result: str
    price_return: float | None
    not_counted: NotCountedOut | None


class LoggedOutlooksResponse(BaseModel):
    """The newest logged outlooks, and how many there are. `empty` says why there is none."""

    total: int
    items: list[LoggedOutlookOut]
    empty: str | None


class LoggedRatingOut(NamedRating):
    """A logged rating without and with the news adjustment. `color` belongs to `final`."""

    base: float
    final: float
    color: str
    signs_only: bool


class HorizonOutcomeOut(BaseModel):
    """What the price did after an entry. `decided_on` is the session at the end.

    `price_return` is a fraction. Without it, `text` says that it is not known yet or never
    will be, and `is_waiting` is true for the first.
    """

    horizon: int
    decided_on: date
    is_waiting: bool
    price_return: float | None
    text: str | None


class HistoryEntryOut(BaseModel):
    """What was known and said about a stock at one time.

    `group` says whether it was a top stock. `ratings` is empty if it was not rated, for the
    reasons in `not_rated`. `best_strategy` is null if none fitted, and in entries from before the
    strategies, `warnings` if it was not rated, and in entries from before the warning signs.
    `adjustment` is null without an explanation; then `no_outlook` says so for a rated stock.
    """

    id: int
    scan_date: date
    logged_at: AwareDatetime
    group: str
    source: LogSourceOut
    close: float | None
    ratings: list[LoggedRatingOut]
    best_strategy: Strategy | None
    adjustment: int | None
    not_rated: list[str]
    signals: list[str]
    warnings: list[str] | None
    outlook: LoggedOutlookOut | None
    no_outlook: str | None
    outcomes: list[HorizonOutcomeOut]


class StockHistoryResponse(BaseModel):
    """The newest log entries of a stock and how many there are. `empty` says why none."""

    ticker: str
    total: int
    entries: list[HistoryEntryOut]
    empty: str | None


class CompanyStatusResponse(BaseModel):
    """What is stored about the companies of the preset.

    `due` counts the stocks whose figures are missing or old enough to be downloaded again.
    `oldest` and `newest` are download times. `notice` says in words what is missing and
    what the next scan will do about it; null if nothing is.
    """

    members: int
    with_figures: int
    due: int
    oldest: AwareDatetime | None
    newest: AwareDatetime | None
    key_configured: bool
    notice: str | None


class CompanyFactOut(BaseModel):
    """A fact about a company. `missing` stands in place of one that is not known.

    `kind` says what `number` is: US dollars or a count. The size has both a `text`, the name of
    its size class, and a `number`, the market value.
    """

    id: str
    name: str
    kind: FactKind
    text: str | None
    number: float | None
    missing: str | None


class CompanyResponse(BaseModel):
    """What a company does and the facts about it, from its newest stored profile.

    Without a profile, `is_stored` is false, `fetched_at` is null and there are no `facts`.
    `message` stands in place of a missing `summary`. `name` and `website` can be null too; the
    website is always an address that can be a link. `source` belongs to every display.
    """

    ticker: str
    is_stored: bool
    name: str | None
    summary: str | None
    message: str | None
    facts: list[CompanyFactOut]
    website: str | None
    source: str
    fetched_at: AwareDatetime | None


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


# The chance of gain


class ChanceContributionOut(BaseModel):
    """What one feature adds to a chance, in points; see `MetaResponse.chance` for its name.

    The value lies in the range above `lower` and up to `upper`; null is no limit. An unknown
    `value` has none.
    """

    feature: str
    value: float | None
    lower: float | None
    upper: float | None
    points: float


class ChanceReasonsOut(BaseModel):
    """What the chance at one time span is made of, the largest effect first.

    `start` and all points add up to the chance before it is rounded. `sentence` says what the
    chance means and `check` whether it is confirmed.
    """

    span: TimeSpan
    horizon: int
    sentence: str
    check: str
    start: float
    contributions: list[ChanceContributionOut]


class StockChanceResponse(BaseModel):
    """The chance of gain of a stock in a scan. Without one, `empty` says why.

    `evidence` says that it is no rating and what the check confirms; it belongs beside every
    chance. `fitted_at` and `fitted_to` are when its model was fitted and the newest date of the
    prices it was fitted to; null without a chance.
    """

    ticker: str
    scan_date: date
    evidence: str
    fitted_at: AwareDatetime | None
    fitted_to: date | None
    chance: ChanceOut | None
    empty: str | None
    reasons: list[ChanceReasonsOut]


class ChanceJudgementOut(BaseModel):
    """How stated chances did. Chances and shares are fractions.

    `brier` is the mean squared error, `reference_brier` that of always stating the normal chance,
    and `skill` by which share the first is smaller. `auc` is 0.5 for a chance that ranks no better
    than drawing lots. `top_share` and `bottom_share` are the shares of gains among the highest and
    the lowest chances. 90% of the chances lie from `lowest_chance` to `highest_chance`.
    `within_day_auc` is the mean of the `auc` among the stocks of each day.
    """

    cases: int
    stocks: int
    sessions: int
    gain_share: float
    brier: float
    reference_brier: float
    skill: float
    auc: float | None
    within_day_auc: float | None
    top_share: float
    bottom_share: float
    lowest_chance: float
    middle_chance: float
    highest_chance: float


class ChanceYearOut(BaseModel):
    """One test year. `reference` is the share of gains of the cases before it."""

    year: int
    training_cases: int
    reference: float
    judgement: ChanceJudgementOut


class ChanceBandOut(BaseModel):
    """The cases with a stated chance from `lower` to under `upper`, both in percent."""

    lower: int
    upper: int
    cases: int
    mean_chance: float
    gain_share: float


class ChanceCheckOut(BaseModel):
    """The check of one time span. `failed` says what it needs to be confirmed and lacks.

    `base` is the normal chance of the model in use, a fraction. `pooled` is null without a test
    year.
    """

    span: TimeSpan
    name: str
    horizon: int
    confirmed: bool
    sentence: str
    failed: list[str]
    base: float
    fitted_cases: int
    separate_periods: float
    skilled_years: int
    separated_years: int
    ranked_years: int
    pooled: ChanceJudgementOut | None
    years: list[ChanceYearOut]
    bands: list[ChanceBandOut]


class FollowingReturnsOut(BaseModel):
    """What followed some stock-days. Returns are in percent, `gain_share` is a fraction.

    Figures with `enough_cases` false are shown marked. Without a case they are null.
    """

    cases: int
    stocks: int
    sessions: int
    gain_share: float | None
    mean_return: float | None
    median_return: float | None
    enough_cases: bool


class YearReturnsOut(BaseModel):
    """What followed the stock-days of one year."""

    year: int
    returns: FollowingReturnsOut


class GroupReturnsOut(BaseModel):
    """What followed the days of one group after `horizon` sessions."""

    group: DayGroup
    name: str
    horizon: int
    total: FollowingReturnsOut
    years: list[YearReturnsOut]


class BaseBreakoutsOut(BaseModel):
    """What followed breakouts from a long low base, beside all breakouts and all stocks."""

    title: str
    description: str
    note: str
    groups: list[GroupReturnsOut]


class FitHorizonOut(BaseModel):
    """How the check of one time span came out at a fit; null figures without a test year."""

    span: TimeSpan
    horizon: int
    confirmed: bool
    skill: float | None
    within_day_auc: float | None


class ChanceFitOut(BaseModel):
    """A stored model and how its check came out."""

    id: int
    fitted_at: AwareDatetime
    fitted_to: date
    horizons: list[FitHorizonOut]


class ChanceHalfOut(BaseModel):
    """What happened after the higher or the lower logged chances."""

    cases: int
    gain_share: float | None
    enough_cases: bool


class ChanceScoreOut(BaseModel):
    """How good the logged chances of one time span were.

    `normal` are the figures of always stating the normal chance, on the same cases. `missing` is
    set if nothing is scored.
    """

    span: TimeSpan
    name: str
    horizon: int
    counts: OutlookCountsOut
    chances: ForecastFiguresOut
    normal: ForecastFiguresOut
    upper: ChanceHalfOut
    lower: ChanceHalfOut
    missing: MissingFiguresOut | None


class ChanceScoringOut(BaseModel):
    """The logged chances against what happened. `notes` belong to every display.

    `halves` explains `upper` and `lower`, `too_few_cases` marks figures with `enough_cases`
    false. `missing` says when the first result can exist while nothing is scored.
    """

    name: str
    description: str
    halves: str
    too_few_cases: str
    counts: OutlookCountsOut
    missing: MissingFiguresOut | None
    horizons: list[ChanceScoreOut]
    notes: list[str]


class ChanceFitsOut(BaseModel):
    """The check at every fit, the newest first."""

    name: str
    description: str
    items: list[ChanceFitOut]


class ChanceResponse(BaseModel):
    """The newest model of the chance of gain and its check on later years.

    `evidence` says that the chance is no rating and what the check confirms. `first_date` and
    `fitted_to` are the first and the last day of the prices it was fitted to. `in_use` is false
    if it was made with other settings. From `next_fit_at` on a scan run fits it again, and
    `next_fit` says so. `notes` belong to every display.
    """

    evidence: str
    fitted_at: AwareDatetime
    first_date: date
    fitted_to: date
    preset: str
    in_use: bool
    refit_due: bool
    next_fit_at: AwareDatetime
    next_fit: str
    notes: list[str]
    horizons: list[ChanceCheckOut]
    fits: ChanceFitsOut
    scoring: ChanceScoringOut
    base_breakouts: BaseBreakoutsOut


# The plans: how to act on a stock


class PlanLevelOut(BaseModel):
    """A price of a plan in dollars, for a line in the chart too.

    `change` is from the reference price, as a fraction. `rule` says where the price comes from.
    """

    id: LevelId
    name: str
    price: float
    change: float
    rule: str


class ReturnFiguresOut(BaseModel):
    """The returns of some trades after costs, as fractions; null without a trade.

    `low_tail` is the return that the worst trades did not exceed and `high_tail` the one that the
    best reached; how many count is the `tail_share` of the test. With `enough_trades` false the
    figures are shown, but marked with the `too_few` text of the test.
    """

    trades: int
    enough_trades: bool
    gain_share: float | None
    mean_return: float | None
    median_return: float | None
    worst: float | None
    best: float | None
    low_tail: float | None
    high_tail: float | None


class TradeFiguresOut(ReturnFiguresOut):
    """More about trades that have ended.

    `mean_r` is the mean result as a multiple of the risk, null for a plan without a stop-loss.
    `exit_shares` has the share of the trades by the reason that ended them, without those that
    ended none.
    """

    mean_r: float | None
    mean_sessions: float | None
    median_sessions: float | None
    exit_shares: dict[ExitReason, float]


class HoldingComparisonOut(BaseModel):
    """The plan against just holding, for the same purchases. `text` says it as a sentence."""

    text: str
    plan: ReturnFiguresOut
    holding: ReturnFiguresOut


class PlanTestSummaryOut(BaseModel):
    """The test of a plan in short: all years, after the entry signal.

    `holding_sessions` says after how many sessions "just holding" sells, `tail_share` is the share
    of the trades beyond the tail figures. `notes` belong to every display of it.
    """

    first_day: date | None
    as_of: date | None
    holding_sessions: int
    tail_share: float
    too_few: str
    notes: list[str]
    closed: TradeFiguresOut
    comparison: HoldingComparisonOut


class StockPlanOut(BaseModel):
    """The plan of a stock for one strategy, made after the close of `day` for the next session.

    Without a plan `no_plan` and `no_plan_text` say why, and there are no levels. `rating`, `color`
    and `fits` are those of the newest scan and null for a stock without a rating, which
    `fits_text` says in words. `risk` and
    `reward` are fractions of the reference price. `stop_adjustment` tells that the stop-loss was
    moved to the smallest or largest risk allowed, `target_at_high` that the sell level is an
    earlier high. `test` is null if none is stored.
    """

    strategy: Strategy
    name: str
    rating: float | None
    color: str | None
    fits: bool | None
    fits_text: str
    day: date
    reference_price: float
    no_plan: NoPlanReason | None
    no_plan_text: str | None
    levels: list[PlanLevelOut]
    stop_adjustment: StopAdjustment | None
    target_at_high: bool
    max_sessions: int | None
    time_limit_rule: str | None
    risk: float | None
    reward: float | None
    reward_to_risk: float | None
    test: PlanTestSummaryOut | None


class StockPlansResponse(BaseModel):
    """The plans of a stock as of the newest scan, one per strategy.

    `old_prices` warns that the last price is from before the scan date. `no_test` says why the
    plans have no `test`.
    """

    ticker: str
    scan_date: date
    old_prices: str | None
    no_test: str | None
    plans: list[StockPlanOut]


class SignalCountsOut(BaseModel):
    """What became of the entry signals; the numbers after `signals` add up to it."""

    signals: int
    trades: int
    ran_away: int
    no_plan: int
    ignored: int
    waiting: int


class PlanFiguresOut(BaseModel):
    """The figures of simulated trades. `open` are those that have not ended, at the last close."""

    counts: SignalCountsOut
    stocks: int
    entry_days: int
    closed: TradeFiguresOut
    open: ReturnFiguresOut
    comparison: HoldingComparisonOut


class PlanPeriodOut(BaseModel):
    """The trades entered in one year; `year` is null for all years together.

    `chosen` are those after the entry signal, `any_stock` those by the same rules in every stock.
    """

    year: int | None
    chosen: PlanFiguresOut
    any_stock: PlanFiguresOut


class PlanTestOut(BaseModel):
    """The whole test of the plan of one strategy. `notes` belong to every display of it."""

    strategy: Strategy
    name: str
    first_day: date | None
    as_of: date | None
    holding_sessions: int
    cost_per_side: float
    tail_share: float
    min_trades: int
    min_rating: float
    too_few: str
    overall: PlanPeriodOut
    years: list[PlanPeriodOut]
    notes: list[str]


class PlansResponse(BaseModel):
    """The tests of the plans that are stored with the newest backtest."""

    created_at: AwareDatetime
    tests: list[PlanTestOut]


# The portfolio: what the user bought and sold. Prices, amounts and numbers of shares are computed
# exactly and served unrounded, amounts in dollars. A `..._return` is a fraction.


class TransactionValues(BaseModel):
    """What the user typed. Exactly one of `shares` and `amount`, which is without the fees."""

    date: date
    price: Decimal
    shares: Decimal | None = None
    amount: Decimal | None = None
    fees: Decimal = Decimal(0)
    note: str = ""


class TransactionRequest(TransactionValues):
    """A purchase or sale to record. `strategy` is the one that a purchase was made for, if any."""

    ticker: str
    kind: TransactionKind
    strategy: Strategy | None = None


class SplitDecision(BaseModel):
    """Whether a split changed the number of the user's shares."""

    applied: StrictBool


class SplitOut(BaseModel):
    """A split that the price source reports, and whether the user's transactions count it.

    `new_shares` for `old_shares` is its ratio in lowest terms. A split is doubtful if companies do
    not split by such a ratio; it is not applied unless the user decides so. `is_waiting`: it is
    doubtful and there is no decision yet. `decided_by_user` is false while the default counts.
    """

    date: date
    new_shares: int
    old_shares: int
    ratio_text: str
    is_doubtful: bool
    applied: bool
    decided_by_user: bool
    is_waiting: bool
    sentence: str


class TransactionOut(BaseModel):
    """A stored purchase or sale as it was typed, and in today's shares.

    `money` is what was paid with the fees, or received after them. `split_adjusted_shares` and
    `split_adjusted_price` count the splits after its date that are applied.
    """

    id: int
    ticker: str
    kind: TransactionKind
    date: date
    price: float
    shares: float
    fees: float
    note: str
    created_at: AwareDatetime
    changed_at: AwareDatetime
    money: float
    split_adjusted_shares: float
    split_adjusted_price: float


class MovementOut(BaseModel):
    """A transaction and what it did to its position. The numbers of shares are today's.

    `realised` is the result of a sale and `sold_cost` what the sold shares cost; null for a
    purchase. `average_cost` is null if no share is left.
    """

    transaction: TransactionOut
    shares_after: float
    cost_after: float
    average_cost: float | None
    sold_cost: float | None
    realised: float | None


class ShownRatingOut(BaseModel):
    """A strategy rating with its parts; `adjustment` is null without a written text."""

    strategy: Strategy
    base: float
    adjustment: int | None
    final: float
    color: str | None


class ShownOutlookOut(BaseModel):
    """The outlook of the text that was the newest then. `base_rate` is in words."""

    direction: Direction
    probability_percent: int
    horizon_sessions: int
    text: str
    base_rate: str | None
    is_sample: bool
    source: LogSourceOut
    as_of: date
    written_at: AwareDatetime


class ShownPlanOut(BaseModel):
    """The plan of the named strategy as it was shown; `problem` says why it has no levels."""

    day: date | None
    reference_price: float | None
    levels: list[PlanLevelOut]
    max_sessions: int | None
    time_limit_rule: str | None
    problem: str | None


class PurchaseSnapshotOut(BaseModel):
    """What the app showed when a purchase was recorded. It never changes.

    Unless `state` is `rated`, the ratings, signs, quality and level are empty, and `message` says
    why. `date_note` is set
    if the scan is not from before the purchase, so that it knows more than the buyer did.
    """

    taken_at: AwareDatetime
    state: SnapshotState
    message: str | None
    scan_date: date | None
    date_note: str | None
    close: float | None
    ratings: list[ShownRatingOut]
    best_strategy: Strategy | None
    signals: list[str]
    warnings: list[str] | None
    quality: float | None
    invalidation: InvalidationLevelOut | None
    market_score: float | None
    market_text: str | None
    outlook: ShownOutlookOut | None
    strategy: Strategy | None
    plan: ShownPlanOut | None


class PlanStatusOut(BaseModel):
    """Where the plan of a purchase stands, set from the price paid. Prices in today's shares.

    `sentences` say all of it. With a `problem` there is no plan. `session` is 1 on the day of the
    purchase. The dates say when something happened first, whatever happened before it; `ended_by`
    and `ended_on` say what ended the plan by the rules of its test.
    """

    strategy: Strategy
    name: str
    day: date | None
    problem: str | None
    session: int
    until: date | None
    stop: float | None
    stop_reached_on: date | None
    target: float | None
    target_reached_on: date | None
    max_sessions: int | None
    time_limit_on: date | None
    exit_level: float | None
    closed_below_on: date | None
    ended_by: ExitReason | None
    ended_on: date | None
    sentences: list[str]


class LevelStatusOut(BaseModel):
    """The invalidation level stored at a purchase, in today's shares, and whether it held.

    The closes from `since` on count, that of the scan date itself excepted; `closes` is how many
    there are so far.
    """

    price: float
    name: str
    since: date
    closes: int
    closed_below_on: date | None
    sentence: str


class PurchaseOut(BaseModel):
    """A purchase, what the app showed then, and where its levels stand."""

    transaction_id: int
    date: date
    snapshot: PurchaseSnapshotOut
    plan: PlanStatusOut | None
    invalidation: LevelStatusOut | None


class RatingsNowOut(BaseModel):
    """The ratings in the newest scan; `message` says that there are none."""

    scan_date: date | None
    ratings: list[ShownRatingOut]
    best_strategy: Strategy | None
    message: str | None


class ValuationOut(BaseModel):
    """What the shares of an open position are worth at the newest cached close."""

    price: float
    price_date: date
    value: float
    unrealised: float
    unrealised_return: float


class IndexFiguresOut(BaseModel):
    """The same money in the index: what went in, what sales brought and what is left."""

    paid_in: float
    paid_out: float
    value: float
    result: float
    result_return: float


class IndexComparisonOut(BaseModel):
    """A position beside the same money in the index.

    `difference` is positive if the stock did better. `plain_return` is that of the index from the
    first purchase to `until`. `problem` says why something is null.
    """

    figures: IndexFiguresOut | None
    plain_return: float | None
    until: date | None
    difference: float | None
    problem: str | None


class AlertShortOut(BaseModel):
    """A current alert beside a position. `name` is that of its trigger."""

    id: int
    trigger: TriggerId
    name: str
    level: AlertLevel
    happened_on: date
    sentence: str
    is_seen: bool


class PositionOut(BaseModel):
    """A position: all purchases and sales of a stock until no share is left.

    `id` is that of its first purchase. `valuation` is null if it is closed, or if the stock has no
    cached price. `average_cost` and `ratings_now` are null and `cost_basis` is 0 if it is closed.
    `realised` is the result of its sales so far. `splits` are all since its first purchase, applied
    or not. `alerts` are its current ones, the most serious first. `notices` must be shown.
    """

    id: int
    ticker: str
    name: str
    is_open: bool
    opened_on: date
    changed_on: date
    closed_on: date | None
    days_held: int
    shares: float
    average_cost: float | None
    cost_basis: float
    valuation: ValuationOut | None
    total_cost: float
    total_proceeds: float
    realised: float
    realised_return: float | None
    index: IndexComparisonOut
    purchases: list[PurchaseOut]
    ratings_now: RatingsNowOut | None
    splits: list[SplitOut]
    alerts: list[AlertShortOut]
    notices: list[str]


class BrokenHistoryOut(BaseModel):
    """A stock whose records give no position, with what to correct: a transaction or a split."""

    ticker: str
    problem: str
    transactions: list[TransactionOut]
    splits: list[SplitOut]


class PortfolioTotalsOut(BaseModel):
    """The whole portfolio. `left_out` says which figures leave out which stocks.

    `waiting_splits` says which stocks have doubtful splits that the user has not decided on. Both
    must be shown.

    `value` and the unrealised result are those of the shares with a current price.
    """

    invested: float
    value: float
    unrealised: float
    unrealised_return: float | None
    realised: float
    index: IndexFiguresOut | None
    index_difference: float | None
    without_price: list[str]
    left_out: list[str]
    waiting_splits: list[str]


class PortfolioResponse(BaseModel):
    """All positions, the newest first. `notes` belong to every display of any of it."""

    today: date
    currency: str
    benchmark: str
    open_positions: list[PositionOut]
    closed_positions: list[PositionOut]
    broken: list[BrokenHistoryOut]
    totals: PortfolioTotalsOut
    notes: list[str]


class PositionResponse(BaseModel):
    """One position in full, with every transaction in the order in which it counts."""

    today: date
    currency: str
    benchmark: str
    position: PositionOut
    movements: list[MovementOut]
    notes: list[str]


class RecordedTransactionResponse(BaseModel):
    """What was stored; `snapshot` is null for a sale."""

    transaction: TransactionOut
    snapshot: PurchaseSnapshotOut | None


class PortfolioPrefillResponse(BaseModel):
    """What the forms for a purchase and a sale of a stock start with.

    `price` is the newest cached close; null without one. `shares_held` has as many decimals as can
    be typed, so that it can be sold as it is; null if the records of the stock do not add up.
    `best_strategy` is null if none fits.
    """

    ticker: str
    name: str
    today: date
    price: float | None
    price_date: date | None
    best_strategy: Strategy | None
    shares_held: float | None


class AlertActionOut(BaseModel):
    """What an alert suggests: decision support, never an order. `text` is all of it, in words."""

    kind: ActionKind
    name: str
    text: str


class AlertRuleOut(BaseModel):
    """A trigger of the alerts. `rule` includes its numbers, `duration` says how long it counts."""

    trigger: TriggerId
    name: str
    kind: AlertKind
    level: AlertLevel
    level_name: str
    occurrence: Occurrence
    rule: str
    duration: str
    action: AlertActionOut


class AlertFactOut(BaseModel):
    """A number, a date or a name behind an alert. Percent and points are fractions."""

    id: FactId
    name: str
    kind: AlertFactKind
    value: float | str


class AlertOut(BaseModel):
    """An alert about a held stock, or about the market.

    `ticker`, `opened_on` and `position_id` are null for the market. `position_id` is that of the
    position now, and is null too if it no longer exists. `name` is that of the company,
    `trigger_name` says what happened in a word and `sentence` with numbers and dates. `past` is
    what followed the same warning sign in the past, for alerts about one, and must be shown with
    it. `first_logged_on` is the date of the scan with which it was found. `ended_on`,
    `end_reason` and `end_text` are null while it is current, `seen_at` until it is marked as seen.
    """

    id: int
    ticker: str | None
    name: str
    position_id: int | None
    opened_on: date | None
    trigger: TriggerId
    trigger_name: str
    kind: AlertKind
    level: AlertLevel
    happened_on: date
    first_logged_on: date
    sentence: str
    facts: list[AlertFactOut]
    action: AlertActionOut
    past: str | None
    is_current: bool
    ended_on: date | None
    end_reason: EndReason | None
    end_text: str | None
    seen_at: AwareDatetime | None


class AlertCountsResponse(BaseModel):
    """How many current alerts are not marked as seen, that about the market included."""

    unseen: int
    by_level: dict[AlertLevel, int]


class AlertGroupOut(BaseModel):
    """The current alerts of a level about held stocks, the newest first."""

    level: AlertLevel
    name: str
    description: str
    alerts: list[AlertOut]


class AlertsNotCheckedForAllOut(BaseModel):
    """Triggers that could not be checked for any held stock, by name, and why."""

    triggers: list[str]
    reason: str


class AlertsNotCheckedOut(BaseModel):
    """Triggers that could not be checked for a stock, by name, and why."""

    ticker: str
    triggers: list[str]
    reason: str


class AlertsResponse(BaseModel):
    """The current alerts, all levels in order, also those without an alert.

    `market` is the alert about the market, which is in no group. `scan_date` is that of the
    newest scan and null without one, `checked_on` that of the scan the alerts are as of and null
    if no position was checked. `notice` says that the two differ, `empty_text` why there is no
    alert at all; both are null otherwise. `has_positions` says whether a position is open.
    `not_checked_for_all` holds for every held stock and is not repeated in `not_checked`. `notes`
    must be shown with every display of alerts.
    """

    scan_date: date | None
    checked_on: date | None
    counts: AlertCountsResponse
    groups: list[AlertGroupOut]
    market: AlertOut | None
    has_positions: bool
    not_checked: list[AlertsNotCheckedOut]
    not_checked_for_all: list[AlertsNotCheckedForAllOut]
    rules: list[AlertRuleOut]
    notice: str | None
    empty_text: str | None
    notes: list[str]


class AlertAfterOut(BaseModel):
    """What the close did up to so many sessions after an alert, until `date`, as a fraction.

    `change` is null if it is not known: `text` then says whether it will be.
    """

    sessions: int
    date: date
    change: float | None
    text: str | None


class LoggedAlertOut(BaseModel):
    """An alert of the log with what the price did after it."""

    alert: AlertOut
    after: list[AlertAfterOut]


class AlertAfterFiguresOut(BaseModel):
    """What followed the alerts of a trigger; changes and shares are fractions, null without any.

    `known` is the number of alerts whose change is known. If `enough_alerts` is false they are
    too few to judge by, which every display must say with `few_text`.
    """

    sessions: int
    known: int
    mean_change: float | None
    median_change: float | None
    fell_share: float | None
    enough_alerts: bool
    few_text: str | None


class AlertTriggerFiguresOut(BaseModel):
    """How many alerts a trigger raised, and what followed them."""

    trigger: TriggerId
    name: str
    alerts: int
    after: list[AlertAfterFiguresOut]


class AlertLogResponse(BaseModel):
    """All logged alerts, the newest first, and what followed the alerts of each trigger.

    `empty_text` is null unless nothing is logged. `notes` must be shown with every display.
    """

    entries: list[LoggedAlertOut]
    figures: list[AlertTriggerFiguresOut]
    empty_text: str | None
    notes: list[str]


# Learning from results


class LearningSideOut(BaseModel):
    """What followed on one side of a part, on or off.

    The mean return is in percent, the share of gains a fraction; both are null without a case.
    `enough_cases` is false with fewer cases than a proposal needs.
    """

    cases: int
    mean_return_percent: float | None
    gain_share: float | None
    enough_cases: bool


class LearningFiguresOut(BaseModel):
    """What followed where a part was on and where it was off.

    `difference_points` is the mean return where it was on less that where it was off, in
    percentage points; null if a side has no case.
    """

    on: LearningSideOut
    off: LearningSideOut
    difference_points: float | None


class LearningYearOut(BaseModel):
    """The figures of a part in the backtest for one calendar year."""

    year: int
    figures: LearningFiguresOut


class LearningBacktestOut(BaseModel):
    """What the backtest says about a part.

    `good_years` of `counted_years`, the years with cases on both sides, have the same sign as the
    difference over everything.
    """

    overall: LearningFiguresOut
    years: list[LearningYearOut]
    good_years: int
    counted_years: int


class LearningEvidenceBase(BaseModel):
    """What followed where a part of a strategy was on and where it was off, live and in the past.

    `horizon` is the number of sessions that the returns run over.

    `live` has the figures of all cases together. The rule goes by `live_judged_difference`: the
    mean, over the `live_dates` scan dates with cases on both sides, of the difference of each date,
    in percentage points; null without such a date. `live_standard_error` is its uncertainty, null
    with fewer than two dates, and `live_is_clear` whether it is large enough against that, null
    with too few dates to say so. `enough_dates` is false with fewer dates than a proposal needs.
    """

    horizon: int
    live: LearningFiguresOut
    live_dates: int
    enough_dates: bool
    live_judged_difference: float | None
    live_standard_error: float | None
    live_is_clear: bool | None
    backtest: LearningBacktestOut | None


class LearningPartOut(LearningEvidenceBase):
    """What a review says about a part of a strategy.

    `part` is the id of a component of the strategy, or `quality` for company quality, which has
    figures but never a proposal: then `weight` and `backtest` are null.

    `new_weight` is the proposed weight, also that of an earlier proposal that still waits. `text`
    says all of it in sentences, `verdict_text` only the proposal or why there is none.
    """

    strategy: Strategy
    strategy_name: str
    part: str
    name: str
    weight: float | None
    verdict: PartVerdict
    verdict_name: str
    verdict_text: str
    new_weight: float | None
    text: str


class LearningProposalBase(BaseModel):
    """What all proposals have.

    `actionable` is false for one that can never be approved or rejected; `not_actionable_text`
    then says why. `is_waiting` is true while the user can decide. `decision`, `decision_text` and
    `decided_at` are null until something became of it.
    """

    id: int
    review_id: int
    actionable: bool
    not_actionable_text: str | None
    is_waiting: bool
    cases: int
    decision: DecisionKind | None
    decision_text: str | None
    decided_at: AwareDatetime | None
    text: str


class WeightProposalOut(LearningProposalBase, LearningEvidenceBase):
    """A proposed change of a weight, with the figures of the review that made it.

    `cases` is the number of live cases on the smaller side. `change_text` says the change in words
    and `approve_question` what an approval does, to be asked before it.
    """

    strategy: Strategy
    strategy_name: str
    part: str
    name: str
    old_weight: float
    new_weight: float
    change_text: str
    approve_question: str


class LessonOut(BaseModel):
    """A lesson and the category of outlooks that it rests on.

    `cases` is the number of scored outlooks in the category, `true_share` how many of them came
    true and `mean_probability` what was stated on average, as fractions; both are null without a
    case. `basis` says that as a sentence.
    """

    category: CategoryKind
    category_name: str
    value: str
    value_name: str
    lesson: str
    why: str
    cases: int
    true_share: float | None
    mean_probability: float | None
    basis: str


class LessonProposalOut(LearningProposalBase):
    """A proposed lesson. A sample was written by code and can never be approved.

    The texts of a sample do not say that it is one: `lessons_text` of the review does, once.
    `approve_question` says what an approval does, to be asked before it.
    """

    is_sample: bool
    content: LessonOut
    approve_question: str


class ApprovedLessonOut(BaseModel):
    """A lesson in use. `flag_text` says how its category did at the newest review.

    `needs_review` is true if its pattern no longer holds. It is never removed by itself.
    `flag_text` is null if there was no review since it was approved. `remove_question` says what
    its removal does, to be asked before it.
    """

    id: int
    approved_at: AwareDatetime
    content: LessonOut
    needs_review: bool
    flag_text: str | None
    remove_question: str


class LearningVersionOut(BaseModel):
    """A version of the weights or of the lessons: when it was made and what it changed."""

    version: int
    created_at: AwareDatetime
    proposal_id: int
    text: str


class WeightsVersionOut(LearningVersionOut):
    """A version of the weights. Its number is the id for taking the change back.

    `undo_question` says what that does, to be asked before it; null if it cannot be taken back.
    """

    action: WeightAction
    can_be_undone: bool
    undo_question: str | None


class LessonsVersionOut(LearningVersionOut):
    """A version of the lessons."""

    action: LessonAction


class WeightInEffectOut(BaseModel):
    """The weight of a part of a strategy, and the one of the settings file."""

    strategy: Strategy
    strategy_name: str
    part: str
    name: str
    weight: float
    default: float
    is_changed: bool


class LearningCategoryOut(BaseModel):
    """How the scored outlooks of a category did; shares are fractions.

    `news_helped` lists the strategies whose rating ranked the returns better after the news
    adjustment, `news_did_not_help` those for which it did not. A strategy with too few cases for
    the comparison is in neither.
    """

    kind: CategoryKind
    kind_name: str
    value: str
    name: str
    cases: int
    true_share: float
    mean_probability: float
    enough_cases: bool
    news_helped: list[Strategy]
    news_did_not_help: list[Strategy]


class LearningMissOut(BaseModel):
    """A wrong outlook with a high probability. The reasons are in the words of the model.

    `sentence` is the outlook in words.
    """

    scan_date: date
    ticker: str
    sentence: str
    direction: Direction
    probability_percent: int
    horizon_sessions: int
    return_percent: float
    outlook_reason: str
    news_adjustment: int
    news_reason: str


class LearningSummaryOut(BaseModel):
    """The scored outlooks of AI models by category, and the largest misses."""

    cases: int
    true_share: float | None
    mean_probability: float | None
    text: str
    categories: list[LearningCategoryOut]
    largest_misses: list[LearningMissOut]


class LearningReviewOut(BaseModel):
    """A review. Its text says which cases it is about; `lessons_text` where lessons come from.

    `few_adjustments` is the mark of the figures in `adjustment` with too few cases.

    `first_day` is the scan date of the oldest logged stock with a known outcome; null if there is
    none.
    """

    id: int
    reviewed_at: AwareDatetime
    first_day: date | None
    last_day: date
    backtest_as_of: date
    weights_version: int
    lessons_version: int
    text: str
    parts: list[LearningPartOut]
    adjustment: AdjustmentRecordOut
    few_adjustments: DescribedName
    summary: LearningSummaryOut
    lessons_text: str


class OwnRecordBandOut(BaseModel):
    """The scored outlooks of a horizon whose stated probability was in a band, in percent."""

    horizon_sessions: int
    name: str
    lower: int
    upper: int
    cases: int
    came_true: int
    enough_cases: bool


class OwnRecordOut(BaseModel):
    """What the AI model is told about its own record in a text written now.

    `text` says it over all, or why the model is told nothing; then `bands` is empty and `given`
    false.
    """

    as_of: date
    given: bool
    text: str
    bands: list[OwnRecordBandOut]


class LearningTexts(BaseModel):
    """The names and explanations of the sections, of a column and of the marks."""

    status: DescribedName
    waiting: DescribedName
    review: DescribedName
    adjustment: DescribedName
    outlooks: DescribedName
    misses: DescribedName
    other_proposals: DescribedName
    weights: DescribedName
    lessons: DescribedName
    own_record: DescribedName
    judged_difference: DescribedName
    too_few_cases: DescribedName
    too_few_dates: DescribedName
    changed_weight: DescribedName
    look_again: DescribedName
    sample: DescribedName


class LearningResponse(BaseModel):
    """Everything about learning from results.

    `review_running` is true while this server makes a review that was asked for.
    `weights_text` and `lessons_text` say which versions are in effect. `nothing_waiting_text` and
    `no_changes_text` are null if a proposal waits, or if a weight was ever changed.
    `review` is null before the first review, and `no_review_text` then says how one comes about.
    `next_review` is null as long as no review had a live case: only those put off the next.
    The proposals are those of the newest review, and earlier ones that still wait. `notes` must be
    shown with any of it. `message` says what a request that changed something did; else null.
    """

    title: str
    texts: LearningTexts
    review: LearningReviewOut | None
    no_review_text: str | None
    review_running: bool
    review_running_text: str
    weight_proposals: list[WeightProposalOut]
    lesson_proposals: list[LessonProposalOut]
    waiting: int
    nothing_waiting_text: str | None
    weights: list[WeightInEffectOut]
    weights_version: int
    weights_text: str
    weights_versions: list[WeightsVersionOut]
    no_changes_text: str | None
    lessons: list[ApprovedLessonOut]
    no_lessons_text: str | None
    lessons_version: int
    lessons_text: str
    lessons_versions: list[LessonsVersionOut]
    own_record: OwnRecordOut
    next_review: AwareDatetime | None
    next_review_text: str
    min_cases: int
    notes: list[str]
    message: str | None


class LearningCountResponse(BaseModel):
    """How many proposals wait for the user."""

    waiting: int


class LearningRequest(BaseModel):
    """The empty body of a request that changes something.

    It is required, because a page of another origin cannot send JSON without asking first.
    """
