"""The price chart, checked against hand calculations on small series."""

import math

import pandas as pd
import pytest

from stock_scanner.charts import CHART_COLUMNS, price_chart, weekly_bars
from stock_scanner.config import Settings
from stock_scanner.prices.adjust import adjusted_bars
from stock_scanner.signals.engine import compute_signals
from tests.helpers import bars_from_closes, make_bars, tune


def test_weekly_bars_with_a_holiday_week() -> None:
    # Week 1 is a full one. In week 2 Monday and Friday are holidays. Week 3 has just begun.
    daily = pd.DataFrame(
        {
            "open": [10, 11, 12, 13, 14, 20, 21, 22, 30],
            "high": [15, 19, 13, 14, 15, 23, 25, 24, 31],
            "low": [9, 10, 8, 12, 13, 18, 19, 17, 29],
            "close": [11, 12, 13, 14, 16, 21, 22, 23, 30],
            "volume": [1, 2, 3, 4, 5, 10, 20, 30, 7],
        },
        index=pd.DatetimeIndex(
            ["2024-01-08", "2024-01-09", "2024-01-10", "2024-01-11", "2024-01-12"]
            + ["2024-01-16", "2024-01-17", "2024-01-18"]
            + ["2024-01-22"]
        ),
        dtype=float,
    )
    weekly = weekly_bars(daily)
    assert [str(day.date()) for day in weekly.index] == ["2024-01-12", "2024-01-18", "2024-01-22"]
    assert weekly.to_numpy().tolist() == [
        [10, 19, 8, 16, 15],
        [20, 25, 17, 23, 60],
        [30, 31, 29, 30, 7],
    ]


def test_daily_chart_cuts_the_range_after_averaging(settings: Settings) -> None:
    # Closes 1 to 400 on weekdays from 2020-01-06; the last one is Friday 2021-07-16.
    raw = bars_from_closes(range(1, 401))
    chart = price_chart(raw, "3m", settings)
    assert chart.interval == "day"
    # Three months before 2021-07-16 is a Friday with close 335.
    assert chart.bars.index[0] == pd.Timestamp("2021-04-16")
    assert chart.bars["close"].iloc[0] == 335
    assert len(chart.bars) == 66
    # The mean of N consecutive numbers that end at 335 is 335 - (N - 1) / 2.
    assert [average.name for average in chart.averages] == [
        "20-day average",
        "50-day average",
        "200-day average",
    ]
    assert [average.values.iloc[0] for average in chart.averages] == [325.5, 310.5, 235.5]
    assert [average.values.iloc[-1] for average in chart.averages] == [390.5, 375.5, 300.5]


def test_weekly_chart_cuts_the_range_after_averaging(settings: Settings) -> None:
    # 1,600 weekdays are 320 full weeks; the weekly closes are 5, 10, ..., 1600.
    raw = bars_from_closes(range(1, 1601))
    chart = price_chart(raw, "5y", settings)
    assert chart.interval == "week"
    assert (chart.bars.index.day_of_week == 4).all()
    first = chart.bars.iloc[0]
    assert chart.bars.index[0] >= raw.index[-1] - pd.DateOffset(years=5)
    assert [first["open"], first["close"]] == [first["close"] - 4, first["close"]]
    assert first["volume"] == 5000
    # Weekly closes rise by 5, so the mean of N of them is the last less 5 x (N - 1) / 2.
    ten, forty = chart.averages
    assert (ten.name, forty.name) == ("10-week average", "40-week average")
    assert ten.values.iloc[0] == first["close"] - 22.5
    assert forty.values.iloc[0] == first["close"] - 97.5
    assert forty.values.iloc[-1] == 1600 - 97.5


def test_a_short_history_has_gaps_in_its_averages(settings: Settings) -> None:
    chart = price_chart(bars_from_closes(range(1, 31)), "1y", settings)
    short, medium, _ = (average.values for average in chart.averages)
    assert math.isnan(short.iloc[18])
    assert short.iloc[19] == 10.5
    assert medium.isna().all()


def test_a_single_bar_gives_a_chart(settings: Settings) -> None:
    for chart_range in settings.app.charts.ranges:
        chart = price_chart(bars_from_closes([5.0]), chart_range, settings)
        assert chart.bars["close"].tolist() == [5.0]
        assert set(chart.levels.values()) == {None}


def test_prices_are_fully_adjusted(settings: Settings) -> None:
    raw = make_bars({"2024-01-08": 100.0, "2024-01-09": 100.0}, adj_close={"2024-01-08": 50.0})
    first = price_chart(raw, "3m", settings).bars.iloc[0]
    assert first[["open", "high", "low", "close"]].tolist() == [49.5, 51.0, 49.0, 50.0]


@pytest.mark.parametrize("chart_range", ["3m", "10y"])
def test_levels_are_those_of_the_signals(settings: Settings, chart_range: str) -> None:
    # Flat with one dip and one peak, then a breakout on high volume on the last day.
    closes = [100.0] * 119 + [110.0]
    raw = bars_from_closes(closes, lows={80: 90.0}, highs={90: 108.0}, volumes={-1: 9000.0})
    chart = price_chart(raw, chart_range, settings)
    assert chart.levels == {"breakout_level": 100.0, "swing_low": 90.0, "swing_high": 108.0}
    details = compute_signals(adjusted_bars(raw), settings).details.iloc[-1]
    assert chart.levels == {name: details[name] for name in chart.levels}
    quiet = price_chart(raw.iloc[:-1], chart_range, settings)
    assert quiet.levels["breakout_level"] is None


def test_ranges_and_weekly_averages_are_settings(settings: Settings) -> None:
    changed = tune(settings, "app.charts", weekly_averages=[2])
    chart = price_chart(bars_from_closes(range(1, 101)), "10y", changed)
    assert [average.name for average in chart.averages] == ["2-week average"]
    assert chart.averages[0].values.iloc[-1] == 97.5
    assert list(chart.bars.columns) == CHART_COLUMNS
