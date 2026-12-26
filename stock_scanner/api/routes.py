"""The endpoints. Each request opens the database it needs in its own thread."""

from collections.abc import Callable
from contextlib import closing
from datetime import date
from pathlib import Path
from threading import Lock
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, Response

from stock_scanner.about import app_version
from stock_scanner.alerts.evaluate import check_after_change
from stock_scanner.alerts.view import (
    UnknownAlertError,
    alert_log,
    alerts_by_position,
    current_alerts,
    mark_all_seen,
    mark_seen,
    mark_unseen,
    unseen_counts,
)
from stock_scanner.analysis import ScanError
from stock_scanner.api import (
    convert,
    convert_alerts,
    convert_chance,
    convert_check,
    convert_history,
    convert_learning,
    convert_plans,
    convert_portfolio,
)
from stock_scanner.api.schemas import (
    AlertCountsResponse,
    AlertLogResponse,
    AlertsResponse,
    BacktestResponse,
    ChanceResponse,
    ChartResponse,
    CheckRequest,
    CheckResponse,
    CompanyResponse,
    CompanyStatusResponse,
    ErrorResponse,
    ExplanationResponse,
    HealthResponse,
    LearningCountResponse,
    LearningRequest,
    LearningResponse,
    LoggedOutlooksResponse,
    MetaResponse,
    NewsResponse,
    PlansResponse,
    PortfolioPrefillResponse,
    PortfolioResponse,
    PositionResponse,
    RecordedTransactionResponse,
    ScanResponse,
    ScanRunOut,
    ScanRunRequest,
    ScanStatusResponse,
    SplitDecision,
    SplitOut,
    StockChanceResponse,
    StockHistoryResponse,
    StockPlansResponse,
    StoredCheckResponse,
    TrackRecordResponse,
    TransactionRequest,
    TransactionValues,
)
from stock_scanner.assessment import (
    assessment_summaries,
    can_be_written,
    newest_assessment,
)
from stock_scanner.chance.texts import NO_MODEL_TEXT
from stock_scanner.charts import price_chart
from stock_scanner.check.run import (
    CheckError,
    CheckSources,
    UnknownTickerError,
    check_stock,
    stored_check,
)
from stock_scanner.company.overview import figures_coverage
from stock_scanner.company.refresh import utc_now
from stock_scanner.config import ChartRangeId, Settings
from stock_scanner.history.entry import Track
from stock_scanner.history.timeline import stock_history
from stock_scanner.jobs import JobRunningError, PipelineJob
from stock_scanner.learning.decide import (
    DecisionError,
    UnknownItemError,
    approve,
    reject,
    remove_lesson,
    undo_weight,
)
from stock_scanner.learning.in_effect import settings_in_effect
from stock_scanner.learning.texts import (
    REVIEW_GOING_ON_TEXT,
    REVIEW_RUNNING_TEXT,
    review_stored_text,
)
from stock_scanner.learning.view import learning_view, waiting_count
from stock_scanner.locks import LockHeldError
from stock_scanner.market_calendar import MarketCalendar
from stock_scanner.pipeline import company_key_problem, review_results, score_chances
from stock_scanner.plans.on_demand import PlanError, newest_plan_tests, stock_plans
from stock_scanner.portfolio import texts as portfolio_texts
from stock_scanner.portfolio.export import (
    POSITIONS_FILE,
    TRANSACTIONS_FILE,
    positions_csv,
    transactions_csv,
)
from stock_scanner.portfolio.held import held_stocks
from stock_scanner.portfolio.positions import OversoldError
from stock_scanner.portfolio.record import (
    UnknownSplitError,
    UnknownStockError,
    UnknownTransactionError,
    change_transaction,
    decide_split,
    delete_transaction,
    local_day,
    record_transaction,
)
from stock_scanner.portfolio.transactions import TransactionError
from stock_scanner.portfolio.view import (
    load_adjusted_transactions,
    load_portfolio,
    load_position,
    load_prefill,
)
from stock_scanner.prices.store import PriceStore
from stock_scanner.scan import ScanResult
from stock_scanner.storage.app_store import AppStore, no_backtest_text, no_scan_text
from stock_scanner.storage.chance_store import ChanceStore
from stock_scanner.storage.check_store import CheckStore
from stock_scanner.storage.company_store import CompanyStore
from stock_scanner.storage.explanation_store import ExplanationStore
from stock_scanner.storage.history_store import HistoryStore
from stock_scanner.storage.profile_store import ProfileStore
from stock_scanner.track_record.outlooks import logged_outlooks
from stock_scanner.track_record.record import track_record
from stock_scanner.universe import canonical_ticker, find_member, preset_members

_NOT_FOUND = {404: {"model": ErrorResponse}}
_UNDECIDED = {404: {"model": ErrorResponse}, 409: {"model": ErrorResponse}}
_REFUSED = {
    400: {"model": ErrorResponse},
    404: {"model": ErrorResponse},
    409: {"model": ErrorResponse},
}


class CsvResponse(Response):
    """A CSV text; its type is in the API description."""

    media_type = "text/csv"


def _csv_file(name: str, content: str) -> CsvResponse:
    return CsvResponse(content, headers={"Content-Disposition": f'attachment; filename="{name}"'})


def _refusal(error: TransactionError) -> HTTPException:
    """Return the answer to a transaction that is refused.

    404 for a stock, a split or a transaction that does not exist, 409 if more would be sold than
    held, 400 for a value that cannot be right.
    """
    if isinstance(error, UnknownStockError | UnknownSplitError | UnknownTransactionError):
        return HTTPException(404, str(error))
    return HTTPException(409 if isinstance(error, OversoldError) else 400, str(error))


def _undecided(error: DecisionError) -> HTTPException:
    """Return the answer to a decision that is refused: 404 for what does not exist, else 409."""
    return HTTPException(404 if isinstance(error, UnknownItemError) else 409, str(error))


def api_router(
    settings: Settings,
    job: PipelineJob,
    universe_dir: Path,
    check_sources: Callable[[], CheckSources],
) -> APIRouter:
    """Return the endpoints under `/api`.

    Args:
        settings: Application settings.
        job: The runner of the daily pipeline.
        universe_dir: Folder with the member lists.
        check_sources: Creates what a check on demand gets its data and texts from.
    """
    router = APIRouter(prefix="/api")
    calendar = MarketCalendar(settings.market)
    shown = settings.app.history

    def scan_response(scan: ScanResult) -> ScanResponse:
        with (
            closing(ExplanationStore(settings.storage.app_db)) as explanations,
            closing(CheckStore(settings.storage.app_db)) as checks,
        ):
            summaries = assessment_summaries(scan.scan_date, explanations, checks)
        # Read now and not stored with the scan, so that a purchase shows at once.
        return convert.scan_response(scan, summaries, held_stocks(settings).since, settings)

    def in_latest_scan(ticker: str) -> bool:
        with closing(AppStore(settings.storage.app_db)) as store:
            run = store.find_run()
            return run is not None and store.has_stock(run.id, ticker)

    @router.get("/health")
    def health() -> HealthResponse:
        """Tell that the API is up, and its version."""
        return HealthResponse(status="ok", version=app_version())

    @router.get("/meta")
    def meta() -> MetaResponse:
        """Return names and descriptions for everything the data refers to by id."""
        return convert.meta_response(settings_in_effect(settings))

    @router.get("/scan/latest", responses=_NOT_FOUND)
    def latest_scan() -> ScanResponse:
        """Return the scan that was stored last."""
        with closing(AppStore(settings.storage.app_db)) as store:
            scan = store.latest_scan(with_chances=False)
            if scan is None:
                raise HTTPException(404, no_scan_text(store))
        return scan_response(scan)

    @router.get("/scan/by-date/{scan_date}", responses=_NOT_FOUND)
    def scan_by_date(scan_date: date) -> ScanResponse:
        """Return the newest scan of a date."""
        with closing(AppStore(settings.storage.app_db)) as store:
            scan = store.scan_for_date(scan_date, with_chances=False)
            if scan is None:
                raise HTTPException(404, no_scan_text(store, scan_date))
        return scan_response(scan)

    @router.get("/scan/runs")
    def scan_runs() -> list[ScanRunOut]:
        """Return the stored scans that can be shown, without their stocks, newest first."""
        with closing(AppStore(settings.storage.app_db)) as store:
            runs = store.scan_runs()
        return [convert.run_response(run) for run in reversed(runs) if run.min_rating is not None]

    @router.get("/backtest/latest", responses=_NOT_FOUND)
    def latest_backtest() -> BacktestResponse:
        """Return the statistics of past signals and ratings that were stored last."""
        with closing(AppStore(settings.storage.app_db)) as store:
            result = store.latest_backtest()
            if result is None:
                raise HTTPException(404, no_backtest_text(store))
        return convert.backtest_response(result, settings)

    @router.get("/chance", responses=_NOT_FOUND)
    def chance_model() -> ChanceResponse:
        """Return the newest model of the chance of gain and its check on later years."""
        with closing(ChanceStore(settings.storage.app_db)) as store:
            model = store.newest()
            if model is None:
                raise HTTPException(404, NO_MODEL_TEXT)
            fits = store.models(model.preset)
        scoring = score_chances(settings)
        return convert_chance.chance_response(model, fits, scoring, settings, utc_now())

    @router.post("/scan/run", status_code=202, responses={409: {"model": ErrorResponse}})
    def run_scan(request: ScanRunRequest) -> ScanStatusResponse:
        """Start the daily pipeline in the background."""
        try:
            return convert.status_response(job.start(update_prices=request.update_prices))
        except JobRunningError as error:
            raise HTTPException(409, str(error)) from error

    @router.get("/scan/status")
    def scan_status() -> ScanStatusResponse:
        """Return the status of the running pipeline job, else of the last one."""
        return convert.status_response(job.status())

    @router.get("/stocks/{ticker}/chart", responses=_NOT_FOUND)
    def stock_chart(
        ticker: str, chart_range: Annotated[ChartRangeId, Query(alias="range")]
    ) -> ChartResponse:
        """Return the price chart of a stock, adjusted for splits and dividends."""
        name = canonical_ticker(ticker)
        with closing(PriceStore(settings.storage.price_db)) as store:
            bars = store.load_bars(name)
        if bars.empty:
            raise HTTPException(404, f"No prices are cached for {name}.")
        return convert.chart_response(name, chart_range, price_chart(bars, chart_range, settings))

    @router.get("/stocks/{ticker}/company")
    def stock_company(ticker: str) -> CompanyResponse:
        """Return what a company does, from its stored profile, or that there is none."""
        name = canonical_ticker(ticker)
        with closing(ProfileStore(settings.storage.app_db)) as store:
            stored, failure = store.newest(name), store.failures().get(name)
        with closing(AppStore(settings.storage.app_db)) as scans:
            run = scans.find_run()
        # The sector that the newest scan shows.
        preset = settings.universe.preset if run is None else run.preset
        listed = find_member(settings.universe, name, universe_dir, preset)
        sector = None if listed is None else listed["sector"]
        return convert.company_response(name, stored, failure, sector, settings)

    @router.get("/stocks/{ticker}/news")
    def stock_news(
        ticker: str,
        limit: Annotated[int, Query(ge=1, le=settings.app.news.max_items)] = (
            settings.app.news.shown
        ),
    ) -> NewsResponse:
        """Return the stored news of a stock, newest first."""
        name = canonical_ticker(ticker)
        with closing(CompanyStore(settings.storage.app_db)) as store:
            return convert.news_response(name, store.news(name, limit), store.news_count(name))

    @router.get("/stocks/{ticker}/explanation", responses=_NOT_FOUND)
    def stock_explanation(ticker: str, scan_date: date | None = None) -> ExplanationResponse:
        """Return the newest assessment of a stock for a scan date, by default of the latest scan.

        The explanation of the daily run or that of a later check on demand. Writes nothing.
        """
        name = canonical_ticker(ticker)
        with closing(AppStore(settings.storage.app_db)) as scans:
            run = scans.find_run(scan_date)
            if run is None:
                raise HTTPException(404, no_scan_text(scans, scan_date))
            is_rated = scans.is_rated(run.id, name)
            # A check on demand rates no stock that fails the filters, held or not.
            can_be_checked = scans.passes_filters(run.id, name)
        if is_rated is None:
            raise HTTPException(404, f"{name} is not in the scan of {run.scan_date}.")
        with (
            closing(ExplanationStore(settings.storage.app_db)) as explanations,
            closing(CheckStore(settings.storage.app_db)) as checks,
        ):
            assessment = newest_assessment(name, run.scan_date, explanations, checks)
        return convert.explanation_response(
            name,
            run.scan_date,
            assessment,
            settings,
            can_write=can_be_written(settings, is_rated=can_be_checked),
        )

    @router.get("/stocks/{ticker}/chance", responses=_NOT_FOUND)
    def stock_chance(ticker: str, scan_date: date | None = None) -> StockChanceResponse:
        """Return what the chance of gain of a stock is made of, by default in the latest scan."""
        name = canonical_ticker(ticker)
        with closing(AppStore(settings.storage.app_db)) as scans:
            run = scans.find_run(scan_date)
            if run is None:
                raise HTTPException(404, no_scan_text(scans, scan_date))
            if not scans.is_rated(run.id, name):
                raise HTTPException(404, f"{name} is not rated in the scan of {run.scan_date}.")
            chance = scans.stock_chance(run.id, name)
            passes = scans.passes_filters(run.id, name)
        with closing(ChanceStore(settings.storage.app_db)) as models:
            model = models.newest(run.preset) if chance is None else models.model(chance.model_id)
        return convert_chance.stock_chance_response(
            name, run.scan_date, chance, model, settings, passes_filters=passes
        )

    @router.get("/plans", responses=_NOT_FOUND)
    def plan_tests() -> PlansResponse:
        """Return how the plans of the strategies did on past prices, overall and per year."""
        try:
            tests = newest_plan_tests(settings)
        except PlanError as error:
            raise HTTPException(404, str(error)) from error
        return convert_plans.plans_response(tests)

    @router.get("/stocks/{ticker}/plans", responses=_NOT_FOUND)
    def plans_of_stock(ticker: str) -> StockPlansResponse:
        """Return how to act on a stock by the rules of each strategy, as of the newest scan."""
        try:
            plans = stock_plans(canonical_ticker(ticker), settings)
        except PlanError as error:
            raise HTTPException(404, str(error)) from error
        try:
            tests, no_test = newest_plan_tests(settings).tests, None
        except PlanError as error:
            tests, no_test = {}, str(error)
        return convert_plans.stock_plans_response(plans, tests, no_test, settings)

    @router.get("/stocks/{ticker}/check")
    def newest_check(ticker: str) -> StoredCheckResponse:
        """Return the newest stored check of a stock, or that there is none. Downloads nothing."""
        name = canonical_ticker(ticker)
        return convert_check.stored_check_response(name, stored_check(name, settings), settings)

    # The body is required: a page of another origin cannot send JSON here without being asked
    # for permission first, so it cannot start a check, which may cost money.
    @router.post("/stocks/{ticker}/check", responses={**_NOT_FOUND, 409: {"model": ErrorResponse}})
    def run_check(ticker: str, request: CheckRequest) -> CheckResponse:
        """Check a stock now, or return its stored check if that is recent."""
        try:
            result = check_stock(
                ticker,
                settings,
                check_sources(),
                refresh=request.refresh,
                now=utc_now,
                directory=universe_dir,
            )
        except UnknownTickerError as error:
            raise HTTPException(404, str(error)) from error
        except CheckError as error:
            raise HTTPException(409, str(error)) from error
        return convert_check.check_response(result, settings)

    @router.get("/stocks/{ticker}/history", responses=_NOT_FOUND)
    def history_of_stock(
        ticker: str, limit: Annotated[int, Query(ge=1, le=shown.max_items)] = shown.entries
    ) -> StockHistoryResponse:
        """Return what was logged about a stock and what happened then, newest first."""
        name = canonical_ticker(ticker)
        with closing(HistoryStore(settings.storage.app_db)) as store:
            history = stock_history(store.entries(name), store.outcomes(name), settings, calendar)
        is_known = history or in_latest_scan(name) or stored_check(name, settings) is not None
        if not is_known:
            raise HTTPException(404, f"{name} is neither in the latest scan nor in the log.")
        return convert_history.stock_history_response(name, history, limit, settings)

    @router.get("/track-record")
    def track_record_figures() -> TrackRecordResponse:
        """Return how good the logged outlooks were, beside the base rate."""
        with closing(HistoryStore(settings.storage.app_db)) as store:
            entries, outcomes = store.explained_entries(Track.MAIN), store.outcomes()
        record = track_record(entries, outcomes, settings, calendar)
        return convert_history.track_record_response(record, settings)

    @router.get("/history/outlooks")
    def history_outlooks(
        limit: Annotated[int, Query(ge=1, le=shown.max_items)] = shown.outlooks,
    ) -> LoggedOutlooksResponse:
        """Return the logged outlooks and how they ended, newest first."""
        with closing(HistoryStore(settings.storage.app_db)) as store:
            entries, outcomes = store.explained_entries(Track.MAIN), store.outcomes()
        outlooks = logged_outlooks(entries, outcomes, settings.track_record, calendar)
        return convert_history.outlooks_response(outlooks, limit, settings)

    @router.get("/portfolio")
    def portfolio() -> PortfolioResponse:
        """Return what the user recorded: open and closed positions and the totals."""
        return convert_portfolio.portfolio_response(
            load_portfolio(settings, utc_now()), alerts_by_position(settings), settings
        )

    @router.get("/portfolio/positions/{position_id}", responses=_NOT_FOUND)
    def portfolio_position(position_id: int) -> PositionResponse:
        """Return one position with its transactions, by the id of its first purchase."""
        moment = utc_now()
        found = load_position(position_id, settings, moment)
        if found is None:
            raise HTTPException(404, portfolio_texts.unknown_position_text(position_id))
        return convert_portfolio.position_response(
            found, alerts_by_position(settings), local_day(moment), settings
        )

    # Like the start of a check, these need a JSON body or a method that no page of another origin
    # can send without asking first.
    @router.post("/portfolio/transactions", status_code=201, responses=_REFUSED)
    def add_transaction(request: TransactionRequest) -> RecordedTransactionResponse:
        """Record a purchase or a sale that the user made. Nothing is bought or sold here."""
        moment = utc_now()
        try:
            recorded = record_transaction(
                request.ticker,
                request.kind,
                convert_portfolio.transaction_form(request),
                settings,
                moment,
                strategy=request.strategy,
                directory=universe_dir,
            )
        except TransactionError as error:
            raise _refusal(error) from error
        check_after_change(recorded.entry.transaction.ticker, settings, moment)
        return convert_portfolio.recorded_response(recorded.entry, recorded.snapshot, settings)

    @router.put("/portfolio/transactions/{transaction_id}", responses=_REFUSED)
    def edit_transaction(
        transaction_id: int, request: TransactionValues
    ) -> RecordedTransactionResponse:
        """Correct a recorded transaction. Its stock, its kind and the snapshot stay."""
        form = convert_portfolio.transaction_form(request)
        try:
            recorded = change_transaction(transaction_id, form, settings, utc_now())
        except TransactionError as error:
            raise _refusal(error) from error
        check_after_change(recorded.entry.transaction.ticker, settings, utc_now())
        return convert_portfolio.recorded_response(recorded.entry, recorded.snapshot, settings)

    @router.delete(
        "/portfolio/transactions/{transaction_id}",
        status_code=204,
        responses={code: _REFUSED[code] for code in (404, 409)},
    )
    def remove_transaction(transaction_id: int) -> None:
        """Delete a recorded transaction, with the snapshot of a purchase, for good."""
        try:
            deleted = delete_transaction(transaction_id, settings)
        except TransactionError as error:
            raise _refusal(error) from error
        check_after_change(deleted.ticker, settings, utc_now())

    @router.put(
        "/portfolio/splits/{ticker}/{day}",
        responses={code: _REFUSED[code] for code in (404, 409)},
    )
    def edit_split(ticker: str, day: date, request: SplitDecision) -> SplitOut:
        """Store whether a split changed the number of the user's shares."""
        try:
            split = decide_split(ticker, day, request.applied, settings, utc_now())
        except TransactionError as error:
            raise _refusal(error) from error
        check_after_change(canonical_ticker(ticker), settings, utc_now())
        return convert_portfolio.split_response(split)

    @router.get("/portfolio/prefill/{ticker}", responses=_NOT_FOUND)
    def portfolio_prefill(ticker: str) -> PortfolioPrefillResponse:
        """Return what the forms for a purchase and a sale of a stock start with."""
        try:
            prefill = load_prefill(ticker, settings, utc_now(), universe_dir)
        except TransactionError as error:
            raise _refusal(error) from error
        return convert_portfolio.prefill_response(prefill)

    @router.get("/portfolio/export/transactions.csv", response_class=CsvResponse)
    def export_transactions() -> CsvResponse:
        """Return all transactions, as typed and in today's shares."""
        entries = load_adjusted_transactions(settings)
        content = transactions_csv(entries, settings.portfolio.share_decimals)
        return _csv_file(TRANSACTIONS_FILE, content)

    @router.get("/portfolio/export/positions.csv", response_class=CsvResponse)
    def export_positions() -> CsvResponse:
        """Return all positions with their figures."""
        view = load_portfolio(settings, utc_now())
        content = positions_csv(
            view, settings.universe.benchmark, settings.portfolio.share_decimals
        )
        return _csv_file(POSITIONS_FILE, content)

    @router.get("/alerts")
    def alerts() -> AlertsResponse:
        """Return the current alerts for the held stocks, as of the last check."""
        return convert_alerts.alerts_response(current_alerts(settings), settings)

    @router.get("/alerts/count")
    def alert_count() -> AlertCountsResponse:
        """Return how many current alerts are not marked as seen. Cheap enough for every page."""
        return convert_alerts.counts_response(unseen_counts(settings))

    @router.get("/alerts/log")
    def logged_alerts() -> AlertLogResponse:
        """Return all alerts, also those that are over, with what the price did after them."""
        return convert_alerts.log_response(alert_log(settings, utc_now()), settings)

    @router.put("/alerts/seen")
    def see_all_alerts() -> AlertCountsResponse:
        """Mark all current alerts as seen."""
        mark_all_seen(settings, utc_now())
        return convert_alerts.counts_response(unseen_counts(settings))

    @router.put("/alerts/{alert_id}/seen", responses=_NOT_FOUND)
    def see_alert(alert_id: int) -> AlertCountsResponse:
        """Mark an alert as seen."""
        try:
            mark_seen(alert_id, settings, utc_now())
        except UnknownAlertError as error:
            raise HTTPException(404, str(error)) from error
        return convert_alerts.counts_response(unseen_counts(settings))

    @router.delete("/alerts/{alert_id}/seen", responses=_NOT_FOUND)
    def unsee_alert(alert_id: int) -> AlertCountsResponse:
        """Take the mark of an alert away."""
        try:
            mark_unseen(alert_id, settings)
        except UnknownAlertError as error:
            raise HTTPException(404, str(error)) from error
        return convert_alerts.counts_response(unseen_counts(settings))

    # Held while this server makes a review, so that a page loaded meanwhile can say so.
    reviewing = Lock()

    def learned(message: str | None = None) -> LearningResponse:
        view = learning_view(settings, utc_now())
        return convert_learning.learning_response(
            view, settings, message, review_running=reviewing.locked()
        )

    @router.get("/learning")
    def learning() -> LearningResponse:
        """Return the newest review of the results and what was approved so far."""
        return learned()

    @router.get("/learning/count")
    def waiting_proposals() -> LearningCountResponse:
        """Return how many proposals wait for the user. Cheap enough for every page."""
        return LearningCountResponse(waiting=waiting_count(settings))

    # All of these need a JSON body, or a method that no page of another origin can send without
    # asking first.
    @router.post("/learning/review", responses={409: {"model": ErrorResponse}})
    def review(request: LearningRequest) -> LearningResponse:
        """Review the results now. It takes about a minute and applies nothing."""
        if not reviewing.acquire(blocking=False):
            raise HTTPException(409, REVIEW_GOING_ON_TEXT)
        try:
            made = review_results(settings, check_sources().model, directory=universe_dir)
        except LockHeldError as error:
            raise HTTPException(409, REVIEW_RUNNING_TEXT) from error
        except ScanError as error:
            raise HTTPException(409, f"No review: {error}.") from error
        finally:
            reviewing.release()
        return learned(review_stored_text(made))

    @router.post("/learning/proposals/{proposal_id}/approve", responses=_UNDECIDED)
    def approve_proposal(proposal_id: int, request: LearningRequest) -> LearningResponse:
        """Approve a proposal, which puts it into effect."""
        try:
            return learned(approve(proposal_id, settings, utc_now()))
        except DecisionError as error:
            raise _undecided(error) from error

    @router.post("/learning/proposals/{proposal_id}/reject", responses=_UNDECIDED)
    def reject_proposal(proposal_id: int, request: LearningRequest) -> LearningResponse:
        """Reject a proposal. Nothing else changes."""
        try:
            return learned(reject(proposal_id, settings, utc_now()))
        except DecisionError as error:
            raise _undecided(error) from error

    @router.delete("/learning/lessons/{lesson_id}", responses=_UNDECIDED)
    def delete_lesson(lesson_id: int) -> LearningResponse:
        """Remove an approved lesson, so that the AI model is no longer given it."""
        try:
            return learned(remove_lesson(lesson_id, settings, utc_now()))
        except DecisionError as error:
            raise _undecided(error) from error

    @router.post("/learning/weights/{version}/undo", responses=_UNDECIDED)
    def undo_change(version: int, request: LearningRequest) -> LearningResponse:
        """Take back an approved change of a weight."""
        try:
            return learned(undo_weight(version, settings, utc_now()))
        except DecisionError as error:
            raise _undecided(error) from error

    @router.get("/company/status")
    def company_status() -> CompanyStatusResponse:
        """Return how complete and how old the stored company figures are."""
        members = preset_members(settings.universe, directory=universe_dir)["ticker"]
        with closing(CompanyStore(settings.storage.app_db)) as store:
            coverage = figures_coverage(store, members, settings, utc_now())
        return convert.company_status_response(coverage, company_key_problem(), settings)

    @router.get("/{path:path}", include_in_schema=False)
    def unknown_endpoint(path: str) -> None:
        """Keep unknown API addresses from falling through to the web app."""
        raise HTTPException(404, f"There is no /api/{path}.")

    return router
