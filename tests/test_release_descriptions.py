"""What the site and the paper say of the accepted answers is what this release does.

The record of accepted answers and the exclusion record change a few sentences that are
written by hand in ``Methodology.tsx`` and ``index.qmd``. Three of them would be wrong
now, and nothing else would notice:

- No answer is worked out from the household data's hidden cents. Every one is from the
  whole dollars that the prompt shows.
- SNAP's amounts from October came out after the reference freeze, and an answer that
  uses them counts.
- The outputs that earlier releases left out are scored again.
"""

import json
import re
from pathlib import Path

import pytest

from policybench.release_facts import load_release_facts

ROOT = Path(__file__).resolve().parents[1]
TEXTS = ("app/src/components/Methodology.tsx", "paper/index.qmd")
HIDDEN_CENTS = re.compile(
    r"\bstored amounts?\b|both calculations"
    r"|\b(?:accept|count|list)[^.]*\b(?:with|using) (?:the|its|their) cents"
)
LATER_AMOUNTS_EARN_NOTHING = re.compile(
    r"grading any model on them"
    r"|later law is scored against the earlier law(?!, except that SNAP)"
    r"|\b(?:SNAP|FY2027)[^.]*\b(?:earns? nothing|(?:do|does|can)(?: not|n't) count"
    r"|no credit)"
)
STAYS_OUT = re.compile(
    r"\b(?:is|are|stays?|remains?) (?:excluded|left out|out of scoring)\b"
    r"|\bexcludes? (?:it|them|the output|those outputs|each)\b"
    r"|\bPolicyBench excluded (?:it|them)\b"
)


def sentences(text: str) -> list[str]:
    """The sentences and the list items of a text, without the paper's code cells."""
    prose = re.sub(r"(?ms)^```.*?^```", "", text)
    parts = re.split(r"(?<=[.;!?])\s+|\n\n|\n- ", prose)
    return [re.sub(r"\s+", " ", part).strip() for part in parts if part.strip()]


def said(text: str, wrong: re.Pattern) -> list[str]:
    return [one for one in sentences(text) if wrong.search(one)]


@pytest.mark.parametrize("name", TEXTS)
def test_no_text_promises_an_answer_from_hidden_cents(name):
    assert said((ROOT / name).read_text(), HIDDEN_CENTS) == []


@pytest.mark.parametrize("name", TEXTS)
def test_no_text_says_that_later_snap_amounts_earn_nothing(name):
    assert said((ROOT / name).read_text(), LATER_AMOUNTS_EARN_NOTHING) == []


@pytest.mark.parametrize("name", TEXTS)
def test_no_text_says_that_a_returned_output_stays_excluded(name):
    """While the release leaves none out. The paper takes its counts from the record, so
    this is about the words around them."""
    facts = load_release_facts(ROOT / "docs/claude56/release.json")
    build = ROOT / "reference_audit" / facts.audit_dir / "reference-build"
    record = build / "reference_exclusions.json"
    left = json.loads(record.read_text())["exclusions"] if record.is_file() else []
    if left:
        pytest.skip(f"the release leaves {len(left)} outputs out, and may say which")
    assert said((ROOT / name).read_text(), STAYS_OUT) == []


# MOCK sentences: as the last release's texts had them, and as they may stand now.
@pytest.mark.parametrize(
    ("wrong", "sentence", "found"),
    [
        (HIDDEN_CENTS, "We list both calculations, and use one of them.", True),
        (HIDDEN_CENTS, "One uses all the stored amounts.", True),
        (HIDDEN_CENTS, "We accept the answer with the cents too.", True),
        (HIDDEN_CENTS, "No model sees the cents in the household data.", False),
        (HIDDEN_CENTS, "Its own run uses the household data with its cents.", False),
        (
            LATER_AMOUNTS_EARN_NOTHING,
            "It came later, so grading any model on them would be unfair.",
            True,
        ),
        (
            LATER_AMOUNTS_EARN_NOTHING,
            "A model that knew later law is scored against the earlier law.",
            True,
        ),
        (LATER_AMOUNTS_EARN_NOTHING, "SNAP's new amounts do not count.", True),
        (
            LATER_AMOUNTS_EARN_NOTHING,
            "It is scored against the earlier law, except that SNAP's count too.",
            False,
        ),
        (STAYS_OUT, "It was excluded, and it stays excluded on 2.60.0.", True),
        (STAYS_OUT, "PolicyBench accepts each answer or excludes the output.", True),
        (STAYS_OUT, "Earlier releases excluded the one output.", False),
    ],
)
def test_the_wrong_sentences_are_found_and_the_right_ones_pass(wrong, sentence, found):
    assert bool(said(sentence, wrong)) is found
