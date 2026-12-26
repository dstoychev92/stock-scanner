"""The daily pipeline, from the prices to the company profiles; `PHASE_NAMES` has its steps.

Used by the command line and by the web app's background job.
"""

import logging
from collections.abc import Callable, Collection, Mapping, Sequence
from contextlib import closing
from dataclasses import dataclass, field, replace
from datetime import date, datetime
from enum import StrEnum
from pathlib import Path
from typing import NamedTuple

from stock_scanner.alerts.evaluate import AlertReport, check_alerts, has_current_alerts
from stock_scanner.alerts.notify import NotifierFactory, notify_about
from stock_scanner.alerts.texts import CHECK_FAILED_TEXT, check_failed_text
from stock_scanner.analysis import PriceAnalysis, UniverseAnalysis, analyse_universe
from stock_scanner.api_keys import ApiKeyError, read_api_key
from stock_scanner.backtest.result import BacktestResult
from stock_scanner.backtest.run import run_backtest
from stock_scanner.chance.fit import ChanceModel, fit_model, has_enough_history, is_due, is_usable
from stock_scanner.chance.score import DayFeatures, StockChance, day_features, rate_chances
from stock_scanner.chance.texts import chance_failed_text
from stock_scanner.company.earnings import next_earnings
from stock_scanner.company.enrich import enrich_stocks, stocks_to_enrich, stocks_to_explain
from stock_scanner.company.finnhub_provider import KEY_NAME, FinnhubProvider
from stock_scanner.company.identity import stock_identity
from stock_scanner.company.overview import figures_coverage, scan_quality
from stock_scanner.company.profile_provider import CompanyProfileProvider
from stock_scanner.company.profiles import profile_coverage, refresh_profiles
from stock_scanner.company.provider import CompanyDataProvider
from stock_scanner.company.refresh import Clock, refresh_figures, utc_now
from stock_scanner.company.texts import (
    enrich_notice,
    no_key_text,
    profiles_failed_text,
    refresh_notice,
)
from stock_scanner.company.yahoo_profile import YahooProfileProvider
from stock_scanner.config import Settings
from stock_scanner.explain.report import ExplainReport
from stock_scanner.explain.run import explain_stocks
from stock_scanner.explain.selection import ModelFactory, SelectedModel
from stock_scanner.explain.texts import explain_notice, no_model_key_text
from stock_scanner.history.entry import Track
from stock_scanner.history.fill import FillReport, awaited_outcomes, fill_outcomes
from stock_scanner.history.outcomes import DueOutcome
from stock_scanner.history.record import LogReport, log_scan
from stock_scanner.history.texts import exclusion_text, log_failed_text, outcomes_failed_text
from stock_scanner.learning.in_effect import guidance_in_effect, settings_in_effect
from stock_scanner.learning.parts import BacktestParts, backtest_parts
from stock_scanner.learning.review import Review
from stock_scanner.learning.run import review_is_due, store_review
from stock_scanner.learning.texts import review_failed_text
from stock_scanner.locks import PIPELINE_LOCK, file_lock
from stock_scanner.market_calendar import MarketCalendar
from stock_scanner.plans.backtest import PlanBacktest
from stock_scanner.plans.run import run_plan_tests
from stock_scanner.plans.texts import plan_tests_failed_text
from stock_scanner.portfolio.held import HeldStocks, held_stocks
from stock_scanner.prices.provider import PriceProvider
from stock_scanner.prices.store import PriceStore
from stock_scanner.prices.updater import ProgressCallback, UpdateReport, update_prices
from stock_scanner.prices.yfinance_provider import YFinanceProvider
from stock_scanner.scan import (
    ScanResult,
    change_date,
    rate_scan,
    run_scan,
    with_chances,
    with_earnings,
)
from stock_scanner.storage.app_store import AppStore
from stock_scanner.storage.chance_store import ChanceStore
from stock_scanner.storage.company_store import CompanyStore
from stock_scanner.storage.explanation_store import ExplanationStore
from stock_scanner.storage.history_store import HistoryStore
from stock_scanner.storage.plan_store import PlanStore
from stock_scanner.storage.profile_store import ProfileStore
from stock_scanner.strategies import Strategy
from stock_scanner.texts import PORTFOLIO_FAILED_TEXT, broken_records_text, held_not_rated_text
from stock_scanner.track_record.chances import ChanceScoring, chance_scoring
from stock_scanner.universe import UNIVERSE_DIR, preset_members, unique_tickers
from stock_scanner.unranked import OutsideStock, add_unranked

logger = logging.getLogger(__name__)

CompanyProviderFactory = Callable[[Settings], CompanyDataProvider]
ProfileProviderFactory = Callable[[Settings], CompanyProfileProvider]


class JobPhase(StrEnum):
    """What a running pipeline is doing, in this order."""

    UPDATING_PRICES = "updating_prices"
    SCANNING = "scanning"
    ENRICHING = "enriching"
    BACKTESTING = "backtesting"
    TESTING_PLANS = "testing_plans"
    FITTING_CHANCE = "fitting_chance"
    REFRESHING_FIGURES = "refreshing_figures"
    RATING_AGAIN = "rating_again"
    FILLING_OUTCOMES = "filling_outcomes"
    EXPLAINING = "explaining"
    RECORDING_HISTORY = "recording_history"
    REVIEWING = "reviewing"
    CHECKING_ALERTS = "checking_alerts"
    REFRESHING_PROFILES = "refreshing_profiles"


PHASE_NAMES: dict[JobPhase, str] = {
    JobPhase.UPDATING_PRICES: "Updating prices",
    JobPhase.SCANNING: "Rating all stocks",
    JobPhase.ENRICHING: "Downloading earnings dates and news",
    JobPhase.BACKTESTING: "Testing past signals",
    JobPhase.TESTING_PLANS: "Testing the plans on past prices",
    JobPhase.FITTING_CHANCE: "Fitting and checking the model of the chance",
    JobPhase.REFRESHING_FIGURES: "Downloading company figures",
    JobPhase.RATING_AGAIN: "Rating again with the new figures",
    JobPhase.FILLING_OUTCOMES: "Filling in what happened since",
    JobPhase.EXPLAINING: "Writing explanations",
    JobPhase.RECORDING_HISTORY: "Recording the history",
    JobPhase.REVIEWING: "Reviewing the results",
    JobPhase.CHECKING_ALERTS: "Checking your stocks for alerts",
    JobPhase.REFRESHING_PROFILES: "Downloading company profiles",
}


class PipelineObserver:
    """Is told what a run of the pipeline is doing. Override what is of interest."""

    def phase_started(self, phase: JobPhase) -> None:
        """A phase starts; phases with nothing to do are left out."""

    def progress(self, done: int, total: int) -> None:
        """So many of the stocks of the current phase are done."""

    def prices_updated(self, report: UpdateReport) -> None:
        """The price update has ended."""

    def scan_stored(self, run_id: int, scan: ScanResult) -> None:
        """A scan was stored; a run can store a second one with new company figures."""

    def backtest_stored(self, run_id: int) -> None:
        """The backtest was stored."""

    def plans_tested(self, tests: Mapping[Strategy, PlanBacktest]) -> None:
        """The test of the plans was stored with the backtest."""

    def noticed(self, notice: str) -> None:
        """Company data, explanations or the history were skipped or failed; in plain words."""


@dataclass(frozen=True)
class PipelineResult:
    """What one run of the pipeline did.

    Attributes:
        run_id: Id of the scan that was stored last.
        scan: That scan.
        backtest_run_id: Id of the stored backtest.
        backtest: The backtest itself, as of the scan date.
        plan_tests: The test of the plans by strategy, stored with the backtest; None if it failed.
        update: The report of the price update; None if the run had none.
        notices: What was skipped or failed in the company phases, with the explanations and
            with the history, in plain words.
        explanations: The report on the explanations; None if the run wrote none.
        outcomes: The outcomes of earlier entries that were filled in; None if that failed.
        logged: What was added to the history log; None if that failed.
        review: The review of the results; None if none was due, or if it failed.
        alerts: What the check of the alerts found; None if it failed, or if no stock is held.
    """

    run_id: int
    scan: ScanResult
    backtest_run_id: int
    backtest: BacktestResult
    plan_tests: Mapping[Strategy, PlanBacktest] | None
    update: UpdateReport | None
    notices: list[str] = field(default_factory=list)
    explanations: ExplainReport | None = None
    outcomes: FillReport | None = None
    logged: LogReport | None = None
    review: Review | None = None
    alerts: AlertReport | None = None


def run_pipeline(
    settings: Settings,
    provider: PriceProvider | None,
    *,
    company: CompanyProviderFactory | None = None,
    profiles: ProfileProviderFactory | None = None,
    explain: ModelFactory | None = None,
    notifier: NotifierFactory | None = None,
    preset: str | None = None,
    directory: Path = UNIVERSE_DIR,
    observer: PipelineObserver | None = None,
    now: Clock = utc_now,
) -> PipelineResult:
    """Update the prices of a preset, scan and backtest it, and store the results.

    After an unsuccessful update the cached prices are still worth a scan: its date
    says how old they are, and `PipelineResult.update` tells what went wrong. Problems with
    the company data, the explanations or the history never stop a run either; they become
    notices.

    The scan is stored before the long download of company figures. If that brings new
    figures, the same signs are combined with them and stored as a second scan. So it is
    on a day on which the model of the chance of gain is fitted again: until then the scan shows
    the chances by the model before, if that can still be used.
    The explanations are about the final scan. Outcomes are filled in before them, because an
    explanation is given those of the earlier entries: filled in afterwards, they would change
    its input, and a second run of the day would pay for it again. The history log comes after
    them, because it records all of this. The company profiles come last: nothing else uses them,
    so nothing has to wait for their first download, which takes long too.

    Every `[learning] review_days` days a run reviews the results after the history log. It only
    proposes: the ratings of a run are made with the weights that the user has approved by its
    start (`settings_in_effect`), and no run changes them.

    The alerts for held stocks are checked after that, against the final scan. The user
    is told about new ones outside the app if there is a notifier.

    The run holds `PIPELINE_LOCK` until everything but the profiles is stored. A check on demand is
    refused that long, because it reads what the run changes. It can go on beside the download of
    the profiles, which changes nothing else.

    The stocks that the user holds are part of every run: rated, explained and logged, also outside
    the preset. They change nothing about the other stocks and enter no statistic (`unranked.py`).

    The databases are opened and closed here, so this can run in any thread.

    Args:
        settings: Application settings, without the approved weights.
        provider: The price source; None to use the cached prices as they are.
        company: Creates the source of company data; None to download none.
        profiles: Creates the source of company profiles; None to download none.
        explain: Creates the writer of the explanations; None to write none.
        notifier: Creates what tells the user about new alerts; None to tell nobody.
        preset: Preset name; the configured one if omitted.
        directory: Folder with the member lists.
        observer: Is told how the run goes on.
        now: Returns the current time.

    Raises:
        ScanError: If the cache does not hold what a scan needs.
    """
    # Waits for a check on demand that is downloading, which takes seconds.
    with file_lock(settings.storage.lock_dir / PIPELINE_LOCK, shared=True):
        run = _PipelineRun(
            settings_in_effect(settings), preset, directory, observer or PipelineObserver(), now
        )
        result = run.run(provider, company, explain, notifier)
    if profiles is None:
        return result
    return replace(result, notices=[*result.notices, *run.refresh_profiles(profiles)])


class _PipelineRun:
    """One run of the pipeline: its phases, and what they share."""

    def __init__(
        self,
        settings: Settings,
        preset: str | None,
        directory: Path,
        observer: PipelineObserver,
        now: Clock,
    ) -> None:
        self._settings = settings
        self._preset = preset
        self._directory = directory
        self._observer = observer
        self._now = now
        self._notices: list[str] = []
        self._sectors: dict[str, str] = {}
        self._changes_from: date | None = None
        self._held = HeldStocks()
        # The sectors of the held stocks outside the preset, in which their quality is ranked.
        self._outside: dict[str, str] = {}

    def run(
        self,
        prices: PriceProvider | None,
        company: CompanyProviderFactory | None,
        explain: ModelFactory | None,
        notifier: NotifierFactory | None,
    ) -> PipelineResult:
        """Do everything but the download of the company profiles."""
        self._held = self._held_stocks()
        update = None if prices is None else self._update_prices(prices)
        self._observer.phase_started(JobPhase.SCANNING)
        analysis = _analyse(self._settings, self._preset, self._directory)
        self._sectors = analysis.members["sector"].to_dict()
        self._changes_from = change_date(analysis, self._settings)
        scan, others = self._add_held(run_scan(analysis, self._settings), analysis)
        chance = _Chance(analysis, others, self._settings, self._now())
        if chance.model is not None:
            scan = with_chances(scan, chance.of_stocks(chance.model))
        scan = self._rate(scan)

        source = None if company is None else self._company_provider(company)
        if source is not None and not self._enrich(scan, source):
            source = None
        scan, run_id = self._store(scan)

        self._observer.phase_started(JobPhase.BACKTESTING)
        backtest = run_backtest(analysis, self._settings)
        with closing(AppStore(self._settings.storage.app_db)) as store:
            backtest_run_id = store.save_backtest(backtest)
        self._observer.backtest_stored(backtest_run_id)
        plan_tests = self._test_plans(analysis, backtest_run_id)
        if chance.is_due and (model := self._fit_chance(analysis)) is not None:
            scan, run_id = self._store(with_chances(scan, chance.of_stocks(model)))
        parts = self._measure_parts(analysis)
        # Nothing below needs the prices, and they take more than a gigabyte.
        del analysis, chance, others

        if source is not None and self._refresh_figures(source):
            self._observer.phase_started(JobPhase.RATING_AGAIN)
            scan, run_id = self._store(self._rate(scan))
        outcomes = self._fill_outcomes()
        explanations = None if explain is None else self._explain(scan, backtest, explain)
        logged = self._log(scan, run_id)
        review = None if parts is None else self._review(parts, explain)
        alerts = self._check_alerts(notifier)
        return PipelineResult(
            run_id=run_id,
            scan=scan,
            backtest_run_id=backtest_run_id,
            backtest=backtest,
            plan_tests=plan_tests,
            update=update,
            notices=list(self._notices),
            explanations=explanations,
            outcomes=outcomes,
            logged=logged,
            review=review,
            alerts=alerts,
        )

    def _measure_parts(self, analysis: UniverseAnalysis) -> BacktestParts | None:
        """Measure the parts of the ratings on past prices if a review is due; else None.

        The review itself comes after the history log, when the prices are no longer in memory.
        """
        try:
            if not review_is_due(self._settings, self._now()):
                return None
            return backtest_parts(analysis, self._settings)
        except Exception as error:
            self._review_failed(error)
            return None

    def _review(self, parts: BacktestParts, explain: ModelFactory | None) -> Review | None:
        """Review the results and store the review with its proposals; None if that failed."""
        self._observer.phase_started(JobPhase.REVIEWING)
        try:
            return store_review(self._settings, parts, explain, self._now())
        except Exception as error:
            self._review_failed(error)
            return None

    def _review_failed(self, error: Exception) -> None:
        # Everything else of the run is stored, and the next run tries again.
        logger.exception("The review failed")
        self._notice(review_failed_text(_reason(error)))

    def _check_alerts(self, notifier: NotifierFactory | None) -> AlertReport | None:
        """Check the held stocks for alerts and tell the user; None if there is nothing to check."""
        settings = self._settings
        try:
            # Alerts of stocks that were sold in the meantime still have to be ended.
            if not (self._held.since or self._held.broken or has_current_alerts(settings)):
                return None
            self._observer.phase_started(JobPhase.CHECKING_ALERTS)
            report = check_alerts(settings, self._now())
            if report.failed:
                self._notice(check_failed_text(report.failed))
            channel = None if notifier is None else notifier(settings)
            if channel is not None:
                notify_about(report.new, channel, settings)
        except Exception as error:
            # Only the kind of error: its text could quote what the user recorded.
            logger.error("checking the alerts failed: %s", type(error).__name__)
            self._notice(CHECK_FAILED_TEXT)
            return None
        return report

    def refresh_profiles(self, factory: ProfileProviderFactory) -> list[str]:
        """Download the company profiles that are due, after `run`; return the new notices."""
        settings = self._settings
        members = [*self._sectors, *self._outside]
        try:
            with closing(ProfileStore(settings.storage.app_db)) as store:
                if profile_coverage(store, members, settings, self._now()).due == 0:
                    return []
                self._observer.phase_started(JobPhase.REFRESHING_PROFILES)
                report = refresh_profiles(
                    members,
                    factory(settings),
                    store,
                    settings.company,
                    now=self._now,
                    on_progress=self._observer.progress,
                )
            notice = refresh_notice(report, "company profiles")
        except Exception as error:
            # Everything that matters is stored by now.
            logger.exception("Downloading company profiles failed")
            notice = profiles_failed_text(_reason(error))
        self._notice(notice)
        return [] if notice is None else [notice]

    def _update_prices(self, provider: PriceProvider) -> UpdateReport:
        self._observer.phase_started(JobPhase.UPDATING_PRICES)
        members = preset_tickers(self._settings, self._preset, directory=self._directory)
        # A logged stock can have left the preset, and its outcomes still need prices.
        waiting = [entry.ticker for entry in awaited_history(self._settings)]
        tickers = unique_tickers([*members, *self._held.since, *waiting])
        update = update_price_cache(self._settings, provider, tickers, self._observer.progress)
        self._observer.prices_updated(update)
        return update

    def _held_stocks(self) -> HeldStocks:
        """Return the stocks that the user holds; none if that cannot be found out."""
        try:
            held = held_stocks(self._settings)
        except Exception as error:
            # Only the kind of error: its text could quote what the user recorded.
            logger.error("reading the portfolio failed: %s", type(error).__name__)
            self._notice(PORTFOLIO_FAILED_TEXT)
            return HeldStocks()
        for ticker in held.broken:
            self._notice(broken_records_text(ticker))
        return held

    def _add_held(
        self, scan: ScanResult, analysis: UniverseAnalysis
    ) -> tuple[ScanResult, Sequence[PriceAnalysis]]:
        """Rate the held stocks that the scan does not rank.

        Returns:
            The scan with them, and the analyses of those that can have a chance of gain.
        """
        held = self._held.since
        if not held:
            return scan, ()
        settings = self._settings
        outside = []
        with closing(PriceStore(settings.storage.price_db)) as prices:
            for ticker in held:
                if ticker in self._sectors:
                    continue
                identity = stock_identity(ticker, settings, scan.preset, self._directory)
                self._outside[ticker] = identity.ranked_sector
                outside.append(OutsideStock(ticker, identity, prices.load_bars(ticker)))
        scan, analyses = add_unranked(scan, analysis, held, outside, settings)
        for stock in scan.excluded:
            if stock.ticker in held:
                reasons = [exclusion_text(reason) for reason in stock.reasons]
                self._notice(held_not_rated_text(stock.ticker, reasons))
        return scan, analyses

    def _rate(self, scan: ScanResult) -> ScanResult:
        """Combine the signs of a scan with the company figures stored by now."""
        moment = self._now()
        with closing(CompanyStore(self._settings.storage.app_db)) as store:
            quality = scan_quality(
                store,
                self._sectors,
                self._settings,
                moment,
                self._changes_from,
                outside=self._outside,
            )
        return rate_scan(scan, quality, self._settings.strategies, moment)

    def _store(self, scan: ScanResult) -> tuple[ScanResult, int]:
        """Add the earnings dates known by now to a scan and store it."""
        settings = self._settings
        with closing(CompanyStore(settings.storage.app_db)) as store:
            earnings = next_earnings(
                store,
                [row.ticker for row in scan.rated],
                scan.scan_date,
                settings.scan,
                MarketCalendar(settings.market),
            )
        scan = with_earnings(scan, earnings)
        with closing(AppStore(settings.storage.app_db)) as store:
            run_id = store.save_scan(scan)
        self._observer.scan_stored(run_id, scan)
        return scan, run_id

    def _test_plans(
        self, analysis: UniverseAnalysis, backtest_run_id: int
    ) -> Mapping[Strategy, PlanBacktest] | None:
        """Test the plans and store the result with the backtest; None if that failed."""
        self._observer.phase_started(JobPhase.TESTING_PLANS)
        try:
            tests = store_plan_tests(self._settings, analysis, backtest_run_id)
        except Exception as error:
            # The scan and the backtest are stored and worth showing without it.
            logger.exception("Testing the plans failed")
            self._notice(plan_tests_failed_text(_reason(error)))
            return None
        self._observer.plans_tested(tests)
        return tests

    def _fit_chance(self, analysis: UniverseAnalysis) -> ChanceModel | None:
        """Fit the model of the chance of gain again and store it; None if that failed."""
        self._observer.phase_started(JobPhase.FITTING_CHANCE)
        try:
            return store_model(self._settings, fit_model(analysis, self._settings, self._now()))
        except Exception as error:
            # The scan is stored and has the chances of the model before, if there is one.
            logger.exception("Fitting the chance of gain failed")
            self._notice(chance_failed_text(_reason(error)))
            return None

    def _company_provider(self, company: CompanyProviderFactory) -> CompanyDataProvider | None:
        try:
            return company(self._settings)
        except ApiKeyError as error:
            self._notice(no_key_text(str(error)))
            return None

    def _enrich(self, scan: ScanResult, provider: CompanyDataProvider) -> bool:
        """Download earnings dates and news of held and top stocks; return whether to go on."""
        self._observer.phase_started(JobPhase.ENRICHING)
        settings = self._settings.company
        with closing(CompanyStore(self._settings.storage.app_db)) as store:
            report = enrich_stocks(
                stocks_to_enrich(scan, settings.enrich.top, self._held.since),
                provider,
                store,
                settings,
                now=self._now,
                on_progress=self._observer.progress,
            )
        self._notice(enrich_notice(report))
        return report.abort_reason is None

    def _refresh_figures(self, provider: CompanyDataProvider) -> bool:
        """Download the company figures that are due; return whether there are new ones."""
        settings = self._settings
        members = [*self._sectors, *self._outside]
        with closing(CompanyStore(settings.storage.app_db)) as store:
            if figures_coverage(store, members, settings, self._now()).due == 0:
                return False
            self._observer.phase_started(JobPhase.REFRESHING_FIGURES)
            report = refresh_figures(
                members,
                provider,
                store,
                settings.company,
                now=self._now,
                on_progress=self._observer.progress,
            )
        self._notice(refresh_notice(report))
        return report.fetched > 0

    def _explain(
        self, scan: ScanResult, backtest: BacktestResult, factory: ModelFactory
    ) -> ExplainReport | None:
        """Write the explanations of held and top stocks; None if they are off or have no key."""
        try:
            model = factory(self._settings)
        except ApiKeyError as error:
            self._notice(no_model_key_text(str(error)))
            return None
        if model is None:
            return None
        self._observer.phase_started(JobPhase.EXPLAINING)
        held = self._held.since
        tickers = stocks_to_explain(scan, self._settings.company.enrich.top, held)
        report = explain_scan(
            self._settings,
            tickers,
            scan,
            backtest,
            model,
            held=held,
            now=self._now,
            on_progress=self._observer.progress,
        )
        self._notice(explain_notice(report))
        return report

    def _fill_outcomes(self) -> FillReport | None:
        """Fill in the outcomes of earlier entries that the prices decide by now."""
        try:
            awaited = awaited_history(self._settings)
            if not awaited:
                return FillReport(known=0, unavailable=0)
            self._observer.phase_started(JobPhase.FILLING_OUTCOMES)
            return fill_history(self._settings, awaited, now=self._now)
        except Exception as error:
            # The scan is stored and worth showing, whatever went wrong here.
            logger.exception("Filling in outcomes failed")
            self._notice(outcomes_failed_text(_reason(error)))
            return None

    def _log(self, scan: ScanResult, run_id: int) -> LogReport | None:
        """Add the results of this run to the history log."""
        self._observer.phase_started(JobPhase.RECORDING_HISTORY)
        try:
            return record_history(
                self._settings, scan, run_id, held=self._held.since, now=self._now
            )
        except Exception as error:
            logger.exception("Writing the history log failed")
            self._notice(log_failed_text(_reason(error)))
            return None

    def _notice(self, notice: str | None) -> None:
        if notice is not None:
            self._notices.append(notice)
            self._observer.noticed(notice)


class _Chance:
    """What a run needs for the chance of gain: the stored model, and the stocks of the day."""

    def __init__(
        self,
        analysis: UniverseAnalysis,
        others: Sequence[PriceAnalysis],
        settings: Settings,
        moment: datetime,
    ) -> None:
        """Read the stored model and prepare the stocks.

        Args:
            analysis: The analysis of the preset.
            others: Those of the stocks outside it. The model is applied to them, never fitted.
            settings: Application settings.
            moment: When the run is.
        """
        with closing(ChanceStore(settings.storage.app_db)) as store:
            newest = store.newest(analysis.preset)
        self._settings = settings
        self.model = newest if is_usable(newest, analysis.preset, settings) else None
        # A cache that is still too short is no failure: there is no chance of gain yet.
        self.is_due = is_due(newest, analysis.preset, settings, moment) and has_enough_history(
            analysis, settings
        )
        self._features: list[DayFeatures] = []
        if self.model is not None or self.is_due:
            market = analysis.conditions["score"]
            self._features = [day_features(own, market, settings) for own in (analysis, *others)]

    def of_stocks(self, model: ChanceModel) -> Mapping[str, StockChance]:
        """Return the chance of gain of the stocks of the day by a model."""
        chances: dict[str, StockChance] = {}
        for features in self._features:
            chances.update(rate_chances(features, model, self._settings.chance))
        return chances


def _reason(error: Exception) -> str:
    return str(error) or type(error).__name__


def awaited_history(settings: Settings) -> list[DueOutcome]:
    """Return every outcome that the history log still waits for."""
    with closing(HistoryStore(settings.storage.app_db)) as store:
        return awaited_outcomes(store, settings, MarketCalendar(settings.market))


def fill_history(
    settings: Settings, awaited: Sequence[DueOutcome], *, now: Clock = utc_now
) -> FillReport:
    """Store the awaited outcomes that the cached prices decide; see `fill_outcomes`."""
    with (
        closing(HistoryStore(settings.storage.app_db)) as store,
        closing(PriceStore(settings.storage.price_db)) as prices,
    ):
        calendar = MarketCalendar(settings.market)
        return fill_outcomes(awaited, store, prices, settings, calendar, now())


def record_history(
    settings: Settings,
    scan: ScanResult,
    run_id: int,
    *,
    held: Collection[str] = (),
    now: Clock = utc_now,
) -> LogReport:
    """Add a stored scan to the history log; see `log_scan`."""
    path = settings.storage.app_db
    with (
        closing(HistoryStore(path)) as store,
        closing(ExplanationStore(path)) as explanations,
        closing(CompanyStore(path)) as companies,
    ):
        calendar = MarketCalendar(settings.market)
        return log_scan(
            scan, run_id, store, explanations, companies, settings, calendar, held=held, now=now
        )


def explain_scan(
    settings: Settings,
    tickers: Sequence[str],
    scan: ScanResult,
    backtest: BacktestResult,
    model: SelectedModel,
    *,
    held: Mapping[str, date] | None = None,
    now: Clock = utc_now,
    on_progress: ProgressCallback | None = None,
) -> ExplainReport:
    """Write and store the explanations of some stocks of a scan; see `explain_stocks`.

    The model is given the approved lessons and its own record as of the scan date.
    """
    guidance = guidance_in_effect(settings, model.provider, model.model, scan.scan_date)
    with (
        closing(ExplanationStore(settings.storage.app_db)) as store,
        closing(CompanyStore(settings.storage.app_db)) as companies,
        closing(HistoryStore(settings.storage.app_db)) as history,
    ):
        return explain_stocks(
            tickers,
            scan,
            backtest,
            model,
            store,
            companies,
            settings,
            history=history,
            held=held,
            guidance=guidance,
            now=now,
            on_progress=on_progress,
        )


class StoredBacktest(NamedTuple):
    """A backtest and the test of the plans by strategy, with the id they are stored under."""

    run_id: int
    backtest: BacktestResult
    plan_tests: Mapping[Strategy, PlanBacktest]


def backtest_cached_prices(
    settings: Settings, preset: str | None = None, directory: Path = UNIVERSE_DIR
) -> StoredBacktest:
    """Backtest a preset and the plans on the cached prices and store both, without a scan.

    Args:
        settings: Application settings, without the approved weights.
        preset: Preset name; the configured one if omitted.
        directory: Folder with the member lists.

    Raises:
        ScanError: If the cache does not hold what an analysis needs.
    """
    settings = settings_in_effect(settings)
    analysis = _analyse(settings, preset, directory)
    backtest = run_backtest(analysis, settings)
    with closing(AppStore(settings.storage.app_db)) as store:
        run_id = store.save_backtest(backtest)
    return StoredBacktest(run_id, backtest, store_plan_tests(settings, analysis, run_id))


def store_plan_tests(
    settings: Settings, analysis: UniverseAnalysis, backtest_run_id: int
) -> Mapping[Strategy, PlanBacktest]:
    """Test the plans on an analysis, store the result with a backtest and return it."""
    tests = run_plan_tests(analysis, settings)
    with closing(PlanStore(settings.storage.app_db)) as store:
        store.add(backtest_run_id, tests)
    return tests


def store_model(settings: Settings, model: ChanceModel) -> ChanceModel:
    """Store a fitted model of the chance of gain and return it with its id."""
    with closing(ChanceStore(settings.storage.app_db)) as store:
        return store.add(model)


def fit_chance(
    settings: Settings,
    preset: str | None = None,
    directory: Path = UNIVERSE_DIR,
    *,
    now: Clock = utc_now,
) -> ChanceModel:
    """Fit and check the chance of gain on the cached prices and store the model, without a scan.

    Args:
        settings: Application settings.
        preset: Preset name; the configured one if omitted.
        directory: Folder with the member lists.
        now: Returns the current time.

    Raises:
        ScanError: If the cache does not hold what an analysis needs.
        ChanceError: If the history is too short.
    """
    settings = settings_in_effect(settings)
    return store_model(settings, fit_model(_analyse(settings, preset, directory), settings, now()))


def review_results(
    settings: Settings,
    explain: ModelFactory | None,
    preset: str | None = None,
    directory: Path = UNIVERSE_DIR,
    *,
    now: Clock = utc_now,
) -> Review:
    """Review the results now, whether that is due or not, and store the review.

    It reads the prices and the log, so it holds `PIPELINE_LOCK` alone, as a check on demand does.

    Args:
        settings: Application settings, without the approved weights.
        explain: Creates the model that is asked for lessons; None to ask for none.
        preset: Preset name; the configured one if omitted.
        directory: Folder with the member lists.
        now: Returns the current time.

    Raises:
        LockHeldError: If a run of the pipeline, a check or another review is going on.
        ScanError: If the cache does not hold what an analysis needs.
    """
    with file_lock(settings.storage.lock_dir / PIPELINE_LOCK, wait=False):
        settings = settings_in_effect(settings)
        parts = backtest_parts(_analyse(settings, preset, directory), settings)
        return store_review(settings, parts, explain, now())


def score_chances(settings: Settings) -> ChanceScoring:
    """Compare the chances of gain in the history log with what happened since."""
    with (
        closing(HistoryStore(settings.storage.app_db)) as store,
        closing(ChanceStore(settings.storage.app_db)) as models,
    ):
        return chance_scoring(
            store.chance_entries(Track.MAIN),
            store.outcomes(),
            models.as_of_dates(),
            settings,
            MarketCalendar(settings.market),
        )


def _analyse(settings: Settings, preset: str | None, directory: Path) -> UniverseAnalysis:
    with closing(PriceStore(settings.storage.price_db)) as prices:
        return analyse_universe(prices, settings, preset, directory)


def make_price_provider(settings: Settings) -> PriceProvider:
    """Create the price source that the application uses."""
    return YFinanceProvider(settings.prices.yfinance)


def make_company_provider(settings: Settings) -> CompanyDataProvider:
    """Create the source of company data that the application uses.

    Raises:
        ApiKeyError: If its key is not set.
    """
    return FinnhubProvider(settings.company.finnhub, read_api_key(KEY_NAME))


def make_profile_provider(settings: Settings) -> CompanyProfileProvider:
    """Create the source of company profiles that the application uses. It needs no key."""
    return YahooProfileProvider(settings.company.profile, settings.prices.yfinance)


def company_key_problem() -> str | None:
    """Return why the source of company data has no usable key; None if it has one."""
    try:
        read_api_key(KEY_NAME)
    except ApiKeyError as error:
        return str(error)
    return None


def update_price_cache(
    settings: Settings,
    provider: PriceProvider,
    tickers: Sequence[str],
    on_progress: ProgressCallback | None = None,
    target_session: date | None = None,
) -> UpdateReport:
    """Bring the cached prices of the tickers up to a session, the latest closed one if omitted."""
    calendar = MarketCalendar(settings.market)
    with closing(PriceStore(settings.storage.price_db)) as store:
        return update_prices(
            tickers,
            provider,
            store,
            settings.prices,
            target_session or calendar.latest_closed_session(),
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
