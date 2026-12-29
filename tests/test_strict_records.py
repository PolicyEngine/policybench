"""Records read without a dictionary's silent repairs. Everything here is MOCK."""

import pytest

from policybench.reference_record import (
    outputs_once,
    references_by_source,
    standing_corrections,
)
from policybench.strict_records import (
    RecordError,
    by_output,
    is_amount,
    read_record,
    same,
)


def test_a_name_given_twice_is_refused_at_any_depth():
    assert read_record(b'{"a": {"b": 1}, "c": [{"b": 2}]}', "MOCK") == {
        "a": {"b": 1},
        "c": [{"b": 2}],
    }
    for text in ('{"a": 1, "a": 1}', '{"c": [{"b": 1, "d": 2, "b": 3}]}'):
        with pytest.raises(RecordError, match=r"MOCK gives \['[ab]'\] twice"):
            read_record(text, "MOCK")
    with pytest.raises(ValueError):
        read_record("not JSON", "MOCK")


@pytest.mark.parametrize(
    ("one", "other", "equal"),
    [
        (1, 1.0, True),
        (0.0, 0, True),
        (True, True, True),
        (True, 1, False),
        (0.0, False, False),
        (None, False, False),
        ({"a": [1, {"b": 0}]}, {"a": [1.0, {"b": 0.0}]}, True),
        ({"a": [1, {"b": 0}]}, {"a": [1.0, {"b": False}]}, False),
        ({"a": 1}, {"a": 1, "b": None}, False),
        ([1, 2], (1, 2), True),
        ([1, 2], [1], False),
        ("1", 1, False),
    ],
)
def test_true_and_one_are_told_apart(one, other, equal):
    assert same(one, other) is same(other, one) is equal


def test_only_a_finite_number_is_an_amount():
    assert all(map(is_amount, (0, -1.5, 3)))
    assert not any(map(is_amount, (True, False, None, "1", float("nan"), 1e999)))


def entry(home="s1", **fields):
    return {"scenario_id": home, "variable": "snap", **fields}


def test_a_list_names_an_output_once():
    assert by_output([entry(), entry("s2")], "MOCK").keys() == {
        ("s1", "snap"),
        ("s2", "snap"),
    }
    # The same entry twice is a second entry too, and so is one from an iterator.
    for items in ([entry(), entry("s2"), entry()], iter([entry(), entry(value=1)])):
        with pytest.raises(RecordError, match=r"MOCK names \[\('s1', 'snap'\)\] more"):
            by_output(items, "MOCK")


def revision(*changed, **fields):
    return {"kind": "engine_upgrade", "date": "MOCK day", "changed": changed, **fields}


def corrected(home="s1", **fields):
    return entry(home, authorities=["MOCK"], cause="MOCK", basis="MOCK", **fields)


def test_a_sidecar_entry_that_lists_a_correction_twice_is_never_counted():
    """One of the two would win, and which one depends on the reader."""
    good = corrected(previous=1.0, regenerated=0.0, engine_value=1.0)
    listed = revision([], date="MOCK day")
    listed["changed"] = [good, corrected("s2", regenerated=2.0)]
    assert outputs_once(listed) is listed
    assert len(standing_corrections([listed])) == 2
    stale = {**good, "basis": "MOCK: a stale basis"}
    for changed in ([stale, good], [good, good], [entry(regenerated=0.0), good]):
        listed["changed"] = changed
        for read in (standing_corrections, references_by_source):
            with pytest.raises(RecordError, match="in changed, names"):
                read([revision(), listed])
    # Two entries of the sidecar can both change an output: the later one counts.
    listed["changed"] = [good]
    assert standing_corrections([listed, {**listed, "changed": [stale]}]) == {
        ("s1", "snap"): stale
    }


@pytest.mark.parametrize("field", ["previous", "regenerated", "engine_value"])
def test_true_and_false_are_no_amounts_in_the_sidecar(field):
    """A yes is 1.0 there, and true would pass for it."""
    good = corrected(previous=1.0, regenerated=0.0, engine_value=1.0)
    listed = {**revision(), "changed": [{**good, field: bool(good[field])}]}
    with pytest.raises(RecordError, match=rf"no number for \['{field}'\]"):
        standing_corrections([listed])


def test_every_list_of_outputs_in_an_entry_is_read_so():
    kept = entry(kept_value=1.0, value_on_2_0_0=2.0, reason="MOCK")
    listed = {"kind": "engine_upgrade", "date": "x", "excluded_outputs_rechecked": []}
    outputs_once({**listed, "excluded_outputs_rechecked": [kept]})
    for items, why in (
        ([kept, kept], "more than once"),
        ([{**kept, "value_on_2_0_0": True}], "no number"),
        ([{**kept, "kept_value": None}], "no number"),
        ([kept, {"scenario_id": "s2", "kept_value": True}], "names no output"),
    ):
        with pytest.raises(RecordError, match=why):
            outputs_once({**listed, "excluded_outputs_rechecked": items})
    # What isn't a list of outputs is left alone.
    outputs_once({**listed, "note": "MOCK", "fixes": ["a", "a"], "n": [{"a": 1}] * 2})
