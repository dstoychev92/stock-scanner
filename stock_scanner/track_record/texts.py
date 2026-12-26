"""What the figures of the track record are called, and what every display of it must say."""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date

from stock_scanner.config import Settings
from stock_scanner.explain.explanation import Outlook
from stock_scanner.explain.guidance import RecordBand
from stock_scanner.explain.schema import Direction
from stock_scanner.explain.texts import BASE_RATE_NAME, SAMPLE_FLAG
from stock_scanner.history.outcomes import UnavailableReason
from stock_scanner.history.texts import WAITING_TEXT, unavailable_text
from stock_scanner.track_record.cases import OutlookCounts
from stock_scanner.track_record.figures import CalibrationBand
from stock_scanner.track_record.outlooks import NotCounted, OutlookState

FORWARD_NOTE = (
    "Only outlooks logged going forward count. The model cannot be judged on past dates, because "
    "it may have learned what happened then."
)
SINGLE_OUTLOOK_NOTE = (
    "A single wrong outlook is not a mistake: a 65% outlook is expected to fail about one time in "
    "three."
)
SAMPLE_NOTE = (
    "Sample explanations are written by code and never count as outlooks of the AI model. Their "
    "base rates do count for the base rate alone, because code computes those for every stock."
)
ZERO_RETURN_NOTE = (
    "A return of exactly zero is neither above nor below, so it counts as wrong for either "
    "direction."
)
OVERLAP_NOTE = (
    "Outlooks of the same stock on consecutive days overlap, so the number of cases overstates the "
    "amount of independent evidence."
)
START_NOTE = (
    "Returns are measured from the close of the scan date. The base rates come from past cases "
    "entered at the next open, so the two are close but not exactly the same."
)
TRACK_RECORD_NOTES = [
    FORWARD_NOTE,
    SINGLE_OUTLOOK_NOTE,
    SAMPLE_NOTE,
    ZERO_RETURN_NOTE,
    OVERLAP_NOTE,
    START_NOTE,
]

ALL_MODELS_NAME = "All AI models"
MODEL_FORECAST_NAME = "AI model"
BASE_RATE_FORECAST_NAME = f"{BASE_RATE_NAME} on the same cases"
BASE_RATE_ALONE_NAME = f"{BASE_RATE_NAME} alone, every logged explanation"
OUTLOOK_COUNTS_NAME = "Outlooks of AI models"
BASE_RATE_COUNTS_NAME = "Base rates of all logged explanations"

STATUS_NAME = "Status"
STATUS_TEXT = (
    "How many outlooks are logged, and how many of them are scored because their horizon has "
    "passed. Each logged explanation has one base rate per horizon."
)
COMPARISON_NAME = "AI model against the base rate"
COMPARISON_TEXT = (
    "Both on the same outlooks. The AI model adds something only if its Brier score is the lower "
    "one."
)
CALIBRATION_NAME = "Calibration"
CALIBRATION_BAR_TEXT = (
    "In the bars, from 0 to 100%, the grey part is the stated band and the line is the share that "
    "came true."
)
BASE_RATE_ALONE_TEXT = (
    "Code computes base rates for every explained stock, also beside a sample, so this section "
    "has cases before an AI model has written any outlook."
)
ADJUSTMENT_TEXT = (
    "Whether the points that an AI model gave for the news were followed by better or worse "
    "returns, and whether they made the rating rank the stocks better."
)
LOGGED_NAME = "Logged outlooks"
LOGGED_TEXT = "Everything that was logged with an outlook, the newest scan date first."
NO_OUTLOOK_TEXT = "No outlook is logged yet. A scan run logs one with every explanation."

STATE_TEXTS = {
    OutlookState.WAITING: WAITING_TEXT,
    OutlookState.CAME_TRUE: "came true",
    OutlookState.NOT_TRUE: "did not come true",
}
LATE_MARK = "LOGGED LATE"
FEW_CASES_MARK = "too few cases"

# By the name of the field in `ForecastFigures`: what a figure is called and what it means.
FIGURE_TEXTS = {
    "cases": ("Cases", "Outlooks whose horizon has passed and whose outcome is known."),
    "true_share": ("Came true", "How often the price went in the stated direction."),
    "mean_probability": (
        "Mean stated",
        "The mean of the stated probabilities. If it is well above the share that came true, the "
        "outlooks were too sure.",
    ),
    "brier_score": (
        "Brier score",
        "The mean squared difference between the stated probability and what happened (1 or 0). "
        "Lower is better: 0 is perfect, and always saying 50% gives 0.25.",
    ),
    "bands": (
        "Calibration",
        "Of the outlooks with a stated probability in each band, the share that came true. For "
        "good outlooks it lies inside the band.",
    ),
}
BASE_RATE_FORECAST_TEXT = (
    "The base rate as a forecast: the direction in which more past cases went, with their share "
    'as the probability. At exactly 50% that is "above".'
)
ADJUSTMENT_GROUP_NAMES = {-1: "Below zero", 0: "Zero", 1: "Above zero"}
CORRELATION_TEXT = (
    "The rank correlation of the return with the rating before and after the news adjustment. "
    "+1 means that higher ratings always did better. The adjustments helped if the final rating "
    "has the higher one."
)


@dataclass(frozen=True)
class MissingFigures:
    """Why there are no figures yet.

    Attributes:
        text: What is missing, and if nothing is logged, how long a result takes.
        due_text: What `due` is, to be shown before it; None without a date.
        due: The session at whose close the first outcome is decided.
    """

    text: str
    due_text: str | None = None
    due: date | None = None


def missing_figures(
    counts: OutlookCounts, what: str, horizons: Sequence[int]
) -> MissingFigures | None:
    """Return why there are no figures on some outlooks; None if there are.

    Args:
        counts: How far their scoring is.
        what: What they are called, in the plural.
        horizons: All horizons, in sessions.
    """
    if counts.scored:
        return None
    span = "" if counts.horizon is None else f" over {counts.horizon} sessions"
    late = f" {late_count_text(counts.late)}." if counts.late else ""
    if not counts.logged:
        first = min(horizons) if counts.horizon is None else counts.horizon
        return MissingFigures(
            f"No {what}{span} are logged yet.{late} The first result can appear {first} sessions "
            "after the scan date of the first one."
        )
    logged = f"Logged {what}{span}: {counts.logged}."
    if counts.next_due is None:
        return MissingFigures(f"{logged}{late} There are no prices to score them.")
    return MissingFigures(
        f"{logged}{late} No outcome is known yet.",
        "The first result can appear with a scan run after the close of",
        counts.next_due,
    )


def past_outlook_text(outlook: Outlook) -> str:
    """Return an outlook as a sentence that is read on a later day."""
    return outlook_sentence(
        outlook.probability_percent, outlook.horizon_sessions, outlook.direction
    )


def outlook_sentence(probability_percent: int, horizon: int, direction: Direction) -> str:
    """Return the same from the parts of an outlook."""
    return (
        f"{probability_percent}% that the close {horizon} sessions later "
        f"is {direction} that day's close."
    )


def state_text(state: OutlookState, reason: UnavailableReason | None) -> str:
    """Return how an outlook ended; `reason` is why that will never be known."""
    return STATE_TEXTS[state] if reason is None else unavailable_text(reason)


def not_counted_texts(reason: NotCounted, settings: Settings) -> tuple[str, str]:
    """Return the mark of an outlook that does not count, and why it does not."""
    match reason:
        case NotCounted.SAMPLE:
            return SAMPLE_FLAG.id, SAMPLE_NOTE
        case NotCounted.LATE:
            return LATE_MARK, late_text(settings)
        case NotCounted.REPEATED:
            return (
                "REPEATED",
                "Of several outlooks by the same model for a stock and scan date, only the one "
                "logged first counts.",
            )


def late_text(settings: Settings) -> str:
    """Return why outlooks that were logged late do not count."""
    sessions = settings.track_record.late_after_sessions
    session = "the next session" if sessions == 1 else f"session {sessions}"
    return (
        f"An outlook of an AI model counts only if it was logged before the close of {session} "
        "after its scan date, because later it could know how the price has moved."
    )


def late_count_text(late: int) -> str:
    """Return how many outlooks do not count because they were logged late."""
    return f"Outlooks of AI models logged late and not counted: {late}"


def horizon_name(horizon: int | None) -> str:
    """Return what a horizon is called; None stands for all of them together."""
    return "All horizons" if horizon is None else f"{horizon} sessions"


def band_name(band: CalibrationBand | RecordBand) -> str:
    """Return what a band of stated probabilities is called."""
    return f"{band.lower} to {'under ' if band.upper < 100 else ''}{band.upper}%"


def model_name(model: str | None, settings: Settings) -> str:
    """Return what a model is called; None stands for all of them together."""
    if model is None:
        return ALL_MODELS_NAME
    known = settings.explain.models.get(model)
    return model if known is None else known.name


def few_cases_text(min_cases: int) -> str:
    """Return the mark of figures that are shown although they are too few to judge by."""
    return f"too few to judge by (fewer than {min_cases} cases)"


def counts_text(counts: OutlookCounts) -> str:
    """Return how far the scoring is, as part of a sentence."""
    parts = [f"{counts.logged} logged", f"{counts.scored} scored", f"{counts.waiting} waiting"]
    if counts.unavailable:
        parts.append(f"{counts.unavailable} without a price to score them")
    if counts.late:
        parts.append(f"{counts.late} logged late and not counted")
    due = "" if counts.next_due is None else f"; the next is decided on {counts.next_due}"
    return f"{', '.join(parts)}{due}"
