from datetime import date

import pandas as pd
import pytest

from stock_scanner.config import Settings
from stock_scanner.eligibility import failed_filters, is_eligible
from stock_scanner.prices.adjust import adjusted_bars
from tests.helpers import bars_from_closes


def check(settings: Settings, close: float, volume: float, sessions: int) -> list[str]:
    """Return the filters that a stock with constant values fails on its last day."""
    raw = bars_from_closes([close] * sessions).assign(volume=volume)
    bars = adjusted_bars(raw)
    filters = settings.universe.filters
    failed = failed_filters(bars, filters, bars.index[-1])
    assert is_eligible(bars, filters).iloc[-1] == (not failed)
    return failed


@pytest.mark.parametrize(
    ("close", "volume", "sessions", "failed"),
    [
        (10.0, 3_000_000, 250, []),
        (10.0, 3_000_000, 249, ["history"]),
        (5.0, 9_000_000, 250, ["price"]),
        (5.01, 9_000_000, 250, []),
        (10.0, 2_000_000, 250, ["traded_value"]),
        (10.0, 2_000_001, 250, []),
        (1.0, float("nan"), 1, ["price", "traded_value", "history"]),
    ],
)
def test_each_filter_and_its_boundary(
    settings: Settings, close: float, volume: float, sessions: int, failed: list[str]
) -> None:
    assert check(settings, close, volume, sessions) == failed


def test_traded_value_is_a_mean_over_20_sessions(settings: Settings) -> None:
    # One day trades 20 x 21 million: enough for a 20-session mean of 21 million.
    raw = bars_from_closes([10.0] * 300).assign(volume=0.0)
    raw.iloc[260, raw.columns.get_loc("volume")] = 42_000_000
    eligible = is_eligible(adjusted_bars(raw), settings.universe.filters)
    assert list(eligible.to_numpy().nonzero()[0]) == list(range(260, 280))


def test_price_filter_uses_the_close_before_dividend_adjustment(settings: Settings) -> None:
    raw = bars_from_closes([6.0] * 250).assign(volume=9_000_000, adj_close=4.0)
    assert is_eligible(adjusted_bars(raw), settings.universe.filters).iloc[-1]


def test_a_day_without_a_bar_is_an_error(settings: Settings) -> None:
    bars = adjusted_bars(bars_from_closes([10.0]))
    with pytest.raises(KeyError):
        failed_filters(bars, settings.universe.filters, date(1999, 1, 4))
    assert isinstance(bars.index, pd.DatetimeIndex)
