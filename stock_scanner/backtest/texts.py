"""What the parts of a backtest are called, and what every display of it must say."""

from stock_scanner.backtest.result import (
    BacktestDefinition,
    BacktestResult,
    BandMeasure,
    Regime,
)
from stock_scanner.backtest.subjects import (
    BASELINE,
    Subject,
    SubjectKind,
    band_limits,
    groups_of,
)
from stock_scanner.backtest.validation import CheckOutcome, RatingCheck, Validation, Verdict
from stock_scanner.numeric import rounded
from stock_scanner.rating import MAX_RATING
from stock_scanner.signals.definitions import GROUP_NAMES, SIGNALS, WARNINGS
from stock_scanner.strategies import STRATEGIES

SURVIVORSHIP_NOTE = (
    "These statistics use today's index members. Companies that failed or left the index "
    "are missing, which makes past results look better than they were. Results after low ratings "
    "and recovery signals are probably flattered most, because stocks that fell a lot and never "
    "recovered are missing."
)
OVERLAP_NOTE = (
    "Cases on consecutive days of the same stock overlap, so the number of cases overstates "
    "the amount of independent evidence."
)
PAST_NOTE = "These figures describe the past. They are not a forecast."
BACKTEST_NOTES = [SURVIVORSHIP_NOTE, OVERLAP_NOTE, PAST_NOTE]

NO_WARNINGS_TEXT = "This backtest was made before there were warning signs."

_RETURN_DECIMALS = 2


def subject_name(subject: Subject, definition: BacktestDefinition) -> str:
    """Return what a subject is called on the screens."""
    match subject.kind:
        case SubjectKind.BASELINE:
            return "Baseline (all rated stocks)"
        case SubjectKind.BENCHMARK:
            return f"{definition.benchmark} itself"
        case SubjectKind.SIGNAL:
            return SIGNALS[subject.key].name
        case SubjectKind.WARNING:
            return WARNINGS[subject.key].name
        case SubjectKind.GROUPS:
            names = [GROUP_NAMES[group] for group in groups_of(subject.key)]
            return " + ".join(names) or "No active signal"
        case SubjectKind.BAND:
            lower, upper = band_limits(subject.key, definition.band_width)
            return f"{lower} to {'' if upper == MAX_RATING else 'under '}{upper}"


def regime_name(regime: Regime, definition: BacktestDefinition) -> str:
    """Return what a regime is called on the screens."""
    threshold = f"{definition.market_threshold:g}"
    return {
        Regime.ALL: "All days",
        Regime.MARKET_HIGH: f"Days with market conditions at or above {threshold}",
        Regime.MARKET_LOW: f"Days with market conditions below {threshold}",
    }[regime]


def todays_regime_name(regime: Regime, definition: BacktestDefinition) -> str:
    """Return what a regime is called where it is that of today's market."""
    threshold = f"{definition.market_threshold:g}"
    return {
        Regime.ALL: regime_name(Regime.ALL, definition),
        Regime.MARKET_HIGH: f"Markets like today's (at or above {threshold})",
        Regime.MARKET_LOW: f"Markets like today's (below {threshold})",
    }[regime]


def measure_name(measure: BandMeasure, definition: BacktestDefinition) -> str:
    """Return how a measure that ranks rating bands is called on the screens."""
    return {
        BandMeasure.MEAN_RETURN: "mean return",
        BandMeasure.MEAN_EXCESS_RETURN: f"return over {definition.benchmark} in the same days",
    }[measure]


def too_few_cases_text(definition: BacktestDefinition) -> str:
    """Return what is shown in place of figures that are based on too few cases."""
    return f"fewer than {definition.min_cases} cases"


def sign_past_text(result: BacktestResult, subject: Subject, horizon: int) -> str | None:
    """Return what followed a signal or a warning sign in the past, as a sentence.

    It says what happened and does not judge: a warning sign may well have been followed by better
    returns than usual.

    Args:
        result: The backtest.
        subject: The signal or warning sign.
        horizon: Sessions from the day of the sign to the exit.

    Returns:
        The sentence; None if the backtest has no figures for the sign, as one that was stored
        before the sign existed.
    """
    own = result.statistic(subject, horizon, Regime.ALL)
    usual = result.statistic(BASELINE, horizon, Regime.ALL)
    if own is None or usual is None:
        return None
    if not (own.enough_cases and usual.enough_cases):
        return _too_few_signs_text(result.definition)
    verb, move = _movement(own.summary.mean_return)
    usual_verb, usual_move = _movement(usual.summary.mean_return)
    after = f"In the past, stocks {verb}{move} on average in the {horizon} sessions after this sign"
    if verb == usual_verb and move:
        return f"{after}, against{usual_move} for all stocks."
    return f"{after}, while all stocks {usual_verb}{usual_move}."


def sign_past_line(result: BacktestResult, subject: Subject, horizon: int) -> str | None:
    """Return what followed a sign in one short line, with the largest drop on the way.

    It says the same as `sign_past_text` and is for places where many signs stand together.

    Returns:
        The line; None if the backtest has no figures for the sign.
    """
    own = result.statistic(subject, horizon, Regime.ALL)
    usual = result.statistic(BASELINE, horizon, Regime.ALL)
    if own is None or usual is None:
        return None
    if not (own.enough_cases and usual.enough_cases):
        return _too_few_signs_text(result.definition)
    returns, drops = (
        [rounded(100 * value, _RETURN_DECIMALS) for value in values]
        for values in (
            (own.summary.mean_return, usual.summary.mean_return),
            (own.summary.mean_drop, usual.summary.mean_drop),
        )
    )
    after, usual_after = (f"{value:+.{_RETURN_DECIMALS}f}%" for value in returns)
    drop, usual_drop = (f"{abs(value):.{_RETURN_DECIMALS}f}%" for value in drops)
    return (
        f"In the past, on average over the {horizon} sessions after this sign: {after} (all stocks "
        f"{usual_after}), largest drop {drop} (all stocks {usual_drop}), {own.summary.cases:,} "
        "cases."
    )


def _too_few_signs_text(definition: BacktestDefinition) -> str:
    return (
        f"In the past there were {too_few_cases_text(definition)} of this sign, too few to say "
        "what followed it."
    )


def _movement(mean_return: float) -> tuple[str, str]:
    """Return the verb for a mean return, and its size with a space before it, if it has one."""
    percent = rounded(100 * mean_return, _RETURN_DECIMALS)
    if percent == 0:
        return "did not move", ""
    return "rose" if percent > 0 else "fell", f" {abs(percent):.{_RETURN_DECIMALS}f}%"


# Shown wherever a check stands beside a rating.
CHECK_SCOPE_NOTE = (
    "The backtest covers only the signs in a rating. Where company quality is part of it, that "
    "part is not tested: there are no figures from the past to test it with."
)

CHECK_TEXTS = {
    CheckOutcome.CONFIRMED: "Confirmed by the backtest",
    CheckOutcome.NOT_CONFIRMED: "Not confirmed by the backtest",
    CheckOutcome.UNKNOWN: "Too few results to check",
}


def validation_text(
    validation: Validation, check: RatingCheck, definition: BacktestDefinition
) -> str:
    """Return what one measure says about a rating, as a sentence.

    Args:
        validation: One of the validations of the check.
        check: The check, for its strategy, horizon and regime.
        definition: The definition of the backtest.
    """
    rating = f"the {STRATEGIES[check.strategy].name} rating"
    measure = measure_name(validation.measure, definition)
    result = {
        Verdict.BETTER: f"higher bands of {rating} did better by {measure}",
        Verdict.WORSE: f"higher bands of {rating} did worse by {measure}",
        Verdict.UNCLEAR: f"the bands of {rating} had no clear relation to the {measure}",
        Verdict.UNKNOWN: f"there are not enough bands of {rating} to tell by {measure}",
    }[validation.verdict]
    return f"{_window_text(check, definition)}, {result}."


def check_text(check: RatingCheck, definition: BacktestDefinition) -> str:
    """Return what all measures together say about a rating, as a sentence."""
    rating = f"the {STRATEGIES[check.strategy].name} rating"
    window = _window_text(check, definition)
    if check.outcome == CheckOutcome.UNKNOWN:
        return f"{window}, there are not enough bands of {rating} to tell if higher ones do better."

    def measures(*, better: bool) -> list[str]:
        return [
            measure_name(validation.measure, definition)
            for validation in check.validations
            if (validation.verdict == Verdict.BETTER) == better
        ]

    good, bad = measures(better=True), measures(better=False)
    if not bad:
        result = f"did better by {' and by '.join(good)}"
    elif good:
        result = f"did better by {' and by '.join(good)}, but not by {' or by '.join(bad)}"
    else:
        result = f"did not do better, neither by {' nor by '.join(bad)}"
    return f"{window}, higher bands of {rating} {result}."


def _window_text(check: RatingCheck, definition: BacktestDefinition) -> str:
    """Return the horizon of a check, and its days unless all count."""
    window = f"Over {check.horizon} sessions"
    if check.regime == Regime.ALL:
        return window
    days = regime_name(check.regime, definition)
    return f"{window} after {days[0].lower()}{days[1:]}"
