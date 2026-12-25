"""What the chance of gain is estimated from: the registry of features and their values.

A feature is a number about one stock on one day that means the same for every stock and price:
no price levels, no ticker, no sector. The value on a day uses only bars up to that day;
`tests/test_chance_features.py` checks it. The active signals count as features too.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from enum import StrEnum

import numpy as np
import pandas as pd

from stock_scanner import indicators
from stock_scanner.analysis import PriceAnalysis
from stock_scanner.config import Settings
from stock_scanner.prices.adjust import adjusted_bars
from stock_scanner.signals.definitions import SIGNALS
from stock_scanner.signals.rules import previous_highest_close

# To be raised with every change to how a feature is computed: stored models then no longer apply.
FEATURES_VERSION = 1

MARKET = "market"


class FeatureUnit(StrEnum):
    """What sort of number a feature is, so that a screen can format it.

    `percent` is a fraction shown in percent, `factor` a multiple, `flag` 1 for yes and 0 for no.
    """

    PERCENT = "percent"
    NUMBER = "number"
    FACTOR = "factor"
    SESSIONS = "sessions"
    FLAG = "flag"


@dataclass(frozen=True)
class Feature:
    """What a feature is called and explained to the user."""

    id: str
    name: str
    description: str
    unit: FeatureUnit


def feature_registry(settings: Settings) -> dict[str, Feature]:
    """Return every feature by its id, in the order of the columns of `feature_values`."""
    signals, periods = settings.signals, settings.chance.features
    short, medium, long = signals.sma_short, signals.sma_medium, signals.sma_long
    year, base = signals.breakout.year_high_sessions, periods.base_sessions
    strength = signals.relative_strength.benchmark_sessions
    long_range, benchmark = periods.long_range_sessions, settings.universe.benchmark
    rsi, volume = signals.momentum.rsi_sessions, signals.breakout.volume_sessions
    percent, number = FeatureUnit.PERCENT, FeatureUnit.NUMBER
    rows = [
        (
            "close_to_sma_short",
            f"Price against its {short}-day average",
            f"How far the close is above or below its average of {short} sessions.",
            percent,
        ),
        (
            "close_to_sma_medium",
            f"Price against its {medium}-day average",
            f"How far the close is above or below its average of {medium} sessions.",
            percent,
        ),
        (
            "close_to_sma_long",
            f"Price against its {long}-day average",
            f"How far the close is above or below its average of {long} sessions.",
            percent,
        ),
        (
            "sma_short_to_medium",
            f"{short}-day against {medium}-day average",
            f"How far the {short}-day average is above or below the {medium}-day average.",
            percent,
        ),
        (
            "sma_medium_to_long",
            f"{medium}-day against {long}-day average",
            f"How far the {medium}-day average is above or below the {long}-day average.",
            percent,
        ),
        (
            "rsi",
            f"RSI ({rsi} days)",
            "How much of the recent movement was upwards, from 0 (all down) to 100 (all up).",
            number,
        ),
        (
            "macd_histogram",
            "MACD against its signal line",
            "The MACD line minus its signal line, relative to the price: above zero while "
            "momentum is turning up.",
            percent,
        ),
        *(
            (
                f"return_{sessions}",
                f"Return over {sessions} sessions",
                f"How much the price has changed in the last {sessions} sessions.",
                percent,
            )
            for sessions in periods.return_sessions
        ),
        (
            "from_year_high",
            "Distance from the 52-week high",
            f"How far the close is below the highest close of the last {year} sessions.",
            percent,
        ),
        (
            "from_year_low",
            "Distance from the 52-week low",
            f"How far the close is above the lowest close of the last {year} sessions.",
            percent,
        ),
        (
            "from_long_high",
            "Distance from the high of two years",
            f"How far the close is below the highest close of the last {long_range} sessions, or "
            "of all sessions of a younger stock.",
            percent,
        ),
        (
            "volume_ratio",
            "Volume of the day",
            f"The volume of the day as a multiple of the mean of the {volume} sessions before.",
            FeatureUnit.FACTOR,
        ),
        (
            "volatility",
            "Daily swings",
            f"How much the price usually moves in a day: the standard deviation of the last "
            f"{periods.volatility_sessions} daily changes.",
            percent,
        ),
        (
            "strength",
            f"Strength against {benchmark}",
            f"The return over {strength} sessions minus that of {benchmark} between the same days.",
            percent,
        ),
        (
            "since_higher_close",
            "Sessions since a higher close",
            "How long the price had stayed at or below today's close: sessions since a close was "
            f"last above it, at most {long_range}.",
            FeatureUnit.SESSIONS,
        ),
        (
            "base_position",
            "How low the price was before",
            f"Where the mean close of the {base} sessions before the day lies between the lowest "
            f"(0) and the highest (1) close of the {long_range} sessions before it, or of all of a "
            "younger stock.",
            number,
        ),
        (
            "base_width",
            "How wide the price moved before",
            f"The distance between the highest and the lowest close of the {base} sessions before "
            "the day, relative to their mean: small after a quiet time.",
            percent,
        ),
        (
            "above_base",
            "Distance from the high of the time before",
            f"How far the close is above or below the highest close of the {base} sessions before "
            "the day.",
            percent,
        ),
        (
            MARKET,
            "Market conditions",
            "The market conditions number of the day, from 0 to 100. It is the same for all "
            "stocks.",
            number,
        ),
        *(
            (signal.id, f"Signal: {signal.name}", signal.description, FeatureUnit.FLAG)
            for signal in SIGNALS.values()
        ),
    ]
    return {row[0]: Feature(*row) for row in rows}


def stock_features(
    bars: pd.DataFrame, benchmark_close: pd.Series, settings: Settings
) -> pd.DataFrame:
    """Return the features of one stock that need only its prices and those of the benchmark.

    Args:
        bars: Adjusted bars, as `adjusted_bars` returns them.
        benchmark_close: Adjusted closes of the benchmark.
        settings: Application settings.

    Returns:
        A frame on the dates of the bars. NaN where the history is too short.
    """
    config, periods = settings.signals, settings.chance.features
    momentum, breakout = config.momentum, config.breakout
    close, volume = bars["close"], bars["volume"]
    average = {
        name: indicators.simple_moving_average(close, sessions)
        for name, sessions in (
            ("short", config.sma_short),
            ("medium", config.sma_medium),
            ("long", config.sma_long),
        )
    }
    macd = indicators.macd(close, momentum.macd_fast, momentum.macd_slow, momentum.macd_signal)
    year = close.rolling(breakout.year_high_sessions)
    # A stock is rated from its first year on, so it gets a value before the long range is full.
    long_range = periods.long_range_sessions
    fewest = min(settings.universe.filters.min_history_sessions, long_range)
    before = close.shift(1)
    base = before.rolling(periods.base_sessions)
    earlier = before.rolling(long_range, min_periods=max(fewest - 1, 1))
    lowest, highest = earlier.min(), earlier.max()
    base_high = previous_highest_close(close, periods.base_sessions)
    strength = config.relative_strength.benchmark_sessions
    benchmark = benchmark_close.reindex(close.index)
    values = {
        "close_to_sma_short": close / average["short"] - 1,
        "close_to_sma_medium": close / average["medium"] - 1,
        "close_to_sma_long": close / average["long"] - 1,
        "sma_short_to_medium": average["short"] / average["medium"] - 1,
        "sma_medium_to_long": average["medium"] / average["long"] - 1,
        "rsi": indicators.relative_strength_index(close, momentum.rsi_sessions),
        "macd_histogram": macd["histogram"] / close,
        **{
            f"return_{sessions}": indicators.return_over(close, sessions)
            for sessions in periods.return_sessions
        },
        "from_year_high": close / year.max() - 1,
        "from_year_low": close / year.min() - 1,
        "from_long_high": close / close.rolling(long_range, min_periods=fewest).max() - 1,
        "volume_ratio": volume / indicators.usual_volume(volume, breakout.volume_sessions),
        "volatility": indicators.return_volatility(close, periods.volatility_sessions),
        "strength": indicators.return_over(close, strength)
        - indicators.return_over(benchmark, strength),
        "since_higher_close": indicators.sessions_since_higher(close, long_range),
        "base_position": (base.mean() - lowest) / (highest - lowest),
        "base_width": (base_high - base.min()) / base.mean(),
        "above_base": close / base_high - 1,
    }
    # Dividing by a zero volume or a price that never moved gives no number.
    return pd.DataFrame(values).replace([np.inf, -np.inf], np.nan)


def feature_values(
    analysis: PriceAnalysis,
    market: pd.Series,
    rows: np.ndarray,
    columns: np.ndarray,
    settings: Settings,
) -> np.ndarray:
    """Return the features of some stock-days.

    Args:
        analysis: The analysis that the stock-days are of.
        market: The market conditions number by date.
        rows: The position of the date of each stock-day in the dates of the analysis.
        columns: The position of its stock in the columns of the analysis.
        settings: Application settings, the same as those of the analysis.

    Returns:
        Stock-days x features, in the order of `feature_registry`; NaN where one is unknown.
        They are rounded to 32 bits here and nowhere else, so that a model sees the same numbers
        when it is fitted and when it is applied.
    """
    eligible = analysis.signals.eligible
    dates = eligible.index
    names = list(feature_registry(settings))
    result = np.full((len(rows), len(names)), np.nan, dtype=np.float32)
    benchmark_close = adjusted_bars(analysis.benchmark_bars)["close"]
    order = np.argsort(columns, kind="stable")
    borders = np.searchsorted(columns[order], np.arange(len(eligible.columns) + 1))
    for column, ticker in enumerate(eligible.columns):
        chosen = order[borders[column] : borders[column + 1]]
        if not len(chosen):
            continue
        bars = adjusted_bars(analysis.bars[ticker])
        values = stock_features(bars, benchmark_close, settings)
        positions = bars.index.get_indexer(dates[rows[chosen]])
        result[np.ix_(chosen, _positions(names, values.columns))] = values.to_numpy()[positions]
    result[:, names.index(MARKET)] = market.reindex(dates).to_numpy(dtype=float)[rows]
    for signal, active in analysis.signals.active.items():
        result[:, names.index(signal)] = active.to_numpy()[rows, columns]
    return result


def _positions(names: Sequence[str], wanted: Sequence[str]) -> list[int]:
    return [names.index(name) for name in wanted]
