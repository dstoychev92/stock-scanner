"""How a part did, and when a changed weight is proposed."""

from collections import defaultdict
from collections.abc import Sequence
from contextlib import closing
from dataclasses import replace
from datetime import date, datetime, timedelta
from math import inf, sqrt
from statistics import fmean, stdev

import pytest

from stock_scanner.config import Settings
from stock_scanner.history.entry import LogEntry
from stock_scanner.history.outcomes import Outcome
from stock_scanner.learning.parts import (
    DateDifferences,
    LiveFigures,
    PartHistory,
    SideFigures,
    YearFigures,
    backtest_parts,
    first_live_day,
    live_entries,
    live_part_figures,
    outcomes_known_on,
    part_horizon,
)
from stock_scanner.learning.proposals import StoredProposal
from stock_scanner.learning.review import (
    QUALITY_PART,
    PartReview,
    ReviewDraft,
    is_due,
    make_review,
)
from stock_scanner.learning.texts import part_name, part_text, verdict_text
from stock_scanner.learning.weights import (
    PartVerdict,
    WeightJudgement,
    WeightsVersion,
    judge_part,
    next_version,
    version_without,
    with_weights,
)
from stock_scanner.market_calendar import MarketCalendar
from stock_scanner.prices.adjust import adjusted_bars
from stock_scanner.storage.learning_store import LearningStore
from stock_scanner.strategies import Strategy
from tests.chance_helpers import random_market
from tests.helpers import tune
from tests.history_helpers import log_entry, outcome
from tests.learning_helpers import (
    NOW,
    backtest_of,
    figures,
    later,
    live_figures_of,
    past,
    propose,
    weight_proposal,
)

ON, OFF, VOLUME = ("M1",), ("T1",), ("V1",)
DAYS = [date(2024, 6, 3) + timedelta(days=number) for number in range(10)]


def test_the_live_figures_of_a_part_by_hand(settings: Settings) -> None:
    entries = [
        log_entry("AAA", signals=ON),
        log_entry("BBB", signals=ON),
        log_entry("CCC", signals=OFF),
        log_entry("DDD", signals=OFF),
        log_entry("EEE", signals=ON),  # Its outcome is not known.
    ]
    outcomes = [
        outcome("AAA", horizon=5, change=3.0),
        outcome("BBB", horizon=5, change=-1.0),
        outcome("CCC", horizon=5, change=0.5),
        outcome("DDD", horizon=5, change=0.0),  # Zero is no gain.
        outcome("EEE", horizon=5, change=None),
        outcome("AAA", horizon=20, change=50.0),  # Another horizon.
    ]
    parts = live_part_figures(entries, outcomes, Strategy.SHORT_TERM, settings)
    assert set(parts) == {"entry_trigger", "uptrend", "volume"}
    assert parts["entry_trigger"] == LiveFigures(
        SideFigures(2, 1.0, 0.5), SideFigures(2, 0.25, 0.5), DateDifferences(1, 0.75, None)
    )
    assert parts["volume"].by_date == DateDifferences(0, None, None)
    assert parts["entry_trigger"].difference == 0.75
    assert parts["uptrend"].difference == -0.75
    assert parts["volume"].on == SideFigures(0, None, None)
    assert (parts["volume"].difference, parts["volume"].sign) == (None, 0)


def test_the_live_difference_is_measured_over_the_scan_dates(settings: Settings) -> None:
    returns = {  # Per date: where it was on, and where it was off.
        date(2024, 6, 3): ((3.0, 1.0), (1.0,)),
        date(2024, 6, 4): ((-1.0,), (0.0, 2.0, 1.0)),
        date(2024, 6, 5): ((4.0,), (1.0,)),
        date(2024, 6, 6): ((50.0, 60.0), ()),  # Only on one side, so it has no difference.
    }
    entries, outcomes = [], []
    for day, sides in returns.items():
        for signals, changes in zip((ON, OFF), sides, strict=True):
            for number, change in enumerate(changes):
                ticker = f"{signals[0]}{number}"
                entries.append(log_entry(ticker, day, signals=signals))
                outcomes.append(outcome(ticker, day, 5, change))
    live = live_part_figures(entries, outcomes, Strategy.SHORT_TERM, settings)["entry_trigger"]
    # The differences are 1, -2 and 3: mean 2/3, squares of the deviations 1/9 + 64/9 + 49/9.
    assert live.by_date.dates == 3
    assert live.by_date.mean == pytest.approx(2 / 3)
    assert live.by_date.deviation == pytest.approx(sqrt(114 / 9 / 2))
    assert live.by_date.standard_error == pytest.approx(sqrt(114 / 9 / 2 / 3))
    assert live.by_date.clearness == pytest.approx(2 / 3 / sqrt(114 / 9 / 2 / 3))
    # All cases together are for display.
    assert (live.on.cases, live.off.cases, live.on.mean_return_percent) == (6, 5, 19.5)


def test_every_strategy_is_judged_at_its_first_check_horizon(settings: Settings) -> None:
    assert [part_horizon(strategy, settings) for strategy in Strategy] == [5, 20, 60]
    entries = [log_entry("AAA", signals=("T1",))]
    outcomes = [outcome("AAA", horizon=horizon, change=float(horizon)) for horizon in (5, 20, 60)]
    for strategy, part, change in (
        (Strategy.SHORT_TERM, "uptrend", 5.0),
        # One of two signals is half of the score, which is on.
        (Strategy.MEDIUM_TERM, "uptrend", 20.0),
        (Strategy.LONG_TERM, "long_trend", 60.0),
    ):
        own = live_part_figures(entries, outcomes, strategy, settings)[part]
        assert own.on == SideFigures(1, change, 1.0)


def test_one_case_per_stock_and_scan_date() -> None:
    first = log_entry("AAA", signals=ON)
    again = log_entry("AAA", signals=OFF)
    other_day = log_entry("AAA", date(2024, 6, 17))
    held = log_entry("BBB", held=True, held_only=True)
    unrated = log_entry("CCC", ratings={})
    assert live_entries([first, again, other_day, held, unrated]) == [first, other_day]


def test_no_outcome_later_than_the_review(settings: Settings) -> None:
    early, late = outcome("AAA", target=NOW.date()), outcome("BBB", target=later(1).date())
    assert outcomes_known_on(NOW.date(), [early, late]) == [early]
    entries = [log_entry("AAA"), log_entry("BBB")]
    draft = make_review(
        entries, [early, late], backtest_of(settings), [], [], 0, [], settings,
        MarketCalendar(settings.market), NOW,
    )  # fmt: skip
    [uptrend] = [
        part
        for part in draft.review.parts
        if (part.strategy, part.part) == (Strategy.MEDIUM_TERM, "uptrend")
    ]
    assert uptrend.live.on.cases == 1


def test_the_backtest_figures_of_a_part_by_hand(settings: Settings) -> None:
    analysis = random_market(settings)
    history = backtest_parts(analysis, settings).parts[Strategy.SHORT_TERM]["entry_trigger"]
    returns: dict[tuple[int, bool], list[float]] = defaultdict(list)
    signals = analysis.signals
    for ticker, raw in analysis.bars.items():
        bars = adjusted_bars(raw)
        opens, closes = bars["open"].to_numpy(), bars["close"].to_numpy()
        for row, day in enumerate(bars.index[:-5]):
            if signals.eligible.at[day, ticker]:
                on = any(signals.active[name].at[day, ticker] for name in ("P2", "M1", "M2", "M3"))
                returns[day.year, on].append(100 * (closes[row + 5] / opens[row + 1] - 1))
    assert {year.year for year in history.years} == {year for year, _ in returns}
    for year in history.years:
        for on, side in ((True, year.figures.on), (False, year.figures.off)):
            own = returns[year.year, on]
            assert side.cases == len(own) > 0
            assert side.mean_return_percent == pytest.approx(fmean(own))
            assert side.gain_share == pytest.approx(fmean(change > 0 for change in own))
    every = [change for (_, on), own in returns.items() if on for change in own]
    assert history.overall.on.cases == len(every)
    assert history.overall.on.mean_return_percent == pytest.approx(fmean(every))


def judged(
    settings: Settings, live: LiveFigures, history: PartHistory | None = None, weight: float = 2.0
) -> WeightJudgement:
    return judge_part(weight, live, history or past(0.2), settings.learning)


@pytest.mark.parametrize(
    ("on", "off", "verdict"),
    [
        (20, 20, PartVerdict.PROPOSED),
        (19, 20, PartVerdict.TOO_FEW_CASES),
        (20, 19, PartVerdict.TOO_FEW_CASES),
        (400, 0, PartVerdict.TOO_FEW_CASES),
    ],
)
def test_twenty_cases_on_either_side(
    settings: Settings, on: int, off: int, verdict: PartVerdict
) -> None:
    judgement = judged(settings, live_figures_of(on, off, 0.5))
    assert judgement.verdict is verdict
    assert judgement.new_weight == (2.25 if verdict is PartVerdict.PROPOSED else None)


def test_the_limit_of_twenty_cannot_be_set_lower(settings: Settings) -> None:
    with pytest.raises(ValueError, match="greater than or equal to 20"):
        type(settings.learning).model_validate({**settings.learning.model_dump(), "min_cases": 19})


@pytest.mark.parametrize(
    ("live", "backtest", "verdict", "weight"),
    [
        (0.5, 0.2, PartVerdict.PROPOSED, 2.25),
        (-0.5, -0.2, PartVerdict.PROPOSED, 1.75),
        (0.5, -0.2, PartVerdict.DISAGREE, None),
        (-0.5, 0.2, PartVerdict.DISAGREE, None),
        (0.0, 0.2, PartVerdict.NO_DIFFERENCE, None),
        (0.5, 0.0, PartVerdict.NO_DIFFERENCE, None),
    ],
)
def test_both_must_have_the_same_sign(
    settings: Settings, live: float, backtest: float, verdict: PartVerdict, weight: float | None
) -> None:
    history = past(backtest, (backtest,) * 6)
    judgement = judged(settings, live_figures_of(20, 20, live), history)
    assert (judgement.verdict, judgement.new_weight) == (verdict, weight)


@pytest.mark.parametrize(
    ("years", "verdict"),
    [
        ((0.1,) * 5, PartVerdict.PROPOSED),
        ((0.1,) * 4, PartVerdict.TOO_FEW_YEARS),
        ((0.1,) * 66 + (-0.1,) * 34, PartVerdict.PROPOSED),
        ((0.1,) * 65 + (-0.1,) * 35, PartVerdict.YEARS_DISAGREE),
        ((0.1,) * 4 + (0.0,) * 3, PartVerdict.YEARS_DISAGREE),  # Zero is not the same sign.
    ],
)
def test_the_years_of_the_backtest(
    settings: Settings, years: tuple[float, ...], verdict: PartVerdict
) -> None:
    assert judged(settings, live_figures_of(20, 20, 0.5), past(0.2, years)).verdict is verdict


def test_a_year_with_cases_on_one_side_does_not_count(settings: Settings) -> None:
    history = past(0.2, (0.1,) * 5)
    one_sided = YearFigures(2026, figures(50, 0, 0.1))
    judgement = judged(
        settings, live_figures_of(20, 20, 0.5), replace(history, years=(*history.years, one_sided))
    )
    assert (judgement.good_years, judgement.years) == (5, 5)


@pytest.mark.parametrize(
    ("weight", "sign", "expected"),
    [
        (2.75, 1, 3.0),
        (2.9, 1, 3.0),
        (3.0, 1, None),
        (3.5, 1, None),
        (0.75, -1, 0.5),
        (0.6, -1, 0.5),
        (0.5, -1, None),
        (0.0, -1, None),
    ],
)
def test_the_limits_of_a_weight(
    settings: Settings, weight: float, sign: int, expected: float | None
) -> None:
    judgement = judged(
        settings, live_figures_of(20, 20, 0.5 * sign), past(0.2 * sign, (0.2 * sign,) * 6), weight
    )
    assert judgement.new_weight == expected
    assert judgement.verdict is (PartVerdict.AT_LIMIT if expected is None else PartVerdict.PROPOSED)


# How clear the live difference is


@pytest.mark.parametrize(
    ("difference", "deviation", "verdict"),
    [
        (0.3, 1.6, PartVerdict.NOT_CLEAR),  # The uncertainty is 0.51.
        (-0.3, 1.6, PartVerdict.NOT_CLEAR),  # Before the backtest, which has the other sign.
        (1.0, 1.6, PartVerdict.NOT_CLEAR),
        (1.1, 1.6, PartVerdict.PROPOSED),
        (1.0, 0.5 / sqrt(0.1), PartVerdict.PROPOSED),  # Exactly twice its uncertainty.
        (0.01, 0.0, PartVerdict.PROPOSED),  # No uncertainty at all.
        (0.0, 0.0, PartVerdict.NO_DIFFERENCE),
        (0.5, None, PartVerdict.NOT_CLEAR),  # Not known.
    ],
)
def test_the_live_difference_must_be_clear(
    settings: Settings, difference: float, deviation: float | None, verdict: PartVerdict
) -> None:
    judgement = judged(settings, live_figures_of(20, 20, difference, deviation))
    assert judgement.verdict is verdict
    assert judgement.new_weight == (2.25 if verdict is PartVerdict.PROPOSED else None)


def test_the_clearness_of_a_difference(settings: Settings) -> None:
    assert DateDifferences(16, 0.5, 2.0).standard_error == pytest.approx(0.5)
    assert DateDifferences(16, -1.0, 2.0).clearness == pytest.approx(2.0)
    assert DateDifferences(16, 0.5, 0.0).clearness == inf
    assert DateDifferences(16, 0.0, 0.0).clearness == 0
    unknown = DateDifferences(1, 0.5, None)
    assert (unknown.standard_error, unknown.clearness) == (None, None)
    assert unknown.is_clear(settings.learning) is None
    # With few dates nothing is said, however large the difference is.
    assert DateDifferences(9, 0.5, 0.0).is_clear(settings.learning) is None
    assert DateDifferences(10, 0.5, 0.0).is_clear(settings.learning) is True
    assert DateDifferences(10, 0.5, 5.0).is_clear(settings.learning) is False


def test_the_limits_for_a_clear_difference(settings: Settings) -> None:
    assert (settings.learning.min_dates, settings.learning.min_clear) == (10, 2.0)
    for name, value, message in (
        ("min_clear", 0, "greater than 0"),
        ("min_dates", 1, "greater than or equal to 2"),
    ):
        with pytest.raises(ValueError, match=message):
            type(settings.learning).model_validate({**settings.learning.model_dump(), name: value})


@pytest.mark.parametrize(
    ("cases_a_side", "dates", "verdict"),
    [
        (20, 10, PartVerdict.PROPOSED),
        (400, 9, PartVerdict.TOO_FEW_DATES),
        (19, 9, PartVerdict.TOO_FEW_CASES),
    ],
)
def test_ten_scan_dates(
    settings: Settings, cases_a_side: int, dates: int, verdict: PartVerdict
) -> None:
    live = live_figures_of(cases_a_side, cases_a_side, 0.5, dates=dates)
    assert judged(settings, live).verdict is verdict


def test_figures_without_the_scan_dates_are_not_enough(settings: Settings) -> None:
    pooled = figures(400, 400, 5.0)
    assert judged(settings, LiveFigures(pooled.on, pooled.off)).verdict is PartVerdict.TOO_FEW_DATES


# A whole review


def cases(on: int, off: int, change: float = 1.0) -> tuple[list[LogEntry], list[Outcome]]:
    """Short-term cases over ten dates; where the entry trigger is on is better by `change`."""
    entries = [log_entry(f"ON{n}", DAYS[n % 10], signals=ON) for n in range(on)]
    entries += [log_entry(f"OFF{n}", DAYS[n % 10], signals=OFF) for n in range(off)]
    outcomes = [
        outcome(entry.ticker, entry.scan_date, 5, change if entry.signals == ON else 0.0)
        for entry in entries
    ]
    return entries, outcomes


def entry_trigger(
    settings: Settings,
    versions: Sequence[WeightsVersion] = (),
    waiting: Sequence[StoredProposal] = (),
    moment: datetime = NOW,
    on: int = 20,
    off: int = 20,
) -> tuple[ReviewDraft, PartReview]:
    """Review such cases; return the review and what it says about the entry trigger."""
    draft = make_review(
        *cases(on, off), backtest_of(settings), versions, [], 0, waiting, settings,
        MarketCalendar(settings.market), moment,
    )  # fmt: skip
    [part] = [
        part
        for part in draft.review.parts
        if (part.strategy, part.part) == (Strategy.SHORT_TERM, "entry_trigger")
    ]
    return draft, part


def test_a_review_proposes_one_step_per_part(settings: Settings) -> None:
    draft, part = entry_trigger(settings)
    assert part.verdict is PartVerdict.PROPOSED
    # The uptrend is on exactly where the trigger is off, so live and backtest disagree there.
    assert [(own.part, own.old_weight, own.new_weight) for own in draft.proposals] == [
        ("entry_trigger", 2.0, 2.25)
    ]
    draft, part = entry_trigger(settings, off=19)
    assert (draft.proposals, part.verdict) == ((), PartVerdict.TOO_FEW_CASES)
    assert part_text(part, settings.learning).endswith(
        "No proposal: only 19 live cases where it was off; 20 are needed."
    )


def test_an_earlier_proposal_waits_or_is_outdated(small: Settings) -> None:
    [number] = propose(small, weight_proposal())
    with closing(LearningStore(small.storage.app_db)) as store:
        waiting = store.open_proposals()
    draft, part = entry_trigger(small, waiting=waiting)
    assert (draft.proposals, draft.outdated) == ((), ())
    assert (part.verdict, part.new_weight) == (PartVerdict.WAITING, 2.25)
    assert "still waits for you" in verdict_text(part, small.learning)
    # The live cases no longer support it.
    draft, part = entry_trigger(small, waiting=waiting, off=3)
    assert draft.outdated == (number,)


def two_passing(gap: float) -> tuple[list[LogEntry], list[Outcome]]:
    """Cases where the trigger is clearly better on, and the volume part `gap` points more so."""
    entries, outcomes = [], []
    for number in range(80):
        trigger, volume, day = number % 2 == 0, number % 4 < 2, number // 8
        signals = (*(ON if trigger else ()), *(VOLUME if volume else ()))
        entries.append(log_entry(f"S{number}", DAYS[day], signals=signals))
        # Both differ from date to date by the same.
        extra = 0.1 * (day % 2)
        change = (1.0 + extra) * trigger + (1.0 + gap + extra) * volume
        outcomes.append(outcome(f"S{number}", DAYS[day], 5, change))
    return entries, outcomes


def short_term_parts(
    settings: Settings,
    gap: float,
    waiting: Sequence[StoredProposal] = (),
    versions: Sequence[WeightsVersion] = (),
    moment: datetime = NOW,
) -> tuple[ReviewDraft, dict[str, PartReview]]:
    """Review these cases; return the review and its short-term parts."""
    draft = make_review(
        *two_passing(gap), backtest_of(settings), versions, [], 0, waiting, settings,
        MarketCalendar(settings.market), moment,
    )  # fmt: skip
    own = [part for part in draft.review.parts if part.strategy is Strategy.SHORT_TERM]
    return draft, {part.part: part for part in own}


@pytest.mark.parametrize(
    ("gap", "first", "second"),
    [
        (0.5, "volume", "entry_trigger"),
        (-0.5, "entry_trigger", "volume"),
        (0.0, "entry_trigger", "volume"),  # Equally clear: the order of the settings.
    ],
)
def test_one_proposal_per_strategy(settings: Settings, gap: float, first: str, second: str) -> None:
    draft, parts = short_term_parts(settings, gap)
    assert [own.part for own in draft.proposals] == [first]
    assert parts[first].verdict is PartVerdict.PROPOSED
    other = parts[second]
    assert (other.verdict, other.other_part, other.new_weight) == (
        PartVerdict.OTHER_PART_FIRST,
        first,
        None,
    )
    assert f"the change of '{part_name(Strategy.SHORT_TERM, first)}' comes first" in verdict_text(
        other, settings.learning
    )


def test_a_waiting_proposal_blocks_the_others_of_its_strategy(small: Settings) -> None:
    propose(small, weight_proposal())
    with closing(LearningStore(small.storage.app_db)) as store:
        waiting = store.open_proposals()
    # The volume part is clearer, but the change of the trigger waits.
    draft, parts = short_term_parts(small, 0.5, waiting)
    assert (draft.proposals, draft.outdated) == ((), ())
    assert parts["entry_trigger"].verdict is PartVerdict.WAITING
    assert parts["volume"].verdict is PartVerdict.OTHER_PART_FIRST
    assert parts["volume"].other_part == "entry_trigger"


def test_strategies_do_not_block_each_other(settings: Settings) -> None:
    entries, short = two_passing(0.5)
    medium = [outcome(own.ticker, own.scan_date, 20, own.return_percent) for own in short]
    draft = make_review(
        entries, [*short, *medium], backtest_of(settings), [], [], 0, [], settings,
        MarketCalendar(settings.market), NOW,
    )  # fmt: skip
    made = [own.strategy for own in draft.proposals]
    assert made == [Strategy.SHORT_TERM, Strategy.MEDIUM_TERM]


def test_many_cases_of_few_moves_are_not_clear(settings: Settings) -> None:
    """Clear if all cases were independent, but the difference changes its sign every date."""
    entries, outcomes, sides = [], [], {True: [], False: []}
    for number, day in enumerate(DAYS):
        for stock in range(40):
            on = stock < 20
            change = (3.0 if number % 2 else -2.0) if on else 0.0
            entries.append(log_entry(f"S{stock}", day, signals=ON if on else OFF))
            outcomes.append(outcome(f"S{stock}", day, 5, change))
            sides[on].append(change)
    difference = fmean(sides[True]) - fmean(sides[False])
    assert difference / sqrt(sum(stdev(own) ** 2 / 200 for own in sides.values())) > 2
    draft = make_review(
        entries, outcomes, backtest_of(settings), [], [], 0, [], settings,
        MarketCalendar(settings.market), NOW,
    )  # fmt: skip
    trigger = draft.review.parts[0]
    assert (trigger.part, trigger.live.fewest_cases) == ("entry_trigger", 200)
    assert (trigger.verdict, draft.proposals) == (PartVerdict.NOT_CLEAR, ())


def test_the_pause_is_that_of_the_strategy(small: Settings) -> None:
    change = next_version(None, 1, weight_proposal(), NOW)
    undone = version_without(change, change, later(20), is_first=True)
    for versions, last in (([change], 0), ([undone, change], 20)):
        settings = with_weights(small, versions[0])
        for days, verdict in (
            (last + 29, PartVerdict.CHANGED_RECENTLY),
            (last + 30, PartVerdict.PROPOSED),
        ):
            draft, parts = short_term_parts(settings, 0.5, versions=versions, moment=later(days))
            assert parts["volume"].verdict is verdict
            assert len(draft.proposals) == (verdict is PartVerdict.PROPOSED)
    draft, parts = short_term_parts(small, 0.5, versions=[change], moment=later(1))
    assert parts["volume"].other_part == "entry_trigger"
    assert "the weight of 'Entry trigger' was changed less than 30 days ago" in verdict_text(
        parts["volume"], small.learning
    )


def test_nothing_waits_in_the_pause(small: Settings) -> None:
    change = next_version(None, 1, weight_proposal(), NOW)
    [number] = propose(small, weight_proposal(part="volume", old=1.0, new=1.25))
    with closing(LearningStore(small.storage.app_db)) as store:
        waiting = store.open_proposals()
    draft, _ = short_term_parts(small, 0.5, waiting, [change], later(1))
    assert (draft.proposals, draft.outdated) == ((), (number,))


def test_no_proposal_soon_after_a_change(small: Settings) -> None:
    version = next_version(None, 1, weight_proposal(), NOW)
    settings = with_weights(small, version)
    draft, part = entry_trigger(settings, [version], moment=later(29))
    assert (draft.proposals, part.verdict) == ((), PartVerdict.CHANGED_RECENTLY)
    draft, part = entry_trigger(settings, [version], moment=later(30))
    assert [(own.old_weight, own.new_weight) for own in draft.proposals] == [(2.25, 2.5)]


def test_company_quality_has_figures_but_never_a_proposal(settings: Settings) -> None:
    entries = [log_entry(f"H{n}", quality=50.0) for n in range(30)]
    entries += [log_entry(f"L{n}", quality=49.9) for n in range(30)]
    entries.append(log_entry("X", quality=None))
    outcomes = [
        outcome(entry.ticker, change=2.0 if entry.ticker[0] == "H" else 1.0) for entry in entries
    ]
    review = make_review(
        entries, outcomes, backtest_of(settings), [], [], 0, [], settings,
        MarketCalendar(settings.market), NOW,
    )  # fmt: skip
    quality = [part for part in review.review.parts if part.part == QUALITY_PART]
    assert [part.strategy for part in quality] == [Strategy.MEDIUM_TERM, Strategy.LONG_TERM]
    assert quality[0].live == LiveFigures(
        SideFigures(30, 2.0, 1.0), SideFigures(30, 1.0, 1.0), DateDifferences(1, 1.0, None)
    )
    assert quality[0].verdict is PartVerdict.LIVE_ONLY
    assert "Never a proposal" in part_text(quality[0], settings.learning)


def test_the_sentences_of_a_part(settings: Settings) -> None:
    live = LiveFigures(
        SideFigures(212, 0.8, 0.6), SideFigures(31, 0.3, 0.5), DateDifferences(16, 0.4, 0.8)
    )
    history = past(0.2, (0.2,) * 8 + (-0.1,) * 3)
    part = PartReview(
        Strategy.SHORT_TERM, "entry_trigger", 5, 2.0, live, history,
        PartVerdict.PROPOSED, 2.25, 8, 11,
    )  # fmt: skip
    assert part_text(part, settings.learning) == (
        "Entry trigger, short-term: where it was on, stocks rose 0.8% on average over 5 sessions "
        "(212 cases), where it was off, they rose 0.3% on average (31 cases). Over 16 "
        "scan dates the live difference was +0.4 points on average, with an uncertainty of 0.2 "
        "points. In the backtest the "
        "difference was +0.2 points and had this sign in 8 of 11 years. Proposed: raise its "
        "weight from 2 to 2.25."
    )
    part = replace(part, other_part="volume")
    for verdict in PartVerdict:
        assert verdict_text(replace(part, verdict=verdict), settings.learning).endswith(".")
        text = part_text(replace(part, verdict=verdict), settings.learning)
        assert text.count("uncertainty") == 1


@pytest.mark.parametrize(
    ("difference", "deviation", "numbers"),
    [
        # Over ten dates the uncertainty is the deviation times the root of 0.1.
        (-0.3, 0.5 / sqrt(0.1), ("-0.3", "0.5", "1.0")),
        (0.97, 0.5 / sqrt(0.1), ("+0.97", "0.50", "1.00")),
        (0.0199, 0.01 / sqrt(0.1), ("+0.020", "0.010", "0.020")),
    ],
)
def test_the_sentence_about_a_difference_that_is_not_clear(
    settings: Settings, difference: float, deviation: float, numbers: tuple[str, str, str]
) -> None:
    live = live_figures_of(20, 20, difference, deviation)
    part = PartReview(
        Strategy.SHORT_TERM, "volume", 5, 1.0, live, past(0.2),
        judged(settings, live).verdict,
    )  # fmt: skip
    assert verdict_text(part, settings.learning) == (
        "No proposal: over 10 scan dates the live difference was {} points on average, which is "
        "not clear: its uncertainty is {} points, and the difference would have to be at least "
        "{}.".format(*numbers)
    )


def test_when_a_review_is_due(settings: Settings) -> None:
    assert not is_due(None, False, settings, NOW)
    assert is_due(None, True, settings, NOW)
    assert not is_due(NOW, True, settings, later(29))
    assert is_due(NOW, True, settings, later(30))
    assert is_due(NOW, False, tune(settings, "learning", review_days=5), later(5))


def test_the_first_day_with_a_live_case() -> None:
    entries = [log_entry("AAA"), log_entry("BBB", date(2024, 6, 17))]
    known = outcome("BBB", date(2024, 6, 17))
    assert first_live_day(entries, []) is None
    assert first_live_day(entries, [outcome("CCC"), outcome("AAA", change=None)]) is None
    assert first_live_day(entries, [outcome("AAA", change=None), known]) == date(2024, 6, 17)
