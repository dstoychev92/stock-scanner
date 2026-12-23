"""What the figures of the track record are called, and what every display of it must say."""

from stock_scanner.config import Settings
from stock_scanner.explain.texts import BASE_RATE_NAME
from stock_scanner.track_record.cases import OutlookCounts
from stock_scanner.track_record.figures import CalibrationBand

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
ADJUSTMENT_NAME = "News adjustment"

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
    "The rank correlation of the return with the buy rating before and after the news adjustment. "
    "+1 means that higher ratings always did better. The adjustments helped if the final rating "
    "has the higher one."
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


def band_name(band: CalibrationBand) -> str:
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
