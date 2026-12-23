"""Turns the results of the other modules into the JSON shapes."""

from collections.abc import Mapping
from dataclasses import asdict

from stock_scanner.about import DISCLAIMER
from stock_scanner.api.schemas import (
    BarOut,
    ChartRangeInfo,
    ChartResponse,
    DetailInfo,
    EntryScoreInfo,
    ExcludedStockOut,
    FigureInfo,
    LevelsOut,
    MarketOut,
    MetaResponse,
    MovingAverageOut,
    NamedItem,
    RatingOut,
    RatingsOut,
    ScanCountsOut,
    ScanResponse,
    ScanRowOut,
    ScanRunOut,
    ScanStatusResponse,
    SignalGroupInfo,
    SignalInfo,
    VariantInfo,
)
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


def scan_response(scan: ScanResult, colors: RatingColorSettings) -> ScanResponse:
    """Return a scan with the colours and ranks of its ratings."""
    ranks = {str(variant): rating_ranks(scan.rows, variant) for variant in TimingVariant}
    return ScanResponse(
        scan_date=scan.scan_date,
        created_at=scan.created_at,
        preset=scan.preset,
        counts=_counts(scan.counts),
        change_sessions=scan.change_sessions,
        timing_only=scan.timing_only,
        market=_market(scan.market, colors),
        rows=[_row(row, colors, ranks) for row in scan.rows],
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
    row: ScanRow, colors: RatingColorSettings, ranks: Mapping[str, Mapping[str, int]]
) -> ScanRowOut:
    ratings = {
        variant: _rating(rating, colors, ranks[variant][row.ticker])
        for variant, rating in row.ratings.items()
    }
    return ScanRowOut(
        ticker=row.ticker,
        name=row.name,
        sector=row.sector,
        close=row.close,
        ratings=RatingsOut(**ratings),
        group_scores=row.group_scores,
        signals=row.signals,
        details=row.details,
    )


def _rating(rating: StockRating, colors: RatingColorSettings, rank: int) -> RatingOut:
    return RatingOut(rank=rank, color=rating_color(rating.buy, colors), **asdict(rating))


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
