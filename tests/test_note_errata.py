"""The corrections to the judge's notes, and the page that lists them."""

import copy
import hashlib
import importlib.util
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def _script():
    path = ROOT / "scripts/write_note_errata.py"
    spec = importlib.util.spec_from_file_location("write_note_errata", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


errata = _script()

NOTES = {
    ("scenario_001", "snap", ""): "All three models left out the rent.",
    ("scenario_001", "snap", "inkling"): "It rounded twice. It rounded up.",
}
ENTRY = {
    "scenarioId": "scenario_001",
    "variable": "snap",
    "model": "inkling",
    "published": "It rounded twice.",
    "corrected": "It rounded once.",
    "reason": "The model's own steps show one rounding.",
}


@pytest.fixture(scope="module")
def notes():
    return errata.published_notes()


def test_every_entry_fits_a_published_note(notes):
    entries = json.loads(errata.ERRATA.read_text())["entries"]
    assert entries
    assert errata.problems(entries, notes) == []


def test_every_corrected_reason_was_published():
    reasons = json.loads(errata.ERRATA.read_text())["reasons"]
    published = errata.published_reasons()
    assert reasons
    assert errata.reason_problems(reasons, published) == []
    changed = [{**reasons[0], "published": "Nobody wrote this."}, *reasons[1:]]
    assert len(errata.reason_problems(changed, published)) == 1


def test_the_digest_covers_every_entry():
    """The site's build checks the same digest, so an entry can't go missing."""
    file = json.loads(errata.ERRATA.read_text())
    parts = ("scenarioId", "variable", "model", "published", "corrected", "reason")
    text = "\n\n".join(
        "\n".join(entry.get(part, "") for part in parts) for entry in file["entries"]
    )
    assert file["digest"] == hashlib.sha256(text.encode()).hexdigest()


def test_the_pages_are_what_the_file_gives():
    pages = errata.render(json.loads(errata.ERRATA.read_text()), errata.model_labels())
    there = {path.name: path.read_text() for path in errata.PAGES.glob("*")}
    assert there == pages
    # GitHub shows a file of up to 512 KB as a page.
    assert max(len(page.encode()) for page in pages.values()) < 512_000


def test_every_model_with_a_note_has_a_name(notes):
    labels = errata.model_labels()
    assert {model for _, _, model in notes if model} <= set(labels)
    assert labels["inkling"] == "Inkling"


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"model": "gpt-9"}, "there is no such note"),
        ({"published": "It rounded"}, "the published words 2 times"),
        ({"published": "It never rounded."}, "the published words 0 times"),
        ({"published": ""}, "the published words 0 times"),
        ({"corrected": "It rounded twice."}, "it changes nothing"),
        ({"reason": "one rounding"}, "its reason isn't a sentence"),
        ({"corrected": "It rounded once. "}, "its corrected has stray whitespace"),
        ({"model": ""}, "its fields are"),
        ({"note": "extra"}, "its fields are"),
    ],
)
def test_an_entry_that_does_not_fit_is_named(change, message):
    assert errata.problems([ENTRY], NOTES) == []
    found = errata.problems([{**ENTRY, **change}], NOTES)
    assert len(found) == 1
    assert message in found[0]


def test_overlapping_and_unsorted_entries_are_named():
    second = {**ENTRY, "published": "twice. It", "corrected": "once. It"}
    assert "overlaps" in errata.problems([ENTRY, second], NOTES)[0]
    question = copy.deepcopy(ENTRY)
    del question["model"]
    question |= {"published": "All three models", "corrected": "Two models"}
    assert errata.problems([question, ENTRY], NOTES) == []
    assert "sorted" in errata.problems([ENTRY, question], NOTES)[0]


def test_the_pages_show_each_kind_of_entry():
    question = {**ENTRY, "published": "All three", "corrected": ""}
    del question["model"]
    row = {**ENTRY, "corrected": "It took $5 * 2 once."}
    last = {**ENTRY, "scenarioId": "scenario_123"}
    reason = {**question, "published": "Four did.", "corrected": "Five did."}
    pages = errata.render(
        {
            "release": "dashboard-data-1",
            "entries": [question, row, last],
            "reasons": [reason],
        },
        {"inkling": "Inkling"},
    )
    # A group without a correction gets no page.
    assert list(pages) == [
        "README.md",
        "households_000_029.md",
        "households_090_123.md",
    ]
    index = pages["README.md"]
    assert "The 3 corrections cover 3 notes on 2 households." in index
    assert "| [000 to 029](households_000_029.md) | 2 | 2 |" in index
    assert "| [090 to 123](households_090_123.md) | 1 | 1 |" in index
    assert "**Household 001, `snap`**" in index
    assert "- Should read: “Five did.”" in index
    page = pages["households_000_029.md"]
    assert "**Note on the question**" in page
    assert "- Should be left out." in page
    assert "**Note on Inkling's answer**" in page
    assert r"“It took \$5 \* 2 once.”" in page
    assert "Household 123" not in page
