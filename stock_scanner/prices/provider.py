"""The interface every daily price source implements."""

from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Protocol

import pandas as pd

BAR_COLUMNS = [
    "open",
    "high",
    "low",
    "close",
    "adj_close",
    "volume",
    "dividend",
    "split_ratio",
]


class PriceProviderError(Exception):
    """A whole request failed, for example through a rate limit or a network error."""


@dataclass(frozen=True)
class PriceBatch:
    """Result of one request.

    Attributes:
        bars: Per ticker that returned data, a frame indexed by session date with
            the columns `BAR_COLUMNS`. Prices are not adjusted for dividends;
            `adj_close` is. `dividend` and `split_ratio` are 0.0 on days without one.
        errors: Per ticker that returned nothing, the reason.
    """

    bars: dict[str, pd.DataFrame] = field(default_factory=dict)
    errors: dict[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class Quote:
    """The latest price of a stock and when it is from. It may be delayed."""

    price: float
    time: datetime


class PriceProvider(Protocol):
    """A source of daily bars and of the latest price."""

    def fetch_daily(self, tickers: Sequence[str], start: date, end: date) -> PriceBatch:
        """Fetch daily bars from `start` to `end`, both inclusive.

        Tickers are canonical (`BRK.B`) in the request and in the result.

        Raises:
            PriceProviderError: If the request as a whole failed.
        """
        ...

    def fetch_quote(self, ticker: str) -> Quote:
        """Fetch the latest price of one ticker in regular trading.

        It is for display only: it may be from a session that is not finished, so it never goes
        into the price cache.

        Raises:
            PriceProviderError: If there is none.
        """
        ...
