from datetime import date
from pathlib import Path

import pandas as pd
import pytest

from stock_scanner import cli
from stock_scanner.config import REPO_ROOT, load_settings
from stock_scanner.market_calendar import MarketCalendar
from stock_scanner.prices.provider import PriceProviderError
from stock_scanner.prices.store import PriceStore
from stock_scanner.universe import read_member_list
from tests.helpers import FakeProvider, bars_from_closes, make_bars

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
