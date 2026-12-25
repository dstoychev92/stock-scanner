"""How the portfolio holds and writes amounts of money, prices and numbers of shares.

They are `Decimal` everywhere, from what the user typed to the last total, and text in the
database: 0.10 stays 0.10 and a sum of cents is exact. Nothing is rounded on the way. Only what
shows a number rounds it, halves up as everywhere in the app (`numeric.rounded`).
"""

from decimal import ROUND_HALF_UP, Decimal

ZERO = Decimal(0)

MONEY_DECIMALS = 2
# The average cost of a share: a cent is too coarse for it.
PER_SHARE_DECIMALS = 4


def rounded_decimal(value: Decimal, decimals: int = MONEY_DECIMALS) -> Decimal:
    """Round a number: halves go up, for negative numbers down (away from zero)."""
    # Adding zero turns -0.00 into 0.00.
    return value.quantize(Decimal(1).scaleb(-decimals), ROUND_HALF_UP) + 0


def plain_number(value: Decimal) -> str:
    """Write a number in full, without an exponent and without zeros at its end: 10.50 is 10.5."""
    text = f"{value:f}"
    return text.rstrip("0").rstrip(".") if "." in text else text


def cached_price(price: float, digits: int) -> Decimal:
    """Return a price of the cache as the decimal number that the source meant.

    Args:
        price: The price, a binary number that came from one of 32 bits.
        digits: How many digits of it count (`[portfolio] cached_price_digits`).
    """
    return Decimal(f"{price:.{digits}g}")
