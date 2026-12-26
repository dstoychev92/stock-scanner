"""Fakes and builders for the tests of the written explanations."""

from collections import deque
from collections.abc import Iterable
from copy import deepcopy
from dataclasses import dataclass, field, replace
from typing import Any

from stock_scanner.backtest.result import BacktestResult, Regime
from stock_scanner.backtest.subjects import Subject
from stock_scanner.explain.provider import ExplanationRequest, ModelReply, Usage

USAGE = Usage(1000, 200)

# Passes the checks for a stock with at least one news item.
GOOD_ANSWER: dict[str, Any] = {
    "why_now": "It trends up.",
    "company_quality": "Sound figures.",
    "what_to_expect": "Past cases did about as well as the baseline.",
    "outlook": {
        "direction": "above",
        "probability_percent": 55,
        "horizon_sessions": 20,
        "difference_from_base_rate": "No reason to differ.",
    },
    "risks": ["The market may fall."],
    "invalidation": "Below the level the trend is broken.",
    "news": {
        "relevant": True,
        "summary": "One order was won.",
        "claims": [{"text": "An order was won.", "news_ids": ["N1"]}],
    },
    "news_adjustment": {
        "points": -10,
        "reason": "The order is small.",
        "news_id": "N1",
        "news_kind": "product_or_contract",
    },
}


def answer_with(path: str, value: object) -> dict[str, Any]:
    """Return the good answer with the value at a path such as `news.relevant` replaced."""
    answer = deepcopy(GOOD_ANSWER)
    *parents, last = path.split(".")
    part = answer
    for name in parents:
        part = part[name]
    part[last] = value
    return answer


@dataclass
class FakeModel:
    """Gives prepared answers or errors in order, then good ones; records the requests."""

    outcomes: Iterable[dict[str, Any] | Exception] = ()
    requests: list[ExplanationRequest] = field(default_factory=list)
    good: dict[str, Any] = field(default_factory=lambda: GOOD_ANSWER)

    def __post_init__(self) -> None:
        self._outcomes = deque(self.outcomes)

    def explain(self, request: ExplanationRequest) -> ModelReply:
        self.requests.append(request)
        outcome = self._outcomes.popleft() if self._outcomes else self.good
        if isinstance(outcome, Exception):
            raise outcome
        return ModelReply(outcome, USAGE, "fake-1-dated")


def with_share(
    backtest: BacktestResult,
    subject: Subject,
    share: float,
    *,
    cases: int = 40,
    enough: bool = True,
    horizon: int = 20,
) -> BacktestResult:
    """Return a backtest in which a subject has this share of gains, over all days."""
    template = backtest.statistics[0]
    changed = replace(
        template,
        subject=subject,
        horizon=horizon,
        regime=Regime.ALL,
        summary=replace(template.summary, positive_share=share, cases=cases),
        enough_cases=enough,
    )
    others = [
        statistic
        for statistic in backtest.statistics
        if (statistic.subject, statistic.horizon, statistic.regime)
        != (subject, horizon, Regime.ALL)
    ]
    return replace(backtest, statistics=[*others, changed])
