"""What the parts of a backtest are called, and what every display of it must say."""

from stock_scanner.backtest.result import BacktestDefinition, BandMeasure, Regime
from stock_scanner.backtest.subjects import Subject, SubjectKind, band_limits, groups_of
from stock_scanner.backtest.validation import CheckOutcome, RatingCheck, Validation, Verdict
from stock_scanner.backtest.weight_study import (
    Candidate,
    Criterion,
    StudyOutcome,
    StudyVerdict,
    WeightStudy,
)
from stock_scanner.rating import ENTRY, ENTRY_NAME, MAX_RATING, VARIANTS, TimingVariant
from stock_scanner.signals.definitions import GROUP_NAMES, SIGNALS, SignalGroup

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


# Shown wherever a check stands beside a buy rating.
CHECK_SCOPE_NOTE = (
    "The backtest covers only the timing part of the buy rating. Company quality is not tested: "
    "there are no figures from the past to test it with."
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
        check: The check, for its variant, horizon and regime.
        definition: The definition of the backtest.
    """
    rating = VARIANTS[check.variant].name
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
    rating = VARIANTS[check.variant].name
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


CANDIDATE_NAMES = {
    Candidate.REFERENCE: "Today's weights",
    Candidate.REGRESSION: "Regression",
    Candidate.EVIDENCE: "Evidence",
}


def part_name(part: str) -> str:
    """Return what a part of a timing rating is called on the screens."""
    return ENTRY_NAME if part == ENTRY else GROUP_NAMES[SignalGroup(part)]


def verdict_text(verdict: StudyVerdict, study: WeightStudy) -> str:
    """Return whether fitted weights passed on the test period, and if not, why."""
    name = CANDIDATE_NAMES[verdict.candidate]
    match verdict.outcome:
        case StudyOutcome.NOTHING_TO_TEST:
            return f"{name}: nothing to test, the procedure gives no part a positive weight."
        case StudyOutcome.PASSES:
            return f"{name}: PASSES."
        case StudyOutcome.FAILS:
            reasons = [_failure_text(criterion, verdict, study) for criterion in verdict.failed]
            return f"{name}: does not pass. {' '.join(reasons)}"


def _failure_text(criterion: Criterion, verdict: StudyVerdict, study: WeightStudy) -> str:
    """Return why fitted weights do not fulfil a criterion, as a sentence."""
    if criterion == Criterion.SPREAD:
        return (
            f"Over {study.horizon} sessions, the upper half of the bands did not beat the lower "
            f"half by return over {study.definition.benchmark}."
        )
    horizon = study.horizon if criterion == Criterion.CHECK else study.long_horizon
    judgement = study.judgement(verdict.candidate, verdict.variant)
    text = check_text(judgement.check(horizon, Regime.ALL, study.threshold), study.definition)
    if criterion == Criterion.CHECK:
        return text
    return f"{text} Nor were both correlations known and higher than those of today's weights."


def variant_verdict_text(variant: TimingVariant, study: WeightStudy) -> str:
    """Return which fitted weights of a rating passed, as a sentence."""
    passed = [
        CANDIDATE_NAMES[verdict.candidate]
        for verdict in study.verdicts
        if (verdict.variant, verdict.outcome) == (variant, StudyOutcome.PASSES)
    ]
    result = f"passed by {' and '.join(passed)}" if passed else "no candidate passes"
    return f"{VARIANTS[variant].name}: {result}."


def study_caution(study: WeightStudy) -> str:
    """Return how much a pass is worth."""
    years = study.as_of.year - study.split_date.year + 1
    return (
        f"Passing is evidence from {years} calendar years ({study.split_date} to {study.as_of}), "
        "not proof. The study changes no weights."
    )
