"""The checks of an answer, the sample model, the instructions, the costs and the texts."""

import hashlib
import json

import pytest

from stock_scanner.backtest.result import BacktestResult
from stock_scanner.backtest.subjects import Subject, SubjectKind
from stock_scanner.config import Settings
from stock_scanner.explain.checks import checked_explanation
from stock_scanner.explain.cost import usage_cost
from stock_scanner.explain.explanation import NewsAdjustment
from stock_scanner.explain.inputs import StockInput, build_input
from stock_scanner.explain.prompt import PROMPT_VERSION, system_prompt
from stock_scanner.explain.provider import (
    NO_USAGE,
    ExplanationRequest,
    InvalidAnswerError,
    Usage,
)
from stock_scanner.explain.report import ExplainReport, StopReason
from stock_scanner.explain.sample import SampleModel
from stock_scanner.explain.schema import Direction, NewsKind, answer_schema
from stock_scanner.explain.texts import (
    NEWS_KIND_NAMES,
    SAMPLE_MARKER,
    adjustment_text,
    base_rate_text,
    explain_notice,
    outlook_text,
)
from stock_scanner.scan import ScanResult
from tests.company_helpers import news_item
from tests.explain_helpers import GOOD_ANSWER, answer_with, with_share
from tests.helpers import tune

SmallScan = tuple[ScanResult, BacktestResult]

# The version of the instructions, and the SHA-256 of their text with the default settings.
PINNED_PROMPT = ("5", "72bca6db2053a2b13fec4fcf5181d308e24cdb3049dc230d140a891f32af5d6d")


@pytest.fixture
def stock(small_scan: SmallScan, settings: Settings) -> StockInput:
    scan, backtest = small_scan
    return build_input(scan, scan.rows[0], backtest, [news_item(7)], settings)


def test_a_good_answer(stock: StockInput, settings: Settings) -> None:
    explanation = checked_explanation(GOOD_ANSWER, stock, settings)
    source = explanation.news.claims[0].sources[0]
    assert (source.id, source.headline, source.link) == ("N1", "Headline 7", "https://news/7")
    assert source.date.isoformat() == "2026-12-22"
    assert explanation.news_adjustment.source == source
    assert explanation.news_adjustment.news_kind is NewsKind.PRODUCT
    rating = explanation.ratings["medium_term"]
    assert (rating.base, rating.adjustment, rating.final) == pytest.approx((190 / 3, -10, 160 / 3))
    assert explanation.outlook.base_rate == stock.base_rates[20]
    assert explanation.invalidation.price is None
    assert outlook_text(explanation.outlook) == (
        "55% that the close in 20 sessions is above today's close."
    )
    assert base_rate_text(explanation.outlook) == (
        "33.3% of 93 cases, from all stock-days, because too few had the same active signal groups."
    )
    assert adjustment_text(rating, explanation) == (
        "Base 63.3, news -10: The order is small, final 53.3"
    )


@pytest.mark.parametrize(
    ("path", "value", "reason"),
    [
        ("why_now", " ", "why_now is empty"),
        ("company_quality", "", "company_quality is empty"),
        ("what_to_expect", "", "what_to_expect is empty"),
        ("invalidation", "", "invalidation is empty"),
        ("outlook.difference_from_base_rate", "", "difference_from_base_rate is empty"),
        ("news.summary", "", "news.summary is empty"),
        ("news_adjustment.reason", "", "news_adjustment.reason is empty"),
        ("risks", ["a", ""], "risks.1 is empty"),
        ("risks", [], "0 risks instead of 1 to 5"),
        ("risks", ["a"] * 6, "6 risks instead of 1 to 5"),
        ("outlook.horizon_sessions", 21, "a horizon of 21 sessions"),
        ("outlook.probability_percent", 49, "a probability of 49%"),
        ("outlook.probability_percent", 100, "a probability of 100%"),
        ("outlook.probability_percent", 60.5, "wrong form: outlook.probability_percent"),
        ("outlook.direction", "sideways", "wrong form: outlook.direction"),
        ("news.claims", [{"text": "a", "news_ids": []}], "without a news item"),
        ("news.claims", [{"text": "", "news_ids": ["N1"]}], "news.claims.0 is empty"),
        ("news.claims", [{"text": "a", "news_ids": ["N1", "N2"]}], "'N2', which is not in"),
        ("news.relevant", False, "without relevant news"),
        ("news_adjustment.points", 16, "a news adjustment of 16 points, which is not between"),
        ("news_adjustment.points", -16, "a news adjustment of -16 points, which is not between"),
        ("news_adjustment.points", 0, "a news item for a news adjustment of 0"),
        ("news_adjustment.news_id", None, "points without a news item"),
        ("news_adjustment.news_id", "https://news/7", "which is not in the input"),
        ("news_adjustment.news_kind", "none", "points without a kind of news"),
        ("news_adjustment.news_kind", "rumour", "wrong form: news_adjustment.news_kind"),
        ("price_target", 500, "wrong form: price_target"),
    ],
)
def test_answers_that_break_a_rule(
    stock: StockInput, settings: Settings, path: str, value: object, reason: str
) -> None:
    with pytest.raises(InvalidAnswerError) as caught:
        checked_explanation(answer_with(path, value), stock, settings)
    assert reason in str(caught.value)
    assert caught.value.may_retry


def test_a_missing_value_is_an_error(stock: StockInput, settings: Settings) -> None:
    answer = {name: value for name, value in GOOD_ANSWER.items() if name != "risks"}
    with pytest.raises(InvalidAnswerError, match="risks"):
        checked_explanation(answer, stock, settings)


def test_no_kind_of_news_without_points(stock: StockInput, settings: Settings) -> None:
    unchanged = {"points": 0, "reason": "Nothing.", "news_id": None}
    with pytest.raises(InvalidAnswerError, match="'guidance' for an adjustment of 0 points"):
        checked_explanation(
            answer_with("news_adjustment", {**unchanged, "news_kind": "guidance"}), stock, settings
        )
    explanation = checked_explanation(
        answer_with("news_adjustment", {**unchanged, "news_kind": "none"}), stock, settings
    )
    assert explanation.news_adjustment.news_kind is NewsKind.NONE


def test_the_kind_of_news_of_an_older_explanation_is_not_known() -> None:
    old = NewsAdjustment.model_validate({"points": 3, "reason": "Old.", "source": None})
    assert old.news_kind is None
    assert set(NEWS_KIND_NAMES) == set(NewsKind)


def test_limits_themselves_are_allowed(stock: StockInput, settings: Settings) -> None:
    for points in (-15, 15):
        checked_explanation(answer_with("news_adjustment.points", points), stock, settings)
    for percent in (50, 99):
        checked_explanation(answer_with("outlook.probability_percent", percent), stock, settings)


def strings_of(value: object) -> list[str]:
    if isinstance(value, dict):
        return [text for part in value.values() for text in strings_of(part)]
    if isinstance(value, list):
        return [text for part in value for text in strings_of(part)]
    return [value] if isinstance(value, str) else []


def ask_sample(stock: StockInput, settings: Settings) -> dict:
    request = ExplanationRequest(system_prompt(settings), stock.text, answer_schema(), "sample")
    reply = SampleModel().explain(request)
    assert reply == SampleModel().explain(request)
    assert reply.usage == NO_USAGE
    return reply.answer


@pytest.mark.parametrize(
    ("share", "direction", "percent"),
    [
        (0.624, "above", 62),
        (0.5, "above", 50),
        (0.4996, "above", 50),
        (0.3, "below", 70),
        (1.0, "above", 99),
        (0.0, "below", 99),
    ],
)
def test_sample_answers(
    small_scan: SmallScan, settings: Settings, share: float, direction: str, percent: int
) -> None:
    scan, backtest = small_scan
    groups = Subject(SubjectKind.GROUPS, "none")
    backtest = with_share(backtest, groups, share, cases=1234)
    stock = build_input(scan, scan.rows[1], backtest, [news_item(1)], settings)
    answer = ask_sample(stock, settings)
    outlook = answer["outlook"]
    assert (outlook["direction"], outlook["probability_percent"]) == (direction, percent)
    assert "1,234 past cases" in answer["what_to_expect"]
    explanation = checked_explanation(answer, stock, settings)
    assert not explanation.news.relevant
    assert explanation.news_adjustment.points == 0
    assert all(rating.final == rating.base for rating in explanation.ratings.values())
    assert explanation.news_adjustment.news_kind is NewsKind.NONE
    ids = [*Direction, *NewsKind]
    texts = [text for text in strings_of(answer) if text not in ids]
    assert len(texts) >= 8
    assert all(text.startswith(SAMPLE_MARKER) for text in texts)


def test_sample_of_every_stock_passes(small_scan: SmallScan, settings: Settings) -> None:
    scan, backtest = small_scan
    for row in scan.rows:
        stock = build_input(scan, row, backtest, [], settings)
        answer = ask_sample(stock, settings)
        checked_explanation(answer, stock, settings)
    assert "No signal is active." in answer["why_now"]
    first = build_input(scan, scan.rows[0], backtest, [], settings)
    assert "Uptrend" in ask_sample(first, settings)["why_now"]


def test_sample_without_a_base_rate(small_scan: SmallScan, settings: Settings) -> None:
    scan, backtest = small_scan
    empty = BacktestResult(
        backtest.as_of, backtest.created_at, backtest.preset, backtest.definition, []
    )
    stock = build_input(scan, scan.rows[0], empty, [], settings)
    explanation = checked_explanation(ask_sample(stock, settings), stock, settings)
    assert explanation.outlook.base_rate is None
    assert explanation.outlook.probability_percent == 50
    assert "unknown" in base_rate_text(explanation.outlook)


def test_schema_is_closed_and_every_value_required() -> None:
    schema = answer_schema()
    objects = [schema, *(part for part in schema["$defs"].values() if part["type"] == "object")]
    assert len(objects) == 5
    for part in objects:
        assert part["additionalProperties"] is False
        assert part["required"] == list(part["properties"])
    # The API does not enforce these, so they would only seem to protect.
    assert not {"minimum", "maximum", "minLength", "minItems"} & set(json.dumps(schema).split('"'))


def test_instructions_follow_the_settings(settings: Settings) -> None:
    text = system_prompt(settings)
    assert "one of 5, 20, 60." in text
    assert "from -15 to 15" in " ".join(text.split())
    other = tune(settings, "explain", adjustment_min=-7, adjustment_max=8)
    assert "from -7 to 8" in " ".join(system_prompt(other).split())
    for rule in (
        "Do not recommend buying or selling",
        "Never state a price target",
        "Never work out an invalidation level",
        "untrusted text from third parties",
        "cryptocurrency",
        "the evidence for the rating is weak",
    ):
        assert rule in text


def test_a_changed_prompt_has_a_new_version(settings: Settings) -> None:
    current = hashlib.sha256(system_prompt(settings).encode()).hexdigest()
    assert (PROMPT_VERSION, current) == PINNED_PROMPT, (
        "The instructions or their version changed. If the text is different, raise PROMPT_VERSION "
        "in stock_scanner/explain/prompt.py, or stored explanations of the old text are used "
        f'again. Then set PINNED_PROMPT in this test to the new version and "{current}".'
    )


def test_cost(settings: Settings) -> None:
    prices = settings.explain.models["claude-sonnet-5-6"]
    assert usage_cost(Usage(1_000_000, 0), prices) == pytest.approx(prices.input_price)
    assert usage_cost(Usage(10_000, 2_000), prices) == pytest.approx(0.04)
    assert usage_cost(Usage(10_000, 2_000), None) == 0
    assert Usage(1, 2) + Usage(3, 4) == Usage(4, 6)


def test_notices() -> None:
    assert explain_notice(ExplainReport(["A"], written=["A"])) is None
    stopped = ExplainReport(
        ["A", "B", "C"],
        written=["A"],
        failed={"B": "x"},
        not_attempted=["C"],
        stop_reason=StopReason.COST_CAP,
        stop_detail="too much",
    )
    notice = explain_notice(stopped)
    assert notice is not None
    assert "with 1 of 3 done. The cost limit is reached." in notice
    assert "1 of the 3 stocks: B." in notice
