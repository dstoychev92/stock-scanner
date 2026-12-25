"""Who gets an entry on a run, and what is in it."""

from collections.abc import Iterator
from contextlib import closing
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from stock_scanner.backtest.result import BacktestResult
from stock_scanner.config import Settings
from stock_scanner.explain.provider import ModelRefusalError
from stock_scanner.explain.run import explain_stocks
from stock_scanner.explain.selection import SelectedModel, make_explanation_model
from stock_scanner.history.entry import NOT_IN_SCAN, LogEntry, LogSource, Track
from stock_scanner.history.record import LogReport, log_scan
from stock_scanner.history.status import history_status
from stock_scanner.invalidation import invalidation_level
from stock_scanner.market_calendar import MarketCalendar
from stock_scanner.scan import ExcludedStock, ScanResult
from stock_scanner.storage.company_store import CompanyStore
from stock_scanner.storage.explanation_store import ExplanationStore
from stock_scanner.storage.history_store import HistoryStore
from stock_scanner.strategies import Strategy
from tests.company_helpers import NOW, news_item
from tests.explain_helpers import FakeModel, with_share
from tests.helpers import tune
from tests.history_helpers import log_entry


@dataclass
class Bench:
    """A scan that is logged; with `[company.enrich] top` 1, AAA is the only top stock."""

    scan: ScanResult
    backtest: BacktestResult
    settings: Settings
    history: HistoryStore
    explanations: ExplanationStore
    companies: CompanyStore
    calendar: MarketCalendar
    now: datetime = NOW

    def log(self, scan: ScanResult | None = None) -> LogReport:
        return log_scan(
            scan or self.scan,
            7,
            self.history,
            self.explanations,
            self.companies,
            self.settings,
            self.calendar,
            now=lambda: self.now,
        )

    def explain(self, model: SelectedModel, *tickers: str) -> None:
        explain_stocks(
            tickers,
            self.scan,
            self.backtest,
            model,
            self.explanations,
            self.companies,
            self.settings,
            now=lambda: self.now,
        )

    def newest(self, ticker: str) -> LogEntry:
        return self.history.newest_entries(self.scan.scan_date, LogSource.DAILY_RUN, Track.MAIN)[
            ticker
        ]

    def track(self, ticker: str, sessions_ago: int) -> None:
        day = self.calendar.session_before(self.scan.scan_date, sessions_ago)
        self.history.add_entries([log_entry(ticker, day=day)])


@pytest.fixture
def bench(
    small_scan: tuple[ScanResult, BacktestResult], settings: Settings, tmp_path: Path
) -> Iterator[Bench]:
    path = tmp_path / "app.sqlite"
    settings = tune(settings, "company.enrich", top=1)
    with (
        closing(HistoryStore(path)) as history,
        closing(ExplanationStore(path)) as explanations,
        closing(CompanyStore(path)) as companies,
    ):
        yield Bench(
            *small_scan, settings, history, explanations, companies, MarketCalendar(settings.market)
        )


def fake(model: FakeModel, name: str = "fake-1") -> SelectedModel:
    return SelectedModel("anthropic", name, "medium", None, model)


def test_a_top_stock_is_a_complete_snapshot(bench: Bench) -> None:
    bench.companies.add_news("AAA", [news_item(1, 3), news_item(2, 1)], NOW)
    bench.explain(fake(FakeModel()), "AAA")
    # Downloaded after the explanation was written, so its writer did not know it.
    bench.companies.add_news("AAA", [news_item(3, 0)], NOW + timedelta(hours=1))
    bench.now = NOW + timedelta(hours=2)
    assert bench.log() == LogReport(bench.scan.scan_date, top=1, tracked=0, added=1)

    entry, row = bench.newest("AAA"), bench.scan.rows[0]
    assert (entry.logged_at, entry.run_id, entry.top_group) == (bench.now, 7, True)
    assert (entry.name, entry.sector, entry.close) == ("Alpha", "Tech", row.close)
    assert entry.adjustment == -10
    assert list(entry.ratings) == list(Strategy)
    for strategy, rating in row.ratings.items():
        logged = entry.ratings[strategy]
        assert (logged.signs, logged.base) == (rating.signs, rating.rating)
        assert logged.final == pytest.approx(rating.rating - 10)
    assert entry.best_strategy == row.best_strategy
    assert row.quality is not None
    assert entry.quality == row.quality.quality.rating
    assert (entry.group_scores, entry.signals) == (row.group_scores, tuple(row.signals))
    assert entry.warnings == ()
    assert entry.exclusion_reasons == ()
    level = invalidation_level(row.close, row.signals, row.details, bench.settings.signals)
    assert (level and level.price) == (entry.invalidation and entry.invalidation.price)
    assert entry.market_score == bench.scan.market.score
    assert [(item.id, item.headline) for item in entry.headlines] == [
        ("N1", "Headline 2"),
        ("N2", "Headline 1"),
    ]
    assert entry.headlines[0].link == "https://news/2"

    record = bench.explanations.newest_explanation("AAA", bench.scan.scan_date)
    written = entry.explanation
    assert written is not None
    assert record is not None
    assert (written.record_id, written.content) == (record.id, record.explanation)
    assert (written.provider, written.model, written.answered_by, written.effort) == (
        "anthropic",
        "fake-1",
        "fake-1-dated",
        "medium",
    )
    assert written.prompt_version == record.key.prompt_version
    assert not written.is_sample
    assert [(rate.horizon, rate.fallback) for rate in written.base_rates] == [
        (5, False),
        (20, True),
    ]
    assert written.base_rates[1] == written.content.outlook.base_rate


def test_an_invalidation_level_is_logged_with_its_source(bench: Bench) -> None:
    row = bench.scan.rows[0]
    details = {**row.details, "low_since_swing_low": 300.0}
    bench.log(replace(bench.scan, rows=[replace(row, details=details), *bench.scan.rows[1:]]))
    level = bench.newest("AAA").invalidation
    assert level is not None
    assert (level.price, level.source) == (300.0, "low_since_swing_low")


def test_stocks_stay_tracked_for_some_sessions(bench: Bench) -> None:
    bench.track("BBB", 60)
    bench.track("CCC", 61)
    # Tracked itself, but never a top stock: that does not prolong anything.
    day = bench.calendar.session_before(bench.scan.scan_date, 1)
    bench.history.add_entries([log_entry("CCC", day=day, top_group=False)])
    assert bench.log() == LogReport(bench.scan.scan_date, top=1, tracked=1, added=2)
    entry = bench.newest("BBB")
    assert not entry.top_group
    assert entry.ratings["medium_term"].base > 0
    assert (entry.explanation, entry.adjustment, entry.headlines) == (None, None, ())
    # Without an adjustment the final rating is the base rating.
    assert entry.ratings["medium_term"].final == entry.ratings["medium_term"].base
    with pytest.raises(KeyError):
        bench.newest("CCC")


def test_tracked_stocks_without_a_rating(bench: Bench) -> None:
    for ticker in ("DDD", "GONE"):
        bench.track(ticker, 5)
    scan = replace(
        bench.scan, excluded=[ExcludedStock("DDD", "Delta", "Tech", 50.0, ["traded_value"])]
    )
    assert bench.log(scan).tracked == 2
    excluded, gone = bench.newest("DDD"), bench.newest("GONE")
    assert (excluded.close, excluded.exclusion_reasons) == (50.0, ("traded_value",))
    assert (gone.close, gone.exclusion_reasons) == (None, (NOT_IN_SCAN,))
    assert (gone.name, gone.sector) == ("GONE Inc.", "Tech")
    for entry in (excluded, gone):
        assert (entry.ratings, entry.signals, entry.quality) == ({}, (), None)
        assert entry.market_score == bench.scan.market.score


def test_a_stock_that_leaves_the_top_group_during_the_day(bench: Bench) -> None:
    bench.log()
    row = bench.scan.rows[0]
    low = {name: replace(rating, rating=-1.0) for name, rating in row.ratings.items()}
    other = replace(bench.scan, rows=[*bench.scan.rows[1:], replace(row, ratings=low)])
    report = bench.log(other)
    assert (report.tracked, report.added) == (1, 2)
    first_seen, last = reversed(bench.history.entries("AAA"))
    assert (first_seen.top_group, last.top_group) == (True, False)


def test_only_a_changed_assessment_adds_an_entry(bench: Bench) -> None:
    bench.explain(make_explanation_model(bench.settings), "AAA")
    assert bench.log().added == 1
    bench.now = NOW + timedelta(hours=1)
    assert bench.log().added == 0

    # A new explanation.
    bench.companies.add_news("AAA", [news_item(1)], bench.now)
    bench.explain(make_explanation_model(bench.settings), "AAA")
    assert bench.log().added == 1
    assert bench.log().added == 0

    # Another rating; the explanation was written for the old one.
    row = bench.scan.rows[0]
    changed = {
        name: replace(rating, rating=rating.rating + 1) for name, rating in row.ratings.items()
    }
    scan = replace(bench.scan, rows=[replace(row, ratings=changed), *bench.scan.rows[1:]])
    assert bench.log(scan).added == 1
    assert bench.log(scan).added == 0
    newest, *older = bench.history.entries("AAA")
    assert newest.ratings["medium_term"].base == pytest.approx(
        row.ratings["medium_term"].rating + 1
    )
    assert newest.explanation is None
    assert [entry.ratings["medium_term"].base for entry in older] == [
        row.ratings["medium_term"].rating
    ] * 2
    assert all(entry.explanation is not None for entry in older)


def test_a_rating_that_looks_the_same_keeps_its_explanation(bench: Bench) -> None:
    bench.explain(make_explanation_model(bench.settings), "AAA")
    row = bench.scan.rows[0]
    # The input shows one decimal, so this is not written again.
    nudged = {
        name: replace(rating, rating=rating.rating + 1e-6) for name, rating in row.ratings.items()
    }
    bench.log(replace(bench.scan, rows=[replace(row, ratings=nudged), *bench.scan.rows[1:]]))
    assert bench.newest("AAA").explanation is not None


def test_a_failed_explanation_is_logged_without_one(bench: Bench) -> None:
    bench.companies.add_news("AAA", [news_item(1)], NOW)
    bench.explain(fake(FakeModel([ModelRefusalError("declined")])), "AAA")
    assert bench.log().added == 1
    entry = bench.newest("AAA")
    assert (entry.explanation, entry.adjustment) == (None, None)
    assert [item.headline for item in entry.headlines] == ["Headline 1"]


def test_base_rates_are_those_that_were_shown(bench: Bench) -> None:
    bench.explain(make_explanation_model(bench.settings), "AAA")
    # A later backtest has other figures.
    subject = bench.backtest.statistics[0].subject
    bench.backtest = with_share(bench.backtest, subject, 0.9, cases=99)
    bench.log()
    written = bench.newest("AAA").explanation
    assert written is not None
    assert written.is_sample
    assert written.base_rates[1].above_percent == 33.3


def test_status(bench: Bench) -> None:
    empty = history_status(bench.history, bench.settings, bench.calendar)
    assert (empty.entries, empty.scan_date, empty.top, empty.tracked) == (0, None, 0, 0)
    bench.track("BBB", 1)
    bench.log()
    status = history_status(bench.history, bench.settings, bench.calendar)
    assert (status.entries, status.scan_date) == (3, bench.scan.scan_date)
    assert (status.top, status.tracked) == (1, 1)
    five = status.horizons[0]
    # BBB of 13 June, AAA and BBB of 14 June; 19 June is a holiday.
    assert (five.horizon, five.known, five.unavailable, five.waiting) == (5, 0, 0, 3)
    assert str(five.next_due) == "2024-06-21"
