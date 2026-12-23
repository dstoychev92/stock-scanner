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
    assert bars.iloc[0].to_list() == pytest.approx([89.1, 91.8, 88.2, 90.0, 1000.0, 100.0, 1e5])
    assert bars.iloc[1].to_list() == [89.0, 92.0, 88.0, 90.0, 2000.0, 90.0, 180_000.0]
    pd.testing.assert_series_equal(bars["close"], raw["adj_close"], check_names=False)
    pd.testing.assert_series_equal(bars["volume"], raw["volume"])
    pd.testing.assert_series_equal(bars["raw_close"], raw["close"], check_names=False)


def test_raw_close_is_the_price_traded_before_later_splits() -> None:
    # The stock traded at 40, 44 | 10-for-1 split: 4.4, 4 | 1-for-5 reverse split: 20, 21.
    # Yahoo shows all of it in today's shares: 10-for-1 then 1-for-5 is 2-for-1 in total.
    traded = [40.0, 44.0, 4.4, 4.0, 20.0, 21.0]
    raw = make_bars(
        dict(
            zip(
                [f"2024-06-{day}" for day in (10, 11, 12, 13, 14, 17)],
                [20.0, 22.0, 22.0, 20.0, 20.0, 21.0],
                strict=True,
            )
        ),
        split_ratio={"2024-06-12": 10.0, "2024-06-14": 0.2},
    )
    bars = adjusted_bars(raw)
    assert bars["raw_close"].to_list() == pytest.approx(traded)
    # 500 shares at 40 were 1000 of today's shares at 20: the same money.
    assert bars["traded_value"].to_list() == [20_000, 22_000, 22_000, 20_000, 20_000, 21_000]
    assert bars["close"].to_list() == raw["close"].to_list()
