"""Turns the history log and the track record into the JSON shapes."""

from collections.abc import Sequence
from dataclasses import asdict

from stock_scanner.api.convert import outlook_response
from stock_scanner.api.schemas import (
    AdjustmentGroupOut,
    AdjustmentRecordOut,
    BaseRateRecordOut,
    CalibrationBandOut,
    DescribedName,
    FigureTextOut,
    ForecastFiguresOut,
    HistoryEntryOut,
    HorizonInfo,
    HorizonOutcomeOut,
    LoggedOutlookOut,
    LoggedOutlooksResponse,
    LoggedRatingOut,
    LoggedRatingsOut,
    LogSourceOut,
    MissingFiguresOut,
    ModelRecordOut,
    NotCountedOut,
    OutlookComparisonOut,
    OutlookCountsOut,
    RatingCorrelationOut,
    StockHistoryResponse,
    TrackRecordResponse,
    TrackRecordTexts,
)
from stock_scanner.config import Settings
from stock_scanner.explain.sample import without_markers
from stock_scanner.explain.texts import ADJUSTMENT_NAME
from stock_scanner.history.entry import LogSource
from stock_scanner.history.outcomes import Outcome, OutcomeState
from stock_scanner.history.texts import (
    NOT_WRITTEN_TEXT,
    SOURCE_MARKS,
    SOURCE_NAMES,
    WAITING_TEXT,
    exclusion_text,
    group_text,
    nothing_logged_text,
    unavailable_text,
)
from stock_scanner.history.timeline import HorizonOutcome, PastAssessment
from stock_scanner.rating import rating_color
from stock_scanner.track_record.cases import OutlookCounts
from stock_scanner.track_record.figures import ForecastFigures
from stock_scanner.track_record.outlooks import LoggedOutlook, NotCounted
from stock_scanner.track_record.record import AdjustmentRecord, ModelRecord, TrackRecord
from stock_scanner.track_record.texts import (
    ADJUSTMENT_GROUP_NAMES,
    ADJUSTMENT_TEXT,
    ALL_MODELS_NAME,
    BASE_RATE_ALONE_NAME,
    BASE_RATE_ALONE_TEXT,
    BASE_RATE_COUNTS_NAME,
    BASE_RATE_FORECAST_NAME,
    BASE_RATE_FORECAST_TEXT,
    CALIBRATION_BAR_TEXT,
    CALIBRATION_NAME,
    COMPARISON_NAME,
    COMPARISON_TEXT,
    CORRELATION_TEXT,
    FEW_CASES_MARK,
    FIGURE_TEXTS,
    LOGGED_NAME,
    LOGGED_TEXT,
    MODEL_FORECAST_NAME,
    NO_OUTLOOK_TEXT,
    OUTLOOK_COUNTS_NAME,
    STATUS_NAME,
    STATUS_TEXT,
    TRACK_RECORD_NOTES,
    band_name,
    few_cases_text,
    horizon_name,
    late_count_text,
    late_text,
    missing_figures,
    model_name,
    not_counted_texts,
    past_outlook_text,
    state_text,
)

ALL_MODELS_ID = "all"


def track_record_response(record: TrackRecord, settings: Settings) -> TrackRecordResponse:
    """Return the track record with the names of its parts and what every display must say."""
    late = record.outlook_counts[0].late
    return TrackRecordResponse(
        horizons=[
            HorizonInfo(horizon=counts.horizon, name=horizon_name(counts.horizon))
            for counts in record.outlook_counts
        ],
        figures=[
            FigureTextOut(id=figure, name=name, description=text)
            for figure, (name, text) in FIGURE_TEXTS.items()
        ],
        texts=_texts(record),
        notes=TRACK_RECORD_NOTES,
        outlook_counts=[_counts(counts) for counts in record.outlook_counts],
        base_rate_counts=[_counts(counts) for counts in record.base_rate_counts],
        late=f"{late_count_text(late)}. {late_text(settings)}" if late else None,
        models=[_model(model, settings) for model in (record.all_models, *record.models)],
        base_rate_alone=[
            BaseRateRecordOut(
                horizon=entry.horizon,
                figures=_figures(entry.figures),
                missing=_missing(counts, "base rates", settings),
            )
            for entry, counts in zip(record.base_rate_alone, record.base_rate_counts, strict=True)
        ],
        adjustment=_adjustment(record.adjustment, settings),
    )


def _texts(record: TrackRecord) -> TrackRecordTexts:
    def text(name: str, description: str) -> DescribedName:
        return DescribedName(name=name, description=description)

    return TrackRecordTexts(
        status=text(STATUS_NAME, STATUS_TEXT),
        comparison=text(COMPARISON_NAME, COMPARISON_TEXT),
        calibration=text(CALIBRATION_NAME, f"{FIGURE_TEXTS['bands'][1]} {CALIBRATION_BAR_TEXT}"),
        base_rate_alone=text(BASE_RATE_ALONE_NAME, BASE_RATE_ALONE_TEXT),
        adjustment=text(ADJUSTMENT_NAME, ADJUSTMENT_TEXT),
        logged=text(LOGGED_NAME, LOGGED_TEXT),
        outlook_counts=OUTLOOK_COUNTS_NAME,
        base_rate_counts=BASE_RATE_COUNTS_NAME,
        model=MODEL_FORECAST_NAME,
        base_rate=text(BASE_RATE_FORECAST_NAME, BASE_RATE_FORECAST_TEXT),
        too_few_cases=text(FEW_CASES_MARK, few_cases_text(record.min_cases)),
    )


def _counts(counts: OutlookCounts) -> OutlookCountsOut:
    values = asdict(counts)
    del values["late"]
    return OutlookCountsOut(**values)


def _missing(counts: OutlookCounts, what: str, settings: Settings) -> MissingFiguresOut | None:
    missing = missing_figures(counts, what, settings.backtest.horizons)
    return None if missing is None else MissingFiguresOut(**asdict(missing))


def _figures(figures: ForecastFigures) -> ForecastFiguresOut:
    return ForecastFiguresOut(
        cases=figures.cases,
        true_share=figures.true_share,
        mean_probability=figures.mean_probability,
        brier_score=figures.brier_score,
        enough_cases=figures.enough_cases,
        bands=[CalibrationBandOut(name=band_name(band), **asdict(band)) for band in figures.bands],
    )


def _model(record: ModelRecord, settings: Settings) -> ModelRecordOut:
    name = model_name(record.model, settings)
    owner = "AI models" if record.model is None else name
    return ModelRecordOut(
        id=ALL_MODELS_ID if record.model is None else f"{record.provider}/{record.model}",
        name=ALL_MODELS_NAME if record.model is None else name,
        comparisons=[
            OutlookComparisonOut(
                horizon=entry.horizon,
                model=_figures(entry.model),
                base_rate=_figures(entry.base_rate),
                missing=_missing(counts, f"outlooks of {owner}", settings),
            )
            for entry, counts in zip(record.comparisons, record.counts, strict=True)
        ],
    )


def _adjustment(record: AdjustmentRecord, settings: Settings) -> AdjustmentRecordOut:
    return AdjustmentRecordOut(
        horizon_name=horizon_name(record.horizon),
        groups=[
            AdjustmentGroupOut(
                name=ADJUSTMENT_GROUP_NAMES[group.sign],
                cases=group.cases,
                mean_return=_fraction(group.mean_return_percent),
                gain_share=group.gain_share,
                enough_cases=group.enough_cases,
            )
            for group in record.groups
        ],
        correlations=[RatingCorrelationOut(**asdict(entry)) for entry in record.correlations],
        correlation_text=CORRELATION_TEXT,
        missing=_missing(record.counts, "news adjustments by AI models", settings),
    )


def _fraction(percent: float | None) -> float | None:
    """Return a value in percent in the unit that the API uses for returns."""
    return None if percent is None else percent / 100


def outlooks_response(
    outlooks: Sequence[LoggedOutlook], limit: int, settings: Settings
) -> LoggedOutlooksResponse:
    """Return the first `limit` outlooks and the number of all."""
    return LoggedOutlooksResponse(
        total=len(outlooks),
        items=[_outlook(outlook, settings) for outlook in outlooks[:limit]],
        empty=None if outlooks else NO_OUTLOOK_TEXT,
    )


def _outlook(logged: LoggedOutlook, settings: Settings) -> LoggedOutlookOut:
    entry, written = logged.entry, logged.entry.explanation
    content = without_markers(written.content) if written.is_sample else written.content
    reason = None if logged.outcome is None else logged.outcome.reason
    return LoggedOutlookOut(
        id=entry.id,
        scan_date=entry.scan_date,
        logged_at=entry.logged_at,
        ticker=entry.ticker,
        name=entry.name,
        source=_log_source(entry.source),
        model=None if written.is_sample else model_name(written.model, settings),
        is_sample=written.is_sample,
        outlook=outlook_response(content.outlook, past_outlook_text(content.outlook)),
        decided_on=logged.decided_on,
        state=logged.state,
        result=state_text(logged.state, reason),
        price_return=_return(logged.outcome),
        not_counted=None
        if logged.not_counted is None
        else _not_counted(logged.not_counted, settings),
    )


def _log_source(source: LogSource) -> LogSourceOut:
    return LogSourceOut(id=source, name=SOURCE_NAMES[source], mark=SOURCE_MARKS.get(source))


def _not_counted(reason: NotCounted, settings: Settings) -> NotCountedOut:
    mark, text = not_counted_texts(reason, settings)
    return NotCountedOut(reason=reason, mark=mark, text=text)


def _return(outcome: Outcome | None) -> float | None:
    return None if outcome is None else _fraction(outcome.return_percent)


def stock_history_response(
    ticker: str, history: Sequence[PastAssessment], limit: int, settings: Settings
) -> StockHistoryResponse:
    """Return the first `limit` entries of a stock and the number of all."""
    return StockHistoryResponse(
        ticker=ticker,
        total=len(history),
        entries=[_entry(past, settings) for past in history[:limit]],
        empty=None if history else nothing_logged_text(settings),
    )


def _entry(past: PastAssessment, settings: Settings) -> HistoryEntryOut:
    entry = past.entry
    ratings = {
        variant: LoggedRatingOut(
            base=rating.base,
            final=rating.final,
            color=rating_color(rating.final, settings.rating.color),
        )
        for variant, rating in entry.ratings.items()
    }
    return HistoryEntryOut(
        id=entry.id,
        scan_date=entry.scan_date,
        logged_at=entry.logged_at,
        group=group_text(entry),
        source=_log_source(entry.source),
        close=entry.close,
        ratings=LoggedRatingsOut(**ratings) if ratings else None,
        timing_only=entry.timing_only,
        adjustment=entry.adjustment,
        not_rated=[exclusion_text(reason) for reason in entry.exclusion_reasons],
        signals=list(entry.signals),
        outlook=None if past.outlook is None else _outlook(past.outlook, settings),
        no_outlook=NOT_WRITTEN_TEXT if ratings and past.outlook is None else None,
        outcomes=[_outcome(later) for later in past.outcomes],
    )


def _outcome(later: HorizonOutcome) -> HorizonOutcomeOut:
    outcome = later.outcome
    if outcome is None:
        text = WAITING_TEXT
    elif outcome.state == OutcomeState.UNAVAILABLE:
        text = unavailable_text(outcome.reason)
    else:
        text = None
    return HorizonOutcomeOut(
        horizon=later.horizon,
        decided_on=later.decided_on,
        is_waiting=outcome is None,
        price_return=_return(outcome),
        text=text,
    )
