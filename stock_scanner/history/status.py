"""How much is in the history log, and what it still waits for."""

from collections import Counter
from dataclasses import dataclass
from datetime import date

from stock_scanner.config import Settings
from stock_scanner.history.entry import LogSource, Track
from stock_scanner.history.fill import awaited_outcomes
from stock_scanner.history.outcomes import OutcomeState
from stock_scanner.history.record import tracked_stocks
from stock_scanner.market_calendar import MarketCalendar
from stock_scanner.storage.history_store import HistoryStore
from stock_scanner.track_record.cases import late_outlooks


@dataclass(frozen=True)
class HorizonStatus:
    """The outcomes of one horizon, one per stock and scan date.

    `next_due` is the earliest session at whose close a waiting one is decided; None if none
    waits. It is in the past if the price for it has not come yet.
    """

    horizon: int
    known: int
    unavailable: int
    waiting: int
    next_due: date | None


@dataclass(frozen=True)
class HistoryStatus:
    """The state of the log.

    Attributes:
        entries: Number of entries.
        scan_date: The newest scan date that a daily run logged; None if there is none.
        top: Top stocks on that date.
        held: Stocks that were logged on that date only because the user held them.
        tracked: Other stocks that are tracked on that date.
        late_outlooks: Outlooks of AI models that do not count because they were logged late.
        horizons: The outcomes per horizon.
    """

    entries: int
    scan_date: date | None
    top: int
    held: int
    tracked: int
    late_outlooks: int
    horizons: tuple[HorizonStatus, ...]


def history_status(
    store: HistoryStore, settings: Settings, calendar: MarketCalendar
) -> HistoryStatus:
    """Return the state of the log of the main track."""
    day = store.latest_scan_date(LogSource.DAILY_RUN)
    top, held, tracked = 0, 0, 0
    if day is not None:
        newest = store.newest_entries(day, LogSource.DAILY_RUN, Track.MAIN)
        top = sum(entry.top_group for entry in newest.values())
        held = sum(entry.held_only for entry in newest.values())
        tracked = len(tracked_stocks(store, day, settings, calendar, Track.MAIN)) - top
    stored = Counter((outcome.horizon, outcome.state) for outcome in store.outcomes())
    awaited = awaited_outcomes(store, settings, calendar)
    horizons = []
    for horizon in settings.backtest.horizons:
        targets = [entry.target_date for entry in awaited if entry.horizon == horizon]
        horizons.append(
            HorizonStatus(
                horizon=horizon,
                known=stored[horizon, OutcomeState.KNOWN],
                unavailable=stored[horizon, OutcomeState.UNAVAILABLE],
                waiting=len(targets),
                next_due=min(targets, default=None),
            )
        )
    late = late_outlooks(store.explained_entries(Track.MAIN), settings.track_record, calendar)
    return HistoryStatus(store.entry_count(), day, top, held, tracked, len(late), tuple(horizons))
