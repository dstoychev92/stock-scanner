"""The check of one stock on demand: its steps, and when a stored check is used again.

It downloads what is new about the stock, rates it as of its last finished session, measures how
the price took the news, and lets a model write about that. What needs the whole market comes from
the newest stored scan and backtest, each with its own date.

One check runs at a time, in all threads and processes: a second one for the same stock then finds
the result of the first, and the cost limit cannot be passed by two at once. While the pipeline
changes prices and ratings, a check that has to download is refused. The last phase of the
pipeline, the download of company profiles, changes neither, so a check can run beside it.
"""

import json
import logging
import time
from collections.abc import Iterator, Mapping
from contextlib import closing, contextmanager
from dataclasses import asdict, dataclass, replace
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import pandas as pd

from stock_scanner.analysis import Peers, PriceAnalysis, analyse_stock
from stock_scanner.api_keys import ApiKeyError
from stock_scanner.backtest.result import BacktestResult
from stock_scanner.chance.fit import is_usable
from stock_scanner.chance.score import StockChance, day_features, rate_chances
from stock_scanner.check.answers import checked_check
from stock_scanner.check.inputs import CheckInput, CheckNews, build_check_input, choose_news
from stock_scanner.check.prompt import CHECK_PROMPT_VERSION, check_prompt
from stock_scanner.check.reaction import Reaction, by_news_session, measure_reaction
from stock_scanner.check.result import (
    Author,
    CheckedLevel,
    CheckedNews,
    CheckedRating,
    CheckedStock,
    CheckOrigin,
    CheckResult,
    CheckState,
    LatestQuote,
    StockCheck,
)
from stock_scanner.check.schema import check_schema
from stock_scanner.check.texts import (
    NO_SCAN_TEXT,
    NO_TICKER_TEXT,
    OLD_SCAN_TEXT,
    SCAN_RUNNING_TEXT,
    SWITCHED_OFF_TEXT,
    enrich_failed_text,
    figures_failed_text,
    limit_text,
    no_benchmark_text,
    no_key_problem_text,
    no_peers_text,
    not_answered_text,
    old_prices_text,
    prices_failed_text,
    profile_failed_text,
    quote_failed_text,
    unknown_ticker_text,
)
from stock_scanner.company.earnings import next_earnings
from stock_scanner.company.enrich import enrich_stocks
from stock_scanner.company.identity import stock_identity
from stock_scanner.company.overview import scan_quality
from stock_scanner.company.profiles import refresh_profiles
from stock_scanner.company.provider import NewsGap
from stock_scanner.company.refresh import Clock, refresh_figures, utc_now
from stock_scanner.company.texts import news_gap_text, no_key_text
from stock_scanner.config import Settings
from stock_scanner.eligibility import failed_filters
from stock_scanner.explain.ask import ask_model
from stock_scanner.explain.cost import reaches_limit, usage_cost
from stock_scanner.explain.guidance import (
    GUIDANCE_PARTS,
    NO_GUIDANCE,
    Guidance,
    given_guidance,
    guidance_parts,
)
from stock_scanner.explain.inputs import HELD_SINCE
from stock_scanner.explain.provider import ExplanationRequest
from stock_scanner.explain.selection import ModelFactory, SelectedModel
from stock_scanner.history.entry import LoggedCheck, LoggedExplanation, LogSource, Track
from stock_scanner.history.recall import past_entries
from stock_scanner.history.record import logged_headlines, rated_entry
from stock_scanner.history.texts import log_failed_text
from stock_scanner.invalidation import invalidation_level
from stock_scanner.learning.in_effect import guidance_in_effect, settings_in_effect
from stock_scanner.locks import CHECK_LOCK, PIPELINE_LOCK, LockHeldError, file_lock
from stock_scanner.market_calendar import MarketCalendar
from stock_scanner.numeric import relative_change
from stock_scanner.pipeline import (
    CompanyProviderFactory,
    ProfileProviderFactory,
    update_price_cache,
)
from stock_scanner.portfolio.held import held_stocks
from stock_scanner.prices.adjust import adjusted_bars
from stock_scanner.prices.provider import PriceProvider, PriceProviderError
from stock_scanner.prices.store import PriceStore
from stock_scanner.scan import (
    EXCLUSION_TEXTS,
    ScanCounts,
    ScanResult,
    ScanRow,
    change_date,
    rate_scan,
    rate_stocks,
    with_chances,
    with_earnings,
)
from stock_scanner.storage.app_store import AppStore, ScanRun
from stock_scanner.storage.chance_store import ChanceStore
from stock_scanner.storage.check_store import CheckRecord, CheckStore
from stock_scanner.storage.company_store import CompanyStore
from stock_scanner.storage.explanation_store import ExplanationKey
from stock_scanner.storage.history_store import HistoryStore
from stock_scanner.storage.profile_store import ProfileStore
from stock_scanner.universe import UNIVERSE_DIR, canonical_ticker, preset_members

logger = logging.getLogger(__name__)


class CheckError(Exception):
    """A check cannot be made. The message is for the user."""


class UnknownTickerError(CheckError):
    """There are no prices for the ticker."""


class ScanRunningError(CheckError):
    """A check was refused because the pipeline is changing what it reads."""


@dataclass(frozen=True)
class CheckSources:
    """Where a check gets its data and its texts from.

    Attributes:
        prices: The price source.
        company: Creates the source of company data; None to download none.
        model: Creates the writer; it returns None if writing is switched off.
        profiles: Creates the source of company profiles; None to download none.
    """

    prices: PriceProvider
    company: CompanyProviderFactory | None
    model: ModelFactory
    profiles: ProfileProviderFactory | None = None


def check_stock(
    ticker: str,
    settings: Settings,
    sources: CheckSources,
    *,
    refresh: bool = False,
    now: Clock = utc_now,
    directory: Path = UNIVERSE_DIR,
) -> CheckResult:
    """Check one stock, or return its stored check if that is recent.

    The databases are opened and closed here, so this can run in any thread.

    Args:
        ticker: The stock, in any spelling that `canonical_ticker` knows. It need not be in the
            preset.
        settings: Application settings, without the approved weights.
        sources: Where data and texts come from.
        refresh: Whether to download again although there is a recent check. If the data then
            says the same as before, the stored answer is kept.
        now: Returns the current time.
        directory: Folder with the member lists.

    Raises:
        CheckError: If there can be no check: for an unknown ticker (`UnknownTickerError`),
            without a stored scan and backtest, or while the pipeline changes prices and ratings
            (`ScanRunningError`).
    """
    name = canonical_ticker(ticker)
    if not name:
        raise UnknownTickerError(NO_TICKER_TEXT)
    with file_lock(settings.storage.lock_dir / CHECK_LOCK):
        in_effect = settings_in_effect(settings)
        return _Check(name, in_effect, sources, now, directory).run(refresh=refresh)


def stored_check(ticker: str, settings: Settings) -> CheckResult | None:
    """Return the newest stored check of a stock, however old; None if there is none.

    A failed one is returned only if no other is stored.
    """
    name = canonical_ticker(ticker)
    with closing(CheckStore(settings.storage.app_db)) as store:
        record = store.newest_check(name) or store.newest_record(name)
    return None if record is None else _stored_result(record)


@dataclass(frozen=True)
class _Data:
    """What code found out, and what the model is given; `scan` has the stock if it is rated."""

    check: StockCheck
    scan: ScanResult
    news: CheckNews
    document: CheckInput | None


class _Check:
    """One check: its steps, and what they share."""

    def __init__(
        self,
        ticker: str,
        settings: Settings,
        sources: CheckSources,
        now: Clock,
        directory: Path,
    ) -> None:
        self._ticker = ticker
        self._settings = settings
        self._sources = sources
        self._now = now
        self._directory = directory
        self._calendar = MarketCalendar(settings.market)
        self._benchmark = settings.universe.benchmark
        self._app_db = settings.storage.app_db
        self._notices: list[str] = []
        self._held_since = held_stocks(settings).since.get(ticker)

    def run(self, *, refresh: bool) -> CheckResult:
        """Return the stored check if it will do, else make a new one."""
        model, no_model = self._model()
        moment = self._now()
        session = self._calendar.latest_closed_session(moment)
        if not refresh and (recent := self._recent(moment, session, model)) is not None:
            return _stored_result(recent)
        try:
            with file_lock(self._settings.storage.lock_dir / PIPELINE_LOCK, wait=False):
                data = self._gather(moment, session, model)
        except LockHeldError:
            raise ScanRunningError(SCAN_RUNNING_TEXT) from None
        if data.document is None:
            self._store(CheckRecord(moment, data.check))
            return CheckResult(data.check, CheckState.UNRATED, CheckOrigin.NEW)
        if model is None:
            return CheckResult(
                data.check, CheckState.NOT_WRITTEN, CheckOrigin.NEW, problem=no_model
            )
        return self._write(data, data.document, model, moment)

    def _model(self) -> tuple[SelectedModel | None, str | None]:
        """Return the writer, or None and why there is none."""
        try:
            model = self._sources.model(self._settings)
        except ApiKeyError as error:
            return None, no_key_problem_text(str(error))
        return model, SWITCHED_OFF_TEXT if model is None else None

    def _recent(
        self, moment: datetime, session: date, model: SelectedModel | None
    ) -> CheckRecord | None:
        """Return the newest check if it is recent, of the last closed session and still wanted.

        One by another model than the chosen one is not wanted: a sample must not stand where
        an AI model is to write. Nor is one that was written when the stock was not held, or was
        held since another day, one with other weights in its rating, or one by a model that was
        given other lessons or another record of its own.
        """
        with closing(CheckStore(self._app_db)) as store:
            record = store.newest_check(self._ticker)
        if record is None or record.check.as_of != session:
            return None
        if moment - record.created_at >= timedelta(hours=self._settings.check.cache_hours):
            return None
        if record.check.weights_version != self._settings.strategies.weights_version:
            return None
        key = record.key
        if key is not None and model is not None:
            asked = (key.provider, key.model, key.effort, key.prompt_version)
            if asked != (model.provider, model.model, model.effort, CHECK_PROMPT_VERSION):
                return None
            given = json.loads(record.input_document or "{}")
            if given.get(HELD_SINCE) != (self._held_since and self._held_since.isoformat()):
                return None
            guidance = guidance_parts(self._guidance(model, record.check.as_of))
            if guidance != {name: given[name] for name in GUIDANCE_PARTS if name in given}:
                return None
        return record

    def _guidance(self, model: SelectedModel | None, as_of: date) -> Guidance:
        """Return the approved lessons and the record of the writer as of a date."""
        if model is None:
            return NO_GUIDANCE
        return guidance_in_effect(self._settings, model.provider, model.model, as_of)

    # What code finds out

    def _gather(self, moment: datetime, session: date, model: SelectedModel | None) -> _Data:
        settings = self._settings
        with closing(AppStore(self._app_db)) as store:
            run, backtest = store.find_run(), store.latest_backtest()
            only_old = (run is None and store.has_old_scan()) or (
                backtest is None and store.has_old_backtest()
            )
        known_preset = run is not None and run.preset in settings.universe.presets
        if not known_preset or backtest is None:
            raise CheckError(OLD_SCAN_TEXT if only_old else NO_SCAN_TEXT)
        with self._timed("prices"):
            bars, benchmark_bars = self._prices(session)
        stock, benchmark = adjusted_bars(bars), adjusted_bars(benchmark_bars)
        as_of = stock.index[-1].date()
        with self._timed("company data"):
            news_downloaded, gap = self._download_company_data()
            self._download_profile()
        with self._timed("quote"):
            quote = self._quote(as_of, float(stock["raw_close"].iloc[-1]))

        first_day = moment.astimezone(UTC).date() - timedelta(days=settings.check.news_days)
        with closing(CompanyStore(self._app_db)) as companies:
            stored = companies.news_since(
                self._ticker, datetime.combine(first_day, datetime.min.time(), UTC)
            )
        sessions = by_news_session(
            (item for item in stored if item.published_at <= moment), self._calendar
        )
        news = choose_news(sessions, settings.check.max_news)
        reactions = [
            measure_reaction(
                day, ids, news.counts[day], stock, benchmark, self._calendar, settings.check
            )
            for day, ids in news.ids.items()
        ]

        reasons = self._not_rated_because(stock, session)
        with self._timed("rating"):
            scan = self._scan(bars, benchmark_bars, run, moment, rated=not reasons)
        row = scan.rows[0] if scan.rows else None
        identity = stock_identity(self._ticker, settings, run.preset, self._directory)
        check = StockCheck(
            ticker=self._ticker,
            name=identity.name,
            sector=identity.sector,
            checked_at=moment,
            as_of=as_of,
            close=float(stock["raw_close"].iloc[-1]),
            scan_date=run.scan_date,
            backtest_as_of=backtest.as_of,
            market_score=run.market.score,
            market_text=run.market.text,
            benchmark=self._benchmark,
            reaction_sessions=settings.check.reaction_sessions,
            volume_sessions=settings.check.volume_sessions,
            news_days=settings.check.news_days,
            news_downloaded=news_downloaded,
            news=_checked_news(news),
            news_left_out=news.left_out,
            reactions=reactions,
            rated=None if row is None else self._checked_stock(row),
            not_rated_because=reasons,
            quote=quote,
            notices=self._notices,
            weights_version=settings.strategies.weights_version,
        )
        guidance = self._guidance(model, as_of)
        document = (
            None
            if row is None
            else self._document(scan, row, backtest, news, reactions, run, gap, guidance)
        )
        return _Data(check, scan, news, document)

    def _prices(self, session: date) -> tuple[pd.DataFrame, pd.DataFrame]:
        """Download what is missing and return the bars of the stock and of the benchmark."""
        settings = self._settings
        retry = settings.prices.retry.model_copy(
            update={"max_attempts": settings.check.price_attempts}
        )
        quick = settings.model_copy(
            update={"prices": settings.prices.model_copy(update={"retry": retry})}
        )
        tickers = list(dict.fromkeys([self._benchmark, self._ticker]))
        report = update_price_cache(quick, self._sources.prices, tickers, target_session=session)
        with closing(PriceStore(settings.storage.price_db)) as store:
            bars, benchmark = store.load_bars(self._ticker), store.load_bars(self._benchmark)
        reason = report.failed.get(self._ticker) or (
            "the download was stopped" if self._ticker in report.not_attempted else None
        )
        if bars.empty:
            raise UnknownTickerError(unknown_ticker_text(self._ticker, reason or "none were found"))
        if reason is not None:
            self._notices.append(prices_failed_text(self._ticker, reason))
        if bars.index[-1] not in benchmark.index:
            raise CheckError(no_benchmark_text(self._benchmark, bars.index[-1].date()))
        return bars, benchmark

    def _download_company_data(self) -> tuple[bool, NewsGap | None]:
        """Download earnings date, news and old figures.

        Returns whether the first two are new, and what may be missing in the news.
        """
        if self._sources.company is None:
            return False, None
        try:
            provider = self._sources.company(self._settings)
        except ApiKeyError as error:
            self._notices.append(no_key_text(str(error)))
            return False, None
        company = self._settings.company
        with closing(CompanyStore(self._app_db)) as store:
            report = enrich_stocks(
                [self._ticker],
                provider,
                store,
                company,
                now=self._now,
                market_calendar=False,
                news_days=self._settings.check.news_days,
            )
            gap = report.news_gaps.get(self._ticker)
            notices = [enrich_failed_text(report), None if gap is None else news_gap_text(gap)]
            if report.abort_reason is None:
                figures = refresh_figures([self._ticker], provider, store, company, now=self._now)
                notices.append(figures_failed_text(figures))
        self._notices += [notice for notice in notices if notice is not None]
        return report.completed == 1, gap

    def _download_profile(self) -> None:
        """Download the company profile if it is missing or old, with a single attempt."""
        if self._sources.profiles is None:
            return
        with closing(ProfileStore(self._app_db)) as store:
            report = refresh_profiles(
                [self._ticker],
                self._sources.profiles(self._settings),
                store,
                self._settings.company,
                now=self._now,
                retry=False,
            )
        notice = profile_failed_text(report)
        if notice is not None:
            self._notices.append(notice)

    def _quote(self, as_of: date, close: float) -> LatestQuote | None:
        try:
            quote = self._sources.prices.fetch_quote(self._ticker)
        except PriceProviderError as error:
            self._notices.append(quote_failed_text(str(error)))
            return None
        is_later = self._calendar.session_open_at(quote.time) > as_of
        change = relative_change(close, quote.price) if is_later else None
        return LatestQuote(price=quote.price, time=quote.time, change=change)

    def _not_rated_because(self, stock: pd.DataFrame, session: date) -> list[str]:
        as_of = stock.index[-1].date()
        behind = len(self._calendar.sessions_between(as_of, session)) - 1
        if behind > self._settings.check.max_sessions_behind:
            return [old_prices_text(as_of)]
        failed = failed_filters(stock, self._settings.universe.filters, as_of)
        return [EXCLUSION_TEXTS[reason] for reason in failed]

    def _scan(
        self,
        bars: pd.DataFrame,
        benchmark_bars: pd.DataFrame,
        run: ScanRun,
        moment: datetime,
        *,
        rated: bool,
    ) -> ScanResult:
        """Return a scan of this one stock, with the market conditions of the stored one.

        It has no stock in it if `rated` is off.
        """
        settings = self._settings
        as_of = bars.index[-1].date()
        scan = ScanResult(
            scan_date=as_of,
            created_at=moment,
            preset=run.preset,
            counts=ScanCounts(members=1, eligible=int(rated), excluded_by_reason={}),
            market=run.market,
            change_sessions=settings.scan.change_sessions,
            min_rating=settings.strategies.min_rating,
            rows=[],
            excluded=[],
            weights_version=settings.strategies.weights_version,
        )
        if not rated:
            return scan
        identity = stock_identity(self._ticker, settings, run.preset, self._directory)
        member = pd.DataFrame(
            {"name": [identity.name], "sector": [identity.sector]}, index=[self._ticker]
        )
        preset = preset_members(settings.universe, run.preset, self._directory)
        analysis = analyse_stock(
            self._ticker,
            bars,
            benchmark_bars,
            Peers(self._peers(preset["ticker"].tolist(), run.scan_date), settings),
            settings,
            members=member,
            preset=run.preset,
            peers_on=run.scan_date,
        )
        rows, _ = rate_stocks(analysis, settings)
        # A stock outside the preset is ranked among its companies like one of them.
        sectors = {
            **preset.set_index("ticker")["sector"].to_dict(),
            self._ticker: identity.ranked_sector,
        }
        with closing(CompanyStore(self._app_db)) as store:
            changes_from = change_date(analysis, settings)
            quality = scan_quality(store, sectors, settings, moment, changes_from)
            earnings = next_earnings(store, [self._ticker], as_of, settings.scan, self._calendar)
        scan = rate_scan(replace(scan, rows=rows), quality, settings.strategies, moment)
        scan = with_chances(scan, self._chances(analysis, run))
        return with_earnings(scan, earnings)

    def _chances(self, analysis: PriceAnalysis, run: ScanRun) -> Mapping[str, StockChance]:
        """Return the chance of gain by the model that the scans use; empty if there is none."""
        with closing(ChanceStore(self._app_db)) as store:
            model = store.newest(run.preset)
        if model is None or not is_usable(model, run.preset, self._settings):
            return {}
        # The market conditions of the check are those of the stored scan.
        market = pd.Series({pd.Timestamp(analysis.as_of): run.market.score}, dtype=float)
        features = day_features(analysis, market, self._settings)
        return rate_chances(features, model, self._settings.chance)

    def _peers(self, members: list[str], day: date) -> Mapping[str, pd.DataFrame]:
        """Return the bars of the other stocks that the relative strength is ranked among."""
        settings = self._settings
        # To the end of the cache, because the price filter needs the splits after the day.
        start = self._calendar.session_before(day, settings.check.peer_history_sessions)
        with closing(PriceStore(settings.storage.price_db)) as store:
            bars = store.load_many(members, start=start)
        covered = sum(pd.Timestamp(day) in frame.index for frame in bars.values())
        if covered < settings.scan.min_date_coverage * len(members):
            raise CheckError(no_peers_text(day))
        return bars

    def _checked_stock(self, row: ScanRow) -> CheckedStock:
        level = invalidation_level(row.close, row.signals, row.details, self._settings.signals)
        quality, earnings = row.quality, row.earnings
        return CheckedStock(
            ratings={
                strategy: CheckedRating(
                    rating=rating.rating, signs=rating.signs, signs_only=rating.signs_only
                )
                for strategy, rating in row.ratings.items()
            },
            best_strategy=row.best_strategy,
            group_scores=row.group_scores,
            signals=row.signals,
            invalidation=None
            if level is None
            else CheckedLevel(price=level.price, source=level.source, name=level.name),
            quality=None if quality is None else quality.quality.rating,
            quality_from=None if quality is None else quality.fetched_at,
            no_quality_reason=row.no_quality_reason,
            earnings=earnings.date,
            earnings_sessions=earnings.sessions,
            earnings_soon=earnings.soon,
            chance=row.chance,
            warnings=row.warnings,
        )

    def _document(
        self,
        scan: ScanResult,
        row: ScanRow,
        backtest: BacktestResult,
        news: CheckNews,
        reactions: list[Reaction],
        run: ScanRun,
        gap: NewsGap | None,
        guidance: Guidance,
    ) -> CheckInput:
        settings = self._settings
        with closing(HistoryStore(self._app_db)) as store:
            history = past_entries(
                store, self._ticker, scan.scan_date, settings.history.entries_for_explanation
            )
        return build_check_input(
            scan,
            row,
            backtest,
            news,
            reactions,
            settings,
            history,
            market_date=run.scan_date,
            news_gap=gap,
            held_since=self._held_since,
            guidance=guidance,
        )

    # What is written about it

    def _write(
        self, data: _Data, document: CheckInput, model: SelectedModel, moment: datetime
    ) -> CheckResult:
        """Return the stored answer to the same input, else ask the model and store what it says."""
        settings, check, stock = self._settings, data.check, document.stock
        logger.info("Check of %s: the input has %d characters", self._ticker, len(stock.text))
        key = ExplanationKey(
            ticker=self._ticker,
            scan_date=check.as_of,
            provider=model.provider,
            model=model.model,
            effort=model.effort,
            prompt_version=CHECK_PROMPT_VERSION,
            fingerprint=stock.fingerprint,
        )
        with closing(CheckStore(self._app_db)) as store:
            same, spent = store.reusable(key), store.cost_of_day(moment.date())
        if same is not None:
            return CheckResult(
                check,
                CheckState.WRITTEN,
                CheckOrigin.UNCHANGED,
                same.answer,
                _author(same),
                same.created_at,
            )
        limit = settings.check.max_cost_per_day_usd
        if reaches_limit(spent, limit, model.prices):
            return CheckResult(
                check, CheckState.NOT_WRITTEN, CheckOrigin.NEW, problem=limit_text(spent, limit)
            )
        with self._timed("writing"):
            reply = ask_model(
                model,
                ExplanationRequest(check_prompt(settings), stock.text, check_schema(), model.model),
                lambda answer: checked_check(answer, document, settings),
                settings.explain.attempts,
                self._ticker,
            )
        record = CheckRecord(
            created_at=moment,
            check=check,
            key=key,
            answered_by=reply.answered_by,
            input_document=stock.text,
            answer=reply.content,
            failure=None if reply.error is None else str(reply.error),
            attempts=reply.attempts,
            usage=reply.usage,
            cost_usd=usage_cost(reply.usage, model.prices),
        )
        record_id = self._store(record)
        if record.answer is None:
            logger.error("%s: no check, %s", self._ticker, record.failure)
            return _stored_result(record, CheckOrigin.NEW)
        problem = self._log(data, document, record, record_id)
        result = _stored_result(record, CheckOrigin.NEW)
        if problem is None:
            return result
        noted = check.model_copy(update={"notices": [*check.notices, problem]})
        return replace(result, check=noted)

    def _store(self, record: CheckRecord) -> int:
        with closing(CheckStore(self._app_db)) as store:
            return store.add(record)

    def _log(
        self, data: _Data, document: CheckInput, record: CheckRecord, record_id: int
    ) -> str | None:
        """Add the check to the history log, as self-contained as an entry of a daily run.

        Returns the notice for the user if that fails, else None.
        """
        key, answer = record.key, record.answer
        [row] = data.scan.rows
        entry = rated_entry(
            row,
            self._settings,
            explanation=LoggedExplanation(
                record_id=record_id,
                provider=key.provider,
                model=key.model,
                answered_by=record.answered_by,
                effort=key.effort,
                prompt_version=key.prompt_version,
                content=answer.explanation,
                base_rates=tuple(document.stock.base_rates.values()),
            ),
            headlines=logged_headlines(data.news.items),
            check=LoggedCheck(parts=answer.parts, reactions=tuple(data.check.reactions)),
            logged_at=self._now(),
            scan_date=data.check.as_of,
            source=LogSource.CHECK_ON_DEMAND,
            track=Track.MAIN,
            run_id=None,
            top_group=False,
            held=self._held_since is not None,
            market_score=data.check.market_score,
            weights_version=data.scan.weights_version,
            **asdict(given_guidance(document.stock.text)),
        )
        try:
            with closing(HistoryStore(self._app_db)) as store:
                store.add_entries([entry])
        except Exception as error:
            # The check is written and paid for, so it is shown all the same.
            logger.exception("Writing the history log failed")
            return log_failed_text(str(error) or type(error).__name__)
        return None

    @contextmanager
    def _timed(self, step: str) -> Iterator[None]:
        started = time.monotonic()
        yield
        logger.info("Check of %s: %s took %.1f s", self._ticker, step, time.monotonic() - started)


def _checked_news(news: CheckNews) -> list[CheckedNews]:
    session_of = {item_id: day for day, ids in news.ids.items() for item_id in ids}
    return [
        CheckedNews(
            id=item_id,
            published_at=item.published_at,
            session=session_of[item_id],
            headline=item.headline,
            source=item.source,
            link=item.link,
        )
        for item_id, item in news.items.items()
    ]


def _stored_result(record: CheckRecord, origin: CheckOrigin = CheckOrigin.CACHED) -> CheckResult:
    if record.key is None:
        return CheckResult(record.check, CheckState.UNRATED, origin)
    if record.answer is None:
        problem = not_answered_text(record.failure)
        return CheckResult(
            record.check, CheckState.FAILED, origin, author=_author(record), problem=problem
        )
    return CheckResult(
        record.check,
        CheckState.WRITTEN,
        origin,
        record.answer,
        _author(record),
        record.created_at,
    )


def _author(record: CheckRecord) -> Author:
    return Author(record.key.provider, record.key.model, record.answered_by)
