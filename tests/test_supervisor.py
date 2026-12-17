"""Supervisor unit tests — no live subprocesses or API calls.

Workers are stubbed with instantly-exiting processes; scenario CSVs are
synthesized by the stub so the queue, resume, budget-governor, adaptive-
concurrency, and combine behaviors are exercised on real files.
"""

from __future__ import annotations

import hashlib
import json
import os
import random
import subprocess
import sys
import textwrap
from io import BytesIO
from pathlib import Path
from unittest.mock import Mock

import pandas as pd
import pytest

from policybench.config import MODELS, PROGRAMS, get_programs
from policybench.eval_no_tools import (
    NO_TOOLS_CALL_PROVENANCE_COLUMNS,
    NO_TOOLS_RESULT_COLUMNS,
    _build_resume_metadata,
    run_no_tools_eval,
    run_no_tools_single_output_eval,
)
from policybench.model_cards import MODEL_CARDS, ModelCard
from policybench.policyengine_runtime import (
    POLICYENGINE_PROVENANCE_ENV,
    POLICYENGINE_PROVENANCE_FILENAME,
    POLICYENGINE_PROVENANCE_NOT_REUSED,
    policyengine_bundles_for_countries,
    resolve_policyengine_bundles,
    write_policyengine_provenance,
)
from policybench.scenarios import Person, Scenario, scenario_manifest, scenario_to_dict
from policybench.spend_ledger import spend_ledger_path, upsert_spend_ledger
from policybench.supervisor import (
    ADAPTIVE_WINDOW,
    BUDGET_STOP_FRACTION,
    DEFAULT_MAX_WORKERS,
    MIN_WORKERS,
    TREATMENT_FINGERPRINT_VERSION,
    ScenarioResult,
    Supervisor,
)
from tests.test_request_timeout_signature import (
    COMPLETED_WORKER_LOG_AFTER_COST_MAP_TIMEOUT,
    COST_MAP_FETCH_GATEWAY_TIMEOUT,
    REQUEST_TIMEOUT_LINES,
)

N_SCENARIOS = 6
# The real writer (a fresh interpreter), before the fixture below replaces it.
REAL_COMPUTE_PROVENANCE = Supervisor._compute_policyengine_provenance


@pytest.fixture(autouse=True)
def provenance_written_in_process(monkeypatch):
    """Write run provenance in this process, whose PolicyEngine import is
    cached, instead of the fresh interpreter a real run starts for it; the
    end-to-end test at the bottom keeps the real one."""
    monkeypatch.setattr(
        Supervisor,
        "_compute_policyengine_provenance",
        lambda self, path, countries, env: write_policyengine_provenance(
            path, countries
        ),
    )


@pytest.fixture
def manifest(tmp_path: Path) -> Path:
    path = tmp_path / "scenarios.csv"
    scenarios = [
        Scenario(
            id=f"scenario_{i:03d}",
            state="CA",
            filing_status="single",
            adults=[Person(name="adult", age=35, employment_income=50_000)],
        )
        for i in range(N_SCENARIOS)
    ]
    pd.DataFrame(
        {
            "scenario_id": [scenario.id for scenario in scenarios],
            "scenario_json": [
                json.dumps(scenario_to_dict(scenario)) for scenario in scenarios
            ],
        }
    ).to_csv(path, index=False)
    return path


def make_supervisor(manifest: Path, tmp_path: Path, **kwargs) -> Supervisor:
    return Supervisor(
        model="test-model",
        manifest=manifest,
        run_dir=tmp_path / "run",
        **kwargs,
    )


def write_current_worker_output(
    supervisor: Supervisor,
    index: int,
    *,
    model: str | None = None,
    variables: list[str] | None = None,
    cost_per_scenario: float = 0.1,
    write_metadata: bool = True,
) -> tuple[Path, Path]:
    """Write the CSV and sidecar emitted by the supervisor's current worker."""
    path = supervisor.scenario_csv(index)
    path.parent.mkdir(parents=True, exist_ok=True)
    output_variables = (
        supervisor._expected_outputs_for_scenario(index)
        if variables is None
        else variables
    )
    row_count = len(output_variables)
    pd.DataFrame(
        {
            **{column: [None] * row_count for column in NO_TOOLS_RESULT_COLUMNS},
            "model": [model or supervisor.model] * row_count,
            "scenario_id": [supervisor.scenario_ids[index]] * row_count,
            "variable": output_variables,
            "prediction": list(range(row_count)),
            "explanation": ["test explanation"] * row_count,
            "total_cost_usd": [cost_per_scenario / row_count] * row_count,
        }
    ).to_csv(path, index=False)

    metadata_path = Path(f"{path}.meta.json")
    if write_metadata:
        metadata = _build_resume_metadata(
            task="eval_no_tools_batch",
            scenarios=[supervisor.scenarios[index]],
            models={supervisor.model: supervisor.litellm_id},
            programs=supervisor._programs_for(index),
            run_id=None,
            include_explanations=True,
            env=supervisor.env,
        )
        metadata_path.write_text(json.dumps(metadata))
    return path, metadata_path


def stub_worker(
    supervisor: Supervisor,
    monkeypatch,
    cost_per_scenario: float = 0.1,
    fail_indices: set[int] | None = None,
    timeout_indices: set[int] | None = None,
    budget_escalation_counts: dict[int, int] | None = None,
    log_texts: dict[int, str] | None = None,
):
    """Replace _spawn with a no-op process and synthesize the scenario CSV."""
    fail_indices = fail_indices or set()
    timeout_indices = timeout_indices or set()
    budget_escalation_counts = budget_escalation_counts or {}
    log_texts = log_texts or {}

    def fake_spawn(index: int):
        if index not in fail_indices:
            out, _ = write_current_worker_output(
                supervisor,
                index,
                cost_per_scenario=cost_per_scenario,
            )
            escalation_count = budget_escalation_counts.get(index, 0)
            if escalation_count:
                upsert_spend_ledger(
                    spend_ledger_path(out),
                    [
                        {
                            "call_key": f"sync:{index}:{escalation_index}",
                            "escalated_from_budget_tokens": 256 * 2**escalation_index,
                            "completion_budget_tokens": 512 * 2**escalation_index,
                        }
                        for escalation_index in range(escalation_count)
                    ],
                )
        log_text = log_texts.get(index)
        if index in timeout_indices:
            log_text = "litellm.Timeout: Connection timed out"
        if log_text is not None:
            log = supervisor.scenario_csv(index).with_suffix(".log")
            log.parent.mkdir(parents=True, exist_ok=True)
            log.write_text(log_text)
        return subprocess.Popen(["true"])

    monkeypatch.setattr(supervisor, "_spawn", fake_spawn)


def test_happy_path_completes_all_and_combines(manifest, tmp_path, monkeypatch):
    supervisor = make_supervisor(manifest, tmp_path)
    stub_worker(supervisor, monkeypatch)
    state = supervisor.run(poll_seconds=0.01)
    assert len(state.completed) == N_SCENARIOS
    assert state.stopped_reason is None
    combined = pd.read_csv(supervisor.run_dir / "predictions.csv")
    assert combined.scenario_id.nunique() == N_SCENARIOS
    heartbeat = json.loads((supervisor.run_dir / "run_state.json").read_text())
    assert heartbeat["completed"] == N_SCENARIOS
    assert heartbeat["workload"] == {
        "manifest_sha256": hashlib.sha256(manifest.read_bytes()).hexdigest(),
        "scenario_ids_sha256": hashlib.sha256(
            "\n".join(supervisor.scenario_ids).encode("utf-8")
        ).hexdigest(),
        "output_set_sha256": hashlib.sha256(
            "\n".join(sorted(PROGRAMS)).encode("utf-8")
        ).hexdigest(),
        "prompt_contract_version": "2026-08-09-v2-scoring-contract",
    }
    assert heartbeat["treatment_fingerprint"] == {
        "fingerprint_version": TREATMENT_FINGERPRINT_VERSION,
        "model_id": "test-model",
        "answer_contract": "tool",
        "tool_choice_mode": "forced",
        "chunk_size": None,
        "prompt_contract_version": "2026-08-09-v2-scoring-contract",
        "completion_budget_ceiling": 128000,
        "initial_completion_budget_tokens": 1632,
        "thinking": None,
        "request_timeout_seconds": 20,
        "max_repair_rounds": 2,
    }


def test_fingerprint_records_the_contract_override(manifest, tmp_path):
    """A sensitivity run that declares the tool on a JSON-contract model must
    fingerprint the contract it actually sent, so a resume under the default
    contract is refused rather than spliced in."""
    supervisor = make_supervisor(
        manifest,
        tmp_path,
        env={
            "POLICYBENCH_CONTRACT_OVERRIDE": "json",
            "POLICYBENCH_TOOL_CHOICE": "auto",
        },
    )
    assert supervisor.treatment_fingerprint["answer_contract"] == "json"
    assert supervisor.treatment_fingerprint["tool_choice_mode"] is None


def test_fingerprint_records_max_repair_rounds(manifest, tmp_path):
    supervisor = make_supervisor(
        manifest,
        tmp_path,
        env={"POLICYBENCH_MAX_REPAIR_ROUNDS": "5"},
    )

    assert supervisor.treatment_fingerprint["fingerprint_version"] == 3
    assert supervisor.treatment_fingerprint["max_repair_rounds"] == 5


def test_budget_escalation_counts_land_in_run_state(
    manifest,
    tmp_path,
    monkeypatch,
):
    supervisor = make_supervisor(manifest, tmp_path)
    stub_worker(
        supervisor,
        monkeypatch,
        budget_escalation_counts={0: 2, 3: 1},
    )

    state = supervisor.run(poll_seconds=0.01)

    assert state.budget_escalation_count == 3
    heartbeat = json.loads((supervisor.run_dir / "run_state.json").read_text())
    assert heartbeat["budget_escalation_count"] == 3

    resumed = make_supervisor(manifest, tmp_path)
    resumed_state = resumed.run(poll_seconds=0)
    assert resumed_state.budget_escalation_count == 3


def test_resume_skips_completed_scenarios(manifest, tmp_path, monkeypatch):
    initial = make_supervisor(manifest, tmp_path)
    stub_worker(initial, monkeypatch)
    for index in (0, 1):
        initial._spawn(index).wait()
    initial.write_heartbeat()

    supervisor = make_supervisor(manifest, tmp_path)
    stub_worker(supervisor, monkeypatch)
    spawned: list[int] = []
    original = supervisor._spawn

    def tracking_spawn(index: int):
        spawned.append(index)
        return original(index)

    monkeypatch.setattr(supervisor, "_spawn", tracking_spawn)
    state = supervisor.run(poll_seconds=0.01)
    assert 0 not in spawned and 1 not in spawned
    assert sorted(spawned) == [2, 3, 4, 5]
    assert len(state.completed) == N_SCENARIOS


def test_skip_households_without_outputs_on_resume(
    sample_scenarios, tmp_path, monkeypatch
):
    manifest = tmp_path / "manifest.csv"
    scenario_manifest(sample_scenarios).to_csv(manifest, index=False)
    monkeypatch.setattr(
        "policybench.supervisor.get_programs", lambda *_: ["person_head_start_eligible"]
    )
    initial = make_supervisor(manifest, tmp_path)
    assert initial.pending_indices() == [1, 2]
    write_current_worker_output(initial, 1, cost_per_scenario=0.25)
    empty = initial.scenario_csv(0)
    empty.write_text("\n")
    upsert_spend_ledger(
        spend_ledger_path(empty),
        [{"call_key": "stale", "total_cost_usd": 9, "escalated_from_budget_tokens": 1}],
    )
    initial.write_heartbeat()

    resumed = make_supervisor(manifest, tmp_path, budget_usd=1)
    assert resumed.pending_indices() == [2]

    def spawn(index):
        assert index == 2
        assert resumed.state.completed == [sample_scenarios[1].id]
        assert resumed.state.projected_total_usd() == pytest.approx(0.5)
        write_current_worker_output(resumed, index, cost_per_scenario=0.25)
        return Mock(poll=lambda: 0)

    monkeypatch.setattr(resumed, "_spawn", spawn)
    state = resumed.run(poll_seconds=0)
    assert state.stopped_reason is None
    assert state.total == len(state.completed) == 2
    assert state.spent_usd == pytest.approx(0.5)
    assert state.budget_escalation_count == 0
    assert not resumed.pending_indices()
    combined = pd.read_csv(resumed.run_dir / "predictions.csv")
    assert combined.scenario_id.unique().tolist() == state.completed
    assert empty.read_text() == "\n"


def test_reject_empty_supervisor_workload_before_dispatch(
    manifest, tmp_path, monkeypatch
):
    monkeypatch.setattr(
        "policybench.supervisor.get_programs", lambda *_: ["person_head_start_eligible"]
    )
    monkeypatch.setattr(Supervisor, "_spawn", lambda *_: pytest.fail("dispatched"))
    poll = Mock(return_value=None)
    monkeypatch.setattr(Supervisor, "_credits_usage", poll)
    with pytest.raises(ValueError, match="No applicable outputs"):
        make_supervisor(manifest, tmp_path).run(poll_seconds=0)
    poll.assert_not_called()
    assert not (tmp_path / "run").exists()


def test_resume_rejects_changed_model_id(manifest, tmp_path, monkeypatch):
    monkeypatch.setitem(MODELS, "test-model", "provider/model-a")
    initial = make_supervisor(manifest, tmp_path)
    initial.write_heartbeat()

    monkeypatch.setitem(MODELS, "test-model", "provider/model-b")
    resumed = make_supervisor(manifest, tmp_path)
    monkeypatch.setattr(
        resumed,
        "_spawn",
        lambda _index: pytest.fail("mismatched resume dispatched a worker"),
    )

    with pytest.raises(ValueError, match="model_id"):
        resumed.run(poll_seconds=0.01)


def test_resume_rejects_changed_manifest(manifest, tmp_path, monkeypatch):
    initial = make_supervisor(manifest, tmp_path)
    initial.write_heartbeat()
    manifest.write_text(manifest.read_text() + "\n")

    resumed = make_supervisor(manifest, tmp_path)
    monkeypatch.setattr(
        resumed,
        "_spawn",
        lambda _index: pytest.fail("changed manifest dispatched a worker"),
    )

    with pytest.raises(ValueError, match="manifest_sha256") as exc_info:
        resumed.run(poll_seconds=0.01)
    assert "fresh run directory" in str(exc_info.value)


def test_resume_rejects_stale_scenario_csv_with_wrong_outputs(
    manifest, tmp_path, monkeypatch
):
    initial = make_supervisor(manifest, tmp_path)
    initial.write_heartbeat()
    variables = initial._expected_outputs_for_scenario(0)[:-1]
    scenario_path, _ = write_current_worker_output(
        initial,
        0,
        variables=variables,
    )

    resumed = make_supervisor(manifest, tmp_path)
    monkeypatch.setattr(
        resumed,
        "_spawn",
        lambda _index: pytest.fail("stale output dispatched a worker"),
    )

    with pytest.raises(ValueError, match="output rows differ") as exc_info:
        resumed.run(poll_seconds=0.01)
    assert str(scenario_path) in str(exc_info.value)


def test_resume_rejects_stale_scenario_csv_with_wrong_hash(
    manifest, tmp_path, monkeypatch
):
    initial = make_supervisor(manifest, tmp_path)
    initial.write_heartbeat()
    scenario_path, metadata_path = write_current_worker_output(initial, 0)
    metadata = json.loads(metadata_path.read_text())
    metadata["scenario_hash"] = "stale"
    metadata_path.write_text(json.dumps(metadata))

    resumed = make_supervisor(manifest, tmp_path)
    monkeypatch.setattr(
        resumed,
        "_spawn",
        lambda _index: pytest.fail("stale output dispatched a worker"),
    )

    with pytest.raises(ValueError, match="scenario_hash") as exc_info:
        resumed.run(poll_seconds=0.01)
    assert str(scenario_path) in str(exc_info.value)
    assert str(metadata_path) in str(exc_info.value)


def test_resume_rejects_scenario_csv_without_sidecar(manifest, tmp_path, monkeypatch):
    initial = make_supervisor(manifest, tmp_path)
    initial.write_heartbeat()
    scenario_path, metadata_path = write_current_worker_output(
        initial,
        0,
        write_metadata=False,
    )

    resumed = make_supervisor(manifest, tmp_path)
    monkeypatch.setattr(
        resumed,
        "_spawn",
        lambda _index: pytest.fail("sidecar-less output dispatched a worker"),
    )

    with pytest.raises(ValueError, match="missing required") as exc_info:
        resumed.run(poll_seconds=0.01)
    assert str(scenario_path) in str(exc_info.value)
    assert str(metadata_path) in str(exc_info.value)


def test_resume_rejects_scenario_csv_from_another_model(
    manifest, tmp_path, monkeypatch
):
    initial = make_supervisor(manifest, tmp_path)
    initial.write_heartbeat()
    scenario_path, _ = write_current_worker_output(
        initial,
        0,
        model="another-model",
    )

    resumed = make_supervisor(manifest, tmp_path)
    monkeypatch.setattr(
        resumed,
        "_spawn",
        lambda _index: pytest.fail("wrong-model output dispatched a worker"),
    )

    with pytest.raises(ValueError, match="model rows") as exc_info:
        resumed.run(poll_seconds=0.01)
    assert str(scenario_path) in str(exc_info.value)


def test_resume_rejects_scenario_sidecar_with_different_treatment(
    manifest, tmp_path, monkeypatch
):
    initial = make_supervisor(manifest, tmp_path)
    initial.write_heartbeat()
    scenario_path, metadata_path = write_current_worker_output(initial, 0)
    metadata = json.loads(metadata_path.read_text())
    metadata["treatment"][initial.model]["tool_choice_mode"] = "auto"
    metadata_path.write_text(json.dumps(metadata))

    resumed = make_supervisor(manifest, tmp_path)
    monkeypatch.setattr(
        resumed,
        "_spawn",
        lambda _index: pytest.fail("mismatched treatment dispatched a worker"),
    )

    with pytest.raises(ValueError, match="field 'treatment'") as exc_info:
        resumed.run(poll_seconds=0.01)
    assert str(scenario_path) in str(exc_info.value)
    assert str(metadata_path) in str(exc_info.value)


def test_current_worker_sidecar_passes_scenario_validation(manifest, tmp_path):
    supervisor = make_supervisor(manifest, tmp_path)
    write_current_worker_output(supervisor, 0)

    assert supervisor._scenario_complete(0) is True


@pytest.mark.parametrize("missing_column", NO_TOOLS_RESULT_COLUMNS)
def test_scenario_completion_requires_full_worker_schema(
    manifest, tmp_path, missing_column
):
    supervisor = make_supervisor(manifest, tmp_path)
    path, _ = write_current_worker_output(supervisor, 0)
    frame = pd.read_csv(path).drop(columns=[missing_column])
    frame.to_csv(path, index=False)

    with pytest.raises(ValueError, match=f"missing columns.*{missing_column}"):
        supervisor._scenario_complete(0)


def test_scenario_written_before_call_provenance_is_still_complete(manifest, tmp_path):
    """A supervised run resumed across the change keeps its finished
    scenarios: their rows predate the call-provenance columns and stay
    empty. Only a file with some but not all of them is stale (the
    parametrized test above)."""
    supervisor = make_supervisor(manifest, tmp_path)
    path, _ = write_current_worker_output(supervisor, 0)
    frame = pd.read_csv(path).drop(columns=list(NO_TOOLS_CALL_PROVENANCE_COLUMNS))
    frame.to_csv(path, index=False)

    assert supervisor._scenario_complete(0) is True


@pytest.mark.parametrize(
    "runner,include_explanations,mismatch",
    [
        (run_no_tools_eval, True, None),
        (run_no_tools_single_output_eval, True, "task"),
        (run_no_tools_eval, False, "include_explanations"),
    ],
)
def test_worker_schema_and_treatment_parity(
    manifest, tmp_path, monkeypatch, runner, include_explanations, mismatch
):
    supervisor = make_supervisor(manifest, tmp_path)
    path = supervisor.scenario_csv(0)
    path.parent.mkdir(parents=True)

    def response(_scenario, variables, _model, **_kwargs):
        outputs = [variables] if isinstance(variables, str) else variables
        return {
            "predictions": dict.fromkeys(outputs, 1.0),
            "explanations": dict.fromkeys(outputs, "test explanation"),
            "raw_response": "test response",
        }

    monkeypatch.setattr("policybench.eval_no_tools.run_single_no_tools", response)
    runner(
        scenarios=[supervisor.scenarios[0]],
        models={supervisor.model: supervisor.litellm_id},
        programs=PROGRAMS,
        output_path=str(path),
        include_explanations=include_explanations,
    )

    assert tuple(pd.read_csv(path).columns) == NO_TOOLS_RESULT_COLUMNS
    if mismatch is None:
        assert supervisor._scenario_complete(0)
    else:
        with pytest.raises(ValueError, match=f"field '{mismatch}'"):
            supervisor._scenario_complete(0)


@pytest.mark.parametrize(
    "field",
    [
        "metadata_version",
        "task",
        "include_explanations",
        "programs",
        "models",
        "treatment",
        "policyengine_bundles",
        "response_contract",
        "completion_budget_escalation",
    ],
)
def test_scenario_completion_compares_all_worker_treatment_metadata(
    manifest, tmp_path, field
):
    supervisor = make_supervisor(manifest, tmp_path)
    _, metadata_path = write_current_worker_output(supervisor, 0)
    metadata = json.loads(metadata_path.read_text())
    if field == "treatment":
        metadata[field]["another-model"] = metadata[field][supervisor.model]
    else:
        metadata[field] = None
    metadata_path.write_text(json.dumps(metadata))

    with pytest.raises(ValueError, match=f"field '{field}'"):
        supervisor._scenario_complete(0)


def test_scenario_metadata_uses_worker_environment(manifest, tmp_path):
    supervisor = make_supervisor(
        manifest,
        tmp_path,
        env={
            "POLICYBENCH_CONTRACT_OVERRIDE": "json",
            "POLICYBENCH_MAX_REPAIR_ROUNDS": "5",
        },
    )
    write_current_worker_output(supervisor, 0)

    assert supervisor._scenario_complete(0)
    treatment = supervisor._expected_scenario_metadata(0)["treatment"][supervisor.model]
    assert treatment["answer_contract"] == "json"
    assert treatment["max_repair_rounds"] == 5


def test_combine_only_includes_outputs_that_pass_scenario_validation(
    manifest, tmp_path, monkeypatch
):
    supervisor = make_supervisor(manifest, tmp_path)
    write_current_worker_output(supervisor, 0)
    write_current_worker_output(supervisor, 1)
    monkeypatch.setattr(
        supervisor,
        "_scenario_complete",
        lambda index: index == 0,
    )

    output_path = supervisor.combine()

    assert output_path is not None
    combined = pd.read_csv(output_path)
    assert combined["scenario_id"].unique().tolist() == ["scenario_000"]


def test_resume_rejects_unversioned_treatment_fingerprint(
    manifest, tmp_path, monkeypatch
):
    initial = make_supervisor(manifest, tmp_path)
    initial.write_heartbeat()
    state_path = initial.run_dir / "run_state.json"
    state = json.loads(state_path.read_text())
    del state["treatment_fingerprint"]["fingerprint_version"]
    state_path.write_text(json.dumps(state))

    resumed = make_supervisor(manifest, tmp_path)
    monkeypatch.setattr(
        resumed,
        "_spawn",
        lambda _index: pytest.fail("unversioned resume dispatched a worker"),
    )

    with pytest.raises(ValueError, match="fingerprint_version"):
        resumed.run(poll_seconds=0.01)


def test_resume_rejects_v1_treatment_fingerprint_with_missing_fields(
    manifest, tmp_path, monkeypatch
):
    initial = make_supervisor(manifest, tmp_path)
    initial.write_heartbeat()
    state_path = initial.run_dir / "run_state.json"
    state = json.loads(state_path.read_text())
    fingerprint = state["treatment_fingerprint"]
    fingerprint["fingerprint_version"] = 1
    missing_fields = (
        "initial_completion_budget_tokens",
        "thinking",
        "request_timeout_seconds",
    )
    for field in missing_fields:
        del fingerprint[field]
    state_path.write_text(json.dumps(state))

    resumed = make_supervisor(manifest, tmp_path)
    monkeypatch.setattr(
        resumed,
        "_spawn",
        lambda _index: pytest.fail("v1 resume dispatched a worker"),
    )

    with pytest.raises(ValueError) as exc_info:
        resumed.run(poll_seconds=0.01)
    for field in missing_fields:
        assert field in str(exc_info.value)


def test_resume_rejects_v2_fingerprint_without_max_repair_rounds(
    manifest, tmp_path, monkeypatch
):
    initial = make_supervisor(manifest, tmp_path)
    initial.write_heartbeat()
    state_path = initial.run_dir / "run_state.json"
    state = json.loads(state_path.read_text())
    fingerprint = state["treatment_fingerprint"]
    fingerprint["fingerprint_version"] = 2
    del fingerprint["max_repair_rounds"]
    state_path.write_text(json.dumps(state))

    resumed = make_supervisor(manifest, tmp_path)
    monkeypatch.setattr(
        resumed,
        "_spawn",
        lambda _index: pytest.fail("v2 resume dispatched a worker"),
    )

    with pytest.raises(ValueError, match="max_repair_rounds"):
        resumed.run(poll_seconds=0.01)


def test_model_card_timeout_and_thinking_budget_each_change_fingerprint(
    manifest, tmp_path, monkeypatch
):
    baseline = make_supervisor(manifest, tmp_path)
    monkeypatch.setitem(
        MODEL_CARDS,
        "test-model",
        ModelCard(litellm_id="test-model", request_timeout_seconds=75),
    )
    timeout_changed = make_supervisor(manifest, tmp_path)

    monkeypatch.setitem(
        MODEL_CARDS,
        "test-model",
        ModelCard(
            litellm_id="test-model",
            request_timeout_seconds=20,
            thinking_budget=True,
        ),
    )
    thinking_changed = make_supervisor(manifest, tmp_path)

    assert baseline.treatment_fingerprint != timeout_changed.treatment_fingerprint
    assert timeout_changed.treatment_fingerprint["request_timeout_seconds"] == 75
    assert baseline.treatment_fingerprint != thinking_changed.treatment_fingerprint
    assert thinking_changed.treatment_fingerprint["thinking"] == {
        "mode": "provider_default"
    }
    assert (
        thinking_changed.treatment_fingerprint["initial_completion_budget_tokens"]
        == 16384
    )


def test_resume_rejects_changed_tool_choice(manifest, tmp_path, monkeypatch):
    initial = make_supervisor(
        manifest,
        tmp_path,
        env={"POLICYBENCH_TOOL_CHOICE": "forced"},
    )
    initial.write_heartbeat()

    resumed = make_supervisor(
        manifest,
        tmp_path,
        env={"POLICYBENCH_TOOL_CHOICE": "auto"},
    )
    monkeypatch.setattr(
        resumed,
        "_spawn",
        lambda _index: pytest.fail("mismatched resume dispatched a worker"),
    )

    with pytest.raises(ValueError, match="tool_choice_mode"):
        resumed.run(poll_seconds=0.01)


def test_resume_rejects_scenario_outputs_without_run_state(
    manifest,
    tmp_path,
    monkeypatch,
):
    supervisor = make_supervisor(manifest, tmp_path)
    stub_worker(supervisor, monkeypatch)
    supervisor._spawn(0).wait()

    resumed = make_supervisor(manifest, tmp_path)
    monkeypatch.setattr(
        resumed,
        "_spawn",
        lambda _index: pytest.fail("unvalidated resume dispatched a worker"),
    )

    with pytest.raises(ValueError, match="run_state.json"):
        resumed.run(poll_seconds=0.01)


def test_resume_rejects_orphan_spend_ledger_without_run_state(
    manifest, tmp_path, monkeypatch
):
    supervisor = make_supervisor(manifest, tmp_path)
    ledger_path = spend_ledger_path(supervisor.scenario_csv(0))
    ledger_path.parent.mkdir(parents=True)
    ledger_path.write_text(
        json.dumps(
            {
                "call_key": "sync:stale",
                "status": "ok",
                "total_cost_usd": 1.0,
            }
        )
        + "\n"
    )
    monkeypatch.setattr(
        supervisor,
        "_spawn",
        lambda _index: pytest.fail("orphan ledger dispatched a worker"),
    )

    with pytest.raises(ValueError, match="run_state.json"):
        supervisor.run(poll_seconds=0.01)


@pytest.mark.parametrize("suffix", ["", ".spend.jsonl", ".meta.json"])
def test_resume_rejects_scenario_artifacts_outside_workload(
    manifest, tmp_path, monkeypatch, suffix
):
    supervisor = make_supervisor(manifest, tmp_path)
    supervisor.write_heartbeat()
    stale_path = Path(f"{supervisor.scenario_csv(999)}{suffix}")
    stale_path.parent.mkdir(parents=True)
    stale_path.write_text("{}\n")
    monkeypatch.setattr(
        supervisor,
        "_spawn",
        lambda _index: pytest.fail("stale scenario artifact dispatched a worker"),
    )

    with pytest.raises(ValueError, match="outside the current workload") as exc_info:
        supervisor.run(poll_seconds=0.01)
    assert str(stale_path) in str(exc_info.value)


def test_resume_rejects_orphan_sidecar_without_run_state(manifest, tmp_path):
    supervisor = make_supervisor(manifest, tmp_path)
    path = Path(f"{supervisor.scenario_csv(0)}.meta.json")
    path.parent.mkdir(parents=True)
    path.write_text("{}\n")

    with pytest.raises(ValueError, match="run_state.json"):
        supervisor.run(poll_seconds=0.01)


def test_spend_and_escalation_readers_ignore_artifacts_outside_workload(
    manifest, tmp_path
):
    supervisor = make_supervisor(manifest, tmp_path)
    write_current_worker_output(supervisor, 0, cost_per_scenario=2.0)
    upsert_spend_ledger(
        spend_ledger_path(supervisor.scenario_csv(0)),
        [
            {
                "call_key": "sync:expected",
                "total_cost_usd": 3.0,
                "escalated_from_budget_tokens": 256,
            }
        ],
    )
    stale_csv = supervisor.scenario_csv(999)
    pd.DataFrame({"total_cost_usd": [100.0]}).to_csv(stale_csv, index=False)
    upsert_spend_ledger(
        spend_ledger_path(stale_csv),
        [
            {
                "call_key": "sync:stale",
                "total_cost_usd": 200.0,
                "escalated_from_budget_tokens": 256,
            }
        ],
    )

    assert supervisor._spent_from_disk() == pytest.approx(3.0)
    assert supervisor._budget_escalation_count_from_disk() == 1


def test_failed_scenarios_retry_up_to_max_rounds(manifest, tmp_path, monkeypatch):
    supervisor = make_supervisor(manifest, tmp_path, max_rounds=3)
    stub_worker(supervisor, monkeypatch, fail_indices={4})
    state = supervisor.run(poll_seconds=0.01)
    assert len(state.completed) == N_SCENARIOS - 1
    assert "scenario_004" in state.failed
    assert state.failed["scenario_004"] == 3
    assert "incomplete" in state.stopped_reason
    heartbeat = json.loads((supervisor.run_dir / "run_state.json").read_text())
    assert heartbeat["spent_usd_incomplete"] is False


def test_budget_governor_stops_dispatching(manifest, tmp_path, monkeypatch):
    supervisor = make_supervisor(manifest, tmp_path, budget_usd=0.3, max_workers=1)
    stub_worker(supervisor, monkeypatch, cost_per_scenario=0.1)
    state = supervisor.run(poll_seconds=0.01)
    assert state.stopped_reason and state.stopped_reason.startswith("budget")
    assert len(state.completed) < N_SCENARIOS
    assert state.spent_usd >= 0.3 * BUDGET_STOP_FRACTION


def test_projection_warning_from_card_estimate(manifest, tmp_path, monkeypatch):
    supervisor = make_supervisor(manifest, tmp_path, budget_usd=100.0)
    monkeypatch.setattr(
        "policybench.supervisor.card_for",
        lambda _mid: type("Card", (), {"expected_cost_per_scenario_usd": 50.0})(),
    )
    assert supervisor.budget_allows_dispatch()
    assert "projected $300.00 exceeds budget $100.00" in supervisor.projection_warning


def test_adaptive_backoff_and_recovery(manifest, tmp_path):
    supervisor = make_supervisor(manifest, tmp_path, max_workers=6)
    supervisor.state.workers = 4
    for _ in range(ADAPTIVE_WINDOW):
        supervisor._record(ScenarioResult("s", 0, ok=False, timed_out=True))
    assert supervisor.state.workers < 4
    supervisor._recent.clear()
    supervisor.state.workers = 4
    for _ in range(ADAPTIVE_WINDOW):
        supervisor._record(ScenarioResult("s", 0, ok=True))
    assert supervisor.state.workers == 5


# A worker whose request timed out: eval_no_tools deletes the scenario CSV
# before re-raising, so only the log records the timeout.
TIMED_OUT_WORKER_LOG = "\n".join(
    [
        COST_MAP_FETCH_GATEWAY_TIMEOUT,
        REQUEST_TIMEOUT_LINES["retry after a stalled Responses request"],
        REQUEST_TIMEOUT_LINES["worker ERROR line after retries"],
        REQUEST_TIMEOUT_LINES["traceback of a stalled request"],
    ]
)


def write_worker_log(supervisor: Supervisor, index: int, text: str) -> None:
    log = supervisor.scenario_csv(index).with_suffix(".log")
    log.parent.mkdir(parents=True, exist_ok=True)
    log.write_text(text)


def test_collect_counts_a_timeout_whose_worker_left_no_csv(manifest, tmp_path):
    supervisor = make_supervisor(manifest, tmp_path)
    write_worker_log(supervisor, 0, TIMED_OUT_WORKER_LOG)
    assert not supervisor.scenario_csv(0).exists()
    result = supervisor._collect(0, started=0.0)
    assert result.ok is False
    assert result.timed_out is True


def test_collect_counts_a_timeout_beside_an_unreadable_csv(manifest, tmp_path):
    supervisor = make_supervisor(manifest, tmp_path)
    write_worker_log(supervisor, 0, TIMED_OUT_WORKER_LOG)
    supervisor.scenario_csv(0).write_text("")
    result = supervisor._collect(0, started=0.0)
    assert result.ok is False
    assert result.timed_out is True


def test_collect_ignores_a_failed_cost_map_fetch(manifest, tmp_path):
    supervisor = make_supervisor(manifest, tmp_path)
    write_current_worker_output(supervisor, 0)
    write_worker_log(supervisor, 0, COMPLETED_WORKER_LOG_AFTER_COST_MAP_TIMEOUT)
    result = supervisor._collect(0, started=0.0)
    assert result.ok is True
    assert result.timed_out is False


def test_collect_counts_a_retried_timeout_in_a_completed_worker(manifest, tmp_path):
    supervisor = make_supervisor(manifest, tmp_path)
    write_current_worker_output(supervisor, 0)
    write_worker_log(
        supervisor,
        0,
        REQUEST_TIMEOUT_LINES["retry after a stalled chat request"],
    )
    result = supervisor._collect(0, started=0.0)
    assert result.ok is True
    assert result.timed_out is True


def test_cost_map_fetch_failures_do_not_throttle_a_run(manifest, tmp_path, monkeypatch):
    supervisor = make_supervisor(manifest, tmp_path, max_workers=6)
    stub_worker(
        supervisor,
        monkeypatch,
        log_texts={
            index: COMPLETED_WORKER_LOG_AFTER_COST_MAP_TIMEOUT
            for index in range(N_SCENARIOS)
        },
    )
    state = supervisor.run(poll_seconds=0.01)
    assert len(state.completed) == N_SCENARIOS
    assert state.workers == DEFAULT_MAX_WORKERS


def test_timeouts_that_fail_scenarios_throttle_a_run(manifest, tmp_path, monkeypatch):
    supervisor = make_supervisor(manifest, tmp_path, max_workers=6)
    stub_worker(
        supervisor,
        monkeypatch,
        fail_indices=set(range(N_SCENARIOS)),
        log_texts={index: TIMED_OUT_WORKER_LOG for index in range(N_SCENARIOS)},
    )
    state = supervisor.run(poll_seconds=0.01)
    assert not state.completed
    assert state.workers == MIN_WORKERS


def test_concurrency_stays_in_bounds_and_only_timeouts_lower_it(manifest, tmp_path):
    """For random result streams: MIN_WORKERS <= workers <= max_workers, and
    a step down always follows a timed-out result."""
    rng = random.Random(20260928)
    for _ in range(200):
        max_workers = rng.randint(MIN_WORKERS, 8)
        supervisor = make_supervisor(manifest, tmp_path, max_workers=max_workers)
        timeout_share = rng.random()
        for _ in range(rng.randint(1, 40)):
            before = supervisor.state.workers
            timed_out = rng.random() < timeout_share
            supervisor._record(
                ScenarioResult("s", 0, ok=not timed_out, timed_out=timed_out)
            )
            after = supervisor.state.workers
            assert MIN_WORKERS <= after <= max(max_workers, before)
            if after < before:
                assert timed_out or any(
                    result.timed_out for result in supervisor._recent[-ADAPTIVE_WINDOW:]
                )
            if not any(result.timed_out for result in supervisor._recent):
                assert after >= before


def test_default_worker_cap(manifest, tmp_path):
    supervisor = make_supervisor(manifest, tmp_path, max_workers=12)
    assert supervisor.state.workers == DEFAULT_MAX_WORKERS
    assert supervisor.max_workers == 12


@pytest.mark.parametrize("refusal", ["fingerprint", "overwrite", "sidecar"])
def test_refused_resume_never_requests_credits(
    manifest, tmp_path, monkeypatch, refusal
):
    monkeypatch.setitem(MODELS, "test-model", "openrouter/example/model")
    lookup = Mock(side_effect=OSError("unexpected balance request"))
    monkeypatch.setattr("urllib.request.urlopen", lookup)
    initial = make_supervisor(manifest, tmp_path, env={"OPENROUTER_API_KEY": ""})
    if refusal == "fingerprint":
        initial.treatment_fingerprint["fingerprint_version"] = -1
        error = "fingerprint_version"
    elif refusal == "overwrite":
        initial.run_dir.mkdir()
        (initial.run_dir / "predictions.csv").write_text("previous results\n")
        error = "Refusing to overwrite"
    else:
        write_current_worker_output(initial, 0, write_metadata=False)
        error = "missing required"
    initial.write_heartbeat()

    resumed = make_supervisor(manifest, tmp_path, env={"OPENROUTER_API_KEY": "test"})
    monkeypatch.setattr(resumed, "_spawn", lambda _: pytest.fail("dispatched"))
    with pytest.raises(ValueError, match=error):
        resumed.run(poll_seconds=0)
    lookup.assert_not_called()


def test_resume_reads_credits_once_before_dispatch(manifest, tmp_path, monkeypatch):
    monkeypatch.setitem(MODELS, "test-model", "openrouter/example/model")
    lookup = Mock(
        side_effect=[
            BytesIO(b'{"data": {"total_usage": 10.0}}'),
            BytesIO(b'{"data": {"total_usage": 10.5}}'),
        ]
    )
    monkeypatch.setattr("urllib.request.urlopen", lookup)
    initial = make_supervisor(manifest, tmp_path, env={"OPENROUTER_API_KEY": ""})
    initial.state.spent_usd = 0.5
    initial.write_heartbeat()
    resumed = make_supervisor(
        manifest,
        tmp_path,
        max_workers=1,
        budget_usd=1,
        env={"OPENROUTER_API_KEY": "test"},
    )
    resumed.CREDITS_POLL_SECONDS = 86400
    lookup.assert_not_called()

    def spawn(index):
        assert index == 0
        lookup.assert_called_once()
        assert resumed.state.spent_usd == 0.5
        write_current_worker_output(resumed, index)
        resumed._credits_checked_at = float("-inf")
        return Mock(poll=lambda: 0)

    monkeypatch.setattr(resumed, "_spawn", spawn)
    state = resumed.run(poll_seconds=0)
    assert lookup.call_count == 2
    assert state.spent_usd == 1
    assert state.stopped_reason.startswith("budget")


def test_spend_prefers_credits_delta_over_disk(manifest, tmp_path, monkeypatch):
    usage = {"value": 100.0}
    monkeypatch.setattr(Supervisor, "_credits_usage", lambda self: usage["value"])
    supervisor = make_supervisor(manifest, tmp_path, max_rounds=0)
    supervisor.run(poll_seconds=0)
    assert supervisor._credits_baseline == 100.0
    # Replayed scenarios put stale cost on disk; the meter must ignore it.
    stub = tmp_path / "run" / "scenarios"
    stub.mkdir(parents=True)
    pd.DataFrame(
        {"scenario_id": ["scenario_000"], "prediction": [1.0], "total_cost_usd": [9.9]}
    ).to_csv(stub / "scenario_000.csv", index=False)
    usage["value"] = 100.5
    supervisor._credits_checked_at = float("-inf")
    assert supervisor._spent() == pytest.approx(0.5)


def test_openrouter_resume_keeps_prior_spend_offset(manifest, tmp_path, monkeypatch):
    usage = {"value": 100.0}
    monkeypatch.setitem(MODELS, "test-model", "openrouter/example/model")
    monkeypatch.setattr(Supervisor, "_credits_usage", lambda self: usage["value"])
    initial = make_supervisor(manifest, tmp_path, max_rounds=0)
    initial.state.spent_usd = 1.25
    initial.write_heartbeat()

    usage["value"] = 101.0
    resumed = make_supervisor(manifest, tmp_path, max_rounds=0)
    state = resumed.run(poll_seconds=0)
    assert state.spent_usd == pytest.approx(1.25)

    usage["value"] = 101.5
    resumed._credits_checked_at = float("-inf")
    assert resumed._spent() == pytest.approx(1.75)


def test_spend_falls_back_to_disk_without_credits(manifest, tmp_path, monkeypatch):
    monkeypatch.setattr(Supervisor, "_credits_usage", lambda self: None)
    supervisor = make_supervisor(manifest, tmp_path)
    stub = tmp_path / "run" / "scenarios"
    stub.mkdir(parents=True)
    pd.DataFrame(
        {"scenario_id": ["scenario_000"], "prediction": [1.0], "total_cost_usd": [0.7]}
    ).to_csv(stub / "scenario_000.csv", index=False)
    assert supervisor._spent() == pytest.approx(0.7)


def test_spend_prefers_scenario_ledger_over_matching_csv(
    manifest, tmp_path, monkeypatch
):
    monkeypatch.setattr(Supervisor, "_credits_usage", lambda self: None)
    supervisor = make_supervisor(manifest, tmp_path)
    scenario_path = supervisor.scenario_csv(0)
    scenario_path.parent.mkdir(parents=True)
    pd.DataFrame(
        {
            "scenario_id": ["scenario_000"],
            "prediction": [1.0],
            "total_cost_usd": [9.9],
        }
    ).to_csv(scenario_path, index=False)
    spend_ledger_path(scenario_path).write_text(
        "\nnot-json\n"
        + json.dumps(
            {
                "call_key": "sync:initial",
                "status": "parse_error",
                "total_cost_usd": 0.2,
            }
        )
        + "\n"
        + json.dumps(
            {
                "call_key": "sync:repair",
                "status": "ok",
                "total_cost_usd": 0.3,
            }
        )
        + "\n"
    )

    assert supervisor._spent() == pytest.approx(0.5)


def test_spend_falls_back_to_csv_when_ledger_has_no_valid_records(
    manifest, tmp_path, monkeypatch
):
    monkeypatch.setattr(Supervisor, "_credits_usage", lambda self: None)
    supervisor = make_supervisor(manifest, tmp_path)
    scenario_path = supervisor.scenario_csv(0)
    scenario_path.parent.mkdir(parents=True)
    pd.DataFrame(
        {
            "scenario_id": ["scenario_000"],
            "prediction": [1.0],
            "total_cost_usd": [0.7],
        }
    ).to_csv(scenario_path, index=False)
    spend_ledger_path(scenario_path).write_text("interrupted-json")

    assert supervisor._spent() == pytest.approx(0.7)


def test_spend_falls_back_to_csv_when_ledger_has_only_null_costs(
    manifest, tmp_path, monkeypatch
):
    monkeypatch.setattr(Supervisor, "_credits_usage", lambda self: None)
    supervisor = make_supervisor(manifest, tmp_path)
    scenario_path = supervisor.scenario_csv(0)
    scenario_path.parent.mkdir(parents=True)
    pd.DataFrame(
        {
            "scenario_id": ["scenario_000"],
            "prediction": [1.0],
            "total_cost_usd": [0.7],
        }
    ).to_csv(scenario_path, index=False)
    spend_ledger_path(scenario_path).write_text(
        json.dumps(
            {
                "call_key": "sync:pending",
                "status": "pending",
                "total_cost_usd": None,
            }
        )
        + "\n"
    )

    assert supervisor._spent() == pytest.approx(0.7)


def test_spend_includes_orphan_failed_scenario_ledger(manifest, tmp_path, monkeypatch):
    monkeypatch.setattr(Supervisor, "_credits_usage", lambda self: None)
    supervisor = make_supervisor(manifest, tmp_path)
    scenario_path = supervisor.scenario_csv(4)
    scenario_path.parent.mkdir(parents=True)
    spend_ledger_path(scenario_path).write_text(
        json.dumps(
            {
                "call_key": "sync:provider-error",
                "status": "provider_error",
                "total_cost_usd": 0.4,
            }
        )
        + "\n"
    )

    assert scenario_path.exists() is False
    assert supervisor._spent() == pytest.approx(0.4)


def test_non_openrouter_model_ignores_openrouter_account_meter(
    manifest, tmp_path, monkeypatch
):
    called = False

    def fail_if_called(*_args, **_kwargs):
        nonlocal called
        called = True
        raise AssertionError("OpenRouter meter should not be queried")

    monkeypatch.setattr("urllib.request.urlopen", fail_if_called)
    supervisor = Supervisor(
        model="gpt-5.6-sol",
        manifest=manifest,
        run_dir=tmp_path / "run",
        max_rounds=0,
        env={"OPENROUTER_API_KEY": "present-but-unrelated"},
    )
    supervisor.run(poll_seconds=0)

    assert supervisor._credits_baseline is None
    assert called is False


def test_supervisor_rejects_sensitivity_knobs_for_responses_models(
    manifest, tmp_path, monkeypatch
):
    """gpt-5 models run on the Responses transport, whose builders send the
    forced tool only; a knobbed run must fail before any request is sent
    rather than be fingerprinted as auto."""
    monkeypatch.setitem(MODELS, "test-model", "gpt-5.6-sol")
    make_supervisor(manifest, tmp_path)
    with pytest.raises(ValueError, match="Responses API"):
        make_supervisor(manifest, tmp_path, env={"POLICYBENCH_TOOL_CHOICE": "auto"})
    with pytest.raises(ValueError, match="POLICYBENCH_CONTRACT_OVERRIDE"):
        make_supervisor(
            manifest, tmp_path, env={"POLICYBENCH_CONTRACT_OVERRIDE": "json"}
        )


def test_run_cli_maps_sensitivity_knob_error_to_system_exit(
    manifest, tmp_path, monkeypatch
):
    from policybench.cli import main

    run_dir = tmp_path / "run"
    monkeypatch.setenv("POLICYBENCH_TOOL_CHOICE", "auto")
    monkeypatch.setattr(
        "sys.argv",
        [
            "policybench",
            "run",
            "--model",
            "gpt-5.6-sol",
            "--scenario-manifest",
            str(manifest),
            "--run-dir",
            str(run_dir),
        ],
    )

    with pytest.raises(SystemExit, match="Responses API"):
        main()

    assert not run_dir.exists()


# -- PolicyEngine provenance is computed once per run -------------------------


def _run_worker_in_process(supervisor, monkeypatch, output_path: Path) -> str:
    """Run the worker's eval path in-process and return its sidecar text."""

    def response(_scenario, variables, _model, **_kwargs):
        return {
            "predictions": dict.fromkeys(variables, 1.0),
            "explanations": dict.fromkeys(variables, "test explanation"),
            "raw_response": "test response",
        }

    monkeypatch.setattr("policybench.eval_no_tools.run_single_no_tools", response)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    run_no_tools_eval(
        scenarios=[supervisor.scenarios[0]],
        models={supervisor.model: supervisor.litellm_id},
        programs=PROGRAMS,
        output_path=str(output_path),
    )
    return Path(f"{output_path}.meta.json").read_text()


def _capture_worker_launches(monkeypatch) -> list:
    real_popen = subprocess.Popen
    launches = []

    def fake_popen(cmd, **kwargs):
        launches.append((cmd, kwargs["env"]))
        kwargs["stdout"].close()
        return real_popen(["true"])

    monkeypatch.setattr("policybench.supervisor.subprocess.Popen", fake_popen)
    return launches


def test_supervisor_drops_inherited_provenance_file(manifest, tmp_path, monkeypatch):
    monkeypatch.setenv(POLICYENGINE_PROVENANCE_ENV, str(tmp_path / "stale.json"))

    supervisor = make_supervisor(
        manifest,
        tmp_path,
        env={POLICYENGINE_PROVENANCE_ENV: str(tmp_path / "also-stale.json")},
    )

    assert POLICYENGINE_PROVENANCE_ENV not in supervisor.env


def test_run_writes_provenance_once_and_hands_it_to_every_worker(
    manifest, tmp_path, monkeypatch
):
    supervisor = make_supervisor(manifest, tmp_path, max_rounds=1)
    writes = []
    real_compute = Supervisor._compute_policyengine_provenance

    def counting_compute(self, path, countries, env):
        writes.append((path, countries, POLICYENGINE_PROVENANCE_ENV in env))
        return real_compute(self, path, countries, env)

    monkeypatch.setattr(
        Supervisor, "_compute_policyengine_provenance", counting_compute
    )
    launches = _capture_worker_launches(monkeypatch)
    supervisor.run(poll_seconds=0.01)

    path = (supervisor.run_dir / POLICYENGINE_PROVENANCE_FILENAME).resolve()
    assert writes == [(path, ["us"], False)]
    assert len(launches) == N_SCENARIOS
    assert all(cmd[3] == "eval-no-tools" for cmd, _ in launches)
    assert all(env[POLICYENGINE_PROVENANCE_ENV] == str(path) for _, env in launches)
    assert resolve_policyengine_bundles(
        {"us"}, env={POLICYENGINE_PROVENANCE_ENV: str(path)}
    ) == policyengine_bundles_for_countries({"us"})
    heartbeat = json.loads((supervisor.run_dir / "run_state.json").read_text())
    assert heartbeat["policyengine_provenance"] == str(path)
    assert heartbeat["policyengine_provenance_recomputed"] == 0


def test_run_leaves_workers_to_compute_when_the_file_is_unusable(
    manifest, tmp_path, monkeypatch
):
    supervisor = make_supervisor(manifest, tmp_path, max_rounds=1)
    monkeypatch.setattr(
        Supervisor,
        "_compute_policyengine_provenance",
        lambda self, path, countries, env: False,
    )
    launches = _capture_worker_launches(monkeypatch)
    supervisor.run(poll_seconds=0.01)

    assert launches
    assert all(POLICYENGINE_PROVENANCE_ENV not in env for _, env in launches)
    assert supervisor._policyengine_bundles is None
    heartbeat = json.loads((supervisor.run_dir / "run_state.json").read_text())
    assert heartbeat["policyengine_provenance"] is None


def test_mixed_country_run_leaves_workers_to_compute(manifest, tmp_path, monkeypatch):
    supervisor = make_supervisor(manifest, tmp_path)
    supervisor.scenarios[0].country = "uk"
    monkeypatch.setattr(
        Supervisor,
        "_compute_policyengine_provenance",
        lambda self, path, countries, env: pytest.fail("wrote mixed provenance"),
    )

    supervisor._write_policyengine_provenance()

    assert POLICYENGINE_PROVENANCE_ENV not in supervisor.env
    assert supervisor._policyengine_bundles is None


def test_failed_write_removes_an_earlier_provenance_file(
    manifest, tmp_path, monkeypatch
):
    supervisor = make_supervisor(manifest, tmp_path)
    stale = supervisor.run_dir / POLICYENGINE_PROVENANCE_FILENAME
    stale.parent.mkdir(parents=True)
    stale.write_text("{}")
    monkeypatch.setattr(
        Supervisor,
        "_compute_policyengine_provenance",
        lambda self, path, countries, env: False,
    )

    supervisor._write_policyengine_provenance()

    assert not stale.exists()
    assert POLICYENGINE_PROVENANCE_ENV not in supervisor.env


@pytest.mark.parametrize(
    "outcome,expected",
    [(0, True), (3, False), (1, False), ("timeout", False)],
)
def test_provenance_writer_runs_the_worker_python_with_a_timeout(
    manifest, tmp_path, monkeypatch, outcome, expected
):
    supervisor = make_supervisor(manifest, tmp_path, python="/worker/python")
    calls = []

    def fake_run(cmd, **kwargs):
        calls.append((cmd, kwargs))
        if outcome == "timeout":
            raise subprocess.TimeoutExpired(cmd, kwargs["timeout"])
        return subprocess.CompletedProcess(cmd, outcome)

    monkeypatch.setattr("policybench.supervisor.subprocess.run", fake_run)
    path = tmp_path / "provenance.json"

    assert REAL_COMPUTE_PROVENANCE(supervisor, path, ["us"], {"A": "1"}) is expected
    ((cmd, kwargs),) = calls
    assert cmd[:2] == ["/worker/python", "-c"]
    assert cmd[3:] == [str(path), "us"]
    assert kwargs["env"] == {"A": "1"}
    assert kwargs["timeout"] > 0


def test_supervisor_counts_workers_that_recomputed_provenance(
    manifest, tmp_path, monkeypatch
):
    supervisor = make_supervisor(manifest, tmp_path)
    stub_worker(supervisor, monkeypatch)
    stub_spawn = supervisor._spawn

    def spawn(index: int):
        process = stub_spawn(index)
        if index < 2:
            supervisor.scenario_csv(index).with_suffix(".log").write_text(
                f"{POLICYENGINE_PROVENANCE_NOT_REUSED} (/run/x.json): could not "
                "read it (FileNotFoundError); computing it in this process.\n"
            )
        return process

    monkeypatch.setattr(supervisor, "_spawn", spawn)
    state = supervisor.run(poll_seconds=0.01)

    assert state.policyengine_provenance_recomputed == 2
    assert not any(result.timed_out for result in supervisor._recent)
    heartbeat = json.loads((supervisor.run_dir / "run_state.json").read_text())
    assert heartbeat["policyengine_provenance_recomputed"] == 2


def test_worker_sidecar_is_byte_identical_with_the_provenance_file(
    manifest, tmp_path, monkeypatch
):
    supervisor = make_supervisor(manifest, tmp_path)
    monkeypatch.delenv(POLICYENGINE_PROVENANCE_ENV, raising=False)
    computed = _run_worker_in_process(
        supervisor, monkeypatch, tmp_path / "computed" / "scenario_000.csv"
    )

    supervisor._write_policyengine_provenance()
    with monkeypatch.context() as patch:
        patch.setenv(
            POLICYENGINE_PROVENANCE_ENV, supervisor.env[POLICYENGINE_PROVENANCE_ENV]
        )
        patch.setattr(
            "policybench.policyengine_runtime.policyengine_bundles_for_countries",
            lambda countries: pytest.fail("worker computed PolicyEngine provenance"),
        )
        from_file = _run_worker_in_process(
            supervisor, monkeypatch, supervisor.scenario_csv(0)
        )

    assert from_file == computed
    assert supervisor._scenario_complete(0)


def test_supervisor_checks_worker_provenance_against_its_own(
    manifest, tmp_path, monkeypatch
):
    supervisor = make_supervisor(manifest, tmp_path)
    supervisor._write_policyengine_provenance()
    path = Path(supervisor.env[POLICYENGINE_PROVENANCE_ENV])
    payload = json.loads(path.read_text())
    payload["policyengine_bundles"]["us"]["bundle_id"] = "tampered"
    path.write_text(json.dumps(payload))
    monkeypatch.setenv(POLICYENGINE_PROVENANCE_ENV, str(path))

    sidecar = _run_worker_in_process(
        supervisor, monkeypatch, supervisor.scenario_csv(0)
    )

    assert json.loads(sidecar)["policyengine_bundles"]["us"]["bundle_id"] == (
        "tampered"
    )
    with pytest.raises(ValueError, match="field 'policyengine_bundles'"):
        supervisor._scenario_complete(0)


# A sitecustomize for the end-to-end run. In every process it records which
# PolicyEngine modules are loaded at exit; in workers it also swaps the LLM
# transport in policybench.eval_no_tools for a local fake that returns a
# schema-valid forced-tool answer and records the modules loaded at each
# request. No network, no spend.
PROCESS_PROBE = textwrap.dedent(
    """
    import atexit
    import importlib.abc
    import importlib.machinery
    import json
    import os
    import sys

    HEAVY = {
        "policyengine",
        "policyengine_core",
        "policyengine_uk",
        "policyengine_us",
        "h5py",
    }
    requests = []


    def heavy_modules():
        return sorted(
            name for name in list(sys.modules) if name.split(".")[0] in HEAVY
        )


    def fake_completion(**kwargs):
        from types import SimpleNamespace

        import litellm

        requests.append(heavy_modules())
        function = kwargs["tools"][0]["function"]
        properties = function["parameters"]["properties"]
        if "outputs" in properties:
            arguments = {
                "outputs": {
                    variable: {"value": 1, "explanation": "so it is 1"}
                    for variable in properties["outputs"]["properties"]
                }
            }
        else:
            arguments = {variable: "so it is 1" for variable in properties}
        call = SimpleNamespace(
            function=SimpleNamespace(
                name=function["name"], arguments=json.dumps(arguments)
            )
        )
        message = SimpleNamespace(content=None, function_call=None, tool_calls=[call])
        return SimpleNamespace(
            choices=[SimpleNamespace(message=message, finish_reason="tool_calls")],
            usage=litellm.Usage(prompt_tokens=10, completion_tokens=5, total_tokens=15),
        )


    class PatchingLoader(importlib.abc.Loader):
        def __init__(self, inner):
            self.inner = inner

        def create_module(self, spec):
            return self.inner.create_module(spec)

        def exec_module(self, module):
            self.inner.exec_module(module)
            module.completion = fake_completion
            module.responses = fake_completion


    class Finder(importlib.abc.MetaPathFinder):
        def find_spec(self, fullname, path, target=None):
            if fullname != "policybench.eval_no_tools":
                return None
            spec = importlib.machinery.PathFinder.find_spec(fullname, path, target)
            spec.loader = PatchingLoader(spec.loader)
            return spec


    sys.meta_path.insert(0, Finder())


    @atexit.register
    def dump():
        record = {"argv": sys.argv, "requests": requests, "at_exit": heavy_modules()}
        directory = os.environ["POLICYBENCH_TEST_PROBE_DIR"]
        with open(os.path.join(directory, f"{os.getpid()}.json"), "w") as handle:
            json.dump(record, handle)
    """
)

# The pre-change worker behavior: a fresh interpreter computing provenance.
DIRECT_PROVENANCE = (
    "import json, sys\n"
    "from policybench.policyengine_runtime import policyengine_bundles_for_countries\n"
    "bundles = policyengine_bundles_for_countries({'us'})\n"
    "open(sys.argv[1], 'w').write(json.dumps(bundles))\n"
    "heavy = {'policyengine', 'policyengine_core', 'policyengine_uk',\n"
    "         'policyengine_us', 'h5py'}\n"
    "loaded = sorted(m for m in sys.modules if m.split('.')[0] in heavy)\n"
    "open(sys.argv[2], 'w').write(json.dumps(loaded))\n"
)
# A hooked process that imports PolicyEngine on purpose, so the probe is shown
# to detect it whether or not computing provenance needs PolicyEngine: with
# policyengine.py 6.x's bundle manifest it reads package metadata only.
PROBE_CONTROL = "import policyengine_core\n"


def test_supervised_run_keeps_policyengine_out_of_workers(tmp_path):
    """End to end through `policybench run` with real worker subprocesses.

    Only the one-shot provenance writer may import PolicyEngine, and it loads
    exactly what a fresh interpreter computing provenance directly loads; the
    supervisor and every worker never do. A control process shows the probe
    detects a PolicyEngine import. Each sidecar records exactly the bundles a
    fresh worker computing them itself would have recorded.
    """
    repo_root = Path(__file__).resolve().parents[1]
    scenarios = [
        Scenario(
            id=f"probe_{i}",
            state="CA",
            filing_status="single",
            adults=[Person(name="adult", age=35, employment_income=50_000)],
        )
        for i in range(2)
    ]
    manifest = tmp_path / "scenarios.csv"
    pd.DataFrame(
        {
            "scenario_id": [scenario.id for scenario in scenarios],
            "scenario_json": [
                json.dumps(scenario_to_dict(scenario)) for scenario in scenarios
            ],
        }
    ).to_csv(manifest, index=False)
    hook_dir = tmp_path / "probe_hook"
    hook_dir.mkdir()
    (hook_dir / "sitecustomize.py").write_text(PROCESS_PROBE)
    probe_dir = tmp_path / "probe_records"
    probe_dir.mkdir()
    base_env = {
        key: value
        for key, value in os.environ.items()
        if key != POLICYENGINE_PROVENANCE_ENV
    }
    base_env["PYTHONPATH"] = os.pathsep.join(
        [str(repo_root), *filter(None, [os.environ.get("PYTHONPATH")])]
    )
    direct_path = tmp_path / "direct_bundles.json"
    direct_loaded_path = tmp_path / "direct_loaded.json"
    direct = subprocess.Popen(
        [
            sys.executable,
            "-c",
            DIRECT_PROVENANCE,
            str(direct_path),
            str(direct_loaded_path),
        ],
        env=base_env,
        cwd=tmp_path,
    )
    run_dir = tmp_path / "run"
    run = subprocess.run(
        [
            sys.executable,
            "-m",
            "policybench.cli",
            "run",
            "--model",
            "claude-sonnet-4.6",
            "--scenario-manifest",
            str(manifest),
            "--run-dir",
            str(run_dir),
            "--max-workers",
            "2",
            "--max-rounds",
            "1",
        ],
        env={
            **base_env,
            "PYTHONPATH": os.pathsep.join([str(hook_dir), base_env["PYTHONPATH"]]),
            "POLICYBENCH_TEST_PROBE_DIR": str(probe_dir),
            "POLICYBENCH_CACHE_DIR": str(tmp_path / "cache"),
            "LITELLM_LOCAL_MODEL_COST_MAP": "True",
        },
        cwd=tmp_path,
        capture_output=True,
        text=True,
        timeout=900,
    )
    control = subprocess.run(
        [sys.executable, "-c", PROBE_CONTROL, "probe-control"],
        env={
            **base_env,
            "PYTHONPATH": os.pathsep.join([str(hook_dir), base_env["PYTHONPATH"]]),
            "POLICYBENCH_TEST_PROBE_DIR": str(probe_dir),
        },
        cwd=tmp_path,
        capture_output=True,
        text=True,
        timeout=900,
    )
    assert direct.wait(timeout=900) == 0
    assert run.returncode == 0, run.stdout + run.stderr
    assert control.returncode == 0, control.stdout + control.stderr

    records = [json.loads(path.read_text()) for path in probe_dir.glob("*.json")]
    supervisors = [r for r in records if r["argv"][1:2] == ["run"]]
    writers = [
        r
        for r in records
        if r["argv"][0] == "-c" and r["argv"][1:2] != ["probe-control"]
    ]
    controls = [r for r in records if r["argv"][1:2] == ["probe-control"]]
    workers = [r for r in records if "eval-no-tools" in r["argv"]]
    assert len(controls) == 1 and "policyengine_core" in controls[0]["at_exit"]
    assert len(supervisors) == 1 and supervisors[0]["at_exit"] == []
    direct_loaded = json.loads(direct_loaded_path.read_text())
    assert len(writers) == 1 and writers[0]["at_exit"] == direct_loaded
    assert len(workers) == 2
    for worker in workers:
        assert worker["requests"], "the worker never reached its LLM request"
        assert all(loaded == [] for loaded in worker["requests"])
        assert worker["at_exit"] == []

    direct_bundles = json.loads(direct_path.read_text())
    for index in range(2):
        sidecar = json.loads(
            (run_dir / "scenarios" / f"scenario_{index:03d}.csv.meta.json").read_text()
        )
        assert sidecar["policyengine_bundles"] == direct_bundles
    heartbeat = json.loads((run_dir / "run_state.json").read_text())
    assert heartbeat["completed"] == 2
    assert heartbeat["policyengine_provenance"] == str(
        (run_dir / POLICYENGINE_PROVENANCE_FILENAME).resolve()
    )
    assert heartbeat["policyengine_provenance_recomputed"] == 0


@pytest.fixture
def uk_manifest(tmp_path: Path) -> Path:
    path = tmp_path / "uk_scenarios.csv"
    scenarios = [
        Scenario(
            id=f"scenario_{i:03d}",
            country="uk",
            state="WALES",
            filing_status=None,
            adults=[Person(name="adult1", age=35, employment_income=20_000)],
            source_dataset="uk_calibrated_transfer_2025",
        )
        for i in range(N_SCENARIOS)
    ]
    pd.DataFrame(
        {
            "scenario_id": [scenario.id for scenario in scenarios],
            "scenario_json": [
                json.dumps(scenario_to_dict(scenario)) for scenario in scenarios
            ],
        }
    ).to_csv(path, index=False)
    return path


def test_uk_workers_request_the_uk_country_and_output_set(
    uk_manifest, tmp_path, monkeypatch
):
    supervisor = make_supervisor(uk_manifest, tmp_path)
    launched = []

    class FakePopen:
        def __init__(self, cmd, **kwargs):
            launched.append(cmd)

    monkeypatch.setattr(subprocess, "Popen", FakePopen)
    supervisor._spawn(0)

    (cmd,) = launched
    assert cmd[cmd.index("--country") + 1] == "uk"
    assert supervisor._expected_outputs_for_scenario(0) == get_programs("uk")
    assert supervisor.initial_request_variables == get_programs("uk")
    assert (
        supervisor.workload["output_set_sha256"]
        == hashlib.sha256(
            "\n".join(sorted(get_programs("uk"))).encode("utf-8")
        ).hexdigest()
    )


def test_workers_request_a_named_output_set(uk_manifest, tmp_path, monkeypatch):
    supervisor = make_supervisor(uk_manifest, tmp_path, program_set="uk_audit")
    launched = []

    class FakePopen:
        def __init__(self, cmd, **kwargs):
            launched.append(cmd)

    monkeypatch.setattr(subprocess, "Popen", FakePopen)
    supervisor._spawn(0)

    (cmd,) = launched
    assert cmd[cmd.index("--program-set") + 1] == "uk_audit"
    audit = get_programs("uk", "uk_audit")
    assert supervisor._expected_outputs_for_scenario(0) == audit
    assert supervisor.initial_request_variables == audit
    assert (
        supervisor.workload["output_set_sha256"]
        == hashlib.sha256("\n".join(sorted(audit)).encode("utf-8")).hexdigest()
    )


def test_default_output_set_adds_no_worker_flag(uk_manifest, tmp_path, monkeypatch):
    supervisor = make_supervisor(uk_manifest, tmp_path)
    launched = []

    class FakePopen:
        def __init__(self, cmd, **kwargs):
            launched.append(cmd)

    monkeypatch.setattr(subprocess, "Popen", FakePopen)
    supervisor._spawn(0)
    assert "--program-set" not in launched[0]


def test_us_workload_fingerprint_is_unchanged_by_country_awareness(manifest, tmp_path):
    supervisor = make_supervisor(manifest, tmp_path)
    assert (
        supervisor.workload["output_set_sha256"]
        == hashlib.sha256("\n".join(sorted(PROGRAMS)).encode("utf-8")).hexdigest()
    )


@pytest.mark.parametrize(
    "exit_code,error", [(1, None), (-9, None), (0, "RateLimitError")]
)
def test_bad_worker_output_stays_pending_on_resume(
    manifest, tmp_path, monkeypatch, exit_code, error
):
    from unittest.mock import Mock

    supervisor = make_supervisor(manifest, tmp_path, max_rounds=2)

    def spawn(index):
        path, _ = write_current_worker_output(supervisor, index)
        if error and index == 0:
            frame = pd.read_csv(path)
            frame["error"] = [error] + [""] * (len(frame) - 1)
            frame.to_csv(path, index=False)
        return Mock(poll=lambda: exit_code if index == 0 else 0)

    monkeypatch.setattr(supervisor, "_spawn", spawn)
    state = supervisor.run(poll_seconds=0)
    assert state.failed == {"scenario_000": 2}
    assert state.completed == supervisor.scenario_ids[1:]
    assert state.stopped_reason and "incomplete" in state.stopped_reason
    assert not (supervisor.run_dir / "predictions.csv").exists()
    assert state.spent_usd == pytest.approx(N_SCENARIOS * 0.1)

    resumed = make_supervisor(manifest, tmp_path)
    assert resumed.pending_indices() == [0]
    stub_worker(resumed, monkeypatch)
    assert resumed.run(poll_seconds=0).stopped_reason is None
    combined = pd.read_csv(resumed.run_dir / "predictions.csv")
    assert combined.scenario_id.nunique() == N_SCENARIOS
    assert combined.error.isna().all()


def test_combine_excludes_infrastructure_errors_but_keeps_model_misses(
    manifest, tmp_path
):
    supervisor = make_supervisor(manifest, tmp_path)
    for index, error in enumerate(["AuthenticationError", "invalid model answer"]):
        path, _ = write_current_worker_output(supervisor, index)
        frame = pd.read_csv(path)
        frame["error"] = error
        frame["prediction"] = None
        frame.to_csv(path, index=False)
    assert supervisor.pending_indices() == [0, 2, 3, 4, 5]
    assert set(pd.read_csv(supervisor.combine()).scenario_id) == {"scenario_001"}


@pytest.mark.parametrize("bad_poll", [OSError("offline"), None, float("nan")])
def test_failed_credits_poll_closes_gate_until_recovery(
    manifest, tmp_path, monkeypatch, bad_poll
):
    from unittest.mock import Mock

    poll = Mock(side_effect=[100.0, 100.25, bad_poll, 101.0])
    monkeypatch.setattr(Supervisor, "_credits_usage", poll)
    supervisor = make_supervisor(manifest, tmp_path, budget_usd=1.0)
    supervisor._refresh_credits()
    supervisor._credits_checked_at = float("-inf")
    assert supervisor.budget_allows_dispatch()
    supervisor._credits_checked_at = float("-inf")
    assert not supervisor.budget_allows_dispatch()
    assert supervisor.state.stopped_reason is None
    assert not supervisor.budget_allows_dispatch()
    assert poll.call_count == 3
    supervisor.write_heartbeat()
    heartbeat = json.loads((supervisor.run_dir / "run_state.json").read_text())
    assert heartbeat["spent_usd"] == 0.25
    assert heartbeat["spent_usd_stale"] is True

    supervisor._credits_checked_at = float("-inf")
    assert not supervisor.budget_allows_dispatch()
    assert supervisor.state.stopped_reason.startswith("budget")
    assert supervisor.state.spent_usd == 1.0
    supervisor.write_heartbeat()
    heartbeat = json.loads((supervisor.run_dir / "run_state.json").read_text())
    assert heartbeat["spent_usd_stale"] is False


def test_initial_poll_failure_waits_without_using_a_retry_round(
    manifest, tmp_path, monkeypatch
):
    from unittest.mock import Mock

    poll = Mock(side_effect=[OSError("offline"), 10.0])
    monkeypatch.setattr(Supervisor, "_credits_usage", poll)
    supervisor = make_supervisor(manifest, tmp_path, budget_usd=1.0, max_rounds=1)
    waited = []

    def wait(_seconds):
        assert poll.call_count <= 2
        if poll.call_count == 1:
            assert not waited
            heartbeat = json.loads((supervisor.run_dir / "run_state.json").read_text())
            waited.append(heartbeat["spent_usd_stale"])
            supervisor._credits_checked_at = float("-inf")

    def checked_spawn(index):
        assert poll.call_count == 2
        write_current_worker_output(supervisor, index)
        return Mock(poll=lambda: 0)

    monkeypatch.setattr("policybench.supervisor.time.sleep", wait)
    monkeypatch.setattr(supervisor, "_spawn", checked_spawn)
    state = supervisor.run(poll_seconds=0)
    assert waited == [True]
    heartbeat = json.loads((supervisor.run_dir / "run_state.json").read_text())
    assert heartbeat["spent_usd_incomplete"] is False
    assert len(state.completed) == N_SCENARIOS
    assert state.stopped_reason is None


def test_uncapped_run_reports_stale_spend_without_waiting(
    manifest, tmp_path, monkeypatch
):
    from unittest.mock import Mock

    poll = Mock(side_effect=OSError("offline"))
    monkeypatch.setattr(Supervisor, "_credits_usage", poll)
    supervisor = make_supervisor(manifest, tmp_path, budget_usd=None)
    stub_worker(supervisor, monkeypatch)
    state = supervisor.run(poll_seconds=0)
    assert len(state.completed) == N_SCENARIOS
    assert state.stopped_reason is None
    heartbeat = json.loads((supervisor.run_dir / "run_state.json").read_text())
    assert heartbeat["spent_usd_stale"] is True


@pytest.mark.parametrize("recovers", [False, True])
def test_resume_after_stale_poll(manifest, tmp_path, monkeypatch, recovers):
    from unittest.mock import Mock

    readings = [10.0, OSError("offline")]
    if recovers:
        readings.append(10.5)
    poll = Mock(side_effect=readings)
    monkeypatch.setattr(Supervisor, "_credits_usage", poll)
    supervisor = make_supervisor(manifest, tmp_path, budget_usd=None, max_workers=1)
    supervisor.CREDITS_POLL_SECONDS = 86400

    def spawn(index):
        if index == 0 or (index == 1 and recovers):
            supervisor._credits_checked_at = float("-inf")
        write_current_worker_output(supervisor, index)
        return Mock(poll=lambda: 0)

    monkeypatch.setattr(supervisor, "_spawn", spawn)
    state = supervisor.run(poll_seconds=0)
    assert len(state.completed) == N_SCENARIOS
    assert poll.call_count == len(readings)
    path = supervisor.run_dir / "run_state.json"
    heartbeat = json.loads(path.read_text())
    assert heartbeat["spent_usd_stale"] is not recovers
    assert heartbeat["spent_usd_incomplete"] is not recovers

    monkeypatch.setattr(Supervisor, "_credits_usage", lambda self: 11.0)
    capped = make_supervisor(manifest, tmp_path, budget_usd=1.0)
    if recovers:
        assert capped.run(poll_seconds=0).spent_usd == pytest.approx(0.5)
    else:
        before = path.read_bytes()
        with pytest.raises(ValueError, match="prior spend is incomplete"):
            capped.run(poll_seconds=0)
        assert path.read_bytes() == before


def test_interrupt_after_stale_dispatch_blocks_capped_resume(
    manifest, tmp_path, monkeypatch
):
    from unittest.mock import Mock

    poll = Mock(side_effect=[10.0, OSError("offline")])
    monkeypatch.setattr(Supervisor, "_credits_usage", poll)
    supervisor = make_supervisor(manifest, tmp_path, budget_usd=1.0, max_workers=1)
    supervisor.CREDITS_POLL_SECONDS = 86400
    path = supervisor.run_dir / "run_state.json"

    def spawn(index):
        assert index == 0
        write_current_worker_output(supervisor, index)
        supervisor._credits_checked_at = float("-inf")
        return Mock(poll=lambda: 0)

    def interrupt(_seconds):
        if poll.call_count == 2:
            assert json.loads(path.read_text())["spent_usd_incomplete"] is True
            raise KeyboardInterrupt

    monkeypatch.setattr(supervisor, "_spawn", spawn)
    monkeypatch.setattr("policybench.supervisor.time.sleep", interrupt)
    with pytest.raises(KeyboardInterrupt):
        supervisor.run(poll_seconds=0)
    before = path.read_bytes()
    monkeypatch.setattr(Supervisor, "_credits_usage", lambda self: 11.0)
    resumed = make_supervisor(manifest, tmp_path, budget_usd=1.0)
    with pytest.raises(ValueError, match="prior spend is incomplete"):
        resumed.run(poll_seconds=0)
    assert path.read_bytes() == before


def test_late_baseline_cannot_clear_missing_spend(manifest, tmp_path, monkeypatch):
    from unittest.mock import Mock

    poll = Mock(side_effect=[OSError("offline"), 10.0])
    monkeypatch.setattr(Supervisor, "_credits_usage", poll)
    supervisor = make_supervisor(manifest, tmp_path, budget_usd=None, max_workers=1)
    path = supervisor.run_dir / "run_state.json"

    def spawn(index):
        if index == 0:
            assert poll.call_count == 1
            assert json.loads(path.read_text())["spent_usd_incomplete"] is True
            supervisor._credits_checked_at = float("-inf")
        write_current_worker_output(supervisor, index)
        return Mock(poll=lambda: 0)

    monkeypatch.setattr(supervisor, "_spawn", spawn)
    state = supervisor.run(poll_seconds=0)
    assert state.stopped_reason is None
    assert poll.call_count == 2
    assert supervisor._credits_baseline == 10.0
    assert supervisor.spent_usd_stale
    assert json.loads(path.read_text())["spent_usd_stale"] is True

    monkeypatch.setattr(Supervisor, "_credits_usage", lambda self: 11.0)
    resumed = make_supervisor(manifest, tmp_path, budget_usd=None)
    resumed.run(poll_seconds=0)
    assert resumed.spent_usd_stale
    before = path.read_bytes()
    capped = make_supervisor(manifest, tmp_path, budget_usd=1.0)
    with pytest.raises(ValueError, match="prior spend is incomplete"):
        capped.run(poll_seconds=0)
    assert path.read_bytes() == before


def test_capped_run_stops_after_repeated_failed_polls(manifest, tmp_path, monkeypatch):
    from unittest.mock import Mock

    poll = Mock(side_effect=OSError("offline"))
    monkeypatch.setattr(Supervisor, "_credits_usage", poll)
    supervisor = make_supervisor(manifest, tmp_path, budget_usd=1)
    monkeypatch.setattr(supervisor, "_spawn", lambda _: pytest.fail("dispatched"))

    def advance(_seconds):
        assert poll.call_count < supervisor.MAX_CREDITS_FAILURES
        supervisor._credits_checked_at = float("-inf")

    monkeypatch.setattr("policybench.supervisor.time.sleep", advance)
    state = supervisor.run(poll_seconds=0)
    assert poll.call_count == supervisor.MAX_CREDITS_FAILURES
    heartbeat = json.loads((supervisor.run_dir / "run_state.json").read_text())
    assert heartbeat["spent_usd_incomplete"] is False
    assert state.stopped_reason.startswith("stale spend")
    assert not (supervisor.run_dir / "predictions.csv").exists()


def test_budget_stop_survives_a_stale_meter(manifest, tmp_path):
    supervisor = make_supervisor(manifest, tmp_path, budget_usd=1)
    supervisor.state.spent_usd = 1.0
    assert not supervisor.budget_allows_dispatch()
    reason = supervisor.state.stopped_reason
    assert reason.startswith("budget")
    supervisor._credits_stale = True
    supervisor._credits_failures = supervisor.MAX_CREDITS_FAILURES
    assert not supervisor.budget_allows_dispatch()
    assert supervisor.state.stopped_reason == reason


def test_bad_sidecar_drains_workers_before_raising(manifest, tmp_path, monkeypatch):
    from unittest.mock import Mock

    supervisor = make_supervisor(manifest, tmp_path, max_workers=2)
    spawned = []
    sibling = Mock()
    sibling.poll.side_effect = [None, 0]

    def spawn(index):
        spawned.append(index)
        assert index in (0, 1)
        _, metadata = write_current_worker_output(supervisor, index)
        if index == 0:
            metadata.write_text("{}")
            return Mock(poll=lambda: 0)
        return sibling

    monkeypatch.setattr(supervisor, "_spawn", spawn)
    with pytest.raises(ValueError):
        supervisor.run(poll_seconds=0)
    assert spawned == [0, 1]
    assert sibling.poll.call_count == 2
    assert supervisor.state.stopped_reason == "invalid worker output"
    assert not (supervisor.run_dir / "predictions.csv").exists()


def test_aggregate_requires_explicit_overwrite(manifest, tmp_path, monkeypatch):
    supervisor = make_supervisor(manifest, tmp_path)
    output = supervisor.run_dir / "predictions.csv"
    output.parent.mkdir()
    output.write_bytes(b"finished run\n")
    monkeypatch.setattr(
        supervisor, "_spawn", lambda _: pytest.fail("unexpected worker")
    )
    with pytest.raises(ValueError, match="predictions.csv"):
        supervisor.run(poll_seconds=0)
    assert not (supervisor.run_dir / "run_state.json").exists()
    write_current_worker_output(supervisor, 0)
    with pytest.raises(ValueError, match="predictions.csv"):
        supervisor.combine()
    assert output.read_bytes() == b"finished run\n"
    assert supervisor.combine(overwrite=True) == output
    assert set(pd.read_csv(output).scenario_id) == {"scenario_000"}


def test_supervisor_budget_parser_accepts_only_finite_positive_amounts():
    import argparse

    from hypothesis import example, given, settings
    from hypothesis import strategies as st

    from policybench.supervisor import parse_budget_usd

    parser = argparse.ArgumentParser(exit_on_error=False)
    parser.add_argument("--budget-usd", type=parse_budget_usd)
    assert parser.parse_args([]).budget_usd is None

    @settings(max_examples=50, derandomize=True)
    @given(st.floats())
    @example(float("nan"))
    @example(float("inf"))
    @example(-1.0)
    @example(0.0)
    def check(amount):
        args = [f"--budget-usd={amount}"]
        if 0 < amount < float("inf"):
            assert parser.parse_args(args).budget_usd == amount
        else:
            with pytest.raises(argparse.ArgumentError):
                parser.parse_args(args)

    check()
