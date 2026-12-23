"""Turns the results of the other modules into the JSON shapes."""

from collections.abc import Mapping
from dataclasses import asdict

from stock_scanner.about import DISCLAIMER
from stock_scanner.api.schemas import (
    BacktestDefinitionOut,
    BacktestResponse,
    BarOut,
    ChartRangeInfo,
    ChartResponse,
    DetailInfo,
    EntryScoreInfo,
    ExcludedStockOut,
    FigureInfo,
    LevelsOut,
    MarketOut,
    MeasureInfo,
    MetaResponse,
    MovingAverageOut,
    NamedItem,
    RatingCheckOut,
    RatingOut,
    RatingsOut,
    RegimeInfo,
    ScanCountsOut,
    ScanResponse,
    ScanRowOut,
    ScanRunOut,
    ScanStatusResponse,
    SignalGroupInfo,
    SignalInfo,
    StatisticOut,
    SubjectInfo,
    SubjectRef,
    ValidationOut,
    VariantInfo,
)
from stock_scanner.backtest.regimes import regime_of_day
from stock_scanner.backtest.result import (
    BacktestDefinition,
    BacktestResult,
    BandMeasure,
    Regime,
    Statistic,
)
from stock_scanner.backtest.subjects import (
    Subject,
    SubjectKind,
    band_variant,
    stock_subjects,
)
from stock_scanner.backtest.texts import (
    BACKTEST_NOTES,
    CHECK_TEXTS,
    check_text,
    measure_name,
    regime_name,
    subject_name,
    todays_regime_name,
    too_few_cases_text,
    validation_text,
)
from stock_scanner.backtest.validation import RatingCheck, check_rating
from stock_scanner.charts import PriceChart
from stock_scanner.config import ChartRangeId, RatingColorSettings, Settings
from stock_scanner.jobs import JobStatus
from stock_scanner.market_conditions import COMPONENT_NAMES, MarketDay, figure_descriptions
from stock_scanner.numeric import plain_value
from stock_scanner.rating import (
    DEFAULT_VARIANT,
    ENTRY,
    ENTRY_GROUPS,
    ENTRY_NAME,
    VARIANTS,
    TimingVariant,
    rating_color,
)
from stock_scanner.scan import (
    EXCLUSION_TEXTS,
    ScanCounts,
    ScanResult,
    ScanRow,
    StockRating,
    rating_ranks,
)
from stock_scanner.signals.definitions import GROUP_NAMES, SIGNALS
from stock_scanner.signals.engine import detail_descriptions
from stock_scanner.storage.app_store import ScanRun


def meta_response(settings: Settings) -> MetaResponse:
    """Return the labels of everything that the data refers to by id."""
    figures = figure_descriptions(settings.signals)
    details = detail_descriptions(settings.signals)
    return MetaResponse(
        disclaimer=DISCLAIMER,
        variants=[VariantInfo(id=variant, **asdict(info)) for variant, info in VARIANTS.items()],
        default_variant=DEFAULT_VARIANT,
        signal_groups=[SignalGroupInfo(id=group, name=name) for group, name in GROUP_NAMES.items()],
        entry_score=EntryScoreInfo(id=ENTRY, name=ENTRY_NAME, groups=list(ENTRY_GROUPS)),
        signals=[SignalInfo(**asdict(signal)) for signal in SIGNALS.values()],
        details=[DetailInfo(id=name, **asdict(info)) for name, info in details.items()],
        exclusion_reasons=_named(EXCLUSION_TEXTS),
        market_components=_named(COMPONENT_NAMES),
        market_figures=[FigureInfo(id=name, **asdict(info)) for name, info in figures.items()],
        chart_ranges=[
            ChartRangeInfo(id=range_id, name=chart_range.name)
            for range_id, chart_range in settings.app.charts.ranges.items()
        ],
    )


def _named(names: dict[str, str]) -> list[NamedItem]:
    return [NamedItem(id=item, name=name) for item, name in names.items()]


def scan_response(scan: ScanResult, settings: Settings) -> ScanResponse:
    """Return a scan with the colours and ranks of its ratings and its backtest subjects."""
    colors = settings.rating.color
    ranks = {str(variant): rating_ranks(scan.rows, variant) for variant in TimingVariant}
    return ScanResponse(
        scan_date=scan.scan_date,
        created_at=scan.created_at,
        preset=scan.preset,
        counts=_counts(scan.counts),
        change_sessions=scan.change_sessions,
        timing_only=scan.timing_only,
        market=_market(scan.market, colors),
        market_regime=regime_of_day(scan.market.score, settings.backtest.market_threshold),
        rows=[_row(row, colors, ranks, settings.backtest.band_width) for row in scan.rows],
        excluded=[ExcludedStockOut(**asdict(stock)) for stock in scan.excluded],
    )


def run_response(run: ScanRun) -> ScanRunOut:
    """Return a stored run without its stocks."""
    return ScanRunOut(
        id=run.id,
        scan_date=run.scan_date,
        created_at=run.created_at,
        preset=run.preset,
        counts=_counts(run.counts),
    )


def _counts(counts: ScanCounts) -> ScanCountsOut:
    return ScanCountsOut(
        members=counts.members,
        rated=counts.eligible,
        excluded=counts.excluded,
        excluded_by_reason=counts.excluded_by_reason,
    )


def _market(market: MarketDay, colors: RatingColorSettings) -> MarketOut:
    return MarketOut(color=rating_color(market.score, colors), **asdict(market))


def _row(
    row: ScanRow,
    colors: RatingColorSettings,
    ranks: Mapping[str, Mapping[str, int]],
    band_width: int,
) -> ScanRowOut:
    ratings = {
        variant: _rating(rating, colors, ranks[variant][row.ticker])
        for variant, rating in row.ratings.items()
    }
    timing = {variant: row.ratings[variant].timing for variant in TimingVariant}
    subjects = stock_subjects(row.group_scores, timing, row.signals, band_width)
    return ScanRowOut(
        ticker=row.ticker,
        name=row.name,
        sector=row.sector,
        close=row.close,
        ratings=RatingsOut(**ratings),
        group_scores=row.group_scores,
        signals=row.signals,
        details=row.details,
        backtest_subjects=[_subject_ref(subject) for subject in subjects],
    )


def _rating(rating: StockRating, colors: RatingColorSettings, rank: int) -> RatingOut:
    return RatingOut(rank=rank, color=rating_color(rating.buy, colors), **asdict(rating))


def backtest_response(result: BacktestResult, settings: Settings) -> BacktestResponse:
    """Return a backtest with the names of its parts and the checks of the ratings.

    Figures that are based on too few cases are left out.
    """
    definition = result.definition
    default = settings.backtest.default_horizon
    subjects = dict.fromkeys(statistic.subject for statistic in result.statistics)
    threshold = settings.backtest.validation_threshold
    return BacktestResponse(
        as_of=result.as_of,
        created_at=result.created_at,
        preset=result.preset,
        definition=BacktestDefinitionOut(
            **asdict(definition),
            # The settings may have changed since it was stored.
            default_horizon=default if default in definition.horizons else definition.horizons[0],
        ),
        notes=BACKTEST_NOTES,
        too_few_cases=too_few_cases_text(definition),
        regimes=[
            RegimeInfo(
                id=regime,
                name=regime_name(regime, definition),
                today_name=todays_regime_name(regime, definition),
            )
            for regime in Regime
        ],
        measures=[
            MeasureInfo(id=measure, name=measure_name(measure, definition))
            for measure in BandMeasure
        ],
        subjects=[_subject_info(subject, definition) for subject in subjects],
        statistics=[_statistic(statistic, result) for statistic in result.statistics],
        checks=[
            _rating_check(check_rating(result, variant, horizon, regime, threshold), definition)
            for variant in TimingVariant
            for horizon in definition.horizons
            for regime in Regime
        ],
    )


def _subject_ref(subject: Subject) -> SubjectRef:
    return SubjectRef(kind=subject.kind, key=subject.key)


def _subject_info(subject: Subject, definition: BacktestDefinition) -> SubjectInfo:
    return SubjectInfo(
        kind=subject.kind,
        key=subject.key,
        name=subject_name(subject, definition),
        signal=subject.key if subject.kind == SubjectKind.SIGNAL else None,
        variant=band_variant(subject.key) if subject.kind == SubjectKind.BAND else None,
    )


def _statistic(statistic: Statistic, result: BacktestResult) -> StatisticOut:
    summary = asdict(statistic.summary)
    counts = {name: summary.pop(name) for name in ("cases", "stocks")}
    figures = {**summary, "mean_over_baseline": result.mean_over_baseline(statistic)}
    if not statistic.enough_cases:
        figures = dict.fromkeys(figures)
    return StatisticOut(
        subject=_subject_ref(statistic.subject),
        horizon=statistic.horizon,
        regime=statistic.regime,
        enough_cases=statistic.enough_cases,
        **counts,
        **figures,
    )


def _rating_check(check: RatingCheck, definition: BacktestDefinition) -> RatingCheckOut:
    return RatingCheckOut(
        variant=check.variant,
        horizon=check.horizon,
        regime=check.regime,
        outcome=check.outcome,
        label=CHECK_TEXTS[check.outcome],
        sentence=check_text(check, definition),
        validations=[
            ValidationOut(
                **asdict(validation),
                sentence=validation_text(validation, check, definition),
            )
            for validation in check.validations
        ],
    )


def status_response(status: JobStatus) -> ScanStatusResponse:
    """Return the status of the pipeline job."""
    return ScanStatusResponse(**asdict(status))


def chart_response(ticker: str, chart_range: ChartRangeId, chart: PriceChart) -> ChartResponse:
    """Return a chart with its bars as a list."""
    return ChartResponse(
        ticker=ticker,
        range=chart_range,
        interval=chart.interval,
        bars=[
            BarOut(date=day.date(), **{name: plain_value(value) for name, value in values.items()})
            for day, values in zip(chart.bars.index, chart.bars.to_dict("records"), strict=True)
        ],
        averages=[
            MovingAverageOut(
                name=average.name, values=[plain_value(value) for value in average.values]
            )
            for average in chart.averages
        ],
        levels=LevelsOut(**chart.levels),
    )
