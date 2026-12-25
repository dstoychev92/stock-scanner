"""The figures on a set of scored forecasts. Pure functions.

Here figures from few cases are shown with their number and `enough_cases` is false: they are
too few to judge by. The backtest has a flag of the same name with a stricter meaning: there,
such figures must not be shown at all.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from statistics import fmean

from stock_scanner.backtest.stats import rank_correlation_between
from stock_scanner.config import TrackRecordSettings
from stock_scanner.explain.schema import MIN_PROBABILITY
from stock_scanner.numeric import without_rounding_errors
from stock_scanner.track_record.cases import ScoredForecast

_HIGHEST = 100


@dataclass(frozen=True)
class CalibrationBand:
    """The forecasts whose stated probability is in a band; shares are fractions.

    Attributes:
        lower: Lower end in percent, included.
        upper: Upper end in percent; included only in the last band.
        cases: Number of forecasts.
        true_share: Share of them that came true; None without a case.
        enough_cases: Whether they are enough to judge by.
    """

    lower: int
    upper: int
    cases: int
    true_share: float | None
    enough_cases: bool


@dataclass(frozen=True)
class ForecastFigures:
    """How good some forecasts were; shares and probabilities are fractions.

    Attributes:
        cases: Number of forecasts with a known outcome.
        true_share: Share of them whose direction was right; None without a case, like the
            two that follow.
        mean_probability: The mean of their stated probabilities. Close to `true_share` if
            they were neither too sure nor too careful.
        brier_score: Mean squared difference between the stated probability and 1 or 0, for
            came true or not. 0 is perfect; always saying 50% gives 0.25.
        bands: The same by stated probability, every band from the lowest that can be stated.
        enough_cases: Whether the cases are enough to judge by.
    """

    cases: int
    true_share: float | None
    mean_probability: float | None
    brier_score: float | None
    bands: tuple[CalibrationBand, ...]
    enough_cases: bool


@dataclass(frozen=True)
class AdjustmentGroup:
    """What followed news adjustments of one sign; the share is a fraction.

    Attributes:
        sign: -1, 0 or 1.
        cases: Number of cases.
        mean_return_percent: Their mean return; None without a case, like the next.
        gain_share: Share of them with a return above zero.
        enough_cases: Whether they are enough to judge by.
    """

    sign: int
    cases: int
    mean_return_percent: float | None
    gain_share: float | None
    enough_cases: bool


@dataclass(frozen=True)
class RatingCorrelation:
    """Whether higher ratings were followed by higher returns, before and after the news.

    Rank correlations from -1 to 1; None with fewer than three cases or without differences.

    Attributes:
        rating: The strategy, or the id of a retired rating.
        cases: Number of cases; the same ones for both correlations.
        base: The return with the rating without the news adjustment.
        final: The return with the rating after it.
        enough_cases: Whether the cases are enough to judge by.
    """

    rating: str
    cases: int
    base: float | None
    final: float | None
    enough_cases: bool


@dataclass(frozen=True)
class AdjustedCase:
    """One news adjustment with a known return; the ratings are (base, final) by strategy."""

    points: int
    return_percent: float
    ratings: dict[str, tuple[float, float]]


def forecast_figures(
    forecasts: Sequence[ScoredForecast],
    settings: TrackRecordSettings,
    *,
    lowest: int = MIN_PROBABILITY,
    band_width: int | None = None,
) -> ForecastFigures:
    """Return the figures of some scored forecasts.

    Args:
        forecasts: The forecasts.
        settings: The number of cases that are enough, and the width of a band.
        lowest: The lowest probability that can be stated: where the first band begins.
        band_width: Points per band, if they are others than those of the settings.
    """
    width = settings.band_width if band_width is None else band_width
    bands = []
    for lower in range(lowest, _HIGHEST, width):
        upper = lower + width
        inside = [
            forecast.came_true
            for forecast in forecasts
            if lower <= forecast.probability_percent
            and (forecast.probability_percent < upper or upper == _HIGHEST)
        ]
        bands.append(
            CalibrationBand(
                lower, upper, len(inside), _mean(inside), len(inside) >= settings.min_cases
            )
        )
    stated = [forecast.probability_percent / 100 for forecast in forecasts]
    came_true = [forecast.came_true for forecast in forecasts]
    return ForecastFigures(
        cases=len(forecasts),
        true_share=_mean(came_true),
        mean_probability=_mean(stated),
        brier_score=_mean(
            [(share - true) ** 2 for share, true in zip(stated, came_true, strict=True)]
        ),
        bands=tuple(bands),
        enough_cases=len(forecasts) >= settings.min_cases,
    )


def adjustment_groups(
    cases: Sequence[AdjustedCase], settings: TrackRecordSettings
) -> tuple[AdjustmentGroup, ...]:
    """Return what followed adjustments below zero, of zero and above zero."""
    groups = []
    for sign in (-1, 0, 1):
        returns = [
            case.return_percent for case in cases if (case.points > 0) - (case.points < 0) == sign
        ]
        gains = [bool(change > 0) for change in without_rounding_errors(returns)]
        groups.append(
            AdjustmentGroup(
                sign,
                len(returns),
                _mean(returns),
                _mean(gains),
                len(returns) >= settings.min_cases,
            )
        )
    return tuple(groups)


def rating_correlations(
    cases: Sequence[AdjustedCase], ratings: Sequence[str], settings: TrackRecordSettings
) -> tuple[RatingCorrelation, ...]:
    """Return for every rating how well it ranked the returns, with and without news.

    Only the cases that have the rating count for it.
    """
    correlations = []
    for name in ratings:
        own = [case for case in cases if name in case.ratings]
        returns = [case.return_percent for case in own]
        correlations.append(
            RatingCorrelation(
                name,
                len(own),
                rank_correlation_between([case.ratings[name][0] for case in own], returns),
                rank_correlation_between([case.ratings[name][1] for case in own], returns),
                len(own) >= settings.min_cases,
            )
        )
    return tuple(correlations)


def _mean(values: Sequence[float]) -> float | None:
    return fmean(values) if values else None
