"""Recording, changing and deleting, the snapshot of a purchase, and the store."""

import logging
import sqlite3
from contextlib import closing
from dataclasses import replace
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path

import pytest

from stock_scanner.config import Settings
from stock_scanner.explain.explanation import NewsAdjustment
from stock_scanner.invalidation import invalidation_level
from stock_scanner.plans.on_demand import stock_plans
from stock_scanner.portfolio import snapshot as snapshot_module
from stock_scanner.portfolio import texts
from stock_scanner.portfolio.positions import OversoldError
from stock_scanner.portfolio.record import (
    UnknownSplitError,
    UnknownStockError,
    UnknownTransactionError,
    change_transaction,
    decide_split,
    delete_transaction,
)
from stock_scanner.portfolio.snapshot import (
    SNAPSHOT_VERSION,
    PurchaseSnapshot,
    SnapshotState,
    take_snapshot,
)
from stock_scanner.portfolio.transactions import Transaction, TransactionError
from stock_scanner.portfolio.view import load_portfolio, load_position
from stock_scanner.storage import portfolio_store
from stock_scanner.storage.app_store import AppStore
from stock_scanner.storage.explanation_store import ExplanationStore
from stock_scanner.storage.portfolio_store import PortfolioStore
from stock_scanner.storage.sqlite import DatabaseVersionError
from stock_scanner.strategies import Strategy
from tests.check_helpers import CheckWorld
from tests.portfolio_helpers import BUY, SATURDAY_NOON, SELL, cache, filled_form, record

FRIDAY = date(2024, 6, 14)
LONG = Strategy.LONG_TERM
CLOSES = {"2024-01-02": 10.0, "2024-06-14": 12.0}


def stored(settings: Settings, ticker: str | None = None) -> list[Transaction]:
    with closing(PortfolioStore(settings.storage.portfolio_db)) as store:
        return store.transactions(ticker)


def snapshots(settings: Settings) -> dict[int, PurchaseSnapshot]:
    with closing(PortfolioStore(settings.storage.portfolio_db)) as store:
        return store.snapshots()


@pytest.fixture
def abc(small: Settings) -> Settings:
    """Settings of a market without a scan, with prices of ABC and the index."""
    cache(small, "ABC", CLOSES)
    cache(small, "SPY", CLOSES)
    return small


# The store


def test_the_database_is_a_file_of_its_own(abc: Settings, tmp_path: Path) -> None:
    assert abc.storage.portfolio_db == tmp_path / "data" / "portfolio.sqlite"
    record(abc, "ABC", BUY, filled_form("2024-01-02", "10.10", "0.10000001", "1"))
    with closing(sqlite3.connect(abc.storage.portfolio_db)) as raw:
        assert raw.execute("PRAGMA user_version").fetchone() == (3,)
        row = raw.execute("SELECT price, shares, fees FROM transactions").fetchone()
        assert row == ("10.1", "0.10000001", "1")
    with closing(sqlite3.connect(abc.storage.app_db)) as raw:
        tables = {name for (name,) in raw.execute("SELECT name FROM sqlite_master")}
    assert "transactions" not in tables


def test_a_newer_file_is_refused(tmp_path: Path) -> None:
    path = tmp_path / "portfolio.sqlite"
    with closing(sqlite3.connect(path)) as raw:
        raw.execute(f"PRAGMA user_version = {len(portfolio_store._MIGRATIONS) + 1}")
    with pytest.raises(DatabaseVersionError):
        PortfolioStore(path)


def test_nothing_is_stored_if_the_block_fails(abc: Settings) -> None:
    record(abc, "ABC", BUY, filled_form("2024-01-02", "10", "5"))
    with (
        closing(PortfolioStore(abc.storage.portfolio_db)) as store,
        pytest.raises(RuntimeError),
        store.alone(),
    ):
        store.delete(1)
        raise RuntimeError
    assert len(stored(abc)) == len(snapshots(abc)) == 1


# What is refused


def test_only_known_stocks_can_be_recorded(small: Settings) -> None:
    with pytest.raises(UnknownStockError, match="NOPE is not known"):
        record(small, "nope", BUY, filled_form("2024-01-02", "10", "5"))
    with pytest.raises(UnknownStockError, match=texts.NO_TICKER_TEXT):
        record(small, "  ", BUY, filled_form("2024-01-02", "10", "5"))
    # A member of a list without any cached price.
    entry = record(small, " aaa ", BUY, filled_form("2024-01-02", "10", "5")).entry
    assert entry.transaction.ticker == "AAA"
    (position,) = load_portfolio(small, SATURDAY_NOON).positions
    assert position.figures.valuation is None
    assert position.notices == (texts.NO_PRICE_TEXT,)
    assert position.figures.index.figures is None


def test_a_sale_names_no_strategy(abc: Settings) -> None:
    record(abc, "ABC", BUY, filled_form("2024-01-02", "10", "5"))
    with pytest.raises(TransactionError, match=texts.STRATEGY_OF_SALE_TEXT):
        record(abc, "ABC", SELL, filled_form("2024-01-03", "10", "5"), Strategy.SHORT_TERM)


def test_a_new_sale_of_too_much_is_not_stored(abc: Settings) -> None:
    record(abc, "ABC", BUY, filled_form("2024-02-01", "10", "5"))
    with pytest.raises(OversoldError, match="2024-02-02"):
        record(abc, "ABC", SELL, filled_form("2024-02-02", "10", "6"))
    with pytest.raises(OversoldError, match="2024-01-31"):
        record(abc, "ABC", SELL, filled_form("2024-01-31", "10", "5"))
    assert len(stored(abc)) == 1


def test_an_earlier_sale_can_break_a_later_one(abc: Settings) -> None:
    record(abc, "ABC", BUY, filled_form("2024-02-01", "10", "10"))
    record(abc, "ABC", SELL, filled_form("2024-04-01", "10", "8"))
    # On its own day enough is held, but not any more in April.
    with pytest.raises(OversoldError, match="2024-04-01"):
        record(abc, "ABC", SELL, filled_form("2024-03-01", "10", "5"))


def test_changes_that_would_break_the_history(abc: Settings) -> None:
    first = record(abc, "ABC", BUY, filled_form("2024-02-01", "10", "10")).entry.transaction.id
    second = record(abc, "ABC", BUY, filled_form("2024-03-01", "11", "5")).entry.transaction.id
    sale = record(abc, "ABC", SELL, filled_form("2024-04-01", "12", "12")).entry.transaction.id
    before = stored(abc)
    for change in (
        lambda: change_transaction(first, filled_form("2024-02-01", "10", "6"), abc, SATURDAY_NOON),
        lambda: change_transaction(
            first, filled_form("2024-04-02", "10", "10"), abc, SATURDAY_NOON
        ),
        lambda: change_transaction(sale, filled_form("2024-04-01", "12", "16"), abc, SATURDAY_NOON),
        lambda: delete_transaction(second, abc),
    ):
        with pytest.raises(OversoldError, match="On 2024-04-01 more shares of ABC"):
            change()
    # A sale moved to before the second purchase: 12 of 10.
    with pytest.raises(OversoldError, match="2024-02-15"):
        change_transaction(sale, filled_form("2024-02-15", "12", "12"), abc, SATURDAY_NOON)
    assert stored(abc) == before
    delete_transaction(sale, abc)
    delete_transaction(second, abc)
    assert [entry.id for entry in stored(abc)] == [first]


def test_what_does_not_exist(abc: Settings) -> None:
    form = filled_form("2024-02-01", "10", "6")
    with pytest.raises(UnknownTransactionError, match="no transaction 7"):
        change_transaction(7, form, abc, SATURDAY_NOON)
    with pytest.raises(UnknownTransactionError):
        delete_transaction(7, abc)
    assert load_position(7, abc, SATURDAY_NOON) is None


def test_a_split_that_becomes_known_later(abc: Settings) -> None:
    record(abc, "ABC", BUY, filled_form("2024-01-02", "10", "10"))
    sale = record(abc, "ABC", SELL, filled_form("2024-06-10", "10", "10")).entry.transaction.id
    # The source now reports a reverse split between the two.
    cache(abc, "ABC", CLOSES | {"2024-03-01": 11.0}, splits={"2024-03-01": 0.5})
    view = load_portfolio(abc, SATURDAY_NOON)
    assert view.positions == ()
    (broken,) = view.broken
    assert "do not add up: on 2024-06-10" in broken.problem
    assert [entry.transaction.id for entry in broken.transactions] == [1, 2]
    assert view.totals.left_out == ("All totals leave out: ABC.",)
    # It can be repaired in steps, but not made worse by another sale.
    with pytest.raises(OversoldError):
        record(abc, "ABC", SELL, filled_form("2024-06-11", "10", "1"))
    change_transaction(sale, filled_form("2024-06-10", "10", "7"), abc, SATURDAY_NOON)
    assert load_portfolio(abc, SATURDAY_NOON).broken
    change_transaction(sale, filled_form("2024-06-10", "20", "5"), abc, SATURDAY_NOON)
    (position,) = load_portfolio(abc, SATURDAY_NOON).positions
    assert not position.position.is_open


SPIN_OFF = date(2024, 3, 1)


@pytest.fixture
def hon(small: Settings) -> Settings:
    """Four shares of HON, bought before what the source calls a split of 0.9535 for 1."""
    cache(small, "SPY", CLOSES)
    cache(
        small,
        "HON",
        {"2024-01-02": 250.0, "2024-03-01": 230.0, "2024-06-14": 234.0},
        splits={"2024-03-01": 0.9535},
    )
    record(small, "HON", BUY, filled_form("2024-01-02", "254", "4"), Strategy.SHORT_TERM)
    return small


def test_the_user_decides_about_a_doubtful_split(hon: Settings) -> None:
    def shown() -> tuple[object, ...]:
        view = load_portfolio(hon, SATURDAY_NOON)
        (entry,) = view.positions
        (split,) = entry.position.splits
        return (
            str(entry.position.shares.normalize()),
            split.is_applied,
            len(entry.notices),
            view.totals.waiting_splits,
        )

    waiting = ("1 split of HON was not applied; check it.",)
    assert shown() == ("4", False, 1, waiting)
    assert load_portfolio(hon, SATURDAY_NOON).positions[0].notices == waiting
    decided = decide_split("hon", SPIN_OFF, True, hon, SATURDAY_NOON)
    assert (decided.is_applied, decided.decision) == (True, True)
    assert shown() == ("3.814", True, 0, ())
    assert not decide_split("HON", SPIN_OFF, False, hon, SATURDAY_NOON).is_applied
    assert shown() == ("4", False, 0, ())


def test_the_decision_counts_for_the_value(hon: Settings) -> None:
    (entry,) = load_portfolio(hon, SATURDAY_NOON).positions
    assert (entry.position.average_cost, entry.figures.valuation.value) == (254, 936)
    decide_split("HON", SPIN_OFF, True, hon, SATURDAY_NOON)
    (entry,) = load_portfolio(hon, SATURDAY_NOON).positions
    assert entry.figures.valuation.value == Decimal("892.476")
    assert entry.position.cost_basis == 1016


def test_a_decision_that_would_break_the_history(hon: Settings) -> None:
    record(hon, "HON", SELL, filled_form("2024-06-10", "230", "4"))
    with pytest.raises(OversoldError, match="On 2024-06-10 more shares of HON"):
        decide_split("HON", SPIN_OFF, True, hon, SATURDAY_NOON)
    (entry,) = load_portfolio(hon, SATURDAY_NOON).positions
    assert not entry.position.is_open
    # Nothing was stored, so it still waits.
    assert [split.is_waiting for split in entry.position.splits] == [True]


def test_a_plain_split_can_be_switched_off(abc: Settings) -> None:
    cache(abc, "ABC", CLOSES | {"2024-03-01": 11.0}, splits={"2024-03-01": 4.0})
    record(abc, "ABC", BUY, filled_form("2024-01-02", "40", "10"))
    assert load_portfolio(abc, SATURDAY_NOON).positions[0].position.shares == 40
    decide_split("ABC", SPIN_OFF, False, abc, SATURDAY_NOON)
    assert load_portfolio(abc, SATURDAY_NOON).positions[0].position.shares == 10
    # A sale is checked with the same decision.
    with pytest.raises(OversoldError):
        record(abc, "ABC", SELL, filled_form("2024-06-10", "11", "11"))
    record(abc, "ABC", SELL, filled_form("2024-06-10", "11", "10"))


def test_a_decision_can_repair_a_history(abc: Settings) -> None:
    record(abc, "ABC", BUY, filled_form("2024-01-02", "10", "10"))
    record(abc, "ABC", SELL, filled_form("2024-06-10", "10", "10"))
    cache(abc, "ABC", CLOSES | {"2024-03-01": 11.0}, splits={"2024-03-01": 0.5})
    (broken,) = load_portfolio(abc, SATURDAY_NOON).broken
    assert [split.day for split in broken.splits] == [SPIN_OFF]
    decide_split("ABC", SPIN_OFF, False, abc, SATURDAY_NOON)
    assert load_portfolio(abc, SATURDAY_NOON).broken == ()


def test_only_known_splits_can_be_decided(hon: Settings) -> None:
    for ticker, day in (("HON", date(2024, 3, 4)), ("NOPE", SPIN_OFF)):
        with pytest.raises(UnknownSplitError, match=f"No split of {ticker} on {day}"):
            decide_split(ticker, day, True, hon, SATURDAY_NOON)


def test_a_file_from_before_the_decisions_is_migrated(small: Settings) -> None:
    path = small.storage.portfolio_db
    path.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(path)) as raw:
        raw.executescript(portfolio_store._MIGRATIONS[0])
        raw.execute("PRAGMA user_version = 1")
        raw.execute(
            "INSERT INTO transactions VALUES (1, 'ABC', 'buy', '2024-01-02', '10', '5', '0', '',"
            " '2024-06-15T12:00:00+00:00', '2024-06-15T12:00:00+00:00')"
        )
        raw.commit()
    assert len(stored(small)) == 1
    with closing(PortfolioStore(path)) as store:
        assert store.split_decisions("ABC") == {}


# Changing


def test_a_change_keeps_the_snapshot_and_a_deletion_removes_it(abc: Settings) -> None:
    first = record(abc, "ABC", BUY, filled_form("2024-02-01", "10", "10"), Strategy.SHORT_TERM)
    number = first.entry.transaction.id
    later = datetime(2024, 6, 16, 12, tzinfo=UTC)
    changed = change_transaction(number, filled_form("2024-02-02", "9.99", "11", "0.5"), abc, later)
    own = changed.entry.transaction
    assert (own.id, own.day, str(own.price), own.shares) == (number, date(2024, 2, 2), "9.99", 11)
    assert (own.created_at, own.changed_at) == (SATURDAY_NOON, later)
    assert changed.snapshot == first.snapshot == snapshots(abc)[number]
    delete_transaction(number, abc)
    assert (stored(abc), snapshots(abc)) == ([], {})
    # The number is not given to another transaction.
    assert record(abc, "ABC", BUY, filled_form("2024-02-01", "10", "1")).entry.transaction.id == 2


# The snapshot


def test_a_rated_stock_with_a_sample_text(world: CheckWorld) -> None:
    settings = world.settings
    recorded = record(settings, "AAA", BUY, filled_form("2024-06-15", "400", "2"), LONG)
    found = recorded.snapshot
    with closing(AppStore(settings.storage.app_db)) as store:
        row = store.stock(store.find_run().id, "AAA")
        market = store.find_run().market
    assert (found.version, found.taken_at) == (SNAPSHOT_VERSION, SATURDAY_NOON)
    assert (found.state, found.scan_date) == (SnapshotState.RATED, FRIDAY)
    assert found.close == row.close
    assert {name: rating.base for name, rating in found.ratings.items()} == {
        name: rating.rating for name, rating in row.ratings.items()
    }
    assert (found.best_strategy, found.signals) == (row.best_strategy, tuple(row.signals))
    assert found.warnings == tuple(row.warnings)
    assert found.quality == row.quality.quality.rating
    assert found.invalidation is None  # its details hold no support below the close
    assert (found.market.score, found.market.text) == (market.score, market.text)
    with closing(ExplanationStore(settings.storage.app_db)) as explanations:
        written = explanations.newest_explanation("AAA", FRIDAY)
    assert found.outlook.outlook == written.explanation.outlook
    assert found.outlook.is_sample
    points = written.explanation.news_adjustment.points
    assert {rating.adjustment for rating in found.ratings.values()} == {points}
    assert found.track is None
    plan = stock_plans("AAA", settings).plans[LONG].plan
    assert (found.strategy, found.plan.day) == (LONG, plan.day)
    assert [(level.id, level.price) for level in found.plan.levels] == [
        (name, level.price) for name, level in plan.levels.items()
    ]
    assert found.plan.problem == plan.no_plan_text


def test_the_invalidation_level_is_that_of_the_scan(world: CheckWorld) -> None:
    settings = world.settings
    with closing(AppStore(settings.storage.app_db)) as store:
        scan = store.latest_scan()
        rows = [
            replace(row, details=row.details | {"low_since_swing_low": row.close - 10})
            for row in scan.rows
        ]
        store.save_scan(replace(scan, rows=rows))
        row = next(row for row in rows if row.ticker == "AAA")
    expected = invalidation_level(row.close, row.signals, row.details, settings.signals)
    found = take_snapshot("AAA", None, settings, SATURDAY_NOON).invalidation
    assert (found.price, found.source, found.name) == (
        expected.price,
        expected.source,
        expected.name,
    )


def test_the_news_adjustment_is_kept_apart(
    world: CheckWorld, monkeypatch: pytest.MonkeyPatch
) -> None:
    real = snapshot_module.newest_assessment

    def adjusted(*arguments: object) -> object:
        found = real(*arguments)
        news = NewsAdjustment(points=-5, reason="Bad news.", source=None)
        text = found.explanation.model_copy(update={"news_adjustment": news})
        return replace(found, explanation=text, provider="anthropic")

    monkeypatch.setattr(snapshot_module, "newest_assessment", adjusted)
    found = take_snapshot("AAA", None, world.settings, SATURDAY_NOON)
    assert not found.outlook.is_sample
    for rating in found.ratings.values():
        assert (rating.adjustment, rating.final) == (-5, max(rating.base - 5, 0))


def test_a_rated_stock_without_a_text_and_without_a_strategy(
    world: CheckWorld, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(snapshot_module, "newest_assessment", lambda *arguments: None)
    found = take_snapshot("AAA", None, world.settings, SATURDAY_NOON)
    assert found.state is SnapshotState.RATED
    assert (found.outlook, found.strategy, found.plan) == (None, None, None)
    assert all(
        (rating.adjustment, rating.final) == (None, rating.base)
        for rating in found.ratings.values()
    )


def test_stocks_without_a_rating(world: CheckWorld) -> None:
    excluded = take_snapshot("DDD", None, world.settings, SATURDAY_NOON)
    assert (excluded.state, excluded.close) == (SnapshotState.EXCLUDED, 50)
    cache(world.settings, "NEW", CLOSES)
    absent = take_snapshot("NEW", Strategy.SHORT_TERM, world.settings, SATURDAY_NOON)
    assert (absent.state, absent.close) == (SnapshotState.NOT_IN_SCAN, None)
    assert "history is too short" in absent.plan.problem
    for found in (excluded, absent):
        assert (found.scan_date, found.market is None) == (FRIDAY, False)
        assert (found.ratings, found.invalidation, found.warnings) == ({}, None, None)


def test_no_scan_at_all(abc: Settings) -> None:
    found = take_snapshot("ABC", Strategy.SHORT_TERM, abc, SATURDAY_NOON)
    assert (found.state, found.scan_date, found.market) == (SnapshotState.NO_SCAN, None, None)
    assert "No scan is stored yet" in found.plan.problem


def test_a_later_scan_does_not_change_it(world: CheckWorld) -> None:
    settings = world.settings
    taken = record(settings, "AAA", BUY, filled_form("2024-06-14", "400", "2"), LONG).snapshot
    assert PurchaseSnapshot.model_validate_json(taken.model_dump_json()) == taken
    with closing(AppStore(settings.storage.app_db)) as store:
        scan = store.latest_scan()
        rows = [
            replace(
                row,
                signals=[],
                ratings={name: replace(rating, rating=1.0) for name, rating in row.ratings.items()},
            )
            for row in scan.rows
        ]
        store.save_scan(replace(scan, scan_date=date(2024, 6, 17), rows=rows))
    assert snapshots(settings) == {1: taken}
    (position,) = load_portfolio(settings, SATURDAY_NOON).positions
    assert position.purchases[0].snapshot == taken
    # Beside it stand the ratings of the newest scan.
    assert position.ratings_now.scan_date == date(2024, 6, 17)
    assert {rating.base for rating in position.ratings_now.ratings.values()} == {1.0}


# Privacy


def test_no_number_reaches_the_log_or_a_refusal(
    abc: Settings, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    record(abc, "ABC", BUY, filled_form("2024-02-01", "7654.32", "98765", "43.21"))
    change_transaction(
        1, filled_form("2024-02-01", "7654.33", "98766", "43.22"), abc, SATURDAY_NOON
    )
    with pytest.raises(OversoldError) as error:
        record(abc, "ABC", SELL, filled_form("2024-02-02", "7654.34", "98767"))
    delete_transaction(1, abc)
    said = [entry.getMessage() for entry in caplog.records if entry.name.startswith("stock_")]
    assert len(said) == 3
    for text in (*(entry.getMessage() for entry in caplog.records), str(error.value)):
        assert not any(number in text for number in ("7654", "9876", "43.2", "7559"))
