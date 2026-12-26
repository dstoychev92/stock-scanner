"""Subjects, the statistics of labelled cases, and how the results are named."""

from dataclasses import replace
from datetime import UTC, date, datetime

import numpy as np
import pandas as pd
import pytest

from stock_scanner.backtest.result import (
    BacktestDefinition,
    BacktestResult,
    BandMeasure,
    Regime,
    Statistic,
)
from stock_scanner.backtest.stats import (
    Cases,
    Summary,
    rank_correlation,
    rank_correlation_between,
    summarise,
)
from stock_scanner.backtest.subjects import (
    BASELINE,
    BENCHMARK,
    NO_SUBJECT,
    Subject,
    SubjectKind,
    band_partition,
    band_strategy,
    band_subjects,
    group_key,
    group_partition,
    group_subjects,
    sign_partitions,
    signal_subjects,
    stock_subjects,
    warning_subjects,
)
from stock_scanner.backtest.texts import (
    measure_name,
    regime_name,
    sign_past_line,
    sign_past_text,
    subject_name,
    todays_regime_name,
    too_few_cases_text,
    validation_text,
)
from stock_scanner.backtest.validation import CheckOutcome, RatingCheck, Validation, Verdict
from stock_scanner.rating import group_scores
from stock_scanner.signals.definitions import SIGNALS, SignalGroup
from stock_scanner.strategies import Strategy

DEFINITION = BacktestDefinition((5, 20), {Strategy.LONG_TERM: (20, 252)}, 10, 30, 50.0, "SPY")
ONE_DAY = pd.DatetimeIndex(["2024-06-14"])


def active_on_one_day(signals_by_ticker: dict[str, list[str]]) -> dict[str, pd.DataFrame]:
    return {
        signal: pd.DataFrame(
            {ticker: [signal in on] for ticker, on in signals_by_ticker.items()}, index=ONE_DAY
        )
        for signal in SIGNALS
    }


def test_summary_per_label() -> None:
    returns = np.array([-0.5, -0.1, 0.0, 0.1, 0.2, 0.3])
    cases = Cases(
        returns=returns,
        drops=np.array([-0.6, -0.2, 0, 0, -0.1, 0]),
        benchmark_returns=np.array([0.1, np.nan, 0.3, 0.05, np.nan, 0.1]),
        rows=np.arange(6),
        columns=np.array([0, 1, 1, 0, 1, 2]),
    )
    first, empty, second, single = summarise(cases, np.array([0, 2, 0, 0, 0, 3]), 4)
    assert (first.cases, first.stocks) == (4, 2)
    assert first.mean_return == pytest.approx(-0.05)
    assert first.median_return == pytest.approx(0.05)
    assert first.positive_share == 0.5  # zero is not positive
    assert first.mean_drop == pytest.approx(-0.7 / 4)
    # The case with a return of 0.2 has no benchmark return, so three cases are left.
    assert first.benchmark_mean_return == pytest.approx(0.45 / 3)
    assert first.mean_excess_return == pytest.approx((-0.6 - 0.3 + 0.05) / 3)
    assert first.beat_benchmark_share == pytest.approx(1 / 3)
    assert (empty.cases, empty.stocks, empty.mean_return, empty.median_return) == (0, 0, None, None)
    assert (empty.mean_excess_return, empty.beat_benchmark_share) == (None, None)
    assert (second.median_return, second.benchmark_mean_return) == (-0.1, None)
    assert (second.mean_excess_return, second.beat_benchmark_share) == (None, None)
    assert (single.cases, single.median_return) == (1, 0.3)
    # Cases with a negative label count nowhere.
    [only] = summarise(cases, np.array([0, NO_SUBJECT, NO_SUBJECT, 0, NO_SUBJECT, 0]), 1)
    assert (only.cases, only.median_return) == (3, 0.1)


def test_rounding_errors_are_not_gains() -> None:
    one = np.zeros(1, dtype=int)
    cases = Cases(np.array([2e-16]), np.zeros(1), np.zeros(1), one, one)
    [summary] = summarise(cases, one, 1)
    assert (summary.positive_share, summary.beat_benchmark_share) == (0, 0)


@pytest.mark.parametrize(
    ("values", "expected"),
    [
        ([0.1, 0.2, 0.9], 1),
        ([0.9, 0.2, 0.1, -1], -1),
        ([1, 3, 2, 4], 0.8),
        ([0.1, 0.2], None),
        ([], None),
        ([0.1, 0.1, 0.1], None),
    ],
)
def test_rank_correlation(values: list[float], expected: float | None) -> None:
    result = rank_correlation(values)
    assert result == (None if expected is None else pytest.approx(expected))


def test_rank_correlation_of_pairs_does_not_depend_on_their_order() -> None:
    # Ranks 1.5, 1.5, 3 against 1, 3, 2.
    first, second = [40.0, 40.0, 70.0], [-1.0, 5.0, 2.0]
    result = rank_correlation_between(first, second)
    assert result == pytest.approx(0.0)
    assert rank_correlation_between(first[::-1], second[::-1]) == pytest.approx(0.0)
    assert rank_correlation_between([1.0, 1.0, 1.0], second) is None
    assert rank_correlation_between([1.0, 2.0], [1.0, 2.0]) is None


def test_every_stock_day_has_one_combination_of_groups() -> None:
    signals = {"NONE": [], "A": ["T1", "T4"], "B": ["R1", "T2", "V1"], "ALL": list(SIGNALS)}
    partition = group_partition(group_scores(active_on_one_day(signals)))
    subjects = [partition.subjects[label] for label in partition.labels[0]]
    assert [subject.key for subject in subjects] == [
        "none",
        "trend",
        "trend+volume+relative_strength",
        "trend+breakout+pullback+momentum+volume+relative_strength",
    ]
    assert [subject_name(subject, DEFINITION) for subject in subjects[:3]] == [
        "No active signal",
        "Trend",
        "Trend + Volume + Relative strength",
    ]


def test_group_combinations_are_complete() -> None:
    subjects = group_subjects()
    assert len(set(subjects)) == len(subjects) == 64
    assert group_key({SignalGroup.VOLUME, SignalGroup.TREND}) == "trend+volume"


def test_sign_partitions() -> None:
    partitions = sign_partitions(
        signal_subjects(), active_on_one_day({"A": ["B1", "V1"], "B": ["V1"]})
    )
    found = {partition.subjects[0].key: partition.labels[0].tolist() for partition in partitions}
    assert list(found) == list(SIGNALS)
    assert found["B1"] == [0, NO_SUBJECT]
    assert found["V1"] == [0, 0]
    assert found["T1"] == [NO_SUBJECT, NO_SUBJECT]


@pytest.mark.parametrize("strategy", list(Strategy))
def test_rating_bands(strategy: Strategy) -> None:
    ratings = [0, 9.99, 10, 49.99999999999999, 50, 89.9, 99.9, 100, np.nan]
    partition = band_partition(strategy, pd.DataFrame([ratings]), 10)
    assert partition.labels[0].tolist() == [0, 0, 1, 5, 5, 8, 9, 9, NO_SUBJECT]
    assert partition.subjects == band_subjects(strategy, 10)
    names = [subject_name(subject, DEFINITION) for subject in partition.subjects]
    assert (len(names), names[0], names[1], names[-1]) == (
        10,
        "0 to under 10",
        "10 to under 20",
        "90 to 100",
    )


def test_bands_of_the_strategies_are_different_subjects() -> None:
    bands = [band_subjects(strategy, 25) for strategy in Strategy]
    assert [len(subjects) for subjects in bands] == [4, 4, 4]
    assert len({subject for subjects in bands for subject in subjects}) == 12


@pytest.mark.parametrize(
    ("rating", "band"),
    [(0.0, "0"), (9.99, "0"), (10.0, "10"), (49.999999999999993, "50"), (100.0, "90")],
)
def test_subjects_of_a_stock(rating: float, band: str) -> None:
    scores = {**dict.fromkeys(SignalGroup, 0.0), "volume": 50.0, "trend": 25.0}
    signs = {Strategy.SHORT_TERM: rating, Strategy.MEDIUM_TERM: 75.0, Strategy.LONG_TERM: 20.0}
    subjects = stock_subjects(scores, signs, ["T1", "V2"], 10)
    assert [(subject.kind, subject.key) for subject in subjects] == [
        ("groups", "trend+volume"),
        ("band", f"short_term:{band}"),
        ("band", "medium_term:70"),
        ("band", "long_term:20"),
        ("signal", "T1"),
        ("signal", "V2"),
    ]
    # They are subjects that the backtest has.
    assert subjects[0] in group_subjects()
    assert subjects[1] in band_subjects(Strategy.SHORT_TERM, 10)
    assert band_strategy(subjects[2].key) == Strategy.MEDIUM_TERM


def test_subjects_of_a_stock_without_signals() -> None:
    scores = dict.fromkeys(SignalGroup, 0.0)
    subjects = stock_subjects(scores, dict.fromkeys(Strategy, 0.0), [], 10)
    keys = ["none", "short_term:0", "medium_term:0", "long_term:0"]
    assert [subject.key for subject in subjects] == keys


def test_validation_sentences() -> None:
    texts = []
    for verdict in Verdict:
        validation = Validation(BandMeasure.MEAN_RETURN, None, verdict)
        check = RatingCheck(
            Strategy.LONG_TERM, 20, Regime.MARKET_LOW, CheckOutcome.UNKNOWN, [validation]
        )
        texts.append(validation_text(validation, check, DEFINITION))
    days = "Over 20 sessions after days with market conditions below 50, "
    assert texts == [
        f"{days}higher bands of the Long-term rating did better by mean return.",
        f"{days}higher bands of the Long-term rating did worse by mean return.",
        f"{days}the bands of the Long-term rating had no clear relation to the mean return.",
        f"{days}there are not enough bands of the Long-term rating to tell by mean return.",
    ]


def test_other_names() -> None:
    assert subject_name(Subject(SubjectKind.SIGNAL, "B1"), DEFINITION) == "Breakout"
    assert subject_name(warning_subjects()[3], DEFINITION) == "Breakdown"
    assert "Baseline" in subject_name(BASELINE, DEFINITION)
    assert "SPY" in subject_name(BENCHMARK, DEFINITION)
    assert [regime_name(regime, DEFINITION) for regime in Regime] == [
        "All days",
        "Days with market conditions at or above 50",
        "Days with market conditions below 50",
    ]
    assert [todays_regime_name(regime, DEFINITION) for regime in Regime] == [
        "All days",
        "Markets like today's (at or above 50)",
        "Markets like today's (below 50)",
    ]
    other_index = replace(DEFINITION, benchmark="QQQ")
    assert [measure_name(measure, other_index) for measure in BandMeasure] == [
        "mean return",
        "return over QQQ in the same days",
    ]
    assert too_few_cases_text(DEFINITION) == "fewer than 30 cases"


@pytest.mark.parametrize(
    ("own", "usual", "sentence"),
    [
        (0.0044, 0.0104, "rose 0.44% {after}, against 1.04% for all stocks."),
        (0.0161, 0.0104, "rose 1.61% {after}, against 1.04% for all stocks."),
        (-0.003, 0.0104, "fell 0.30% {after}, while all stocks rose 1.04%."),
        (-0.003, -0.0125, "fell 0.30% {after}, against 1.25% for all stocks."),
        (0.003, -0.0125, "rose 0.30% {after}, while all stocks fell 1.25%."),
        (0.00004, 0.0104, "did not move {after}, while all stocks rose 1.04%."),
        # Halves round away from zero, as everywhere.
        (0.00125, 0.0104, "rose 0.13% {after}, against 1.04% for all stocks."),
    ],
)
def test_what_followed_a_sign(own: float, usual: float, sentence: str) -> None:
    sign = warning_subjects()[0]
    result = backtest_of({sign: (30, own), BASELINE: (5000, usual)})
    expected = sentence.format(after="on average in the 20 sessions after this sign")
    assert sign_past_text(result, sign, 20) == f"In the past, stocks {expected}"


def test_what_followed_a_sign_with_few_cases_or_none() -> None:
    sign, other = warning_subjects()[:2]
    result = backtest_of({sign: (29, 0.77), BASELINE: (5000, 0.01)})
    assert sign_past_text(result, sign, 20) == (
        "In the past there were fewer than 30 cases of this sign, too few to say what followed it."
    )
    # A backtest from before the sign existed, and a horizon that it does not have.
    assert sign_past_text(result, other, 20) is None
    assert sign_past_text(result, sign, 10) is None


def test_what_followed_a_sign_in_one_line() -> None:
    sign, other = warning_subjects()[:2]
    result = backtest_of({sign: (390196, 0.0218), BASELINE: (500000, 0.0104)}, -0.08205)
    assert sign_past_line(result, sign, 20) == (
        "In the past, on average over the 20 sessions after this sign: +2.18% (all stocks +1.04%), "
        "largest drop 8.21% (all stocks 8.21%), 390,196 cases."
    )
    fell = backtest_of({sign: (30, -0.00001), BASELINE: (5000, -0.0125)}, 0.0)
    line = sign_past_line(fell, sign, 20)
    assert line is not None
    assert "sign: +0.00% (all stocks -1.25%), largest drop 0.00%" in line
    few = backtest_of({sign: (29, 0.77), BASELINE: (5000, 0.01)})
    assert sign_past_line(few, sign, 20) == sign_past_text(few, sign, 20)
    assert sign_past_line(result, other, 20) is None


def backtest_of(
    figures: dict[Subject, tuple[int, float]], drop: float | None = None
) -> BacktestResult:
    """A backtest over 20 sessions with the cases, the mean return and one mean drop for all."""
    return BacktestResult(
        as_of=date(2024, 6, 14),
        created_at=datetime(2024, 6, 15, tzinfo=UTC),
        preset="small",
        definition=DEFINITION,
        statistics=[
            Statistic(
                subject,
                20,
                Regime.ALL,
                Summary(cases, 9, mean, None, None, drop, None, None, None),
                cases >= DEFINITION.min_cases,
            )
            for subject, (cases, mean) in figures.items()
        ],
    )
