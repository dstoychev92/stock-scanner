"""Turns the alerts into JSON shapes."""

from collections.abc import Mapping

from stock_scanner.alerts import texts
from stock_scanner.alerts.after import After, AfterFigures, TriggerFigures
from stock_scanner.alerts.alert import LoggedAlert
from stock_scanner.alerts.definitions import (
    ACTION_NAMES,
    FACTS,
    LEVELS,
    TRIGGERS,
    AlertLevel,
    TriggerId,
)
from stock_scanner.alerts.view import AlertLog, CurrentAlerts, ShownAlert
from stock_scanner.api.schemas import (
    AlertActionOut,
    AlertAfterFiguresOut,
    AlertAfterOut,
    AlertCountsResponse,
    AlertFactOut,
    AlertGroupOut,
    AlertLogResponse,
    AlertOut,
    AlertRuleOut,
    AlertShortOut,
    AlertsNotCheckedForAllOut,
    AlertsNotCheckedOut,
    AlertsResponse,
    AlertTriggerFiguresOut,
    LoggedAlertOut,
)
from stock_scanner.config import Settings


def alerts_response(view: CurrentAlerts, settings: Settings) -> AlertsResponse:
    """Return everything that is current, with the rules."""
    return AlertsResponse(
        scan_date=view.scan_date,
        checked_on=view.checked_on,
        counts=counts_response(view.unseen),
        groups=[
            AlertGroupOut(
                level=level,
                name=description.name,
                description=description.description,
                alerts=[_alert(entry, settings) for entry in view.by_level[level]],
            )
            for level, description in LEVELS.items()
        ],
        market=None if view.market is None else _alert(view.market, settings),
        has_positions=view.has_positions,
        not_checked=[
            AlertsNotCheckedOut(
                ticker=entry.ticker,
                triggers=[texts.trigger_name(trigger, settings) for trigger in entry.triggers],
                reason=entry.reason,
            )
            for entry in view.not_checked
        ],
        not_checked_for_all=[
            AlertsNotCheckedForAllOut(
                triggers=[texts.trigger_name(trigger, settings) for trigger in entry.triggers],
                reason=entry.reason,
            )
            for entry in view.not_checked_for_all
        ],
        rules=[_rule(trigger, settings) for trigger in TRIGGERS],
        notice=view.notice,
        empty_text=view.empty_text,
        notes=view.notes,
    )


def counts_response(unseen: Mapping[AlertLevel, int]) -> AlertCountsResponse:
    """Return the number of alerts that are not marked as seen."""
    return AlertCountsResponse(unseen=sum(unseen.values()), by_level=dict(unseen))


def log_response(log: AlertLog, settings: Settings) -> AlertLogResponse:
    """Return the log with what the price did after each alert."""
    return AlertLogResponse(
        entries=[
            LoggedAlertOut(alert=_alert(entry, settings), after=[_after(own) for own in after])
            for entry, after in log.entries
        ],
        figures=[_trigger_figures(entry, settings) for entry in log.figures],
        empty_text=None if log.entries else texts.NO_LOG_TEXT,
        notes=log.notes,
    )


def short_alert(alert: LoggedAlert, settings: Settings) -> AlertShortOut:
    """Return an alert as it stands beside a position."""
    return AlertShortOut(
        id=alert.id,
        trigger=alert.trigger,
        name=texts.trigger_name(alert.trigger, settings),
        level=alert.level,
        happened_on=alert.happened_on,
        sentence=texts.alert_sentence(alert),
        is_seen=alert.seen_at is not None,
    )


def _alert(entry: ShownAlert, settings: Settings) -> AlertOut:
    alert, end = entry.alert, entry.alert.end
    return AlertOut(
        id=alert.id,
        ticker=alert.ticker,
        name=entry.name,
        position_id=entry.position_id,
        opened_on=alert.opened_on,
        trigger=alert.trigger,
        trigger_name=texts.trigger_name(alert.trigger, settings),
        kind=TRIGGERS[alert.trigger].kind,
        level=alert.level,
        happened_on=alert.happened_on,
        first_logged_on=alert.first_logged_on,
        sentence=entry.sentence,
        facts=[
            AlertFactOut(id=fact, name=FACTS[fact].name, kind=FACTS[fact].kind, value=value)
            for fact, value in alert.finding.facts.items()
        ],
        action=_action(alert.trigger),
        past=entry.past,
        is_current=alert.is_current,
        ended_on=None if end is None else end.day,
        end_reason=None if end is None else end.reason,
        end_text=None if end is None else texts.end_text(end),
        seen_at=alert.seen_at,
    )


def _action(trigger: TriggerId) -> AlertActionOut:
    entry = TRIGGERS[trigger]
    return AlertActionOut(
        kind=entry.action, name=ACTION_NAMES[entry.action], text=texts.suggestion_text(trigger)
    )


def _rule(trigger: TriggerId, settings: Settings) -> AlertRuleOut:
    entry = TRIGGERS[trigger]
    return AlertRuleOut(
        trigger=trigger,
        name=texts.trigger_name(trigger, settings),
        kind=entry.kind,
        level=entry.level,
        level_name=LEVELS[entry.level].name,
        occurrence=entry.occurrence,
        rule=texts.rule_text(trigger, settings),
        duration=texts.duration_text(trigger, settings),
        action=_action(trigger),
    )


def _after(entry: After) -> AlertAfterOut:
    return AlertAfterOut(
        sessions=entry.sessions,
        date=entry.day,
        change=entry.change,
        text=texts.unknown_change_text(entry.is_waiting) if entry.change is None else None,
    )


def _trigger_figures(entry: TriggerFigures, settings: Settings) -> AlertTriggerFiguresOut:
    return AlertTriggerFiguresOut(
        trigger=entry.trigger,
        name=texts.trigger_name(entry.trigger, settings),
        alerts=entry.alerts,
        after=[_figures(own, settings) for own in entry.after],
    )


def _figures(entry: AfterFigures, settings: Settings) -> AlertAfterFiguresOut:
    few = None if entry.enough_alerts else texts.few_alerts_text(settings.alerts.min_alerts)
    return AlertAfterFiguresOut(
        sessions=entry.sessions,
        known=entry.known,
        mean_change=entry.mean_change,
        median_change=entry.median_change,
        fell_share=entry.fell_share,
        enough_alerts=entry.enough_alerts,
        few_text=few,
    )
