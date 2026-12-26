"""What the price did after the alerts. Computed when it is read; nothing is stored.

It says how useful the triggers were, without a conclusion. The returns follow the rules of the
history log (`history/outcomes.py`).
"""

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime
from statistics import fmean, median

import pandas as pd

from stock_scanner.alerts.alert import EndReason, LoggedAlert
from stock_scanner.alerts.definitions import TriggerId
from stock_scanner.config import Settings
from stock_scanner.history.outcomes import DueOutcome, find_outcome, is_gain
from stock_scanner.market_calendar import MarketCalendar


@dataclass(frozen=True)
class After:
    """What the price did up to some sessions after an alert.

    Attributes:
        sessions: How many.
        day: The session at the end.
        change: The change of the close as a fraction; None if it is not known.
        is_waiting: Whether it will be known later; else a price is missing for good.
    """

    sessions: int
    day: date
    change: float | None
    is_waiting: bool


@dataclass(frozen=True)
class AfterFigures:
    """What followed the alerts of a trigger; changes and shares are fractions.

    Attributes:
        sessions: How many sessions after them.
        known: The number of alerts whose change is known.
        mean_change: None without any, like the next two.
        median_change: The middle change.
        fell_share: The share after which the price was lower.
        enough_alerts: Whether they are enough to judge by.
    """

    sessions: int
    known: int
    mean_change: float | None
    median_change: float | None
    fell_share: float | None
    enough_alerts: bool


@dataclass(frozen=True)
class TriggerFigures:
    """The alerts of a trigger, how many there were, and what followed."""

    trigger: TriggerId
    alerts: int
    after: tuple[AfterFigures, ...]


def changes_after(
    alert: LoggedAlert,
    closes: pd.Series,
    market_day: date | None,
    moment: datetime,
    calendar: MarketCalendar,
    settings: Settings,
) -> tuple[After, ...]:
    """Return what the price did after an alert, for each of the spans of the settings.

    Args:
        alert: The alert.
        closes: The adjusted closes of the stock, or of the index for an alert about the market.
        market_day: The newest session with a price of the index; None without any.
        moment: The current time.
        calendar: The sessions of the exchange.
        settings: Application settings.
    """
    day = alert.happened_on
    result = []
    for sessions in settings.alerts.after_sessions:
        end = calendar.session_after(day, sessions)
        # A price can come late, but not later than so many sessions after its day.
        late = calendar.session_after(end, settings.history.give_up_sessions)
        due = DueOutcome(alert.ticker or "", day, sessions, end)
        give_up = market_day is not None and late <= market_day
        found = find_outcome(due, closes, moment, give_up=give_up and not closes.empty)
        change = None if found is None or found.return_percent is None else found.return_percent
        result.append(
            After(sessions, end, None if change is None else change / 100, is_waiting=not give_up)
        )
    return tuple(result)


def trigger_figures(
    log: Iterable[tuple[LoggedAlert, Sequence[After]]], settings: Settings
) -> list[TriggerFigures]:
    """Return what followed the alerts of each trigger, in the order of the registry.

    An alert whose records were corrected does not count, and one that was logged twice for the
    same day counts once.
    """
    counted: dict[tuple[object, ...], tuple[LoggedAlert, Sequence[After]]] = {}
    for alert, after in log:
        if alert.end is None or alert.end.reason is not EndReason.NO_BASIS:
            key = alert.ticker, alert.trigger, alert.finding.sign, alert.happened_on
            counted[key] = alert, after
    by_trigger: Mapping[TriggerId, list[Sequence[After]]] = {
        trigger: [after for alert, after in counted.values() if alert.trigger == trigger]
        for trigger in TriggerId
    }
    return [
        TriggerFigures(
            trigger,
            len(entries),
            tuple(
                _figures(sessions, [after[place].change for after in entries], settings)
                for place, sessions in enumerate(settings.alerts.after_sessions)
            ),
        )
        for trigger, entries in by_trigger.items()
        if entries
    ]


def _figures(sessions: int, changes: Iterable[float | None], settings: Settings) -> AfterFigures:
    known = [change for change in changes if change is not None]
    enough = len(known) >= settings.alerts.min_alerts
    if not known:
        return AfterFigures(sessions, 0, None, None, None, enough)
    fell = fmean(bool(is_gain(-change)) for change in known)
    return AfterFigures(sessions, len(known), fmean(known), median(known), fell, enough)
