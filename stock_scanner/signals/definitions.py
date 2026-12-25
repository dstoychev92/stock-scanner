"""The registries of buy signals and of warning signs: id, name and a plain description.

Two registries, because warning signs are only shown. Whatever rates, groups, compares or learns
from "the signals" goes through `SIGNALS` and so cannot meet a warning sign by mistake.

The descriptions name no periods or thresholds, because those are settings.
"""

from dataclasses import dataclass
from enum import StrEnum


class SignKind(StrEnum):
    """What a sign claims: a buy signal is a good sign, the other kind is a warning sign."""

    GOOD = "good"
    WARNING = "warning"


@dataclass(frozen=True)
class SignKindDescription:
    """What the signs of a kind are called together, and what holds for all of them."""

    name: str
    description: str


SIGN_KINDS: dict[SignKind, SignKindDescription] = {
    SignKind.GOOD: SignKindDescription(
        "Good signs", "Signals in the prices that the strategy ratings look for."
    ),
    SignKind.WARNING: SignKindDescription(
        "Warning signs",
        "Each is the opposite of a good sign. They are only shown: they change no rating.",
    ),
}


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


@dataclass(frozen=True)
class WarningDefinition:
    """What a warning sign is called and what it means. It belongs to no signal group."""

    id: str
    name: str
    description: str


# Each is the mirror image of a buy signal, with the settings of that signal. They were fixed
# before their backtest was seen.
_WARNING_DEFINITIONS = [
    WarningDefinition(
        "W1",
        "Downtrend",
        "The price is below its medium-term average, which is below a falling long-term average.",
    ),
    WarningDefinition(
        "W2",
        "Death cross",
        "The medium-term average recently crossed below the long-term average and is still below.",
    ),
    WarningDefinition(
        "W3",
        "Weekly downtrend",
        "On the weekly chart the price is below its long-term average, and that average is "
        "falling.",
    ),
    WarningDefinition(
        "W4",
        "Breakdown",
        "The price closed below its lowest close of recent months on clearly higher volume than "
        "usual.",
    ),
    WarningDefinition(
        "W5",
        "New 52-week low",
        "The price closed lower than on any day of the past year.",
    ),
    WarningDefinition(
        "W6",
        "Selling volume dominates",
        "In recent months clearly more shares changed hands on down days than on up days.",
    ),
    WarningDefinition(
        "W7",
        "Relative weakness",
        "The stock is among the weakest of the universe over six months and did worse than the "
        "market over three.",
    ),
]

WARNINGS: dict[str, WarningDefinition] = {sign.id: sign for sign in _WARNING_DEFINITIONS}

YEAR_LOW_WARNING = "W5"
# Like the relative strength it needs the whole universe.
UNIVERSE_WARNING = "W7"
TICKER_WARNINGS: list[str] = [sign for sign in WARNINGS if sign != UNIVERSE_WARNING]
