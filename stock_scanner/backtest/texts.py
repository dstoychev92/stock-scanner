"""What the parts of a backtest are called, and what every display of it must say."""

from stock_scanner.backtest.result import BacktestDefinition, BandMeasure, Regime
from stock_scanner.backtest.subjects import Subject, SubjectKind, band_limits, groups_of
from stock_scanner.rating import MAX_RATING
from stock_scanner.signals.definitions import GROUP_NAMES, SIGNALS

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


def subject_name(subject: Subject, definition: BacktestDefinition) -> str:
    """Return what a subject is called on the screens."""
    match subject.kind:
        case SubjectKind.BASELINE:
            return "Baseline (all rated stocks)"
        case SubjectKind.BENCHMARK:
            return f"{definition.benchmark} itself"
        case SubjectKind.SIGNAL:
            return SIGNALS[subject.key].name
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


def measure_name(measure: BandMeasure, definition: BacktestDefinition) -> str:
    """Return how a measure that ranks rating bands is called on the screens."""
    return {
        BandMeasure.MEAN_RETURN: "mean return",
        BandMeasure.MEAN_EXCESS_RETURN: f"return over {definition.benchmark} in the same days",
    }[measure]


def too_few_cases_text(definition: BacktestDefinition) -> str:
    """Return what is shown in place of figures that are based on too few cases."""
    return f"fewer than {definition.min_cases} cases"
