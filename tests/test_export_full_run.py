import hashlib
import json
import sys
from pathlib import Path

import pandas as pd
import pytest

from policybench import annotation_validation
from policybench.analysis import REASONING_EFFORT_OVERRIDE_ENV
from policybench.case_annotations import wrong_prediction_rows
from policybench.dashboard_schema import validate_country_payload
from policybench.full_run_export import (
    CASE_VALUE_COLUMNS,
    ROW_VALUE_COLUMNS,
    ReferenceProvenanceError,
    load_annotations,
    load_case_annotations,
    load_predictions,
    merge_annotations,
    merge_case_annotations,
)
from policybench.reference_exclusions import split_reference_csv
from policybench.reference_record import WHOLE_DOLLARS_CAUSE
from tests.test_accepted_readings_in_run import (
    judged,
    name_the_record,
    write_notes,
    write_run,
)


def _write_predictions(path: Path, model: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(
        [
            {
                "model": model,
                "scenario_id": "s001",
                "variable": "income_tax",
                "prediction": 1,
            }
        ]
    ).to_csv(path, index=False)


def test_load_predictions_prefers_by_model_outputs(tmp_path: Path) -> None:
    country_dir = tmp_path / "us"
    _write_predictions(country_dir / "predictions.csv", "last_model_only")
    _write_predictions(country_dir / "by_model" / "model_a.csv", "model_a")
    _write_predictions(country_dir / "by_model" / "model_b.csv", "model_b")
    (country_dir / "by_model" / "directory.csv").mkdir()

    combined = country_dir / "predictions.csv"
    before = combined.read_bytes()
    predictions = load_predictions(country_dir)
    assert sorted(predictions["model"]) == ["model_a", "model_b"]
    assert combined.read_bytes() == before

    # The combined file is written only where a caller asks for it.
    load_predictions(country_dir, save=True)
    assert sorted(pd.read_csv(combined)["model"]) == ["model_a", "model_b"]


def test_load_predictions_rejects_dangling_shard_before_rewrite(tmp_path):
    combined = tmp_path / "predictions.csv"
    _write_predictions(combined, "original")
    original = combined.read_bytes()
    shards = tmp_path / "by_model"
    _write_predictions(shards / "ok.csv", "ok")
    (shards / "broken.csv").symlink_to(shards / "missing")

    with pytest.raises(ValueError, match="broken.csv"):
        load_predictions(tmp_path, save=True)

    assert combined.read_bytes() == original


def test_load_predictions_rejects_duplicate_keys_with_mixed_csv_inference(
    tmp_path: Path,
) -> None:
    by_model = tmp_path / "by_model"
    by_model.mkdir()
    combined = tmp_path / "predictions.csv"
    original = b"model,scenario_id,variable,prediction\nmodel-a,1,snap,100\n"
    combined.write_bytes(original)
    (by_model / "first.csv").write_bytes(original)
    (by_model / "second.csv").write_bytes(original + b"model-a,s002,snap,0\n")

    with pytest.raises(ValueError, match="Duplicate prediction rows"):
        load_predictions(tmp_path, save=True)

    assert combined.read_bytes() == original


def test_load_predictions_falls_back_to_root_predictions(tmp_path: Path) -> None:
    country_dir = tmp_path / "us"
    _write_predictions(country_dir / "predictions.csv", "combined")

    predictions = load_predictions(country_dir)

    assert predictions["model"].tolist() == ["combined"]


def test_load_predictions_reads_compressed_snapshot_predictions(
    tmp_path: Path,
) -> None:
    country_dir = tmp_path / "us"
    _write_predictions(country_dir / "predictions.csv.gz", "compressed")

    predictions = load_predictions(country_dir)

    assert predictions["model"].tolist() == ["compressed"]


def _write_duplicate_run(country_dir: Path, filename: str) -> None:
    country_dir.mkdir(parents=True)
    (country_dir / "reference_outputs.csv").write_text(
        "scenario_id,variable,value\ns001,snap,100\n"
    )
    pd.DataFrame(
        {
            "model": ["model-a", "model-a"],
            "scenario_id": ["s001", "s001"],
            "variable": ["snap", "snap"],
            "prediction": [0, 1],
        }
    ).to_csv(country_dir / filename, index=False)


@pytest.mark.parametrize("filename", ["predictions.csv", "predictions.csv.gz"])
@pytest.mark.parametrize(
    "reader",
    [
        load_predictions,
        wrong_prediction_rows,
        annotation_validation.wrong_prediction_rows,
    ],
    ids=["loader", "case-notes", "validation"],
)
def test_rejects_duplicate_combined_predictions(tmp_path, filename, reader):
    country_dir = tmp_path / "us"
    _write_duplicate_run(country_dir, filename)
    original = (country_dir / filename).read_bytes()

    with pytest.raises(ValueError, match="Duplicate prediction rows"):
        reader(country_dir)

    assert (country_dir / filename).read_bytes() == original


def test_case_notes_reject_duplicate_predictions_from_bound_reader(tmp_path):
    country_dir = tmp_path / "us"
    _write_duplicate_run(country_dir, "bound.csv")
    _write_predictions(country_dir / "predictions.csv", "other")

    with pytest.raises(ValueError, match="Duplicate prediction rows"):
        wrong_prediction_rows(
            country_dir, prediction_reader=lambda path: pd.read_csv(path / "bound.csv")
        )


def test_snapshot_audit_rejects_duplicate_compressed_predictions(tmp_path):
    (tmp_path / "manifest.json").write_text(
        json.dumps({"source_run_labels": {"us": "run"}})
    )
    country_dir = tmp_path / "runs" / "run"
    _write_duplicate_run(country_dir, "predictions.csv.gz")
    _write_predictions(country_dir / "predictions.csv", "other")

    with pytest.raises(ValueError, match="Duplicate prediction rows"):
        annotation_validation.validate_snapshot_audit(
            snapshot_dir=tmp_path, annotations_dir=tmp_path / "notes", country="us"
        )


def test_load_annotations_reads_run_annotations(tmp_path: Path) -> None:
    annotations_dir = tmp_path / "full_run" / "annotations"
    annotations_dir.mkdir(parents=True)
    pd.DataFrame(
        [
            {
                "country": "us",
                "model": "model_a",
                "scenario_id": "s001",
                "variable": "income_tax",
                "annotation": "Wrong tax bracket.",
                "failure_source": "llm_error",
                "failure_subtype": "thresholds_rates",
            }
        ]
    ).to_csv(annotations_dir / "us_tax_annotations.csv", index=False)

    annotations = load_annotations(tmp_path / "full_run" / "us")

    assert annotations.to_dict(orient="records") == [
        {
            "model": "model_a",
            "scenario_id": "s001",
            "variable": "income_tax",
            "annotation": "Wrong tax bracket.",
            "failure_source": "llm_error",
            "failure_subtype": "thresholds_rates",
        }
    ]


NOTE = {
    "country": "us",
    "scenario_id": "s001",
    "annotation": "MOCK note.",
    "failure_source": "llm_error",
    "failure_subtype": "other",
}


@pytest.mark.parametrize("name", ["scored_against", "judged_reference"])
def test_load_annotations_keeps_what_a_note_was_written_about(tmp_path, name):
    """The column is read as text. An empty cell stays empty, and no text in it is
    taken for a missing value."""
    folder = tmp_path / "full_run" / "annotations"
    folder.mkdir(parents=True)
    values = ["$1,250.00", "", "No", "NA", "0"]
    rows = [
        {**NOTE, "model": f"m{n}", "variable": "snap", name: value}
        for n, value in enumerate(values)
    ]
    path = folder / "us_audit_row_annotations.csv"
    pd.DataFrame(rows).to_csv(path, index=False)
    loaded = load_annotations(tmp_path / "full_run" / "us")
    assert loaded[name].tolist() == values
    # The notes of a second file without the column name nothing.
    other = {**NOTE, "model": "m9", "variable": "ssi"}
    pd.DataFrame([other]).to_csv(folder / "us_other_annotations.csv", index=False)
    loaded = load_annotations(tmp_path / "full_run" / "us")
    assert loaded[name].tolist() == [*values, ""]
    # Without the column nowhere, the table has none.
    path.unlink()
    loaded = load_annotations(tmp_path / "full_run" / "us")
    assert list(loaded.columns) == [
        "model",
        "scenario_id",
        "variable",
        "annotation",
        "failure_source",
        "failure_subtype",
    ]


def test_load_case_annotations_keeps_what_a_note_was_written_about(tmp_path):
    folder = tmp_path / "full_run" / "annotations"
    folder.mkdir(parents=True)
    note = {
        "scenario_id": "s001",
        "case_annotation": "MOCK note.",
        "case_failure_sources": "llm_error",
        "case_failure_subtypes": "other",
    }
    named = {"case_judged_reference": "$3.00", "case_scored_against": '{"m": "$1.00"}'}
    rows = [
        {**note, "variable": "snap", **named},
        {**note, "variable": "ssi", **dict.fromkeys(named, "")},
    ]
    path = folder / "us_case_notes.csv"
    pd.DataFrame(rows).to_csv(path, index=False)
    loaded = load_case_annotations(tmp_path / "full_run" / "us")
    for column, value in named.items():
        assert loaded[column].tolist() == [value, ""]
    pd.DataFrame(rows).drop(columns=list(named)).to_csv(path, index=False)
    loaded = load_case_annotations(tmp_path / "full_run" / "us")
    assert list(loaded.columns) == ["scenario_id", "variable", *list(note)[1:]]


def test_load_annotations_rejects_duplicate_prediction_keys(tmp_path: Path) -> None:
    annotations_dir = tmp_path / "full_run" / "annotations"
    annotations_dir.mkdir(parents=True)
    pd.DataFrame(
        [
            {
                "model": "model_a",
                "scenario_id": "s001",
                "variable": "income_tax",
                "annotation": "First.",
                "failure_source": "llm_error",
                "failure_subtype": "thresholds_rates",
            },
            {
                "model": "model_a",
                "scenario_id": "s001",
                "variable": "income_tax",
                "annotation": "Duplicate.",
                "failure_source": "llm_error",
                "failure_subtype": "thresholds_rates",
            },
        ]
    ).to_csv(annotations_dir / "us_tax_annotations.csv", index=False)

    try:
        load_annotations(tmp_path / "full_run" / "us")
    except ValueError as error:
        assert "Duplicate annotations" in str(error)
    else:
        raise AssertionError("Expected duplicate annotations to fail")


def test_load_annotations_rejects_missing_failure_category(tmp_path: Path) -> None:
    annotations_dir = tmp_path / "full_run" / "annotations"
    annotations_dir.mkdir(parents=True)
    pd.DataFrame(
        [
            {
                "model": "model_a",
                "scenario_id": "s001",
                "variable": "income_tax",
                "annotation": "Wrong tax bracket.",
            },
        ]
    ).to_csv(annotations_dir / "us_tax_annotations.csv", index=False)

    try:
        load_annotations(tmp_path / "full_run" / "us")
    except ValueError as error:
        assert "failure_source" in str(error)
        assert "failure_subtype" in str(error)
    else:
        raise AssertionError("Expected missing failure category to fail")


def test_load_case_annotations_reads_run_case_notes(tmp_path: Path) -> None:
    annotations_dir = tmp_path / "full_run" / "annotations"
    annotations_dir.mkdir(parents=True)
    pd.DataFrame(
        [
            {
                "country": "us",
                "scenario_id": "s001",
                "variable": "income_tax",
                "case_annotation": "Two models used the wrong bracket.",
                "case_failure_sources": "llm_error",
                "case_failure_subtypes": "thresholds_rates",
            }
        ]
    ).to_csv(annotations_dir / "us_case_notes.csv", index=False)

    case_annotations = load_case_annotations(tmp_path / "full_run" / "us")

    assert case_annotations.to_dict(orient="records") == [
        {
            "scenario_id": "s001",
            "variable": "income_tax",
            "case_annotation": "Two models used the wrong bracket.",
            "case_failure_sources": "llm_error",
            "case_failure_subtypes": "thresholds_rates",
        }
    ]


def test_load_case_annotations_rejects_duplicate_case_keys(tmp_path: Path) -> None:
    annotations_dir = tmp_path / "full_run" / "annotations"
    annotations_dir.mkdir(parents=True)
    pd.DataFrame(
        [
            {
                "scenario_id": "s001",
                "variable": "income_tax",
                "case_annotation": "First.",
                "case_failure_sources": "llm_error",
                "case_failure_subtypes": "thresholds_rates",
            },
            {
                "scenario_id": "s001",
                "variable": "income_tax",
                "case_annotation": "Duplicate.",
                "case_failure_sources": "llm_error",
                "case_failure_subtypes": "thresholds_rates",
            },
        ]
    ).to_csv(annotations_dir / "us_case_notes.csv", index=False)

    try:
        load_case_annotations(tmp_path / "full_run" / "us")
    except ValueError as error:
        assert "Duplicate case annotations" in str(error)
    else:
        raise AssertionError("Expected duplicate case annotations to fail")


def test_merge_case_annotations_attaches_notes_to_prediction_rows() -> None:
    predictions = pd.DataFrame(
        [
            {
                "model": "model_a",
                "scenario_id": "s001",
                "variable": "income_tax",
                "prediction": 100,
            }
        ]
    )
    case_annotations = pd.DataFrame(
        [
            {
                "scenario_id": "s001",
                "variable": "income_tax",
                "case_annotation": "Shared case note.",
                "case_failure_sources": "llm_error",
                "case_failure_subtypes": "thresholds_rates",
            }
        ]
    )

    merged = merge_case_annotations(predictions, case_annotations)

    assert merged["case_annotation"].tolist() == ["Shared case note."]
    assert merged["case_failure_sources"].tolist() == ["llm_error"]
    assert merged["case_failure_subtypes"].tolist() == ["thresholds_rates"]


def test_merge_annotations_preserves_unannotated_budget_exhaustion() -> None:
    predictions = pd.DataFrame(
        [
            {
                "model": "model_a",
                "scenario_id": "s001",
                "variable": "income_tax",
                "failure_source": "budget_exhausted_at_ceiling",
            },
            {
                "model": "model_b",
                "scenario_id": "s001",
                "variable": "income_tax",
                "failure_source": None,
            },
        ]
    )
    annotations = pd.DataFrame(
        [
            {
                "model": "model_b",
                "scenario_id": "s001",
                "variable": "income_tax",
                "annotation": "Used the wrong bracket.",
                "failure_source": "llm_error",
                "failure_subtype": "thresholds_rates",
            }
        ]
    )

    merged = merge_annotations(predictions, annotations)

    assert merged.loc[merged["model"] == "model_a", "failure_source"].iloc[0] == (
        "budget_exhausted_at_ceiling"
    )


def test_merge_annotations_cannot_overwrite_recorded_budget_exhaustion() -> None:
    predictions = pd.DataFrame(
        [
            {
                "model": "model_a",
                "scenario_id": "s001",
                "variable": "income_tax",
                "failure_source": "budget_exhausted_at_ceiling",
            }
        ]
    )
    annotations = pd.DataFrame(
        [
            {
                "model": "model_a",
                "scenario_id": "s001",
                "variable": "income_tax",
                "annotation": "Stale parse annotation.",
                "failure_source": "parse_contract_failure",
                "failure_subtype": "missing_output",
            }
        ]
    )

    merged = merge_annotations(predictions, annotations)

    assert merged["failure_source"].tolist() == ["budget_exhausted_at_ceiling"]


def test_merge_annotations_cannot_invent_budget_exhaustion() -> None:
    predictions = pd.DataFrame(
        [
            {
                "model": "model_a",
                "scenario_id": "s001",
                "variable": "income_tax",
                "prediction": 100.0,
            },
            {
                "model": "model_b",
                "scenario_id": "s001",
                "variable": "income_tax",
                "prediction": None,
            },
        ]
    )
    annotations = pd.DataFrame(
        [
            {
                "model": model,
                "scenario_id": "s001",
                "variable": "income_tax",
                "annotation": "Incorrect reserved source.",
                "failure_source": "budget_exhausted_at_ceiling",
                "failure_subtype": "missing_output",
            }
            for model in ("model_a", "model_b")
        ]
    )

    merged = merge_annotations(predictions, annotations)

    assert merged["failure_source"].tolist() == [
        "llm_error",
        "parse_contract_failure",
    ]


def test_wrong_prediction_rows_keeps_recorded_budget_source_over_annotation(
    tmp_path: Path,
) -> None:
    country_dir = tmp_path / "full_run" / "us"
    country_dir.mkdir(parents=True)
    pd.DataFrame(
        [{"scenario_id": "s001", "variable": "income_tax", "value": 100.0}]
    ).to_csv(country_dir / "reference_outputs.csv", index=False)
    pd.DataFrame(
        [
            {
                "model": "model_a",
                "scenario_id": "s001",
                "variable": "income_tax",
                "prediction": None,
                "failure_source": "budget_exhausted_at_ceiling",
            }
        ]
    ).to_csv(country_dir / "predictions.csv", index=False)
    annotations_dir = country_dir.parent / "annotations"
    annotations_dir.mkdir()
    pd.DataFrame(
        [
            {
                "model": "model_a",
                "scenario_id": "s001",
                "variable": "income_tax",
                "annotation": "Stale parse annotation.",
                "failure_source": "parse_contract_failure",
                "failure_subtype": "missing_output",
            }
        ]
    ).to_csv(annotations_dir / "us_tax_annotations.csv", index=False)

    wrong = wrong_prediction_rows(country_dir)

    assert wrong["failure_source"].tolist() == ["budget_exhausted_at_ceiling"]


def test_wrong_prediction_rows_cannot_invent_budget_source(tmp_path: Path) -> None:
    country_dir = tmp_path / "full_run" / "us"
    country_dir.mkdir(parents=True)
    pd.DataFrame(
        [{"scenario_id": "s001", "variable": "income_tax", "value": 100.0}]
    ).to_csv(country_dir / "reference_outputs.csv", index=False)
    pd.DataFrame(
        [
            {
                "model": "model_a",
                "scenario_id": "s001",
                "variable": "income_tax",
                "prediction": 200.0,
            },
            {
                "model": "model_b",
                "scenario_id": "s001",
                "variable": "income_tax",
                "prediction": None,
            },
        ]
    ).to_csv(country_dir / "predictions.csv", index=False)
    annotations_dir = country_dir.parent / "annotations"
    annotations_dir.mkdir()
    pd.DataFrame(
        [
            {
                "model": model,
                "scenario_id": "s001",
                "variable": "income_tax",
                "annotation": "Incorrect reserved source.",
                "failure_source": "budget_exhausted_at_ceiling",
                "failure_subtype": "missing_output",
            }
            for model in ("model_a", "model_b")
        ]
    ).to_csv(annotations_dir / "us_tax_annotations.csv", index=False)

    wrong = wrong_prediction_rows(country_dir).sort_values("model")

    assert wrong["failure_source"].tolist() == [
        "llm_error",
        "parse_contract_failure",
    ]


def test_available_countries_detects_only_populated_dirs(tmp_path):
    from policybench.full_run_export import _available_countries

    (tmp_path / "us").mkdir()
    (tmp_path / "us" / "reference_outputs.csv").write_text("scenario_id\n")
    (tmp_path / "uk").mkdir()  # empty -> not a runnable country dir

    assert _available_countries(tmp_path) == ["us"]


def test_country_discovery_waits_for_a_by_model_csv(tmp_path):
    from policybench.full_run_export import _available_countries

    by_model = tmp_path / "us" / "by_model"
    by_model.mkdir(parents=True)
    assert _available_countries(tmp_path) == []

    staged = by_model / "model.csv.tmp"
    _write_predictions(staged, "model")
    (by_model / "directory.csv").mkdir()
    assert _available_countries(tmp_path) == []

    staged.rename(by_model / "model.csv")
    assert _available_countries(tmp_path) == ["us"]


@pytest.mark.parametrize(
    "artifact", ["reference_outputs.csv", "predictions.csv", "predictions.csv.gz"]
)
def test_country_discovery_keeps_other_artifacts(tmp_path, artifact):
    from policybench.full_run_export import _available_countries

    (tmp_path / "uk" / "by_model").mkdir(parents=True)
    (tmp_path / "uk" / artifact).touch()
    assert _available_countries(tmp_path) == ["uk"]


def test_export_full_run_errors_clearly_when_no_country_dirs(tmp_path):
    import pytest

    from policybench.full_run_export import export_full_run

    with pytest.raises(FileNotFoundError, match="No country subdirectory"):
        export_full_run(tmp_path, skip_app_data=True)


def test_reference_policyengine_bundles_come_from_the_sidecar(tmp_path):
    """The payload's PolicyEngine provenance describes the references being
    scored, which the reference generator records beside them; the exporting
    machine's installed runtime is not evidence about them."""
    from policybench.full_run_export import reference_policyengine_bundles

    ground_truth = tmp_path / "reference_outputs.csv"
    ground_truth.write_text("scenario_id,variable,value\n")
    with pytest.raises(
        ReferenceProvenanceError,
        match="Reference provenance sidecar is missing",
    ):
        reference_policyengine_bundles(ground_truth, "us")

    sidecar = tmp_path / "reference_outputs.csv.meta.json"
    bundle = {
        "model_package": "policyengine-us",
        "model_version": "1.755.4",
        "data_package": "populace-data",
        "data_version": "0.1.0",
        "default_dataset": "populace_us_2024",
        "default_dataset_uri": (
            "hf://policyengine/populace-us/populace_us_2024.h5@build-id"
        ),
        "bundle_id": "us-4.16.1",
    }
    sidecar.write_text(
        json.dumps({"country": "us", "policyengine_bundles": {"us": bundle}})
    )
    assert reference_policyengine_bundles(ground_truth, "us") == {"us": bundle}
    with pytest.raises(
        ReferenceProvenanceError,
        match="country 'us', expected 'uk'",
    ):
        reference_policyengine_bundles(ground_truth, "uk")


def test_reference_policyengine_bundles_rejects_an_empty_bundle(tmp_path):
    from policybench.full_run_export import reference_policyengine_bundles

    ground_truth = tmp_path / "reference_outputs.csv"
    ground_truth.write_text("scenario_id,variable,value\n")
    sidecar = tmp_path / "reference_outputs.csv.meta.json"
    sidecar.write_text(
        json.dumps({"country": "us", "policyengine_bundles": {"us": {}}})
    )

    with pytest.raises(ReferenceProvenanceError) as exc_info:
        reference_policyengine_bundles(ground_truth, "us")

    message = str(exc_info.value)
    for field in (
        "model_package",
        "model_version",
        "data_package",
        "data_version",
        "default_dataset",
        "default_dataset_uri",
    ):
        assert field in message


def test_reference_policyengine_bundles_rejects_missing_model_version(tmp_path):
    from policybench.full_run_export import reference_policyengine_bundles

    ground_truth = tmp_path / "reference_outputs.csv"
    ground_truth.write_text("scenario_id,variable,value\n")
    sidecar = tmp_path / "reference_outputs.csv.meta.json"
    sidecar.write_text(
        json.dumps(
            {
                "country": "us",
                "policyengine_bundles": {
                    "us": {
                        "model_package": "policyengine-us",
                        "data_package": "populace-data",
                        "data_version": "0.1.0",
                        "default_dataset": "populace_us_2024",
                        "default_dataset_uri": "hf://example/dataset@revision",
                    }
                },
            }
        )
    )

    with pytest.raises(ReferenceProvenanceError, match="model_version"):
        reference_policyengine_bundles(ground_truth, "us")


def test_reference_policyengine_bundles_rejects_missing_dataset_identity(tmp_path):
    from policybench.full_run_export import reference_policyengine_bundles

    ground_truth = tmp_path / "reference_outputs.csv"
    ground_truth.write_text("scenario_id,variable,value\n")
    sidecar = tmp_path / "reference_outputs.csv.meta.json"
    sidecar.write_text(
        json.dumps(
            {
                "country": "us",
                "policyengine_bundles": {
                    "us": {
                        "model_package": "policyengine-us",
                        "model_version": "1.755.4",
                    }
                },
            }
        )
    )

    with pytest.raises(ReferenceProvenanceError) as exc_info:
        reference_policyengine_bundles(ground_truth, "us")

    message = str(exc_info.value)
    for field in (
        "data_package",
        "data_version",
        "default_dataset",
        "default_dataset_uri",
    ):
        assert field in message


def test_export_full_run_cli_fails_closed_without_reference_sidecar(
    tmp_path, monkeypatch
):
    from policybench.cli import main

    run_dir = tmp_path / "run"
    country_dir = run_dir / "us"
    country_dir.mkdir(parents=True)
    (country_dir / "reference_outputs.csv").write_text(
        "scenario_id,variable,value\ns001,income_tax,100\n"
    )
    (country_dir / "scenarios.csv").write_text("scenario_id,country\ns001,us\n")
    app_payload = tmp_path / "data.json"
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "policybench",
            "export-full-run",
            "--run-dir",
            str(run_dir),
            "--app-data-output",
            str(app_payload),
        ],
    )

    with pytest.raises(SystemExit, match="Reference provenance sidecar is missing"):
        main()

    assert not (country_dir / "data.json").exists()
    assert not (run_dir / "data.json").exists()
    assert not app_payload.exists()


def _write_sidecar(reference: Path, **more) -> str:
    """A reference sidecar without a digest of its own; returns the pin it needs. What
    a sidecar that is there already says of the run's revisions stays."""
    bundle = {
        "model_package": "policyengine-us",
        "model_version": "1.755.4",
        "data_package": "populace-data",
        "data_version": "0.1.0",
        "default_dataset": "populace_us_2024",
        "default_dataset_uri": "hf://example/dataset@revision",
    }
    path = reference.with_name(reference.name + ".meta.json")
    held = json.loads(path.read_text()) if path.exists() else {}
    provenance = {"country": "us", "policyengine_bundles": {"us": bundle}}
    path.write_text(json.dumps({**held, **provenance, **more}))
    return hashlib.sha256(reference.read_bytes()).hexdigest()


def _annotated_run(tmp_path, seed: int, *, column: bool) -> tuple[Path, str]:
    """A MOCK run with accepted answers and a judge's note on every miss, in the files
    a release's triage writes. Without ``column`` they don't say what each note is
    about."""
    us = write_run(tmp_path / "run", seed, "us")
    pin = _write_sidecar(us / "reference_outputs.csv")
    rows, cases = judged(us, tmp_path / "audit")
    if not column:
        rows = rows.drop(columns=list(ROW_VALUE_COLUMNS))
        cases = cases.drop(columns=list(CASE_VALUE_COLUMNS))
    write_notes(us, rows, cases)
    return us, pin


@pytest.mark.parametrize("seed", [0, 2, 5])
@pytest.mark.parametrize("column", [True, False])
def test_a_miss_on_another_accepted_answer_is_exported_with_its_note(
    tmp_path, monkeypatch, seed, column
):
    """From the annotation file to the payload. A model scored on another accepted
    answer still misses some outputs of the household. Each miss was judged against
    that answer, so its note goes out and the payload can be published. Without the
    columns no note says what it is about, and publishing stops."""
    from policybench.full_run_export import export_country

    monkeypatch.delenv(REASONING_EFFORT_OVERRIDE_ENV, raising=False)
    us, pin = _annotated_run(tmp_path, seed, column=column)
    rows = load_annotations(us).set_index(["model", "scenario_id", "variable"])
    cases = load_case_annotations(us).set_index(["scenario_id", "variable"])
    payload = export_country(us, reference_digest=pin)
    misses = {
        (model, scenario, variable): cell
        for scenario, outputs in payload["scenarioPredictions"].items()
        for variable, cells in outputs.items()
        for model, cell in cells.items()
        if cell["thresholdScore"] < 100
    }
    assert {"acceptedValue" in cell for cell in misses.values()} == {True, False}
    assert misses.keys() == set(rows.index)
    for key, cell in misses.items():
        fields = ("annotation", "failureSource", "caseAnnotation")
        assert tuple(cell.get(name) for name in fields) == (
            (
                rows.at[key, "annotation"],
                rows.at[key, "failure_source"],
                cases.at[key[1:], "case_annotation"],
            )
            if column
            else (None, None, None)
        )
    errors = validate_country_payload(
        payload, country="us", require_failure_annotations=True
    )
    assert len(errors) == (0 if column else len(misses)), errors[:3]
    assert all("no judged failureSource" in error for error in errors)


CHANGE = {"frozen": 99.0, "previous": 99.0, "regenerated": 100.0, "basis": "MOCK"}
WITHIN_A_CENT = {**CHANGE, "cause": "engine_upgrade_within_1"}
BY_ENGINE = {**CHANGE, "cause": "MOCK", "authorities": ["MOCK law"]}
NOT_THE_ENGINES = {**BY_ENGINE, "engine_value": 90.0}
FROM_WHOLE = {**NOT_THE_ENGINES, "cause": WHOLE_DOLLARS_CAUSE}
# A ruling that holds a reference at the value it has. It corrects nothing.
HELD = {**BY_ENGINE, "previous": 100.0}


@pytest.mark.parametrize(
    "revisions, corrected",
    [
        (None, None),
        ([], None),
        ([{"kind": "engine_upgrade"}], None),
        ([{"changed": []}], None),
        ([{"changed": [("s001", WITHIN_A_CENT)]}], None),
        ([{"changed": [("s002", BY_ENGINE)]}], [("s002", "engine")]),
        ([{"changed": [("s002", HELD)]}], None),
        (
            [{"changed": [("s002", BY_ENGINE)]}, {"changed": [("s002", HELD)]}],
            [("s002", "engine")],
        ),
        (
            [{"changed": [("s002", NOT_THE_ENGINES), ("s001", BY_ENGINE)]}],
            [("s001", "engine"), ("s002", "another reason")],
        ),
        # A correction stands whatever a later revision does to other references.
        (
            [
                {"changed": [("s001", NOT_THE_ENGINES)]},
                {"changed": [("s002", NOT_THE_ENGINES)]},
            ],
            [("s001", "another reason"), ("s002", "another reason")],
        ),
        (
            [
                {"changed": [("s001", NOT_THE_ENGINES), ("s002", BY_ENGINE)]},
                {"changed": []},
                {"kind": "convention"},
            ],
            [("s001", "another reason"), ("s002", "engine")],
        ),
        # An engine upgrade that doesn't list a value it didn't give now gives it.
        (
            [
                {"changed": [("s001", NOT_THE_ENGINES), ("s002", BY_ENGINE)]},
                {"kind": "engine_upgrade", "changed": []},
            ],
            [("s002", "engine")],
        ),
        (
            [
                {"changed": [("s001", NOT_THE_ENGINES), ("s002", NOT_THE_ENGINES)]},
                {"kind": "engine_upgrade", "changed": [("s002", NOT_THE_ENGINES)]},
            ],
            [("s002", "another reason")],
        ),
        # A later change to the same reference ends it, or takes its place.
        (
            [
                {"changed": [("s001", BY_ENGINE), ("s002", NOT_THE_ENGINES)]},
                {"changed": [("s001", WITHIN_A_CENT)]},
            ],
            [("s002", "another reason")],
        ),
        (
            [
                {"changed": [("s001", NOT_THE_ENGINES)]},
                {"changed": [("s001", BY_ENGINE)]},
            ],
            [("s001", "engine")],
        ),
        # Outputs the run doesn't score are left out.
        ([{"changed": [("s003", NOT_THE_ENGINES), ("s009", NOT_THE_ENGINES)]}], None),
        # One worked out from the question's whole dollars corrects nothing. It has a
        # list of its own.
        ([{"changed": [("s002", FROM_WHOLE)]}], [("s002", "whole dollars")]),
        (
            [
                {
                    "changed": [
                        ("s002", FROM_WHOLE),
                        ("s001", NOT_THE_ENGINES),
                        ("s003", FROM_WHOLE),
                    ]
                }
            ],
            [("s001", "another reason"), ("s002", "whole dollars")],
        ),
    ],
)
def test_the_payload_lists_the_references_that_rest_on_a_correction(
    tmp_path, monkeypatch, revisions, corrected
):
    from policybench.full_run_export import export_country

    monkeypatch.delenv(REASONING_EFFORT_OVERRIDE_ENV, raising=False)
    us = tmp_path / "us"
    us.mkdir()
    reference = us / "reference_outputs.csv"
    households = ("s001", "s002", "s003")
    reference.write_text(
        "scenario_id,variable,value\n"
        + "".join(f"{scenario},snap,100\n" for scenario in households)
        + "s003,ssi,100\n"
    )
    (us / "scenarios.csv").write_text(
        "scenario_id,country,state,num_adults,num_children,total_income\n"
        + "".join(f"{scenario},us,CA,1,0,10000\n" for scenario in households)
    )
    (us / "predictions.csv").write_text(
        "model,scenario_id,variable,prediction\n"
        + "".join(f"mock,{scenario},snap,100\n" for scenario in households)
        + "mock,s003,ssi,100\n"
    )
    # A later release dropped one of the third household's outputs.
    dropped = {
        "scenario_id": "s003",
        "variable": "snap",
        "reason_code": "reference_depends_on_unlisted_input",
        "unlisted_input": "MOCK",
        "alternative_reading": "MOCK",
        "frozen_value": 100.0,
        "alternative_value": 90.0,
        "engine_version": "0",
        "decided_on": "2026-12-22",
        "decided_by": "MOCK",
    }
    (us / "reference_exclusions.json").write_text(json.dumps({"exclusions": [dropped]}))
    more = {}
    if revisions is not None:
        more["revisions"] = [
            {
                name: [
                    {"scenario_id": scenario, "variable": "snap", **change}
                    for scenario, change in value
                ]
                if name == "changed"
                else value
                for name, value in revision.items()
            }
            for revision in revisions
        ]
    payload = export_country(us, reference_digest=_write_sidecar(reference, **more))
    assert json.loads((us / "data.json").read_text()) == payload
    # The engine's own answers are corrections, and each other reference comes with its
    # basis. No list calls one the law's.
    lists = {"referenceCorrections": [], "referenceDifferences": []}
    for scenario, source in corrected or []:
        item = {"scenarioId": scenario, "variable": "snap", "source": source}
        if source == "engine":
            lists["referenceCorrections"].append(item)
        else:
            lists["referenceDifferences"].append({**item, "basis": "MOCK"})
    for name, listed in lists.items():
        assert payload.get(name, []) == listed
        assert (name in payload) == bool(listed)


def _analyze(us: Path, pin: str, monkeypatch) -> dict:
    """The payload the analyze command writes for a run folder."""
    from policybench.cli import main

    dashboard = us.parent / "dashboard.json"
    command = ["policybench", "analyze", "--reference-digest", pin]
    for option, path in (
        ("-g", us / "reference_outputs.csv"),
        ("-p", us / "predictions.csv"),
        ("-s", us / "scenarios.csv"),
        ("-o", us.parent / "analysis"),
        ("--app-data-output", dashboard),
    ):
        command += [option, str(path)]
    monkeypatch.setattr(sys, "argv", command)
    main()
    return json.loads(dashboard.read_text())["countries"]["us"]


@pytest.mark.parametrize("readings", [True, False])
def test_the_analyze_command_writes_the_exports_payload(
    tmp_path, monkeypatch, readings
):
    """MOCK: the same accepted answers, corrected references and references worked
    out from whole dollars."""
    from policybench.full_run_export import export_country

    monkeypatch.delenv(REASONING_EFFORT_OVERRIDE_ENV, raising=False)
    us = write_run(tmp_path / "run", 1, "us")
    if not readings:
        (us / "reference_readings.json").unlink()
        name_the_record(us)
    reference = us / "reference_outputs.csv"
    revisions = json.loads((us / f"{reference.name}.meta.json").read_text())
    corrected = {"scenario_id": "s2", "variable": "snap", **NOT_THE_ENGINES}
    whole = {"scenario_id": "s1", "variable": "snap", **FROM_WHOLE}
    own = {"scenario_id": "s2", "variable": "tanf", **BY_ENGINE}
    pin = _write_sidecar(
        reference,
        revisions=[*revisions["revisions"], {"changed": [corrected, whole, own]}],
    )
    exported = export_country(us, reference_digest=pin)
    assert ("referenceReadings" in exported) == readings
    assert exported["referenceCorrections"] == [
        {"scenarioId": "s2", "variable": "tanf", "source": "engine"}
    ]
    assert [
        (item["scenarioId"], item["source"], item["basis"])
        for item in exported["referenceDifferences"]
    ] == [("s1", "whole dollars", "MOCK"), ("s2", "another reason", "MOCK")]
    assert _analyze(us, pin, monkeypatch) == json.loads(json.dumps(exported))


@pytest.mark.parametrize(
    ("spoil", "says"),
    [
        ("lost", "is missing, and the reference sidecar names it"),
        ("unnamed", "the reference sidecar names no record"),
        ("another", "is not the record the reference sidecar names"),
    ],
)
def test_no_payload_is_written_for_a_run_that_lost_its_record(
    tmp_path, monkeypatch, spoil, says
):
    """MOCK: scoring it anyway would hold every answer to the reference alone."""
    from policybench.full_run_export import export_country
    from policybench.reference_readings import ReferenceReadingError

    monkeypatch.delenv(REASONING_EFFORT_OVERRIDE_ENV, raising=False)
    us = write_run(tmp_path / "run", 1, "us")
    record = us / "reference_readings.json"
    pin = _write_sidecar(us / "reference_outputs.csv")
    if spoil == "lost":
        record.unlink()
    elif spoil == "unnamed":
        _write_sidecar(us / "reference_outputs.csv", revisions=[])
    else:
        record.write_text(record.read_text() + "\n")
    with pytest.raises(ReferenceReadingError, match=says):
        export_country(us, reference_digest=pin)
    with pytest.raises(ReferenceReadingError, match=says):
        _analyze(us, pin, monkeypatch)
    assert not (us / "data.json").exists()
    assert not (us.parent / "dashboard.json").exists()


def test_the_committed_corrections_are_the_ones_the_paper_counts():
    """The published run's sidecar and key, read by the exporter, by the paper and by
    hand."""
    from policybench.full_run_export import (
        reference_corrections,
        reference_differences,
    )
    from policybench.paper_results import PaperResults

    root = Path(__file__).resolve().parents[1] / "paper/snapshot/20260501"
    (run,) = (root / "runs").iterdir()
    reference = run / "reference_outputs.csv"
    sidecar = json.loads((run / "reference_outputs.csv.meta.json").read_text())
    scored, _, _ = split_reference_csv(reference)
    values = {
        (scenario, variable): value
        for scenario, variable, value in zip(
            scored["scenario_id"], scored["variable"], scored["value"], strict=True
        )
    }
    last = {}
    for revision in sidecar["revisions"]:
        if revision["kind"] == "engine_upgrade":
            last = {k: c for k, c in last.items() if "engine_value" not in c}
        for change in revision["changed"]:
            last[change["scenario_id"], change["variable"]] = change
    standing = {k: c for k, c in last.items() if "authorities" in c and k in values}
    whole = {k for k, c in standing.items() if c["cause"] == WHOLE_DOLLARS_CAUSE}
    other = {k for k, c in standing.items() if "engine_value" in c} - whole
    listed = reference_corrections(reference, set(values))
    assert [(item["scenarioId"], item["variable"]) for item in listed] == sorted(
        standing.keys() - whole - other
    )
    listed = reference_differences(reference, set(values)).get(
        "referenceDifferences", []
    )
    assert [(item["scenarioId"], item["variable"]) for item in listed] == sorted(
        whole | other
    )
    for item in listed:
        key = item["scenarioId"], item["variable"]
        assert (item["source"] == "whole dollars") == (key in whole)
        assert item["basis"] == standing[key]["basis"]
    assert other == PaperResults().otherwise_set_references.keys()
    assert whole == PaperResults().whole_dollar_references.keys()
    # Each correction's value is the one in the key.
    for key in standing:
        assert values[key] == pytest.approx(last[key]["regenerated"], abs=1e-6)


def _legacy_reference_run(tmp_path):
    """A country run whose reference sidecar predates ``reference_csv_sha256``."""
    run_dir = tmp_path / "run"
    country_dir = run_dir / "us"
    country_dir.mkdir(parents=True)
    reference = country_dir / "reference_outputs.csv"
    reference.write_text("scenario_id,variable,value\ns001,income_tax,100\n")
    (country_dir / "scenarios.csv").write_text("scenario_id,country\ns001,us\n")
    _write_sidecar(reference)
    return run_dir, country_dir, reference


@pytest.mark.parametrize("missing_from", ["both tables", "the scenario file"])
def test_a_household_in_one_file_alone_stops_the_export(
    tmp_path, monkeypatch, missing_from
):
    """With no row in the reference or the answers, a household would be listed on the
    dashboard and count for no score."""
    from policybench.full_run_export import export_country

    monkeypatch.delenv(REASONING_EFFORT_OVERRIDE_ENV, raising=False)
    us = write_run(tmp_path / "run", 1, "us")
    names = ["scenarios.csv"]
    if missing_from == "both tables":
        names = ["reference_outputs.csv", "predictions.csv"]
        (us / "reference_exclusions.json").write_text(json.dumps({"exclusions": []}))
    for name in names:
        rows = pd.read_csv(us / name, dtype=str, keep_default_na=False)
        rows[rows["scenario_id"] != "s2"].to_csv(us / name, index=False)
    pin = _write_sidecar(us / "reference_outputs.csv")
    with pytest.raises(ValueError, match=r"name other households: \['s2'\]"):
        export_country(us, reference_digest=pin)
    assert not (us / "data.json").exists()


def test_a_household_the_output_set_empties_stops_the_export(tmp_path, monkeypatch):
    """MOCK: s2 has outputs from outside the headline set alone. The export leaves
    those out, and would then list s2 with no score."""
    from policybench.full_run_export import build_country

    monkeypatch.delenv(REASONING_EFFORT_OVERRIDE_ENV, raising=False)
    us = write_run(tmp_path / "run", 1, "us")
    (us / "reference_exclusions.json").write_text(json.dumps({"exclusions": []}))
    whole, _ = build_country(us, provenance=False)
    assert set(whole["scenarios"]) == {"s0", "s1", "s2"}
    for name in ("reference_outputs.csv", "predictions.csv"):
        rows = pd.read_csv(us / name, dtype=str, keep_default_na=False)
        last = rows["scenario_id"] == "s2"
        rows.loc[last, "variable"] = "MOCK_" + rows.loc[last, "variable"]
        rows.to_csv(us / name, index=False)
    with pytest.raises(ValueError, match=r"No scored output with a weight.*\['s2'\]"):
        build_country(us, provenance=False)


def test_an_audit_leaves_the_saved_answers_as_they_are(tmp_path):
    """MOCK: the combined file has six models, and one has a file of its own. Only an
    export puts the files together."""
    from policybench import annotation_validation, case_annotations
    from policybench.audit import build_audit_cases

    us = write_run(tmp_path / "run", 1, "us")
    combined = us / "predictions.csv"
    rows = pd.read_csv(combined, dtype=str, keep_default_na=False)
    (us / "by_model").mkdir()
    rows[rows["model"] == "m0"].to_csv(us / "by_model" / "m0.csv", index=False)
    before = combined.read_bytes()
    for reader in (
        annotation_validation.validate_run_audit,
        annotation_validation.wrong_prediction_rows,
        case_annotations.wrong_prediction_rows,
        build_audit_cases,
    ):
        reader(us)
        assert combined.read_bytes() == before


def test_export_country_rejects_a_legacy_sidecar_without_a_digest_pin(tmp_path):
    from policybench.full_run_export import ReferenceProvenanceError, export_country

    _, country_dir, _ = _legacy_reference_run(tmp_path)

    with pytest.raises(ReferenceProvenanceError, match="no reference_csv_sha256"):
        export_country(country_dir)

    assert not (country_dir / "data.json").exists()


def test_export_country_rejects_a_replaced_csv_under_a_digest_pin(tmp_path):
    import hashlib

    from policybench.full_run_export import ReferenceProvenanceError, export_country

    _, country_dir, reference = _legacy_reference_run(tmp_path)
    pin = hashlib.sha256(reference.read_bytes()).hexdigest()
    reference.write_text("scenario_id,variable,value\ns001,income_tax,999\n")

    with pytest.raises(ReferenceProvenanceError, match="does not match"):
        export_country(country_dir, reference_digest=pin)


def test_export_rejects_duplicate_canonical_prediction_keys(tmp_path):
    import hashlib

    from policybench.full_run_export import export_full_run

    run_dir, country_dir, reference = _legacy_reference_run(tmp_path)
    reference.write_text("scenario_id,variable,value\ns001,snap,100\ns002,snap,100\n")
    (country_dir / "scenarios.csv").write_text(
        "scenario_id,country,state,num_adults,num_children,total_income\n"
        "s001,us,CA,1,0,10000\n"
        "s002,us,CA,1,0,10000\n"
    )
    (country_dir / "predictions.csv").write_text(
        "model,scenario_id,variable,prediction\n"
        "model-a,s001,snap,100\n"
        "model-a,s001,snap,100\n"
        "model-a,s002,snap,0\n"
    )
    pin = hashlib.sha256(reference.read_bytes()).hexdigest()

    with pytest.raises(ValueError, match="Duplicate prediction rows"):
        export_full_run(run_dir, reference_digest=pin, skip_app_data=True)


def test_export_preserves_combined_predictions_when_by_model_rows_repeat(
    tmp_path, monkeypatch
):
    import hashlib

    from policybench.full_run_export import export_country

    # Exercise isolation from an inherited empty override.
    monkeypatch.setenv(REASONING_EFFORT_OVERRIDE_ENV, "")
    monkeypatch.delenv(REASONING_EFFORT_OVERRIDE_ENV)
    _, country_dir, reference = _legacy_reference_run(tmp_path)
    reference.write_text("scenario_id,variable,value\ns001,snap,100\n")
    combined = country_dir / "predictions.csv"
    original = b"model,scenario_id,variable,prediction\nmodel-a,s001,snap,100\n"
    combined.write_bytes(original)
    by_model = country_dir / "by_model"
    by_model.mkdir()
    (by_model / "model-a.csv").write_bytes(original)
    (by_model / "duplicate.csv").write_bytes(original)
    pin = hashlib.sha256(reference.read_bytes()).hexdigest()

    with pytest.raises(ValueError, match="Duplicate prediction rows"):
        export_country(country_dir, reference_digest=pin)

    assert combined.read_bytes() == original


def test_sample_refusal_preserves_country_analysis(tmp_path, monkeypatch):
    import hashlib

    from policybench.full_run_export import export_country

    monkeypatch.delenv(REASONING_EFFORT_OVERRIDE_ENV, raising=False)
    _, country_dir, reference = _legacy_reference_run(tmp_path)
    reference.write_text("scenario_id,variable,value\ns001,snap,100\n")
    pin = hashlib.sha256(reference.read_bytes()).hexdigest()
    (country_dir / "scenarios.csv").write_text(
        "scenario_id,state,num_adults,num_children,total_income\ns001,CA,1,0,10000\n"
    )
    (country_dir / "predictions.csv").write_text(
        "model,scenario_id,variable,prediction\nmodel-a,s001,snap,100\n"
    )
    analysis = country_dir / "analysis"
    analysis.mkdir()
    report = analysis / "report.md"
    report.write_bytes(b"previous report")
    dashboard = country_dir / "data.json"
    dashboard.write_bytes(b'{"previous":true}')

    with pytest.raises(ValueError, match="sample-weight"):
        export_country(country_dir, reference_digest=pin)

    assert list(analysis.iterdir()) == [report]
    assert report.read_bytes() == b"previous report"
    assert dashboard.read_bytes() == b'{"previous":true}'


def test_export_country_joins_numeric_scenario_ids(tmp_path, monkeypatch):
    import hashlib

    from policybench.full_run_export import export_country

    monkeypatch.delenv(REASONING_EFFORT_OVERRIDE_ENV, raising=False)
    _, country_dir, reference = _legacy_reference_run(tmp_path)
    reference.write_text("scenario_id,variable,value\n1,snap,100\n")
    (country_dir / "scenarios.csv").write_text(
        "scenario_id,country,state,num_adults,num_children,total_income\n"
        "1,us,CA,1,0,10000\n"
    )
    shard = country_dir / "by_model" / "model-a.csv"
    shard.parent.mkdir()
    shard.write_text("model,scenario_id,variable,prediction\nmodel-a,1,snap,100\n")
    pin = hashlib.sha256(reference.read_bytes()).hexdigest()

    export_country(country_dir, reference_digest=pin)

    assert (country_dir / "predictions.csv").read_bytes() == shard.read_bytes()
    payload = json.loads((country_dir / "data.json").read_text())
    assert payload["scenarios"]["1"]["totalIncome"] == 10000
    row = payload["scenarioPredictions"]["1"]["snap"]["model-a"]
    assert row["groundTruth"] == row["prediction"] == row["thresholdScore"] == 100


def _write_ssi_exclusion(country_dir, scenario_id):
    from policybench.reference_exclusions import FILENAME, UNLISTED_INPUT

    (country_dir / FILENAME).write_text(
        json.dumps(
            {
                "exclusions": [
                    {
                        "scenario_id": scenario_id,
                        "variable": "ssi",
                        "reason_code": UNLISTED_INPUT,
                        "unlisted_input": "disability",
                        "alternative_reading": "test",
                        "frozen_value": 0.0,
                        "alternative_value": 1000.0,
                        "evidence": "test",
                        "engine_version": "test",
                        "decided_on": "2026-10-01",
                        "decided_by": "test",
                    }
                ]
            }
        )
    )


def test_export_country_takes_an_exclusion_id_as_written(tmp_path, monkeypatch):
    """A household called NA is NA, and an exclusion of <NA> is of another one."""
    import hashlib

    from policybench.full_run_export import export_country
    from policybench.reference_exclusions import ReferenceExclusionError

    monkeypatch.delenv(REASONING_EFFORT_OVERRIDE_ENV, raising=False)
    _, country_dir, reference = _legacy_reference_run(tmp_path)
    reference.write_text("scenario_id,variable,value\nNA,ssi,0\n43,snap,500\n")
    (country_dir / "scenarios.csv").write_text(
        "scenario_id,country,state,num_adults,num_children,total_income\n"
        "NA,us,CA,1,0,0\n43,us,CA,1,0,10000\n"
    )
    (country_dir / "predictions.csv").write_text(
        "model,scenario_id,variable,prediction\nmodel-a,NA,ssi,0\nmodel-a,43,snap,500\n"
    )
    _write_ssi_exclusion(country_dir, "<NA>")
    pin = hashlib.sha256(reference.read_bytes()).hexdigest()

    with pytest.raises(ReferenceExclusionError, match="'<NA>', 'ssi'.*not a reference"):
        export_country(country_dir, reference_digest=pin)


def test_export_country_matches_analyze_prompt_with_fully_excluded_output(
    tmp_path, monkeypatch, simple_single_scenario
):
    import hashlib

    from policybench.cli import main
    from policybench.full_run_export import export_country
    from policybench.scenarios import scenario_manifest

    monkeypatch.delenv(REASONING_EFFORT_OVERRIDE_ENV, raising=False)
    _, country_dir, reference = _legacy_reference_run(tmp_path)
    sid = simple_single_scenario.id
    scenarios = country_dir / "scenarios.csv"
    scenario_manifest([simple_single_scenario]).to_csv(scenarios, index=False)
    reference.write_text(f"scenario_id,variable,value\n{sid},ssi,0\n{sid},snap,500\n")
    _write_ssi_exclusion(country_dir, sid)
    predictions = country_dir / "predictions.csv"
    predictions.write_text(
        f"model,scenario_id,variable,prediction\na,{sid},ssi,1000\na,{sid},snap,500\n"
    )
    pin = hashlib.sha256(reference.read_bytes()).hexdigest()
    dashboard = tmp_path / "dashboard.json"
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "policybench",
            "analyze",
            "-g",
            str(reference),
            "-p",
            str(predictions),
            "-s",
            str(scenarios),
            "-o",
            str(tmp_path / "analysis"),
            "--reference-digest",
            pin,
            "--app-data-output",
            str(dashboard),
        ],
    )
    main()
    analyzed = json.loads(dashboard.read_text())["countries"]["us"]
    exported = export_country(country_dir, reference_digest=pin)

    assert exported["scenarioPredictions"][sid]["ssi"]["a"]["scored"] is False
    assert exported["scenarioPredictions"][sid]["snap"]["a"]["scored"] is True
    assert exported["scenarios"][sid]["prompt"] == analyzed["scenarios"][sid]["prompt"]


def test_export_full_run_cli_requires_a_digest_for_legacy_sidecars(
    tmp_path, monkeypatch
):
    from policybench.cli import main

    run_dir, country_dir, _ = _legacy_reference_run(tmp_path)
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "policybench",
            "export-full-run",
            "--run-dir",
            str(run_dir),
            "--app-data-output",
            str(tmp_path / "data.json"),
        ],
    )

    with pytest.raises(SystemExit, match="no reference_csv_sha256"):
        main()

    assert not (country_dir / "data.json").exists()


def test_resolve_reference_digest_uses_the_committed_manifest_pin():
    from policybench.full_run_export import (
        SNAPSHOT_MANIFEST,
        committed_reference_digest,
        resolve_reference_digest,
    )

    pinned = json.loads(SNAPSHOT_MANIFEST.read_text())["reference_output_refresh"][
        "reference_csv_sha256"
    ]
    assert committed_reference_digest("us") == pinned
    assert resolve_reference_digest("manifest") == pinned
    assert resolve_reference_digest(None) is None
    assert resolve_reference_digest("ab" * 32) == "ab" * 32


def _legacy_country(run_dir, country, value):
    country_dir = run_dir / country
    country_dir.mkdir(parents=True, exist_ok=True)
    reference = country_dir / "reference_outputs.csv"
    reference.write_text(f"scenario_id,variable,value\ns001,income_tax,{value}\n")
    (country_dir / "scenarios.csv").write_text(f"scenario_id,country\ns001,{country}\n")
    (country_dir / "reference_outputs.csv.meta.json").write_text(
        json.dumps(
            {
                "country": country,
                "policyengine_bundles": {
                    country: {
                        "model_package": f"policyengine-{country}",
                        "model_version": "1.0.0",
                        "data_package": "data",
                        "data_version": "0.1.0",
                        "default_dataset": "dataset",
                        "default_dataset_uri": "hf://example/dataset@revision",
                    }
                },
            }
        )
    )
    return reference


def test_reference_digest_for_country_resolves_per_country():
    import hashlib

    from policybench.full_run_export import (
        ReferenceProvenanceError,
        parse_reference_digest_args,
        reference_digest_for_country,
    )

    us = hashlib.sha256(b"us").hexdigest()
    uk = hashlib.sha256(b"uk").hexdigest()
    digests = parse_reference_digest_args([f"us={us}", f"uk={uk}"])
    assert reference_digest_for_country(digests, "us", 2) == us
    assert reference_digest_for_country(digests, "uk", 2) == uk
    assert reference_digest_for_country(digests, "ng", 3) is None
    assert reference_digest_for_country(us, "us", 1) == us
    with pytest.raises(ReferenceProvenanceError, match="single reference digest"):
        reference_digest_for_country(us, "us", 2)
    with pytest.raises(ReferenceProvenanceError, match="pairs"):
        parse_reference_digest_args([us, uk])
    with pytest.raises(ReferenceProvenanceError, match="Duplicate"):
        parse_reference_digest_args([f"us={us}", f"us={uk}"])
    assert parse_reference_digest_args(None) is None
    assert parse_reference_digest_args(["manifest"]) == "manifest"


def test_export_full_run_pins_each_legacy_country_separately(tmp_path, monkeypatch):
    import hashlib

    from policybench import full_run_export

    run_dir = tmp_path / "run"
    us_reference = _legacy_country(run_dir, "us", 100)
    uk_reference = _legacy_country(run_dir, "uk", 200)
    pins = {
        "us": hashlib.sha256(us_reference.read_bytes()).hexdigest(),
        "uk": hashlib.sha256(uk_reference.read_bytes()).hexdigest(),
    }
    seen: dict[str, str | None] = {}

    def fake_export_country(country_dir, *, reference_digest=None, program_set=None):
        seen[country_dir.name] = reference_digest
        return {"country": country_dir.name, "modelStats": []}

    monkeypatch.setattr(full_run_export, "export_country", fake_export_country)
    monkeypatch.setattr(
        full_run_export, "dump_dashboard_payload", lambda payload, source: "{}"
    )

    full_run_export.export_full_run(
        run_dir, countries=["us", "uk"], skip_app_data=True, reference_digest=pins
    )
    assert seen == pins

    with pytest.raises(
        full_run_export.ReferenceProvenanceError, match="single reference digest"
    ):
        full_run_export.export_full_run(
            run_dir,
            countries=["us", "uk"],
            skip_app_data=True,
            reference_digest=pins["us"],
        )


def test_export_full_run_mixes_legacy_and_digest_sidecars(tmp_path):
    import hashlib

    from policybench.full_run_export import (
        reference_digest_for_country,
        reference_policyengine_bundles,
    )

    run_dir = tmp_path / "run"
    us_reference = _legacy_country(run_dir, "us", 100)
    uk_reference = _legacy_country(run_dir, "uk", 200)
    uk_sidecar = run_dir / "uk" / "reference_outputs.csv.meta.json"
    uk_meta = json.loads(uk_sidecar.read_text())
    uk_meta["reference_csv_sha256"] = hashlib.sha256(
        uk_reference.read_bytes()
    ).hexdigest()
    uk_meta["row_count"] = 1
    uk_sidecar.write_text(json.dumps(uk_meta))
    pins = {"us": hashlib.sha256(us_reference.read_bytes()).hexdigest()}

    for country, reference in (("us", us_reference), ("uk", uk_reference)):
        bundles = reference_policyengine_bundles(
            reference,
            country,
            require_digest=True,
            manifest_reference_sha256=reference_digest_for_country(pins, country, 2),
        )
        assert country in bundles


def test_the_uk_audit_output_set_keeps_its_outputs():
    from policybench.full_run_export import _filter_to_canonical_outputs

    frame = pd.DataFrame(
        {
            "scenario_id": ["scenario_000"] * 3,
            "variable": ["income_tax", "carers_allowance", "not_an_output"],
            "value": [1.0, 2.0, 3.0],
        }
    )
    headline = _filter_to_canonical_outputs(frame, "uk")
    assert headline["variable"].tolist() == ["income_tax"]
    audit = _filter_to_canonical_outputs(frame, "uk", "uk_audit")
    assert audit["variable"].tolist() == ["income_tax", "carers_allowance"]
