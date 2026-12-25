"""The universe function: R1, tickers with odd histories, and no look-ahead."""

import numpy as np
import pandas as pd
import pytest

from stock_scanner.config import Settings
from stock_scanner.eligibility import is_eligible
from stock_scanner.prices.adjust import adjusted_bars
from stock_scanner.signals.definitions import (
    SIGNALS,
    TICKER_SIGNALS,
    TICKER_WARNINGS,
    WARNINGS,
)
from stock_scanner.signals.engine import (
    DETAIL_COLUMNS,
    compute_signals,
    compute_universe_signals,
)
from tests.helpers import bars_from_closes, tune

# R1


@pytest.fixture
def lenient(settings: Settings) -> Settings:
    """Only the price filter is left, so that short series can be eligible."""
    return tune(
        settings,
        "universe.filters",
        min_traded_value=0,
        traded_value_sessions=1,
        min_history_sessions=1,
    )


def jump(percent: float, sessions: int = 127) -> pd.DataFrame:
    """A flat price that rises on the last day: the same return over 3 and 6 months."""
    return bars_from_closes([100.0] * (sessions - 1) + [100.0 + percent])


def strongest(
    bars: dict[str, pd.DataFrame], benchmark: pd.DataFrame, settings: Settings
) -> list[str]:
    active = compute_universe_signals(bars, benchmark, settings).active["R1"].iloc[-1]
    return list(active[active].index)


def ten_stocks() -> dict[str, pd.DataFrame]:
    return {f"S{percent}": jump(percent) for percent in range(1, 11)}


def test_r1_takes_the_top_20_percent(lenient: Settings) -> None:
    # The second of ten is exactly on the border, the third is outside.
    assert strongest(ten_stocks(), jump(0), lenient) == ["S9", "S10"]


def test_r1_must_beat_the_benchmark(lenient: Settings) -> None:
    assert strongest(ten_stocks(), jump(9), lenient) == ["S10"]
    assert strongest(ten_stocks(), jump(12), lenient) == []


def test_r1_ranks_only_eligible_stocks(lenient: Settings) -> None:
    bars = ten_stocks()
    bars["S10"] = (
        bars["S10"]
        .assign(**(bars["S10"][["open", "high", "low"]] / 100))
        .assign(close=lambda frame: frame["close"] / 100)
    )
    # Its return is unchanged, but the price is now 1.10. Nine are left: 2 / 9 > 20%.
    assert strongest(bars, jump(0), lenient) == ["S9"]


def test_r1_needs_126_sessions_before(lenient: Settings) -> None:
    assert strongest({"A": jump(5)}, jump(0), tune_share(lenient)) == ["A"]
    assert strongest({"A": jump(5, sessions=126)}, jump(0), tune_share(lenient)) == []


def test_r1_periods_differ(lenient: Settings) -> None:
    # Best over 6 months, but all of it was earned more than 63 sessions ago.
    early = bars_from_closes([100.0] * 63 + [200.0] * 64)
    recent = bars_from_closes([100.0] * 64 + [200.0] * 63)
    result = compute_universe_signals(
        {"EARLY": early, "RECENT": recent}, jump(0), tune_share(lenient)
    )
    assert result.active["R1"].iloc[-1].to_dict() == {"EARLY": False, "RECENT": True}


def test_r1_compares_the_benchmark_over_the_same_dates(lenient: Settings) -> None:
    # The stock misses ten dates before its last bar, so its 63 sessions start earlier
    # than the last 63 of the benchmark, which contain none of the benchmark's rise.
    dates = bars_from_closes([100.0] * 140)
    stock = dates.assign(adj_close=[*[100.0] * 139, 105.0]).drop(dates.index[-11:-1])
    benchmark = dates.assign(adj_close=[*[100.0] * 70, *[110.0] * 70])
    settings = tune_share(lenient)
    assert strongest({"A": stock}, benchmark, settings) == []
    assert strongest({"A": stock}, dates, settings) == ["A"]


def tune_share(settings: Settings) -> Settings:
    """Let every stock rank high enough, so that only the other conditions decide."""
    return tune(settings, "signals.relative_strength", top_share=1.0)


# Shapes and odd histories


def random_bars(seed: int, sessions: int = 700, start: str = "2015-01-05") -> pd.DataFrame:
    """A seeded random walk with changing trends, volume and one dividend."""
    random = np.random.default_rng(seed)
    trend = 0.004 * np.sin(np.arange(sessions) / 55 + seed)
    moves = trend + random.normal(0, 0.015, sessions)
    closes = 60 * np.exp(np.cumsum(moves))
    raw = bars_from_closes(closes, start=start)
    raw["high"] = closes * (1 + random.uniform(0, 0.012, sessions))
    raw["low"] = closes * (1 - random.uniform(0, 0.012, sessions))
    raw["volume"] = np.round(1_000_000 * np.exp(random.normal(0, 0.4, sessions) + 20 * moves))
    factor = np.where(np.arange(sessions) < sessions // 2, 0.98, 1.0)
    return raw.assign(adj_close=raw["close"] * factor)


def test_universe_with_odd_histories(settings: Settings) -> None:
    long = random_bars(1)
    broken = random_bars(3)
    broken.iloc[300:400, broken.columns.get_loc("volume")] = 0.0
    broken.iloc[500:510, broken.columns.get_loc("volume")] = np.nan
    late = random_bars(2, sessions=300, start="2017-01-02")
    bars = {
        "LONG": long,
        "LATE": late,
        "ONE": long.iloc[[5]],
        "TWO": long.iloc[[5, 90]],
        "BROKEN": broken,
        "EMPTY": long.iloc[:0],
    }
    result = compute_universe_signals(bars, long, settings)

    dates = long.index.union(late.index)
    assert list(result.active) == list(SIGNALS)
    assert list(result.warnings) == list(WARNINGS)
    for frame in [*result.active.values(), *result.warnings.values(), result.eligible]:
        assert frame.index.equals(dates)
        assert list(frame.columns) == list(bars)
        assert all(pd.api.types.is_bool_dtype(dtype) for dtype in frame.dtypes)
        assert not frame[["ONE", "TWO", "EMPTY"]].any(axis=None)
        assert not frame.loc[~dates.isin(late.index), "LATE"].any()
    assert result.eligible["LONG"].any()
    assert not result.eligible["BROKEN"].iloc[330:400].any()

    details = result.latest_details
    assert list(details.index) == list(bars)
    assert list(details.columns) == ["last_date", *DETAIL_COLUMNS]
    assert details.loc["ONE", "last_date"] == long.index[5]
    assert pd.isna(details.loc["EMPTY", "last_date"])
    for ticker, raw in (("LONG", long), ("LATE", late)):
        single = compute_signals(adjusted_bars(raw), settings)
        for signal in TICKER_SIGNALS:
            column = result.active[signal].loc[raw.index, ticker]
            assert column.to_list() == single.active[signal].to_list()
        for sign in TICKER_WARNINGS:
            column = result.warnings[sign].loc[raw.index, ticker]
            assert column.to_list() == single.warnings[sign].to_list()
        assert details.loc[ticker, "rsi"] == single.details["rsi"].iloc[-1]


def test_details_until_a_day(settings: Settings) -> None:
    long = random_bars(1)
    bars = {"LONG": long, "SHORT": long.iloc[:500], "NEW": long.iloc[650:]}
    day = long.index[600]
    full = compute_universe_signals(bars, long, settings)
    until = compute_universe_signals(bars, long, settings, details_until=day.date())
    details = until.latest_details
    assert details["last_date"].to_list() == [day, long.index[499], pd.NaT]
    expected = compute_signals(adjusted_bars(long), settings).details
    assert details.loc["LONG", "rsi"] == expected.at[day, "rsi"]
    # Everything else is unchanged.
    pd.testing.assert_frame_equal(until.active["T1"], full.active["T1"])
    pd.testing.assert_frame_equal(until.eligible, full.eligible)


def test_inputs_of_the_market_conditions(settings: Settings) -> None:
    falling = bars_from_closes([500.0 - day for day in range(300)])
    rising = bars_from_closes([500.0 + day for day in range(300)])
    result = compute_universe_signals({"DOWN": falling, "UP": rising}, rising, settings)
    # Without enough history for the average or the year there is no value: False.
    assert result.above_sma_medium["UP"].sum() == 300 - 49
    assert result.above_sma_long["UP"].sum() == 300 - 199
    assert result.year_low["DOWN"].sum() == 300 - 252
    assert not result.above_sma_medium["DOWN"].any()
    assert not result.above_sma_long["DOWN"].any()
    assert not result.year_low["UP"].any()


def test_empty_universe(settings: Settings) -> None:
    result = compute_universe_signals({}, random_bars(1), settings)
    assert result.eligible.empty
    assert result.latest_details.empty


# No look-ahead: a value must not change when later bars are added.


def test_no_look_ahead_for_one_ticker(settings: Settings) -> None:
    names = [*TICKER_SIGNALS, *TICKER_WARNINGS, "eligible", "below swing low"]
    seen = dict.fromkeys(names, False)
    for seed in range(4):
        bars = adjusted_bars(random_bars(seed))
        full = compute_signals(bars, settings)
        eligible = is_eligible(bars, settings.universe.filters)
        for signal in TICKER_SIGNALS:
            seen[signal] |= full.active[signal].any()
        for sign in TICKER_WARNINGS:
            seen[sign] |= full.warnings[sign].any()
        seen["eligible"] |= eligible.any()
        lower = full.details["low_since_swing_low"] < full.details["swing_low"]
        seen["below swing low"] |= lower.any()
        for end in range(1, len(bars) + 1, 9):
            past = bars.iloc[:end]
            cut = compute_signals(past, settings)
            pd.testing.assert_frame_equal(
                cut.active.iloc[-1:], full.active.iloc[end - 1 : end], check_freq=False
            )
            pd.testing.assert_frame_equal(
                cut.warnings.iloc[-1:], full.warnings.iloc[end - 1 : end], check_freq=False
            )
            pd.testing.assert_frame_equal(
                cut.details.iloc[-1:],
                full.details.iloc[end - 1 : end],
                check_freq=False,
                rtol=1e-12,
            )
            past_eligible = is_eligible(past, settings.universe.filters)
            assert past_eligible.iloc[-1] == eligible.iloc[end - 1]
    assert all(seen.values()), seen


def test_no_look_ahead_for_the_universe(settings: Settings) -> None:
    bars = {f"S{seed}": random_bars(seed) for seed in range(6)}
    benchmark = random_bars(99)
    full = compute_universe_signals(bars, benchmark, settings)
    assert full.active["R1"].any(axis=None)
    assert full.warnings["W7"].any(axis=None)
    for end in range(260, 701, 40):
        cut = compute_universe_signals(
            {ticker: raw.iloc[:end] for ticker, raw in bars.items()},
            benchmark.iloc[:end],
            settings,
        )
        for signal in SIGNALS:
            assert cut.active[signal].iloc[-1].equals(full.active[signal].iloc[end - 1])
        for sign in WARNINGS:
            assert cut.warnings[sign].iloc[-1].equals(full.warnings[sign].iloc[end - 1])
        assert cut.eligible.iloc[-1].equals(full.eligible.iloc[end - 1])
