"""A release's facts file: each fact once, in its form, and never a rehearsal's
when a release is made. The facts below are MOCK."""

import json
from pathlib import Path

import pytest

from policybench.release_facts import (
    ReleaseFactsError,
    load_release_facts,
    refuse_marks,
    refuse_rehearsal,
)

ROOT = Path(__file__).resolve().parents[1]
FACTS = {
    "note": "MOCK",
    "rehearsal": True,
    "release_tag": "dashboard-data-20260102b",
    "snapshot_date": "2026-01-02",
    "audit_dir": "2026-01-02-engine-upgrade",
    "engine_version": "1.2.3",
    "core_version": "3.4.5",
    "base_tag": "dashboard-data-20260101",
    "base_sha256": "a" * 64,
    "base_commit": "b" * 40,
    "list_sha256": "c" * 64,
    "rulings_sha256": "0" * 64,
}


def write(tmp_path, held):
    path = tmp_path / "release.json"
    path.write_text(held if isinstance(held, str) else json.dumps(held))
    return path


def test_the_facts_are_read_once_and_named(tmp_path):
    facts = load_release_facts(write(tmp_path, FACTS))
    assert (facts.release_day, facts.base_day) == ("20260102", "20260101")
    assert facts.engine == "policyengine-us 1.2.3"
    assert vars(facts) == FACTS


@pytest.mark.parametrize("path", sorted(ROOT.glob("docs/*/release.json")), ids=str)
def test_every_committed_facts_file_is_whole(path):
    facts = load_release_facts(path)
    assert (ROOT / "docs" / path.parent.name).is_dir()
    assert facts.release_tag > facts.base_tag


@pytest.mark.parametrize(
    "change,message",
    [
        ({"rehearsal": "true"}, "not true or false"),
        ({"note": " "}, "note must be text"),
        ({"release_tag": "dashboard-data-2026"}, "release_tag is"),
        ({"release_tag": "dashboard-data-20260231"}, "names no real day"),
        ({"release_tag": "dashboard-data-20260101"}, "does not come after base_tag"),
        ({"snapshot_date": "2026-02-30"}, "not a YYYY-MM-DD day"),
        ({"audit_dir": "reference_audit/2026-01-02"}, "audit_dir is"),
        ({"engine_version": "policyengine-us 1.2.3"}, "engine_version is"),
        ({"base_sha256": "a" * 16}, "base_sha256 is"),
        ({"base_commit": "b" * 12}, "base_commit is"),
        ({"list_sha256": None}, "list_sha256 is"),
        ({"rulings_sha256": None}, "rulings_sha256 is"),
        ({"rulings_sha256": "C" * 64}, "rulings_sha256 is"),
        ({"rulings_sha256": "c" * 63}, "rulings_sha256 is"),
        ({"extra": 1}, "extra ['extra']"),
    ],
)
def test_a_wrong_fact_is_refused(tmp_path, change, message):
    with pytest.raises(ReleaseFactsError) as refused:
        load_release_facts(write(tmp_path, {**FACTS, **change}))
    assert message in str(refused.value)


def test_a_missing_repeated_or_unreadable_fact_is_refused(tmp_path):
    missing = {k: v for k, v in FACTS.items() if k != "base_tag"}
    with pytest.raises(ReleaseFactsError, match="missing \\['base_tag'\\]"):
        load_release_facts(write(tmp_path, missing))
    twice = json.dumps(FACTS)[:-1] + ', "rehearsal": false}'
    with pytest.raises(ReleaseFactsError, match="given twice"):
        load_release_facts(write(tmp_path, twice))
    with pytest.raises(ReleaseFactsError, match="not JSON"):
        load_release_facts(write(tmp_path, "{"))
    with pytest.raises(ReleaseFactsError, match="no such file"):
        load_release_facts(tmp_path / "absent.json")


def test_only_a_release_passes_the_rehearsal_check(tmp_path):
    with pytest.raises(ReleaseFactsError, match="the freeze stops"):
        refuse_rehearsal(load_release_facts(write(tmp_path, FACTS)), "the freeze")
    released = load_release_facts(write(tmp_path, {**FACTS, "rehearsal": False}))
    refuse_rehearsal(released, "the freeze")


@pytest.fixture
def released(tmp_path):
    return load_release_facts(write(tmp_path, {**FACTS, "rehearsal": False}))


@pytest.mark.parametrize(
    "data,place",
    [
        ({"note": "STAND-IN: made up"}, "note ('STAND-IN: made up')"),
        ({"rows": [{"law": "ok"}, {"law": "a STAND-IN law"}]}, "rows[1].law"),
        ({"STAND-IN-1": {"by": "ok"}}, "a key in the file ('STAND-IN-1')"),
        ({"texts": {"[LEAD: key]": 1}}, "a key in texts ('[LEAD: key]')"),
        ({"texts": {"a|b": ["[LEAD: write this]"]}}, "texts.a|b[0]"),
        ({"text": "One sentence. [LEAD: and the next]"}, "text ("),
        ({"text": "[LEAD:x]"}, "text ('[LEAD:x]')"),
        ({"text": "[Lead: x]"}, "text ('[Lead: x]')"),
        ({"text": "[ LEAD: x]"}, "text ('[ LEAD: x]')"),
        ("STAND-IN", "the file ('STAND-IN')"),
    ],
)
def test_made_up_text_anywhere_stops_a_release(tmp_path, released, data, place):
    with pytest.raises(ReleaseFactsError) as refused:
        refuse_marks(data, "inputs.json", released)
    assert str(refused.value).startswith("inputs.json: 1 place still holds")
    assert place in str(refused.value)
    # A rehearsal's inputs are made up, and say so.
    refuse_marks(data, "inputs.json", load_release_facts(write(tmp_path, FACTS)))


def test_the_refusal_names_the_first_few_places(released):
    with pytest.raises(ReleaseFactsError) as refused:
        refuse_marks([f"STAND-IN {i}" for i in range(9)], "inputs.json", released)
    said = str(refused.value)
    assert "9 places" in said and "and 6 more" in said
    assert "[2] ('STAND-IN 2')" in said and "[3]" not in said


def test_a_written_file_passes(released):
    written = {"note": "Written.", "rehearsal": False, "rows": [1, None, 2.5, "ok"]}
    refuse_marks(written, "inputs.json", released)
