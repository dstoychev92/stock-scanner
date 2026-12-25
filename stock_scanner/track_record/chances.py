"""How good the logged chances of gain were. Pure functions; reads and stores nothing.

This is the forward test of the model: unlike its check on later years, it uses only chances that
were logged before anybody knew the outcome.
"""

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import date
from statistics import fmean, median

from stock_scanner.config import Settings
from stock_scanner.history.entry import LogEntry
from stock_scanner.history.outcomes import Outcome, is_gain
from stock_scanner.market_calendar import MarketCalendar
from stock_scanner.track_record.cases import (
    OutlookCounts,
    ScoredForecast,
    count_outlooks,
    known_returns,
)
from stock_scanner.track_record.figures import ForecastFigures, forecast_figures


@dataclass(frozen=True)
class ChanceHalf:
    """What happened after the higher or the lower chances.

    Attributes:
        cases: Their number.
        gain_share: Share of them with a gain, a fraction; None without a case.
        enough_cases: Whether they are enough to judge by.
    """

    cases: int
    gain_share: float | None
    enough_cases: bool


@dataclass(frozen=True)
class ChanceScore:
    """How good the logged chances of one horizon were.

    Attributes:
        horizon: Sessions to the end.
        counts: How many are logged, scored and waiting.
        chances: The figures of the logged chances. Only bands with a case are listed.
        normal: The figures of the normal chances logged beside them, on the same cases.
        upper: The cases with a chance above the median of all.
        lower: Those with one below it. Chances equal to the median are in neither.
    """

    horizon: int
    counts: OutlookCounts
    chances: ForecastFigures
    normal: ForecastFigures
    upper: ChanceHalf
    lower: ChanceHalf


@dataclass(frozen=True)
class ChanceScoring:
    """The scores of all horizons that the log has outcomes for.

    Attributes:
        counts: How far the scoring of all of them together is.
        horizons: Each of them, the shortest first.
        without_outcome: The horizons of the chance that the log records no outcome for.
        min_cases: The number of cases from which figures are enough to judge by.
    """

    counts: OutlookCounts
    horizons: tuple[ChanceScore, ...]
    without_outcome: tuple[int, ...]
    min_cases: int


def chance_scoring(
    entries: Sequence[LogEntry],
    outcomes: Iterable[Outcome],
    fitted_to: Mapping[int, date],
    settings: Settings,
    calendar: MarketCalendar,
) -> ChanceScoring:
    """Compare the logged chances with what happened.

    Args:
        entries: The entries with a chance of gain, in the order of the log.
        outcomes: The stored outcomes.
        fitted_to: By id the newest date that each model was fitted to.
        settings: Application settings.
        calendar: The sessions of the exchange.
    """
    stored = {(entry.ticker, entry.scan_date, entry.horizon): entry for entry in outcomes}
    returns = known_returns(stored.values())
    counted = counted_chances(entries, fitted_to)
    horizons = [h for h in settings.chance.horizons if h in settings.backtest.horizons]
    stated = {
        (entry.ticker, entry.scan_date, chance.horizon): chance
        for entry in counted
        for chance in entry.chance.horizons
        if chance.horizon in horizons
    }
    together, *counts = count_outlooks(list(stated), stored, horizons, calendar)
    scores = []
    for horizon, count in zip(horizons, counts, strict=True):
        cases = [
            (chance, bool(is_gain(returns[key])))
            for key, chance in stated.items()
            if key[2] == horizon and key in returns
        ]
        chances = [ScoredForecast(chance.chance, gained) for chance, gained in cases]
        normal = [ScoredForecast(chance.base, gained) for chance, gained in cases]
        upper, lower = _halves(chances, settings.track_record.min_cases)
        scores.append(
            ChanceScore(
                horizon,
                count,
                _figures(chances, settings),
                _figures(normal, settings),
                upper,
                lower,
            )
        )
    return ChanceScoring(
        counts=together,
        horizons=tuple(scores),
        without_outcome=tuple(h for h in settings.chance.horizons if h not in horizons),
        min_cases=settings.track_record.min_cases,
    )


def counted_chances(entries: Iterable[LogEntry], fitted_to: Mapping[int, date]) -> list[LogEntry]:
    """Return the entries whose chance counts: of a stock and scan date the one logged first.

    A chance by a model that was fitted to prices after the scan date never counts, because that
    model could have learned the outcome.

    Args:
        entries: Entries in the order of the log.
        fitted_to: By id the newest date that each model was fitted to.
    """
    first: dict[tuple[str, date], LogEntry] = {}
    for entry in entries:
        if entry.chance is not None and fitted_to[entry.chance.model_id] <= entry.scan_date:
            first.setdefault((entry.ticker, entry.scan_date), entry)
    return list(first.values())


def _figures(forecasts: Sequence[ScoredForecast], settings: Settings) -> ForecastFigures:
    figures = forecast_figures(
        forecasts, settings.track_record, lowest=0, band_width=settings.chance.check.band_width
    )
    return replace(figures, bands=tuple(band for band in figures.bands if band.cases))


def _halves(forecasts: Sequence[ScoredForecast], min_cases: int) -> tuple[ChanceHalf, ChanceHalf]:
    """Return what happened above and below the median of the stated chances."""
    if not forecasts:
        return ChanceHalf(0, None, False), ChanceHalf(0, None, False)
    middle = median(forecast.probability_percent for forecast in forecasts)

    def half(gains: list[bool]) -> ChanceHalf:
        return ChanceHalf(len(gains), fmean(gains) if gains else None, len(gains) >= min_cases)

    return (
        half([entry.came_true for entry in forecasts if entry.probability_percent > middle]),
        half([entry.came_true for entry in forecasts if entry.probability_percent < middle]),
    )
