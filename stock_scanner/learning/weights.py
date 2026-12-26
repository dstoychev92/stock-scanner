"""When a changed weight is proposed, and how approved weights get into the settings. Pure.

The rule was fixed before the first review of real data: do not tune it on the results. Live
results and the backtest have to agree, because each alone is weak: the live cases are few and all
from one stretch of the market, and the backtest found no weights that hold up. Weights count only
relative to the others of their strategy, so a review changes one part per strategy at most.
"""

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum

from stock_scanner.config import LearningSettings, Settings
from stock_scanner.learning.parts import LiveFigures, PartHistory
from stock_scanner.numeric import without_rounding_errors
from stock_scanner.strategies import Strategy

# The weights that differ from the settings file, by strategy and part.
Weights = Mapping[Strategy, Mapping[str, float]]


class PartVerdict(StrEnum):
    """What a review says about the weight of a part."""

    PROPOSED = "proposed"
    TOO_FEW_CASES = "too_few_cases"
    TOO_FEW_DATES = "too_few_dates"
    NO_DIFFERENCE = "no_difference"
    NOT_CLEAR = "not_clear"
    DISAGREE = "disagree"
    TOO_FEW_YEARS = "too_few_years"
    YEARS_DISAGREE = "years_disagree"
    AT_LIMIT = "at_limit"
    OTHER_PART_FIRST = "other_part_first"
    WAITING = "waiting"
    CHANGED_RECENTLY = "changed_recently"
    LIVE_ONLY = "live_only"


class WeightAction(StrEnum):
    """What made a new version of the weights."""

    APPROVED = "approved"
    TAKEN_BACK = "taken_back"


@dataclass(frozen=True)
class WeightJudgement:
    """What the rule says about a part.

    Attributes:
        verdict: Whether a change is proposed, or why not.
        new_weight: The proposed weight; None if none is proposed.
        good_years: Years of the backtest with the same sign as its difference over everything.
        years: Its years with cases on both sides.
    """

    verdict: PartVerdict
    new_weight: float | None
    good_years: int
    years: int


@dataclass(frozen=True)
class WeightProposal:
    """A change of one weight, with the figures it rests on.

    Attributes:
        strategy: The strategy.
        part: Id of its component.
        horizon: Sessions over which the returns were measured.
        old_weight: The weight in effect at the review.
        new_weight: The proposed one.
        live: What followed the logged stocks.
        backtest: What followed on past prices.
        good_years: As in `WeightJudgement`.
        years: Likewise.
    """

    strategy: Strategy
    part: str
    horizon: int
    old_weight: float
    new_weight: float
    live: LiveFigures
    backtest: PartHistory
    good_years: int
    years: int

    @property
    def fewest_cases(self) -> int:
        """The number of live cases on the side that has fewer."""
        return self.live.fewest_cases


@dataclass(frozen=True)
class WeightsVersion:
    """One version of the weights, made by one change.

    Attributes:
        version: Its number, from 1 on. Version 0 is the settings file.
        created_at: When the user decided.
        action: Whether a proposal was approved, or such a change taken back.
        proposal_id: The proposal that the change came from.
        undoes: The version whose change was taken back; None for an approval.
        strategy: The strategy of the changed part.
        part: Id of the part.
        old_weight: Its weight before.
        new_weight: Its weight from then on.
        weights: All weights of this version that approvals changed.
    """

    version: int
    created_at: datetime
    action: WeightAction
    proposal_id: int
    undoes: int | None
    strategy: Strategy
    part: str
    old_weight: float
    new_weight: float
    weights: dict[Strategy, dict[str, float]] = field(default_factory=dict)


def judge_part(
    weight: float, live: LiveFigures, backtest: PartHistory, settings: LearningSettings
) -> WeightJudgement:
    """Return what the rule says about the weight of a part.

    A change is proposed only if there are enough live cases on both sides and enough scan dates,
    the live difference over these dates is clear, it has the same sign as that of the backtest, and
    the backtest has it in enough of its years. Which part of a strategy comes first, and whether
    the strategy was changed recently, is decided by the review.

    Args:
        weight: The weight in effect.
        live: What followed the logged stocks.
        backtest: What followed on past prices.
        settings: The limits of the rule.
    """
    sign = backtest.overall.sign
    counted = [year.figures.sign for year in backtest.years if year.figures.fewest_cases > 0]
    good = sum(own == sign for own in counted) if sign else 0

    def judged(verdict: PartVerdict, new_weight: float | None = None) -> WeightJudgement:
        return WeightJudgement(verdict, new_weight, good, len(counted))

    if live.fewest_cases < settings.min_cases:
        return judged(PartVerdict.TOO_FEW_CASES)
    if live.by_date.dates < settings.min_dates:
        return judged(PartVerdict.TOO_FEW_DATES)
    if not live.by_date.sign or not sign:
        return judged(PartVerdict.NO_DIFFERENCE)
    if not live.by_date.is_clear(settings):
        return judged(PartVerdict.NOT_CLEAR)
    if live.by_date.sign != sign:
        return judged(PartVerdict.DISAGREE)
    if len(counted) < settings.min_years:
        return judged(PartVerdict.TOO_FEW_YEARS)
    if good / len(counted) < settings.min_good_years:
        return judged(PartVerdict.YEARS_DISAGREE)
    stepped = min(
        max(weight + sign * settings.weight_step, settings.min_weight), settings.max_weight
    )
    new_weight = float(without_rounding_errors(stepped))
    # A weight of the settings file can lie outside the limits. It is never moved the wrong way.
    if (new_weight - weight) * sign <= 0:
        return judged(PartVerdict.AT_LIMIT)
    return judged(PartVerdict.PROPOSED, new_weight)


def current_weight(strategy: Strategy, part: str, settings: Settings) -> float | None:
    """Return the weight of a part in some settings; None if they do not have the part."""
    return settings.strategies.of(strategy).weights.get(part)


def with_weights(settings: Settings, version: WeightsVersion | None) -> Settings:
    """Return the settings with the weights of a version put in; the same ones for version 0.

    A weight of a part that the settings no longer have is left out.
    """
    if version is None:
        return settings
    strategies = settings.strategies
    changed = {}
    for strategy, weights in version.weights.items():
        own = strategies.of(strategy)
        components = {
            name: component.model_copy(update={"weight": weights.get(name, component.weight)})
            for name, component in own.components.items()
        }
        changed[strategy.value] = own.model_copy(update={"components": components})
    return settings.model_copy(
        update={
            "strategies": strategies.model_copy(
                update={**changed, "weights_version": version.version}
            )
        }
    )


def next_version(
    newest: WeightsVersion | None,
    proposal_id: int,
    proposal: WeightProposal,
    moment: datetime,
) -> WeightsVersion:
    """Return the version that an approved proposal makes of the newest one."""
    before = {} if newest is None else newest.weights
    own = {**before.get(proposal.strategy, {}), proposal.part: proposal.new_weight}
    return WeightsVersion(
        version=1 if newest is None else newest.version + 1,
        created_at=moment,
        action=WeightAction.APPROVED,
        proposal_id=proposal_id,
        undoes=None,
        strategy=proposal.strategy,
        part=proposal.part,
        old_weight=proposal.old_weight,
        new_weight=proposal.new_weight,
        weights={**before, proposal.strategy: own},
    )


def standing_changes(versions: list[WeightsVersion]) -> dict[tuple[Strategy, str], WeightsVersion]:
    """Return per part the newest approved change that was not taken back.

    Only that one can be taken back: an earlier change of the same part lies beneath it.

    Args:
        versions: All versions, in any order.
    """
    undone = {version.undoes for version in versions}
    standing = {}
    for version in sorted(versions, key=lambda entry: entry.version):
        if version.action is WeightAction.APPROVED and version.version not in undone:
            standing[version.strategy, version.part] = version
    return standing


def version_without(
    newest: WeightsVersion, change: WeightsVersion, moment: datetime, *, is_first: bool
) -> WeightsVersion:
    """Return the version that taking back a change makes of the newest one.

    Args:
        newest: The version in effect.
        change: The change, one of `standing_changes`.
        moment: When the user decided.
        is_first: Whether no earlier change of the same part stands. Then the part has the weight
            of the settings file again, whatever that is.
    """
    own = dict(newest.weights.get(change.strategy, {}))
    if is_first:
        own.pop(change.part, None)
    else:
        own[change.part] = change.old_weight
    weights = {**newest.weights, change.strategy: own}
    return WeightsVersion(
        version=newest.version + 1,
        created_at=moment,
        action=WeightAction.TAKEN_BACK,
        proposal_id=change.proposal_id,
        undoes=change.version,
        strategy=change.strategy,
        part=change.part,
        old_weight=change.new_weight,
        new_weight=change.old_weight,
        weights={strategy: parts for strategy, parts in weights.items() if parts},
    )
