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
from policybench.scenarios import Person, Scenario, scenario_to_dict  # noqa: E402
from policybench.supervisor import Supervisor  # noqa: E402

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
