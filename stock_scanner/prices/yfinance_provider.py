"""Daily prices from Yahoo Finance.

Beside this module, only `stock_scanner/company/yahoo_profile.py` uses yfinance. It shares the
ticker form, the configuration and the lock defined here.

`yfinance.download` never raises when a ticker fails. It returns no rows for the
ticker and writes the reason to its log, as `['AAA', 'BBB']: SomeError('text')`.
This holds for rate limits and network errors too, so the reasons are read from
that log.
"""

import ast
import logging
import re
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from datetime import UTC, date, datetime, timedelta
from threading import Lock

import pandas as pd
import yfinance
from yfinance.data import YfData

from stock_scanner.config import YFinanceSettings
from stock_scanner.prices.provider import BAR_COLUMNS, PriceBatch, PriceProviderError, Quote

_YF_COLUMNS = {
    "Open": "open",
    "High": "high",
    "Low": "low",
    "Close": "close",
    "Adj Close": "adj_close",
    "Volume": "volume",
    "Dividends": "dividend",
    "Stock Splits": "split_ratio",
}
_ACTION_COLUMNS = ["dividend", "split_ratio"]
_NO_DATA = "no data returned"

_ERROR_LINE = re.compile(r"(?P<symbols>\[.*?\]): (?P<reason>.+)", re.DOTALL)
# Yahoo answered, but has nothing for this ticker. Any other error means that the
# request itself did not get through.
_MISSING_TICKER_ERRORS = ("YFTzMissingError", "YFPricesMissingError")

# yfinance keeps its session, caches and log for the whole process, and `configure_yfinance`
# replaces the caches. So one thread uses it at a time: a check on demand can run while the
# pipeline downloads company profiles. Held for single requests, never during a pause.
YFINANCE_LOCK = Lock()

logger = logging.getLogger(__name__)
_yf_logger = logging.getLogger("yfinance")


def to_yahoo_symbol(ticker: str) -> str:
    """Convert a canonical ticker to Yahoo's form: `BRK.B` becomes `BRK-B`."""
    return ticker.replace(".", "-")


def from_yahoo_symbol(symbol: str) -> str:
    """Convert a Yahoo symbol to canonical form: `BRK-B` becomes `BRK.B`."""
    return symbol.replace("-", ".")


def configure_yfinance(settings: YFinanceSettings) -> None:
    """Set yfinance's cache folder, log level and error reporting for the whole process."""
    settings.cache_dir.mkdir(parents=True, exist_ok=True)
    with YFINANCE_LOCK:
        yfinance.set_tz_cache_location(str(settings.cache_dir))
        # Otherwise a network error is logged as "possibly delisted".
        yfinance.config.debug.hide_exceptions = False
        # At DEBUG level yfinance stops downloading in parallel.
        _yf_logger.setLevel(logging.WARNING)


class YFinanceProvider:
    """Price provider backed by the unofficial yfinance package."""

    def __init__(self, settings: YFinanceSettings) -> None:
        """Configure yfinance."""
        self._settings = settings
        configure_yfinance(settings)

    def fetch_daily(self, tickers: Sequence[str], start: date, end: date) -> PriceBatch:
        """Fetch daily bars for all tickers in one yfinance call (see `PriceProvider`)."""
        with YFINANCE_LOCK, _captured_errors() as errors:
            # yfinance remembers answers for past date ranges, failed ones included,
            # which would make a retry pointless.
            YfData.cache_get.cache_clear()
            try:
                table = yfinance.download(
                    [to_yahoo_symbol(ticker) for ticker in tickers],
                    start=start.isoformat(),
                    end=(end + timedelta(days=1)).isoformat(),  # exclusive in yfinance
                    auto_adjust=False,
                    actions=True,
                    group_by="ticker",
                    threads=self._settings.threads,
                    timeout=self._settings.timeout_seconds,
                    progress=False,
                )
            except Exception as error:
                raise PriceProviderError(f"{type(error).__name__}: {error}") from error
        bars = _split_by_ticker(table, tickers)
        missing = {ticker: errors.get(ticker, _NO_DATA) for ticker in tickers if ticker not in bars}
        if not bars:
            request_errors = [
                reason
                for reason in missing.values()
                if reason != _NO_DATA and not reason.startswith(_MISSING_TICKER_ERRORS)
            ]
            if request_errors:
                raise PriceProviderError(request_errors[0])
        return PriceBatch(bars=bars, errors=missing)

    def fetch_quote(self, ticker: str) -> Quote:
        """Fetch the latest price from the header of Yahoo's price data (see `PriceProvider`)."""
        with YFINANCE_LOCK, _captured_errors() as errors:
            YfData.cache_get.cache_clear()
            try:
                header = yfinance.Ticker(to_yahoo_symbol(ticker)).get_history_metadata()
            except Exception as error:
                raise PriceProviderError(f"{type(error).__name__}: {error}") from error
        price, moment = header.get("regularMarketPrice"), header.get("regularMarketTime")
        if price is None or moment is None:
            raise PriceProviderError(errors.get(ticker, _NO_DATA))
        # yfinance turns Yahoo's seconds since 1970 into a time, but not in every version.
        time = moment if isinstance(moment, datetime) else datetime.fromtimestamp(moment, UTC)
        return Quote(float(price), pd.Timestamp(time).to_pydatetime().astimezone(UTC))


class _ErrorCollector(logging.Handler):
    """Collects the per-ticker reasons that yfinance logs."""

    def __init__(self) -> None:
        super().__init__()
        self.errors: dict[str, str] = {}

    def emit(self, record: logging.LogRecord) -> None:
        match = _ERROR_LINE.fullmatch(record.getMessage())
        if match:
            for symbol in ast.literal_eval(match["symbols"]):
                self.errors[from_yahoo_symbol(symbol)] = match["reason"]


@contextmanager
def _captured_errors() -> Iterator[dict[str, str]]:
    """Collect yfinance's log messages instead of printing them."""
    collector = _ErrorCollector()
    propagate = _yf_logger.propagate
    _yf_logger.addHandler(collector)
    _yf_logger.propagate = False
    try:
        yield collector.errors
    finally:
        _yf_logger.propagate = propagate
        _yf_logger.removeHandler(collector)


def _split_by_ticker(table: pd.DataFrame | None, tickers: Sequence[str]) -> dict[str, pd.DataFrame]:
    """Split yfinance's wide table into one normalised frame per ticker with data."""
    if table is None or table.empty:
        return {}
    available = set(table.columns.get_level_values(0))
    bars = {
        ticker: _normalise(table[to_yahoo_symbol(ticker)])
        for ticker in tickers
        if to_yahoo_symbol(ticker) in available
    }
    unfinished = [
        ticker
        for ticker in bars
        if table[to_yahoo_symbol(ticker)]["Open"].notna().sum() > len(bars[ticker])
    ]
    if unfinished:
        logger.warning(
            "Yahoo sent bars without a close for %d tickers, for example %s; they were skipped",
            len(unfinished),
            unfinished[0],
        )
    return {ticker: frame for ticker, frame in bars.items() if not frame.empty}


def _normalise(raw: pd.DataFrame) -> pd.DataFrame:
    """Convert one ticker's columns to the provider interface."""
    frame = raw.rename(columns=_YF_COLUMNS).reindex(columns=BAR_COLUMNS)
    # The wide table has a row for every date that any ticker traded on. Yahoo also
    # sends the newest session without a close for some hours; that bar is unusable.
    frame = frame.dropna(subset=["close", "adj_close"])
    frame[_ACTION_COLUMNS] = frame[_ACTION_COLUMNS].fillna(0.0)
    frame.index = pd.DatetimeIndex(frame.index, name="date").normalize()
    frame.columns.name = None
    return frame.astype(float)
