"""A proposal as it is stored, and the one rule for whether it can be approved. Pure."""

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum

from stock_scanner.config import LearningSettings
from stock_scanner.learning.lessons import LessonProposal, can_be_approved
from stock_scanner.learning.weights import PartVerdict, WeightProposal, judge_part

Proposal = WeightProposal | LessonProposal


class ProposalKind(StrEnum):
    """What a proposal would change."""

    WEIGHT = "weight"
    LESSON = "lesson"


class DecisionKind(StrEnum):
    """What became of a proposal. `outdated`: a later review found that it no longer holds."""

    APPROVED = "approved"
    REJECTED = "rejected"
    OUTDATED = "outdated"


@dataclass(frozen=True)
class Decision:
    """What became of a proposal, and when."""

    kind: DecisionKind
    decided_at: datetime


@dataclass(frozen=True)
class StoredProposal:
    """A proposal in the store.

    Attributes:
        id: Its number.
        review_id: The review that made it.
        actionable: Whether it could be approved when it was made.
        content: The proposal.
        decision: What became of it; None as long as it is open.
    """

    id: int
    review_id: int
    actionable: bool
    content: Proposal
    decision: Decision | None

    @property
    def kind(self) -> ProposalKind:
        """What it would change."""
        is_weight = isinstance(self.content, WeightProposal)
        return ProposalKind.WEIGHT if is_weight else ProposalKind.LESSON

    @property
    def is_waiting(self) -> bool:
        """Whether the user can decide about it."""
        return self.actionable and self.decision is None


def is_actionable(proposal: Proposal, settings: LearningSettings) -> bool:
    """Return whether a proposal can be approved.

    It is judged again from its own figures, however it was made: a weight by the whole rule, a
    lesson by its number of cases. Nothing with fewer than `[learning] min_cases` cases passes.
    """
    if isinstance(proposal, LessonProposal):
        return can_be_approved(proposal, settings)
    judged = judge_part(proposal.old_weight, proposal.live, proposal.backtest, settings)
    return judged.verdict is PartVerdict.PROPOSED and judged.new_weight == proposal.new_weight
