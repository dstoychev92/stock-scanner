"""The rule of every trigger, on hand-made prices and snapshots: at its limit and just before it."""

from collections.abc import Mapping, Sequence
from dataclasses import replace
from datetime import UTC, date, datetime

import numpy as np
import pandas as pd
import pytest

from stock_scanner.alerts import rules, texts
from stock_scanner.alerts.alert import CheckedRule, Finding
from stock_scanner.alerts.definitions import FactId, TriggerId
from stock_scanner.alerts.position import PositionFacts, ScanView, position_facts
from stock_scanner.assessment import Assessment
from stock_scanner.config import Settings
from stock_scanner.history.entry import LogSource
from stock_scanner.invalidation import InvalidationSource
from stock_scanner.market_calendar import MarketCalendar
from stock_scanner.portfolio.benchmark import SplitAdjustedCloses
from stock_scanner.portfolio.positions import build_positions
from stock_scanner.portfolio.snapshot import (
    PurchaseSnapshot,
    ShownLevel,
    ShownRating,
    SnapshotState,
)
from stock_scanner.portfolio.splits import bars_in_own_shares, splits_in
from stock_scanner.portfolio.view import CachedStock
from stock_scanner.scan import NextEarnings
from stock_scanner.signals.definitions import TICKER_SIGNALS, TICKER_WARNINGS
from stock_scanner.signals.engine import SignalFrame
from stock_scanner.strategies import Strategy
from tests.history_helpers import written
from tests.plan_helpers import QUIET, Bar, ohlc
from tests.portfolio_helpers import BUY, typed

SHORT, MEDIUM, LONG = Strategy
BOUGHT = 30  # position of the bar of the purchase
TAKEN = datetime(2020, 3, 1, tzinfo=UTC)


def day(position: int) -> date:
    return pd.bdate_range("2020-01-06", periods=400)[position].date()


def raw(bars: Sequence[Bar], volumes: Mapping[int, float] | None = None) -> pd.DataFrame:
    """Bars as the cache returns them, without dividends and splits."""
    frame = ohlc(bars).drop(columns=["raw_close", "traded_value"])
    frame = frame.assign(adj_close=frame["close"], dividend=0.0, split_ratio=0.0, volume=1000.0)
    for position, volume in (volumes or {}).items():
        frame.iloc[position, frame.columns.get_loc("volume")] = volume
    return frame


def closing_at(*closes: float, **values: Mapping[int, float]) -> pd.DataFrame:
    """Quiet bars up to the purchase on bar `BOUGHT`, then bars with these closes."""
    later = [(close, close + 1, close - 1, close) for close in closes]
    return raw([QUIET] * (BOUGHT + 1) + later, **values)


def snapshot(**values: object) -> PurchaseSnapshot:
    """What was stored on the day before the purchase, of a rated stock without any sign."""
    known: dict[str, object] = {
        "version": 1,
        "taken_at": TAKEN,
        "state": SnapshotState.RATED,
        "scan_date": day(BOUGHT - 1),
        "warnings": (),
    }
    return PurchaseSnapshot(**{**known, **values})


UNRATED = PurchaseSnapshot(version=1, taken_at=TAKEN, state=SnapshotState.NO_SCAN)


def level(price: float) -> ShownLevel:
    return ShownLevel(price=price, source=InvalidationSource.LOW_SINCE_SWING_LOW, name="Low")


def facts_of(
    bars: pd.DataFrame,
    settings: Settings,
    stored: PurchaseSnapshot | None = None,
    *,
    until: date | None = None,
    index: pd.Series | None = None,
    price: str = "100",
    decisions: Mapping[date, bool] | None = None,
    **scans: object,
) -> PositionFacts:
    """The facts of a stock bought once on bar `BOUGHT`; the scan is of the last bar."""
    splits = splits_in(bars, settings.portfolio, decisions or {})
    bought = typed(1, BUY, str(day(BOUGHT)), "10", price)
    [position] = build_positions("ABC", [bought], splits, settings.portfolio.share_decimals)
    digits = settings.portfolio.cached_price_digits
    stock = CachedStock(
        "ABC",
        bars,
        bars_in_own_shares(bars, splits),
        splits,
        SplitAdjustedCloses("ABC", bars["close"], digits),
    )
    known: dict[str, object] = {"ratings": {}, "warnings": {}}
    view = ScanView(until or bars.index[-1].date(), **{**known, **scans})
    return position_facts(
        position,
        {1: stored or snapshot()},
        stock,
        bars["close"] if index is None else index,
        view,
        MarketCalendar(settings.market),
        settings,
    )


def only(checked: CheckedRule) -> Finding:
    [finding] = checked.findings
    return finding


# The levels of the purchase


def test_a_close_below_the_invalidation_level(settings: Settings) -> None:
    stored = snapshot(invalidation=level(98))
    at_level = facts_of(closing_at(98), settings, stored)
    assert rules.invalidation_broken(at_level, settings) == CheckedRule()
    below = facts_of(closing_at(98, 97.99, 99, 95), settings, stored)
    found = only(rules.invalidation_broken(below, settings))
    assert (found.happened_on, found.purchase_id) == (day(32), 1)
    assert found.facts == {FactId.LEVEL: 98, FactId.CLOSE: 97.99}
    assert rules.invalidation_broken(facts_of(closing_at(90), settings), settings) == CheckedRule(
        not_checked=texts.NO_LEVEL_STORED_TEXT
    )


def test_the_stop_and_the_sell_level(settings: Settings) -> None:
    # The stop is 98.50 and the sell level 103, as in the tests of the plan.
    stored = snapshot(strategy=SHORT)
    bars = [QUIET] * (BOUGHT + 1)
    near = facts_of(raw([*bars, (100, 102.99, 98.51, 100)]), settings, stored)
    assert rules.stop_reached(near, settings) == CheckedRule()
    assert rules.sell_level_reached(near, settings) == CheckedRule()
    low = facts_of(raw([*bars, QUIET, (100, 101, 98.5, 100)]), settings, stored)
    found = only(rules.stop_reached(low, settings))
    assert (found.happened_on, found.facts[FactId.LEVEL]) == (day(32), 98.5)
    assert (found.facts[FactId.LOW], found.facts[FactId.STRATEGY]) == (98.5, "short_term")
    high = facts_of(raw([*bars, (100, 103, 99, 100)]), settings, stored)
    found = only(rules.sell_level_reached(high, settings))
    assert (found.happened_on, found.facts[FactId.HIGH]) == (day(31), 103)


def test_the_time_limit(settings: Settings) -> None:
    stored = snapshot(strategy=SHORT)
    for later, expected in ((8, []), (9, [day(39)]), (12, [day(39)])):
        checked = rules.time_limit_passed(
            facts_of(closing_at(*[100] * later), settings, stored), settings
        )
        assert [finding.happened_on for finding in checked.findings] == expected
    assert only(checked).facts[FactId.SESSIONS] == 10


def test_the_exit_level_of_the_long_term_plan(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("tests.test_alert_rules.BOUGHT", 240)
    closes = [100 + 0.1 * number for number in range(250)]
    bars = raw([(close, close + 0.5, close - 0.5, close) for close in [*closes, 90.0, 91.0]])
    stored = snapshot(strategy=LONG)
    before = facts_of(bars, settings, stored, until=day(249), price="124")
    assert rules.exit_level_broken(before, settings) == CheckedRule()
    found = only(rules.exit_level_broken(facts_of(bars, settings, stored, price="124"), settings))
    assert (found.happened_on, found.facts[FactId.CLOSE]) == (day(250), 90)
    # The level of that day, not that of the newest one.
    average = bars["close"].iloc[51:251].mean()
    assert found.facts[FactId.LEVEL] == pytest.approx(0.97 * average)


def test_a_purchase_without_a_strategy_follows_no_plan(settings: Settings) -> None:
    facts = facts_of(closing_at(50), settings)
    expected = CheckedRule(not_checked=texts.NO_STRATEGY_NAMED_TEXT)
    for rule in (
        rules.stop_reached,
        rules.exit_level_broken,
        rules.sell_level_reached,
        rules.time_limit_passed,
    ):
        assert rule(facts, settings) == expected


def test_a_plan_that_could_not_be_made(settings: Settings) -> None:
    facts = facts_of(closing_at(50), settings, snapshot(strategy=LONG))
    assert "history is too short" in str(rules.exit_level_broken(facts, settings).not_checked)


def with_split(ratio: float) -> pd.DataFrame:
    """A split on bar 33 after which the price in new shares goes on as before."""
    bars = closing_at(100, 100, 80 if ratio == 1.251 else 100)
    before = bars.index < pd.Timestamp(day(33))
    if ratio == 1.251:
        bars.loc[before, ["open", "high", "low", "close", "adj_close"]] /= ratio
    bars.loc[pd.Timestamp(day(33)), "split_ratio"] = ratio
    return bars


def test_the_levels_follow_the_shares_of_the_user(settings: Settings) -> None:
    # An applied split: 400 paid and a level of 392 for an old share are 100 and 98 now.
    stored = snapshot(strategy=SHORT, invalidation=level(392))
    facts = facts_of(with_split(4.0), settings, stored, price="400")
    assert rules.stop_reached(facts, settings) == CheckedRule()
    assert rules.invalidation_broken(facts, settings) == CheckedRule()
    # A spin-off that is not applied: the price in the user's shares fell to 80.
    stored = snapshot(strategy=SHORT, invalidation=level(98))
    facts = facts_of(with_split(1.251), settings, stored)
    assert only(rules.stop_reached(facts, settings)).happened_on == day(33)
    found = only(rules.invalidation_broken(facts, settings))
    assert found.facts == {FactId.LEVEL: 98, FactId.CLOSE: 80}
    # The user says that it gave new shares: nothing was reached.
    facts = facts_of(with_split(1.251), settings, stored, decisions={day(33): True})
    assert rules.stop_reached(facts, settings) == CheckedRule()
    assert rules.invalidation_broken(facts, settings) == CheckedRule()


# Signs


def with_signs(facts: PositionFacts, **active: Sequence[int]) -> PositionFacts:
    """The facts with these signs active on these bars and on no other."""

    def frame(names: Sequence[str]) -> pd.DataFrame:
        found = pd.DataFrame(False, index=facts.bars.index, columns=names)
        for name in set(names) & active.keys():
            found.iloc[list(active[name]), found.columns.get_loc(name)] = True
        return found

    signals = SignalFrame(frame(TICKER_SIGNALS), facts.signals.details, frame(TICKER_WARNINGS))
    return replace(facts, signals=signals)


@pytest.mark.parametrize(
    ("trigger", "sign"), [(TriggerId.UPTREND_LOST, "T1"), (TriggerId.LONG_TREND_LOST, "T4")]
)
def test_a_trend_that_was_lost(trigger: TriggerId, sign: str, settings: Settings) -> None:
    rule = rules._RULES[trigger]
    facts = facts_of(closing_at(*[100] * 6), settings, snapshot(signals=(sign,)))
    # Lost on 31 and 32, back on 33 and 34, lost again on 35.
    found = only(rule(with_signs(facts, **{sign: [29, 30, 33, 34]}), settings))
    assert (found.trigger, found.happened_on) == (trigger, day(35))
    still = with_signs(facts, **{sign: [36]})
    assert rule(still, settings) == CheckedRule()
    # Not active at the purchase, so it cannot be lost.
    without = facts_of(closing_at(100), settings, snapshot(signals=("B1",)))
    assert rule(with_signs(without), settings) == CheckedRule()
    unknown = facts_of(closing_at(100), settings, UNRATED)
    assert rule(unknown, settings) == CheckedRule(not_checked=texts.NOT_RATED_THEN_TEXT)


def test_new_warning_signs(settings: Settings) -> None:
    facts = facts_of(closing_at(*[100] * 4), settings, snapshot(warnings=("W1",)))
    scans = {day(position): signs for position, signs in ((29, ["W7"]), (31, []), (33, ["W7"]))}
    scans[day(34)] = ["W7", "W2"]
    facts = replace(facts, scans=replace(facts.scans, warnings=scans))
    facts = with_signs(facts, W1=range(35), W2=[31, 33, 34], W3=[33])
    checked = rules.new_warning_sign(facts, settings)
    # W1 is not new, W3 is over; W7 is known from the scans only.
    assert [(finding.sign, finding.happened_on) for finding in checked.findings] == [
        ("W2", day(33)),
        ("W7", day(33)),
    ]
    assert checked.not_checked is None


def test_warning_signs_that_are_not_known(settings: Settings) -> None:
    unknown = facts_of(closing_at(100), settings, snapshot(warnings=None))
    assert rules.new_warning_sign(unknown, settings) == CheckedRule(
        not_checked=texts.WARNINGS_UNKNOWN_TEXT
    )
    # Not in the scan: the signs of its own prices are known all the same.
    facts = with_signs(facts_of(closing_at(100), settings), W2=[31])
    checked = rules.new_warning_sign(facts, settings)
    assert only(checked).sign == "W2"
    assert checked.not_checked == texts.not_rated_text(day(31))


# Prices


def before_fall() -> list[Bar]:
    """60 bars with a true range of 2 and a volume of 1000 each, the purchase among them."""
    return [QUIET] * 60


@pytest.mark.parametrize(
    ("close", "volume", "fires"),
    [(95.0, 1500, True), (95.01, 1500, False), (95.0, 1499, False)],
)
def test_a_large_fall(close: float, volume: float, fires: bool, settings: Settings) -> None:
    bars = raw([*before_fall(), (100, 101, close - 1, close), QUIET], {60: volume})
    checked = rules.large_fall(facts_of(bars, settings), settings)
    assert bool(checked.findings) is fires
    if fires:
        found = only(checked)
        assert found.happened_on == day(60)
        assert found.facts == pytest.approx(
            {
                FactId.FALL: 0.05,
                FactId.AVERAGE_RANGES: 2.5,
                FactId.VOLUME_RATIO: 1.5,
                FactId.COUNTED_BY: "average_ranges",
            }
        )


@pytest.mark.parametrize(("reach", "fires"), [(1.5, True), (1.51, False)])
def test_a_large_fall_in_average_true_ranges(reach: float, fires: bool, settings: Settings) -> None:
    # The true range is twice the reach: a fall of 6 is two ranges of 3, and less than two of 3.02.
    wide = (100, 100 + reach, 100 - reach, 100)
    bars = raw([*[wide] * 60, (100, 101, 93, 94)], {60: 5000})
    assert bool(rules.large_fall(facts_of(bars, settings), settings).findings) is fires


@pytest.mark.parametrize(
    ("close", "ranges", "volume", "part"),
    [
        (90.1, 1.9, 1500, None),
        (90.0, 1.2, 1500, "size"),
        (90.0, 1.2, 1499, None),
        (90.0, 2.0, 1500, "both"),
        (90.1, 2.0, 1500, "average_ranges"),
    ],
)
def test_a_very_large_fall_always_counts(
    close: float, ranges: float, volume: float, part: str | None, settings: Settings
) -> None:
    reach = (100 - close) / ranges / 2
    wide = (100, 100 + reach, 100 - reach, 100)
    bars = raw([*[wide] * 60, (100, 101, close - 1, close)], {60: volume})
    checked = rules.large_fall(facts_of(bars, settings), settings)
    if part is None:
        assert checked == CheckedRule()
        return
    found = only(checked)
    assert found.facts[FactId.COUNTED_BY] == part
    assert found.facts[FactId.AVERAGE_RANGES] == pytest.approx(ranges)
    sentence = texts._large_fall(found.facts, found.happened_on)
    assert ("for its size alone" in sentence) is (part == "size")
    assert ("both for its size" in sentence) is (part == "both")


def test_a_large_fall_of_a_stock_that_never_moved(settings: Settings) -> None:
    bars = raw([*[(100, 100, 100, 100)] * 60, (90, 90, 90, 90)], {60: 5000})
    found = only(rules.large_fall(facts_of(bars, settings), settings))
    assert FactId.AVERAGE_RANGES not in found.facts
    assert "ranges" not in texts._large_fall(found.facts, found.happened_on)


def test_only_the_end_of_a_plan_is_an_event(settings: Settings) -> None:
    stored = snapshot(strategy=SHORT)
    before = [QUIET] * (BOUGHT + 1)
    stop, target = (100, 101, 98, 100), (100, 104, 99, 100)

    def found(*later: Bar) -> list[TriggerId]:
        checked = rules.check_rules(facts_of(raw([*before, *later]), settings, stored), settings)
        plan = (
            TriggerId.STOP_REACHED,
            TriggerId.SELL_LEVEL_REACHED,
            TriggerId.TIME_LIMIT_PASSED,
        )
        return [trigger for trigger in plan if checked[trigger].findings]

    assert found(stop, target, *[QUIET] * 12) == [TriggerId.STOP_REACHED]
    assert found(target, stop, *[QUIET] * 12) == [TriggerId.SELL_LEVEL_REACHED]
    assert found(*[QUIET] * 9, target, stop) == [TriggerId.TIME_LIMIT_PASSED]
    # Both in one session: the stop, as in the test of the plan.
    assert found((100, 104, 98, 100)) == [TriggerId.STOP_REACHED]


def test_only_falls_after_the_day_of_the_purchase_count(settings: Settings) -> None:
    fall = (100, 101, 89, 90)
    bars = raw([*[QUIET] * BOUGHT, fall, *[QUIET] * 30, fall, QUIET, QUIET], {30: 9000, 61: 9000})
    settings_with_short_volume = settings.model_copy(
        update={"alerts": settings.alerts.model_copy(update={"volume_sessions": 20})}
    )
    checked = rules.large_fall(
        facts_of(bars, settings_with_short_volume), settings_with_short_volume
    )
    assert only(checked).happened_on == day(61)


def test_a_dividend_is_no_large_fall(settings: Settings) -> None:
    bars = raw([*before_fall(), (94, 95, 93, 94)], {60: 5000})
    bars.iloc[:60, bars.columns.get_loc("adj_close")] = 94.0
    assert rules.large_fall(facts_of(bars, settings), settings) == CheckedRule()


def test_below_the_averages(settings: Settings, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("tests.test_alert_rules.BOUGHT", 250)
    flat = [100.0] * 250
    stored = snapshot()

    def check(*closes: float) -> list[tuple[TriggerId, date]]:
        bars = raw([(close, close, close, close) for close in [*flat, *closes]])
        facts = facts_of(bars, settings, stored)
        found = (rules.below_average_50(facts, settings), rules.below_average_200(facts, settings))
        return [(entry.trigger, entry.happened_on) for rule in found for entry in rule.findings]

    both = TriggerId.BELOW_AVERAGE_50, TriggerId.BELOW_AVERAGE_200
    assert check(101, 99, 101, 99, 98) == [(trigger, day(253)) for trigger in both]
    # Above again; at the average, which is not below it; never above it since the purchase.
    assert check(101, 99, 101) == []
    assert check(100) == []
    assert check(99, 98) == []
    # The close of the day of the purchase itself counts.
    assert check(101, 99) == [(trigger, day(251)) for trigger in both]


def test_an_average_in_the_dollars_of_the_day(settings: Settings) -> None:
    bars = raw([QUIET] * 60 + [(102, 102, 102, 102), (90, 90, 90, 90), QUIET])
    # A dividend after that day lowers all adjusted prices before it by a tenth.
    bars.iloc[:62, bars.columns.get_loc("adj_close")] *= 0.9
    facts = facts_of(bars, settings, until=day(61))
    found = only(rules.below_average_50(facts, settings))
    assert found.facts[FactId.CLOSE] == 90
    assert found.facts[FactId.AVERAGE] == pytest.approx((48 * 100 + 102 + 90) / 50)
    assert found.facts[FactId.SESSIONS] == 50


def test_too_few_prices_for_an_average(settings: Settings) -> None:
    checked = rules.below_average_200(facts_of(closing_at(100), settings), settings)
    assert checked == CheckedRule(not_checked=texts.short_history_text(200))


def test_weaker_than_the_index(settings: Settings) -> None:
    index = closing_at(*[110.0] * 25)["close"]
    checked = rules.weaker_than_index(
        facts_of(closing_at(*[100] * 19), settings, index=index), settings
    )
    # Ten points behind from the first session on, but too early to say.
    assert checked == CheckedRule()
    found = only(
        rules.weaker_than_index(facts_of(closing_at(*[100] * 22), settings, index=index), settings)
    )
    assert found.happened_on == day(BOUGHT + 20)
    assert found.facts[FactId.DIFFERENCE] == pytest.approx(0.10)
    assert found.facts[FactId.INDEX] == "SPY"
    nearly = facts_of(closing_at(*[100.1] * 22), settings, index=index)
    assert rules.weaker_than_index(nearly, settings) == CheckedRule()


# The scans


# Real sessions of the exchange, five apart; the purchase is on 2020-02-17, a holiday.
SCANS = [date(2020, 2, 18), date(2020, 2, 25), date(2020, 3, 3)]


def rated(final: float, **values: object) -> PurchaseSnapshot:
    rating = ShownRating(base=final, adjustment=None, final=final)
    return snapshot(scan_date=date(2020, 2, 14), ratings=dict.fromkeys(Strategy, rating), **values)


def fell(
    settings: Settings, stored: PurchaseSnapshot, *ratings: float, days: Sequence[date] = SCANS
) -> CheckedRule:
    history = {
        when: {SHORT: rating, MEDIUM: 90.0} for when, rating in zip(days, ratings, strict=False)
    }
    bars = closing_at(*[100] * 30)
    until = days[len(ratings) - 1]
    return rules.rating_fell(
        facts_of(bars, settings, stored, until=until, ratings=history), settings
    )


def test_a_rating_that_fell_since_the_purchase(settings: Settings) -> None:
    stored = rated(75, strategy=SHORT)
    assert fell(settings, stored, 70, 60, 50.01) == CheckedRule()
    found = only(fell(settings, stored, 70, 60, 50))
    assert found.happened_on == SCANS[2]
    assert found.facts == {
        FactId.STRATEGY: SHORT,
        FactId.RATING: 50,
        FactId.RATING_AT_PURCHASE: 75,
    }
    # Low since the scan before already.
    assert only(fell(settings, stored, 70, 50, 49)).happened_on == SCANS[1]


def test_a_rating_that_fell_within_five_sessions(settings: Settings) -> None:
    stored = rated(75, strategy=SHORT)
    assert fell(settings, stored, 80, 80, 60.01) == CheckedRule()
    found = only(fell(settings, stored, 80, 80, 60))
    assert found.facts[FactId.EARLIER_DATE] == str(SCANS[1])
    assert FactId.RATING_AT_PURCHASE not in found.facts
    # Without a scan exactly five sessions earlier nothing is compared.
    days = [SCANS[0], date(2020, 2, 26), SCANS[2]]
    assert fell(settings, stored, 80, 80, 60, days=days) == CheckedRule()


def test_whose_rating_counts(settings: Settings) -> None:
    # Without a named strategy it is the one that fitted best then.
    assert fell(settings, rated(75, best_strategy=MEDIUM), 10) == CheckedRule()
    assert fell(settings, rated(75, best_strategy=SHORT), 10).findings
    assert fell(settings, rated(75, best_strategy=MEDIUM, strategy=SHORT), 10).findings
    assert fell(settings, rated(75), 10).not_checked == texts.NO_FITTING_STRATEGY_TEXT
    assert fell(settings, UNRATED, 10).not_checked == texts.NOT_RATED_THEN_TEXT
    gone = facts_of(closing_at(100), settings, rated(75, strategy=SHORT))
    assert rules.rating_fell(gone, settings).not_checked == texts.not_rated_text(day(31))


def assessment(points: int, provider: str = "anthropic") -> Assessment:
    text = written(points=points, provider=provider)
    return Assessment(
        source=LogSource.DAILY_RUN,
        as_of=day(31),
        created_at=TAKEN,
        provider=provider,
        model="m",
        answered_by="m",
        explanation=text.content,
        failure=None,
    )


def test_negative_news(settings: Settings) -> None:
    def check(text: Assessment | None) -> CheckedRule:
        return rules.news_negative(facts_of(closing_at(100), settings, assessment=text), settings)

    found = only(check(assessment(-5)))
    assert (found.happened_on, found.facts) == (day(31), {FactId.ADJUSTMENT: -5})
    assert check(assessment(-4)) == CheckedRule()
    assert check(assessment(-10, "sample")) == CheckedRule(not_checked=texts.SAMPLE_TEXT)
    assert check(None) == CheckedRule(not_checked=texts.NO_WRITTEN_TEXT)


def test_a_report_that_is_soon(settings: Settings) -> None:
    until = date(2020, 3, 4)

    def check(report: NextEarnings | None) -> CheckedRule:
        bars = closing_at(*[100] * 20)
        return rules.earnings_soon(facts_of(bars, settings, until=until, earnings=report), settings)

    # On the Monday after; the window of five sessions began on the Monday before.
    found = only(check(NextEarnings(date(2020, 3, 9), 3, soon=True)))
    assert found.happened_on == date(2020, 3, 2)
    assert found.facts == {FactId.EARNINGS_DATE: "2020-03-09", FactId.SESSIONS: 3}
    assert check(NextEarnings(date(2020, 3, 12), 6, soon=False)) == CheckedRule()
    assert check(None).not_checked == texts.NO_REPORT_DATE_TEXT


def test_a_weak_market(settings: Settings) -> None:
    days = {SCANS[0]: 30.0, SCANS[1]: 40.0, SCANS[2]: 39.99}
    found = only(rules.market_turned_down(days, settings))
    assert (found.happened_on, found.facts[FactId.SCORE]) == (SCANS[2], 39.99)
    assert only(rules.market_turned_down({**days, SCANS[1]: 39}, settings)).happened_on == SCANS[0]
    assert rules.market_turned_down({SCANS[0]: 30.0, SCANS[1]: 40.0}, settings) == CheckedRule()


# All of them


def flat_index(bars: pd.DataFrame) -> pd.Series:
    return pd.Series(100.0, index=bars.index)


def test_no_rule_looks_beyond_the_scan(settings: Settings) -> None:
    """Whatever comes after the date of the scan changes nothing, a later split included."""
    steps = np.random.default_rng(3).normal(-0.002, 0.03, 330)
    closes = 100 * np.cumprod(1 + steps)
    volumes = {position: 1000.0 * (1 + position % 5) for position in range(330)}
    bars = raw([(close, close * 1.01, close * 0.99, close) for close in closes], volumes)
    until = day(299)
    changed = bars.copy()
    changed.iloc[300:, :5] *= 3
    stored = rated(75, strategy=SHORT, signals=("T1", "T4"), invalidation=level(90))
    found = [
        rules.check_rules(
            facts_of(history, settings, stored, until=until, index=flat_index(history)), settings
        )
        for history in (bars.iloc[:300], bars, changed)
    ]
    assert found[0] == found[1] == found[2]
    assert sum(len(rule.findings) for rule in found[0].values()) >= 3


def test_a_stock_without_a_price_on_the_date(settings: Settings) -> None:
    stored = snapshot(signals=("T1", "T4"))
    checked = rules.check_rules(
        facts_of(closing_at(100), settings, stored, until=day(35)), settings
    )
    for trigger in (
        TriggerId.UPTREND_LOST,
        TriggerId.LONG_TREND_LOST,
        TriggerId.BELOW_AVERAGE_50,
        TriggerId.BELOW_AVERAGE_200,
        TriggerId.NEW_WARNING_SIGN,
        TriggerId.WEAKER_THAN_INDEX,
    ):
        assert checked[trigger].not_checked == texts.no_bar_text(day(35))


def test_a_purchase_after_the_scan(settings: Settings) -> None:
    """Recorded on a day whose prices are not there yet: nothing has happened since."""
    report = NextEarnings(day(33), 4, soon=True)
    stored = snapshot(strategy=SHORT, invalidation=level(98))
    facts = facts_of(raw([QUIET] * BOUGHT), settings, stored, earnings=report)
    found = rules.check_rules(facts, settings)
    assert {trigger for trigger, rule in found.items() if rule.findings} == {
        TriggerId.EARNINGS_SOON
    }


def test_every_trigger_has_its_texts(settings: Settings) -> None:
    for trigger in TriggerId:
        assert "{" not in texts.trigger_name(trigger, settings)
        assert texts.rule_text(trigger, settings).endswith(".")
        assert texts.duration_text(trigger, settings).startswith("Current")
    assert set(rules._RULES) | {TriggerId.MARKET_TURNED_DOWN} == set(TriggerId)
    assert set(texts._SENTENCES) == set(TriggerId)
