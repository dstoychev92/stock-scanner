"""The figures of the track record, on small sets with the expected numbers written out."""

from collections.abc import Sequence
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta

import pytest

from stock_scanner.config import Settings, TrackRecordSettings
from stock_scanner.history.entry import LogEntry, LogSource
from stock_scanner.history.outcomes import Outcome
from stock_scanner.market_calendar import MarketCalendar
from stock_scanner.strategies import Strategy
from stock_scanner.track_record.cases import (
    ScoredForecast,
    base_rate_forecast,
    logged_late,
    model_forecast,
    scored,
)
from stock_scanner.track_record.figures import (
    AdjustedCase,
    adjustment_groups,
    forecast_figures,
    rating_correlations,
)
from stock_scanner.track_record.record import TrackRecord, track_record
from stock_scanner.track_record.texts import band_name, counts_text, late_text, model_name
from tests.helpers import tune
from tests.history_helpers import log_entry, outcome, rate, written

SETTINGS = TrackRecordSettings(min_cases=3, band_width=10, late_after_sessions=1)
NEXT_DAY = date(2024, 6, 17)


def record_of(
    entries: Sequence[LogEntry], outcomes: Sequence[Outcome], settings: Settings
) -> TrackRecord:
    return track_record(entries, outcomes, settings, MarketCalendar(settings.market))


def test_forecast_figures() -> None:
    figures = forecast_figures(
        [
            ScoredForecast(60, True),
            ScoredForecast(80, True),
            ScoredForecast(70, False),
            ScoredForecast(90, True),
        ],
        SETTINGS,
    )
    assert figures.cases == 4
    assert figures.true_share == pytest.approx(0.75)
    assert figures.mean_probability == pytest.approx(0.75)
    # (0.16 + 0.04 + 0.49 + 0.01) / 4
    assert figures.brier_score == pytest.approx(0.175)
    assert figures.enough_cases


def test_calibration_bands_and_their_edges() -> None:
    stated = [(50, True), (59.9, False), (60, True), (69, True), (89, False), (90, True)]
    stated += [(99, True), (100, False)]
    figures = forecast_figures([ScoredForecast(*entry) for entry in stated], SETTINGS)
    assert [
        (band.lower, band.upper, band.cases, band.true_share, band.enough_cases)
        for band in figures.bands
    ] == [
        (50, 60, 2, 0.5, False),
        (60, 70, 2, 1.0, False),
        (70, 80, 0, None, False),
        (80, 90, 1, 0.0, False),
        (90, 100, 3, pytest.approx(2 / 3), True),
    ]
    assert band_name(figures.bands[0]) == "50 to under 60%"
    assert band_name(figures.bands[-1]) == "90 to 100%"


def test_figures_without_a_case() -> None:
    figures = forecast_figures([], SETTINGS)
    assert (figures.cases, figures.enough_cases) == (0, False)
    assert figures.true_share is figures.mean_probability is figures.brier_score is None


@pytest.mark.parametrize(
    ("above", "direction", "probability"),
    [(61.8, "above", 61.8), (50.0, "above", 50.0), (49.9, "below", 50.1), (0.0, "below", 100.0)],
)
def test_the_base_rate_as_a_forecast(above: float, direction: str, probability: float) -> None:
    forecast = base_rate_forecast(rate(20, above))
    assert (forecast.direction, forecast.probability_percent) == (direction, probability)


@pytest.mark.parametrize(
    ("direction", "change", "came_true"),
    [
        ("above", 0.01, True),
        ("above", -0.01, False),
        ("below", -0.01, True),
        ("below", 0.01, False),
        ("above", 0.0, False),
        ("below", 0.0, False),
    ],
)
def test_whether_an_outlook_came_true(direction: str, change: float, came_true: bool) -> None:
    entry = log_entry(explanation=written(65, direction))
    assert scored(model_forecast(entry), change) == ScoredForecast(65, came_true)


def test_the_model_beside_the_base_rate(settings: Settings) -> None:
    settings = tune(settings, "track_record", min_cases=2)
    entries = [
        log_entry("AAA", explanation=written(80, "above", 20)),
        log_entry("BBB", explanation=written(60, "below", 20)),
        log_entry("CCC", explanation=written(70, "below", 5, model="claude-opus-5-6")),
        log_entry("DDD", explanation=written(70, "above", 20)),  # still waiting
        log_entry("EEE", explanation=written(70, "above", 60)),  # never known
    ]
    outcomes = [
        outcome("AAA", change=3.0),
        outcome("BBB", change=4.0),
        outcome("CCC", horizon=5, change=-1.0),
        outcome("CCC", horizon=20, change=8.0),
        outcome("EEE", horizon=60, change=None),
    ]
    record = record_of(entries, outcomes, settings)
    everything, five, twenty, sixty = record.all_models.comparisons
    assert [entry.horizon for entry in record.all_models.comparisons] == [None, 5, 20, 60]
    # Right, wrong, right.
    assert (everything.model.cases, everything.base_rate.cases) == (3, 3)
    assert everything.model.true_share == pytest.approx(2 / 3)
    assert everything.model.mean_probability == pytest.approx(0.7)
    assert everything.model.brier_score == pytest.approx((0.04 + 0.36 + 0.09) / 3)
    # The base rate says 55% above each time: right, right, wrong.
    assert everything.base_rate.true_share == pytest.approx(2 / 3)
    assert everything.base_rate.mean_probability == pytest.approx(0.55)
    assert everything.base_rate.brier_score == pytest.approx((0.2025 * 2 + 0.3025) / 3)
    assert (five.model.cases, five.model.true_share, five.model.enough_cases) == (1, 1.0, False)
    assert (twenty.model.cases, twenty.model.true_share) == (2, 0.5)
    assert twenty.model.enough_cases
    assert sixty.model.cases == 0

    names = [(model.provider, model.model) for model in record.models]
    assert names == [("anthropic", "claude-opus-5-6"), ("anthropic", "m")]
    assert [model.comparisons[0].model.cases for model in record.models] == [1, 2]
    assert model_name("claude-opus-5-6", settings) == "Claude Opus 5.6"
    assert model_name("m", settings) == "m"

    total, *_, last = record.outlook_counts
    assert (total.logged, total.scored, total.waiting, total.unavailable) == (5, 3, 1, 1)
    assert total.next_due == date(2024, 7, 16)
    assert (last.horizon, last.logged, last.unavailable, last.next_due) == (60, 1, 1, None)
    assert counts_text(total) == (
        "5 logged, 3 scored, 1 waiting, 1 without a price to score them; the next is decided on "
        "2024-07-16"
    )


def test_the_earliest_outlook_of_a_day_counts(settings: Settings) -> None:
    entries = [
        log_entry(explanation=written(90, "below", 20)),
        # Later ones of the same day by the same model, one of them for another horizon.
        log_entry(explanation=written(90, "above", 20)),
        log_entry(explanation=written(90, "above", 5)),
        # Another model and another day are cases of their own.
        log_entry(explanation=written(90, "above", 20, model="n")),
        log_entry(day=NEXT_DAY, explanation=written(90, "above", 20)),
    ]
    outcomes = [outcome(), outcome(horizon=5), outcome(day=NEXT_DAY)]
    record = record_of(entries, outcomes, settings)
    everything, five, *_ = record.all_models.comparisons
    assert (everything.model.cases, five.model.cases) == (3, 0)
    assert everything.model.true_share == pytest.approx(2 / 3)
    assert [model.comparisons[0].model.true_share for model in record.models] == [0.5, 1.0]
    # The base rate alone: once per stock, day and horizon.
    assert [entry.figures.cases for entry in record.base_rate_alone] == [3, 1, 2, 0]
    assert record.base_rate_counts[0].logged == 6


@pytest.mark.parametrize("check_first", [True, False])
def test_a_check_and_a_daily_run_of_the_same_day(settings: Settings, check_first: bool) -> None:
    """The one logged first counts, whichever it is, and only once."""
    daily = log_entry(explanation=written(90, "above", 20))
    check = log_entry(
        explanation=written(90, "below", 20), source=LogSource.CHECK_ON_DEMAND, top_group=False
    )
    entries = [check, daily] if check_first else [daily, check]
    figures = record_of(entries, [outcome()], settings).all_models.comparisons[0].model
    assert (figures.cases, figures.true_share) == (1, 0.0 if check_first else 1.0)


def test_a_check_counts_like_a_daily_outlook(settings: Settings) -> None:
    def check(ticker: str, provider: str, logged_at: datetime | None = None) -> LogEntry:
        entry = log_entry(
            ticker, explanation=written(90, provider=provider), source=LogSource.CHECK_ON_DEMAND
        )
        return entry if logged_at is None else replace(entry, logged_at=logged_at)

    after_the_next_close = datetime(2024, 6, 17, 21, 0, tzinfo=UTC)
    entries = [
        check("AAA", "anthropic"),
        check("BBB", "sample"),
        check("CCC", "anthropic", after_the_next_close),
    ]
    record = record_of(entries, [outcome(ticker) for ticker in ("AAA", "BBB", "CCC")], settings)
    assert record.all_models.comparisons[0].model.cases == 1
    assert record.outlook_counts[0].late == 1


def test_an_earlier_outlook_counts_although_only_a_later_one_is_known(settings: Settings) -> None:
    entries = [
        log_entry(explanation=written(horizon=60)),
        log_entry(explanation=written(horizon=5)),
    ]
    record = record_of(entries, [outcome(horizon=5)], settings)
    assert record.all_models.comparisons[0].model.cases == 0
    assert [entry.logged for entry in record.outlook_counts] == [1, 0, 0, 1]


def test_samples_count_only_for_the_base_rate_alone(settings: Settings) -> None:
    rates = (rate(5, 40.0), rate(20, 50.0))
    sample = written(provider="sample", model="sample", points=0, rates=rates)
    real = written(99, "below", rates=(rate(20, 10.0),))
    entries = [
        log_entry("AAA", explanation=sample),
        log_entry("AAA", explanation=real),
        log_entry("BBB", explanation=sample),
    ]
    outcomes = [
        outcome("AAA", horizon=5, change=-1.0),
        outcome("AAA", horizon=20, change=2.0),
        outcome("BBB", horizon=5, change=0.0),
    ]
    record = record_of(entries, outcomes, settings)
    assert record.all_models.comparisons[0].model.cases == 1
    assert [group.cases for group in record.adjustment.groups] == [0, 1, 0]
    everything, five, twenty, _ = (entry.figures for entry in record.base_rate_alone)
    # 60% below: right for AAA and, with a return of zero, wrong for BBB. 50% above: right.
    assert (five.cases, five.true_share, five.mean_probability) == (2, 0.5, pytest.approx(0.6))
    assert (twenty.cases, twenty.true_share, twenty.mean_probability) == (1, 1.0, 0.5)
    assert everything.brier_score == pytest.approx((0.16 + 0.36 + 0.25) / 3)
    assert not everything.enough_cases
    counts = record.base_rate_counts[0]
    assert (counts.logged, counts.scored, counts.waiting) == (4, 3, 1)


def test_an_outlook_without_a_base_rate(settings: Settings) -> None:
    record = record_of([log_entry(explanation=written(rates=()))], [outcome()], settings)
    comparison = record.all_models.comparisons[0]
    assert (comparison.model.cases, comparison.base_rate.cases) == (1, 0)
    assert record.base_rate_counts[0].logged == 0


def test_news_adjustment(settings: Settings) -> None:
    settings = tune(settings, "track_record", min_cases=2)
    # base, points, return: the news puts the ratings in the order of the returns.
    cases = {
        "AAA": (50.0, -10, -4.0),
        "BBB": (45.0, 0, 1.0),
        "CCC": (44.0, 0, 0.0),
        "DDD": (40.0, 15, 6.0),
        "EEE": (55.0, -10, 2.0),
    }
    entries = [
        # The horizon of the outlook does not matter here.
        log_entry(ticker, explanation=written(points=points, horizon=5), base=base)
        for ticker, (base, points, _) in cases.items()
    ]
    outcomes = [outcome(ticker, change=change) for ticker, (*_, change) in cases.items()]
    record = record_of(entries, outcomes, settings).adjustment
    assert record.horizon == 20
    below, zero, above = record.groups
    assert (below.sign, below.cases, below.mean_return_percent, below.gain_share) == (
        -1,
        2,
        -1.0,
        0.5,
    )
    assert (zero.cases, zero.mean_return_percent, zero.gain_share) == (2, 0.5, 0.5)
    assert (above.cases, above.mean_return_percent, above.gain_share) == (1, 6.0, 1.0)
    assert (below.enough_cases, above.enough_cases) == (True, False)
    # Ranks of the returns: 1, 3, 2, 5, 4. Of the base ratings: 4, 3, 2, 1, 5, so the squared
    # differences add up to 9 + 0 + 0 + 16 + 1 = 26, and 1 - 6 * 26 / (5 * 24) = -0.3.
    # Of the final ratings 40, 45, 44, 55, 45: 1, 3.5, 2, 5, 3.5.
    for entry in record.correlations:
        assert (entry.cases, entry.enough_cases) == (5, True)
        assert entry.base == pytest.approx(-0.3)
        assert entry.final == pytest.approx(9.5 / (10 * 9.5) ** 0.5)
    assert [entry.rating for entry in record.correlations] == list(Strategy)


def test_correlations_need_three_cases() -> None:
    cases = [AdjustedCase(5, change, {"v": (40.0, 45.0)}) for change in (1.0, 2.0)]
    [entry] = rating_correlations(cases, ["v"], SETTINGS)
    assert (entry.cases, entry.base, entry.final, entry.enough_cases) == (2, None, None, False)
    assert [group.cases for group in adjustment_groups(cases, SETTINGS)] == [0, 0, 2]


def test_nothing_logged(settings: Settings) -> None:
    record = record_of([], [], settings)
    assert record.models == ()
    assert record.outlook_counts[0].logged == 0
    assert record.min_cases == 30


@pytest.mark.parametrize(
    ("scan_date", "close"),
    [
        # 16:00 in New York, in summer and in winter.
        pytest.param(date(2024, 6, 12), datetime(2024, 6, 13, 20, tzinfo=UTC), id="next day"),
        pytest.param(date(2024, 6, 14), datetime(2024, 6, 17, 20, tzinfo=UTC), id="weekend"),
        pytest.param(date(2024, 7, 3), datetime(2024, 7, 5, 20, tzinfo=UTC), id="holiday"),
        pytest.param(date(2024, 12, 31), datetime(2025, 1, 2, 21, tzinfo=UTC), id="new year"),
        # The day after Thanksgiving closes at 13:00.
        pytest.param(date(2024, 11, 27), datetime(2024, 11, 29, 18, tzinfo=UTC), id="half day"),
    ],
)
def test_an_entry_is_late_from_the_close_of_the_next_session(
    settings: Settings, scan_date: date, close: datetime
) -> None:
    calendar = MarketCalendar(settings.market)
    just_before = close - timedelta(microseconds=1)
    for moment, late in ((just_before, False), (close, True), (close + timedelta(days=9), True)):
        entry = log_entry(day=scan_date, explanation=written(), logged_at=moment)
        assert logged_late(entry, settings.track_record, calendar) == late
        record = record_of([entry], [outcome(day=scan_date)], settings)
        counts = record.outlook_counts[0]
        assert (counts.logged, counts.late) == ((0, 1) if late else (1, 0))
        assert record.all_models.comparisons[0].model.cases == counts.logged
        assert sum(group.cases for group in record.adjustment.groups) == counts.logged
        # The base rate alone counts in any case.
        assert record.base_rate_alone[0].figures.cases == 1


def test_the_lateness_limit_is_a_setting(settings: Settings) -> None:
    calendar = MarketCalendar(settings.market)
    entry = log_entry(explanation=written(), logged_at=datetime(2024, 6, 18, 19, tzinfo=UTC))
    assert logged_late(entry, settings.track_record, calendar)
    relaxed = tune(settings, "track_record", late_after_sessions=2)
    assert not logged_late(entry, relaxed.track_record, calendar)
    assert "the close of session 2 after its scan date" in late_text(relaxed)


LATE = datetime(2024, 6, 20, 12, tzinfo=UTC)


@pytest.mark.parametrize("late_first", [True, False])
def test_a_late_entry_beside_one_in_time(settings: Settings, late_first: bool) -> None:
    late = log_entry(explanation=written(90, "above"), logged_at=LATE)
    in_time = log_entry(explanation=written(60, "below"))
    entries = [late, in_time] if late_first else [in_time, late]
    record = record_of(entries, [outcome(change=5.0)], settings)
    figures = record.all_models.comparisons[0].model
    assert (figures.cases, figures.true_share, figures.mean_probability) == (1, 0.0, 0.6)
    # The outlook counts, so nothing is missing because of the late repetition.
    assert (record.outlook_counts[0].logged, record.outlook_counts[0].late) == (1, 0)


def test_late_outlooks_are_counted_apart(settings: Settings) -> None:
    sample = written(provider="sample", model="sample")
    entries = [
        log_entry("AAA", explanation=written(horizon=5), logged_at=LATE),
        log_entry("AAA", explanation=written(horizon=20), logged_at=LATE),
        log_entry("AAA", explanation=written(horizon=20, model="n"), logged_at=LATE),
        log_entry("BBB", explanation=sample, logged_at=LATE),
        log_entry("CCC", explanation=written()),
    ]
    record = record_of(entries, [], settings)
    assert [entry.late for entry in record.outlook_counts] == [2, 1, 1, 0]
    assert [entry.logged for entry in record.outlook_counts] == [1, 0, 1, 0]
    assert [entry.late for entry in record.base_rate_counts] == [0] * 4
    assert record.base_rate_counts[0].logged == 9
    assert [(model.model, model.comparisons[0].model.cases) for model in record.models] == [
        ("m", 0)
    ]
    assert "0 waiting, 1 logged late and not counted" in counts_text(record.outlook_counts[1])
