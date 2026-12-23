"""The market conditions number: 0 to 100 for the market as a whole, per day.

It describes the market, never a stock, and is not part of any stock's rating.
A value on a day uses only data up to that day.
"""

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date
from enum import StrEnum

import pandas as pd

from stock_scanner.config import MarketConditionSettings, Settings, SignalSettings
from stock_scanner.indicators import simple_moving_average
from stock_scanner.numeric import plain_value, rounded, weighted_average
from stock_scanner.prices.adjust import adjusted_bars
from stock_scanner.signals.engine import UniverseSignals

NEUTRAL_SCORE = 50.0  # when there is nothing to compare: the middle of the scale
YEAR_HIGH_SIGNAL = "B2"

# The components by name, and what they are called on the screens.
COMPONENT_NAMES = {
    "index_trend": "Index trend",
    "breadth": "Breadth",
    "highs_lows": "Highs and lows",
    "volatility": "Volatility",
}
COMPONENTS = list(COMPONENT_NAMES)
INDEX_FACTS = ["index_above_sma50", "index_above_sma200", "index_sma50_above_sma200"]
FIGURES = [
    "percent_above_sma50",
    "percent_above_sma200",
    "new_highs",
    "new_lows",
    "vix",
    "vix_low",
    "vix_high",
    *INDEX_FACTS,
]
MARKET_COLUMNS = ["score", *COMPONENTS, *FIGURES, "mkt"]


class FigureKind(StrEnum):
    """What sort of value a raw figure is, so that a screen can format it."""

    PERCENT = "percent"
    COUNT = "count"
    LEVEL = "level"
    FLAG = "flag"


@dataclass(frozen=True)
class FigureDescription:
    """What a raw figure is called and what sort of value it is."""

    name: str
    kind: FigureKind


@dataclass(frozen=True)
class MarketDay:
    """The market conditions of one day, in plain values. None stands for unknown.

    Attributes:
        score: The market conditions number, 0 to 100.
        components: The four parts it is the average of, by name, each 0 to 100.
        figures: The raw figures behind the components, by name (`FIGURES`).
        mkt: The `MKT` flag: the benchmark closed above its long average.
        text: The main figures in one line.
    """

    score: float | None
    components: dict[str, float | None]
    figures: dict[str, float | bool | None]
    mkt: bool | None
    text: str


def market_conditions(
    signals: UniverseSignals,
    benchmark_bars: pd.DataFrame,
    volatility_bars: pd.DataFrame,
    settings: Settings,
) -> pd.DataFrame:
    """Return the market conditions for every date of the universe.

    Args:
        signals: Signals of the whole universe.
        benchmark_bars: Bars of the benchmark as `PriceStore.load_bars` returns them.
        volatility_bars: Bars of the volatility index in the same form.
        settings: Application settings.

    Returns:
        A frame on the dates of `signals` with the columns `MARKET_COLUMNS`. In the
        names "sma50" and "sma200" are the medium and long average of the settings.
        A component is NaN where its inputs are missing, and then so is the score.
    """
    dates = pd.DatetimeIndex(signals.eligible.index)
    parts = [
        _index_trend(benchmark_bars, dates, settings.signals),
        _breadth(signals),
        _highs_and_lows(signals),
        _volatility(volatility_bars, dates, settings.market_conditions),
    ]
    frame = pd.concat(parts, axis=1)
    frame["score"] = weighted_average(
        {name: frame[name] for name in COMPONENTS}, settings.market_conditions.weights.model_dump()
    )
    frame["mkt"] = frame["index_above_sma200"]
    return frame[MARKET_COLUMNS]


def figure_descriptions(settings: SignalSettings) -> dict[str, FigureDescription]:
    """Return how each of the `FIGURES` is described to the user, in their order."""
    medium, long = f"{settings.sma_medium}-day average", f"{settings.sma_long}-day average"
    descriptions = {
        "percent_above_sma50": (f"Stocks above their {medium}", FigureKind.PERCENT),
        "percent_above_sma200": (f"Stocks above their {long}", FigureKind.PERCENT),
        "new_highs": ("New 52-week highs", FigureKind.COUNT),
        "new_lows": ("New 52-week lows", FigureKind.COUNT),
        "vix": ("VIX", FigureKind.LEVEL),
        "vix_low": ("VIX one-year low", FigureKind.LEVEL),
        "vix_high": ("VIX one-year high", FigureKind.LEVEL),
        "index_above_sma50": (f"Index above its {medium}", FigureKind.FLAG),
        "index_above_sma200": (f"Index above its {long}", FigureKind.FLAG),
        "index_sma50_above_sma200": (f"Index {medium} above its {long}", FigureKind.FLAG),
    }
    return {name: FigureDescription(*descriptions[name]) for name in FIGURES}


def _index_trend(
    benchmark_bars: pd.DataFrame, dates: pd.DatetimeIndex, settings: SignalSettings
) -> pd.DataFrame:
    """Return three facts about the benchmark and the share of them that is true."""
    close = adjusted_bars(benchmark_bars)["close"]
    sma_medium = simple_moving_average(close, settings.sma_medium)
    sma_long = simple_moving_average(close, settings.sma_long)
    facts = pd.DataFrame(
        {
            "index_above_sma50": close > sma_medium,
            "index_above_sma200": close > sma_long,
            "index_sma50_above_sma200": sma_medium > sma_long,
        }
    )[INDEX_FACTS]
    known = facts[sma_long.notna()].reindex(dates)
    share = known.astype(float).mean(axis=1)
    return known.astype("boolean").assign(index_trend=100 * share)


def _breadth(signals: UniverseSignals) -> pd.DataFrame:
    """Return the percentages of eligible stocks above their averages, and their mean."""
    eligible = signals.eligible
    count = eligible.sum(axis=1)
    count = count.where(count > 0)
    percentages = pd.DataFrame(
        {
            "percent_above_sma50": 100 * (signals.above_sma_medium & eligible).sum(axis=1) / count,
            "percent_above_sma200": 100 * (signals.above_sma_long & eligible).sum(axis=1) / count,
        }
    )
    return percentages.assign(breadth=percentages.mean(axis=1))


def _highs_and_lows(signals: UniverseSignals) -> pd.DataFrame:
    """Return the counts of new 52-week highs and lows, and the share of highs in them."""
    highs = (signals.active[YEAR_HIGH_SIGNAL] & signals.eligible).sum(axis=1)
    lows = (signals.year_low & signals.eligible).sum(axis=1)
    both = highs + lows
    share = (100 * highs / both).where(both > 0, NEUTRAL_SCORE)
    return pd.DataFrame({"new_highs": highs, "new_lows": lows, "highs_lows": share})


def _volatility(
    bars: pd.DataFrame, dates: pd.DatetimeIndex, settings: MarketConditionSettings
) -> pd.DataFrame:
    """Return the volatility index, its range, and how low it stands in that range."""
    # Bars on dates without stock trading are dropped before a gap is filled.
    close = adjusted_bars(bars)["close"].reindex(dates)
    level = close.ffill(limit=settings.volatility_max_carry_sessions)
    window = level.rolling(settings.volatility_range_sessions)
    low, high = window.min(), window.max()
    score = (100 * (high - level) / (high - low)).mask(high == low, NEUTRAL_SCORE)
    return pd.DataFrame({"vix": level, "vix_low": low, "vix_high": high, "volatility": score})


def market_day(conditions: pd.DataFrame, day: date, settings: SignalSettings) -> MarketDay:
    """Return one day of the result of `market_conditions` in plain values.

    Raises:
        KeyError: If the day is not one of its dates.
    """
    row = conditions.loc[pd.Timestamp(day)]
    values = {name: plain_value(value) for name, value in row.items()}
    return MarketDay(
        score=values["score"],
        components={name: values[name] for name in COMPONENTS},
        figures={name: values[name] for name in FIGURES},
        mkt=values["mkt"],
        text=market_text(values, settings),
    )


def market_text(values: Mapping[str, float | bool | None], settings: SignalSettings) -> str:
    """Return the main figures of one day in one line of plain text.

    Args:
        values: The columns of `market_conditions` on that day; None where unknown.
        settings: Signal settings, for the length of the averages.
    """
    percent, above = values["percent_above_sma50"], values["index_above_sma200"]
    parts = [
        "no stocks to compare with their averages"
        if percent is None
        else f"{rounded(percent):.0f}% of stocks above their {settings.sma_medium}-day average",
        f"index against its {settings.sma_long}-day average unknown"
        if above is None
        else f"index {'above' if above else 'below'} its {settings.sma_long}-day average",
        "VIX range unknown"
        if values["volatility"] is None
        else f"VIX in the {_third(100 - values['volatility'])} third of its one-year range",
    ]
    return "; ".join(parts)


def _third(percent_of_range: float) -> str:
    if percent_of_range < 100 / 3:
        return "lower"
    return "middle" if percent_of_range <= 200 / 3 else "upper"
