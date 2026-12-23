"""What the screens say about buy ratings, company quality, earnings dates and news."""

from dataclasses import dataclass

from stock_scanner.config import Settings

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
    "There are no usable company figures for this stock, so its buy rating is the timing rating "
    "alone."
)
ALL_TIMING_ONLY_TEXT = (
    "There are no usable company figures for any stock of this scan, so every buy rating is the "
    "timing rating alone."
)

EARNINGS_FLAG = "EARN"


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
