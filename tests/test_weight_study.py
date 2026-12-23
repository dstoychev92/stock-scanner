"""The weight study: periods, both procedures by hand, the judging, and no leakage."""

from collections.abc import Callable, Mapping
from dataclasses import replace
from datetime import UTC, date, datetime
from itertools import product

import numpy as np
import pandas as pd
import pytest

from stock_scanner.analysis import UniverseAnalysis, analyse_bars
from stock_scanner.backtest.cases import case_source
from stock_scanner.backtest.result import BacktestDefinition, BacktestResult, Regime, Statistic
from stock_scanner.backtest.stats import Cases, Summary
from stock_scanner.backtest.subjects import BASELINE, NO_SUBJECT, band_subjects
from stock_scanner.backtest.texts import part_name, variant_verdict_text, verdict_text
from stock_scanner.backtest.validation import CheckOutcome
from stock_scanner.backtest.weight_fit import (
    Fit,
    cross_products,
    evidence_fit,
    regression_fit,
    unconstrained_coefficients,
)
from stock_scanner.backtest.weight_study import (
    Candidate,
    Criterion,
    Judgement,
    Spread,
    StudyError,
    StudyOutcome,
    Weighting,
    WeightStudy,
    band_spread,
    run_weight_study,
    split_cases,
    study_verdict,
)
from stock_scanner.config import GroupWeights, Settings
from stock_scanner.rating import (
    ENTRY,
    TimingVariant,
    group_scores,
    rating_parts,
    timing_rating,
    timing_ratings,
)
from stock_scanner.signals.definitions import SIGNALS, SignalGroup
from stock_scanner.signals.engine import UniverseSignals
from tests.helpers import tune
from tests.test_backtest import (
    DATES,
    analyse,
    random_universe,
    tiny_analysis,
    with_another_future,
)

ALL_GROUPS, BEST_ENTRY = TimingVariant.ALL_GROUPS, TimingVariant.BEST_ENTRY
REFERENCE, REGRESSION, EVIDENCE = Candidate


# Periods


def periods(analysis: UniverseAnalysis, settings: Settings, split: int) -> list[set]:
    """Return the cases of the fitting and of the test period as (day, stock)."""
    source = case_source(analysis, settings)
    cases = source.stock_cases(2)
    parts = split_cases(cases, source.exits(cases, 2), split)
    return [set(zip(part.rows.tolist(), part.columns.tolist(), strict=True)) for part in parts]


def test_periods(settings: Settings) -> None:
    short = tune(settings, "backtest", horizons=[2])
    analysis = tiny_analysis(short)
    # Windows of two sessions: day 0 ends on day 2, days 1 and 2 end on or after the split.
    # Stock B does not pass the filters on day 3.
    assert periods(analysis, short, 3) == [{(0, 0), (0, 1)}, {(3, 0)}]
    assert periods(analysis, short, 2) == [set(), {(2, 0), (2, 1), (3, 0)}]
    # Without its bar of day 2, the window of A's day 0 ends on day 3.
    gap = {**analysis.bars, "A": analysis.bars["A"].drop(DATES[2])}
    assert periods(replace(analysis, bars=gap), short, 3)[0] == {(0, 1)}
    # The window of day 3 ends after an earlier as-of date.
    assert periods(replace(analysis, as_of=DATES[4].date()), short, 3) == [{(0, 0), (0, 1)}, set()]


# Regression

NAMES = ["a", "b", "c"]


def every_score(levels: tuple[int, ...] = (0, 50, 100)) -> np.ndarray:
    return np.array(list(product(levels, repeat=len(NAMES))), dtype=float)


def regression(scores: np.ndarray, excess: np.ndarray) -> Fit:
    return regression_fit(cross_products(NAMES, scores, excess))


def test_regression_recovers_known_weights() -> None:
    scores = every_score()
    fit = regression(scores, 0.5 + scores @ [0.0001, 0.0003, 0.0004])
    assert fit.values == pytest.approx({"a": 0.01, "b": 0.03, "c": 0.04})
    assert fit.weights == pytest.approx({"a": 0.125, "b": 0.375, "c": 0.5})


def test_a_part_with_a_negative_effect_is_left_out_and_the_others_fitted_again() -> None:
    # Part a goes along with b. Next to a, b has a coefficient of 0.02; alone only of 0.01.
    scores = np.array([[0, 0, 0], [100, 100, 0], [0, 100, 0], [100, 100, 100], [0, 0, 100]])
    scores = np.vstack([scores, [[0, 100, 100]]]).astype(float)
    excess = scores @ [-0.0002, 0.0002, 0.0001]
    products = cross_products(NAMES, scores, excess)
    assert unconstrained_coefficients(products) == pytest.approx({"a": -0.02, "b": 0.02, "c": 0.01})
    fit = regression_fit(products)
    assert fit.values == pytest.approx({"a": 0, "b": 0.01, "c": 0.01})
    assert fit.weights == pytest.approx({"a": 0, "b": 0.5, "c": 0.5})


def test_only_negative_effects_give_no_weights() -> None:
    scores = every_score()
    fit = regression(scores, scores @ [-0.0001, -0.0003, 0])
    assert fit == Fit({"a": 0, "b": 0, "c": 0}, None)
    assert regression(scores, np.full(len(scores), np.nan)).weights is None


@pytest.mark.parametrize("seed", range(6))
def test_regression_is_the_best_of_a_brute_force_search(seed: int) -> None:
    random = np.random.default_rng(seed)
    scores = random.choice([0.0, 50.0, 100.0], (40, 3))
    scores[:, 1] = np.where(random.random(40) < 0.5, scores[:, 0], scores[:, 1])
    shares = scores / 100
    excess = shares @ random.uniform(-0.5, 0.5, 3) + random.normal(0, 0.2, 40)
    fit = regression(scores, excess)
    found = np.array(list(fit.values.values()))

    def squared_errors(coefficients: np.ndarray) -> np.ndarray:
        errors = excess[:, None] - shares @ coefficients.T
        return ((errors - errors.mean(axis=0)) ** 2).sum(axis=0)

    grid = np.array(list(product(np.linspace(0, 1, 51), repeat=3)))
    errors = squared_errors(grid)
    assert squared_errors(found[None])[0] <= errors.min() + 1e-12
    np.testing.assert_allclose(found, grid[errors.argmin()], atol=0.03)


def test_cases_without_a_benchmark_return_are_left_out() -> None:
    scores = every_score()
    excess = scores @ [0.0001, 0.0003, 0.0004]
    more = np.vstack([scores, scores[-3:]])
    unknown = np.append(excess, [np.nan] * 3)
    assert regression(more, unknown) == regression(scores, excess)
    assert evidence_fit(NAMES, more, unknown) == evidence_fit(NAMES, scores, excess)


def test_parts_that_depend_on_each_other() -> None:
    scores = every_score()
    scores[:, 1], scores[:, 2] = scores[:, 0], 100
    fit = regression(scores, scores[:, 0] / 100)
    assert fit.weights == pytest.approx({"a": 1, "b": 0, "c": 0})


# Evidence


def test_evidence_by_hand() -> None:
    scores = np.array([[0, 0, 50], [25, 0, 50], [100, 50, 50], [0, 50, 50]], dtype=float)
    fit = evidence_fit(NAMES, scores, np.array([0.01, 0.02, 0.06, 0.03]))
    # a: 0.04 against 0.02; b: 0.045 against 0.015; c is never zero.
    assert fit.values == {"a": pytest.approx(0.02), "b": pytest.approx(0.03), "c": None}
    assert fit.weights == pytest.approx({"a": 0.4, "b": 0.6, "c": 0})
    fit = evidence_fit(NAMES, scores, np.array([0.06, 0.02, 0.01, 0.08]))
    # a: 0.015 against 0.07; b: 0.045 against 0.04.
    assert fit.values == {"a": pytest.approx(-0.055), "b": pytest.approx(0.005), "c": None}
    assert fit.weights == pytest.approx({"a": 0, "b": 1, "c": 0})
    assert evidence_fit(NAMES, scores, np.array([0.1, 0, 0, 0])).weights is None


# The rating


def test_the_rating_is_that_of_the_app(settings: Settings) -> None:
    analysis = analyse(random_universe(1), date(2017, 6, 1), settings)
    weights = {
        "trend": 0.1,
        "breakout": 0.0,
        "pullback": 0.25,
        "momentum": 0.3,
        "volume": 0.05,
        "relative_strength": 0.3,
        ENTRY: 0.4,
    }
    eligible = analysis.signals.eligible
    expected = timing_ratings(analysis.groups, eligible, GroupWeights(**weights))
    for variant, parts in rating_parts(analysis.groups).items():
        only_its_own = {name: weights[name] for name in parts}
        rating = timing_rating(parts, eligible, only_its_own)
        pd.testing.assert_frame_equal(rating, expected[variant], check_exact=True)
        assert not rating.equals(analysis.timing[variant])
    # By hand: only trend at 100 and pullback at 50, of all weights.
    day = pd.DataFrame({"A": [0.0]})
    groups = dict.fromkeys(SignalGroup, day)
    groups |= {SignalGroup.TREND: day + 100, SignalGroup.PULLBACK: day + 50}
    by_hand = timing_rating(rating_parts(groups)[BEST_ENTRY], day == 0, weights)
    assert by_hand.iloc[0, 0] == pytest.approx((10 + 0.4 * 50) / 0.85)


# The spreads


def summary(cases: int, mean: float | None, excess: float | None) -> Summary:
    return Summary(cases, 1, mean, mean, 0.5, 0.0, 0.0, excess, 0.5)


def test_spread_by_hand() -> None:
    excess = np.array([0.01, 0.03, 0.10, 0.05, 0.9, 0.06, 0.08, 0.7])
    labels = np.array([0, 0, 1, 2, 3, 4, 4, NO_SUBJECT], dtype=np.int8)
    rows = np.arange(8)
    cases = Cases(np.sort(excess), excess * 0, np.sort(excess) - excess, rows, rows)
    bands = [
        Statistic(subject, 2, Regime.ALL, summary(1, mean, mean), enough)
        for subject, mean, enough in zip(
            band_subjects(ALL_GROUPS, 20),
            [0.02, 0.10, 0.05, 0.9, 0.07],
            [True, True, True, False, True],
            strict=True,
        )
    ]
    # Four bands count: cases with 5%, 6% and 8% against cases with 1%, 3% and 10%.
    spread = band_spread(cases, labels, bands)
    assert spread.upper_over_lower == pytest.approx(0.19 / 3 - 0.14 / 3)
    assert spread.top_over_bottom == pytest.approx(0.05)
    # Of three bands the middle one is in neither half.
    three = [bands[0], replace(bands[1], enough_cases=False), *bands[2:]]
    spread = band_spread(cases, labels, three)
    assert spread.upper_over_lower == pytest.approx(0.07 - 0.02)
    one = [replace(band, enough_cases=not position) for position, band in enumerate(bands)]
    assert band_spread(cases, labels, one) == Spread(None, None)


# The verdict


def judgement(
    candidate: Candidate,
    at_2: tuple[list[float], list[float]],
    at_3: tuple[list[float], list[float]],
    upper_over_lower: float | None = 0.01,
) -> Judgement:
    """Bands with these mean returns, and returns over the benchmark, at two horizons."""
    statistics = [
        Statistic(band, horizon, Regime.ALL, summary(50, mean, excess), True)
        for horizon, (means, excesses) in {2: at_2, 3: at_3}.items()
        for band, mean, excess in zip(band_subjects(ALL_GROUPS, 10), means, excesses, strict=False)
    ]
    definition = BacktestDefinition((2, 3), 10, 30, 50.0, "SPY")
    now = datetime(2024, 1, 1, tzinfo=UTC)
    result = BacktestResult(now.date(), now, "x", definition, statistics)
    return Judgement(candidate, ALL_GROUPS, result, Spread(upper_over_lower, None))


UP, DOWN, MIXED = [1.0, 2.0, 3.0, 4.0], [4.0, 3.0, 2.0, 1.0], [2.0, 1.0, 4.0, 3.0]
LITTLE = [2.0, 4.0, 1.0, 3.0]  # a rank correlation of 0
LESS = [3.0, 4.0, 1.0, 2.0]  # -0.6


@pytest.mark.parametrize(
    ("judged", "failed"),
    [
        (judgement(REGRESSION, (UP, UP), (UP, UP)), ()),
        (judgement(REGRESSION, (UP, MIXED), (UP, MIXED)), ()),
        # Not confirmed at three sessions, but better than the reference by both measures.
        (judgement(REGRESSION, (UP, UP), (LITTLE, LITTLE)), ()),
        (judgement(REGRESSION, (UP, UP), (LITTLE, LESS)), (Criterion.LONG_HORIZON,)),
        (judgement(REGRESSION, (UP, UP), (UP, LESS)), (Criterion.LONG_HORIZON,)),
        (judgement(REGRESSION, (UP, UP), ([1.0], [1.0])), (Criterion.LONG_HORIZON,)),
        (judgement(REGRESSION, (UP, LITTLE), (UP, UP)), (Criterion.CHECK,)),
        (judgement(REGRESSION, ([1.0], [1.0]), (UP, UP)), (Criterion.CHECK,)),
        (judgement(REGRESSION, (UP, UP), (UP, UP), 0.0), (Criterion.SPREAD,)),
        (judgement(REGRESSION, (UP, UP), (UP, UP), None), (Criterion.SPREAD,)),
        (judgement(REGRESSION, (DOWN, DOWN), (DOWN, DOWN), -0.1), tuple(Criterion)),
    ],
)
def test_verdict(judged: Judgement, failed: tuple[Criterion, ...]) -> None:
    reference = judgement(REFERENCE, (DOWN, DOWN), (LESS, LESS))
    weighting = Weighting(REGRESSION, ALL_GROUPS, {"trend": 1.0})
    verdict = study_verdict(weighting, [reference, judged], 2, 3, 0.5)
    assert verdict.failed == failed
    assert verdict.outcome == (StudyOutcome.FAILS if failed else StudyOutcome.PASSES)


def test_nothing_to_test() -> None:
    verdict = study_verdict(Weighting(EVIDENCE, ALL_GROUPS, None), [], 2, 3, 0.5)
    assert (verdict.outcome, verdict.failed) == (StudyOutcome.NOTHING_TO_TEST, ())


# The whole study, on stocks whose signals never change

# What each part adds to the return over the index, from a score of 0 to one of 100.
Effects = Mapping[str, float]
STOCKS = list(product((0, 1), (0, 1), (0, 1, 2)))  # trend, relative strength, volume signals
ACTIVE = {"T1": 0, "T2": 0, "T3": 0, "T4": 0, "R1": 1}
GOOD: Effects = {"trend": -0.04, "relative_strength": 0.01, "volume": 0.02}
OPPOSITE: Effects = {name: -effect for name, effect in GOOD.items()}


def steady_universe(settings: Settings, effects: Callable[[int], Effects]) -> UniverseAnalysis:
    """Four years of stocks that open at 100 every day; `effects` by year give their close.

    So the return of every window is that of its last day. The index does not move.
    """
    dates = pd.bdate_range("2019-01-01", "2022-12-31", name="date")
    names = [f"S{number}" for number in range(len(STOCKS))]
    by_year = pd.DataFrame([effects(year) for year in dates.year], index=dates)

    def bars(close: pd.Series) -> pd.DataFrame:
        flat = pd.Series(100.0, index=dates)
        frame = pd.DataFrame({"open": flat, "high": flat, "low": flat, "close": close})
        return frame.assign(adj_close=close, volume=1.0, dividend=0.0, split_ratio=0.0)

    stocks = {
        name: bars(
            100
            * (
                1
                + trend * by_year["trend"]
                + strength * by_year["relative_strength"]
                + volume / 2 * by_year["volume"]
            )
        )
        for name, (trend, strength, volume) in zip(names, STOCKS, strict=True)
    }

    def frame(values: list[bool]) -> pd.DataFrame:
        return pd.DataFrame([values] * len(dates), index=dates, columns=names)

    nothing = frame([False] * len(names))
    active = dict.fromkeys(SIGNALS, nothing)
    active |= {signal: frame([bool(s[at]) for s in STOCKS]) for signal, at in ACTIVE.items()}
    active |= {"V1": frame([s[2] > 0 for s in STOCKS]), "V2": frame([s[2] > 1 for s in STOCKS])}
    groups = group_scores(active)
    return UniverseAnalysis(
        preset="steady",
        members=pd.DataFrame(),
        as_of=dates[-1].date(),
        bars=stocks,
        benchmark_bars=bars(pd.Series(100.0, index=dates)),
        signals=UniverseSignals(active, ~nothing, pd.DataFrame(), nothing, nothing, nothing),
        groups=groups,
        timing=timing_ratings(groups, ~nothing, settings.rating.group_weights),
        conditions=pd.DataFrame({"score": 80.0}, index=dates),
    )


@pytest.fixture
def quick(settings: Settings) -> Settings:
    changed = tune(settings, "backtest", horizons=[1, 2, 3], default_horizon=2)
    return tune(
        changed,
        "backtest.weight_study",
        split_date=date(2021, 1, 1),
        long_horizon=3,
        walk_forward_first_year=2,
    )


def weights_of(weightings: list[Weighting], candidate: Candidate, variant: TimingVariant) -> dict:
    [found] = [w for w in weightings if (w.candidate, w.variant) == (candidate, variant)]
    return found.weights


def expected_weights(variant: TimingVariant, **weights: float) -> object:
    entry = ["entry"] if variant == BEST_ENTRY else ["breakout", "pullback", "momentum"]
    names = ["trend", *entry, "volume", "relative_strength"]
    return pytest.approx({name: weights.get(name, 0.0) for name in names})


@pytest.fixture
def good_study(quick: Settings) -> WeightStudy:
    return run_weight_study(steady_universe(quick, lambda year: GOOD), quick)


@pytest.mark.parametrize("variant", list(TimingVariant))
def test_fitted_weights_of_a_known_universe(
    good_study: WeightStudy, variant: TimingVariant
) -> None:
    fits = good_study.weightings
    third = expected_weights(variant, relative_strength=1 / 3, volume=2 / 3)
    assert weights_of(fits, REGRESSION, variant) == third
    # Volume above zero: 0.75 of 2% on average, against 1% for relative strength.
    by_evidence = expected_weights(variant, relative_strength=0.4, volume=0.6)
    assert weights_of(fits, EVIDENCE, variant) == by_evidence
    assert good_study.unconstrained[variant] == expected_weights(variant, **GOOD)
    reference = weights_of(fits, REFERENCE, variant)
    assert reference == pytest.approx(dict.fromkeys(reference, 1 / len(reference)))


def test_judging_a_known_universe(good_study: WeightStudy) -> None:
    study = good_study
    # Stocks x sessions of 2021 and 2022; the last two have no window.
    sessions = len(pd.bdate_range("2021-01-01", "2022-12-31"))
    assert study.test_cases == 12 * (sessions - 2)
    assert study.fitting_cases == 12 * (len(pd.bdate_range("2019-01-01", "2020-12-31")) - 2)

    # A rating of (relative strength + 2 x volume) / 3. In every band half of the stocks are
    # in an uptrend, which costs 2% on average.
    judged = study.judgement(REGRESSION, ALL_GROUPS)
    bands = judged.result.select(band_subjects(ALL_GROUPS, 10), 2, Regime.ALL)
    used = {band.subject.key: band.summary for band in bands if band.summary.cases}
    assert [figures.mean_excess_return for figures in used.values()] == pytest.approx(
        [-0.02, -0.01, 0.0, 0.01]
    )
    assert list(used) == [f"all_groups:{lower}" for lower in (0, 30, 60, 90)]
    assert [figures.stocks for figures in used.values()] == [2, 4, 4, 2]
    [baseline] = judged.result.select([BASELINE], 2, Regime.ALL)
    assert baseline.summary.cases == study.test_cases
    assert judged.result.mean_over_baseline(bands[9]) == pytest.approx(0.01 + 0.005)
    assert judged.spread.top_over_bottom == pytest.approx(0.03)
    assert judged.spread.upper_over_lower == pytest.approx(0.01 / 3 + 0.04 / 3)

    for horizon in (1, 2, 3):
        check = judged.check(horizon, Regime.ALL, study.threshold)
        assert check.outcome == CheckOutcome.CONFIRMED
        assert [entry.correlation for entry in check.validations] == pytest.approx([1, 1])
        assert judged.check(horizon, Regime.MARKET_LOW, 0.5).outcome == CheckOutcome.UNKNOWN
    # With equal weights the uptrend, which is bad here, counts as much as the rest.
    for judgements in (study.judgements, study.reference_before):
        for reference in judgements:
            if reference.candidate == REFERENCE:
                check = reference.check(2, Regime.ALL, study.threshold)
                assert check.outcome == CheckOutcome.NOT_CONFIRMED
                assert reference.spread.upper_over_lower < 0

    assert [verdict.outcome for verdict in study.verdicts] == [StudyOutcome.PASSES] * 4
    assert (
        variant_verdict_text(ALL_GROUPS, study) == "All groups: passed by Regression and Evidence."
    )


def test_a_relation_that_ends_at_the_split(quick: Settings) -> None:
    analysis = steady_universe(quick, lambda year: GOOD if year < 2021 else OPPOSITE)
    study = run_weight_study(analysis, quick)
    # The weights are those of the first years, although the later ones say the opposite.
    third = expected_weights(ALL_GROUPS, relative_strength=1 / 3, volume=2 / 3)
    assert weights_of(study.weightings, REGRESSION, ALL_GROUPS) == third
    assert {verdict.outcome for verdict in study.verdicts} == {StudyOutcome.FAILS}
    assert study.verdicts[0].failed == (Criterion.CHECK, Criterion.SPREAD, Criterion.LONG_HORIZON)
    text = verdict_text(study.verdicts[0], study)
    assert text.startswith("Regression: does not pass. Over 2 sessions, higher bands of All groups")
    assert "the upper half of the bands did not beat the lower half" in text
    assert variant_verdict_text(ALL_GROUPS, study) == "All groups: no candidate passes."

    # Year by year, without the year of the first case.
    assert [(year.year, year.before_split) for year in study.years] == [
        (2020, True),
        (2021, False),
        (2022, False),
    ]
    for year, sign in zip(study.years, (1, -1, -1), strict=True):
        [judged] = [
            entry
            for entry in year.judgements
            if (entry.candidate, entry.variant) == (REGRESSION, ALL_GROUPS)
        ]
        # The last two days of 2020 already have the returns of 2021.
        assert judged.spread.top_over_bottom == pytest.approx(sign * 0.03, abs=0.001)
        check = judged.check(2, Regime.ALL, 0.5)
        assert [entry.correlation for entry in check.validations] == pytest.approx([sign] * 2)
        assert {entry.horizon for entry in judged.result.statistics} == {2}


def test_no_part_deserves_a_weight(quick: Settings) -> None:
    bad = {"trend": -0.01, "relative_strength": -0.02, "volume": -0.01}
    study = run_weight_study(steady_universe(quick, lambda year: bad), quick)
    assert {verdict.outcome for verdict in study.verdicts} == {StudyOutcome.NOTHING_TO_TEST}
    assert {judged.candidate for judged in study.judgements} == {REFERENCE}
    assert {judged.candidate for judged in study.walk_forward.judgements} == {REFERENCE}
    assert "nothing to test" in verdict_text(study.verdicts[0], study)


def test_walk_forward_by_hand(quick: Settings) -> None:
    only_strength = {"trend": 0.0, "relative_strength": 0.01, "volume": 0.0}
    only_volume = {"trend": 0.0, "relative_strength": 0.0, "volume": 0.01}
    analysis = steady_universe(quick, lambda year: only_strength if year < 2020 else only_volume)
    walk = run_weight_study(analysis, quick).walk_forward
    assert list(walk.weightings) == [2020, 2021, 2022]
    strength = expected_weights(ALL_GROUPS, relative_strength=1)
    assert weights_of(walk.weightings[2020], REGRESSION, ALL_GROUPS) == strength
    later = weights_of(walk.weightings[2022], REGRESSION, ALL_GROUPS)
    assert later["volume"] > later["relative_strength"] > 0
    # The pooled result uses for each year the weights fitted before it.
    [pooled] = [
        entry
        for entry in walk.judgements
        if (entry.candidate, entry.variant) == (REGRESSION, ALL_GROUPS)
    ]
    [top] = pooled.result.select(band_subjects(ALL_GROUPS, 10)[-1:], 2, Regime.ALL)
    sessions = [len(pd.bdate_range(f"{year}-01-01", f"{year}-12-31")) for year in range(2020, 2023)]
    # In 2020 all six stocks with relative strength have 100, later the two with both.
    assert top.summary.cases == 6 * sessions[0] + 2 * (sessions[1] + sessions[2] - 2)


def test_too_little_history(quick: Settings) -> None:
    analysis = steady_universe(quick, lambda year: GOOD)
    early = tune(quick, "backtest.weight_study", split_date=date(2019, 1, 3))
    with pytest.raises(StudyError, match="only 0 cases ending before 2019-01-03, at least 30"):
        run_weight_study(analysis, early)
    late = tune(quick, "backtest.weight_study", split_date=date(2023, 1, 1))
    with pytest.raises(StudyError, match="only 0 cases from 2023-01-01"):
        run_weight_study(analysis, late)


def test_names_of_the_parts() -> None:
    assert [part_name(name) for name in ("trend", ENTRY)] == ["Trend", "Entry"]


# No leakage


@pytest.mark.parametrize("seed", [1, 2, 3])
def test_nothing_after_the_split_changes_the_fitted_weights(settings: Settings, seed: int) -> None:
    bars = random_universe(seed)
    split = date(2017, 1, 1)
    # The calendar years of the data are 2015 to 2017.
    settings = tune(settings, "backtest.weight_study", split_date=split, walk_forward_first_year=3)
    last_known = bars["SPY"].loc[: pd.Timestamp(split)].index[-1]
    changed = with_another_future(bars, last_known)
    as_of = bars["SPY"].index[-1].date()
    study, other = (
        run_weight_study(analyse(universe, as_of, settings), settings)
        for universe in (bars, changed)
    )
    assert study.weightings == other.weightings
    assert study.unconstrained == other.unconstrained
    assert study.fitting_cases == other.fitting_cases
    before, after = (
        [entry.result.statistics for entry in result.reference_before] for result in (study, other)
    )
    assert before == after
    # The weights of the walk forward for 2017 come from the same cases.
    assert study.walk_forward.weightings == other.walk_forward.weightings
    assert list(study.walk_forward.weightings) == [2017]

    # The test proves something: there are weights, and the later data does differ.
    fitted = [entry for entry in study.weightings if entry.candidate != REFERENCE]
    assert any(entry.weights is not None for entry in fitted)
    first, second = study.judgements[0].result, other.judgements[0].result
    assert first.statistics != second.statistics
    # With a later split the changed bars are in the fitting period, and the weights differ.
    later = tune(settings, "backtest.weight_study", split_date=date(2017, 5, 1))
    assert (
        run_weight_study(analyse(bars, as_of, later), later).weightings
        != run_weight_study(analyse(changed, as_of, later), later).weightings
    )


def test_each_year_of_the_walk_forward_knows_only_the_years_before(quick: Settings) -> None:
    analysis = steady_universe(quick, lambda year: GOOD)
    changed = steady_universe(quick, lambda year: GOOD if year < 2021 else OPPOSITE)
    walk, other = (run_weight_study(each, quick).walk_forward for each in (analysis, changed))
    for year in (2020, 2021):
        assert walk.weightings[year] == other.weightings[year]
        assert any(entry.weights for entry in walk.weightings[year])
    assert walk.weightings[2022] != other.weightings[2022]
    assert walk.judgements != other.judgements


def test_without_years_for_the_walk_forward(settings: Settings) -> None:
    # Three calendar years of data, and one stock that never passes the filters.
    bars = random_universe(1)
    thin = bars["S0"].assign(volume=1.0)
    stocks = {"S0": thin, **{name: bars[name] for name in ("S3", "S4", "S5")}}
    members = pd.DataFrame({"name": list(stocks), "sector": "Tech"}, index=list(stocks))
    analysis = analyse_bars(
        stocks, bars["SPY"], bars["^VIX"], settings, members=members, preset="x"
    )
    settings = tune(settings, "backtest.weight_study", split_date=date(2016, 12, 1))
    study = run_weight_study(analysis, settings)
    [baseline] = study.judgements[0].result.select([BASELINE], 20, Regime.ALL)
    assert baseline.summary.stocks == 3
    assert study.walk_forward.weightings == {}
    assert study.walk_forward.judgements == []
