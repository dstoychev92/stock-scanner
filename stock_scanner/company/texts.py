"""What the user is told about the company data: what is missing, and why a download failed."""

import math
from collections.abc import Iterable

from stock_scanner.company.enrich import EnrichReport
from stock_scanner.company.finnhub_provider import CALLS_PER_STOCK
from stock_scanner.company.overview import FiguresCoverage
from stock_scanner.company.provider import NewsGap
from stock_scanner.company.refresh import RefreshReport
from stock_scanner.config import CompanySettings

_HOUR = 60
# Durations are estimates, so they are given in steps of this many minutes.
_STEP = 5
_CUT_OFF = "the source cuts off its answer for a day with a lot of news"


def figures_notice(
    coverage: FiguresCoverage, key_problem: str | None, settings: CompanySettings
) -> str | None:
    """Return what is missing among the company figures and what a scan will do about it.

    None if nothing is. Stocks whose last download failed do not count: for some the
    provider never has figures, and a notice that never goes away is not read.

    Args:
        coverage: What is stored about the preset.
        key_problem: Why there is no key; None if there is one.
        settings: The limits of the download.
    """
    if key_problem is not None:
        return (
            f"Company figures, earnings dates and news cannot be downloaded. {key_problem}. "
            "Until then, Run scan updates the prices and the timing ratings, and uses the "
            "company figures that are stored already."
        )
    waiting = coverage.due - len(coverage.failures)
    if waiting <= 0:
        return None
    if coverage.with_figures == 0:
        missing = (
            "There are no company figures yet, so all buy ratings are timing-only. Run scan "
            f"stores the new ratings first and then downloads the figures of {waiting:,} stocks"
        )
    else:
        missing = (
            f"Company figures are missing or at least {settings.refresh_after_days} days old for "
            f"{waiting:,} of {coverage.members:,} stocks. Run scan stores the new ratings first "
            "and then downloads these figures"
        )
    return (
        f"{missing}, which takes {_duration(waiting, settings)}. The first download of all "
        f"stocks takes {_duration(coverage.members, settings)}."
    )


def no_key_text(problem: str) -> str:
    """Return the notice of a run that could not download any company data."""
    return f"Company figures, earnings dates and news were not downloaded. {problem}."


def enrich_notice(report: EnrichReport) -> str | None:
    """Return what went wrong when earnings dates and news were downloaded; None if nothing."""
    if report.abort_reason is not None:
        return (
            "The download of earnings dates and news stopped early, and company figures were not "
            f"asked for. Reason: {report.abort_reason}."
        )
    parts = []
    if report.calendar_error is not None:
        parts.append(
            "The earnings calendar could not be downloaded, so earnings dates may be missing or "
            f"out of date. Reason: {report.calendar_error}."
        )
    if report.failed:
        parts.append(
            f"Earnings dates or news could not be downloaded for {len(report.failed)} of the "
            f"{len(report.tickers)} top stocks."
        )
    busy = [ticker for ticker, gap in report.news_gaps.items() if gap.incomplete_days]
    if busy:
        parts.append(
            f"Some news of these top stocks may be missing, because {_CUT_OFF}: {_listed(busy)}."
        )
    cut_short = [
        ticker for ticker, gap in report.news_gaps.items() if gap.complete_from is not None
    ]
    if cut_short:
        parts.append(
            f"The older news of these top stocks is missing or incomplete: {_listed(cut_short)}."
        )
    return " ".join(parts) or None


def news_gap_text(gap: NewsGap) -> str:
    """Return what may be missing in the news of a stock and why, a sentence for each case."""
    parts = []
    if gap.incomplete_days:
        days = _listed(map(str, gap.incomplete_days))
        parts.append(f"Some news of {days} may be missing: {_CUT_OFF}.")
    if gap.complete_from is not None:
        parts.append(
            f"News before {gap.complete_from:%Y-%m-%d %H:%M} UTC is missing or incomplete: "
            f"{gap.reason}."
        )
    return " ".join(parts)


def refresh_notice(report: RefreshReport, what: str = "company figures") -> str | None:
    """Return why a download of company figures or profiles did not finish; None if it did.

    Single stocks without them are no reason: their ratings are marked as timing-only, and the
    details of a stock say that its profile is missing.
    """
    if report.abort_reason is not None:
        return (
            f"The download of {what} stopped early, after {report.fetched:,} stocks. "
            f"Reason: {report.abort_reason}. The next scan goes on from there."
        )
    if report.unsuccessful:
        return f"No {what} could be downloaded for any of the {report.requested:,} stocks."
    return None


def profiles_failed_text(reason: str) -> str:
    """Return the notice of a run in which the download of company profiles broke down."""
    return f"The download of company profiles failed. Reason: {reason}."


COMPANY_TITLE = "Company"
PROFILE_SOURCE_TEXT = (
    "From the company profile at Yahoo Finance. The sector of a stock in an index list is the one "
    "that the ratings use."
)
UNKNOWN_FACT_TEXT = "Not known"
NO_DESCRIPTION_TEXT = "The company profile has no description of the business."


def no_profile_text(failure: str | None) -> str:
    """Return that no profile is stored, and why the last download failed if it did."""
    text = "No description of this company is stored yet."
    if failure is None:
        return f"{text} A scan run or a check of the stock downloads it."
    return f"{text} The last download failed. Reason: {failure}."


def _listed(names: Iterable[str]) -> str:
    """Return names in order as they stand in a sentence: `a, b and c`."""
    *others, last = sorted(names)
    return f"{', '.join(others)} and {last}" if others else last


def _duration(stocks: int, settings: CompanySettings) -> str:
    """Return how long the download of some stocks takes at the provider's rate limit."""
    minutes = stocks * CALLS_PER_STOCK / settings.finnhub.calls_per_minute
    if minutes <= _STEP:
        return f"less than {_STEP} minutes"
    steps = _STEP * math.ceil(minutes / _STEP)
    if steps < _HOUR - _STEP:
        return f"about {steps} minutes"
    hours = round(steps / _HOUR)
    return "about an hour" if hours == 1 else f"about {hours} hours"
