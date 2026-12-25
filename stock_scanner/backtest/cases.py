"""The cases of an analysis and their statistics, shared by everything that judges the past.

A case is one stock on one day on which it passes the universe filters, with a complete
window before the as-of date. Every such day counts, also consecutive ones.
"""

from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from datetime import date

import numpy as np
import pandas as pd

from stock_scanner.analysis import UniverseAnalysis
from stock_scanner.backtest.outcomes import Outcomes, exit_rows, universe_outcomes
from stock_scanner.backtest.regimes import regime_days
from stock_scanner.backtest.result import BacktestDefinition, Regime, Statistic
from stock_scanner.backtest.stats import Cases, summarise
from stock_scanner.backtest.subjects import Partition
from stock_scanner.config import Settings
from stock_scanner.prices.adjust import adjusted_bars

_OUTCOME_PRICES = ["open", "low", "close"]


@dataclass(frozen=True)
class CaseSource:
    """What the cases of an analysis are made from. Bars after its date are cut off.

    Attributes:
        definition: The settings that the statistics are made with.
        dates: The dates of the analysis up to the as-of date; the rows of all cases.
        counted: Boolean, dates x tickers: the stock passes the universe filters.
        bars: Adjusted bars per ticker, in the order of the columns of `counted`.
        benchmark: Adjusted bars of the benchmark.
        conditions: The market conditions number by date.
    """

    definition: BacktestDefinition
    dates: pd.DatetimeIndex
    counted: np.ndarray
    bars: Mapping[str, pd.DataFrame]
    benchmark: pd.DataFrame
    conditions: pd.Series

    def regimes(self, dates: pd.DatetimeIndex) -> dict[Regime, np.ndarray]:
        """Return per regime which of some dates belong to it."""
        return regime_days(self.conditions.reindex(dates), self.definition.market_threshold)

    def stock_cases(self, horizon: int) -> Cases:
        """Return the cases of all stocks for one horizon."""
        outcomes = universe_outcomes(self.bars, self.benchmark, self.dates, horizon)
        return _cases(outcomes, self.counted)

    def benchmark_cases(self, horizon: int) -> Cases:
        """Return every day of the benchmark as a case; the rows are its own dates."""
        itself = {self.definition.benchmark: self.benchmark}
        outcomes = universe_outcomes(itself, self.benchmark, self.benchmark.index, horizon)
        return _cases(outcomes, np.ones((len(self.benchmark), 1), dtype=bool))

    def exits(self, cases: Cases, horizon: int) -> np.ndarray:
        """Return the row of the date on which the window of each stock case ends."""
        return exit_rows(self.bars, self.dates, horizon)[cases.rows, cases.columns]


def case_source(analysis: UniverseAnalysis, settings: Settings) -> CaseSource:
    """Return the source of the cases as of the date of an analysis.

    Args:
        analysis: The analysis of a preset.
        settings: Application settings, the same as those of the analysis.
    """
    config = settings.backtest
    eligible = analysis.signals.eligible
    as_of = pd.Timestamp(analysis.as_of)
    dates = eligible.index[eligible.index <= as_of]
    # Adjusted with the whole history, then cut: see `adjusted_bars`.
    return CaseSource(
        definition=BacktestDefinition(
            horizons=tuple(config.horizons),
            band_width=config.band_width,
            min_cases=config.min_cases,
            market_threshold=config.market_threshold,
            benchmark=settings.universe.benchmark,
        ),
        dates=dates,
        counted=eligible.to_numpy()[: len(dates)],
        bars={
            ticker: adjusted_bars(analysis.bars[ticker]).loc[:as_of, _OUTCOME_PRICES]
            for ticker in eligible.columns
        },
        benchmark=adjusted_bars(analysis.benchmark_bars).loc[:as_of, _OUTCOME_PRICES],
        conditions=analysis.conditions["score"],
    )


def first_row(dates: pd.DatetimeIndex, day: date) -> int:
    """Return the position of the first date on or after a day."""
    return int(dates.searchsorted(pd.Timestamp(day)))


def subject_statistics(
    cases: Cases,
    partitions: list[Partition],
    days: Mapping[Regime, np.ndarray],
    horizon: int,
    definition: BacktestDefinition,
) -> Iterator[Statistic]:
    """Yield the figures of every subject of some partitions, per regime.

    Args:
        cases: The cases that count, sorted by return.
        partitions: The subjects, with labels for the rows and columns of the cases.
        days: Per regime which rows belong to it.
        horizon: The horizon of the cases.
        definition: Says how many cases are enough.
    """
    for regime, included in days.items():
        chosen = cases.where(included[cases.rows])
        for partition in partitions:
            labels = partition.labels[chosen.rows, chosen.columns]
            summaries = summarise(chosen, labels, len(partition.subjects))
            for subject, summary in zip(partition.subjects, summaries, strict=True):
                enough = summary.cases >= definition.min_cases
                yield Statistic(subject, horizon, regime, summary, enough)


def _cases(outcomes: Outcomes, counted: np.ndarray) -> Cases:
    """Return the stock-days that count and have a complete window."""
    rows, columns = np.nonzero(counted & np.isfinite(outcomes.returns))
    returns = outcomes.returns[rows, columns]
    order = np.argsort(returns, kind="stable")
    rows, columns = rows[order], columns[order]
    return Cases(
        returns=returns[order],
        drops=outcomes.drops[rows, columns],
        benchmark_returns=outcomes.benchmark_returns[rows, columns],
        rows=rows,
        columns=columns,
    )
