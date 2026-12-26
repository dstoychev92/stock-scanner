"""What the screens and commands say about the reviews, in plain sentences with their numbers."""

from datetime import date, datetime

from stock_scanner.config import LearningSettings, Settings
from stock_scanner.explain.guidance import NO_LESSONS_TEXT, OwnRecord
from stock_scanner.explain.texts import SAMPLE_FLAG, usd
from stock_scanner.learning.lessons import (
    ApprovedLesson,
    LessonAction,
    LessonFlag,
    LessonProposal,
    LessonsVersion,
)
from stock_scanner.learning.parts import (
    DateDifferences,
    LiveFigures,
    PartFigures,
    PartHistory,
    SideFigures,
)
from stock_scanner.learning.proposals import DecisionKind, StoredProposal
from stock_scanner.learning.review import QUALITY_PART, PartReview, Review, next_review
from stock_scanner.learning.summary import CATEGORY_NAMES, Miss
from stock_scanner.learning.weights import (
    PartVerdict,
    WeightAction,
    WeightProposal,
    WeightsVersion,
)
from stock_scanner.numeric import rounded
from stock_scanner.strategies import STRATEGIES, Strategy
from stock_scanner.texts import QUALITY_NAME
from stock_scanner.track_record.texts import outlook_sentence

LEARNING_TITLE = "Learning from results"
WEIGHTS_TITLE = "Parts of the strategy ratings"
LESSONS_TITLE = "Lessons for the AI model"
OUTLOOKS_TITLE = "Scored outlooks of AI models"
RECORD_TITLE = "What the AI model is told about its record"

# The sections of the page: name and explanation.
STATUS_SECTION = (
    LEARNING_TITLE,
    "What happened after past ratings and outlooks, and what that suggests to change. The "
    "application proposes, you decide.",
)
WAITING_SECTION = (
    "Waiting for your decision",
    "Proposals that rest on enough cases. Nothing changes until you approve one.",
)
REVIEW_SECTION = (
    "Newest review",
    "What followed where a part of a strategy was on and where it was off, for the logged stocks "
    "(live) and on past prices (backtest).",
)
OUTLOOKS_SECTION = (
    OUTLOOKS_TITLE,
    "How often the outlooks came true, by what they were about.",
)
MISSES_SECTION = (
    "Largest misses",
    "The wrong outlooks with the highest probabilities. The reasons are in the words of the model.",
)
OTHER_PROPOSALS_SECTION = (
    "Other proposals",
    "Those that cannot be approved, with the reason, and those of the newest review that are "
    "decided.",
)
WEIGHTS_SECTION = (
    WEIGHTS_TITLE,
    "How much each part counts in the rating of its strategy, relative to the other parts.",
)
LESSONS_SECTION = (
    "Lessons in use",
    "What the AI model is told with every explanation and check, because you approved it.",
)
RECORD_SECTION = (
    RECORD_TITLE,
    "Its own scored outlooks by stated probability, so that it can correct itself.",
)
JUDGED_DIFFERENCE = (
    "Judged difference",
    "The live difference in percentage points that the rule goes by: the average over the scan "
    "dates with cases on both sides, with its uncertainty.",
)
FEW_DATES_MARK = "too few dates"
CHANGED_WEIGHT_MARK = ("changed", "This weight differs from the one of the settings file.")
SAMPLE_MARK = (SAMPLE_FLAG.id, "Written by code, not by an AI model. It can never be approved.")
LOOK_AGAIN_MARK = ("LOOK AGAIN", "The pattern behind this lesson no longer holds.")

NO_REVIEW_TEXT = "There is no review yet, so nothing is proposed."
NOTHING_WAITING_TEXT = "No proposal waits for your decision."
NO_CHANGES_TEXT = "No weight was ever changed."
REVIEW_IN_PROGRESS_TEXT = "A review is being made. It takes about a minute."
REVIEW_GOING_ON_TEXT = "A review is being made already. Its result appears when it is done."
NO_OUTCOME_TEXT = "No outcome of a logged stock is known yet, so there is no live case at all."
NO_LESSON_IN_USE_TEXT = NO_LESSONS_TEXT
SAMPLE_RECORD_TEXT = (
    "Nothing: the explanations are samples written by code. Samples never count, so there is no "
    "record of an AI model."
)

SINGLE_MISS_NOTE = (
    "A single wrong outlook is no reason to change anything: an outlook of 65% is expected to fail "
    "about one time in three. Only patterns over many cases count."
)
APPROVAL_NOTE = "Nothing is applied without your approval, and a proposal can be ignored."
LIVE_NOTE = (
    "Live cases are the stocks in the history log: the top stocks of each day and those that were "
    "top stocks recently, not the whole list. Cases of one stock on consecutive days overlap, so "
    "they are less independent evidence than their number suggests."
)
RETURNS_NOTE = (
    "Live returns run from the close of the scan date, those of the backtest from the open of the "
    "next session. The backtest covers all stocks that passed the filters."
)
CHANGE_NOTE = (
    "A changed weight changes the ratings of that strategy from the next scan run on, and so also "
    "which strategy fits a stock best, the order of the list, the entry signal of the plans and "
    "the backtest of the ratings. Ratings from before and after it, for example in the alert about "
    "a fallen rating, are then not made the same way. It can be taken back at any time."
)
UNCERTAINTY_NOTE = (
    "The live difference that is judged is the average over the scan dates with cases on both "
    "sides. Every date counts the same, because the stocks of one date share the move of the "
    "market. Its uncertainty is its standard error over these dates. Outcomes of nearby scan dates "
    "cover mostly the same sessions, so the real uncertainty is larger still."
)
ONE_CHANGE_NOTE = (
    "A review proposes one change per strategy at most, and none for some time after a weight of "
    "that strategy was changed: weights count relative to each other within a strategy, so two "
    "changes at once would partly cancel."
)
HELD_NOTE = "Stocks that were logged only because you hold them are left out."
LEARNING_NOTES = [
    SINGLE_MISS_NOTE,
    APPROVAL_NOTE,
    LIVE_NOTE,
    UNCERTAINTY_NOTE,
    RETURNS_NOTE,
    ONE_CHANGE_NOTE,
    CHANGE_NOTE,
    HELD_NOTE,
]

LESSONS_NOT_WANTED_TEXT = "No lessons were asked for: this run writes no texts."
LESSONS_OFF_TEXT = (
    "No lessons were asked for: explanations are switched off in the settings ([explain] provider)."
)
SAMPLE_LESSONS_TEXT = (
    "These lessons are samples written by code, because no AI model is in use. They show where "
    "real ones would stand and can never be approved."
)

CHANGED_MEANWHILE_TEXT = "Something else was decided in the meantime. Look again and retry."
LESSONS_FILE_FAILED_TEXT = (
    "The file with the lessons could not be written; what the application uses is up to date."
)
REVIEW_RUNNING_TEXT = (
    "A scan run or a check is changing the data that a review reads. Try again when it is done."
)

DECISION_TEXTS = {
    DecisionKind.APPROVED: "approved",
    DecisionKind.REJECTED: "rejected",
    DecisionKind.OUTDATED: "outdated by a later review",
}
VERDICT_NAMES = {
    PartVerdict.PROPOSED: "Change proposed",
    PartVerdict.TOO_FEW_CASES: "Too few live cases",
    PartVerdict.TOO_FEW_DATES: "Too few scan dates",
    PartVerdict.NO_DIFFERENCE: "No difference",
    PartVerdict.NOT_CLEAR: "Live difference not clear",
    PartVerdict.DISAGREE: "Live and backtest disagree",
    PartVerdict.TOO_FEW_YEARS: "Too few years in the backtest",
    PartVerdict.YEARS_DISAGREE: "Backtest does not hold over its years",
    PartVerdict.AT_LIMIT: "Weight at its limit",
    PartVerdict.OTHER_PART_FIRST: "Another part comes first",
    PartVerdict.WAITING: "An earlier proposal waits",
    PartVerdict.CHANGED_RECENTLY: "Strategy changed recently",
    PartVerdict.LIVE_ONLY: "Figures only",
}


# The parts of the ratings


def part_name(strategy: Strategy, part: str) -> str:
    """Return the name of a part of a strategy."""
    return QUALITY_NAME if part == QUALITY_PART else STRATEGIES[strategy].components[part].name


def part_title(strategy: Strategy, part: str) -> str:
    """Return the name of a part with that of its strategy."""
    return f"{part_name(strategy, part)}, {STRATEGIES[strategy].name.lower()}"


def live_text(live: PartFigures, horizon: int) -> str:
    """Return what followed the logged stocks where a part was on and where it was off."""
    if not (live.on.cases or live.off.cases):
        return f"No logged stock has a known outcome after {horizon} sessions yet."
    return (
        f"Where it was on, stocks {_moved(live.on)} over {horizon} sessions ({_cases(live.on)}), "
        f"where it was off, they {_moved(live.off)} ({_cases(live.off)})."
    )


def live_difference_text(live: LiveFigures, settings: LearningSettings) -> str | None:
    """Return the judged live difference with its uncertainty; None with too few cases for one."""
    if live.fewest_cases < settings.min_cases or live.by_date.standard_error is None:
        return None
    return (
        f"{_upper_first(_difference_text(live.by_date))}, with an uncertainty of "
        f"{_size(live.by_date.standard_error)} points."
    )


def backtest_text(history: PartHistory, good_years: int, years: int) -> str:
    """Return the difference of a part in the backtest and in how many of its years it holds."""
    difference = history.overall.difference
    if difference is None:
        return "The backtest has no cases on one of the sides."
    return (
        f"In the backtest the difference was {_points(difference)} points and had this sign in "
        f"{good_years} of {years} years."
    )


def part_text(review: PartReview, settings: LearningSettings) -> str:
    """Return everything that a review says about a part, as sentences."""
    parts = [
        f"{part_title(review.strategy, review.part)}: "
        + _lower_first(live_text(review.live, review.horizon))
    ]
    difference = live_difference_text(review.live, settings)
    # The sentences of these verdicts give it themselves.
    if difference and review.verdict not in (PartVerdict.NOT_CLEAR, PartVerdict.DISAGREE):
        parts.append(difference)
    if review.backtest is not None:
        parts.append(backtest_text(review.backtest, review.good_years, review.years))
    return " ".join([*parts, verdict_text(review, settings)])


def verdict_text(review: PartReview, settings: LearningSettings) -> str:
    """Return the proposal for a part, or why there is none."""
    live, weight = review.live, review.weight
    match review.verdict:
        case PartVerdict.PROPOSED:
            return f"Proposed: {change_text(weight, review.new_weight)}."
        case PartVerdict.TOO_FEW_CASES:
            few = [
                f"{side.cases} live cases where it was {name}"
                for name, side in (("on", live.on), ("off", live.off))
                if side.cases < settings.min_cases
            ]
            return f"No proposal: only {' and '.join(few)}; {settings.min_cases} are needed."
        case PartVerdict.TOO_FEW_DATES:
            return (
                f"No proposal: only {live.by_date.dates} scan dates have live cases on both sides; "
                f"{settings.min_dates} are needed."
            )
        case PartVerdict.NO_DIFFERENCE:
            return "No proposal: there is no difference between on and off to go by."
        case PartVerdict.NOT_CLEAR:
            return f"No proposal: {_not_clear_text(live.by_date, settings.min_clear)}"
        case PartVerdict.DISAGREE:
            return (
                f"No proposal: {_difference_text(live.by_date)}, with an uncertainty of "
                f"{_size(live.by_date.standard_error)}, but in the backtest it was "
                f"{_points(review.backtest.overall.difference)}, so the two disagree."
            )
        case PartVerdict.TOO_FEW_YEARS:
            return (
                f"No proposal: the backtest has only {review.years} years with cases on both sides;"
                f" {settings.min_years} are needed."
            )
        case PartVerdict.YEARS_DISAGREE:
            return (
                f"No proposal: the backtest has this sign in only {review.good_years} of "
                f"{review.years} years; {100 * settings.min_good_years:.0f}% are needed."
            )
        case PartVerdict.AT_LIMIT:
            return (
                f"No proposal: its weight of {weight:g} is at the limit ({settings.min_weight:g} "
                f"to {settings.max_weight:g})."
            )
        case PartVerdict.OTHER_PART_FIRST:
            return (
                f"No proposal: the change of '{part_name(review.strategy, review.other_part)}' "
                "comes first. Weights count relative to each other within a strategy, so two "
                "changes at once would partly cancel."
            )
        case PartVerdict.WAITING:
            return (
                f"No new proposal: an earlier one, {change_text(weight, review.new_weight)}, "
                "still waits for you."
            )
        case PartVerdict.CHANGED_RECENTLY:
            return (
                f"No proposal: the weight of '{part_name(review.strategy, review.other_part)}' was "
                f"changed less than {settings.review_days} days ago. A strategy gets one change "
                "at a time."
            )
        case PartVerdict.LIVE_ONLY:
            return (
                "Never a proposal: the quality of companies in the past is not known, so no "
                "backtest can confirm it."
            )


def _difference_text(live: DateDifferences, decimals: int = 1) -> str:
    return (
        f"over {live.dates} scan dates the live difference was {_points(live.mean, decimals)} "
        "points on average"
    )


def _not_clear_text(live: DateDifferences, min_clear: float) -> str:
    error = live.standard_error
    needed = min_clear * error
    # More decimals where the difference would otherwise read as if it were large enough.
    decimals = next(
        (digits for digits in (1, 2) if rounded(abs(live.mean), digits) < rounded(needed, digits)),
        3,
    )
    return (
        f"{_difference_text(live, decimals)}, which is not clear: its uncertainty is "
        f"{_size(error, decimals)} points, and the difference would have to be at least "
        f"{_size(needed, decimals)}."
    )


def change_text(old: float, new: float) -> str:
    """Return a change of a weight in words."""
    return f"{'raise' if new > old else 'lower'} its weight from {old:g} to {new:g}"


def weight_proposal_text(proposal: WeightProposal, settings: LearningSettings) -> str:
    """Return a proposed change with the figures that it rests on."""
    difference = live_difference_text(proposal.live, settings)
    return (
        f"{part_title(proposal.strategy, proposal.part)}: "
        f"{_lower_first(live_text(proposal.live, proposal.horizon))} "
        f"{'' if difference is None else f'{difference} '}"
        f"{backtest_text(proposal.backtest, proposal.good_years, proposal.years)} "
        f"Proposed: {change_text(proposal.old_weight, proposal.new_weight)}."
    )


def weight_question(proposal: WeightProposal) -> str:
    """Return what the approval of a weight does, to be asked before it."""
    change = change_text(proposal.old_weight, proposal.new_weight)
    return (
        f"{part_title(proposal.strategy, proposal.part)}: {change}. {_new_ratings_text(proposal)} "
        "You can take the change back later."
    )


def undo_question(version: WeightsVersion) -> str:
    """Return what taking back a change does, to be asked before it."""
    return (
        f"{part_title(version.strategy, version.part)}: the change of its weight from "
        f"{version.old_weight:g} to {version.new_weight:g} is taken back. "
        f"{_new_ratings_text(version)}"
    )


def _new_ratings_text(change: WeightProposal | WeightsVersion) -> str:
    name = STRATEGIES[change.strategy].name.lower()
    return (
        f"This changes the {name} ratings from the next scan run on. The ratings of the stored "
        "scan stay as they are, but a check of a single stock uses the changed weight at once."
    )


def weights_in_effect_text(version: int, changed: int) -> str:
    """Return which weights are in effect.

    Args:
        version: Their version, 0 before the first approval.
        changed: How many of them differ from the settings file.
    """
    if not changed:
        return f"Version {version}, as in the settings file."
    differ = "1 weight differs" if changed == 1 else f"{changed} weights differ"
    return f"Version {version}: {differ} from the settings file."


def weights_version_text(version: WeightsVersion) -> str:
    """Return what a version of the weights changed."""
    name = part_title(version.strategy, version.part)
    if version.action is WeightAction.APPROVED:
        return (
            f"{name}: weight changed from {version.old_weight:g} to {version.new_weight:g} "
            f"(proposal {version.proposal_id})."
        )
    return (
        f"{name}: change {version.undoes} taken back, weight from {version.old_weight:g} to "
        f"{version.new_weight:g}."
    )


# Lessons


def category_text(lesson: LessonProposal) -> str:
    """Return the category that a lesson rests on."""
    return f"{CATEGORY_NAMES[lesson.kind]}: {lesson.value_name}"


def lesson_basis_text(lesson: LessonProposal) -> str:
    """Return the figures that a lesson rests on."""
    if lesson.cases == 0:
        return "It rests on no case."
    return (
        f"{category_text(lesson)}. {lesson.cases} scored outlooks: "
        f"{_share(lesson.true_share)} came true, {_share(lesson.mean_probability)} was stated on "
        "average."
    )


def not_approvable_text(lesson: LessonProposal, settings: LearningSettings) -> str | None:
    """Return why a lesson can never be approved; None if it can."""
    if lesson.is_sample:
        return "This is a sample and cannot be approved."
    if lesson.cases < settings.min_cases:
        return (
            f"It cannot be approved: it rests on only {lesson.cases} cases; "
            f"{settings.min_cases} are needed."
        )
    return None


def lesson_question() -> str:
    """Return what the approval of a lesson does, to be asked before it."""
    return (
        "The AI model is given this lesson with every explanation and check that it writes from "
        "now on. You can remove the lesson later."
    )


def remove_question() -> str:
    """Return what the removal of a lesson does, to be asked before it."""
    return (
        "The AI model is no longer given this lesson. Texts that are written already stay as they "
        "are."
    )


def lessons_in_effect_text(version: int, count: int) -> str:
    """Return which lessons are in effect."""
    used = {0: "no lesson", 1: "1 lesson"}.get(count, f"{count} lessons")
    return f"Version {version}, {used} in use."


def flag_text(flag: LessonFlag) -> str:
    """Return how the category of an approved lesson does by now."""
    if not flag.cases:
        return "No scored outlook is in its category now."
    now = (
        f"By now {_share(flag.true_share)} of {flag.cases} outlooks came true, "
        f"{_share(flag.mean_probability)} was stated on average."
    )
    if flag.needs_review:
        return f"{now} The pattern behind the lesson is gone: look at it again."
    return now


def lessons_version_text(version: LessonsVersion) -> str:
    """Return what a version of the lessons changed."""
    done = "approved" if version.action is LessonAction.APPROVED else "removed"
    return f"Lesson {version.proposal_id} {done}; {len(version.lessons)} in use."


def lessons_document(version: LessonsVersion) -> str:
    """Return the lessons in use as a Markdown text for the user to read."""
    lines = [
        "# Lessons for the AI model",
        "",
        f"Version {version.version}, {version.created_at:%Y-%m-%d}. Written by the application "
        "after every change. Editing this file changes nothing: approve and remove lessons in the "
        "application.",
        "",
    ]
    if not version.lessons:
        return "\n".join([*lines, "No lesson is in use.", ""])
    for number, entry in enumerate(version.lessons, start=1):
        lines += [f"{number}. {entry.lesson.text}", *_lesson_lines(entry), ""]
    return "\n".join(lines)


def _lesson_lines(entry: ApprovedLesson) -> list[str]:
    return [
        f"   - Why: {entry.lesson.why}",
        f"   - Rests on: {lesson_basis_text(entry.lesson)}",
        f"   - Approved on {entry.approved_at:%Y-%m-%d}, number {entry.id}.",
    ]


def lessons_no_key_text(problem: str) -> str:
    """Return that there are no lessons because the AI model has no key."""
    return f"No lessons were asked for. {problem}."


def too_few_outlooks_text(cases: int, needed: int) -> str:
    """Return that there are too few scored outlooks to ask for lessons."""
    return (
        f"No lessons were asked for: only {cases} outlooks of AI models are scored; "
        f"{needed} are needed."
    )


def lessons_cap_text(spent: float, cap: float) -> str:
    """Return that the cost limit of the day is reached."""
    return (
        f"No lessons were asked for: today's requests for lessons have cost {usd(spent)}, and the "
        f"limit per day is {usd(cap)} ([learning] max_cost_per_day_usd)."
    )


def lessons_failed_text(reason: str) -> str:
    """Return that the model gave no usable lessons."""
    return f"The AI model gave no usable lessons: {reason.strip().rstrip('.')}."


def lessons_proposed_text(count: int, cost: float) -> str:
    """Return how many lessons the AI model proposed, and what that cost."""
    found = {0: "no lesson: it saw no clear pattern", 1: "1 lesson"}.get(count, f"{count} lessons")
    return f"The AI model proposed {found}. This cost {usd(cost)}."


# Decisions


def weight_approved_text(version: WeightsVersion) -> str:
    """Return what the approval of a weight did."""
    return (
        f"Approved. {weights_version_text(version)} The weights are now version {version.version}; "
        "the next scan run uses them."
    )


def weight_taken_back_text(version: WeightsVersion) -> str:
    """Return what taking back a change did."""
    return (
        f"Taken back. {weights_version_text(version)} The weights are now version "
        f"{version.version}; the next scan run uses them."
    )


def lesson_approved_text(proposal_id: int, version: LessonsVersion) -> str:
    """Return what the approval of a lesson did."""
    return (
        f"Approved. Lesson {proposal_id} is given to the AI model from now on. The lessons are now "
        f"version {version.version}."
    )


def lesson_removed_text(lesson_id: int, version: LessonsVersion) -> str:
    """Return what the removal of a lesson did."""
    return f"Removed lesson {lesson_id}. The lessons are now version {version.version}."


def rejected_text(proposal_id: int) -> str:
    """Return that a proposal was rejected."""
    return f"Rejected proposal {proposal_id}. Nothing changes."


def unknown_proposal_text(proposal_id: int) -> str:
    """Return that there is no such proposal."""
    return f"There is no proposal {proposal_id}."


def unknown_change_text(version: int) -> str:
    """Return that no approved change has this number."""
    return f"There is no approved change of a weight with the number {version}."


def unknown_lesson_text(lesson_id: int) -> str:
    """Return that no lesson in use has this number."""
    return f"No lesson with the number {lesson_id} is in use."


def not_actionable_text(proposal: StoredProposal, settings: LearningSettings) -> str:
    """Return why a proposal cannot be decided about."""
    if isinstance(proposal.content, LessonProposal) and proposal.content.is_sample:
        return f"Proposal {proposal.id} is a sample and cannot be approved."
    cases = proposal.content.fewest_cases
    if cases < settings.min_cases:
        return (
            f"Proposal {proposal.id} rests on only {cases} cases; {settings.min_cases} are needed."
        )
    return f"Proposal {proposal.id} does not meet the rule for a proposal."


def decided_already_text(what: str, number: int, decision: str) -> str:
    """Return that something was decided before."""
    return f"The {what} {number} was {decision} already."


def outdated_text(proposal_id: int) -> str:
    """Return that a later review found that a proposal no longer holds."""
    return f"Proposal {proposal_id} is outdated: a later review found that it no longer holds."


def earlier_change_text(version: int, later: int) -> str:
    """Return that a later change of the same part has to be taken back first."""
    return f"Change {later} of the same part came after change {version}. Take that one back first."


def pause_text(change: WeightsVersion, until: datetime) -> str:
    """Return that a strategy was changed too recently for another change."""
    return (
        f"The weight of '{part_name(change.strategy, change.part)}' in the same strategy was "
        f"changed on {change.created_at:%Y-%m-%d}. Weights count relative to each other, so there "
        f"is one change at a time: the next one can be approved from {until:%Y-%m-%d} on."
    )


def weight_moved_text(proposal: WeightProposal, weight: float | None) -> str:
    """Return that a proposal was made for another weight than the one in effect."""
    now = "the part no longer exists" if weight is None else f"it is {weight:g} now"
    return (
        f"The proposal was made for a weight of {proposal.old_weight:g}, but {now}. "
        "The next review looks at it again."
    )


# State


def next_review_text(last: datetime | None, settings: Settings, moment: datetime) -> str:
    """Return when a scan run makes the next review.

    Args:
        last: When the last review with a live case was made; None if there is none.
        settings: Application settings.
        moment: The current time.
    """
    if last is None:
        return (
            "A scan run makes it as soon as the outcome of a logged stock is known. A review "
            "without any live case does not put it off."
        )
    due = next_review(last, settings)
    if moment >= due:
        return "A review is due: the next scan run makes it."
    return f"The first scan run from {due:%Y-%m-%d} on makes the next review."


def review_failed_text(reason: str) -> str:
    """Return the notice of a run whose review failed."""
    return f"The review of the results failed: {reason.strip().rstrip('.')}. The next run retries."


def review_stored_text(review: Review) -> str:
    """Return what a review on demand did."""
    return f"Review {review.id} is stored. {review.lessons_text}"


def period_text(review: Review) -> str:
    """Return which cases a review is about."""
    if review.first_day is None:
        return f"As of {review.last_day}. {NO_OUTCOME_TEXT}"
    return (
        f"As of {review.last_day}, on stocks logged since {review.first_day}. Backtest on prices "
        f"up to {review.backtest_as_of}."
    )


def summary_text(review: Review) -> str:
    """Return how the scored outlooks did over all."""
    summary = review.summary
    if not summary.cases:
        return "No outlook of an AI model is scored yet."
    return (
        f"{summary.cases} outlooks of AI models are scored: {_share(summary.true_share)} came "
        f"true, {_share(summary.mean_probability)} was stated on average."
    )


def too_few_scored_text(model: str, scored: int, needed: int) -> str:
    """Return that a model is told nothing about its record yet."""
    return f"Nothing yet: {scored} outlooks of {model} are scored, and {needed} are needed."


def record_text(record: OwnRecord) -> str:
    """Return the record of a model over all."""
    return (
        f"{record.came_true} of {record.cases} outlooks came true, as far as was known on "
        f"{record.until}."
    )


def too_few_cases_text(settings: LearningSettings) -> str:
    """Return the meaning of the mark of figures from too few cases."""
    return f"Fewer than {settings.min_cases} cases: too few to judge by or to propose anything."


def too_few_dates_text(settings: LearningSettings) -> str:
    """Return the meaning of the mark of a difference over too few scan dates."""
    return f"Fewer than {settings.min_dates} scan dates: too few to propose anything."


def miss_text(miss: Miss) -> str:
    """Return a wrong outlook as a sentence."""
    return outlook_sentence(miss.probability_percent, miss.horizon_sessions, miss.direction)


def day_text(day: date | None) -> str:
    """Return a day, or that there is none."""
    return "-" if day is None else day.isoformat()


def _moved(side: SideFigures) -> str:
    change = side.mean_return_percent
    if change is None:
        return "have no known return"
    shown = rounded(change, 1)
    if not shown:
        return "did not move on average"
    return f"{'rose' if shown > 0 else 'fell'} {abs(shown):.1f}% on average"


def _cases(side: SideFigures) -> str:
    return "1 case" if side.cases == 1 else f"{side.cases:,} cases"


def _upper_first(text: str) -> str:
    return text[0].upper() + text[1:]


def _points(difference: float, decimals: int = 1) -> str:
    shown = rounded(difference, decimals)
    # A small difference still has a sign, and the rule goes by the sign.
    return f"{shown:+.{decimals}f}" if shown else f"{rounded(difference, 3):+.3f}"


def _size(points: float, decimals: int = 1) -> str:
    """Return an uncertainty; a small one never reads as none."""
    shown = rounded(points, decimals)
    return f"{shown:.{decimals}f}" if shown or not points else f"{rounded(points, 3):.3f}"


def _share(share: float) -> str:
    return f"{rounded(100 * share, 1):.1f}%"


def _lower_first(text: str) -> str:
    return text[0].lower() + text[1:]
