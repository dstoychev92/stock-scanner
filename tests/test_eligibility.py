from datetime import date

import pandas as pd
import pytest

from stock_scanner.config import Settings
from stock_scanner.eligibility import failed_filters, filter_results, is_eligible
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


@pytest.mark.parametrize(
    ("ratio", "price_before", "price_after"), [(10.0, 40.0, 4.0), (0.1, 4.0, 40.0)]
)
def test_price_filter_on_both_sides_of_a_split(
    settings: Settings, ratio: float, price_before: float, price_after: float
) -> None:
    # In the cache the price is the same all the time: the one after the split.
    raw = bars_from_closes([price_after] * 300).assign(volume=9_000_000.0)
    raw.iloc[280, raw.columns.get_loc("split_ratio")] = ratio
    bars = adjusted_bars(raw)
    assert bars["raw_close"].iloc[[279, 280]].to_list() == [price_before, price_after]
    results = filter_results(bars, settings.universe.filters)
    assert (results["price"].iloc[:280] == (price_before > 5)).all()
    assert (results["price"].iloc[280:] == (price_after > 5)).all()
    assert results["traded_value"].iloc[19:].all()


def downloaded_on(raw: pd.DataFrame, end: int) -> pd.DataFrame:
    """Return the first `end` bars as Yahoo sent them then: without the later splits."""
    past = raw.iloc[:end].copy()
    for ratio in raw["split_ratio"].iloc[end:]:
        if ratio:
            past[["open", "high", "low", "close", "adj_close"]] *= ratio
            past["volume"] /= ratio
    return past


def test_no_look_ahead_through_later_splits(settings: Settings) -> None:
    # Traded at about 40, at 4 after a 10-for-1 split, at 40 after a 1-for-10 reverse split.
    closes = [40.0 + day % 3 for day in range(400)]
    raw = bars_from_closes(closes).assign(volume=9_000_000.0)
    raw.iloc[300, raw.columns.get_loc("split_ratio")] = 10.0
    raw.iloc[350, raw.columns.get_loc("split_ratio")] = 0.1
    filters = settings.universe.filters
    full = is_eligible(adjusted_bars(raw), filters)
    assert list(full.to_numpy().nonzero()[0]) == [*range(249, 300), *range(350, 400)]
    for end in range(1, 401):
        past = is_eligible(adjusted_bars(downloaded_on(raw, end)), filters)
        assert past.to_list() == full.iloc[:end].to_list()
