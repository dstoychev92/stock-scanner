"""What the user is told about the history log and the outcomes."""

from stock_scanner.config import Settings
from stock_scanner.history.entry import NOT_IN_SCAN, LogEntry, LogSource
from stock_scanner.history.outcomes import Outcome, OutcomeState, UnavailableReason
from stock_scanner.numeric import rounded
from stock_scanner.scan import EXCLUSION_TEXTS

SOURCE_NAMES = {
    LogSource.DAILY_RUN: "From a daily run",
    LogSource.CHECK_ON_DEMAND: "From a check on demand",
}
# Marks the entries that do not come from a daily run.
SOURCE_MARKS = {LogSource.CHECK_ON_DEMAND: "CHECK"}
# Why a daily run logged a stock.
TOP_NAME = "top stock"
HELD_NAME = "held"
TRACKED_NAME = "tracked"
NOT_WRITTEN_TEXT = "No explanation was written."
WAITING_TEXT = "not known yet"

_REASON_TEXTS = {
    UnavailableReason.NO_START_PRICE: "there is no price for the day of the entry",
    UnavailableReason.PRICES_ENDED: "the prices end before that day, the stock may have stopped "
    "trading",
    UnavailableReason.NO_END_PRICE: "there is no price for that day",
}


def exclusion_text(reason: str) -> str:
    """Return why a logged stock had no rating."""
    if reason == NOT_IN_SCAN:
        return "Not among the scanned stocks"
    return EXCLUSION_TEXTS[reason]


def group_text(entry: LogEntry) -> str:
    """Return why a stock was logged."""
    if entry.source == LogSource.CHECK_ON_DEMAND:
        return "checked on demand"
    if entry.held_only:
        return HELD_NAME
    reason = TOP_NAME if entry.top_group else TRACKED_NAME
    return f"{reason}, {HELD_NAME}" if entry.held else reason


def nothing_logged_text(settings: Settings) -> str:
    """Return why the log may have nothing about a stock."""
    return (
        "Nothing is logged about this stock yet. A scan run logs the top "
        f"{settings.company.enrich.top} stocks of each strategy and the stocks you hold, and goes "
        f"on logging a top stock for {settings.history.track_sessions} sessions after it was last "
        "one. A check on demand is logged once it is written."
    )


def unavailable_text(reason: UnavailableReason) -> str:
    """Return that and why an outcome will never be known."""
    return f"will stay unknown, {_REASON_TEXTS[reason]}"


def outcome_text(outcome: Outcome) -> str:
    """Return what happened after an entry, without the horizon."""
    if outcome.state == OutcomeState.UNAVAILABLE:
        return unavailable_text(outcome.reason)
    return f"{rounded(outcome.return_percent, 2):+.2f}% by {outcome.target_date}"


def log_failed_text(problem: str) -> str:
    """Return the notice of a run whose results could not be logged."""
    return f"The history log could not be written. Reason: {problem}."


def outcomes_failed_text(problem: str) -> str:
    """Return the notice of a run that could not look up what happened after earlier entries."""
    return (
        "What happened after earlier entries of the history log could not be filled in. The next "
        f"run tries again. Reason: {problem}."
    )
