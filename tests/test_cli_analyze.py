"""The analyze CLI keeps excluded outputs inspectable in its dashboard export."""

import hashlib
import json
import sys
from pathlib import Path
from types import ModuleType
from unittest.mock import Mock

import pandas as pd
import pytest

from policybench.analysis import REASONING_EFFORT_OVERRIDE_ENV
from policybench.cli import main
from policybench.prompts import make_no_tools_batch_prompt
from policybench.reference_exclusions import ReferenceExclusionError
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


def _set_analyze_args(
    root: Path, monkeypatch, *extra_args: str, ground_truth: str | None = None
) -> Path:
    dashboard = root / "data.json"
    monkeypatch.setattr(
        "sys.argv",
        [
            "policybench",
            "analyze",
            "-g",
            ground_truth or str(root / "reference_outputs.csv"),
            "-p",
            str(root / "predictions.csv"),
            "-s",
            str(root / "scenarios.csv"),
            "-o",
            str(root / "analysis"),
            "--app-data-output",
            str(dashboard),
            *extra_args,
        ],
    )
    return dashboard


@pytest.mark.parametrize("country", [None, ["us", "uk"], ["us", None]])
def test_analyze_validates_country_before_export(tmp_path, monkeypatch, country):
    _write_inputs(tmp_path)
    manifest = tmp_path / "scenarios.csv"
    scenarios = pd.read_csv(manifest).drop(columns="country")
    if country is not None:
        scenarios["country"] = country
    scenarios.to_csv(manifest, index=False)
    dashboard = _set_analyze_args(tmp_path, monkeypatch)
    with pytest.raises(ValueError, match="one country"):
        main()
    assert not (tmp_path / "analysis").exists()
    assert not dashboard.exists()


def test_sample_weights_require_explicit_local_analysis(tmp_path, monkeypatch):
    _write_inputs(tmp_path)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(
        "policybench.population_weights.load_population_weight_payload",
        lambda: {"countries": {}},
    )
    dashboard = _set_analyze_args(tmp_path, monkeypatch)
    with pytest.raises(ValueError, match="household.*snap"):
        main()
    assert not (tmp_path / "analysis").exists()
    assert not dashboard.exists()

    _set_analyze_args(tmp_path, monkeypatch, "--sample-weights")
    with pytest.raises(SystemExit) as conflict:
        main()
    assert conflict.value.code == 2
    assert not (tmp_path / "analysis").exists()

    args = sys.argv[: sys.argv.index("--app-data-output")]
    monkeypatch.setattr("sys.argv", [*args, "--sample-weights"])
    main()
    summary = pd.read_csv(tmp_path / "analysis" / "summary_by_model.csv")
    assert set(summary["weight_method"]) == {"sample"}
    assert not dashboard.exists()
    assert not (tmp_path / "app" / "src" / "data.json").exists()


@pytest.mark.parametrize("file_url", [False, True])
def test_analyze_export_keeps_excluded_rows_and_the_exclusion_record(
    tmp_path, monkeypatch, capsys, file_url
):
    _write_inputs(tmp_path)
    url = (tmp_path / "reference_outputs.csv").as_uri() if file_url else None
    dashboard = _set_analyze_args(tmp_path, monkeypatch, ground_truth=url)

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


def test_analyze_refuses_a_household_the_reference_lacks(tmp_path, monkeypatch):
    """MOCK readings. It would be on the dashboard with no score."""
    _write_inputs(tmp_path)
    path = tmp_path / "scenarios.csv"
    scenarios = pd.read_csv(path)
    lost = scenarios.tail(1).assign(scenario_id="scenario_lost")
    pd.concat([scenarios, lost]).to_csv(path, index=False)
    dashboard = _set_analyze_args(tmp_path, monkeypatch)
    monkeypatch.setattr(
        "policybench.reference_readings.run_readings", lambda *args: {"MOCK": None}
    )
    scorer = _fail_on_scoring(monkeypatch)
    with pytest.raises(SystemExit, match=r"other households: \['scenario_lost'\]"):
        main()
    scorer.assert_not_called()
    assert not dashboard.exists()


def _fail_on_scoring(monkeypatch):
    scorer = Mock(side_effect=AssertionError("Scoring ran before duplicate validation"))
    monkeypatch.setattr("policybench.analysis.analyze_no_tools", scorer)
    return scorer


def test_analyze_rejects_duplicate_prediction_rows(tmp_path, monkeypatch):
    repeat_module = ModuleType("policybench.eval_no_tools")
    repeat_module.load_repeated_predictions = Mock()
    monkeypatch.setitem(sys.modules, repeat_module.__name__, repeat_module)
    scorer = _fail_on_scoring(monkeypatch)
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

    scorer.assert_not_called()
    assert not (tmp_path / "analysis").exists()
    assert not dashboard.exists()


def test_analyze_keeps_distinct_textual_scenario_ids(tmp_path, monkeypatch):
    monkeypatch.delenv(REASONING_EFFORT_OVERRIDE_ENV, raising=False)
    reference_rows = [("001", "snap", 100.0), ("1", "snap", 200.0)]
    _write_reference(tmp_path, reference_rows)
    (tmp_path / "reference_exclusions.json").unlink()
    pd.DataFrame(
        [("a", *row) for row in reference_rows],
        columns=["model", "scenario_id", "variable", "prediction"],
    ).to_csv(tmp_path / "predictions.csv", index=False)
    (tmp_path / "scenarios.csv").write_text(
        "scenario_id,country,state,num_adults,num_children,total_income\n"
        "001,us,CA,1,0,10000\n"
        "1,us,CA,1,0,10000\n"
    )
    dashboard = _set_analyze_args(tmp_path, monkeypatch)

    main()

    payload = json.loads(dashboard.read_text(encoding="utf-8"))["countries"]["us"]
    for scenario_id, variable, value in reference_rows:
        row = payload["scenarioPredictions"][scenario_id][variable]["a"]
        assert row["groundTruth"] == row["prediction"] == value


@pytest.mark.parametrize(
    ("first_run_id", "second_run_id"),
    [
        pytest.param("1", None, id="same-file"),
        pytest.param("1", "1", id="same-run"),
        pytest.param("NA", "NA", id="same-literal-na"),
        pytest.param("1", "2", id="distinct-runs"),
        pytest.param("1", "NA", id="distinct-literal-na"),
    ],
)
def test_analyze_validates_prediction_keys_per_repeat_run(
    tmp_path, monkeypatch, first_run_id, second_run_id
):
    monkeypatch.setenv("LITELLM_LOCAL_MODEL_COST_MAP", "True")
    monkeypatch.delenv("LITELLM_DEV_ENV_HOT_RELOAD", raising=False)
    monkeypatch.delenv(REASONING_EFFORT_OVERRIDE_ENV, raising=False)
    _write_reference(
        tmp_path,
        [
            ("scenario_001", "ssi", 0.0),
            ("scenario_001", "snap", 100.0),
            ("scenario_002", "snap", 100.0),
        ],
    )
    (tmp_path / "scenarios.csv").write_text(
        "scenario_id,country,state,num_adults,num_children,total_income\n"
        "scenario_001,us,CA,1,0,10000\n"
        "scenario_002,us,CA,1,0,10000\n"
    )
    hit = "a,scenario_001,snap,100\n"
    predictions = (
        "model,scenario_id,variable,prediction\n" + hit + "a,scenario_002,snap,0\n"
    )
    (tmp_path / "predictions.csv").write_text(predictions)
    runs_dir = tmp_path / "runs"
    runs_dir.mkdir()
    first_run = predictions + (hit if second_run_id is None else "")
    (runs_dir / f"{first_run_id}.csv").write_text(first_run)
    if second_run_id is not None:
        (runs_dir / "second.csv").write_text(
            "run_id,model,scenario_id,variable,prediction\n"
            f"{second_run_id},a,scenario_001,snap,100\n"
            f"{second_run_id},a,scenario_002,snap,100\n"
        )
    dashboard = _set_analyze_args(tmp_path, monkeypatch, "--runs-dir", str(runs_dir))
    output_dir = tmp_path / "analysis"

    if second_run_id in (None, first_run_id):
        scorer = _fail_on_scoring(monkeypatch)
        with pytest.raises(
            ValueError,
            match="Duplicate prediction rows for run_id, model, scenario_id, variable",
        ):
            main()
        scorer.assert_not_called()
        assert not output_dir.exists()
        assert not dashboard.exists()
        return

    main()

    runs = pd.read_csv(
        output_dir / "run_model_summary.csv",
        dtype={"run_id": str},
        keep_default_na=False,
    )
    assert set(runs["run_id"]) == {first_run_id, second_run_id}
    stability = pd.read_csv(output_dir / "run_stability_by_model.csv").iloc[0]
    assert stability["run_count"] == 2
    assert stability["within10pct_run_mean"] == pytest.approx(0.75)
    payload = json.loads(dashboard.read_text(encoding="utf-8"))["countries"]["us"]
    assert payload["modelStats"][0]["runCount"] == 2
    assert payload["modelStats"][0]["within10pctRunMean"] == pytest.approx(75.0)


def test_analyze_prompts_keep_fully_excluded_outputs_in_reference_order(
    tmp_path, monkeypatch
):
    # An inherited empty override also triggers the dashboard guard.
    monkeypatch.setenv(REASONING_EFFORT_OVERRIDE_ENV, "")
    monkeypatch.delenv(REASONING_EFFORT_OVERRIDE_ENV)
    reference_rows = [
        ("scenario_001", "ssi", 0.0),
        ("scenario_001", "snap", 0.0),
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
        (childless, ["ssi", "snap"]),
        (with_child, ["ssi", "snap", "child1_head_start_eligible"]),
    ]:
        assert payload["scenarios"][scenario.id].get("prompt") == {
            contract: make_no_tools_batch_prompt(
                scenario, variables, answer_contract=contract
            )
            for contract in ("tool", "json")
        }


def test_analyze_takes_an_exclusion_id_as_written(tmp_path, monkeypatch):
    reference_path = tmp_path / "reference_outputs.csv"
    reference_path.write_text("scenario_id,variable,value\nNA,ssi,0\n43,snap,500\n")
    (tmp_path / "reference_exclusions.json").write_text(
        json.dumps({"exclusions": [{**EXCLUSION, "scenario_id": "<NA>"}]})
    )
    monkeypatch.setattr(
        "sys.argv",
        [
            "policybench",
            "analyze",
            "-g",
            str(reference_path),
            "-p",
            str(tmp_path / "predictions.csv"),
        ],
    )

    with pytest.raises(ReferenceExclusionError, match="'<NA>', 'ssi'.*not a reference"):
        main()


@pytest.mark.parametrize("name", ["NA", "NULL", "nan", ""])
def test_analyze_scores_a_household_by_the_name_it_has(tmp_path, monkeypatch, name):
    """MOCK: NA is a household's name, not a missing one. An empty one is refused."""
    monkeypatch.delenv(REASONING_EFFORT_OVERRIDE_ENV, raising=False)
    _write_reference(tmp_path, [(name, "snap", 100.0), ("h", "snap", 200.0)])
    (tmp_path / "reference_exclusions.json").unlink()
    (tmp_path / "predictions.csv").write_text(
        f"model,scenario_id,variable,prediction\na,{name},snap,100\na,h,snap,5\n"
    )
    (tmp_path / "scenarios.csv").write_text(
        "scenario_id,country,state,num_adults,num_children,total_income\n"
        f"{name},us,CA,1,0,10000\nh,us,CA,1,0,10000\n"
    )
    dashboard = _set_analyze_args(tmp_path, monkeypatch)
    if not name:
        with pytest.raises(ValueError, match="A row has a blank scenario_id"):
            main()
        assert not dashboard.exists()
        return
    main()
    payload = json.loads(dashboard.read_text(encoding="utf-8"))["countries"]["us"]
    assert set(payload["scenarios"]) == {name, "h"}
    assert payload["scenarioPredictions"][name]["snap"]["a"]["prediction"] == 100
    assert payload["modelStats"][0]["exact"] == 50


def test_analyze_refuses_a_manifest_household_without_a_scored_output(
    tmp_path, monkeypatch
):
    monkeypatch.delenv(REASONING_EFFORT_OVERRIDE_ENV, raising=False)
    _write_reference(tmp_path, [("h", "snap", 200.0)])
    (tmp_path / "reference_exclusions.json").unlink()
    (tmp_path / "predictions.csv").write_text(
        "model,scenario_id,variable,prediction\na,h,snap,200\n"
    )
    (tmp_path / "scenarios.csv").write_text(
        "scenario_id,country,state,num_adults,num_children,total_income\n"
        "h,us,CA,1,0,10000\nlost,us,CA,1,0,10000\n"
    )
    dashboard = _set_analyze_args(tmp_path, monkeypatch)
    with pytest.raises(SystemExit, match=r"name other households: \['lost'\]"):
        main()
    assert not dashboard.exists() and not (tmp_path / "analysis").exists()


@pytest.mark.parametrize(
    ("directory", "with_exclusions"),
    [("plain", False), ("with space", True), ("literal%20escape", True)],
)
def test_analyze_accepts_local_file_url_ground_truth(
    tmp_path, monkeypatch, directory, with_exclusions
):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr("socket.gethostbyname", lambda host: "127.0.0.1")
    root = tmp_path / directory
    root.mkdir()
    _write_reference(
        root, [("scenario_001", "ssi", 0.0), ("scenario_001", "snap", 500)]
    )
    if not with_exclusions:
        (root / "reference_exclusions.json").unlink()
    url = (
        (root / "reference_outputs.csv")
        .as_uri()
        .replace("file://", "file://localhost", 1)
    )
    predictions_path = tmp_path / "predictions.csv"
    predictions_path.write_text(
        "model,scenario_id,variable,prediction\n"
        "model-a,scenario_001,ssi,11928\n"
        "model-a,scenario_001,snap,500\n"
    )
    output_dir = tmp_path / "analysis"
    monkeypatch.setattr(
        "sys.argv",
        [
            "policybench",
            "analyze",
            "-g",
            url,
            "-p",
            str(predictions_path),
            "-o",
            str(output_dir),
        ],
    )

    main()
    summary = pd.read_csv(output_dir / "summary_by_model.csv")
    assert summary.loc[0, "model"] == "model-a"
    assert summary.loc[0, "mean_exact"] == (1.0 if with_exclusions else 0.5)


def test_analyze_rejects_nonlocal_file_url_before_reading(monkeypatch):
    monkeypatch.setattr(
        sys, "argv", ["policybench", "analyze", "-g", "file://remote.example/ref.csv"]
    )
    monkeypatch.setattr(pd, "read_csv", Mock(side_effect=AssertionError("Read CSV")))
    with pytest.raises(ValueError, match=r"remote\.example"):
        main()
