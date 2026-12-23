import logging
from collections.abc import Iterator
from pathlib import Path

import pytest

from stock_scanner import api_keys
from stock_scanner.backtest.result import BacktestResult
from stock_scanner.company.finnhub_provider import KEY_NAME
from stock_scanner.config import REPO_ROOT, Settings, load_settings
from stock_scanner.explain import selection
from stock_scanner.market_calendar import MarketCalendar
from stock_scanner.pipeline import run_pipeline
from stock_scanner.prices.store import PriceStore
from stock_scanner.scan import ScanResult
from tests.company_helpers import SOUND, FakeCompanyProvider
from tests.helpers import FRIDAY, FakeProvider, scan_bars, tune, with_small_universe


@pytest.fixture(autouse=True)
def no_api_key(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Keep the developer's own key out of the tests, so that none can call the network."""
    monkeypatch.setattr(api_keys, "ENV_FILE", tmp_path / "no-key.env")
    monkeypatch.delenv(KEY_NAME, raising=False)
    monkeypatch.delenv(selection.KEY_NAME, raising=False)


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
