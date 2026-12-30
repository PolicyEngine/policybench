"""How a model sends its answers to the next US question.

Most models call a function, which their API holds to a schema. For the others, whose
API can't be told to call one, the reply is the same object as text. Both get the same
words about what an answer is, so a model's API doesn't change its question.
"""

import json

FUNCTION = "submit_answers"
ANSWER = (
    "Give every answer in the list once, also where it is 0. An answer has two parts. "
    "`explanation` says in a few sentences how you got to the value, with the amounts "
    "that it rests on. `value` is that value as a plain number, without a dollar sign, "
    "commas or words."
)
SEND = {
    "function": f"Send your answers by calling `{FUNCTION}` once.",
    "text": "Send your answers as one JSON object, with nothing before or after it, "
    "like this: {example}",
}


def _send(keys, how):
    # The parts in the order of the schema, with a value that no answer suggests.
    example = {next(iter(keys)): {"explanation": "…", "value": 1234.5}}
    written = json.dumps(example, ensure_ascii=False)
    return SEND[how].replace("{example}", written)


def instructions(keys, how) -> str:
    """What follows the question, for the function or for a reply in text."""
    return f"{ANSWER} {_send(keys, how)}"


def schema(keys) -> dict:
    """The object that holds the answers. The explanation comes before its value."""
    answer = {
        "type": "object",
        "properties": {
            "explanation": {"type": "string"},
            "value": {"type": "number"},
        },
        "required": ["explanation", "value"],
        "additionalProperties": False,
    }
    return {
        "type": "object",
        "properties": dict.fromkeys(keys, answer),
        "required": list(keys),
        "additionalProperties": False,
    }


def missing(reply, keys) -> list[str]:
    """The keys without a number and an explanation in a reply that was read."""
    reply = reply if isinstance(reply, dict) else {}

    def whole(answer):
        if not isinstance(answer, dict):
            return False
        value, words = answer.get("value"), answer.get("explanation")
        number = isinstance(value, (int, float)) and not isinstance(value, bool)
        number = number and abs(value) < float("inf")
        return number and isinstance(words, str) and bool(words.strip())

    return [key for key in keys if not whole(reply.get(key))]


def again(keys, how) -> str:
    """What to say, after a reply, about answers that are still missing."""
    listed = ", ".join(f"`{key}`" for key in keys)
    return (
        f"These answers are missing, or have no number or no explanation: {listed}. "
        f"Send only these. {_send(keys, how)}"
    )
