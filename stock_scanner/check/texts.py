"""What the user is told about a check on demand, and the names of its parts."""

from datetime import date

from stock_scanner.check.reaction import MissingFigure
from stock_scanner.check.result import CheckOrigin, CheckResult, LatestQuote, StockCheck
from stock_scanner.company.enrich import EnrichReport
from stock_scanner.company.refresh import RefreshReport
from stock_scanner.explain.texts import usd
from stock_scanner.numeric import rounded

CHECK_NAME = "Stock check"
WHAT_HAPPENED_TITLE = "What happened"
PRICE_REACTION_TITLE = "How the price reacted"
WHAT_TO_WATCH_TITLE = "What to watch"
PRICES_NAME = "Prices and signals"
MARKET_NAME = "Market conditions"
STATISTICS_NAME = "Statistics of past cases"
# The columns of the reaction figures. The benchmark goes by its ticker.
NEWS_COUNT_NAME = "News"
FIRST_DAY_NAME = "News session"
STOCK_NAME = "Stock"
DIFFERENCE_NAME = "Difference"

MISSING_TEXTS = {
    MissingFigure.NOT_FINISHED: "not known yet",
    MissingFigure.NO_PRICE: "unknown, a price of the stock is missing",
    MissingFigure.NO_BENCHMARK_PRICE: "unknown, a price of the benchmark is missing",
    MissingFigure.NO_VOLUME: "unknown, too few sessions with a volume",
}
QUOTE_NOTE = "The latest price can be delayed. It is shown only and is not part of the check."
REACTION_NOTE = (
    "A move and the news of the same session only coincided. Several items in one session, or a "
    "move of the whole market, make the cause uncertain."
)
# What an origin means, where the times stand beside it.
ORIGIN_NOTES = {
    CheckOrigin.NEW: "This is a new check.",
    CheckOrigin.CACHED: "This is a stored check. Nothing was downloaded now.",
    CheckOrigin.UNCHANGED: ("Nothing has changed since the text was written, so it still holds."),
}
UNRATED_TEXT = (
    "This stock has no rating, so there is no base rate for it either, and no assessment was "
    "written."
)
NO_NEWS_TEXT = "There is no stored news from this time."
UNKNOWN_SECTOR = "Unknown"

NO_TICKER_TEXT = "Give the ticker of a stock."
NO_SCAN_TEXT = (
    "A check needs the results of a scan and its backtest, and none are stored. Run a scan first."
)
OLD_SCAN_TEXT = (
    "A check needs the results of a scan and its backtest, and the stored ones were made before "
    "the strategy ratings. Run a scan first."
)
SCAN_RUNNING_TEXT = (
    "A scan is running and changes the prices and ratings that a check rests on. Try again when "
    "it has finished or is downloading company profiles, its last step."
)
SWITCHED_OFF_TEXT = (
    "Nothing was written, because the written part is switched off in the settings "
    "([explain] provider)."
)


def following_name(sessions: int) -> str:
    """Return what the move after the news session is called."""
    return "Next session" if sessions == 1 else f"Next {sessions} sessions"


def volume_name(sessions: int) -> str:
    """Return what the volume ratio is called."""
    return f"Volume / {sessions}-day mean"


def not_stored_text(ticker: str) -> str:
    """Return that a stock was not checked yet."""
    return f"No check of {ticker} is stored."


def left_out_text(count: int) -> str | None:
    """Return how many news items of the sessions a check does not use; None if it uses all."""
    if count == 0:
        return None
    items = "1 further item" if count == 1 else f"{count:,} further items"
    return f"These are the newest of each session. {items} of the same sessions were not used."


def unknown_ticker_text(ticker: str, reason: str) -> str:
    """Return that there are no prices for a ticker."""
    return f"There are no prices for {ticker}. Check the ticker. Reason: {reason}."


def no_benchmark_text(benchmark: str, day: date) -> str:
    """Return that the signals cannot be computed for want of the benchmark."""
    return (
        f"There is no price of {benchmark} for {day}, and the signals are compared with it. Try "
        "again later."
    )


def no_peers_text(day: date) -> str:
    """Return that a stock cannot be ranked for want of the prices of the others."""
    return (
        f"The stored prices do not cover the other stocks on {day}, the date of the newest scan, "
        "so this one cannot be ranked among them. Run a scan first."
    )


def old_prices_text(day: date) -> str:
    """Return why a stock without recent prices has no rating."""
    return f"The newest price is from {day}, which is too old"


def prices_failed_text(ticker: str, reason: str) -> str:
    """Return the notice of a check that had to use older prices."""
    return (
        f"The prices of {ticker} could not be updated, so the stored ones are used. "
        f"Reason: {reason}."
    )


def quote_failed_text(reason: str) -> str:
    """Return the notice of a check without a latest price."""
    return f"The latest price could not be downloaded. Reason: {reason}."


def enrich_failed_text(report: EnrichReport) -> str | None:
    """Return the notice about a failed download of the news of one stock; None if it worked."""
    reason = report.abort_reason or next(iter(report.failed.values()), None)
    if reason is None:
        return None
    return (
        "The next earnings date or the news could not be downloaded, so they may be missing or "
        f"out of date. Reason: {reason}."
    )


def figures_failed_text(report: RefreshReport) -> str | None:
    """Return the notice about a failed download of the figures of one stock; None if it worked."""
    reason = report.abort_reason or next(iter(report.failed.values()), None)
    if reason is None:
        return None
    return f"The company figures could not be downloaded. Reason: {reason}."


def profile_failed_text(report: RefreshReport) -> str | None:
    """Return the notice about a failed download of the profile of one stock; None if it worked."""
    reason = report.abort_reason or next(iter(report.failed.values()), None)
    if reason is None:
        return None
    return f"The company profile could not be downloaded. Reason: {reason}."


def no_key_problem_text(problem: str) -> str:
    """Return why nothing was written without a key for the AI model."""
    return f"Nothing was written. {problem}."


def limit_text(spent: float, limit: float) -> str:
    """Return why the cost limit kept a check from being written."""
    return (
        f"Nothing was written, because today's checks have cost {usd(spent)} and the limit per "
        f"day (UTC) is {usd(limit)} ([check] max_cost_per_day_usd)."
    )


def not_answered_text(reason: str) -> str:
    """Return why a model that was asked wrote nothing usable."""
    return f"Nothing could be written: {reason.strip().rstrip('.')}."


def origin_text(result: CheckResult) -> str:
    """Return whether a check is new, and if not, from when it is."""
    checked = f"{result.check.checked_at:%Y-%m-%d %H:%M} UTC"
    match result.origin:
        case CheckOrigin.CACHED:
            return f"Stored check, made on {checked}. Nothing was downloaded."
        case CheckOrigin.UNCHANGED:
            return (
                f"Checked on {checked}. Nothing has changed since "
                f"{result.written_at:%Y-%m-%d %H:%M} UTC, so the text written then still holds."
            )
        case CheckOrigin.NEW:
            return f"Checked on {checked}."


def news_origin_text(check: StockCheck) -> str:
    """Return whether the news and the earnings date are new."""
    if check.news_downloaded:
        return "News and the next earnings date were downloaded for this check."
    return "News and the next earnings date are those stored by earlier runs."


def data_time_texts(check: StockCheck) -> list[str]:
    """Return from when each part of the data is, one sentence each."""
    return [
        f"{PRICES_NAME}: close of {check.as_of}, {rounded(check.close, 2):,.2f}.",
        f"{MARKET_NAME}: {check.scan_date}. {STATISTICS_NAME}: {check.backtest_as_of}.",
        news_origin_text(check),
    ]


def quote_text(quote: LatestQuote, as_of: date) -> str:
    """Return the latest price with its time, and its move if it says something new."""
    price = f"Latest price: {rounded(quote.price, 2):,.2f} from {quote.time:%Y-%m-%d %H:%M} UTC"
    if quote.change is None:
        return f"{price}."
    return f"{price}, {percent_text(quote.change)} since the close of {as_of}."


def move_text(value: float | None, missing: MissingFigure | None) -> str:
    """Return a move, or why it is unknown."""
    if value is not None:
        return percent_text(value)
    return MISSING_TEXTS[missing]


def volume_text(ratio: float | None, missing: MissingFigure | None) -> str:
    """Return a volume ratio, or why it is unknown."""
    if ratio is not None:
        return f"{rounded(ratio, 2):.2f}"
    return MISSING_TEXTS[missing]


def percent_text(fraction: float) -> str:
    """Return a move in percent with its sign."""
    return f"{rounded(100 * fraction, 2):+.2f}%"
