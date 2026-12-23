"""Statistics of cases: one case is one stock on one day."""

from collections.abc import Sequence
from dataclasses import dataclass, fields

import numpy as np
import pandas as pd

from stock_scanner.numeric import plain_value, without_rounding_errors

_MIN_RANKED_VALUES = 3


@dataclass(frozen=True)
class Cases:
    """Cases of one horizon, sorted by return. Aligned arrays, one entry per case.

    `rows` and `columns` say which date and which stock a case is.
    """

    returns: np.ndarray
    drops: np.ndarray
    benchmark_returns: np.ndarray
    rows: np.ndarray
    columns: np.ndarray

    def where(self, wanted: np.ndarray) -> "Cases":
        """Return the cases for which a boolean array is true."""
        return Cases(*(getattr(self, field.name)[wanted] for field in fields(self)))


@dataclass(frozen=True)
class Summary:
    """The figures of a set of cases; returns, drops and shares are fractions.

    Attributes:
        cases: Number of cases.
        stocks: Number of different stocks among them.
        mean_return: None without a case, like all that follow.
        median_return: The middle return.
        positive_share: Share of the cases with a return above zero.
        mean_drop: Mean of the largest drops inside the windows, zero or negative.
        benchmark_mean_return: Mean return of the benchmark over the same windows. This
            and what follows leave out cases for which the benchmark's return is unknown.
        mean_excess_return: Mean of each return minus the benchmark's over its window.
            None also for the benchmark itself, and in backtests stored before it was
            recorded, like the next.
        beat_benchmark_share: Share of the cases with a higher return than the benchmark.
    """

    cases: int
    stocks: int
    mean_return: float | None
    median_return: float | None
    positive_share: float | None
    mean_drop: float | None
    benchmark_mean_return: float | None
    mean_excess_return: float | None
    beat_benchmark_share: float | None


def summarise(cases: Cases, labels: np.ndarray, count: int) -> list[Summary]:
    """Return the figures of every label.

    Args:
        cases: The cases, sorted by return.
        labels: The label of each case, below `count`; negative for a case that counts
            nowhere.
        count: Number of labels.
    """
    wanted = labels >= 0
    if not wanted.all():
        cases, labels = cases.where(wanted), labels[wanted]
    numbers = np.bincount(labels, minlength=count)

    excess = cases.returns - cases.benchmark_returns
    beat = np.where(np.isfinite(excess), without_rounding_errors(excess) > 0, np.nan)

    def mean(values: np.ndarray) -> np.ndarray:
        known = np.isfinite(values)
        total = np.bincount(labels[known], weights=values[known], minlength=count)
        number = np.bincount(labels[known], minlength=count)
        return np.divide(total, number, out=np.full(count, np.nan), where=number > 0)

    seen = np.zeros((count, cases.columns.max(initial=0) + 1), dtype=bool)
    seen[labels, cases.columns] = True
    columns = {
        "cases": numbers,
        "stocks": seen.sum(axis=1),
        "mean_return": mean(cases.returns),
        "median_return": _medians(cases.returns, labels, numbers),
        "positive_share": mean(without_rounding_errors(cases.returns) > 0),
        "mean_drop": mean(cases.drops),
        "benchmark_mean_return": mean(cases.benchmark_returns),
        "mean_excess_return": mean(excess),
        "beat_benchmark_share": mean(beat),
    }
    return [
        Summary(**{name: plain_value(values[label]) for name, values in columns.items()})
        for label in range(count)
    ]


def rank_correlation(values: Sequence[float]) -> float | None:
    """Return the Spearman rank correlation between the values and their order.

    1 means that every value is higher than the one before, -1 that every one is lower.
    None with fewer than three values, or if all are equal.
    """
    return rank_correlation_between(range(len(values)), values)


def rank_correlation_between(first: Sequence[float], second: Sequence[float]) -> float | None:
    """Return the Spearman rank correlation of pairs of values; equal values share a rank.

    None with fewer than three pairs, or if all values on one side are equal.
    """
    if len(first) < _MIN_RANKED_VALUES or len(set(first)) == 1 or len(set(second)) == 1:
        return None
    return float(pd.Series(first, dtype=float).rank().corr(pd.Series(second, dtype=float).rank()))


def _medians(values: np.ndarray, labels: np.ndarray, numbers: np.ndarray) -> np.ndarray:
    """Return the median per label of values that are sorted."""
    # A stable sort by label keeps the values of each label in order.
    by_label = values[np.argsort(labels, kind="stable")]
    medians = np.full(len(numbers), np.nan)
    used = numbers > 0
    starts = (np.cumsum(numbers) - numbers)[used]
    middle_low = by_label[starts + (numbers[used] - 1) // 2]
    middle_high = by_label[starts + numbers[used] // 2]
    medians[used] = (middle_low + middle_high) / 2
    return medians
