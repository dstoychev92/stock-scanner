"""Buy ratings made of timing and quality, the earnings flag, and what is stored of them."""

from collections.abc import Iterator
from dataclasses import replace
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path

import pytest

from stock_scanner.company.earnings import next_earnings
from stock_scanner.company.overview import FiguresCoverage, scan_quality
from stock_scanner.company.refresh import refresh_figures
from stock_scanner.company.texts import figures_notice
from stock_scanner.config import Settings
from stock_scanner.market_calendar import MarketCalendar
from stock_scanner.market_conditions import MarketDay
from stock_scanner.quality import CompanyQuality, DatedQuality, QualityForScan, ReportingPeriods
from stock_scanner.rating import TimingVariant
from stock_scanner.scan import (
    NextEarnings,
    ScanCounts,
    ScanResult,
    ScanRow,
    StockRating,
    rate_scan,
    rating_ranks,
    with_earnings,
)
from stock_scanner.storage.app_store import AppStore
from stock_scanner.storage.company_store import CompanyStore
from tests.company_helpers import NOW, SOUND, TODAY, FakeCompanyProvider, earnings_on, with_metrics

ALL, BEST = TimingVariant.ALL_GROUPS, TimingVariant.BEST_ENTRY
DAY = timedelta(days=1)


@pytest.fixture
def companies(tmp_path: Path) -> Iterator[CompanyStore]:
    opened = CompanyStore(tmp_path / "app.sqlite")
    yield opened
    opened.close()


def timing_scan(**ratings: tuple[float, float, float | None]) -> ScanResult:
    """Build a scan from each stock's two timing ratings and their common change."""

    def rating(value: float, change: float | None) -> StockRating:
        return StockRating(value, value, True, change, change, {"trend": value}, None, value)

    rows = [
        ScanRow(
            ticker,
            ticker,
            "Tech",
            10.0,
            {"all_groups": rating(a, change), "best_entry": rating(b, change)},
            {},
            [],
            {},
        )
        for ticker, (a, b, change) in ratings.items()
    ]
    counts = ScanCounts(len(rows), len(rows), {})
    market = MarketDay(None, {}, {}, None, "")
    return ScanResult(TODAY, NOW, "small", counts, market, 5, rows, [])


def quality_of(earlier: dict[str, float] | None = None, **ratings: float | None) -> QualityForScan:
    current = {
        ticker: DatedQuality(
            CompanyQuality(rating, {}, 0, None, None), NOW, ReportingPeriods(None, None)
        )
        for ticker, rating in ratings.items()
    }
    reasons = {ticker: "No rating." for ticker, rating in ratings.items() if rating is None}
    return QualityForScan(current, earlier or {}, reasons)


def rate(scan: ScanResult, quality: QualityForScan, settings: Settings) -> dict[str, ScanRow]:
    return {row.ticker: row for row in rate_scan(scan, quality, settings.rating, NOW).rows}


# Ratings


def test_buy_rating_and_its_parts(settings: Settings) -> None:
    scan = timing_scan(A=(80, 50, None), B=(70, 60, None), C=(40, 30, None))
    rows = rate(scan, quality_of(A=30.0, B=None), settings)
    first = rows["A"].ratings[ALL]
    assert (first.timing, first.buy) == (80, pytest.approx(0.6 * 80 + 0.4 * 30))
    assert (first.timing_points, first.quality_points) == pytest.approx((48, 12))
    assert not first.timing_only
    assert rows["A"].ratings[BEST].buy == pytest.approx(0.6 * 50 + 0.4 * 30)
    # Without a snapshot, or with one from which no figure could be ranked.
    for ticker, timing in (("B", 70), ("C", 40)):
        rating = rows[ticker].ratings[ALL]
        assert (rating.buy, rating.timing_only) == (timing, True)
        assert (rating.timing_points, rating.quality_points) == (timing, None)
    assert rows["B"].quality is not None
    assert rows["C"].quality is None
    assert [rows[t].timing_only_reason for t in "AB"] == [None, "No rating."]


def test_ranks_and_order_use_the_buy_rating(settings: Settings) -> None:
    scan = timing_scan(A=(80, 80, None), B=(70, 70, None), C=(60, 60, None))
    rated = rate_scan(scan, quality_of(A=0.0, C=100.0), settings.rating, NOW)
    assert [row.ticker for row in rated.rows] == ["C", "B", "A"]  # 76, 70 and 48
    assert rating_ranks(rated.rows, BEST) == {"C": 1, "B": 2, "A": 3}
    assert (rated.timing_only, rated.timing_only_count) == (False, 1)
    assert rate_scan(scan, quality_of(), settings.rating, NOW).timing_only


def test_changes(settings: Settings) -> None:
    stocks = {ticker: (80.0, 80.0, 10.0) for ticker in ("BOTH", "NEITHER", "LOST", "GAINED")}
    scan = timing_scan(**stocks, YOUNG=(80, 80, None))
    earlier = {"BOTH": 20.0, "LOST": 20.0, "YOUNG": 20.0}
    rows = rate(scan, quality_of(earlier, BOTH=30.0, GAINED=30.0, YOUNG=30.0), settings)
    changes = {ticker: row.ratings[ALL].buy_change for ticker, row in rows.items()}
    assert changes == {
        "BOTH": pytest.approx(0.6 * 10 + 0.4 * 10),
        "NEITHER": 10,
        "LOST": None,
        "GAINED": None,
        "YOUNG": None,
    }
    assert {row.ratings[ALL].timing_change for row in rows.values()} == {10, None}


def test_rating_again_gives_the_same_as_rating_once(settings: Settings) -> None:
    scan = timing_scan(A=(80, 50, 5), B=(70, 60, -5))
    quality = quality_of({"A": 40.0}, A=30.0)
    once = rate_scan(scan, quality, settings.rating, NOW)
    assert rate_scan(once, quality, settings.rating, NOW) == once
    first = rate_scan(scan, quality_of(B=90.0), settings.rating, NOW)
    assert rate_scan(first, quality, settings.rating, NOW) == once


# Quality on the two dates


def download(store: CompanyStore, settings: Settings, moment: datetime, **growths: float) -> None:
    """Store a snapshot of each company; they differ in revenue growth only."""
    figures = {ticker: with_metrics(revenueGrowthTTMYoy=value) for ticker, value in growths.items()}
    refresh_figures(
        list(figures), FakeCompanyProvider(figures), store, settings.company, now=lambda: moment
    )


def test_quality_of_the_earlier_date(companies: CompanyStore, settings: Settings) -> None:
    earlier = TODAY - 7 * DAY
    before = datetime.combine(earlier, time(8), UTC)
    # B rose from below A to above it; C came only later, and its first figures count.
    download(companies, settings, before, A=20.0, B=10.0)
    download(companies, settings, NOW - 3 * DAY, C=30.0)
    download(companies, settings, NOW, B=25.0)
    with_later = dict.fromkeys(["A", "B", "C", "NEVER"], "Tech")
    result = scan_quality(companies, with_later, settings, NOW, earlier)
    assert sorted(result.current) == ["A", "B", "C"]
    assert result.current["B"].fetched_at == NOW

    # The other eight figures are the same in all three companies, so each scores 50.
    def ratings(**growth_scores: float) -> dict[str, float]:
        return {
            ticker: pytest.approx((score + 8 * 50) / 9) for ticker, score in growth_scores.items()
        }

    assert result.earlier == ratings(A=50, B=0, C=100)
    current = {ticker: entry.quality.rating for ticker, entry in result.current.items()}
    assert current == ratings(A=0, B=50, C=100)


def test_quality_before_the_first_download_is_that_of_the_first(
    companies: CompanyStore, settings: Settings
) -> None:
    download(companies, settings, NOW, A=1.0, B=2.0)
    result = scan_quality(companies, dict.fromkeys("AB", "Tech"), settings, NOW, TODAY - 7 * DAY)
    current = {ticker: entry.quality.rating for ticker, entry in result.current.items()}
    assert result.earlier == current
    assert scan_quality(companies, {"A": "Tech"}, settings, NOW, None).earlier == {}


def test_figures_that_are_too_old_do_not_count(companies: CompanyStore, settings: Settings) -> None:
    download(companies, settings, NOW - 25 * DAY, A=1.0)
    result = scan_quality(companies, {"A": "Tech"}, settings, NOW, TODAY - 7 * DAY)
    assert result.current == {}
    assert list(result.earlier) == ["A"]


def test_reasons_for_no_quality_rating(companies: CompanyStore, settings: Settings) -> None:
    none = dict.fromkeys(SOUND.metrics)
    few = replace(SOUND, metrics={**none, "revenueGrowthTTMYoy": 1.0}, annual={}, quarterly={})
    enough = replace(few, metrics={**none, "peTTM": 9.0, "revenueGrowthTTMYoy": 1.0})
    enough = replace(enough, quarterly=SOUND.quarterly)
    provider = FakeCompanyProvider({"FEW": few, "ENOUGH": enough, "OLD": SOUND})
    refresh_figures(["OLD"], provider, companies, settings.company, now=lambda: NOW - 22 * DAY)
    refresh_figures(["FEW", "ENOUGH"], provider, companies, settings.company, now=lambda: NOW)
    sectors = dict.fromkeys(["FEW", "ENOUGH", "OLD", "NEVER"], "Tech")
    quality = scan_quality(companies, sectors, settings, NOW, None)
    # Revenue growth and the surprise; ENOUGH also has the price, the cash flow and the debt.
    available = {ticker: entry.quality.available for ticker, entry in quality.current.items()}
    assert available == {"FEW": 2, "ENOUGH": 5}
    assert quality.current["FEW"].quality.rating is None
    assert quality.current["ENOUGH"].quality.rating is not None
    assert quality.reasons == {
        "FEW": "Only 2 of 9 figures available (at least 5 needed).",
        "OLD": "The company figures are too old: downloaded on 2026-12-01, usable for 21 days.",
        "NEVER": "No company figures are stored for this stock.",
    }


# Earnings dates. 25 December 2026 is a Friday, so the exchange is closed for three days.


@pytest.mark.parametrize(
    ("day", "sessions", "soon"),
    [
        (date(2026, 12, 24), 1, True),
        (date(2026, 12, 28), 2, True),
        (date(2026, 12, 31), 5, True),
        (date(2027, 1, 4), 6, False),
    ],
)
def test_sessions_until_the_report(
    companies: CompanyStore, settings: Settings, day: date, sessions: int, soon: bool
) -> None:
    companies.add_earnings_dates([earnings_on("A", day)], NOW, TODAY, TODAY + 60 * DAY)
    calendar = MarketCalendar(settings.market)
    result = next_earnings(companies, ["A", "B"], TODAY, settings.scan, calendar)
    assert result == {
        "A": NextEarnings(day, sessions, soon),
        "B": NextEarnings(None, None, False),
    }


def test_a_report_on_the_scan_date_is_over(companies: CompanyStore, settings: Settings) -> None:
    dates = [earnings_on("A", TODAY), earnings_on("B", TODAY), earnings_on("B", TODAY + 5 * DAY)]
    companies.add_earnings_dates(dates, NOW, TODAY, TODAY + 60 * DAY)
    calendar = MarketCalendar(settings.market)
    result = next_earnings(companies, ["A", "B"], TODAY, settings.scan, calendar)
    assert result["A"].date is None
    assert result["B"] == NextEarnings(TODAY + 5 * DAY, 2, True)


def test_the_flag_changes_no_rating(settings: Settings) -> None:
    scan = rate_scan(timing_scan(A=(80, 50, 5)), quality_of(A=30.0), settings.rating, NOW)
    flagged = with_earnings(scan, {"A": NextEarnings(TODAY + DAY, 1, True)})
    assert flagged.rows[0].earnings is not None
    assert flagged.rows[0].ratings == scan.rows[0].ratings


# Storage


def test_round_trip_with_company_data(
    companies: CompanyStore, settings: Settings, tmp_path: Path
) -> None:
    download(companies, settings, NOW, A=1.0, B=2.0)
    quality = scan_quality(companies, dict.fromkeys("ABC", "Tech"), settings, NOW, None)
    scan = timing_scan(A=(80, 50, 5), B=(10, 20, None), C=(5, 5, 1))
    scan = with_earnings(
        rate_scan(scan, quality, settings.rating, NOW),
        {
            "A": NextEarnings(TODAY + DAY, 1, True),
            "B": NextEarnings(None, None, False),
            "C": NextEarnings(TODAY + 60 * DAY, 40, False),
        },
    )
    store = AppStore(tmp_path / "scans.sqlite")
    store.save_scan(scan)
    loaded = store.latest_scan()
    store.close()
    assert loaded == scan
    assert loaded is not None
    assert loaded.rows[0].quality is not None
    assert loaded.rows[0].quality.quality.available == 9


# Notices


def coverage(members: int, with_figures: int, due: int) -> FiguresCoverage:
    return FiguresCoverage(members, with_figures, with_figures, due, None, None, {}, [], {})


def test_notice_about_company_figures(settings: Settings) -> None:
    def notice(*counts: int, problem: str | None = None) -> str | None:
        return figures_notice(coverage(*counts), problem, settings.company)

    assert notice(1502, 1502, 0) is None
    first = notice(1502, 0, 1502)
    assert first is not None
    assert "downloads the figures of 1,502 stocks, which takes about an hour." in first
    some = notice(1502, 1400, 250)
    assert some is not None
    assert "at least 7 days old for 250 of 1,502 stocks" in some
    assert "which takes about 10 minutes." in some
    assert "less than 5 minutes" in str(notice(1502, 1500, 3))
    assert "KEY is not set. Until then" in str(notice(1502, 1502, 0, problem="KEY is not set"))
