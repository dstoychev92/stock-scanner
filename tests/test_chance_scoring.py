"""The logged chances of gain against what happened afterwards."""

from dataclasses import replace
from datetime import date, timedelta

import pytest

from stock_scanner.chance.score import HorizonChance
from stock_scanner.chance.texts import scoring_notes, without_outcome_text
from stock_scanner.config import Settings
from stock_scanner.history.entry import LogEntry, LoggedChance
from stock_scanner.history.outcomes import Outcome, OutcomeState
from stock_scanner.market_calendar import MarketCalendar
from stock_scanner.track_record.chances import ChanceScoring, chance_scoring, counted_chances
from tests.history_helpers import DAY, LOGGED, log_entry

FITS = {1: DAY, 2: DAY + timedelta(days=10)}


def entry(ticker: str, chance: float, base: float = 55.0, model: int = 1) -> LogEntry:
    horizons = tuple(HorizonChance(h, chance, base, chance - base, False) for h in (5, 20, 60, 252))
    return replace(log_entry(ticker=ticker), chance=LoggedChance(model, None, horizons))


def outcome(ticker: str, change: float | None, horizon: int = 5) -> Outcome:
    state = OutcomeState.UNAVAILABLE if change is None else OutcomeState.KNOWN
    return Outcome(ticker, DAY, horizon, date(2024, 6, 24), state, None, None, change, None, LOGGED)


def score(settings: Settings, entries: list[LogEntry], outcomes: list[Outcome]) -> ChanceScoring:
    return chance_scoring(entries, outcomes, FITS, settings, MarketCalendar(settings.market))


def test_figures_by_hand(settings: Settings) -> None:
    entries = [entry("A", 60.0), entry("B", 57.0), entry("C", 50.0), entry("D", 48.0)]
    entries += [entry("E", 55.0), entry("F", 70.0), entry("G", 70.0)]
    changes = {"A": 2.0, "B": -1.0, "C": 0.0, "D": 3.0, "E": 1.0, "F": None}
    result = score(settings, entries, [outcome(t, change) for t, change in changes.items()])
    assert [part.horizon for part in result.horizons] == [5, 20, 60]
    five = result.horizons[0]
    # F will never be known and G is still waited for. A return of zero is no gain.
    counts = five.counts
    assert (counts.logged, counts.scored, counts.waiting, counts.unavailable) == (7, 5, 1, 1)
    assert five.chances.cases == five.normal.cases == 5
    assert five.chances.true_share == pytest.approx(3 / 5)
    brier = (0.4**2 + 0.57**2 + 0.5**2 + 0.52**2 + 0.45**2) / 5
    assert five.chances.brier_score == pytest.approx(brier)
    assert five.normal.brier_score == pytest.approx((3 * 0.45**2 + 2 * 0.55**2) / 5)
    bands = [(band.lower, band.upper, band.cases, band.true_share) for band in five.chances.bands]
    assert bands == [(45, 50, 1, 1.0), (50, 55, 1, 0.0), (55, 60, 2, 0.5), (60, 65, 1, 1.0)]
    # The median is 55, so E is in neither half.
    assert (five.upper.cases, five.upper.gain_share) == (2, 0.5)
    assert (five.lower.cases, five.lower.gain_share) == (2, 0.5)
    assert not five.chances.enough_cases
    assert not five.upper.enough_cases
    assert result.horizons[1].counts.scored == 0


def test_enough_cases(settings: Settings) -> None:
    fewest = settings.track_record.min_cases
    for count in (fewest - 1, fewest):
        tickers = [f"T{number}" for number in range(count)]
        entries = [entry(ticker, 50.0 + number) for number, ticker in enumerate(tickers)]
        five = score(settings, entries, [outcome(t, 1.0) for t in tickers]).horizons[0]
        assert five.chances.enough_cases == (count == fewest)
        assert not five.upper.enough_cases


def test_only_the_first_entry_of_a_day_counts() -> None:
    first, second = entry("A", 60.0), entry("A", 50.0)
    without = log_entry(ticker="A")
    other_day = replace(second, scan_date=DAY + timedelta(days=3))
    assert counted_chances([without, first, second, other_day], FITS) == [first, other_day]


def test_a_model_that_knew_later_prices_never_counts() -> None:
    late = entry("A", 60.0, model=2)
    on_time = entry("A", 50.0)
    assert counted_chances([late, on_time], FITS) == [on_time]
    assert counted_chances([late], FITS) == []


def test_nothing_logged(settings: Settings) -> None:
    result = score(settings, [], [])
    assert (result.counts.logged, result.counts.next_due) == (0, None)
    assert all(part.chances.brier_score is None for part in result.horizons)
    assert all(part.upper.gain_share is None for part in result.horizons)


def test_a_year_is_not_scored(settings: Settings) -> None:
    result = score(settings, [entry("A", 60.0)], [])
    assert result.without_outcome == (252,)
    assert "no outcome after 252 sessions" in without_outcome_text(result)
    assert scoring_notes(result)[0] == without_outcome_text(result)
    assert result.counts.logged == 3
    assert result.counts.next_due == date(2024, 6, 24)
