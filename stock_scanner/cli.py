"""Command line interface: argument parsing and printing only."""

import argparse
import sys
from collections.abc import Sequence

from stock_scanner.config import Settings, load_settings
from stock_scanner.logging_setup import setup_logging
from stock_scanner.market_calendar import MarketCalendar
from stock_scanner.prices.store import PriceStore
from stock_scanner.prices.updater import UpdateReport, update_prices
from stock_scanner.prices.yfinance_provider import YFinanceProvider
from stock_scanner.universe import preset_members, unique_tickers
from stock_scanner.universe_refresh import WikipediaSource, refresh_member_lists


def main(arguments: Sequence[str] | None = None) -> int:
    """Run one command and return the process exit code."""
    settings = load_settings()
    options = _build_parser(settings).parse_args(arguments)
    setup_logging(settings.logging)
    return options.command(settings, options)


def _build_parser(settings: Settings) -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="stock_scanner.cli")
    groups = parser.add_subparsers(required=True, metavar="{prices,universe}")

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
    return parser


def _prices_update(settings: Settings, options: argparse.Namespace) -> int:
    if options.tickers:
        tickers = unique_tickers(options.tickers.split(","))
    else:
        members = preset_members(settings.universe, options.preset)["ticker"][: options.limit]
        tickers = unique_tickers([*settings.universe.reference_tickers, *members])
    store = PriceStore(settings.storage.price_db)
    try:
        report = update_prices(
            tickers,
            YFinanceProvider(settings.prices.yfinance),
            store,
            settings.prices,
            MarketCalendar(settings.market).latest_closed_session(),
            on_progress=lambda done, total: print(f"  {done}/{total} tickers", flush=True),
        )
    finally:
        store.close()
    _print_report(report, settings.cli.status_detail_limit)
    return 1 if report.failed and len(report.failed) == report.requested else 0


def _print_report(report: UpdateReport, detail_limit: int) -> None:
    print(f"Target session:    {report.target_session}")
    print(f"Tickers requested: {report.requested}")
    print(f"  up to date:      {report.up_to_date}")
    print(f"  updated:         {report.updated}")
    print(f"  fully refetched: {report.refetched}")
    print(f"  failed:          {len(report.failed)}")
    print(f"Rows written:      {report.rows_written}")
    print(f"Provider requests: {report.provider_requests}")
    print(f"Duration:          {report.duration_seconds:.1f} s")
    if report.behind:
        print(f"Behind:            {len(report.behind)} (no bar for the target session yet)")
        for ticker, last in sorted(report.behind.items())[:detail_limit]:
            print(f"  {ticker:<12} newest bar {last}")
    for ticker, reason in sorted(report.failed.items()):
        print(f"Failed: {ticker}, {reason}")


def _prices_status(settings: Settings, options: argparse.Namespace) -> int:
    store = PriceStore(settings.storage.price_db)
    try:
        statuses = store.statuses()
        rows = store.row_counts()
    finally:
        store.close()
    cached = [status for status in statuses.values() if status.last_date]
    failing = [status for status in statuses.values() if status.consecutive_failures]
    print(f"Tickers cached: {len(cached)}, rows: {sum(rows.values())}")
    if cached:
        first = min(status.first_date for status in cached if status.first_date)
        last = max(status.last_date for status in cached if status.last_date)
        print(f"Date range:     {first} to {last}")

    listed = list(statuses.values())
    if options.tickers:
        wanted = unique_tickers(options.tickers.split(","))
        listed = [statuses[ticker] for ticker in wanted if ticker in statuses]
    if options.tickers or len(listed) <= settings.cli.status_detail_limit:
        for status in listed:
            print(
                f"  {status.ticker:<12} {rows.get(status.ticker, 0):>6} rows  "
                f"{status.first_date} to {status.last_date}"
            )
    print(f"Failing:        {len(failing)}")
    for status in failing:
        print(f"  {status.ticker:<12} {status.consecutive_failures}x  {status.last_error}")
    return 0


def _universe_refresh(settings: Settings, options: argparse.Namespace) -> int:
    refresh = settings.universe.refresh
    indexes = [options.index] if options.index else list(refresh.indexes)
    results = refresh_member_lists(indexes, WikipediaSource(refresh), refresh)
    for result in results:
        outcome = "refreshed" if result.problem is None else f"NOT refreshed: {result.problem}"
        print(f"{result.index:<12} {result.members:>5} members  {outcome}")
    return 1 if any(result.problem for result in results) else 0


if __name__ == "__main__":
    sys.exit(main())
