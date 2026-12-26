"""Turns the results of the other modules into the JSON shapes."""

from collections.abc import Mapping
from dataclasses import asdict
from datetime import date
from typing import NamedTuple

from stock_scanner.about import DISCLAIMER
from stock_scanner.alerts.definitions import LEVELS
from stock_scanner.api.convert_chance import chance_info
from stock_scanner.api.convert_plans import plans_info
from stock_scanner.api.schemas import (
    AdjustedRatingOut,
    AlertLevelInfo,
    BacktestDefinitionOut,
    BacktestResponse,
    BarOut,
    BaseRateOut,
    BestStrategyInfo,
    BestStrategyOut,
    ChartRangeInfo,
    ChartResponse,
    CheckInfo,
    CompanyFactOut,
    CompanyFigureInfo,
    CompanyResponse,
    CompanyStatusResponse,
    ComponentInfo,
    ComponentScoreOut,
    DescribedName,
    DetailInfo,
    EarningsOut,
    ExcludedStockOut,
    ExplainedInvalidationOut,
    ExplainedNewsOut,
    ExplanationInfo,
    ExplanationOut,
    ExplanationResponse,
    ExplanationSummaryOut,
    FigureInfo,
    FigureScoreOut,
    FlagInfo,
    HeldInfo,
    InvalidationInfo,
    InvalidationLevelOut,
    LevelsOut,
    LogSourceOut,
    MarketOut,
    MeasureInfo,
    MetaResponse,
    MovingAverageOut,
    NamedItem,
    NewsAdjustmentOut,
    NewsClaimOut,
    NewsItemOut,
    NewsResponse,
    NewsSourceOut,
    OrderInfo,
    OutlookOut,
    PortfolioInfo,
    QualityOut,
    RatingCheckOut,
    RatingInfo,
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
    SignKindInfo,
    StatisticOut,
    StrategyInfo,
    SubjectInfo,
    SubjectRef,
    UnrankedOut,
    ValidationOut,
)
from stock_scanner.assessment import Assessment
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
    band_strategy,
    stock_subjects,
)
from stock_scanner.backtest.texts import (
    BACKTEST_NOTES,
    CHECK_SCOPE_NOTE,
    CHECK_TEXTS,
    check_text,
    measure_name,
    regime_name,
    sign_past_text,
    subject_name,
    todays_regime_name,
    too_few_cases_text,
    validation_text,
)
from stock_scanner.backtest.validation import RatingCheck, rating_checks
from stock_scanner.charts import PriceChart
from stock_scanner.check.texts import (
    CHECK_NAME,
    DIFFERENCE_NAME,
    FIRST_DAY_NAME,
    MARKET_NAME,
    NEWS_COUNT_NAME,
    NO_NEWS_TEXT,
    PRICE_REACTION_TITLE,
    PRICES_NAME,
    QUOTE_NOTE,
    REACTION_NOTE,
    STATISTICS_NAME,
    STOCK_NAME,
    WHAT_HAPPENED_TITLE,
    WHAT_TO_WATCH_TITLE,
)
from stock_scanner.company.figures import FIGURES, SCOPE_NAMES
from stock_scanner.company.overview import FiguresCoverage
from stock_scanner.company.provider import NewsItem
from stock_scanner.company.summary import company_facts, summary_text
from stock_scanner.company.texts import (
    COMPANY_TITLE,
    NO_DESCRIPTION_TEXT,
    PROFILE_SOURCE_TEXT,
    UNKNOWN_FACT_TEXT,
    figures_notice,
    no_profile_text,
)
from stock_scanner.config import ChartRangeId, RatingColorSettings, Settings
from stock_scanner.explain.explanation import (
    Explanation,
    ExplanationState,
    NewsSource,
    Outlook,
)
from stock_scanner.explain.sample import without_markers
from stock_scanner.explain.selection import SAMPLE_PROVIDER
from stock_scanner.explain.texts import (
    ADJUSTMENT_NAME,
    BASE_RATE_NAME,
    BASE_RATE_NOTE,
    COMPANY_QUALITY_TITLE,
    EXPECTATION_TITLE,
    EXPLANATION_FLAG,
    EXPLANATION_NAME,
    NO_ADJUSTMENT_TEXT,
    OUTLOOK_TITLE,
    RISKS_TITLE,
    SAMPLE_FLAG,
    SAMPLE_MARKER,
    WHY_TITLE,
    adjustment_description,
    base_rate_text,
    failed_text,
    not_written_text,
    outlook_text,
    written_by_text,
)
from stock_scanner.history.entry import LogSource
from stock_scanner.history.texts import SOURCE_MARKS, SOURCE_NAMES
from stock_scanner.invalidation import invalidation_level
from stock_scanner.jobs import JobStatus
from stock_scanner.market_conditions import COMPONENT_NAMES, MarketDay, figure_descriptions
from stock_scanner.numeric import plain_value
from stock_scanner.portfolio import texts as portfolio_texts
from stock_scanner.quality import DatedQuality
from stock_scanner.rating import rating_color
from stock_scanner.scan import (
    EXCLUSION_TEXTS,
    ScanCounts,
    ScanResult,
    ScanRow,
    StockRating,
    rating_ranks,
    sort_rows,
)
from stock_scanner.signals.definitions import (
    GROUP_NAMES,
    SIGN_KINDS,
    SIGNALS,
    WARNINGS,
    SignKind,
)
from stock_scanner.signals.engine import detail_descriptions
from stock_scanner.storage.app_store import ScanRun
from stock_scanner.storage.download_log import FetchFailure
from stock_scanner.storage.explanation_store import ExplanationSummary
from stock_scanner.storage.profile_store import StoredProfile
from stock_scanner.strategies import (
    BEST_STRATEGY_NAME,
    DEFAULT_ORDER,
    ORDERS,
    STRATEGIES,
    STRATEGY_RATING_TEXT,
    ListOrder,
    Strategy,
    best_strategy_text,
    rating_name,
)
from stock_scanner.texts import (
    ALL_SIGNS_ONLY_TEXT,
    CHANGE_TEXT,
    FAILS_FILTERS_FLAG,
    HELD_FLAG,
    INVALIDATION_NAME,
    INVALIDATION_TEXT,
    NO_LEVEL_TEXT,
    NO_RANK_TEXT,
    NO_STRATEGY_TEXT,
    OUTSIDE_LIST_FLAG,
    QUALITY_NAME,
    QUALITY_TEXT,
    RATING_PARTS_TEXT,
    SIGNS_NAME,
    SIGNS_ONLY_NAME,
    SIGNS_ONLY_TEXT,
    earnings_flag,
    invalidation_text,
    news_text,
)


def meta_response(settings: Settings) -> MetaResponse:
    """Return the labels of everything that the data refers to by id."""
    figures = figure_descriptions(settings.signals)
    details = detail_descriptions(settings.signals)
    return MetaResponse(
        disclaimer=DISCLAIMER,
        strategies=[_strategy_info(strategy, settings) for strategy in Strategy],
        best_strategy=BestStrategyInfo(
            name=BEST_STRATEGY_NAME,
            description=best_strategy_text(settings.strategies.min_rating),
            none=NO_STRATEGY_TEXT,
        ),
        orders=[OrderInfo(id=order, **asdict(info)) for order, info in ORDERS.items()],
        default_order=DEFAULT_ORDER,
        rating=_rating_info(),
        chance=chance_info(settings),
        plans=plans_info(settings),
        portfolio=PortfolioInfo(
            record_note=portfolio_texts.RECORD_NOTE,
            strategy_note=portfolio_texts.STRATEGY_NOTE,
            edit_note=portfolio_texts.EDIT_NOTE,
            delete_note=portfolio_texts.DELETE_NOTE,
        ),
        alert_levels=[AlertLevelInfo(id=level, **asdict(info)) for level, info in LEVELS.items()],
        quality=DescribedName(name=QUALITY_NAME, description=QUALITY_TEXT),
        company_figures=[CompanyFigureInfo(**asdict(figure)) for figure in FIGURES.values()],
        figure_scopes=_named(SCOPE_NAMES),
        earnings_flag=FlagInfo(**asdict(earnings_flag(settings))),
        held=HeldInfo(
            held=FlagInfo(**asdict(HELD_FLAG)),
            outside_list=FlagInfo(**asdict(OUTSIDE_LIST_FLAG)),
            fails_filters=FlagInfo(**asdict(FAILS_FILTERS_FLAG)),
            no_rank=NO_RANK_TEXT,
        ),
        invalidation=InvalidationInfo(
            name=INVALIDATION_NAME, description=INVALIDATION_TEXT, none=NO_LEVEL_TEXT
        ),
        company=COMPANY_TITLE,
        explanation=_explanation_info(settings),
        check=_check_info(),
        news=news_text(settings),
        news_shown=settings.app.news.shown,
        signal_groups=[SignalGroupInfo(id=group, name=name) for group, name in GROUP_NAMES.items()],
        sign_kinds=[SignKindInfo(id=kind, **asdict(info)) for kind, info in SIGN_KINDS.items()],
        signals=[
            *(SignalInfo(kind=SignKind.GOOD, **asdict(signal)) for signal in SIGNALS.values()),
            *(
                SignalInfo(kind=SignKind.WARNING, group=None, **asdict(sign))
                for sign in WARNINGS.values()
            ),
        ],
        details=[DetailInfo(id=name, **asdict(info)) for name, info in details.items()],
        exclusion_reasons=_named(EXCLUSION_TEXTS),
        market_components=_named(COMPONENT_NAMES),
        market_figures=[FigureInfo(id=name, **asdict(info)) for name, info in figures.items()],
        chart_ranges=[
            ChartRangeInfo(id=range_id, name=chart_range.name)
            for range_id, chart_range in settings.app.charts.ranges.items()
        ],
    )


def _strategy_info(strategy: Strategy, settings: Settings) -> StrategyInfo:
    description, own = STRATEGIES[strategy], settings.strategies.of(strategy)
    total = sum(own.weights.values())
    return StrategyInfo(
        id=strategy,
        name=description.name,
        description=description.description,
        holding_time=description.holding_time,
        quality_weight=own.quality_weight,
        check_horizons=own.check_horizons,
        components=[
            ComponentInfo(
                id=name,
                **asdict(description.components[name]),
                weight=component.weight / total,
                mode=component.mode,
                signals=component.signals,
            )
            for name, component in own.components.items()
        ],
    )


def _rating_info() -> RatingInfo:
    return RatingInfo(
        description=STRATEGY_RATING_TEXT,
        parts=RATING_PARTS_TEXT,
        signs=SIGNS_NAME,
        change=CHANGE_TEXT,
        signs_only=DescribedName(name=SIGNS_ONLY_NAME, description=SIGNS_ONLY_TEXT),
        all_signs_only=ALL_SIGNS_ONLY_TEXT,
        check_scope=CHECK_SCOPE_NOTE,
    )


def _explanation_info(settings: Settings) -> ExplanationInfo:
    return ExplanationInfo(
        name=EXPLANATION_NAME,
        sample_notice=SAMPLE_MARKER,
        flag=FlagInfo(**asdict(EXPLANATION_FLAG)),
        sample_flag=FlagInfo(**asdict(SAMPLE_FLAG)),
        why=WHY_TITLE,
        outlook=OUTLOOK_TITLE,
        risks=RISKS_TITLE,
        company_quality=COMPANY_QUALITY_TITLE,
        what_to_expect=EXPECTATION_TITLE,
        base_rate=DescribedName(name=BASE_RATE_NAME, description=BASE_RATE_NOTE),
        news_adjustment=DescribedName(
            name=ADJUSTMENT_NAME, description=adjustment_description(settings)
        ),
        no_adjustment=NO_ADJUSTMENT_TEXT,
    )


def _check_info() -> CheckInfo:
    return CheckInfo(
        name=CHECK_NAME,
        what_happened=WHAT_HAPPENED_TITLE,
        price_reaction=PRICE_REACTION_TITLE,
        what_to_watch=WHAT_TO_WATCH_TITLE,
        prices=PRICES_NAME,
        market=MARKET_NAME,
        statistics=STATISTICS_NAME,
        news_count=NEWS_COUNT_NAME,
        first_day=FIRST_DAY_NAME,
        stock=STOCK_NAME,
        difference=DIFFERENCE_NAME,
        quote_note=QUOTE_NOTE,
        no_news=NO_NEWS_TEXT,
        notes=[REACTION_NOTE],
    )


def _named(names: Mapping[str, str]) -> list[NamedItem]:
    return [NamedItem(id=item, name=name) for item, name in names.items()]


class _Place(NamedTuple):
    """Where a stock stands in one order of the list. Equal ratings share a rank."""

    position: int
    rank: int | None


def scan_response(
    scan: ScanResult,
    explanations: Mapping[str, ExplanationSummary],
    held: Mapping[str, date],
    settings: Settings,
) -> ScanResponse:
    """Return a scan with what belongs to its ratings: colours, ranks, backtest subjects.

    Args:
        scan: The scan.
        explanations: The state of the newest assessments for its date, by ticker.
        held: Since when the user holds stocks, by ticker.
        settings: Application settings.
    """
    places = {order: _places(scan, order) for order in ListOrder}
    return ScanResponse(
        scan_date=scan.scan_date,
        created_at=scan.created_at,
        preset=scan.preset,
        counts=_counts(scan.counts),
        change_sessions=scan.change_sessions,
        min_rating=scan.min_rating,
        signs_only=scan.signs_only,
        signs_only_count=scan.signs_only_count,
        market=_market(scan.market, settings.rating.color),
        market_regime=regime_of_day(scan.market.score, settings.backtest.market_threshold),
        rows=[
            _row(row, places, explanations.get(row.ticker), held.get(row.ticker), settings)
            for row in scan.rated
        ],
        excluded=[
            ExcludedStockOut(**asdict(stock), held_since=held.get(stock.ticker))
            for stock in scan.excluded
        ],
    )


def _places(scan: ScanResult, order: ListOrder) -> dict[str, _Place]:
    """Return where every rated stock stands, those without a rank behind the others."""
    ranked = rating_ranks(scan.rows, order)
    others = {row.ticker: None for row in sort_rows(scan.unranked, order)}
    return {
        ticker: _Place(position, rank)
        for position, (ticker, rank) in enumerate([*ranked.items(), *others.items()], 1)
    }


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
    places: Mapping[ListOrder, Mapping[str, _Place]],
    explanation: ExplanationSummary | None,
    held_since: date | None,
    settings: Settings,
) -> ScanRowOut:
    colors = settings.rating.color
    ratings = {
        strategy: _rating(rating, colors, places[ListOrder(strategy)][row.ticker])
        for strategy, rating in row.ratings.items()
    }
    signs = {strategy: row.ratings[strategy].signs for strategy in Strategy}
    subjects = stock_subjects(row.group_scores, signs, row.signals, settings.backtest.band_width)
    level = invalidation_level(row.close, row.signals, row.details, settings.signals)
    return ScanRowOut(
        ticker=row.ticker,
        name=row.name,
        sector=row.sector,
        close=row.close,
        best=_best(row, colors, places[ListOrder.BEST][row.ticker]),
        ratings=RatingsOut(**ratings),
        group_scores=row.group_scores,
        signals=row.signals,
        warnings=row.warnings,
        details=row.details,
        backtest_subjects=[_subject_ref(subject) for subject in subjects],
        quality=None if row.quality is None else _quality(row.quality, colors),
        no_quality_reason=row.no_quality_reason,
        earnings=None if row.earnings is None else EarningsOut(**asdict(row.earnings)),
        invalidation=None if level is None else level_response(level.price, level.name),
        explanation=None if explanation is None else _explanation_summary(explanation),
        held_since=held_since,
        unranked=None if row.unranked is None else UnrankedOut(**asdict(row.unranked)),
    )


def level_response(price: float, name: str) -> InvalidationLevelOut:
    """Return an invalidation level."""
    return InvalidationLevelOut(price=price, name=name)


def _explanation_summary(summary: ExplanationSummary) -> ExplanationSummaryOut:
    return ExplanationSummaryOut(
        state=summary.state,
        is_sample=summary.provider == SAMPLE_PROVIDER,
        points=summary.points,
    )


def _quality(entry: DatedQuality, colors: RatingColorSettings) -> QualityOut:
    quality = entry.quality
    return QualityOut(
        rating=quality.rating,
        color=rating_color(quality.rating, colors),
        available=quality.available,
        total=quality.total,
        figures={
            name: FigureScoreOut(**asdict(figure)) for name, figure in quality.figures.items()
        },
        sector_pe=quality.sector_pe,
        pe_to_sector=quality.pe_to_sector,
        fetched_at=entry.fetched_at,
        **asdict(entry.periods),
    )


def _rating(rating: StockRating, colors: RatingColorSettings, place: _Place) -> RatingOut:
    return RatingOut(
        rank=place.rank,
        position=place.position,
        rating=rating.rating,
        color=rating_color(rating.rating, colors),
        signs=rating.signs,
        signs_only=rating.signs_only,
        signs_change=rating.signs_change,
        rating_change=rating.rating_change,
        components={
            name: ComponentScoreOut(score=rating.scores[name], points=points)
            for name, points in rating.contributions.items()
        },
        quality_points=rating.quality_points,
    )


def _best(row: ScanRow, colors: RatingColorSettings, place: _Place) -> BestStrategyOut:
    rating = None if row.best_strategy is None else row.ratings[row.best_strategy].rating
    return BestStrategyOut(
        strategy=row.best_strategy,
        rating=rating,
        color=rating_color(rating, colors),
        rank=place.rank,
        position=place.position,
    )


def backtest_response(result: BacktestResult, settings: Settings) -> BacktestResponse:
    """Return a backtest with the names of its parts and the checks of the ratings.

    Figures that are based on too few cases are left out.
    """
    definition = result.definition
    # The settings may have changed since it was stored.
    default = settings.backtest.default_horizon
    if default not in definition.horizons:
        default = definition.horizons[0]
    subjects = dict.fromkeys(statistic.subject for statistic in result.statistics)
    threshold = settings.backtest.validation_threshold
    return BacktestResponse(
        as_of=result.as_of,
        created_at=result.created_at,
        preset=result.preset,
        definition=BacktestDefinitionOut(
            **asdict(definition),
            default_horizon=default,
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
        subjects=[_subject_info(subject, result, default) for subject in subjects],
        statistics=[_statistic(statistic, result) for statistic in result.statistics],
        checks=[_rating_check(check, definition) for check in rating_checks(result, threshold)],
    )


def _subject_ref(subject: Subject) -> SubjectRef:
    return SubjectRef(kind=subject.kind, key=subject.key)


def _subject_info(subject: Subject, result: BacktestResult, horizon: int) -> SubjectInfo:
    """Return the names of a subject. `horizon` is the one that its past is told for."""
    is_sign = subject.kind in (SubjectKind.SIGNAL, SubjectKind.WARNING)
    return SubjectInfo(
        kind=subject.kind,
        key=subject.key,
        name=subject_name(subject, result.definition),
        signal=subject.key if is_sign else None,
        strategy=band_strategy(subject.key) if subject.kind == SubjectKind.BAND else None,
        past=sign_past_text(result, subject, horizon) if is_sign else None,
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
        strategy=check.strategy,
        horizon=check.horizon,
        is_main=check.horizon == definition.check_horizons[check.strategy][0],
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


def news_response(ticker: str, items: list[NewsItem], total: int) -> NewsResponse:
    """Return news items for the screen, with links to web pages only."""
    return NewsResponse(
        ticker=ticker,
        total=total,
        items=[
            NewsItemOut(
                headline=item.headline,
                source=item.source,
                published_at=item.published_at,
                link=item.link,
                summary=item.summary,
            )
            for item in items
        ],
    )


def log_source_response(source: LogSource) -> LogSourceOut:
    """Return what made the app assess a stock."""
    return LogSourceOut(id=source, name=SOURCE_NAMES[source], mark=SOURCE_MARKS.get(source))


def explanation_response(
    ticker: str,
    scan_date: date,
    assessment: Assessment | None,
    settings: Settings,
    *,
    can_write: bool,
) -> ExplanationResponse:
    """Return the newest assessment of a stock, or why there is none.

    Args:
        ticker: Canonical ticker.
        scan_date: Date of the scan that is shown.
        assessment: The one to show, or the newest failure; None without any.
        settings: Application settings.
        can_write: Whether a check of the stock can write one.
    """
    explanation = None if assessment is None else assessment.explanation
    if assessment is None:
        state, message = ExplanationState.NONE, not_written_text(settings)
    elif explanation is None:
        state, message = ExplanationState.FAILED, failed_text(assessment.failure or "")
    else:
        state, message = ExplanationState.WRITTEN, None
    return ExplanationResponse(
        ticker=ticker,
        scan_date=scan_date,
        state=state,
        message=message,
        source=None if assessment is None else log_source_response(assessment.source),
        as_of=None if assessment is None else assessment.as_of,
        created_at=None if assessment is None else assessment.created_at,
        can_write=can_write,
        explanation=None
        if assessment is None or explanation is None
        else written_explanation(
            explanation,
            assessment.provider,
            assessment.model,
            assessment.answered_by,
            settings,
        ),
    )


def written_explanation(
    explanation: Explanation,
    provider: str,
    model_id: str,
    answered_by: str | None,
    settings: Settings,
) -> ExplanationOut:
    """Return an explanation and who wrote it; a sample without the marker in each text.

    Args:
        explanation: The explanation as it is stored.
        provider: Who was asked.
        model_id: The model that was asked for.
        answered_by: Id of the model that answered.
        settings: Application settings.
    """
    is_sample = provider == SAMPLE_PROVIDER
    model = None
    if is_sample:
        explanation = without_markers(explanation)
    else:
        known = settings.explain.models.get(model_id)
        model = model_id if known is None else known.name
    level, news, adjustment = (
        explanation.invalidation,
        explanation.news,
        explanation.news_adjustment,
    )
    has_level = level.price is not None and level.name is not None
    return ExplanationOut(
        provider=provider,
        model=model,
        answered_by=answered_by,
        written_by=written_by_text(model),
        is_sample=is_sample,
        sample_notice=SAMPLE_MARKER if is_sample else None,
        why_now=explanation.why_now,
        company_quality=explanation.company_quality,
        what_to_expect=explanation.what_to_expect,
        outlook=outlook_response(explanation.outlook, outlook_text(explanation.outlook)),
        risks=explanation.risks,
        invalidation=ExplainedInvalidationOut(
            text=level.text,
            sentence=invalidation_text(level.price, level.name) if has_level else None,
            level=level_response(level.price, level.name) if has_level else None,
        ),
        news=ExplainedNewsOut(
            relevant=news.relevant,
            summary=news.summary,
            claims=[
                NewsClaimOut(
                    text=claim.text, sources=[source_response(item) for item in claim.sources]
                )
                for claim in news.claims
            ],
        ),
        news_adjustment=NewsAdjustmentOut(
            points=adjustment.points,
            reason=adjustment.reason,
            source=None if adjustment.source is None else source_response(adjustment.source),
        ),
        ratings=[
            AdjustedRatingOut(
                id=name,
                name=rating_name(name),
                **asdict(rating),
                color=rating_color(rating.final, settings.rating.color),
            )
            for name, rating in explanation.ratings.items()
        ],
    )


def outlook_response(outlook: Outlook, sentence: str) -> OutlookOut:
    """Return an outlook in its parts and as the given sentence."""
    rate = outlook.base_rate
    return OutlookOut(
        sentence=sentence,
        direction=outlook.direction,
        probability_percent=outlook.probability_percent,
        horizon_sessions=outlook.horizon_sessions,
        base_rate_text=base_rate_text(outlook),
        base_rate=None
        if rate is None
        else BaseRateOut(
            percent=rate.percent(outlook.direction),
            cases=rate.cases,
            past_days=rate.past_days,
            fallback=rate.fallback,
        ),
        difference_from_base_rate=outlook.difference_from_base_rate,
    )


def source_response(item: NewsSource) -> NewsSourceOut:
    """Return a news item that a statement relies on."""
    return NewsSourceOut(headline=item.headline, source=item.source, date=item.date, link=item.link)


def company_response(
    ticker: str,
    stored: StoredProfile | None,
    failure: FetchFailure | None,
    listed_sector: str | None,
    settings: Settings,
) -> CompanyResponse:
    """Return the summary of a company and the facts about it, or that nothing is stored.

    Args:
        ticker: Canonical ticker.
        stored: The newest stored profile; None if there is none.
        failure: The last download, if it failed.
        listed_sector: Its sector in the member lists; None if it is in none.
        settings: Application settings.
    """
    rules = settings.company.profile
    profile = None if stored is None else stored.profile
    summary = None if profile is None else summary_text(profile.description, rules)
    message = None
    if profile is None:
        message = no_profile_text(None if failure is None else failure.reason)
    elif summary is None:
        message = NO_DESCRIPTION_TEXT
    return CompanyResponse(
        ticker=ticker,
        is_stored=profile is not None,
        name=None if profile is None else profile.name,
        summary=summary,
        message=message,
        facts=[]
        if profile is None
        else [
            CompanyFactOut(**asdict(fact), missing=None if fact.is_known else UNKNOWN_FACT_TEXT)
            for fact in company_facts(profile, rules, listed_sector)
        ],
        website=None if profile is None else profile.link,
        source=PROFILE_SOURCE_TEXT,
        fetched_at=None if stored is None else stored.fetched_at,
    )


def company_status_response(
    coverage: FiguresCoverage, key_problem: str | None, settings: Settings
) -> CompanyStatusResponse:
    """Return what is stored about the companies.

    Args:
        coverage: The stored figures of the preset.
        key_problem: Why there is no key for the downloads; None if there is one.
        settings: Application settings.
    """
    return CompanyStatusResponse(
        members=coverage.members,
        with_figures=coverage.with_figures,
        due=coverage.due,
        oldest=coverage.oldest,
        newest=coverage.newest,
        key_configured=key_problem is None,
        notice=figures_notice(coverage, key_problem, settings.company),
    )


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
