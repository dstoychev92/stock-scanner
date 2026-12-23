"""What the user is told about the history log and the outcomes."""

from stock_scanner.history.entry import NOT_IN_SCAN
from stock_scanner.history.outcomes import Outcome, OutcomeState, UnavailableReason
from stock_scanner.numeric import rounded
from stock_scanner.scan import EXCLUSION_TEXTS

NOT_WRITTEN_TEXT = "No explanation was written."
WAITING_TEXT = "not known yet"
LATE_TEXT = "LOGGED LATE"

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


def outcome_text(outcome: Outcome) -> str:
    """Return what happened after an entry, without the horizon."""
    if outcome.state == OutcomeState.UNAVAILABLE:
        return f"will stay unknown, {_REASON_TEXTS[outcome.reason]}"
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
