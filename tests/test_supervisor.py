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
from pathlib import Path
from types import SimpleNamespace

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
from policybench.scenarios import Person, Scenario, scenario_to_dict
from policybench.spend_ledger import (
    LEDGER_CALL_KEYS_COLUMN,
    read_spend_ledger,
    replace_spend_ledger,
    serialize_ledger_call_keys,
    spend_ledger_path,
    upsert_spend_ledger,
)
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
            programs=PROGRAMS,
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


@pytest.mark.parametrize("mismatch", ["fingerprint", "sidecar"])
def test_refused_openrouter_resume_never_requests_credits(
    manifest, tmp_path, monkeypatch, mismatch
):
    requests = []

    def intercept(request, **_kwargs):
        requests.append(request.full_url)
        raise AssertionError("refused resume queried OpenRouter credits")

    monkeypatch.setattr("urllib.request.urlopen", intercept)
    monkeypatch.setitem(MODELS, "test-model", "openrouter/example/model")
    initial = make_supervisor(manifest, tmp_path, env={"OPENROUTER_API_KEY": ""})
    if mismatch == "fingerprint":
        initial.treatment_fingerprint["fingerprint_version"] = -1
        error = "fingerprint_version"
    else:
        write_current_worker_output(initial, 0, write_metadata=False)
        error = "missing required"
    initial.write_heartbeat()

    resumed = make_supervisor(
        manifest, tmp_path, max_rounds=0, env={"OPENROUTER_API_KEY": "test-key"}
    )
    with pytest.raises(ValueError, match=error):
        resumed.run()

    assert requests == []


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


@pytest.mark.parametrize(
    "missing_column",
    [column for column in NO_TOOLS_RESULT_COLUMNS if column != LEDGER_CALL_KEYS_COLUMN],
)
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
    "dropped",
    [
        [LEDGER_CALL_KEYS_COLUMN],
        [LEDGER_CALL_KEYS_COLUMN, *NO_TOOLS_CALL_PROVENANCE_COLUMNS],
    ],
)
def test_scenario_written_before_ledger_call_keys_is_still_complete(
    manifest, tmp_path, dropped
):
    supervisor = make_supervisor(manifest, tmp_path)
    path, _ = write_current_worker_output(supervisor, 0)
    pd.read_csv(path).drop(columns=dropped).to_csv(path, index=False)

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


def test_budget_governor_stops_dispatching(manifest, tmp_path, monkeypatch):
    supervisor = make_supervisor(manifest, tmp_path, budget_usd=0.3, max_workers=1)
    stub_worker(supervisor, monkeypatch, cost_per_scenario=0.1)
    state = supervisor.run(poll_seconds=0.01)
    assert state.stopped_reason and state.stopped_reason.startswith("budget")
    assert len(state.completed) < N_SCENARIOS
    assert state.spent_usd >= 0.3 * BUDGET_STOP_FRACTION


@pytest.mark.parametrize("source", ["csv", "ledger"])
def test_budget_governor_prices_unrecorded_cost_with_override(
    manifest, tmp_path, monkeypatch, source
):
    supervisor = Supervisor(
        model="gemini-3.6-flash",
        manifest=manifest,
        run_dir=tmp_path / "run",
        budget_usd=0.30,
        max_workers=1,
    )
    path, _ = write_current_worker_output(supervisor, 0)
    frame = pd.read_csv(path)
    frame["total_cost_usd"] = None
    if source == "csv":
        frame["prompt_tokens"] = 100_000 / len(frame)
        frame["completion_tokens"] = 20_000 / len(frame)
    else:
        frame["prompt_tokens"] = None
        frame["completion_tokens"] = None
    frame["live_calls"] = 1
    frame["cache_hit_calls"] = 0
    if source == "ledger":
        upsert_spend_ledger(
            spend_ledger_path(path),
            [
                {
                    "call_key": "sync:initial",
                    "prompt_tokens": 100_000,
                    "completion_tokens": 20_000,
                }
            ],
        )
    frame.to_csv(path, index=False)
    supervisor.write_heartbeat()
    monkeypatch.setattr(
        supervisor,
        "_spawn",
        lambda _index: pytest.fail("dispatched despite the exhausted budget"),
    )

    state = supervisor.run(poll_seconds=0)

    assert state.spent_usd == pytest.approx(0.30)
    assert state.stopped_reason and state.stopped_reason.startswith("budget")
    assert state.projected_total_usd() == pytest.approx(0.30 * N_SCENARIOS)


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


@pytest.mark.parametrize("recorded_cost", [0.0, 0.7])
@pytest.mark.parametrize("same_csv", [False, True])
def test_spend_override_preserves_recorded_csv_cost(
    manifest, tmp_path, monkeypatch, recorded_cost, same_csv
):
    monkeypatch.setitem(MODELS, "test-model", "gemini/gemini-3.6-flash")
    supervisor = make_supervisor(manifest, tmp_path)
    path = supervisor.scenario_csv(0)
    path.parent.mkdir(parents=True)
    rows = pd.DataFrame(
        {
            "total_cost_usd": [recorded_cost, None],
            "prompt_tokens": 100_000,
            "completion_tokens": 20_000,
            "live_calls": 1,
            "cache_hit_calls": 0,
        }
    )
    if same_csv:
        rows.to_csv(path, index=False)
    else:
        rows.iloc[:1].to_csv(path, index=False)
        rows.iloc[1:].to_csv(supervisor.scenario_csv(1), index=False)

    assert supervisor._spent() == pytest.approx(recorded_cost + 0.30)


@pytest.mark.parametrize(("cache_hit", "recorded_cost"), [(True, 0.0), (False, 0.01)])
def test_spend_override_prices_only_unrecorded_ledger_calls(
    manifest, tmp_path, monkeypatch, cache_hit, recorded_cost
):
    monkeypatch.setitem(MODELS, "test-model", "gemini/gemini-3.6-flash")
    supervisor = make_supervisor(manifest, tmp_path)
    path = supervisor.scenario_csv(0)
    path.parent.mkdir(parents=True)
    # The CSV may retain the replay's original charge.
    pd.DataFrame({"total_cost_usd": [0.30 if cache_hit else recorded_cost]}).to_csv(
        path, index=False
    )
    usage = {"prompt_tokens": 100_000, "completion_tokens": 20_000}
    ledger = spend_ledger_path(path)
    upsert_spend_ledger(
        ledger,
        [
            {
                "call_key": "sync:recorded",
                "cache_hit": cache_hit,
                "total_cost_usd": recorded_cost,
                **usage,
            }
        ],
    )
    assert supervisor._spent() == pytest.approx(recorded_cost)

    upsert_spend_ledger(
        ledger, [{"call_key": "sync:unpriced", "cache_hit": False, **usage}]
    )
    assert supervisor._spent() == pytest.approx(recorded_cost + 0.30)


@pytest.mark.parametrize(
    "provenance",
    [
        pytest.param({"live_calls": 0, "cache_hit_calls": 0}, id="no-live"),
        pytest.param({"live_calls": 0, "cache_hit_calls": 1}, id="replay-only"),
        pytest.param({"live_calls": None, "cache_hit_calls": 0}, id="blank-live"),
        pytest.param({"cache_hit_calls": 0}, id="missing-live"),
        pytest.param({"live_calls": 1, "cache_hit_calls": None}, id="blank-replays"),
        pytest.param({"live_calls": 1}, id="missing-replays"),
        pytest.param({"live_calls": 1, "cache_hit_calls": 1}, id="mixed"),
    ],
)
def test_spend_override_requires_live_only_csv_provenance(
    manifest, tmp_path, monkeypatch, provenance
):
    monkeypatch.setitem(MODELS, "test-model", "gemini/gemini-3.6-flash")
    supervisor = make_supervisor(manifest, tmp_path)
    path = supervisor.scenario_csv(0)
    path.parent.mkdir(parents=True)
    pd.DataFrame(
        [{"prompt_tokens": 200_000, "completion_tokens": 40_000, **provenance}]
    ).to_csv(path, index=False)

    assert supervisor._spent() == 0.0


@pytest.mark.parametrize("recorded_cost", [0.0, 0.7])
def test_recorded_csv_without_response_id_preserves_unpriced_ledger_estimate(
    manifest, tmp_path, monkeypatch, recorded_cost
):
    monkeypatch.setitem(MODELS, "test-model", "gemini/gemini-3.6-flash")
    supervisor = make_supervisor(manifest, tmp_path, budget_usd=0.60, max_workers=1)
    path = supervisor.scenario_csv(0)
    path.parent.mkdir(parents=True)
    pd.DataFrame(
        [
            {
                "total_cost_usd": recorded_cost,
                "prompt_tokens": 100_000,
                "completion_tokens": 20_000,
                "live_calls": 1,
                "cache_hit_calls": 0,
            }
        ]
    ).to_csv(path, index=False)
    upsert_spend_ledger(
        spend_ledger_path(path),
        [
            {
                "call_key": "sync:unpriced",
                "cache_hit": False,
                "prompt_tokens": 100_000,
                "completion_tokens": 20_000,
            }
        ],
    )

    assert supervisor._spent() == pytest.approx(recorded_cost + 0.30)
    if recorded_cost + 0.30 >= 0.60 * BUDGET_STOP_FRACTION:
        supervisor.state.spent_usd = supervisor._spent()
        assert not supervisor.budget_allows_dispatch()


def test_recorded_live_csv_preserves_unpriced_estimate_with_ledger_replay(
    manifest, tmp_path, monkeypatch
):
    monkeypatch.setitem(MODELS, "test-model", "gemini/gemini-3.6-flash")
    supervisor = make_supervisor(manifest, tmp_path, budget_usd=0.60, max_workers=1)
    path = supervisor.scenario_csv(0)
    path.parent.mkdir(parents=True)
    pd.DataFrame(
        [
            {
                "total_cost_usd": 0.70,
                "prompt_tokens": 100_000,
                "completion_tokens": 20_000,
                "live_calls": 1,
                "cache_hit_calls": 0,
            }
        ]
    ).to_csv(path, index=False)
    upsert_spend_ledger(
        spend_ledger_path(path),
        [
            {
                "call_key": "sync:earlier-replay",
                "cache_hit": True,
                "total_cost_usd": 0.0,
            },
            {
                "call_key": "sync:unpriced-live",
                "cache_hit": False,
                "prompt_tokens": 100_000,
                "completion_tokens": 20_000,
            },
        ],
    )

    assert supervisor._spent() == pytest.approx(1.00)
    supervisor.state.spent_usd = supervisor._spent()
    assert not supervisor.budget_allows_dispatch()


def test_recorded_live_csv_preserves_disjoint_earlier_ledger_estimate(
    manifest, tmp_path, monkeypatch
):
    monkeypatch.setitem(MODELS, "test-model", "gemini/gemini-3.6-flash")
    supervisor = make_supervisor(manifest, tmp_path, budget_usd=0.30, max_workers=1)
    path = supervisor.scenario_csv(0)
    path.parent.mkdir(parents=True)
    pd.DataFrame(
        [
            {
                "total_cost_usd": 0.10,
                "prompt_tokens": 50_000,
                "completion_tokens": 10_000,
                "live_calls": 1,
                "cache_hit_calls": 0,
                "request_started_at": 200.0,
                "request_completed_at": 205.0,
            }
        ]
    ).to_csv(path, index=False)
    upsert_spend_ledger(
        spend_ledger_path(path),
        [
            {
                "call_key": "sync:earlier-attempt",
                "cache_hit": False,
                "prompt_tokens": 100_000,
                "completion_tokens": 20_000,
                "request_started_at": 100.0,
                "request_completed_at": 105.0,
            }
        ],
    )

    assert supervisor._spent() == pytest.approx(0.40)
    supervisor.state.spent_usd = supervisor._spent()
    assert not supervisor.budget_allows_dispatch()


def test_mixed_csv_charge_does_not_displace_unpriced_ledger_estimate(
    manifest, tmp_path, monkeypatch
):
    monkeypatch.setitem(MODELS, "test-model", "gemini/gemini-3.6-flash")
    supervisor = make_supervisor(manifest, tmp_path, budget_usd=0.60, max_workers=1)
    path = supervisor.scenario_csv(0)
    path.parent.mkdir(parents=True)
    pd.DataFrame(
        [
            {
                "total_cost_usd": 0.90,
                "prompt_tokens": 100_000,
                "completion_tokens": 20_000,
                "live_calls": 1,
                "cache_hit_calls": 1,
            }
        ]
    ).to_csv(path, index=False)
    upsert_spend_ledger(
        spend_ledger_path(path),
        [
            {
                "call_key": "sync:unpriced-live",
                "cache_hit": False,
                "prompt_tokens": 100_000,
                "completion_tokens": 20_000,
            }
        ],
    )

    assert supervisor._spent() == pytest.approx(0.30)
    supervisor.state.spent_usd = supervisor._spent()
    assert supervisor.budget_allows_dispatch()


def test_recorded_live_csv_preserves_all_unmatched_ledger_estimates(
    manifest, tmp_path, monkeypatch
):
    monkeypatch.setitem(MODELS, "test-model", "gemini/gemini-3.6-flash")
    supervisor = make_supervisor(manifest, tmp_path)
    path = supervisor.scenario_csv(0)
    path.parent.mkdir(parents=True)
    pd.DataFrame(
        [
            {
                "total_cost_usd": 0.70,
                "prompt_tokens": 100_000,
                "completion_tokens": 20_000,
                "live_calls": 1,
                "cache_hit_calls": 0,
                "request_started_at": 200.0,
                "request_completed_at": 205.0,
            }
        ]
    ).to_csv(path, index=False)
    upsert_spend_ledger(
        spend_ledger_path(path),
        [
            {
                "call_key": "sync:earlier-recorded",
                "cache_hit": False,
                "total_cost_usd": 0.20,
                "request_started_at": 100.0,
                "request_completed_at": 105.0,
            },
            {
                "call_key": "sync:earlier-unpriced",
                "cache_hit": False,
                "prompt_tokens": 100_000,
                "completion_tokens": 20_000,
                "request_started_at": 150.0,
                "request_completed_at": 155.0,
            },
            {
                "call_key": "sync:later-unpriced",
                "cache_hit": False,
                "prompt_tokens": 100_000,
                "completion_tokens": 20_000,
                "request_started_at": 200.0,
                "request_completed_at": 205.0,
            },
        ],
    )

    assert supervisor._spent() == pytest.approx(1.50)


def csv_call_link(link: str, call_keys: list[str], response_id: str) -> dict:
    """CSV columns linking a request group to its ledger records.

    ``call_keys`` names every call, as the worker now writes; ``response_id``
    is a file written before the keys, which records the group's first ID.
    """
    if link == "call_keys":
        return {LEDGER_CALL_KEYS_COLUMN: serialize_ledger_call_keys(call_keys)}
    return {"provider_response_id": response_id}


def ledger_response_id(link: str, response_id: str) -> dict:
    """A ledger record's provider ID; the call-key cases have none."""
    return {"provider_response_id": response_id} if link == "response_id" else {}


@pytest.mark.parametrize("link", ["response_id", "call_keys"])
@pytest.mark.parametrize(
    ("initial_usage", "initial_estimate"),
    [({}, 0.0), ({"prompt_tokens": 100_000, "completion_tokens": 20_000}, 0.30)],
)
def test_spend_does_not_double_count_apportioned_repair_cost(
    manifest, tmp_path, monkeypatch, initial_usage, initial_estimate, link
):
    monkeypatch.setitem(MODELS, "test-model", "gemini/gemini-3.6-flash")
    supervisor = make_supervisor(manifest, tmp_path)
    path = supervisor.scenario_csv(0)
    path.parent.mkdir(parents=True)
    # The initial response has no ID; both rows carry the group's link (the
    # repair's ID, or both calls' keys) and a share of its recorded cost.
    pd.DataFrame(
        {
            "variable": ["a", "b"],
            **csv_call_link(link, ["sync:initial", "sync:repair"], "repair"),
            "total_cost_usd": 0.10,
            "live_calls": 2,
            "cache_hit_calls": 0,
            "request_started_at": 100.0,
            "request_completed_at": 205.0,
            **{field: count / 2 for field, count in initial_usage.items()},
        }
    ).to_csv(path, index=False)
    upsert_spend_ledger(
        spend_ledger_path(path),
        [
            {
                "call_key": "sync:initial",
                "variables": ["a", "b"],
                "cache_hit": False,
                "request_started_at": 100.0,
                "request_completed_at": 105.0,
                **initial_usage,
            },
            {
                "call_key": "sync:repair",
                "variables": ["b"],
                "cache_hit": False,
                **ledger_response_id(link, "repair"),
                "total_cost_usd": 0.20,
                "request_started_at": 200.0,
                "request_completed_at": 205.0,
            },
        ],
    )

    assert supervisor._spent() == pytest.approx(0.20 + initial_estimate)


@pytest.mark.parametrize(
    ("response_id", "expected"),
    # The covered call counts once, at the CSV's recorded $0.10 rather than
    # the ledger's $0.30 estimate (round 5, P1 #1).
    [("covered", 0.60), ("unmatched", 0.90), (None, 0.90)],
)
def test_single_csv_charge_cannot_erase_multiple_ledger_estimates(
    manifest, tmp_path, monkeypatch, response_id, expected
):
    monkeypatch.setitem(MODELS, "test-model", "gemini/gemini-3.6-flash")
    supervisor = make_supervisor(manifest, tmp_path)
    path = supervisor.scenario_csv(0)
    path.parent.mkdir(parents=True)
    pd.DataFrame(
        [
            {
                "provider_response_id": response_id,
                "total_cost_usd": 0.10,
                "live_calls": 1,
                "cache_hit_calls": 0,
                "request_started_at": 200.0,
                "request_completed_at": 205.0,
            }
        ]
    ).to_csv(path, index=False)
    usage = {"prompt_tokens": 100_000, "completion_tokens": 20_000}
    upsert_spend_ledger(
        spend_ledger_path(path),
        [
            {
                "call_key": "sync:earlier-recorded",
                "cache_hit": False,
                "total_cost_usd": 0.20,
                "request_started_at": 100.0,
                "request_completed_at": 105.0,
            },
            {
                "call_key": "sync:covered",
                "cache_hit": False,
                "provider_response_id": "covered",
                "request_started_at": 200.0,
                "request_completed_at": 205.0,
                **usage,
            },
            {"call_key": "sync:unknown", "cache_hit": False, **usage},
        ],
    )

    assert supervisor._spent() == pytest.approx(expected)


@pytest.mark.parametrize(
    ("unmatched_row_cost", "unmatched_total"),
    # Recorded shares total $0.40, unlike the rows' $0.30 token estimate.
    [(None, 0.30), (0.20, 0.40)],
)
@pytest.mark.parametrize(
    ("matched_usage", "matched_cost"),
    [
        # The ledger's recorded cost outranks the CSV's $0.50 charge...
        ({"total_cost_usd": 0.45}, 0.45),
        # ...and the CSV's recorded charge outranks the ledger's estimate.
        ({"prompt_tokens": 100_000, "completion_tokens": 20_000}, 0.50),
    ],
)
def test_spend_includes_unmatched_csv_group_beside_ledger(
    manifest,
    tmp_path,
    monkeypatch,
    unmatched_row_cost,
    unmatched_total,
    matched_usage,
    matched_cost,
):
    monkeypatch.setitem(MODELS, "test-model", "gemini/gemini-3.6-flash")
    supervisor = make_supervisor(manifest, tmp_path)
    path = supervisor.scenario_csv(0)
    path.parent.mkdir(parents=True)
    pd.DataFrame(
        {
            "provider_response_id": [
                "matched",
                "matched",
                "unmatched",
                "unmatched",
                "replay",
                "mixed",
            ],
            "total_cost_usd": [
                0.25,
                0.25,
                unmatched_row_cost,
                unmatched_row_cost,
                0.90,
                0.90,
            ],
            "prompt_tokens": [None, None, 50_000, 50_000, None, None],
            "completion_tokens": [None, None, 10_000, 10_000, None, None],
            "live_calls": [1, 1, 1, 1, 0, 1],
            "cache_hit_calls": [0, 0, 0, 0, 1, 1],
        }
    ).to_csv(path, index=False)
    upsert_spend_ledger(
        spend_ledger_path(path),
        [
            {
                "call_key": "sync:matched",
                "cache_hit": False,
                "provider_response_id": "matched",
                **matched_usage,
            }
        ],
    )

    # The matched call counts once and the unmatched group's shares count.
    assert supervisor._spent() == pytest.approx(matched_cost + unmatched_total)


@pytest.mark.parametrize("link", ["response_id", "call_keys"])
@pytest.mark.parametrize(
    ("matched_usage", "other_records", "expected"),
    [
        pytest.param(
            {"prompt_tokens": 100_000, "completion_tokens": 20_000},
            [],
            0.70,
            id="ledger-estimate",
        ),
        pytest.param(
            {},
            [{"call_key": "sync:earlier", "cache_hit": False, "total_cost_usd": 0.20}],
            0.90,
            id="ledger-without-usage",
        ),
    ],
)
def test_matched_single_call_keeps_its_recorded_csv_charge(
    manifest, tmp_path, monkeypatch, link, matched_usage, other_records, expected
):
    """Round 5, P1 #1. A live-only CSV group records $0.70 for its one call.
    The ledger's record of that call has no recorded cost: it either prices
    to a $0.30 estimate or has no usable tokens beside a separate $0.20 call.
    The recorded charge wins over the estimate and every other record
    counts."""
    monkeypatch.setitem(MODELS, "test-model", "gemini/gemini-3.6-flash")
    supervisor = make_supervisor(manifest, tmp_path, budget_usd=0.60, max_workers=1)
    path = supervisor.scenario_csv(0)
    path.parent.mkdir(parents=True)
    pd.DataFrame(
        {
            "variable": ["a", "b"],
            **csv_call_link(link, ["sync:matched"], "matched"),
            "total_cost_usd": 0.35,
            "live_calls": 1,
            "cache_hit_calls": 0,
        }
    ).to_csv(path, index=False)
    upsert_spend_ledger(
        spend_ledger_path(path),
        [
            *other_records,
            {
                "call_key": "sync:matched",
                "cache_hit": False,
                **ledger_response_id(link, "matched"),
                **matched_usage,
            },
        ],
    )

    assert supervisor._spent() == pytest.approx(expected)
    supervisor.state.spent_usd = supervisor._spent()
    assert not supervisor.budget_allows_dispatch()


@pytest.mark.parametrize("link", ["response_id", "call_keys"])
@pytest.mark.parametrize(
    ("row_usage", "expected"),
    [
        # The CSV's two token shares price to $0.60, above the ledger's $0.30.
        pytest.param({"prompt_tokens": 100_000, "completion_tokens": 20_000}, 0.60),
        # They price to $0.15, below it.
        pytest.param({"prompt_tokens": 25_000, "completion_tokens": 5_000}, 0.30),
    ],
)
def test_matched_unpriced_call_takes_the_larger_estimate(
    manifest, tmp_path, monkeypatch, link, row_usage, expected
):
    """With no recorded charge on either side, a proven single call counts
    once, at the larger of its two token estimates."""
    monkeypatch.setitem(MODELS, "test-model", "gemini/gemini-3.6-flash")
    supervisor = make_supervisor(manifest, tmp_path)
    path = supervisor.scenario_csv(0)
    path.parent.mkdir(parents=True)
    pd.DataFrame(
        {
            "variable": ["a", "b"],
            **csv_call_link(link, ["sync:matched"], "matched"),
            **row_usage,
            "live_calls": 1,
            "cache_hit_calls": 0,
        }
    ).to_csv(path, index=False)
    upsert_spend_ledger(
        spend_ledger_path(path),
        [
            {
                "call_key": "sync:matched",
                "cache_hit": False,
                **ledger_response_id(link, "matched"),
                "prompt_tokens": 100_000,
                "completion_tokens": 20_000,
            }
        ],
    )

    assert supervisor._spent() == pytest.approx(expected)


INITIAL_ESTIMATED = {"prompt_tokens": 100_000, "completion_tokens": 20_000}
INITIAL_PRICED = {"total_cost_usd": 0.30}


@pytest.mark.parametrize(
    ("link", "initial_record", "repair_record"),
    [
        pytest.param("response_id", INITIAL_ESTIMATED, [], id="first-id-repair-lost"),
        pytest.param("call_keys", INITIAL_ESTIMATED, [], id="call-keys-repair-lost"),
        pytest.param(
            "call_keys",
            INITIAL_ESTIMATED,
            [{"call_key": "sync:repair", "cache_hit": False, "total_cost_usd": 0.50}],
            id="call-keys-all-covered",
        ),
        # With the initial call priced, a group wrongly taken as fully covered
        # would count the ledger's $0.30 instead of its own $0.80 (with an
        # estimate, the recorded charge wins either way), so these two arms
        # pin the coverage check.
        pytest.param(
            "response_id", INITIAL_PRICED, [], id="first-id-priced-initial-repair-lost"
        ),
        pytest.param(
            "call_keys", INITIAL_PRICED, [], id="call-keys-priced-initial-repair-lost"
        ),
    ],
)
def test_partly_covered_group_keeps_its_uncovered_repair_charge(
    manifest, tmp_path, monkeypatch, link, initial_record, repair_record
):
    """Round 5, P1 #2. A two-call group records $0.80: a $0.30 initial call
    and a $0.50 repair. The ledger holds a separate $0.10 call and the
    initial call, at a $0.30 estimate or a recorded $0.30; the repair's record
    may be missing. Proof that one call is covered cannot suppress the other's
    charge."""
    monkeypatch.setitem(MODELS, "test-model", "gemini/gemini-3.6-flash")
    supervisor = make_supervisor(manifest, tmp_path, budget_usd=0.60, max_workers=1)
    path = supervisor.scenario_csv(0)
    path.parent.mkdir(parents=True)
    pd.DataFrame(
        {
            "variable": ["a", "b"],
            **csv_call_link(link, ["sync:initial", "sync:repair"], "initial"),
            "total_cost_usd": 0.40,
            "live_calls": 2,
            "cache_hit_calls": 0,
        }
    ).to_csv(path, index=False)
    upsert_spend_ledger(
        spend_ledger_path(path),
        [
            {"call_key": "sync:earlier", "cache_hit": False, "total_cost_usd": 0.10},
            {
                "call_key": "sync:initial",
                "cache_hit": False,
                **ledger_response_id(link, "initial"),
                **initial_record,
            },
            *repair_record,
        ],
    )

    assert supervisor._spent() == pytest.approx(0.90)
    supervisor.state.spent_usd = supervisor._spent()
    assert not supervisor.budget_allows_dispatch()


@pytest.mark.parametrize(
    ("repair_record", "expected"),
    [
        # Every call named is in the ledger as the kind the group counted:
        # the ledger's figures stand, $0.10 + $0 + $0.50.
        pytest.param(
            [
                {
                    "call_key": "sync:repair",
                    "cache_hit": False,
                    "total_cost_usd": 0.50,
                }
            ],
            0.60,
            id="fully-covered",
        ),
        # The live repair's record is lost: the group keeps its $0.90 charge,
        # which overcounts by the replay's original $0.40, beside the $0.10.
        pytest.param([], 1.00, id="live-repair-lost"),
    ],
)
def test_keyed_mixed_group_gives_way_only_when_fully_covered(
    manifest, tmp_path, monkeypatch, repair_record, expected
):
    """A mixed group replayed its initial call and made a live $0.50 repair.
    Its rows record $0.90 (the replay's original $0.40 and the repair) and
    name both calls' ledger keys."""
    monkeypatch.setitem(MODELS, "test-model", "gemini/gemini-3.6-flash")
    supervisor = make_supervisor(manifest, tmp_path)
    path = supervisor.scenario_csv(0)
    path.parent.mkdir(parents=True)
    pd.DataFrame(
        {
            "variable": ["a", "b"],
            LEDGER_CALL_KEYS_COLUMN: serialize_ledger_call_keys(
                ["sync:initial", "sync:repair"]
            ),
            "provider_response_id": "initial",
            "total_cost_usd": 0.45,
            "live_calls": 1,
            "cache_hit_calls": 1,
        }
    ).to_csv(path, index=False)
    upsert_spend_ledger(
        spend_ledger_path(path),
        [
            {"call_key": "sync:earlier", "cache_hit": False, "total_cost_usd": 0.10},
            {
                "call_key": "sync:initial",
                "cache_hit": True,
                "provider_response_id": "initial",
                "total_cost_usd": 0.0,
            },
            *repair_record,
        ],
    )

    assert supervisor._spent() == pytest.approx(expected)


@pytest.mark.parametrize("repair_record_lost", [False, True])
def test_worker_replay_then_live_repair_counts_its_repair(
    manifest, tmp_path, monkeypatch, repair_record_lost
):
    """The real worker replays the initial call from the disk cache and makes
    a live repair for the output it omitted. If the repair's ledger record is
    lost, the group's recorded charge still covers it."""
    monkeypatch.setitem(MODELS, "test-model", "gemini/gemini-3.6-flash")
    supervisor = make_supervisor(manifest, tmp_path)
    path = supervisor.scenario_csv(0)
    path.parent.mkdir(parents=True)
    expected_outputs = supervisor._expected_outputs_for_scenario(0)
    outputs = {
        variable: {"value": float(index), "explanation": f"Reason. value = {index}"}
        for index, variable in enumerate(expected_outputs, start=1)
    }
    calls = []

    def provider(**_kwargs):
        calls.append(None)
        number = len(calls)
        submitted = dict(outputs)
        if number == 1:
            submitted.pop(expected_outputs[-1])
        call = SimpleNamespace(
            function=SimpleNamespace(
                name="submit_outputs", arguments=json.dumps({"outputs": submitted})
            )
        )
        return SimpleNamespace(
            choices=[
                SimpleNamespace(
                    message=SimpleNamespace(
                        content=None, tool_calls=[call], function_call=None
                    ),
                    finish_reason="stop",
                )
            ],
            usage=SimpleNamespace(
                prompt_tokens=100_000 * number,
                completion_tokens=20_000 * number,
                total_tokens=120_000 * number,
            ),
            _hidden_params={"cache_hit": number == 1},
        )

    monkeypatch.setattr("policybench.eval_no_tools.completion", provider)
    monkeypatch.setattr("policybench.eval_no_tools.responses", provider)
    run_no_tools_eval(
        scenarios=[supervisor.scenarios[0]],
        models={supervisor.model: supervisor.litellm_id},
        programs=PROGRAMS,
        output_path=str(path),
    )

    ledger_path = spend_ledger_path(path)
    ledger = read_spend_ledger(ledger_path)
    assert [(record["phase"], record["cache_hit"]) for record in ledger] == [
        ("initial", True),
        ("repair", False),
    ]
    billed = sum(
        record["total_cost_usd"] for record in ledger if not record["cache_hit"]
    )
    assert billed > 0
    rows = pd.read_csv(path)
    assert (rows["live_calls"] == 1).all()
    assert (rows["cache_hit_calls"] == 1).all()
    charge = rows["total_cost_usd"].sum()
    if not repair_record_lost:
        assert supervisor._spent() == pytest.approx(billed)
        return

    replace_spend_ledger(
        ledger_path, [record for record in ledger if record["phase"] != "repair"]
    )
    # The group's charge includes the replay's original cost, so it exceeds
    # what was billed: an overcount, never an undercount.
    assert charge > billed
    assert supervisor._spent() == pytest.approx(charge)


def test_fully_covered_group_estimates_its_unpriced_call_once(
    manifest, tmp_path, monkeypatch
):
    """Both calls of a group are in the ledger; only the first recorded a
    cost, so the group's $0.20 charge is that call's alone. The second counts
    at its $0.30 estimate, and neither is counted twice."""
    monkeypatch.setitem(MODELS, "test-model", "gemini/gemini-3.6-flash")
    supervisor = make_supervisor(manifest, tmp_path)
    path = supervisor.scenario_csv(0)
    path.parent.mkdir(parents=True)
    pd.DataFrame(
        {
            "variable": ["a", "b"],
            LEDGER_CALL_KEYS_COLUMN: serialize_ledger_call_keys(
                ["sync:priced", "sync:unpriced"]
            ),
            "total_cost_usd": 0.10,
            "live_calls": 2,
            "cache_hit_calls": 0,
        }
    ).to_csv(path, index=False)
    upsert_spend_ledger(
        spend_ledger_path(path),
        [
            {"call_key": "sync:priced", "cache_hit": False, "total_cost_usd": 0.20},
            {
                "call_key": "sync:unpriced",
                "cache_hit": False,
                "prompt_tokens": 100_000,
                "completion_tokens": 20_000,
            },
        ],
    )

    assert supervisor._spent() == pytest.approx(0.50)


def test_fully_covered_group_keeps_a_charge_that_includes_its_unpriced_call(
    manifest, tmp_path, monkeypatch
):
    """Both calls of a group are in the ledger. The CSV's $0.80 charge holds
    the initial call's recorded $0.30 and the repair's $0.50, but the ledger
    holds the initial call only as tokens that price to $0.15 (a restored
    sidecar, as in round 5's P1 #2) and the repair at a recorded $0.50. The
    charge cannot be split by call, so the meter counts the larger of it and
    the ledger's $0.65: $0.80, not the ledger's figures alone."""
    monkeypatch.setitem(MODELS, "test-model", "gemini/gemini-3.6-flash")
    supervisor = make_supervisor(manifest, tmp_path)
    path = supervisor.scenario_csv(0)
    path.parent.mkdir(parents=True)
    pd.DataFrame(
        {
            "variable": ["a", "b"],
            LEDGER_CALL_KEYS_COLUMN: serialize_ledger_call_keys(
                ["sync:initial", "sync:repair"]
            ),
            "total_cost_usd": 0.40,
            "live_calls": 2,
            "cache_hit_calls": 0,
        }
    ).to_csv(path, index=False)
    upsert_spend_ledger(
        spend_ledger_path(path),
        [
            {
                "call_key": "sync:initial",
                "cache_hit": False,
                "prompt_tokens": 50_000,
                "completion_tokens": 10_000,
            },
            {"call_key": "sync:repair", "cache_hit": False, "total_cost_usd": 0.50},
        ],
    )

    assert supervisor._spent() == pytest.approx(0.80)


def test_call_without_response_id_counts_once_by_its_call_key(
    manifest, tmp_path, monkeypatch
):
    """Round 5, P1 #3. A single live $0.20 response omitted its provider ID.
    The worker recorded it in the ledger and apportioned it across the rows,
    which name its ledger call key, so it counts once, under a $0.25
    budget's stop line."""
    monkeypatch.setitem(MODELS, "test-model", "gemini/gemini-3.6-flash")
    supervisor = make_supervisor(manifest, tmp_path, budget_usd=0.25, max_workers=1)
    path = supervisor.scenario_csv(0)
    path.parent.mkdir(parents=True)
    pd.DataFrame(
        {
            "variable": ["a", "b"],
            LEDGER_CALL_KEYS_COLUMN: serialize_ledger_call_keys(["sync:only"]),
            "total_cost_usd": 0.10,
            "prompt_tokens": 50_000,
            "completion_tokens": 10_000,
            "live_calls": 1,
            "cache_hit_calls": 0,
        }
    ).to_csv(path, index=False)
    upsert_spend_ledger(
        spend_ledger_path(path),
        [
            {
                "call_key": "sync:only",
                "cache_hit": False,
                "total_cost_usd": 0.20,
                "prompt_tokens": 100_000,
                "completion_tokens": 20_000,
            }
        ],
    )

    assert supervisor._spent() == pytest.approx(0.20)
    supervisor.state.spent_usd = supervisor._spent()
    assert supervisor.budget_allows_dispatch()


def test_worker_calls_without_response_ids_count_once(manifest, tmp_path, monkeypatch):
    """The worker path behind round 5's P1 #3: the provider returns no
    response ID, the worker records each call in the ledger and apportions
    its cost across the rows, and the meter counts every call once."""
    monkeypatch.setitem(MODELS, "test-model", "gemini/gemini-3.6-flash")
    supervisor = make_supervisor(manifest, tmp_path)
    path = supervisor.scenario_csv(0)
    path.parent.mkdir(parents=True)
    outputs = {
        variable: {"value": float(index), "explanation": f"Reason. value = {index}"}
        for index, variable in enumerate(
            supervisor._expected_outputs_for_scenario(0), start=1
        )
    }

    def provider(**_kwargs):
        call = SimpleNamespace(
            function=SimpleNamespace(
                name="submit_outputs", arguments=json.dumps({"outputs": outputs})
            )
        )
        return SimpleNamespace(
            choices=[
                SimpleNamespace(
                    message=SimpleNamespace(
                        content=None, tool_calls=[call], function_call=None
                    ),
                    finish_reason="stop",
                )
            ],
            usage=SimpleNamespace(
                prompt_tokens=100_000, completion_tokens=20_000, total_tokens=120_000
            ),
            _hidden_params={"cache_hit": False},
        )

    monkeypatch.setattr("policybench.eval_no_tools.completion", provider)
    monkeypatch.setattr("policybench.eval_no_tools.responses", provider)
    run_no_tools_eval(
        scenarios=[supervisor.scenarios[0]],
        models={supervisor.model: supervisor.litellm_id},
        programs=PROGRAMS,
        output_path=str(path),
    )

    rows = pd.read_csv(path)
    ledger = read_spend_ledger(spend_ledger_path(path))
    billed = sum(record["total_cost_usd"] for record in ledger)
    assert billed > 0
    assert not any(record.get("provider_response_id") for record in ledger)
    assert rows["provider_response_id"].isna().all()
    assert rows["total_cost_usd"].sum() == pytest.approx(billed)
    assert supervisor._spent() == pytest.approx(billed)


@pytest.mark.parametrize("with_ids", [False, True])
def test_worker_chunked_request_counts_each_call_once(
    manifest, tmp_path, monkeypatch, with_ids
):
    """The real worker splits a scenario's outputs into requests of three and
    folds the six calls into one group of rows, which names every call's
    ledger key. With or without provider response IDs, the meter counts each
    call once: the $0.63 billed."""
    monkeypatch.setitem(MODELS, "test-model", "gemini/gemini-3.6-flash")
    monkeypatch.setattr(
        "policybench.eval_no_tools._required_explanation_chunk_size",
        lambda *args, **kwargs: 3,
    )
    supervisor = make_supervisor(manifest, tmp_path)
    path = supervisor.scenario_csv(0)
    path.parent.mkdir(parents=True)
    outputs = {
        variable: {"value": float(index), "explanation": f"Reason. value = {index}"}
        for index, variable in enumerate(
            supervisor._expected_outputs_for_scenario(0), start=1
        )
    }
    calls = []

    def provider(**_kwargs):
        calls.append(None)
        number = len(calls)
        call = SimpleNamespace(
            function=SimpleNamespace(
                name="submit_outputs", arguments=json.dumps({"outputs": outputs})
            )
        )
        response = SimpleNamespace(
            choices=[
                SimpleNamespace(
                    message=SimpleNamespace(
                        content=None, tool_calls=[call], function_call=None
                    ),
                    finish_reason="stop",
                )
            ],
            usage=SimpleNamespace(
                prompt_tokens=10_000 * number,
                completion_tokens=2_000 * number,
                total_tokens=12_000 * number,
            ),
            _hidden_params={"cache_hit": False},
        )
        if with_ids:
            response.id = f"resp-{number}"
        return response

    monkeypatch.setattr("policybench.eval_no_tools.completion", provider)
    monkeypatch.setattr("policybench.eval_no_tools.responses", provider)
    run_no_tools_eval(
        scenarios=[supervisor.scenarios[0]],
        models={supervisor.model: supervisor.litellm_id},
        programs=PROGRAMS,
        output_path=str(path),
    )

    ledger = read_spend_ledger(spend_ledger_path(path))
    assert len(calls) == len(ledger) == 6
    # Call n costs $0.03n at the override's rates: $0.03 x (1 + 2 + ... + 6).
    billed = sum(record["total_cost_usd"] for record in ledger)
    assert billed == pytest.approx(0.63)
    rows = pd.read_csv(path)
    assert (rows["live_calls"] == 6).all()
    assert (rows["cache_hit_calls"] == 0).all()
    response_ids = rows["provider_response_id"]
    assert response_ids.notna().all() if with_ids else response_ids.isna().all()
    assert rows["total_cost_usd"].sum() == pytest.approx(billed)
    assert supervisor._spent() == pytest.approx(0.63)


def test_recorded_replay_only_csv_cost_does_not_consume_budget(
    manifest, tmp_path, monkeypatch
):
    monkeypatch.setitem(MODELS, "test-model", "gemini/gemini-3.6-flash")
    supervisor = make_supervisor(manifest, tmp_path)
    path = supervisor.scenario_csv(0)
    path.parent.mkdir(parents=True)
    pd.DataFrame(
        [
            {
                "total_cost_usd": 0.15,
                "prompt_tokens": 100_000,
                "completion_tokens": 0,
                "live_calls": 0,
                "cache_hit_calls": 1,
            }
        ]
    ).to_csv(path, index=False)
    assert supervisor._spent() == 0.0

    pd.DataFrame(
        [
            {
                "total_cost_usd": 0.15,
                "prompt_tokens": 100_000,
                "completion_tokens": 0,
                "live_calls": 0,
                "cache_hit_calls": 1,
            },
            {
                "total_cost_usd": 0.25,
                "prompt_tokens": 100_000,
                "completion_tokens": 10_000,
                "live_calls": 1,
                "cache_hit_calls": 0,
            },
        ]
    ).to_csv(path, index=False)
    assert supervisor._spent() == pytest.approx(0.25)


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
