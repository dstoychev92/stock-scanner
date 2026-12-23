import sqlite3
from collections.abc import Iterator
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pytest

from stock_scanner.company.figures import extract_figures, reporting_periods, trimmed
from stock_scanner.company.provider import Fundamentals
from stock_scanner.config import Settings
from stock_scanner.storage import app_store
from stock_scanner.storage.app_store import AppStore
from stock_scanner.storage.company_store import CompanySnapshot, CompanyStore
from stock_scanner.storage.sqlite import open_database
from tests.company_helpers import NOW, SOUND, TODAY, earnings_on, news_item, with_metrics

DAY = timedelta(days=1)


@pytest.fixture
def path(tmp_path: Path) -> Path:
    return tmp_path / "app.sqlite"


@pytest.fixture
def companies(path: Path) -> Iterator[CompanyStore]:
    store = CompanyStore(path)
    yield store
    store.close()


def snapshot(
    settings: Settings, ticker: str, fetched_at: datetime, source: Fundamentals = SOUND
) -> CompanySnapshot:
    rules = settings.company.figures
    kept = trimmed(source, rules)
    return CompanySnapshot(
        ticker, fetched_at, reporting_periods(kept), extract_figures(kept, rules), kept
    )


def table(path: Path, name: str) -> list[tuple]:
    connection = sqlite3.connect(path)
    rows = connection.execute(f"SELECT * FROM {name} ORDER BY id").fetchall()
    connection.close()
    return rows


def test_a_snapshot_comes_back_complete(companies: CompanyStore, settings: Settings) -> None:
    stored = snapshot(settings, "BRK.B", NOW)
    companies.add_snapshot(stored)
    loaded = companies.newest_snapshots()["BRK.B"]
    assert loaded == stored
    # The figures can be computed again from what is stored.
    assert extract_figures(loaded.fundamentals, settings.company.figures) == stored.figures


def test_snapshots_are_added_and_never_changed(
    companies: CompanyStore, path: Path, settings: Settings
) -> None:
    companies.add_snapshot(snapshot(settings, "AAA", NOW - 7 * DAY))
    before = table(path, "company_snapshots")
    newer = snapshot(settings, "AAA", NOW, with_metrics(peTTM=99.0))
    companies.add_snapshot(newer)
    after = table(path, "company_snapshots")
    assert len(after) == 2
    assert after[:1] == before
    assert companies.newest_snapshots() == {"AAA": newer}


def test_newest_snapshot_as_of_a_day(companies: CompanyStore, settings: Settings) -> None:
    old, new = snapshot(settings, "AAA", NOW - 7 * DAY), snapshot(settings, "AAA", NOW)
    # The order of adding does not matter, only the time of the download.
    companies.add_snapshot(new)
    companies.add_snapshot(old)
    companies.add_snapshot(snapshot(settings, "BBB", NOW))
    assert companies.newest_snapshots(TODAY - 8 * DAY) == {}
    assert companies.newest_snapshots(TODAY - 7 * DAY) == {"AAA": old}
    assert companies.newest_snapshots(TODAY - DAY) == {"AAA": old}
    assert companies.newest_snapshots(TODAY)["AAA"] == new
    assert companies.last_fetches() == {"AAA": NOW, "BBB": NOW}


def test_earliest_snapshots(companies: CompanyStore, settings: Settings) -> None:
    old, new = snapshot(settings, "AAA", NOW - 7 * DAY), snapshot(settings, "AAA", NOW)
    companies.add_snapshot(new)
    companies.add_snapshot(old)
    assert companies.earliest_snapshots() == companies.earliest_snapshots(TODAY) == {"AAA": old}
    assert companies.earliest_snapshots(TODAY - 8 * DAY) == {}


def test_times_are_stored_in_utc(companies: CompanyStore, settings: Settings) -> None:
    sofia = timezone(timedelta(hours=2))
    late = datetime(2026, 12, 24, 1, 0, tzinfo=sofia)  # still the 23rd in UTC
    companies.add_snapshot(snapshot(settings, "AAA", late))
    assert list(companies.newest_snapshots(date(2026, 12, 23))) == ["AAA"]


def test_failures_count_since_the_last_success(companies: CompanyStore, settings: Settings) -> None:
    companies.add_failure("AAA", NOW - 5 * DAY, "old")
    companies.add_snapshot(snapshot(settings, "AAA", NOW - 4 * DAY))
    assert companies.failures() == {}
    companies.add_failure("AAA", NOW - 3 * DAY, "first")
    companies.add_failure("BBB", NOW - 3 * DAY, "no data")
    companies.add_failure("AAA", NOW - 2 * DAY, "second")
    failures = companies.failures()
    assert (failures["AAA"].reason, failures["AAA"].consecutive_failures) == ("second", 2)
    assert failures["AAA"].failed_at == NOW - 2 * DAY
    assert failures["BBB"].consecutive_failures == 1


def test_the_newest_earnings_fetch_wins(companies: CompanyStore) -> None:
    first, moved = TODAY + 30 * DAY, TODAY + 37 * DAY
    until = TODAY + 120 * DAY
    companies.add_earnings_dates([earnings_on("AAA", first)], NOW, TODAY, until, "AAA")
    assert companies.next_earnings("AAA", TODAY) == earnings_on("AAA", first)
    companies.add_earnings_dates([earnings_on("AAA", moved)], NOW + DAY, TODAY, until, "AAA")
    assert companies.next_earnings("AAA", TODAY) == earnings_on("AAA", moved)
    assert companies.next_earnings("AAA", moved) == earnings_on("AAA", moved)
    assert companies.next_earnings("AAA", moved + DAY) is None
    assert companies.next_earnings("BBB", TODAY) is None


def test_the_market_calendar_decides_only_about_its_own_days(companies: CompanyStore) -> None:
    near, far = TODAY + 5 * DAY, TODAY + 60 * DAY
    own = [earnings_on("AAA", near), earnings_on("AAA", far)]
    companies.add_earnings_dates(own, NOW, TODAY, TODAY + 120 * DAY, "AAA")
    # A later calendar of the whole market has no entry of AAA any more.
    companies.add_earnings_dates([earnings_on("BBB", near)], NOW + DAY, TODAY, TODAY + 14 * DAY)
    assert companies.next_earnings("AAA", TODAY) == earnings_on("AAA", far)
    assert companies.next_earnings("BBB", TODAY) == earnings_on("BBB", near)


def test_a_fetch_without_entries_withdraws_a_date(companies: CompanyStore) -> None:
    until = TODAY + 120 * DAY
    companies.add_earnings_dates(
        [earnings_on("AAA", TODAY), earnings_on("BBB", TODAY)], NOW, TODAY, until
    )
    companies.add_earnings_dates([], NOW + DAY, TODAY, until, "AAA")
    assert companies.next_earnings("AAA", TODAY) is None
    assert companies.next_earnings("BBB", TODAY) == earnings_on("BBB", TODAY)


def test_news_is_stored_once_per_stock(companies: CompanyStore, path: Path) -> None:
    assert companies.add_news("AAA", [news_item(1, 3), news_item(2, 2)], NOW) == 2
    before = table(path, "company_news")
    assert companies.add_news("AAA", [news_item(2, 2), news_item(3, 1)], NOW + DAY) == 1
    assert companies.add_news("BBB", [news_item(2, 2)], NOW) == 1
    assert table(path, "company_news")[:2] == before
    assert companies.news("AAA", 2) == [news_item(3, 1), news_item(2, 2)]
    assert companies.news("CCC", 2) == []


def test_an_existing_database_is_upgraded_and_keeps_its_records(
    path: Path, settings: Settings
) -> None:
    old = open_database(path, app_store._MIGRATIONS[:4])
    old.execute(
        "INSERT INTO scan_runs VALUES (1, '2024-06-14', '2024-06-15T08:00:00+00:00', 'small',"
        ' 0, 0, \'{}\', \'{"score": 50.0, "components": {}, "figures": {}, "mkt": true,'
        ' "text": ""}\', 5)'
    )
    old.execute(
        "INSERT INTO backtest_runs VALUES (1, '2024-06-14', '2024-06-15T08:00:00+00:00', 'small',"
        " '[5]', 10, 30, 50.0, 'SPY')"
    )
    old.commit()
    old.close()

    companies = CompanyStore(path)
    companies.add_snapshot(snapshot(settings, "AAA", NOW))
    companies.close()
    store = AppStore(path)
    scan, backtest = store.latest_scan(), store.latest_backtest()
    store.close()
    assert scan is not None
    assert scan.scan_date == date(2024, 6, 14)
    assert backtest is not None
    assert backtest.definition.benchmark == "SPY"
