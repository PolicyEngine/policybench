"""The analyze CLI keeps excluded outputs inspectable in its dashboard export."""

import hashlib
import json
from pathlib import Path

import pandas as pd
import pytest

from policybench.cli import main
from policybench.prompts import make_no_tools_batch_prompt
from policybench.scenarios import Person, Scenario, scenario_manifest

BUNDLE = {
    "model_package": "policyengine-us",
    "model_version": "1.755.4",
    "data_package": "populace-data",
    "data_version": "0.1.0",
    "default_dataset": "populace_us_2024",
    "default_dataset_uri": "hf://policyengine/populace-us/populace_us_2024.h5@build",
    "bundle_id": "us-4.16.1",
}

EXCLUSION = {
    "scenario_id": "scenario_001",
    "variable": "ssi",
    "reason_code": "reference_depends_on_unlisted_input",
    "unlisted_input": "meets_ssi_disability_criteria",
    "alternative_reading": "The 'is disabled' fact is read as the SSI criterion.",
    "frozen_value": 0.0,
    "alternative_value": 11928.0,
    "engine_version": "policyengine-us 1.755.4",
    "decided_on": "2026-09-05",
    "decided_by": "developer",
}


def _write_reference(root: Path, rows: list[tuple[str, str, float]]) -> None:
    reference = pd.DataFrame(rows, columns=["scenario_id", "variable", "value"])
    ground_truth = root / "reference_outputs.csv"
    reference.to_csv(ground_truth, index=False)
    (root / "reference_outputs.csv.meta.json").write_text(
        json.dumps(
            {
                "country": "us",
                "reference_csv_sha256": hashlib.sha256(
                    ground_truth.read_bytes()
                ).hexdigest(),
                "row_count": len(reference),
                "policyengine_bundles": {"us": BUNDLE},
            }
        )
    )
    (root / "reference_exclusions.json").write_text(
        json.dumps({"exclusions": [EXCLUSION]})
    )


def _write_inputs(root: Path) -> None:
    _write_reference(
        root,
        [
            ("scenario_001", "ssi", 0.0),
            ("scenario_001", "snap", 1200.0),
            ("scenario_002", "ssi", 500.0),
        ],
    )
    pd.DataFrame(
        [
            # Model a matches the frozen SSI reference; model b takes the
            # alternative reading. Both are right on everything scored.
            ("a", "scenario_001", "ssi", 0.0),
            ("a", "scenario_001", "snap", 1200.0),
            ("a", "scenario_002", "ssi", 500.0),
            ("b", "scenario_001", "ssi", 11928.0),
            ("b", "scenario_001", "snap", 1200.0),
            ("b", "scenario_002", "ssi", 500.0),
        ],
        columns=["model", "scenario_id", "variable", "prediction"],
    ).to_csv(root / "predictions.csv", index=False)
    pd.DataFrame(
        {
            "scenario_id": ["scenario_001", "scenario_002"],
            "country": ["us", "us"],
            "state": ["WI", "CA"],
            "filing_status": ["SINGLE", "SINGLE"],
            "num_adults": [1, 1],
            "num_children": [0, 0],
            "total_income": [10000.0, 20000.0],
        }
    ).to_csv(root / "scenarios.csv", index=False)


def _set_analyze_args(root: Path, monkeypatch) -> Path:
    dashboard = root / "data.json"
    monkeypatch.setattr(
        "sys.argv",
        [
            "policybench",
            "analyze",
            "-g",
            str(root / "reference_outputs.csv"),
            "-p",
            str(root / "predictions.csv"),
            "-s",
            str(root / "scenarios.csv"),
            "-o",
            str(root / "analysis"),
            "--app-data-output",
            str(dashboard),
        ],
    )
    return dashboard


def test_analyze_export_keeps_excluded_rows_and_the_exclusion_record(
    tmp_path, monkeypatch, capsys
):
    _write_inputs(tmp_path)
    dashboard = _set_analyze_args(tmp_path, monkeypatch)

    main()

    assert "reference exclusions: 1 outputs removed from scoring" in (
        capsys.readouterr().out
    )
    payload = json.loads(dashboard.read_text(encoding="utf-8"))["countries"]["us"]
    assert [entry["variable"] for entry in payload["referenceExclusions"]] == ["ssi"]
    assert payload["referenceExclusions"][0]["scenarioId"] == "scenario_001"
    rows = payload["scenarioPredictions"]["scenario_001"]["ssi"]
    assert rows["a"]["scored"] is False and rows["b"]["scored"] is False
    assert rows["b"]["prediction"] == 11928.0
    assert rows["b"]["excludedInput"] == "meets_ssi_disability_criteria"
    assert payload["scenarioPredictions"]["scenario_001"]["snap"]["a"]["scored"] is True
    stats = {row["model"]: row for row in payload["modelStats"]}
    assert stats["a"]["n"] == stats["b"]["n"] == 2
    assert stats["a"]["exact"] == stats["b"]["exact"] == 100.0
    # Every model-output row survives the export, excluded ones included.
    row_count = sum(
        len(models)
        for variables in payload["scenarioPredictions"].values()
        for models in variables.values()
    )
    assert row_count == 6


def test_analyze_rejects_duplicate_prediction_rows(tmp_path, monkeypatch):
    _write_inputs(tmp_path)
    predictions_path = tmp_path / "predictions.csv"
    predictions = pd.read_csv(predictions_path)
    duplicate = predictions.iloc[[1]].assign(prediction=0.0)
    pd.concat([predictions, duplicate], ignore_index=True).to_csv(
        predictions_path, index=False
    )
    dashboard = _set_analyze_args(tmp_path, monkeypatch)

    with pytest.raises(ValueError, match="Duplicate prediction rows"):
        main()

    assert not (tmp_path / "analysis").exists()
    assert not dashboard.exists()


def test_analyze_prompts_keep_fully_excluded_outputs_in_reference_order(
    tmp_path, monkeypatch
):
    reference_rows = [
        ("scenario_001", "ssi", 0.0),
        ("scenario_002", "child1_head_start_eligible", 1.0),
    ]
    _write_reference(tmp_path, reference_rows)
    pd.DataFrame(
        [("a", *row) for row in reference_rows],
        columns=["model", "scenario_id", "variable", "prediction"],
    ).to_csv(tmp_path / "predictions.csv", index=False)
    childless = Scenario("scenario_001", "WI", "single", [Person("adult1", 35, 10_000)])
    with_child = Scenario(
        "scenario_002",
        "CA",
        "head_of_household",
        [Person("adult1", 35, 20_000)],
        children=[Person("child1", 4, 0)],
    )
    scenario_manifest([childless, with_child]).to_csv(
        tmp_path / "scenarios.csv", index=False
    )
    dashboard = _set_analyze_args(tmp_path, monkeypatch)

    main()

    payload = json.loads(dashboard.read_text(encoding="utf-8"))["countries"]["us"]
    assert payload["scenarioPredictions"][childless.id]["ssi"]["a"]["scored"] is False
    for scenario, variables in [
        (childless, ["ssi"]),
        (with_child, ["ssi", "child1_head_start_eligible"]),
    ]:
        assert payload["scenarios"][scenario.id].get("prompt") == {
            contract: make_no_tools_batch_prompt(
                scenario, variables, answer_contract=contract
            )
            for contract in ("tool", "json")
        }
