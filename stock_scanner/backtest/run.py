"""Runs the backtest on an analysis of the universe. Stores nothing."""

from dataclasses import replace
from datetime import UTC, datetime

import numpy as np

from stock_scanner.analysis import UniverseAnalysis
from stock_scanner.backtest.cases import case_source, subject_statistics
from stock_scanner.backtest.result import BacktestResult, Statistic
from stock_scanner.backtest.subjects import (
    BENCHMARK,
    Partition,
    band_partition,
    baseline_partition,
    group_partition,
    sign_partitions,
    signal_subjects,
    warning_subjects,
)
from stock_scanner.config import Settings


def run_backtest(analysis: UniverseAnalysis, settings: Settings) -> BacktestResult:
    """Compute the statistics of every subject as of the date of an analysis.

    Bars after that date are ignored, so a window that ends later is no case.

    Args:
        analysis: The analysis of a preset.
        settings: Application settings, the same as those of the analysis.
    """
    source = case_source(analysis, settings)
    definition = source.definition
    bands = {
        strategy: band_partition(strategy, signs, definition.band_width)
        for strategy, signs in analysis.signs.items()
    }
    baseline = baseline_partition(analysis.signals.eligible)
    every_subject = [
        baseline,
        *sign_partitions(signal_subjects(), analysis.signals.active),
        *sign_partitions(warning_subjects(), analysis.signals.warnings),
        group_partition(analysis.groups),
        *bands.values(),
    ]
    days = source.regimes(source.dates)
    benchmark_dates = source.benchmark.index
    benchmark_days = source.regimes(benchmark_dates)
    benchmark_labels = np.zeros((len(benchmark_dates), 1), dtype=np.int8)
    benchmark_partition = Partition([BENCHMARK], benchmark_labels)

    statistics: list[Statistic] = []
    for horizon in (*definition.horizons, *definition.further_horizons):
        if horizon in definition.horizons:
            partitions = every_subject
        else:
            # Only the ratings that are checked at this horizon are reported on there.
            checked = [
                bands[name] for name, own in definition.check_horizons.items() if horizon in own
            ]
            partitions = [baseline, *checked]
        itself = source.benchmark_cases(horizon)
        statistics += map(
            _without_comparison,
            subject_statistics(itself, [benchmark_partition], benchmark_days, horizon, definition),
        )
        cases = source.stock_cases(horizon)
        statistics += subject_statistics(cases, partitions, days, horizon, definition)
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
