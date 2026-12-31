"""How answers to the next US question are asked for and checked."""

import json
import re

import pytest

from policybench.answers_v2 import ANSWERS
from policybench.reply_v2 import EXAMPLE, INSTRUCTIONS, again, missing, unexplained

KEYS = ("federal_income_tax", "snap", "maya_wic")
GOOD = {"explanation": "Wages of $9,000 are below the limit.", "value": 0}


def test_instructions():
    assert not re.search(r"PolicyEngine|PolicyBench|benchmark|score", INSTRUCTIONS)
    # The example has the form that is asked for, and is no answer to the question.
    written = INSTRUCTIONS[INSTRUCTIONS.index("{") : INSTRUCTIONS.rindex("}") + 1]
    assert json.loads(written) == EXAMPLE
    (key, answer), *more = EXAMPLE.items()
    assert not more and list(answer) == ["explanation", "value"]
    assert missing(EXAMPLE, [key]) == unexplained(EXAMPLE, [key]) == []
    assert key not in {a.name for a in ANSWERS}


@pytest.mark.parametrize(
    "answer",
    [None, 12.5, {"explanation": "None."}]
    + [GOOD | {"value": v} for v in ("0", True, None, [0])]
    + [GOOD | {"value": v} for v in (float("nan"), float("-inf"), 10**400)],
)
def test_missing(answer):
    reply = dict.fromkeys(KEYS, GOOD)
    assert missing(reply, KEYS) == unexplained(reply, KEYS) == []
    assert missing(reply | {"snap": answer}, KEYS) == ["snap"]
    assert unexplained(reply | {"snap": answer}, KEYS) == []


@pytest.mark.parametrize("reply", [None, [], "none", {}])
def test_nothing_usable(reply):
    assert missing(reply, KEYS) == list(KEYS)
    assert unexplained(reply, KEYS) == []


@pytest.mark.parametrize("value", [-3, 36.0, 10**15 - 1, 10**15, 10**300])
def test_a_number_is_final(value):
    assert missing({"snap": GOOD | {"value": value}}, ["snap"]) == []


@pytest.mark.parametrize("words", [None, "", " ", "…", "\u200b", 3])
def test_a_number_counts_without_an_explanation(words):
    reply = dict.fromkeys(KEYS, GOOD) | {"snap": {"explanation": words, "value": -2.5}}
    assert missing(reply, KEYS) == []
    assert unexplained(reply, KEYS) == ["snap"]
    # Any word or digit passes. Nothing judges what it says.
    reply["snap"]["explanation"] = "N/A"
    assert unexplained(reply, KEYS) == []


def test_again():
    words = again(["snap", "maya_wic"])
    assert "`snap`, `maya_wic`" in words and "federal_income_tax" not in words
    assert "with only what is missing" in words
