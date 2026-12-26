"""The outcome of a backtest: statistics by subject, horizon and market regime."""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import date, datetime
from enum import StrEnum

from stock_scanner.backtest.stats import Summary, rank_correlation
from stock_scanner.backtest.subjects import BASELINE, Subject, band_subjects
from stock_scanner.strategies import Strategy


class Regime(StrEnum):
    """Which days count, by the market conditions number of the day."""

    ALL = "all"
    MARKET_HIGH = "market_high"
    MARKET_LOW = "market_low"


class BandMeasure(StrEnum):
    """What rating bands can be ranked by: the name of a field of `Summary`."""

    MEAN_RETURN = "mean_return"
    MEAN_EXCESS_RETURN = "mean_excess_return"


@dataclass(frozen=True)
class BacktestDefinition:
    """The settings that a backtest was made with.

    Attributes:
        horizons: Sessions from the case day to the exit; every subject has figures for them.
        check_horizons: Per strategy the horizons at which its rating is checked. For one that is
            not in `horizons`, only its rating bands and the references have figures.
        band_width: Points per rating band.
        min_cases: Figures based on fewer cases are not to be shown.
        market_threshold: Market conditions from which a day counts as `MARKET_HIGH`.
        benchmark: Ticker of the benchmark.
        weights_version: Version of the weights behind the rating bands; 0 for those of the
            settings files.
    """

    horizons: tuple[int, ...]
    check_horizons: Mapping[Strategy, tuple[int, ...]]
    band_width: int
    min_cases: int
    market_threshold: float
    benchmark: str
    weights_version: int = 0

    @property
    def further_horizons(self) -> list[int]:
        """The horizons that only rating bands and the references have figures for."""
        checked = {horizon for horizons in self.check_horizons.values() for horizon in horizons}
        return sorted(checked - set(self.horizons))


@dataclass(frozen=True)
class Statistic:
    """The figures of one subject for one horizon and regime.

    `enough_cases` is False if there are too few cases to show anything but their number.
    """

    subject: Subject
    horizon: int
    regime: Regime
    summary: Summary
    enough_cases: bool


@dataclass(frozen=True)
class BacktestResult:
    """Everything a backtest computed, from data up to and including `as_of`."""

    as_of: date
    created_at: datetime
    preset: str
    definition: BacktestDefinition
    statistics: list[Statistic]

    def statistic(self, subject: Subject, horizon: int, regime: Regime) -> Statistic | None:
        """Return the figures of one subject; None if the backtest does not have them."""
        return next(iter(self.select([subject], horizon, regime)), None)

    def select(self, subjects: Iterable[Subject], horizon: int, regime: Regime) -> list[Statistic]:
        """Return the figures of some subjects in their order, without unknown ones."""
        found = {
            statistic.subject: statistic
            for statistic in self.statistics
            if (statistic.horizon, statistic.regime) == (horizon, regime)
        }
        return [found[subject] for subject in subjects if subject in found]

    def mean_over_baseline(self, statistic: Statistic) -> float | None:
        """Return by how much a mean return is above that of the baseline.

        The baseline has the same horizon and regime. None if one of the two has too few
        cases.
        """
        baseline = self.statistic(BASELINE, statistic.horizon, statistic.regime)
        if baseline is None or not (baseline.enough_cases and statistic.enough_cases):
            return None
        return statistic.summary.mean_return - baseline.summary.mean_return

    def band_validation(
        self, strategy: Strategy, horizon: int, regime: Regime, measure: BandMeasure
    ) -> float | None:
        """Return whether higher rating bands did better by a measure, from -1 to 1.

        It is the rank correlation of the bands that have enough cases; None if they are
        fewer than three, or if the backtest was stored without the measure.
        """
        bands = self.select(band_subjects(strategy, self.definition.band_width), horizon, regime)
        values = [getattr(band.summary, measure) for band in bands if band.enough_cases]
        return rank_correlation([value for value in values if value is not None])
