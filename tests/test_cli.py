import json
from contextlib import closing
from dataclasses import replace
from datetime import date
from pathlib import Path

import pandas as pd
import pytest

from stock_scanner import cli
from stock_scanner.backtest.result import BacktestResult, Regime, Statistic
from stock_scanner.backtest.stats import Summary
from stock_scanner.backtest.subjects import BASELINE, Subject, SubjectKind
from stock_scanner.backtest.texts import BACKTEST_NOTES, CHECK_SCOPE_NOTE, NO_WARNINGS_TEXT
from stock_scanner.config import REPO_ROOT, load_settings
from stock_scanner.market_calendar import MarketCalendar
from stock_scanner.prices.provider import PriceProviderError
from stock_scanner.prices.store import PriceStore
from stock_scanner.scan import ScanResult
from stock_scanner.storage.app_store import AppStore
from stock_scanner.strategies import STRATEGIES
from stock_scanner.texts import (
    ALL_SIGNS_ONLY_TEXT,
    NO_BACKTEST_YET_TEXT,
    NO_SCAN_TEXT,
    NO_STRATEGY_TEXT,
)
from stock_scanner.universe import read_member_list
from tests.helpers import (
    FakeProvider,
    bars_from_closes,
    make_bars,
    scan_bars,
    tune,
    with_small_universe,
)
from tests.rating_helpers import with_ratings

FRIDAY = date(2024, 6, 14)
CLOSES = {"2024-06-12": 102.0, "2024-06-13": 103.0, "2024-06-14": 104.0}
LOCAL_SETTINGS = """
[prices]
batch_size = 1
batch_delay_seconds = 0
[prices.retry]
max_attempts = 1
max_consecutive_failed_batches = 2
[cli]
status_detail_limit = 2
thin_history_rows = 3
"""

pytestmark = pytest.mark.usefixtures("restore_logging")


@pytest.fixture(autouse=True)
def database(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Point the CLI at a temporary folder and a fixed target session."""
    local = tmp_path / "local.toml"
    local.write_text(LOCAL_SETTINGS)
    settings = load_settings(REPO_ROOT / "config/defaults.toml", local, root=tmp_path)
    monkeypatch.setattr(cli, "load_settings", lambda: settings)
    monkeypatch.setattr(MarketCalendar, "latest_closed_session", lambda self: FRIDAY)
    return settings.storage.price_db


def use_provider(monkeypatch: pytest.MonkeyPatch, provider: FakeProvider) -> None:
    monkeypatch.setattr(cli, "make_price_provider", lambda settings: provider)


def test_update_stores_bars(
    database: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    late = make_bars({"2024-06-12": 1.0, "2024-06-13": 2.0})
    use_provider(monkeypatch, FakeProvider({"BRK.B": make_bars(CLOSES), "LATE": late}))
    assert cli.main(["prices", "update", "--tickers", "brk-b,LATE,NOPE"]) == 0
    output = capsys.readouterr().out
    assert "With the target session: 1 of 3" in output
    assert "Behind: 1 tickers were downloaded" in output
    assert "Failed: NOPE, not found" in output
    store = PriceStore(database)
    assert store.row_counts() == {"BRK.B": 3, "LATE": 2}
    store.close()


def test_preset_update_includes_the_reference_tickers(monkeypatch: pytest.MonkeyPatch) -> None:
    provider = FakeProvider({})
    use_provider(monkeypatch, provider)
    cli.main(["prices", "update", "--preset", "sp500", "--limit", "1"])
    first = read_member_list("sp500")["ticker"].iloc[0]
    assert [request.tickers for request in provider.requests] == [("SPY",), ("^VIX",), (first,)]


def test_aborted_update_returns_1(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    down = [PriceProviderError("down")] * 2
    use_provider(monkeypatch, FakeProvider({"OK": make_bars(CLOSES)}, failures=down))
    assert cli.main(["prices", "update", "--tickers", "A,B,OK"]) == 1
    output = capsys.readouterr().out
    assert "ABORTED" in output
    assert "not attempted:   1" in output


def test_update_where_everything_fails_returns_1(monkeypatch: pytest.MonkeyPatch) -> None:
    use_provider(monkeypatch, FakeProvider({}))
    assert cli.main(["prices", "update", "--tickers", "NOPE"]) == 1


def test_status_lists_stale_and_thin_tickers(
    database: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    store = PriceStore(database)
    for ticker in ("A", "B", "C", "D"):
        store.replace_history(ticker, make_bars(CLOSES), FRIDAY)
    for day, ticker in enumerate(("OLD1", "OLD2", "OLD3"), start=3):
        store.replace_history(ticker, make_bars({f"2024-06-0{day}": 5.0}), FRIDAY)
    store.close()

    assert cli.main(["prices", "status"]) == 0
    output = capsys.readouterr().out
    assert "Newest bar:     2024-06-14 for 4 tickers" in output
    assert "Older newest bar: 3" in output
    assert "Fewer than 3 bars: 3" in output
    # Two listings, each cut off after two tickers.
    assert output.count("OLD1") == output.count("OLD2") == 2
    assert "OLD3" not in output

    cli.main(["prices", "status", "--tickers", "b"])
    assert "B                 3 rows  2024-06-12 to 2024-06-14" in capsys.readouterr().out


def test_status_lists_failures_of_every_kind(
    database: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    store = PriceStore(database)
    store.record_failure("GONE", "not found", missing=True)
    store.record_failure("DOWN", "rate limited", missing=False)
    store.close()
    cli.main(["prices", "status"])
    output = capsys.readouterr().out
    assert "Failing:        2" in output
    assert "GONE         missing in 1 runs  not found" in output
    assert "DOWN         missing in 0 runs  rate limited" in output


def test_status_of_an_empty_cache(capsys: pytest.CaptureFixture[str]) -> None:
    assert cli.main(["prices", "status"]) == 0
    assert "Tickers cached: 0" in capsys.readouterr().out


def test_universe_refresh(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    class Source:
        tickers = [f"{first}{second}" for first in "ABCDE" for second in "ABCDEFGHIJKLMNOPQRST"]

        def fetch(self, index: str) -> pd.DataFrame:
            return pd.DataFrame({"ticker": self.tickers, "name": "N", "sector": "S"})

    monkeypatch.setattr(cli, "make_member_list_source", lambda settings: Source())
    monkeypatch.setattr(cli, "UNIVERSE_DIR", tmp_path)
    assert cli.main(["universe", "refresh", "--index", "nasdaq100"]) == 0
    assert len(read_member_list("nasdaq100", tmp_path)) == 100
    # A hundred members are too few for this index.
    assert cli.main(["universe", "refresh", "--index", "sp500"]) == 1
    assert "NOT refreshed" in capsys.readouterr().out
    assert not (tmp_path / "sp500.csv").exists()


def test_signals_show(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    # 300 rising sessions that end on the target session; MSFT is too thinly traded.
    rising = bars_from_closes([100.0 + day for day in range(300)], start="2023-04-24")
    assert rising.index[-1].date() == FRIDAY
    bars = {
        "AAPL": rising.assign(volume=1_000_000.0),
        "MSFT": rising,
        "ZZZ1": rising.iloc[-1:],
        "SPY": rising,
    }
    use_provider(monkeypatch, FakeProvider(bars))
    assert cli.main(["prices", "update", "--tickers", "AAPL,MSFT,ZZZ1,SPY"]) == 0
    capsys.readouterr()

    assert cli.main(["signals", "show", "--tickers", "aapl,MSFT,ZZZ1,NOPE"]) == 0
    apple, microsoft, short = capsys.readouterr().out.split(": last bar 2024-06-14")[1:]
    assert "Universe filters: passes" in apple
    assert "T1  Uptrend (trend)" in apple
    assert "B2  New 52-week high (breakout)" in apple
    assert "389.50" in apple  # the average of the closes 380 to 399
    assert "FAILS traded_value" in microsoft
    assert "FAILS traded_value, history" in short
    assert "Active signals: 0" in short
    assert "Warning signs: 0" in apple
    assert "not in the preset" in short
    assert "NOPE: not in the price cache" in short


def test_signals_show_without_data(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    assert cli.main(["signals", "show", "--tickers", "AAPL"]) == 1
    assert "benchmark SPY is not in the price cache" in capsys.readouterr().out
    use_provider(monkeypatch, FakeProvider({"SPY": make_bars(CLOSES)}))
    cli.main(["prices", "update", "--tickers", "SPY"])
    assert cli.main(["signals", "show", "--tickers", "AAPL"]) == 1
    assert "AAPL: not in the price cache" in capsys.readouterr().out


@pytest.fixture
def small_universe(tmp_path: Path, database: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """A preset of four stocks, served by a fake provider."""
    settings = with_small_universe(cli.load_settings(), tmp_path)
    monkeypatch.setattr(cli, "load_settings", lambda: settings)
    monkeypatch.setattr(cli, "UNIVERSE_DIR", tmp_path)
    use_provider(monkeypatch, FakeProvider(scan_bars()))


@pytest.mark.usefixtures("small_universe")
def test_scan_run_and_show(capsys: pytest.CaptureFixture[str]) -> None:
    assert cli.main(["scan", "show"]) == 1
    assert NO_SCAN_TEXT in capsys.readouterr().out

    assert cli.main(["scan", "run"]) == 0
    output = capsys.readouterr().out
    assert "With the target session: 6 of 6" in output  # the price update came first
    assert "NOTE: Company figures, earnings dates and news were not downloaded." in output
    assert "FINNHUB_API_KEY is not set" in output
    assert "Stored as run 1" in output
    assert "Stocks: 4, rated: 3, excluded: 1" in output
    assert "traded_value      1" in output

    assert cli.main(["scan", "show", "--date", "2024-06-14"]) == 0
    output = capsys.readouterr().out
    assert "Scan date: 2024-06-14 (preset small)" in output
    assert "33% of stocks above their 50-day average; index above its 200-day" in output
    assert "MKT flag (index above its long-term average): yes" in output
    assert ALL_SIGNS_ONLY_TEXT in output
    assert output.count("none         not known") == 3
    for text in ("Strategy", *(info.name for info in STRATEGIES.values())):
        assert text in output
    assert "Sorted by: Best strategy." in output
    assert "change over 5 sessions" in output
    assert output.index("Alpha") < output.index("Beta") < output.index("Gamma")
    assert "Delta" not in output

    cli.main(["scan", "show", "--top", "1"])
    assert "Beta" not in capsys.readouterr().out
    assert cli.main(["scan", "show", "--date", "2024-06-13"]) == 1
    assert "No scan is stored for 2024-06-13." in capsys.readouterr().out


@pytest.mark.usefixtures("small_universe")
def test_scan_show_has_four_orders(database: Path, capsys: pytest.CaptureFixture[str]) -> None:
    cli.main(["scan", "run"])
    store = AppStore(database.parent / "app.sqlite")
    stored = store.latest_scan()
    assert stored is not None

    alpha, beta, gamma = stored.rows
    rows = [
        with_ratings(alpha, 60, 50, 40),
        with_ratings(beta, 40, 80, 30),
        with_ratings(gamma, 10, 10, 45),
    ]
    store.save_scan(replace(stored, rows=rows))
    store.close()

    capsys.readouterr()
    for order, names in {
        None: ["Beta", "Alpha", "Gamma"],
        "best": ["Beta", "Alpha", "Gamma"],
        "short_term": ["Alpha", "Beta", "Gamma"],
        "medium_term": ["Beta", "Alpha", "Gamma"],
        "long_term": ["Gamma", "Alpha", "Beta"],
    }.items():
        cli.main(["scan", "show", *(["--sort", order] if order else [])])
        output = capsys.readouterr().out
        assert sorted(names, key=output.index) == names
    assert "Sorted by: Long-term." in output
    assert "Medium-term 80.0" in output
    assert NO_STRATEGY_TEXT in next(line for line in output.splitlines() if "Gamma" in line)


@pytest.mark.usefixtures("small_universe")
def test_scan_show_rounds_halves_up(database: Path, capsys: pytest.CaptureFixture[str]) -> None:
    cli.main(["scan", "run"])
    store = AppStore(database.parent / "app.sqlite")
    stored = store.latest_scan()
    assert stored is not None
    first, *others = stored.rows
    ratings = {
        name: replace(rating, rating=81.25, rating_change=change)
        for (name, rating), change in zip(first.ratings.items(), (6.25, -6.25, 0), strict=True)
    }
    market = replace(stored.market, score=62.5)
    rows = [replace(first, ratings=ratings), *others]
    store.save_scan(replace(stored, rows=rows, market=market))
    store.close()

    capsys.readouterr()
    cli.main(["scan", "show"])
    output = capsys.readouterr().out
    assert "81.3 (+6.3)" in output
    assert "81.3 (-6.3)" in output
    assert "Market conditions: 63 of 100" in output


@pytest.mark.usefixtures("small_universe")
def test_scan_show_lists_warning_signs_apart(
    database: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    cli.main(["scan", "run"])
    with closing(AppStore(database.parent / "app.sqlite")) as store:
        stored = store.latest_scan()
        assert stored is not None
        alpha, beta, gamma = stored.rows
        rows = [
            replace(alpha, signals=["T1", "V1"], warnings=["W4", "W5"]),
            replace(beta, signals=["T1"], warnings=[]),
            # As in a scan from before the warning signs.
            replace(gamma, signals=["T1"], warnings=None),
        ]
        store.save_scan(replace(stored, rows=rows))
    capsys.readouterr()
    cli.main(["scan", "show"])
    lines = capsys.readouterr().out.splitlines()
    assert any(line.endswith("  Signals | Warning signs") for line in lines)
    ends = [line.split("  ")[-1].strip() for line in lines if "Alpha" in line or "Beta" in line]
    assert ends == ["T1 V1 | W4 W5", "T1"]
    assert next(line for line in lines if "Gamma" in line).endswith("  T1")


def test_backtest_from_before_the_warning_signs(
    database: Path,
    small_scan: tuple[ScanResult, BacktestResult],
    capsys: pytest.CaptureFixture[str],
) -> None:
    backtest = small_scan[1]
    older = [entry for entry in backtest.statistics if entry.subject.kind != SubjectKind.WARNING]
    with closing(AppStore(database.parent / "app.sqlite")) as store:
        store.save_backtest(replace(backtest, statistics=older))
    assert cli.main(["backtest", "show"]) == 0
    assert f"\nWarning signs\n{NO_WARNINGS_TEXT}\n" in capsys.readouterr().out


@pytest.mark.usefixtures("small_universe")
def test_scan_run_without_an_update(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    provider = FakeProvider(scan_bars())
    use_provider(monkeypatch, provider)
    assert cli.main(["scan", "run", "--no-update"]) == 1
    assert "No scan: the benchmark is not in the price cache" in capsys.readouterr().out
    assert provider.requests == []
    cli.main(["prices", "update"])
    requests = len(provider.requests)
    assert cli.main(["scan", "run", "--no-update"]) == 0
    assert len(provider.requests) == requests


@pytest.mark.usefixtures("small_universe")
def test_scan_after_a_failed_update_uses_the_cache(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    cli.main(["prices", "update"])
    # A new session to ask for, but the provider is down.
    monkeypatch.setattr(MarketCalendar, "latest_closed_session", lambda self: date(2024, 6, 17))
    use_provider(monkeypatch, FakeProvider({}, failures=[PriceProviderError("down")] * 9))
    capsys.readouterr()
    assert cli.main(["scan", "run"]) == 1
    output = capsys.readouterr().out
    assert "ABORTED" in output
    assert "Scan date: 2024-06-14" in output


@pytest.mark.usefixtures("small_universe")
def test_backtest_run_and_show(database: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert cli.main(["backtest", "show"]) == 1
    assert NO_BACKTEST_YET_TEXT in capsys.readouterr().out
    assert cli.main(["backtest", "run"]) == 1
    assert "No backtest: the benchmark is not in the price cache" in capsys.readouterr().out

    cli.main(["prices", "update"])
    capsys.readouterr()
    assert cli.main(["scan", "run", "--no-update"]) == 0
    assert "Backtest stored as run 1" in capsys.readouterr().out
    store = AppStore(database.parent / "app.sqlite")
    stored = store.latest_backtest()
    store.close()
    assert stored is not None
    assert stored.as_of == FRIDAY

    assert cli.main(["backtest", "run"]) == 0
    output = capsys.readouterr().out
    assert "Stored as backtest 2" in output
    assert "After 60 sessions" in output
    assert all(note in output for note in BACKTEST_NOTES)

    # The figures of the first backtest are those of the second.
    for kind, expected in {
        "signals": ["Uptrend", "Relative strength", "\nWarning signs\n", "Relative weakness"],
        "groups": ["No active signal", "Trend + Breakout + Volume", "never occurred"],
    }.items():
        assert cli.main(["backtest", "show", "--kind", kind, "--date", "2024-06-14"]) == 0
        output = capsys.readouterr().out
        assert "Backtest as of 2024-06-14 (preset small)" in output
        assert "After 20 sessions" in output
        # The index is not compared with itself.
        itself = next(line for line in output.splitlines() if line.startswith("SPY itself"))
        assert itself.split()[6] == itself.split()[9] == "-"
        assert output.index("Baseline") < output.index("SPY itself") < output.index(expected[1])
        for text in [*expected, "All days", *BACKTEST_NOTES]:
            assert text in output

    # The ratings are shown at the horizons of each strategy.
    ratings = ["backtest", "show", "--kind", "ratings"]
    assert cli.main(ratings) == 0
    output = capsys.readouterr().out
    headings = [line.split(":")[0] for line in output.splitlines() if line.startswith("===")]
    assert headings == [
        "=== Short-term, after 5 sessions",
        "=== Medium-term, after 20 sessions",
        "=== Medium-term, after 60 sessions",
        "=== Long-term, after 60 sessions",
        "=== Long-term, after 252 sessions",
    ]
    for measure in ("  by mean return: ", "  by return over SPY in the same days: "):
        assert output.count(measure) == 5
    for text in ("90 to 100", "Baseline", CHECK_SCOPE_NOTE, *BACKTEST_NOTES):
        assert text in output
    assert cli.main([*ratings, "--horizon", "60"]) == 0
    output = capsys.readouterr().out
    assert output.count("=== ") == 2
    assert cli.main(["backtest", "show", "--horizon", "252"]) == 1
    assert "no figures for 252 sessions" in capsys.readouterr().out

    assert cli.main(["backtest", "show", "--date", "2024-06-13"]) == 1
    assert "No backtest is stored for 2024-06-13" in capsys.readouterr().out


@pytest.mark.usefixtures("small_universe")
def test_backtest_show_figures(database: Path, capsys: pytest.CaptureFixture[str]) -> None:
    cli.main(["scan", "run"])
    store = AppStore(database.parent / "app.sqlite")
    stored = store.latest_backtest()
    assert stored is not None
    summaries = {
        BASELINE: Summary(1000, 40, 0.01, 0.005, 0.5, -0.05, 0.02, -0.01, 0.45),
        Subject(SubjectKind.SIGNAL, "T1"): Summary(
            30, 3, 0.03125, -0.00125, 0.625, -0.04, 0.02, 0.01125, 0.55
        ),
        Subject(SubjectKind.SIGNAL, "B1"): Summary(
            29, 2, 0.77, 0.77, 0.77, -0.77, 0.77, 0.77, 0.77
        ),
    }
    statistics = [
        Statistic(subject, 5, Regime.MARKET_LOW, summary, summary.cases >= 30)
        for subject, summary in summaries.items()
    ]
    # The headings name the benchmark of the backtest, not the configured one.
    definition = replace(stored.definition, benchmark="QQQ")
    store.save_backtest(replace(stored, statistics=statistics, definition=definition))
    store.close()

    capsys.readouterr()
    assert cli.main(["backtest", "show", "--horizon", "5", "--regime", "market_low"]) == 0
    lines = capsys.readouterr().out.splitlines()
    assert "Days with market conditions below 50" in lines[1]
    headings = "Cases Stocks Mean vs base vs QQQ Median Positive Beat QQQ Drop QQQ"
    assert " ".join(lines[3].split()) == headings
    rows = {line.split("  ")[0]: line.split() for line in lines}
    # Halves round away from zero: 3.125% is 3.13%.
    assert rows["Uptrend"][1:] == [
        *("30", "3", "+3.13%", "+2.13%", "+1.13%", "-0.13%", "62.50%", "55.00%", "-4.00%", "+2.00%")
    ]
    assert " ".join(rows["Breakout"][1:]) == "29 2 fewer than 30 cases"
    assert not any("77" in line for line in lines)


@pytest.mark.usefixtures("small_universe")
def test_backtest_stored_with_other_horizons(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    cli.main(["scan", "run"])
    settings = tune(cli.load_settings(), "backtest", horizons=[10], default_horizon=10)
    monkeypatch.setattr(cli, "load_settings", lambda: settings)
    capsys.readouterr()
    assert cli.main(["backtest", "show"]) == 1
    assert "no figures for 10 sessions" in capsys.readouterr().out


def test_api_schema(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    out = tmp_path / "openapi.json"
    assert cli.main(["api", "schema", "--out", str(out)]) == 0
    assert "/api/scan/latest" in json.loads(out.read_text())["paths"]
    assert str(out) in capsys.readouterr().out


def test_app_serves_on_this_computer_only(monkeypatch: pytest.MonkeyPatch) -> None:
    calls = []
    monkeypatch.setattr(
        cli, "serve", lambda app, host, port, open_browser: calls.append((host, port, open_browser))
    )
    assert cli.main(["app"]) == 0
    assert cli.main(["app", "--port", "9000", "--no-browser"]) == 0
    assert calls == [("127.0.0.1", 8321, True), ("127.0.0.1", 9000, False)]
