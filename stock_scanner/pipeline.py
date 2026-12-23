"""The daily pipeline: update the prices, rate all stocks, store the result.

Used by the command line and by the web app's background job.
"""

from collections.abc import Callable, Sequence
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path

from stock_scanner.analysis import analyse_universe
from stock_scanner.config import Settings
from stock_scanner.market_calendar import MarketCalendar
from stock_scanner.prices.provider import PriceProvider
from stock_scanner.prices.store import PriceStore
from stock_scanner.prices.updater import ProgressCallback, UpdateReport, update_prices
from stock_scanner.prices.yfinance_provider import YFinanceProvider
from stock_scanner.scan import ScanResult, run_scan
from stock_scanner.storage.app_store import AppStore
from stock_scanner.universe import UNIVERSE_DIR, preset_members, unique_tickers


@dataclass(frozen=True)
class PipelineResult:
    """What one run of the pipeline did.

    Attributes:
        run_id: Id of the stored scan.
        scan: The scan itself.
        update: The report of the price update; None if the run had none.
    """

    run_id: int
    scan: ScanResult
    update: UpdateReport | None


def run_pipeline(
    settings: Settings,
    provider: PriceProvider | None,
    *,
    preset: str | None = None,
    directory: Path = UNIVERSE_DIR,
    on_progress: ProgressCallback | None = None,
    on_updated: Callable[[UpdateReport], None] | None = None,
) -> PipelineResult:
    """Update the prices of a preset, scan it and store the scan.

    After an unsuccessful update the cached prices are still worth a scan: its date
    says how old they are, and `PipelineResult.update` tells what went wrong.

    The databases are opened and closed here, so this can run in any thread.

    Args:
        settings: Application settings.
        provider: The price source; None to use the cached prices as they are.
        preset: Preset name; the configured one if omitted.
        directory: Folder with the member lists.
        on_progress: Called during the update with the finished and total tickers.
        on_updated: Called with the report after the update, before the scan starts.

    Raises:
        ScanError: If the cache does not hold what a scan needs.
    """
    update = None
    if provider is not None:
        tickers = preset_tickers(settings, preset, directory=directory)
        update = update_price_cache(settings, provider, tickers, on_progress)
        if on_updated is not None:
            on_updated(update)
    with closing(PriceStore(settings.storage.price_db)) as prices:
        analysis = analyse_universe(prices, settings, preset, directory)
    scan = run_scan(analysis, settings)
    with closing(AppStore(settings.storage.app_db)) as store:
        run_id = store.save_scan(scan)
    return PipelineResult(run_id, scan, update)


def make_price_provider(settings: Settings) -> PriceProvider:
    """Create the price source that the application uses."""
    return YFinanceProvider(settings.prices.yfinance)


def update_price_cache(
    settings: Settings,
    provider: PriceProvider,
    tickers: Sequence[str],
    on_progress: ProgressCallback | None = None,
) -> UpdateReport:
    """Bring the cached prices of the tickers up to the latest closed session."""
    calendar = MarketCalendar(settings.market)
    with closing(PriceStore(settings.storage.price_db)) as store:
        return update_prices(
            tickers,
            provider,
            store,
            settings.prices,
            calendar.latest_closed_session(),
            sessions_between=calendar.sessions_between,
            on_progress=on_progress,
        )


def preset_tickers(
    settings: Settings,
    preset: str | None = None,
    limit: int | None = None,
    directory: Path = UNIVERSE_DIR,
) -> list[str]:
    """Return the reference tickers and the members of a preset, or its first `limit`."""
    members = preset_members(settings.universe, preset, directory)["ticker"][:limit]
    return unique_tickers([*settings.universe.reference_tickers, *members])
