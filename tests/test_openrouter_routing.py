"""OpenRouter provider routing on a model card (``openrouter_provider``).

A card may name the one OpenRouter endpoint allowed to serve its model. Every
request builder then sends ``extra_body={"provider": {"only": [<slug>],
"allow_fallbacks": False, "require_parameters": True}}``, the routing joins
the disk-cache namespace and the run's treatment fingerprint, and a card
without the field sends, caches and fingerprints exactly what it did before
the field existed. A card-less OpenRouter variant of a routed model
(``<id>:nitro``) is refused rather than sent unrouted.

These are unit tests and send nothing. The wire tests run LiteLLM's own
request path and replace only ``httpx.Client.send`` with a stub that records
the body and answers from this file; a socket connection fails any test.
"""

from __future__ import annotations

import copy
import dataclasses
import hashlib
import json
import os
import re
import socket
from pathlib import Path

import httpx
import litellm
import pandas as pd
import pytest

import policybench.eval_no_tools as harness
from policybench import onboard
from policybench.cache import enable_cache
from policybench.config import MODELS
from policybench.eval_no_tools import (
    _apply_openrouter_routing,
    _chat_completion_request_kwargs,
    _extract_usage_metadata,
    _litellm_call_kwargs,
    _request_explanations_once,
    _response_cache_hit,
    _responses_request_kwargs,
    _run_request_with_wall_timeout,
    _treatment_metadata,
    _uses_responses_api,
)
from policybench.model_cards import (
    MODEL_CARDS,
    PROMPT_CONTRACT_VERSION,
    ModelCard,
    card_for,
    openrouter_routing_for,
    provisional_card,
    refuse_unrouted_variant,
    resolve_openrouter_alias,
)
from policybench.scenarios import Person, Scenario, scenario_to_dict
from policybench.supervisor import Supervisor

SCENARIO = Scenario(
    id="mini",
    state="CA",
    filing_status="single",
    adults=[Person(name="adult1", age=35, employment_income=50_000.0)],
    year=2026,
)
VARIABLES = ["snap", "ssi", "free_school_meals_eligible"]
ANSWERS = {variable: 1.0 for variable in VARIABLES}
BASE_NAMESPACE = f"policybench:{PROMPT_CONTRACT_VERSION}"
# An existing OpenRouter card, routed only inside the tests that say so.
ROUTED = "openrouter/meta/muse-wonder"
SLUG = "example-host/us"
ROUTING = {"only": [SLUG], "allow_fallbacks": False, "require_parameters": True}
ROUTING_NAMESPACE = (
    f"{BASE_NAMESPACE}:{ROUTED}:openrouter_provider="
    '{"allow_fallbacks":false,"only":["example-host/us"],"require_parameters":true}'
)
ERGO = "openrouter/amazon/ergo-1.0"
CALLBACK_LISTS = (
    "input_callback",
    "success_callback",
    "failure_callback",
    "_async_success_callback",
    "_async_failure_callback",
)
LITELLM_ROUTING_GLOBALS = ("api_base", "api_key", "headers", "openrouter_key")


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    """No provider key, no socket, no sensitivity knob, no LiteLLM cache.

    With no OPENROUTER_API_KEY the supervisor reads no OpenRouter balance.
    """

    def refuse(*_args, **_kwargs):
        raise AssertionError("a test tried to open a socket")

    monkeypatch.setattr(socket.socket, "connect", refuse)
    monkeypatch.setattr(socket, "create_connection", refuse)
    for name in list(os.environ):
        if name.startswith("POLICYBENCH_") or name.endswith(("_API_KEY", "_API_BASE")):
            monkeypatch.delenv(name)
    for name in LITELLM_ROUTING_GLOBALS:
        monkeypatch.setattr(litellm, name, None)
    for name in CALLBACK_LISTS:
        monkeypatch.setattr(litellm, name, [])
    monkeypatch.setattr(litellm.utils, "callback_list", [])
    monkeypatch.setattr(litellm, "cache", None)
    monkeypatch.setattr(litellm, "drop_params", False)
    monkeypatch.setattr(harness, "_PROCESS_REASONING_EFFORT_OVERRIDE", [])
    monkeypatch.setattr(harness, "MAX_ATTEMPTS", 1)


def _route(monkeypatch, model_id: str = ROUTED, slug: str = SLUG) -> None:
    monkeypatch.setitem(
        MODEL_CARDS,
        model_id,
        dataclasses.replace(MODEL_CARDS[model_id], openrouter_provider=slug),
    )


class _Built(BaseException):
    """Stops a harness request function once it has built its request."""


def _explanation_request(model_id: str) -> dict:
    """The explanations-only request the harness builds, unsent."""
    built: dict = {}

    def stop(request_fn, request_kwargs):
        built["request"] = request_kwargs
        raise _Built

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(harness, "_run_request_with_wall_timeout", stop)
        with pytest.raises(_Built):
            _request_explanations_once(SCENARIO, VARIABLES, ANSWERS, model_id)
    return built["request"]


def _harness_requests(model_id: str) -> dict[str, dict]:
    if _uses_responses_api(model_id):
        build = _responses_request_kwargs
    else:
        build = _chat_completion_request_kwargs
    return {
        "answers": build(SCENARIO, VARIABLES, model_id)[1],
        "repair": build(SCENARIO, VARIABLES[:2], model_id, repair=True)[1],
        "explanations": _explanation_request(model_id),
    }


def _probe_requests(model_id: str) -> dict[str, dict]:
    contracts = ("tool",) if _uses_responses_api(model_id) else ("tool", "json")
    return {
        f"probe {contract}": onboard._probe_request(
            SCENARIO, VARIABLES, model_id, contract
        )[1]
        for contract in contracts
    }


def _digest(value) -> str:
    return hashlib.sha256(
        json.dumps(value, sort_keys=True).encode("utf-8")
    ).hexdigest()[:16]


def _manifest(tmp_path: Path) -> Path:
    path = tmp_path / "scenarios.csv"
    pd.DataFrame(
        {
            "scenario_id": [SCENARIO.id],
            "scenario_json": [json.dumps(scenario_to_dict(SCENARIO))],
        }
    ).to_csv(path, index=False)
    return path


def _supervisor(model_id: str, tmp_path: Path, run: str = "run") -> Supervisor:
    display = next(name for name, value in MODELS.items() if value == model_id)
    return Supervisor(
        model=display, manifest=_manifest(tmp_path), run_dir=tmp_path / run
    )


# What four existing cards send, cache and fingerprint, computed at bd6e0c07
# (origin/main before routing existed) with this file's scenario and helpers:
# sha256 prefixes of each request as built and of the cache key the harness
# pins for it, and the supervisor's whole treatment fingerprint. Routing must
# leave every value as it is. A deliberate change to a prompt, a tool schema
# or LiteLLM's key would change these too; recompute them only for such a
# change, never for routing.
UNROUTED_CARDS = {
    "openrouter/meta/muse-wonder": {
        "requests": {
            "answers": "c10234fc5d1199ec",
            "repair": "82a20982d1b01aac",
            "explanations": "8c76bfbc9513193c",
            "probe tool": "5db062886d2ab4bd",
            "probe json": "e2140267bb53144d",
        },
        "cache keys": {
            "answers": "da684f0be3debcc0",
            "repair": "1e67d983af7015cc",
            "explanations": "a957c36d3349ecc6",
        },
        "fingerprint": {
            "fingerprint_version": 3,
            "model_id": "openrouter/meta/muse-wonder",
            "answer_contract": "json",
            "tool_choice_mode": None,
            "chunk_size": None,
            "prompt_contract_version": "2026-08-09-v2-scoring-contract",
            "completion_budget_ceiling": 128_000,
            "initial_completion_budget_tokens": 16_384,
            "thinking": {"mode": "provider_default"},
            "request_timeout_seconds": 300,
            "max_repair_rounds": 2,
        },
    },
    "openrouter/z-ai/glm-5.3": {
        "requests": {
            "answers": "1aa4a957d68a1369",
            "repair": "c7eb9abbefa23797",
            "explanations": "c1c8f061fac2cff3",
            "probe tool": "f1987a90cd6d3fa3",
            "probe json": "89628656ea1092ae",
        },
        "cache keys": {
            "answers": "2a2ca53776957723",
            "repair": "3c1331048de9589c",
            "explanations": "1a06478b9b6d5fd1",
        },
        "fingerprint": {
            "fingerprint_version": 3,
            "model_id": "openrouter/z-ai/glm-5.3",
            "answer_contract": "tool",
            "tool_choice_mode": "forced",
            "chunk_size": None,
            "prompt_contract_version": "2026-08-09-v2-scoring-contract",
            "completion_budget_ceiling": 128_000,
            "initial_completion_budget_tokens": 16_384,
            "thinking": {"mode": "provider_default"},
            "request_timeout_seconds": 2400,
            "max_repair_rounds": 2,
        },
    },
    "gpt-6.2-astra": {
        "requests": {
            "answers": "c595a2b2738ea653",
            "repair": "28d9bfad77a55a86",
            "explanations": "d1cec658120de9a3",
            "probe tool": "c595a2b2738ea653",
        },
        "cache keys": {
            "answers": "37edee8cdb5ad9b3",
            "repair": "318a20fd9ac9789a",
            "explanations": "2eada03a8f0df419",
        },
        "fingerprint": {
            "fingerprint_version": 3,
            "model_id": "gpt-6.2-astra",
            "answer_contract": "tool",
            "tool_choice_mode": "forced",
            "chunk_size": None,
            "prompt_contract_version": "2026-08-09-v2-scoring-contract",
            "completion_budget_ceiling": 128_000,
            "initial_completion_budget_tokens": 16_384,
            "thinking": {"mode": "provider_default"},
            "request_timeout_seconds": 300,
            "max_repair_rounds": 2,
        },
    },
    "claude-opus-5-5": {
        "requests": {
            "answers": "0300ab6a2cddb7de",
            "repair": "513bf45612018a08",
            "explanations": "c665d4736d6cffbe",
            "probe tool": "45039d728307c74e",
            "probe json": "c1e2e17a7d60d9fd",
        },
        "cache keys": {
            "answers": "6e6ac14106df0700",
            "repair": "0b1bfce83082a454",
            "explanations": "f129140d7694b519",
        },
        "fingerprint": {
            "fingerprint_version": 3,
            "model_id": "claude-opus-5-5",
            "answer_contract": "json",
            "tool_choice_mode": None,
            "chunk_size": None,
            "prompt_contract_version": "2026-08-09-v2-scoring-contract",
            "completion_budget_ceiling": 128_000,
            "initial_completion_budget_tokens": 16_384,
            "thinking": {"mode": "provider_default"},
            "request_timeout_seconds": 600,
            "max_repair_rounds": 2,
        },
    },
}


@pytest.mark.parametrize("model_id", sorted(UNROUTED_CARDS))
def test_a_card_without_routing_sends_caches_and_fingerprints_as_before(
    model_id, tmp_path
):
    expected = UNROUTED_CARDS[model_id]
    assert MODEL_CARDS[model_id].openrouter_provider is None
    assert openrouter_routing_for(model_id) is None

    requests = {**_harness_requests(model_id), **_probe_requests(model_id)}
    assert {kind: _digest(r) for kind, r in requests.items()} == expected["requests"]
    for request in requests.values():
        assert "extra_body" not in request
        assert "cache" not in request

    enable_cache(str(tmp_path / "cache"))
    keys = {
        kind: _litellm_call_kwargs(request)["cache_key"]
        for kind, request in _harness_requests(model_id).items()
    }
    assert {kind: _digest(key) for kind, key in keys.items()} == expected["cache keys"]
    for key in keys.values():
        assert re.fullmatch(rf"{re.escape(BASE_NAMESPACE)}:[0-9a-f]{{64}}", key)

    fingerprint = _supervisor(model_id, tmp_path).treatment_fingerprint
    assert fingerprint == expected["fingerprint"]
    display = next(name for name, value in MODELS.items() if value == model_id)
    treatment = _treatment_metadata({display: model_id}, True)[display]
    assert "openrouter_provider" not in treatment


def test_gpt_6_3_astra_keeps_the_unrouted_responses_treatment(tmp_path):
    model_id = "gpt-6.3-astra"
    reference_id = "gpt-6.2-astra"
    expected = UNROUTED_CARDS[reference_id]
    assert MODEL_CARDS[model_id].openrouter_provider is None
    assert openrouter_routing_for(model_id) is None

    harness_requests = _harness_requests(model_id)
    requests = {**harness_requests, **_probe_requests(model_id)}
    for request in requests.values():
        assert request["model"] == model_id
    assert {
        kind: _digest({**request, "model": reference_id})
        for kind, request in requests.items()
    } == expected["requests"]

    enable_cache(str(tmp_path / "cache"))
    reference_key_digests = set(expected["cache keys"].values())
    for request in harness_requests.values():
        key = _litellm_call_kwargs(request)["cache_key"]
        assert re.fullmatch(rf"{re.escape(BASE_NAMESPACE)}:[0-9a-f]{{64}}", key)
        assert _digest(key) not in reference_key_digests

    fingerprint = _supervisor(model_id, tmp_path).treatment_fingerprint
    assert fingerprint == {**expected["fingerprint"], "model_id": model_id}
    display = next(name for name, value in MODELS.items() if value == model_id)
    treatment = _treatment_metadata({display: model_id}, True)[display]
    assert "openrouter_provider" not in treatment


# The six request builders: the chat and Responses answer builders (a repair
# goes through the answer builder), the explanation-repair request on each
# transport, and both branches of the onboarding probe. The Responses
# branches serve gpt-5/gpt-6 ids only, so the routed OpenRouter id is put on
# them by treating it as a Responses model.
BUILDERS = {
    "chat answers": (False, lambda: _harness_requests(ROUTED)["answers"]),
    "chat repair": (False, lambda: _harness_requests(ROUTED)["repair"]),
    "chat explanations": (False, lambda: _explanation_request(ROUTED)),
    "probe chat tool": (False, lambda: _probe_requests(ROUTED)["probe tool"]),
    "probe chat json": (False, lambda: _probe_requests(ROUTED)["probe json"]),
    "responses answers": (
        True,
        lambda: _responses_request_kwargs(SCENARIO, VARIABLES, ROUTED)[1],
    ),
    "responses explanations": (True, lambda: _explanation_request(ROUTED)),
    "probe responses": (True, lambda: _probe_requests(ROUTED)["probe tool"]),
}


@pytest.mark.parametrize("builder", sorted(BUILDERS))
def test_every_request_builder_carries_the_routing(builder, monkeypatch):
    responses_api, build = BUILDERS[builder]
    _route(monkeypatch)
    if responses_api:
        monkeypatch.setattr(harness, "_uses_responses_api", lambda _model_id: True)

    request = build()

    assert ("input" in request) is responses_api
    assert request["model"] == ROUTED
    assert request["extra_body"] == {"provider": ROUTING}
    assert request["cache"] == {"namespace": ROUTING_NAMESPACE}


def test_the_routing_enters_the_cache_namespace(tmp_path, monkeypatch):
    enable_cache(str(tmp_path / "cache"))
    plain = {
        kind: _litellm_call_kwargs(request)["cache_key"]
        for kind, request in _harness_requests(ROUTED).items()
    }
    _route(monkeypatch)
    routed = {
        kind: _litellm_call_kwargs(request)["cache_key"]
        for kind, request in _harness_requests(ROUTED).items()
    }
    _route(monkeypatch, slug="example-host/global")
    other_host = {
        kind: _litellm_call_kwargs(request)["cache_key"]
        for kind, request in _harness_requests(ROUTED).items()
    }

    for kind in plain:
        assert plain[kind].startswith(f"{BASE_NAMESPACE}:")
        assert routed[kind].startswith(f"{ROUTING_NAMESPACE}:")
        assert len({plain[kind], routed[kind], other_host[kind]}) == 3
        # LiteLLM's own hash leaves extra_body out, which is why the routing
        # needs a namespace of its own.
        assert routed[kind].rsplit(":", 1)[1] == plain[kind].rsplit(":", 1)[1]


def test_routing_extends_an_effort_namespace(monkeypatch):
    request = {"cache": {"namespace": f"{BASE_NAMESPACE}:{ROUTED}:effort=high"}}
    _route(monkeypatch)

    _apply_openrouter_routing(request, ROUTED)

    assert request["cache"] == {
        "namespace": (
            f"{BASE_NAMESPACE}:{ROUTED}:effort=high:openrouter_provider="
            '{"allow_fallbacks":false,"only":["example-host/us"],'
            '"require_parameters":true}'
        )
    }


def test_ergo_requires_its_endpoint_to_support_every_parameter():
    """OpenRouter refuses a routed request carrying a parameter the endpoint
    does not support, rather than sending it there with the parameter
    dropped, so a probe fails loudly instead of changing the treatment."""
    assert openrouter_routing_for(ERGO) == {
        "only": ["amazon-bedrock/us"],
        "allow_fallbacks": False,
        "require_parameters": True,
    }
    for request in _harness_requests(ERGO).values():
        assert request["extra_body"]["provider"]["require_parameters"] is True


@pytest.mark.parametrize(
    "namespace", [None, f"{BASE_NAMESPACE}:{ROUTED}:effort=high"], ids=["own", "effort"]
)
def test_routing_a_request_twice_changes_nothing(namespace, monkeypatch):
    _route(monkeypatch)
    request = {"model": ROUTED, "extra_body": {"transforms": []}}
    if namespace is not None:
        request["cache"] = {"namespace": namespace}

    _apply_openrouter_routing(request, ROUTED)
    assert request["extra_body"] == {"transforms": [], "provider": ROUTING}
    once = copy.deepcopy(request)
    _apply_openrouter_routing(request, ROUTED)

    assert request == once
    assert request["cache"]["namespace"].count(":openrouter_provider=") == 1
    for builder in ("answers", "repair", "explanations"):
        built = _harness_requests(ROUTED)[builder]
        as_built = copy.deepcopy(built)
        _apply_openrouter_routing(built, ROUTED)
        assert built == as_built


def test_the_fingerprint_records_the_routing_and_a_resume_refuses_a_change(
    tmp_path, monkeypatch
):
    unrouted_card = MODEL_CARDS[ROUTED]
    unrouted = _supervisor(ROUTED, tmp_path, run="unrouted")
    assert "openrouter_provider" not in unrouted.treatment_fingerprint
    unrouted.write_heartbeat()
    _route(monkeypatch)
    routed = _supervisor(ROUTED, tmp_path, run="routed")
    routed.write_heartbeat()

    assert routed.treatment_fingerprint == {
        **unrouted.treatment_fingerprint,
        "openrouter_provider": ROUTING,
    }
    # The same routing resumes; a routing added, changed or removed does not.
    assert _supervisor(ROUTED, tmp_path, run="routed")._validate_resume() is not None
    with pytest.raises(ValueError, match="openrouter_provider"):
        _supervisor(ROUTED, tmp_path, run="unrouted")._validate_resume()
    _route(monkeypatch, slug="example-host/global")
    with pytest.raises(ValueError, match="openrouter_provider"):
        _supervisor(ROUTED, tmp_path, run="routed")._validate_resume()
    monkeypatch.setitem(MODEL_CARDS, ROUTED, unrouted_card)
    with pytest.raises(ValueError, match="openrouter_provider"):
        _supervisor(ROUTED, tmp_path, run="routed")._validate_resume()


def test_a_worker_records_the_routing_beside_its_output(monkeypatch):
    unrouted = _treatment_metadata({"muse-wonder": ROUTED}, True)["muse-wonder"]
    _route(monkeypatch)
    routed = _treatment_metadata({"muse-wonder": ROUTED}, True)["muse-wonder"]

    assert routed == {**unrouted, "openrouter_provider": ROUTING}


@pytest.mark.parametrize(
    "model_id",
    ["gpt-6.2-astra", "gpt-6.3-astra", "claude-opus-5-5", "gemini/gemini-4-neon"],
)
def test_routing_on_an_id_openrouter_does_not_serve_fails_closed(model_id, monkeypatch):
    with pytest.raises(ValueError, match="openrouter_provider"):
        ModelCard(litellm_id=model_id, openrouter_provider=SLUG)
    # A routed card filed under another provider's id still refuses to build.
    monkeypatch.setitem(
        MODEL_CARDS, model_id, ModelCard(litellm_id=ROUTED, openrouter_provider=SLUG)
    )
    with pytest.raises(ValueError, match="openrouter_provider"):
        openrouter_routing_for(model_id)
    with pytest.raises(ValueError, match="openrouter_provider"):
        _harness_requests(model_id)


# OpenRouter serves a model under variant suffixes after ":" too. A card-less
# variant would carry no routing, so any of the model's endpoints could serve it.
VARIANTS = ("nitro", "floor", "free", "thinking")


@pytest.mark.parametrize("variant", VARIANTS)
def test_a_card_less_variant_of_a_routed_model_fails_closed(variant, monkeypatch):
    model_id = f"{ERGO}:{variant}"
    assert MODEL_CARDS.get(model_id) is None
    with pytest.raises(ValueError, match="openrouter_provider"):
        refuse_unrouted_variant(model_id)
    with pytest.raises(ValueError, match="openrouter_provider"):
        openrouter_routing_for(model_id)
    with pytest.raises(ValueError, match="openrouter_provider"):
        _apply_openrouter_routing({"model": model_id}, model_id)
    with pytest.raises(ValueError, match="openrouter_provider"):
        _harness_requests(model_id)
    with pytest.raises(ValueError, match="openrouter_provider"):
        _probe_requests(model_id)
    # A card routed only inside this test refuses its variants the same way.
    routed_variant = f"{ROUTED}:{variant}"
    assert openrouter_routing_for(routed_variant) is None
    _route(monkeypatch)
    with pytest.raises(ValueError, match="openrouter_provider"):
        openrouter_routing_for(routed_variant)


@pytest.mark.parametrize(
    ("model_id", "expected"),
    [
        # A card's own id keeps its routing, or its lack of one.
        (
            ERGO,
            {
                "only": ["amazon-bedrock/us"],
                "allow_fallbacks": False,
                "require_parameters": True,
            },
        ),
        ("openrouter/z-ai/glm-5.3", None),
        # A variant of an unrouted card, and of an id with no card at all.
        ("openrouter/z-ai/glm-5.3:nitro", None),
        ("openrouter/example/no-card:nitro", None),
        ("openrouter/example/no-card", None),
        # Ids OpenRouter does not serve, with and without a colon.
        ("gpt-6.2-astra", None),
        ("gpt-6.3-astra", None),
        ("claude-opus-5-5", None),
        ("example/ergo-1.0:nitro", None),
    ],
)
def test_other_ids_keep_their_routing_lookup(model_id, expected):
    refuse_unrouted_variant(model_id)
    assert openrouter_routing_for(model_id) == expected


ERGO_DATED = "openrouter/amazon/ergo-1.0-20261201"
ERGO_ROUTING = {
    "only": ["amazon-bedrock/us"],
    "allow_fallbacks": False,
    "require_parameters": True,
}


@pytest.mark.parametrize(
    "alias_id",
    [
        ERGO_DATED,
        "openrouter/Amazon/Ergo-1.0-20261201",
        "openrouter/Amazon/Ergo-1.0",
    ],
)
def test_ergo_dated_alias_and_case_variants_resolve_to_us_pin(alias_id):
    assert resolve_openrouter_alias(alias_id) == ERGO
    assert card_for(alias_id) is MODEL_CARDS[ERGO]
    refuse_unrouted_variant(alias_id)
    assert openrouter_routing_for(alias_id) == ERGO_ROUTING
    price = harness._price_override_for(alias_id, alias_id)
    assert price is not None and price[0] == "ergo-1.0"
    for request in _harness_requests(alias_id).values():
        assert request["extra_body"]["provider"] == ERGO_ROUTING
    for request in _probe_requests(alias_id).values():
        assert request["extra_body"]["provider"] == ERGO_ROUTING
    # Provisional card registration resolves the alias first and never installs
    # an unrouted card for the dated slug.
    provisional = onboard.provisional_probe_card(alias_id)
    assert provisional.openrouter_provider == "amazon-bedrock/us"
    with provisional_card(ModelCard(litellm_id=alias_id)) as active:
        assert active is MODEL_CARDS[ERGO]
        assert openrouter_routing_for(alias_id) == ERGO_ROUTING
    assert alias_id not in MODEL_CARDS


@pytest.mark.parametrize("variant", VARIANTS)
@pytest.mark.parametrize("base_id", [ERGO_DATED, "openrouter/Amazon/Ergo-1.0"])
def test_dated_ergo_and_case_variants_with_suffix_fail_closed(base_id, variant):
    model_id = f"{base_id}:{variant}"
    with pytest.raises(ValueError, match="openrouter_provider"):
        refuse_unrouted_variant(model_id)
    with pytest.raises(ValueError, match="openrouter_provider"):
        openrouter_routing_for(model_id)
    with pytest.raises(ValueError, match="openrouter_provider"):
        _apply_openrouter_routing({"model": model_id}, model_id)
    with pytest.raises(ValueError, match="openrouter_provider"):
        _harness_requests(model_id)
    with pytest.raises(ValueError, match="openrouter_provider"):
        _probe_requests(model_id)
    with pytest.raises(ValueError, match="openrouter_provider"):
        onboard.provisional_probe_card(model_id)


def test_ergo_variants_must_keep_the_same_us_pin(monkeypatch):
    variant = f"{ERGO}:nitro"
    dated_variant = f"{ERGO_DATED}:nitro"

    # An unrouted provisional card or a differently-pinned provisional card
    # cannot be registered for a variant of a routed model.
    for bad_card in (
        ModelCard(litellm_id=variant),
        ModelCard(litellm_id=dated_variant),
        ModelCard(litellm_id=variant, openrouter_provider="example-host/us"),
    ):
        with pytest.raises(ValueError, match="openrouter_provider"):
            with provisional_card(bad_card):
                pass
        assert bad_card.litellm_id not in MODEL_CARDS

    # Even if an unrouted or differently-pinned card is placed directly in
    # MODEL_CARDS for the variant or alias, routing guards still refuse it.
    monkeypatch.setitem(MODEL_CARDS, variant, ModelCard(litellm_id=variant))
    with pytest.raises(ValueError, match="openrouter_provider"):
        refuse_unrouted_variant(variant)
    with pytest.raises(ValueError, match="openrouter_provider"):
        openrouter_routing_for(variant)

    monkeypatch.setitem(
        MODEL_CARDS,
        variant,
        ModelCard(litellm_id=variant, openrouter_provider="example-host/us"),
    )
    with pytest.raises(ValueError, match="openrouter_provider"):
        refuse_unrouted_variant(variant)
    with pytest.raises(ValueError, match="openrouter_provider"):
        openrouter_routing_for(variant)

    monkeypatch.setitem(MODEL_CARDS, ERGO_DATED, ModelCard(litellm_id=ERGO_DATED))
    with pytest.raises(ValueError, match="openrouter_provider"):
        refuse_unrouted_variant(ERGO_DATED)
    with pytest.raises(ValueError, match="openrouter_provider"):
        openrouter_routing_for(ERGO_DATED)
    monkeypatch.delitem(MODEL_CARDS, ERGO_DATED)

    # A variant with the exact same US pin is accepted and resolves to Ergo's
    # US price override.
    same_pin = ModelCard(litellm_id=variant, openrouter_provider="amazon-bedrock/us")
    monkeypatch.setitem(MODEL_CARDS, variant, same_pin)
    refuse_unrouted_variant(variant)
    assert openrouter_routing_for(variant) == ERGO_ROUTING
    refuse_unrouted_variant(dated_variant)
    assert openrouter_routing_for(dated_variant) == ERGO_ROUTING
    variant_price = harness._price_override_for(variant, variant)
    assert variant_price is not None and variant_price[0] == "ergo-1.0"
    dated_variant_price = harness._price_override_for(dated_variant, dated_variant)
    assert dated_variant_price is not None and dated_variant_price[0] == "ergo-1.0"


@pytest.mark.parametrize(
    "bad_provider",
    [None, "amazon-bedrock/global"],
    ids=["unrouted", "wrong-pin"],
)
def test_mixed_case_registry_entry_cannot_shadow_ergo_us_pin(monkeypatch, bad_provider):
    mixed = "openrouter/Amazon/Ergo-1.0"
    monkeypatch.setitem(
        MODEL_CARDS,
        mixed,
        ModelCard(litellm_id=mixed, openrouter_provider=bad_provider),
    )
    assert resolve_openrouter_alias(mixed) == ERGO
    with pytest.raises(ValueError, match="openrouter_provider"):
        refuse_unrouted_variant(mixed)
    with pytest.raises(ValueError, match="openrouter_provider"):
        openrouter_routing_for(mixed)
    with pytest.raises(ValueError, match="openrouter_provider"):
        _harness_requests(mixed)
    with pytest.raises(ValueError, match="openrouter_provider"):
        _probe_requests(mixed)


def test_case_normalization_does_not_alter_unrouted_openrouter_ids():
    mixed_unrouted = "openrouter/Meta/Muse-Wonder"
    assert resolve_openrouter_alias(mixed_unrouted) == mixed_unrouted
    assert card_for(mixed_unrouted) is None
    assert openrouter_routing_for(mixed_unrouted) is None


@pytest.mark.parametrize(
    "slug",
    [
        "",
        " example-host/us",
        "example-host/us ",
        "amazon bedrock/us",
        "amazon-bedrock/\tus",
        "amazon-bedrock/us\n",
        "amazon-bedrock//us",
        "/",
        "/us",
        "amazon-bedrock/",
        "amazon-bedrock/us/extra",
        "Amazon-Bedrock/us",
        "-amazon-bedrock/us",
        "amazon-bedrock/us-",
        1,
    ],
)
def test_a_malformed_slug_fails_closed(slug):
    with pytest.raises(ValueError, match="openrouter_provider"):
        ModelCard(litellm_id=ROUTED, openrouter_provider=slug)


@pytest.mark.parametrize(
    "slug",
    ["amazon-bedrock", "amazon-bedrock/us", "morph/fp4", "example-host/us-east-2"],
)
def test_valid_endpoint_slugs_are_accepted(slug):
    card = ModelCard(litellm_id=ROUTED, openrouter_provider=slug)
    assert card.openrouter_provider == slug


def test_conflicting_provider_preferences_fail_closed(monkeypatch):
    _route(monkeypatch)
    request = {"extra_body": {"provider": {"only": ["another-host"]}}}
    with pytest.raises(ValueError, match="provider preferences"):
        _apply_openrouter_routing(request, ROUTED)


def _chat_answer(call: int) -> dict:
    return {
        "id": f"gen-{call}",
        "object": "chat.completion",
        "created": 1_795_000_000,
        "model": "meta/muse-wonder",
        "choices": [
            {
                "index": 0,
                "message": {
                    "role": "assistant",
                    "content": json.dumps({"stub_call": call}),
                },
                "finish_reason": "stop",
            }
        ],
        "usage": {"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15},
    }


@pytest.fixture
def wire(monkeypatch) -> list[dict]:
    sent: list[dict] = []

    def send(self, request, **_kwargs):
        sent.append({"url": str(request.url), "body": json.loads(request.content)})
        return httpx.Response(200, json=_chat_answer(len(sent)), request=request)

    def no_async_send(self, request, **_kwargs):
        raise AssertionError("the harness sends no asynchronous request")

    monkeypatch.setattr(httpx.Client, "send", send)
    monkeypatch.setattr(httpx.AsyncClient, "send", no_async_send)
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-value-not-a-key")
    return sent


def _send_answers() -> tuple[str, bool]:
    """Build the answer request afresh, send it, and say if the cache answered."""
    _, request = _chat_completion_request_kwargs(SCENARIO, VARIABLES, ROUTED)
    response = _run_request_with_wall_timeout(harness.completion, request)
    return response.choices[0].message.content, _response_cache_hit(response)


def test_the_routing_reaches_openrouter_and_never_shares_an_answer(
    wire, tmp_path, monkeypatch
):
    """A routed request reaches OpenRouter with ``provider`` at the top of the
    body, and the disk cache answers a routed and an unrouted request for the
    same prompt only from their own stored answers."""
    enable_cache(str(tmp_path / "cache"))
    unrouted_card = MODEL_CARDS[ROUTED]

    plain, plain_hit = _send_answers()
    _route(monkeypatch)
    routed, routed_hit = _send_answers()

    assert (plain_hit, routed_hit) == (False, False)
    assert len(wire) == 2, "the routed request replayed the unrouted answer"
    assert [sent["url"] for sent in wire] == [
        "https://openrouter.ai/api/v1/chat/completions"
    ] * 2
    assert "provider" not in wire[0]["body"]
    assert wire[1]["body"]["provider"] == ROUTING
    assert {k: v for k, v in wire[1]["body"].items() if k != "provider"} == wire[0][
        "body"
    ]
    assert "openrouter_provider=" not in json.dumps(wire)  # the namespace stays local

    assert _send_answers() == (routed, True)
    monkeypatch.setitem(MODEL_CARDS, ROUTED, unrouted_card)
    assert _send_answers() == (plain, True)
    assert len(wire) == 2
    assert plain != routed


# --- Cache-write cost through LiteLLM's OpenRouter response path -------------
#
# OpenRouter reports cache traffic in ``usage.prompt_tokens_details``:
# ``cached_tokens`` (reads) and ``cache_write_tokens`` (writes), beside
# ``prompt_tokens``, ``completion_tokens`` and its own ``cost``. LiteLLM 1.95.0's
# OpenRouter transformation keeps that block: OpenrouterConfig.transform_response
# goes through the OpenAI one, which builds ``litellm.Usage(**usage)``, and
# ``PromptTokensDetailsWrapper`` keeps ``cache_write_tokens`` (its canonical
# name for writes). The harness's extractor then prices the counts at Ergo's
# override. The test sends the request through LiteLLM, so a release that
# dropped or renamed the field would fail it.

ERGO_USAGE = {
    "prompt_tokens": 1_000_000,
    "completion_tokens": 1_000_000,
    "total_tokens": 2_000_000,
    "prompt_tokens_details": {"cached_tokens": 500_000, "cache_write_tokens": 250_000},
    "completion_tokens_details": {"reasoning_tokens": 600_000},
    # OpenRouter's own figure, kept apart from the reconstruction.
    "cost": 3.5,
}


def test_ergos_cache_writes_and_reads_are_priced_at_amazons_us_rates(monkeypatch):
    sent: list[dict] = []

    def send(self, request, **_kwargs):
        sent.append(json.loads(request.content))
        answer = {
            **_chat_answer(len(sent)),
            "model": "amazon/ergo-1.0",
            "provider": "Amazon Bedrock",
            "usage": ERGO_USAGE,
        }
        return httpx.Response(200, json=answer, request=request)

    monkeypatch.setattr(httpx.Client, "send", send)
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-value-not-a-key")
    messages, request = _chat_completion_request_kwargs(SCENARIO, VARIABLES, ERGO)

    response = _run_request_with_wall_timeout(harness.completion, request)
    usage = _extract_usage_metadata(
        response, ERGO, messages, response.choices[0].message.content or ""
    )

    assert len(sent) == 1
    assert sent[0]["provider"] == openrouter_routing_for(ERGO)
    assert usage["prompt_tokens"] == 1_000_000
    assert usage["completion_tokens"] == 1_000_000
    assert usage["reasoning_tokens"] == 600_000
    assert usage["cached_prompt_tokens"] == 500_000
    assert usage["cache_write_prompt_tokens"] == 250_000
    # 250,000 uncached at $1.10, 500,000 cache reads at $0.033, 250,000 cache
    # writes at $1.375 and 1M output at $3.30 per 1M. With the writes at the
    # input rate the total would be $3.8665; with the reads there, $4.46875.
    expected = (
        250_000 * 1.10 + 500_000 * 0.033 + 250_000 * 1.375 + 1_000_000 * 3.30
    ) / 1_000_000
    assert expected == pytest.approx(3.93525)
    assert usage["reconstructed_cost_usd"] == pytest.approx(expected)
    assert usage["total_cost_usd"] == pytest.approx(expected)
    assert usage["cost_is_estimated"] is False
    assert usage["provider_reported_cost_usd"] == pytest.approx(3.5)
