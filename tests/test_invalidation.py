"""The invalidation level: the nearest support below the close."""

import pytest

from stock_scanner.config import Settings
from stock_scanner.invalidation import InvalidationSource, invalidation_level
from stock_scanner.prices.adjust import adjusted_bars
from stock_scanner.signals.engine import compute_signals
from stock_scanner.texts import invalidation_text
from tests.helpers import bars_from_closes, price_path

LEVELS = {"low_since_swing_low": 90.0, "breakout_level": 96.0, "sma50": 94.0, "sma20": 97.0}


@pytest.mark.parametrize(
    ("signals", "source"),
    [
        ([], "low_since_swing_low"),
        (["B2", "T1", "M3"], "low_since_swing_low"),
        (["P1"], "sma50"),
        (["B1"], "breakout_level"),
        (["B3", "P1"], "breakout_level"),
        (["P2", "P1", "B1"], "sma20"),
    ],
)
def test_the_highest_candidate_of_the_active_signals_counts(
    settings: Settings, signals: list[str], source: str
) -> None:
    level = invalidation_level(100.0, signals, LEVELS, settings.signals)
    assert level is not None
    assert (level.source, level.price) == (InvalidationSource(source), LEVELS[source])


def test_only_levels_strictly_below_the_close_count(settings: Settings) -> None:
    every = ["B1", "P1", "P2"]
    level = invalidation_level(96.0, every, LEVELS, settings.signals)
    assert level is not None
    assert level.source == InvalidationSource.MEDIUM_AVERAGE
    assert level.name == "50-day average"
    assert invalidation_level(90.0, every, LEVELS, settings.signals) is None


def test_unknown_levels_do_not_count(settings: Settings) -> None:
    details = {"low_since_swing_low": None, "breakout_level": None, "sma50": 94.0}
    assert invalidation_level(100.0, ["B1"], details, settings.signals) is None
    assert invalidation_level(100.0, ["P1"], {}, settings.signals) is None


@pytest.mark.parametrize(
    ("last_closes", "last_lows", "expected"),
    [
        ([95, 96, 97], {}, 90),  # the swing low of 90 holds
        ([95, 96, 97], {-2: 88}, 88),  # a dip below it within a day
        ([89, 85, 93], {}, 85),  # closes below it, then a recovery above it
        ([95, 90, 85], {}, None),  # today is the lowest: nothing is below the close
    ],
)
def test_the_level_was_not_closed_below_since_the_swing_low(
    settings: Settings, last_closes: list[float], last_lows: dict[int, float], expected: float
) -> None:
    closes = [*price_path(110, (90, 10), (100, 6)), *last_closes]
    bars = adjusted_bars(bars_from_closes(closes, lows=last_lows))
    details = compute_signals(bars, settings).details.iloc[-1]
    assert details["swing_low"] == 90
    level = invalidation_level(closes[-1], [], details, settings.signals)
    assert (None if level is None else level.price) == expected


def test_a_scan_stored_without_the_lowest_low_has_no_such_candidate(settings: Settings) -> None:
    old = {"swing_low": 95.0, "breakout_level": None, "sma50": 94.0, "sma20": 97.0}
    assert invalidation_level(100.0, [], old, settings.signals) is None
    level = invalidation_level(100.0, ["P1"], old, settings.signals)
    assert level is not None
    assert level.source == InvalidationSource.MEDIUM_AVERAGE


def test_the_name_of_the_lowest_low(settings: Settings) -> None:
    level = invalidation_level(100.0, [], LEVELS, settings.signals)
    assert level is not None
    assert level.name == "Lowest low since the swing low"


def test_the_sentence() -> None:
    assert invalidation_text(1234.565) == "The setup fails on a close below 1,234.57."
    assert invalidation_text(43.18, "50-day average") == (
        "The setup fails on a close below 43.18 (50-day average)."
    )
