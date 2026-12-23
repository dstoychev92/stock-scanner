"""Which earlier log entries of a stock its next explanation is given."""

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date

from stock_scanner.history.entry import LogEntry
from stock_scanner.history.outcomes import Outcome, OutcomeState
from stock_scanner.storage.history_store import HistoryStore


@dataclass(frozen=True)
class PastEntry:
    """An earlier entry, and how its outlook ended if that was known on the later date."""

    entry: LogEntry
    outcome: Outcome | None


def past_entries(
    store: HistoryStore, ticker: str, scan_date: date, limit: int
) -> tuple[PastEntry, ...]:
    """Return the newest entries of a stock from before a scan date; see `select_past`."""
    return select_past(
        store.entries(ticker, before=scan_date), store.outcomes(ticker), scan_date, limit
    )


def select_past(
    entries: Iterable[LogEntry], outcomes: Iterable[Outcome], scan_date: date, limit: int
) -> tuple[PastEntry, ...]:
    """Return the entries that were known on a scan date, the newest first.

    Entries of the scan date itself never count, so logging a day does not change what an
    explanation of that day is given. Of several entries of one day only the last counts, or
    repeated runs of a day would crowd out the days before.

    Args:
        entries: Entries of one stock, the last one added first.
        outcomes: Outcomes of the same stock. One that was decided after the scan date is
            left out.
        scan_date: The date of the explanation.
        limit: The most entries to return.
    """
    by_day: dict[date, LogEntry] = {}
    for entry in entries:
        if entry.scan_date < scan_date:
            by_day.setdefault(entry.scan_date, entry)
    known = {
        (outcome.scan_date, outcome.horizon): outcome
        for outcome in outcomes
        if outcome.state == OutcomeState.KNOWN and outcome.target_date <= scan_date
    }
    newest = sorted(by_day.values(), key=lambda entry: entry.scan_date, reverse=True)[:limit]
    return tuple(PastEntry(entry, _outcome_of(entry, known)) for entry in newest)


def _outcome_of(entry: LogEntry, known: dict[tuple[date, int], Outcome]) -> Outcome | None:
    if entry.explanation is None:
        return None
    return known.get((entry.scan_date, entry.explanation.content.outlook.horizon_sessions))
