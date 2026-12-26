"""The check of stage 9: a sample portfolio that a person can redo with a calculator."""

from decimal import Decimal

from stock_scanner.config import Settings
from stock_scanner.portfolio.money import rounded_decimal
from stock_scanner.portfolio.view import PortfolioView, load_portfolio
from tests.portfolio_helpers import BUY, SATURDAY_NOON, SELL, D, cache, filled_form, record


def cents(value: Decimal | None) -> Decimal:
    assert value is not None
    return rounded_decimal(value)


def sample_portfolio(settings: Settings) -> PortfolioView:
    """Record the sample in a mixed order, and return the portfolio on Saturday 2024-06-15."""
    # ABC split 4 for 1 on 2024-03-01. The cached closes are in new shares: 100 on 10 January was
    # a price of 400 on that day. The close of Friday 14 June is the current price.
    cache(
        settings,
        "ABC",
        {"2024-01-10": 100.0, "2024-02-12": 110.0, "2024-03-01": 115.0, "2024-04-15": 120.0}
        | {"2024-06-03": 130.0, "2024-06-14": 125.4},
        splits={"2024-03-01": 4.0},
    )
    cache(settings, "XYZ", {"2024-02-12": 50.0, "2024-05-06": 47.25, "2024-06-14": 40.0})
    cache(
        settings,
        "SPY",
        {"2024-01-10": 400.0, "2024-02-12": 450.0, "2024-03-01": 460.0, "2024-04-15": 480.0}
        | {"2024-05-06": 500.0, "2024-06-03": 500.0, "2024-06-14": 540.0},
    )
    for ticker, kind, form in (
        ("ABC", BUY, filled_form("2024-04-15", "120", "40", "6")),
        ("XYZ", BUY, filled_form("2024-02-12", "50", "30", "2.50")),
        ("ABC", BUY, filled_form("2024-01-10", "400", "10", "5")),
        ("ABC", BUY, filled_form("2024-02-12", "440", "5", "5")),
        ("ABC", SELL, filled_form("2024-06-03", "130", "25", "4.50")),
        ("XYZ", SELL, filled_form("2024-05-06", "47.25", "30", "2.50")),
    ):
        record(settings, ticker, kind, form)
    return load_portfolio(settings, SATURDAY_NOON)


def test_the_hand_calculation(small: Settings) -> None:
    view = sample_portfolio(small)
    (abc,), (xyz,) = view.open_positions, view.closed_positions

    # ABC, step by step. All shares are new shares, after the split 4 for 1.
    steps = [
        (step.entry.shares, step.entry.price, step.shares, step.cost, step.average_cost)
        for step in abc.position.movements
    ]
    assert steps == [
        # 10 old shares at 400 are 40 new ones at 100.
        # Cost: 10 x 400 + 5 = 4,005.00. Average: 4,005 / 40 = 100.125.
        (D(40), D(100), D(40), D("4005.00"), D("100.125")),
        # 5 old shares at 440 are 20 new ones at 110. Cost: 5 x 440 + 5 = 2,205.00.
        # Together 60 shares for 4,005 + 2,205 = 6,210.00. Average: 6,210 / 60 = 103.50.
        (D(20), D(110), D(60), D("6210.00"), D("103.50")),
        # After the split: 40 shares at 120. Cost: 40 x 120 + 6 = 4,806.00.
        # Together 100 shares for 6,210 + 4,806 = 11,016.00. Average: 110.16.
        (D(40), D(120), D(100), D("11016.00"), D("110.16")),
        # 25 are sold. They cost 25 x 110.16 = 2,754.00.
        # Left: 75 shares for 11,016 - 2,754 = 8,262.00. The average stays 110.16.
        (D(25), D(130), D(75), D("8262.00"), D("110.16")),
    ]
    sale = abc.position.sales[0]
    # Received: 25 x 130 - 4.50 = 3,245.50. Profit: 3,245.50 - 2,754.00 = 491.50.
    assert sale.transaction.money == D("3245.50")
    assert sale.sold_cost == D("2754.00")
    assert abc.position.realised == D("491.50")
    # The current price is 125.40. Value: 75 x 125.40 = 9,405.00.
    # Unrealised: 9,405 - 8,262 = 1,143.00, which is 1,143 / 8,262 = 13.83%.
    valuation = abc.figures.valuation
    assert valuation is not None
    assert (valuation.price, valuation.value) == (D("125.4"), D("9405.0"))
    assert valuation.unrealised == D("1143.0")
    assert cents(100 * valuation.unrealised_return) == D("13.83")
    # From 10 January to 15 June: 21 + 29 + 31 + 30 + 31 + 15 = 157 days.
    assert abc.days_held == 157

    # XYZ. Cost: 30 x 50 + 2.50 = 1,502.50. Received: 30 x 47.25 - 2.50 = 1,415.00.
    # Loss: 1,415.00 - 1,502.50 = -87.50, which is -5.82%.
    assert xyz.position.total_cost == D("1502.50")
    assert xyz.position.total_proceeds == D("1415.00")
    assert xyz.position.realised == D("-87.50")
    assert cents(100 * xyz.position.realised_return) == D("-5.82")
    assert xyz.days_held == 84  # 17 + 31 + 30 + 6

    # ABC in the index. Units: 4,005 / 400 = 10.0125, 2,205 / 450 = 4.9 and
    # 4,806 / 480 = 10.0125, together 24.925.
    # The sale was 25 of 100 shares, a quarter: 6.23125 units x 500 = 3,115.625 paid out.
    # Left: 18.69375 units x 540 = 10,094.625.
    # Result: 10,094.625 + 3,115.625 - 11,016 = 2,194.25.
    index = abc.figures.index
    assert index.figures is not None
    assert index.figures.paid_in == D(11016)
    assert index.figures.paid_out == D("3115.625")
    assert index.figures.value == D("10094.625")
    assert index.figures.result == D("2194.25")
    # The position made 491.50 + 1,143.00 = 1,634.50, so 559.75 less than the index.
    assert index.difference == D("-559.75")
    # The index itself: 540 / 400 - 1 = 35%.
    assert index.plain_return == D("0.35")

    # XYZ in the index: 1,502.50 / 450 = 3.33889 units x 500 = 1,669.44 paid out.
    # Result: 1,669.44 - 1,502.50 = 166.94. Difference: -87.50 - 166.94 = -254.44.
    index = xyz.figures.index
    assert index.figures is not None
    assert (cents(index.figures.paid_out), index.figures.value) == (D("1669.44"), 0)
    assert cents(index.figures.result) == D("166.94")
    assert cents(index.difference) == D("-254.44")
    assert cents(100 * index.plain_return) == D("11.11")  # 500 / 450 - 1

    # Totals. Invested: 8,262.00. Value: 9,405.00. Unrealised: 1,143.00.
    # Realised: 491.50 - 87.50 = 404.00.
    totals = view.totals
    assert totals.invested == D("8262.00")
    assert totals.value == D("9405.0")
    assert totals.unrealised == D("1143.0")
    assert totals.realised == D("404.00")
    # Index: 2,194.25 + 166.94 = 2,361.19. Difference: -559.75 - 254.44 = -814.19, which is also
    # the whole result 1,143.00 + 404.00 = 1,547.00 less 2,361.19.
    assert totals.index.figures is not None
    assert cents(totals.index.figures.result) == D("2361.19")
    assert cents(totals.index.difference) == D("-814.19")
    assert (totals.left_out, totals.without_price) == ((), ())
