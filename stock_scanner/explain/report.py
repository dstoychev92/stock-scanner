"""What one run of the explanation step did."""

from dataclasses import dataclass, field
from enum import StrEnum

from stock_scanner.explain.provider import NO_USAGE, Usage


class StopReason(StrEnum):
    """Why a run ended before every stock had its turn."""

    KEY = "key"
    BAD_REQUEST = "bad_request"
    UNAVAILABLE = "unavailable"
    COST_CAP = "cost_cap"


@dataclass(frozen=True)
class ExplainReport:
    """Result of one run. Every requested ticker is counted once.

    Attributes:
        tickers: The tickers asked for.
        written: Tickers with a new explanation.
        reused: Tickers whose stored explanation still fits.
        failed: Tickers without an explanation, with the reason.
        not_attempted: Tickers that were not tried because the run was stopped.
        stop_reason: Why it was stopped; None if it was not.
        stop_detail: The same in words.
        usage: The tokens of this run, those of failed requests included.
        cost_usd: What they cost.
        is_sample: Whether code wrote the explanations instead of an AI model.
    """

    tickers: list[str]
    written: list[str] = field(default_factory=list)
    reused: list[str] = field(default_factory=list)
    failed: dict[str, str] = field(default_factory=dict)
    not_attempted: list[str] = field(default_factory=list)
    stop_reason: StopReason | None = None
    stop_detail: str | None = None
    usage: Usage = NO_USAGE
    cost_usd: float = 0.0
    is_sample: bool = False
