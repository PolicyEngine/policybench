"""How answers to the next US question are asked for and checked."""

import json
import re

import pytest

from policybench.reply_v2 import FUNCTION, again, instructions, missing, schema

KEYS = ("federal_income_tax", "snap", "maya_wic")
GOOD = {"explanation": "Wages of $9,000 are below the limit.", "value": 0}


@pytest.mark.parametrize("how", ["function", "text"])
def test_instructions(how):
    words = instructions(KEYS, how)
    assert (FUNCTION in words) == (how == "function")
    assert ("JSON" in words) == (how == "text")
    # Both ways get the same words about what an answer is.
    assert (
        words.split(" Send your answers ")[0]
        == (instructions(KEYS, "function").split(" Send your answers ")[0])
    )
    assert not re.search(r"PolicyEngine|PolicyBench|benchmark|score", words)


def test_the_example_fits_the_schema():
    words = instructions(KEYS, "text")
    example = json.loads(words[words.index("{") :])
    assert missing(example, KEYS) == ["snap", "maya_wic"]
    answer = schema(KEYS)["properties"]["snap"]
    assert list(example["federal_income_tax"]) == list(answer["properties"])


def test_schema():
    found = schema(KEYS)
    assert list(found["properties"]) == found["required"] == list(KEYS)
    assert found["additionalProperties"] is False


@pytest.mark.parametrize(
    "answer",
    [
        None,
        12.5,
        {"value": 12.5},
        {"explanation": "None."},
        GOOD | {"value": "0"},
        GOOD | {"value": True},
        GOOD | {"value": None},
        GOOD | {"value": float("nan")},
        GOOD | {"value": float("inf")},
        GOOD | {"explanation": " "},
    ],
)
def test_missing(answer):
    reply = dict.fromkeys(KEYS, GOOD)
    assert missing(reply, KEYS) == []
    assert missing(reply | {"snap": answer}, KEYS) == ["snap"]


@pytest.mark.parametrize("reply", [None, [], "none", {}])
def test_nothing_usable(reply):
    assert missing(reply, KEYS) == list(KEYS)


@pytest.mark.parametrize("how", ["function", "text"])
def test_again(how):
    words = again(["snap", "maya_wic"], how)
    assert "`snap`, `maya_wic`" in words and "federal_income_tax" not in words
    assert (FUNCTION in words) == (how == "function")
