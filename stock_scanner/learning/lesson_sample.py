"""Sample lessons: what stands in the place of lessons while no AI model is in use.

Written by code from the summary, marked as samples in each text, and never to be approved.
"""

from stock_scanner.explain.texts import marked
from stock_scanner.learning.lessons import LessonProposal, proposal_for
from stock_scanner.learning.summary import UNKNOWN, CategoryKind, LearningSummary

_MAX_SAMPLES = 2


def sample_lessons(summary: LearningSummary) -> list[LessonProposal]:
    """Return up to two sample lessons, about the categories with the most outlooks.

    Without a scored outlook it is one that says so and rests on no case.
    """
    if not summary.categories:
        return [
            LessonProposal(
                kind=CategoryKind.STRATEGY,
                value=UNKNOWN,
                value_name="No category",
                text=marked("Here would be what the AI model should weigh differently."),
                why=marked(
                    "There is no scored outlook of an AI model yet, so it rests on nothing."
                ),
                cases=0,
                true_share=None,
                mean_probability=None,
                gap=0.0,
                is_sample=True,
            )
        ]
    largest = sorted(summary.categories, key=lambda category: -category.cases)[:_MAX_SAMPLES]
    return [
        proposal_for(
            category,
            marked("Here would be what the AI model should weigh differently in such cases."),
            marked("It only shows the figures of its category. Nothing was concluded from them."),
            is_sample=True,
        )
        for category in largest
    ]
