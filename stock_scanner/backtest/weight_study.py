"""Tests whether other group weights hold up on years that they were not fitted to.

The weights come from the fixed procedures of `weight_fit`, applied to cases that end
before the split date. They are judged only on cases from that date on. The study reports;
it stores nothing and changes no setting.
"""

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, date, datetime
from enum import StrEnum

import numpy as np
import pandas as pd

from stock_scanner.analysis import UniverseAnalysis
from stock_scanner.backtest.cases import CaseSource, case_source, subject_statistics
from stock_scanner.backtest.result import BacktestDefinition, BacktestResult, Regime, Statistic
from stock_scanner.backtest.stats import Cases, summarise
from stock_scanner.backtest.subjects import (
    NO_SUBJECT,
    band_partition,
    band_subjects,
    baseline_partition,
)
from stock_scanner.backtest.validation import CheckOutcome, RatingCheck, check_rating
from stock_scanner.backtest.weight_fit import (
    Fit,
    cross_products,
    evidence_fit,
    regression_fit,
    unconstrained_coefficients,
)
from stock_scanner.config import Settings
from stock_scanner.numeric import without_rounding_errors
from stock_scanner.rating import TimingVariant, rating_parts, timing_rating


class StudyError(Exception):
    """The history is too short for the study."""


class Candidate(StrEnum):
    """Where the weights of a rating come from."""

    REFERENCE = "reference"
    REGRESSION = "regression"
    EVIDENCE = "evidence"


FITTED = (Candidate.REGRESSION, Candidate.EVIDENCE)


@dataclass(frozen=True)
class Weighting:
    """The weights of the parts of one rating.

    Attributes:
        candidate: Where they come from.
        variant: The rating.
        weights: Per part; they add up to one. None if the procedure found no part that
            deserves a weight, so there is nothing to test.
        values: Per part the figure that the procedure derived the weight from, see `Fit`;
            None for the reference.
    """

    candidate: Candidate
    variant: TimingVariant
    weights: Mapping[str, float] | None
    values: Mapping[str, float | None] | None = None


@dataclass(frozen=True)
class Spread:
    """How much better high ratings did than low ones, by mean return over the benchmark.

    Only bands with enough cases count; None if there are fewer than two.

    Attributes:
        upper_over_lower: All cases in the upper half of the bands against all in the lower
            half. The middle one of an odd number of bands is in neither.
        top_over_bottom: The highest band against the lowest.
    """

    upper_over_lower: float | None
    top_over_bottom: float | None


@dataclass(frozen=True)
class Judgement:
    """How a rating with some weights did on some cases.

    Attributes:
        candidate: Where the weights come from.
        variant: The rating.
        result: The baseline and the bands of the rating, made from these cases only.
        spread: At the default horizon, over all days.
    """

    candidate: Candidate
    variant: TimingVariant
    result: BacktestResult
    spread: Spread

    def check(self, horizon: int, regime: Regime, threshold: float) -> RatingCheck:
        """Return whether higher bands did better; see `check_rating`."""
        return check_rating(self.result, self.variant, horizon, regime, threshold)


@dataclass(frozen=True)
class StudyYear:
    """The judgements on the cases of one calendar year, at the default horizon, all days.

    `before_split` says that the year starts before the split date: the fitted weights
    have seen it, or part of it.
    """

    year: int
    before_split: bool
    judgements: list[Judgement]


class Criterion(StrEnum):
    """What fitted weights must fulfil on the test period."""

    CHECK = "check"
    SPREAD = "spread"
    LONG_HORIZON = "long_horizon"


class StudyOutcome(StrEnum):
    """What the test period says about fitted weights."""

    PASSES = "passes"
    FAILS = "fails"
    NOTHING_TO_TEST = "nothing_to_test"


@dataclass(frozen=True)
class StudyVerdict:
    """The outcome for one candidate and rating, and the criteria that it failed."""

    candidate: Candidate
    variant: TimingVariant
    outcome: StudyOutcome
    failed: tuple[Criterion, ...] = ()


@dataclass(frozen=True)
class WalkForward:
    """The same procedures, fitted again before every year and judged on that year.

    Attributes:
        weightings: By year, those fitted on cases that end before it.
        judgements: On the cases of all these years together, at the default horizon, all
            days. A year without weights is left out for that candidate. Empty without years.
    """

    weightings: Mapping[int, list[Weighting]]
    judgements: list[Judgement]


@dataclass(frozen=True)
class WeightStudy:
    """Everything the study found, from data up to and including `as_of`.

    Attributes:
        as_of: Date of the analysis.
        preset: Name of the preset.
        definition: The settings of the statistics.
        split_date: The first day of the test period.
        horizon: The horizon that the weights are fitted at and mainly judged at.
        long_horizon: The horizon at which the result must hold too.
        threshold: The rank correlation from which higher bands did better.
        fitting_cases: Number of cases in the fitting period, at `horizon`.
        test_cases: Number of cases in the test period, at `horizon`.
        weightings: The reference and the fitted weights, for both ratings.
        unconstrained: Per rating the coefficients of a regression that may be negative.
            For information only.
        reference_before: The reference on the fitting period.
        judgements: Every weighting with weights on the test period.
        verdicts: For every fitted weighting.
        years: The full calendar years, the oldest first.
        walk_forward: The robustness check of the procedures.
    """

    as_of: date
    preset: str
    definition: BacktestDefinition
    split_date: date
    horizon: int
    long_horizon: int
    threshold: float
    fitting_cases: int
    test_cases: int
    weightings: list[Weighting]
    unconstrained: Mapping[TimingVariant, Mapping[str, float]]
    reference_before: list[Judgement]
    judgements: list[Judgement]
    verdicts: list[StudyVerdict]
    years: list[StudyYear]
    walk_forward: WalkForward

    def judgement(self, candidate: Candidate, variant: TimingVariant) -> Judgement:
        """Return the judgement of a weighting on the test period; it must have weights."""
        return next(
            judgement
            for judgement in self.judgements
            if (judgement.candidate, judgement.variant) == (candidate, variant)
        )


def run_weight_study(analysis: UniverseAnalysis, settings: Settings) -> WeightStudy:
    """Fit weights on the past before the split date and judge them on the time after it.

    Args:
        analysis: The analysis of a preset.
        settings: Application settings, the same as those of the analysis.

    Raises:
        StudyError: If one of the two periods has too few cases.
    """
    config = settings.backtest
    study = config.weight_study
    source = case_source(analysis, settings)
    judge = _Judge(analysis, source, config.default_horizon)
    split = _first_row(source.dates, study.split_date)

    fitting, test = {}, {}
    for horizon in config.horizons:
        cases = source.stock_cases(horizon)
        fitting[horizon], test[horizon] = split_cases(cases, source.exits(cases, horizon), split)
    counts = [len(period[config.default_horizon].rows) for period in (fitting, test)]
    for count, when in zip(counts, ("ending before", "from"), strict=True):
        if count < config.min_cases:
            raise StudyError(
                f"only {count} cases {when} {study.split_date}, at least {config.min_cases} needed"
            )

    current = settings.rating.group_weights.model_dump()
    references = [
        _reference(variant, list(parts), current) for variant, parts in judge.parts.items()
    ]
    weightings = references + judge.fit(fitting[config.default_horizon])
    days = source.regimes(source.dates)
    every_case = source.stock_cases(config.default_horizon)
    judgements = [
        judge.judge(weighting, judge.rating(weighting), test, days)
        for weighting in weightings
        if weighting.weights is not None
    ]
    return WeightStudy(
        as_of=analysis.as_of,
        preset=analysis.preset,
        definition=source.definition,
        split_date=study.split_date,
        horizon=config.default_horizon,
        long_horizon=study.long_horizon,
        threshold=config.validation_threshold,
        fitting_cases=counts[0],
        test_cases=counts[1],
        weightings=weightings,
        unconstrained=judge.unconstrained(fitting[config.default_horizon]),
        reference_before=[
            judge.judge(weighting, judge.rating(weighting), fitting, days)
            for weighting in references
        ],
        judgements=judgements,
        verdicts=[
            study_verdict(
                weighting,
                judgements,
                config.default_horizon,
                study.long_horizon,
                config.validation_threshold,
            )
            for weighting in weightings
            if weighting.candidate in FITTED
        ],
        years=_years(judge, weightings, every_case, split),
        walk_forward=_walk_forward(
            judge,
            references,
            every_case,
            source.exits(every_case, config.default_horizon),
            source.dates.year[0] + study.walk_forward_first_year - 1,
        ),
    )


def split_cases(cases: Cases, exits: np.ndarray, row: int) -> tuple[Cases, Cases]:
    """Return the cases of the fitting period and those of the test period.

    A case whose day is before the split and whose window ends after it belongs to neither.

    Args:
        cases: The cases.
        exits: The row of the date on which the window of each case ends.
        row: The row of the first date of the test period.
    """
    return ended_before(row, cases, exits), cases.where(cases.rows >= row)


def ended_before(row: int, cases: Cases, exits: np.ndarray) -> Cases:
    """Return the cases whose day and whole window lie before a date.

    Args:
        row: The row of the first date that is too late.
        cases: The cases.
        exits: The row of the date on which the window of each case ends.
    """
    return cases.where(exits < row)


def band_spread(cases: Cases, labels: np.ndarray, bands: list[Statistic]) -> Spread:
    """Return how much better the cases in high bands did than those in low ones.

    Args:
        cases: The cases that the statistics were made from.
        labels: The position in `bands` of each case, or `NO_SUBJECT`.
        bands: The statistics of all bands, the lowest first.
    """
    enough = [position for position, band in enumerate(bands) if band.enough_cases]
    half = len(enough) // 2
    if not half:
        return Spread(None, None)
    # The additional last place is the one that the label `NO_SUBJECT`, -1, points to.
    halves = np.full(len(bands) + 1, NO_SUBJECT)
    halves[enough[:half]] = 0
    halves[enough[-half:]] = 1
    lower, upper = summarise(cases, halves[labels], 2)
    bottom, top = (bands[enough[end]].summary for end in (0, -1))
    return Spread(
        upper_over_lower=_difference(upper.mean_excess_return, lower.mean_excess_return),
        top_over_bottom=_difference(top.mean_excess_return, bottom.mean_excess_return),
    )


def study_verdict(
    weighting: Weighting,
    judgements: list[Judgement],
    horizon: int,
    long_horizon: int,
    threshold: float,
) -> StudyVerdict:
    """Return whether fitted weights pass on the test period, over all days.

    They pass if, at `horizon`, the check of the rating is confirmed and the upper half of
    the bands did better than the lower half, and if, at `long_horizon`, the check is
    confirmed or both rank correlations are higher than those of the reference.

    Args:
        weighting: The fitted weights.
        judgements: On the test period, of these weights and of the reference.
        horizon: The main horizon, that of the spread.
        long_horizon: The horizon at which the result must hold too.
        threshold: The rank correlation from which higher bands did better.
    """
    candidate, variant = weighting.candidate, weighting.variant
    if weighting.weights is None:
        return StudyVerdict(candidate, variant, StudyOutcome.NOTHING_TO_TEST)
    of_rating = {
        judgement.candidate: judgement for judgement in judgements if judgement.variant == variant
    }
    judgement, reference = of_rating[candidate], of_rating[Candidate.REFERENCE]
    later, usual = (
        judged.check(long_horizon, Regime.ALL, threshold) for judged in (judgement, reference)
    )
    fulfilled = {
        Criterion.CHECK: judgement.check(horizon, Regime.ALL, threshold).outcome
        == CheckOutcome.CONFIRMED,
        Criterion.SPREAD: _is_positive(judgement.spread.upper_over_lower),
        Criterion.LONG_HORIZON: later.outcome == CheckOutcome.CONFIRMED
        or all(
            _is_positive(_difference(own.correlation, other.correlation))
            for own, other in zip(later.validations, usual.validations, strict=True)
        ),
    }
    failed = tuple(criterion for criterion, fulfils in fulfilled.items() if not fulfils)
    outcome = StudyOutcome.FAILS if failed else StudyOutcome.PASSES
    return StudyVerdict(candidate, variant, outcome, failed)


class _Judge:
    """Fits weights to cases of one analysis, and judges ratings on them."""

    def __init__(self, analysis: UniverseAnalysis, source: CaseSource, horizon: int) -> None:
        self.parts = rating_parts(analysis.groups)
        self.eligible = analysis.signals.eligible
        self._analysis = analysis
        self._definition = source.definition
        self._horizon = horizon
        self._baseline = baseline_partition(self.eligible)
        self._created_at = datetime.now(UTC)

    def fit(self, cases: Cases) -> list[Weighting]:
        """Apply every procedure to both ratings. Only these cases are looked at."""
        weightings = []
        for variant in self.parts:
            names, scores, excess = self._observations(variant, cases)
            fits: dict[Candidate, Fit] = {
                Candidate.REGRESSION: regression_fit(cross_products(names, scores, excess)),
                Candidate.EVIDENCE: evidence_fit(names, scores, excess),
            }
            weightings += [
                Weighting(candidate, variant, fit.weights, fit.values)
                for candidate, fit in fits.items()
            ]
        return weightings

    def unconstrained(self, cases: Cases) -> dict[TimingVariant, dict[str, float]]:
        """Return the regression coefficients of both ratings if they may be negative."""
        return {
            variant: unconstrained_coefficients(cross_products(*self._observations(variant, cases)))
            for variant in self.parts
        }

    def _observations(
        self, variant: TimingVariant, cases: Cases
    ) -> tuple[list[str], np.ndarray, np.ndarray]:
        """Return the names of the parts, their scores and the returns over the benchmark."""
        parts = self.parts[variant]
        scores = [part.to_numpy()[cases.rows, cases.columns] for part in parts.values()]
        return list(parts), np.column_stack(scores), cases.returns - cases.benchmark_returns

    def rating(self, weighting: Weighting, rows: np.ndarray | None = None) -> pd.DataFrame:
        """Return the timing rating with some weights, computed by the app's own function.

        Args:
            weighting: The weights; not None.
            rows: Boolean, one per date: the dates to return; all if omitted.
        """
        assert weighting.weights is not None
        chosen = np.ones(len(self.eligible), dtype=bool) if rows is None else rows
        parts = {name: part[chosen] for name, part in self.parts[weighting.variant].items()}
        return timing_rating(parts, self.eligible[chosen], weighting.weights)

    def judge(
        self,
        weighting: Weighting,
        rating: pd.DataFrame,
        cases_by_horizon: Mapping[int, Cases],
        days: Mapping[Regime, np.ndarray],
    ) -> Judgement:
        """Return the figures of the bands of a rating on some cases.

        Args:
            weighting: Says what the rating is.
            rating: The rating, on all dates of the analysis.
            cases_by_horizon: The cases; must contain the default horizon.
            days: Per regime which dates belong to it; must contain all days.
        """
        variant = weighting.variant
        partition = band_partition(variant, rating, self._definition.band_width)
        result = BacktestResult(
            as_of=self._analysis.as_of,
            created_at=self._created_at,
            preset=self._analysis.preset,
            definition=self._definition,
            statistics=[
                statistic
                for horizon, cases in cases_by_horizon.items()
                for statistic in subject_statistics(
                    cases, [self._baseline, partition], days, horizon, self._definition
                )
            ],
        )
        cases = cases_by_horizon[self._horizon]
        bands = result.select(
            band_subjects(variant, self._definition.band_width), self._horizon, Regime.ALL
        )
        labels = partition.labels[cases.rows, cases.columns]
        return Judgement(weighting.candidate, variant, result, band_spread(cases, labels, bands))

    def judge_all_days(self, weighting: Weighting, rating: pd.DataFrame, cases: Cases) -> Judgement:
        """Judge at the default horizon only, without market regimes."""
        every_day = {Regime.ALL: np.ones(len(rating), dtype=bool)}
        return self.judge(weighting, rating, {self._horizon: cases}, every_day)


def _reference(
    variant: TimingVariant, names: list[str], configured: Mapping[str, float]
) -> Weighting:
    """Return the configured weights of a rating, scaled to add up to one."""
    total = sum(configured[name] for name in names)
    weights = {name: configured[name] / total for name in names}
    return Weighting(Candidate.REFERENCE, variant, weights)


def _years(judge: _Judge, weightings: list[Weighting], cases: Cases, split: int) -> list[StudyYear]:
    """Judge all weights on every calendar year after that of the first case."""
    years = judge.eligible.index.year.to_numpy()
    year_of_case = years[cases.rows]
    full_years = np.unique(year_of_case)
    full_years = full_years[full_years > year_of_case.min()]
    ratings = [
        (weighting, judge.rating(weighting))
        for weighting in weightings
        if weighting.weights is not None
    ]
    result = []
    for year in full_years.tolist():
        chosen = cases.where(year_of_case == year)
        judgements = [
            judge.judge_all_days(weighting, rating, chosen) for weighting, rating in ratings
        ]
        starts_before_split = bool(np.searchsorted(years, year) < split)
        result.append(StudyYear(year, starts_before_split, judgements))
    return result


def _walk_forward(
    judge: _Judge, references: list[Weighting], cases: Cases, exits: np.ndarray, first_year: int
) -> WalkForward:
    """Fit before each year and judge on it, from `first_year` to the last one with cases."""
    dates = judge.eligible.index
    years = dates.year.to_numpy()
    year_of_case = years[cases.rows]
    tested = cases.where(year_of_case >= first_year)
    if not len(tested.rows):
        return WalkForward({}, [])
    weightings, ratings = {}, []
    for year in range(first_year, int(year_of_case.max()) + 1):
        known = ended_before(_first_row(dates, date(year, 1, 1)), cases, exits)
        weightings[year] = judge.fit(known)
        ratings += [
            (weighting, judge.rating(weighting, years == year))
            for weighting in [*references, *weightings[year]]
            if weighting.weights is not None
        ]
    judgements = []
    for variant in judge.parts:
        for candidate in Candidate:
            of_candidate = [
                (weighting, rating)
                for weighting, rating in ratings
                if (weighting.candidate, weighting.variant) == (candidate, variant)
            ]
            if of_candidate:
                pooled = pd.concat([rating for _, rating in of_candidate]).reindex(dates)
                judgements.append(judge.judge_all_days(of_candidate[0][0], pooled, tested))
    return WalkForward(weightings, judgements)


def _first_row(dates: pd.DatetimeIndex, day: date) -> int:
    """Return the position of the first date on or after a day."""
    return int(dates.searchsorted(pd.Timestamp(day)))


def _difference(value: float | None, other: float | None) -> float | None:
    return None if value is None or other is None else value - other


def _is_positive(value: float | None) -> bool:
    return value is not None and bool(without_rounding_errors(value) > 0)
