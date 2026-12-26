"""Warning signs are only shown: nothing that is rated, compared, learned or written uses them."""

import json
import sqlite3
from contextlib import closing
from dataclasses import replace
from datetime import timedelta
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from stock_scanner.analysis import UniverseAnalysis, analyse_stock
from stock_scanner.backtest.result import BacktestResult
from stock_scanner.backtest.run import run_backtest
from stock_scanner.backtest.subjects import SubjectKind, warning_subjects
from stock_scanner.chance.features import feature_registry
from stock_scanner.chance.score import day_features
from stock_scanner.check import run as check_run
from stock_scanner.check.result import CheckedStock, CheckOrigin
from stock_scanner.config import Settings
from stock_scanner.explain.inputs import build_input
from stock_scanner.history.entry import LogSource
from stock_scanner.scan import ScanResult, run_scan
from stock_scanner.signals.definitions import SIGNALS, WARNINGS
from stock_scanner.storage import app_store
from stock_scanner.storage.app_store import AppStore
from stock_scanner.storage.history_store import HistoryStore
from stock_scanner.storage.sqlite import open_database
from tests.chance_helpers import random_market
from tests.check_helpers import FRIDAY_EVENING, CheckWorld
from tests.history_helpers import log_entry

ALL = list(WARNINGS)


def with_warnings(analysis: UniverseAnalysis, *, active: bool) -> UniverseAnalysis:
    """Return an analysis with every warning sign on every day, or with none."""
    signals = analysis.signals
    everywhere = pd.DataFrame(
        active, index=signals.eligible.index, columns=signals.eligible.columns
    )
    return replace(analysis, signals=replace(signals, warnings=dict.fromkeys(WARNINGS, everywhere)))


@pytest.fixture
def markets(settings: Settings) -> tuple[UniverseAnalysis, UniverseAnalysis]:
    """The same random market without and with active warning signs."""
    market = random_market(settings)
    return with_warnings(market, active=False), with_warnings(market, active=True)


def test_the_ids_of_the_two_registries_differ() -> None:
    assert not SIGNALS.keys() & WARNINGS.keys()
    assert len(SIGNALS) == 15


def test_a_scan_only_adds_them(
    markets: tuple[UniverseAnalysis, UniverseAnalysis], settings: Settings
) -> None:
    without, with_all = (run_scan(market, settings) for market in markets)
    assert without.rows
    assert all(row.warnings == [] for row in without.rows)
    assert all(row.warnings == ALL for row in with_all.rows)
    # Ratings, scores of the groups, best strategy, signals and the order of the stocks.
    assert [replace(row, warnings=[]) for row in with_all.rows] == without.rows
    assert with_all.market == without.market


def test_a_scan_shows_the_signs_of_its_date(settings: Settings) -> None:
    market = random_market(settings)
    day = pd.Timestamp(market.as_of)
    for row in run_scan(market, settings).rows:
        active = [sign for sign in WARNINGS if market.signals.warnings[sign].at[day, row.ticker]]
        assert row.warnings == active


def test_the_backtest_only_adds_their_lines(
    markets: tuple[UniverseAnalysis, UniverseAnalysis], settings: Settings
) -> None:
    results = [run_backtest(market, settings) for market in markets]
    others = [
        [entry for entry in result.statistics if entry.subject.kind != SubjectKind.WARNING]
        for result in results
    ]
    assert others[0] == others[1]
    lines = [entry for entry in results[1].statistics if entry.subject.kind == SubjectKind.WARNING]
    # Three horizons and three regimes.
    assert len(lines) == 9 * len(WARNINGS)
    assert any(entry.enough_cases for entry in lines)


def test_the_chance_model_does_not_see_them(
    markets: tuple[UniverseAnalysis, UniverseAnalysis], settings: Settings
) -> None:
    assert not feature_registry(settings).keys() & WARNINGS.keys()
    without, with_all = (
        day_features(market, market.conditions["score"], settings) for market in markets
    )
    assert without.tickers == with_all.tickers
    np.testing.assert_array_equal(without.values, with_all.values)


def test_the_document_of_an_explanation_does_not_have_them(
    small_scan: tuple[ScanResult, BacktestResult], settings: Settings
) -> None:
    scan, backtest = small_scan
    texts = [
        build_input(scan, replace(scan.rows[0], warnings=warnings), backtest, (), settings).text
        for warnings in (None, [], ALL)
    ]
    assert texts[0] == texts[1] == texts[2]
    ids = {signal["id"] for signal in json.loads(texts[2])["active_signals"]}
    assert ids <= SIGNALS.keys()


def test_a_check_shows_and_logs_them_but_asks_the_model_nothing_new(
    world: CheckWorld, monkeypatch: pytest.MonkeyPatch
) -> None:
    first = world.check()
    assert first.check.rated is not None
    assert first.check.rated.warnings == []

    monkeypatch.setattr(
        check_run,
        "analyse_stock",
        lambda *values, **named: with_warnings(analyse_stock(*values, **named), active=True),
    )
    second = world.check(now=FRIDAY_EVENING + timedelta(hours=1), refresh=True)
    # The model would be asked again if its document were another one.
    assert second.origin == CheckOrigin.UNCHANGED
    assert len(world.model.requests) == 1
    assert second.check.rated == first.check.rated.model_copy(update={"warnings": ALL})
    with closing(HistoryStore(world.settings.storage.app_db)) as store:
        logged = [
            entry.warnings
            for entry in store.entries("AAA")
            if entry.source == LogSource.CHECK_ON_DEMAND
        ]
    # A check that says the same as the one before gets no entry of its own.
    assert logged == [()]


def test_a_check_stored_before_them_has_none_known() -> None:
    document = {
        "ratings": {},
        "group_scores": {},
        "signals": [],
        "invalidation": None,
        "quality": None,
        "quality_from": None,
        "no_quality_reason": None,
        "earnings": None,
        "earnings_sessions": None,
        "earnings_soon": False,
    }
    assert CheckedStock.model_validate(document).warnings is None


# Storage


def test_round_trip(small_scan: tuple[ScanResult, object], tmp_path: Path) -> None:
    scan = small_scan[0]
    first, *others = scan.rows
    scan = replace(scan, rows=[replace(first, warnings=["W4", "W5"]), *others])
    with closing(AppStore(tmp_path / "app.sqlite")) as store:
        store.save_scan(scan)
        assert store.latest_scan() == scan


def test_a_database_of_version_14_keeps_its_rows(
    small_scan: tuple[ScanResult, object], tmp_path: Path
) -> None:
    newest, old = tmp_path / "new.sqlite", tmp_path / "old.sqlite"
    entry = log_entry()
    with closing(AppStore(newest)) as store:
        store.save_scan(small_scan[0])
    with closing(HistoryStore(newest)) as log:
        log.add_entries([entry])
    # A file of version 14 with the same rows, as the app wrote them then.
    with closing(open_database(old, app_store._MIGRATIONS[:14])) as connection:
        connection.execute("ATTACH ? AS new", (str(newest),))
        for table in ("scan_runs", "scan_results", "history_log"):
            columns = ", ".join(
                row["name"] for row in connection.execute(f"PRAGMA main.table_info({table})")
            )
            assert "warnings" not in columns
            connection.execute(
                f"INSERT INTO main.{table} ({columns}) SELECT {columns} FROM new.{table}"
            )
        connection.commit()
    with closing(AppStore(old)) as store:
        loaded = store.latest_scan()
    assert loaded is not None
    assert [row.warnings for row in loaded.rows] == [None] * len(loaded.rows)
    assert loaded.rows == [replace(row, warnings=None) for row in small_scan[0].rows]
    with closing(HistoryStore(old)) as log:
        assert log.entries(entry.ticker) == [entry]
        assert entry.warnings is None
        newer = replace(entry, warnings=("W1",))
        assert not newer.says_the_same(entry)
        log.add_entries([newer])
        assert log.entries(entry.ticker) == [newer, entry]
    with closing(sqlite3.connect(old)) as connection:
        assert connection.execute("PRAGMA user_version").fetchone()[0] == 17


def test_a_backtest_from_before_them_has_no_lines(
    small_scan: tuple[ScanResult, BacktestResult], tmp_path: Path
) -> None:
    backtest = small_scan[1]
    older = replace(
        backtest,
        statistics=[
            entry for entry in backtest.statistics if entry.subject.kind != SubjectKind.WARNING
        ],
    )
    with closing(AppStore(tmp_path / "app.sqlite")) as store:
        store.save_backtest(older)
        loaded = store.latest_backtest()
    assert loaded == older
    assert loaded is not None
    assert loaded.select(warning_subjects(), 20, "all") == []
