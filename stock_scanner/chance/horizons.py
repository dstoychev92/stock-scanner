"""The time spans: which horizon of the chance of gain is short, medium, long or very long."""

from enum import StrEnum

from stock_scanner.config import ChanceSettings


class TimeSpan(StrEnum):
    """How long a prediction looks ahead, the shortest first. One for each horizon."""

    SHORT = "short"
    MEDIUM = "medium"
    LONG = "long"
    VERY_LONG = "very_long"


def horizons_by_span(settings: ChanceSettings) -> dict[TimeSpan, int]:
    """Return the horizon of every time span in sessions."""
    return dict(zip(TimeSpan, settings.horizons, strict=True))
