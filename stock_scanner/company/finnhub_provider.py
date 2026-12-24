"""Company data from Finnhub. The only module that talks to it.

The key is sent in a header, never in an address, and no error message quotes a request.
"""

import logging
import math
import time
from collections import defaultdict
from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager
from datetime import UTC, date, datetime, timedelta
from typing import Any

import requests

from stock_scanner.company.provider import (
    AccessDeniedError,
    CompanyDataError,
    CompanyNews,
    EarningsDate,
    EarningsSurprise,
    Fundamentals,
    KeyRefusedError,
    NewsGap,
    NewsItem,
    NoCompanyDataError,
    RateLimitedError,
    SeriesPoint,
    TemporaryCompanyDataError,
)
from stock_scanner.company.rate_limit import WINDOW_SECONDS, RateLimiter
from stock_scanner.config import FinnhubSettings
from stock_scanner.universe import canonical_ticker

KEY_NAME = "FINNHUB_API_KEY"
# How many requests `fetch_fundamentals` sends for one stock.
CALLS_PER_STOCK = 2

_KEY_HEADER = "X-Finnhub-Token"
_REMAINING_HEADER = "X-Ratelimit-Remaining"
_RESET_HEADER = "X-Ratelimit-Reset"

# Parsed JSON of an answer that nobody has checked yet: read it inside `_reading`.
Json = dict[str, Any] | list[dict[str, Any]]

logger = logging.getLogger(__name__)


class FinnhubProvider:
    """Company data provider backed by Finnhub's free plan."""

    def __init__(
        self,
        settings: FinnhubSettings,
        key: str,
        *,
        session: requests.Session | None = None,
        clock: Callable[[], float] = time.time,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        """Prepare the session; nothing is requested yet.

        Args:
            settings: Address, limits and retries.
            key: The API key.
            session: Sends the requests; a new one if omitted.
            clock: Returns the time in seconds since 1970.
            sleep: Called with the seconds to wait between calls.
        """
        self._settings = settings
        self._session = requests.Session() if session is None else session
        self._session.headers[_KEY_HEADER] = key
        self._clock = clock
        self._sleep = sleep
        self._limiter = RateLimiter(settings.calls_per_minute, clock=clock, sleep=sleep)
        self._share_classes: dict[str, list[str]] = defaultdict(list)
        for ticker, listed_as in settings.calendar_symbols.items():
            self._share_classes[listed_as].append(ticker)

    def fetch_fundamentals(self, ticker: str, *, retry: bool = True) -> Fundamentals:
        """Fetch the metric document and the earnings surprises (see `CompanyDataProvider`)."""
        document = self._get("/stock/metric", {"symbol": ticker, "metric": "all"}, retry=retry)
        with _reading():
            metrics = {name: _number(value) for name, value in (document["metric"] or {}).items()}
            series = document["series"] or {}
            annual = _series(series.get("annual"))
            quarterly = _series(series.get("quarterly"))
        if not (metrics or annual or quarterly):
            raise NoCompanyDataError("Finnhub has no figures for this ticker")
        reports = self._get("/stock/earnings", {"symbol": ticker}, retry=retry)
        with _reading():
            surprises = [
                EarningsSurprise(
                    period=date.fromisoformat(report["period"]),
                    actual=_number(report.get("actual")),
                    estimate=_number(report.get("estimate")),
                    percent=_number(report.get("surprisePercent")),
                )
                for report in reports or []
            ]
        surprises.sort(key=lambda surprise: surprise.period, reverse=True)
        return Fundamentals(metrics, annual, quarterly, surprises)

    def fetch_earnings_dates(
        self, start: date, end: date, ticker: str | None = None
    ) -> list[EarningsDate]:
        """Fetch the earnings calendar (see `CompanyDataProvider`)."""
        parameters = {"from": start.isoformat(), "to": end.isoformat()}
        if ticker is not None:
            parameters["symbol"] = ticker
        document = self._get("/calendar/earnings", parameters)
        with _reading():
            entries = document["earningsCalendar"] or []
            dates = [
                earnings
                for entry in entries
                for earnings in _earnings_dates(entry, self._tickers_of(entry, ticker))
            ]
        if len(entries) >= self._settings.calendar_max_entries:
            if start < end:
                middle = start + (end - start) // 2
                return [
                    *self.fetch_earnings_dates(start, middle, ticker),
                    *self.fetch_earnings_dates(middle + timedelta(days=1), end, ticker),
                ]
            logger.warning("The earnings calendar of %s is probably incomplete", start)
        return sorted(dates, key=lambda earnings: (earnings.date, earnings.ticker))

    def fetch_news(self, ticker: str, start: date, end: date) -> CompanyNews:
        """Fetch the news of one company (see `CompanyDataProvider`).

        Finnhub cuts long answers off and leaves out the oldest items; for the largest companies
        one answer covers less than a week. An answer of at least `news_full_answer` items counts
        as cut off. That is less than the most that Finnhub sends, because cut-off answers were
        seen with slightly fewer. After such an answer the older days are asked for, beginning
        with the day of the oldest item, because that day can be incomplete. If one day alone
        fills an answer, its older items cannot be had; it is reported and the walk goes on with
        the day before. What was received is kept if a later request fails or after
        `news_max_calls` answers.
        """
        full_answer = self._settings.news_full_answer
        items: dict[int, NewsItem] = {}
        full_days: list[date] = []
        reason = None
        last_day = end
        calls = 0
        while last_day >= start:
            if calls == self._settings.news_max_calls:
                reason = (
                    "the source cuts long answers off, and there is more news than "
                    f"{calls} answers hold"
                )
                break
            calls += 1
            try:
                answer = self._news(ticker, start, last_day)
            except CompanyDataError as error:
                if not items:
                    raise
                reason = str(error)
                break
            items.update((item.provider_id, item) for item in answer)
            if len(answer) < full_answer:
                break
            oldest_day = min(item.published_at for item in answer).date()
            if oldest_day >= last_day:
                full_days.append(last_day)
                oldest_day = last_day - timedelta(days=1)
            last_day = oldest_day
        newest_first = sorted(items.values(), key=lambda item: item.published_at, reverse=True)
        if reason is None and not full_days:
            return CompanyNews(newest_first)
        gap = NewsGap(
            incomplete_days=tuple(sorted(full_days)),
            complete_from=None if reason is None else newest_first[-1].published_at,
            reason=reason,
        )
        logger.warning("%s: the news is incomplete, %s", ticker, gap)
        return CompanyNews(newest_first, gap)

    def _news(self, ticker: str, start: date, end: date) -> list[NewsItem]:
        """Return one answer to a request for news."""
        entries = self._get(
            "/company-news", {"symbol": ticker, "from": start.isoformat(), "to": end.isoformat()}
        )
        with _reading():
            return [
                NewsItem(
                    provider_id=int(entry["id"]),
                    published_at=datetime.fromtimestamp(entry["datetime"], UTC),
                    headline=entry.get("headline") or "",
                    source=entry.get("source") or "",
                    summary=entry.get("summary") or "",
                    url=entry.get("url") or "",
                    category=entry.get("category") or "",
                )
                for entry in entries or []
            ]

    def _tickers_of(self, entry: Mapping[str, Any], asked: str | None) -> list[str]:
        """Return the tickers that a calendar entry is about.

        Asked for one share class, Finnhub answers with the symbol of another one.
        """
        if asked is not None:
            return [asked]
        listed_as = canonical_ticker(entry["symbol"])
        return [listed_as, *self._share_classes.get(listed_as, [])]

    # Requests

    def _get(self, path: str, parameters: Mapping[str, str], *, retry: bool = True) -> Json:
        """Return the JSON answer to a request, trying again after a temporary failure."""
        max_attempts = self._settings.retry.max_attempts if retry else 1
        attempt = 1
        while True:
            self._limiter.acquire()
            try:
                return self._get_once(path, parameters)
            except (RateLimitedError, TemporaryCompanyDataError) as error:
                if attempt == max_attempts:
                    raise
                delay = self._settings.retry.delay_before_retry(attempt)
                logger.warning("%s: retry %d in at least %.0f s: %s", path, attempt, delay, error)
                self._sleep(delay)
            attempt += 1

    def _get_once(self, path: str, parameters: Mapping[str, str]) -> Json:
        """Send one request and return its JSON answer.

        Reasons name only the kind of a network error: its text is not under our control.
        """
        try:
            response = self._session.get(
                self._settings.base_url + path,
                params=parameters,
                timeout=self._settings.timeout_seconds,
                # The key header would be sent along to wherever a redirect points.
                allow_redirects=False,
            )
        except requests.RequestException as error:
            raise TemporaryCompanyDataError(f"network error ({type(error).__name__})") from None
        self._note_limit(response)
        status = response.status_code
        if status == requests.codes.unauthorized:
            raise KeyRefusedError(f"Finnhub refused the key. Check {KEY_NAME} in the file .env")
        if status == requests.codes.forbidden:
            raise AccessDeniedError("Finnhub's plan does not cover this request")
        if status == requests.codes.not_found:
            raise NoCompanyDataError("Finnhub does not know this ticker")
        if status == requests.codes.too_many_requests:
            raise RateLimitedError("Finnhub's limit of calls per minute is reached")
        if status != requests.codes.ok:
            raise TemporaryCompanyDataError(f"Finnhub answered with status {status}")
        try:
            return response.json()
        except requests.JSONDecodeError:
            raise TemporaryCompanyDataError("Finnhub's answer is not JSON") from None

    def _note_limit(self, response: requests.Response) -> None:
        """Hold further calls back if the answer says that none are left in this minute."""
        refused = response.status_code == requests.codes.too_many_requests
        if refused or response.headers.get(_REMAINING_HEADER) == "0":
            reset = response.headers.get(_RESET_HEADER, "")
            self._limiter.block_until(
                float(reset) if reset.isdecimal() else self._clock() + WINDOW_SECONDS
            )


@contextmanager
def _reading() -> Iterator[None]:
    """Turn the errors of reading an answer with an unexpected shape into ours."""
    try:
        yield
    except (LookupError, TypeError, ValueError, AttributeError):
        raise TemporaryCompanyDataError("Finnhub's answer has an unexpected shape") from None


def _number(value: object) -> float | None:
    """Return a finite number as it is and anything else as missing."""
    if isinstance(value, bool) or not isinstance(value, int | float) or not math.isfinite(value):
        return None
    return value


def _series(document: Mapping[str, Any] | None) -> dict[str, list[SeriesPoint]]:
    """Read the series of one kind, newest period first."""
    return {
        name: sorted(
            (
                SeriesPoint(date.fromisoformat(point["period"]), _number(point.get("v")))
                for point in points or []
            ),
            key=lambda point: point.period,
            reverse=True,
        )
        for name, points in (document or {}).items()
    }


def _earnings_dates(entry: Mapping[str, Any], tickers: list[str]) -> list[EarningsDate]:
    return [
        EarningsDate(
            ticker=ticker,
            date=date.fromisoformat(entry["date"]),
            hour=entry.get("hour") or None,
            quarter=entry.get("quarter"),
            year=entry.get("year"),
            eps_estimate=_number(entry.get("epsEstimate")),
            revenue_estimate=_number(entry.get("revenueEstimate")),
        )
        for ticker in tickers
    ]
