"""The invalidation level: the nearest support below the close."""

import pytest

from stock_scanner.config import Settings
from stock_scanner.invalidation import InvalidationSource, invalidation_level
from stock_scanner.texts import invalidation_text

LEVELS = {"swing_low": 90.0, "breakout_level": 96.0, "sma50": 94.0, "sma20": 97.0}


@pytest.mark.parametrize(
    ("signals", "source"),
    [
        ([], "swing_low"),
        (["B2", "T1", "M3"], "swing_low"),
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
    details = {"swing_low": None, "breakout_level": None, "sma50": 94.0}
    assert invalidation_level(100.0, ["B1"], details, settings.signals) is None
    assert invalidation_level(100.0, ["P1"], {}, settings.signals) is None


def test_the_sentence() -> None:
    assert invalidation_text(1234.565) == "The setup fails on a close below 1,234.57."
    assert invalidation_text(43.18, "50-day average") == (
        "The setup fails on a close below 43.18 (50-day average)."
    )
