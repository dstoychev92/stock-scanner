"""Puts the track record together from the log and the outcomes. Reads and stores nothing."""

from collections.abc import Iterable, Sequence
from dataclasses import dataclass

from stock_scanner.config import Settings
from stock_scanner.history.entry import LogEntry
from stock_scanner.history.outcomes import Outcome
from stock_scanner.market_calendar import MarketCalendar
from stock_scanner.strategies import RETIRED_RATINGS, Strategy
from stock_scanner.track_record.cases import (
    OutcomeKey,
    OutlookCounts,
    base_rate_forecast,
    base_rate_outlooks,
    count_outlooks,
    known_returns,
    late_outlooks,
    model_forecast,
    model_of,
    model_outlooks,
    outlook_horizon,
    scored,
)
from stock_scanner.track_record.figures import (
    AdjustedCase,
    AdjustmentGroup,
    ForecastFigures,
    RatingCorrelation,
    adjustment_groups,
    forecast_figures,
    rating_correlations,
)


@dataclass(frozen=True)
class OutlookComparison:
    """The outlooks of a model and the base rate alone on the same cases.

    Attributes:
        horizon: Sessions of the outlooks; None for all horizons together.
        model: The figures of the outlooks.
        base_rate: Those of the base rates beside them. It has fewer cases if some outlooks
            had no base rate.
    """

    horizon: int | None
    model: ForecastFigures
    base_rate: ForecastFigures


@dataclass(frozen=True)
class ModelRecord:
    """The record of one model, or of all together: then `provider` and `model` are None.

    `comparisons` and `counts` have all horizons together first, then each. The counts say how
    many outlooks are logged, scored and waiting, and how many do not count because they are
    late.
    """

    provider: str | None
    model: str | None
    counts: tuple[OutlookCounts, ...]
    comparisons: tuple[OutlookComparison, ...]


@dataclass(frozen=True)
class HorizonFigures:
    """The figures of the base rate alone for one horizon; None for all together."""

    horizon: int | None
    figures: ForecastFigures


@dataclass(frozen=True)
class AdjustmentRecord:
    """What the news adjustments of all models were worth.

    Attributes:
        horizon: Sessions over which the returns are measured.
        counts: How many adjustments are logged, scored and waiting for that horizon.
        groups: The returns after adjustments below zero, of zero and above zero.
        correlations: Per strategy, and per retired rating that is logged, whether the
            adjusted rating did better.
    """

    horizon: int
    counts: OutlookCounts
    groups: tuple[AdjustmentGroup, ...]
    correlations: tuple[RatingCorrelation, ...]


@dataclass(frozen=True)
class TrackRecord:
    """How good the outlooks were.

    Attributes:
        all_models: The record of all AI models together. Samples and outlooks that were
            logged late never count.
        models: The record of each model, by provider and id.
        base_rate_alone: The base rates of every logged explanation, samples included,
            because code computed them. All horizons together first, then each.
        adjustment: The record of the news adjustments.
        base_rate_counts: How many base rates are logged, scored and waiting: all horizons
            together first, then each.
        min_cases: The number of cases from which figures are enough to judge by.
    """

    all_models: ModelRecord
    models: tuple[ModelRecord, ...]
    base_rate_alone: tuple[HorizonFigures, ...]
    adjustment: AdjustmentRecord
    base_rate_counts: tuple[OutlookCounts, ...]
    min_cases: int

    @property
    def outlook_counts(self) -> tuple[OutlookCounts, ...]:
        """The counts of all AI models together."""
        return self.all_models.counts


def track_record(
    entries: Sequence[LogEntry],
    outcomes: Iterable[Outcome],
    settings: Settings,
    calendar: MarketCalendar,
) -> TrackRecord:
    """Compute the track record of one track.

    Args:
        entries: The entries with an explanation, in the order of the log.
        outcomes: The stored outcomes.
        settings: Application settings.
        calendar: The sessions of the exchange.
    """
    stored = {(entry.ticker, entry.scan_date, entry.horizon): entry for entry in outcomes}
    returns = known_returns(stored.values())
    rules = settings.track_record
    outlooks, rated = model_outlooks(entries, rules, calendar), base_rate_outlooks(entries)
    late = late_outlooks(entries, rules, calendar)
    horizons = settings.backtest.horizons
    rates = {
        _key(entry, rate.horizon): rate for entry in rated for rate in entry.explanation.base_rates
    }

    def record_of(name: tuple[str, str] | None) -> ModelRecord:
        own, own_late = (
            [entry for entry in group if name in (None, model_of(entry))]
            for group in (outlooks, late)
        )
        counts = count_outlooks(
            [_key(entry, outlook_horizon(entry)) for entry in own],
            stored,
            horizons,
            calendar,
            [outlook_horizon(entry) for entry in own_late],
        )
        provider, model = name or (None, None)
        return ModelRecord(provider, model, tuple(counts), _comparisons(own, returns, settings))

    return TrackRecord(
        all_models=record_of(None),
        models=tuple(record_of(name) for name in sorted({model_of(entry) for entry in outlooks})),
        base_rate_alone=tuple(
            HorizonFigures(
                horizon,
                forecast_figures(
                    [
                        scored(base_rate_forecast(rate), returns[key])
                        for key, rate in rates.items()
                        if key in returns and horizon in (None, rate.horizon)
                    ],
                    settings.track_record,
                ),
            )
            for horizon in (None, *horizons)
        ),
        adjustment=adjustment_record(outlooks, stored.values(), settings, calendar),
        base_rate_counts=tuple(count_outlooks(list(rates), stored, horizons, calendar)),
        min_cases=settings.track_record.min_cases,
    )


def _key(entry: LogEntry, horizon: int) -> OutcomeKey:
    return entry.ticker, entry.scan_date, horizon


def _comparisons(
    outlooks: Sequence[LogEntry], returns: dict[OutcomeKey, float], settings: Settings
) -> tuple[OutlookComparison, ...]:
    comparisons = []
    for horizon in (None, *settings.backtest.horizons):
        cases = [
            (entry, returns[key])
            for entry in outlooks
            if horizon in (None, outlook_horizon(entry))
            and (key := _key(entry, outlook_horizon(entry))) in returns
        ]
        rates = [(entry.explanation.content.outlook.base_rate, change) for entry, change in cases]
        comparisons.append(
            OutlookComparison(
                horizon,
                forecast_figures(
                    [scored(model_forecast(entry), change) for entry, change in cases],
                    settings.track_record,
                ),
                forecast_figures(
                    [scored(base_rate_forecast(rate), change) for rate, change in rates if rate],
                    settings.track_record,
                ),
            )
        )
    return tuple(comparisons)


def adjustment_record(
    outlooks: Sequence[LogEntry],
    outcomes: Iterable[Outcome],
    settings: Settings,
    calendar: MarketCalendar,
) -> AdjustmentRecord:
    """Return what the news adjustments of some outlooks were worth.

    Args:
        outlooks: The outlooks that count (`model_outlooks`).
        outcomes: The outcomes that may be used.
        settings: Application settings.
        calendar: The sessions of the exchange.
    """
    stored = {(entry.ticker, entry.scan_date, entry.horizon): entry for entry in outcomes}
    returns = known_returns(stored.values())
    horizon = settings.backtest.default_horizon
    _, counts = count_outlooks(
        [_key(entry, horizon) for entry in outlooks], stored, [horizon], calendar
    )
    cases = [
        AdjustedCase(
            entry.adjustment,
            returns[key],
            {name: (rating.base, rating.final) for name, rating in entry.ratings.items()},
        )
        for entry in outlooks
        if (key := _key(entry, horizon)) in returns
    ]
    # A retired rating is judged as long as the log has entries with it.
    retired = [name for name in RETIRED_RATINGS if any(name in entry.ratings for entry in outlooks)]
    return AdjustmentRecord(
        horizon,
        counts,
        adjustment_groups(cases, settings.track_record),
        rating_correlations(cases, [*map(str, Strategy), *retired], settings.track_record),
    )
