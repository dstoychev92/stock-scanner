import pandas as pd
import pytest

from stock_scanner.prices.adjust import ADJUSTED_COLUMNS, adjusted_bars
from tests.helpers import make_bars


def test_prices_before_a_dividend_are_scaled_by_the_same_factor() -> None:
    # A dividend of 10 on a close of 100: earlier prices are multiplied by 0.9.
    raw = make_bars(
        {"2024-06-12": 100.0, "2024-06-13": 90.0},
        adj_close={"2024-06-12": 90.0},
        dividend={"2024-06-13": 10.0},
        volume={"2024-06-13": 2000.0},
    )
    bars = adjusted_bars(raw)
    assert list(bars.columns) == ADJUSTED_COLUMNS
    # Raw bar: open 99, high 102, low 98, close 100.
    assert bars.iloc[0].to_list() == pytest.approx([89.1, 91.8, 88.2, 90.0, 1000.0, 100.0])
    assert bars.iloc[1].to_list() == [89.0, 92.0, 88.0, 90.0, 2000.0, 90.0]
    pd.testing.assert_series_equal(bars["close"], raw["adj_close"], check_names=False)
    pd.testing.assert_series_equal(bars["volume"], raw["volume"])
    pd.testing.assert_series_equal(bars["raw_close"], raw["close"], check_names=False)
