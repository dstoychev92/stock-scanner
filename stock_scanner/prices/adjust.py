"""Adjustment of daily bars for dividends. The only place where it happens."""

import pandas as pd

ADJUSTED_COLUMNS = ["open", "high", "low", "close", "volume", "raw_close"]


def adjusted_bars(bars: pd.DataFrame) -> pd.DataFrame:
    """Return bars whose prices are adjusted for splits and dividends.

    Args:
        bars: Bars as `PriceStore.load_bars` returns them: adjusted for splits
            only, with the fully adjusted close in `adj_close`.

    Returns:
        A frame on the same dates with the columns `ADJUSTED_COLUMNS`. `close` is
        `adj_close`, open, high and low are scaled by the same factor, `volume` is
        unchanged and `raw_close` is the close before the dividend adjustment.
    """
    factor = bars["adj_close"] / bars["close"]
    return pd.DataFrame(
        {
            "open": bars["open"] * factor,
            "high": bars["high"] * factor,
            "low": bars["low"] * factor,
            "close": bars["adj_close"],
            "volume": bars["volume"],
            "raw_close": bars["close"],
        }
    )[ADJUSTED_COLUMNS]
