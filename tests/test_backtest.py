"""The backtest of a small universe by hand, its storage, and the proof of no look-ahead."""

import sqlite3
from collections.abc import Iterator, Mapping
from dataclasses import replace
from datetime import UTC, date, datetime
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from stock_scanner.analysis import UniverseAnalysis, analyse_bars
from stock_scanner.backtest.regimes import regime_of_day
from stock_scanner.backtest.result import BacktestResult, BandMeasure, Regime, Statistic
from stock_scanner.backtest.run import run_backtest
from stock_scanner.backtest.stats import Summary
from stock_scanner.backtest.subjects import (
    BASELINE,
    BENCHMARK,
    Subject,
    SubjectKind,
    band_subjects,
    group_subjects,
    signal_subjects,
)
from stock_scanner.backtest.texts import check_text
from stock_scanner.backtest.validation import (
    CheckOutcome,
    Verdict,
    check_rating,
    correlation_verdict,
    rating_checks,
)
from stock_scanner.config import Settings
from stock_scanner.market_conditions import MARKET_COLUMNS
from stock_scanner.rating import group_scores, signs_ratings
from stock_scanner.scan import run_scan
from stock_scanner.signals.definitions import SIGNALS, WARNINGS
from stock_scanner.signals.engine import UniverseSignals
from stock_scanner.storage import app_store
from stock_scanner.storage.app_store import AppStore, no_backtest_text
from stock_scanner.storage.sqlite import open_database
from stock_scanner.strategies import Strategy
from stock_scanner.texts import OLD_BACKTEST_TEXT
from tests.helpers import bars_from_closes, tune
from tests.test_universe_signals import random_bars

ALL, HIGH, LOW = Regime.ALL, Regime.MARKET_HIGH, Regime.MARKET_LOW
T1, B1 = (Subject(SubjectKind.SIGNAL, signal) for signal in ("T1", "B1"))
W4 = Subject(SubjectKind.WARNING, "W4")
TREND, NOTHING = (Subject(SubjectKind.GROUPS, key) for key in ("trend", "none"))

# With entry and exit one and two sessions after the day, the returns after days 0 to 3 are:
STOCKS = {
    "A": [10, 10, 11, 11, 8.8, 8.8],  # +10%, 0, -20%, 0
    "B": [20, 20, 30, 30, 15, 30],  # +50%, 0, -50%, +100%
}
INDEX = [100, 100, 110, 110, 121, 121]  # +10%, 0, +10%, 0
SCORES = [50.0, 49.9, np.nan, 80.0, 80.0, 80.0]
DATES = bars_from_closes(INDEX).index


@pytest.fixture
def short(settings: Settings) -> Settings:
    changed = tune(settings, "backtest", horizons=[2], min_cases=3)
    for strategy in Strategy:
        changed = tune(changed, f"strategies.{strategy}", check_horizons=[2])
    return changed


def frame(true_at: Mapping[str, list[int]]) -> pd.DataFrame:
    values = {ticker: [day in true_at.get(ticker, []) for day in range(6)] for ticker in STOCKS}
    return pd.DataFrame(values, index=DATES)


def tiny_analysis(
    settings: Settings, stocks: Mapping[str, list[float]] = STOCKS
) -> UniverseAnalysis:
    """T1 is active for A on days 0, 2 and 4 and for B on days 0 and 3; B1 for B on day 3.
    The warning sign W4 is active for A on days 0 and 2.

    On day 3 stock B does not pass the filters.
    """
    active = dict.fromkeys(SIGNALS, frame({}))
    active |= {"T1": frame({"A": [0, 2, 4], "B": [0, 3]}), "B1": frame({"B": [3]})}
    eligible = ~frame({"B": [3]})
    warnings = dict.fromkeys(WARNINGS, frame({})) | {"W4": frame({"A": [0, 2]})}
    groups = group_scores(active)
    return UniverseAnalysis(
        preset="tiny",
        members=pd.DataFrame(),
        as_of=DATES[-1].date(),
        bars={ticker: bars_from_closes(closes) for ticker, closes in stocks.items()},
        benchmark_bars=bars_from_closes(INDEX),
        signals=UniverseSignals(active, eligible, pd.DataFrame(), frame({}), frame({}), warnings),
        groups=groups,
        signs=signs_ratings(active, eligible, settings.strategies),
        conditions=pd.DataFrame({"score": SCORES}, index=DATES),
    )


def figures(result: BacktestResult, subject: Subject, regime: Regime = ALL) -> list[object]:
    statistic = result.statistic(subject, 2, regime)
    assert statistic is not None
    return list(vars(statistic.summary).values())


def test_statistics_by_hand(short: Settings) -> None:
    result = run_backtest(tiny_analysis(short), short)
    # Cases, stocks, mean, median, share positive, mean drop, mean of the index, mean of the
    # return over the index, share above the index.
    assert figures(result, BASELINE) == pytest.approx(
        [7, 2, -0.1 / 7, 0, 2 / 7, -0.7 / 7, 0.4 / 7, -0.5 / 7, 1 / 7]
    )
    # The index is not compared with itself.
    assert figures(result, BENCHMARK) == pytest.approx([4, 1, 0.05, 0.05, 0.5, 0, 0.05, None, None])
    assert figures(result, T1) == pytest.approx(
        [3, 2, 0.4 / 3, 0.1, 2 / 3, -0.2 / 3, 0.1, 0.1 / 3, 1 / 3]
    )
    # After its two days: +10% and -20%.
    assert figures(result, W4)[:5] == pytest.approx([2, 1, -0.05, -0.05, 0.5])
    # Its only day is one on which the stock fails a filter.
    assert figures(result, B1) == [0, 0, *[None] * 7]
    assert (result.as_of, result.preset) == (DATES[-1].date(), "tiny")
    assert result.created_at.tzinfo == UTC


def test_a_case_without_a_benchmark_return(short: Settings) -> None:
    analysis = tiny_analysis(short)
    # Without the index bar of day 1 the cases of day 0 cannot be compared, but still count.
    gap = analysis.benchmark_bars.drop(DATES[1])
    result = run_backtest(replace(analysis, benchmark_bars=gap), short)
    assert figures(result, T1) == pytest.approx([3, 2, 0.4 / 3, 0.1, 2 / 3, -0.2 / 3, 0.1, -0.3, 0])


def test_difference_from_the_baseline(short: Settings) -> None:
    result = run_backtest(tiny_analysis(short), short)

    def difference(subject: Subject, regime: Regime = ALL) -> float | None:
        statistic = result.statistic(subject, 2, regime)
        assert statistic is not None
        return result.mean_over_baseline(statistic)

    assert difference(T1) == pytest.approx(0.4 / 3 + 0.1 / 7)
    assert difference(BASELINE) == 0
    assert difference(B1) is None
    assert difference(T1, HIGH) is None  # two cases are too few


def test_market_regimes(short: Settings) -> None:
    result = run_backtest(tiny_analysis(short), short)
    # High: day 0, exactly on the threshold, and day 3. Low: day 1. Day 2 has no number.
    assert figures(result, BASELINE, HIGH)[:3] == pytest.approx([3, 2, 0.2])
    assert figures(result, BASELINE, LOW)[:3] == pytest.approx([2, 2, 0])
    assert figures(result, T1, HIGH)[:3] == pytest.approx([2, 2, 0.3])
    assert figures(result, T1, LOW)[0] == 0
    assert figures(result, BENCHMARK, HIGH)[:3] == pytest.approx([2, 1, 0.05])
    assert figures(result, BENCHMARK, LOW)[:3] == pytest.approx([1, 1, 0])


@pytest.mark.parametrize("regime", list(Regime))
def test_combinations_and_bands_divide_the_baseline(short: Settings, regime: Regime) -> None:
    result = run_backtest(tiny_analysis(short), short)
    total = figures(result, BASELINE, regime)[0]
    for subjects in (group_subjects(), *(band_subjects(strategy, 10) for strategy in Strategy)):
        parts = result.select(subjects, 2, regime)
        assert len(parts) == len(subjects)
        assert sum(part.summary.cases for part in parts) == total
    assert figures(result, TREND, regime) == figures(result, T1, regime)
    assert figures(result, NOTHING, regime)[0] == total - figures(result, T1, regime)[0]


def test_minimum_number_of_cases(short: Settings) -> None:
    for minimum, enough in ((7, True), (8, False)):
        settings = tune(short, "backtest", min_cases=minimum)
        statistic = run_backtest(tiny_analysis(short), settings).statistic(BASELINE, 2, ALL)
        assert statistic is not None
        assert (statistic.enough_cases, statistic.summary.cases) == (enough, 7)


def test_thirty_cases_are_enough(settings: Settings) -> None:
    closes = {"SPY": [100.0 + day for day in range(36)]}
    for sessions, enough in ((35, True), (34, False)):  # the last five have no window
        bars = bars_from_closes(closes["SPY"][:sessions])
        quick = tune(settings, "backtest", horizons=[5])
        analysis = analyse_bars({"A": bars}, bars, bars, quick, members=pd.DataFrame(), preset="x")
        statistic = run_backtest(analysis, quick).statistic(BENCHMARK, 5, ALL)
        assert statistic is not None
        assert (statistic.summary.cases, statistic.enough_cases) == (sessions - 5, enough)


def test_windows_end_by_the_as_of_date(short: Settings) -> None:
    analysis = replace(tiny_analysis(short), as_of=DATES[4].date())
    result = run_backtest(analysis, short)
    # Day 3 is gone: its window ends on day 5.
    assert figures(result, BASELINE)[:2] == [6, 2]
    assert figures(result, BENCHMARK)[0] == 3
    changed = {ticker: [*closes[:5], 1000.0] for ticker, closes in STOCKS.items()}
    other = run_backtest(replace(tiny_analysis(short, changed), as_of=analysis.as_of), short)
    assert other.statistics == result.statistics


def with_band_means(result: BacktestResult, means: list[tuple[float, bool]]) -> BacktestResult:
    """Return bands with these mean returns; those over the index are in the opposite order."""
    bands = band_subjects(Strategy.SHORT_TERM, 10)
    statistics = [
        Statistic(band, 2, ALL, Summary(9, 1, mean, mean, 0.5, 0.0, 0.0, -mean, 0.5), enough)
        for band, (mean, enough) in zip(bands, means, strict=False)
    ]
    return replace(result, statistics=statistics)


@pytest.mark.parametrize(
    ("means", "expected"),
    [
        ([(0.01, True), (0.02, True), (0.05, True)], 1),
        ([(0.05, True), (0.02, True), (0.01, True)], -1),
        ([(0.01, True), (0.03, True), (0.02, True)], 0.5),
        ([(0.01, True), (9.0, False), (0.02, True), (0.03, True)], 1),
        ([(0.01, True), (0.02, True), (0.03, False)], None),
    ],
)
def test_band_validation(
    short: Settings, means: list[tuple[float, bool]], expected: float | None
) -> None:
    result = with_band_means(run_backtest(tiny_analysis(short), short), means)
    short_term = (Strategy.SHORT_TERM, 2, ALL)
    by_return = result.band_validation(*short_term, BandMeasure.MEAN_RETURN)
    over_index = result.band_validation(*short_term, BandMeasure.MEAN_EXCESS_RETURN)
    if expected is None:
        assert by_return is over_index is None
    else:
        assert (by_return, over_index) == pytest.approx((expected, -expected))
    for measure in BandMeasure:
        assert result.band_validation(Strategy.LONG_TERM, 2, ALL, measure) is None


@pytest.mark.parametrize(
    ("correlation", "verdict"),
    [
        (0.5, Verdict.BETTER),
        (0.49999999999999994, Verdict.BETTER),
        (0.49, Verdict.UNCLEAR),
        (-0.49, Verdict.UNCLEAR),
        (-0.5, Verdict.WORSE),
        (None, Verdict.UNKNOWN),
    ],
)
def test_verdict_at_its_limits(correlation: float | None, verdict: Verdict) -> None:
    assert correlation_verdict(correlation, 0.5) == verdict


@pytest.mark.parametrize(
    ("means", "over_index", "outcome", "sentence"),
    [
        (
            [0.01, 0.02, 0.03],
            [0.01, 0.02, 0.03],
            CheckOutcome.CONFIRMED,
            "Over 2 sessions, higher bands of the Short-term rating did better by mean return "
            "and by return over SPY in the same days.",
        ),
        (
            [0.03, 0.02, 0.01],
            [0.01, 0.02, 0.03],
            CheckOutcome.NOT_CONFIRMED,
            "Over 2 sessions, higher bands of the Short-term rating did better by return over SPY "
            "in the same days, but not by mean return.",
        ),
        (
            [0.03, 0.02, 0.01],
            [0.02, 0.01, 0.02],
            CheckOutcome.NOT_CONFIRMED,
            "Over 2 sessions, higher bands of the Short-term rating did not do better, neither by "
            "mean return nor by return over SPY in the same days.",
        ),
        (
            [0.01, 0.02, 0.03],
            [None, None, None],
            CheckOutcome.UNKNOWN,
            "Over 2 sessions, there are not enough bands of the Short-term rating to tell if "
            "higher ones do better.",
        ),
    ],
)
def test_check_of_a_rating(
    short: Settings,
    means: list[float],
    over_index: list[float | None],
    outcome: CheckOutcome,
    sentence: str,
) -> None:
    bands = band_subjects(Strategy.SHORT_TERM, 10)
    result = run_backtest(tiny_analysis(short), short)
    statistics = [
        Statistic(band, 2, ALL, Summary(9, 1, mean, mean, 0.5, 0.0, 0.0, excess, 0.5), True)
        for band, mean, excess in zip(bands, means, over_index, strict=False)
    ]
    result = replace(result, statistics=statistics)
    check = check_rating(result, Strategy.SHORT_TERM, 2, ALL, 0.5)
    assert check.outcome == outcome
    assert check_text(check, result.definition) == sentence
    other = check_rating(result, Strategy.LONG_TERM, 2, ALL, 0.5)
    assert other.outcome == CheckOutcome.UNKNOWN


def test_regime_of_today() -> None:
    assert [regime_of_day(score, 50) for score in (50, 49.99999999999999, 49.9, None)] == [
        HIGH,
        HIGH,
        LOW,
        None,
    ]


# THE STAGE CHECK: nothing that happens after a date changes what was computed for it.

SESSIONS, KNOWN = 700, 560


def random_universe(seed: int) -> dict[str, pd.DataFrame]:
    """Eight stocks, the benchmark and the volatility index, with gaps between days."""
    names = [*(f"S{number}" for number in range(8)), "SPY", "^VIX"]
    bars = {}
    for number, name in enumerate(names):
        raw = random_bars(100 * seed + number, SESSIONS)
        moves = np.random.default_rng(seed + number).normal(1, 0.004, SESSIONS)
        raw["open"] = (raw["close"] * moves).clip(raw["low"], raw["high"])
        bars[name] = raw
    # One stock starts late, one misses some sessions.
    bars["S1"] = bars["S1"].iloc[200:]
    bars["S2"] = bars["S2"].drop(bars["S2"].index[[300, 301, 555]])
    return bars


def with_another_future(bars: dict[str, pd.DataFrame], day: pd.Timestamp) -> dict:
    """Replace every bar after a day: other prices, volumes and sessions, but no splits."""
    changed = {}
    for number, (name, raw) in enumerate(bars.items()):
        past, future = raw.loc[:day], raw.loc[day:].iloc[1:]
        # Half of them jump up to new highs, the others down to new lows.
        factor = 3.0 if number % 2 else 0.2
        other = future.iloc[::-1].set_axis(future.index) * factor
        other["volume"] = future["volume"].to_numpy() * 7 + 1
        other["split_ratio"] = 0.0
        other = other.drop(other.index[[number, 40 + number]])
        saturday = other.iloc[[number]].set_axis([day + pd.offsets.Week(3, weekday=5)])
        changed[name] = pd.concat([past, other, saturday]).sort_index().rename_axis("date")
    # One stock is not traded any more.
    changed["S3"] = bars["S3"].loc[:day]
    return changed


def analyse(bars: dict[str, pd.DataFrame], as_of: date, settings: Settings) -> UniverseAnalysis:
    stocks = {name: raw for name, raw in bars.items() if name.startswith("S") and name != "SPY"}
    members = pd.DataFrame({"name": list(stocks), "sector": "Tech"}, index=list(stocks))
    return analyse_bars(
        stocks,
        bars["SPY"],
        bars["^VIX"],
        settings,
        members=members,
        preset="random",
        as_of=as_of,
    )


def daily_frames(analysis: UniverseAnalysis) -> dict[str, pd.DataFrame]:
    signals = analysis.signals
    return {
        **signals.active,
        **signals.warnings,
        "eligible": signals.eligible,
        **{f"score {group}": scores for group, scores in analysis.groups.items()},
        **{f"rating {strategy}": signs for strategy, signs in analysis.signs.items()},
        "market": analysis.conditions[MARKET_COLUMNS],
    }


@pytest.mark.parametrize("seed", [1, 2, 3, 4])
def test_no_look_ahead_in_the_whole_analysis(settings: Settings, seed: int) -> None:
    bars = random_universe(seed)
    day = bars["SPY"].index[KNOWN - 1]
    changed = with_another_future(bars, day)
    before, after = (analyse(universe, day.date(), settings) for universe in (bars, changed))

    # Every signal, filter, rating and market number up to the day is the same ...
    frames, others = daily_frames(before), daily_frames(after)
    for name, values in frames.items():
        pd.testing.assert_frame_equal(
            values.loc[:day], others[name].loc[:day], check_exact=True, check_freq=False
        )
    # ... and so is every statistic.
    result, other = run_backtest(before, settings), run_backtest(after, settings)
    assert result.statistics == other.statistics
    assert run_scan(before, settings).rows == run_scan(after, settings).rows

    # The test proves something: the futures differ, and so does what is computed from them.
    future = bars["S0"].loc[day:].iloc[1:]
    common = future.index.intersection(changed["S0"].index)
    assert (future.loc[common] != changed["S0"].loc[common])[["open", "close", "volume"]].all(
        axis=None
    )
    assert not before.signals.eligible.index.equals(after.signals.eligible.index)
    for name in ("B2", "V1", *(f"rating {strategy}" for strategy in Strategy), "market"):
        dates = frames[name].index.intersection(others[name].index)
        assert not frames[name].loc[dates].equals(others[name].loc[dates]), name
    last = bars["SPY"].index[-10].date()
    later, other_later = (
        run_backtest(replace(analysis, as_of=last), settings) for analysis in (before, after)
    )
    assert later.statistics != other_later.statistics
    assert later.statistics != result.statistics
    # The past has cases for many signals, both market regimes and several bands.
    signals = result.select(signal_subjects(), 20, ALL)
    assert sum(statistic.summary.cases > 0 for statistic in signals) >= 12
    assert all(result.select([BASELINE], 60, regime)[0].enough_cases for regime in Regime)
    for strategy, horizons in result.definition.check_horizons.items():
        for measure in BandMeasure:
            assert result.band_validation(strategy, horizons[0], ALL, measure) is not None
    # The comparison with the benchmark is among the compared figures.
    for statistic in signals:
        if statistic.summary.cases:
            assert statistic.summary.mean_excess_return not in (None, 0)
            assert statistic.summary.beat_benchmark_share is not None


# The horizons at which each strategy is checked


@pytest.mark.parametrize(("sessions", "cases"), [(259, 7), (252, 0)])
def test_a_check_horizon_beyond_the_others(settings: Settings, sessions: int, cases: int) -> None:
    """After 252 sessions only the long-term rating and the references have figures."""
    bars = bars_from_closes([100.0 + day for day in range(sessions)])
    analysis = analyse_bars({"A": bars}, bars, bars, settings, members=pd.DataFrame(), preset="x")
    analysis = replace(
        analysis,
        signals=replace(analysis.signals, eligible=analysis.signals.eligible | True),
        signs={name: frame.fillna(0) * 0 + 70.0 for name, frame in analysis.signs.items()},
    )
    result = run_backtest(analysis, settings)
    definition = result.definition
    assert (definition.horizons, definition.further_horizons) == ((5, 20, 60), [252])
    assert definition.check_horizons == {
        "short_term": (5,),
        "medium_term": (20, 60),
        "long_term": (60, 252),
    }
    at_252 = {statistic.subject for statistic in result.statistics if statistic.horizon == 252}
    long_bands = band_subjects(Strategy.LONG_TERM, definition.band_width)
    assert at_252 == {BASELINE, BENCHMARK, *long_bands}
    statistic = result.statistic(long_bands[7], 252, ALL)
    assert statistic is not None
    assert (statistic.summary.cases, statistic.enough_cases) == (cases, False)
    # Too little later history to tell.
    check = check_rating(result, Strategy.LONG_TERM, 252, ALL, 0.5)
    assert check.outcome == CheckOutcome.UNKNOWN
    assert check_text(check, definition) == (
        "Over 252 sessions, there are not enough bands of the Long-term rating to tell if higher "
        "ones do better."
    )


def test_every_strategy_is_checked_at_its_own_horizons(short: Settings) -> None:
    settings = tune(short, "strategies.long_term", check_horizons=[2, 3])
    result = run_backtest(tiny_analysis(settings), settings)
    checks = rating_checks(result, 0.5)
    assert [(check.strategy, check.horizon) for check in checks if check.regime == ALL] == [
        ("short_term", 2),
        ("medium_term", 2),
        ("long_term", 2),
        ("long_term", 3),
    ]
    assert len(checks) == 4 * len(Regime)


# Storage


@pytest.fixture
def store(tmp_path: Path) -> Iterator[AppStore]:
    opened = AppStore(tmp_path / "app.sqlite")
    yield opened
    opened.close()


def test_round_trip(store: AppStore, short: Settings) -> None:
    result = run_backtest(tiny_analysis(short), short)
    assert store.latest_backtest() is None
    assert store.backtest_statistic(T1, 2, ALL) is None
    assert store.save_backtest(result) == 1
    assert store.latest_backtest() == result
    assert store.backtest_for_date(result.as_of) == result
    assert store.backtest_for_date(date(2019, 1, 1)) is None


def test_two_runs_are_both_kept(store: AppStore, short: Settings) -> None:
    first = run_backtest(tiny_analysis(short), short)
    again = replace(first, created_at=datetime(2026, 1, 1, tzinfo=UTC), preset="again")
    earlier = replace(
        run_backtest(replace(tiny_analysis(short), as_of=DATES[4].date()), short), preset="earlier"
    )
    assert [store.save_backtest(result) for result in (earlier, first, again)] == [1, 2, 3]
    assert store.latest_backtest() == again
    assert store.backtest_for_date(first.as_of) == again
    assert store.backtest_for_date(earlier.as_of) == earlier

    assert store.backtest_statistic(BASELINE, 2, HIGH) == first.statistic(BASELINE, 2, HIGH)
    old = store.backtest_statistic(BASELINE, 2, ALL, as_of=earlier.as_of)
    assert old is not None
    assert old.summary.cases == 6
    assert store.backtest_statistic(T1, 99, ALL) is None


def test_a_failed_save_leaves_nothing(store: AppStore, short: Settings) -> None:
    result = run_backtest(tiny_analysis(short), short)
    doubled = replace(result, statistics=[result.statistics[0]] * 2)
    with pytest.raises(Exception, match="UNIQUE"):
        store.save_backtest(doubled)
    assert store.latest_backtest() is None


def test_a_database_from_before_the_backtests_is_upgraded(tmp_path: Path) -> None:
    path = tmp_path / "old.sqlite"
    old = open_database(path, app_store._MIGRATIONS[:2])
    with pytest.raises(sqlite3.OperationalError, match="no such table"):
        old.execute("SELECT * FROM backtest_runs")
    old.close()
    upgraded = AppStore(path)
    assert upgraded.latest_backtest() is None
    upgraded.close()


def test_a_backtest_from_before_the_strategies_is_not_shown(
    tmp_path: Path, short: Settings
) -> None:
    path = tmp_path / "old.sqlite"
    old = open_database(path, app_store._MIGRATIONS[:12])
    old.execute(
        "INSERT INTO backtest_runs VALUES"
        " (1, '2024-06-14', '2024-06-15T08:00:00+00:00', 'small', '[5]', 10, 30, 50.0, 'SPY')"
    )
    old.execute(
        "INSERT INTO backtest_statistics (run_id, subject_kind, subject_key, horizon, regime,"
        " cases, stocks, enough_cases)"
        " VALUES (1, 'band', 'best_entry:10', 5, 'all', 40, 3, 1)"
    )
    old.commit()
    old.close()

    store = AppStore(path)
    day = date(2024, 6, 14)
    assert store.latest_backtest() is None
    assert store.backtest_for_date(day) is None
    assert store.has_old_backtest()
    assert store.has_old_backtest(day)
    assert not store.has_old_backtest(date(2024, 6, 13))
    assert no_backtest_text(store) == OLD_BACKTEST_TEXT
    assert "2024-06-14 was made before the strategy ratings" in no_backtest_text(store, day)
    assert no_backtest_text(store, date(2024, 6, 13)) == "No backtest is stored for 2024-06-13."
    # A new one is shown, and the old one stays as it was.
    result = run_backtest(tiny_analysis(short), short)
    assert store.save_backtest(result) == 2
    assert store.latest_backtest() == result
    store.close()
    raw = sqlite3.connect(path)
    kept = raw.execute(
        "SELECT subject_key, cases FROM backtest_statistics WHERE run_id = 1"
    ).fetchall()
    raw.close()
    assert kept == [("best_entry:10", 40)]
