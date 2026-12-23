"""When outcomes appear, and that their returns are right."""

from collections.abc import Iterator
from contextlib import closing
from dataclasses import dataclass
from datetime import date
from pathlib import Path

import pandas as pd
import pytest

from stock_scanner.backtest.outcomes import forward_outcomes
from stock_scanner.config import Settings
from stock_scanner.explain.schema import Direction
from stock_scanner.history.fill import FillReport, awaited_outcomes, fill_outcomes
from stock_scanner.history.outcomes import OutcomeState, UnavailableReason, direction_came_true
from stock_scanner.market_calendar import MarketCalendar
from stock_scanner.prices.adjust import adjusted_bars
from stock_scanner.prices.store import PriceStore
from stock_scanner.storage.history_store import HistoryStore
from tests.helpers import make_bars, tune
from tests.history_helpers import LOGGED, log_entry

# A Monday. Independence Day (Thursday) and a weekend lie within the next five sessions.
MONDAY = date(2024, 7, 1)
FIVE_LATER = date(2024, 7, 9)


@dataclass
class Bench:
    history: HistoryStore
    prices: PriceStore
    settings: Settings
    calendar: MarketCalendar

    def add_prices(self, ticker: str, closes: dict[str, float], **columns: dict) -> pd.DataFrame:
        bars = make_bars(closes, **columns)
        self.prices.replace_history(ticker, bars, date(2024, 1, 1))
        return bars

    def add_flat(self, ticker: str, start: date, end: date, skip: tuple[date, ...] = ()) -> None:
        days = self.calendar.sessions_between(start, end)
        self.add_prices(
            ticker, {str(day): 100.0 + i for i, day in enumerate(days) if day not in skip}
        )

    def fill(self) -> FillReport:
        awaited = awaited_outcomes(self.history, self.settings, self.calendar)
        return fill_outcomes(
            awaited, self.history, self.prices, self.settings, self.calendar, LOGGED
        )


@pytest.fixture
def bench(settings: Settings, tmp_path: Path) -> Iterator[Bench]:
    settings = tune(settings, "backtest", horizons=[5])
    with (
        closing(HistoryStore(tmp_path / "app.sqlite")) as history,
        closing(PriceStore(tmp_path / "prices.sqlite")) as prices,
    ):
        yield Bench(history, prices, settings, MarketCalendar(settings.market))


def test_an_outcome_appears_only_with_the_bar_of_its_session(bench: Bench) -> None:
    bench.history.add_entries([log_entry(day=MONDAY)])
    for last in ("2024-07-05", "2024-07-08"):
        bench.add_flat("SPY", MONDAY, date.fromisoformat(last))
        bench.add_flat("AAA", MONDAY, date.fromisoformat(last))
        assert bench.fill() == FillReport(0, 0)
        assert bench.history.outcomes() == []

    # The index has the session, the stock does not have it yet.
    bench.add_flat("SPY", MONDAY, FIVE_LATER)
    assert bench.fill() == FillReport(0, 0)
    assert bench.history.outcomes() == []

    bench.add_flat("AAA", MONDAY, FIVE_LATER)
    before = bench.history.entries("AAA")
    assert bench.fill() == FillReport(1, 0)
    [found] = bench.history.outcomes()
    assert (found.scan_date, found.target_date, found.horizon) == (MONDAY, FIVE_LATER, 5)
    assert (found.start_close, found.end_close) == (100.0, 105.0)
    assert found.return_percent == pytest.approx(5.0)
    assert found.state == OutcomeState.KNOWN
    assert bench.history.entries("AAA") == before

    # A second run, also with other prices, adds and changes nothing.
    bench.add_prices("AAA", {"2024-07-01": 1.0, "2024-07-09": 9.0})
    assert bench.fill() == FillReport(0, 0)
    assert bench.history.outcomes() == [found]


def test_several_entries_of_a_day_have_one_outcome(bench: Bench) -> None:
    bench.history.add_entries([log_entry(day=MONDAY), log_entry(day=MONDAY, base=70.0)])
    bench.add_flat("SPY", MONDAY, FIVE_LATER)
    bench.add_flat("AAA", MONDAY, FIVE_LATER)
    assert bench.fill() == FillReport(1, 0)


def test_the_return_over_a_split_and_a_dividend(bench: Bench) -> None:
    days = [str(day) for day in bench.calendar.sessions_between(MONDAY, date(2024, 7, 12))]
    # Two for one on 5 July: the stock traded at 200 before and at 101 after. The cache holds
    # prices after the split; a dividend of 1% on 8 July lowers the adjusted closes before it.
    closes = dict(zip(days, [100.0, 100.0, 101.0, 100.0, 102.0, 103.0, 104.0, 105.0], strict=False))
    adjusted = {day: closes[day] * 0.99 for day in days[:4]}
    bars = bench.add_prices(
        "AAA",
        closes,
        adj_close=adjusted,
        split_ratio={"2024-07-05": 2.0},
        dividend={"2024-07-08": 1.0},
    )
    bench.add_flat("SPY", MONDAY, date(2024, 7, 12))
    bench.history.add_entries([log_entry(day=MONDAY, close=200.0)])
    bench.fill()
    [found] = bench.history.outcomes()
    assert (found.start_close, found.end_close) == (pytest.approx(99.0), 103.0)
    assert found.return_percent == pytest.approx(100 * (103.0 / 99.0 - 1))

    # The backtest enters at the next open; from there to the exit the return is the same.
    prices = adjusted_bars(bars)
    backtest = forward_outcomes(prices, prices, 5)["returns"].iloc[0]
    entry = prices["open"].iloc[1]
    assert found.end_close == pytest.approx(entry * (1 + backtest))
    assert found.return_percent == pytest.approx(
        100 * ((1 + backtest) * entry / prices["close"].iloc[0] - 1)
    )


@pytest.mark.parametrize(
    ("last", "skip", "reason"),
    [
        (date(2024, 7, 3), (), UnavailableReason.PRICES_ENDED),
        (None, (FIVE_LATER,), UnavailableReason.NO_END_PRICE),
        (None, (MONDAY,), UnavailableReason.NO_START_PRICE),
    ],
)
def test_a_missing_price_is_given_up_after_some_sessions(
    bench: Bench, last: date | None, skip: tuple[date, ...], reason: UnavailableReason
) -> None:
    bench.history.add_entries([log_entry(day=MONDAY)])
    start = date(2024, 6, 28)
    # Ten sessions after the target is 23 July.
    for market_day, expected in ((date(2024, 7, 22), 0), (date(2024, 7, 23), 1)):
        bench.add_flat("SPY", start, market_day)
        bench.add_flat("AAA", start, last or market_day, skip)
        assert bench.fill() == FillReport(0, expected)
    [found] = bench.history.outcomes()
    assert (found.state, found.reason) == (OutcomeState.UNAVAILABLE, reason)
    assert found.return_percent is found.start_close is found.end_close is None
    # Final: prices that come later do not change it.
    bench.add_flat("AAA", start, date(2024, 7, 23))
    assert bench.fill() == FillReport(0, 0)


def test_a_stock_without_any_price(bench: Bench) -> None:
    bench.history.add_entries([log_entry(day=MONDAY)])
    assert bench.fill() == FillReport(0, 0)
    bench.add_flat("SPY", MONDAY, date(2024, 7, 23))
    assert bench.fill() == FillReport(0, 1)
    assert bench.history.outcomes()[0].reason == UnavailableReason.NO_START_PRICE


def test_a_direction_and_a_return_of_zero() -> None:
    assert direction_came_true(Direction.ABOVE, 0.1)
    assert not direction_came_true(Direction.BELOW, 0.1)
    assert direction_came_true(Direction.BELOW, -0.1)
    for zero in (0.0, 1e-14, -1e-14):
        assert not direction_came_true(Direction.ABOVE, zero)
        assert not direction_came_true(Direction.BELOW, zero)
