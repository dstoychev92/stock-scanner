"""Company profiles from Yahoo Finance.

Beside `stock_scanner/prices/yfinance_provider.py` the only module that uses yfinance.
"""

import logging
import math
import time
from collections.abc import Callable, Mapping

import yfinance
from yfinance.exceptions import YFRateLimitError

from stock_scanner.company.profile_provider import CompanyProfile
from stock_scanner.company.provider import (
    CompanyDataError,
    NoCompanyDataError,
    RateLimitedError,
    TemporaryCompanyDataError,
)
from stock_scanner.config import ProfileSettings, YFinanceSettings
from stock_scanner.prices.yfinance_provider import (
    YFINANCE_LOCK,
    configure_yfinance,
    to_yahoo_symbol,
)

_NOT_FOUND = 404
_USD = "USD"

logger = logging.getLogger(__name__)


class YahooProfileProvider:
    """Company profile provider backed by the unofficial yfinance package."""

    def __init__(
        self,
        settings: ProfileSettings,
        yfinance_settings: YFinanceSettings,
        *,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        """Configure yfinance; nothing is requested yet.

        Args:
            settings: The pause between requests, and the retries.
            yfinance_settings: The settings that every use of yfinance shares.
            clock: Returns a time in seconds.
            sleep: Called with the seconds to wait.
        """
        self._settings = settings
        self._clock = clock
        self._sleep = sleep
        self._next_at: float | None = None
        configure_yfinance(yfinance_settings)

    def fetch_profile(self, ticker: str, *, retry: bool = True) -> CompanyProfile:
        """Fetch the profile of one company (see `CompanyProfileProvider`)."""
        max_attempts = self._settings.retry.max_attempts if retry else 1
        attempt = 1
        while True:
            self._wait_for_turn()
            try:
                return _to_profile(self._get_info(ticker))
            except (RateLimitedError, TemporaryCompanyDataError) as error:
                if attempt == max_attempts:
                    raise
                delay = self._settings.retry.delay_before_retry(attempt)
                logger.warning("%s: retry %d in %.0f s: %s", ticker, attempt, delay, error)
                self._sleep(delay)
            attempt += 1

    def _wait_for_turn(self) -> None:
        """Wait until the pause after the last request is over."""
        if self._next_at is not None:
            wait = self._next_at - self._clock()
            if wait > 0:
                self._sleep(wait)

    def _get_info(self, ticker: str) -> Mapping[str, object]:
        """Return everything that Yahoo says about a ticker, as yfinance names it."""
        try:
            with YFINANCE_LOCK:
                # A new object for every attempt, because it remembers that it has asked.
                info = yfinance.Ticker(to_yahoo_symbol(ticker)).info
        except Exception as error:
            raise _translated(error) from error
        finally:
            self._next_at = self._clock() + self._settings.delay_seconds
        # Some unknown tickers get an answer in which nearly everything is missing.
        if not info or not info.get("quoteType"):
            raise NoCompanyDataError("Yahoo does not know this ticker")
        return info


def _translated(error: Exception) -> CompanyDataError:
    """Return an error of yfinance, or of the HTTP library below it, as one of ours."""
    if isinstance(error, YFRateLimitError):
        return RateLimitedError("Yahoo refuses more requests for now")
    status = getattr(getattr(error, "response", None), "status_code", None)
    if status == _NOT_FOUND:
        return NoCompanyDataError("Yahoo does not know this ticker")
    if status:
        return TemporaryCompanyDataError(f"Yahoo answered with status {status}")
    return TemporaryCompanyDataError(f"the request to Yahoo failed ({type(error).__name__})")


def _to_profile(info: Mapping[str, object]) -> CompanyProfile:
    employees = _positive(info.get("fullTimeEmployees"))
    return CompanyProfile(
        name=_text(info.get("longName")) or _text(info.get("shortName")),
        description=_text(info.get("longBusinessSummary")),
        sector=_text(info.get("sector")),
        industry=_text(info.get("industry")),
        country=_text(info.get("country")),
        employees=None if employees is None else int(employees),
        # In the currency of the listing.
        market_value=_positive(info.get("marketCap")) if info.get("currency") == _USD else None,
        website=_text(info.get("website")),
    )


def _text(value: object) -> str | None:
    """Return a text without surrounding space, and an empty one or anything else as missing."""
    return (value.strip() or None) if isinstance(value, str) else None


def _positive(value: object) -> float | None:
    """Return a number above zero as it is and anything else as missing."""
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    return value if math.isfinite(value) and value > 0 else None
