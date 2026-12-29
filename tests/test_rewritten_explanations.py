"""The reference explanations that replace the published ones on the site."""

import csv
import hashlib
import json
import re
from decimal import Decimal
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
REWRITTEN = ROOT / "app/src/rewrittenExplanations.json"
PUBLISHED = (
    ROOT
    / "annotations/us_full_run_20260612_policyengine_4_16_1_populace"
    / "us_case_reference_explanations.csv"
)
SPEC = ROOT / "docs/claude56/spec.json"
HAND_CORRECTED = (
    ROOT
    / "reference_audit/2026-12-22-engine-upgrade"
    / "hand_corrected_narratives.json"
)
ANSWER = re.compile(r"The answer is (yes|no|\$([\d,]+(?:\.\d\d)?))\. ")


@pytest.fixture(scope="module")
def rewritten():
    return json.loads(REWRITTEN.read_text())["explanations"]


@pytest.fixture(scope="module")
def published():
    csv.field_size_limit(10**9)
    with PUBLISHED.open(newline="") as handle:
        return {
            f"us__{row['scenario_id']}__{row['variable']}": row
            for row in csv.DictReader(handle)
        }


def test_all_the_older_explanations_are_replaced_and_no_others(rewritten, published):
    """The release itself brought new texts for the outputs in these two lists."""
    new = {
        (row["scenario_id"], row["variable"])
        for row in json.loads(SPEC.read_text())["wording"]
    } | {tuple(key.split("|")) for key in json.loads(HAND_CORRECTED.read_text())}
    older = set(published) - {"__".join(("us", *key)) for key in new}
    assert set(rewritten) == older


def test_each_text_replaces_the_published_one(rewritten, published):
    for key, entry in rewritten.items():
        text = published[key]["explanation"]
        assert entry["replaces"] == hashlib.sha256(text.encode()).hexdigest(), key
        assert entry["text"] != text, key


def test_the_digest_covers_every_text(rewritten):
    """The site's build checks the same digest, so no two texts can change places."""
    text = "\n\n".join(
        "\n".join((key, entry["replaces"], entry["text"]))
        for key, entry in rewritten.items()
    )
    digest = json.loads(REWRITTEN.read_text())["digest"]
    assert digest == hashlib.sha256(text.encode()).hexdigest()


def test_each_text_gives_the_reference_answer(rewritten, published):
    for key, entry in rewritten.items():
        answer = ANSWER.match(entry["text"])
        assert answer, key
        value = Decimal(published[key]["reference_value"])
        if key.endswith("_eligible"):
            assert answer[1] == {0: "no", 1: "yes"}[value], key
        else:
            assert Decimal(answer[2].replace(",", "")) == round(value, 2), key


def test_the_texts_read_as_plain_sentences(rewritten):
    for key, entry in rewritten.items():
        text = entry["text"]
        assert text.endswith("."), key
        assert not re.search(r"  |\n|—|\bNone\b|\bnan\b|[a-z]_[a-z]", text), key
