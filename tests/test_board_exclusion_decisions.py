"""The four d4418 grid decisions can never be counted as judge verdicts."""

import copy
import json
import sys
from pathlib import Path

import pandas as pd
import pytest

from policybench.adjudications import (
    NO_VERDICT_KEYS,
    AdjudicationError,
    no_verdict_decisions,
    parse_adjudications,
    verified_exclusion_keys,
)
from policybench.reference_exclusions import UNLISTED_INPUT

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import freeze_snapshot as freeze  # noqa: E402


@pytest.fixture
def grid(tmp_path):
    cases = tmp_path / "audit/cases"
    cases.mkdir(parents=True)
    models = ["kimi-k2.6", "gpt-6.3-astra", *(f"m{n}" for n in range(57))]
    decisions, predictions, refs = [], [], []
    for scenario, variable in sorted(NO_VERDICT_KEYS):
        key = {"scenario_id": scenario, "variable": variable}
        decisions.append(
            {
                **key,
                "reason_code": UNLISTED_INPUT,
                "unlisted_input": "test",
                "alternative_reading": "other",
                "frozen_value": 0,
                "alternative_value": 1 if "medicaid" in variable else 20,
                "decision": "d4418",
                "decided_by": "developer",
                "decided_on": "2026-12-18",
                "engine_version": "policyengine-us 2.238.11",
            }
        )
        refs.append({**key, "value": 0})
        for model in models:
            missing = model == "kimi-k2.6" and scenario == "scenario_074"
            predictions.append(
                {
                    **key,
                    "model": model,
                    "prediction": "" if missing else "0.0",
                    "failure_source": "",
                }
            )
        if scenario == "scenario_074":
            audit = {
                **key,
                "country": "us",
                "case_id": f"us__{scenario}__{variable}",
                "parse_failure_only": True,
                "wrong_models": ["kimi-k2.6"],
                "missing_models": ["kimi-k2.6"],
                "recorded_failure_sources": {},
            }
            (cases.parent / "cases.jsonl").write_text(json.dumps(audit) + "\n")
    (tmp_path / "reference_exclusions.json").write_text(
        json.dumps({"exclusions": decisions})
    )
    pd.DataFrame(refs).to_csv(tmp_path / "reference_outputs.csv", index=False)
    pd.DataFrame(predictions).to_csv(tmp_path / "predictions.csv", index=False)
    record = {
        "adjudications": [],
        "exclusion_decisions": no_verdict_decisions(tmp_path, cases),
    }
    return tmp_path, cases, record


def test_decisions_bind_three_all_correct_and_one_parse_only_grid(grid, monkeypatch):
    us, cases, record = grid
    assert verified_exclusion_keys(record, us, cases) == NO_VERDICT_KEYS
    decisions = record["exclusion_decisions"]
    assert [d["correct_models"] for d in decisions] == [59, 59, 58, 59]
    assert decisions[2]["missing_models"] == ["kimi-k2.6"]
    assert not any(k.startswith("judge") for d in decisions for k in d)
    path = us / "predictions.csv"
    pd.read_csv(path, dtype=str, keep_default_na=False).sample(
        frac=1, random_state=23
    ).to_csv(us / "predictions.csv.gz", index=False)
    path.unlink()
    assert verified_exclusion_keys(record, us, cases) == NO_VERDICT_KEYS
    monkeypatch.setattr(freeze, "RUN_DEST", us)
    monkeypatch.setattr(freeze, "ANNOTATIONS_DEST", us)
    monkeypatch.setattr(freeze, "AUDIT_CASES_DIR", cases)
    saved = us / freeze.ADJUDICATIONS_NAME
    saved.write_text(json.dumps(record))
    assert freeze.reference_exclusions_block()["outputs"] == 4
    saved.write_text(json.dumps({"adjudications": []}))
    with pytest.raises(SystemExit, match="disagree"):
        freeze.reference_exclusions_block()


def _add_model(us, *, changed_key=None, prediction="0"):
    path = us / "predictions.csv"
    rows = pd.read_csv(path, dtype=str, keep_default_na=False)
    extra = rows.loc[rows.model == "m0"].assign(model="new-model")
    if changed_key:
        scenario, variable = changed_key
        extra.loc[
            (extra.scenario_id == scenario) & (extra.variable == variable), "prediction"
        ] = prediction
    pd.concat([extra, rows]).to_csv(path, index=False)


def test_sixtieth_model_updates_counts_and_grid_evidence(grid):
    us, cases, record = grid
    _add_model(us)
    with pytest.raises(AdjudicationError, match="grid evidence"):
        verified_exclusion_keys(record, us, cases)
    decisions = no_verdict_decisions(us, cases)
    assert [d["correct_models"] for d in decisions] == [60, 60, 59, 60]
    record["exclusion_decisions"] = decisions
    assert verified_exclusion_keys(record, us, cases) == NO_VERDICT_KEYS


def test_roster_and_parse_only_blanks_follow_the_stage(grid):
    us, cases, record = grid
    _add_model(us, changed_key=sorted(NO_VERDICT_KEYS)[2], prediction="")
    path = us / "predictions.csv"
    rows = pd.read_csv(path, dtype=str, keep_default_na=False)
    rows.loc[rows.model == "gpt-6.3-astra", "model"] = "replacement"
    rows.to_csv(path, index=False)
    with pytest.raises(AdjudicationError, match="audit disagrees"):
        no_verdict_decisions(us, cases)
    manifest = cases.parent / "cases.jsonl"
    audit = json.loads(manifest.read_text())
    missing = ["kimi-k2.6", "new-model"]
    audit.update(wrong_models=missing, missing_models=missing)
    manifest.write_text(json.dumps(audit) + "\n")
    decisions = no_verdict_decisions(us, cases)
    assert decisions[2]["correct_models"] == 58
    assert decisions[2]["missing_models"] == missing
    assert decisions[2]["evidence"] == "parse_only"
    record["exclusion_decisions"] = decisions
    assert verified_exclusion_keys(record, us, cases) == NO_VERDICT_KEYS


@pytest.mark.parametrize("key", sorted(NO_VERDICT_KEYS))
def test_nonzero_new_model_refuses_no_verdict_exclusion(grid, key):
    us, cases, record = grid
    _add_model(us, changed_key=key, prediction="1")
    with pytest.raises(AdjudicationError, match=rf"{key[0]}.*nonzero.*new-model"):
        verified_exclusion_keys(record, us, cases)


@pytest.mark.parametrize(
    "change",
    [
        {"correct_models": True},
        {"correct_models": -1},
        {"correct_models": 60},
        {"missing_models": ["", "model"]},
        {"missing_models": ["a", "a"]},
        {"missing_models": ["b", "a"]},
    ],
)
def test_parse_rejects_invalid_model_evidence(grid, change):
    us, _, record = grid
    record["exclusion_decisions"][0].update(change)
    with pytest.raises(AdjudicationError, match="model evidence|model counts"):
        parse_adjudications(record, us)


@pytest.mark.parametrize(
    "change",
    [
        "drop",
        "duplicate",
        "wrong_ruling",
        "wrong_owner",
        "judge",
        "evidence",
        "extra",
    ],
)
def test_refuse_malformed_or_misattributed_decisions(grid, change):
    us, cases, record = grid
    entries = record["exclusion_decisions"]
    if change == "drop":
        entries.pop()
    elif change == "duplicate":
        entries[0] = entries[1]
    elif change == "wrong_ruling":
        entries[0]["decision"] = "d4254"
    elif change == "wrong_owner":
        entries[0]["decided_by"] = "model"
    elif change == "judge":
        entries[0]["judge_model"] = "invented"
    elif change == "extra":
        entries.append(dict(entries[0], scenario_id="scenario_095"))
    else:
        entries[0]["grid_sha256"] = "0" * 64
    with pytest.raises(AdjudicationError):
        verified_exclusion_keys(record, us, cases)


@pytest.mark.parametrize(
    "operation",
    [
        "wrong",
        "extra_blank",
        "filled",
        "swap_missing",
        "infinite",
        "duplicate",
        "drop",
        "budget",
    ],
)
def test_grid_recomputed_from_each_raw_prediction(grid, operation):
    us, cases, record = grid
    path = us / "predictions.csv"
    rows = pd.read_csv(path, dtype=str, keep_default_na=False)
    blank = rows.index[rows.prediction == ""][0]
    if operation == "wrong":
        rows.loc[2, "prediction"] = "0.01"
    elif operation == "extra_blank":
        rows.loc[2, "prediction"] = ""
    elif operation == "filled":
        rows.loc[blank, "prediction"] = "0"
    elif operation == "swap_missing":
        rows.loc[blank, "prediction"] = "0"
        rows.loc[blank + 1, "prediction"] = ""
    elif operation == "infinite":
        rows.loc[blank, "prediction"] = "inf"
    elif operation == "duplicate":
        rows.loc[1, "model"] = rows.loc[2, "model"]
    elif operation == "drop":
        rows = rows.iloc[1:]
    else:
        rows.loc[blank, "failure_source"] = "budget_exhausted_at_ceiling"
    rows.to_csv(path, index=False)
    with pytest.raises(AdjudicationError):
        no_verdict_decisions(us, cases)


def test_no_judge_directory_or_disagreeing_manifest(grid):
    us, cases, record = grid
    path = cases.parent / "cases.jsonl"
    item = json.loads(path.read_text())
    fake = cases / item["case_id"]
    fake.mkdir()
    with pytest.raises(AdjudicationError, match="audit disagrees"):
        no_verdict_decisions(us, cases)
    fake.rmdir()
    item["parse_failure_only"] = False
    path.write_text(json.dumps(item))
    with pytest.raises(AdjudicationError, match="audit disagrees"):
        no_verdict_decisions(us, cases)


@pytest.mark.parametrize(
    "change",
    [
        {"decision": "d4254"},
        {"decided_by": "judge"},
        {"decided_on": "2026-12-17"},
        {"alternative_reading": "changed after adjudication"},
    ],
)
def test_replay_requires_same_authorized_exclusion(grid, change):
    us, cases, record = grid
    path = us / "reference_exclusions.json"
    exclusions = json.loads(path.read_text())
    exclusions["exclusions"][-1].update(change)
    path.write_text(json.dumps(exclusions))
    with pytest.raises(AdjudicationError):
        verified_exclusion_keys(record, us, cases)


def test_no_adjudication_overlap_or_unbacked_ordinary_exclusion(grid):
    us, cases, record = grid
    from_snapshot = next(
        (Path(__file__).resolve().parents[1] / "annotations").glob(
            "*/us_adjudications.json"
        )
    )
    # The live board excludes nothing, so this makes an ordinary exclusion of a case.
    ordinary = copy.deepcopy(json.loads(from_snapshot.read_text())["adjudications"][0])
    ordinary.update(
        adjudicated_failure_source="prompt_ambiguity",
        reference_verdict="unlisted_input",
        excluded_from_scoring=True,
    )
    record["adjudications"] = [ordinary]
    with pytest.raises(AdjudicationError, match="disagree"):
        verified_exclusion_keys(record, us, cases)
    ordinary["scenario_id"], ordinary["variable"] = sorted(NO_VERDICT_KEYS)[0]
    with pytest.raises(AdjudicationError, match="also be adjudicated"):
        parse_adjudications(record, us)
