"""The endpoints. Each request opens the database it needs in its own thread."""

from contextlib import closing
from datetime import date
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query

from stock_scanner.about import app_version
from stock_scanner.api import convert
from stock_scanner.api.schemas import (
    BacktestResponse,
    ChartResponse,
    CompanyStatusResponse,
    ErrorResponse,
    HealthResponse,
    MetaResponse,
    NewsResponse,
    ScanResponse,
    ScanRunOut,
    ScanRunRequest,
    ScanStatusResponse,
)
from stock_scanner.charts import price_chart
from stock_scanner.company.overview import figures_coverage
from stock_scanner.company.refresh import utc_now
from stock_scanner.config import ChartRangeId, Settings
from stock_scanner.jobs import JobRunningError, PipelineJob
from stock_scanner.pipeline import company_key_problem
from stock_scanner.prices.store import PriceStore
from stock_scanner.storage.app_store import AppStore
from stock_scanner.storage.company_store import CompanyStore
from stock_scanner.universe import canonical_ticker, preset_members

_NOT_FOUND = {404: {"model": ErrorResponse}}


def api_router(settings: Settings, job: PipelineJob, universe_dir: Path) -> APIRouter:
    """Return the endpoints under `/api`.

    Args:
        settings: Application settings.
        job: The runner of the daily pipeline.
        universe_dir: Folder with the member lists.
    """
    router = APIRouter(prefix="/api")

    @router.get("/health")
    def health() -> HealthResponse:
        """Tell that the API is up, and its version."""
        return HealthResponse(status="ok", version=app_version())

    @router.get("/meta")
    def meta() -> MetaResponse:
        """Return names and descriptions for everything the data refers to by id."""
        return convert.meta_response(settings)

    @router.get("/scan/latest", responses=_NOT_FOUND)
    def latest_scan() -> ScanResponse:
        """Return the scan that was stored last."""
        with closing(AppStore(settings.storage.app_db)) as store:
            scan = store.latest_scan()
        if scan is None:
            raise HTTPException(404, "No scan is stored yet.")
        return convert.scan_response(scan, settings)

    @router.get("/scan/by-date/{scan_date}", responses=_NOT_FOUND)
    def scan_by_date(scan_date: date) -> ScanResponse:
        """Return the newest scan of a date."""
        with closing(AppStore(settings.storage.app_db)) as store:
            scan = store.scan_for_date(scan_date)
        if scan is None:
            raise HTTPException(404, f"No scan is stored for {scan_date}.")
        return convert.scan_response(scan, settings)

    @router.get("/scan/runs")
    def scan_runs() -> list[ScanRunOut]:
        """Return all stored scans without their stocks, newest first."""
        with closing(AppStore(settings.storage.app_db)) as store:
            runs = store.scan_runs()
        return [convert.run_response(run) for run in reversed(runs)]

    @router.get("/backtest/latest", responses=_NOT_FOUND)
    def latest_backtest() -> BacktestResponse:
        """Return the statistics of past signals and ratings that were stored last."""
        with closing(AppStore(settings.storage.app_db)) as store:
            result = store.latest_backtest()
        if result is None:
            raise HTTPException(404, "No backtest is stored yet.")
        return convert.backtest_response(result, settings)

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
