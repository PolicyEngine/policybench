"""A release freeze refuses a run whose OpenRouter routing is not the registry's.

The supervisor writes ``openrouter_provider`` into a treatment fingerprint only
for a model whose card routes it (``openrouter_routing_for``), so a check of
the fields both sides share would pass a routed run against an unrouted
registry entry, or the reverse. ``freeze_snapshot._validate_treatment_fingerprint``
compares the routing explicitly, as ``supervisor._validate_resume`` does, and
the two builders of its expected treatment (``freeze_adds0928.validate_treatment``,
which every later release freezer imports, and
``freeze_snapshot.freeze_serving_configuration``) name the registry's routing
exactly when the supervisor would.

These tests send nothing: no key is set and a socket connection fails any test.
They write only under tmp_path; the serving-configuration freeze stops at its
treatment check, before it writes anything.
"""

from __future__ import annotations

import hashlib
import json
import os
import socket
import sys
from pathlib import Path

import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import freeze_adds0928  # noqa: E402
import freeze_snapshot as freezer  # noqa: E402

from policybench.config import MODELS  # noqa: E402
from policybench.model_cards import openrouter_routing_for  # noqa: E402
from policybench.reference_record import (  # noqa: E402
    ANOTHER_REASON,
    FROM_WHOLE_DOLLARS,
    WHOLE_DOLLARS_CAUSE,
)
from policybench.scenarios import Person, Scenario, scenario_to_dict  # noqa: E402
from policybench.supervisor import Supervisor  # noqa: E402
from tests.test_accepted_readings_in_run import payload_for, write_run  # noqa: E402

ERGO = "ergo-1.0"
# An existing OpenRouter card without routing.
UNROUTED = "muse-wonder"
ERGO_ROUTING = {
    "only": ["amazon-bedrock/us"],
    "allow_fallbacks": False,
    "require_parameters": True,
}
OTHER_ROUTING = {**ERGO_ROUTING, "only": ["amazon-bedrock/global"]}
SCENARIO = Scenario(
    id="mini",
    state="CA",
    filing_status="single",
    adults=[Person(name="adult1", age=35, employment_income=50_000.0)],
    year=2026,
)
# A registry treatment in the shape both builders give it.
EXPECTED = {
    "model_id": "openrouter/example/model",
    "answer_contract": "tool",
    "tool_choice_mode": "forced",
    "chunk_size": None,
    "prompt_contract_version": "contract-v1",
    "completion_budget_ceiling": 128_000,
    "initial_completion_budget_tokens": 16_384,
    "thinking": {"mode": "provider_default"},
    "request_timeout_seconds": 300,
    "max_repair_rounds": 2,
}
US = {"only": ["example-host/us"], "allow_fallbacks": False, "require_parameters": True}
GLOBAL = {**US, "only": ["example-host/global"]}


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    """No provider key, no socket, no sensitivity knob.

    With no OPENROUTER_API_KEY the supervisor reads no OpenRouter balance.
    """

    def refuse(*_args, **_kwargs):
        raise AssertionError("a test tried to open a socket")

    monkeypatch.setattr(socket.socket, "connect", refuse)
    monkeypatch.setattr(socket, "create_connection", refuse)
    for name in list(os.environ):
        if name.startswith("POLICYBENCH_") or name.endswith(("_API_KEY", "_API_BASE")):
            monkeypatch.delenv(name)


def _with_routing(treatment: dict, routing: dict | None) -> dict:
    if routing is None:
        return dict(treatment)
    return {**treatment, "openrouter_provider": routing}


def _validate(fingerprint: dict, expected: dict, tmp_path: Path):
    return freezer._validate_treatment_fingerprint(
        fingerprint,
        expected,
        model="example-model",
        run_state_path=tmp_path / "run_state.json",
    )


# --- The check ------------------------------------------------------------------


# The two one-sided cases fail without the explicit openrouter_provider
# comparison. The two-slugs case passes without it: both sides carry the field,
# so the comparison of the fields they share already refuses it. It guards that
# shared-field path.
@pytest.mark.parametrize(
    ("run_routing", "registry_routing"),
    [(US, None), (None, US), (US, GLOBAL)],
    ids=["routed-run-unrouted-registry", "unrouted-run-routed-registry", "two-slugs"],
)
def test_a_routing_mismatch_is_refused(tmp_path, run_routing, registry_routing):
    fingerprint = {"fingerprint_version": 3, **_with_routing(EXPECTED, run_routing)}
    with pytest.raises(SystemExit, match="openrouter_provider") as refused:
        _validate(fingerprint, _with_routing(EXPECTED, registry_routing), tmp_path)
    assert "disagrees with registry" in str(refused.value)


def test_equal_routing_passes(tmp_path):
    fingerprint = {"fingerprint_version": 3, **_with_routing(EXPECTED, US)}
    assert _validate(fingerprint, _with_routing(EXPECTED, US), tmp_path) == (3, False)


@pytest.mark.parametrize("version", [1, 2, 3])
def test_two_unrouted_fingerprints_pass_as_before(tmp_path, version):
    fields = set(freezer.LEGACY_TREATMENT_FINGERPRINT_FIELDS)
    if version >= 2:
        fields |= freezer.V2_TREATMENT_FINGERPRINT_FIELDS
    if version >= 3:
        fields |= freezer.V3_TREATMENT_FINGERPRINT_FIELDS
    fingerprint = {key: EXPECTED[key] for key in fields if key in EXPECTED}
    if version >= 2:
        fingerprint["fingerprint_version"] = version
    assert _validate(fingerprint, dict(EXPECTED), tmp_path) == (version, False)
    # A field the two share still disagrees as it did.
    with pytest.raises(SystemExit, match="answer_contract"):
        _validate(fingerprint, {**EXPECTED, "answer_contract": "json"}, tmp_path)


# --- What the supervisor writes, checked by the release freezers -------------------


def _manifest(path: Path) -> Path:
    pd.DataFrame(
        {
            "scenario_id": [SCENARIO.id],
            "scenario_json": [json.dumps(scenario_to_dict(SCENARIO))],
        }
    ).to_csv(path, index=False)
    return path


def _supervised_fingerprint(model: str, tmp_path: Path) -> dict:
    """The treatment fingerprint a supervised run of ``model`` records."""
    return Supervisor(
        model=model,
        manifest=_manifest(tmp_path / "supervised-scenarios.csv"),
        run_dir=tmp_path / f"run-{model}",
    ).treatment_fingerprint


def test_the_registry_routes_ergo_and_not_the_unrouted_card():
    assert openrouter_routing_for(MODELS[ERGO]) == ERGO_ROUTING
    assert openrouter_routing_for(MODELS[UNROUTED]) is None


def test_validate_treatment_accepts_ergos_routed_run_and_refuses_another_routing(
    tmp_path,
):
    fingerprint = _supervised_fingerprint(ERGO, tmp_path)
    assert fingerprint["openrouter_provider"] == ERGO_ROUTING
    scenarios = _manifest(tmp_path / "scenarios.csv")
    path = tmp_path / "run_state.json"

    def validate(treatment: dict) -> None:
        freeze_adds0928.validate_treatment(
            freezer,
            {"model": ERGO, "treatment_fingerprint": treatment},
            path,
            scenarios,
        )

    validate(fingerprint)
    unrouted = {k: v for k, v in fingerprint.items() if k != "openrouter_provider"}
    for drifted in (unrouted, {**fingerprint, "openrouter_provider": OTHER_ROUTING}):
        with pytest.raises(SystemExit, match="openrouter_provider"):
            validate(drifted)


@pytest.mark.parametrize("model", [UNROUTED, "gpt-6.3-astra"])
def test_validate_treatment_accepts_an_unrouted_run_and_refuses_a_routed_one(
    model,
    tmp_path,
):
    fingerprint = _supervised_fingerprint(model, tmp_path)
    assert "openrouter_provider" not in fingerprint
    scenarios = _manifest(tmp_path / "scenarios.csv")
    path = tmp_path / "run_state.json"

    def validate(treatment: dict) -> None:
        freeze_adds0928.validate_treatment(
            freezer,
            {"model": model, "treatment_fingerprint": treatment},
            path,
            scenarios,
        )

    validate(fingerprint)
    with pytest.raises(SystemExit, match="openrouter_provider"):
        validate({**fingerprint, "openrouter_provider": ERGO_ROUTING})


class _Checked(Exception):
    """Stops the serving-configuration freeze once its treatment check passed."""


def _freeze_serving(monkeypatch, tmp_path: Path, model: str, fingerprint: dict):
    """Run freeze_serving_configuration on a one-model frozen run whose run
    state records ``fingerprint``, through its treatment check, and return the
    expected treatment the check compared it with. A refusal propagates."""
    run_dest = tmp_path / "frozen"
    run_dest.mkdir(parents=True, exist_ok=True)
    _manifest(run_dest / "scenarios.csv")
    pd.DataFrame({"model": [model]}).to_csv(
        run_dest / "predictions.csv.gz", index=False
    )
    relative = "results/local/routing/run/run_state.json"
    state_path = tmp_path / "clone" / relative
    state_path.parent.mkdir(parents=True)
    state_path.write_text(
        json.dumps({"model": model, "treatment_fingerprint": fingerprint})
    )
    monkeypatch.setattr(freezer, "RUN_DEST", run_dest)
    monkeypatch.setattr(freezer, "_MAIN_CLONE", tmp_path / "clone")
    monkeypatch.setattr(freezer, "RUN_STATE_EVIDENCE", {model: relative})
    monkeypatch.setattr(
        freezer,
        "read_run_payload",
        lambda _run: {"modelStats": [{"model": model, "condition": "no_tools"}]},
    )
    monkeypatch.setattr(
        freezer, "_run_state_prediction_evidence", lambda *_args: {"kind": "run_state"}
    )
    real_check = freezer._validate_treatment_fingerprint
    compared = []

    def check(stored, expected, **kwargs):
        compared.append(expected)
        result = real_check(stored, expected, **kwargs)
        raise _Checked(result)

    monkeypatch.setattr(freezer, "_validate_treatment_fingerprint", check)
    with pytest.raises(_Checked):
        freezer.freeze_serving_configuration(tmp_path / "model_serving_config.json")
    assert not (tmp_path / "model_serving_config.json").exists()
    return compared[0]


def test_the_serving_freeze_expects_ergos_routing(tmp_path, monkeypatch):
    fingerprint = _supervised_fingerprint(ERGO, tmp_path)
    expected = _freeze_serving(monkeypatch, tmp_path, ERGO, fingerprint)
    assert expected["openrouter_provider"] == ERGO_ROUTING


def test_the_serving_freeze_refuses_ergo_run_without_its_routing(tmp_path, monkeypatch):
    fingerprint = _supervised_fingerprint(ERGO, tmp_path)
    del fingerprint["openrouter_provider"]
    with pytest.raises(SystemExit, match="openrouter_provider"):
        _freeze_serving(monkeypatch, tmp_path, ERGO, fingerprint)


@pytest.mark.parametrize("model", [UNROUTED, "gpt-6.3-astra"])
def test_the_serving_freeze_expects_no_routing_for_an_unrouted_card(
    model, tmp_path, monkeypatch
):
    fingerprint = _supervised_fingerprint(model, tmp_path)
    expected = _freeze_serving(monkeypatch, tmp_path, model, fingerprint)
    assert "openrouter_provider" not in expected


@pytest.mark.parametrize("model", [UNROUTED, "gpt-6.3-astra"])
def test_the_serving_freeze_refuses_a_routed_run_of_an_unrouted_card(
    model, tmp_path, monkeypatch
):
    fingerprint = _supervised_fingerprint(model, tmp_path)
    fingerprint["openrouter_provider"] = ERGO_ROUTING
    with pytest.raises(SystemExit, match="openrouter_provider"):
        _freeze_serving(monkeypatch, tmp_path, model, fingerprint)


def _prediction_frame(model: str, prediction: float = 100.0) -> pd.DataFrame:
    return pd.DataFrame(
        {
            "model": [model],
            "scenario_id": [SCENARIO.id],
            "variable": ["snap"],
            "prediction": [prediction],
            "explanation": ["ok"],
            "raw_response": ["{}"],
            "provider_resolved_model": [MODELS[model]],
            "prompt_tokens": [100],
            "completion_tokens": [50],
            "error": [""],
        }
    )


def _setup_real_serving_freeze(
    monkeypatch,
    tmp_path: Path,
    model: str,
    *,
    run_state_payload: dict | None = None,
    include_mapping: bool = True,
    source_predictions: pd.DataFrame | None = None,
) -> Path:
    """Configure freeze_serving_configuration WITHOUT stubbing prediction evidence."""
    run_dest = tmp_path / "frozen"
    run_dest.mkdir(parents=True, exist_ok=True)
    _manifest(run_dest / "scenarios.csv")
    _prediction_frame(model, prediction=100.0).to_csv(
        run_dest / "predictions.csv.gz", index=False
    )
    relative = "results/local/routing/run/run_state.json"
    state_path = tmp_path / "clone" / relative
    if run_state_payload is not None:
        state_path.parent.mkdir(parents=True, exist_ok=True)
        state_path.write_text(json.dumps(run_state_payload))
    if source_predictions is not None:
        state_path.parent.mkdir(parents=True, exist_ok=True)
        source_predictions.to_csv(state_path.with_name("predictions.csv"), index=False)

    monkeypatch.setattr(freezer, "RUN_DEST", run_dest)
    monkeypatch.setattr(freezer, "_MAIN_CLONE", tmp_path / "clone")
    monkeypatch.setattr(
        freezer, "RUN_STATE_EVIDENCE", {model: relative} if include_mapping else {}
    )
    monkeypatch.setattr(
        freezer,
        "read_run_payload",
        lambda _run: {"modelStats": [{"model": model, "condition": "no_tools"}]},
    )
    monkeypatch.setattr(freezer, "_serving_registry_commit", lambda _payload: "testsha")
    return tmp_path / "model_serving_config.json"


def test_real_serving_freeze_accepts_routed_model_with_matching_predictions(
    tmp_path, monkeypatch
):
    fingerprint = _supervised_fingerprint(ERGO, tmp_path)
    destination = _setup_real_serving_freeze(
        monkeypatch,
        tmp_path,
        ERGO,
        run_state_payload={"model": ERGO, "treatment_fingerprint": fingerprint},
        source_predictions=_prediction_frame(ERGO, prediction=100.0),
    )
    freezer.freeze_serving_configuration(destination)
    payload = json.loads(destination.read_text())
    assert payload["models"][ERGO]["evidence"]["kind"] == "run_state"
    assert (
        payload["models"][ERGO]["evidence"]["treatment_fingerprint"][
            "openrouter_provider"
        ]
        == ERGO_ROUTING
    )


def test_real_serving_freeze_refuses_routed_model_missing_predictions_csv(
    tmp_path, monkeypatch
):
    fingerprint = _supervised_fingerprint(ERGO, tmp_path)
    # Conflicting route with missing predictions.csv must fail on routing, not
    # fall back to registry evidence.
    conflicting = {**fingerprint, "openrouter_provider": OTHER_ROUTING}
    destination = _setup_real_serving_freeze(
        monkeypatch,
        tmp_path / "conflicting",
        ERGO,
        run_state_payload={"model": ERGO, "treatment_fingerprint": conflicting},
        source_predictions=None,
    )
    with pytest.raises(SystemExit, match="openrouter_provider"):
        freezer.freeze_serving_configuration(destination)
    assert not destination.exists()

    # Even with a matching fingerprint, missing predictions.csv must fail for a
    # routed model rather than taking the registry fallback.
    destination_missing = _setup_real_serving_freeze(
        monkeypatch,
        tmp_path / "missing-preds",
        ERGO,
        run_state_payload={"model": ERGO, "treatment_fingerprint": fingerprint},
        source_predictions=None,
    )
    with pytest.raises(SystemExit, match="prediction evidence failed"):
        freezer.freeze_serving_configuration(destination_missing)
    assert not destination_missing.exists()


def test_real_serving_freeze_refuses_routed_model_mismatched_predictions(
    tmp_path, monkeypatch
):
    fingerprint = _supervised_fingerprint(ERGO, tmp_path)
    destination = _setup_real_serving_freeze(
        monkeypatch,
        tmp_path,
        ERGO,
        run_state_payload={"model": ERGO, "treatment_fingerprint": fingerprint},
        source_predictions=_prediction_frame(ERGO, prediction=999.0),
    )
    with pytest.raises(SystemExit, match="prediction evidence failed"):
        freezer.freeze_serving_configuration(destination)
    assert not destination.exists()


@pytest.mark.parametrize(
    ("include_mapping", "run_state_payload", "pattern"),
    [
        (False, None, "Missing run-state evidence mapping"),
        (True, None, "Missing run_state.json"),
        (True, {"model": ERGO}, "Missing treatment fingerprint"),
    ],
    ids=["no-mapping", "no-file", "no-fingerprint"],
)
def test_real_serving_freeze_refuses_routed_model_without_run_state_gate(
    tmp_path, monkeypatch, include_mapping, run_state_payload, pattern
):
    destination = _setup_real_serving_freeze(
        monkeypatch,
        tmp_path,
        ERGO,
        include_mapping=include_mapping,
        run_state_payload=run_state_payload,
        source_predictions=None,
    )
    with pytest.raises(SystemExit, match=pattern):
        freezer.freeze_serving_configuration(destination)
    assert not destination.exists()


def test_real_serving_freeze_refuses_conflicting_route_on_unrouted_card_before_fallback(
    tmp_path, monkeypatch
):
    fingerprint = _supervised_fingerprint(UNROUTED, tmp_path)
    fingerprint["openrouter_provider"] = ERGO_ROUTING
    destination = _setup_real_serving_freeze(
        monkeypatch,
        tmp_path,
        UNROUTED,
        run_state_payload={"model": UNROUTED, "treatment_fingerprint": fingerprint},
        source_predictions=None,
    )
    with pytest.raises(SystemExit, match="openrouter_provider"):
        freezer.freeze_serving_configuration(destination)
    assert not destination.exists()


def test_real_serving_freeze_keeps_registry_fallback_for_unrouted_card_without_route(
    tmp_path, monkeypatch
):
    fingerprint = _supervised_fingerprint(UNROUTED, tmp_path)
    destination = _setup_real_serving_freeze(
        monkeypatch,
        tmp_path,
        UNROUTED,
        run_state_payload={"model": UNROUTED, "treatment_fingerprint": fingerprint},
        source_predictions=None,
    )
    freezer.freeze_serving_configuration(destination)
    payload = json.loads(destination.read_text())
    assert payload["models"][UNROUTED]["evidence"]["kind"] == "registry"


def test_real_serving_freeze_refuses_unlisted_routed_rows_in_predictions_csv(
    tmp_path, monkeypatch
):
    """If predictions.csv.gz contains Ergo rows while the dashboard payload
    only lists unrouted models, the freezer must refuse rather than skip the
    routing gate."""
    run_dest = tmp_path / "frozen"
    run_dest.mkdir(parents=True, exist_ok=True)
    _manifest(run_dest / "scenarios.csv")
    pd.concat(
        [_prediction_frame(UNROUTED), _prediction_frame(ERGO)], ignore_index=True
    ).to_csv(run_dest / "predictions.csv.gz", index=False)

    monkeypatch.setattr(freezer, "RUN_DEST", run_dest)
    monkeypatch.setattr(freezer, "_MAIN_CLONE", tmp_path / "clone")
    monkeypatch.setattr(freezer, "RUN_STATE_EVIDENCE", {})
    monkeypatch.setattr(
        freezer,
        "read_run_payload",
        lambda _run: {"modelStats": [{"model": UNROUTED, "condition": "no_tools"}]},
    )
    monkeypatch.setattr(freezer, "_serving_registry_commit", lambda _payload: "testsha")
    destination = tmp_path / "model_serving_config.json"
    with pytest.raises(SystemExit, match="Routed models disagree"):
        freezer.freeze_serving_configuration(destination)
    assert not destination.exists()


def test_real_serving_freeze_refuses_zero_row_routed_model_in_predictions_csv(
    tmp_path, monkeypatch
):
    """If the dashboard payload lists Ergo while both frozen and source CSVs
    have zero Ergo rows, empty selections must not hash-match and pass."""
    fingerprint = _supervised_fingerprint(ERGO, tmp_path)
    run_dest = tmp_path / "frozen"
    run_dest.mkdir(parents=True, exist_ok=True)
    _manifest(run_dest / "scenarios.csv")
    # Zero Ergo rows in BOTH frozen predictions.csv.gz and source predictions.csv.
    empty_for_ergo = _prediction_frame(UNROUTED)
    empty_for_ergo.to_csv(run_dest / "predictions.csv.gz", index=False)

    relative = "results/local/routing/run/run_state.json"
    state_path = tmp_path / "clone" / relative
    state_path.parent.mkdir(parents=True, exist_ok=True)
    state_path.write_text(
        json.dumps({"model": ERGO, "treatment_fingerprint": fingerprint})
    )
    empty_for_ergo.to_csv(state_path.with_name("predictions.csv"), index=False)

    monkeypatch.setattr(freezer, "RUN_DEST", run_dest)
    monkeypatch.setattr(freezer, "_MAIN_CLONE", tmp_path / "clone")
    monkeypatch.setattr(freezer, "RUN_STATE_EVIDENCE", {ERGO: relative})
    monkeypatch.setattr(
        freezer,
        "read_run_payload",
        lambda _run: {
            "modelStats": [
                {"model": UNROUTED, "condition": "no_tools"},
                {"model": ERGO, "condition": "no_tools"},
            ]
        },
    )
    monkeypatch.setattr(freezer, "_serving_registry_commit", lambda _payload: "testsha")
    destination = tmp_path / "model_serving_config.json"
    with pytest.raises(SystemExit, match="Routed models disagree"):
        freezer.freeze_serving_configuration(destination)
    assert not destination.exists()


# --- The readings record --------------------------------------------------------


def _digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _MOCK_publish(tmp_path: Path, monkeypatch, *, record: bool = True) -> dict:
    """MOCK: a small run ready to freeze, with a readings record or without one, its
    pinned sidecar and its published payload."""
    us = write_run(tmp_path / "publish", 1)
    reference, readings = us / "reference_outputs.csv", us / freezer.READINGS_NAME
    revisions = []
    if record:
        entries = json.loads(readings.read_text())["households"]
        outputs = sum(len(entry["outputs"]) for entry in entries)
        pin = {"households": len(entries), "outputs": outputs}
        revisions = [{"accepted_readings": {"sha256": _digest(readings), **pin}}]
    else:
        readings.unlink()
    sidecar = tmp_path / "sidecar.json"
    bundle = {
        "model_package": "policyengine-us",
        "model_version": "MOCK",
        "data_package": "MOCK",
        "data_version": "MOCK",
        "default_dataset": "MOCK",
        "default_dataset_uri": "MOCK",
    }
    sidecar.write_text(
        json.dumps(
            {
                "country": "us",
                "reference_csv_sha256": _digest(reference),
                "row_count": len(pd.read_csv(reference)),
                "policyengine_bundles": {"us": bundle},
                "revisions": revisions,
            }
        )
    )
    # The checker reads the sidecar beside the CSV; the bundle's own copy is not used.
    (us / "reference_outputs.csv.meta.json").write_bytes(sidecar.read_bytes())
    dashboard = tmp_path / "dashboard.json"
    # The export writes no NaN, which this small run's usage columns leave.
    payload = json.loads(json.dumps(payload_for(us)), parse_constant=lambda _: None)
    dashboard.write_text(json.dumps({"countries": {"us": payload}}))
    pins = {
        "reference_outputs.csv": _digest(reference),
        "reference_outputs.csv.meta.json": _digest(sidecar),
    }
    if record:
        pins[freezer.READINGS_NAME] = _digest(readings)
    monkeypatch.setattr(freezer, "SOURCE_US", us)
    monkeypatch.setattr(freezer, "RUN_DEST", tmp_path / "frozen")
    monkeypatch.setattr(freezer, "REFERENCE_META_SOURCE", sidecar)
    monkeypatch.setattr(freezer, "REFERENCE_PINS", pins)
    monkeypatch.setattr(freezer, "PUBLISHED_DASHBOARD_SOURCE", dashboard)
    monkeypatch.setattr(
        freezer,
        "PUBLISHED_DASHBOARD_ARTIFACT",
        {"bytes": dashboard.stat().st_size, "sha256": _digest(dashboard)},
    )
    return pins


def test_a_run_is_frozen_with_the_readings_record_its_references_name(
    tmp_path, monkeypatch
):
    pins = _MOCK_publish(tmp_path, monkeypatch)
    payload, _ = freezer.validate_run_inputs()
    assert payload["referenceReadings"]

    def MOCK_analysis(destination):
        destination.mkdir()
        for name in (*freezer.ANALYSIS_CSVS, "report.md"):
            (destination / name).write_text("MOCK\n")

    monkeypatch.setattr(freezer, "regenerate_analysis", MOCK_analysis)
    (freezer.SOURCE_US / "scenarios.csv.meta.json").write_text("{}")
    files = freezer.freeze_run()
    assert files[freezer.READINGS_NAME] == pins[freezer.READINGS_NAME]
    frozen = freezer.RUN_DEST / freezer.READINGS_NAME
    assert _digest(frozen) == pins[freezer.READINGS_NAME]


def test_a_run_without_a_readings_record_is_frozen_as_before(tmp_path, monkeypatch):
    _MOCK_publish(tmp_path, monkeypatch, record=False)
    payload, _ = freezer.validate_run_inputs()
    assert "referenceReadings" not in payload


def test_the_freeze_refuses_a_lost_readings_record(tmp_path, monkeypatch):
    _MOCK_publish(tmp_path, monkeypatch)
    (freezer.SOURCE_US / freezer.READINGS_NAME).unlink()
    with pytest.raises(ValueError, match="is missing, and the reference sidecar names"):
        freezer.validate_run_inputs()


def test_the_freeze_refuses_a_readings_record_its_references_do_not_name(
    tmp_path, monkeypatch
):
    _MOCK_publish(tmp_path, monkeypatch, record=False)
    other = write_run(tmp_path / "other", 1) / freezer.READINGS_NAME
    (freezer.SOURCE_US / freezer.READINGS_NAME).write_bytes(other.read_bytes())
    with pytest.raises(ValueError, match="the reference sidecar names no record"):
        freezer.validate_run_inputs()


@pytest.mark.parametrize("pinned", [None, "MOCK"])
def test_the_freeze_refuses_a_readings_record_that_is_unpinned_or_off_its_pin(
    tmp_path, monkeypatch, pinned
):
    pins = _MOCK_publish(tmp_path, monkeypatch)
    del pins[freezer.READINGS_NAME]
    if pinned:
        pins[freezer.READINGS_NAME] = pinned
    said = pinned or "the run has none"
    with pytest.raises(SystemExit, match=f"the reference pins say {said}"):
        freezer.validate_run_inputs()


def test_the_freeze_refuses_a_pinned_readings_record_the_run_does_not_have(
    tmp_path, monkeypatch
):
    pins = _MOCK_publish(tmp_path, monkeypatch, record=False)
    pins[freezer.READINGS_NAME] = "MOCK"
    with pytest.raises(SystemExit, match="is missing, and the reference pins say MOCK"):
        freezer.validate_run_inputs()


def _MOCK_frozen(
    tmp_path: Path, monkeypatch, *, outputs: list[str], law: int, whole: int = 0
) -> None:
    """MOCK: a frozen run that accepts several answers for ``outputs`` of one
    household. The engine doesn't give ``law`` of its references, and ``whole`` more are
    worked out from the question's whole dollars."""
    entry = {
        "scenario_id": "MOCK",
        "facts": [
            {
                "fact": "Not stated: MOCK.",
                "outputs": outputs,
                "readings": [{"text": text, "source": "MOCK"} for text in ("1", "2")],
            }
        ],
        "outputs": outputs,
        "rows": [
            {"readings": [reading], "values": [100.0 * (reading + 1)] * len(outputs)}
            for reading in range(2)
        ],
    }
    revision = {
        "changed": [
            {
                "scenario_id": f"MOCK_{index}",
                "variable": "snap",
                "authorities": ["MOCK"],
                "cause": "MOCK" if index < law else WHOLE_DOLLARS_CAUSE,
                "engine_value": 5.0,
            }
            for index in range(law + whole)
        ]
        # The engine gives this one's new value, so it is not counted.
        + [{"scenario_id": "MOCK", "variable": "wic", "authorities": ["MOCK"]}]
    }
    if outputs:
        record = tmp_path / freezer.READINGS_NAME
        record.write_text(json.dumps({"households": [entry]}))
        revision["accepted_readings"] = {
            "sha256": _digest(record),
            "households": 1,
            "outputs": len(outputs),
        }
    sidecar = tmp_path / "reference_outputs.csv.meta.json"
    sidecar.write_text(json.dumps({"revisions": [revision]}))
    monkeypatch.setattr(freezer, "RUN_DEST", tmp_path)
    monkeypatch.setattr(freezer, "REFERENCE_META_SOURCE", sidecar)


_SEVERAL = "the run's reference_readings.json lists them."


@pytest.mark.parametrize(
    ("outputs", "law", "whole", "notes"),
    [
        ([], 0, 0, []),
        (
            ["snap"],
            0,
            0,
            [f"1 scored output in 1 household accepts several answers; {_SEVERAL}"],
        ),
        (
            ["snap", "ssi"],
            1,
            0,
            [
                "The reference sidecar names the scored reference that differs from "
                "the engine's value for another reason: its changed entry with an "
                "engine_value. Its basis gives the reason.",
                f"2 scored outputs in 1 household accept several answers; {_SEVERAL}",
            ],
        ),
        (
            [],
            2,
            0,
            [
                "The reference sidecar names the scored references that differ from "
                "the engine's value for another reason: its changed entries with an "
                "engine_value. Each one's basis gives the reason."
            ],
        ),
        (
            [],
            1,
            2,
            [
                "The reference sidecar names the scored references worked out from "
                "the question's whole dollars: its changed entries whose cause is "
                f"{WHOLE_DOLLARS_CAUSE!r}. The engine gives the same amounts, to "
                "within half a cent, from the same whole dollars. The engine_value "
                "there is from its own run, on the household data with its cents. The "
                "basis says what else changed, if anything did.",
                "The reference sidecar names the scored reference that differs from "
                "the engine's value for another reason: its changed entry with an "
                "engine_value, and another cause than the whole dollars. Its basis "
                "gives the reason.",
            ],
        ),
    ],
)
def test_the_manifest_says_which_answers_are_not_one_engine_value(
    tmp_path, monkeypatch, outputs, law, whole, notes
):
    _MOCK_frozen(tmp_path, monkeypatch, outputs=outputs, law=law, whole=whole)
    assert freezer.reference_answer_notes() == notes
    block = freezer.reference_readings_block()
    if not outputs:
        # A release with one answer for each output keeps the manifest it had.
        assert block == {}
        return
    (entry,) = block.values()
    assert entry.pop("note")
    assert block == {
        "reference_readings": {
            "file": "reference_readings.json",
            "households": 1,
            "outputs": len(outputs),
        }
    }


@pytest.mark.parametrize(
    ("law", "whole", "source"),
    [
        (0, 0, "computes each scored reference output with"),
        (
            1,
            0,
            "sets one scored reference to another value than policyengine-us MOCK.1's, "
            "for a reason that the reference sidecar gives, and computes each of the "
            "others with",
        ),
        (
            2,
            0,
            "sets two scored references to another value than policyengine-us "
            "MOCK.1's, each for a reason that the reference sidecar gives, and "
            "computes each of the others with",
        ),
        (
            0,
            2,
            "works out two scored references from the whole dollars that the questions "
            "show, and computes each of the others with",
        ),
        (
            2,
            1,
            "works out one scored reference from the whole dollars that the question "
            "shows, sets two to another value than policyengine-us MOCK.1's, each for "
            "a reason that the reference sidecar gives, and computes each of the "
            "others with",
        ),
    ],
)
def test_the_manifest_says_which_references_the_engine_computes(
    tmp_path, monkeypatch, law, whole, source
):
    """With all from the engine's run, the words are the ones earlier manifests have.
    The judge's prompt says the same of a case whose reference is from elsewhere."""
    from policybench.audit import REFERENCE_NOTES

    _MOCK_frozen(tmp_path, monkeypatch, outputs=[], law=law, whole=whole)
    assert freezer.reference_source("MOCK.1") == source
    assert "for the reason below" in REFERENCE_NOTES[ANOTHER_REASON]
    assert (
        "whole dollars that the question shows" in (REFERENCE_NOTES[FROM_WHOLE_DOLLARS])
    )


def test_the_manifest_builder_uses_the_notes_and_the_entry(monkeypatch):
    """MOCK notes and entry, in the real builder on the committed snapshot. The
    blocks that read the local audit tree are stubbed; nothing is written."""
    for name in ("developer_adjudications_block", "audit_judge_provenance"):
        monkeypatch.setattr(freezer, name, dict)
    monkeypatch.setattr(freezer, "reference_exclusions_block", dict)
    monkeypatch.setattr(freezer, "reference_answer_notes", lambda: ["MOCK"])
    monkeypatch.setattr(freezer, "reference_source", lambda engine: "MOCK with")
    monkeypatch.setattr(
        freezer, "reference_readings_block", lambda: {"reference_readings": "MOCK"}
    )
    committed = json.loads((freezer.SNAPSHOT_DIR / "manifest.json").read_text())
    manifest = freezer.build_manifest(
        committed["source_run_artifacts"][freezer.RUN_LABEL]["files"],
        committed["committed_snapshot_artifacts"],
        committed["audit_annotation_artifacts"]["files"],
        "2026-06-12 to 2026-07-03",
    )
    assert "MOCK" in manifest["reproducibility_notes"]
    opening = "PolicyBench MOCK with policyengine_us.Simulation from policyengine-us "
    assert any(opening in note for note in manifest["reproducibility_notes"])
    assert manifest["reference_readings"] == "MOCK"
