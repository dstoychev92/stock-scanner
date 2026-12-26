"""Checks the open positions against the rules, as of the newest stored scan, and logs the result.

Called by the daily run, by a command, and after a record of the user has changed. Log messages
name stocks and numbers of alerts, never a price or anything else from the portfolio.
"""

import logging
from collections.abc import Collection
from contextlib import closing
from dataclasses import dataclass
from datetime import date, datetime

from stock_scanner.alerts import texts
from stock_scanner.alerts.alert import (
    AlertEnd,
    CheckedRule,
    EndReason,
    LoggedAlert,
    PositionCheck,
)
from stock_scanner.alerts.definitions import TriggerId
from stock_scanner.alerts.log import Changes, CheckContext, decide, end_all
from stock_scanner.alerts.position import PositionFacts, ScanView, position_facts
from stock_scanner.alerts.rules import check_rules, market_turned_down
from stock_scanner.company.earnings import next_earnings
from stock_scanner.config import Settings
from stock_scanner.market_calendar import MarketCalendar
from stock_scanner.portfolio.benchmark import SplitAdjustedCloses
from stock_scanner.portfolio.positions import OversoldError, Position, build_positions
from stock_scanner.portfolio.record import local_day
from stock_scanner.portfolio.snapshot import scanned_stock, shown_rating
from stock_scanner.portfolio.view import read_stock
from stock_scanner.prices.store import PriceStore
from stock_scanner.storage.alert_store import AlertStore
from stock_scanner.storage.app_store import AppStore
from stock_scanner.storage.company_store import CompanyStore
from stock_scanner.storage.explanation_store import ExplanationStore
from stock_scanner.storage.portfolio_store import PortfolioStore

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class AlertReport:
    """What a check did.

    Attributes:
        scan_date: The scan that it is as of; None if nothing was checked.
        new: The alerts that were logged and are current, the most serious first. Events that were
            over already when they were found are only in the log.
        ended: How many alerts are over since the last check.
        current: How many are current now.
        failed: The stocks whose check failed, and the market if its check did.
    """

    scan_date: date | None = None
    new: tuple[LoggedAlert, ...] = ()
    ended: int = 0
    current: int = 0
    failed: tuple[str, ...] = ()


def has_current_alerts(settings: Settings) -> bool:
    """Return whether an alert is current. Creates no file if nothing was ever recorded."""
    if not settings.storage.portfolio_db.exists():
        return False
    with closing(AlertStore(settings.storage.portfolio_db)) as store:
        return store.has_current()


def check_alerts(
    settings: Settings,
    moment: datetime,
    *,
    ticker: str | None = None,
    records_changed: bool = False,
) -> AlertReport:
    """Check all open positions, or those of one stock, and the market, and log what changed.

    A stock whose check fails is reported and does not keep the others from being checked.

    Args:
        settings: Application settings.
        moment: The current time.
        ticker: The only stock to check; all if omitted.
        records_changed: Whether its records have just been changed.
    """
    if not settings.storage.portfolio_db.exists():
        return AlertReport()
    with closing(AppStore(settings.storage.app_db)) as scans:
        run = scans.find_run()
    if run is None:
        return AlertReport()
    failed = []
    with closing(AlertStore(settings.storage.portfolio_db)) as store:
        known = {alert.id: alert.is_current for alert in store.alerts()}
        with _Checker(settings, store, run.scan_date, moment) as checker:
            for name in [ticker] if ticker else checker.tickers():
                try:
                    checker.check_stock(name, records_changed=records_changed)
                except Exception as error:
                    # Only the kind of error: its text could quote what the user recorded.
                    logger.error("checking the alerts of %s failed: %s", name, type(error).__name__)
                    failed.append(name)
            try:
                checker.check_market()
            except Exception as error:
                logger.error("checking the market failed: %s", type(error).__name__)
                failed.append(texts.MARKET_IN_LIST)
        alerts = store.alerts()
    current = [alert for alert in alerts if alert.is_current]
    report = AlertReport(
        scan_date=run.scan_date,
        new=tuple(
            sorted((alert for alert in current if alert.id not in known), key=lambda a: a.order)
        ),
        ended=sum(known.get(alert.id, False) for alert in alerts if not alert.is_current),
        current=len(current),
        failed=tuple(failed),
    )
    logger.info(
        "checked alerts as of %s: %d new, %d over, %d current",
        run.scan_date,
        len(report.new),
        report.ended,
        report.current,
    )
    return report


def check_after_change(ticker: str, settings: Settings, moment: datetime) -> None:
    """Check the alerts of a stock whose records have just been changed.

    The change is stored by then and must not look as if it had failed, so a problem here is only
    logged. The next run checks again.
    """
    try:
        check_alerts(settings, moment, ticker=ticker, records_changed=True)
    except Exception as error:
        logger.error("checking the alerts of %s failed: %s", ticker, type(error).__name__)


class _Checker:
    """Checks single stocks and the market; what they share is read once."""

    def __init__(
        self, settings: Settings, store: AlertStore, scan_date: date, moment: datetime
    ) -> None:
        self._settings = settings
        self._store = store
        self._scan_date = scan_date
        self._moment = moment
        self._calendar = MarketCalendar(settings.market)
        self._index: SplitAdjustedCloses | None = None

    def __enter__(self) -> "_Checker":
        self._portfolio = PortfolioStore(self._settings.storage.portfolio_db)
        self._prices = PriceStore(self._settings.storage.price_db)
        return self

    def __exit__(self, *_: object) -> None:
        self._prices.close()
        self._portfolio.close()

    def tickers(self) -> list[str]:
        """Return every stock with a record or with a current alert."""
        recorded = {entry.ticker for entry in self._portfolio.transactions()}
        return sorted(recorded | {alert.ticker for alert in self._store.current() if alert.ticker})

    def check_stock(self, ticker: str, *, records_changed: bool) -> None:
        """Check the open position of a stock, and end the alerts of those that are not open."""
        store, scan_date = self._store, self._scan_date
        # Nobody can change a record between reading it and storing what follows from it.
        with store.alone():
            logged = store.alerts_of(ticker)
            transactions = self._portfolio.transactions(ticker)
            if not transactions and not logged:
                return
            stock = read_stock(ticker, self._prices, self._portfolio, self._settings)
            decimals = self._settings.portfolio.share_decimals
            try:
                positions = build_positions(ticker, transactions, stock.splits, decimals)
            except OversoldError:
                # Whether it is held is not known, so its alerts stay as they are.
                reasons = tuple((trigger, texts.BROKEN_TEXT) for trigger in TriggerId)
                store.save_check(PositionCheck(ticker, scan_date, reasons))
                return
            by_day = {position.opened_on: position for position in positions}
            for opened_on in {alert.opened_on for alert in logged}:
                own = [alert for alert in logged if alert.opened_on == opened_on]
                position = by_day.get(opened_on) if opened_on else None
                if position is None:
                    today = local_day(self._moment)
                    self._apply(end_all(own, AlertEnd(today, EndReason.NO_BASIS)), ticker)
                elif position.closed_on is not None:
                    sold = AlertEnd(position.closed_on, EndReason.SOLD)
                    self._apply(end_all(own, sold), ticker)
            newest = positions[-1] if positions else None
            if newest is None or not newest.is_open:
                store.forget_check(ticker)
                return
            facts = position_facts(
                newest,
                self._portfolio.snapshots(ticker),
                stock,
                self._index_closes().closes,
                self._scan_view(ticker),
                self._calendar,
                self._settings,
            )
            self._check_position(facts, newest, logged, records_changed=records_changed)

    def check_market(self) -> None:
        """Check the market while a position is open, and end the alert about it when none is."""
        store, scan_date = self._store, self._scan_date
        with store.alone():
            logged = store.alerts_of(None)
            checks = store.checks()
            if not any(ticker is not None for ticker in checks):
                self._apply(end_all(logged, AlertEnd(scan_date, EndReason.SOLD)), None)
                store.forget_check(None)
                return
            with closing(AppStore(self._settings.storage.app_db)) as scans:
                days = scans.scanned_days(None)
            scores = {
                day.scan_date: day.market_score
                for day in days
                if day.scan_date <= scan_date and day.market_score is not None
            }
            if scan_date not in scores:
                return
            last = checks.get(None)
            rules = {TriggerId.MARKET_TURNED_DOWN: market_turned_down(scores, self._settings)}
            context = self._context(last, (), records_changed=False)
            self._apply(decide(rules, logged, context), None)
            store.save_check(PositionCheck(None, scan_date))

    def _check_position(
        self,
        facts: PositionFacts,
        position: Position,
        logged: Collection[LoggedAlert],
        *,
        records_changed: bool,
    ) -> None:
        rules = check_rules(facts, self._settings)
        own = [alert for alert in logged if alert.opened_on == position.opened_on]
        purchases = [entry.transaction.id for entry in position.purchases]
        last = self._store.checks().get(position.ticker)
        context = self._context(last, purchases, records_changed=records_changed)
        self._apply(decide(rules, own, context), position.ticker, position.opened_on)
        self._store.save_check(PositionCheck(position.ticker, self._scan_date, _not_checked(rules)))

    def _context(
        self, last: PositionCheck | None, purchases: Collection[int], *, records_changed: bool
    ) -> CheckContext:
        return CheckContext(
            scan_date=self._scan_date,
            last_checked=None if last is None else last.scan_date,
            purchases=tuple(purchases),
            records_changed=records_changed,
            calendar=self._calendar,
            settings=self._settings.alerts,
        )

    def _apply(self, changes: Changes, ticker: str | None, opened_on: date | None = None) -> None:
        """Store what was decided."""
        for alert_id, end in changes.ended.items():
            self._store.end(alert_id, end, self._moment)
        for new in changes.new:
            alert_id = self._store.add(
                ticker, opened_on, new.finding, self._scan_date, self._moment
            )
            if new.end is not None:
                self._store.end(alert_id, new.end, self._moment)

    def _index_closes(self) -> SplitAdjustedCloses:
        if self._index is None:
            benchmark = self._settings.universe.benchmark
            stock = read_stock(benchmark, self._prices, self._portfolio, self._settings)
            self._index = stock.closes
        return self._index

    def _scan_view(self, ticker: str) -> ScanView:
        """Return what the scans and texts up to the newest scan say about a stock."""
        settings, scan_date = self._settings, self._scan_date
        path = settings.storage.app_db
        with (
            closing(AppStore(path)) as scans,
            closing(ExplanationStore(path)) as explanations,
            closing(CompanyStore(path)) as companies,
        ):
            days = [day for day in scans.scanned_days(ticker) if day.scan_date <= scan_date]
            points = explanations.adjustments(ticker)
            earnings = next_earnings(companies, [ticker], scan_date, settings.scan, self._calendar)
        ratings = {
            day.scan_date: {
                strategy: shown_rating(base, points.get(day.scan_date)).final
                for strategy, base in day.ratings.items()
            }
            for day in days
        }
        # Of the newest scan the app shows the newest text, which can be that of a later check.
        found = scanned_stock(ticker, settings)
        if found.run is not None and found.run.scan_date == scan_date:
            ratings[scan_date] = {
                strategy: rating.final for strategy, rating in found.ratings.items()
            }
        return ScanView(
            scan_date=scan_date,
            ratings=ratings,
            warnings={day.scan_date: day.warnings for day in days if day.warnings is not None},
            assessment=found.assessment,
            earnings=earnings[ticker],
        )


def _not_checked(rules: dict[TriggerId, CheckedRule]) -> tuple[tuple[TriggerId, str], ...]:
    return tuple((trigger, rule.not_checked) for trigger, rule in rules.items() if rule.not_checked)
