"""The scorecard, the cases it is fitted to, and the check on later years."""

from dataclasses import replace

import numpy as np
import pandas as pd
import pytest

from stock_scanner.analysis import UniverseAnalysis, analyse_bars
from stock_scanner.backtest.cases import case_source, first_row
from stock_scanner.chance.base_breakout import (
    DayGroup,
    base_breakout_days,
    base_breakout_returns,
)
from stock_scanner.chance.cases import ChanceCases, forward_returns, stock_days, training_cases
from stock_scanner.chance.check import (
    Criterion,
    Judgement,
    area_under_curve,
    calibration_bands,
    check_horizon,
    failed_criteria,
    judge,
    mean_within_day_auc,
)
from stock_scanner.chance.fit import (
    ChanceError,
    fit_model,
    has_enough_history,
    is_due,
    is_usable,
    model_version,
)
from stock_scanner.chance.model import (
    Scorecard,
    fit_scorecard,
    points_of,
    range_edges,
    range_numbers,
    ridge_penalty,
    start_chance,
    stated_chances,
)
from stock_scanner.config import Settings
from stock_scanner.history.outcomes import is_gain
from stock_scanner.prices.adjust import adjusted_bars
from tests.chance_helpers import FITTED, make_cases, quick, random_market, random_model
from tests.helpers import bars_from_closes, tune
from tests.test_universe_signals import random_bars

# Outcomes


def test_forward_returns() -> None:
    closes = np.array([[100.0, 50.0], [110.0, np.nan], [100.0, 25.0], [121.0, 50.0]])
    returns = forward_returns(closes, 2)
    np.testing.assert_allclose(returns[:, 0], [0.0, 10.0, np.nan, np.nan])
    np.testing.assert_allclose(returns[:, 1], [-50.0, np.nan, np.nan, np.nan])


def test_a_gain_is_strictly_above() -> None:
    # 0.1 + 0.2 is not 0.3 in binary, but it is no gain either.
    changes = np.array([1e-6, 0.0, -1e-6, 100 * ((0.1 + 0.2) / 0.3 - 1), np.nan])
    assert is_gain(changes).tolist() == [True, False, False, False, False]


def test_outcomes_use_adjusted_closes(settings: Settings) -> None:
    """A split and a dividend are no loss."""
    raw = bars_from_closes([100.0, 50.0, 49.0])
    raw["adj_close"] = [49.0, 49.0, 49.5]  # The split and the dividend are in it.
    closes = adjusted_bars(raw)["close"].to_numpy()[:, None]
    returns = forward_returns(closes, 1)
    assert is_gain(returns[:2, 0]).tolist() == [False, True]


# The scorecard

FEATURE = np.array([[1.0], [1.0], [1.0], [1.0], [5.0], [5.0], [5.0], [np.nan], [np.nan], [np.nan]])
GAINED = np.array([1, 0, 0, 0, 1, 1, 0, 1, 0, 0], dtype=bool)


def tiny(penalty: float = 0.0) -> Scorecard:
    return fit_scorecard(["x"], [False], FEATURE, GAINED, 5, 2, penalty)


def test_without_a_penalty_a_range_states_its_share_of_gains() -> None:
    card = tiny()
    asked = np.array([[0.0], [1.0], [5.0], [9.0], [np.nan]])
    assert (
        range_numbers(FEATURE[:, 0], card.features[0].edges).tolist() == [1] * 4 + [2] * 3 + [0] * 3
    )
    np.testing.assert_allclose(stated_chances(card, asked), [1 / 4, 1 / 4, 2 / 3, 2 / 3, 1 / 3])
    assert (card.base, card.cases, card.horizon) == (0.4, 10, 5)


def test_a_flag_has_two_ranges() -> None:
    flags = np.array([[0.0]] * 5 + [[1.0]] * 4)
    gained = np.array([1, 0, 0, 0, 0, 1, 1, 1, 0], dtype=bool)
    card = fit_scorecard(["T1"], [True], flags, gained, 5, 5, 0.0)
    np.testing.assert_allclose(stated_chances(card, np.array([[0.0], [1.0]])), [0.2, 0.75])


def test_a_penalty_pulls_towards_the_base() -> None:
    asked = np.array([[5.0]])
    chances = [stated_chances(tiny(penalty), asked)[0] for penalty in (0.0, 0.1, 1.0, 1e6)]
    assert chances == sorted(chances, reverse=True)
    assert chances[-1] == pytest.approx(0.4, abs=1e-5)


def test_two_features_add_up() -> None:
    """The log-odds of independent effects are found again."""
    pairs = {(0, 0): 0.2, (0, 1): 0.5, (1, 0): 0.5, (1, 1): 0.8}
    values = [pair for pair in pairs for _ in range(100)]
    gained = [case < 100 * share for share in pairs.values() for case in range(100)]
    card = fit_scorecard(["a", "b"], [True, True], np.array(values), np.array(gained), 5, 5, 0.0)
    np.testing.assert_allclose(stated_chances(card, np.array(list(pairs))), list(pairs.values()))


def test_weights_average_zero_over_the_cases() -> None:
    card = tiny(0.01)
    _, low, high = card.features[0].weights
    missing = card.features[0].weights[0]
    assert 3 * missing + 4 * low + 3 * high == pytest.approx(0)


def test_an_unseen_range_has_no_weight() -> None:
    card = fit_scorecard(["x"], [False], np.nan_to_num(FEATURE), GAINED, 5, 2, 0.01)
    assert card.features[0].weights[0] == 0


def test_the_same_cases_give_the_same_weights() -> None:
    random = np.random.default_rng(1)
    values = random.normal(size=(5000, 6)).astype(np.float32)
    gained = random.random(5000) < 0.5 + 0.05 * np.sign(values[:, 0])
    cards = [
        fit_scorecard(list("abcdef"), [False] * 6, values, gained, 5, 5, 0.01) for _ in range(2)
    ]
    assert cards[0] == cards[1]


@pytest.mark.parametrize("gained", [[True, True], [False, False]])
def test_only_gains_or_only_losses_cannot_be_fitted(gained: list[bool]) -> None:
    with pytest.raises(ChanceError, match="not both"):
        fit_scorecard(["x"], [False], np.zeros((2, 1)), np.array(gained), 5, 5, 0.0)


def test_edges() -> None:
    assert range_edges(np.arange(1.0, 6.0), 4, is_flag=False) == (2.0, 3.0, 4.0)
    assert range_edges(np.array([1.0, 1.0, 1.0, 9.0]), 4, is_flag=False) == (1.0, 3.0)
    assert range_edges(np.array([1.0, 2.0, 9.0, 9.0]), 4, is_flag=False) == (1.75, 2.0, 5.5)
    assert range_edges(np.array([7.0, 7.0]), 4, is_flag=False) == ()
    assert range_edges(np.array([np.nan]), 4, is_flag=False) == ()
    assert range_edges(np.array([0.0]), 4, is_flag=True) == (0.5,)


def test_points_add_up_to_the_chance() -> None:
    random = np.random.default_rng(2)
    values = random.normal(size=(2000, 4))
    gained = random.random(2000) < 1 / (1 + np.exp(-values[:, 0] + values[:, 1]))
    card = fit_scorecard(list("abcd"), [False] * 4, values, gained, 5, 5, 0.001)
    for stock in values[:20]:
        points = points_of(card, stock)
        chance = stated_chances(card, stock[None, :])[0]
        assert 100 * start_chance(card) + points.sum() == pytest.approx(100 * chance, abs=1e-9)
    level = replace(card, features=tuple(replace(f, weights=(0.0,) * 6) for f in card.features))
    assert points_of(level, values[0]).tolist() == [0.0] * 4


def test_ridge_penalty() -> None:
    # 1,000 sessions hold 50 windows of 20; 50 x 20 stocks are 1,000 independent cases.
    assert ridge_penalty(1000, 20, 20, 0.05) == pytest.approx(400 / 1000)
    assert ridge_penalty(1000, 40, 20, 0.05) == pytest.approx(400 / 500)


# The walk forward


def test_no_window_of_a_training_case_reaches_the_test_year() -> None:
    dates = pd.bdate_range("2018-01-01", "2020-12-31")
    cases = make_cases([1.0] * len(dates))
    start = first_row(dates, pd.Timestamp("2020-01-01").date())
    training = training_cases(cases, 20, 1, start)
    assert dates[training.rows + 20].max() < pd.Timestamp("2020-01-01")
    # The very next day would end on the first session of the year.
    assert dates[training.rows.max() + 1 + 20] == pd.Timestamp("2020-01-01")
    thinned = training_cases(cases, 20, 6, start)
    assert set(np.diff(thinned.rows)) == {6}


def test_the_check_fits_only_on_the_past(settings: Settings) -> None:
    config = tune(settings, "chance", min_training_sessions=200).chance
    dates = pd.bdate_range("2018-01-01", "2020-12-31")
    random = np.random.default_rng(3)
    returns = random.normal(size=len(dates)).tolist()
    cases = make_cases(returns, random.normal(size=(len(dates), 1)).tolist())
    seen: list[ChanceCases] = []

    def fit(training: ChanceCases) -> Scorecard:
        seen.append(training)
        return fit_scorecard(["x"], [False], training.values, training.gained, 5, 2, 0.1)

    def check(given: ChanceCases) -> tuple[list[float], list[float]]:
        result = check_horizon(given, 5, 1, dates, fit, config)
        assert [entry.year for entry in result.years] == [2019, 2020]
        return [e.reference for e in result.years], [e.judgement.brier for e in result.years]

    references, briers = check(cases)
    assert [dates[training.rows.max() + 5].year for training in seen] == [2018, 2019]
    assert references[0] == pytest.approx(np.mean([value > 0 for value in returns[: 261 - 5]]))
    # Whatever happens from 2020 on, the scorecard for 2020 and the result for 2019 stay.
    late = dates.year.to_numpy() == 2020
    changed = replace(cases, returns=np.where(late, 1.0, cases.returns))
    seen_before = [training.returns.copy() for training in seen]
    after_references, after_briers = check(changed)
    assert after_references == references
    assert after_briers[0] == briers[0]
    assert after_briers[1] != briers[1]
    for before, after in zip(seen_before, seen[2:], strict=True):
        np.testing.assert_array_equal(before, after.returns)


def test_a_year_needs_enough_sessions_before_it(settings: Settings) -> None:
    config = tune(settings, "chance", min_training_sessions=300).chance
    dates = pd.bdate_range("2018-01-01", "2020-12-31")
    cases = make_cases([1.0, -1.0] * (len(dates) // 2) + [1.0] * (len(dates) % 2))

    def fit(training: ChanceCases) -> Scorecard:
        return fit_scorecard(["x"], [False], training.values, training.gained, 5, 2, 0.1)

    assert [y.year for y in check_horizon(cases, 5, 1, dates, fit, config).years] == [2020]
    none = check_horizon(
        cases, 5, 1, dates, fit, config.model_copy(update={"min_training_sessions": 9999})
    )
    assert (none.years, none.pooled, none.confirmed) == ((), None, False)


def test_judgement_by_hand() -> None:
    chances = np.array([0.4, 0.5, 0.6, 0.7])
    cases = make_cases([-1.0, 2.0, -3.0, 4.0])
    result = judge(chances, np.full(4, 0.5), cases, 0.25)
    assert result.brier == pytest.approx((0.16 + 0.25 + 0.36 + 0.09) / 4)
    assert result.reference_brier == pytest.approx(0.25)
    assert result.skill == pytest.approx(1 - 0.215 / 0.25)
    assert result.is_skilled
    # Pairs of a gain and a loss: 0.5 and 0.7 against 0.4 and 0.6; three of four are right.
    assert result.auc == pytest.approx(0.75)
    assert (result.top_share, result.bottom_share) == (1.0, 0.0)
    assert result.spread[1] == pytest.approx(0.55)
    assert (result.cases, result.stocks, result.sessions) == (4, 1, 4)


def test_a_constant_has_no_skill_and_separates_nothing() -> None:
    cases = make_cases([-1.0, 2.0, 2.0, 4.0])
    result = judge(np.full(4, 0.6), np.full(4, 0.6), cases, 0.1)
    assert result.skill == 0
    assert not result.is_skilled
    assert result.top_share == result.bottom_share == 0.75
    assert not result.is_separated
    assert result.auc == 0.5


def test_auc_without_both_outcomes() -> None:
    assert area_under_curve(np.array([0.1, 0.2]), np.array([True, True])) is None


def test_calibration_bands() -> None:
    chances = np.array([0.549, 0.55, 0.59, 0.60, 1.0])
    bands = calibration_bands(chances, np.array([1, 0, 1, 1, 1], dtype=bool), 5)
    assert [(b.lower, b.upper, b.cases) for b in bands] == [
        (50, 55, 1),
        (55, 60, 2),
        (60, 65, 1),
        (95, 100, 1),
    ]
    assert bands[1].mean_chance == pytest.approx(0.57)
    assert bands[1].gain_share == 0.5


def judged(chances: list[float], gained: list[bool], rows: list[int] | None = None) -> Judgement:
    """Judge chances of one day, or of the given days, against a reference of 50%."""
    returns = [1.0 if gain else -1.0 for gain in gained]
    days = [0] * len(chances) if rows is None else rows
    return judge(np.array(chances), np.full(len(chances), 0.5), make_cases(returns, rows=days), 0.1)


def test_area_within_a_day_by_hand() -> None:
    chances = np.array([0.6, 0.4, 0.5, 0.9, 0.2, 0.8, 0.7])
    gained = np.array([1, 0, 1, 0, 1, 1, 1], dtype=bool)
    days = np.array([1, 1, 1, 2, 2, 2, 3])
    # Day 1: both pairs right. Day 2: both wrong. Day 3 has only a gain.
    assert mean_within_day_auc(chances, gained, days) == pytest.approx(0.5)
    shuffled = np.array([5, 0, 6, 3, 1, 4, 2])
    assert mean_within_day_auc(chances[shuffled], gained[shuffled], days[shuffled]) == 0.5
    assert mean_within_day_auc(chances[-1:], gained[-1:], days[-1:]) is None


def test_the_rule_for_confirmed(settings: Settings) -> None:
    config = tune(settings, "chance.check", min_good_years=0.66).chance
    good, bad = judged([0.4, 0.6], [False, True]), judged([0.6, 0.4], [False, True])
    assert good.is_skilled
    assert not bad.is_skilled
    assert (good.within_day_auc, bad.within_day_auc) == (1.0, 0.0)
    yearly = (Criterion.YEARLY_SKILL, Criterion.YEARLY_SEPARATION, Criterion.YEARLY_RANKING)
    assert failed_criteria(good, [good, good, bad], config) == ()  # Two of three are enough.
    assert failed_criteria(good, [good, bad], config) == yearly
    assert failed_criteria(bad, [good, good, bad], config) == (
        Criterion.POOLED_SKILL,
        Criterion.POOLED_RANKING,
    )


@pytest.mark.parametrize(
    ("pooled", "expected"),
    [
        (0.5101, ()),
        (0.51, (Criterion.POOLED_RANKING,)),  # It must be above the limit.
        (0.4, (Criterion.POOLED_RANKING,)),
        (None, (Criterion.POOLED_RANKING,)),
    ],
)
def test_the_margin_of_the_ranking_within_a_day(
    settings: Settings, pooled: float | None, expected: tuple[Criterion, ...]
) -> None:
    config = tune(settings, "chance.check", min_within_day_auc_margin=0.01).chance
    good = judged([0.4, 0.6], [False, True])
    assert failed_criteria(replace(good, within_day_auc=pooled), [good], config) == expected


def test_a_year_is_ranked_above_a_half_without_the_margin(settings: Settings) -> None:
    good = judged([0.4, 0.6], [False, True])
    just, not_quite = replace(good, within_day_auc=0.5001), replace(good, within_day_auc=0.5)
    config = settings.chance
    assert failed_criteria(good, [just, just, not_quite], config) == ()
    assert failed_criteria(good, [just, not_quite], config) == (Criterion.YEARLY_RANKING,)


def test_knowing_only_good_and_bad_days_confirms_nothing(settings: Settings) -> None:
    """Outcomes dealt out at random among the stocks of each day must never be confirmed."""
    config = tune(settings, "chance", min_training_sessions=200).chance
    dates = pd.bdate_range("2016-01-01", "2020-12-31")
    random = np.random.default_rng(4)
    stocks = 40
    rows = np.repeat(np.arange(len(dates)), stocks)
    good_day = random.random(len(dates)) < 0.5
    # A feature of the day, which tells how many gains there are, and one of the stock.
    values = np.column_stack([good_day[rows], random.normal(size=len(rows))])
    gained = random.random(len(rows)) < np.where(good_day[rows], 0.65, 0.4)
    columns = np.tile(np.arange(stocks), len(dates))
    cases = ChanceCases(values, np.where(gained, 1.0, -1.0), rows, columns)

    def fit(training: ChanceCases) -> Scorecard:
        return fit_scorecard(
            ["day", "stock"], [True, False], training.values, training.gained, 5, 5, 0.01
        )

    result = check_horizon(cases, 5, 1, dates, fit, config)
    assert [entry.year for entry in result.years] == [2017, 2018, 2019, 2020]
    assert result.pooled.skill > 0.05
    assert result.skilled_years == result.separated_years == 4
    assert result.pooled.within_day_auc == pytest.approx(0.5, abs=0.01)
    assert Criterion.POOLED_RANKING in result.failed
    assert not result.confirmed


# The whole model


@pytest.fixture
def short(settings: Settings) -> Settings:
    return quick(settings)


def test_a_model_of_a_small_market(short: Settings) -> None:
    model = random_model(short)
    assert [card.horizon for card in model.scorecards] == [2, 5, 10, 20]
    assert [check.horizon for check in model.checks] == [2, 5, 10, 20]
    assert model.version == model_version(short)
    analysis = random_market(short)
    days = stock_days(analysis, case_source(analysis, short), short)
    cases = days.cases(5)
    everything = training_cases(cases, 5, 2, len(days.dates))
    assert model.scorecard(5).cases == len(everything.rows)
    assert model.scorecard(5).base == pytest.approx(everything.gained.mean())
    assert model.first_date == days.dates[days.rows[0]].date()
    assert model == random_model(short)


def test_bars_after_the_date_do_not_count(short: Settings) -> None:
    analysis = random_market(short)
    day = analysis.signals.eligible.index[600].date()
    until = replace(analysis, as_of=day)
    later = pd.Timestamp(day) + pd.Timedelta(days=1)
    changed = {
        ticker: pd.concat([bars[: pd.Timestamp(day)], bars[later:].assign(adj_close=1.0)])
        for ticker, bars in analysis.bars.items()
    }
    models = [fit_model(entry, short, FITTED) for entry in (until, replace(until, bars=changed))]
    assert models[0] == models[1]
    assert models[0].as_of == day


def test_too_little_history(settings: Settings) -> None:
    analysis = random_market(settings, 520)
    assert not has_enough_history(analysis, settings)
    with pytest.raises(ChanceError, match="fewer than 400 sessions"):
        fit_model(analysis, settings, FITTED)
    assert has_enough_history(random_market(quick(settings)), quick(settings))


def test_when_a_model_is_due(short: Settings) -> None:
    model = random_model(short)
    later = FITTED + pd.Timedelta(days=30)
    assert is_due(None, "small", short, FITTED)
    assert not is_due(model, "small", short, later - pd.Timedelta(seconds=1))
    assert is_due(model, "small", short, later)
    assert is_due(model, "other", short, FITTED)
    # What changes the estimate makes a model useless, what changes the display does not.
    assert not is_usable(model, "small", tune(short, "chance", ranges=4))
    assert not is_usable(model, "small", tune(short, "signals", sma_short=21))
    assert is_usable(model, "small", tune(short, "chance", refit_days=5, min_edge_points=3.0))


# Breakouts from a long low base


def breakout_market(short: Settings, closes: list[float]) -> UniverseAnalysis:
    """One stock with these closes, and high volume 40 sessions before the end."""
    bars = bars_from_closes(closes).assign(volume=1_000_000.0)
    bars.iloc[-40, bars.columns.get_loc("volume")] = 5_000_000.0
    members = pd.DataFrame({"name": ["Alpha"], "sector": ["Tech"]}, index=["AAA"])
    volatility = random_bars(98, len(closes))
    return analyse_bars({"AAA": bars}, bars, volatility, short, members=members, preset="small")


HIGH = [200.0 + day % 2 for day in range(200)]
LOW = [100.0 + day % 2 for day in range(300)]
AFTER = [110.0 + step for step in range(40)]


@pytest.mark.parametrize(
    ("closes", "expected"),
    [
        ([*HIGH, *LOW, *AFTER], [500]),
        ([*[50.0] * 200, *LOW, *AFTER], []),  # The base lies high in the range.
        ([*HIGH, *LOW[:199], 112.0, *LOW[:100], *AFTER], []),  # Above the level 101 bars before.
    ],
)
def test_breakouts_from_a_long_low_base(
    short: Settings, closes: list[float], expected: list[int]
) -> None:
    analysis = breakout_market(short, closes)
    source = case_source(analysis, short)
    days = stock_days(analysis, source, short)
    found = base_breakout_days(analysis, source, days, short)[:, 0]
    assert np.flatnonzero(found).tolist() == expected
    groups = {
        (entry.group, entry.horizon): entry
        for entry in base_breakout_returns(analysis, source, days, short)
    }
    assert groups[DayGroup.BREAKOUTS, 2].total.cases == 1
    assert groups[DayGroup.ALL, 2].total.cases == len(closes) - 249 - 2
    total = groups[DayGroup.BASE_BREAKOUTS, 2].total
    assert (total.cases, total.enough_cases) == (len(expected), False)
    if expected:
        assert (total.stocks, total.sessions, total.gain_share) == (1, 1, 1.0)
        assert total.mean_return == total.median_return == pytest.approx(100 * (112 / 110 - 1))
        year = analysis.signals.eligible.index[500].year
        assert groups[DayGroup.BASE_BREAKOUTS, 2].years[year] == total
    else:
        assert total.gain_share is total.mean_return is total.median_return is None
