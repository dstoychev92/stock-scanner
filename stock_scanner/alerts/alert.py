"""An alert as it is found, logged and ended."""

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import date, datetime
from enum import StrEnum

from stock_scanner.alerts.definitions import TRIGGERS, AlertLevel, FactId, TriggerId

# A date is written as in ISO 8601, so that a fact is always a value of JSON.
Fact = float | str
Facts = Mapping[FactId, Fact]


class EndReason(StrEnum):
    """Why an alert is over."""

    CONDITION_ENDED = "condition_ended"
    AGED = "aged"
    SOLD = "sold"
    NO_BASIS = "no_basis"


# These come from the records of the user. If the position is open all the same, the record that
# ended the alert was corrected, and what it was about can be logged again at once.
RECORD_REASONS = frozenset({EndReason.SOLD, EndReason.NO_BASIS})


@dataclass(frozen=True)
class Finding:
    """What a rule found.

    Attributes:
        trigger: The rule.
        happened_on: The session on which it happened, or since which it holds.
        facts: The numbers, dates and names of the sentence about it.
        sign: The warning sign that it is about; None for all other triggers.
        purchase_id: The purchase whose stored level or plan it is about; None if it is about none.
    """

    trigger: TriggerId
    happened_on: date
    facts: Facts = field(default_factory=dict)
    sign: str | None = None
    purchase_id: int | None = None


@dataclass(frozen=True)
class CheckedRule:
    """What came of one rule for one position.

    Attributes:
        findings: What it found, oldest first; empty if nothing.
        not_checked: Why it could not be checked, or not completely, as a sentence. An alert that
            is current then stays so: not knowing is no reason to end it.
    """

    findings: tuple[Finding, ...] = ()
    not_checked: str | None = None


@dataclass(frozen=True)
class AlertEnd:
    """Since when an alert is over, and why."""

    day: date
    reason: EndReason


@dataclass(frozen=True)
class LoggedAlert:
    """An alert of the log.

    Attributes:
        id: Its id.
        ticker: The stock; None for the alert about the market.
        opened_on: The date on which the position was opened; None likewise. Together with the
            ticker it names the position, whose id can change.
        finding: What was found.
        first_logged_on: The date of the scan with which it was found.
        logged_at: When that was.
        end: Its end; None while it is current.
        seen_at: When the user marked it as seen; None if not.
    """

    id: int
    ticker: str | None
    opened_on: date | None
    finding: Finding
    first_logged_on: date
    logged_at: datetime
    end: AlertEnd | None = None
    seen_at: datetime | None = None

    @property
    def trigger(self) -> TriggerId:
        """What raised it."""
        return self.finding.trigger

    @property
    def level(self) -> AlertLevel:
        """How serious it is by the registry of today, also if it was logged with another level."""
        return TRIGGERS[self.trigger].level

    @property
    def happened_on(self) -> date:
        """The session on which it happened, or since which it holds."""
        return self.finding.happened_on

    @property
    def is_current(self) -> bool:
        """Whether it is not over."""
        return self.end is None

    @property
    def order(self) -> tuple[int, int, int, int]:
        """The order in which alerts are shown: by level, the newest first, then by trigger."""
        return (
            list(AlertLevel).index(self.level),
            -self.happened_on.toordinal(),
            list(TRIGGERS).index(self.trigger),
            self.id,
        )


@dataclass(frozen=True)
class PositionCheck:
    """The last check of a position, or of the market.

    Attributes:
        ticker: The stock; None for the market.
        scan_date: The scan that it was checked with.
        not_checked: The triggers that could not be checked, with the reasons as sentences.
    """

    ticker: str | None
    scan_date: date
    not_checked: tuple[tuple[TriggerId, str], ...] = ()
