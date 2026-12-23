"""What the screens say about buy ratings, company quality, earnings dates and news."""

from dataclasses import dataclass
from datetime import date

from stock_scanner.config import Settings
from stock_scanner.numeric import rounded

QUALITY_NAME = "Quality"
QUALITY_TEXT = (
    "Each figure's score is the company's rank among the others on the same day: 100 is the "
    "best, 50 the middle, 0 the last. The quality rating is the average of these scores, so it "
    "says how the company compares with the others, not how good it is on its own."
)

BUY_RATING_NAME = "Buy rating"
BUY_RATING_TEXT = (
    "The weighted average of the timing rating, from the price signals, and the quality rating, "
    "from the company figures."
)
CHANGE_TEXT = (
    "The change compares the buy rating with that of the earlier day, with the company figures "
    "known then. For a stock whose figures were first downloaded after that day, the first ones "
    "count. The change is unknown if only one of the two days has a quality rating."
)

TIMING_ONLY_NAME = "Timing only"
TIMING_ONLY_TEXT = (
    "Without usable company figures, the buy rating of a stock is its timing rating alone."
)
NO_FIGURES_TEXT = "No company figures are stored for this stock."
NO_WEIGHT_TEXT = "None of the available figures has a weight in the quality rating."
ALL_TIMING_ONLY_TEXT = (
    "There are no usable company figures for any stock of this scan, so every buy rating is the "
    "timing rating alone."
)

EARNINGS_FLAG = "EARN"


def old_figures_text(downloaded: date, max_age_days: int) -> str:
    """Return why figures that were downloaded long ago give no quality rating."""
    return (
        f"The company figures are too old: downloaded on {downloaded}, "
        f"usable for {max_age_days} days."
    )


def few_figures_text(available: int, total: int, needed: int) -> str:
    """Return why a company with few figures has no quality rating."""
    return f"Only {available} of {total} figures available (at least {needed} needed)."


@dataclass(frozen=True)
class FlagDescription:
    """How a flag is called and explained to the user."""

    id: str
    name: str
    description: str


def earnings_flag(settings: Settings) -> FlagDescription:
    """Return the flag of stocks with an earnings report soon."""
    return FlagDescription(
        EARNINGS_FLAG,
        "Earnings report soon",
        f"An earnings report is due within {settings.scan.earnings_sessions} sessions after the "
        "scan date. The flag never changes a rating.",
    )


def news_text(settings: Settings) -> str:
    """Return for which stocks there is news."""
    return (
        f"News is downloaded only for the top {settings.company.enrich.top} stocks of each rating."
    )


INVALIDATION_NAME = "Invalidation level"
INVALIDATION_TEXT = (
    "The nearest support below the close. It is the highest of these: the lowest low since the "
    "latest swing low, the breakout level while a breakout signal is active, and the average that "
    "the price came back to while a pullback signal is active. After a close below it the setup "
    "has failed."
)
NO_LEVEL_TEXT = "There is no support level below the close, so there is no invalidation level."


def invalidation_text(price: float, name: str | None = None) -> str:
    """Return what the invalidation level of a stock means, and what it is taken from if named."""
    origin = "" if name is None else f" ({name})"
    return f"The setup fails on a close below {rounded(price, 2):,.2f}{origin}."
