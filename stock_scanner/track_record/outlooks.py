"""Every logged outlook, how it ended and whether it counts. Pure functions."""

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import date
from enum import StrEnum

from stock_scanner.config import TrackRecordSettings
from stock_scanner.history.entry import LogEntry
from stock_scanner.history.outcomes import Outcome, OutcomeState, direction_came_true
from stock_scanner.market_calendar import MarketCalendar
from stock_scanner.track_record.cases import logged_late, model_outlooks, outlook_horizon


class OutlookState(StrEnum):
    """How an outlook ended."""

    WAITING = "waiting"
    CAME_TRUE = "came_true"
    NOT_TRUE = "not_true"
    UNAVAILABLE = "unavailable"


class NotCounted(StrEnum):
    """Why an outlook does not count for an AI model."""

    SAMPLE = "sample"
    LATE = "late"
    REPEATED = "repeated"


@dataclass(frozen=True)
class LoggedOutlook:
    """The outlook of a log entry.

    Attributes:
        entry: The entry; it has an explanation.
        decided_on: The session at whose close the outlook is decided.
        state: How it ended.
        outcome: What the price did; None while it is not known.
        not_counted: Why it does not count for an AI model; None if it does.
    """

    entry: LogEntry
    decided_on: date
    state: OutlookState
    outcome: Outcome | None
    not_counted: NotCounted | None


def logged_outlooks(
    entries: Sequence[LogEntry],
    outcomes: Iterable[Outcome],
    settings: TrackRecordSettings,
    calendar: MarketCalendar,
) -> list[LoggedOutlook]:
    """Return the outlook of every explained entry, those of the newest scan date first.

    Args:
        entries: Stored entries of one track in the order of the log. For the stocks and scan
            dates among them they must be complete, or a repetition could seem to count.
        outcomes: The stored outcomes.
        settings: When an entry is late.
        calendar: The sessions of the exchange.
    """
    found = {(entry.ticker, entry.scan_date, entry.horizon): entry for entry in outcomes}
    counted = {entry.id for entry in model_outlooks(entries, settings, calendar)}

    def not_counted(entry: LogEntry) -> NotCounted | None:
        if entry.id in counted:
            return None
        if entry.explanation.is_sample:
            return NotCounted.SAMPLE
        return NotCounted.LATE if logged_late(entry, settings, calendar) else NotCounted.REPEATED

    outlooks = []
    for entry in entries:
        if entry.explanation is None:
            continue
        horizon = outlook_horizon(entry)
        outcome = found.get((entry.ticker, entry.scan_date, horizon))
        outlooks.append(
            LoggedOutlook(
                entry=entry,
                decided_on=calendar.session_after(entry.scan_date, horizon),
                state=_state(entry, outcome),
                outcome=outcome,
                not_counted=not_counted(entry),
            )
        )
    return sorted(outlooks, key=lambda item: (item.entry.scan_date, item.entry.id), reverse=True)


def _state(entry: LogEntry, outcome: Outcome | None) -> OutlookState:
    if outcome is None:
        return OutlookState.WAITING
    if outcome.state == OutcomeState.UNAVAILABLE:
        return OutlookState.UNAVAILABLE
    direction = entry.explanation.content.outlook.direction
    came_true = direction_came_true(direction, outcome.return_percent)
    return OutlookState.CAME_TRUE if came_true else OutlookState.NOT_TRUE
