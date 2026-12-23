"""Adjustment of daily bars for splits and dividends. The only place where it happens.

The cache holds prices adjusted for splits only. This module derives from them the
fully adjusted prices for the signals, and what really traded for the universe filters.
"""

import pandas as pd

ADJUSTED_COLUMNS = ["open", "high", "low", "close", "volume", "raw_close", "traded_value"]


def adjusted_bars(bars: pd.DataFrame) -> pd.DataFrame:
    """Return bars whose prices are adjusted for splits and dividends.

    `raw_close` is not look-ahead although it is computed from later splits. The
    close in the cache is: every later split changes it. Undoing those splits gives
    back the price known on the day, which no later split can change.

    Args:
        bars: Bars as `PriceStore.load_bars` returns them: prices and volume adjusted
            for splits only, with the fully adjusted close in `adj_close`. They must
            reach to the end of the cached history, because a split after the last
            bar given cannot be undone.

    Returns:
        A frame on the same dates with the columns `ADJUSTED_COLUMNS`. `close` is
        `adj_close`, open, high and low are scaled by the same factor and `volume` is
        unchanged. `raw_close` is the close at which the stock traded on that day, for
        the price filter and display only. `traded_value` is the money traded that
        day; a split changes price and volume in opposite ways, so it needs no factor.
    """
    factor = bars["adj_close"] / bars["close"]
    return pd.DataFrame(
        {
            "open": bars["open"] * factor,
            "high": bars["high"] * factor,
            "low": bars["low"] * factor,
            "close": bars["adj_close"],
            "volume": bars["volume"],
            "raw_close": bars["close"] * _later_splits(bars["split_ratio"]),
            "traded_value": bars["close"] * bars["volume"],
        }
    )[ADJUSTED_COLUMNS]


def _later_splits(split_ratio: pd.Series) -> pd.Series:
    """Return per day the product of all splits after it; 0.0 stands for no split."""
    ratios = split_ratio.where(split_ratio > 0, 1.0)
    from_day_on = ratios[::-1].cumprod()[::-1]
    return from_day_on.shift(-1, fill_value=1.0)
