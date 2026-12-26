"""The portfolio as CSV texts: a header row, ISO dates, plain numbers with a decimal point."""

import csv
import io
from collections.abc import Iterable, Sequence
from datetime import date
from decimal import Decimal

from stock_scanner.portfolio.money import (
    MONEY_DECIMALS,
    PER_SHARE_DECIMALS,
    plain_number,
    rounded_decimal,
)
from stock_scanner.portfolio.splits import AdjustedTransaction
from stock_scanner.portfolio.texts import split_ratio_text, split_text
from stock_scanner.portfolio.view import PortfolioView, PositionView

TRANSACTIONS_FILE = "transactions.csv"
POSITIONS_FILE = "positions.csv"

TRANSACTION_COLUMNS = [
    "id",
    "ticker",
    "kind",
    "date",
    "price",
    "shares",
    "fees",
    "note",
    "recorded_at",
    "changed_at",
    "split_adjusted_shares",
    "split_adjusted_price",
    "applied_splits",
]
POSITION_COLUMNS = [
    "ticker",
    "name",
    "status",
    "opened_on",
    "closed_on",
    "days_held",
    "shares",
    "average_cost",
    "cost_basis",
    "price",
    "price_date",
    "value",
    "unrealised",
    "unrealised_percent",
    "total_cost",
    "total_proceeds",
    "realised",
    "realised_percent",
    "index",
    "index_paid_out",
    "index_value",
    "index_result",
    "index_return_percent",
    "difference_to_index",
    "remarks",
]


def transactions_csv(entries: Iterable[AdjustedTransaction], share_decimals: int) -> str:
    """Return every transaction as typed, and its shares and price after later splits."""
    rows = [
        [
            entry.transaction.id,
            entry.transaction.ticker,
            entry.transaction.kind,
            entry.transaction.day.isoformat(),
            plain_number(entry.transaction.price),
            plain_number(entry.transaction.shares),
            plain_number(entry.transaction.fees),
            entry.transaction.note,
            entry.transaction.created_at.isoformat(timespec="seconds"),
            entry.transaction.changed_at.isoformat(timespec="seconds"),
            plain_number(rounded_decimal(entry.shares, share_decimals)),
            plain_number(rounded_decimal(entry.price, share_decimals)),
            "; ".join(
                f"{split.day} {split_ratio_text(split.ratio)}"
                for split in entry.splits
                if split.is_applied
            ),
        ]
        for entry in entries
    ]
    return _to_csv(TRANSACTION_COLUMNS, rows)


def positions_csv(view: PortfolioView, benchmark: str, share_decimals: int) -> str:
    """Return the open positions, then the closed ones, then stocks whose records do not add up."""
    rows = [
        _position_row(entry, benchmark, share_decimals)
        for entry in (*view.open_positions, *view.closed_positions)
    ]
    blank = [""] * (len(POSITION_COLUMNS) - 4)
    rows += [[entry.ticker, "", "not known", *blank, entry.problem] for entry in view.broken]
    return _to_csv(POSITION_COLUMNS, rows)


def _position_row(entry: PositionView, benchmark: str, share_decimals: int) -> list[object]:
    position, valuation, index = entry.position, entry.figures.valuation, entry.figures.index
    figures = index.figures
    splits = [split_text(split) for split in position.splits]
    remarks = [*splits, *entry.notices, *([index.problem] if index.problem else [])]
    return [
        position.ticker,
        entry.name,
        "open" if position.is_open else "closed",
        position.opened_on.isoformat(),
        _day(position.closed_on),
        entry.days_held,
        plain_number(rounded_decimal(position.shares, share_decimals)),
        _number(position.average_cost, PER_SHARE_DECIMALS),
        _number(position.cost_basis),
        "" if valuation is None else plain_number(valuation.price),
        "" if valuation is None else _day(valuation.day),
        _number(valuation and valuation.value),
        _number(valuation and valuation.unrealised),
        _percent(valuation and valuation.unrealised_return),
        _number(position.total_cost),
        _number(position.total_proceeds),
        _number(position.realised),
        _percent(position.realised_return),
        benchmark,
        _number(figures and figures.paid_out),
        _number(figures and figures.value),
        _number(figures and figures.result),
        _percent(index.plain_return),
        _number(index.difference),
        " ".join(remarks),
    ]


def _day(day: date | None) -> str:
    return "" if day is None else day.isoformat()


def _number(value: Decimal | None, decimals: int = MONEY_DECIMALS) -> str:
    return "" if value is None else f"{rounded_decimal(value, decimals):f}"


def _percent(fraction: Decimal | None) -> str:
    return "" if fraction is None else _number(100 * fraction)


def _to_csv(columns: Sequence[str], rows: Iterable[Sequence[object]]) -> str:
    text = io.StringIO()
    writer = csv.writer(text, lineterminator="\n")
    writer.writerow(columns)
    writer.writerows(rows)
    return text.getvalue()
