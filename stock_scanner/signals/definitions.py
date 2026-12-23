"""The registry of buy signals: id, group, name and a plain description.

The descriptions name no periods or thresholds, because those are settings.
"""

from dataclasses import dataclass
from enum import StrEnum


class SignalGroup(StrEnum):
    """The groups that signals are combined in."""

    TREND = "trend"
    BREAKOUT = "breakout"
    PULLBACK = "pullback"
    MOMENTUM = "momentum"
    VOLUME = "volume"
    RELATIVE_STRENGTH = "relative_strength"


GROUP_NAMES: dict[SignalGroup, str] = {
    SignalGroup.TREND: "Trend",
    SignalGroup.BREAKOUT: "Breakout",
    SignalGroup.PULLBACK: "Pullback",
    SignalGroup.MOMENTUM: "Momentum",
    SignalGroup.VOLUME: "Volume",
    SignalGroup.RELATIVE_STRENGTH: "Relative strength",
}


@dataclass(frozen=True)
class SignalDefinition:
    """What a signal is called and what it means."""

    id: str
    group: SignalGroup
    name: str
    description: str


_DEFINITIONS = [
    SignalDefinition(
        "T1",
        SignalGroup.TREND,
        "Uptrend",
        "The price is above its medium-term average, which is above a rising long-term average.",
    ),
    SignalDefinition(
        "T2",
        SignalGroup.TREND,
        "Golden cross",
        "The medium-term average recently crossed above the long-term average and is still above.",
    ),
    SignalDefinition(
        "T3",
        SignalGroup.TREND,
        "Structure turn",
        "The latest swing low is higher than the one before, and the price closed above the "
        "latest swing high.",
    ),
    SignalDefinition(
        "T4",
        SignalGroup.TREND,
        "Weekly uptrend",
        "On the weekly chart the price is above its long-term average, and that average is rising.",
    ),
    SignalDefinition(
        "B1",
        SignalGroup.BREAKOUT,
        "Breakout",
        "The price closed above its highest close of recent months on clearly higher volume "
        "than usual.",
    ),
    SignalDefinition(
        "B2",
        SignalGroup.BREAKOUT,
        "New 52-week high",
        "The price closed higher than on any day of the past year.",
    ),
    SignalDefinition(
        "B3",
        SignalGroup.BREAKOUT,
        "Retest",
        "After a recent breakout the price came back to the breakout level, held it, and is "
        "turning up again.",
    ),
    SignalDefinition(
        "P1",
        SignalGroup.PULLBACK,
        "Pullback to the medium-term average",
        "In an uptrend, the price dipped to its medium-term average and is turning up again.",
    ),
    SignalDefinition(
        "P2",
        SignalGroup.PULLBACK,
        "Pullback to the short-term average",
        "In an uptrend, the price dipped to its short-term average and is turning up again.",
    ),
    SignalDefinition(
        "M1",
        SignalGroup.MOMENTUM,
        "Recovery from oversold",
        "The RSI, a measure of how one-sided recent moves were, just climbed out of its "
        "oversold zone.",
    ),
    SignalDefinition(
        "M2",
        SignalGroup.MOMENTUM,
        "Bullish divergence",
        "The price made a lower low, but the RSI made a higher one: the selling is losing force.",
    ),
    SignalDefinition(
        "M3",
        SignalGroup.MOMENTUM,
        "MACD cross",
        "The MACD line just crossed above its signal line: short-term momentum is turning up.",
    ),
    SignalDefinition(
        "V1",
        SignalGroup.VOLUME,
        "On-balance volume high",
        "The running total of volume on up days minus down days is at its highest in recent "
        "months.",
    ),
    SignalDefinition(
        "V2",
        SignalGroup.VOLUME,
        "Buying volume dominates",
        "In recent months clearly more shares changed hands on up days than on down days.",
    ),
    SignalDefinition(
        "R1",
        SignalGroup.RELATIVE_STRENGTH,
        "Relative strength",
        "The stock is among the strongest of the universe over six months and beat the market "
        "over three.",
    ),
]

SIGNALS: dict[str, SignalDefinition] = {signal.id: signal for signal in _DEFINITIONS}

# This signal compares stocks with each other, so it needs the whole universe.
UNIVERSE_SIGNAL = "R1"
TICKER_SIGNALS: list[str] = [signal for signal in SIGNALS if signal != UNIVERSE_SIGNAL]
