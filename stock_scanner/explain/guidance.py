"""What a model is told beyond the data about the stock: its own record and the approved lessons.

Both are parts of the input document and so of its fingerprint: a stored text is not used again
once they have changed. The instructions (`prompt.py`) say what they are.
"""

import json
from dataclasses import dataclass
from datetime import date
from typing import Any

# The parts of the document.
APPROVED_LESSONS = "approved_lessons"
OWN_RECORD = "own_record"
GUIDANCE_PARTS = (APPROVED_LESSONS, OWN_RECORD)

NO_LESSONS_TEXT = "No lesson has been approved yet."


@dataclass(frozen=True)
class GivenLesson:
    """A lesson as a model is given it.

    Attributes:
        text: What to weigh differently.
        cases: The number of scored outlooks that it was drawn from.
        approved_on: The day on which the user approved it.
    """

    text: str
    cases: int
    approved_on: date


@dataclass(frozen=True)
class RecordBand:
    """The scored outlooks of one horizon whose probability was in a band.

    Attributes:
        horizon: Sessions of the outlooks.
        lower: Lower end of the band in percent, included.
        upper: Upper end; included only at 100.
        cases: Number of outlooks, at least one.
        came_true: How many of them came true.
    """

    horizon: int
    lower: int
    upper: int
    cases: int
    came_true: int


@dataclass(frozen=True)
class OwnRecord:
    """How the outlooks of one model ended, as far as it was known on a day.

    Attributes:
        until: That day.
        cases: Number of scored outlooks.
        came_true: How many of them came true.
        bands: The same by horizon and stated probability, without empty ones.
    """

    until: date
    cases: int
    came_true: int
    bands: tuple[RecordBand, ...]


@dataclass(frozen=True)
class Guidance:
    """What a model is told about itself.

    Attributes:
        lessons_version: The version of the lessons; 0 if none was ever approved.
        lessons: The lessons in effect.
        own_record: Its record; None as long as it has too few scored outlooks.
    """

    lessons_version: int = 0
    lessons: tuple[GivenLesson, ...] = ()
    own_record: OwnRecord | None = None


NO_GUIDANCE = Guidance()


@dataclass(frozen=True)
class GivenGuidance:
    """What the log keeps of the guidance in a document."""

    lessons_version: int
    own_record_given: bool


def guidance_parts(guidance: Guidance) -> dict[str, Any]:
    """Return the parts of the document. Without a record there is no word about it."""
    lessons = [
        {
            "number": number,
            "lesson": lesson.text,
            "cases": lesson.cases,
            "approved_on": lesson.approved_on.isoformat(),
        }
        for number, lesson in enumerate(guidance.lessons, start=1)
    ]
    parts: dict[str, Any] = {
        APPROVED_LESSONS: {
            "version": guidance.lessons_version,
            "lessons": lessons,
            **({} if lessons else {"note": NO_LESSONS_TEXT}),
        }
    }
    record = guidance.own_record
    if record is not None:
        parts[OWN_RECORD] = {
            "known_until": record.until.isoformat(),
            "outlooks": record.cases,
            "came_true": record.came_true,
            "by_horizon_and_probability": [
                {
                    "horizon_sessions": band.horizon,
                    "probability_from": band.lower,
                    "probability_to": band.upper,
                    "outlooks": band.cases,
                    "came_true": band.came_true,
                }
                for band in record.bands
            ],
        }
    return parts


def given_guidance(document: str) -> GivenGuidance:
    """Return what a stored input document said; one from before there was guidance had none."""
    parts = json.loads(document)
    return GivenGuidance(
        lessons_version=parts.get(APPROVED_LESSONS, {}).get("version", 0),
        own_record_given=OWN_RECORD in parts,
    )
