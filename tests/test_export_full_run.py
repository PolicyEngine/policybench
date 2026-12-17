import json
import sys
from pathlib import Path

import pandas as pd
import pytest

from policybench import annotation_validation
from policybench.analysis import REASONING_EFFORT_OVERRIDE_ENV
from policybench.case_annotations import wrong_prediction_rows
from policybench.full_run_export import (
    ReferenceProvenanceError,
    load_annotations,
    load_case_annotations,
    load_predictions,
    merge_annotations,
    merge_case_annotations,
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

    predictions = load_predictions(country_dir)

    assert sorted(predictions["model"]) == ["model_a", "model_b"]
    written = pd.read_csv(country_dir / "predictions.csv")
    assert sorted(written["model"]) == ["model_a", "model_b"]


def test_load_predictions_rejects_dangling_shard_before_rewrite(tmp_path):
    combined = tmp_path / "predictions.csv"
    _write_predictions(combined, "original")
    original = combined.read_bytes()
    shards = tmp_path / "by_model"
    _write_predictions(shards / "ok.csv", "ok")
    (shards / "broken.csv").symlink_to(shards / "missing")

    with pytest.raises(ValueError, match="broken.csv"):
        load_predictions(tmp_path)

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
        load_predictions(tmp_path)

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


def _legacy_reference_run(tmp_path):
    """A country run whose reference sidecar predates ``reference_csv_sha256``."""
    run_dir = tmp_path / "run"
    country_dir = run_dir / "us"
    country_dir.mkdir(parents=True)
    reference = country_dir / "reference_outputs.csv"
    reference.write_text("scenario_id,variable,value\ns001,income_tax,100\n")
    (country_dir / "scenarios.csv").write_text("scenario_id,country\ns001,us\n")
    (country_dir / "reference_outputs.csv.meta.json").write_text(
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
    return run_dir, country_dir, reference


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


def test_export_country_rejects_coerced_exclusion_id(tmp_path, monkeypatch):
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

    with pytest.raises(ReferenceExclusionError, match="was parsed as"):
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
