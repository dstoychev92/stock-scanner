"""The plans joined to the strategies, the database, the web API and the commands."""

import sqlite3
from collections.abc import Callable
from contextlib import closing
from dataclasses import replace
from datetime import UTC, date, datetime
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from fastapi.testclient import TestClient

from stock_scanner import cli
from stock_scanner.api.app import create_app
from stock_scanner.config import Settings
from stock_scanner.pipeline import PipelineResult, run_pipeline
from stock_scanner.plans.backtest import PlanBacktest, backtest_plan
from stock_scanner.plans.on_demand import (
    PlanError,
    StockPlans,
    newest_plan_tests,
    stock_plans,
)
from stock_scanner.plans.plan import LevelId
from stock_scanner.plans.run import entry_signals, run_plan_tests
from stock_scanner.plans.simulation import ExitReason
from stock_scanner.plans.texts import (
    EXIT_NAMES,
    LEVEL_NAMES,
    NOT_FITTING_NOTE,
    PLAN_NAMES,
    PLAN_NOTES,
    backtest_notes,
    comparison_text,
    fits_text,
    too_few_text,
)
from stock_scanner.prices.store import PriceStore
from stock_scanner.rating import fits, rating_color
from stock_scanner.storage import app_store
from stock_scanner.storage.app_store import AppStore, no_scan_text
from stock_scanner.storage.plan_store import PlanStore
from stock_scanner.storage.sqlite import open_database
from stock_scanner.strategies import STRATEGIES, Strategy
from stock_scanner.texts import NO_BACKTEST_YET_TEXT, NO_SCAN_TEXT
from tests.helpers import FakeProvider, bars_from_closes, scan_bars
from tests.plan_helpers import QUIET, ohlc, signal_on
from tests.test_backtest import tiny_analysis
from tests.test_storage import old_database

SHORT, MEDIUM, LONG = Strategy
FRIDAY = date(2024, 6, 14)

pytestmark = pytest.mark.usefixtures("restore_logging")


# The entry signal


def test_a_plan_is_tested_where_the_signs_reach_the_threshold(settings: Settings) -> None:
    ratings = pd.DataFrame({"AAA": [60.0, 59.99, np.nan, 60 - 1e-10, 100.0]})
    nothing = ratings * np.nan
    analysis = replace(
        tiny_analysis(settings), signs={SHORT: ratings, MEDIUM: nothing, LONG: nothing + 1}
    )
    signals = entry_signals(analysis, 60)
    # NaN is a day on which the stock was not eligible. A rounding error does not matter.
    assert signals[SHORT]["AAA"].tolist() == [True, False, False, True, True]
    assert not signals[MEDIUM].any(axis=None)
    assert list(signals) == list(Strategy)


def test_one_rating_fits_by_the_same_rule() -> None:
    assert [bool(fits(value, 60)) for value in (60.0, 59.99, 60 - 1e-10)] == [True, False, True]


def test_the_tests_use_the_configured_threshold_and_no_later_bar(settings: Settings) -> None:
    analysis = tiny_analysis(settings)
    earlier = replace(analysis, as_of=analysis.signals.eligible.index[3].date())
    tests = run_plan_tests(earlier, settings)
    assert list(tests) == list(Strategy)
    for strategy, test in tests.items():
        assert (test.strategy, test.as_of) == (strategy, earlier.as_of)
        assert test.min_rating == settings.strategies.min_rating
        assert test.settings["plans"] == settings.plans.model_dump(mode="json")
        own = settings.strategies.of(strategy).model_dump(mode="json")
        assert test.settings["strategies"][strategy] == own


def test_the_notes_say_what_the_test_leaves_out() -> None:
    for strategy in Strategy:
        entry = backtest_notes(strategy, 60)[0]
        assert "the signs part of the rating was at least 60" in entry
        assert "Company quality of the past is not known" in entry
        assert f"the {STRATEGIES[strategy].name.lower()} strategy" in entry


# Storage


def with_trades(settings: Settings) -> PlanBacktest:
    """The test of the short-term plan on one stock with a few trades."""
    bars = ohlc([QUIET] * 80)
    eligible = pd.DataFrame(True, index=bars.index, columns=["AAA"])
    test = backtest_plan(SHORT, {"AAA": bars}, signal_on(bars, 30, 50), eligible, settings)
    assert test.overall.chosen.closed.trades > 0
    return test


def old_app_database(path: Path) -> None:
    """Make a database of version 13 with one backtest, which has no test of the plans."""
    old = open_database(path, app_store._MIGRATIONS[:13])
    old.execute(
        "INSERT INTO backtest_runs (id, as_of_date, created_at, preset, horizons, band_width,"
        " min_cases, market_threshold, benchmark, check_horizons)"
        " VALUES (1, '2024-06-14', '2024-06-15T08:00:00+00:00', 'small', '[5]', 10, 30, 50.0,"
        " 'SPY', '{\"short_term\": [5]}')"
    )
    old.commit()
    old.close()


def test_round_trip_after_the_migration(settings: Settings, tmp_path: Path) -> None:
    path = tmp_path / "app.sqlite"
    old_app_database(path)
    test = with_trades(settings)
    with closing(PlanStore(path)) as store:
        assert store.tests_of(1) == {}
        store.add(1, {SHORT: test})
        assert store.tests_of(1) == {SHORT: test}
    with closing(AppStore(path)) as store:
        run = store.newest_backtest_run()
        assert (run.id, run.as_of) == (1, FRIDAY)
        assert run.created_at == datetime(2024, 6, 15, 8, tzinfo=UTC)


def test_the_tests_are_append_only(settings: Settings, tmp_path: Path) -> None:
    path = tmp_path / "app.sqlite"
    old_app_database(path)
    test = with_trades(settings)
    with closing(PlanStore(path)) as store:
        store.add(1, {SHORT: test})
        # All or none: the second of these is refused.
        with pytest.raises(sqlite3.IntegrityError, match="append-only"):
            store.add(1, {MEDIUM: test, SHORT: test})
        assert list(store.tests_of(1)) == [SHORT]
    with closing(sqlite3.connect(path)) as raw:
        for change in (
            "UPDATE plan_tests SET document = ''",
            "DELETE FROM plan_tests",
            "INSERT OR REPLACE INTO plan_tests VALUES (1, 1, 'short_term', '')",
            "INSERT OR REPLACE INTO plan_tests VALUES (9, 1, 'short_term', '')",
        ):
            with pytest.raises(sqlite3.IntegrityError, match="append-only"):
                raw.execute(change)


# The plans of one stock


def scanned(settings: Settings, folder: Path) -> PipelineResult:
    return run_pipeline(settings, FakeProvider(scan_bars()), directory=folder)


def add_prices(settings: Settings, ticker: str, bars: pd.DataFrame) -> None:
    with closing(PriceStore(settings.storage.price_db)) as prices:
        prices.replace_history(ticker, bars, bars.index[0].date())


def test_a_later_price_changes_no_plan(small: Settings, tmp_path: Path) -> None:
    scanned(small, tmp_path)
    before = stock_plans("AAA", small)
    closes = [100.0 + day for day in range(300)]
    later = bars_from_closes([*closes, 900.0, 950.0], start="2023-04-24")
    add_prices(small, "AAA", later.assign(volume=1_000_000.0))
    assert stock_plans("AAA", small) == before
    assert {entry.plan.day for entry in before.plans.values()} == {FRIDAY}
    assert before.old_prices is None


def test_a_stock_whose_prices_end_early_has_a_warning(small: Settings, tmp_path: Path) -> None:
    scanned(small, tmp_path)
    add_prices(small, "GONE", bars_from_closes([10.0] * 250, start="2023-01-02"))
    plans = stock_plans("GONE", small)
    last = plans.plans[SHORT].plan.day
    assert last < FRIDAY
    assert f"is of {last}, before the scan date {FRIDAY}" in plans.old_prices
    assert "out of date" in plans.old_prices


def test_no_bar_up_to_the_scan(small: Settings, tmp_path: Path) -> None:
    scanned(small, tmp_path)
    add_prices(small, "LATE", bars_from_closes([10.0] * 5, start="2024-06-17"))
    with pytest.raises(PlanError, match="No prices up to the scan date 2024-06-14 .* LATE"):
        stock_plans("LATE", small)


# The web API


@pytest.fixture
def client(small: Settings, tmp_path: Path) -> TestClient:
    app = create_app(
        small,
        make_provider=lambda _: FakeProvider(scan_bars()),
        universe_dir=tmp_path,
        web_dist=tmp_path / "dist",
    )
    return TestClient(app, base_url="http://127.0.0.1")


def test_meta_names_the_plans(client: TestClient, small: Settings) -> None:
    info = client.get("/api/meta").json()["plans"]
    assert {entry["id"]: entry["name"] for entry in info["plans"]} == PLAN_NAMES
    assert {entry["id"]: entry["name"] for entry in info["levels"]} == LEVEL_NAMES
    assert {entry["id"]: entry["name"] for entry in info["exit_reasons"]} == EXIT_NAMES
    assert set(LEVEL_NAMES) == set(LevelId)
    assert set(EXIT_NAMES) <= set(ExitReason)
    assert info["notes"] == PLAN_NOTES
    assert info["not_fitting"] == NOT_FITTING_NOTE
    for entry in info["plans"]:
        expected = backtest_notes(Strategy(entry["id"]), small.strategies.min_rating)
        assert entry["test_notes"] == expected


def test_fits_text() -> None:
    assert fits_text(True) == "the strategy fits"
    assert fits_text(False) == "the strategy does not fit"
    assert fits_text(None) == "the stock has no rating in the latest scan"


def check_plans(answer: dict, plans: StockPlans) -> None:
    """Compare the served plans of a stock with the computed ones."""
    assert [entry["strategy"] for entry in answer["plans"]] == list(Strategy)
    for served, (strategy, entry) in zip(answer["plans"], plans.plans.items(), strict=True):
        plan = entry.plan
        assert served["name"] == PLAN_NAMES[strategy]
        assert (served["rating"], served["fits"]) == (entry.rating, entry.fits)
        assert served["fits_text"] == fits_text(entry.fits)
        assert served["day"] == str(plan.day)
        for name in (
            "no_plan",
            "no_plan_text",
            "risk",
            "reward",
            "max_sessions",
            "stop_adjustment",
        ):
            assert served[name] == getattr(plan, name)
        levels = {level["id"]: level for level in served["levels"]}
        assert list(levels) == list(plan.levels)
        for level, price in plan.levels.items():
            assert levels[level] == {
                "id": level,
                "name": LEVEL_NAMES[level],
                "price": price.price,
                "change": price.change,
                "rule": price.rule,
            }


def test_plans_of_a_rated_stock(client: TestClient, small: Settings, tmp_path: Path) -> None:
    result = scanned(small, tmp_path)
    answer = client.get("/api/stocks/aaa/plans").json()
    assert (answer["ticker"], answer["scan_date"]) == ("AAA", str(FRIDAY))
    assert (answer["old_prices"], answer["no_test"]) == (None, None)
    plans = stock_plans("AAA", small)
    check_plans(answer, plans)
    assert any(entry["levels"] for entry in answer["plans"])
    row = next(row for row in result.scan.rows if row.ticker == "AAA")
    for entry in answer["plans"]:
        rating = row.ratings[entry["strategy"]].rating
        assert entry["rating"] == rating
        assert entry["fits"] == (rating >= small.strategies.min_rating)
        assert entry["color"] == rating_color(rating, small.rating.color)
        # The stored test in short.
        test = result.plan_tests[Strategy(entry["strategy"])]
        chosen = test.overall.chosen
        short = entry["test"]
        assert short["comparison"]["text"] == comparison_text(chosen.comparison, test)
        assert short["closed"]["trades"] == chosen.closed.trades
        assert short["closed"]["mean_return"] == chosen.closed.mean_return
        assert short["closed"]["exit_shares"] == dict(chosen.closed.exit_shares)
        assert short["comparison"]["holding"]["low_tail"] == chosen.comparison.holding.low_tail
        assert short["comparison"]["plan"]["low_tail"] == chosen.comparison.plan.low_tail
        assert short["notes"] == backtest_notes(test.strategy, test.min_rating)
        # One stock has far too few trades.
        assert not short["closed"]["enough_trades"]
        assert short["too_few"] == too_few_text(small.plans.min_trades)


def test_plans_of_a_stock_without_a_rating(
    client: TestClient, small: Settings, tmp_path: Path
) -> None:
    scanned(small, tmp_path)
    add_prices(small, "XTRA", bars_from_closes([10.0] * 300, start="2023-04-24"))
    for ticker in ("DDD", "XTRA"):  # one that is excluded from the scan, one that is not in it
        answer = client.get(f"/api/stocks/{ticker}/plans").json()
        check_plans(answer, stock_plans(ticker, small))
        for entry in answer["plans"]:
            assert [entry[name] for name in ("rating", "color", "fits")] == [None] * 3
            assert entry["test"] is not None


def test_plans_that_do_not_exist(client: TestClient, small: Settings, tmp_path: Path) -> None:
    for path in ("/api/stocks/AAA/plans", "/api/plans"):
        assert client.get(path).status_code == 404
    assert client.get("/api/stocks/AAA/plans").json()["detail"] == NO_SCAN_TEXT
    assert client.get("/api/plans").json()["detail"] == NO_BACKTEST_YET_TEXT
    scanned(small, tmp_path)
    unknown = client.get("/api/stocks/NOPE/plans")
    assert unknown.status_code == 404
    assert "No prices up to the scan date 2024-06-14 are cached for NOPE." in unknown.text


def test_a_backtest_without_a_test_of_the_plans(
    client: TestClient, small: Settings, tmp_path: Path
) -> None:
    result = scanned(small, tmp_path)
    with closing(AppStore(small.storage.app_db)) as store:
        store.save_backtest(result.backtest)
    answer = client.get("/api/plans")
    assert answer.status_code == 404
    text = answer.json()["detail"]
    assert text.startswith(f"The stored backtest of {FRIDAY} has no test of the plans")
    # The plans themselves are still shown.
    plans = client.get("/api/stocks/AAA/plans").json()
    assert plans["no_test"] == text
    assert [entry["test"] for entry in plans["plans"]] == [None] * 3


def test_the_whole_tests(client: TestClient, small: Settings, tmp_path: Path) -> None:
    scanned(small, tmp_path)
    stored = newest_plan_tests(small)
    answer = client.get("/api/plans").json()
    assert datetime.fromisoformat(answer["created_at"]) == stored.created_at
    assert [entry["strategy"] for entry in answer["tests"]] == list(Strategy)
    for entry, test in zip(answer["tests"], stored.tests.values(), strict=True):
        assert entry["notes"] == backtest_notes(test.strategy, test.min_rating)
        assert [period["year"] for period in entry["years"]] == [p.year for p in test.years]
        periods = zip([entry["overall"], *entry["years"]], [test.overall, *test.years], strict=True)
        for period, own in periods:
            for name in ("chosen", "any_stock"):
                served, figures = period[name], getattr(own, name)
                assert served["counts"] == vars(figures.counts)
                assert served["closed"]["trades"] == figures.closed.trades
                assert served["open"]["mean_return"] == figures.open.mean_return
                assert served["comparison"]["text"] == comparison_text(figures.comparison, test)


# The commands


@pytest.fixture
def command(
    small: Settings, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture
) -> Callable[..., tuple[int, str]]:
    monkeypatch.setattr(cli, "load_settings", lambda: small)
    monkeypatch.setattr(cli, "UNIVERSE_DIR", tmp_path)
    monkeypatch.setattr(cli, "make_price_provider", lambda _: FakeProvider(scan_bars()))

    def run(*arguments: str) -> tuple[int, str]:
        capsys.readouterr()
        code = cli.main(list(arguments))
        return code, capsys.readouterr().out

    return run


def test_the_commands(command: Callable[..., tuple[int, str]], small: Settings) -> None:
    code, output = command("plan", "show", "--tickers", "AAA")
    assert (code, NO_SCAN_TEXT in output) == (1, True)
    code, output = command("plan", "test")
    assert (code, output.strip()) == (1, NO_BACKTEST_YET_TEXT)

    code, output = command("scan", "run")
    assert code == 0
    sentences = [
        comparison_text(test.overall.chosen.comparison, test)
        for test in newest_plan_tests(small).tests.values()
    ]
    assert all(sentence in output for sentence in sentences)

    code, output = command("plan", "show", "--tickers", "aaa,DDD,NOPE")
    assert code == 1  # NOPE has no prices
    assert "=== AAA ===" in output
    assert "Short-term: rating " in output
    assert "Long-term: the stock has no rating in the latest scan" in output
    assert "are cached for NOPE" in output
    assert output.count("Test: ") == 6
    assert all(note in output for note in PLAN_NOTES)
    for strategy in Strategy:
        notes = backtest_notes(strategy, small.strategies.min_rating)
        assert all(note in output for note in notes)

    code, output = command("plan", "test")
    assert code == 0
    assert all(name in output for name in PLAN_NAMES.values())
    code, output = command("plan", "test", "--strategy", "medium_term")
    assert code == 0
    assert PLAN_NAMES[MEDIUM] in output
    assert PLAN_NAMES[SHORT] not in output
    assert all(note in output for note in backtest_notes(MEDIUM, small.strategies.min_rating))
    assert "2024" in output

    code, output = command("backtest", "run")
    assert code == 0
    assert all(sentence in output for sentence in sentences)


def test_a_scan_from_before_the_strategies_has_no_plans(small: Settings) -> None:
    old_database(small.storage.app_db, 12)
    with closing(AppStore(small.storage.app_db)) as store:
        text = no_scan_text(store)
    with pytest.raises(PlanError) as error:
        stock_plans("AAA", small)
    assert str(error.value) == text
