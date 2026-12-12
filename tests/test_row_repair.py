import json
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import pandas as pd
import pytest

from policybench import eval_no_tools, row_repair
from policybench.model_cards import MODEL_CARDS, ModelCard
from policybench.row_repair import (
    merge_row_repair_predictions,
    prepare_row_repair_round,
    row_repair_targets,
    run_row_repair_round,
)
from policybench.supervisor import Supervisor


def _source_predictions() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "model": ["model_a", "model_a", "model_b"],
            "scenario_id": ["s1", "s1", "s1"],
            "variable": ["tax", "benefit", "tax"],
            "prediction": [1.0, None, 3.0],
            "explanation": ["Tax. value = 1", None, "Tax. value = 3"],
            "raw_response": [None, None, None],
            "error": [None, "Missing prediction after repair: benefit", None],
        }
    )


def _clean_predictions() -> pd.DataFrame:
    frame = _source_predictions()
    frame["prediction"] = frame["prediction"].fillna(2.0)
    frame["explanation"] = frame["explanation"].fillna("Benefit. value = 2")
    frame["error"] = None
    return frame


def _scenario_manifest() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "scenario_id": ["s1"],
            "country": ["us"],
            "scenario_json": ["{}"],
        }
    )


def test_row_repair_targets_selects_individual_broken_rows() -> None:
    targets = row_repair_targets(_source_predictions())

    assert targets.to_dict("records") == [
        {
            "model": "model_a",
            "scenario_id": "s1",
            "variable": "benefit",
        }
    ]


def test_prepare_row_repair_round_reparses_and_writes_targets(tmp_path: Path) -> None:
    predictions_path = tmp_path / "predictions.csv"
    scenarios_path = tmp_path / "scenarios.csv"
    _source_predictions().to_csv(predictions_path, index=False)
    _scenario_manifest().to_csv(scenarios_path, index=False)

    preparation = prepare_row_repair_round(
        source_predictions=predictions_path,
        scenario_manifest=scenarios_path,
        output_dir=tmp_path / "repair",
        country="us",
    )

    assert preparation.target_rows.to_dict("records") == [
        {
            "model": "model_a",
            "scenario_id": "s1",
            "variable": "benefit",
        }
    ]
    assert preparation.target_rows_path.exists()
    assert preparation.reparsed_source_predictions.exists()


def test_prepare_row_repair_round_preserves_source_without_merge_name_collision(
    tmp_path: Path,
) -> None:
    predictions_path = tmp_path / "merged_predictions.csv.gz"
    scenarios_path = tmp_path / "scenarios.csv"
    _source_predictions().to_csv(predictions_path, index=False)
    _scenario_manifest().to_csv(scenarios_path, index=False)

    preparation = prepare_row_repair_round(
        source_predictions=predictions_path,
        scenario_manifest=scenarios_path,
        output_dir=tmp_path / "repair",
        country="us",
    )
    outputs = merge_row_repair_predictions(
        source_predictions=preparation.reparsed_source_predictions,
        repair_predictions=tmp_path / "does_not_exist.csv",
        output_dir=preparation.output_dir,
    )

    assert preparation.source_predictions_copy.name == "source_predictions.csv.gz"
    assert preparation.source_predictions_copy.exists()
    assert outputs["merged_predictions"].name == "merged_predictions.csv.gz"
    assert preparation.source_predictions_copy != outputs["merged_predictions"]


def test_merge_row_repair_predictions_replaces_only_valid_rows(
    tmp_path: Path,
) -> None:
    source_path = tmp_path / "source.csv"
    repair_path = tmp_path / "repair.csv"
    _source_predictions().to_csv(source_path, index=False)
    pd.DataFrame(
        {
            "country": ["us", "us"],
            "attempt": [1, 1],
            "model": ["model_a", "model_b"],
            "scenario_id": ["s1", "s1"],
            "variable": ["benefit", "tax"],
            "prediction": [22.0, None],
            "explanation": ["Repair benefit. value = 22", ""],
            "raw_response": ["raw", "raw"],
            "error": [None, "Missing prediction after repair: tax"],
        }
    ).to_csv(repair_path, index=False)

    outputs = merge_row_repair_predictions(
        source_predictions=source_path,
        repair_predictions=repair_path,
        output_dir=tmp_path / "merged",
    )

    merged = pd.read_csv(outputs["merged_predictions"])
    repaired = merged[
        (merged["model"] == "model_a") & (merged["variable"] == "benefit")
    ].iloc[0]
    untouched = merged[
        (merged["model"] == "model_b") & (merged["variable"] == "tax")
    ].iloc[0]
    assert repaired["prediction"] == 22.0
    assert repaired["explanation"] == "Repair benefit. value = 22"
    assert untouched["prediction"] == 3.0
    assert untouched["explanation"] == "Tax. value = 3"
    rejected = pd.read_csv(outputs["rejected_row_repair_rows"])
    assert rejected.empty


def test_run_row_repair_round_with_no_targets_writes_merged_copy(
    tmp_path: Path,
) -> None:
    predictions_path = tmp_path / "predictions.csv"
    scenarios_path = tmp_path / "scenarios.csv"
    clean_predictions = _clean_predictions()
    clean_predictions.to_csv(predictions_path, index=False)
    _scenario_manifest().to_csv(scenarios_path, index=False)

    outputs = run_row_repair_round(
        country="us",
        source_predictions=predictions_path,
        scenario_manifest=scenarios_path,
        output_dir=tmp_path / "repair",
    )

    merged = pd.read_csv(outputs["merged_predictions"])
    sort_columns = ["model", "scenario_id", "variable"]
    expected = (
        pd.read_csv(predictions_path).sort_values(sort_columns).reset_index(drop=True)
    )
    pd.testing.assert_frame_equal(
        merged.drop(columns=["error"]),
        expected.drop(columns=["error"]),
        check_dtype=False,
    )
    assert merged["error"].isna().all()


@pytest.fixture
def partial_repair(tmp_path, monkeypatch):
    """Finish the first of two repairs with a fake routed model."""
    model_id = "openrouter/test/repair"
    card = ModelCard(
        litellm_id=model_id,
        openrouter_provider="first",
        request_timeout_seconds=60,
    )
    monkeypatch.setitem(row_repair.MODELS, "model_a", model_id)
    monkeypatch.setitem(MODEL_CARDS, model_id, card)
    monkeypatch.setattr(
        Supervisor, "_credits_usage", lambda _: pytest.fail("unexpected balance lookup")
    )
    monkeypatch.setattr(
        row_repair, "load_scenarios_from_manifest", lambda _: [SimpleNamespace(id="s1")]
    )
    calls = []

    def answer(scenario, variable, model, **kwargs):
        calls.append(variable)
        return {
            "predictions": {variable: 2},
            "explanations": {variable: "Repair. value = 2"},
        }

    monkeypatch.setattr(row_repair, "run_single_no_tools", answer)
    source = _source_predictions()
    source.loc[source.model == "model_a", ["prediction", "explanation"]] = None
    source.to_csv(tmp_path / "predictions.csv", index=False)
    _scenario_manifest().to_csv(tmp_path / "scenarios.csv", index=False)
    options = dict(
        country="us",
        source_predictions=tmp_path / "predictions.csv",
        scenario_manifest=tmp_path / "scenarios.csv",
        output_dir=tmp_path / "repair",
    )
    run_row_repair_round(**options, max_rows=1)
    assert calls == ["benefit"]
    calls.clear()
    return options, card, calls


def test_resume_only_requests_pending_rows(partial_repair):
    options, _, calls = partial_repair
    outputs = run_row_repair_round(**options)
    assert calls == ["tax"]
    assert "treatment_fingerprint" not in pd.read_csv(outputs["merged_predictions"])
    run_row_repair_round(**options)
    assert calls == ["tax"]


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("openrouter_provider", "second"),
        ("openrouter_provider", None),
        ("request_timeout_seconds", 90),
    ],
)
def test_resume_rejects_changed_treatment_before_requests(
    partial_repair, monkeypatch, field, value
):
    options, card, calls = partial_repair
    monkeypatch.setitem(MODEL_CARDS, card.litellm_id, replace(card, **{field: value}))
    with pytest.raises(ValueError, match=field):
        run_row_repair_round(**options)
    assert calls == []


def test_resume_rejects_changed_prompt_template(partial_repair, monkeypatch):
    options, _, calls = partial_repair
    file_hash = eval_no_tools._package_file_sha256
    monkeypatch.setattr(
        eval_no_tools,
        "_package_file_sha256",
        lambda name: "0" * 64 if name == "prompts.py" else file_hash(name),
    )
    with pytest.raises(ValueError, match="response_contract"):
        run_row_repair_round(**options)
    assert calls == []


def test_resume_rejects_changed_explanation_mode_before_writing(partial_repair):
    options, _, calls = partial_repair
    metadata = options["output_dir"] / "row_repair_metadata.json"
    before = metadata.read_bytes()
    with pytest.raises(ValueError, match="include_explanations"):
        run_row_repair_round(**options, require_explanations=False)
    assert metadata.read_bytes() == before
    assert calls == []


@pytest.mark.parametrize("stored", [None, "bad JSON", "[]", "{}"])
def test_resume_requires_a_complete_fingerprint(partial_repair, stored):
    options, _, calls = partial_repair
    path = options["output_dir"] / "row_repair_predictions.csv"
    rows = pd.read_csv(path)
    if stored is None:
        rows = rows.drop(columns="treatment_fingerprint", errors="ignore")
    else:
        rows["treatment_fingerprint"] = stored
    rows.to_csv(path, index=False)
    with pytest.raises(ValueError, match="treatment_fingerprint"):
        run_row_repair_round(**options)
    assert calls == []


def test_finished_legacy_round_merges_again_without_requests(partial_repair):
    options, _, calls = partial_repair
    outputs = run_row_repair_round(**options)
    expected = pd.read_csv(outputs["merged_predictions"])
    outputs["merged_predictions"].unlink()
    path = outputs["row_repair_predictions"]
    pd.read_csv(path).drop(columns="treatment_fingerprint").to_csv(path, index=False)
    calls.clear()

    resumed = run_row_repair_round(**options)
    assert calls == []
    pd.testing.assert_frame_equal(pd.read_csv(resumed["merged_predictions"]), expected)


@pytest.mark.parametrize("contents", [b"\xff", b'key,value\n"unterminated'])
def test_resume_explains_unreadable_repairs(partial_repair, contents):
    options, _, calls = partial_repair
    path = options["output_dir"] / "row_repair_predictions.csv"
    path.write_bytes(contents)
    with pytest.raises(ValueError, match="Use a fresh repair directory"):
        run_row_repair_round(**options)
    assert calls == []


def test_resume_checks_every_completed_row_before_new_work(partial_repair):
    options, _, calls = partial_repair
    path = run_row_repair_round(**options)["row_repair_predictions"]
    rows = pd.read_csv(path)
    fingerprint = json.loads(rows.loc[1, "treatment_fingerprint"])
    del fingerprint["openrouter_provider"]
    rows.loc[1, "treatment_fingerprint"] = json.dumps(fingerprint)
    rows.to_csv(path, index=False)

    source = pd.read_csv(options["source_predictions"])
    extra = source.iloc[[0]].assign(variable="income")
    pd.concat([source, extra]).to_csv(options["source_predictions"], index=False)
    with pytest.raises(ValueError, match="openrouter_provider"):
        run_row_repair_round(**options)
    assert calls == ["tax"]
