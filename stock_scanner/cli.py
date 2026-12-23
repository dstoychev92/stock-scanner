"""Command line interface: argument parsing and printing only."""

import argparse
import sys
from collections.abc import Sequence

import pandas as pd

from stock_scanner.config import Settings, load_settings
from stock_scanner.eligibility import failed_filters
from stock_scanner.logging_setup import setup_logging
from stock_scanner.market_calendar import MarketCalendar
from stock_scanner.prices.adjust import adjusted_bars
from stock_scanner.prices.coverage import TickerCoverage, cache_coverage
from stock_scanner.prices.provider import PriceProvider
from stock_scanner.prices.store import PriceStore
from stock_scanner.prices.updater import UpdateReport, update_prices
from stock_scanner.prices.yfinance_provider import YFinanceProvider
from stock_scanner.signals.definitions import SIGNALS
from stock_scanner.signals.engine import UniverseSignals, compute_universe_signals
from stock_scanner.universe import UNIVERSE_DIR, preset_members, unique_tickers
from stock_scanner.universe_refresh import MemberListSource, WikipediaSource, refresh_member_lists


def main(arguments: Sequence[str] | None = None) -> int:
    """Run one command and return the process exit code."""
    settings = load_settings()
    options = _build_parser(settings).parse_args(arguments)
    setup_logging(settings.logging)
    return options.command(settings, options)


def make_price_provider(settings: Settings) -> PriceProvider:
    """Create the price source; tests replace this function."""
    return YFinanceProvider(settings.prices.yfinance)


def make_member_list_source(settings: Settings) -> MemberListSource:
    """Create the source of index member lists; tests replace this function."""
    return WikipediaSource(settings.universe.refresh)


def _build_parser(settings: Settings) -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="stock_scanner.cli")
    groups = parser.add_subparsers(required=True, metavar="{prices,universe,signals}")

    prices = groups.add_parser("prices", help="price cache").add_subparsers(required=True)
    update = prices.add_parser("update", help="download missing sessions")
    update.add_argument("--preset", choices=sorted(settings.universe.presets))
    update.add_argument("--limit", type=int, help="only the first N stocks of the preset")
    update.add_argument("--tickers", help="exactly these tickers instead of a preset: A,B,C")
    update.set_defaults(command=_prices_update)
    status = prices.add_parser("status", help="show what is cached")
    status.add_argument("--tickers", help="list only these tickers: A,B,C")
    status.set_defaults(command=_prices_status)

    universe = groups.add_parser("universe", help="member lists").add_subparsers(required=True)
    refresh = universe.add_parser("refresh", help="download the index member lists again")
    refresh.add_argument("--index", choices=sorted(settings.universe.refresh.indexes))
    refresh.set_defaults(command=_universe_refresh)

    signals = groups.add_parser("signals", help="buy signals").add_subparsers(required=True)
    show = signals.add_parser("show", help="show the current signals of some tickers")
    show.add_argument("--tickers", required=True, help="tickers to show: A,B,C")
    show.set_defaults(command=_signals_show)
    return parser


def _prices_update(settings: Settings, options: argparse.Namespace) -> int:
    if options.tickers:
        tickers = unique_tickers(options.tickers.split(","))
    else:
        members = preset_members(settings.universe, options.preset)["ticker"][: options.limit]
        tickers = unique_tickers([*settings.universe.reference_tickers, *members])
    calendar = MarketCalendar(settings.market)
    store = PriceStore(settings.storage.price_db)
    try:
        report = update_prices(
            tickers,
            make_price_provider(settings),
            store,
            settings.prices,
            calendar.latest_closed_session(),
            sessions_between=calendar.sessions_between,
            on_progress=lambda done, total: print(f"  {done}/{total} tickers", flush=True),
        )
    finally:
        store.close()
    _print_report(report, settings.cli.status_detail_limit)
    all_failed = bool(report.failed) and len(report.failed) == report.requested
    return 1 if report.aborted or all_failed else 0


def _print_report(report: UpdateReport, detail_limit: int) -> None:
    if report.aborted:
        print("ABORTED: the price provider kept failing. Run the update again later.")
    print(f"Target session:    {report.target_session}")
    print(f"Tickers requested: {report.requested}")
    print(f"  up to date:      {report.up_to_date}")
    print(f"  updated:         {report.updated}")
    print(f"  fully refetched: {report.refetched}")
    print(f"  failed:          {len(report.failed)}")
    print(f"  not attempted:   {len(report.not_attempted)}")
    print(f"With the target session: {report.at_target_session} of {report.requested}")
    print(f"Rows written:      {report.rows_written}")
    print(f"Provider requests: {report.provider_requests}")
    print(f"Duration:          {report.duration_seconds:.1f} s")
    if report.behind:
        print(
            f"Behind: {len(report.behind)} tickers were downloaded, but the provider has no "
            f"usable bar for {report.target_session} yet. The next run asks again."
        )
        for ticker, last in sorted(report.behind.items())[:detail_limit]:
            print(f"  {ticker:<12} newest bar {last}")
    for ticker, reason in sorted(report.failed.items()):
        print(f"Failed: {ticker}, {reason}")


def _prices_status(settings: Settings, options: argparse.Namespace) -> int:
    store = PriceStore(settings.storage.price_db)
    try:
        statuses = store.statuses()
        coverage = cache_coverage(store, settings.cli.thin_history_rows)
    finally:
        store.close()
    failing = [status for status in statuses.values() if status.last_error]
    limit = settings.cli.status_detail_limit
    print(f"Tickers cached: {len(coverage.tickers)}, rows: {coverage.total_rows}")
    if coverage.tickers:
        print(f"Date range:     {coverage.first_date} to {coverage.last_date}")

    if options.tickers:
        wanted = unique_tickers(options.tickers.split(","))
        _print_tickers([entry for entry in coverage.tickers if entry.ticker in wanted])
    elif len(coverage.tickers) <= limit:
        _print_tickers(coverage.tickers)

    if coverage.tickers:
        print(f"Newest bar:     {coverage.common_last_date} for {coverage.at_common_date} tickers")
        print(f"Older newest bar: {len(coverage.stale)}")
        _print_tickers(coverage.stale[:limit])
        print(f"Fewer than {settings.cli.thin_history_rows} bars: {len(coverage.thin)}")
        _print_tickers(coverage.thin[:limit])
    print(f"Failing:        {len(failing)}")
    for status in failing:
        print(
            f"  {status.ticker:<12} missing in {status.consecutive_failures} runs  "
            f"{status.last_error}"
        )
    return 0


def _print_tickers(entries: Sequence[TickerCoverage]) -> None:
    for entry in entries:
        print(f"  {entry.ticker:<12} {entry.rows:>6} rows  {entry.first_date} to {entry.last_date}")


def _universe_refresh(settings: Settings, options: argparse.Namespace) -> int:
    refresh = settings.universe.refresh
    indexes = [options.index] if options.index else list(refresh.indexes)
    results = refresh_member_lists(
        indexes, make_member_list_source(settings), refresh, UNIVERSE_DIR
    )
    for result in results:
        outcome = "refreshed" if result.problem is None else f"NOT refreshed: {result.problem}"
        print(f"{result.index:<12} {result.members:>5} members  {outcome}")
    return 1 if any(result.problem for result in results) else 0


def _signals_show(settings: Settings, options: argparse.Namespace) -> int:
    wanted = unique_tickers(options.tickers.split(","))
    benchmark = settings.universe.benchmark
    members = list(preset_members(settings.universe)["ticker"])
    store = PriceStore(settings.storage.price_db)
    try:
        # Relative strength is a rank, so the whole preset is needed.
        bars = store.load_many(unique_tickers([*members, *wanted]))
        benchmark_bars = store.load_bars(benchmark)
    finally:
        store.close()
    if benchmark_bars.empty:
        print(f"The benchmark {benchmark} is not in the price cache. Run 'prices update' first.")
        return 1
    signals = compute_universe_signals(bars, benchmark_bars, settings)
    for ticker in wanted:
        if ticker not in bars:
            print(f"{ticker}: not in the price cache")
            continue
        failed = failed_filters(
            adjusted_bars(bars[ticker]), settings.universe.filters, bars[ticker].index[-1]
        )
        _print_signals(ticker, signals, failed)
        if ticker not in members:
            print("  Note: not in the preset; ranked together with it for relative strength")
    return 0 if any(ticker in bars for ticker in wanted) else 1


def _print_signals(ticker: str, signals: UniverseSignals, failed: Sequence[str]) -> None:
    details = signals.latest_details.loc[ticker]
    day = details["last_date"]
    print(f"{ticker}: last bar {day.date()}")
    print(f"  Universe filters: {'FAILS ' + ', '.join(failed) if failed else 'passes'}")
    active = [entry for entry in SIGNALS.values() if signals.active[entry.id].at[day, ticker]]
    print(f"  Active signals: {len(active)}")
    for signal in active:
        print(f"    {signal.id}  {signal.name} ({signal.group})")
    print("  Values:")
    for name, value in details.drop("last_date").items():
        if pd.isna(value):
            text = "-"
        elif isinstance(value, float):
            text = f"{value:,.2f}"
        else:
            text = "yes" if value else "no"
        print(f"    {name:<15} {text:>18}")


if __name__ == "__main__":
    sys.exit(main())
