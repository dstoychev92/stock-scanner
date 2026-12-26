"""Each rule of the portfolio on its own, as pure functions."""

from dataclasses import replace
from datetime import date
from decimal import Decimal
from fractions import Fraction

import pytest

from stock_scanner.config import Settings
from stock_scanner.portfolio import texts
from stock_scanner.portfolio.benchmark import (
    DatedPrice,
    SplitAdjustedCloses,
    compare_with_index,
)
from stock_scanner.portfolio.money import cached_price, plain_number, rounded_decimal
from stock_scanner.portfolio.positions import (
    OversoldError,
    Position,
    build_positions,
    value_position,
)
from stock_scanner.portfolio.splits import Split, adjust_for_splits, splits_in
from stock_scanner.portfolio.summary import portfolio_totals, position_figures
from stock_scanner.portfolio.transactions import (
    Transaction,
    TransactionError,
    make_draft,
    shares_for,
)
from stock_scanner.prices.adjust import adjusted_bars
from tests.helpers import make_bars
from tests.portfolio_helpers import BUY, SELL, D, filled_form, typed

TODAY = date(2024, 6, 15)
FOUR_FOR_ONE = Split(date(2024, 3, 1), Fraction(4), is_plain=True)


def positions(*transactions: Transaction, splits: tuple[Split, ...] = ()) -> list[Position]:
    return build_positions("ABC", transactions, splits, 8)


def index_closes(closes: dict[str, float]) -> SplitAdjustedCloses:
    return SplitAdjustedCloses("SPY", make_bars(closes)["close"], 7)


# Money


def test_cached_prices_lose_the_noise_of_the_source() -> None:
    assert cached_price(187.44000244140625, 7) == D("187.44")
    assert cached_price(4857.2099609375, 7) == D("4857.21")
    assert cached_price(0.123456789, 7) == D("0.1234568")


@pytest.mark.parametrize(
    ("value", "expected"),
    [("0.125", "0.13"), ("-0.125", "-0.13"), ("1.005", "1.01"), ("-0.001", "0.00")],
)
def test_halves_are_rounded_away_from_zero(value: str, expected: str) -> None:
    assert f"{rounded_decimal(D(value)):f}" == expected


def test_plain_numbers() -> None:
    assert [plain_number(D(text)) for text in ("10.50", "100", "1E+3", "0.00000001", "0.00")] == [
        "10.5",
        "100",
        "1000",
        "0.00000001",
        "0",
    ]


# What can be typed


def test_an_amount_becomes_shares(settings: Settings) -> None:
    assert shares_for(D(1000), D(300), 8) == D("3.33333333")
    assert shares_for(D(2000), D(300), 8) == D("6.66666667")
    draft = make_draft(
        "ABC",
        BUY,
        filled_form("2024-06-14", "300", amount="1000", fees="2"),
        TODAY,
        settings.portfolio,
    )
    assert draft.shares == D("3.33333333")
    # The fees come on top of the amount.
    assert rounded_decimal(draft.money) == D("1002.00")


@pytest.mark.parametrize(
    ("form", "message"),
    [
        (filled_form("2024-06-16", "10", "1"), texts.FUTURE_TEXT),
        (filled_form("2024-06-14", "0", "1"), "The price must be above zero."),
        (filled_form("2024-06-14", "-1", "1"), "The price must be above zero."),
        (filled_form("2024-06-14", "10", "0"), "The number of shares must be above zero."),
        (filled_form("2024-06-14", "10", "1", "-0.01"), "The fees must be zero or more."),
        (filled_form("2024-06-14", "10", amount="0"), "The amount must be above zero."),
        (filled_form("2024-06-14", "NaN", "1"), "The price must be a number."),
        (filled_form("2024-06-14", "Infinity", "1"), "The price must be a number."),
        (filled_form("2024-06-14", "1E+300", "1"), "The price is too large."),
        (
            filled_form("2024-06-14", "10", "0.000000001"),
            "The number of shares can have at most 8 decimals.",
        ),
        (filled_form("2024-06-14", "10"), texts.SHARES_OR_AMOUNT_TEXT),
        (filled_form("2024-06-14", "10", "1", amount="10"), texts.SHARES_OR_AMOUNT_TEXT),
        (filled_form("2024-06-14", "999999999", amount="0.01"), texts.SMALL_AMOUNT_TEXT),
    ],
)
def test_what_cannot_be_right_is_refused(form: object, message: str, settings: Settings) -> None:
    with pytest.raises(TransactionError) as error:
        make_draft("ABC", BUY, form, TODAY, settings.portfolio)
    assert str(error.value) == message


def test_today_is_not_in_the_future(settings: Settings) -> None:
    draft = make_draft("ABC", BUY, filled_form("2024-06-15", "10", "1"), TODAY, settings.portfolio)
    assert (draft.day, draft.fees) == (TODAY, 0)


# Splits


@pytest.mark.parametrize(
    ("day", "shares", "price"),
    # The bar of the split day is already in new shares, and so is a purchase of that day.
    [("2024-02-29", 40, 25), ("2024-03-01", 10, 100), ("2024-03-02", 10, 100)],
)
def test_only_transactions_before_the_split_day_are_adjusted(
    day: str, shares: int, price: int
) -> None:
    entry = adjust_for_splits(typed(1, BUY, day, "10", "100"), [FOUR_FOR_ONE])
    assert (entry.shares, entry.price) == (shares, price)
    assert entry.shares * entry.price == entry.transaction.shares * entry.transaction.price


def test_the_cache_and_the_portfolio_mean_the_same_split_day(settings: Settings) -> None:
    bars = make_bars({"2024-02-29": 100.0, "2024-03-01": 101.0}, split_ratio={"2024-03-01": 4.0})
    # 400 was traded on the day before; on the split day the price is that of new shares.
    assert adjusted_bars(bars)["raw_close"].tolist() == [400.0, 101.0]
    assert splits_in(bars, settings.portfolio, {}) == (FOUR_FOR_ONE,)


def test_two_splits_and_a_reverse_split() -> None:
    reverse = Split(date(2024, 5, 1), Fraction(1, 3), is_plain=True)
    splits = [FOUR_FOR_ONE, reverse]
    first = adjust_for_splits(typed(1, BUY, "2024-01-02", "30", "100"), splits)
    assert (first.shares, first.price, first.splits) == (40, 75, (FOUR_FOR_ONE, reverse))
    between = adjust_for_splits(typed(2, BUY, "2024-04-02", "30", "100"), splits)
    assert (between.shares, between.price, between.splits) == (10, 300, (reverse,))


@pytest.mark.parametrize(
    ("ratio", "expected", "is_plain"),
    [
        (4.0, Fraction(4), True),
        (1.5, Fraction(3, 2), True),
        (0.125, Fraction(1, 8), True),
        (0.0333333333333333, Fraction(1, 30), True),
        (0.333333333333333, Fraction(1, 3), True),
        # The smaller number is at most 10, the larger one at most 100.
        (1.1, Fraction(11, 10), True),
        (12 / 11, Fraction(repr(12 / 11)), False),
        (100.0, Fraction(100), True),
        (101.0, Fraction(101), False),
        (0.01, Fraction(1, 100), True),
        (1 / 101, Fraction(1, 101), False),
        (99 / 10, Fraction(99, 10), True),
        (10 / 99, Fraction(10, 99), True),
        (1.05, Fraction(21, 20), False),
        (1.061, Fraction(1061, 1000), False),
        (2.39, Fraction(239, 100), False),
        (0.9535, Fraction(1907, 2000), False),
    ],
)
def test_plain_and_doubtful_ratios(
    ratio: float, expected: Fraction, is_plain: bool, settings: Settings
) -> None:
    bars = make_bars({"2024-03-01": 10.0}, split_ratio={"2024-03-01": ratio})
    (split,) = splits_in(bars, settings.portfolio, {})
    assert (split.ratio, split.is_plain) == (expected, is_plain)
    assert (split.is_applied, split.is_waiting) == (is_plain, not is_plain)
    for decision in (True, False):
        (split,) = splits_in(bars, settings.portfolio, {date(2024, 3, 1): decision})
        assert (split.is_applied, split.is_waiting) == (decision, False)


def test_only_applied_splits_change_a_transaction() -> None:
    odd = Split(date(2024, 5, 1), Fraction(1907, 2000), is_plain=False)
    own = typed(1, BUY, "2024-01-02", "4", "254")
    entry = adjust_for_splits(own, [FOUR_FOR_ONE, odd])
    assert (entry.shares, entry.price, entry.splits) == (16, D("63.5"), (FOUR_FOR_ONE, odd))
    assert adjust_for_splits(own, [replace(odd, decision=True)]).shares == D("3.814")
    assert adjust_for_splits(own, [replace(FOUR_FOR_ONE, decision=False)]).shares == 4


def test_a_refusal_names_a_doubtful_split_that_can_be_the_reason() -> None:
    dividend = Split(date(2024, 2, 1), Fraction(21, 20), is_plain=False)
    bought, sold = (
        typed(1, BUY, "2024-01-02", "100", "10"),
        typed(2, SELL, "2024-03-01", "105", "9"),
    )
    with pytest.raises(OversoldError, match="1 split of ABC was not applied; check it"):
        positions(bought, sold, splits=(dividend,))
    (closed,) = positions(bought, sold, splits=(replace(dividend, decision=True),))
    assert not closed.is_open


def test_a_closed_position_waits_for_no_later_split() -> None:
    odd = Split(date(2024, 5, 1), Fraction(1061, 1000), is_plain=False)
    buy, sell = typed(1, BUY, "2024-01-02", "5", "10"), typed(2, SELL, "2024-03-01", "5", "9")
    assert positions(buy, sell, splits=(odd,))[0].waiting_splits == ()
    assert positions(buy, splits=(odd,))[0].waiting_splits == (odd,)


@pytest.mark.parametrize(
    ("split", "parts"),
    [
        (FOUR_FOR_ONE, ("4 new for 1 old", "are shown in new shares.")),
        (replace(FOUR_FOR_ONE, decision=False), ("4 new for 1 old", "not applied, as you decided")),
        (
            Split(date(2024, 3, 1), Fraction(1907, 2000), is_plain=False),
            ("0.9535 new shares", "spin-off", "broker's statement", "until you decide"),
        ),
        (
            Split(date(2024, 3, 1), Fraction(1907, 2000), is_plain=False, decision=True),
            ("0.9535 new shares", "in new shares, as you decided."),
        ),
    ],
)
def test_the_sentence_of_a_split(split: Split, parts: tuple[str, ...]) -> None:
    assert all(part in texts.split_text(split) for part in parts)


def test_a_split_never_changes_the_cost() -> None:
    entries = (typed(1, BUY, "2024-01-02", "7", "33.33", "1.11"),)
    odd = Split(date(2024, 2, 1), Fraction(1061, 1000), is_plain=False, decision=True)
    assert positions(*entries, splits=(odd,))[0].cost_basis == positions(*entries)[0].cost_basis


# Positions


def test_fees_raise_the_cost_and_lower_the_proceeds() -> None:
    (position,) = positions(
        typed(1, BUY, "2024-01-02", "10", "100", "5"),
        typed(2, SELL, "2024-02-02", "4", "110", "3"),
    )
    assert position.purchases[0].cost == 1005
    # Received 4 x 110 - 3 = 437 for shares that cost 4 x 100.50 = 402.
    assert position.realised == 35
    assert (position.shares, position.average_cost) == (6, D("100.5"))


def test_purchases_of_a_day_count_before_its_sales() -> None:
    (position,) = positions(
        typed(1, SELL, "2024-01-02", "10", "110"), typed(2, BUY, "2024-01-02", "10", "100")
    )
    assert [step.transaction.id for step in position.movements] == [2, 1]
    assert (position.realised, position.is_open) == (100, False)


def test_a_purchase_after_the_end_starts_a_new_position() -> None:
    first, second = positions(
        typed(1, BUY, "2024-01-02", "10", "100"),
        typed(2, SELL, "2024-02-02", "10", "110"),
        typed(3, BUY, "2024-03-02", "5", "120"),
    )
    assert (first.id, first.closed_on, first.realised) == (1, date(2024, 2, 2), 100)
    assert (second.id, second.is_open, second.average_cost) == (3, True, 120)
    assert (second.realised, second.realised_return) == (0, None)
    assert (first.days_held(TODAY), second.days_held(TODAY)) == (31, 105)


def test_fractions_end_a_position_within_the_tolerance() -> None:
    third = Split(date(2024, 2, 1), Fraction(1, 3), is_plain=True)
    # 10 old shares are 3.333... new ones. 3.33333333 is all of them as far as it can be typed.
    bought = typed(1, BUY, "2024-01-02", "10", "100")
    (closed,) = positions(
        bought, typed(2, SELL, "2024-03-02", "3.33333333", "330"), splits=(third,)
    )
    assert not closed.is_open
    assert closed.sales[0].sold_cost == 1000
    # A little more than is held is the same rounding error.
    assert not positions(
        typed(1, BUY, "2024-01-02", "20", "100"),
        typed(2, SELL, "2024-03-02", "6.66666667", "330"),
        splits=(third,),
    )[0].is_open
    # One unit of the last decimal is a share that is left.
    (still,) = positions(bought, typed(2, SELL, "2024-03-02", "3.33333332", "330"), splits=(third,))
    assert still.is_open


def test_the_tolerance_is_in_shares_of_the_day_of_the_sale() -> None:
    third = Split(date(2024, 2, 1), Fraction(1, 3), is_plain=True)
    hundred = Split(date(2024, 5, 1), Fraction(100), is_plain=True)
    (closed,) = positions(
        typed(1, BUY, "2024-01-02", "10", "100"),
        typed(2, SELL, "2024-03-02", "3.33333333", "330"),
        splits=(third, hundred),
    )
    assert not closed.is_open


@pytest.mark.parametrize(
    "transactions",
    [
        [typed(1, SELL, "2024-01-02", "1", "10")],
        [typed(1, BUY, "2024-01-02", "10", "10"), typed(2, SELL, "2024-01-01", "1", "10")],
        [typed(1, BUY, "2024-01-02", "10", "10"), typed(2, SELL, "2024-01-03", "10.00000001", "9")],
        # In the middle: the later purchase does not help.
        [
            typed(1, BUY, "2024-01-02", "10", "10"),
            typed(2, SELL, "2024-01-03", "11", "9"),
            typed(3, BUY, "2024-01-04", "10", "10"),
        ],
    ],
)
def test_more_than_held_is_refused_with_the_date(transactions: list[Transaction]) -> None:
    sale = next(entry for entry in transactions if entry.kind is SELL)
    with pytest.raises(OversoldError) as error:
        positions(*transactions)
    assert error.value.day == sale.day
    assert str(error.value) == f"On {sale.day} more shares of ABC would be sold than were held."


def test_no_binary_error_shows() -> None:
    # In binary numbers 0.1 + 0.2 is not 0.3.
    (position,) = positions(
        typed(1, BUY, "2024-01-02", "0.1", "0.1"),
        typed(2, BUY, "2024-01-03", "0.2", "0.1"),
        typed(3, SELL, "2024-01-04", "0.3", "0.1"),
    )
    assert (position.is_open, position.realised) == (False, 0)


# The index


def test_the_last_close_on_or_before_a_day_counts() -> None:
    closes = index_closes({"2024-01-05": 100.0, "2024-01-08": 110.0})
    # Saturday and Sunday have the close of Friday, a day that is not cached yet the newest.
    assert closes.on(date(2024, 1, 6)) == DatedPrice(D(100), date(2024, 1, 5))
    assert closes.on(date(2024, 1, 8)) == closes.latest == DatedPrice(D(110), date(2024, 1, 8))
    assert closes.on(date(2024, 2, 1)) == closes.latest
    assert closes.on(date(2024, 1, 4)) is None
    assert index_closes({}).latest is None


def test_a_missing_index_price_is_said_and_not_guessed() -> None:
    (position,) = positions(typed(1, BUY, "2024-01-04", "10", "100"))
    comparison = compare_with_index(position, D(5), index_closes({"2024-01-05": 100.0}))
    assert (comparison.figures, comparison.difference) == (None, None)
    assert comparison.problem == texts.no_index_price_text("SPY", date(2024, 1, 4))


def test_a_split_of_the_index_does_not_matter() -> None:
    # The cached closes are in today's shares: no jump, whatever `split_ratio` says.
    (position,) = positions(typed(1, BUY, "2024-01-05", "10", "100"))
    comparison = compare_with_index(
        position, D(0), index_closes({"2024-01-05": 50.0, "2024-01-08": 55.0})
    )
    assert comparison.figures.result == 100


# Totals


def test_totals_say_what_they_leave_out() -> None:
    index = index_closes({"2024-01-05": 100.0, "2024-01-08": 110.0})
    price = DatedPrice(D(120), date(2024, 1, 8))
    (valued,) = positions(typed(1, BUY, "2024-01-05", "10", "100"))
    unpriced = replace(valued, ticker="NOP")
    (early,) = positions(typed(2, BUY, "2024-01-02", "1", "100"))
    entries = [
        position_figures(valued, price, index),
        position_figures(unpriced, None, index),
        position_figures(replace(early, ticker="OLD"), price, index),
    ]
    totals = portfolio_totals(entries, ["BAD"], {"HON": 1, "IBM": 2})
    assert (totals.invested, totals.value, totals.unrealised) == (2100, 1320, 220)
    # Only of what the valued shares cost.
    assert totals.unrealised_return == Decimal(220) / 1100
    assert totals.without_price == ("NOP",)
    assert totals.index.left_out == ("NOP", "OLD")
    assert (totals.index.figures.result, totals.index.difference) == (100, 100)
    assert totals.waiting_splits == (
        "1 split of HON was not applied; check it.",
        "2 splits of IBM were not applied; check them.",
    )
    assert len(totals.left_out) == 3
    assert all(
        name in text for name, text in zip(("NOP", "OLD", "BAD"), totals.left_out, strict=True)
    )


def test_totals_of_nothing() -> None:
    totals = portfolio_totals([], [], {})
    assert (totals.invested, totals.value, totals.realised) == (0, 0, 0)
    assert (totals.unrealised_return, totals.index.figures, totals.left_out) == (None, None, ())


def test_the_value_of_a_position() -> None:
    (position,) = positions(typed(1, BUY, "2024-01-05", "3", "100", "1.50"))
    valuation = value_position(position, D("99.99"), TODAY)
    assert (valuation.value, valuation.unrealised) == (D("299.97"), D("-1.53"))
