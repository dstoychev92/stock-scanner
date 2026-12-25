"""What the chance of gain is called, what it means, and what every display of it must say."""

from stock_scanner.chance.base_breakout import DayGroup
from stock_scanner.chance.check import Criterion, HorizonCheck
from stock_scanner.chance.fit import ChanceModel, is_usable
from stock_scanner.chance.horizons import TimeSpan, horizons_by_span
from stock_scanner.chance.score import HorizonChance
from stock_scanner.config import ChanceSettings, Settings
from stock_scanner.numeric import rounded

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

SPAN_COLUMN_NAME = "Time span"
SPAN_COLUMN_TEXT = (
    "The time over which the chance of a stock is furthest above what is normal for that time."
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
CHANCE_NOTES = [STATISTIC_NOTE, SURVIVORSHIP_NOTE, OVERLAP_NOTE, YEAR_NOTE, CHECK_NOTE]

NO_MODEL_TEXT = "The chance of gain has not been estimated yet."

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


def chance_text(span: TimeSpan, chance: HorizonChance) -> str:
    """Return what a chance means, as sentences."""
    stated, normal = rounded(chance.chance), rounded(chance.base)
    text = (
        f"In the past, stocks that looked like this one closed higher after {_DURATIONS[span]} in "
        f"{stated:.0f} of 100 cases, by the estimate of the model; over all stocks it is "
        f"{normal:.0f} of 100."
    )
    if chance.confirmed:
        return text
    return f"{text} The check on later years does not confirm this estimate."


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
        f"{_verdict(check)}: over {_count(years, 'test year')}, the error of the chances was "
        f"{error} that of always stating the normal chance. It was smaller in "
        f"{check.skilled_years} of {years} years, and the {share:.0f}% of cases with the highest "
        f"chances rose more often than the {share:.0f}% with the lowest in "
        f"{check.separated_years} of {years}."
    )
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
    }
    return [texts[criterion] for criterion in check.failed]


def confirmation_name(*, confirmed: bool) -> str:
    """Return the mark of a horizon that passed the check or did not."""
    return CONFIRMED_NAME if confirmed else NOT_CONFIRMED_NAME


def chance_failed_text(reason: str) -> str:
    """Return the notice about a fit that failed in a run."""
    return f"The chance of gain could not be estimated again: {reason}."


def no_chance_text(model: ChanceModel | None, preset: str, settings: Settings) -> str:
    """Return why stocks have no chance of gain."""
    if model is None:
        return NO_MODEL_TEXT
    if not is_usable(model, preset, settings):
        return "The stored model was made with other settings and is no longer used."
    return "This scan was stored before the chance of gain was estimated."


def _verdict(check: HorizonCheck) -> str:
    return confirmation_name(confirmed=check.confirmed)


def _count(number: int, name: str) -> str:
    return f"{number} {name}{'' if number == 1 else 's'}"


def _capitalised(text: str) -> str:
    return text[0].upper() + text[1:]
