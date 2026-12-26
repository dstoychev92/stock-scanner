"""What the chance of gain is called, what it means, and what every display of it must say."""

from datetime import datetime

from stock_scanner.chance.base_breakout import DayGroup
from stock_scanner.chance.check import Criterion, HorizonCheck
from stock_scanner.chance.fit import ChanceModel, is_due, is_usable, next_fit
from stock_scanner.chance.horizons import TimeSpan, horizons_by_span
from stock_scanner.chance.score import HorizonChance
from stock_scanner.config import ChanceSettings, Settings
from stock_scanner.numeric import rounded
from stock_scanner.track_record.chances import ChanceScoring

SPAN_NAMES = {
    TimeSpan.SHORT: "Short",
    TimeSpan.MEDIUM: "Medium",
    TimeSpan.LONG: "Long",
    TimeSpan.VERY_LONG: "Very long",
}
_DURATIONS = {
    TimeSpan.SHORT: "about a week",
    TimeSpan.MEDIUM: "about a month",
    TimeSpan.LONG: "about three months",
    TimeSpan.VERY_LONG: "about a year",
}

_AHEAD = {
    TimeSpan.SHORT: "the next week",
    TimeSpan.MEDIUM: "the next month",
    TimeSpan.LONG: "the next three months",
    TimeSpan.VERY_LONG: "the next year",
}

CHANCE_NAME = "Chance of gain"
EVIDENCE_NOTE = (
    "The chance of gain is a statistic that is kept as evidence. It is not a rating, and no list "
    "is sorted by it."
)
CHANCE_TEXT = (
    f"{EVIDENCE_NOTE} It is how likely a model, fitted by code to past prices, puts a higher close "
    "at the end of a time span. A chance that is marked as not confirmed did not hold up on later "
    "years."
)

SPAN_FIELD_NAME = "Time span"
SPAN_FIELD_TEXT = (
    "The time over which the model puts the chance of a stock furthest above what is normal for "
    "that time."
)
NO_SPAN_NAME = "None"
NO_SPAN_TEXT = "The chance does not stand out at any time span."
BASE_NAME = "Normal chance"
BASE_TEXT = (
    "How often any stock closed higher after this time. Prices rose more often than they fell, so "
    "it is above 50, and higher for longer times. Compare a chance with this and not with 50."
)
EDGE_NAME = "Above normal"
CONTRIBUTIONS_NAME = "What moves the chance"
CONTRIBUTIONS_TEXT = (
    "How many points each value adds to the chance or takes from it, beginning at the chance of a "
    "stock with average values. The effects work together, so the points are each one's share of "
    "the whole distance."
)
CONFIRMED_NAME = "Confirmed"
NOT_CONFIRMED_NAME = "Not confirmed"

STATISTIC_NOTE = (
    "The chance is a statistic of the past: how often stocks with similar values closed higher. It "
    "is no promise, and it says nothing about how far a price moves."
)
SURVIVORSHIP_NOTE = (
    "The past cases are those of today's index members. Companies that failed or left the index "
    "are missing, so the chances are probably too high, most of all for stocks that fell a lot."
)
OVERLAP_NOTE = (
    "Cases on consecutive days overlap, and stocks move together on the same day. So the real "
    "evidence is far smaller than the number of cases."
)
YEAR_NOTE = (
    "The chance over a year is the least reliable one: ten years of prices hold very few years "
    "that do not overlap."
)
CHECK_NOTE = (
    "Each test year was judged by a model that knew only the time before it. The model in use is "
    "fitted to all years, so its own record is not known yet."
)
CHANCE_NOTES = [
    EVIDENCE_NOTE,
    STATISTIC_NOTE,
    SURVIVORSHIP_NOTE,
    OVERLAP_NOTE,
    YEAR_NOTE,
    CHECK_NOTE,
]

NO_MODEL_TEXT = "The chance of gain has not been estimated yet."

FITS_TITLE = "The check at each fit"
FITS_TEXT = (
    "The model is fitted again regularly to everything known by then, and the check is repeated. "
    "This is how it came out each time."
)

SCORING_TITLE = "Logged chances against what happened"
SCORING_TEXT = (
    "The chances that the history log recorded, compared with the outcomes that came later, beside "
    "always stating the normal chance."
)
LOGGED_CHANCES_NAME = "chances"
UPPER_HALF_NAME = "Gains, higher chances"
LOWER_HALF_NAME = "Gains, lower chances"
HALVES_TEXT = (
    "The share of gains among the chances above their median and below it. A chance that says "
    "something has more gains above."
)
FORWARD_NOTE = (
    "Of each stock and scan date only the chance logged first counts, and only if its model "
    "knew no price after that date."
)
SELECTED_NOTE = (
    "The log holds the top stocks by the buy ratings, while they are followed, and the stocks that "
    "were checked on demand. They are not a fair sample of all stocks, for which the normal chance "
    "stands."
)
LOG_OVERLAP_NOTE = (
    "Entries of the same stock on consecutive days overlap, and stocks move together, so the real "
    "evidence is far smaller than the number of entries."
)


def check_figure_texts(settings: ChanceSettings) -> dict[str, tuple[str, str]]:
    """Return what the figures of the check are called and mean, by their field in `Judgement`."""
    share = f"{rounded(100 * settings.check.tail_share):.0f}%"
    return {
        "cases": ("Cases", "Days of rated stocks whose outcome is known."),
        "gain_share": ("Gains", "The share of the cases that closed higher at the end."),
        "brier": (
            "Error, chances",
            "The mean squared difference between the stated chance and what happened (1 or 0). "
            "Lower is better.",
        ),
        "reference_brier": (
            "Error, normal chance",
            "The same error for always stating the share of gains of the years before.",
        ),
        "skill": (
            "Skill",
            "By how much the error of the chances is smaller than that of the normal chance. "
            "Below zero the chances were worse than always stating the normal chance.",
        ),
        "within_day_auc": (
            "Ranked right in a day",
            "Of two stocks on the same day, one that rose and one that did not: how often the one "
            "that rose had the higher chance. Drawing lots gives 50%.",
        ),
        "top_share": (
            f"Gains, highest {share}",
            f"The share of gains among the {share} of cases with the highest chances.",
        ),
        "bottom_share": (
            f"Gains, lowest {share}",
            f"The share of gains among the {share} of cases with the lowest chances.",
        ),
    }


GROUP_NAMES = {
    DayGroup.ALL: "All rated stocks",
    DayGroup.BREAKOUTS: "Every breakout",
    DayGroup.BASE_BREAKOUTS: "Breakout from a long low base",
}
BASE_BREAKOUT_TITLE = "Breakouts from a long low base"


def span_text(span: TimeSpan, settings: ChanceSettings) -> str:
    """Return what a time span is, as a sentence."""
    horizon = horizons_by_span(settings)[span]
    return f"{_capitalised(_DURATIONS[span])}: {horizon} trading days."


def base_breakout_text(settings: Settings) -> str:
    """Return what counts as a breakout from a long low base."""
    features = settings.chance.features
    position = rounded(100 * settings.chance.base_breakout.max_base_position)
    return (
        "The breakout signal is active, no close of the "
        f"{features.base_sessions} sessions before was above the breakout level, and their mean "
        f"close was in the lower {position:.0f}% of the range of the last "
        f"{features.long_range_sessions} sessions. A plain count of the past, not part of the "
        "model."
    )


def evidence_text(model: ChanceModel) -> str:
    """Return what the chance is, and for which time spans its check confirms it."""
    names = [
        SPAN_NAMES[span].lower()
        for span, check in zip(TimeSpan, model.checks, strict=True)
        if check.confirmed
    ]
    if names:
        result = f"confirms it only for these time spans: {', '.join(names)}"
    else:
        result = "confirms it for no time span"
    return f"{EVIDENCE_NOTE} The check on later years {result}."


def chance_text(span: TimeSpan, chance: HorizonChance, check: HorizonCheck) -> str:
    """Return what the chance of a stock means, as sentences.

    Args:
        span: The time span.
        chance: The chance of the stock.
        check: The check of the model that it comes from, at the same horizon.
    """
    stated = (
        f"A model fitted on past prices puts this at {chance.chance:.1f}% for {_AHEAD[span]}, "
        f"against {chance.base:.1f}% for any stock."
    )
    return f"{stated} {_meaning(check)}"


def _meaning(check: HorizonCheck) -> str:
    """Return what the check says about a difference from the normal chance."""
    if check.confirmed:
        return (
            "On later years this model was better than the normal chance, and it ranked the stocks "
            "of a day better than drawing lots, so the check confirms it. It is still a statistic "
            "of the past, not a rating."
        )
    if check.pooled is None:
        return (
            "The price history is too short to test this model on later years, so the difference "
            "means nothing so far."
        )
    if check.pooled.is_skilled:
        return (
            "On later years this model was better than the normal chance, but it did not pass the "
            "whole check, so the difference is not confirmed."
        )
    return (
        "On later years this model was no better than the normal chance, so the difference means "
        "nothing so far."
    )


def check_text(check: HorizonCheck, settings: ChanceSettings) -> str:
    """Return whether the check confirms a horizon, with its numbers."""
    if check.pooled is None:
        return "Not confirmed: the price history is too short to test it on later years."
    pooled, years = check.pooled, len(check.years)
    skill = rounded(100 * pooled.skill, 2)
    if skill == 0:
        error = "as large as"
    else:
        error = f"{abs(skill):.2f}% {'smaller' if skill > 0 else 'larger'} than"
    share = rounded(100 * settings.check.tail_share)
    text = (
        f"{confirmation_name(confirmed=check.confirmed)}: over {_count(years, 'test year')}, "
        f"the error of the chances was {error} that of always stating the normal chance. "
        f"It was smaller in {check.skilled_years} of {years} years, and the "
        f"{share:.0f}% of cases with the highest chances rose more often than "
        f"the {share:.0f}% with the lowest in {check.separated_years} of {years}."
    )
    ranking = "none of the test days has both gains and losses"
    if pooled.within_day_auc is not None:
        ranking = (
            f"the chances put the better stock first in {_auc(pooled.within_day_auc)}% of pairs, "
            f"and in more than half of them in {check.ranked_years} of {years} years; drawing lots "
            "gives 50%"
        )
    text = f"{text} Among the stocks of one day, {ranking}."
    periods = rounded(check.separate_periods)
    return f"{text} The test years hold about {_count(int(periods), 'separate period')}."


def failed_texts(check: HorizonCheck, settings: ChanceSettings) -> list[str]:
    """Return what a horizon needs to be confirmed and does not have."""
    needed = rounded(100 * settings.check.min_good_years)
    texts = {
        Criterion.POOLED_SKILL: "a smaller error than the normal chance over all test years",
        Criterion.YEARLY_SKILL: f"a smaller error in at least {needed:.0f}% of the test years",
        Criterion.YEARLY_SEPARATION: (
            "more gains among the highest chances than among the lowest in at least "
            f"{needed:.0f}% of the test years"
        ),
        Criterion.POOLED_RANKING: (
            "stocks of the same day ranked right in more than "
            f"{_auc(0.5 + settings.check.min_within_day_auc_margin)}% of pairs over all test days"
        ),
        Criterion.YEARLY_RANKING: (
            f"stocks of the same day ranked right in more than 50% of pairs in at least "
            f"{needed:.0f}% of the test years"
        ),
    }
    return [texts[criterion] for criterion in check.failed]


def confirmation_name(*, confirmed: bool) -> str:
    """Return the mark of a horizon that passed the check or did not."""
    return CONFIRMED_NAME if confirmed else NOT_CONFIRMED_NAME


def next_fit_text(model: ChanceModel, settings: Settings, moment: datetime) -> str:
    """Return when the model is fitted again, as a sentence."""
    if not is_usable(model, model.preset, settings):
        return "It was made with other settings, so the next scan run fits it again."
    if is_due(model, model.preset, settings, moment):
        return "It is due: the next scan run fits it again."
    return f"The first scan run from {next_fit(model, settings):%Y-%m-%d} on fits it again."


def without_outcome_text(scoring: ChanceScoring) -> str | None:
    """Return for which horizons logged chances cannot be scored; None if for none."""
    if not scoring.without_outcome:
        return None
    horizons = " and ".join(map(str, scoring.without_outcome))
    return (
        f"The history log records no outcome after {horizons} sessions, so the chances for that "
        "time are logged but not scored."
    )


def scoring_notes(scoring: ChanceScoring) -> list[str]:
    """Return what every display of the scoring must say."""
    without = without_outcome_text(scoring)
    notes = [FORWARD_NOTE, SELECTED_NOTE, LOG_OVERLAP_NOTE]
    return notes if without is None else [without, *notes]


def chance_failed_text(reason: str) -> str:
    """Return the notice about a fit that failed in a run."""
    return f"The model of the chance of gain could not be fitted again: {reason}."


def no_chance_text(
    model: ChanceModel | None, preset: str, settings: Settings, *, passes_filters: bool = True
) -> str:
    """Return why stocks have no chance of gain, or why one has none that may fail the filters."""
    if model is None:
        return NO_MODEL_TEXT
    if not is_usable(model, preset, settings):
        return "The stored model was made with other settings and is no longer used."
    if not passes_filters:
        return (
            "This stock fails the filters of the scan. The model was fitted only to stocks that "
            "pass them, so it says nothing about this one."
        )
    return "This scan was stored before the chance of gain was estimated."


def _auc(area: float) -> str:
    """Return an area under the ROC curve as the percentage of pairs that are ranked right."""
    return f"{rounded(100 * area, 1):.1f}"


def _count(number: int, name: str) -> str:
    return f"{number} {name}{'' if number == 1 else 's'}"


def _capitalised(text: str) -> str:
    return text[0].upper() + text[1:]
