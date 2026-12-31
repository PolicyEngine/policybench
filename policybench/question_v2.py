"""The text of the next US question."""

from . import household_facts_v2
from .answers_v2 import asked
from .prompt_contract_v2 import question_id

LAW_DATE = "December 31, 2026"
START = (
    "Work out the taxes and benefits of one home in the United States for 2026. "
    "Everything that matters about the home is written below. What isn't written isn't "
    "the case: nobody has any other income, property, debt, cost, illness or special "
    "status, and nothing else happened. What people earned, received or paid is for "
    "all of 2026 and came in equal parts each month, unless the text says otherwise."
)
TITLES = {
    "family": "Home and family",
    "work": "Work",
    "investment": "Businesses, property and savings income",
    "retirement": "Retirement, Social Security and veterans' payments",
    "health": "Health",
    "premium": "Health insurance and medical costs",
    "housing": "Housing",
    "spending": "Belongings and spending",
    "claims": "Benefits and tax returns",
}
CONVENTIONS = (
    f"Use the law as published by {LAW_DATE}. Where an amount for 2026 wasn't "
    "published by then, use the newest one that was.",
    # Printed tables go by steps of income, for the federal earned income credit too.
    "Work out income tax and credits from the rates, brackets and formulas, to the "
    "cent, and not from a printed table. Round on the way only where the rules of a "
    "tax or credit do.",
    "Give amounts of money for the whole year, in dollars.",
    "Taxes and credits are the total of every return that the people in this home "
    "file. Leave out a return of somebody's dependent. Payroll tax and self-employment "
    "tax are the total for everybody.",
    "For a question, give 1 for yes and 0 for no, as things stand in December 2026. "
    "Being eligible is enough. Nobody has to be enrolled.",
)


def _titled(topic):
    return TITLES[topic.__name__.rsplit(".", 1)[-1].removesuffix("_facts_v2")]


def text(h, names, topics=None) -> str:
    """The question for a record without problems, up to how to send the answers."""
    topics = household_facts_v2.TOPICS if topics is None else tuple(topics)
    if errors := household_facts_v2.check(h, topics):
        raise ValueError(" ".join(errors))
    if set(names) != set(h.people) or not all(map(str.isalpha, names.values())):
        raise ValueError("Expected one plain name for each person")
    parts = [START]
    for topic in topics:
        settled = [r.sentence for r in topic.ALWAYS if r.sentence and r.about(h)]
        if lines := topic.sentences(h, names) + settled:
            parts.append(f"{_titled(topic)}\n\n{' '.join(lines)}")
    parts.append("What to give\n\n" + " ".join(CONVENTIONS))
    answers = [f"- {key}: {words}" for key, (_, _, words) in asked(h, names).items()]
    parts.append("\n".join(answers))
    return "\n\n".join(parts)


def identity(h, names, answer_format: str) -> str:
    """The question's identity over the record, the exact text and the answers."""
    return question_id(h, text(h, names), tuple(asked(h, names)), answer_format)
