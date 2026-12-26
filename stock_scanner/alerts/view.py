"""The alerts as they are shown. Computes and stores nothing about a position: see `evaluate.py`."""

from collections import defaultdict
from collections.abc import Collection, Mapping
from contextlib import closing
from dataclasses import dataclass, field
from datetime import date, datetime

import pandas as pd

from stock_scanner.alerts import texts
from stock_scanner.alerts.after import After, TriggerFigures, changes_after, trigger_figures
from stock_scanner.alerts.alert import LoggedAlert
from stock_scanner.alerts.definitions import AlertLevel, TriggerId
from stock_scanner.backtest.subjects import Subject, SubjectKind
from stock_scanner.backtest.texts import sign_past_line
from stock_scanner.config import Settings
from stock_scanner.market_calendar import MarketCalendar
from stock_scanner.portfolio.held import held_stocks
from stock_scanner.prices.adjust import adjusted_bars
from stock_scanner.prices.store import PriceStore
from stock_scanner.storage.alert_store import AlertStore
from stock_scanner.storage.app_store import AppStore


class UnknownAlertError(Exception):
    """There is no alert with this id."""


@dataclass(frozen=True)
class ShownAlert:
    """An alert with what is shown beside it.

    Attributes:
        alert: The alert.
        name: The company name in the newest scan; the ticker without one, or the market.
        position_id: The id of its position now; None for the market, and if it was changed.
        past: What followed its warning sign in the past; None for any other alert.
    """

    alert: LoggedAlert
    name: str
    position_id: int | None
    past: str | None

    @property
    def sentence(self) -> str:
        """What happened, in words."""
        return texts.alert_sentence(self.alert)


@dataclass(frozen=True)
class NotChecked:
    """Rules that could not be checked for a stock, and the reason that they share."""

    ticker: str
    triggers: tuple[TriggerId, ...]
    reason: str


@dataclass(frozen=True)
class NotCheckedForAll:
    """Rules that could not be checked for any of several stocks, and the reason they share."""

    triggers: tuple[TriggerId, ...]
    reason: str


@dataclass(frozen=True)
class CurrentAlerts:
    """What is current.

    Attributes:
        scan_date: The date of the newest scan; None without one.
        checked_on: The scan that the positions were last checked with, the oldest one if they
            differ; None if none is open or none was checked.
        has_positions: Whether a position is open.
        by_level: The alerts about stocks, the most serious level first.
        market: The alert about the market; None if there is none. It is in no level above.
        unseen: How many alerts per level the user has not marked as seen, that about the market
            included.
        not_checked: The rules that could not be checked for single stocks.
        not_checked_for_all: Those that could not be checked for any stock, for one reason. They
            are not in `not_checked`. Empty with a single position.
        notice: That a newer scan was not checked yet; None if all is up to date.
    """

    scan_date: date | None = None
    checked_on: date | None = None
    has_positions: bool = False
    by_level: Mapping[AlertLevel, tuple[ShownAlert, ...]] = field(
        default_factory=lambda: dict.fromkeys(AlertLevel, ())
    )
    market: ShownAlert | None = None
    unseen: Mapping[AlertLevel, int] = field(default_factory=lambda: dict.fromkeys(AlertLevel, 0))
    not_checked: tuple[NotChecked, ...] = ()
    not_checked_for_all: tuple[NotCheckedForAll, ...] = ()
    notice: str | None = None

    @property
    def empty_text(self) -> str | None:
        """Why there is no alert at all; None if there is one."""
        if self.market is not None or any(self.by_level.values()):
            return None
        return texts.NO_ALERTS_TEXT if self.has_positions else texts.NOTHING_HELD_TEXT

    @property
    def notes(self) -> list[str]:
        """What every display must show."""
        return texts.alert_notes(self.checked_on)


@dataclass(frozen=True)
class AlertLog:
    """The log, the newest alerts first, with what the price did after each.

    Attributes:
        entries: The alerts.
        figures: What followed them, by trigger.
        checked_on: As in `CurrentAlerts`.
    """

    entries: tuple[tuple[ShownAlert, tuple[After, ...]], ...] = ()
    figures: tuple[TriggerFigures, ...] = ()
    checked_on: date | None = None

    @property
    def notes(self) -> list[str]:
        """What every display must show."""
        return texts.log_notes(self.checked_on)


def current_alerts(settings: Settings) -> CurrentAlerts:
    """Return everything that is current."""
    with closing(AppStore(settings.storage.app_db)) as scans:
        run = scans.find_run()
        scan_date = None if run is None else run.scan_date
        # A file is only created by the first record of the user.
        if not settings.storage.portfolio_db.exists():
            return CurrentAlerts(scan_date=scan_date)
        with closing(AlertStore(settings.storage.portfolio_db)) as store:
            alerts, unseen, checks = store.current(), store.unseen(), store.checks()
            shown = _shown(alerts, scans, store, settings)
    held = held_stocks(settings).since
    days = [None if (check := checks.get(ticker)) is None else check.scan_date for ticker in held]
    checked_on = min((day for day in days if day is not None), default=None)
    left = {ticker: check.not_checked for ticker, check in checks.items() if ticker is not None}
    shared = _shared_reasons(left)
    is_outdated = scan_date is not None and any(day != scan_date for day in days)
    return CurrentAlerts(
        scan_date=scan_date,
        checked_on=checked_on,
        has_positions=bool(held),
        by_level={
            level: tuple(
                entry
                for entry in shown
                if entry.alert.level is level and entry.alert.ticker is not None
            )
            for level in AlertLevel
        },
        market=next((entry for entry in shown if entry.alert.ticker is None), None),
        unseen=unseen,
        not_checked=tuple(
            NotChecked(ticker, tuple(triggers), reason)
            for ticker, own in left.items()
            for reason, triggers in _by_reason(
                [(trigger, reason) for trigger, reason in own if trigger not in shared]
            ).items()
        ),
        not_checked_for_all=tuple(
            NotCheckedForAll(tuple(triggers), reason)
            for reason, triggers in _by_reason(shared.items()).items()
        ),
        notice=texts.outdated_text(None if None in days else checked_on, scan_date)
        if is_outdated and scan_date is not None
        else None,
    )


def unseen_counts(settings: Settings) -> Mapping[AlertLevel, int]:
    """Return how many current alerts per level are not marked as seen. Reads nothing else."""
    if not settings.storage.portfolio_db.exists():
        return dict.fromkeys(AlertLevel, 0)
    with closing(AlertStore(settings.storage.portfolio_db)) as store:
        return store.unseen()


def alerts_by_position(settings: Settings) -> dict[tuple[str, date], list[LoggedAlert]]:
    """Return the current alerts of every position, by its stock and opening day."""
    if not settings.storage.portfolio_db.exists():
        return {}
    with closing(AlertStore(settings.storage.portfolio_db)) as store:
        alerts = sorted(store.current(), key=lambda alert: alert.order)
    found: dict[tuple[str, date], list[LoggedAlert]] = defaultdict(list)
    for alert in alerts:
        if alert.ticker is not None and alert.opened_on is not None:
            found[alert.ticker, alert.opened_on].append(alert)
    return dict(found)


def alert_log(
    settings: Settings, moment: datetime, tickers: Collection[str] | None = None
) -> AlertLog:
    """Return the log, or that of some stocks, with what the cached prices did after each alert."""
    if not settings.storage.portfolio_db.exists():
        return AlertLog()
    with (
        closing(AppStore(settings.storage.app_db)) as scans,
        closing(AlertStore(settings.storage.portfolio_db)) as store,
    ):
        alerts = store.alerts(tickers)
        shown = _shown(alerts, scans, store, settings)
        checks = [check.scan_date for ticker, check in store.checks().items() if ticker]
    calendar = MarketCalendar(settings.market)
    benchmark = settings.universe.benchmark
    names = {entry.alert.ticker or benchmark for entry in shown}
    with closing(PriceStore(settings.storage.price_db)) as prices:
        closes = {name: _closes(prices, name) for name in names}
        index = closes[benchmark] if benchmark in closes else _closes(prices, benchmark)
    market_day = None if index.empty else index.index[-1].date()
    entries = [
        (
            entry,
            changes_after(
                entry.alert,
                closes[entry.alert.ticker or benchmark],
                market_day,
                moment,
                calendar,
                settings,
            ),
        )
        for entry in shown
    ]
    figures = trigger_figures([(entry.alert, after) for entry, after in entries], settings)
    entries.sort(key=lambda pair: (pair[0].alert.happened_on, pair[0].alert.id), reverse=True)
    return AlertLog(tuple(entries), tuple(figures), min(checks, default=None))


def mark_seen(alert_id: int, settings: Settings, moment: datetime) -> None:
    """Mark an alert as seen; it then no longer counts as unseen.

    Raises:
        UnknownAlertError: If there is no such alert.
    """
    with closing(_store_with(alert_id, settings)) as store, store.alone():
        store.mark_seen([alert_id], moment)


def mark_unseen(alert_id: int, settings: Settings) -> None:
    """Take the mark of an alert away.

    Raises:
        UnknownAlertError: If there is no such alert.
    """
    with closing(_store_with(alert_id, settings)) as store, store.alone():
        store.mark_unseen(alert_id)


def mark_all_seen(settings: Settings, moment: datetime) -> None:
    """Mark every current alert as seen."""
    if not settings.storage.portfolio_db.exists():
        return
    with closing(AlertStore(settings.storage.portfolio_db)) as store, store.alone():
        store.mark_seen([alert.id for alert in store.current()], moment)


def _store_with(alert_id: int, settings: Settings) -> AlertStore:
    """Open the store and make sure that it has an alert."""
    if settings.storage.portfolio_db.exists():
        store = AlertStore(settings.storage.portfolio_db)
        if store.has_alert(alert_id):
            return store
        store.close()
    raise UnknownAlertError(f"There is no alert {alert_id}.")


def _shown(
    alerts: Collection[LoggedAlert], scans: AppStore, store: AlertStore, settings: Settings
) -> list[ShownAlert]:
    """Add names, positions and what followed the warning signs, in the order of display."""
    run = scans.find_run()
    names = {}
    for ticker in {alert.ticker for alert in alerts if alert.ticker is not None}:
        stock = None if run is None else scans.stock(run.id, ticker)
        names[ticker] = ticker if stock is None else stock.name
    positions = store.position_ids()
    past = _past_texts({alert.finding.sign for alert in alerts} - {None}, scans, settings)
    return [
        ShownAlert(
            alert=alert,
            name=texts.MARKET_NAME if alert.ticker is None else names[alert.ticker],
            position_id=None
            if alert.ticker is None or alert.opened_on is None
            else positions.get((alert.ticker, alert.opened_on)),
            past=past.get(alert.finding.sign or ""),
        )
        for alert in sorted(alerts, key=lambda alert: alert.order)
    ]


def _past_texts(
    signs: Collection[str | None], scans: AppStore, settings: Settings
) -> dict[str, str]:
    """Return what the newest backtest says about some warning signs."""
    if not signs or (backtest := scans.latest_backtest()) is None:
        return {}
    found = {}
    for sign in signs:
        subject = Subject(SubjectKind.WARNING, str(sign))
        horizon = settings.backtest.default_horizon
        if (line := sign_past_line(backtest, subject, horizon)) is not None:
            found[str(sign)] = line
    return found


def _shared_reasons(
    left: Mapping[str, Collection[tuple[TriggerId, str]]],
) -> dict[TriggerId, str]:
    """Return the rules that could not be checked for any stock for one reason, with it.

    Args:
        left: What could not be checked, by stock. With a single one nothing is shared.
    """
    if len(left) < 2:  # noqa: PLR2004
        return {}
    reasons: dict[TriggerId, list[str]] = defaultdict(list)
    for own in left.values():
        for trigger, reason in own:
            reasons[trigger].append(reason)
    return {
        trigger: common
        for trigger, found in reasons.items()
        if len(found) == len(left) and (common := texts.common_reason(found)) is not None
    }


def _by_reason(
    not_checked: Collection[tuple[TriggerId, str]],
) -> dict[str, list[TriggerId]]:
    grouped: dict[str, list[TriggerId]] = defaultdict(list)
    for trigger, reason in not_checked:
        grouped[reason].append(trigger)
    return grouped


def _closes(prices: PriceStore, ticker: str) -> pd.Series:
    return adjusted_bars(prices.load_bars(ticker))["close"]
