"""What the log of alerts gets, how it is stored, and what the price did after an alert."""

import sqlite3
from collections.abc import Iterator
from contextlib import closing
from datetime import UTC, date, datetime
from pathlib import Path

import pandas as pd
import pytest

from stock_scanner.alerts.after import After, changes_after, trigger_figures
from stock_scanner.alerts.alert import (
    AlertEnd,
    CheckedRule,
    EndReason,
    Finding,
    LoggedAlert,
    PositionCheck,
)
from stock_scanner.alerts.definitions import TRIGGERS, AlertLevel, FactId, TriggerId
from stock_scanner.alerts.log import CheckContext, decide, end_all
from stock_scanner.config import Settings
from stock_scanner.market_calendar import MarketCalendar
from stock_scanner.storage import portfolio_store
from stock_scanner.storage.alert_store import AlertStore
from stock_scanner.storage.portfolio_store import PortfolioStore
from stock_scanner.storage.sqlite import insert_rows, moment_text

NOW = datetime(2024, 6, 15, 12, tzinfo=UTC)
OPENED = date(2024, 5, 1)
CONDITION, FALL = TriggerId.BELOW_AVERAGE_50, TriggerId.LARGE_FALL
NEWS = TriggerId.NEWS_NEGATIVE
STOP, SIGN = TriggerId.STOP_REACHED, TriggerId.NEW_WARNING_SIGN
UNKNOWN = CheckedRule(not_checked="Not known.")


def session(number: int) -> date:
    """The sessions of May and June 2024; 0 is the 1st of May."""
    days = pd.bdate_range(OPENED, periods=60)
    return [day.date() for day in days if day.date() not in (date(2024, 5, 27), date(2024, 6, 19))][
        number
    ]


class Log:
    """The log of one position, checked day after day."""

    def __init__(self, store: AlertStore, settings: Settings) -> None:
        self.store = store
        self.settings = settings
        self.checked: date | None = None

    def check(
        self,
        scan: int,
        trigger: TriggerId,
        *happened: int,
        rule: CheckedRule | None = None,
        sign: str | None = None,
        purchases: tuple[int, ...] = (1,),
        level: float = 98.0,
        changed: bool = False,
    ) -> None:
        """Check on a session, at which the rule found what happened on these."""
        purchase = purchases[-1] if trigger is STOP else None
        facts = {FactId.LEVEL: level} if trigger is STOP else {}
        found = tuple(
            Finding(trigger, session(day), facts, sign=sign, purchase_id=purchase)
            for day in happened
        )
        context = CheckContext(
            scan_date=session(scan),
            last_checked=self.checked,
            purchases=purchases,
            records_changed=changed,
            calendar=MarketCalendar(self.settings.market),
            settings=self.settings.alerts,
        )
        with self.store.alone():
            changes = decide(
                {trigger: rule or CheckedRule(found)}, self.store.alerts_of("ABC"), context
            )
            for alert_id, end in changes.ended.items():
                self.store.end(alert_id, end, NOW)
            for new in changes.new:
                number = self.store.add("ABC", OPENED, new.finding, session(scan), NOW)
                if new.end is not None:
                    self.store.end(number, new.end, NOW)
        self.checked = session(scan)

    @property
    def entries(self) -> list[tuple[date, date, AlertEnd | None]]:
        """When each alert happened, when it was logged, and its end."""
        return [
            (alert.happened_on, alert.first_logged_on, alert.end) for alert in self.store.alerts()
        ]


@pytest.fixture
def store(tmp_path: Path) -> Iterator[AlertStore]:
    with closing(AlertStore(tmp_path / "portfolio.sqlite")) as opened:
        yield opened


@pytest.fixture
def log(store: AlertStore, settings: Settings) -> Log:
    return Log(store, settings)


def ended(scan: int, reason: EndReason = EndReason.CONDITION_ENDED) -> AlertEnd:
    return AlertEnd(session(scan), reason)


# Conditions


def test_a_condition_is_one_alert_until_it_ends(log: Log) -> None:
    for scan in (5, 5, 6, 9):
        log.check(scan, CONDITION, 4)
    assert log.entries == [(session(4), session(5), None)]
    log.check(10, CONDITION)
    log.check(10, CONDITION)
    assert log.entries == [(session(4), session(5), ended(10))]


def test_a_condition_that_comes_back_soon_waits(log: Log) -> None:
    log.check(5, CONDITION, 4)
    log.check(8, CONDITION)
    for scan in (12, 14):
        log.check(scan, CONDITION, 12)
    assert len(log.entries) == 1
    # Eleven sessions after the first one, and it still holds.
    log.check(15, CONDITION, 12)
    assert log.entries[1:] == [(session(12), session(15), None)]


def test_a_condition_that_comes_back_late_is_logged_at_once(log: Log) -> None:
    log.check(5, CONDITION, 4)
    log.check(8, CONDITION)
    log.check(16, CONDITION, 16)
    assert log.entries[1:] == [(session(16), session(16), None)]


def test_a_condition_that_ended_between_two_checks(log: Log) -> None:
    log.check(5, CONDITION, 4)
    log.check(20, CONDITION, 18)
    assert log.entries == [
        (session(4), session(5), ended(20)),
        (session(18), session(20), None),
    ]


def test_an_unknown_condition_changes_nothing(log: Log) -> None:
    log.check(5, CONDITION, 4)
    log.check(6, CONDITION, rule=UNKNOWN)
    assert log.entries == [(session(4), session(5), None)]


def test_every_warning_sign_is_an_alert_of_its_own(log: Log) -> None:
    log.check(5, SIGN, 5, sign="W1")
    log.check(6, SIGN, 6, sign="W2")
    alerts = log.store.alerts()
    assert [(alert.finding.sign, alert.is_current) for alert in alerts] == [
        ("W1", False),
        ("W2", True),
    ]


# Events


def test_an_event_is_current_for_five_sessions(log: Log) -> None:
    for scan in (4, 9):
        log.check(scan, FALL, 4)
        assert log.entries == [(session(4), session(4), None)]
    log.check(12, FALL, 4)
    assert log.entries == [(session(4), session(4), ended(10, EndReason.AGED))]


def test_an_event_of_long_ago_is_logged_with_its_day(log: Log) -> None:
    log.check(30, FALL, 4, 28)
    assert log.entries == [
        (session(4), session(30), ended(10, EndReason.AGED)),
        (session(28), session(30), None),
    ]


def test_an_event_is_not_repeated_within_ten_sessions(log: Log) -> None:
    log.check(4, NEWS, 4)
    log.check(14, NEWS, 4, 14)
    assert len(log.entries) == 1
    log.check(15, NEWS, 4, 14, 15)
    assert [entry[0] for entry in log.entries] == [session(4), session(15)]


def test_each_large_fall_is_an_alert(log: Log) -> None:
    assert [trigger for trigger, entry in TRIGGERS.items() if entry.each_counts] == [FALL]
    log.check(4, FALL, 4)
    for scan in (7, 7, 8):
        log.check(scan, FALL, 4, 7)
    assert log.entries == [(session(4), session(4), None), (session(7), session(7), None)]
    # Three sessions after the first a condition would have to wait.
    log.check(4, CONDITION, 4)
    log.check(5, CONDITION)
    log.check(7, CONDITION, 7)
    assert [alert.trigger for alert in log.store.alerts()] == [FALL, FALL, CONDITION]


def test_the_events_of_a_purchase_stay(log: Log) -> None:
    for scan in (5, 30):
        log.check(scan, STOP, 4)
    assert log.entries == [(session(4), session(5), None)]
    # A further purchase whose stop holds does not undo it, nor does an unknown plan.
    log.check(31, STOP, purchases=(1, 2))
    log.check(32, STOP, rule=UNKNOWN, purchases=(1, 2))
    assert log.entries == [(session(4), session(5), None)]
    # The stop of the second is another event.
    log.check(33, STOP, 33, purchases=(1, 2))
    assert [entry[0] for entry in log.entries] == [session(4), session(33)]


def test_a_corrected_purchase_gives_a_corrected_alert(log: Log) -> None:
    log.check(5, STOP, 4)
    log.check(5, STOP, 3, changed=True, level=99.0)
    unfounded = ended(5, EndReason.NO_BASIS)
    assert log.entries == [
        (session(4), session(5), unfounded),
        (session(3), session(5), None),
    ]
    # The same day at another level counts only when the records changed.
    log.check(6, STOP, 3, level=98.9)
    assert len(log.entries) == 2
    log.check(6, STOP, 3, level=98.9, changed=True)
    assert log.entries[1][2] == ended(6, EndReason.NO_BASIS)
    assert log.store.alerts()[2].finding.facts == {FactId.LEVEL: 98.9}
    # The purchase was deleted, and another one is there.
    log.check(7, STOP, purchases=(2,))
    assert log.entries[2][2] == ended(7, EndReason.NO_BASIS)


def test_a_sold_position_ends_all(log: Log) -> None:
    log.check(5, STOP, 4)
    log.check(5, CONDITION, 4)
    log.check(6, CONDITION)
    changes = end_all(log.store.alerts(), ended(8, EndReason.SOLD))
    assert changes.ended == {1: ended(8, EndReason.SOLD)}


# The file


def test_the_log_refuses_changes(log: Log, tmp_path: Path) -> None:
    log.check(5, CONDITION, 4)
    log.check(6, CONDITION)
    with closing(sqlite3.connect(tmp_path / "portfolio.sqlite")) as raw:
        for statement in (
            "UPDATE alerts SET level = 'notice'",
            "DELETE FROM alerts",
            "INSERT OR REPLACE INTO alerts SELECT * FROM alerts",
            "UPDATE alert_ends SET reason = 'aged'",
            "DELETE FROM alert_ends",
            "INSERT OR REPLACE INTO alert_ends SELECT * FROM alert_ends",
        ):
            with pytest.raises(sqlite3.IntegrityError, match="append-only"):
                raw.execute(statement)


def test_marks_and_counts(log: Log) -> None:
    log.check(5, CONDITION, 4)
    log.check(5, STOP, 4)
    store = log.store
    assert (store.unseen()[AlertLevel.SERIOUS], store.unseen()[AlertLevel.WARNING]) == (1, 1)
    with store.alone():
        store.mark_seen([1], NOW)
        store.mark_seen([1], datetime(2025, 1, 1, tzinfo=UTC))
    assert store.alerts()[0].seen_at == NOW
    assert sum(store.unseen().values()) == 1
    with store.alone():
        store.mark_unseen(1)
    assert store.alerts()[0].seen_at is None
    # What is over is not counted.
    log.check(6, CONDITION)
    assert store.unseen()[AlertLevel.WARNING] == 0


def test_an_alert_has_the_level_that_the_registry_has_now(log: Log) -> None:
    trigger = TriggerId.RATING_FELL
    assert TRIGGERS[trigger].level is AlertLevel.NOTICE
    # Logged when it was a warning. The log cannot be changed.
    insert_rows(
        log.store._connection,
        "alerts",
        [
            {
                "ticker": "ABC",
                "opened_on": OPENED.isoformat(),
                "trigger_id": trigger,
                "sign": None,
                "level": "warning",
                "happened_on": session(3).isoformat(),
                "purchase_id": 1,
                "facts": "{}",
                "first_logged_on": session(3).isoformat(),
                "logged_at": moment_text(NOW),
            }
        ],
    )
    [alert] = log.store.alerts()
    assert alert.level is AlertLevel.NOTICE
    unseen = log.store.unseen()
    assert (unseen[AlertLevel.NOTICE], unseen[AlertLevel.WARNING]) == (1, 0)


def test_the_last_check_is_kept(store: AlertStore) -> None:
    first = PositionCheck("ABC", session(1), ((STOP, "Because."),))
    market = PositionCheck(None, session(2))
    with store.alone():
        store.save_check(PositionCheck("ABC", session(0)))
        store.save_check(first)
        store.save_check(market)
    assert store.checks() == {"ABC": first, None: market}
    with store.alone():
        store.forget_check("ABC")
        store.forget_check(None)
    assert store.checks() == {}


def test_a_file_from_before_the_alerts_is_migrated(tmp_path: Path) -> None:
    path = tmp_path / "old.sqlite"
    with closing(sqlite3.connect(path)) as raw:
        for step in portfolio_store._MIGRATIONS[:2]:
            raw.executescript(step)
        raw.execute("PRAGMA user_version = 2")
        raw.execute(
            "INSERT INTO transactions VALUES (1, 'ABC', 'buy', '2024-01-02', '10', '5', '0', '',"
            " '2024-06-15T12:00:00+00:00', '2024-06-15T12:00:00+00:00')"
        )
        raw.commit()
    with closing(AlertStore(path)) as store:
        assert store.alerts() == []
        assert store.position_ids() == {("ABC", date(2024, 1, 2)): 1}
    with closing(PortfolioStore(path)) as store:
        assert [entry.ticker for entry in store.transactions()] == ["ABC"]


# What happened afterwards


def logged(
    number: int, day: date, trigger: TriggerId = FALL, reason: EndReason | None = None
) -> LoggedAlert:
    return LoggedAlert(
        id=number,
        ticker="ABC",
        opened_on=OPENED,
        finding=Finding(trigger, day),
        first_logged_on=day,
        logged_at=NOW,
        end=None if reason is None else AlertEnd(day, reason),
    )


def test_what_the_price_did(settings: Settings) -> None:
    days = pd.DatetimeIndex([session(number) for number in range(12)])
    closes = pd.Series([100.0] * 5 + [90.0] * 7, index=days)

    def after(day: int, newest: int, prices: pd.Series = closes) -> tuple[After, ...]:
        calendar = MarketCalendar(settings.market)
        alert = logged(1, session(day))
        return changes_after(alert, prices, session(newest), NOW, calendar, settings)

    five, twenty = after(4, 11)
    assert (five.sessions, five.day, five.change) == (5, session(9), pytest.approx(-0.10))
    assert (twenty.sessions, twenty.change, twenty.is_waiting) == (20, None, True)
    # The price of the day is missing for good once the index is far beyond it.
    gone = after(4, 40, closes.drop(days[9]))[0]
    assert (gone.change, gone.is_waiting) == (None, False)


def test_the_figures_of_a_trigger(settings: Settings) -> None:
    def after(change: float | None) -> list[After]:
        return [After(5, OPENED, change, change is None), After(20, OPENED, None, True)]

    entries = [
        (logged(1, session(1)), after(-0.10)),
        (logged(2, session(2)), after(0.04)),
        (logged(3, session(3)), after(0.0)),
        (logged(4, session(4)), after(None)),
        # Corrected, so it does not count; the same again counts once.
        (logged(5, session(5), reason=EndReason.NO_BASIS), after(-0.5)),
        (logged(6, session(1)), after(-0.10)),
        (logged(7, session(1), STOP), after(0.01)),
    ]
    stop, fall = trigger_figures(entries, settings)
    assert (stop.trigger, stop.alerts, fall.trigger, fall.alerts) == (STOP, 1, FALL, 4)
    five, twenty = fall.after
    assert (five.known, five.mean_change, five.median_change) == (3, pytest.approx(-0.02), 0)
    # A change of zero is no fall.
    assert (five.fell_share, five.enough_alerts) == (pytest.approx(1 / 3), False)
    assert (twenty.known, twenty.mean_change) == (0, None)
