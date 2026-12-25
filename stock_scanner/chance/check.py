"""Whether the chances of gain came true: a check by walking forward through the years.

Before every test year a scorecard is fitted on the cases whose whole window ended before the year
began, and judged on all stock-days of that year whose outcome is known. It is compared with always
stating the share of gains of the same cases that the scorecard was fitted to.
"""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from enum import StrEnum

import numpy as np
import pandas as pd

from stock_scanner.backtest.cases import first_row
from stock_scanner.chance.cases import ChanceCases, training_cases
from stock_scanner.chance.model import Scorecard, stated_chances
from stock_scanner.config import ChanceSettings
from stock_scanner.numeric import without_rounding_errors

SPREAD_PERCENTILES = (5, 50, 95)
# The area under the ROC curve of drawing lots.
_LOTS = 0.5


@dataclass(frozen=True)
class Judgement:
    """How good the chances of some cases were. Chances and shares are fractions.

    Attributes:
        cases: Stock-days.
        stocks: Different stocks among them.
        sessions: Different days among them.
        gain_share: Share of the cases that were gains.
        brier: Mean squared error of the stated chances; lower is better.
        reference_brier: That of always stating the share of gains of the fitted cases.
        auc: How often a case that was a gain had a higher chance than one that was not; 0.5
            is no better than drawing lots. None if there are not both.
        top_share: Share of gains among the cases with the highest chances.
        bottom_share: That among those with the lowest.
        spread: The 5th, 50th and 95th percentile of the stated chances.
        within_day_auc: The mean over the days of the AUC among the stocks of each day: whether
            the chances tell stocks apart, and not only good times from bad ones. None if no day
            has both gains and losses, and in checks made before it was computed.
    """

    cases: int
    stocks: int
    sessions: int
    gain_share: float
    brier: float
    reference_brier: float
    auc: float | None
    top_share: float
    bottom_share: float
    spread: tuple[float, float, float]
    within_day_auc: float | None = None

    @property
    def skill(self) -> float:
        """By which share the error was smaller than that of the reference; negative if larger."""
        return 1 - self.brier / self.reference_brier

    @property
    def is_skilled(self) -> bool:
        """Whether the error was smaller than that of the reference."""
        return bool(without_rounding_errors(self.skill) > 0)

    @property
    def is_separated(self) -> bool:
        """Whether the highest chances came true more often than the lowest."""
        return bool(without_rounding_errors(self.top_share - self.bottom_share) > 0)

    def ranks_within_a_day(self, margin: float = 0.0) -> bool:
        """Return whether stocks of the same day are ranked better than by drawing lots."""
        if self.within_day_auc is None:
            return False
        return bool(without_rounding_errors(self.within_day_auc - _LOTS - margin) > 0)


@dataclass(frozen=True)
class CalibrationBand:
    """The cases whose stated chance was in a band; `lower` and `upper` are in percent."""

    lower: int
    upper: int
    cases: int
    mean_chance: float
    gain_share: float


@dataclass(frozen=True)
class YearCheck:
    """One test year.

    Attributes:
        year: The year.
        training_cases: Number of cases that the scorecard was fitted to.
        reference: Their share of gains.
        judgement: How it did.
    """

    year: int
    training_cases: int
    reference: float
    judgement: Judgement


class Criterion(StrEnum):
    """What a horizon must fulfil to be confirmed."""

    POOLED_SKILL = "pooled_skill"
    YEARLY_SKILL = "yearly_skill"
    YEARLY_SEPARATION = "yearly_separation"
    POOLED_RANKING = "pooled_ranking"
    YEARLY_RANKING = "yearly_ranking"


@dataclass(frozen=True)
class HorizonCheck:
    """The check of one horizon.

    Attributes:
        horizon: Sessions to the end.
        years: The test years, the oldest first.
        pooled: All of them together; None without any.
        bands: The calibration of all of them together, without empty bands.
        failed: The criteria that are not fulfilled.
        separate_periods: Windows that fit into the tested sessions without overlapping.
    """

    horizon: int
    years: tuple[YearCheck, ...]
    pooled: Judgement | None
    bands: tuple[CalibrationBand, ...]
    failed: tuple[Criterion, ...]
    separate_periods: float

    @property
    def confirmed(self) -> bool:
        """Whether the horizon passed the check."""
        return not self.failed

    @property
    def skilled_years(self) -> int:
        """Number of years with a smaller error than the reference."""
        return sum(entry.judgement.is_skilled for entry in self.years)

    @property
    def separated_years(self) -> int:
        """Number of years in which the highest chances came true more often than the lowest."""
        return sum(entry.judgement.is_separated for entry in self.years)

    @property
    def ranked_years(self) -> int:
        """Number of years in which stocks of a day were ranked better than by drawing lots."""
        return sum(entry.judgement.ranks_within_a_day() for entry in self.years)


def check_horizon(
    cases: ChanceCases,
    horizon: int,
    step: int,
    dates: pd.DatetimeIndex,
    fit: Callable[[ChanceCases], Scorecard],
    settings: ChanceSettings,
) -> HorizonCheck:
    """Fit before every year with enough cases before it, and judge on that year.

    Args:
        cases: All cases of the horizon with a known outcome.
        horizon: Their horizon.
        step: How the cases to fit on are thinned, see `training_cases`.
        dates: The dates that the rows of the cases are positions in.
        fit: Fits a scorecard to cases.
        settings: The settings of the chance of gain.
    """
    years, stated, references = [], [], []
    tested = np.zeros(len(cases.rows), dtype=bool)
    year_of_case = dates.year.to_numpy()[cases.rows]
    for year in np.unique(year_of_case).tolist():
        start = first_row(dates, date(year, 1, 1))
        if not has_enough_sessions(cases, horizon, start, settings):
            continue
        training = training_cases(cases, horizon, step, start)
        scorecard = fit(training)
        in_year = year_of_case == year
        test = cases.where(in_year)
        chances = stated_chances(scorecard, test.values)
        reference = np.full(len(chances), scorecard.base)
        judgement = judge(chances, reference, test, settings.check.tail_share)
        years.append(YearCheck(year, len(training.rows), scorecard.base, judgement))
        tested |= in_year
        # In the order of the cases: they are sorted by date.
        stated.append(chances)
        references.append(reference)
    if not years:
        return HorizonCheck(horizon, (), None, (), tuple(Criterion), 0.0)
    judged = cases.where(tested)
    chances = np.concatenate(stated)
    pooled = judge(chances, np.concatenate(references), judged, settings.check.tail_share)
    return HorizonCheck(
        horizon=horizon,
        years=tuple(years),
        pooled=pooled,
        bands=calibration_bands(chances, judged.gained, settings.check.band_width),
        failed=failed_criteria(pooled, [entry.judgement for entry in years], settings),
        separate_periods=pooled.sessions / horizon,
    )


def has_enough_sessions(
    cases: ChanceCases, horizon: int, before_row: int, settings: ChanceSettings
) -> bool:
    """Return whether enough sessions have cases whose windows end before a date."""
    known = cases.rows[cases.rows + horizon < before_row]
    return len(np.unique(known)) >= settings.min_training_sessions


def judge(
    chances: np.ndarray, reference: np.ndarray, cases: ChanceCases, tail_share: float
) -> Judgement:
    """Compare stated chances with what happened.

    Args:
        chances: The stated chance of each case, a fraction.
        reference: What the reference states for each.
        cases: The cases; at least one.
        tail_share: Share of the cases that count as the highest and as the lowest chances.
    """
    gained = cases.gained
    lowest, highest = np.quantile(chances, [tail_share, 1 - tail_share])
    return Judgement(
        cases=len(chances),
        stocks=len(np.unique(cases.columns)),
        sessions=len(np.unique(cases.rows)),
        gain_share=float(gained.mean()),
        brier=float(np.mean((chances - gained) ** 2)),
        reference_brier=float(np.mean((reference - gained) ** 2)),
        auc=area_under_curve(chances, gained),
        # Equal chances are never torn apart, so a tail can hold more than its share.
        top_share=float(gained[chances >= highest].mean()),
        bottom_share=float(gained[chances <= lowest].mean()),
        spread=tuple(np.percentile(chances, SPREAD_PERCENTILES).tolist()),
        within_day_auc=mean_within_day_auc(chances, gained, cases.rows),
    )


def area_under_curve(chances: np.ndarray, gained: np.ndarray) -> float | None:
    """Return the area under the ROC curve; None without both gains and losses.

    That is the share of all pairs of a gain and a loss in which the gain had the higher chance.
    A pair with equal chances counts half.
    """
    gains = int(gained.sum())
    losses = len(gained) - gains
    if not gains or not losses:
        return None
    _, group, sizes = np.unique(chances, return_inverse=True, return_counts=True)
    mean_rank = np.cumsum(sizes) - (sizes - 1) / 2
    ranks = float(mean_rank[group][gained].sum())
    return (ranks - gains * (gains + 1) / 2) / (gains * losses)


def mean_within_day_auc(chances: np.ndarray, gained: np.ndarray, days: np.ndarray) -> float | None:
    """Return the mean of the area under the ROC curve among the cases of each day.

    Every day counts the same. A day without both gains and losses has none and is left out.

    Args:
        chances: The stated chance of each case.
        gained: Whether each case was a gain.
        days: The day of each case.
    """
    order = np.argsort(days, kind="stable")
    borders = np.flatnonzero(np.diff(days[order])) + 1
    areas = [
        area
        for cases in np.split(order, borders)
        if (area := area_under_curve(chances[cases], gained[cases])) is not None
    ]
    return float(np.mean(areas)) if areas else None


def calibration_bands(
    chances: np.ndarray, gained: np.ndarray, width: int
) -> tuple[CalibrationBand, ...]:
    """Return per band of the stated chance what came true, the lowest band first.

    A chance on the border of two bands is in the upper one. Bands without a case are left out.
    """
    numbers = np.floor(without_rounding_errors(100 * chances / width)).astype(int)
    numbers = np.minimum(numbers, 100 // width - 1)
    return tuple(
        CalibrationBand(
            lower=number * width,
            upper=(number + 1) * width,
            cases=int(chosen.sum()),
            mean_chance=float(chances[chosen].mean()),
            gain_share=float(gained[chosen].mean()),
        )
        for number in np.unique(numbers).tolist()
        for chosen in [numbers == number]
    )


def failed_criteria(
    pooled: Judgement, years: list[Judgement], settings: ChanceSettings
) -> tuple[Criterion, ...]:
    """Return which criteria of the rule for "confirmed" are not fulfilled.

    Args:
        pooled: The judgement of all test years together.
        years: That of each test year; at least one.
        settings: Holds the share of the years and the margin that are needed.
    """
    needed = settings.check.min_good_years
    margin = settings.check.min_within_day_auc_margin
    ranked = [year.ranks_within_a_day() for year in years]
    fulfilled = {
        Criterion.POOLED_SKILL: pooled.is_skilled,
        Criterion.YEARLY_SKILL: np.mean([year.is_skilled for year in years]) >= needed,
        Criterion.YEARLY_SEPARATION: np.mean([year.is_separated for year in years]) >= needed,
        Criterion.POOLED_RANKING: pooled.ranks_within_a_day(margin),
        Criterion.YEARLY_RANKING: np.mean(ranked) >= needed,
    }
    return tuple(criterion for criterion, fulfils in fulfilled.items() if not fulfils)
