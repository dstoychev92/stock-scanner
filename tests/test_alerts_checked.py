"""The alerts from the records of the user to the screens, the commands and the notification.

The scans are those of `small_scan` on other dates and with other values for AAA.
"""

import json
import logging
import sqlite3
import subprocess
from collections.abc import Callable, Sequence
from contextlib import closing
from dataclasses import dataclass, replace
from datetime import UTC, date, datetime
from pathlib import Path

import pandas as pd
import pytest

from stock_scanner import cli
from stock_scanner.about import DISCLAIMER
from stock_scanner.alerts import evaluate, notify, texts
from stock_scanner.alerts.alert import EndReason, LoggedAlert, PositionCheck
from stock_scanner.alerts.definitions import ACTION_NAMES, AlertLevel, TriggerId
from stock_scanner.alerts.evaluate import AlertReport, check_after_change, check_alerts
from stock_scanner.alerts.notify import make_notifier
from stock_scanner.alerts.view import CurrentAlerts, NotChecked, NotCheckedForAll, current_alerts
from stock_scanner.backtest.result import BacktestResult
from stock_scanner.config import Settings
from stock_scanner.explain.prompt import system_prompt
from stock_scanner.pipeline import JobPhase, PipelineObserver, PipelineResult, run_pipeline
from stock_scanner.portfolio.record import change_transaction, decide_split, delete_transaction
from stock_scanner.scan import ScanResult, ScanRow
from stock_scanner.storage.alert_store import AlertStore
from stock_scanner.storage.app_store import AppStore
from stock_scanner.strategies import Strategy
from tests.alert_helpers import FakeNotifier
from tests.helpers import FRIDAY
from tests.portfolio_helpers import BUY, SELL, cache_bars, filled_form, record
from tests.test_held_in_run import House, tuned
from tests.test_portfolio_in_app import client_of

pytestmark = pytest.mark.usefixtures("restore_logging")

SHORT = Strategy.SHORT_TERM
FIRST = date(2023, 1, 3)
# Numbers that appear nowhere else.
SHARES, FEES = "73819", "8.8653"


def days_until(end: date) -> list[date]:
    """The real sessions up to a day."""
    calendar = pd.bdate_range(FIRST, end)
    return [day.date() for day in calendar]


def bars_until(end: date, closes: Sequence[float], base: float = 100.0) -> pd.DataFrame:
    """Quiet bars at a price up to a day; the last ones have these closes."""
    days = pd.DatetimeIndex(days_until(end), name="date")
    prices = [base] * (len(days) - len(closes)) + list(closes)
    close = pd.Series(prices, index=days, dtype=float)
    return pd.DataFrame(
        {
            "open": close,
            "high": close + 1,
            "low": close - 1,
            "close": close,
            "adj_close": close,
            "volume": 1_000_000.0,
            "dividend": 0.0,
            "split_ratio": 0.0,
        }
    )


@dataclass
class Watch:
    """A folder in which scans of several dates are stored and positions recorded."""

    settings: Settings
    scan: ScanResult
    backtest: BacktestResult
    moment: datetime = datetime(2024, 6, 15, 12, tzinfo=UTC)

    def scanned(
        self,
        day: date,
        *closes: float,
        rating: float = 80.0,
        market: float = 60.0,
        **values: object,
    ) -> None:
        """Store a scan of a day, with prices of AAA that end with these closes."""
        for ticker in ("AAA", "SPY"):
            cache_bars(self.settings, ticker, bars_until(day, closes if ticker == "AAA" else ()))
        row = next(row for row in self.scan.rows if row.ticker == "AAA")
        ratings = {
            name: replace(own, rating=rating if name == SHORT else own.rating)
            for name, own in row.ratings.items()
        }
        known: dict[str, object] = {
            "close": closes[-1] if closes else 100.0,
            "ratings": ratings,
            "signals": [],
            "warnings": [],
            "best_strategy": SHORT,
        }
        rows: list[ScanRow] = [replace(row, **{**known, **values})]
        with closing(AppStore(self.settings.storage.app_db)) as store:
            store.save_scan(
                replace(
                    self.scan,
                    scan_date=day,
                    rows=rows,
                    excluded=[],
                    market=replace(self.scan.market, score=market),
                )
            )

    def buy(self, day: date, price: str = "100", strategy: Strategy | None = SHORT) -> int:
        recorded = record(
            self.settings, "AAA", BUY, filled_form(str(day), price, SHARES, FEES), strategy
        )
        return recorded.entry.transaction.id

    def sell(self, day: date) -> None:
        record(self.settings, "AAA", SELL, filled_form(str(day), "90", SHARES))

    def check(self, *, changed: bool = False) -> AlertReport:
        return check_alerts(self.settings, self.moment, records_changed=changed)

    @property
    def log(self) -> list[LoggedAlert]:
        with closing(AlertStore(self.settings.storage.portfolio_db)) as store:
            return store.alerts()

    def triggers(self, *, current: bool = True) -> list[TriggerId]:
        return [alert.trigger for alert in self.log if alert.is_current is current]

    def ends(self) -> set[EndReason | None]:
        return {None if alert.end is None else alert.end.reason for alert in self.log}


MONDAY, TUESDAY, WEDNESDAY = (date(2024, 6, day) for day in (10, 11, 12))


@pytest.fixture
def watch(small: Settings, small_scan: tuple[ScanResult, BacktestResult]) -> Watch:
    """AAA was scanned on Friday, bought on Monday and fell below its stop on Tuesday."""
    found = Watch(small, *small_scan)
    with closing(AppStore(small.storage.app_db)) as store:
        store.save_backtest(found.backtest)
    found.scanned(date(2024, 6, 7))
    found.buy(MONDAY)
    found.scanned(TUESDAY, 100.5, 94, rating=40, warnings=["W7"], market=35)
    return found


FOUND = {
    TriggerId.STOP_REACHED,
    TriggerId.BELOW_AVERAGE_50,
    TriggerId.BELOW_AVERAGE_200,
    TriggerId.RATING_FELL,
    TriggerId.MARKET_TURNED_DOWN,
}


# The check


def test_nothing_is_recorded(small: Settings) -> None:
    assert check_alerts(small, datetime(2024, 6, 15, tzinfo=UTC)) == AlertReport()
    assert current_alerts(small).empty_text == texts.NOTHING_HELD_TEXT
    assert not small.storage.portfolio_db.exists()


def test_a_check_logs_what_happened_once(watch: Watch) -> None:
    report = watch.check()
    assert {alert.trigger for alert in report.new} >= FOUND
    assert report.scan_date == TUESDAY
    assert report.new[0].level is AlertLevel.SERIOUS
    before = watch.log
    again = watch.check()
    assert (again.new, again.ended, again.current) == ((), 0, report.current)
    assert watch.log == before
    [w7] = [alert for alert in before if alert.finding.sign == "W7"]
    assert (w7.happened_on, w7.first_logged_on, w7.opened_on) == (TUESDAY, TUESDAY, MONDAY)
    [market] = [alert for alert in before if alert.ticker is None]
    assert (market.trigger, market.opened_on) == (TriggerId.MARKET_TURNED_DOWN, None)


def test_a_condition_ends_and_an_event_of_the_plan_stays(watch: Watch) -> None:
    watch.check()
    watch.scanned(WEDNESDAY, 100.5, 94, 101)
    report = watch.check()
    assert report.ended >= 3
    assert TriggerId.STOP_REACHED in watch.triggers()
    assert TriggerId.RATING_FELL in watch.triggers()
    assert TriggerId.MARKET_TURNED_DOWN not in watch.triggers()
    assert TriggerId.BELOW_AVERAGE_50 not in watch.triggers()


def test_a_sold_position_has_no_alerts(watch: Watch) -> None:
    watch.check()
    watch.sell(TUESDAY)
    watch.check(changed=True)
    assert watch.triggers() == []
    assert watch.ends() == {EndReason.SOLD}
    view = current_alerts(watch.settings)
    assert (view.has_positions, view.empty_text) == (False, texts.NOTHING_HELD_TEXT)
    assert view.not_checked == ()
    # Bought again: a new position with alerts of its own.
    watch.buy(WEDNESDAY)
    watch.check(changed=True)
    assert {alert.opened_on for alert in watch.log if alert.is_current} <= {WEDNESDAY, None}


def test_a_deleted_purchase_ends_its_alerts_with_a_reason(watch: Watch) -> None:
    watch.check()
    count = len(watch.log)
    delete_transaction(1, watch.settings)
    watch.check(changed=True)
    assert len(watch.log) == count
    assert {alert.end.reason for alert in watch.log if alert.end and alert.ticker} == {
        EndReason.NO_BASIS
    }
    assert watch.triggers() == []


def test_an_edited_purchase(watch: Watch) -> None:
    watch.check()
    # At a lower price the stop is lower too, and was not reached.
    change_transaction(1, filled_form(str(MONDAY), "80", SHARES), watch.settings, watch.moment)
    check_after_change("AAA", watch.settings, watch.moment)
    assert TriggerId.STOP_REACHED not in watch.triggers()
    [stop] = [alert for alert in watch.log if alert.trigger is TriggerId.STOP_REACHED]
    assert stop.end is not None
    assert stop.end.reason is EndReason.NO_BASIS
    change_transaction(1, filled_form(str(MONDAY), "100", SHARES), watch.settings, watch.moment)
    check_after_change("AAA", watch.settings, watch.moment)
    assert TriggerId.STOP_REACHED in watch.triggers()


def test_a_purchase_recorded_after_the_fact(watch: Watch) -> None:
    delete_transaction(1, watch.settings)
    # The stop was reached before the purchase was typed in, and it is logged with its day.
    watch.scanned(WEDNESDAY, 100.5, 94, 95)
    watch.buy(MONDAY)
    watch.check(changed=True)
    [stop] = [alert for alert in watch.log if alert.trigger is TriggerId.STOP_REACHED]
    assert (stop.happened_on, stop.first_logged_on) == (TUESDAY, WEDNESDAY)
    # What needs the state at the purchase starts with what was stored: the scan of Wednesday.
    assert TriggerId.RATING_FELL not in watch.triggers()


def test_the_newest_purchase_counts(watch: Watch) -> None:
    watch.scanned(WEDNESDAY, 100.5, 94, 95, rating=40)
    watch.buy(WEDNESDAY, "95")
    watch.check(changed=True)
    # Its own stop is lower and was not reached; its rating was 40 already.
    assert TriggerId.STOP_REACHED not in watch.triggers()
    assert TriggerId.RATING_FELL not in watch.triggers()
    assert TriggerId.BELOW_AVERAGE_50 in watch.triggers()


def test_an_alert_after_the_end_of_the_plan_is_ended(watch: Watch) -> None:
    """One that was logged when every event of a plan still raised an alert."""
    watch.check()
    [stop] = [alert for alert in watch.log if alert.trigger is TriggerId.STOP_REACHED]
    later = replace(stop.finding, trigger=TriggerId.TIME_LIMIT_PASSED)
    with closing(AlertStore(watch.settings.storage.portfolio_db)) as store, store.alone():
        store.add("AAA", MONDAY, later, TUESDAY, watch.moment)
    watch.check()
    [ended] = [alert for alert in watch.log if alert.trigger is TriggerId.TIME_LIMIT_PASSED]
    assert ended.end is not None
    assert ended.end.reason is EndReason.NO_BASIS
    assert TriggerId.STOP_REACHED in watch.triggers()


def test_a_split_decision_moves_the_stop(watch: Watch) -> None:
    bars = bars_until(TUESDAY, (100.5, 80))
    before = bars.index < pd.Timestamp(TUESDAY)
    bars.loc[before, ["open", "high", "low", "close", "adj_close"]] /= 1.251
    bars.loc[pd.Timestamp(TUESDAY), "split_ratio"] = 1.251
    cache_bars(watch.settings, "AAA", bars)
    watch.check()
    assert TriggerId.STOP_REACHED in watch.triggers()
    decide_split("AAA", TUESDAY, True, watch.settings, watch.moment)
    check_after_change("AAA", watch.settings, watch.moment)
    assert TriggerId.STOP_REACHED not in watch.triggers()


def test_a_later_bar_is_not_used(watch: Watch) -> None:
    watch.scanned(TUESDAY, 100.5, 100.2, warnings=[])
    cache_bars(watch.settings, "AAA", bars_until(WEDNESDAY, (100.5, 100.2, 50)))
    watch.check()
    assert watch.triggers() == []


def test_records_that_do_not_add_up(watch: Watch) -> None:
    watch.check()
    current = watch.triggers()
    watch.settings.storage.portfolio_db.touch()
    with closing(sqlite3.connect(watch.settings.storage.portfolio_db)) as raw:
        raw.execute(
            "INSERT INTO transactions SELECT 9, ticker, 'sell', date, price, '99999999', fees,"
            " note, created_at, changed_at FROM transactions"
        )
        raw.commit()
    watch.check()
    assert watch.triggers() == current
    [left] = current_alerts(watch.settings).not_checked
    assert left.reason == texts.BROKEN_TEXT


def test_a_reason_that_holds_for_every_stock_is_said_once(watch: Watch) -> None:
    news, report = TriggerId.NEWS_NEGATIVE, TriggerId.EARNINGS_SOON
    no_date = texts.NO_REPORT_DATE_TEXT

    def view_of(**checks: list[tuple[TriggerId, str]]) -> CurrentAlerts:
        with closing(AlertStore(watch.settings.storage.portfolio_db)) as store, store.alone():
            for ticker, left in checks.items():
                store.save_check(PositionCheck(ticker, TUESDAY, tuple(left)))
        return current_alerts(watch.settings)

    # A single position: nothing is shared, so nothing is said twice.
    single = view_of(AAA=[(news, texts.SAMPLE_TEXT), (report, no_date)])
    assert single.not_checked_for_all == ()
    assert [left.reason for left in single.not_checked] == [texts.SAMPLE_TEXT, no_date]
    # A sample and no text are one reason; what only one stock lacks stays with it.
    both = view_of(BBB=[(news, texts.NO_WRITTEN_TEXT)])
    assert both.not_checked_for_all == (NotCheckedForAll((news,), texts.NO_MODEL_TEXT),)
    assert both.not_checked == (NotChecked("AAA", (report,), no_date),)
    # Different reasons are not shared.
    assert texts.common_reason([no_date, texts.NO_LEVEL_STORED_TEXT]) is None
    # A stock for which the rule was checked: it holds for the other one only.
    apart = view_of(BBB=[(report, no_date)])
    assert apart.not_checked_for_all == (NotCheckedForAll((report,), no_date),)
    assert apart.not_checked == (NotChecked("AAA", (news,), texts.SAMPLE_TEXT),)


def test_a_failing_stock_does_not_stop_the_others(
    watch: Watch, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    def fail(*_: object, **__: object) -> None:
        raise ValueError("bad row: 73819")

    monkeypatch.setattr(evaluate, "position_facts", fail)
    # After a change it is only logged: the change itself is stored.
    check_after_change("AAA", watch.settings, watch.moment)
    report = watch.check()
    assert report.failed == ("AAA",)
    assert SHARES not in caplog.text


# After a run


@dataclass
class Phases(PipelineObserver):
    seen: list[JobPhase]

    def phase_started(self, phase: JobPhase) -> None:
        self.seen.append(phase)


@pytest.fixture
def house(small: Settings, tmp_path: Path) -> House:
    return House(tuned(small), tmp_path)


def run(house: House, phases: list[JobPhase] | None = None) -> PipelineResult:
    return run_pipeline(
        house.settings,
        house.prices,
        notifier=make_notifier,
        directory=house.folder,
        observer=Phases([] if phases is None else phases),
        now=lambda: datetime(2024, 6, 15, 8, tzinfo=UTC),
    )


def with_range(bars: pd.DataFrame) -> pd.DataFrame:
    """The bars with a high and a low around each close."""
    return bars.assign(high=bars["close"] + 0.5, low=bars["close"] - 0.5)


def falling(house: House) -> None:
    """BBB was bought at 50 and falls to 40 on the last day of the prices, on high volume."""
    house.buy("BBB")
    bars = with_range(house.bars["BBB"])
    # Above its averages for a day.
    bars.iloc[-3, :5] = 51.0
    last = bars.index[-1]
    bars.loc[last, ["open", "high", "low", "close", "adj_close"]] = 40.0
    bars.loc[last, "volume"] = 9_000_000.0
    house.bars["BBB"] = bars


def test_a_run_without_positions_has_no_phase(house: House, desktop: FakeNotifier) -> None:
    phases: list[JobPhase] = []
    assert run(house, phases).alerts is None
    assert JobPhase.CHECKING_ALERTS not in phases
    assert not house.settings.storage.portfolio_db.exists()
    assert desktop.shown == []


@pytest.fixture
def on_a_mac(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(notify.sys, "platform", "darwin")


@pytest.mark.usefixtures("on_a_mac")
def test_a_run_checks_and_notifies_once(house: House, desktop: FakeNotifier) -> None:
    falling(house)
    phases: list[JobPhase] = []
    result = run(house, phases)
    assert phases[-1] is JobPhase.CHECKING_ALERTS
    assert result.alerts is not None
    assert TriggerId.LARGE_FALL in {alert.trigger for alert in result.alerts.new}
    assert result.notices == []
    assert desktop.shown == [("Stock scanner", "1 new serious alert: BBB")]
    again = run(house)
    assert again.alerts is not None
    assert again.alerts.new == ()
    assert len(desktop.shown) == 1


@pytest.mark.usefixtures("on_a_mac")
@pytest.mark.parametrize("choice", ["all", "off"])
def test_the_levels_of_the_notification(choice: str, house: House, desktop: FakeNotifier) -> None:
    alerts = house.settings.alerts.model_copy(update={"notify": choice})
    house.settings = house.settings.model_copy(update={"alerts": alerts})
    falling(house)
    result = run(house)
    assert result.alerts is not None
    count = len(result.alerts.new)
    assert count > 1
    expected = [("Stock scanner", f"{count} new alerts: BBB")] if choice == "all" else []
    assert desktop.shown == expected


@pytest.mark.usefixtures("on_a_mac")
def test_a_failing_notifier_changes_nothing(
    house: House, desktop: FakeNotifier, caplog: pytest.LogCaptureFixture
) -> None:
    desktop.error = OSError("no display")
    falling(house)
    result = run(house)
    assert result.alerts is not None
    assert result.notices == []
    assert "notification failed: OSError" in caplog.text


@pytest.mark.usefixtures("on_a_mac")
def test_only_a_run_notifies(watch: Watch, desktop: FakeNotifier) -> None:
    assert watch.check().new
    check_after_change("AAA", watch.settings, watch.moment)
    assert desktop.shown == []


def test_a_failing_check_is_a_notice(
    house: House, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    def fail(*_: object) -> None:
        raise ValueError(f"bad row: {SHARES}")

    falling(house)
    monkeypatch.setattr("stock_scanner.pipeline.check_alerts", fail)
    result = run(house)
    assert result.alerts is None
    assert result.notices == [texts.CHECK_FAILED_TEXT]
    assert SHARES not in caplog.text


def test_the_script_gets_the_texts_as_arguments(monkeypatch: pytest.MonkeyPatch) -> None:
    calls = []
    monkeypatch.setattr(subprocess, "run", lambda command, **_: calls.append(command))
    evil = '" & (do shell script "x") & "'
    REAL_NOTIFIER().notify("Title", evil)
    [command] = calls
    assert command[0] == "/usr/bin/osascript"
    assert command[-2:] == ["Title", evil]
    script = command[1:-2]
    assert script[::2] == ["-e"] * 3
    assert script[1] == "on run argv"
    assert not any(evil in part for part in script)


# Taken before a test replaces it.
REAL_NOTIFIER = notify.MacNotifier


def test_other_systems_have_no_notifier(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(notify.sys, "platform", "linux")
    assert make_notifier(settings) is None


# Privacy


def test_nothing_private_leaves(
    house: House, desktop: FakeNotifier, on_a_mac: None, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.INFO)
    record(house.settings, "BBB", BUY, filled_form("2024-06-03", "50.4207", SHARES, FEES), SHORT)
    bars = with_range(house.bars["BBB"])
    bars.iloc[-1, :5] = 41.2345
    bars.iloc[-1, bars.columns.get_loc("volume")] = 9_000_000.0
    house.bars["BBB"] = bars
    result = house.run()
    assert result.alerts is not None
    with closing(AlertStore(house.settings.storage.portfolio_db)) as store:
        alerts = store.alerts()
    assert any(alert.trigger is TriggerId.STOP_REACHED for alert in alerts)
    sentences = [texts.alert_sentence(alert) for alert in alerts]
    private = [SHARES, "50.42", FEES, "41.23", *sentences]
    # The close itself is in every scan, but no log line and no notification has it.
    seen = caplog.text + json.dumps(desktop.shown)
    assert [text for text in private if text in seen] == []
    # What a model is given, and the file of the app.
    house.run(datetime(2024, 6, 16, 8, tzinfo=UTC))
    with closing(sqlite3.connect(house.settings.storage.app_db)) as raw:
        stored = "\n".join(raw.iterdump())
    for trace in ("alert", "stop_reached", "large_fall", *sentences):
        assert trace not in stored
        assert trace not in json.dumps(house.document("BBB"))
        assert trace not in system_prompt(house.settings)


def test_the_steps_with_a_model_do_not_know_the_alerts() -> None:
    """Neither the explanation nor the check on demand imports anything about alerts."""
    folder = Path(evaluate.__file__).parents[1]
    for package in ("explain", "check"):
        for path in (folder / package).glob("*.py"):
            assert "alert" not in path.read_text().lower(), path


# The API


def test_the_alerts_in_the_api(watch: Watch, tmp_path: Path) -> None:
    client = client_of(watch.settings, tmp_path)
    assert client.get("/api/alerts/count").json()["unseen"] == 0
    outdated = client.get("/api/alerts").json()
    assert "were never checked" in outdated["notice"]
    watch.check()
    found = client.get("/api/alerts").json()
    assert (found["scan_date"], found["checked_on"]) == ("2024-06-11", "2024-06-11")
    assert (found["notice"], found["empty_text"]) == (None, None)
    assert [group["level"] for group in found["groups"]] == list(AlertLevel)
    stop = next(
        alert for alert in found["groups"][0]["alerts"] if alert["trigger"] == "stop_reached"
    )
    assert stop["sentence"] == (
        "The stop-loss of the short-term plan, 98.50, was reached on 2024-06-11: the low of the "
        "day was 93.00."
    )
    assert (stop["position_id"], stop["ticker"], stop["is_current"]) == (1, "AAA", True)
    assert stop["action"]["kind"] == "consider_selling"
    assert {"id": "level", "name": "Level", "kind": "price", "value": 98.5} in stop["facts"]
    sign = next(
        alert for alert in found["groups"][1]["alerts"] if alert["trigger"] == "new_warning_sign"
    )
    assert "In the past" in sign["past"]
    assert found["market"]["ticker"] is None
    assert found["market"]["trigger"] == "market_turned_down"
    assert len(found["rules"]) == len(TriggerId)
    # Every suggestion is one of the four fixed actions, once, and a sentence.
    for action in (rule["action"] for rule in found["rules"]):
        name, clause = action["text"].split(": ", 1)
        assert name == action["name"]
        assert not any(kind.split()[-1].lower() in clause for kind in ACTION_NAMES.values())
        assert clause[0].islower()
        assert clause.endswith(".")
    assert (found["has_positions"], found["not_checked_for_all"]) == (True, [])
    assert any(DISCLAIMER in note for note in found["notes"])
    assert any("2024-06-11" in note for note in found["notes"])
    total = sum(len(group["alerts"]) for group in found["groups"]) + 1
    assert found["counts"]["unseen"] == total


def test_the_marks_in_the_api(watch: Watch, tmp_path: Path) -> None:
    client = client_of(watch.settings, tmp_path)
    watch.check()
    total = client.get("/api/alerts/count").json()["unseen"]
    assert client.put("/api/alerts/1/seen").json()["unseen"] == total - 1
    assert client.delete("/api/alerts/1/seen").json()["unseen"] == total
    assert client.put("/api/alerts/seen").json() == {
        "unseen": 0,
        "by_level": dict.fromkeys(AlertLevel, 0),
    }
    for call in (client.put, client.delete):
        answer = call("/api/alerts/999/seen")
        assert (answer.status_code, answer.json()["detail"]) == (404, "There is no alert 999.")


def test_the_marks_without_a_file(small: Settings, tmp_path: Path) -> None:
    client = client_of(small, tmp_path)
    assert client.put("/api/alerts/1/seen").status_code == 404
    assert client.put("/api/alerts/seen").json()["unseen"] == 0
    assert client.get("/api/alerts/log").json()["empty_text"] == texts.NO_LOG_TEXT
    assert not small.storage.portfolio_db.exists()


def test_the_log_in_the_api(watch: Watch, tmp_path: Path) -> None:
    watch.check()
    watch.scanned(FRIDAY, 100.5, 94, 95, 96, 97)
    found = client_of(watch.settings, tmp_path).get("/api/alerts/log").json()
    entry = next(own for own in found["entries"] if own["alert"]["trigger"] == "stop_reached")
    assert [after["sessions"] for after in entry["after"]] == [5, 20]
    assert [after["text"] for after in entry["after"]] == ["not yet", "not yet"]
    figures = {own["trigger"]: own for own in found["figures"]}
    assert figures["stop_reached"]["alerts"] == 1
    assert (
        figures["stop_reached"]["after"][0]["few_text"]
        == "Fewer than 30 alerts: too few to judge by."
    )


def test_a_change_in_the_app_checks_the_stock(watch: Watch, tmp_path: Path) -> None:
    client = client_of(watch.settings, tmp_path)
    form = {"date": str(MONDAY), "price": 100, "shares": 5}
    assert client.put("/api/portfolio/transactions/1", json=form).status_code == 200
    [position] = client.get("/api/portfolio").json()["open_positions"]
    names = [alert["trigger"] for alert in position["alerts"]]
    assert names[0] == "stop_reached"
    assert position["alerts"][0]["is_seen"] is False
    single = client.get("/api/portfolio/positions/1").json()["position"]
    assert single["alerts"] == position["alerts"]
    assert client.delete("/api/portfolio/transactions/1").status_code == 204
    assert client.get("/api/alerts/count").json()["unseen"] == 0
    purchase = {**form, "ticker": "AAA", "kind": "buy", "strategy": "short_term"}
    assert client.post("/api/portfolio/transactions", json=purchase).status_code == 201
    assert client.get("/api/alerts/count").json()["unseen"] > 0


# The commands


@pytest.fixture
def command(
    watch: Watch, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture
) -> Callable[..., tuple[int, str]]:
    monkeypatch.setattr(cli, "load_settings", lambda: watch.settings)
    monkeypatch.setattr(cli, "UNIVERSE_DIR", tmp_path)

    def call(*arguments: str) -> tuple[int, str]:
        capsys.readouterr()
        code = cli.main(list(arguments))
        return code, capsys.readouterr().out

    return call


def test_the_commands(command: Callable[..., tuple[int, str]], watch: Watch) -> None:
    code, out = command("alerts", "check")
    assert code == 0
    assert "new (1 serious)" in out
    code, out = command("alerts", "show")
    assert code == 0
    assert "The stop-loss of the short-term plan, 98.50, was reached on 2024-06-11" in out
    assert "Suggested: Consider selling: by the rules of the plan" in out
    assert texts.ACTION_NOTE in out
    assert texts.scan_note(TUESDAY) in out
    _, out = command("portfolio", "show")
    assert "With current alerts" in out
    assert "AAA (position 1): Stop-loss reached" in out
    _, out = command("portfolio", "position", "--ticker", "AAA")
    assert "Serious. The stop-loss of the short-term plan" in out
    _, out = command("alerts", "log", "--tickers", "AAA")
    assert "not yet" in out
    assert texts.AFTER_NOTE in out
    assert command("alerts", "log", "--tickers", "BBB")[1].strip() == texts.NO_LOG_TEXT
    _, out = command("alerts", "rules")
    assert "at least 5% and at least 2 average true ranges" in out
    assert "or by at least 10%" in out
    assert "while the plan is running" in out
    assert command("alerts", "seen", "--id", "1") == (0, "Alert 1 is marked as seen.\n")
    assert command("alerts", "seen", "--id", "99")[0] == 1
    command("alerts", "seen", "--all")
    assert texts.NO_NEW_ALERTS_TEXT in command("alerts", "show")[1]
    assert "(seen)" in command("alerts", "show", "--all")[1]


def test_a_recorded_sale_ends_the_alerts(
    command: Callable[..., tuple[int, str]], watch: Watch
) -> None:
    command("alerts", "check")
    sale = ("--date", "2024-06-11", "--price", "90", "--shares", SHARES)
    assert command("portfolio", "sell", "--ticker", "AAA", *sale)[0] == 0
    assert watch.triggers() == []
