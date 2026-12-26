"""Decides what the log of alerts gets: what is new, what is over, and what is not repeated.

Pure functions on what the rules found and what is logged. The same scan can be checked any number
of times: only the first time adds something.
"""

from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date
from math import isclose

from stock_scanner.alerts.alert import (
    RECORD_REASONS,
    AlertEnd,
    CheckedRule,
    EndReason,
    Finding,
    LoggedAlert,
)
from stock_scanner.alerts.definitions import TRIGGERS, FactId, Occurrence, TriggerId
from stock_scanner.config import AlertSettings
from stock_scanner.market_calendar import MarketCalendar

# Two levels that differ by less are the same one, computed again.
_SAME_LEVEL = 1e-6


@dataclass(frozen=True)
class NewAlert:
    """A finding to log; `end` is set if it is over already, as an event of long ago is."""

    finding: Finding
    end: AlertEnd | None = None


@dataclass
class Changes:
    """What a check adds to the log: new alerts, and the ends of logged ones by their id."""

    new: list[NewAlert] = field(default_factory=list)
    ended: dict[int, AlertEnd] = field(default_factory=dict)


@dataclass(frozen=True)
class CheckContext:
    """What the decisions about one position depend on besides its alerts.

    Attributes:
        scan_date: The date of the scan.
        last_checked: That of the last check of the position; None if this is the first.
        purchases: The ids of the purchases of the position, the newest last; empty for the market.
        records_changed: Whether the user has just changed a record or decided about a split, so
            that a level can be another one now.
        calendar: The sessions of the exchange.
        settings: How long events are current, and when an alert is repeated.
    """

    scan_date: date
    last_checked: date | None
    purchases: Sequence[int]
    records_changed: bool
    calendar: MarketCalendar
    settings: AlertSettings

    def sessions_apart(self, one: date, other: date) -> int:
        """Return how many sessions one session is from another, in either direction."""
        first, last = sorted((one, other))
        return len(self.calendar.sessions_between(first, last)) - 1

    def is_repeat(self, earlier: date, day: date) -> bool:
        """Return whether a day is too close to that of an earlier alert to log another one."""
        return self.sessions_apart(earlier, day) <= self.settings.repeat_after_sessions


def decide(
    rules: Mapping[TriggerId, CheckedRule], logged: Collection[LoggedAlert], context: CheckContext
) -> Changes:
    """Return what the check of an open position, or of the market, adds to the log.

    Args:
        rules: What came of the rules.
        logged: All alerts of the position, also those that are over.
        context: The scan, the purchases and the settings.
    """
    changes = Changes()
    for trigger, rule in rules.items():
        own = [alert for alert in logged if alert.trigger == trigger]
        entry = TRIGGERS[trigger]
        if entry.occurrence is Occurrence.CONDITION:
            _decide_condition(rule, own, context, changes)
        elif entry.stays:
            _decide_staying_event(rule, own, context, changes)
        else:
            _decide_event(rule, own, context, changes)
    return changes


def end_all(logged: Collection[LoggedAlert], end: AlertEnd) -> Changes:
    """Return the end of every alert that is still current."""
    return Changes(ended={alert.id: end for alert in logged if alert.is_current})


def _decide_condition(
    rule: CheckedRule, own: Sequence[LoggedAlert], context: CheckContext, changes: Changes
) -> None:
    """End conditions that no longer hold, and log new ones.

    One that ended and came back too soon is logged as soon as the time has passed, if it still
    holds then. So the day of the scan is compared, not the day on which it came back.
    """
    found = {finding.sign: finding for finding in rule.findings}
    over = AlertEnd(context.scan_date, EndReason.CONDITION_ENDED)
    for alert in own:
        if not alert.is_current:
            continue
        sign = alert.finding.sign
        finding = found.get(sign)
        if finding is None:
            if rule.not_checked is None:
                changes.ended[alert.id] = over
        elif context.last_checked is not None and finding.happened_on > max(
            context.last_checked, alert.happened_on
        ):
            # It began after the last check, so the one that held then ended in between.
            changes.ended[alert.id] = over
        else:
            del found[sign]
    for finding in found.values():
        if not any(
            context.is_repeat(alert.happened_on, context.scan_date)
            for alert in _counting(own)
            if alert.finding.sign == finding.sign
        ):
            changes.new.append(NewAlert(finding))


def _decide_event(
    rule: CheckedRule, own: Sequence[LoggedAlert], context: CheckContext, changes: Changes
) -> None:
    """Let events age, and log the new ones that are not too close to a logged one.

    Where each occurrence counts, only the same day is not logged again.
    """
    for alert in own:
        if alert.is_current and (end := _aged(alert.happened_on, context)) is not None:
            changes.ended[alert.id] = end
    days = [alert.happened_on for alert in _counting(own)]

    def is_logged(finding: Finding) -> bool:
        day = finding.happened_on
        if TRIGGERS[finding.trigger].each_counts:
            return day in days
        return any(context.is_repeat(earlier, day) for earlier in days)

    for finding in rule.findings:
        if not is_logged(finding):
            days.append(finding.happened_on)
            changes.new.append(NewAlert(finding, _aged(finding.happened_on, context)))


def _decide_staying_event(
    rule: CheckedRule, own: Sequence[LoggedAlert], context: CheckContext, changes: Changes
) -> None:
    """Log what happened to the newest purchase; it stays, unless its records turn out wrong.

    What happened to an earlier purchase of the position stays too: a further purchase does not
    undo it.
    """
    finding = next(iter(rule.findings), None)
    unfounded = AlertEnd(context.scan_date, EndReason.NO_BASIS)
    counting = _counting(own)
    for alert in own:
        if not alert.is_current:
            continue
        purchase = alert.finding.purchase_id
        if purchase not in context.purchases:
            changes.ended[alert.id] = unfounded
        elif purchase != context.purchases[-1] or rule.not_checked is not None:
            continue
        elif finding is None or not _is_same(alert.finding, finding, context):
            changes.ended[alert.id] = unfounded
        else:
            return
    days = [alert.happened_on for alert in counting if alert.id not in changes.ended]
    if finding is not None and not any(context.is_repeat(day, finding.happened_on) for day in days):
        changes.new.append(NewAlert(finding))


def _is_same(logged: Finding, found: Finding, context: CheckContext) -> bool:
    if logged.happened_on != found.happened_on:
        return False
    if not context.records_changed or FactId.LEVEL not in found.facts:
        return True
    levels = (float(finding.facts[FactId.LEVEL]) for finding in (logged, found))
    return isclose(*levels, rel_tol=_SAME_LEVEL)


def _counting(own: Sequence[LoggedAlert]) -> list[LoggedAlert]:
    """Return the alerts that keep the same one from being logged again soon."""
    return [alert for alert in own if alert.end is None or alert.end.reason not in RECORD_REASONS]


def _aged(happened_on: date, context: CheckContext) -> AlertEnd | None:
    """Return the end of an event that is too long ago to be current; None if it is not."""
    sessions = context.settings.event_sessions
    if context.sessions_apart(happened_on, context.scan_date) <= sessions:
        return None
    return AlertEnd(context.calendar.session_after(happened_on, sessions + 1), EndReason.AGED)
