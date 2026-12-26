"""What the user decides: approve or reject a proposal, take a change back, remove a lesson.

This is the only code that puts something learned into effect. A proposal is judged again from its
own figures when it is approved, whatever was stored about it.
"""

import logging
import sqlite3
from contextlib import closing
from datetime import datetime

from stock_scanner.config import Settings
from stock_scanner.learning import lessons as lesson_rules
from stock_scanner.learning import weights as weight_rules
from stock_scanner.learning.lessons import LessonProposal, LessonsVersion
from stock_scanner.learning.proposals import DecisionKind, StoredProposal, is_actionable
from stock_scanner.learning.review import next_review, pausing_change
from stock_scanner.learning.texts import (
    CHANGED_MEANWHILE_TEXT,
    LESSONS_FILE_FAILED_TEXT,
    decided_already_text,
    earlier_change_text,
    lesson_approved_text,
    lesson_removed_text,
    lessons_document,
    not_actionable_text,
    outdated_text,
    pause_text,
    rejected_text,
    unknown_change_text,
    unknown_lesson_text,
    unknown_proposal_text,
    weight_approved_text,
    weight_moved_text,
    weight_taken_back_text,
)
from stock_scanner.learning.weights import WeightAction, WeightProposal
from stock_scanner.storage.learning_store import LearningStore

logger = logging.getLogger(__name__)


class DecisionError(Exception):
    """A decision cannot be made. The message is for the user."""


class UnknownItemError(DecisionError):
    """There is no such proposal, change or lesson."""


def approve(proposal_id: int, settings: Settings, moment: datetime) -> str:
    """Approve a proposal and put it into effect; return what changed, as a sentence.

    Args:
        proposal_id: Id of the proposal.
        settings: The settings of the application, with or without approved weights.
        moment: The current time.

    Raises:
        DecisionError: If there is no such proposal (`UnknownItemError`), if it is not
            actionable, decided or outdated, or if a weight of the same strategy was changed less
            than `[learning] review_days` ago.
    """
    with closing(LearningStore(settings.storage.app_db)) as store:
        proposal = _decidable(store, proposal_id, settings)
        try:
            if isinstance(proposal.content, LessonProposal):
                return _approve_lesson(store, proposal, proposal.content, settings, moment)
            return _approve_weight(store, proposal, proposal.content, settings, moment)
        except sqlite3.IntegrityError as error:
            raise DecisionError(CHANGED_MEANWHILE_TEXT) from error


def reject(proposal_id: int, settings: Settings, moment: datetime) -> str:
    """Reject a proposal; the arguments and errors are those of `approve`."""
    with closing(LearningStore(settings.storage.app_db)) as store:
        _decidable(store, proposal_id, settings)
        try:
            store.reject(proposal_id, moment)
        except sqlite3.IntegrityError as error:
            raise DecisionError(CHANGED_MEANWHILE_TEXT) from error
    return rejected_text(proposal_id)


def undo_weight(version_number: int, settings: Settings, moment: datetime) -> str:
    """Take back an approved change of a weight, which makes a new version of the weights.

    Args:
        version_number: The version that the change made.
        settings: Application settings.
        moment: The current time.

    Raises:
        DecisionError: If there is no such change (`UnknownItemError`), if it was taken back
            already, or if a later change of the same part stands.
    """
    with closing(LearningStore(settings.storage.app_db)) as store:
        versions = store.weights_versions()
        change = next((entry for entry in versions if entry.version == version_number), None)
        if change is None or change.action is not WeightAction.APPROVED:
            raise UnknownItemError(unknown_change_text(version_number))
        if any(entry.undoes == version_number for entry in versions):
            raise DecisionError(decided_already_text("change", version_number, "taken back"))
        standing = weight_rules.standing_changes(versions)[change.strategy, change.part]
        if standing != change:
            raise DecisionError(earlier_change_text(version_number, standing.version))
        others = [entry for entry in versions if entry != change]
        # What was taken back before stays so: its own undoing is among the others.
        is_first = (change.strategy, change.part) not in weight_rules.standing_changes(others)
        version = weight_rules.version_without(versions[0], change, moment, is_first=is_first)
        try:
            store.add_weights(version)
        except sqlite3.IntegrityError as error:
            raise DecisionError(CHANGED_MEANWHILE_TEXT) from error
    return weight_taken_back_text(version)


def remove_lesson(lesson_id: int, settings: Settings, moment: datetime) -> str:
    """Remove an approved lesson, which makes a new version of the lessons.

    Args:
        lesson_id: Id of the lesson, which is that of its proposal.
        settings: Application settings.
        moment: The current time.

    Raises:
        UnknownItemError: If no such lesson is in effect.
    """
    with closing(LearningStore(settings.storage.app_db)) as store:
        newest = store.newest_lessons()
        if newest is None or lesson_id not in {entry.id for entry in newest.lessons}:
            raise UnknownItemError(unknown_lesson_text(lesson_id))
        version = lesson_rules.version_without(newest, lesson_id, moment)
        try:
            store.add_lessons(version)
        except sqlite3.IntegrityError as error:
            raise DecisionError(CHANGED_MEANWHILE_TEXT) from error
    return _with_file(lesson_removed_text(lesson_id, version), version, settings)


def _decidable(store: LearningStore, proposal_id: int, settings: Settings) -> StoredProposal:
    """Return a proposal that the user can decide about, or refuse."""
    proposal = store.proposal(proposal_id)
    if proposal is None:
        raise UnknownItemError(unknown_proposal_text(proposal_id))
    # Judged from the figures, and by the flag that was stored with them.
    if not (proposal.actionable and is_actionable(proposal.content, settings.learning)):
        raise DecisionError(not_actionable_text(proposal, settings.learning))
    if proposal.decision is not None:
        if proposal.decision.kind is DecisionKind.OUTDATED:
            raise DecisionError(outdated_text(proposal_id))
        raise DecisionError(
            decided_already_text("proposal", proposal_id, proposal.decision.kind.value)
        )
    return proposal


def _approve_weight(
    store: LearningStore,
    stored: StoredProposal,
    proposal: WeightProposal,
    settings: Settings,
    moment: datetime,
) -> str:
    newest = store.newest_weights()
    in_effect = weight_rules.with_weights(settings, newest)
    weight = weight_rules.current_weight(proposal.strategy, proposal.part, in_effect)
    if weight != proposal.old_weight:
        raise DecisionError(weight_moved_text(proposal, weight))
    changed = pausing_change(store.weights_versions(), proposal.strategy, settings, moment)
    if changed is not None:
        raise DecisionError(pause_text(changed, next_review(changed.created_at, settings)))
    version = weight_rules.next_version(newest, stored.id, proposal, moment)
    store.approve_weight(stored.id, version)
    return weight_approved_text(version)


def _approve_lesson(
    store: LearningStore,
    stored: StoredProposal,
    lesson: LessonProposal,
    settings: Settings,
    moment: datetime,
) -> str:
    version = lesson_rules.version_with(store.newest_lessons(), stored.id, lesson, moment)
    store.approve_lesson(stored.id, version)
    return _with_file(lesson_approved_text(stored.id, version), version, settings)


def _with_file(message: str, version: LessonsVersion, settings: Settings) -> str:
    """Write the lessons to their file. The database counts, so a failure is only told."""
    path = settings.learning.lessons_file
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(lessons_document(version), encoding="utf-8")
    except OSError:
        logger.exception("Writing %s failed", path)
        return f"{message} {LESSONS_FILE_FAILED_TEXT}"
    return message
