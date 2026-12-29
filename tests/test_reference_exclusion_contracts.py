"""Validation and scoring contracts for reference exclusions."""

import json
from io import StringIO

import pandas as pd
import pytest
from hypothesis import example, given
from hypothesis import strategies as st

from policybench.reference_exclusions import (
    FILENAME,
    ReferenceExclusionError,
    exclusion_lookup,
    load_reference_exclusions,
    read_reference_csv,
    scored_reference_for,
    split_reference,
    verify_exclusions_against_reference,
)
from scripts import freeze_snapshot
from tests.test_reference_exclusions import _entry, _reference


def test_exclusion_required_null(tmp_path):
    path = tmp_path / FILENAME
    path.write_text(json.dumps({"exclusions": [_entry(decided_by=None)]}))
    with pytest.raises(
        ReferenceExclusionError, match=r"entry missing \['decided_by'\]:"
    ):
        load_reference_exclusions(path)


def test_exclusion_nonnumeric_string(tmp_path):
    path = tmp_path / FILENAME
    path.write_text(json.dumps({"exclusions": [_entry(frozen_value="bad")]}))
    with pytest.raises(ReferenceExclusionError, match="non-numeric"):
        load_reference_exclusions(path)


@pytest.mark.parametrize(
    ("frozen_value", "alternative_value"),
    [(0, 1e-6), (1e-6, 0), (1e-6, 2e-6), (2e-6, 1e-6)],
    ids=[
        "alternative-higher",
        "alternative-lower",
        "nonzero-alternative-higher",
        "nonzero-alternative-lower",
    ],
)
def test_exclusion_readings_at_micro_threshold(
    tmp_path, frozen_value, alternative_value
):
    path = tmp_path / FILENAME
    entry = _entry(frozen_value=frozen_value, alternative_value=alternative_value)
    path.write_text(json.dumps({"exclusions": [entry]}))
    with pytest.raises(ReferenceExclusionError, match="same reference"):
        load_reference_exclusions(path)


@pytest.mark.parametrize(
    ("frozen_value", "alternative_value"),
    [(0, 2e-6), (2e-6, 0)],
    ids=["alternative-higher", "alternative-lower"],
)
def test_exclusion_readings_above_micro_threshold(
    tmp_path, frozen_value, alternative_value
):
    path = tmp_path / FILENAME
    entry = _entry(frozen_value=frozen_value, alternative_value=alternative_value)
    path.write_text(json.dumps({"exclusions": [entry]}))
    assert load_reference_exclusions(path) == [entry]


def test_exclusion_keys_normalize_scenario_id():
    reference = _reference()
    reference.loc[0, "scenario_id"] = "42"
    _, excluded = split_reference(reference, [_entry(scenario_id=42)])
    assert excluded["scenario_id"].tolist() == ["42"]


def test_exclusion_keys_normalize_reference_scenario_id():
    reference = _reference().assign(scenario_id=[42, 42, 43])
    _, excluded = split_reference(reference, [_entry(scenario_id="42")])
    assert list(zip(excluded["scenario_id"], excluded["variable"])) == [(42, "ssi")]


@pytest.mark.parametrize("csv_id", ["042", "42"])
def test_scored_reference_checks_csv_key_spelling(tmp_path, csv_id):
    reference_path = tmp_path / "reference_outputs.csv"
    reference_path.write_text(
        f"scenario_id,variable,value\n{csv_id},ssi,0\n43,snap,500\n"
    )
    (tmp_path / FILENAME).write_text(
        json.dumps({"exclusions": [_entry(scenario_id="42")]})
    )

    if csv_id == "042":
        with pytest.raises(ReferenceExclusionError, match="is not a reference"):
            scored_reference_for(reference_path)
        return

    scored, _ = scored_reference_for(reference_path)
    expected = pd.read_csv(reference_path, dtype={"scenario_id": str})
    expected = expected.iloc[1:].reset_index(drop=True)
    pd.testing.assert_frame_equal(scored, expected)


@pytest.mark.parametrize(
    ("excluded_id", "accepted"),
    [("42.0", True), ("42", False)],
    ids=["exact-decimal", "truncated-integer"],
)
def test_scored_reference_preserves_decimal_csv_ids(tmp_path, excluded_id, accepted):
    reference_path = tmp_path / "reference_outputs.csv"
    reference_path.write_text("scenario_id,variable,value\n42.0,ssi,0\n43.0,snap,500\n")
    (tmp_path / FILENAME).write_text(
        json.dumps({"exclusions": [_entry(scenario_id=excluded_id)]})
    )

    if not accepted:
        with pytest.raises(ReferenceExclusionError, match="not a reference"):
            scored_reference_for(reference_path)
        return

    scored, _ = scored_reference_for(reference_path)
    assert scored["variable"].tolist() == ["snap"]


def test_annotation_and_freeze_readers_reject_coerced_csv_id(tmp_path, monkeypatch):
    from policybench import annotation_validation
    from scripts import freeze_snapshot

    country_dir = tmp_path / "us"
    country_dir.mkdir()
    reference_path = country_dir / "reference_outputs.csv"
    reference_path.write_text("scenario_id,variable,value\nNA,ssi,0\n43,snap,500\n")
    (country_dir / FILENAME).write_text(
        json.dumps({"exclusions": [_entry(scenario_id="<NA>")]})
    )

    with pytest.raises(ReferenceExclusionError, match="is not a reference"):
        annotation_validation.scored_reference(country_dir)

    reference_path.write_text("scenario_id,variable,value\n042,ssi,0\n43,snap,500\n")
    (country_dir / FILENAME).write_text(
        json.dumps({"exclusions": [_entry(scenario_id="42")]})
    )

    assert read_reference_csv(reference_path)["scenario_id"].tolist() == ["042", "43"]

    annotations_dir = tmp_path / "annotations"
    annotations_dir.mkdir()
    monkeypatch.setattr(freeze_snapshot, "RUN_DEST", country_dir)
    monkeypatch.setattr(freeze_snapshot, "ANNOTATIONS_DEST", annotations_dir)
    monkeypatch.setattr(
        freeze_snapshot,
        "load_adjudications",
        lambda _path: [{"scenario_id": "42", "variable": "ssi"}],
    )
    monkeypatch.setattr(
        freeze_snapshot, "excluded_case_keys", lambda _adj: {("42", "ssi")}
    )
    with pytest.raises(ReferenceExclusionError, match="is not a reference"):
        freeze_snapshot.reference_exclusions_block()


@pytest.fixture
def reference_with_colliding_keys():
    return _reference().assign(
        scenario_id=pd.Series([42, "42", "43"], dtype=object),
        variable=["ssi", "ssi", "snap"],
        value=[0.0, 0.0, 500.0],
    )


def test_split_excludes_unique_key_among_colliding_keys(reference_with_colliding_keys):
    reference = reference_with_colliding_keys
    entry = _entry(scenario_id="43", variable="snap", frozen_value=500.0)
    scored, excluded = split_reference(reference, [entry])
    pd.testing.assert_frame_equal(scored, reference.iloc[:2])
    pd.testing.assert_frame_equal(excluded, reference.iloc[2:].reset_index(drop=True))


def test_split_rejects_requested_colliding_key(reference_with_colliding_keys):
    with pytest.raises(ReferenceExclusionError, match="ambiguous"):
        split_reference(reference_with_colliding_keys, [_entry(scenario_id="42")])


def test_exclusion_lookup_preserves_key_order_and_entry():
    record = _entry(scenario_id=42)
    assert exclusion_lookup([record]) == {("42", "ssi"): record}


@pytest.mark.parametrize(
    ("at_tolerance", "outside_tolerance"),
    [(0.001, 0.002), (-0.001, -0.002)],
    ids=["frozen-higher", "frozen-lower"],
)
def test_exclusion_reference_tolerance_boundary(at_tolerance, outside_tolerance):
    reference = _reference()
    verify_exclusions_against_reference(reference, [_entry(frozen_value=at_tolerance)])
    with pytest.raises(ReferenceExclusionError, match="does not match"):
        verify_exclusions_against_reference(
            reference, [_entry(frozen_value=outside_tolerance)]
        )


def test_no_exclusions_returns_empty_slice():
    reference = _reference().set_axis(pd.Index([10, 20, 30], name="source"))
    original = reference.copy()
    expected_scored = original.reset_index(drop=True)
    expected_excluded = original.iloc[:0]
    scored, excluded = split_reference(reference, [])
    pd.testing.assert_frame_equal(reference, original, check_exact=True)
    pd.testing.assert_frame_equal(scored, expected_scored)
    pd.testing.assert_frame_equal(excluded, expected_excluded)


@given(scenario_id=st.one_of(st.integers(), st.text(min_size=1)))
@example(scenario_id="scenario_001")
def test_split_rejects_exclusion_for_header_only_reference(scenario_id):
    reference = pd.read_csv(StringIO("scenario_id,variable,value\n"))
    exclusions = [_entry(scenario_id=scenario_id)]

    with pytest.raises(ReferenceExclusionError, match="not a reference"):
        verify_exclusions_against_reference(reference, exclusions)
    with pytest.raises(ReferenceExclusionError, match="not a reference"):
        split_reference(reference, exclusions)


def test_split_refuses_a_mismatched_frozen_value():
    with pytest.raises(ReferenceExclusionError, match="does not match"):
        split_reference(_reference(), [_entry(frozen_value=7.0)])


def test_split_preserves_scored_columns_and_reindexes():
    reference = _reference().set_axis(pd.Index([10, 20, 30], name="source"))
    original = reference.copy()
    expected = original.iloc[1:].reset_index(drop=True)
    scored, _ = split_reference(reference, [_entry()])
    pd.testing.assert_frame_equal(reference, original, check_exact=True)
    pd.testing.assert_frame_equal(scored, expected)


@pytest.mark.parametrize(
    ("sidecar_overrides", "csv_frozen_value", "error"),
    [
        pytest.param(
            {"frozen_value": "NaN"}, 0.0, "non-finite values", id="sidecar-frozen-nan"
        ),
        pytest.param(
            {"alternative_value": "NaN"},
            0.0,
            "non-finite values",
            id="sidecar-alternative-nan",
        ),
        pytest.param(
            {}, float("nan"), "non-finite reference", id="reference-csv-blank"
        ),
    ],
)
def test_snapshot_refuses_nonfinite_exclusions(
    tmp_path, monkeypatch, sidecar_overrides, csv_frozen_value, error
):
    run_dir = tmp_path / "run"
    annotations_dir = tmp_path / "annotations"
    run_dir.mkdir()
    annotations_dir.mkdir()
    monkeypatch.setattr(freeze_snapshot, "RUN_DEST", run_dir)
    monkeypatch.setattr(freeze_snapshot, "ANNOTATIONS_DEST", annotations_dir)

    entry = _entry(**sidecar_overrides)
    (run_dir / FILENAME).write_text(json.dumps({"exclusions": [entry]}))

    reference = _reference()
    reference.loc[0, "value"] = csv_frozen_value
    reference.to_csv(run_dir / "reference_outputs.csv", index=False)

    adjudication = {
        "country": "us",
        "scenario_id": entry["scenario_id"],
        "variable": entry["variable"],
        "judge_model": "synthetic-judge",
        "judge_failure_source": "llm_error",
        "judge_failure_subtype": "other",
        "adjudicated_failure_source": "prompt_ambiguity",
        "adjudicated_failure_subtype": "other",
        "adjudicated_on": "2026-09-05",
        "adjudicator": "developer",
        "reasoning": "The synthetic prompt does not specify the input.",
        "excluded_from_scoring": True,
    }
    (annotations_dir / freeze_snapshot.ADJUDICATIONS_NAME).write_text(
        json.dumps({"adjudications": [adjudication]})
    )

    with pytest.raises(ReferenceExclusionError, match=error):
        freeze_snapshot.reference_exclusions_block()
