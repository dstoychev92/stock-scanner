"""The parts of a check that the stand-in for an AI model writes, from the document alone."""

from typing import Any

from stock_scanner.check.schema import MAX_TOPICS, CheckAnswer, ReactionAnswer, TopicAnswer
from stock_scanner.explain.schema import Answer, NewsAnswer
from stock_scanner.explain.texts import marked

# The parts that the document of a check has beyond that of an explanation.
CHECK = "check"
REACTIONS = "reactions"


def sample_check(explanation: Answer, document: dict[str, Any]) -> CheckAnswer:
    """Return the check of a document, with the sample explanation that was written for it."""
    reactions = document[REACTIONS]
    sessions = [entry for entry in reactions["news_sessions"] if entry["news_ids"]]
    values = dict(explanation)
    if sessions:
        summary = "The news was not read. It is only listed by the session that it belongs to."
        values["news"] = NewsAnswer(relevant=True, summary=marked(summary), claims=[])
    return CheckAnswer(
        **values,
        what_happened=[_topic(entry) for entry in sessions[:MAX_TOPICS]],
        price_reaction=[_reaction(entry, reactions) for entry in sessions],
        what_to_watch=[marked(item) for item in _to_watch(document)],
    )


def _topic(entry: dict[str, Any]) -> TopicAnswer:
    return TopicAnswer(
        title=marked(f"News of the session of {entry['session']}"),
        text=marked(f"The session has {entry['news_items']} news items. They were not read."),
        news_ids=entry["news_ids"],
    )


def _reaction(entry: dict[str, Any], reactions: dict[str, Any]) -> ReactionAnswer:
    benchmark = reactions["benchmark"]
    first = _move_text(entry["first_day"], benchmark)
    following = _move_text(entry["following"], benchmark)
    text = (
        f"On the day of the news: {first}. Over the {reactions['following_sessions']} sessions "
        f"after it: {following}. The moves coincided with the news; the cause is not known."
    )
    return ReactionAnswer(text=marked(text), sessions=[entry["session"]])


def _move_text(move: dict[str, Any], benchmark: str) -> str:
    if move["stock_percent"] is None:
        return move["missing"]
    if move["benchmark_percent"] is None:
        return f"the stock {move['stock_percent']:+.2f}%, {move['missing']}"
    return f"the stock {move['stock_percent']:+.2f}%, {benchmark} {move['benchmark_percent']:+.2f}%"


def _to_watch(document: dict[str, Any]) -> list[str]:
    items = ["The next news about the company."]
    level, earnings = document["invalidation"], document["earnings"]
    if level is not None:
        items.insert(0, level["meaning"])
    if earnings is not None and earnings["next_report"] is not None:
        items.append(f"The earnings report due on {earnings['next_report']}.")
    return items
