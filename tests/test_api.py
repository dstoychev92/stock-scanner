"""The web API on a temporary database, without network."""

import json
from contextlib import closing
from dataclasses import asdict, fields, replace
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from stock_scanner.about import DISCLAIMER, app_version
from stock_scanner.api.app import create_app, openapi_document
from stock_scanner.api.schemas import RatingsOut
from stock_scanner.backtest.result import BandMeasure, Regime, Statistic
from stock_scanner.backtest.stats import Summary
from stock_scanner.backtest.subjects import band_subjects, stock_subjects
from stock_scanner.backtest.texts import BACKTEST_NOTES, CHECK_SCOPE_NOTE
from stock_scanner.company.figures import FIGURES as COMPANY_FIGURES
from stock_scanner.company.finnhub_provider import KEY_NAME
from stock_scanner.company.profile_provider import CompanyProfile
from stock_scanner.company.refresh import refresh_figures
from stock_scanner.company.texts import (
    NO_DESCRIPTION_TEXT,
    PROFILE_SOURCE_TEXT,
    UNKNOWN_FACT_TEXT,
    no_profile_text,
)
from stock_scanner.config import REPO_ROOT, Settings, load_settings
from stock_scanner.market_calendar import MarketCalendar
from stock_scanner.market_conditions import COMPONENTS, FIGURES
from stock_scanner.pipeline import run_pipeline
from stock_scanner.prices.store import PriceStore
from stock_scanner.rating import VARIANTS, TimingVariant, rating_color
from stock_scanner.scan import EXCLUSION_REASONS, ScanResult
from stock_scanner.signals.definitions import SIGNALS, SignalGroup
from stock_scanner.signals.engine import DETAIL_COLUMNS
from stock_scanner.storage.app_store import AppStore
from stock_scanner.storage.company_store import CompanyStore
from stock_scanner.storage.profile_store import ProfileStore, StoredProfile
from stock_scanner.texts import CHANGE_TEXT, NO_FIGURES_TEXT, TIMING_ONLY_TEXT
from tests.company_helpers import (
    MAKER,
    NOW,
    SOUND,
    FakeCompanyProvider,
    earnings_on,
    news_item,
    with_metrics,
)
from tests.helpers import FakeProvider, bars_from_closes, scan_bars, tune, with_small_universe

FRIDAY = date(2024, 6, 14)
LOCAL = "http://127.0.0.1"
PAGE = {"accept": "text/html"}


@pytest.fixture
def small(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Settings:
    monkeypatch.setattr(MarketCalendar, "latest_closed_session", lambda self: FRIDAY)
    settings = load_settings(
        REPO_ROOT / "config/defaults.toml", tmp_path / "none.toml", root=tmp_path
    )
    return with_small_universe(settings, tmp_path)


def make_client(settings: Settings, folder: Path, base_url: str = LOCAL) -> TestClient:
    app = create_app(
        settings,
        make_provider=lambda _: FakeProvider(scan_bars()),
        universe_dir=folder,
        web_dist=folder / "dist",
    )
    return TestClient(app, base_url=base_url)


@pytest.fixture
def client(small: Settings, tmp_path: Path) -> TestClient:
    return make_client(small, tmp_path)


@pytest.fixture
def scan(small: Settings, tmp_path: Path) -> ScanResult:
    return run_pipeline(small, FakeProvider(scan_bars()), directory=tmp_path).scan


def test_health(client: TestClient) -> None:
    assert client.get("/api/health").json() == {"status": "ok", "version": app_version()}


def test_meta_is_in_step_with_the_definitions(client: TestClient, small: Settings) -> None:
    meta = client.get("/api/meta").json()
    assert meta["disclaimer"] == DISCLAIMER
    assert {variant["id"]: variant["name"] for variant in meta["variants"]} == {
        variant.value: info.name for variant, info in VARIANTS.items()
    }
    assert meta["default_variant"] == "all_groups"
    assert [
        (signal["id"], signal["group"], signal["name"], signal["description"])
        for signal in meta["signals"]
    ] == [(entry.id, entry.group, entry.name, entry.description) for entry in SIGNALS.values()]

    def ids(key: str) -> list[str]:
        assert all(item["name"] for item in meta[key])
        return [item["id"] for item in meta[key]]

    assert ids("signal_groups") == [group.value for group in SignalGroup]
    assert ids("exclusion_reasons") == EXCLUSION_REASONS
    assert ids("market_components") == COMPONENTS
    assert ids("market_figures") == FIGURES
    assert ids("chart_ranges") == list(small.app.charts.ranges) == ["3m", "1y", "5y", "10y"]
    assert ids("details") == DETAIL_COLUMNS
    assert meta["entry_score"] == {
        "id": "entry",
        "name": "Entry",
        "groups": ["breakout", "pullback", "momentum"],
    }


def test_names_of_the_details_follow_the_settings(small: Settings, tmp_path: Path) -> None:
    changed = tune(small, "signals", sma_short=10)
    details = make_client(changed, tmp_path).get("/api/meta").json()["details"]
    by_id = {item["id"]: (item["name"], item["kind"]) for item in details}
    assert by_id["sma20"] == ("10-day average", "price")
    assert by_id["sma200"] == ("200-day average", "price")
    assert by_id["rsi"] == ("RSI (14 days)", "number")
    assert by_id["m3_above_zero"][1] == "flag"


def test_no_scan_is_stored(client: TestClient) -> None:
    for path in ("latest", "by-date/2024-06-14"):
        response = client.get(f"/api/scan/{path}")
        assert response.status_code == 404
        assert "No scan is stored" in response.json()["detail"]
    assert client.get("/api/scan/runs").json() == []


def test_scan_returns_what_was_saved(client: TestClient, scan: ScanResult, small: Settings) -> None:
    body = client.get("/api/scan/latest").json()
    assert client.get("/api/scan/by-date/2024-06-14").json() == body
    colors = small.rating.color

    assert body["scan_date"] == "2024-06-14"
    assert body["created_at"].endswith("Z")
    assert (body["preset"], body["change_sessions"], body["timing_only"]) == ("small", 5, True)
    assert body["timing_only_count"] == 3
    assert body["counts"] == {
        "members": 4,
        "rated": 3,
        "excluded": 1,
        "excluded_by_reason": scan.counts.excluded_by_reason,
    }

    market = body["market"]
    assert market["score"] == scan.market.score
    assert market["color"] == rating_color(scan.market.score, colors)
    assert market["color"].startswith("hsl(")
    assert market["components"] == scan.market.components
    assert market["figures"] == scan.market.figures
    regime = "market_high" if scan.market.score >= 50 else "market_low"
    assert body["market_regime"] == regime
    assert (market["mkt"], market["text"]) == (True, scan.market.text)

    assert [row["ticker"] for row in body["rows"]] == [row.ticker for row in scan.rows]
    assert [row["ticker"] for row in body["rows"]] == ["AAA", "BBB", "CCC"]
    # BBB and CCC have the same bars.
    ranks = dict.fromkeys(TimingVariant, {"AAA": 1, "BBB": 2, "CCC": 2})
    for sent, row in zip(body["rows"], scan.rows, strict=True):
        assert (sent["name"], sent["sector"], sent["close"]) == (row.name, "Tech", row.close)
        assert (sent["signals"], sent["details"]) == (row.signals, row.details)
        assert sent["group_scores"] == row.group_scores
        for variant, rating in row.ratings.items():
            assert rating.contributions
            assert sent["ratings"][variant] == {
                "rank": ranks[variant][row.ticker],
                "timing": rating.timing,
                "buy": rating.buy,
                "color": rating_color(rating.buy, colors),
                "timing_only": True,
                "timing_change": rating.timing_change,
                "buy_change": rating.buy_change,
                "contributions": rating.contributions,
                "entry_group": rating.entry_group,
                "timing_points": rating.timing,
                "quality_points": None,
            }
        assert sent["quality"] is None
        assert sent["timing_only_reason"] == NO_FIGURES_TEXT
        assert sent["earnings"] == {"date": None, "sessions": None, "soon": False}
        timing = {variant: row.ratings[variant].timing for variant in TimingVariant}
        subjects = stock_subjects(row.group_scores, timing, row.signals, 10)
        assert sent["backtest_subjects"] == [
            {"kind": subject.kind, "key": subject.key} for subject in subjects
        ]
        assert len(subjects) == 3 + len(row.signals)
    assert body["excluded"] == [
        {
            "ticker": "DDD",
            "name": "Delta",
            "sector": "Tech",
            "close": 50.0,
            "reasons": ["traded_value"],
        }
    ]


def test_ratings_shape_has_every_variant() -> None:
    assert list(RatingsOut.model_fields) == list(TimingVariant)


def test_unknown_values_are_null(client: TestClient, scan: ScanResult, small: Settings) -> None:
    market = replace(scan.market, score=None, mkt=None)
    with closing(AppStore(small.storage.app_db)) as store:
        store.save_scan(replace(scan, market=market))
    body = client.get("/api/scan/latest").json()
    assert body["market_regime"] is None
    sent = body["market"]
    assert sent["score"] is sent["color"] is sent["mkt"] is None


def test_timing_only_reason_of_an_old_scan(
    client: TestClient, scan: ScanResult, small: Settings
) -> None:
    rows = [replace(row, timing_only_reason=None) for row in scan.rows]
    with closing(AppStore(small.storage.app_db)) as store:
        store.save_scan(replace(scan, rows=rows))
    [first, *_] = client.get("/api/scan/latest").json()["rows"]
    assert first["timing_only_reason"] == TIMING_ONLY_TEXT


def test_no_backtest_is_stored(client: TestClient) -> None:
    response = client.get("/api/backtest/latest")
    assert response.status_code == 404
    assert response.json() == {"detail": "No backtest is stored yet."}


@pytest.mark.usefixtures("scan")
def test_backtest(client: TestClient, small: Settings) -> None:
    with closing(AppStore(small.storage.app_db)) as store:
        stored = store.latest_backtest()
    assert stored is not None
    body = client.get("/api/backtest/latest").json()
    assert (body["as_of"], body["preset"]) == ("2024-06-14", "small")
    assert body["created_at"].endswith("Z")
    assert body["definition"] == {
        "horizons": [5, 20, 60],
        "default_horizon": 20,
        "band_width": 10,
        "min_cases": 30,
        "market_threshold": 50,
        "benchmark": "SPY",
    }
    assert body["notes"] == BACKTEST_NOTES
    assert body["too_few_cases"] == "fewer than 30 cases"
    assert [regime["id"] for regime in body["regimes"]] == list(Regime)
    assert body["regimes"][2]["name"] == "Days with market conditions below 50"
    assert body["regimes"][2]["today_name"] == "Markets like today's (below 50)"
    assert [measure["id"] for measure in body["measures"]] == list(BandMeasure)

    subjects = {(subject["kind"], subject["key"]): subject for subject in body["subjects"]}
    assert len(subjects) == len(body["subjects"]) == 2 + len(SIGNALS) + 64 + 20
    assert subjects["baseline", "all"]["name"] == "Baseline (all rated stocks)"
    assert subjects["signal", "T1"]["signal"] == "T1"
    band = subjects["band", "best_entry:90"]
    assert (band["name"], band["variant"], band["signal"]) == ("90 to 100", "best_entry", None)

    figures = [field.name for field in fields(Summary)][2:]
    hidden = 0
    for sent, statistic in zip(body["statistics"], stored.statistics, strict=True):
        summary = statistic.summary
        assert (sent["subject"]["kind"], sent["subject"]["key"]) in subjects
        assert (sent["horizon"], sent["regime"]) == (statistic.horizon, statistic.regime)
        assert (sent["cases"], sent["stocks"]) == (summary.cases, summary.stocks)
        assert sent["enough_cases"] == statistic.enough_cases == (summary.cases >= 30)
        if statistic.enough_cases:
            assert [sent[name] for name in figures] == [getattr(summary, name) for name in figures]
            assert sent["mean_over_baseline"] == stored.mean_over_baseline(statistic)
        else:
            hidden += summary.cases > 0
            assert all(sent[name] is None for name in [*figures, "mean_over_baseline"])
        if sent["subject"]["kind"] == "benchmark":
            assert sent["mean_excess_return"] is sent["beat_benchmark_share"] is None
            assert (sent["mean_return"] is not None) == statistic.enough_cases
    assert hidden

    assert [(check["variant"], check["horizon"], check["regime"]) for check in body["checks"]] == [
        (variant, horizon, regime)
        for variant in TimingVariant
        for horizon in (5, 20, 60)
        for regime in Regime
    ]


@pytest.mark.usefixtures("scan")
def test_checks_of_the_ratings(client: TestClient, small: Settings) -> None:
    bands = band_subjects(TimingVariant.BEST_ENTRY, 10)[:3]
    with closing(AppStore(small.storage.app_db)) as store:
        stored = store.latest_backtest()
        assert stored is not None
        statistics = [
            Statistic(band, 5, Regime.ALL, Summary(99, 9, mean, 0, 0, 0, 0, -mean, 0), True)
            for band, mean in zip(bands, (0.01, 0.02, 0.03), strict=True)
        ]
        # Its horizons do not include the default one of the settings.
        definition = replace(stored.definition, horizons=(5,))
        store.save_backtest(replace(stored, statistics=statistics, definition=definition))
    body = client.get("/api/backtest/latest").json()
    assert body["definition"]["default_horizon"] == 5
    check = next(
        check
        for check in body["checks"]
        if (check["variant"], check["regime"]) == ("best_entry", "all")
    )
    assert (check["outcome"], check["label"]) == ("not_confirmed", "Not confirmed by the backtest")
    assert "did better by mean return, but not by return over SPY" in check["sentence"]
    better, worse = check["validations"]
    assert (better["measure"], better["verdict"]) == ("mean_return", "better")
    assert better["correlation"] == pytest.approx(1)
    assert better["sentence"].startswith("Over 5 sessions, higher bands of Best entry did better")
    assert (worse["measure"], worse["verdict"]) == ("mean_excess_return", "worse")
    assert worse["correlation"] == pytest.approx(-1)


def test_scan_runs_are_newest_first(client: TestClient, scan: ScanResult, small: Settings) -> None:
    with closing(AppStore(small.storage.app_db)) as store:
        store.save_scan(replace(scan, scan_date=FRIDAY - timedelta(days=1)))
    runs = client.get("/api/scan/runs").json()
    assert [(run["id"], run["scan_date"]) for run in runs] == [
        (2, "2024-06-13"),
        (1, "2024-06-14"),
    ]
    assert runs[0]["preset"] == "small"
    assert runs[0]["counts"]["rated"] == 3
    # "Latest" is the run added last; by date there is one for each.
    assert client.get("/api/scan/latest").json()["scan_date"] == "2024-06-13"
    assert client.get("/api/scan/by-date/2024-06-14").json()["scan_date"] == "2024-06-14"


def test_invalid_input(client: TestClient) -> None:
    assert client.get("/api/scan/by-date/yesterday").status_code == 422
    assert client.get("/api/stocks/AAA/chart?range=2y").status_code == 422
    assert client.get("/api/stocks/AAA/chart").status_code == 422
    assert client.post("/api/scan/run", json={}).status_code == 422


def test_chart(client: TestClient, small: Settings) -> None:
    with closing(PriceStore(small.storage.price_db)) as store:
        for ticker in ("BRK.B", "^VIX"):
            store.replace_history(ticker, bars_from_closes(range(1, 401)), FRIDAY)

    daily = client.get("/api/stocks/BRK.B/chart?range=3m").json()
    assert (daily["ticker"], daily["range"], daily["interval"]) == ("BRK.B", "3m", "day")
    assert daily["bars"][0] == {
        "date": "2021-04-16",
        "open": 335,
        "high": 335,
        "low": 335,
        "close": 335,
        "volume": 1000,
    }
    assert [average["values"][0] for average in daily["averages"]] == [325.5, 310.5, 235.5]
    assert all(len(average["values"]) == len(daily["bars"]) for average in daily["averages"])
    assert daily["levels"] == {"breakout_level": None, "swing_low": None, "swing_high": None}

    for path in ("^VIX", "%5EVIX", "%5Evix"):
        weekly = client.get(f"/api/stocks/{path}/chart?range=5y").json()
        assert (weekly["ticker"], weekly["interval"]) == ("^VIX", "week")
        assert len(weekly["bars"]) == 80
        assert weekly["averages"][1]["values"][38] is None
        assert weekly["averages"][1]["values"][39] == 200 - 97.5


def test_chart_of_an_unknown_ticker(client: TestClient) -> None:
    response = client.get("/api/stocks/NOPE/chart?range=1y")
    assert response.status_code == 404
    assert response.json() == {"detail": "No prices are cached for NOPE."}


def test_run_job(client: TestClient) -> None:
    assert client.get("/api/scan/status").json()["state"] == "idle"
    response = client.post("/api/scan/run", json={"update_prices": True})
    assert response.status_code == 202
    assert (response.json()["state"], response.json()["phase"]) == ("running", "updating_prices")
    client.app.state.job.wait(60)
    status = client.get("/api/scan/status").json()
    assert (status["state"], status["run_id"]) == ("succeeded", 1)
    assert status["scan_date"] == "2024-06-14"
    assert client.get("/api/scan/latest").status_code == 200


KEY = "fake-key-that-must-stay-secret"


@pytest.fixture
def rated(small: Settings, tmp_path: Path) -> ScanResult:
    """A scan with company data: AAA has all figures, CCC a loss, BBB none at all."""
    company = FakeCompanyProvider(
        fundamentals={
            "AAA": SOUND,
            "CCC": with_metrics(peTTM=None, epsTTM=-1.0, revenueGrowthTTMYoy=None),
        },
        calendar=[earnings_on("AAA", date(2024, 6, 20))],
        news={
            "AAA": [
                *(news_item(number, days_ago=20 - number) for number in range(1, 13)),
                replace(news_item(99, days_ago=30), url="javascript:alert(1)"),
            ]
        },
    )
    return run_pipeline(
        small,
        FakeProvider(scan_bars()),
        company=lambda _: company,
        directory=tmp_path,
        now=lambda: datetime(2024, 6, 15, 12, tzinfo=UTC),
    ).scan


def test_scan_with_company_data(client: TestClient, rated: ScanResult, small: Settings) -> None:
    body = client.get("/api/scan/latest").json()
    assert (body["timing_only"], body["timing_only_count"]) == (False, 1)
    rows = {row["ticker"]: row for row in body["rows"]}
    stored = {row.ticker: row for row in rated.rows}

    quality = rows["AAA"]["quality"]
    expected = stored["AAA"].quality
    assert expected is not None
    assert (quality["available"], quality["total"]) == (9, 9)
    assert quality["rating"] == expected.quality.rating
    assert quality["color"] == rating_color(quality["rating"], small.rating.color)
    assert list(quality["figures"]) == list(COMPANY_FIGURES)
    margin = expected.quality.figures["operating_margin"]
    assert quality["figures"]["operating_margin"] == asdict(margin)
    assert (quality["fetched_at"], quality["quarter"]) == ("2024-06-15T12:00:00Z", "2026-09-30")
    assert rows["AAA"]["earnings"] == {"date": "2024-06-20", "sessions": 3, "soon": True}
    for rating in rows["AAA"]["ratings"].values():
        assert not rating["timing_only"]
        assert rating["timing_points"] == pytest.approx(0.6 * rating["timing"])
        assert rating["quality_points"] == pytest.approx(0.4 * quality["rating"])
        assert rating["timing_points"] + rating["quality_points"] == pytest.approx(rating["buy"])
        assert rating["color"] == rating_color(rating["buy"], small.rating.color)

    figures = rows["CCC"]["quality"]["figures"]
    assert (figures["pe"]["loss"], figures["pe"]["value"], figures["pe"]["score"]) == (
        True,
        None,
        0,
    )
    assert figures["revenue_growth"] == {
        "value": None,
        "score": None,
        "scope": None,
        "group_size": None,
        "loss": False,
    }
    assert rows["BBB"]["quality"] is None
    assert rows["BBB"]["timing_only_reason"] == NO_FIGURES_TEXT
    assert rows["AAA"]["timing_only_reason"] is None
    assert rows["BBB"]["ratings"]["all_groups"]["timing_only"]
    assert rows["BBB"]["earnings"]["date"] is None
    # The backtest is about timing, so the bands are those of the timing ratings.
    timing = rows["AAA"]["ratings"]["best_entry"]["timing"]
    band = f"best_entry:{min(int(timing // 10), 9) * 10}"
    assert {"kind": "band", "key": band} in rows["AAA"]["backtest_subjects"]


def test_meta_about_company_data(client: TestClient) -> None:
    meta = client.get("/api/meta").json()
    assert meta["company_figures"] == [asdict(figure) for figure in COMPANY_FIGURES.values()]
    assert meta["figure_scopes"][1] == {"id": "sector", "name": "Sector"}
    buy = meta["buy_rating"]
    assert (buy["timing_weight"], buy["quality_weight"]) == pytest.approx((0.6, 0.4))
    assert (buy["change"], buy["check_scope"]) == (CHANGE_TEXT, CHECK_SCOPE_NOTE)
    assert meta["earnings_flag"]["id"] == "EARN"
    assert "within 5 sessions" in meta["earnings_flag"]["description"]
    assert "top 20 stocks of each rating" in meta["news"]


@pytest.mark.usefixtures("rated")
def test_news(client: TestClient) -> None:
    body = client.get("/api/stocks/aaa/news").json()
    assert (body["ticker"], body["total"], len(body["items"])) == ("AAA", 13, 10)
    assert body["items"][0] == {
        "headline": "Headline 12",
        "source": "Wire",
        "published_at": "2026-12-15T12:00:00Z",
        "link": "https://news/12",
        "summary": "Text",
    }
    everything = client.get("/api/stocks/AAA/news?limit=20").json()["items"]
    assert (len(everything), everything[-1]["link"]) == (13, None)
    assert client.get("/api/stocks/BBB/news").json() == {"ticker": "BBB", "total": 0, "items": []}
    for limit in (0, 501):
        assert client.get(f"/api/stocks/AAA/news?limit={limit}").status_code == 422


def test_company_of_a_stock(client: TestClient, small: Settings) -> None:
    address = "/api/stocks/brk-b/company"
    nothing = client.get(address).json()
    assert nothing == {
        "ticker": "BRK.B",
        "is_stored": False,
        "name": None,
        "summary": None,
        "message": no_profile_text(None),
        "facts": [],
        "website": None,
        "source": PROFILE_SOURCE_TEXT,
        "fetched_at": None,
    }
    with closing(ProfileStore(small.storage.app_db)) as store:
        store.add_failure("BRK.B", NOW, "down")
        assert client.get(address).json()["message"].endswith("failed. Reason: down.")
        store.add(StoredProfile("BRK.B", NOW, MAKER))
    body = client.get(address).json()
    assert (body["is_stored"], body["message"], body["name"]) == (True, None, MAKER.name)
    assert body["summary"] == "Maker Corp. makes tools. It sells them in the U.S. and Canada."
    assert (body["website"], body["fetched_at"]) == (MAKER.website, "2026-12-23T12:00:00Z")
    facts = {fact["id"]: fact for fact in body["facts"]}
    assert facts["size"] == {
        "id": "size",
        "name": "Size by market value",
        "kind": "usd",
        "text": "Medium-sized company",
        "number": 3e9,
        "missing": None,
    }
    assert (facts["employees"]["kind"], facts["employees"]["number"]) == ("count", 1200)


def test_company_has_the_sector_that_the_ratings_use(client: TestClient, small: Settings) -> None:
    with closing(ProfileStore(small.storage.app_db)) as store:
        for ticker in ("AAA", "EXTRA"):
            store.add(StoredProfile(ticker, NOW, MAKER))

    def sector_and_industry(ticker: str) -> list[str]:
        facts = client.get(f"/api/stocks/{ticker}/company").json()["facts"]
        return [fact["text"] for fact in facts[:2]]

    assert sector_and_industry("AAA") == ["Tech", "Tools & Accessories"]
    assert sector_and_industry("EXTRA") == ["Industrials", "Tools & Accessories"]


def test_company_with_missing_parts(client: TestClient, small: Settings) -> None:
    with closing(ProfileStore(small.storage.app_db)) as store:
        store.add(StoredProfile("AAA", NOW, CompanyProfile(website="javascript:alert(1)")))
    body = client.get("/api/stocks/AAA/company").json()
    assert (body["is_stored"], body["name"], body["website"]) == (True, None, None)
    assert (body["summary"], body["message"]) == (None, NO_DESCRIPTION_TEXT)
    # The sector is known from the member list.
    assert [fact["missing"] for fact in body["facts"]] == [None] + [UNKNOWN_FACT_TEXT] * 4


def test_company_status_without_a_key(client: TestClient) -> None:
    body = client.get("/api/company/status").json()
    assert (body["members"], body["with_figures"], body["due"]) == (4, 0, 4)
    assert body["oldest"] is body["newest"] is None
    assert body["key_configured"] is False
    assert "FINNHUB_API_KEY is not set" in body["notice"]


def test_company_status_never_shows_the_key(
    client: TestClient, small: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv(KEY_NAME, KEY)
    response = client.get("/api/company/status")
    assert KEY not in response.text
    assert response.json()["key_configured"] is True
    assert "all buy ratings are timing-only" in response.json()["notice"]
    members = ["AAA", "BBB", "CCC", "DDD"]
    with closing(CompanyStore(small.storage.app_db)) as store:
        for tickers in (members[:3], members):
            provider = FakeCompanyProvider(dict.fromkeys(tickers, SOUND))
            refresh_figures(tickers, provider, store, small.company)
            body = client.get("/api/company/status").json()
            assert (body["with_figures"], body["due"]) == (len(tickers), 4 - len(tickers))
            assert (body["notice"] is None) == (tickers == members)
    assert body["oldest"] <= body["newest"]


def test_failed_job_shows_its_error(client: TestClient) -> None:
    client.post("/api/scan/run", json={"update_prices": False})
    client.app.state.job.wait(60)
    status = client.get("/api/scan/status").json()
    assert status["state"] == "failed"
    assert "benchmark" in status["error"]


def test_only_one_job_at_a_time(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    # The worker never gets to work, so the first job stays in the running state.
    monkeypatch.setattr("stock_scanner.jobs.PipelineJob._run", lambda *_: None)
    assert client.post("/api/scan/run", json={"update_prices": True}).status_code == 202
    response = client.post("/api/scan/run", json={"update_prices": True})
    assert response.status_code == 409
    assert response.json() == {"detail": "A scan is already running."}
    assert client.get("/api/scan/status").json()["state"] == "running"


def test_without_a_built_web_app(client: TestClient) -> None:
    response = client.get("/")
    assert response.status_code == 200
    assert "pnpm build" in response.text
    assert client.get("/api/nothing").json() == {"detail": "There is no /api/nothing."}


def test_with_a_built_web_app(small: Settings, tmp_path: Path) -> None:
    assets = tmp_path / "dist" / "assets"
    assets.mkdir(parents=True)
    (tmp_path / "dist" / "index.html").write_text("<title>app</title>")
    (assets / "app.js").write_text("run()")
    client = make_client(small, tmp_path)
    assert client.get("/").text == "<title>app</title>"
    assert client.get("/assets/app.js").text == "run()"
    # Client-side routes, also with a dot in the last part.
    for path in ("/scanner", "/stocks/BRK.B"):
        assert client.get(path, headers=PAGE).text == "<title>app</title>"
    assert client.get("/assets/old.js").status_code == 404
    assert client.get("/%2e%2e/small.csv").status_code == 404
    for path in ("/api/nothing", "/api/scan/nothing", "/api/"):
        response = client.get(path, headers=PAGE)
        assert response.status_code == 404
        assert response.json()["detail"]
    assert client.get("/api/health").status_code == 200


def test_requests_under_another_host_name_are_refused(small: Settings, tmp_path: Path) -> None:
    assert make_client(small, tmp_path, "http://evil.example").get("/api/health").is_error
    assert make_client(small, tmp_path, "http://localhost:5173").get("/api/health").is_success


def test_committed_openapi_document_is_current(settings: Settings) -> None:
    committed = (REPO_ROOT / "web" / "openapi.json").read_text(encoding="utf-8")
    assert json.loads(committed) == json.loads(openapi_document(settings)), (
        "web/openapi.json is out of date. Run 'pnpm gen:api' in web/: it runs "
        "'uv run python -m stock_scanner.cli api schema --out web/openapi.json' "
        "and generates the TypeScript types from it."
    )
