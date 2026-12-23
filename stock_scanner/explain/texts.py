"""What the user is told about the explanations, and the fixed sentences in their input."""

from stock_scanner.backtest.subjects import SubjectKind
from stock_scanner.explain.explanation import Explanation, Outlook
from stock_scanner.explain.report import ExplainReport, StopReason
from stock_scanner.numeric import rounded
from stock_scanner.rating import AdjustedRating

# In every text of the stand-in, so that no part of it can pass for the work of an AI model.
SAMPLE_MARKER = "Sample text, not written by the AI model."

CASE_TEXT = (
    "A case is one stock on one past day. Entry at the open of the next session, exit at the "
    "close the given number of sessions after the day of the case."
)
BASE_RATE_NOTE = (
    "The base rate counts past cases that were entered at the open of the next session and left "
    "at the close the given number of sessions after the day of the case. The outlook is "
    "measured from today's close, so the two are close but not exactly the same."
)
# Explained once, because the figures come dozens of times and every character costs money.
STATISTICS_LAYOUT_TEXT = (
    'By horizon in sessions, then by market regime: "all" is all days, and the other one is '
    "today's market regime, named in todays_market_regime. Figures for the regime that does not "
    'apply today are left out. If today\'s regime is unknown (null), there is only "all".'
)
STATISTIC_FIELDS = {
    "cases": "number of cases",
    "stocks": "number of different stocks among them",
    "mean": "mean return in percent",
    "median": "median return in percent",
    "vs_baseline": "mean return minus that of the baseline, in points",
    "vs_benchmark": "mean return minus that of the benchmark on the same days, in points",
    "positive": "percent of the cases with a gain",
    "beat_benchmark": "percent of the cases that did better than the benchmark",
    "drop": "mean of the largest drops below the entry price inside the window, in percent",
}
SUBJECT_KIND_NAMES = {
    SubjectKind.GROUPS: "Same combination of active signal groups",
    SubjectKind.BAND: "Same band of the timing rating",
    SubjectKind.SIGNAL: "Same active signal",
}

SWITCHED_OFF_TEXT = "Explanations are switched off in the settings ([explain] provider)."
NO_BACKTEST_TEXT = "No explanations were written: there is no stored backtest. Run 'scan run'."
NOT_RATED_TEXT = "not rated in this scan"
NO_LEVEL_TEXT = "There is no support level below the close, so there is no invalidation level."


def no_model_key_text(problem: str) -> str:
    """Return the notice of a run that had no key for the AI model."""
    return f"No explanations were written. {problem}."


def cap_text(spent: float, cap: float) -> str:
    """Return why the cost limit stopped a run."""
    return (
        f"today's explanations have cost {usd(spent)}, and the limit per day is {usd(cap)} "
        "([explain] max_cost_per_day_usd)"
    )


def explain_notice(report: ExplainReport) -> str | None:
    """Return what went wrong when explanations were written; None if nothing did."""
    parts = []
    if report.stop_reason is not None:
        done = len(report.written) + len(report.reused)
        parts.append(
            f"Writing explanations stopped early, with {done} of {len(report.tickers)} done. "
            f"{_STOP_TEXTS[report.stop_reason]} Reason: {report.stop_detail}."
        )
    if report.failed:
        parts.append(
            f"No explanation could be written for {len(report.failed)} of the "
            f"{len(report.tickers)} stocks: {', '.join(report.failed)}."
        )
    return " ".join(parts) or None


_STOP_TEXTS = {
    StopReason.KEY: "The key of the AI model does not work.",
    StopReason.BAD_REQUEST: "The AI service does not accept the request.",
    StopReason.UNAVAILABLE: "The AI model is not available. The next run goes on from there.",
    StopReason.COST_CAP: "The cost limit is reached. A run on the next day (UTC) goes on.",
}


def outlook_text(outlook: Outlook) -> str:
    """Return an outlook as a sentence that can be checked later."""
    return (
        f"{outlook.probability_percent}% that the close in {outlook.horizon_sessions} sessions is "
        f"{outlook.direction} today's close."
    )


def base_rate_text(outlook: Outlook) -> str:
    """Return the base rate that belongs beside an outlook, with its number of cases."""
    rate = outlook.base_rate
    if rate is None:
        return "Base rate: unknown, the backtest has too few cases."
    percent = f"{rounded(rate.percent(outlook.direction), 1):.1f}%"
    days = (
        "all stock-days, because too few had the same active signal groups"
        if rate.fallback
        else f"past days with the same active signal groups ({rate.past_days})"
    )
    return f"Base rate: {percent} of {rate.cases:,} cases, from {days}."


def adjustment_text(rating: AdjustedRating, explanation: Explanation) -> str:
    """Return a buy rating with the news adjustment as its own part."""
    points = f"{rating.adjustment:+d}" if rating.adjustment else "0"
    reason = explanation.news_adjustment.reason.strip().rstrip(".")
    return (
        f"Base {rounded(rating.base, 1):.1f}, news {points}: {reason}, "
        f"final {rounded(rating.final, 1):.1f}"
    )


def usd(amount: float) -> str:
    """Return an amount of US dollars; single explanations cost a few cents or less."""
    return f"{rounded(amount, 4):.4f} USD"
