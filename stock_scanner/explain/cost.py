"""What explanations cost."""

from stock_scanner.config import ExplanationModelSettings
from stock_scanner.explain.provider import Usage

_TOKENS_PER_PRICE = 1_000_000


def usage_cost(usage: Usage, prices: ExplanationModelSettings | None) -> float:
    """Return the cost of some tokens in USD.

    Args:
        usage: The tokens.
        prices: The prices of the model; None for one that costs nothing.
    """
    if prices is None:
        return 0.0
    total = usage.input_tokens * prices.input_price + usage.output_tokens * prices.output_price
    return total / _TOKENS_PER_PRICE


def reaches_limit(spent: float, limit: float, prices: ExplanationModelSettings | None) -> bool:
    """Return whether nothing more may be written on a day. A model that costs nothing always may.

    Args:
        spent: What the day has cost, in USD.
        limit: What it may cost.
        prices: The prices of the model; None for one that costs nothing.
    """
    return prices is not None and spent >= limit
