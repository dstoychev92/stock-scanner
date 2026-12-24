"""The history of one stock: its log entries with what happened after each of them."""

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import date

from stock_scanner.config import Settings
from stock_scanner.history.entry import LogEntry
from stock_scanner.history.outcomes import Outcome
from stock_scanner.market_calendar import MarketCalendar
from stock_scanner.track_record.outlooks import LoggedOutlook, logged_outlooks


@dataclass(frozen=True)
class HorizonOutcome:
    """What the price did after an entry, over one horizon.

    `decided_on` is the session at whose close it is known. `outcome` is None until then.
    """

    horizon: int
    decided_on: date
    outcome: Outcome | None


@dataclass(frozen=True)
class PastAssessment:
    """One entry, its outlook if it had an explanation, and the outcomes of all horizons."""

    entry: LogEntry
    outlook: LoggedOutlook | None
    outcomes: tuple[HorizonOutcome, ...]


def stock_history(
    entries: Sequence[LogEntry],
    outcomes: Iterable[Outcome],
    settings: Settings,
    calendar: MarketCalendar,
) -> list[PastAssessment]:
    """Return what was logged about a stock and what happened then, in the order of `entries`.

    Args:
        entries: All stored entries of the stock, those added last first.
        outcomes: Its stored outcomes.
        settings: Application settings.
        calendar: The sessions of the exchange.
    """
    known = list(outcomes)
    found = {(outcome.scan_date, outcome.horizon): outcome for outcome in known}
    in_log_order = sorted(entries, key=lambda entry: entry.id)
    outlooks = {
        outlook.entry.id: outlook
        for outlook in logged_outlooks(in_log_order, known, settings.track_record, calendar)
    }
    return [
        PastAssessment(
            entry,
            outlooks.get(entry.id),
            tuple(
                HorizonOutcome(
                    horizon,
                    calendar.session_after(entry.scan_date, horizon),
                    found.get((entry.scan_date, horizon)),
                )
                for horizon in settings.backtest.horizons
            ),
        )
        for entry in entries
    ]
