"""Validation and scoring contracts for reference exclusions."""

import json

import pandas as pd
import pytest

from policybench.reference_exclusions import (
    FILENAME,
    ReferenceExclusionError,
    exclusion_lookup,
    load_reference_exclusions,
    split_reference,
    verify_exclusions_against_reference,
)
from tests.test_reference_exclusions import _entry, _reference


def test_exclusion_required_null(tmp_path):
    path = tmp_path / FILENAME
    path.write_text(json.dumps({"exclusions": [_entry(decided_by=None)]}))
    with pytest.raises(ReferenceExclusionError, match="decided_by"):
        load_reference_exclusions(path)


def test_exclusion_nonnumeric_string(tmp_path):
    path = tmp_path / FILENAME
    path.write_text(json.dumps({"exclusions": [_entry(frozen_value="bad")]}))
    with pytest.raises(ReferenceExclusionError, match="non-numeric"):
        load_reference_exclusions(path)


def test_exclusion_readings_at_micro_threshold(tmp_path):
    path = tmp_path / FILENAME
    entry = _entry(frozen_value=0, alternative_value=1e-6)
    path.write_text(json.dumps({"exclusions": [entry]}))
    with pytest.raises(ReferenceExclusionError, match="same reference"):
        load_reference_exclusions(path)


def test_exclusion_readings_above_micro_threshold(tmp_path):
    path = tmp_path / FILENAME
    entry = _entry(frozen_value=0, alternative_value=2e-6)
    path.write_text(json.dumps({"exclusions": [entry]}))
    assert load_reference_exclusions(path) == [entry]


def test_exclusion_keys_normalize_scenario_id():
    reference = _reference()
    reference.loc[0, "scenario_id"] = "42"
    _, excluded = split_reference(reference, [_entry(scenario_id=42)])
    assert excluded["scenario_id"].tolist() == ["42"]


def test_exclusion_lookup_preserves_key_order_and_entry():
    record = _entry(scenario_id=42)
    assert exclusion_lookup([record]) == {("42", "ssi"): record}


def test_exclusion_reference_tolerance_boundary():
    verify_exclusions_against_reference(_reference(), [_entry(frozen_value=0.001)])
    with pytest.raises(ReferenceExclusionError, match="does not match"):
        verify_exclusions_against_reference(_reference(), [_entry(frozen_value=0.002)])


def test_no_exclusions_returns_empty_slice():
    reference = _reference().rename_axis("source")
    scored, excluded = split_reference(reference, [])
    pd.testing.assert_frame_equal(scored, reference.reset_index(drop=True))
    pd.testing.assert_frame_equal(excluded, reference.iloc[:0])


def test_split_refuses_a_mismatched_frozen_value():
    with pytest.raises(ReferenceExclusionError, match="does not match"):
        split_reference(_reference(), [_entry(frozen_value=7.0)])


def test_split_preserves_scored_columns_and_reindexes():
    reference = _reference()
    scored, _ = split_reference(reference, [_entry()])
    pd.testing.assert_frame_equal(scored, reference.iloc[1:].reset_index(drop=True))
