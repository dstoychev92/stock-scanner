from collections.abc import Iterator
from dataclasses import replace
from datetime import timedelta
from pathlib import Path

import pytest

from stock_scanner.company.enrich import enrich_stocks, select_top_stocks
from stock_scanner.company.overview import figures_coverage, preset_quality
from stock_scanner.company.provider import (
    AccessDeniedError,
    KeyRefusedError,
    NewsGap,
    TemporaryCompanyDataError,
)
from stock_scanner.company.refresh import RefreshReport, refresh_figures
from stock_scanner.company.texts import enrich_notice, news_gap_text
from stock_scanner.config import Settings
from stock_scanner.market_conditions import MarketDay
from stock_scanner.scan import ScanCounts, ScanResult
from stock_scanner.storage.company_store import CompanyStore
from tests.company_helpers import (
    NOW,
    SOUND,
    TODAY,
    FakeCompanyProvider,
    earnings_on,
    news_item,
    with_metrics,
)
from tests.rating_helpers import rated_row

DAY = timedelta(days=1)
DOWN = TemporaryCompanyDataError("down")


@pytest.fixture
def companies(tmp_path: Path) -> Iterator[CompanyStore]:
    store = CompanyStore(tmp_path / "app.sqlite")
    yield store
    store.close()


def known(*tickers: str, **options: object) -> FakeCompanyProvider:
    return FakeCompanyProvider(fundamentals=dict.fromkeys(tickers, SOUND), **options)


def refresh(
    tickers: str,
    provider: FakeCompanyProvider,
    store: CompanyStore,
    settings: Settings,
    days_later: float = 0,
    **options: object,
) -> RefreshReport:
    moment = NOW + timedelta(days=days_later)
    return refresh_figures(
        list(tickers), provider, store, settings.company, now=lambda: moment, **options
    )


def asked(provider: FakeCompanyProvider) -> str:
    return "".join(request[1] for request in provider.requests)


def test_only_stale_figures_are_fetched_the_oldest_first(
    companies: CompanyStore, settings: Settings
) -> None:
    provider = known(*"ABCDE")
    refresh("C", provider, companies, settings, days_later=-9)
    refresh("A", provider, companies, settings, days_later=-7)
    refresh("B", provider, companies, settings, days_later=-6.9)
    provider.requests.clear()
    progress = []
    report = refresh(
        "ABCDEA", provider, companies, settings, on_progress=lambda *step: progress.append(step)
    )
    assert asked(provider) == "DECA"
    assert (report.requested, report.up_to_date, report.fetched) == (5, 1, 4)
    assert progress == [(2, 5), (3, 5), (4, 5), (5, 5)]
    assert not report.unsuccessful
    provider.requests.clear()
    assert refresh("ABCDE", provider, companies, settings).up_to_date == 5
    assert provider.requests == []


def test_the_stored_snapshot_is_what_was_fetched(
    companies: CompanyStore, settings: Settings
) -> None:
    refresh("A", known("A"), companies, settings)
    snapshot = companies.newest_snapshots()["A"]
    assert snapshot.fetched_at == NOW
    assert snapshot.figures["pe"] == 25.0
    assert snapshot.periods.quarter is not None
    assert "somethingElse" not in snapshot.fundamentals.metrics


def test_an_interrupted_run_goes_on_where_it_stopped(
    companies: CompanyStore, settings: Settings
) -> None:
    provider = known(*"ABCD", failures={"C": [KeyboardInterrupt()]})
    with pytest.raises(KeyboardInterrupt):
        refresh("ABCD", provider, companies, settings)
    provider.requests.clear()
    report = refresh("ABCD", provider, companies, settings)
    assert asked(provider) == "CD"
    assert (report.up_to_date, report.fetched) == (2, 2)


def test_a_failing_ticker_is_recorded_and_does_not_stop_the_run(
    companies: CompanyStore, settings: Settings
) -> None:
    provider = known("A", "C", failures={"A": [DOWN]})
    report = refresh("ABC", provider, companies, settings)
    assert report.failed == {"A": "down", "B": "nothing known"}
    assert (report.fetched, report.not_attempted, report.unsuccessful) == (1, [], False)
    assert {ticker: entry.reason for ticker, entry in companies.failures().items()} == report.failed


def test_a_ticker_that_keeps_failing_comes_last_with_a_single_attempt(
    companies: CompanyStore, settings: Settings
) -> None:
    provider = known("B")
    for day in range(3):
        refresh("A", provider, companies, settings, days_later=day)
    assert [request[2] for request in provider.requests] == [True, True, True]
    provider.requests.clear()
    refresh("AB", provider, companies, settings, days_later=3)
    assert provider.requests == [("figures", "B", True), ("figures", "A", False)]
    # After a success it counts from zero again.
    provider = known("A")
    refresh("A", provider, companies, settings, days_later=4)
    refresh("A", provider, companies, settings, days_later=12)
    assert [request[2] for request in provider.requests] == [False, True]


def test_a_refused_key_stops_the_run_at_once(companies: CompanyStore, settings: Settings) -> None:
    provider = known(*"ABC", failures={"B": [KeyRefusedError("bad key")]})
    report = refresh("ABC", provider, companies, settings)
    assert asked(provider) == "AB"
    assert (report.abort_reason, report.not_attempted) == ("bad key", ["B", "C"])
    assert report.unsuccessful
    assert companies.failures() == {}


def test_failures_in_a_row_stop_the_run(companies: CompanyStore, settings: Settings) -> None:
    provider = known(*"ABCDEFGHIJ", failures={ticker: [DOWN] for ticker in "ABCDFGHIJ"})
    report = refresh("ABCDEFGHIJ", provider, companies, settings)
    # Four, then a success, then five.
    assert report.abort_reason == "5 failures in a row, the last one: down"
    assert report.fetched == 1
    assert report.not_attempted == []
    again = refresh(
        "KLMNOPQ",
        known(
            *"KLMNOPQ",
            failures={ticker: [AccessDeniedError("not in the plan")] for ticker in "KLMNOPQ"},
        ),
        companies,
        settings,
    )
    assert again.not_attempted == ["P", "Q"]


def test_tickers_without_data_do_not_stop_the_run(
    companies: CompanyStore, settings: Settings
) -> None:
    report = refresh("ABCDEFGH", known("H"), companies, settings)
    assert (len(report.failed), report.fetched, report.abort_reason) == (7, 1, None)


# Quality and coverage from the store


def test_preset_quality_uses_recent_snapshots_of_members(
    companies: CompanyStore, settings: Settings
) -> None:
    figures = {
        "A": with_metrics(revenueGrowthTTMYoy=1.0),
        "B": with_metrics(revenueGrowthTTMYoy=2.0),
        "OLD": SOUND,
        "OUTSIDE": SOUND,
    }
    provider = FakeCompanyProvider(fundamentals=figures)
    refresh_figures(["OLD"], provider, companies, settings.company, now=lambda: NOW - 22 * DAY)
    refresh_figures(["A"], provider, companies, settings.company, now=lambda: NOW - 21 * DAY)
    refresh_figures(["B", "OUTSIDE"], provider, companies, settings.company, now=lambda: NOW)
    sectors = dict.fromkeys(["A", "B", "OLD", "NEVER"], "Tech")
    quality = preset_quality(companies, sectors, settings, NOW)
    assert sorted(quality.snapshots) == ["A", "B"]
    growth = {t: entry.figures["revenue_growth"].score for t, entry in quality.ratings.items()}
    assert growth == {"A": 0, "B": 100, "OLD": None, "NEVER": None}
    assert quality.ratings["OLD"].rating is None
    # A day earlier B was not known yet, and OLD was recent enough.
    earlier = preset_quality(companies, sectors, settings, NOW - DAY)
    assert sorted(earlier.snapshots) == ["A", "OLD"]


def test_a_stored_loss_is_ranked_and_counted(companies: CompanyStore, settings: Settings) -> None:
    loss, unknown = with_metrics(peTTM=None, epsTTM=-2.0), with_metrics(peTTM=None)
    provider = FakeCompanyProvider(fundamentals={"A": SOUND, "B": loss, "C": unknown})
    refresh("ABC", provider, companies, settings)
    quality = preset_quality(companies, dict.fromkeys("ABC", "Tech"), settings, NOW)
    pe = {ticker: rating.figures["pe"] for ticker, rating in quality.ratings.items()}
    assert (pe["B"].value, pe["B"].loss, pe["B"].score) == (None, True, 0)
    assert (pe["C"].loss, pe["C"].score) == (False, None)
    assert quality.ratings["B"].figures["valuation_history"].score is None
    assert figures_coverage(companies, list("ABC"), settings, NOW).values["pe"] == 2


def test_coverage(companies: CompanyStore, settings: Settings) -> None:
    loss = with_metrics(peTTM=None)
    provider = FakeCompanyProvider(fundamentals={"A": SOUND, "B": loss, "OLD": SOUND, "X": SOUND})
    refresh_figures(["OLD"], provider, companies, settings.company, now=lambda: NOW - 30 * DAY)
    refresh_figures(["A", "X"], provider, companies, settings.company, now=lambda: NOW - 8 * DAY)
    refresh_figures(["B", "GONE"], provider, companies, settings.company, now=lambda: NOW)
    coverage = figures_coverage(companies, ["A", "B", "OLD", "GONE", "NEVER"], settings, NOW)
    assert (coverage.members, coverage.with_figures, coverage.usable, coverage.due) == (5, 3, 2, 4)
    assert (coverage.oldest, coverage.newest) == (NOW - 30 * DAY, NOW)
    assert (coverage.values["revenue_growth"], coverage.values["pe"]) == (2, 1)
    assert coverage.failure_reasons == {"nothing known": 1}
    assert [failure.ticker for failure in coverage.failures] == ["GONE"]


# Earnings dates and news


def scan_with(**ratings: tuple[float, float, float]) -> ScanResult:
    """Build a scan of stocks with their ratings by strategy."""
    rows = [rated_row(ticker, *values) for ticker, values in ratings.items()]
    market = MarketDay(None, {}, {}, None, "")
    return ScanResult(
        TODAY, NOW, "small", ScanCounts(len(rows), len(rows), {}), market, 5, 50.0, rows, []
    )


def test_selection_is_the_top_of_every_strategy() -> None:
    scan = scan_with(
        A=(90, 10, 0), B=(80, 95, 0), C=(70, 20, 80), D=(60, 99, 0), E=(50, 50, 90), F=(0, 0, 0)
    )
    # Those of the short term first, without duplicates.
    assert select_top_stocks(scan, 2) == ["A", "B", "D", "E", "C"]
    assert select_top_stocks(scan, 1) == ["A", "D", "E"]


def test_selection_with_ties_and_few_stocks() -> None:
    scan = scan_with(C=(50, 50, 50), B=(50, 50, 50), A=(10, 50, 10))
    # Equal in everything: by ticker, as everywhere.
    assert select_top_stocks(scan, 1) == ["B"]
    assert select_top_stocks(scan, 20) == ["B", "C", "A"]
    assert select_top_stocks(scan_with(), 20) == []


def test_selection_prefers_the_stock_that_fits_several_strategies() -> None:
    scan = scan_with(A=(100, 0, 0), B=(100, 0, 0), C=(100, 60, 20), D=(100, 90, 10))
    assert select_top_stocks(scan, 1) == ["D", "C"]
    # Short: D, C, A; medium: D, C, A; long: C, D, A.
    assert select_top_stocks(scan, 3) == ["D", "C", "A"]


def test_enrichment_fetches_the_market_first_and_then_every_stock(
    companies: CompanyStore, settings: Settings
) -> None:
    calendar = [
        earnings_on("A", TODAY + 60 * DAY),
        earnings_on("Z", TODAY + 14 * DAY),
        earnings_on("Z", TODAY + 15 * DAY),
    ]
    provider = FakeCompanyProvider(calendar=calendar, news={"A": [news_item(1), news_item(2)]})
    report = enrich_stocks(["A", "B", "A"], provider, companies, settings.company, now=lambda: NOW)
    month = TODAY - 30 * DAY
    assert provider.requests == [
        ("earnings", None, TODAY, TODAY + 14 * DAY),
        ("earnings", "A", TODAY, TODAY + 120 * DAY),
        ("news", "A", month, TODAY),
        ("earnings", "B", TODAY, TODAY + 120 * DAY),
        ("news", "B", month, TODAY),
    ]
    assert (report.calendar_entries, report.completed, report.new_items) == (1, 2, 2)
    assert not report.unsuccessful
    assert companies.next_earnings("A", TODAY) == calendar[0]
    assert companies.next_earnings("Z", TODAY) == calendar[1]
    again = enrich_stocks(["A"], provider, companies, settings.company, now=lambda: NOW + DAY)
    assert again.new_items == 0


def test_enrichment_goes_on_after_single_failures(
    companies: CompanyStore, settings: Settings
) -> None:
    provider = FakeCompanyProvider(
        news={"A": [news_item(1)]}, failures={"": [DOWN], "A": [DOWN], "B": []}
    )
    report = enrich_stocks(["A", "B"], provider, companies, settings.company, now=lambda: NOW)
    assert (report.calendar_entries, report.calendar_error) == (None, "down")
    assert report.failed == {"A": "down"}
    assert (report.completed, report.new_items) == (1, 1)  # the news of A came through
    assert report.unsuccessful


def test_enrichment_keeps_the_news_beside_a_gap(
    settings: Settings, companies: CompanyStore
) -> None:
    gap = NewsGap((TODAY - 2 * DAY, TODAY - DAY), NOW - 3 * DAY, "too many items")
    provider = FakeCompanyProvider(
        news={"A": [news_item(1)]}, gaps={"A": gap, "B": NewsGap((TODAY,))}
    )
    report = enrich_stocks(["A", "B"], provider, companies, settings.company, now=lambda: NOW)
    assert (report.completed, report.new_items, report.failed) == (2, 1, {})
    assert report.news_gaps == {"A": gap, "B": NewsGap((TODAY,))}
    assert not report.unsuccessful
    assert enrich_notice(report) == (
        "Some news of these top stocks may be missing, because the source cuts off its answer for "
        "a day with a lot of news: A and B. The older news of these top stocks is missing or "
        "incomplete: A."
    )
    assert news_gap_text(gap) == (
        "Some news of 2026-12-21 and 2026-12-22 may be missing: the source cuts off its answer for "
        "a day with a lot of news. News before 2026-12-20 12:00 UTC is missing or incomplete: too "
        "many items."
    )


def test_enrichment_stops_on_a_refused_key_and_when_the_provider_is_down(
    companies: CompanyStore, settings: Settings
) -> None:
    refused = FakeCompanyProvider(failures={"": [KeyRefusedError("bad key")]})
    report = enrich_stocks(["A"], refused, companies, settings.company, now=lambda: NOW)
    assert (report.abort_reason, len(refused.requests)) == ("bad key", 1)
    down = FakeCompanyProvider(failures={ticker: [DOWN] * 2 for ticker in ("", *"ABCD")})
    report = enrich_stocks(list("ABCD"), down, companies, settings.company, now=lambda: NOW)
    assert "5 failures in a row" in str(report.abort_reason)
    assert len(down.requests) == 5


def test_a_run_with_nothing_but_failures_is_unsuccessful(
    companies: CompanyStore, settings: Settings
) -> None:
    assert refresh("AB", known(), companies, settings).unsuccessful
    assert not refresh("", known(), companies, settings).unsuccessful
    assert replace(refresh("A", known("A"), companies, settings), abort_reason="x").unsuccessful
