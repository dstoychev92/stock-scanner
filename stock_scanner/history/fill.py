"""Finds out what the price did after the logged scan dates, once the horizons have passed."""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime
from itertools import groupby

from stock_scanner.config import Settings
from stock_scanner.history.outcomes import DueOutcome, OutcomeState, find_outcome
from stock_scanner.market_calendar import MarketCalendar
from stock_scanner.prices.adjust import adjusted_bars
from stock_scanner.prices.store import PriceStore
from stock_scanner.storage.history_store import HistoryStore


@dataclass(frozen=True)
class FillReport:
    """What one run found out: outcomes that are known now, and those that never will be."""

    known: int
    unavailable: int


def awaited_outcomes(
    store: HistoryStore, settings: Settings, calendar: MarketCalendar
) -> list[DueOutcome]:
    """Return every outcome that the log still waits for, whether its day has come or not."""
    waiting = store.without_outcome(settings.backtest.horizons)
    targets = {
        (day, horizon): calendar.session_after(day, horizon)
        for day, horizon in {(day, horizon) for _, day, horizon in waiting}
    }
    return [
        DueOutcome(ticker, day, horizon, targets[day, horizon]) for ticker, day, horizon in waiting
    ]


def fill_outcomes(
    awaited: Sequence[DueOutcome],
    store: HistoryStore,
    prices: PriceStore,
    settings: Settings,
    calendar: MarketCalendar,
    moment: datetime,
) -> FillReport:
    """Store the outcomes that the cached prices decide.

    An outcome is known once the stock has a bar on the scan date and on the target session.
    If one of them is missing although the index has bars for `[history] give_up_sessions`
    sessions after the target, it is stored as unavailable.

    Args:
        awaited: The result of `awaited_outcomes`.
        store: Where outcomes are kept.
        prices: The price cache; only the stocks with something to decide are read from it.
        settings: Application settings.
        calendar: The sessions of the exchange.
        moment: The current time.
    """
    newest = {ticker: status.last_date for ticker, status in prices.statuses().items()}
    market_day = newest.get(settings.universe.benchmark)
    hopeless_from = (
        None
        if market_day is None
        else calendar.session_before(market_day, settings.history.give_up_sessions)
    )

    def hopeless(target: date) -> bool:
        return hopeless_from is not None and target <= hopeless_from

    due = [
        entry
        for entry in awaited
        if hopeless(entry.target_date)
        or ((last := newest.get(entry.ticker)) is not None and entry.target_date <= last)
    ]
    outcomes = []
    for ticker, group in groupby(sorted(due, key=lambda e: e.ticker), key=lambda e: e.ticker):
        # The whole history: a part of it cannot be adjusted.
        closes = adjusted_bars(prices.load_bars(ticker))["close"]
        outcomes += [
            outcome
            for entry in group
            if (outcome := find_outcome(entry, closes, moment, give_up=hopeless(entry.target_date)))
        ]
    store.add_outcomes(outcomes)
    known = sum(outcome.state == OutcomeState.KNOWN for outcome in outcomes)
    return FillReport(known, len(outcomes) - known)
