"""Data for the price chart of one ticker: bars, moving averages and price levels."""

from dataclasses import dataclass

import pandas as pd

from stock_scanner.config import ChartInterval, ChartRangeId, Settings
from stock_scanner.indicators import simple_moving_average, week_numbers
from stock_scanner.numeric import plain_value
from stock_scanner.prices.adjust import adjusted_bars
from stock_scanner.signals.engine import compute_signals

CHART_COLUMNS = ["open", "high", "low", "close", "volume"]
LEVELS = ["breakout_level", "swing_low", "swing_high"]


@dataclass(frozen=True)
class MovingAverage:
    """One average line: its name and a value for every bar of the chart."""

    name: str
    values: pd.Series


@dataclass(frozen=True)
class PriceChart:
    """What a price chart shows. All prices are adjusted for splits and dividends.

    Attributes:
        interval: What one bar covers.
        bars: The bars of the range with the columns `CHART_COLUMNS`. A weekly bar has
            the date of the last session of its week.
        averages: The moving averages, on the dates of `bars`; NaN where the history
            before a bar is too short.
        levels: The price levels known on the last bar (`LEVELS`); None where none.
    """

    interval: ChartInterval
    bars: pd.DataFrame
    averages: list[MovingAverage]
    levels: dict[str, float | None]


def price_chart(
    raw_bars: pd.DataFrame, chart_range: ChartRangeId, settings: Settings
) -> PriceChart:
    """Return the chart of one ticker for a range that ends at its newest bar.

    The averages are computed on the whole history before the range is cut out.

    Args:
        raw_bars: The ticker's whole cached history as `PriceStore.load_bars` returns
            it. Must not be empty.
        chart_range: One of the configured ranges.
        settings: Application settings.
    """
    charts = settings.app.charts
    selected = charts.ranges[chart_range]
    daily = adjusted_bars(raw_bars)
    details = compute_signals(daily, settings).details
    if selected.interval == ChartInterval.WEEK:
        bars = weekly_bars(daily)
        averages = [
            MovingAverage(f"{weeks}-week average", simple_moving_average(bars["close"], weeks))
            for weeks in charts.weekly_averages
        ]
    else:
        bars = daily[CHART_COLUMNS]
        config = settings.signals
        averages = [
            MovingAverage(f"{sessions}-day average", details[column])
            for column, sessions in (
                ("sma20", config.sma_short),
                ("sma50", config.sma_medium),
                ("sma200", config.sma_long),
            )
        ]
    start = bars.index[-1] - pd.DateOffset(months=selected.months)
    return PriceChart(
        interval=selected.interval,
        bars=bars.loc[start:],
        averages=[MovingAverage(average.name, average.values.loc[start:]) for average in averages],
        levels={name: plain_value(details[name].iloc[-1]) for name in LEVELS},
    )


def weekly_bars(bars: pd.DataFrame) -> pd.DataFrame:
    """Combine daily bars into one bar per calendar week, dated by its last session.

    Returns:
        First open, highest high, lowest low, last close and total volume of each week
        (`CHART_COLUMNS`). The newest week may still be incomplete.
    """
    dates = pd.DatetimeIndex(bars.index)
    weeks = bars.groupby(week_numbers(dates))
    combined = weeks.agg(
        {"open": "first", "high": "max", "low": "min", "close": "last", "volume": "sum"}
    )[CHART_COLUMNS]
    last_sessions = pd.Series(dates, index=dates).groupby(week_numbers(dates)).last()
    return combined.set_axis(pd.DatetimeIndex(last_sessions, name=dates.name))
