"""What the user is told about the explanations, and the fixed sentences in their input."""

from stock_scanner.backtest.subjects import SubjectKind
from stock_scanner.config import Settings
from stock_scanner.explain.explanation import Explanation, Outlook
from stock_scanner.explain.report import ExplainReport, StopReason
from stock_scanner.explain.schema import NewsKind
from stock_scanner.numeric import rounded
from stock_scanner.rating import AdjustedRating
from stock_scanner.texts import FlagDescription

# In every text of the stand-in, so that no part of it can pass for the work of an AI model.
SAMPLE_MARKER = "Sample text, not written by the AI model."

EXPLANATION_NAME = "Explanation"
WHY_TITLE = "Why this rating"
OUTLOOK_TITLE = "Outlook"
RISKS_TITLE = "Risks"
COMPANY_QUALITY_TITLE = "Company quality"
EXPECTATION_TITLE = "What to expect"
ADJUSTMENT_NAME = "News adjustment"
NO_ADJUSTMENT_TEXT = "The news does not change the ratings."
NEWS_KIND_NAMES = {
    NewsKind.EARNINGS_REPORT: "Earnings report",
    NewsKind.GUIDANCE: "Company guidance",
    NewsKind.ANALYST_RATING: "Analyst rating",
    NewsKind.FINANCING: "Offering or financing",
    NewsKind.MERGER: "Merger or acquisition",
    NewsKind.PRODUCT: "Product or contract",
    NewsKind.LEGAL: "Legal or regulatory",
    NewsKind.MANAGEMENT: "Management change",
    NewsKind.ECONOMY: "Sector or economy",
    NewsKind.OTHER: "Other news",
    NewsKind.NONE: "No news adjustment",
}
EXPLANATION_FLAG = FlagDescription(
    "AI",
    "Explained by the AI model",
    "The AI model wrote an explanation and an outlook for this stock. The details show them.",
)
SAMPLE_FLAG = FlagDescription(
    "SAMPLE",
    "Sample explanation",
    "This stock has a sample explanation, written by code and not by the AI model. The details "
    "show it.",
)

CASE_TEXT = (
    "A case is one stock on one past day. Entry at the open of the next session, exit at the "
    "close the given number of sessions after the day of the case."
)
BASE_RATE_NAME = "Base rate"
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
    SubjectKind.BAND: "Same band of the signs in the rating",
    SubjectKind.SIGNAL: "Same active signal",
}

SWITCHED_OFF_TEXT = "Explanations are switched off in the settings ([explain] provider)."
NO_BACKTEST_TEXT = "No explanations were written: there is no stored backtest. Run 'scan run'."
NOT_RATED_TEXT = "not rated in this scan"


def marked(text: str) -> str:
    """Return a text of the stand-in with the marker."""
    return f"{SAMPLE_MARKER} {text}"


def not_written_text(settings: Settings) -> str:
    """Return why a stock has no explanation when none was asked for."""
    if settings.explain.provider == "off":
        return SWITCHED_OFF_TEXT
    return (
        f"No explanation is stored. A scan run writes them only for the top "
        f"{settings.company.enrich.top} stocks of each strategy and for the stocks you hold."
    )


def failed_text(reason: str) -> str:
    """Return what is shown in place of an explanation that could not be written."""
    return f"No explanation could be written: {reason.strip().rstrip('.')}."


def written_by_text(model_name: str | None) -> str:
    """Return who wrote an explanation; `model_name` is None for a sample."""
    return "Sample written by code" if model_name is None else f"Written by {model_name}"


def adjustment_description(settings: Settings) -> str:
    """Return what the news adjustment is."""
    explain = settings.explain
    return (
        f"The points, from {explain.adjustment_min:+d} to {explain.adjustment_max:+d}, by which "
        "the news about a company changes its ratings. The base is the rating without them. "
        "The final rating stays between 0 and 100."
    )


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


def explain_summary(report: ExplainReport) -> str:
    """Return in one sentence or two what a run wrote and what that cost."""
    counts = {
        "written": report.written,
        "stored already": report.reused,
        "failed": report.failed,
        "not attempted": report.not_attempted,
    }
    parts = [f"{len(tickers)} {name}" for name, tickers in counts.items() if tickers]
    done = ", ".join(parts) or "none written"
    if report.is_sample:
        return f"Sample explanations: {done}. Samples are written by code and cost nothing."
    return f"Explanations: {done}. This run cost {usd(report.cost_usd)}."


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
    """Return the base rate that belongs beside an outlook, with its number of cases.

    To be shown after `BASE_RATE_NAME`.
    """
    rate = outlook.base_rate
    if rate is None:
        return "unknown, the backtest has too few cases."
    percent = f"{rounded(rate.percent(outlook.direction), 1):.1f}%"
    days = (
        "all stock-days, because too few had the same active signal groups"
        if rate.fallback
        else f"past days with the same active signal groups ({rate.past_days})"
    )
    return f"{percent} of {rate.cases:,} cases, from {days}."


def adjustment_text(rating: AdjustedRating, explanation: Explanation) -> str:
    """Return a rating with the news adjustment as its own part."""
    points = f"{rating.adjustment:+d}" if rating.adjustment else "0"
    reason = explanation.news_adjustment.reason.strip().rstrip(".")
    return (
        f"Base {rounded(rating.base, 1):.1f}, news {points}: {reason}, "
        f"final {rounded(rating.final, 1):.1f}"
    )


def usd(amount: float) -> str:
    """Return an amount of US dollars; single explanations cost a few cents or less."""
    return f"{rounded(amount, 4):.4f} USD"
