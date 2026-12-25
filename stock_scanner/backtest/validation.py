"""Whether past results support a rating: did higher rating bands do better?"""

from dataclasses import dataclass
from enum import StrEnum

from stock_scanner.backtest.result import BacktestResult, BandMeasure, Regime
from stock_scanner.numeric import without_rounding_errors
from stock_scanner.strategies import Strategy


class Verdict(StrEnum):
    """What the rank correlation of the rating bands with one measure says."""

    BETTER = "better"
    WORSE = "worse"
    UNCLEAR = "unclear"
    UNKNOWN = "unknown"


class CheckOutcome(StrEnum):
    """What all measures together say about a rating."""

    CONFIRMED = "confirmed"
    NOT_CONFIRMED = "not_confirmed"
    UNKNOWN = "unknown"


@dataclass(frozen=True)
class Validation:
    """The rank correlation of the bands with one measure, and what it means."""

    measure: BandMeasure
    correlation: float | None
    verdict: Verdict


@dataclass(frozen=True)
class RatingCheck:
    """Whether the backtest confirms one rating, for one horizon and regime.

    It does only if higher bands did better by every measure in `validations`.
    """

    strategy: Strategy
    horizon: int
    regime: Regime
    outcome: CheckOutcome
    validations: list[Validation]


def correlation_verdict(correlation: float | None, threshold: float) -> Verdict:
    """Return what a rank correlation means.

    Args:
        correlation: The result of `BacktestResult.band_validation`.
        threshold: The size from which a correlation counts as a relation.
    """
    if correlation is None:
        return Verdict.UNKNOWN
    exact = without_rounding_errors(correlation)
    if exact >= threshold:
        return Verdict.BETTER
    return Verdict.WORSE if exact <= -threshold else Verdict.UNCLEAR


def check_rating(
    result: BacktestResult,
    strategy: Strategy,
    horizon: int,
    regime: Regime,
    threshold: float,
) -> RatingCheck:
    """Return whether a backtest confirms a rating; see `correlation_verdict`."""
    validations = []
    for measure in BandMeasure:
        correlation = result.band_validation(strategy, horizon, regime, measure)
        verdict = correlation_verdict(correlation, threshold)
        validations.append(Validation(measure, correlation, verdict))
    verdicts = {validation.verdict for validation in validations}
    if Verdict.UNKNOWN in verdicts:
        outcome = CheckOutcome.UNKNOWN
    elif verdicts == {Verdict.BETTER}:
        outcome = CheckOutcome.CONFIRMED
    else:
        outcome = CheckOutcome.NOT_CONFIRMED
    return RatingCheck(strategy, horizon, regime, outcome, validations)


def rating_checks(result: BacktestResult, threshold: float) -> list[RatingCheck]:
    """Return the checks of every strategy at its own horizons and for every regime.

    A strategy is judged only at the horizons that it is meant for (`check_horizons`); the first
    one is its main check.
    """
    return [
        check_rating(result, strategy, horizon, regime, threshold)
        for strategy, horizons in result.definition.check_horizons.items()
        for horizon in horizons
        for regime in Regime
    ]
