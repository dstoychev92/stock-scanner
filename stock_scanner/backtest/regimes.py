"""Which market regime a day belongs to, by its market conditions number."""

import numpy as np
import pandas as pd

from stock_scanner.backtest.result import Regime
from stock_scanner.numeric import without_rounding_errors


def regime_days(scores: pd.Series, threshold: float) -> dict[Regime, np.ndarray]:
    """Return per regime which days belong to it. A day without a score is only in `ALL`.

    Args:
        scores: The market conditions number of each day.
        threshold: The number from which a day counts as `MARKET_HIGH`.
    """
    known = without_rounding_errors(scores.to_numpy(dtype=float))
    return {
        Regime.ALL: np.ones(len(known), dtype=bool),
        Regime.MARKET_HIGH: known >= threshold,
        Regime.MARKET_LOW: known < threshold,
    }


def regime_of_day(score: float | None, threshold: float) -> Regime | None:
    """Return the regime other than `ALL` of a single day; None if its score is unknown."""
    days = regime_days(pd.Series([score], dtype=float), threshold)
    return next((regime for regime in Regime if regime != Regime.ALL and days[regime][0]), None)
