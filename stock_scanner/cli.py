"""Command line interface: argument parsing and printing only."""

import argparse
import sys
from collections.abc import Callable, Collection, Mapping, Sequence
from contextlib import closing
from datetime import date
from decimal import Decimal, InvalidOperation
from pathlib import Path

import pandas as pd

from stock_scanner.alerts import texts as alert_texts
from stock_scanner.alerts.after import After, AfterFigures
from stock_scanner.alerts.alert import LoggedAlert
from stock_scanner.alerts.definitions import LEVELS, TRIGGERS
from stock_scanner.alerts.evaluate import AlertReport, check_after_change, check_alerts
from stock_scanner.alerts.notify import make_notifier
from stock_scanner.alerts.view import (
    ShownAlert,
    UnknownAlertError,
    alert_log,
    alerts_by_position,
    current_alerts,
    mark_all_seen,
    mark_seen,
)
from stock_scanner.analysis import ScanError
from stock_scanner.api.app import create_app, openapi_document
from stock_scanner.api.server import serve
from stock_scanner.api_keys import ApiKeyError
from stock_scanner.backtest.result import BacktestResult, Regime, Statistic
from stock_scanner.backtest.subjects import (
    BASELINE,
    BENCHMARK,
    band_subjects,
    group_subjects,
    signal_subjects,
    warning_subjects,
)
from stock_scanner.backtest.texts import (
    BACKTEST_NOTES,
    CHECK_SCOPE_NOTE,
    CHECK_TEXTS,
    NO_WARNINGS_TEXT,
    PAST_NOTE,
    measure_name,
    regime_name,
    subject_name,
    too_few_cases_text,
)
from stock_scanner.backtest.texts import check_text as rating_check_text
from stock_scanner.backtest.validation import RatingCheck, rating_checks
from stock_scanner.chance.base_breakout import FollowingReturns
from stock_scanner.chance.check import HorizonCheck
from stock_scanner.chance.check import Judgement as ChanceJudgement
from stock_scanner.chance.features import FeatureUnit, feature_registry
from stock_scanner.chance.fit import ChanceModel
from stock_scanner.chance.horizons import TimeSpan
from stock_scanner.chance.model import ChanceError
from stock_scanner.chance.score import Contribution, StockChance, chance_reasons, chances_by_span
from stock_scanner.chance.texts import (
    BASE_BREAKOUT_TITLE,
    BASE_NAME,
    CHANCE_NAME,
    CHANCE_NOTES,
    CONTRIBUTIONS_NAME,
    EVIDENCE_NOTE,
    FITS_TITLE,
    HALVES_TEXT,
    LOGGED_CHANCES_NAME,
    LOWER_HALF_NAME,
    NO_MODEL_TEXT,
    NO_SPAN_NAME,
    SCORING_TEXT,
    SCORING_TITLE,
    SPAN_FIELD_NAME,
    SPAN_NAMES,
    UPPER_HALF_NAME,
    base_breakout_text,
    chance_text,
    check_text,
    confirmation_name,
    evidence_text,
    failed_texts,
    next_fit_text,
    no_chance_text,
    scoring_notes,
)
from stock_scanner.chance.texts import GROUP_NAMES as BREAKOUT_GROUP_NAMES
from stock_scanner.check.result import CheckResult, CheckState, StockCheck
from stock_scanner.check.run import CheckError, CheckSources, check_stock, stored_check
from stock_scanner.check.texts import (
    FIRST_DAY_NAME,
    NO_NEWS_TEXT,
    PRICE_REACTION_TITLE,
    QUOTE_NOTE,
    REACTION_NOTE,
    WHAT_HAPPENED_TITLE,
    WHAT_TO_WATCH_TITLE,
    data_time_texts,
    following_name,
    move_text,
    origin_text,
    quote_text,
    volume_name,
    volume_text,
)
from stock_scanner.company.enrich import (
    EnrichReport,
    enrich_stocks,
    stocks_to_enrich,
    stocks_to_explain,
)
from stock_scanner.company.figures import (
    FIGURES,
    PE_FIGURE,
    SCOPE_NAMES,
    SIGN_NAMES,
    FigureScope,
    FigureUnit,
)
from stock_scanner.company.overview import PresetQuality, figures_coverage, preset_quality
from stock_scanner.company.profiles import profile_coverage, refresh_profiles
from stock_scanner.company.provider import NewsItem
from stock_scanner.company.refresh import RefreshReport, refresh_figures, utc_now
from stock_scanner.company.summary import CompanyFact, FactKind, company_facts, summary_text
from stock_scanner.company.texts import NO_DESCRIPTION_TEXT, UNKNOWN_FACT_TEXT, news_gap_text
from stock_scanner.config import LearningSettings, Settings, load_settings
from stock_scanner.eligibility import failed_filters
from stock_scanner.explain.explanation import Explanation, NewsSource
from stock_scanner.explain.report import ExplainReport
from stock_scanner.explain.selection import (
    ANTHROPIC_PROVIDER,
    SAMPLE_PROVIDER,
    make_explanation_model,
)
from stock_scanner.explain.texts import (
    ADJUSTMENT_NAME,
    BASE_RATE_NAME,
    COMPANY_QUALITY_TITLE,
    EXPECTATION_TITLE,
    NO_BACKTEST_TEXT,
    OUTLOOK_TITLE,
    RISKS_TITLE,
    SAMPLE_MARKER,
    SWITCHED_OFF_TEXT,
    WHY_TITLE,
    adjustment_text,
    base_rate_text,
    explain_notice,
    no_model_key_text,
    outlook_text,
    usd,
)
from stock_scanner.history.entry import LogEntry, Track
from stock_scanner.history.fill import FillReport
from stock_scanner.history.record import LogReport
from stock_scanner.history.status import history_status
from stock_scanner.history.texts import (
    NOT_WRITTEN_TEXT,
    WAITING_TEXT,
    exclusion_text,
    group_text,
    outcome_text,
)
from stock_scanner.history.timeline import PastAssessment, stock_history
from stock_scanner.learning import texts as learning_texts
from stock_scanner.learning.decide import (
    DecisionError,
    approve,
    reject,
    remove_lesson,
    undo_weight,
)
from stock_scanner.learning.lessons import LessonProposal
from stock_scanner.learning.proposals import StoredProposal
from stock_scanner.learning.summary import CATEGORY_NAMES, LearningSummary
from stock_scanner.learning.view import LearningView, learning_view
from stock_scanner.learning.weights import WeightProposal
from stock_scanner.locks import LockHeldError
from stock_scanner.logging_setup import setup_logging
from stock_scanner.market_calendar import MarketCalendar
from stock_scanner.numeric import rounded
from stock_scanner.pipeline import (
    PHASE_NAMES,
    JobPhase,
    PipelineObserver,
    awaited_history,
    backtest_cached_prices,
    explain_scan,
    fill_history,
    fit_chance,
    make_company_provider,
    make_price_provider,
    make_profile_provider,
    preset_tickers,
    record_history,
    review_results,
    run_pipeline,
    score_chances,
    update_price_cache,
)
from stock_scanner.plans.backtest import PlanBacktest
from stock_scanner.plans.on_demand import PlanError, StockPlan, newest_plan_tests, stock_plans
from stock_scanner.plans.texts import (
    PLAN_NAMES,
    backtest_lines,
    backtest_notes,
    comparison_text,
    fits_text,
    plan_lines,
)
from stock_scanner.portfolio import texts as portfolio_texts
from stock_scanner.portfolio.export import (
    POSITIONS_FILE,
    TRANSACTIONS_FILE,
    positions_csv,
    transactions_csv,
)
from stock_scanner.portfolio.held import held_stocks
from stock_scanner.portfolio.money import PER_SHARE_DECIMALS, plain_number, rounded_decimal
from stock_scanner.portfolio.plan_status import level_sentence, plan_sentences
from stock_scanner.portfolio.positions import Movement
from stock_scanner.portfolio.record import decide_split, local_day, record_transaction
from stock_scanner.portfolio.snapshot import PurchaseSnapshot, ShownRating
from stock_scanner.portfolio.summary import Totals
from stock_scanner.portfolio.transactions import (
    TransactionError,
    TransactionForm,
    TransactionKind,
)
from stock_scanner.portfolio.view import (
    PortfolioView,
    PositionView,
    PurchaseView,
    load_adjusted_transactions,
    load_portfolio,
    load_stock,
)
from stock_scanner.prices.adjust import adjusted_bars
from stock_scanner.prices.coverage import TickerCoverage, cache_coverage
from stock_scanner.prices.store import PriceStore
from stock_scanner.prices.updater import UpdateReport
from stock_scanner.quality import CompanyQuality, FigureScore
from stock_scanner.scan import (
    NextEarnings,
    ScanResult,
    ScanRow,
    StockRating,
    Unranked,
    rating_ranks,
    sort_rows,
)
from stock_scanner.signals.definitions import SIGN_KINDS, SIGNALS, WARNINGS, SignKind
from stock_scanner.signals.engine import UniverseSignals, compute_universe_signals
from stock_scanner.storage.app_store import AppStore, no_backtest_text, no_scan_text
from stock_scanner.storage.chance_store import ChanceStore
from stock_scanner.storage.check_store import CheckStore
from stock_scanner.storage.company_store import CompanyStore
from stock_scanner.storage.download_log import FetchFailure
from stock_scanner.storage.explanation_store import ExplanationRecord, ExplanationStore
from stock_scanner.storage.history_store import HistoryStore
from stock_scanner.storage.learning_store import LearningStore
from stock_scanner.storage.model_costs import DayTotal
from stock_scanner.storage.profile_store import ProfileStore, StoredProfile
from stock_scanner.strategies import (
    BEST_STRATEGY_NAME,
    DEFAULT_ORDER,
    ORDERS,
    STRATEGIES,
    STRATEGY_RATING_TEXT,
    TIES_TEXT,
    ListOrder,
    Strategy,
    rating_name,
)
from stock_scanner.texts import (
    ALL_SIGNS_ONLY_TEXT,
    EARNINGS_FLAG,
    FAILS_FILTERS_FLAG,
    NO_RANK_TEXT,
    NO_STRATEGY_TEXT,
    OUTSIDE_LIST_FLAG,
    QUALITY_NAME,
    SIGNS_ONLY_NAME,
    held_not_rated_text,
    held_text,
)
from stock_scanner.track_record.chances import ChanceScoring
from stock_scanner.track_record.figures import ForecastFigures
from stock_scanner.track_record.outlooks import NotCounted
from stock_scanner.track_record.record import AdjustmentRecord, TrackRecord, track_record
from stock_scanner.track_record.texts import (
    ADJUSTMENT_GROUP_NAMES,
    BASE_RATE_ALONE_NAME,
    BASE_RATE_COUNTS_NAME,
    BASE_RATE_FORECAST_NAME,
    BASE_RATE_FORECAST_TEXT,
    CORRELATION_TEXT,
    FIGURE_TEXTS,
    LATE_MARK,
    MODEL_FORECAST_NAME,
    OUTLOOK_COUNTS_NAME,
    TRACK_RECORD_NOTES,
    band_name,
    counts_text,
    few_cases_text,
    horizon_name,
    late_count_text,
    late_text,
    missing_figures,
    model_name,
)
from stock_scanner.universe import (
    UNIVERSE_DIR,
    canonical_ticker,
    find_member,
    preset_members,
    unique_tickers,
)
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
        required=True,
        metavar="{prices,universe,signals,scan,backtest,chance,company,explain,check,history,track,learn,portfolio,alerts,app,api}",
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

    signals = groups.add_parser("signals", help="good and warning signs").add_subparsers(
        required=True
    )
    show = signals.add_parser("show", help="show the current signs of some tickers")
    show.add_argument("--tickers", required=True, help="tickers to show: A,B,C")
    show.set_defaults(command=_signals_show)

    scan = groups.add_parser("scan", help="daily scan").add_subparsers(required=True)
    run = scan.add_parser(
        "run",
        help="update prices, rate all stocks, store the result, update company data, "
        "write explanations, record the history",
    )
    run.add_argument("--preset", choices=sorted(settings.universe.presets))
    run.add_argument("--no-update", action="store_true", help="use the cached prices as they are")
    run.add_argument(
        "--no-company",
        action="store_true",
        help="download no company figures, profiles, dates or news",
    )
    run.add_argument("--no-explain", action="store_true", help="write no explanations")
    run.set_defaults(command=_scan_run)
    stored = scan.add_parser("show", help="show a stored scan")
    stored.add_argument("--top", type=int, default=settings.cli.scan_top, help="stocks to list")
    stored.add_argument(
        "--sort",
        type=ListOrder,
        choices=list(ListOrder),
        default=DEFAULT_ORDER,
        help="the rating to sort by: that of the best strategy, or of one strategy",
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
    figures.add_argument("--kind", choices=[*_BACKTEST_TABLES, _RATINGS], default="signals")
    figures.add_argument(
        "--horizon",
        type=int,
        choices=sorted(
            {
                *settings.backtest.horizons,
                *(h for own in settings.strategies.check_horizons.values() for h in own),
            }
        ),
        help="sessions from the day of the signal to the exit; if omitted, "
        f"{settings.backtest.default_horizon}, and for ratings those of each strategy",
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

    plan = groups.add_parser("plan", help="how to act on a stock by the rules of each strategy")
    plans = plan.add_subparsers(required=True)
    of_stocks = plans.add_parser("show", help="show the plans of some stocks as of the latest scan")
    of_stocks.add_argument("--tickers", required=True, help="comma-separated list of tickers")
    of_stocks.set_defaults(command=_plan_show)
    tested = plans.add_parser("test", help="show how the plans did on the past prices")
    tested.add_argument(
        "--strategy", type=Strategy, choices=list(Strategy), help="only the plan of this strategy"
    )
    tested.set_defaults(command=_plan_test)

    chance = groups.add_parser(
        "chance", help="the chance of gain, evidence and no rating: its model and its check"
    )
    chances = chance.add_subparsers(required=True)
    fit = chances.add_parser("fit", help="fit and check it on the cached prices and store it")
    fit.add_argument("--preset", choices=sorted(settings.universe.presets))
    fit.set_defaults(command=_chance_fit)
    checked = chances.add_parser(
        "show", help="show how good it was on later years, or the figures of some stocks"
    )
    checked.add_argument(
        "--tickers", help="the chances of these stocks in the latest scan instead: A,B,C"
    )
    checked.add_argument(
        "--horizon",
        type=int,
        choices=settings.chance.horizons,
        help="only this horizon in sessions; all of them if omitted",
    )
    checked.set_defaults(command=_chance_show)
    in_use = chances.add_parser("status", help="show the model in use and when it is due again")
    in_use.set_defaults(command=_chance_status)

    company = groups.add_parser(
        "company", help="company figures, profiles, earnings dates and news"
    )
    companies = company.add_subparsers(required=True)
    refresh_company = companies.add_parser(
        "update", help="download missing and old figures and profiles"
    )
    refresh_company.add_argument("--preset", choices=sorted(settings.universe.presets))
    refresh_company.add_argument("--limit", type=int, help="only the first N stocks of the preset")
    refresh_company.add_argument(
        "--tickers", help="exactly these tickers instead of a preset: A,B,C"
    )
    refresh_company.set_defaults(command=_company_update)
    company_status = companies.add_parser(
        "status", help="show how complete the figures and profiles are"
    )
    company_status.add_argument("--preset", choices=sorted(settings.universe.presets))
    company_status.set_defaults(command=_company_status)
    company_show = companies.add_parser(
        "show", help="show what some companies do, their quality rating and news"
    )
    company_show.add_argument("--tickers", required=True, help="tickers to show: A,B,C")
    company_show.set_defaults(command=_company_show)
    enrich = companies.add_parser("enrich", help="fetch earnings dates and news")
    enrich.add_argument(
        "--tickers", help="these tickers instead of the top stocks of the latest scan: A,B,C"
    )
    enrich.set_defaults(command=_company_enrich)

    explain = groups.add_parser("explain", help="written explanations of the top stocks")
    explains = explain.add_subparsers(required=True)
    write = explains.add_parser("run", help="write those of the latest scan that are missing")
    write.add_argument("--tickers", help="these tickers instead of the top stocks: A,B,C")
    write.set_defaults(command=_explain_run)
    read = explains.add_parser("show", help="show stored explanations of the latest scan")
    read.add_argument("--tickers", required=True, help="tickers to show: A,B,C")
    read.set_defaults(command=_explain_show)
    spent = explains.add_parser("status", help="show who writes them and what they cost")
    spent.set_defaults(command=_explain_status)

    check = groups.add_parser("check", help="news, price reaction and assessment of any stock")
    checks = check.add_subparsers(required=True)
    new = checks.add_parser("run", help="check some stocks, or show their recent checks")
    new.add_argument("--tickers", required=True, help="tickers to check: A,B,C")
    new.add_argument(
        "--refresh", action="store_true", help="download again although there is a recent check"
    )
    new.set_defaults(command=_check_run)
    newest = checks.add_parser("show", help="show the newest stored checks, without a download")
    newest.add_argument("--tickers", required=True, help="tickers to show: A,B,C")
    newest.set_defaults(command=_check_show)

    history = groups.add_parser("history", help="what was said about the top stocks and after")
    histories = history.add_subparsers(required=True)
    log = histories.add_parser("log", help="log the latest stored scan and fill in outcomes")
    log.set_defaults(command=_history_log)
    past = histories.add_parser("show", help="show the entries of some stocks, newest first")
    past.add_argument("--tickers", required=True, help="tickers to show: A,B,C")
    past.set_defaults(command=_history_show)
    state = histories.add_parser("status", help="show how much is logged and what is awaited")
    state.set_defaults(command=_history_status)

    track = groups.add_parser("track", help="how good the outlooks were")
    tracks = track.add_subparsers(required=True)
    record = tracks.add_parser("show", help="show the track record")
    record.set_defaults(command=_track_show)

    _add_portfolio_commands(
        groups.add_parser("portfolio", help="what you bought and sold; it is only recorded")
    )

    _add_learn_commands(
        groups.add_parser("learn", help="what the results say, and what you approved"), settings
    )
    _add_alert_commands(
        groups.add_parser("alerts", help="what happened to the stocks that you hold")
    )

    app = groups.add_parser("app", help="start the app and open it in the browser")
    app.add_argument("--port", type=int, default=settings.app.port)
    app.add_argument("--no-browser", action="store_true", help="only start the server")
    app.set_defaults(command=_app)

    api = groups.add_parser("api", help="web API").add_subparsers(required=True)
    schema = api.add_parser("schema", help="write the OpenAPI document for the web app's types")
    schema.add_argument("--out", type=Path, required=True, help="file to write")
    schema.set_defaults(command=_api_schema)
    return parser


def _add_portfolio_commands(portfolio: argparse.ArgumentParser) -> None:
    commands = portfolio.add_subparsers(required=True)
    everything = commands.add_parser("show", help="show all positions and the totals")
    everything.set_defaults(command=_portfolio_show)
    single = commands.add_parser("position", help="show the positions of one stock in full")
    single.add_argument("--ticker", required=True)
    single.set_defaults(command=_portfolio_position)
    for kind, summary in (
        (TransactionKind.BUY, "record a purchase that you made"),
        (TransactionKind.SELL, "record a sale that you made"),
    ):
        entry = commands.add_parser(kind, help=summary)
        entry.add_argument("--ticker", required=True)
        entry.add_argument("--date", type=date.fromisoformat, help="YYYY-MM-DD; today if omitted")
        entry.add_argument("--price", type=_decimal, required=True, help="price per share")
        size = entry.add_mutually_exclusive_group(required=True)
        size.add_argument("--shares", type=_decimal, help="number of shares")
        size.add_argument("--amount", type=_decimal, help="money for the shares, without fees")
        entry.add_argument("--fees", type=_decimal, default=Decimal(0))
        entry.add_argument("--note", default="")
        if kind is TransactionKind.BUY:
            entry.add_argument(
                "--strategy",
                type=Strategy,
                choices=list(Strategy),
                help="the strategy that you bought it for; its plan is followed",
            )
        entry.set_defaults(command=_portfolio_record, kind=kind, strategy=None)
    split = commands.add_parser("split", help="decide whether a split changed your shares")
    split.add_argument("--ticker", required=True)
    split.add_argument("--date", type=date.fromisoformat, required=True, help="YYYY-MM-DD")
    decision = split.add_mutually_exclusive_group(required=True)
    decision.add_argument("--apply", dest="applied", action="store_true", help="it did")
    decision.add_argument("--ignore", dest="applied", action="store_false", help="it did not")
    split.set_defaults(command=_portfolio_split)
    export = commands.add_parser("export", help="write everything to two CSV files")
    export.add_argument("--out", type=Path, required=True, help="folder for the files")
    export.set_defaults(command=_portfolio_export)


def _add_learn_commands(learn: argparse.ArgumentParser, settings: Settings) -> None:
    commands = learn.add_subparsers(required=True)
    review = commands.add_parser("review", help="review the results now, from the cached prices")
    review.add_argument("--preset", choices=sorted(settings.universe.presets))
    review.set_defaults(command=_learn_review)
    show = commands.add_parser("show", help="show the newest review with its proposals")
    show.set_defaults(command=_learn_show)
    status = commands.add_parser("status", help="show what is in effect and what waits for you")
    status.set_defaults(command=_learn_status)
    for name, decide, summary in (
        ("approve", approve, "approve a proposal, which puts it into effect"),
        ("reject", reject, "reject a proposal"),
        ("undo", undo_weight, "take back an approved change of a weight, by its version"),
    ):
        decision = commands.add_parser(name, help=summary)
        decision.add_argument("--id", type=int, required=True)
        decision.set_defaults(command=_learn_decide, decide=decide)
    lessons = commands.add_parser("lessons", help="show the lessons that the AI model is given")
    lessons.add_argument("--remove", type=int, metavar="N", help="remove this lesson")
    lessons.set_defaults(command=_learn_lessons)


def _add_alert_commands(alerts: argparse.ArgumentParser) -> None:
    commands = alerts.add_subparsers(required=True)
    show = commands.add_parser("show", help="show the current alerts that you have not seen")
    show.add_argument("--all", action="store_true", help="also those marked as seen")
    show.set_defaults(command=_alerts_show)
    check = commands.add_parser("check", help="check all positions against the newest scan now")
    check.set_defaults(command=_alerts_check)
    log = commands.add_parser("log", help="show all alerts and what the price did afterwards")
    log.add_argument("--tickers", help="only these stocks: A,B,C")
    log.set_defaults(command=_alerts_log)
    rules = commands.add_parser("rules", help="show what raises an alert")
    rules.set_defaults(command=_alerts_rules)
    seen = commands.add_parser("seen", help="mark alerts as seen")
    which = seen.add_mutually_exclusive_group(required=True)
    which.add_argument("--id", type=int, help="this alert")
    which.add_argument("--all", action="store_true", help="all current alerts")
    seen.set_defaults(command=_alerts_seen)


def _decimal(text: str) -> Decimal:
    try:
        return Decimal(text)
    except InvalidOperation:
        raise argparse.ArgumentTypeError(f"{text!r} is not a number") from None


def _prices_update(settings: Settings, options: argparse.Namespace) -> int:
    if options.tickers:
        tickers = unique_tickers(options.tickers.split(","))
    else:
        tickers = preset_tickers(settings, options.preset, options.limit, UNIVERSE_DIR)
        if options.limit is None:
            tickers = unique_tickers([*tickers, *held_stocks(settings).since])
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


_WARNING_SIGNS = SIGN_KINDS[SignKind.WARNING].name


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
    warnings = [sign for sign in WARNINGS.values() if signals.warnings[sign.id].at[day, ticker]]
    print(f"  {_WARNING_SIGNS}: {len(warnings)}")
    for sign in warnings:
        print(f"    {sign.id}  {sign.name}")
    print("  Values:")
    for name, value in details.drop("last_date").items():
        if pd.isna(value):
            text = "-"
        elif isinstance(value, float):
            text = f"{value:,.2f}"
        else:
            text = "yes" if value else "no"
        print(f"    {name:<19} {text:>18}")


def _scan_run(settings: Settings, options: argparse.Namespace) -> int:
    try:
        outcome = run_pipeline(
            settings,
            None if options.no_update else make_price_provider(settings),
            company=None if options.no_company else make_company_provider,
            profiles=None if options.no_company else make_profile_provider,
            explain=None if options.no_explain else make_explanation_model,
            notifier=make_notifier,
            preset=options.preset,
            directory=UNIVERSE_DIR,
            observer=_PipelinePrinter(settings),
        )
    except ScanError as error:
        print(f"No scan: {error}. Run 'prices update' first.")
        return 1
    if options.no_company:
        print(
            "Company figures, profiles, earnings dates and news were not downloaded (--no-company)."
        )
    if options.no_explain:
        print("No explanations were written (--no-explain).")
    elif outcome.explanations is not None:
        _print_explain_report(outcome.explanations)
    if outcome.logged is not None:
        _print_log_report(outcome.logged)
    if outcome.outcomes is not None:
        _print_fill_report(outcome.outcomes)
    if outcome.review is not None:
        print(learning_texts.review_stored_text(outcome.review))
        print("See 'learn show'.")
    if outcome.alerts is not None:
        _print_alert_report(outcome.alerts)
    # After an unsuccessful update the exit code tells a scheduler to try again.
    return 1 if outcome.update is not None and outcome.update.unsuccessful else 0


class _PipelinePrinter(PipelineObserver):
    """Prints what the pipeline does."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._print_progress = _print_progress

    def phase_started(self, phase: JobPhase) -> None:
        print(f"{PHASE_NAMES[phase]} ...", flush=True)
        one_by_one = (
            JobPhase.ENRICHING,
            JobPhase.REFRESHING_FIGURES,
            JobPhase.EXPLAINING,
            JobPhase.REFRESHING_PROFILES,
        )
        step = self._settings.cli.company_progress_step
        self._print_progress = _progress_every(step) if phase in one_by_one else _print_progress

    def progress(self, done: int, total: int) -> None:
        self._print_progress(done, total)

    def prices_updated(self, report: UpdateReport) -> None:
        _print_report(report, self._settings.cli.status_detail_limit)
        print()

    def scan_stored(self, run_id: int, scan: ScanResult) -> None:
        print(f"Stored as run {run_id}.")
        _print_scan_header(scan)
        counts = scan.counts
        print(f"Stocks: {counts.members}, rated: {counts.eligible}, excluded: {counts.excluded}")
        for reason, count in counts.excluded_by_reason.items():
            print(f"  {reason:<13} {count:>5}")
        held = held_stocks(self._settings).since
        _print_scan_table(scan, DEFAULT_ORDER, self._settings.cli.scan_top, held)
        print()

    def backtest_stored(self, run_id: int) -> None:
        print(f"Backtest stored as run {run_id}. See 'backtest show'.")

    def plans_tested(self, tests: Mapping[Strategy, PlanBacktest]) -> None:
        _print_plan_comparisons(tests)
        print("The test of the plans is stored with the backtest. See 'plan test'.")

    def noticed(self, notice: str) -> None:
        print(f"NOTE: {notice}")


_SCAN_COMMAND_TEXT = "The command is 'scan run'."


def _scan_show(settings: Settings, options: argparse.Namespace) -> int:
    store = AppStore(settings.storage.app_db)
    try:
        result = store.scan_for_date(options.date) if options.date else store.latest_scan()
        if result is None:
            print(f"{no_scan_text(store, options.date)} {_SCAN_COMMAND_TEXT}")
            return 1
    finally:
        store.close()
    _print_scan_header(result)
    _print_scan_table(result, options.sort, options.top, held_stocks(settings).since)
    return 0


def _print_scan_header(result: ScanResult) -> None:
    market = result.market
    score = "unknown" if market.score is None else f"{rounded(market.score):.0f} of 100"
    flag = {True: "yes", False: "no", None: "unknown"}[market.mkt]
    print(f"Scan date: {result.scan_date} (preset {result.preset})")
    print(f"Market conditions: {score}. {market.text}")
    print(f"MKT flag (index above its long-term average): {flag}")
    if result.signs_only:
        print(ALL_SIGNS_ONLY_TEXT)
    elif result.signs_only_count:
        print(
            f"{SIGNS_ONLY_NAME}, without a quality rating: {result.signs_only_count} of "
            f"{len(result.rows)} rated stocks"
        )


def _print_scan_table(
    result: ScanResult, order: ListOrder, top: int, held: Mapping[str, date]
) -> None:
    names = "  ".join(f"{STRATEGIES[strategy].name:>14}" for strategy in Strategy)
    best = f"{BEST_STRATEGY_NAME:<19}"
    names += f"  {QUALITY_NAME:<11}  {'Next earnings':<24}"
    print(f"\n{STRATEGY_RATING_TEXT}")
    print(f"Sorted by: {ORDERS[order].name}. {TIES_TEXT}")
    print(
        f"In brackets: change over {result.change_sessions} sessions, number of company figures, "
        "sessions until the report."
    )
    print(
        f"{'Rank':>4}  {'Ticker':<7} {'Name':<28} {'Sector':<24} {'Close':>10}  {best}  {names}  "
        f"Signals | {_WARNING_SIGNS}"
    )
    ranks = rating_ranks(result.rows, order)
    shown = sort_rows(result.rows, order)[:top]
    for row in shown:
        _print_scan_row(row, str(ranks[row.ticker]), held.get(row.ticker))
    if result.unranked:
        print(f"{NO_RANK_TEXT}:")
    unranked = sort_rows(result.unranked, order)
    for row in unranked:
        _print_scan_row(row, "-", held.get(row.ticker))
    for row in unranked:
        print(f"{row.ticker}: {_unranked_text(row.unranked)}")
    for row in [*shown, *unranked]:
        if row.no_quality_reason is not None:
            print(f"{row.ticker} has no quality rating: {row.no_quality_reason}")
    for stock in result.excluded:
        if stock.ticker in held:
            reasons = [exclusion_text(reason) for reason in stock.reasons]
            print(held_not_rated_text(stock.ticker, reasons))


def _print_scan_row(row: ScanRow, rank: str, held_since: date | None) -> None:
    ratings = "  ".join(f"{_rating_text(row.ratings[name]):>14}" for name in Strategy)
    mark = "" if held_since is None else f"  [{held_text(held_since)}]"
    print(
        f"{rank:>4}  {row.ticker:<7} {row.name[:28]:<28} {row.sector[:24]:<24} "
        f"{rounded(row.close, 2):>10,.2f}  {_best_text(row):<19}  {ratings}  "
        f"{_quality_text(row):<11}  {_earnings_text(row.earnings):<24}  "
        f"{_signs_text(row)}{mark}"
    )


def _unranked_text(unranked: Unranked) -> str:
    """Return why a rated stock has no rank."""
    marks = [OUTSIDE_LIST_FLAG.name] if unranked.outside_list else []
    if unranked.failed_filters:
        reasons = ", ".join(exclusion_text(reason) for reason in unranked.failed_filters)
        marks.append(f"{FAILS_FILTERS_FLAG.name}: {reasons}")
    return ". ".join(marks)


def _signs_text(row: ScanRow) -> str:
    """Return the active signals and, behind a line, the warning signs if there are any."""
    signals = " ".join(row.signals)
    return f"{signals} | {' '.join(row.warnings)}" if row.warnings else signals


def _best_text(row: ScanRow) -> str:
    if row.best_strategy is None:
        return NO_STRATEGY_TEXT
    name = STRATEGIES[Strategy(row.best_strategy)].name
    return f"{name} {rounded(row.ratings[row.best_strategy].rating, 1):.1f}"


def _rating_text(rating: StockRating) -> str:
    change = "-" if rating.rating_change is None else f"{rounded(rating.rating_change, 1):+.1f}"
    return f"{rounded(rating.rating, 1):.1f} ({change})"


def _quality_text(row: ScanRow) -> str:
    if row.quality is None or row.quality.quality.rating is None:
        return "none"
    quality = row.quality.quality
    return f"{rounded(quality.rating, 1):.1f} ({quality.available}/{quality.total})"


def _earnings_text(earnings: NextEarnings | None) -> str:
    if earnings is None:
        return "-"
    if earnings.date is None:
        return "not known"
    flag = f"{EARNINGS_FLAG} " if earnings.soon else ""
    return f"{flag}{earnings.date} ({earnings.sessions})"


def _backtest_run(settings: Settings, options: argparse.Namespace) -> int:
    try:
        run_id, result, plan_tests = backtest_cached_prices(settings, options.preset, UNIVERSE_DIR)
    except ScanError as error:
        print(f"No backtest: {error}. Run 'prices update' first.")
        return 1
    print(f"Stored as backtest {run_id}.")
    _print_backtest_header(result, Regime.ALL)
    for horizon in result.definition.horizons:
        print(f"\nAfter {horizon} sessions")
        _print_statistics(result, result.select([BASELINE, BENCHMARK], horizon, Regime.ALL))
    print()
    for check in rating_checks(result, settings.backtest.validation_threshold):
        if check.regime == Regime.ALL:
            print(rating_check_text(check, result.definition))
    print()
    _print_plan_comparisons(plan_tests)
    print("See 'plan test' for the test of the plans.")
    _print_notes()
    return 0


def _print_plan_comparisons(tests: Mapping[Strategy, PlanBacktest]) -> None:
    for strategy, test in tests.items():
        print(f"{PLAN_NAMES[strategy]}: {comparison_text(test.overall.chosen.comparison, test)}")


def _plan_show(settings: Settings, options: argparse.Namespace) -> int:
    try:
        tests, no_test = newest_plan_tests(settings).tests, None
    except PlanError as error:
        tests, no_test = {}, str(error)
    failed = False
    for ticker in unique_tickers(options.tickers.split(",")):
        print(f"=== {ticker} ===")
        try:
            plans = stock_plans(ticker, settings)
        except PlanError as error:
            print(f"{error}\n")
            failed = True
            continue
        if plans.old_prices is not None:
            print(f"NOTE: {plans.old_prices}")
        for strategy, entry in plans.plans.items():
            print(_plan_rating_text(strategy, entry))
            print("\n".join(plan_lines(entry.plan)))
            test = tests.get(strategy)
            if test is not None:
                print(f"Test: {comparison_text(test.overall.chosen.comparison, test)}")
            print()
    if no_test is not None:
        print(no_test)
    for test in tests.values():
        print(f"About the test of the {PLAN_NAMES[test.strategy]}:")
        for note in backtest_notes(test.strategy, test.min_rating):
            print(f"  {note}")
    return 1 if failed else 0


def _plan_rating_text(strategy: Strategy, entry: StockPlan) -> str:
    name = STRATEGIES[strategy].name
    if entry.rating is None:
        return f"{name}: {fits_text(entry.fits)}"
    return f"{name}: rating {rounded(entry.rating):.0f}, {fits_text(entry.fits)}"


def _plan_test(settings: Settings, options: argparse.Namespace) -> int:
    try:
        stored = newest_plan_tests(settings)
    except PlanError as error:
        print(error)
        return 1
    for strategy, test in stored.tests.items():
        if options.strategy in (None, strategy):
            print("\n".join(backtest_lines(test)))
            print()
    return 0


def _backtest_show(settings: Settings, options: argparse.Namespace) -> int:
    store = AppStore(settings.storage.app_db)
    try:
        result = store.backtest_for_date(options.date) if options.date else store.latest_backtest()
        if result is None:
            print(f"{no_backtest_text(store, options.date)} The command is 'backtest run'.")
            return 1
    finally:
        store.close()
    if options.kind == _RATINGS:
        return _print_rating_checks(result, options.horizon, options.regime, settings)
    horizon = options.horizon or settings.backtest.default_horizon
    if horizon not in result.definition.horizons:
        print(f"The stored backtest has no figures for {horizon} sessions.")
        return 1
    _print_backtest_header(result, options.regime)
    print(f"After {horizon} sessions")
    _BACKTEST_TABLES[options.kind](result, horizon, options.regime)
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
    print(f"\n{_WARNING_SIGNS}")
    warnings = result.select(warning_subjects(), horizon, regime)
    if warnings:
        _print_statistics(result, warnings)
    else:
        print(NO_WARNINGS_TEXT)


def _print_group_statistics(result: BacktestResult, horizon: int, regime: Regime) -> None:
    combinations = result.select(group_subjects(), horizon, regime)
    seen = [statistic for statistic in combinations if statistic.summary.cases]
    seen.sort(key=lambda statistic: -statistic.summary.cases)
    references = result.select([BASELINE, BENCHMARK], horizon, regime)
    _print_statistics(result, [*references, *seen])
    print(f"Combinations that never occurred: {len(combinations) - len(seen)}")


_RATINGS = "ratings"
_BACKTEST_TABLES = {
    "signals": _print_signal_statistics,
    "groups": _print_group_statistics,
}


def _print_rating_checks(
    result: BacktestResult, horizon: int | None, regime: Regime, settings: Settings
) -> int:
    """Print the bands of every strategy at the horizons at which it is checked, or at one."""
    checks = [
        check
        for check in rating_checks(result, settings.backtest.validation_threshold)
        if check.regime == regime and horizon in (None, check.horizon)
    ]
    if not checks:
        print(f"The stored backtest checks no rating at {horizon} sessions.")
        return 1
    _print_backtest_header(result, regime)
    print(CHECK_SCOPE_NOTE)
    for check in checks:
        _print_rating_check(result, check)
    _print_notes()
    return 0


def _print_rating_check(result: BacktestResult, check: RatingCheck) -> None:
    definition = result.definition
    name = STRATEGIES[check.strategy].name
    print(f"\n=== {name}, after {check.horizon} sessions: {CHECK_TEXTS[check.outcome]} ===")
    print(rating_check_text(check, definition))
    print("Rank correlation of the bands (+1: higher always did better, -1: always worse)")
    for validation in check.validations:
        measure = measure_name(validation.measure, definition)
        print(f"  by {measure}: {_correlation(validation.correlation)}")
    subjects = [BASELINE, BENCHMARK, *band_subjects(check.strategy, definition.band_width)]
    _print_statistics(result, result.select(subjects, check.horizon, check.regime))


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


def _print_table(headings: Sequence[str], rows: Mapping[str, Sequence[str]]) -> None:
    """Print rows by name, every column as wide as its widest cell."""
    first = max(map(len, rows), default=0)
    widths = [max(map(len, column)) for column in zip(headings, *rows.values(), strict=True)]
    for name, cells in {"": headings, **rows}.items():
        line = "  ".join(f"{cell:>{width}}" for cell, width in zip(cells, widths, strict=True))
        print(f"{name:<{first}}  {line}")


def _correlation(value: float | None) -> str:
    return "unknown" if value is None else f"{rounded(value, 2):+.2f}"


def _points(difference: float | None) -> str:
    return "unknown" if difference is None else _percent(difference, sign="+")


def _percent(fraction: float | None, sign: str = "") -> str:
    return "-" if fraction is None else f"{rounded(100 * fraction, 2):{sign}.2f}%"


def _chance_fit(settings: Settings, options: argparse.Namespace) -> int:
    try:
        model = fit_chance(settings, options.preset, UNIVERSE_DIR)
    except ScanError as error:
        print(f"No model: {error}. Run 'prices update' first.")
        return 1
    except ChanceError as error:
        print(f"No model: {error}.")
        return 1
    print(f"Stored as model {model.id}.")
    _print_chance_model(model, settings)
    for check in model.checks:
        print(check_text(check, settings.chance))
    print(evidence_text(model))
    print("Run 'chance show' for the whole check.")
    return 0


def _newest_model(settings: Settings) -> ChanceModel | None:
    with closing(ChanceStore(settings.storage.app_db)) as store:
        model = store.newest()
    if model is None:
        print(f"{NO_MODEL_TEXT} Run 'chance fit'.")
    return model


def _print_chance_model(model: ChanceModel, settings: Settings) -> None:
    print(f"Fitted on {model.fitted_at:%Y-%m-%d %H:%M} UTC for preset {model.preset}.")
    print(f"Prices from {model.first_date} to {model.as_of}.")


def _chance_status(settings: Settings, options: argparse.Namespace) -> int:
    model = _newest_model(settings)
    if model is None:
        return 1
    _print_chance_model(model, settings)
    moment = utc_now()
    print(f"Age: {(moment - model.fitted_at).days} days. {next_fit_text(model, settings, moment)}")
    print(evidence_text(model))
    rows = {
        f"{SPAN_NAMES[span]} ({check.horizon} sessions)": [
            f"{rounded(100 * model.scorecard(check.horizon).base, 1):.1f}%",
            f"{model.scorecard(check.horizon).cases:,}",
            confirmation_name(confirmed=check.confirmed),
        ]
        for span, check in zip(TimeSpan, model.checks, strict=True)
    }
    _print_table([BASE_NAME, "Cases fitted to", "Check"], rows)
    return 0


def _chance_show(settings: Settings, options: argparse.Namespace) -> int:
    if options.tickers is not None:
        return _chance_of_stocks(settings, options)
    model = _newest_model(settings)
    if model is None:
        return 1
    _print_chance_model(model, settings)
    print(next_fit_text(model, settings, utc_now()))
    print(evidence_text(model))
    for span, check in zip(TimeSpan, model.checks, strict=True):
        if options.horizon in (None, check.horizon):
            print(f"\n=== {SPAN_NAMES[span]}: {check.horizon} sessions ===")
            _print_chance_check(check, settings)
    _print_fits(settings, model.preset, options.horizon)
    _print_chance_scoring(score_chances(settings), options.horizon, settings)
    _print_base_breakouts(model, options.horizon, settings)
    print()
    for note in [*CHANCE_NOTES, PAST_NOTE]:
        print(f"NOTE: {note}")
    return 0


def _chance_of_stocks(settings: Settings, options: argparse.Namespace) -> int:
    path = settings.storage.app_db
    with closing(AppStore(path)) as scans, closing(ChanceStore(path)) as models:
        run = scans.find_run()
        if run is None:
            print(f"{no_scan_text(scans)} {_SCAN_COMMAND_TEXT}")
            return 1
        print(f"Scan date: {run.scan_date} (preset {run.preset})")
        for ticker in unique_tickers(options.tickers.split(",")):
            chance = scans.stock_chance(run.id, ticker)
            print(f"\n=== {ticker} ===")
            if chance is None:
                if scans.is_rated(run.id, ticker):
                    passes = scans.passes_filters(run.id, ticker)
                    newest = models.newest(run.preset)
                    print(no_chance_text(newest, run.preset, settings, passes_filters=passes))
                else:
                    print("Not rated in the latest scan.")
                continue
            _print_stock_chance(models.model(chance.model_id), chance, options.horizon, settings)
    return 0


def _print_stock_chance(
    model: ChanceModel, chance: StockChance, horizon: int | None, settings: Settings
) -> None:
    print(evidence_text(model))
    _print_chance_model(model, settings)
    span = NO_SPAN_NAME if chance.span is None else SPAN_NAMES[chance.span]
    print(f"{SPAN_FIELD_NAME} as the model sees it: {span.lower()}")
    registry = feature_registry(settings)
    reasons = {entry.horizon: entry for entry in chance_reasons(model, chance)}
    for name, entry in chances_by_span(chance).items():
        if horizon not in (None, entry.horizon):
            continue
        print(
            f"\n{SPAN_NAMES[name]}, {entry.horizon} sessions: {entry.chance:.1f}%, "
            f"{BASE_NAME.lower()} {entry.base:.1f}% ({entry.edge:+.1f}), "
            f"{confirmation_name(confirmed=entry.confirmed).lower()}"
        )
        print(chance_text(name, entry, model.check(entry.horizon)))
        shown = reasons[entry.horizon].contributions[: settings.cli.chance_reasons]
        print(f"{CONTRIBUTIONS_NAME}, the {len(shown)} largest, in points:")
        for reason in shown:
            feature = registry.get(reason.feature)
            label = reason.feature if feature is None else feature.name
            unit = FeatureUnit.NUMBER if feature is None else feature.unit
            print(f"  {rounded(reason.points, 2):+.2f}  {label}: {_feature_value(reason, unit)}")


def _feature_value(reason: Contribution, unit: FeatureUnit) -> str:
    if reason.value is None:
        return "unknown"
    match unit:
        case FeatureUnit.PERCENT:
            return _percent(reason.value, sign="+")
        case FeatureUnit.FLAG:
            return "yes" if reason.value else "no"
        case FeatureUnit.SESSIONS:
            return f"{reason.value:.0f}"
        case _:
            return f"{rounded(reason.value, 2):.2f}"


def _print_fits(settings: Settings, preset: str, horizon: int | None) -> None:
    """Print how the check came out at every stored fit, the newest first."""
    with closing(ChanceStore(settings.storage.app_db)) as store:
        models = store.models(preset)
    print(f"\n=== {FITS_TITLE} ===")
    rows = {}
    for model in models:
        for check in model.checks:
            if horizon not in (None, check.horizon):
                continue
            pooled = check.pooled
            rows[f"Model {model.id}, {check.horizon} sessions"] = [
                f"{model.fitted_at:%Y-%m-%d}",
                f"{model.as_of}",
                confirmation_name(confirmed=check.confirmed),
                "-" if pooled is None else _percent(pooled.skill, sign="+"),
                "-" if pooled is None else _area(pooled.within_day_auc),
            ]
    _print_table(["Fitted on", "Prices to", "Check", "Skill", "AUC in a day"], rows)


def _print_chance_scoring(scoring: ChanceScoring, horizon: int | None, settings: Settings) -> None:
    print(f"\n=== {SCORING_TITLE} ===")
    print(SCORING_TEXT)
    missing = missing_figures(scoring.counts, LOGGED_CHANCES_NAME, settings.backtest.horizons)
    if missing is not None:
        due = "" if missing.due is None else f" {missing.due_text} {missing.due}."
        print(f"{missing.text}{due}")
    scores = [entry for entry in scoring.horizons if horizon in (None, entry.horizon)]
    for score in scores:
        print(f"{horizon_name(score.horizon)}: {counts_text(score.counts)}")
    if known := [entry for entry in scores if entry.counts.scored]:
        print(HALVES_TEXT)
        headings = ["Cases", "Gains", "Mean stated", "Brier", "Brier normal"]
        _print_table(
            [*headings, UPPER_HALF_NAME, LOWER_HALF_NAME, ""],
            {
                horizon_name(entry.horizon): [
                    str(entry.chances.cases),
                    _percent(entry.chances.true_share),
                    _percent(entry.chances.mean_probability),
                    _brier(entry.chances.brier_score),
                    _brier(entry.normal.brier_score),
                    *(
                        _percent(half.gain_share) + ("" if half.enough_cases else "?")
                        for half in (entry.upper, entry.lower)
                    ),
                    _few(entry.chances.enough_cases, scoring.min_cases),
                ]
                for entry in known
            },
        )
        print("Stated chance against what happened")
        _print_table(
            ["Cases", "Closed higher", ""],
            {
                f"{horizon_name(entry.horizon)}, {band_name(band)}": [
                    str(band.cases),
                    _percent(band.true_share),
                    _few(band.enough_cases, scoring.min_cases),
                ]
                for entry in known
                for band in entry.chances.bands
            },
        )
    for note in scoring_notes(scoring):
        print(f"NOTE: {note}")


def _brier(score: float | None) -> str:
    return "-" if score is None else f"{rounded(score, 5):.5f}"


def _area(area: float | None) -> str:
    return "-" if area is None else f"{rounded(area, 3):.3f}"


def _print_chance_check(check: HorizonCheck, settings: Settings) -> None:
    print(check_text(check, settings.chance))
    for text in failed_texts(check, settings.chance):
        print(f"  Missing: {text}.")
    if check.pooled is None:
        return
    tail = f"{rounded(100 * settings.chance.check.tail_share):.0f}%"
    headings = ["Cases", "Days", "Gains", "Reference", "Brier", "Brier ref.", "Skill", "AUC"]
    headings += ["AUC in a day", f"Top {tail}", f"Low {tail}", "Chances 5/50/95"]
    rows = {
        str(entry.year): _judgement_cells(entry.judgement, _percent(entry.reference))
        for entry in check.years
    }
    _print_table(headings, {**rows, "All": _judgement_cells(check.pooled, "-")})
    print("\nStated chance against what happened, all test years")
    bands = {
        f"{band.lower} to under {band.upper}%": [
            f"{band.cases:,}",
            _percent(band.mean_chance),
            _percent(band.gain_share),
        ]
        for band in check.bands
    }
    _print_table(["Cases", "Mean stated", "Closed higher"], bands)


def _judgement_cells(judgement: ChanceJudgement, reference: str) -> list[str]:
    return [
        f"{judgement.cases:,}",
        f"{judgement.sessions:,}",
        _percent(judgement.gain_share),
        reference,
        _brier(judgement.brier),
        _brier(judgement.reference_brier),
        _percent(judgement.skill, sign="+"),
        _area(judgement.auc),
        _area(judgement.within_day_auc),
        _percent(judgement.top_share),
        _percent(judgement.bottom_share),
        " / ".join(f"{rounded(100 * chance, 1):.1f}" for chance in judgement.spread),
    ]


def _print_base_breakouts(model: ChanceModel, horizon: int | None, settings: Settings) -> None:
    print(f"\n=== {BASE_BREAKOUT_TITLE} ===")
    print(base_breakout_text(settings))
    fewest = settings.backtest.min_cases
    print(f"A ? marks figures of fewer than {fewest} cases. Returns are from close to close.")
    headings = ["Cases", "Stocks", "Days", "Gains", "Mean return", "Median return"]
    for entry in model.base_breakouts:
        if horizon not in (None, entry.horizon):
            continue
        print(f"\n{BREAKOUT_GROUP_NAMES[entry.group]}, after {entry.horizon} sessions")
        rows = {str(year): _following_cells(returns) for year, returns in entry.years.items()}
        _print_table(headings, {**rows, "All": _following_cells(entry.total)})


def _following_cells(returns: FollowingReturns) -> list[str]:
    mark = "" if returns.enough_cases else "?"

    def cell(fraction: float | None, sign: str = "") -> str:
        return "-" if fraction is None else f"{_percent(fraction, sign)}{mark}"

    def as_fraction(percent: float | None) -> float | None:
        return None if percent is None else percent / 100

    return [
        f"{returns.cases:,}",
        f"{returns.stocks:,}",
        f"{returns.sessions:,}",
        cell(returns.gain_share),
        cell(as_fraction(returns.mean_return), "+"),
        cell(as_fraction(returns.median_return), "+"),
    ]


def _company_update(settings: Settings, options: argparse.Namespace) -> int:
    if options.tickers:
        tickers = unique_tickers(options.tickers.split(","))
    else:
        members = preset_members(settings.universe, options.preset, UNIVERSE_DIR)["ticker"]
        own = held_stocks(settings).since if options.limit is None else ()
        tickers = unique_tickers([*members[: options.limit], *own])
    figures = _update_figures(settings, tickers)
    # They need no key, so they are downloaded in any case.
    print("Company profiles")
    with closing(ProfileStore(settings.storage.app_db)) as store:
        profiles = refresh_profiles(
            tickers,
            make_profile_provider(settings),
            store,
            settings.company,
            on_progress=_progress_every(settings.cli.company_progress_step),
        )
    _print_refresh_report(profiles)
    return 1 if figures is None or figures.unsuccessful or profiles.unsuccessful else 0


def _update_figures(settings: Settings, tickers: Sequence[str]) -> RefreshReport | None:
    """Download and report the figures; None without a key."""
    print("Company figures")
    try:
        provider = make_company_provider(settings)
    except ApiKeyError as error:
        print(f"Not downloaded. {error}")
        return None
    with closing(CompanyStore(settings.storage.app_db)) as store:
        report = refresh_figures(
            tickers,
            provider,
            store,
            settings.company,
            on_progress=_progress_every(settings.cli.company_progress_step),
        )
    _print_refresh_report(report)
    return report


def _progress_every(step: int) -> Callable[[int, int], None]:
    """Return a progress printer that prints a line after every `step` tickers and at the end."""

    def show(done: int, total: int) -> None:
        if done % step == 0 or done == total:
            _print_progress(done, total)

    return show


def _print_refresh_report(report: RefreshReport) -> None:
    if report.abort_reason is not None:
        print(f"ABORTED: {report.abort_reason}")
    print(f"Tickers requested: {report.requested}")
    print(f"  up to date:      {report.up_to_date}")
    print(f"  fetched:         {report.fetched}")
    print(f"  failed:          {len(report.failed)}")
    print(f"  not attempted:   {len(report.not_attempted)}")
    print(f"Duration:          {report.duration_seconds:.1f} s")
    for ticker, reason in sorted(report.failed.items()):
        print(f"Failed: {ticker}, {reason}")


def _company_status(settings: Settings, options: argparse.Namespace) -> int:
    members = preset_members(settings.universe, options.preset, UNIVERSE_DIR)["ticker"]
    with closing(CompanyStore(settings.storage.app_db)) as store:
        coverage = figures_coverage(store, members, settings, utc_now())
    print(f"Stocks of preset {options.preset or settings.universe.preset}: {coverage.members}")
    print(f"  with figures:    {coverage.with_figures}")
    print(
        f"  recent enough:   {coverage.usable} (at most {settings.company.max_age_days} days old)"
    )
    print(f"  due for update:  {coverage.due}")
    if coverage.oldest and coverage.newest:
        print(f"Downloaded:        {coverage.oldest:%Y-%m-%d} to {coverage.newest:%Y-%m-%d}")
    print("Stocks with a value, among those recent enough:")
    width = max(len(definition.name) for definition in FIGURES.values())
    for figure, count in coverage.values.items():
        share = _percent(count / coverage.usable) if coverage.usable else "-"
        print(f"  {FIGURES[figure].name:<{width}} {count:>5}  {share:>7}")
    print(f"Last download failed: {len(coverage.failures)}")
    for reason, count in coverage.failure_reasons.items():
        print(f"  {count:>5}  {reason}")
    _print_failures(coverage.failures, settings)
    with closing(ProfileStore(settings.storage.app_db)) as store:
        profiles = profile_coverage(store, members, settings, utc_now())
    print("Company profiles:")
    print(f"  with a profile:  {profiles.with_profile}")
    print(f"  description:     {profiles.with_description}")
    print(
        f"  due for update:  {profiles.due} (missing or at least "
        f"{settings.company.profile.max_age_days} days old)"
    )
    if profiles.oldest and profiles.newest:
        print(f"  downloaded:      {profiles.oldest:%Y-%m-%d} to {profiles.newest:%Y-%m-%d}")
    print(f"  last one failed: {len(profiles.failures)}")
    _print_failures(profiles.failures, settings)
    return 0


def _print_failures(failures: Sequence[FetchFailure], settings: Settings) -> None:
    for failure in failures[: settings.cli.status_detail_limit]:
        print(
            f"  {failure.ticker:<12} failed {failure.consecutive_failures} times, "
            f"last on {failure.failed_at:%Y-%m-%d}: {failure.reason}"
        )


def _company_show(settings: Settings, options: argparse.Namespace) -> int:
    wanted = unique_tickers(options.tickers.split(","))
    members = preset_members(settings.universe, directory=UNIVERSE_DIR).set_index("ticker")
    moment = utc_now()
    shown = 0
    with (
        closing(CompanyStore(settings.storage.app_db)) as store,
        closing(ProfileStore(settings.storage.app_db)) as profiles,
    ):
        quality = preset_quality(store, members["sector"].to_dict(), settings, moment)
        for ticker in wanted:
            stored = profiles.newest(ticker)
            shown += stored is not None
            if ticker not in members.index:
                print(f"{ticker}: not in the preset, in which figures are ranked")
                listed = find_member(settings.universe, ticker, UNIVERSE_DIR)
                _print_profile(stored, None if listed is None else listed["sector"], settings)
                continue
            member = members.loc[ticker]
            print(f"{ticker}: {member['name']} ({member['sector']})")
            _print_profile(stored, member["sector"], settings)
            if ticker in quality.snapshots:
                shown += 1
                _print_quality(ticker, quality, member["sector"])
            else:
                print(f"  {quality.reasons[ticker]} Run 'company update'.")
            earnings = store.next_earnings(ticker, moment.date())
            print(f"  Next earnings: {earnings.date if earnings else 'not known'}")
            _print_news(store.news(ticker, settings.cli.company_news))
    return 0 if shown else 1


def _print_profile(
    stored: StoredProfile | None, listed_sector: str | None, settings: Settings
) -> None:
    if stored is None:
        print("  No company profile is stored. Run 'company update'.")
        return
    rules = settings.company.profile
    profile = stored.profile
    print(f"  {summary_text(profile.description, rules) or NO_DESCRIPTION_TEXT}")
    for fact in company_facts(profile, rules, listed_sector):
        print(f"    {fact.name:<21} {_fact_text(fact)}")
    print(f"    {'Website':<21} {profile.link or UNKNOWN_FACT_TEXT}")
    print(f"  Profile of {profile.name or 'an unnamed company'}, {stored.fetched_at:%Y-%m-%d}")


def _fact_text(fact: CompanyFact) -> str:
    parts = [] if fact.text is None else [fact.text]
    if fact.number is not None:
        number = f"{rounded(fact.number):,.0f}"
        parts.append(f"{number} USD" if fact.kind == FactKind.USD else number)
    return ", ".join(parts) or UNKNOWN_FACT_TEXT


def _print_quality(ticker: str, quality: PresetQuality, sector: str) -> None:
    rating = quality.ratings[ticker]
    snapshot = quality.snapshots[ticker]
    score = "none" if rating.rating is None else f"{rounded(rating.rating, 1):.1f} of 100"
    print(f"  Quality rating: {score}, {rating.available} of {rating.total} figures available")
    if ticker in quality.reasons:
        print(f"  Its ratings are signs only. {quality.reasons[ticker]}")
    print(
        f"  Downloaded {snapshot.fetched_at:%Y-%m-%d}, latest quarter "
        f"{snapshot.periods.quarter or 'unknown'}, latest fiscal year "
        f"{snapshot.periods.fiscal_year or 'unknown'}"
    )
    width = max(len(definition.name) for definition in FIGURES.values())
    print(f"    {'':<{width}} {'Value':>10} {'Score':>6}  Ranked among")
    for figure, entry in rating.figures.items():
        definition = FIGURES[figure]
        points = "-" if entry.score is None else f"{rounded(entry.score, 1):.1f}"
        print(
            f"    {definition.name:<{width}} {_figure_text(entry, definition.unit):>10} "
            f"{points:>6}  {_group_text(entry, sector)}"
        )
    _print_sector_pe(rating, sector)


def _figure_text(entry: FigureScore, unit: FigureUnit) -> str:
    value = entry.value
    if entry.loss:
        return "loss"
    if value is None:
        return "-"
    if unit == FigureUnit.SIGN:
        return SIGN_NAMES[value]
    if unit == FigureUnit.MULTIPLE:
        return f"{rounded(value, 2):,.2f}"
    return _percent(value if unit == FigureUnit.SHARE else value / 100)


def _group_text(entry: FigureScore, sector: str) -> str:
    if entry.scope is None:
        return ""
    name = SCOPE_NAMES[entry.scope]
    group = f"{name} {sector}" if entry.scope == FigureScope.SECTOR else name
    return f"{group}, {entry.group_size} stocks"


def _print_sector_pe(rating: CompanyQuality, sector: str) -> None:
    if rating.sector_pe is None:
        print("  Price to earnings of the sector: too few values for a median")
        return
    ratio = rating.pe_to_sector
    print(
        f"  Median price to earnings of {sector}: {rounded(rating.sector_pe, 2):.2f}, this stock "
        + (
            ("makes a loss" if rating.figures[PE_FIGURE].loss else "has none")
            if ratio is None
            else f"at {rounded(ratio, 2):.2f} times that"
        )
    )


def _print_news(items: Sequence[NewsItem]) -> None:
    print("  News:" if items else "  News: none stored")
    for item in items:
        print(f"    {item.published_at:%Y-%m-%d}  {item.headline} ({item.source})")
        print(f"                {item.url}")


def _company_enrich(settings: Settings, options: argparse.Namespace) -> int:
    if options.tickers:
        tickers = unique_tickers(options.tickers.split(","))
    else:
        with closing(AppStore(settings.storage.app_db)) as scans:
            scan = scans.latest_scan()
            if scan is None:
                print(f"{no_scan_text(scans)} {_SCAN_COMMAND_TEXT} Or give --tickers.")
                return 1
        held = held_stocks(settings).since
        tickers = stocks_to_enrich(scan, settings.company.enrich.top, held)
        _print_selection(scan, held, settings)
    try:
        provider = make_company_provider(settings)
    except ApiKeyError as error:
        print(error)
        return 1
    with closing(CompanyStore(settings.storage.app_db)) as store:
        report = enrich_stocks(
            tickers,
            provider,
            store,
            settings.company,
            on_progress=_progress_every(settings.cli.company_progress_step),
        )
    _print_enrich_report(report, settings)
    return 1 if report.unsuccessful else 0


def _print_selection(scan: ScanResult, held: Collection[str], settings: Settings) -> None:
    also = f", and the stocks you hold: {' '.join(held)}" if held else ""
    print(f"Top {settings.company.enrich.top} of each strategy on {scan.scan_date}{also}")


def _print_enrich_report(report: EnrichReport, settings: Settings) -> None:
    if report.abort_reason is not None:
        print(f"ABORTED: {report.abort_reason}")
    days = settings.company.enrich.calendar_days
    if report.calendar_error is None:
        print(f"Market calendar, next {days} days: {report.calendar_entries} entries")
    else:
        print(f"Market calendar, next {days} days: FAILED, {report.calendar_error}")
    print(f"Stocks with earnings dates and news: {report.completed} of {len(report.tickers)}")
    print(f"News items added: {report.new_items}")
    for ticker, reason in sorted(report.failed.items()):
        print(f"Failed: {ticker}, {reason}")
    for ticker, gap in sorted(report.news_gaps.items()):
        print(f"{ticker}: {news_gap_text(gap)}")


def _explain_run(settings: Settings, options: argparse.Namespace) -> int:
    try:
        model = make_explanation_model(settings)
    except ApiKeyError as error:
        print(no_model_key_text(str(error)))
        return 1
    if model is None:
        print(SWITCHED_OFF_TEXT)
        return 0
    with closing(AppStore(settings.storage.app_db)) as store:
        scan = store.latest_scan()
        # That of the scan's own date, if there is one: later days are not its past.
        backtest = scan and (store.backtest_for_date(scan.scan_date) or store.latest_backtest())
        if scan is None:
            print(f"{no_scan_text(store)} {_SCAN_COMMAND_TEXT}")
            return 1
    if backtest is None:
        print(NO_BACKTEST_TEXT)
        return 1
    held = held_stocks(settings).since
    if options.tickers:
        tickers = unique_tickers(options.tickers.split(","))
    else:
        tickers = stocks_to_explain(scan, settings.company.enrich.top, held)
        _print_selection(scan, held, settings)
    report = explain_scan(
        settings,
        tickers,
        scan,
        backtest,
        model,
        held=held,
        on_progress=_progress_every(settings.cli.company_progress_step),
    )
    _print_explain_report(report)
    notice = explain_notice(report)
    if notice is not None:
        print(f"NOTE: {notice}")
    return 0 if report.stop_reason is None and not report.failed else 1


def _print_explain_report(report: ExplainReport) -> None:
    print(f"Explanations: {len(report.tickers)} stocks")
    print(f"  written:         {len(report.written)}")
    print(f"  stored already:  {len(report.reused)}")
    print(f"  failed:          {len(report.failed)}")
    print(f"  not attempted:   {len(report.not_attempted)}")
    usage = report.usage
    print(
        f"Cost of this run:  {usd(report.cost_usd)}, {usage.input_tokens:,} tokens in, "
        f"{usage.output_tokens:,} out"
    )
    for ticker, reason in report.failed.items():
        print(f"Failed: {ticker}, {reason}")


def _explain_show(settings: Settings, options: argparse.Namespace) -> int:
    with closing(AppStore(settings.storage.app_db)) as scans:
        scan = scans.latest_scan()
        if scan is None:
            print(f"{no_scan_text(scans)} {_SCAN_COMMAND_TEXT}")
            return 1
    shown = 0
    with closing(ExplanationStore(settings.storage.app_db)) as store:
        for ticker in unique_tickers(options.tickers.split(",")):
            newest = store.newest_record(ticker, scan.scan_date)
            if newest is not None and newest.failure is not None:
                print(
                    f"{ticker}: the last try on {newest.created_at:%Y-%m-%d %H:%M} UTC failed, "
                    f"{newest.failure}"
                )
            record = store.newest_explanation(ticker, scan.scan_date)
            if record is None or record.explanation is None:
                print(f"{ticker}: no explanation is stored for the scan of {scan.scan_date}")
                continue
            shown += 1
            _print_explanation(record, record.explanation)
    return 0 if shown else 1


def _print_explanation(record: ExplanationRecord, explanation: Explanation) -> None:
    key = record.key
    print(f"{key.ticker}: explanation for the scan of {key.scan_date}")
    if key.provider == SAMPLE_PROVIDER:
        print(f"*** SAMPLE. {SAMPLE_MARKER} ***")
    print(
        f"Written by {record.answered_by} (provider {key.provider}) on "
        f"{record.created_at:%Y-%m-%d %H:%M} UTC"
    )
    _print_explanation_texts(explanation)


def _print_explanation_texts(explanation: Explanation) -> None:
    for name, rating in explanation.ratings.items():
        print(f"{rating_name(name)}: {adjustment_text(rating, explanation)}")
    adjustment = explanation.news_adjustment
    if adjustment.source is not None:
        _print_source(adjustment.source)
    _print_section(WHY_TITLE, explanation.why_now)
    _print_section(COMPANY_QUALITY_TITLE, explanation.company_quality)
    _print_section(EXPECTATION_TITLE, explanation.what_to_expect)
    outlook = explanation.outlook
    _print_section(OUTLOOK_TITLE, outlook_text(outlook))
    print(f"  {BASE_RATE_NAME}: {base_rate_text(outlook)}")
    print(f"  {outlook.difference_from_base_rate}")
    _print_section(RISKS_TITLE, *(f"- {risk}" for risk in explanation.risks))
    level = explanation.invalidation
    _print_section("Invalidation", level.text)
    if level.price is not None:
        print(f"  Level: {rounded(level.price, 2):,.2f} ({level.name})")
    _print_section("News", explanation.news.summary)
    for claim in explanation.news.claims:
        print(f"  - {claim.text}")
        for source in claim.sources:
            _print_source(source)


def _print_section(title: str, *lines: str) -> None:
    print(f"\n{title}")
    for line in lines:
        print(f"  {line}")


def _print_source(source: NewsSource) -> None:
    print(f"      {source.date}  {source.headline} ({source.source})")
    print(f"      {source.link or 'no link'}")


def _explain_status(settings: Settings, options: argparse.Namespace) -> int:
    explain = settings.explain
    chosen = explain.models[explain.model]
    print(f"Provider:      {explain.provider}")
    print(
        f"Claude model:  {chosen.name} ({explain.model}), {chosen.input_price:.2f} USD in and "
        f"{chosen.output_price:.2f} USD out per million tokens"
    )
    if explain.provider != ANTHROPIC_PROVIDER:
        print("               not used with this provider")
    with closing(ExplanationStore(settings.storage.app_db)) as store:
        spent = store.cost_of_day(utc_now().date())
        totals = store.day_totals()
    with closing(CheckStore(settings.storage.app_db)) as store:
        spent_on_checks = store.cost_of_day(utc_now().date())
        check_totals = store.day_totals()
    with closing(LearningStore(settings.storage.app_db)) as store:
        spent_on_lessons = store.cost_of_day(utc_now().date())
        lesson_totals = store.day_totals()
    print("Cost today (UTC day):")
    print(f"  explanations {usd(spent)} of at most {usd(explain.max_cost_per_day_usd)}")
    limit = settings.check.max_cost_per_day_usd
    print(f"  checks       {usd(spent_on_checks)} of at most {usd(limit)}")
    limit = settings.learning.max_cost_per_day_usd
    print(f"  lessons      {usd(spent_on_lessons)} of at most {usd(limit)}")
    _print_day_totals("Explanations per day", totals)
    _print_day_totals("Checks per day", check_totals)
    _print_day_totals("Requests for lessons per day", lesson_totals)
    return 0


def _print_day_totals(title: str, totals: Sequence[DayTotal]) -> None:
    print(f"{title}:" if totals else f"{title}: none stored")
    for total in totals:
        print(
            f"  {total.day}  {total.provider:<10} {total.model:<18} written {total.written:>4}, "
            f"failed {total.failed:>3}, {total.usage.input_tokens:>9,} tokens in, "
            f"{total.usage.output_tokens:>7,} out, {usd(total.cost_usd)}"
        )


def _check_run(settings: Settings, options: argparse.Namespace) -> int:
    sources = CheckSources(
        make_price_provider(settings),
        make_company_provider,
        make_explanation_model,
        make_profile_provider,
    )
    complete = True
    for ticker in unique_tickers(options.tickers.split(",")):
        try:
            result = check_stock(
                ticker, settings, sources, refresh=options.refresh, directory=UNIVERSE_DIR
            )
        except CheckError as error:
            print(f"{ticker}: {error}")
            complete = False
            continue
        _print_check(result, settings)
        complete = complete and result.state in (CheckState.WRITTEN, CheckState.UNRATED)
    return 0 if complete else 1


def _check_show(settings: Settings, options: argparse.Namespace) -> int:
    shown = 0
    for ticker in unique_tickers(options.tickers.split(",")):
        result = stored_check(ticker, settings)
        if result is None:
            print(f"{ticker}: no check is stored")
            continue
        shown += 1
        _print_check(result, settings)
    return 0 if shown else 1


def _print_check(result: CheckResult, settings: Settings) -> None:
    check = result.check
    print(f"\n=== {check.ticker}: {check.name} ({check.sector}) ===")
    print(origin_text(result))
    for line in data_time_texts(check):
        print(f"  {line}")
    if check.quote is not None:
        print(f"  {quote_text(check.quote, check.as_of)}")
        print(f"  {QUOTE_NOTE}")
    for notice in check.notices:
        print(f"NOTE: {notice}")
    for reason in check.not_rated_because:
        print(f"Not rated: {reason}")
    if check.rated is not None:
        for name, rating in check.rated.ratings.items():
            mark = f" ({SIGNS_ONLY_NAME.lower()})" if rating.signs_only else ""
            print(f"{rating_name(name)}: {rounded(rating.rating, 1):.1f}{mark}")
        # A check from before the strategies has retired ratings and says nothing about them.
        if set(check.rated.ratings) == set(Strategy):
            print(f"{BEST_STRATEGY_NAME}: {_strategy_name(check.rated.best_strategy)}")
        if check.rated.chance is not None:
            print(EVIDENCE_NOTE)
            for span, entry in chances_by_span(check.rated.chance).items():
                print(
                    f"{CHANCE_NAME}, {SPAN_NAMES[span].lower()} ({entry.horizon} sessions): "
                    f"{entry.chance:.1f}% (normal {entry.base:.1f}%), "
                    f"{confirmation_name(confirmed=entry.confirmed).lower()}"
                )
        print(f"Active signals: {' '.join(check.rated.signals) or 'none'}")
        if check.rated.warnings is not None:
            print(f"{_WARNING_SIGNS}: {' '.join(check.rated.warnings) or 'none'}")
    _print_reactions(check)
    if result.answer is None:
        if result.problem is not None:
            print(f"\n{result.problem}")
        return
    if result.author.provider == SAMPLE_PROVIDER:
        print(f"\n*** SAMPLE. {SAMPLE_MARKER} ***")
    print(
        f"Written by {result.author.answered_by} (provider {result.author.provider}) on "
        f"{result.written_at:%Y-%m-%d %H:%M} UTC"
    )
    parts = result.answer.parts
    print(f"\n{WHAT_HAPPENED_TITLE}")
    for topic in parts.what_happened:
        print(f"  - {topic.title}: {topic.text}")
        for source in topic.sources:
            _print_source(source)
    if not parts.what_happened:
        print(f"  {result.answer.explanation.news.summary}")
    statements = [
        f"- {', '.join(map(str, statement.sessions))}: {statement.text}"
        for statement in parts.price_reaction
    ]
    if statements:
        _print_section(PRICE_REACTION_TITLE, *statements)
    _print_section(WHAT_TO_WATCH_TITLE, *(f"- {item}" for item in parts.what_to_watch))
    _print_explanation_texts(result.answer.explanation)


def _strategy_name(strategy: str | None) -> str:
    return NO_STRATEGY_TEXT if strategy is None else STRATEGIES[Strategy(strategy)].name


def _print_reactions(check: StockCheck) -> None:
    print(f"\nPrice reaction to the news of the last {check.news_days} days")
    if not check.reactions:
        print(f"  {NO_NEWS_TEXT}")
        return
    rows = {}
    for reaction in check.reactions:
        moves = [
            move_text(value, move.missing)
            for move in (reaction.first_day, reaction.following)
            for value in (move.stock, move.benchmark, move.difference)
        ]
        volume = volume_text(reaction.volume_ratio, reaction.volume_missing)
        rows[str(reaction.session)] = [str(reaction.news_count), *moves, volume]
    first, following = FIRST_DAY_NAME, following_name(check.reaction_sessions)
    _print_table(
        [
            "News",
            *(
                f"{name}: {part}"
                for name in (first, following)
                for part in ("stock", check.benchmark, "difference")
            ),
            volume_name(check.volume_sessions),
        ],
        rows,
    )
    print(f"  {REACTION_NOTE}")


def _history_log(settings: Settings, options: argparse.Namespace) -> int:
    with closing(AppStore(settings.storage.app_db)) as store:
        run, scan = store.find_run(), store.latest_scan()
        if run is None or scan is None:
            print(f"{no_scan_text(store)} {_SCAN_COMMAND_TEXT}")
            return 1
    _print_log_report(record_history(settings, scan, run.id, held=held_stocks(settings).since))
    _print_fill_report(fill_history(settings, awaited_history(settings)))
    return 0


def _print_log_report(report: LogReport) -> None:
    own = f", {report.held} held besides" if report.held else ""
    print(
        f"History log, scan of {report.scan_date}: {report.added} entries added for "
        f"{report.top} top stocks{own} and {report.tracked} tracked since an earlier day"
    )


def _print_fill_report(report: FillReport) -> None:
    print(f"Outcomes filled in: {report.known}, will stay unknown: {report.unavailable}")


def _history_show(settings: Settings, options: argparse.Namespace) -> int:
    shown = 0
    any_late = False
    calendar = MarketCalendar(settings.market)
    with closing(HistoryStore(settings.storage.app_db)) as store:
        for ticker in unique_tickers(options.tickers.split(",")):
            entries = store.entries(ticker)
            if not entries:
                print(f"{ticker}: nothing is logged")
                continue
            shown += 1
            print(f"{ticker}: {entries[0].name} ({entries[0].sector}), entries: {len(entries)}")
            for past in stock_history(entries, store.outcomes(ticker), settings, calendar):
                late = past.outlook is not None and past.outlook.not_counted == NotCounted.LATE
                any_late |= late
                _print_entry(past, late=late)
    if any_late:
        print(f"\n{LATE_MARK}: {late_text(settings)}")
    return 0 if shown else 1


def _print_entry(past: PastAssessment, *, late: bool) -> None:
    entry = past.entry
    group = group_text(entry)
    close = "no close" if entry.close is None else f"close {rounded(entry.close, 2):,.2f}"
    mark = f", {LATE_MARK}" if late else ""
    print(
        f"\n{entry.scan_date}  {group}, {close}, logged {entry.logged_at:%Y-%m-%d %H:%M} UTC{mark}"
    )
    for reason in entry.exclusion_reasons:
        print(f"  Not rated: {exclusion_text(reason)}")
    for name, rating in entry.ratings.items():
        news = (
            "none"
            if entry.adjustment is None
            else f"{entry.adjustment:+d}"
            if entry.adjustment
            else "0"
        )
        print(
            f"  {rating_name(name)}: "
            f"base {rounded(rating.base, 1):.1f}, news {news}, final {rounded(rating.final, 1):.1f}"
        )
    if set(entry.ratings) == set(Strategy):
        print(f"  {BEST_STRATEGY_NAME}: {_strategy_name(entry.best_strategy)}")
    if entry.ratings:
        print(f"  Active signals: {' '.join(entry.signals) or 'none'}")
        if entry.warnings is not None:
            print(f"  {_WARNING_SIGNS}: {' '.join(entry.warnings) or 'none'}")
        _print_past_outlook(entry)
    for later in past.outcomes:
        text = WAITING_TEXT if later.outcome is None else outcome_text(later.outcome)
        print(f"  After {later.horizon} sessions: {text}")


def _print_past_outlook(entry: LogEntry) -> None:
    written = entry.explanation
    if written is None:
        print(f"  {NOT_WRITTEN_TEXT}")
        return
    if written.is_sample:
        print(f"  *** SAMPLE. {SAMPLE_MARKER} ***")
    print(f"  {OUTLOOK_TITLE} by {written.answered_by}: {outlook_text(written.content.outlook)}")
    print(f"  {BASE_RATE_NAME}: {base_rate_text(written.content.outlook)}")


def _history_status(settings: Settings, options: argparse.Namespace) -> int:
    with closing(HistoryStore(settings.storage.app_db)) as store:
        status = history_status(store, settings, MarketCalendar(settings.market))
    print(f"Entries in the history log: {status.entries}")
    if status.scan_date is None:
        return 0
    print(f"Newest scan date: {status.scan_date}")
    print(f"  top stocks:                    {status.top}")
    if status.held:
        print(f"  held besides:                  {status.held}")
    print(f"  tracked since an earlier day:  {status.tracked}")
    print("Outcomes, one per stock and scan date:")
    for entry in status.horizons:
        due = "" if entry.next_due is None else f", the next is decided on {entry.next_due}"
        print(
            f"  after {entry.horizon:>3} sessions: {entry.known} filled in, {entry.unavailable} "
            f"will stay unknown, {entry.waiting} waiting{due}"
        )
    _print_late(status.late_outlooks, settings)
    return 0


def _print_late(late: int, settings: Settings) -> None:
    print(late_count_text(late))
    print(f"  {late_text(settings)}")


def _track_show(settings: Settings, options: argparse.Namespace) -> int:
    calendar = MarketCalendar(settings.market)
    with closing(HistoryStore(settings.storage.app_db)) as store:
        record = track_record(
            store.explained_entries(Track.MAIN), store.outcomes(), settings, calendar
        )
    print(OUTLOOK_COUNTS_NAME)
    for counts in record.outlook_counts:
        print(f"  {horizon_name(counts.horizon):<13} {counts_text(counts)}")
    _print_late(record.outlook_counts[0].late, settings)
    print(BASE_RATE_COUNTS_NAME)
    for counts in record.base_rate_counts:
        print(f"  {horizon_name(counts.horizon):<13} {counts_text(counts)}")
    _print_track_figures(record, settings)
    _print_adjustments(record.adjustment, record.min_cases)
    print()
    for name, meaning in FIGURE_TEXTS.values():
        print(f"{name}: {meaning}")
    print(f"{BASE_RATE_NAME}: {BASE_RATE_FORECAST_TEXT}")
    print()
    for note in TRACK_RECORD_NOTES:
        print(note)
    return 0


def _print_track_figures(record: TrackRecord, settings: Settings) -> None:
    for model in (record.all_models, *record.models):
        print(f"\n=== {model_name(model.model, settings)} ===")
        for comparison in model.comparisons:
            _print_forecasts(
                horizon_name(comparison.horizon),
                {
                    MODEL_FORECAST_NAME: comparison.model,
                    BASE_RATE_FORECAST_NAME: comparison.base_rate,
                },
                record.min_cases,
            )
    print(f"\n=== {BASE_RATE_ALONE_NAME} ===")
    for entry in record.base_rate_alone:
        _print_forecasts(
            horizon_name(entry.horizon), {BASE_RATE_NAME: entry.figures}, record.min_cases
        )


def _print_forecasts(title: str, rows: Mapping[str, ForecastFigures], min_cases: int) -> None:
    print(f"\n{title}")
    if not any(figures.cases for figures in rows.values()):
        print("  No outcome is known yet.")
        return
    columns = ("cases", "true_share", "mean_probability", "brier_score")
    _print_table(
        [FIGURE_TEXTS[name][0] for name in columns] + [""],
        {
            name: [
                str(figures.cases),
                _percent(figures.true_share),
                _percent(figures.mean_probability),
                "-" if figures.brier_score is None else f"{rounded(figures.brier_score, 3):.3f}",
                _few(figures.enough_cases, min_cases),
            ]
            for name, figures in rows.items()
        },
    )
    print(f"{FIGURE_TEXTS['bands'][0]}: share that came true, by stated probability")
    _print_table(
        ["Cases", "Came true", ""],
        {
            f"{name}, {band_name(band)}": [
                str(band.cases),
                _percent(band.true_share),
                _few(band.enough_cases, min_cases),
            ]
            for name, figures in rows.items()
            for band in figures.bands
            if band.cases
        },
    )


def _print_adjustments(record: AdjustmentRecord, min_cases: int) -> None:
    print(f"\n=== {ADJUSTMENT_NAME}, returns after {horizon_name(record.horizon)} ===")
    if not any(group.cases for group in record.groups):
        print("No outcome is known yet.")
        return
    _print_table(
        ["Cases", "Mean return", "Gains", ""],
        {
            ADJUSTMENT_GROUP_NAMES[group.sign]: [
                str(group.cases),
                "-"
                if group.mean_return_percent is None
                else _percent(group.mean_return_percent / 100, sign="+"),
                _percent(group.gain_share),
                _few(group.enough_cases, min_cases),
            ]
            for group in record.groups
        },
    )
    print(CORRELATION_TEXT)
    _print_table(
        ["Cases", "Base", "Final", ""],
        {
            rating_name(entry.rating): [
                str(entry.cases),
                _correlation(entry.base),
                _correlation(entry.final),
                _few(entry.enough_cases, min_cases),
            ]
            for entry in record.correlations
        },
    )


def _few(enough: bool, min_cases: int) -> str:
    return "" if enough else few_cases_text(min_cases)


def _portfolio_record(settings: Settings, options: argparse.Namespace) -> int:
    moment = utc_now()
    form = TransactionForm(
        day=options.date or local_day(moment),
        price=options.price,
        shares=options.shares,
        amount=options.amount,
        fees=options.fees,
        note=options.note,
    )
    try:
        recorded = record_transaction(
            options.ticker,
            options.kind,
            form,
            settings,
            moment,
            strategy=options.strategy,
            directory=UNIVERSE_DIR,
        )
    except TransactionError as error:
        print(error)
        return 1
    own = recorded.entry.transaction
    what = "purchase" if own.kind is TransactionKind.BUY else "sale"
    print(
        f"Recorded {what} {own.id}: {own.ticker}, {plain_number(own.shares)} shares at "
        f"{plain_number(own.price)} on {own.day}, {_amount(own.money)} with fees"
    )
    if recorded.snapshot is not None:
        _print_snapshot(recorded.snapshot, own.day)
    check_after_change(own.ticker, settings, moment)
    return 0


def _portfolio_split(settings: Settings, options: argparse.Namespace) -> int:
    try:
        split = decide_split(options.ticker, options.date, options.applied, settings, utc_now())
    except TransactionError as error:
        print(error)
        return 1
    check_after_change(canonical_ticker(options.ticker), settings, utc_now())
    print(portfolio_texts.split_text(split))
    return 0


def _portfolio_show(settings: Settings, options: argparse.Namespace) -> int:
    view = load_portfolio(settings, utc_now())
    if not view.positions and not view.broken:
        print("Nothing is recorded yet.")
        return 0
    print(f"Portfolio on {view.today}, in {settings.market.currency}")
    if view.open_positions:
        print("\nOpen positions")
        _print_open_positions(view.open_positions)
        _print_positions_with_alerts(view.open_positions, settings)
    if view.closed_positions:
        print("\nClosed positions")
        _print_closed_positions(view.closed_positions)
    for entry in view.broken:
        print(f"\nNOTE: {entry.problem}")
    _print_totals(view.totals, settings.universe.benchmark)
    _print_position_notices(view)
    _print_portfolio_notes(settings)
    return 0


def _print_open_positions(entries: Sequence[PositionView]) -> None:
    headings = ["shares", "average", "cost", "price", "of", "value", "result", "in %", "realised"]
    headings += ["days", "index", "to index"]
    rows = {}
    for entry in entries:
        position, valuation = entry.position, entry.figures.valuation
        rows[_row_name(entry)] = [
            plain_number(rounded_decimal(position.shares, PER_SHARE_DECIMALS)),
            _amount(position.average_cost, PER_SHARE_DECIMALS),
            _amount(position.cost_basis),
            "-" if valuation is None else _amount(valuation.price),
            "-" if valuation is None else str(valuation.day),
            _amount(valuation and valuation.value),
            _change(valuation and valuation.unrealised),
            _share(valuation and valuation.unrealised_return),
            _change(position.realised if position.sales else None),
            str(entry.days_held),
            _share(entry.figures.index.plain_return),
            _change(entry.figures.index.difference),
        ]
    _print_table(headings, rows)


def _print_closed_positions(entries: Sequence[PositionView]) -> None:
    headings = ["bought", "sold", "days", "cost", "proceeds", "realised", "in %", "index"]
    rows = {}
    for entry in entries:
        position = entry.position
        rows[_row_name(entry)] = [
            str(position.opened_on),
            str(position.closed_on),
            str(entry.days_held),
            _amount(position.total_cost),
            _amount(position.total_proceeds),
            _change(position.realised),
            _share(position.realised_return),
            _share(entry.figures.index.plain_return),
            _change(entry.figures.index.difference),
        ]
    _print_table([*headings, "to index"], rows)


def _row_name(entry: PositionView) -> str:
    """Return a name of a position that no other one has: a stock can have several."""
    return f"{entry.position.ticker} (position {entry.position.id})"


def _print_totals(totals: Totals, benchmark: str) -> None:
    print("\nTotals")
    print(f"  Invested:          {_amount(totals.invested)}")
    print(f"  Current value:     {_amount(totals.value)}")
    print(f"  Unrealised result: {_change(totals.unrealised)} ({_share(totals.unrealised_return)})")
    print(f"  Realised result:   {_change(totals.realised)}")
    figures = totals.index.figures
    if figures is not None:
        print(
            f"  Same money in {benchmark}: {_change(figures.result)}; "
            f"difference {_change(totals.index.difference)}"
        )
    for text in (*totals.left_out, *totals.waiting_splits):
        print(f"  {text}")


def _print_position_notices(view: PortfolioView) -> None:
    lines = [
        f"  {entry.position.ticker}: {notice}"
        for entry in view.positions
        for notice in (*map(portfolio_texts.split_text, entry.position.splits), *entry.notices)
    ]
    lines += [
        f"  {entry.ticker}: {portfolio_texts.split_text(split)}"
        for entry in view.broken
        for split in entry.splits
    ]
    if lines:
        print("\nAbout the positions")
        print("\n".join(dict.fromkeys(lines)))


def _print_portfolio_notes(settings: Settings) -> None:
    print("\nNotes")
    for note in portfolio_texts.portfolio_notes(settings):
        print(f"  {note}")


def _portfolio_position(settings: Settings, options: argparse.Namespace) -> int:
    ticker = canonical_ticker(options.ticker)
    view = load_stock(ticker, settings, utc_now())
    for entry in view.broken:
        print(entry.problem)
        for own in entry.transactions:
            typed = own.transaction
            print(
                f"  {typed.id}: {typed.kind} {typed.day}, {plain_number(typed.shares)} at "
                f"{plain_number(typed.price)}"
            )
        for split in entry.splits:
            print(f"  {portfolio_texts.split_text(split)}")
    if not view.positions:
        if not view.broken:
            print(f"Nothing is recorded for {ticker}.")
        return 1
    for entry in view.positions:
        _print_position(entry, settings)
        _print_alerts_of(entry, settings)
    _print_portfolio_notes(settings)
    return 0


def _print_position(entry: PositionView, settings: Settings) -> None:
    position = entry.position
    state = "open" if position.is_open else f"closed on {position.closed_on}"
    print(f"=== {entry.name} ({position.ticker}), position {position.id}, {state} ===")
    print_table = _print_open_positions if position.is_open else _print_closed_positions
    print_table([entry])
    print("\nTransactions, in today's shares")
    _print_table(
        ["shares", "price", "fees", "money", "result", "shares after", "cost after", "average"],
        {_movement_name(own): _movement_cells(own) for own in position.movements},
    )
    for notice in (*map(portfolio_texts.split_text, position.splits), *entry.notices):
        print(f"  {notice}")
    index = entry.figures.index
    if index.figures is not None:
        figures = index.figures
        print(
            f"\nSame money in {settings.universe.benchmark} until {index.until}: "
            f"paid in {_amount(figures.paid_in)}, paid out {_amount(figures.paid_out)}, "
            f"worth {_amount(figures.value)}, result {_change(figures.result)}"
        )
    if index.problem is not None:
        print(index.problem)
    for purchase in entry.purchases:
        _print_purchase(purchase)
    if entry.ratings_now is not None:
        now = entry.ratings_now
        ratings = _shown_ratings(now.ratings) or portfolio_texts.NOT_RATED_NOW_TEXT
        print(f"\nRatings now ({now.scan_date or 'no scan'}): {ratings}")


def _movement_name(movement: Movement) -> str:
    own = movement.transaction
    return f"{own.id} {own.kind} {own.day}"


def _movement_cells(movement: Movement) -> list[str]:
    entry, own = movement.entry, movement.transaction
    return [
        plain_number(rounded_decimal(entry.shares, PER_SHARE_DECIMALS)),
        _amount(entry.price, PER_SHARE_DECIMALS),
        _amount(own.fees),
        _amount(own.money),
        _change(movement.realised),
        plain_number(rounded_decimal(movement.shares, PER_SHARE_DECIMALS)),
        _amount(movement.cost),
        _amount(movement.average_cost, PER_SHARE_DECIMALS),
    ]


def _print_purchase(purchase: PurchaseView) -> None:
    own = purchase.movement.transaction
    print(f"\nPurchase {own.id} on {own.day}")
    _print_snapshot(purchase.snapshot, own.day)
    level = purchase.level
    if level is not None:
        print(f"  {level_sentence(level)}")
    if purchase.plan is not None:
        print(f"  {PLAN_NAMES[purchase.plan.strategy]}, set from the price paid:")
        for sentence in plan_sentences(purchase.plan, own.day):
            print(f"    {sentence}")


def _print_snapshot(snapshot: PurchaseSnapshot, bought: date) -> None:
    if snapshot.scan_date is None:
        print("  No scan was stored when it was recorded.")
        return
    ratings = _shown_ratings(snapshot.ratings) or "not rated"
    print(f"  Scan of {snapshot.scan_date}: {ratings}")
    if snapshot.ratings:
        warnings = "unknown" if snapshot.warnings is None else " ".join(snapshot.warnings) or "none"
        print(f"  Best strategy: {_strategy_name(snapshot.best_strategy)}")
        print(f"  Good signs: {' '.join(snapshot.signals) or 'none'}; warning signs: {warnings}")
    if snapshot.outlook is not None:
        mark = f"{SAMPLE_MARKER} " if snapshot.outlook.is_sample else ""
        print(f"  {OUTLOOK_TITLE}: {mark}{outlook_text(snapshot.outlook.outlook)}")
    note = portfolio_texts.snapshot_date_text(snapshot.scan_date, bought)
    if note is not None:
        print(f"  {note}")


def _shown_ratings(ratings: Mapping[Strategy, ShownRating]) -> str:
    return ", ".join(
        f"{STRATEGIES[strategy].name} {rounded(rating.final):.0f}"
        + (f" (news {rating.adjustment:+d})" if rating.adjustment else "")
        for strategy, rating in ratings.items()
    )


def _print_positions_with_alerts(entries: Sequence[PositionView], settings: Settings) -> None:
    """Mark the positions with current alerts, in a list of their own under the table."""
    alerts = alerts_by_position(settings)
    lines = []
    for entry in entries:
        own = alerts.get((entry.position.ticker, entry.position.opened_on), ())
        names = dict.fromkeys(alert_texts.trigger_name(alert.trigger, settings) for alert in own)
        if names:
            lines.append(f"  {_row_name(entry)}: {', '.join(names)}")
    if lines:
        print("\nWith current alerts (see 'alerts show')")
        print("\n".join(lines))


def _print_alerts_of(entry: PositionView, settings: Settings) -> None:
    key = entry.position.ticker, entry.position.opened_on
    if own := alerts_by_position(settings).get(key):
        print(f"  Current {alert_texts.TITLE.lower()}")
        for alert in own:
            seen = "" if alert.seen_at is None else " (seen)"
            level = LEVELS[alert.level].name
            print(f"    {alert.id}: {level}. {alert_texts.alert_sentence(alert)}{seen}")
            print(f"      {alert_texts.suggestion_text(alert.trigger)}")
        print(f"    {alert_texts.ACTION_NOTE}")


def _print_alert_report(report: AlertReport) -> None:
    print(alert_texts.report_text(report.new, report.current, report.ended))


def _learn_review(settings: Settings, options: argparse.Namespace) -> int:
    try:
        review = review_results(settings, make_explanation_model, options.preset, UNIVERSE_DIR)
    except LockHeldError:
        print(learning_texts.REVIEW_RUNNING_TEXT)
        return 1
    except ScanError as error:
        print(f"No review: {error}. Run 'prices update' first.")
        return 1
    print(learning_texts.review_stored_text(review))
    print()
    return _learn_show(settings, options)


def _learn_show(settings: Settings, options: argparse.Namespace) -> int:
    view = learning_view(settings, utc_now())
    if view.review is None:
        print(learning_texts.NO_REVIEW_TEXT)
        print(f"{view.next_review_text} 'learn review' makes one now.")
        return 0
    review, rules = view.review, settings.learning
    print(f"Review {review.id}. {learning_texts.period_text(review)}")
    print(
        f"Weights version {review.weights_version}, lessons version {review.lessons_version} "
        "at the time."
    )
    print(f"\n=== {learning_texts.WEIGHTS_TITLE} ===")
    for part in review.parts:
        print(f"  {learning_texts.part_text(part, rules)}")
    _print_weight_proposals(view, rules)
    _print_adjustments(review.adjustment, settings.track_record.min_cases)
    print(f"\n=== {learning_texts.OUTLOOKS_TITLE} ===")
    print(f"  {learning_texts.summary_text(review)}")
    _print_outlook_categories(review.summary)
    print(f"\n=== {learning_texts.LESSONS_TITLE} ===")
    print(f"  {review.lessons_text}")
    for stored in view.proposals:
        if isinstance(stored.content, LessonProposal):
            _print_lesson_proposal(stored, stored.content, settings)
    for flag in review.flags:
        print(f"  Lesson {flag.lesson_id} in use: {learning_texts.flag_text(flag)}")
    print("\nNotes")
    for note in learning_texts.LEARNING_NOTES:
        print(f"  {note}")
    return 0


def _print_weight_proposals(view: LearningView, rules: LearningSettings) -> None:
    own = [stored for stored in view.proposals if isinstance(stored.content, WeightProposal)]
    print("\nProposed changes" if own else "\nNo change of a weight is proposed.")
    for stored in own:
        print(f"  {stored.id}: {learning_texts.weight_proposal_text(stored.content, rules)}")
        _print_state(stored)


def _print_state(stored: StoredProposal) -> None:
    if stored.is_waiting:
        print(f"     Waits for you: 'learn approve --id {stored.id}' or 'learn reject'.")
    elif stored.decision is not None:
        done = learning_texts.DECISION_TEXTS[stored.decision.kind]
        print(f"     {done.capitalize()}, {stored.decision.decided_at:%Y-%m-%d}.")


def _print_lesson_proposal(
    stored: StoredProposal, lesson: LessonProposal, settings: Settings
) -> None:
    print(f"  {stored.id}: {lesson.text}")
    print(f"     Why: {lesson.why}")
    print(f"     {learning_texts.lesson_basis_text(lesson)}")
    if not stored.actionable:
        print(f"     {learning_texts.not_actionable_text(stored, settings.learning)}")
    _print_state(stored)


def _print_outlook_categories(summary: LearningSummary) -> None:
    if not summary.categories:
        return
    _print_table(
        ["cases", "came true", "stated"],
        {
            f"  {CATEGORY_NAMES[own.kind]}: {own.name}": [
                str(own.cases),
                _percent(own.true_share),
                _percent(own.mean_probability),
            ]
            for own in summary.categories
        },
    )
    if summary.largest_misses:
        print("  Largest misses")
    for miss in summary.largest_misses:
        print(
            f"    {miss.scan_date} {miss.ticker}: {miss.probability_percent}% "
            f"{miss.direction.value} over {miss.horizon_sessions} sessions, it was "
            f"{rounded(miss.return_percent, 1):+.1f}%. {miss.outlook_reason}"
        )


def _learn_status(settings: Settings, options: argparse.Namespace) -> int:
    view = learning_view(settings, utc_now())
    print(f"Weights: version {view.weights_version}")
    changed = [own for own in view.weights if own.is_changed]
    for own in changed:
        name = learning_texts.part_title(own.strategy, own.part)
        print(f"  {name}: {own.weight:g} instead of {own.default:g}")
    if not changed:
        print("  as in the settings file")
    for shown in view.weights_versions:
        hint = f" Take back: 'learn undo --id {shown.version.version}'." * shown.can_be_undone
        print(
            f"  {shown.version.version}, {shown.version.created_at:%Y-%m-%d}: "
            f"{learning_texts.weights_version_text(shown.version)}{hint}"
        )
    print(f"Lessons: version {view.lessons_version}, {len(view.lessons)} in use")
    for version in view.lessons_versions:
        text = learning_texts.lessons_version_text(version)
        print(f"  {version.version}, {version.created_at:%Y-%m-%d}: {text}")
    print(f"Next review: {view.next_review_text}")
    print(f"Proposals that wait for you: {view.waiting}")
    print(f"{learning_texts.RECORD_TITLE}, as of {view.record.as_of}:")
    print(f"  {view.record.text}")
    if view.record.record is not None:
        for band in view.record.record.bands:
            print(
                f"  {band.horizon} sessions, stated {band.lower} to {band.upper}%: "
                f"{band.came_true} of {band.cases} came true"
            )
    return 0


def _learn_decide(settings: Settings, options: argparse.Namespace) -> int:
    try:
        print(options.decide(options.id, settings, utc_now()))
    except DecisionError as error:
        print(error)
        return 1
    return 0


def _learn_lessons(settings: Settings, options: argparse.Namespace) -> int:
    if options.remove is not None:
        try:
            print(remove_lesson(options.remove, settings, utc_now()))
        except DecisionError as error:
            print(error)
            return 1
    view = learning_view(settings, utc_now())
    if not view.lessons:
        print(learning_texts.NO_LESSON_IN_USE_TEXT)
        return 0
    flags = {} if view.review is None else {flag.lesson_id: flag for flag in view.review.flags}
    for entry in view.lessons:
        print(f"{entry.id}, approved on {entry.approved_at:%Y-%m-%d}: {entry.lesson.text}")
        print(f"   Why: {entry.lesson.why}")
        print(f"   {learning_texts.lesson_basis_text(entry.lesson)}")
        if entry.id in flags:
            print(f"   {learning_texts.flag_text(flags[entry.id])}")
    return 0


def _alerts_check(settings: Settings, options: argparse.Namespace) -> int:
    report = check_alerts(settings, utc_now())
    if report.scan_date is None:
        print(alert_texts.NOTHING_CHECKED_TEXT)
        return 0
    _print_alert_report(report)
    if report.failed:
        print(alert_texts.check_failed_text(report.failed))
        return 1
    return 0


def _alerts_show(settings: Settings, options: argparse.Namespace) -> int:
    view = current_alerts(settings)

    def chosen(entries: Collection[ShownAlert]) -> list[ShownAlert]:
        return [entry for entry in entries if options.all or entry.alert.seen_at is None]

    unseen = sum(view.unseen.values())
    print(f"{alert_texts.TITLE}: {unseen} not marked as seen")
    groups = {LEVELS[level].name: chosen(entries) for level, entries in view.by_level.items()}
    if view.market is not None:
        groups[alert_texts.MARKET_NAME] = chosen([view.market])
    for name, entries in groups.items():
        if entries:
            print(f"\n{name}")
        for entry in entries:
            _print_alert(entry, settings)
    if not any(groups.values()):
        print(view.empty_text or alert_texts.NO_NEW_ALERTS_TEXT)
    skipped = [(left.ticker, left) for left in view.not_checked]
    skipped += [("All stocks", left) for left in view.not_checked_for_all]
    if skipped:
        print("\nNot checked")
    for name, left in skipped:
        names = ", ".join(alert_texts.trigger_name(own, settings) for own in left.triggers)
        print(f"  {name}: {names}. {left.reason}")
    if view.notice is not None:
        print(f"\nNOTE: {view.notice}")
    _print_alert_notes(view.notes)
    return 0


def _print_alert(entry: ShownAlert, settings: Settings) -> None:
    alert = entry.alert
    seen = "" if alert.seen_at is None else " (seen)"
    print(
        f"  {alert.id}: {_alert_subject(alert)}, "
        f"{alert_texts.trigger_name(alert.trigger, settings)}{seen}"
    )
    print(f"    {entry.sentence}")
    if entry.past is not None:
        print(f"    {entry.past}")
    print(f"    {alert_texts.ACTION_TITLE}: {alert_texts.suggestion_text(alert.trigger)}")


def _alert_subject(alert: LoggedAlert) -> str:
    return alert.ticker or alert_texts.MARKET_NAME


def _print_alert_notes(notes: Sequence[str]) -> None:
    print("\nNotes")
    for note in notes:
        print(f"  {note}")


def _alerts_log(settings: Settings, options: argparse.Namespace) -> int:
    tickers = None if options.tickers is None else unique_tickers(options.tickers.split(","))
    log = alert_log(settings, utc_now(), tickers)
    if not log.entries:
        print(alert_texts.NO_LOG_TEXT)
        return 0
    headings = [f"after {sessions}" for sessions in settings.alerts.after_sessions]
    rows = {
        f"{alert.id}: {_alert_subject(alert)}, "
        f"{alert_texts.trigger_name(alert.trigger, settings)}": [
            str(alert.happened_on),
            str(alert.first_logged_on),
            "current" if alert.end is None else str(alert.end.day),
            *map(_after_cell, after),
        ]
        for entry, after in log.entries
        for alert in [entry.alert]
    }
    _print_table(["happened", "logged", "over", *headings], rows)
    print("\nWhat was logged")
    for entry, _ in log.entries:
        print(f"  {entry.alert.id}: {_alert_subject(entry.alert)}. {entry.sentence}")
        if entry.alert.end is not None:
            print(f"    {alert_texts.end_text(entry.alert.end)}")
    print("\nWhat the price did after them, by trigger")
    figures = {
        f"{alert_texts.trigger_name(figures.trigger, settings)}, after {own.sessions}": [
            str(figures.alerts),
            *_after_figures(own, settings),
        ]
        for figures in log.figures
        for own in figures.after
    }
    _print_table(["alerts", "known", "average", "median", "fell", ""], figures)
    _print_alert_notes(log.notes)
    return 0


def _after_cell(after: After) -> str:
    if after.change is None:
        return alert_texts.unknown_change_text(after.is_waiting)
    return _percent(after.change, sign="+")


def _after_figures(figures: AfterFigures, settings: Settings) -> list[str]:
    few = alert_texts.few_alerts_text(settings.alerts.min_alerts)
    return [
        str(figures.known),
        _percent(figures.mean_change, sign="+"),
        _percent(figures.median_change, sign="+"),
        _percent(figures.fell_share),
        "" if figures.enough_alerts else few,
    ]


def _alerts_rules(settings: Settings, options: argparse.Namespace) -> int:
    for level, description in LEVELS.items():
        print(f"{description.name}. {description.description}")
        for trigger, entry in TRIGGERS.items():
            if entry.level is level:
                print(f"  {alert_texts.trigger_name(trigger, settings)}")
                print(f"    {alert_texts.rule_text(trigger, settings)}")
                print(f"    {alert_texts.duration_text(trigger, settings)}")
                print(f"    {alert_texts.suggestion_text(trigger)}")
        print()
    _print_alert_notes(alert_texts.alert_notes(None))
    return 0


def _alerts_seen(settings: Settings, options: argparse.Namespace) -> int:
    if options.all:
        mark_all_seen(settings, utc_now())
        print("All current alerts are marked as seen.")
        return 0
    try:
        mark_seen(options.id, settings, utc_now())
    except UnknownAlertError as error:
        print(error)
        return 1
    print(f"Alert {options.id} is marked as seen.")
    return 0


def _portfolio_export(settings: Settings, options: argparse.Namespace) -> int:
    decimals = settings.portfolio.share_decimals
    view = load_portfolio(settings, utc_now())
    files = {
        TRANSACTIONS_FILE: transactions_csv(load_adjusted_transactions(settings), decimals),
        POSITIONS_FILE: positions_csv(view, settings.universe.benchmark, decimals),
    }
    options.out.mkdir(parents=True, exist_ok=True)
    for name, content in files.items():
        (options.out / name).write_text(content, encoding="utf-8")
        print(f"Wrote {options.out / name}")
    return 0


def _amount(value: Decimal | None, decimals: int = 2, sign: str = "") -> str:
    return "-" if value is None else f"{rounded_decimal(value, decimals):{sign},.{decimals}f}"


def _change(value: Decimal | None) -> str:
    return _amount(value, sign="+")


def _share(fraction: Decimal | None) -> str:
    return "-" if fraction is None else f"{rounded_decimal(100 * fraction):+.2f}%"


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
