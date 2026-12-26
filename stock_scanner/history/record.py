"""Writes the history log: an entry for every top, held and tracked stock of a scan."""

import json
from collections.abc import Collection, Mapping
from dataclasses import asdict, dataclass, replace
from datetime import date

from stock_scanner.company.enrich import select_top_stocks
from stock_scanner.company.provider import NewsItem
from stock_scanner.company.refresh import Clock, utc_now
from stock_scanner.config import Settings
from stock_scanner.explain.base_rate import BaseRate
from stock_scanner.explain.guidance import given_guidance
from stock_scanner.explain.inputs import RATING_DECIMALS, numbered_news
from stock_scanner.history.entry import (
    NOT_IN_SCAN,
    Headline,
    LogEntry,
    LoggedChance,
    LoggedExplanation,
    LoggedLevel,
    LoggedRating,
    LogSource,
    Track,
)
from stock_scanner.invalidation import invalidation_level
from stock_scanner.market_calendar import MarketCalendar
from stock_scanner.numeric import rounded
from stock_scanner.rating import adjusted_rating
from stock_scanner.scan import ExcludedStock, ScanResult, ScanRow
from stock_scanner.storage.company_store import CompanyStore
from stock_scanner.storage.explanation_store import ExplanationRecord, ExplanationStore
from stock_scanner.storage.history_store import HistoryStore


@dataclass(frozen=True)
class LogReport:
    """What one run wrote into the log.

    Attributes:
        scan_date: The date of the scan.
        top: Stocks in the top group.
        tracked: Stocks that are logged because they were in it recently.
        added: Entries added; the other stocks have an entry that says the same.
        held: Stocks that are logged only because the user holds them.
    """

    scan_date: date
    top: int
    tracked: int
    added: int
    held: int = 0


def tracked_stocks(
    store: HistoryStore, scan_date: date, settings: Settings, calendar: MarketCalendar, track: Track
) -> list[str]:
    """Return the stocks of the log that were top stocks recently, by ticker.

    Those are the last `[history] track_sessions` sessions before the scan date, and earlier
    runs of the scan date itself.
    """
    start = calendar.session_before(scan_date, settings.history.track_sessions)
    return store.top_stocks_between(start, scan_date, track)


def log_scan(
    scan: ScanResult,
    run_id: int,
    store: HistoryStore,
    explanations: ExplanationStore,
    companies: CompanyStore,
    settings: Settings,
    calendar: MarketCalendar,
    *,
    held: Collection[str] = (),
    source: LogSource = LogSource.DAILY_RUN,
    track: Track = Track.MAIN,
    now: Clock = utc_now,
) -> LogReport:
    """Add an entry for every top stock of a stored scan, every held and every tracked stock.

    A stock whose newest entry for this scan date says the same gets no second one.

    Args:
        scan: The scan.
        run_id: Its id in the store.
        store: The log.
        explanations: Holds what was written about the stocks.
        companies: Holds the news.
        settings: Application settings.
        calendar: The sessions of the exchange.
        held: The tickers of the stocks that the user holds. One that the scan does not have at
            all is left out: it was bought after the scan.
        source: What made the app assess the stocks.
        track: Which weights and instructions were used.
        now: Returns the current time.
    """
    top = select_top_stocks(scan, settings.company.enrich.top)
    tracked = [
        ticker
        for ticker in tracked_stocks(store, scan.scan_date, settings, calendar, track)
        if ticker not in top
    ]
    in_scan = {stock.ticker for stock in (*scan.rated, *scan.excluded)}
    own = [ticker for ticker in held if ticker in in_scan and ticker not in {*top, *tracked}]
    logged = store.newest_entries(scan.scan_date, source, track)
    build = _EntryBuilder(
        scan, run_id, store, explanations, companies, settings, source, track, now
    )
    entries = [
        replace(
            build.entry(ticker, top_group=ticker in top, held=ticker in held),
            held_only=ticker in own,
        )
        for ticker in [*top, *own, *tracked]
    ]
    new = [
        entry
        for entry in entries
        if entry.ticker not in logged or not entry.says_the_same(logged[entry.ticker])
    ]
    store.add_entries(new)
    return LogReport(scan.scan_date, len(top), len(tracked), len(new), len(own))


class _EntryBuilder:
    """Builds the entries of one scan."""

    def __init__(
        self,
        scan: ScanResult,
        run_id: int,
        store: HistoryStore,
        explanations: ExplanationStore,
        companies: CompanyStore,
        settings: Settings,
        source: LogSource,
        track: Track,
        now: Clock,
    ) -> None:
        self._scan = scan
        self._run_id = run_id
        self._store = store
        self._explanations = explanations
        self._companies = companies
        self._settings = settings
        self._source = source
        self._track = track
        self._moment = now()
        self._rows = {row.ticker: row for row in scan.rated}
        self._excluded = {stock.ticker: stock for stock in scan.excluded}

    def entry(self, ticker: str, *, top_group: bool, held: bool) -> LogEntry:
        """Return the entry of a stock, whether the scan rated it, excluded it or lacks it."""
        if ticker in self._rows:
            return self._rated(self._rows[ticker], top_group, held)
        if ticker in self._excluded:
            stock = self._excluded[ticker]
        else:
            # Only a tracked stock can be missing in the scan, and it is in the log.
            last = self._store.entries(ticker)[0]
            stock = ExcludedStock(ticker, last.name, last.sector, None, [NOT_IN_SCAN])
        return LogEntry(
            ticker=stock.ticker,
            name=stock.name,
            sector=stock.sector,
            close=stock.close,
            ratings={},
            best_strategy=None,
            quality=None,
            adjustment=None,
            group_scores={},
            signals=(),
            exclusion_reasons=tuple(stock.reasons),
            invalidation=None,
            headlines=(),
            explanation=None,
            **self._about_the_run(top_group, held),
        )

    def _rated(self, row: ScanRow, top_group: bool, held: bool) -> LogEntry:
        written = self._explanation(row)
        return rated_entry(
            row,
            self._settings,
            explanation=None if written is None else _logged_explanation(written),
            headlines=self._headlines(row.ticker, written) if top_group or held or written else (),
            **({} if written is None else asdict(given_guidance(written.input_document))),
            **self._about_the_run(top_group, held),
        )

    def _about_the_run(self, top_group: bool, held: bool) -> dict[str, object]:
        return {
            "logged_at": self._moment,
            "scan_date": self._scan.scan_date,
            "source": self._source,
            "track": self._track,
            "run_id": self._run_id,
            "top_group": top_group,
            "held": held,
            "market_score": self._scan.market.score,
            "weights_version": self._scan.weights_version,
        }

    def _explanation(self, row: ScanRow) -> ExplanationRecord | None:
        """Return the stored explanation of this assessment; None if there is none.

        That is the last thing written about the stock for the scan date. It does not count if
        it failed, or if it was written for other ratings than those of this scan.
        """
        record = self._explanations.newest_record(row.ticker, self._scan.scan_date)
        if record is None or record.explanation is None:
            return None
        written_for = record.explanation.ratings
        # One from before the strategy ratings has none of them.
        fits = written_for.keys() == row.ratings.keys() and all(
            rounded(written_for[strategy].base, RATING_DECIMALS)
            == rounded(rating.rating, RATING_DECIMALS)
            for strategy, rating in row.ratings.items()
        )
        return record if fits else None

    def _headlines(self, ticker: str, written: ExplanationRecord | None) -> tuple[Headline, ...]:
        """Return the news items under the ids that the explanation knows them by."""
        known_by = self._moment if written is None else written.created_at
        news = self._companies.news(ticker, self._settings.explain.max_news, known_by)
        return logged_headlines(numbered_news(news, self._scan.scan_date, self._settings))


def rated_entry(
    row: ScanRow,
    settings: Settings,
    *,
    explanation: LoggedExplanation | None,
    headlines: tuple[Headline, ...],
    **values: object,
) -> LogEntry:
    """Return the entry of a rated stock.

    Args:
        row: The stock as it was rated.
        settings: Application settings.
        explanation: What was written about it; None if nothing was.
        headlines: The news items that were there.
        values: The other fields of `LogEntry`, those about the run and not about the stock.
    """
    points = None if explanation is None else explanation.content.news_adjustment.points
    chance = row.chance
    level = invalidation_level(row.close, row.signals, row.details, settings.signals)
    return LogEntry(
        ticker=row.ticker,
        name=row.name,
        sector=row.sector,
        close=row.close,
        ratings={
            strategy: LoggedRating(
                signs=rating.signs,
                base=rating.rating,
                final=_final(rating.rating, points),
                signs_only=rating.signs_only,
            )
            for strategy, rating in row.ratings.items()
        },
        best_strategy=row.best_strategy,
        quality=None if row.quality is None else row.quality.quality.rating,
        adjustment=points,
        group_scores=row.group_scores,
        signals=tuple(row.signals),
        exclusion_reasons=(),
        invalidation=None if level is None else LoggedLevel(level.price, level.source),
        headlines=headlines,
        explanation=explanation,
        chance=None
        if chance is None
        else LoggedChance(chance.model_id, chance.span, chance.horizons),
        warnings=None if row.warnings is None else tuple(row.warnings),
        **values,
    )


def logged_headlines(items: Mapping[str, NewsItem]) -> tuple[Headline, ...]:
    """Return news items by id as an entry holds them."""
    return tuple(
        Headline(item_id, item.published_at, item.headline, item.source, item.link)
        for item_id, item in items.items()
    )


def _final(base: float, points: int | None) -> float:
    # The limits of an adjustment were checked when the explanation was written.
    return base if points is None else adjusted_rating(base, points, points, points).final


def _logged_explanation(record: ExplanationRecord) -> LoggedExplanation:
    # The base rates are those in the document that the writer was given.
    rates = json.loads(record.input_document)["outlook"]["base_rates"]
    return LoggedExplanation(
        record_id=record.id,
        provider=record.key.provider,
        model=record.key.model,
        answered_by=record.answered_by,
        effort=record.key.effort,
        prompt_version=record.key.prompt_version,
        content=record.explanation,
        base_rates=tuple(
            BaseRate(
                horizon=rate["horizon_sessions"],
                above_percent=rate["above_percent"],
                cases=rate["cases"],
                past_days=rate["past_days"],
                fallback=rate["fallback"],
            )
            for rate in rates
        ),
    )
