"""What the portfolio says to the user, and what every display of it must say.

The sentences about what cannot be recorded never contain a number of shares or an amount.
"""

from collections.abc import Sequence
from datetime import date
from decimal import Decimal
from fractions import Fraction
from typing import TYPE_CHECKING

from stock_scanner.config import Settings
from stock_scanner.plans.rule_texts import money
from stock_scanner.portfolio.money import PER_SHARE_DECIMALS, plain_number, rounded_decimal

if TYPE_CHECKING:
    from stock_scanner.portfolio.splits import Split

# A ratio with larger numbers is written as a decimal number.
_LARGEST_SIMPLE = 100

# The notes under every display

RECORD_NOTE = (
    "The app only records what you typed in. It is connected to no broker and places no orders."
)
DIVIDENDS_NOTE = "Dividends are not counted, neither for a stock nor for the index."
CURRENT_PRICE_NOTE = (
    "The current price is the newest cached close of the stock, of the date beside it. It is no "
    "live price."
)
COST_NOTE = (
    "Shares are sold at the average cost of the position. The fees of a purchase are part of its "
    "cost, those of a sale lower what it brought."
)
FACTS_NOTE = (
    "Whether a level was reached is a fact about past prices by fixed rules. It is no advice."
)


# In the forms for a purchase and a sale

STRATEGY_NOTE = (
    "The levels of the plan of this strategy are then followed from the price that you paid."
)
EDIT_NOTE = (
    "The stock, the kind, the strategy and what the app showed at a purchase stay as they are. To "
    "change one of them, delete the entry and record it again."
)
DELETE_NOTE = (
    "This cannot be undone. What the app showed at a purchase is deleted together with it."
)


def portfolio_notes(settings: Settings) -> list[str]:
    """Return the notes that every display of the portfolio must show."""
    benchmark = settings.universe.benchmark
    index_note = (
        f"The index comparison puts the same money, fees included, into {benchmark} at its close "
        "of the same days and counts prices only."
    )
    currency_note = f"All amounts are in {settings.market.currency}. Nothing is converted."
    return [
        RECORD_NOTE,
        DIVIDENDS_NOTE,
        currency_note,
        CURRENT_PRICE_NOTE,
        COST_NOTE,
        index_note,
        FACTS_NOTE,
    ]


# What cannot be recorded

PRICE_FIELD = "The price"
SHARES_FIELD = "The number of shares"
AMOUNT_FIELD = "The amount"
FEES_FIELD = "The fees"

FUTURE_TEXT = "The date is in the future."
SHARES_OR_AMOUNT_TEXT = "Give either the number of shares or the amount of money, not both."
SMALL_AMOUNT_TEXT = "The amount is too small to buy a part of a share at this price."
STRATEGY_OF_SALE_TEXT = "A strategy can only be named for a purchase."
NO_TICKER_TEXT = "Give a ticker."


def no_number_text(field: str) -> str:
    """Return that a value is no number."""
    return f"{field} must be a number."


def too_small_text(field: str, *, zero: bool) -> str:
    """Return that a number is negative, or zero where that is not allowed."""
    return f"{field} must be zero or more." if zero else f"{field} must be above zero."


def too_large_text(field: str) -> str:
    """Return that a number is larger than any that makes sense."""
    return f"{field} is too large."


def too_precise_text(field: str, decimals: int) -> str:
    """Return that a number has more decimals than can be stored."""
    return f"{field} can have at most {decimals} decimals."


def unknown_ticker_text(ticker: str) -> str:
    """Return why a stock that the app has never seen cannot be recorded, and what helps."""
    return (
        f"{ticker} is not known: it is in no member list and no price of it is cached. Look at the "
        "spelling. If it is right, check the stock first, which downloads its prices."
    )


def unknown_transaction_text(transaction_id: int) -> str:
    """Return that there is no such transaction."""
    return f"There is no transaction {transaction_id}."


def unknown_position_text(position_id: int) -> str:
    """Return that there is no such position."""
    return f"There is no position {position_id}. It may have been changed or deleted."


def oversold_text(ticker: str, day: date, waiting: int) -> str:
    """Return on which day more shares are sold than are held.

    Args:
        ticker: The stock.
        day: The day.
        waiting: How many doubtful splits before it are not applied, which can be the reason.
    """
    text = f"On {day} more shares of {ticker} would be sold than were held."
    return f"{text} {waiting_splits_text(ticker, waiting)}" if waiting else text


def broken_history_text(ticker: str, day: date) -> str:
    """Return why the stored transactions of a stock give no position."""
    return (
        f"The records of {ticker} do not add up: on {day} more shares are sold than are held. This "
        "can happen when a split becomes known after a sale was recorded, or when one is not "
        "applied. Check the splits, or correct or delete one of the transactions."
    )


# About a position

NO_PRICE_TEXT = (
    "No price is cached for this stock, so its value is not known and no split is applied."
)
NO_RESULT_TEXT = "The stock has no current price to compare with the index."
NOT_RATED_NOW_TEXT = "Not rated in the newest scan."
EXCLUDED_THEN_TEXT = "Excluded from the ratings of that scan."
NOT_IN_SCAN_THEN_TEXT = "Not a stock of that scan."
NO_SCAN_THEN_TEXT = "No scan was stored when the purchase was recorded."


def split_ratio_text(ratio: Fraction) -> str:
    """Return a ratio as new to old shares: "4:1", or "0.9535:1" if it is not a simple one."""
    if max(ratio.numerator, ratio.denominator) <= _LARGEST_SIMPLE:
        return f"{ratio.numerator}:{ratio.denominator}"
    return f"{_new_shares(ratio)}:1"


def split_text(split: "Split") -> str:
    """Return what a split is, and whether it was applied and why."""
    ratio = split.ratio
    if split.is_plain:
        what = f"Split of {split.day}: {ratio.numerator} new for {ratio.denominator} old shares."
    else:
        what = (
            f"On {split.day} the price source reports {_new_shares(ratio)} new shares for one old "
            "share. This can be a spin-off or another adjustment that changed the prices but not "
            "the number of your shares, or a stock dividend, which did change it. Compare the "
            "number of your shares with your broker's statement."
        )
    if split.is_waiting:
        return f"{what} It is not applied until you decide."
    decided = ", as you decided" if split.decision is not None else ""
    if split.is_applied:
        return f"{what} Earlier transactions are shown in new shares{decided}."
    return f"{what} It is not applied{decided}."


def waiting_splits_text(ticker: str, count: int) -> str:
    """Return that doubtful splits of a stock wait for a decision of the user."""
    if count == 1:
        return f"1 split of {ticker} was not applied; check it."
    return f"{count} splits of {ticker} were not applied; check them."


def unknown_split_text(ticker: str, day: date) -> str:
    """Return that the cached prices hold no split of a stock on a day."""
    return f"No split of {ticker} on {day} is known."


def early_purchase_text(first_day: date) -> str:
    """Return that splits before the cached prices are not known."""
    return f"The cached prices start on {first_day}. A split before that day is not applied."


def no_index_price_text(benchmark: str, day: date) -> str:
    """Return why a position cannot be compared with the index."""
    return f"The index comparison is not known: no close of {benchmark} up to {day} is cached."


def left_out_text(what: str, tickers: Sequence[str]) -> str:
    """Return which stocks a total leaves out.

    Args:
        what: The figures and the verb, for example "The current value leaves".
        tickers: The stocks.
    """
    return f"{what} out: {', '.join(tickers)}."


# The plan and the invalidation level since a purchase


def no_price_before_text(day: date) -> str:
    """Return why there can be no plan for a purchase."""
    return f"The plan is not known: no price from before {day} is cached."


def reached_text(name: str, price: float, reached: date | None, bought: date) -> str:
    """Return whether the price reached a level since the purchase."""
    level = f"{name} {money(price)}"
    if reached is None:
        return f"{level}: not reached."
    if reached == bought:
        return (
            f"{level}: reached on {reached}, the day of the purchase. Daily prices do not say "
            "whether that was before or after it."
        )
    return f"{level}: reached on {reached}."


def session_text(session: int, max_sessions: int | None, passed: date | None) -> str:
    """Return which session it is, and whether the time limit has passed."""
    if session == 0:
        return "No price since the purchase is cached yet."
    if max_sessions is None:
        return f"Session {session} since the purchase. This plan has no time limit."
    if passed is None:
        return f"Session {session} of {max_sessions}: the time limit has not passed."
    return f"Session {session}: the time limit of {max_sessions} sessions passed on {passed}."


def exit_level_text(price: float, until: date | None, below: date | None) -> str:
    """Return the moving exit level and whether a close was below that of its day."""
    level = f"Exit level {money(price)}" + ("" if until is None else f" on {until}")
    if below is None:
        return f"{level}: no close has been below it."
    return f"{level}: the close of {below} was the first below the level of its day."


def invalidation_status_text(price: float, name: str, below: date | None, *, waiting: bool) -> str:
    """Return whether the price closed below the invalidation level stored with a purchase.

    Args:
        price: The level.
        name: What it was taken from.
        below: The first day that closed below it.
        waiting: Whether there is no close yet that could have.
    """
    level = f"Invalidation level stored with the purchase, {money(price)} ({name})"
    if waiting:
        return f"{level}: no later close is cached yet."
    if below is None:
        return f"{level}: no close has been below it."
    return f"{level}: closed below it first on {below}."


def ended_text(day: date, how: str) -> str:
    """Return how the plan ended first; `how` is one of the `EXIT_NAMES`."""
    return f"By the rules of its test, the plan ended on {day}, {how}."


def snapshot_date_text(scan_date: date, bought: date) -> str | None:
    """Return that a snapshot knows more than the buyer did; None if its scan is from before.

    A purchase that is recorded later has the snapshot of the day on which it was typed in.
    """
    if scan_date < bought:
        return None
    if scan_date == bought:
        return (
            f"The ratings include the close of {bought}, the day of the purchase, which was not "
            "known yet when the shares were bought."
        )
    return (
        f"Recorded after the fact: the ratings are those of {scan_date}, not of the purchase on "
        f"{bought}."
    )


def _new_shares(ratio: Fraction) -> str:
    exact = Decimal(ratio.numerator) / ratio.denominator
    return plain_number(rounded_decimal(exact, PER_SHARE_DECIMALS))
