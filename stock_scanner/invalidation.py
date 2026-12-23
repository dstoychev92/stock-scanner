"""The invalidation level: the price below which a setup has failed.

It is the nearest support: the highest of the levels that hold today's setup up. Computed in
code only; the explanation step is given the level and never makes one.

The swing low itself is not a candidate, because the price can have closed below it since. The
lowest low since then cannot have been closed below.
"""

from collections.abc import Collection, Mapping
from dataclasses import dataclass
from enum import StrEnum

from stock_scanner.config import SignalSettings
from stock_scanner.signals.engine import detail_descriptions


class InvalidationSource(StrEnum):
    """What a level can come from: the name of the detail (`DETAIL_COLUMNS`) that holds it."""

    LOW_SINCE_SWING_LOW = "low_since_swing_low"
    BREAKOUT_LEVEL = "breakout_level"
    MEDIUM_AVERAGE = "sma50"
    SHORT_AVERAGE = "sma20"


# A level counts only while one of these signals is active; the lowest low since
# the swing low always does.
_NEEDED_SIGNALS: dict[InvalidationSource, frozenset[str]] = {
    InvalidationSource.BREAKOUT_LEVEL: frozenset({"B1", "B3"}),
    InvalidationSource.MEDIUM_AVERAGE: frozenset({"P1"}),
    InvalidationSource.SHORT_AVERAGE: frozenset({"P2"}),
}


@dataclass(frozen=True)
class InvalidationLevel:
    """A price, what it comes from, and what that is called on the screens."""

    price: float
    source: InvalidationSource
    name: str


def invalidation_level(
    close: float,
    signals: Collection[str],
    details: Mapping[str, float | bool | None],
    settings: SignalSettings,
) -> InvalidationLevel | None:
    """Return the highest support strictly below the close; None if there is none.

    Args:
        close: The close of the scan date.
        signals: Ids of the active signals.
        details: The values behind the signals (`ScanRow.details`).
        settings: The periods of the averages, for the name.
    """
    prices = {
        source: float(price)
        for source in InvalidationSource
        if (price := details.get(source)) is not None and _counts(source, signals) and price < close
    }
    if not prices:
        return None
    source = max(prices, key=prices.__getitem__)
    return InvalidationLevel(prices[source], source, detail_descriptions(settings)[source].name)


def _counts(source: InvalidationSource, signals: Collection[str]) -> bool:
    needed = _NEEDED_SIGNALS.get(source)
    return needed is None or not needed.isdisjoint(signals)
