"""How a model sends its answers to the next US question.

Every model replies in the same way, with one JSON object as text. A function call would
hold a reply to a schema, but it turns off some models' thinking, and some APIs can't be
told to make one.
"""

import json

EXAMPLE = {"name_of_an_answer": {"explanation": "3 visits at $12 each.", "value": 36}}
INSTRUCTIONS = (
    "Reply with one JSON object and nothing else. Its keys are the names in the list, "
    "each of them once and spelled as it is there, also where the answer is 0. Each "
    "key holds an `explanation` and then a `value`. The explanation says how you got "
    "to the value, with the amounts that it rests on: one sentence, or a few where it "
    "takes several steps. The value is the number that the explanation comes to, "
    f"without a dollar sign, commas or words. The form is {json.dumps(EXAMPLE)}."
)


def _has_number(answer) -> bool:
    value = answer.get("value") if isinstance(answer, dict) else None
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return False
    # An integer can be too long for a float.
    return abs(value) < 10**15


def missing(reply, keys) -> list[str]:
    """The keys without a number in a reply that was read. A model is asked for these
    again. A number that it has given is final."""
    reply = reply if isinstance(reply, dict) else {}
    return [key for key in keys if not _has_number(reply.get(key))]


def unexplained(reply, keys) -> list[str]:
    """The keys with a number and no explanation. They count, and they're reported."""

    def explained(answer):
        words = answer.get("explanation")
        return isinstance(words, str) and any(map(str.isalnum, words))

    gone = missing(reply, keys)
    return [key for key in keys if key not in gone and not explained(reply[key])]


def again(keys) -> str:
    """What to say after a reply in which numbers are missing."""
    listed = ", ".join(f"`{key}`" for key in keys)
    return (
        f"The reply has no number for {listed}. Send one JSON object in the same form "
        "with only what is missing."
    )
