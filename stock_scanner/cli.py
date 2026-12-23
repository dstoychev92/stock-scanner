"""Command line interface: argument parsing and printing only."""

import argparse
import sys
from collections.abc import Mapping, Sequence
from datetime import date
from pathlib import Path

import pandas as pd

from stock_scanner.analysis import ScanError
from stock_scanner.api.app import create_app, openapi_document
from stock_scanner.api.server import serve
from stock_scanner.backtest.result import BacktestResult, BandMeasure, Regime, Statistic
from stock_scanner.backtest.subjects import (
    BASELINE,
    BENCHMARK,
    band_subjects,
    group_subjects,
    signal_subjects,
)
from stock_scanner.backtest.texts import (
    BACKTEST_NOTES,
    CANDIDATE_NAMES,
    measure_name,
    part_name,
    regime_name,
    study_caution,
    subject_name,
    too_few_cases_text,
    variant_verdict_text,
    verdict_text,
)
from stock_scanner.backtest.validation import CheckOutcome, RatingCheck
from stock_scanner.backtest.weight_study import (
    FITTED,
    Judgement,
    StudyError,
    Weighting,
    WeightStudy,
)
from stock_scanner.config import Settings, load_settings
from stock_scanner.eligibility import failed_filters
from stock_scanner.logging_setup import setup_logging
from stock_scanner.numeric import rounded
from stock_scanner.pipeline import (
    backtest_cached_prices,
    make_price_provider,
    preset_tickers,
    run_pipeline,
    study_weights,
    update_price_cache,
)
from stock_scanner.prices.adjust import adjusted_bars
from stock_scanner.prices.coverage import TickerCoverage, cache_coverage
from stock_scanner.prices.store import PriceStore
from stock_scanner.prices.updater import UpdateReport
from stock_scanner.rating import DEFAULT_VARIANT, VARIANTS, TimingVariant
from stock_scanner.scan import ScanResult, StockRating, rating_ranks, sort_rows
from stock_scanner.signals.definitions import SIGNALS
from stock_scanner.signals.engine import UniverseSignals, compute_universe_signals
from stock_scanner.storage.app_store import AppStore
from stock_scanner.universe import UNIVERSE_DIR, preset_members, unique_tickers
from stock_scanner.universe_refresh import MemberListSource, WikipediaSource, refresh_member_lists


def main(arguments: Sequence[str] | None = None) -> int:
    """Run one command and return the process exit code."""
    settings = load_settings()
    options = _build_parser(settings).parse_args(arguments)
    setup_logging(settings.logging)
    return options.command(settings, options)


def make_member_list_source(settings: Settings) -> MemberListSource:
    """Create the source of index member lists; tests replace this function."""
    return WikipediaSource(settings.universe.refresh)


def _build_parser(settings: Settings) -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="stock_scanner.cli")
    groups = parser.add_subparsers(
        required=True, metavar="{prices,universe,signals,scan,backtest,app,api}"
    )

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

    scan = groups.add_parser("scan", help="daily scan").add_subparsers(required=True)
    run = scan.add_parser("run", help="update prices, rate all stocks and store the result")
    run.add_argument("--preset", choices=sorted(settings.universe.presets))
    run.add_argument("--no-update", action="store_true", help="use the cached prices as they are")
    run.set_defaults(command=_scan_run)
    stored = scan.add_parser("show", help="show a stored scan")
    stored.add_argument("--top", type=int, default=settings.cli.scan_top, help="stocks to list")
    stored.add_argument(
        "--sort",
        type=TimingVariant,
        choices=list(TimingVariant),
        default=DEFAULT_VARIANT,
        help="the rating to sort by",
    )
    stored.add_argument(
        "--date", type=date.fromisoformat, help="scan date, YYYY-MM-DD; the latest scan if omitted"
    )
    stored.set_defaults(command=_scan_show)

    backtest = groups.add_parser("backtest", help="what happened after past signals")
    backtests = backtest.add_subparsers(required=True)
    again = backtests.add_parser("run", help="compute and store it from the cached prices")
    again.add_argument("--preset", choices=sorted(settings.universe.presets))
    again.set_defaults(command=_backtest_run)
    figures = backtests.add_parser("show", help="show a stored backtest")
    figures.add_argument("--kind", choices=list(_BACKTEST_TABLES), default="signals")
    figures.add_argument(
        "--horizon",
        type=int,
        choices=settings.backtest.horizons,
        default=settings.backtest.default_horizon,
        help="sessions from the day of the signal to the exit",
    )
    figures.add_argument(
        "--regime",
        type=Regime,
        choices=list(Regime),
        default=Regime.ALL,
        help="which days count, by the market conditions of the day",
    )
    figures.add_argument(
        "--date", type=date.fromisoformat, help="as-of date, YYYY-MM-DD; the latest if omitted"
    )
    figures.set_defaults(command=_backtest_show)

    weights = backtests.add_parser(
        "weights", help="test other group weights on years they were not fitted to"
    )
    weights.add_argument("--preset", choices=sorted(settings.universe.presets))
    weights.set_defaults(command=_backtest_weights)

    app = groups.add_parser("app", help="start the app and open it in the browser")
    app.add_argument("--port", type=int, default=settings.app.port)
    app.add_argument("--no-browser", action="store_true", help="only start the server")
    app.set_defaults(command=_app)

    api = groups.add_parser("api", help="web API").add_subparsers(required=True)
    schema = api.add_parser("schema", help="write the OpenAPI document for the web app's types")
    schema.add_argument("--out", type=Path, required=True, help="file to write")
    schema.set_defaults(command=_api_schema)
    return parser


def _prices_update(settings: Settings, options: argparse.Namespace) -> int:
    if options.tickers:
        tickers = unique_tickers(options.tickers.split(","))
    else:
        tickers = preset_tickers(settings, options.preset, options.limit, UNIVERSE_DIR)
    return _update(settings, tickers)


def _update(settings: Settings, tickers: Sequence[str]) -> int:
    """Download what is missing for the tickers, print the report, return the exit code."""
    report = update_price_cache(settings, make_price_provider(settings), tickers, _print_progress)
    _print_report(report, settings.cli.status_detail_limit)
    return 1 if report.unsuccessful else 0


def _print_progress(done: int, total: int) -> None:
    print(f"  {done}/{total} tickers", flush=True)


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


def _scan_run(settings: Settings, options: argparse.Namespace) -> int:
    def print_update(report: UpdateReport) -> None:
        _print_report(report, settings.cli.status_detail_limit)
        print()

    try:
        outcome = run_pipeline(
            settings,
            None if options.no_update else make_price_provider(settings),
            preset=options.preset,
            directory=UNIVERSE_DIR,
            on_progress=_print_progress,
            on_updated=print_update,
        )
    except ScanError as error:
        print(f"No scan: {error}. Run 'prices update' first.")
        return 1
    result = outcome.scan
    print(f"Stored as run {outcome.run_id}.")
    _print_scan_header(result)
    counts = result.counts
    print(f"Stocks: {counts.members}, rated: {counts.eligible}, excluded: {counts.excluded}")
    for reason, count in counts.excluded_by_reason.items():
        print(f"  {reason:<13} {count:>5}")
    _print_scan_table(result, DEFAULT_VARIANT, settings.cli.scan_top)
    print(f"\nBacktest stored as run {outcome.backtest_run_id}. See 'backtest show'.")
    # After an unsuccessful update the exit code tells a scheduler to try again.
    return 1 if outcome.update is not None and outcome.update.unsuccessful else 0


def _scan_show(settings: Settings, options: argparse.Namespace) -> int:
    store = AppStore(settings.storage.app_db)
    try:
        result = store.scan_for_date(options.date) if options.date else store.latest_scan()
    finally:
        store.close()
    if result is None:
        print(f"No stored scan{f' for {options.date}' if options.date else ''}. Run 'scan run'.")
        return 1
    _print_scan_header(result)
    _print_scan_table(result, options.sort, options.top)
    return 0


def _print_scan_header(result: ScanResult) -> None:
    market = result.market
    score = "unknown" if market.score is None else f"{rounded(market.score):.0f} of 100"
    flag = {True: "yes", False: "no", None: "unknown"}[market.mkt]
    print(f"Scan date: {result.scan_date} (preset {result.preset})")
    print(f"Market conditions: {score}. {market.text}")
    print(f"MKT flag (index above its long-term average): {flag}")
    if result.timing_only:
        print("Ratings are timing-only: no fundamentals are loaded yet.")


def _print_scan_table(result: ScanResult, sort: TimingVariant, top: int) -> None:
    names = "  ".join(f"{VARIANTS[variant].name:>14}" for variant in TimingVariant)
    print(f"\nSorted by {VARIANTS[sort].name}.", end=" ")
    print(f"In brackets: change over {result.change_sessions} sessions.")
    print(f"{'Rank':>4}  {'Ticker':<7} {'Name':<28} {'Sector':<24} {'Close':>10}  {names}  Signals")
    ranks = rating_ranks(result.rows, sort)
    for row in sort_rows(result.rows, sort)[:top]:
        ratings = "  ".join(f"{_rating_text(row.ratings[v]):>14}" for v in TimingVariant)
        print(
            f"{ranks[row.ticker]:>4}  {row.ticker:<7} {row.name[:28]:<28} {row.sector[:24]:<24} "
            f"{rounded(row.close, 2):>10,.2f}  {ratings}  {' '.join(row.signals)}"
        )


def _rating_text(rating: StockRating) -> str:
    change = "-" if rating.buy_change is None else f"{rounded(rating.buy_change, 1):+.1f}"
    return f"{rounded(rating.buy, 1):.1f} ({change})"


def _backtest_run(settings: Settings, options: argparse.Namespace) -> int:
    try:
        run_id, result = backtest_cached_prices(settings, options.preset, UNIVERSE_DIR)
    except ScanError as error:
        print(f"No backtest: {error}. Run 'prices update' first.")
        return 1
    print(f"Stored as backtest {run_id}.")
    _print_backtest_header(result, Regime.ALL)
    for horizon in result.definition.horizons:
        print(f"\nAfter {horizon} sessions")
        _print_statistics(result, result.select([BASELINE, BENCHMARK], horizon, Regime.ALL))
        for variant in TimingVariant:
            _print_validation(result, variant, horizon, Regime.ALL)
    _print_notes()
    return 0


def _backtest_show(settings: Settings, options: argparse.Namespace) -> int:
    store = AppStore(settings.storage.app_db)
    try:
        result = store.backtest_for_date(options.date) if options.date else store.latest_backtest()
    finally:
        store.close()
    if result is None:
        wanted = f" for {options.date}" if options.date else ""
        print(f"No stored backtest{wanted}. Run 'backtest run'.")
        return 1
    if options.horizon not in result.definition.horizons:
        print(f"The stored backtest has no figures for {options.horizon} sessions.")
        return 1
    _print_backtest_header(result, options.regime)
    print(f"After {options.horizon} sessions")
    _BACKTEST_TABLES[options.kind](result, options.horizon, options.regime)
    _print_notes()
    return 0


def _print_backtest_header(result: BacktestResult, regime: Regime) -> None:
    print(f"Backtest as of {result.as_of} (preset {result.preset})")
    print(f"{regime_name(regime, result.definition)}. Entry at the next session's open.")


def _print_notes() -> None:
    print()
    for note in BACKTEST_NOTES:
        print(note)


def _print_signal_statistics(result: BacktestResult, horizon: int, regime: Regime) -> None:
    subjects = [BASELINE, BENCHMARK, *signal_subjects()]
    _print_statistics(result, result.select(subjects, horizon, regime))


def _print_group_statistics(result: BacktestResult, horizon: int, regime: Regime) -> None:
    combinations = result.select(group_subjects(), horizon, regime)
    seen = [statistic for statistic in combinations if statistic.summary.cases]
    seen.sort(key=lambda statistic: -statistic.summary.cases)
    references = result.select([BASELINE, BENCHMARK], horizon, regime)
    _print_statistics(result, [*references, *seen])
    print(f"Combinations that never occurred: {len(combinations) - len(seen)}")


def _print_band_statistics(result: BacktestResult, horizon: int, regime: Regime) -> None:
    for variant in TimingVariant:
        print(f"\nTiming rating: {VARIANTS[variant].name}")
        bands = band_subjects(variant, result.definition.band_width)
        _print_statistics(result, result.select([BASELINE, BENCHMARK, *bands], horizon, regime))
        _print_validation(result, variant, horizon, regime)


_BACKTEST_TABLES = {
    "signals": _print_signal_statistics,
    "groups": _print_group_statistics,
    "ratings": _print_band_statistics,
}


def _print_validation(
    result: BacktestResult, variant: TimingVariant, horizon: int, regime: Regime
) -> None:
    print(
        f"Did higher bands of {VARIANTS[variant].name} do better? "
        "Rank correlation (+1 always, -1 the opposite)"
    )
    for measure in BandMeasure:
        value = result.band_validation(variant, horizon, regime, measure)
        print(f"  by {measure_name(measure, result.definition)}: {_correlation(value)}")


def _print_statistics(result: BacktestResult, statistics: Sequence[Statistic]) -> None:
    names = [subject_name(statistic.subject, result.definition) for statistic in statistics]
    width = max(map(len, names), default=0)
    benchmark = result.definition.benchmark
    headings = ["Mean", "vs base", f"vs {benchmark}", "Median", "Positive", f"Beat {benchmark}"]
    headings += ["Drop", benchmark]
    print(f"{'':<{width}} {'Cases':>10} {'Stocks':>7}", " ".join(f"{h:>9}" for h in headings))
    for name, statistic in zip(names, statistics, strict=True):
        summary = statistic.summary
        line = f"{name:<{width}} {summary.cases:>10,} {summary.stocks:>7,}"
        if not statistic.enough_cases:
            print(f"{line}   {too_few_cases_text(result.definition)}")
            continue
        figures = [
            _percent(summary.mean_return, sign="+"),
            _percent(result.mean_over_baseline(statistic), sign="+"),
            _percent(summary.mean_excess_return, sign="+"),
            _percent(summary.median_return, sign="+"),
            _percent(summary.positive_share),
            _percent(summary.beat_benchmark_share),
            _percent(summary.mean_drop),
            _percent(summary.benchmark_mean_return, sign="+"),
        ]
        print(line, " ".join(f"{figure:>9}" for figure in figures))


def _backtest_weights(settings: Settings, options: argparse.Namespace) -> int:
    try:
        study = study_weights(settings, options.preset, UNIVERSE_DIR)
    except ScanError as error:
        print(f"No weight study: {error}. Run 'prices update' first.")
        return 1
    except StudyError as error:
        print(f"No weight study: the history is too short, {error}.")
        return 1
    benchmark = study.definition.benchmark
    print(
        f"Weight study as of {study.as_of} (preset {study.preset}). Nothing is changed or stored."
    )
    print(f"Fitting period: {study.fitting_cases:,} cases that end before {study.split_date}")
    print(f"Test period:    {study.test_cases:,} cases from {study.split_date} on")
    print(
        f"Fitted on returns over {benchmark} after {study.horizon} sessions. "
        "Entry at the next session's open."
    )
    for variant in TimingVariant:
        print(f"\n=== Timing rating: {VARIANTS[variant].name} ===")
        _print_weights(study, variant)
        _print_study_tables(study, variant)
        _print_checks(study, variant)
        _print_years(study, variant)
        _print_walk_forward(study, variant)
    print("\n=== Verdict on the test period ===")
    for variant in TimingVariant:
        print(variant_verdict_text(variant, study))
        for verdict in study.verdicts:
            if verdict.variant == variant:
                print(f"  {verdict_text(verdict, study)}")
    print(study_caution(study))
    _print_notes()
    return 0


def _print_weights(study: WeightStudy, variant: TimingVariant) -> None:
    weightings = [entry for entry in study.weightings if entry.variant == variant]
    print("\nWeights, in percent of their sum")
    _print_part_table(
        study,
        variant,
        {CANDIDATE_NAMES[entry.candidate]: _weight_cells(entry, study) for entry in weightings},
    )
    print("\nWhere they come from, in percentage points of return (fitting period)")
    values = {
        CANDIDATE_NAMES[entry.candidate]: entry.values
        for entry in weightings
        if entry.values is not None
    }
    values["Regression, negative allowed (information only)"] = study.unconstrained[variant]
    _print_part_table(
        study,
        variant,
        {
            name: [_percent(value, sign="+") for value in figures.values()]
            for name, figures in values.items()
        },
    )


def _weight_cells(weighting: Weighting, study: WeightStudy) -> list[str]:
    if weighting.weights is None:
        return ["none"] * len(study.unconstrained[weighting.variant])
    return [f"{rounded(100 * weight, 1):.1f}" for weight in weighting.weights.values()]


def _print_part_table(
    study: WeightStudy, variant: TimingVariant, rows: Mapping[str, Sequence[str]]
) -> None:
    names = [part_name(part) for part in study.unconstrained[variant]]
    _print_table(names, rows)


def _print_table(headings: Sequence[str], rows: Mapping[str, Sequence[str]]) -> None:
    """Print rows by name, every column as wide as its widest cell."""
    first = max(map(len, rows), default=0)
    widths = [max(map(len, column)) for column in zip(headings, *rows.values(), strict=True)]
    for name, cells in {"": headings, **rows}.items():
        line = "  ".join(f"{cell:>{width}}" for cell, width in zip(cells, widths, strict=True))
        print(f"{name:<{first}}  {line}")


def _print_study_tables(study: WeightStudy, variant: TimingVariant) -> None:
    periods = {
        "fitting period": study.reference_before,
        "test period": study.judgements,
    }
    bands = band_subjects(variant, study.definition.band_width)
    for period, judgements in periods.items():
        for judgement in judgements:
            if judgement.variant == variant:
                name = CANDIDATE_NAMES[judgement.candidate]
                print(f"\n{name}, {period}, after {study.horizon} sessions, all days")
                subjects = [BASELINE, *bands]
                figures = judgement.result.select(subjects, study.horizon, Regime.ALL)
                _print_statistics(judgement.result, figures)
                print(
                    f"Return over {study.definition.benchmark}: upper half of the bands minus "
                    f"lower half {_points(judgement.spread.upper_over_lower)}, "
                    f"top band minus bottom band {_points(judgement.spread.top_over_bottom)}"
                )


def _print_checks(study: WeightStudy, variant: TimingVariant) -> None:
    measures = " / ".join(measure_name(measure, study.definition) for measure in BandMeasure)
    print(f"\nDid higher bands do better? Rank correlation by {measures}")
    print(f"* confirmed: both at or above {study.threshold:+g}")
    periods = {"fitting period": study.reference_before, "test period": study.judgements}
    rows = {
        f"{CANDIDATE_NAMES[judgement.candidate]}, {period}, {horizon} sessions": [
            _check_cell(judgement.check(horizon, regime, study.threshold)) for regime in Regime
        ]
        for period, judgements in periods.items()
        for judgement in judgements
        if judgement.variant == variant
        for horizon in study.definition.horizons
    }
    _print_table([regime_name(regime, study.definition) for regime in Regime], rows)


def _check_cell(check: RatingCheck) -> str:
    numbers = " / ".join(_correlation(entry.correlation) for entry in check.validations)
    return f"{numbers} {'*' if check.outcome == CheckOutcome.CONFIRMED else ' '}"


def _print_years(study: WeightStudy, variant: TimingVariant) -> None:
    print(
        f"\nBy calendar year, after {study.horizon} sessions, by return over "
        f"{study.definition.benchmark}: rank correlation, and top band minus bottom band"
    )
    rows, names = {}, []
    for year in study.years:
        judged = [entry for entry in year.judgements if entry.variant == variant]
        names = [CANDIDATE_NAMES[entry.candidate] for entry in judged]
        period = "fitting: in-sample for fitted weights" if year.before_split else "test"
        rows[f"{year.year} ({period})"] = [_excess_cell(entry, study) for entry in judged]
    _print_table(names, rows)


def _excess_cell(judgement: Judgement, study: WeightStudy) -> str:
    correlation = judgement.result.band_validation(
        judgement.variant, study.horizon, Regime.ALL, BandMeasure.MEAN_EXCESS_RETURN
    )
    return f"{_correlation(correlation)} {_points(judgement.spread.top_over_bottom):>9}"


def _print_walk_forward(study: WeightStudy, variant: TimingVariant) -> None:
    walk = study.walk_forward
    print("\nWalk forward: weights fitted on all cases that end before each year, in percent")
    if not walk.weightings:
        print("The history is too short for it.")
        return
    rows = {
        f"{CANDIDATE_NAMES[candidate]} for {year}": _weight_cells(weighting, study)
        for candidate in FITTED
        for year, weightings in walk.weightings.items()
        for weighting in weightings
        if (weighting.candidate, weighting.variant) == (candidate, variant)
    }
    _print_part_table(study, variant, rows)
    years = list(walk.weightings)
    print(f"Judged on {years[0]} to {years[-1]} together, after {study.horizon} sessions, all days")
    headings = [f"Correlation by {measure_name(m, study.definition)}" for m in BandMeasure]
    _print_table(
        [*headings, "Upper minus lower half", "Top minus bottom band"],
        {
            CANDIDATE_NAMES[judgement.candidate]: [
                *(
                    _correlation(entry.correlation)
                    for entry in judgement.check(
                        study.horizon, Regime.ALL, study.threshold
                    ).validations
                ),
                _points(judgement.spread.upper_over_lower),
                _points(judgement.spread.top_over_bottom),
            ]
            for judgement in walk.judgements
            if judgement.variant == variant
        },
    )


def _correlation(value: float | None) -> str:
    return "unknown" if value is None else f"{rounded(value, 2):+.2f}"


def _points(difference: float | None) -> str:
    return "unknown" if difference is None else _percent(difference, sign="+")


def _percent(fraction: float | None, sign: str = "") -> str:
    return "-" if fraction is None else f"{rounded(100 * fraction, 2):{sign}.2f}%"


def _app(settings: Settings, options: argparse.Namespace) -> int:
    app = create_app(settings, make_provider=make_price_provider)
    serve(app, settings.app.host, options.port, open_browser=not options.no_browser)
    return 0


def _api_schema(settings: Settings, options: argparse.Namespace) -> int:
    options.out.write_text(openapi_document(settings), encoding="utf-8")
    print(f"Wrote {options.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
