"""The base rate and the input document of the explanations."""

import json
from dataclasses import replace
from datetime import UTC, datetime, timedelta

import pytest

from stock_scanner.backtest.result import BacktestResult
from stock_scanner.backtest.subjects import BASELINE, Subject, SubjectKind, stock_subjects
from stock_scanner.config import Settings
from stock_scanner.explain.base_rate import base_rate
from stock_scanner.explain.inputs import StockInput, build_input
from stock_scanner.explain.schema import Direction
from stock_scanner.explain.texts import BASE_RATE_NOTE, STATISTIC_FIELDS, STATISTICS_LAYOUT_TEXT
from stock_scanner.scan import ScanResult
from stock_scanner.strategies import STRATEGIES, Strategy
from tests.company_helpers import news_item
from tests.explain_helpers import with_share
from tests.helpers import tune

SmallScan = tuple[ScanResult, BacktestResult]
GROUPS = Subject(SubjectKind.GROUPS, "trend+momentum")


def build(small: SmallScan, settings: Settings, position: int = 0, news: tuple = ()) -> StockInput:
    scan, backtest = small
    return build_input(scan, scan.rows[position], backtest, news, settings)


def test_base_rate_of_the_same_signal_groups(small_scan: SmallScan) -> None:
    backtest = with_share(small_scan[1], GROUPS, 0.6184, cases=412)
    rate = base_rate(backtest, GROUPS, 20)
    assert rate is not None
    assert (rate.above_percent, rate.cases, rate.fallback) == (61.8, 412, False)
    assert rate.past_days == "Trend + Momentum"
    assert rate.percent(Direction.ABOVE) == 61.8
    assert rate.percent(Direction.BELOW) == 38.2


@pytest.mark.parametrize("known", [True, False])
def test_base_rate_falls_back_to_all_stock_days(small_scan: SmallScan, known: bool) -> None:
    backtest = with_share(small_scan[1], BASELINE, 0.55, cases=9000)
    if known:
        backtest = with_share(backtest, GROUPS, 1.0, cases=29, enough=False)
    rate = base_rate(backtest, GROUPS, 20)
    assert rate is not None
    assert (rate.above_percent, rate.cases, rate.fallback) == (55.0, 9000, True)


def test_no_base_rate_without_enough_cases_of_any_kind(small_scan: SmallScan) -> None:
    backtest = with_share(small_scan[1], BASELINE, 0.55, cases=3, enough=False)
    assert base_rate(backtest, GROUPS, 20) is None


def test_document_of_a_stock(small_scan: SmallScan, settings: Settings) -> None:
    scan, _ = small_scan
    stock = build(small_scan, settings, news=(news_item(1),))
    document = json.loads(stock.text)
    assert (document["ticker"], document["name"], document["sector"]) == ("AAA", "Alpha", "Tech")
    assert document["scan_date"] == "2024-06-14"
    assert document["close"] == 399
    ratings = document["ratings"]
    strategies = ratings["strategies"]
    assert [entry["strategy"] for entry in strategies] == [
        description.name for description in STRATEGIES.values()
    ]
    # Quality is 50; its weight is 0, 0.2 and 0.5.
    assert [entry["signs"] for entry in strategies] == [50.0, 66.7, 75.0]
    assert [entry["rating"] for entry in strategies] == [50.0, 63.3, 62.5]
    assert [entry["quality_points"] for entry in strategies] == [0.0, 10.0, 25.0]
    assert strategies[1]["components"][0] == {"name": "Uptrend", "score": 50, "points": 13.3}
    assert ratings["best_strategy"] == "Medium-term"
    assert ratings["quality"] == 50
    assert ratings["group_scores"]["Volume"] == 100
    assert [signal["id"] for signal in document["active_signals"]] == ["T1", "T4", "B2", "V1", "V2"]
    assert document["history"] == []
    assert document["news_adjustment_limits"] == {"min": -15, "max": 15}
    assert document["company_quality"]["figures_available"] == 9
    sign = next(f for f in document["company_quality"]["figures"] if "sign" in f["name"])
    assert sign["value"] == "positive"
    assert document["market"]["market_conditions"] == round(scan.market.score or 0)
    assert document["earnings"]["next_report"] is None
    outlook = document["outlook"]
    assert outlook["base_rate_note"] == BASE_RATE_NOTE
    assert [(r["horizon_sessions"], r["fallback"]) for r in outlook["base_rates"]] == [
        (5, False),
        (20, True),
    ]
    assert outlook["base_rates"][1] == {
        "horizon_sessions": 20,
        "above_percent": 33.3,
        "below_percent": 66.7,
        "cases": 93,
        "past_days": "Baseline (all rated stocks)",
        "fallback": True,
    }
    assert stock.ratings == {
        strategy: scan.rows[0].ratings[strategy].rating for strategy in Strategy
    }


def test_stock_without_quality(small_scan: SmallScan, settings: Settings) -> None:
    document = json.loads(build(small_scan, settings, position=2).text)
    assert document["company_quality"] is None
    assert document["ratings"]["no_quality_reason"]
    strategies = document["ratings"]["strategies"]
    assert [entry["signs_only"] for entry in strategies] == [False, True, True]


def test_figures_with_too_few_cases_are_absent(small_scan: SmallScan, settings: Settings) -> None:
    scan, backtest = small_scan
    row = scan.rows[0]
    signs = {strategy: row.ratings[strategy].signs for strategy in Strategy}
    subjects = stock_subjects(row.group_scores, signs, row.signals, 10)
    marked = with_share(backtest, subjects[0], 0.98765, cases=17, enough=False)
    document = json.loads(build((scan, marked), settings).text)
    entry = document["backtest"]["this_stock_today"][0]
    assert entry["name"] == "Trend + Breakout + Volume"
    assert "all" not in entry["statistics"].get("20", {})
    allowed = {
        (statistic.horizon, statistic.regime.value, statistic.summary.cases)
        for statistic in marked.statistics
        if statistic.enough_cases
    }
    parts = document["backtest"]["references"] + document["backtest"]["this_stock_today"]
    shown = [
        (int(horizon), regime, figures)
        for part in parts
        for horizon, by_regime in part["statistics"].items()
        for regime, figures in by_regime.items()
    ]
    assert shown
    assert all((h, regime, figures["cases"]) in allowed for h, regime, figures in shown)
    assert all(set(figures) <= set(STATISTIC_FIELDS) for *_, figures in shown)
    assert "98.8" not in json.dumps(entry)


@pytest.mark.parametrize(
    ("score", "today", "shown"),
    [
        (80.0, "market_high", {"all", "market_high"}),
        (20.0, "market_low", {"all", "market_low"}),
        (None, None, {"all"}),
    ],
)
def test_only_all_days_and_todays_regime_are_given(
    small_scan: SmallScan,
    settings: Settings,
    score: float | None,
    today: str | None,
    shown: set[str],
) -> None:
    scan, backtest = small_scan
    # Every figure is known, so that only the choice of regimes can leave one out.
    known = next(entry.summary for entry in backtest.statistics if entry.enough_cases)
    statistics = [replace(e, summary=known, enough_cases=True) for e in backtest.statistics]
    backtest = replace(backtest, statistics=statistics)
    scan = replace(scan, market=replace(scan.market, score=score))
    section = json.loads(build((scan, backtest), settings).text)["backtest"]
    assert section["todays_market_regime"] == today
    assert section["statistics_layout"] == STATISTICS_LAYOUT_TEXT
    assert "todays_market_regime" in STATISTICS_LAYOUT_TEXT
    assert set(section["market_regimes"]) == shown
    assert {check["market_regime"] for check in section["rating_checks"]} == shown
    for part in ("references", "this_stock_today"):
        figures = [by for entry in section[part] for by in entry["statistics"].values()]
        assert set().union(*figures) == shown


def test_document_says_whether_ratings_are_confirmed(
    small_scan: SmallScan, settings: Settings
) -> None:
    checks = json.loads(build(small_scan, settings).text)["backtest"]["rating_checks"]
    # Each strategy at its own horizons, for all days and for those like today.
    assert len(checks) == (1 + 2 + 2) * 2
    assert all(check["result"] for check in checks)


def test_equal_data_gives_an_equal_fingerprint(small_scan: SmallScan, settings: Settings) -> None:
    scan, backtest = small_scan
    news = [news_item(1, 3), news_item(2, 1)]
    first = build_input(scan, scan.rows[0], backtest, news, settings)
    later = scan.created_at + timedelta(hours=3)
    row = scan.rows[0]
    assert row.quality is not None
    again = replace(row, quality=replace(row.quality, fetched_at=later), signals=row.signals[::-1])
    second = build_input(
        replace(scan, created_at=later),
        again,
        replace(backtest, created_at=later, statistics=backtest.statistics[::-1]),
        news[::-1],
        settings,
    )
    assert first.text == second.text
    assert first.fingerprint == second.fingerprint
    changed = build_input(scan, row, backtest, news[:1], settings)
    assert changed.fingerprint != first.fingerprint


def test_news_is_limited_and_newest_first(small_scan: SmallScan, settings: Settings) -> None:
    settings = tune(settings, "explain", max_news=2)
    news = (news_item(1, 5), news_item(2, 1), news_item(3, 3))
    old = replace(news_item(4), published_at=datetime(2024, 1, 1, tzinfo=UTC))
    stock = build(small_scan, settings, news=(*news, old))
    document = json.loads(stock.text)
    assert [(item["id"], item["headline"]) for item in document["news"]] == [
        ("N1", "Headline 2"),
        ("N2", "Headline 3"),
    ]
    assert {item_id: item.provider_id for item_id, item in stock.news.items()} == {"N1": 2, "N2": 3}
    assert "https://" not in stock.text
    only_old = build(small_scan, settings, news=(old,))
    assert json.loads(only_old.text)["news"] == []


def keys_of(value: object) -> set[str]:
    if isinstance(value, dict):
        return set(value).union(*(keys_of(part) for part in value.values()))
    if isinstance(value, list):
        return set().union(*(keys_of(part) for part in value))
    return set()


def test_no_place_for_holdings(small_scan: SmallScan, settings: Settings) -> None:
    document = json.loads(build(small_scan, settings, news=(news_item(1),)).text)
    assert set(document) == {
        "scan_date",
        "ticker",
        "name",
        "sector",
        "close",
        "ratings",
        "active_signals",
        "indicators",
        "invalidation",
        "market",
        "earnings",
        "company_quality",
        "backtest",
        "outlook",
        "news",
        "news_adjustment_limits",
        "history",
        "approved_lessons",
    }
    words = ("shares", "position", "holding", "portfolio", "amount", "quantity", "owned", "budget")
    assert not [key for key in keys_of(document) if any(word in key.lower() for word in words)]
