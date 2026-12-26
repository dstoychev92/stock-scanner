"""The answer that a model must give for one stock.

The schema says only which values there are and of what type. Structured outputs do not
enforce ranges, so `checks.py` does. The descriptions are part of what the model reads.
"""

from enum import StrEnum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

# A probability below 50 would mean that the other direction is the likelier one.
MIN_PROBABILITY = 50
MAX_PROBABILITY = 99
MIN_RISKS = 1
MAX_RISKS = 5


class Direction(StrEnum):
    """Where the close at the end of the horizon is expected, against today's close."""

    ABOVE = "above"
    BELOW = "below"


class NewsKind(StrEnum):
    """What the news behind a news adjustment is about."""

    EARNINGS_REPORT = "earnings_report"
    GUIDANCE = "guidance"
    ANALYST_RATING = "analyst_rating"
    FINANCING = "offering_or_financing"
    MERGER = "merger_or_acquisition"
    PRODUCT = "product_or_contract"
    LEGAL = "legal_or_regulatory"
    MANAGEMENT = "management_change"
    ECONOMY = "sector_or_economy"
    OTHER = "other"
    NONE = "none"


class AnswerPart(BaseModel):
    """Base of all parts: every value is required, unknown ones are errors, types are strict."""

    model_config = ConfigDict(extra="forbid", frozen=True)


class OutlookAnswer(AnswerPart):
    """The expected direction, how likely it is, and over how many sessions."""

    direction: Direction
    probability_percent: int = Field(strict=True)
    horizon_sessions: int = Field(strict=True)
    difference_from_base_rate: str = Field(
        description="One or two sentences: why the probability differs from the base rate, or "
        "that there is no reason to differ."
    )


class NewsClaim(AnswerPart):
    """One statement about the news and the ids of the news items that it rests on."""

    text: str
    news_ids: list[str]


class NewsAnswer(AnswerPart):
    """What the relevant news says."""

    relevant: bool = Field(strict=True)
    summary: str
    claims: list[NewsClaim]


class NewsAdjustmentAnswer(AnswerPart):
    """By how many points the news changes the ratings, and why."""

    points: int = Field(strict=True)
    reason: str = Field(description="One sentence.")
    news_id: str | None = Field(
        description="The id of the news item relied on; null when points is 0."
    )
    news_kind: NewsKind = Field(
        description="What that news item is about; none when points is 0, and only then."
    )


class Answer(AnswerPart):
    """The explanation of one stock."""

    why_now: str
    company_quality: str
    what_to_expect: str
    outlook: OutlookAnswer
    risks: list[str]
    invalidation: str
    news: NewsAnswer
    news_adjustment: NewsAdjustmentAnswer


def answer_schema() -> dict[str, Any]:
    """Return the JSON schema of `Answer`."""
    return Answer.model_json_schema()
