"""Hand-made bars for the tests of the plans."""

from collections.abc import Sequence

import pandas as pd

Bar = tuple[float, float, float, float]

# Highs and lows that make the average true range 2 and the recent low 99: the short-term stop
# is 99 - 0.25 x 2 = 98.50, exactly the smallest risk (1.5%) below 100. Nothing is a swing.
QUIET: Bar = (100, 101, 99, 100)


def ohlc(bars: Sequence[Bar], start: str = "2020-01-06") -> pd.DataFrame:
    """Build adjusted bars on weekdays from (open, high, low, close)."""
    index = pd.bdate_range(start, periods=len(bars), name="date")
    frame = pd.DataFrame(bars, columns=["open", "high", "low", "close"], index=index, dtype=float)
    return frame.assign(volume=1000.0, raw_close=frame["close"], traded_value=1e9)


def signal_on(bars: pd.DataFrame, *positions: int, ticker: str = "AAA") -> pd.DataFrame:
    """Return an entry signal of one stock on the bars at some positions."""
    frame = pd.DataFrame(False, index=bars.index, columns=[ticker])
    frame.iloc[list(positions), 0] = True
    return frame
