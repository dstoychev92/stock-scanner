"""Universe filters: on which days a stock is tradable enough to be rated."""

from datetime import date

import numpy as np
import pandas as pd

from stock_scanner.config import UniverseFilterSettings
from stock_scanner.indicators import simple_moving_average

# The filters by name, and how a stock that fails one is described to the user.
FILTER_TEXTS = {
    "price": "Price too low",
    "traded_value": "Too little money traded per day",
    "history": "Price history too short",
}
FILTER_NAMES = list(FILTER_TEXTS)


def filter_results(bars: pd.DataFrame, filters: UniverseFilterSettings) -> pd.DataFrame:
    """Return for every day of one ticker which filters it passes.

    Args:
        bars: Adjusted bars; the filters use the price and the value really traded.
        filters: The thresholds.

    Returns:
        A boolean frame with the columns `FILTER_NAMES`.
    """
    average = simple_moving_average(bars["traded_value"], filters.traded_value_sessions)
    return pd.DataFrame(
        {
            "price": bars["raw_close"] > filters.min_price,
            "traded_value": average > filters.min_traded_value,
            "history": np.arange(1, len(bars) + 1) >= filters.min_history_sessions,
        },
        index=bars.index,
    )[FILTER_NAMES]


def is_eligible(bars: pd.DataFrame, filters: UniverseFilterSettings) -> pd.Series:
    """Return for every day of one ticker whether it passes all filters."""
    return filter_results(bars, filters).all(axis=1)


def failed_filters(bars: pd.DataFrame, filters: UniverseFilterSettings, day: date) -> list[str]:
    """Return the names of the filters a ticker fails on one day; empty if it is eligible.

    Raises:
        KeyError: If the ticker has no bar on that day.
    """
    results = filter_results(bars, filters).loc[pd.Timestamp(day)]
    return [name for name in FILTER_NAMES if not results[name]]
