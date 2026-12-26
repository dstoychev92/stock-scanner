"""What the screens say about ratings, company quality, earnings dates and news."""

from collections.abc import Sequence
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

RATING_PARTS_TEXT = (
    "A rating has two parts: the signs, from the price signals, and the quality rating, from the "
    "company figures. How much quality counts depends on the strategy."
)
SIGNS_NAME = "Signs"
CHANGE_TEXT = (
    "The change compares the rating with that of the earlier day, with the company figures known "
    "then. For a stock whose figures were first downloaded after that day, the first ones count. "
    "The change is unknown if quality counts and only one of the two days has a quality rating."
)

SIGNS_ONLY_NAME = "Signs only"
SIGNS_ONLY_TEXT = (
    "Without usable company figures, a rating that quality should be part of is its signs alone."
)
NO_FIGURES_TEXT = "No company figures are stored for this stock."
NO_WEIGHT_TEXT = "None of the available figures has a weight in the quality rating."
ALL_SIGNS_ONLY_TEXT = (
    "There are no usable company figures for any stock of this scan, so every rating is its signs "
    "alone."
)
NO_STRATEGY_TEXT = "No strategy fits"

NO_SCAN_TEXT = "No scan is stored yet. Run a scan."
OLD_SCAN_TEXT = (
    "The newest stored scan was made before the strategy ratings and is not shown. Run a scan to "
    "rate the stocks again."
)
NO_BACKTEST_YET_TEXT = "No backtest is stored yet. Run a scan."
OLD_BACKTEST_TEXT = (
    "The newest stored backtest was made before the strategy ratings and is not shown. Run a scan "
    "to test them."
)

EARNINGS_FLAG = "EARN"


def old_scan_text(scan_date: date) -> str:
    """Return why the stored scan of a date is not shown."""
    return f"The scan of {scan_date} was made before the strategy ratings and is not shown."


def old_backtest_text(as_of: date) -> str:
    """Return why the stored backtest of a date is not shown."""
    return f"The backtest of {as_of} was made before the strategy ratings and is not shown."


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
        f"News is downloaded only for the top {settings.company.enrich.top} stocks of each "
        "strategy and for the stocks you hold."
    )


# Marks of the stocks that the user holds, and of those that a scan rates only for that reason.
HELD_FLAG = FlagDescription(
    "HELD",
    "Held",
    "You hold this stock, by the purchases and sales that you recorded. Every scan run rates it, "
    "writes an explanation of it and logs it, whatever its rank.",
)
OUTSIDE_LIST_FLAG = FlagDescription(
    "NOT IN LIST",
    "Not in the scanned list",
    "This stock is rated only because you hold it. It is compared with the stocks of the list, "
    "but has no rank among them and is in no statistic.",
)
FAILS_FILTERS_FLAG = FlagDescription(
    "FILTERED",
    "Fails the filters",
    "The scan would exclude this stock. It is rated only because you hold it, has no rank and "
    "takes no part in the ranking of the others.",
)
NO_RANK_TEXT = "Held stocks without a rank"


def held_text(since: date) -> str:
    """Return the mark of a held stock with the date of its first purchase."""
    return f"{HELD_FLAG.id} since {since}"


def held_not_rated_text(ticker: str, reasons: Sequence[str]) -> str:
    """Return the notice of a run that could not rate a held stock; `reasons` are texts."""
    return f"You hold {ticker}, but it could not be rated: {', '.join(reasons).lower()}."


def broken_records_text(ticker: str) -> str:
    """Return the notice of a run about a stock whose purchases and sales do not add up."""
    return (
        f"The recorded purchases and sales of {ticker} do not add up, so it was not treated as "
        "held. Correct them in the portfolio."
    )


PORTFOLIO_FAILED_TEXT = (
    "The portfolio could not be read, so no stock was treated as held in this run."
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
