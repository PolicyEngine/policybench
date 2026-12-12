import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory

import pandas as pd
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from policybench.fold_board import FoldError, fold_board


def predictions(model: str, n_scenarios: int, rows_per_scenario: int = 2):
    records = []
    for i in range(n_scenarios):
        for j in range(rows_per_scenario):
            records.append(
                {
                    "model": model,
                    "scenario_id": f"scenario_{i:03d}",
                    "variable": f"var_{j}",
                    "prediction": 1.0,
                }
            )
    return pd.DataFrame(records)


@pytest.fixture
def board(tmp_path: Path):
    base = pd.concat(
        [predictions("model-a", 3), predictions("model-b", 3)], ignore_index=True
    )
    base_path = tmp_path / "base.csv"
    base.to_csv(base_path, index=False)
    scoring = tmp_path / "scoring"
    scoring.mkdir()
    (scoring / "reference_outputs.csv").write_text("scenario_id\n")
    (scoring / "reference_outputs.csv.meta.json").write_text(
        json.dumps(
            {
                "policyengine_bundles": {"us": {"model_version": "1.755.4"}},
                "reference_csv_sha256": hashlib.sha256(b"scenario_id\n").hexdigest(),
            }
        )
    )
    (scoring / "scenarios.csv").write_text("scenario_id\n")
    return base_path, scoring


def test_folds_complete_model(board, tmp_path):
    base_path, scoring = board
    add = tmp_path / "new.csv"
    predictions("model-c", 3).to_csv(add, index=False)
    result = fold_board(base_path, [add], scoring, tmp_path / "out", export=False)
    assert result["folded"] == ["model-c"]
    assert result["models"] == 3
    combined = pd.read_csv(tmp_path / "out" / "us" / "predictions.csv")
    assert combined.model.nunique() == 3
    assert (tmp_path / "out" / "by_model" / "model-c.csv").exists()
    assert (tmp_path / "out" / "us" / "reference_outputs.csv").exists()


def test_fold_preserves_new_addition_columns(board, tmp_path):
    base_path, scoring = board
    add = tmp_path / "new.csv"
    frame = predictions("model-c", 3)
    frame["cache_write_prompt_tokens"] = 12.5
    frame.to_csv(add, index=False)

    fold_board(base_path, [add], scoring, tmp_path / "out", export=False)

    combined = pd.read_csv(tmp_path / "out" / "us" / "predictions.csv")
    assert "cache_write_prompt_tokens" in combined
    assert (
        combined.loc[combined["model"] == "model-c", "cache_write_prompt_tokens"]
        .eq(12.5)
        .all()
    )
    assert (
        combined.loc[
            combined["model"].isin(["model-a", "model-b"]),
            "cache_write_prompt_tokens",
        ]
        .isna()
        .all()
    )


def test_excludes_short_run(board, tmp_path):
    base_path, scoring = board
    add = tmp_path / "short.csv"
    predictions("model-c", 2).to_csv(add, index=False)
    result = fold_board(base_path, [add], scoring, tmp_path / "out", export=False)
    assert result["folded"] == []
    assert "4 rows (need 6)" in result["excluded"]["model-c"]
    assert result["models"] == 2


@pytest.mark.parametrize("export", [False, True])
def test_rejects_wrong_grid_with_matching_count(board, tmp_path, export):
    base_path, scoring = board
    add = tmp_path / "new.csv"
    frame = predictions("model-c", 3)
    frame.loc[[0, 4], "variable"] = "var_extra"
    frame.iloc[::-1].to_csv(add, index=False)

    with pytest.raises(FoldError) as error:
        fold_board(base_path, [add], scoring, tmp_path / "out", export=export)

    assert "model-c" in str(error.value)
    assert "missing ('scenario_000', 'var_0')" in str(error.value)
    assert "extra ('scenario_000', 'var_extra')" in str(error.value)
    assert not (tmp_path / "out").exists()


def test_rejects_incomplete_keys(board, tmp_path):
    base_path, scoring = board
    add = tmp_path / "new.csv"
    frame = predictions("model-c", 3)
    frame.loc[0, "variable"] = ""
    frame.to_csv(add, index=False)
    with pytest.raises(FoldError, match="missing.*variable"):
        fold_board(base_path, [add], scoring, tmp_path / "out", export=False)


def test_rejects_inconsistent_base_grids(board, tmp_path):
    base_path, scoring = board
    base = pd.read_csv(base_path)
    base.loc[base.index[-1], "scenario_id"] = "other"
    base.to_csv(base_path, index=False)

    with pytest.raises(FoldError, match="model-b.*missing.*extra"):
        fold_board(base_path, [], scoring, tmp_path / "out", export=False)


@settings(max_examples=20, deadline=None)
@given(
    st.lists(st.tuples(st.integers(0, 9), st.integers(0, 9)), min_size=1, unique=True)
)
def test_fold_requires_the_same_pairs_in_any_order(pairs):
    with TemporaryDirectory() as directory:
        root = Path(directory)
        base, add = root / "base.csv", root / "new.csv"
        frame = pd.DataFrame(pairs, columns=["scenario_id", "variable"])
        frame.assign(model="base").to_csv(base, index=False)
        new = frame.iloc[::-1].assign(model="new")
        new.to_csv(add, index=False)
        scoring = root / "scoring"
        scoring.mkdir()
        result = fold_board(base, [add], scoring, root / "out", export=False)
        assert result["folded"] == ["new"]

        # A leading zero changes the identifier, even in an all-numeric column.
        new["scenario_id"] = new["scenario_id"].astype(str)
        new.loc[0, "scenario_id"] = "0" + new.loc[0, "scenario_id"]
        new.to_csv(add, index=False)
        with pytest.raises(FoldError, match="missing.*extra"):
            fold_board(base, [add], scoring, root / "out", export=False)


def test_rejects_duplicate_rows(board, tmp_path):
    base_path, scoring = board
    dupes = predictions("model-c", 3)
    dupes = pd.concat([dupes, dupes.iloc[:1]], ignore_index=True)
    dupes_path = tmp_path / "dupes.csv"
    dupes.to_csv(dupes_path, index=False)

    with pytest.raises(FoldError, match="duplicate scenario/variable"):
        fold_board(base_path, [dupes_path], scoring, tmp_path / "out", export=False)


def test_rejects_existing_model(board, tmp_path):
    base_path, scoring = board
    existing = tmp_path / "existing.csv"
    predictions("model-a", 3).to_csv(existing, index=False)

    with pytest.raises(FoldError, match="already on the base board"):
        fold_board(base_path, [existing], scoring, tmp_path / "out", export=False)


def test_rejects_duplicate_model_additions(board, tmp_path):
    base_path, scoring = board
    first = tmp_path / "first.csv"
    second = tmp_path / "second.csv"
    predictions("model-c", 3).to_csv(first, index=False)
    predictions("model-c", 3).to_csv(second, index=False)

    with pytest.raises(FoldError, match="duplicate model addition"):
        fold_board(
            base_path,
            [first, second],
            scoring,
            tmp_path / "out",
            export=False,
        )


def test_unbalanced_base_raises(board, tmp_path):
    base_path, scoring = board
    frame = pd.read_csv(base_path)
    extra = frame.iloc[:1].copy()
    extra["variable"] = "var_extra"
    frame = pd.concat([frame, extra], ignore_index=True)
    frame.to_csv(base_path, index=False)
    with pytest.raises(FoldError, match="unequal per-model row counts"):
        fold_board(base_path, [], scoring, tmp_path / "out", export=False)


@pytest.mark.parametrize("export", [False, True])
@pytest.mark.parametrize("alias", ["direct", "directory", "source_file", "hardlink"])
def test_overlap_refuses_before_staging(board, tmp_path, export, alias):
    base_path, scoring = board
    out = tmp_path / "out"
    out.mkdir()
    us = out / "us"
    if alias == "direct":
        scoring = scoring.rename(us)
    elif alias == "directory":
        us.symlink_to(scoring, target_is_directory=True)
    else:
        us.mkdir()
        (us / "reference_outputs.csv").write_text("stale")
        if alias == "source_file":
            source = scoring / "scenarios.csv.meta.json"
            source.symlink_to(us / "reference_outputs.csv")
        else:
            (us / "scenarios.csv").hardlink_to(scoring / "scenarios.csv")

    before = {p: p.read_bytes() for p in [*scoring.iterdir(), *us.iterdir()]}
    with pytest.raises(FoldError, match="overlap"):
        fold_board(base_path, [], scoring, out, export=export)

    assert {p: p.read_bytes() for p in before} == before
    assert not (us / "predictions.csv").exists()
    assert not (out / "by_model").exists()


def test_prediction_output_cannot_overwrite_an_input(board, tmp_path):
    base_path, scoring = board
    add = tmp_path / "new.csv"
    predictions("model-c", 3).to_csv(add, index=False)
    out = tmp_path / "out"
    (out / "us").mkdir(parents=True)
    (out / "us" / "predictions.csv").symlink_to(add)
    original = add.read_bytes()

    with pytest.raises(FoldError, match="overlap"):
        fold_board(base_path, [add], scoring, out, export=False)

    assert add.read_bytes() == original
    assert not (out / "by_model").exists()


def test_fold_copies_the_reference_sidecar(board, tmp_path):
    """The exporter reads reference_outputs.csv.meta.json for the payload's
    PolicyEngine provenance, so a folded board must carry it."""
    base_path, scoring = board
    add = tmp_path / "new.csv"
    predictions("model-c", 3).to_csv(add, index=False)
    fold_board(base_path, [add], scoring, tmp_path / "out", export=False)
    copied = tmp_path / "out" / "us" / "reference_outputs.csv.meta.json"
    assert copied.exists()
    assert json.loads(copied.read_text())["policyengine_bundles"]["us"] == {
        "model_version": "1.755.4"
    }


def test_export_refuses_a_scoring_source_without_the_sidecar(board, tmp_path):
    """Without the sidecar the export would fall back to the exporting
    machine's installed policyengine-us as the reference provenance."""
    base_path, scoring = board
    (scoring / "reference_outputs.csv.meta.json").unlink()
    add = tmp_path / "new.csv"
    predictions("model-c", 3).to_csv(add, index=False)
    with pytest.raises(ValueError, match="reference_outputs.csv.meta.json"):
        fold_board(base_path, [add], scoring, tmp_path / "out", export=True)


def test_reused_output_removes_stale_reference_sidecar_before_export(board, tmp_path):
    base_path, scoring = board
    (scoring / "reference_outputs.csv.meta.json").unlink()
    out_dir = tmp_path / "out"
    stale_sidecar = out_dir / "us" / "reference_outputs.csv.meta.json"
    stale_sidecar.parent.mkdir(parents=True)
    stale_sidecar.write_text(
        json.dumps({"policyengine_bundles": {"us": {"model_version": "stale"}}})
    )

    with pytest.raises(ValueError, match="Reference provenance sidecar is missing"):
        fold_board(base_path, [], scoring, out_dir, export=True)

    assert not stale_sidecar.exists()


def test_reused_output_replaces_reference_sidecar_from_source(board, tmp_path):
    base_path, scoring = board
    out_dir = tmp_path / "out"
    destination = out_dir / "us" / "reference_outputs.csv.meta.json"
    destination.parent.mkdir(parents=True)
    destination.write_text(
        json.dumps({"policyengine_bundles": {"us": {"model_version": "stale"}}})
    )
    source = scoring / "reference_outputs.csv.meta.json"
    source.write_text(
        json.dumps({"policyengine_bundles": {"us": {"model_version": "fresh"}}})
    )

    fold_board(base_path, [], scoring, out_dir, export=False)

    assert destination.read_bytes() == source.read_bytes()


def test_export_requires_a_digest_for_a_legacy_reference_sidecar(board, tmp_path):
    base_path, scoring = board
    (scoring / "reference_outputs.csv.meta.json").write_text(
        json.dumps(
            {
                "country": "us",
                "policyengine_bundles": {
                    "us": {
                        "model_package": "policyengine-us",
                        "model_version": "1.755.4",
                        "data_package": "populace-data",
                        "data_version": "0.1.0",
                        "default_dataset": "populace_us_2024",
                        "default_dataset_uri": "hf://example/dataset@revision",
                    }
                },
            }
        )
    )

    with pytest.raises(ValueError, match="no reference_csv_sha256"):
        fold_board(base_path, [], scoring, tmp_path / "out", export=True)


def test_fold_carries_the_reference_exclusion_record(board, tmp_path):
    """The exporter scores whatever reference files sit beside the predictions,
    so the exclusion record must travel with the reference CSV and stale
    copies must not survive a reused output directory."""
    from policybench.reference_exclusions import (
        exclusions_path_for,
        load_reference_exclusions,
    )

    base_path, scoring = board
    add = tmp_path / "new.csv"
    predictions("model-c", 3).to_csv(add, index=False)
    record = {
        "exclusions": [
            {
                "scenario_id": "scenario_000",
                "variable": "snap",
                "reason_code": "reference_depends_on_unlisted_input",
                "unlisted_input": "meets_ssi_disability_criteria",
                "alternative_reading": "The disabled flag is read as the criterion.",
                "frozen_value": 0.0,
                "alternative_value": 100.0,
                "engine_version": "policyengine-us 1.755.4",
                "decided_on": "2026-09-05",
                "decided_by": "developer",
            }
        ]
    }
    (scoring / "reference_exclusions.json").write_text(json.dumps(record))

    out = tmp_path / "out"
    fold_board(base_path, [add], scoring, out, export=False)
    copied = exclusions_path_for(out / "us" / "reference_outputs.csv")
    assert copied.read_text() == json.dumps(record)
    assert len(load_reference_exclusions(copied)) == 1

    # A scoring source without a record leaves none behind in a reused out dir.
    (scoring / "reference_exclusions.json").unlink()
    fold_board(base_path, [add], scoring, out, export=False)
    assert not copied.exists()
