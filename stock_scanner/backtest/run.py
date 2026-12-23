"""Runs the backtest on an analysis of the universe. Stores nothing.

A case of a subject is one stock on one day on which the subject is true and the stock
passes the universe filters. Every such day counts, also consecutive ones.
"""

from collections.abc import Iterator, Mapping
from dataclasses import replace
from datetime import UTC, datetime

import numpy as np
import pandas as pd

from stock_scanner.analysis import UniverseAnalysis
from stock_scanner.backtest.outcomes import Outcomes, universe_outcomes
from stock_scanner.backtest.regimes import regime_days
from stock_scanner.backtest.result import BacktestDefinition, BacktestResult, Regime, Statistic
from stock_scanner.backtest.stats import Cases, summarise
from stock_scanner.backtest.subjects import (
    BENCHMARK,
    Partition,
    band_partition,
    baseline_partition,
    group_partition,
    signal_partitions,
)
from stock_scanner.config import Settings
from stock_scanner.prices.adjust import adjusted_bars

_OUTCOME_PRICES = ["open", "low", "close"]


def run_backtest(analysis: UniverseAnalysis, settings: Settings) -> BacktestResult:
    """Compute the statistics of every subject as of the date of an analysis.

    Bars after that date are ignored, so a window that ends later is no case.

    Args:
        analysis: The analysis of a preset.
        settings: Application settings, the same as those of the analysis.
    """
    config = settings.backtest
    definition = BacktestDefinition(
        horizons=tuple(config.horizons),
        band_width=config.band_width,
        min_cases=config.min_cases,
        market_threshold=config.market_threshold,
        benchmark=settings.universe.benchmark,
    )
    eligible = analysis.signals.eligible
    as_of = pd.Timestamp(analysis.as_of)
    dates = eligible.index[eligible.index <= as_of]
    counted = eligible.to_numpy()[: len(dates)]
    # Adjusted with the whole history, then cut: see `adjusted_bars`.
    benchmark = adjusted_bars(analysis.benchmark_bars).loc[:as_of, _OUTCOME_PRICES]
    bars = {
        ticker: adjusted_bars(analysis.bars[ticker]).loc[:as_of, _OUTCOME_PRICES]
        for ticker in eligible.columns
    }
    partitions = [
        baseline_partition(eligible),
        *signal_partitions(analysis.signals.active),
        group_partition(analysis.groups),
        *(
            band_partition(variant, rating, definition.band_width)
            for variant, rating in analysis.timing.items()
        ),
    ]
    scores = analysis.conditions["score"]
    days = regime_days(scores.reindex(dates), definition.market_threshold)
    benchmark_days = regime_days(scores.reindex(benchmark.index), definition.market_threshold)
    benchmark_partition = Partition([BENCHMARK], np.zeros((len(benchmark), 1), dtype=np.int8))

    statistics: list[Statistic] = []
    for horizon in definition.horizons:
        itself = universe_outcomes(
            {definition.benchmark: benchmark}, benchmark, benchmark.index, horizon
        )
        every_day = np.ones((len(benchmark), 1), dtype=bool)
        statistics += map(
            _without_comparison,
            _statistics(
                _cases(itself, every_day),
                [benchmark_partition],
                benchmark_days,
                horizon,
                definition,
            ),
        )
        outcomes = universe_outcomes(bars, benchmark, dates, horizon)
        statistics += _statistics(_cases(outcomes, counted), partitions, days, horizon, definition)
    return BacktestResult(
        as_of=analysis.as_of,
        created_at=datetime.now(UTC),
        preset=analysis.preset,
        definition=definition,
        statistics=statistics,
    )


def _without_comparison(statistic: Statistic) -> Statistic:
    """Leave out the comparison with the benchmark: with itself it means nothing."""
    summary = replace(statistic.summary, mean_excess_return=None, beat_benchmark_share=None)
    return replace(statistic, summary=summary)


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


def _statistics(
    cases: Cases,
    partitions: list[Partition],
    days: Mapping[Regime, np.ndarray],
    horizon: int,
    definition: BacktestDefinition,
) -> Iterator[Statistic]:
    for regime, included in days.items():
        chosen = cases.where(included[cases.rows])
        for partition in partitions:
            labels = partition.labels[chosen.rows, chosen.columns]
            summaries = summarise(chosen, labels, len(partition.subjects))
            for subject, summary in zip(partition.subjects, summaries, strict=True):
                enough = summary.cases >= definition.min_cases
                yield Statistic(subject, horizon, regime, summary, enough)
