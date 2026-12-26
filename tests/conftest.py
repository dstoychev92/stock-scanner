import logging
import shutil
from collections.abc import Iterator
from pathlib import Path

import pytest

from stock_scanner import api_keys, pipeline
from stock_scanner.alerts import notify
from stock_scanner.backtest.result import BacktestResult
from stock_scanner.company.finnhub_provider import KEY_NAME
from stock_scanner.config import REPO_ROOT, Settings, load_settings
from stock_scanner.explain import selection
from stock_scanner.market_calendar import MarketCalendar
from stock_scanner.pipeline import run_pipeline
from stock_scanner.prices.store import PriceStore
from stock_scanner.scan import ScanResult
from tests.alert_helpers import FakeNotifier
from tests.check_helpers import FRIDAY_EVENING, CheckWorld, market_bars
from tests.company_helpers import SOUND, FakeCompanyProvider, FakeProfileProvider
from tests.helpers import FRIDAY, FakeProvider, scan_bars, tune, with_small_universe


@pytest.fixture(autouse=True)
def no_api_key(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Keep the developer's own key out of the tests, so that none can call the network."""
    monkeypatch.setattr(api_keys, "ENV_FILE", tmp_path / "no-key.env")
    monkeypatch.delenv(KEY_NAME, raising=False)
    monkeypatch.delenv(selection.KEY_NAME, raising=False)


@pytest.fixture(autouse=True)
def yahoo_profiles(monkeypatch: pytest.MonkeyPatch) -> FakeProfileProvider:
    """Stand in for the real source of company profiles, which needs no key to be called."""
    provider = FakeProfileProvider()
    monkeypatch.setattr(pipeline, "YahooProfileProvider", lambda *settings: provider)
    return provider


@pytest.fixture(autouse=True)
def desktop(monkeypatch: pytest.MonkeyPatch) -> FakeNotifier:
    """Stand in for the desktop, so that no test shows a notification."""
    notifier = FakeNotifier()
    monkeypatch.setattr(notify, "MacNotifier", lambda: notifier)
    return notifier


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    """The committed defaults, without the developer's local overrides."""
    return load_settings(local_path=tmp_path / "no-local-settings.toml")


@pytest.fixture
def small(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Settings:
    """Settings for the bars of `scan_bars`, with every file in the temporary folder."""
    monkeypatch.setattr(MarketCalendar, "latest_closed_session", lambda self: FRIDAY)
    settings = load_settings(
        REPO_ROOT / "config/defaults.toml", tmp_path / "none.toml", root=tmp_path
    )
    settings = tune(settings, "prices", batch_size=4, batch_delay_seconds=0)
    settings = tune(settings, "prices.retry", max_attempts=1)
    return with_small_universe(settings, tmp_path)


@pytest.fixture(scope="session")
def small_scan(tmp_path_factory: pytest.TempPathFactory) -> tuple[ScanResult, BacktestResult]:
    """A scan with company figures and its backtest. AAA, BBB and CCC are rated."""
    folder = tmp_path_factory.mktemp("small_scan")
    settings = with_small_universe(
        load_settings(REPO_ROOT / "config/defaults.toml", folder / "none.toml", root=folder), folder
    )
    company = FakeCompanyProvider(fundamentals={"AAA": SOUND, "BBB": SOUND})
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(MarketCalendar, "latest_closed_session", lambda self: FRIDAY)
        result = run_pipeline(
            settings, FakeProvider(scan_bars()), directory=folder, company=lambda _: company
        )
    return result.scan, result.backtest


@pytest.fixture
def store(tmp_path: Path) -> Iterator[PriceStore]:
    price_store = PriceStore(tmp_path / "prices.sqlite")
    yield price_store
    price_store.close()


@pytest.fixture
def restore_logging() -> Iterator[None]:
    """Undo what `setup_logging` does to the root logger."""
    root = logging.getLogger()
    handlers, level = root.handlers[:], root.level
    yield
    for handler in root.handlers[:]:
        if handler not in handlers:
            root.removeHandler(handler)
            handler.close()
    root.handlers[:] = handlers
    root.setLevel(level)


@pytest.fixture(scope="session")
def scanned_market(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """A folder with the databases of `market_bars` after a scan on Friday 2024-06-14."""
    folder = tmp_path_factory.mktemp("scanned_market")
    settings = market_settings(folder)
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(MarketCalendar, "latest_closed_session", lambda self: FRIDAY)
        run_pipeline(
            settings,
            FakeProvider(market_bars(settings)),
            directory=folder,
            company=lambda _: FakeCompanyProvider(fundamentals={"AAA": SOUND, "BBB": SOUND}),
            explain=selection.make_explanation_model,
            now=lambda: FRIDAY_EVENING,
        )
    return folder


@pytest.fixture
def world(scanned_market: Path, tmp_path: Path) -> CheckWorld:
    """A copy of the scanned market of its own for each test."""
    shutil.copytree(scanned_market, tmp_path, dirs_exist_ok=True)
    settings = market_settings(tmp_path)
    return CheckWorld(settings, tmp_path, FakeProvider(market_bars(settings)))


def market_settings(folder: Path) -> Settings:
    """Settings for `market_bars`, with every file in a folder and no waiting."""
    settings = load_settings(REPO_ROOT / "config/defaults.toml", folder / "none.toml", root=folder)
    settings = tune(settings, "prices", batch_delay_seconds=0)
    settings = tune(settings, "check", price_attempts=1)
    return with_small_universe(settings, folder)
