"""The scan on a small universe in a temporary price cache, and its storage."""

from collections.abc import Iterator
from dataclasses import replace
from datetime import UTC, date
from pathlib import Path

import pandas as pd
import pytest

from stock_scanner.analysis import ScanError, analyse_universe, find_scan_date
from stock_scanner.config import Settings
from stock_scanner.eligibility import FILTER_NAMES
from stock_scanner.prices.adjust import adjusted_bars
from stock_scanner.prices.store import PriceStore
from stock_scanner.rating import TimingVariant, group_scores, timing_ratings
from stock_scanner.scan import (
    ScanResult,
    ScanRow,
    rating_ranks,
    run_scan,
    sort_rows,
)
from stock_scanner.signals.engine import compute_signals, compute_universe_signals
from stock_scanner.storage.app_store import AppStore
from tests.helpers import bars_from_closes, tune
from tests.test_universe_signals import random_bars

ALL, BEST = TimingVariant.ALL_GROUPS, TimingVariant.BEST_ENTRY
SESSIONS = 400
VOLUME = 10_000_000.0


def rising(sessions: int = SESSIONS, start: float = 100.0) -> pd.DataFrame:
    return bars_from_closes([start + day / 4 for day in range(sessions)]).assign(volume=VOLUME)


def flat(price: float) -> pd.DataFrame:
    return bars_from_closes([price] * SESSIONS).assign(volume=VOLUME)


DATES = rising().index
SCAN_DATE = DATES[-2]

# Every ticker ends on the scan date, except NEWER, OLD and the reference tickers.
UNIVERSE = {
    "UPB": rising().iloc[:-1],
    "UPA": rising().iloc[:-1],
    "FLAT": flat(50.0).iloc[:-1],
    "NEWER": random_bars(2, SESSIONS, "2020-01-06").assign(volume=VOLUME),
    **{
        f"R{seed}": random_bars(seed, SESSIONS, "2020-01-06").iloc[:-1].assign(volume=VOLUME)
        for seed in range(3, 13)
    },
    "CHEAP": flat(4.0).iloc[:-1],
    "YOUNG": rising().iloc[-61:-1].assign(volume=100.0),
    "FRESH": rising().iloc[-251:-1],
    "OLD": rising().iloc[:-3],
}
NO_BARS = "GONE"


@pytest.fixture
def lists(tmp_path: Path) -> Path:
    tickers = [*UNIVERSE, NO_BARS]
    members = pd.DataFrame(
        {"ticker": tickers, "name": [f"{ticker} Inc." for ticker in tickers], "sector": "Tech"}
    )
    members.to_csv(tmp_path / "small.csv", index=False)
    return tmp_path


@pytest.fixture
def small(settings: Settings) -> Settings:
    changed = tune(settings, "universe", preset="small", presets={"small": ["small"]})
    return tune(changed, "scan", min_date_coverage=0.9)


@pytest.fixture
def cache(store: PriceStore) -> PriceStore:
    vix = bars_from_closes([15.0 + day % 10 for day in range(SESSIONS)])
    for ticker, bars in {**UNIVERSE, "SPY": rising(), "^VIX": vix}.items():
        store.replace_history(ticker, bars, date(2020, 1, 1))
    return store


@pytest.fixture
def result(cache: PriceStore, small: Settings, lists: Path) -> ScanResult:
    return run_scan(analyse_universe(cache, small, directory=lists), small)


def test_scan_date_is_the_newest_that_most_stocks_have(result: ScanResult) -> None:
    # NEWER and the benchmark have a bar one session later.
    assert result.scan_date == SCAN_DATE.date()
    assert result.created_at.tzinfo == UTC
    assert result.preset == "small"


def test_find_scan_date_limits() -> None:
    long, short = rising(10), rising(9)
    nine_of_ten = {str(number): long if number else short for number in range(10)}
    assert find_scan_date(nine_of_ten, long, 0.9) == long.index[-1].date()
    assert find_scan_date(nine_of_ten, long, 0.95) == short.index[-1].date()
    # The benchmark needs a bar as well.
    assert find_scan_date({"A": long}, short, 0.9) == short.index[-1].date()
    with pytest.raises(ScanError, match="benchmark"):
        find_scan_date({"A": long}, long.iloc[:0], 0.9)
    with pytest.raises(ScanError, match="no stock"):
        find_scan_date({}, long, 0.9)
    with pytest.raises(ScanError, match="90%"):
        find_scan_date({"A": long.iloc[:5], "B": long.iloc[5:]}, long, 0.9)


def test_exclusions_and_their_reasons(result: ScanResult) -> None:
    excluded = {stock.ticker: (stock.reasons, stock.close) for stock in result.excluded}
    young_close = UNIVERSE["YOUNG"]["close"].iloc[-1]
    assert excluded == {
        "CHEAP": (["price"], 4.0),
        NO_BARS: (["no_data"], None),
        "OLD": (["stale"], None),
        "YOUNG": (["traded_value", "history"], young_close),
    }
    assert list(excluded) == sorted(excluded)
    counts = result.counts
    assert (counts.members, counts.eligible, counts.excluded) == (len(UNIVERSE) + 1, 15, 4)
    assert counts.excluded_by_reason == {"no_data": 1, "stale": 1, **dict.fromkeys(FILTER_NAMES, 1)}
    assert len(result.rows) == counts.eligible


def test_rows_agree_with_the_rating_frames(result: ScanResult, small: Settings) -> None:
    signals = compute_universe_signals(UNIVERSE, rising(), small)
    groups = group_scores(signals.active)
    timing = timing_ratings(groups, signals.eligible, small.rating.group_weights)
    earlier = DATES[-7]  # five sessions before the scan date
    for row in result.rows:
        for variant, frame in timing.items():
            rating = row.ratings[variant]
            assert rating.timing == rating.buy == frame.at[SCAN_DATE, row.ticker]
            assert rating.timing_only
            before = frame.at[earlier, row.ticker]
            expected = None if pd.isna(before) else rating.buy - before
            assert rating.buy_change == rating.timing_change == expected
        for group, frame in groups.items():
            assert row.group_scores[group] == frame.at[SCAN_DATE, row.ticker]
        entry = max(row.group_scores[name] for name in ("breakout", "pullback", "momentum"))
        assert row.group_scores["entry"] == entry
        for rating in row.ratings.values():
            assert rating.contributions is not None
            assert sum(rating.contributions.values()) == pytest.approx(rating.timing)
        assert row.ratings[ALL].contributions == pytest.approx(
            {group: row.group_scores[group] / 6 for group in groups}
        )
        best = row.ratings[BEST]
        assert best.contributions["entry"] == pytest.approx(entry / 4)
        assert row.group_scores[best.entry_group] == entry
        assert row.ratings[ALL].entry_group is None
        assert row.signals == [
            signal for signal, frame in signals.active.items() if frame.at[SCAN_DATE, row.ticker]
        ]


def test_change_by_hand(cache: PriceStore, small: Settings, lists: Path) -> None:
    # Flat, then a jump two sessions before the scan date and further gains. Five sessions
    # before the scan date nothing was active: a rating of 0.
    closes = [50.0] * (SESSIONS - 4) + [60.0, 61.0, 62.0]
    cache.replace_history("FLAT", bars_from_closes(closes).assign(volume=VOLUME), date(2020, 1, 1))
    nobody_leads = tune(small, "signals.relative_strength", top_share=0.01)
    rows = {
        row.ticker: row
        for row in run_scan(
            analyse_universe(cache, nobody_leads, directory=lists), nobody_leads
        ).rows
    }
    assert rows["FLAT"].signals == ["T1", "T2", "T4", "B2", "M3", "V1", "V2"]
    all_groups, best_entry = (rows["FLAT"].ratings[variant] for variant in (ALL, BEST))
    third = 100 / 3
    assert all_groups.buy == pytest.approx((75 + third + 0 + third + 100 + 0) / 6)
    assert best_entry.buy == pytest.approx((75 + third + 100 + 0) / 4)
    assert all_groups.buy_change == all_groups.buy
    assert best_entry.buy_change == best_entry.buy
    # This one has its 250th bar on the scan date, so it had no rating before.
    assert rows["FRESH"].ratings[ALL].buy_change is None


def test_details_and_close_are_those_of_the_scan_date(result: ScanResult, small: Settings) -> None:
    rows = {row.ticker: row for row in result.rows}
    bars = UNIVERSE["NEWER"]
    expected = compute_signals(adjusted_bars(bars), small).details.loc[SCAN_DATE]
    assert rows["NEWER"].details["rsi"] == expected["rsi"]
    # As traded, not adjusted for the dividend or later splits.
    assert rows["NEWER"].close == bars.at[SCAN_DATE, "close"]


def test_close_undoes_a_split_after_the_scan_date(
    cache: PriceStore, small: Settings, lists: Path
) -> None:
    bars = UNIVERSE["NEWER"].copy()
    bars.iloc[-1, bars.columns.get_loc("split_ratio")] = 2.0
    cache.replace_history("NEWER", bars, date(2020, 1, 1))
    rows = {
        row.ticker: row
        for row in run_scan(analyse_universe(cache, small, directory=lists), small).rows
    }
    assert rows["NEWER"].close == 2 * bars.at[SCAN_DATE, "close"]


def test_sort_order_and_ties(result: ScanResult) -> None:
    order = [(-round(row.ratings[ALL].buy, 6), row.ticker) for row in result.rows]
    assert order == sorted(order)
    tickers = [row.ticker for row in result.rows]
    assert tickers.index("UPB") == tickers.index("UPA") + 1  # the same bars

    # A rounding error does not decide over the ticker.
    first, second = result.rows[tickers.index("UPA")], result.rows[tickers.index("UPB")]
    rating = second.ratings[ALL]
    nudged = replace(
        second, ratings={**second.ratings, ALL: replace(rating, buy=rating.buy + 1e-9)}
    )
    assert sort_rows([nudged, first], ALL) == [first, nudged]


def test_equal_ratings_share_the_better_rank(result: ScanResult) -> None:
    def rated(ticker: str, buy: float) -> ScanRow:
        row = result.rows[0]
        ratings = {**row.ratings, BEST: replace(row.ratings[BEST], buy=buy)}
        return replace(row, ticker=ticker, ratings=ratings)

    rows = [rated("A", 10.0), rated("B", 50.0), rated("C", 80.0), rated("D", 50.0 + 1e-9)]
    assert rating_ranks(rows, BEST) == {"C": 1, "B": 2, "D": 2, "A": 4}
    assert rating_ranks(rows, ALL) == dict.fromkeys("ABCD", 1)
    assert rating_ranks([], ALL) == {}


def test_market_part(result: ScanResult) -> None:
    assert result.market.mkt is True
    assert result.market.components["index_trend"] == 100
    assert result.market.score == pytest.approx(sum(result.market.components.values()) / 4)


def test_scan_without_a_benchmark(store: PriceStore, small: Settings, lists: Path) -> None:
    with pytest.raises(ScanError, match="benchmark"):
        run_scan(analyse_universe(store, small, directory=lists), small)


# Storage


@pytest.fixture
def app_store(tmp_path: Path) -> Iterator[AppStore]:
    opened = AppStore(tmp_path / "app.sqlite")
    yield opened
    opened.close()


def test_round_trip(app_store: AppStore, result: ScanResult) -> None:
    run_id = app_store.save_scan(result)
    loaded = app_store.latest_scan()
    assert loaded == result
    assert loaded is not None
    assert loaded.rows[0].details == result.rows[0].details
    run = app_store.scan_runs()[0]
    assert (run.id, run.scan_date, run.counts) == (run_id, result.scan_date, result.counts)
    assert (run.market, run.created_at) == (result.market, result.created_at)


def test_an_empty_store(app_store: AppStore) -> None:
    assert app_store.latest_scan() is None
    assert app_store.scan_for_date(date(2024, 6, 14)) is None
    assert app_store.scan_runs() == []


def test_every_scan_is_a_new_run(app_store: AppStore, result: ScanResult) -> None:
    earlier_day = replace(result, scan_date=date(2020, 5, 1), rows=result.rows[:2])
    again = replace(result, preset="again")
    ids = [app_store.save_scan(scan) for scan in (earlier_day, result, again)]
    assert [run.id for run in app_store.scan_runs()] == ids
    assert app_store.latest_scan() == again
    assert app_store.scan_for_date(result.scan_date) == again
    assert app_store.scan_for_date(date(2020, 5, 1)) == earlier_day


def test_a_failed_save_leaves_nothing(app_store: AppStore, result: ScanResult) -> None:
    doubled = replace(result, rows=[result.rows[0], result.rows[0]])
    with pytest.raises(Exception, match="UNIQUE"):
        app_store.save_scan(doubled)
    assert app_store.scan_runs() == []
