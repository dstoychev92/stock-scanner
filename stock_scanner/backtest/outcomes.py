"""What the price did after every day: forward returns and largest drops.

Entry is at the open of the bar after the day, exit at the close `horizon` bars after
the day. The stock's own bars count, and all prices are fully adjusted.
"""

from collections.abc import Mapping
from dataclasses import dataclass

import numpy as np
import pandas as pd

NO_EXIT = -1


@dataclass(frozen=True)
class Outcomes:
    """Outcomes per day and stock for one horizon, as fractions, dates x tickers.

    Attributes:
        returns: From the entry to the exit; NaN where the window is not complete.
        drops: From the entry to the lowest low of the window; 0 if that is not below the
            entry. NaN where the return is.
        benchmark_returns: The benchmark from its open on the entry date to its close on
            the exit date; NaN also where it has no bar on one of them.
    """

    returns: np.ndarray
    drops: np.ndarray
    benchmark_returns: np.ndarray


def forward_outcomes(bars: pd.DataFrame, benchmark: pd.DataFrame, horizon: int) -> pd.DataFrame:
    """Return the outcomes of one ticker after each of its days.

    Args:
        bars: Adjusted bars of the ticker; a window that ends after the last one is unknown.
        benchmark: Adjusted bars of the benchmark.
        horizon: Bars from the day to the exit.

    Returns:
        A frame on the dates of `bars` with columns named like the fields of `Outcomes`.
    """
    entry = bars["open"].shift(-1)
    leave = bars["close"].shift(-horizon)
    lowest = bars["low"].rolling(horizon).min().shift(-horizon)
    complete = entry.notna() & leave.notna() & lowest.notna()
    same_dates = benchmark.reindex(bars.index)
    benchmark_return = same_dates["close"].shift(-horizon) / same_dates["open"].shift(-1) - 1
    return pd.DataFrame(
        {
            "returns": (leave / entry - 1).where(complete),
            "drops": (lowest / entry - 1).clip(upper=0).where(complete),
            "benchmark_returns": benchmark_return.where(complete),
        }
    )


def universe_outcomes(
    bars_by_ticker: Mapping[str, pd.DataFrame],
    benchmark: pd.DataFrame,
    dates: pd.DatetimeIndex,
    horizon: int,
) -> Outcomes:
    """Return the outcomes of all tickers for one horizon.

    Args:
        bars_by_ticker: Adjusted bars; their order is the order of the columns.
        benchmark: Adjusted bars of the benchmark.
        dates: The rows of the result; must contain every date of the bars.
        horizon: Bars from the day to the exit.
    """
    shape = (len(dates), len(bars_by_ticker))
    outcomes = Outcomes(*(np.full(shape, np.nan) for _ in range(3)))
    for column, bars in enumerate(bars_by_ticker.values()):
        rows = dates.get_indexer(bars.index)
        ticker = forward_outcomes(bars, benchmark, horizon)
        outcomes.returns[rows, column] = ticker["returns"].to_numpy()
        outcomes.drops[rows, column] = ticker["drops"].to_numpy()
        outcomes.benchmark_returns[rows, column] = ticker["benchmark_returns"].to_numpy()
    return outcomes


def exit_rows(
    bars_by_ticker: Mapping[str, pd.DataFrame], dates: pd.DatetimeIndex, horizon: int
) -> np.ndarray:
    """Return on which date the window after each day ends, for the same windows.

    Args:
        bars_by_ticker: As for `universe_outcomes`.
        dates: As for `universe_outcomes`.
        horizon: Bars from the day to the exit.

    Returns:
        Positions in `dates`, dates x tickers; `NO_EXIT` where the window is not complete.
    """
    exits = np.full((len(dates), len(bars_by_ticker)), NO_EXIT, dtype=np.int32)
    for column, bars in enumerate(bars_by_ticker.values()):
        rows = dates.get_indexer(bars.index)
        exits[rows[:-horizon], column] = rows[horizon:]
    return exits
