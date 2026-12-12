"""Gauntlet decision-tree tests with mocked provider responses."""

from __future__ import annotations

import json
from contextlib import contextmanager
from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from policybench import eval_no_tools as harness
from policybench.completion_budget import completion_budget_from_kwargs
from policybench.model_cards import MODEL_CARDS, ModelCard, card_for
from policybench.onboard import (
    PROBE_TIMEOUT_SECONDS,
    format_report,
    provisional_probe_card,
    run_gauntlet,
)
from policybench.scenarios import Person, Scenario

FULL_VARS = [f"var_{i}" for i in range(16)]


@pytest.fixture(scope="module")
def scenario():
    # Synthetic scenario: generate_scenarios() loads the certified Microcosm
    # frame, which is far too heavy for CI runners.
    return Scenario(
        id="scenario_000",
        state="CA",
        filing_status="SINGLE",
        adults=[Person(name="adult_1", age=35, employment_income=30_000.0)],
    )


def fake_response(
    variables=None, tokens=200, finish="stop", tool_call=True, empty=False
):
    if empty:
        message = SimpleNamespace(content=None, tool_calls=None, function_call=None)
    elif tool_call:
        import json

        arguments = json.dumps(
            {"outputs": {v: {"value": 1, "explanation": "x"} for v in variables}}
        )
        call = SimpleNamespace(
            function=SimpleNamespace(name="submit_outputs", arguments=arguments)
        )
        message = SimpleNamespace(content=None, tool_calls=[call], function_call=None)
    else:
        import json

        content = json.dumps(
            {"outputs": {v: {"value": 1, "explanation": "x"} for v in variables}}
        )
        message = SimpleNamespace(content=content, tool_calls=None, function_call=None)
    return SimpleNamespace(
        choices=[SimpleNamespace(message=message, finish_reason=finish)],
        usage=SimpleNamespace(completion_tokens=tokens, cost=0.002),
    )


def fake_responses_response(variables, tokens=200):
    import json

    arguments = json.dumps(
        {"outputs": {v: {"value": 1, "explanation": "x"} for v in variables}}
    )
    return SimpleNamespace(
        output=[
            SimpleNamespace(
                type="function_call",
                name="submit_outputs",
                arguments=arguments,
            )
        ],
        output_text=None,
        status="completed",
        usage=SimpleNamespace(
            input_tokens=100,
            output_tokens=tokens,
            total_tokens=100 + tokens,
            cost=0.002,
        ),
    )


def fake_responses_json_response(variables, tokens=200):
    import json

    content = json.dumps(
        {"outputs": {v: {"value": 1, "explanation": "x"} for v in variables}}
    )
    return SimpleNamespace(
        output=[
            SimpleNamespace(
                type="message",
                content=[SimpleNamespace(type="output_text", text=content)],
            )
        ],
        output_text=content,
        status="completed",
        usage=SimpleNamespace(
            input_tokens=100,
            output_tokens=tokens,
            total_tokens=100 + tokens,
            cost=0.002,
        ),
    )


def test_clean_tool_model_gets_tool_contract(scenario):
    def respond(messages, **kwargs):
        tools = kwargs.get("tools")
        variables = (
            list(
                tools[0]["function"]["parameters"]["properties"]["outputs"][
                    "properties"
                ]
            )
            if tools
            else FULL_VARS
        )
        return fake_response(variables=variables, tool_call=bool(tools))

    with patch("policybench.onboard.completion", side_effect=respond):
        report = run_gauntlet("openrouter/example/clean", scenario, FULL_VARS)
    assert report.card.answer_contract == "tool"
    assert report.card.explanation_chunk_size is None
    assert report.card.request_timeout_seconds is None
    assert report.card.expected_cost_per_scenario_usd == pytest.approx(0.002)


def test_small_probe_uses_supplied_country_variables(scenario):
    uk_scenario = Scenario(
        id=scenario.id,
        state="",
        filing_status=None,
        adults=scenario.adults,
        country="uk",
        source_dataset="enhanced_frs_2023_24",
    )
    uk_variables = [
        "income_tax",
        "national_insurance",
        "capital_gains_tax",
        "child_benefit",
        "universal_credit",
    ]
    requested = []

    def respond(messages, **kwargs):
        variables = list(
            kwargs["tools"][0]["function"]["parameters"]["properties"]["outputs"][
                "properties"
            ]
        )
        requested.append(variables)
        return fake_response(variables=variables)

    with patch("policybench.onboard.completion", side_effect=respond):
        report = run_gauntlet("openrouter/example/uk-clean", uk_scenario, uk_variables)

    assert report.card is not None
    assert requested[0] == uk_variables[:3]
    assert requested[1] == uk_variables


def test_gpt_model_probe_uses_responses_api_like_production(scenario):
    calls = []

    def respond(**kwargs):
        calls.append(kwargs)
        tool = kwargs["tools"][0]
        variables = list(tool["parameters"]["properties"]["outputs"]["properties"])
        return fake_responses_response(variables)

    with (
        patch("policybench.onboard.responses", side_effect=respond),
        patch(
            "policybench.onboard.completion",
            side_effect=AssertionError("GPT probes must not use Chat Completions"),
        ),
    ):
        report = run_gauntlet("gpt-5.6-sol", scenario, FULL_VARS)

    assert report.card.answer_contract == "tool"
    assert report.card.explanation_chunk_size is None
    assert len(calls) == 2
    assert all(call["model"] == "gpt-5.6-sol" for call in calls)
    assert all("input" in call and "messages" not in call for call in calls)
    assert all(call["max_output_tokens"] == 16_384 for call in calls)
    assert all(call["timeout"] == 300 for call in calls)


def test_gpt_responses_tool_rejection_falls_back_to_json(scenario):
    def respond(**kwargs):
        if kwargs.get("tools"):
            raise RuntimeError("tool_choice incompatible with this model")
        requested = [variable for variable in FULL_VARS if variable in kwargs["input"]]
        return fake_responses_json_response(requested)

    with (
        patch("policybench.onboard.responses", side_effect=respond),
        patch(
            "policybench.onboard.completion",
            side_effect=AssertionError("GPT probes must not use Chat Completions"),
        ),
    ):
        report = run_gauntlet("gpt-5.6-sol", scenario, FULL_VARS)

    assert [probe.name for probe in report.probes] == [
        "tool-3var",
        "json-3var",
        "json-full",
    ]
    assert report.card.answer_contract == "json"
    assert report.card.explanation_chunk_size is None


def test_tool_rejection_falls_to_json(scenario):
    def respond(messages, **kwargs):
        if kwargs.get("tools"):
            raise RuntimeError(
                "BadRequestError: tool_choice incompatible with thinking"
            )
        return fake_response(variables=_requested(messages), tool_call=False)

    def _requested(messages):
        text = messages[0]["content"]
        return [v for v in (FULL_VARS + ["payroll_tax", "snap", "ssi"]) if v in text]

    with patch("policybench.onboard.completion", side_effect=respond):
        report = run_gauntlet("openrouter/example/no-tools", scenario, FULL_VARS)
    assert report.card.answer_contract == "json"
    names = [p.name for p in report.probes]
    assert names == ["tool-3var", "json-3var", "json-full"]


def test_ceiling_burn_on_full_probe_is_not_scorable(scenario):
    calls = {"n": 0}

    def respond(messages, **kwargs):
        calls["n"] += 1
        text = messages[0]["content"]
        requested = [
            v for v in (FULL_VARS + ["payroll_tax", "snap", "ssi"]) if v in text
        ]
        if len(requested) > 3:
            return fake_response(tokens=16_384, finish="length", empty=True)
        return fake_response(variables=requested, tool_call=bool(kwargs.get("tools")))

    with patch("policybench.onboard.completion", side_effect=respond):
        report = run_gauntlet("openrouter/example/burner", scenario, FULL_VARS)
    assert report.card is None
    assert "canonical whole-scenario prompt" in report.unscorable_reason
    assert "NOT SCORABLE" in format_report(report)


def test_no_viable_contract_yields_no_card(scenario):
    def respond(messages, **kwargs):
        raise RuntimeError("nope")

    with patch("policybench.onboard.completion", side_effect=respond):
        report = run_gauntlet("openrouter/example/dead", scenario, FULL_VARS)
    assert report.card is None
    assert "NOT SCORABLE" in format_report(report)


def test_slow_probes_earn_extended_timeout(scenario):
    clock = {"t": 0.0}

    def fake_time():
        clock["t"] += 200.0
        return clock["t"]

    def respond(messages, **kwargs):
        tools = kwargs.get("tools")
        variables = (
            list(
                tools[0]["function"]["parameters"]["properties"]["outputs"][
                    "properties"
                ]
            )
            if tools
            else FULL_VARS
        )
        return fake_response(variables=variables, tool_call=bool(tools))

    with (
        patch("policybench.onboard.completion", side_effect=respond),
        patch("policybench.onboard.time.time", side_effect=fake_time),
    ):
        report = run_gauntlet("openrouter/example/slow", scenario, FULL_VARS)
    assert report.card.request_timeout_seconds == 600


def test_credit_errors_abort_without_card(scenario):
    def respond(messages, **kwargs):
        if kwargs.get("tools"):
            variables = list(
                kwargs["tools"][0]["function"]["parameters"]["properties"]["outputs"][
                    "properties"
                ]
            )
            if len(variables) > 3:
                raise RuntimeError(
                    "This request requires more credits, or fewer max_tokens."
                )
            return fake_response(variables=variables, tool_call=True)
        return fake_response(variables=FULL_VARS, tool_call=False)

    with patch("policybench.onboard.completion", side_effect=respond):
        report = run_gauntlet("openrouter/example/broke", scenario, FULL_VARS)
    assert report.card is None
    assert "environment error" in report.aborted
    assert "no card derived" in format_report(report)


@pytest.mark.parametrize(
    "message",
    [
        "NotFoundError: model gpt-5.6-sol does not exist or you do not have access",
        "PermissionDeniedError: permission denied for this organization",
        "PermissionDeniedError: permission denied by provider routing",
        "RateLimitError: insufficient_quota; exceeded your current quota",
    ],
)
def test_rollout_access_errors_abort_without_shaping_card(scenario, message):
    with patch("policybench.onboard.responses", side_effect=RuntimeError(message)):
        report = run_gauntlet("gpt-5.6-sol", scenario, FULL_VARS)

    assert len(report.probes) == 1
    assert report.probes[0].environment_error
    assert report.card is None
    assert "environment error" in report.aborted


def test_transient_provider_error_aborts_without_falling_back_contract(scenario):
    with patch(
        "policybench.onboard.completion",
        side_effect=RuntimeError("RateLimitError: 429 Too Many Requests"),
    ):
        report = run_gauntlet("openrouter/example/rate-limited", scenario, FULL_VARS)

    assert len(report.probes) == 1
    assert report.card is None
    assert "environment error" in report.aborted


# --- The probe card -------------------------------------------------------
#
# The probes build their requests through the harness, which reads the
# model's card. A model with no card yet is probed under the provisional
# thinking-class card the gauntlet derives, served by card_for only while
# the probes run.

CARDLESS_GPT6 = "gpt-6.9-onboard-test"
# gpt-6.1-sol's 3-variable probe once it had a card (model_cards.py notes).
GPT61_SOL_PROBE_TOKENS = 735


def _tool_variables(kwargs):
    """The outputs a forced-tool probe asked for, on either transport."""
    tool = kwargs["tools"][0]
    parameters = tool.get("parameters") or tool["function"]["parameters"]
    return list(parameters["properties"]["outputs"]["properties"])


def _answer_every_probe(calls, seen_cards=None):
    """A provider that answers every forced-tool probe on either transport."""

    def respond(**kwargs):
        calls.append(kwargs)
        if seen_cards is not None:
            seen_cards.append(card_for(kwargs["model"]))
        variables = _tool_variables(kwargs)
        if "input" in kwargs:
            return fake_responses_response(variables)
        return fake_response(variables=variables)

    return respond


@contextmanager
def _provider(respond):
    with (
        patch("policybench.onboard.responses", side_effect=respond),
        patch("policybench.onboard.completion", side_effect=respond),
    ):
        yield


def fake_responses_incomplete(budget):
    """A reasoning model that spends the whole budget thinking: no answer."""
    return SimpleNamespace(
        output=[SimpleNamespace(type="reasoning", summary=[])],
        output_text=None,
        status="incomplete",
        usage=SimpleNamespace(
            input_tokens=100,
            output_tokens=budget,
            total_tokens=100 + budget,
            cost=0.001,
        ),
    )


def test_cardless_reasoning_model_is_probed_under_the_thinking_budget(scenario):
    """gpt-6.1-sol, 2026-09-29: probed before its card existed, both
    3-variable probes stopped incomplete at the 384-token non-thinking budget
    and the gauntlet reported the model NOT SCORABLE."""
    assert card_for(CARDLESS_GPT6) is None
    # No family prefix covers gpt-6, so card-less it gets the default budget:
    # 96 + 96 per variable.
    assert harness._completion_controls(
        CARDLESS_GPT6, include_explanations=True, variables=FULL_VARS[:3]
    ) == {"max_completion_tokens": 384}

    calls, seen_cards = [], []

    def respond(**kwargs):
        calls.append(kwargs)
        seen_cards.append(card_for(CARDLESS_GPT6))
        budget = kwargs["max_output_tokens"]
        if budget < GPT61_SOL_PROBE_TOKENS:
            return fake_responses_incomplete(budget)
        return fake_responses_response(
            _tool_variables(kwargs), tokens=GPT61_SOL_PROBE_TOKENS
        )

    with (
        patch("policybench.onboard.responses", side_effect=respond),
        patch(
            "policybench.onboard.completion",
            side_effect=AssertionError("GPT probes must not use Chat Completions"),
        ),
    ):
        report = run_gauntlet(CARDLESS_GPT6, scenario, FULL_VARS)

    assert [call["max_output_tokens"] for call in calls] == [16_384, 16_384]
    assert [call["timeout"] for call in calls] == [300, 300]
    assert [probe.name for probe in report.probes] == ["tool-3var", "tool-full"]
    assert all(probe.ok for probe in report.probes)
    assert report.card is not None
    assert report.card.answer_contract == "tool"
    assert report.card.thinking_budget is True

    provisional = ModelCard(litellm_id=CARDLESS_GPT6, thinking_budget=True)
    assert seen_cards == [provisional, provisional]
    assert report.probe_card == provisional
    assert report.probe_card_provisional is True
    assert [(p.completion_budget, p.timeout_seconds) for p in report.probes] == [
        (16_384, 300),
        (16_384, 300),
    ]
    assert card_for(CARDLESS_GPT6) is None


@pytest.mark.parametrize(
    ("model_id", "budget_key"),
    [
        # Card-less, these got 384 tokens for 3 variables (default), 4,096
        # (claude- family) and 4,096 as max_tokens at 420s (xai/ family).
        ("openrouter/example/reasoner", "max_completion_tokens"),
        ("claude-onboard-test", "max_completion_tokens"),
        ("xai/grok-onboard-test", "max_tokens"),
    ],
)
def test_cardless_chat_probes_carry_the_thinking_class_budget(
    scenario, model_id, budget_key
):
    assert card_for(model_id) is None
    calls = []
    with _provider(_answer_every_probe(calls)):
        report = run_gauntlet(model_id, scenario, FULL_VARS)

    assert all("input" not in call for call in calls)
    assert [call[budget_key] for call in calls] == [16_384, 16_384]
    assert [call["timeout"] for call in calls] == [300, 300]
    assert report.probe_card == provisional_probe_card(model_id)
    assert report.probe_card_provisional is True
    assert card_for(model_id) is None


@pytest.mark.parametrize(
    ("model_id", "budgets", "timeout"),
    [
        # No thinking budget on the card: the claude- family budget, and the
        # 240s probe floor over the family's 120s.
        ("claude-sonnet-4-6", [4_096, 4_096], PROBE_TIMEOUT_SECONDS),
        # The card's own completion_token_cap and timeout.
        ("openrouter/moonshotai/kimi-k3", [49_152, 49_152], 1_200),
        ("xai/grok-4.7", [16_384, 16_384], 1_800),
    ],
)
def test_carded_model_keeps_probing_under_its_own_card(
    scenario, model_id, budgets, timeout
):
    card = MODEL_CARDS[model_id]
    calls = []
    with _provider(_answer_every_probe(calls)):
        report = run_gauntlet(model_id, scenario, FULL_VARS)

    assert [completion_budget_from_kwargs(call) for call in calls] == budgets
    assert [call["timeout"] for call in calls] == [timeout, timeout]
    assert report.probe_card is card
    assert report.probe_card_provisional is False
    assert MODEL_CARDS[model_id] is card


@pytest.mark.parametrize("model_id", sorted(MODEL_CARDS))
def test_every_carded_model_probes_exactly_as_the_harness_sends(scenario, model_id):
    """For a model with a card, the provisional card never takes effect: each
    probe's budget and timeout are the harness's own for that card."""
    calls = []
    with _provider(_answer_every_probe(calls)):
        report = run_gauntlet(model_id, scenario, FULL_VARS)

    expected = [
        (
            completion_budget_from_kwargs(
                harness._completion_controls(
                    model_id, include_explanations=True, variables=variables
                )
            ),
            max(PROBE_TIMEOUT_SECONDS, harness._request_timeout_seconds(model_id)),
        )
        for variables in (FULL_VARS[:3], FULL_VARS)
    ]
    assert [
        (completion_budget_from_kwargs(call), call["timeout"]) for call in calls
    ] == expected
    assert report.probe_card is MODEL_CARDS[model_id]
    assert report.probe_card_provisional is False


# --- OpenRouter routing ----------------------------------------------------
#
# A card that routes its model to one OpenRouter endpoint (openrouter_provider)
# has its probes sent there alone, so the card the gauntlet derives, the
# report's dict and the suggested card in its text keep that routing. A model
# with no card, or with an unrouted card, derives the card it did before
# routing existed, and its report leaves openrouter_provider out, so it is
# byte for byte the report it was. A card-less OpenRouter variant of a routed
# model is refused before any probe.

ROUTED_ONBOARD_TEST = "openrouter/example/routed-onboard-test"
ROUTED_ONBOARD_SLUG = "example-host/us"
SUGGESTED_CARD_HEADING = "Suggested ModelCard (add to policybench/model_cards.py):"
# ModelCard's fields, in order, before openrouter_provider existed (bd6e0c07).
PRE_ROUTING_CARD_FIELDS = [
    "litellm_id",
    "answer_contract",
    "explanation_chunk_size",
    "request_timeout_seconds",
    "thinking_budget",
    "completion_token_cap",
    "provider_max_completion_tokens",
    "expected_cost_per_scenario_usd",
    "notes",
]


def _pre_routing_record(card: ModelCard) -> dict:
    """An unrouted card as a report records it: the fields it had before
    routing existed, without the unset ``openrouter_provider``."""
    assert card.openrouter_provider is None
    return {name: getattr(card, name) for name in PRE_ROUTING_CARD_FIELDS}


def _suggested_card(text: str) -> dict:
    """The suggested card a report prints, read back from its JSON."""
    return json.loads(text.split(f"{SUGGESTED_CARD_HEADING}\n", 1)[1])


@pytest.mark.parametrize(
    ("model_id", "slug"),
    [
        (ROUTED_ONBOARD_TEST, ROUTED_ONBOARD_SLUG),
        ("openrouter/amazon/ergo-1.0", "amazon-bedrock/us"),
    ],
)
def test_a_routed_card_keeps_its_routing_in_the_derived_card_and_report(
    scenario, model_id, slug
):
    routed = ModelCard(
        litellm_id=ROUTED_ONBOARD_TEST,
        thinking_budget=True,
        openrouter_provider=ROUTED_ONBOARD_SLUG,
    )
    calls = []
    with (
        patch.dict(MODEL_CARDS, {ROUTED_ONBOARD_TEST: routed}),
        _provider(_answer_every_probe(calls)),
    ):
        own = card_for(model_id)
        assert own.openrouter_provider == slug
        assert provisional_probe_card(model_id).openrouter_provider == slug
        report = run_gauntlet(model_id, scenario, FULL_VARS)

    routing = {"only": [slug], "allow_fallbacks": False, "require_parameters": True}
    assert len(calls) == 2
    assert all(call["extra_body"] == {"provider": routing} for call in calls)
    assert report.probe_card is own
    assert report.card == ModelCard(
        litellm_id=model_id,
        answer_contract="tool",
        thinking_budget=True,
        openrouter_provider=slug,
        expected_cost_per_scenario_usd=report.card.expected_cost_per_scenario_usd,
        notes=report.card.notes,
    )
    record = report.to_dict()
    assert record["card"]["openrouter_provider"] == slug
    assert record["probe_card"]["openrouter_provider"] == slug
    text = format_report(report)
    assert f"openrouter_provider={slug!r}" in text
    suggested = _suggested_card(text)
    assert suggested["openrouter_provider"] == slug
    assert ModelCard(**suggested) == report.card


@pytest.mark.parametrize(
    "model_id",
    [
        # No card: probed under the provisional card.
        "openrouter/example/clean",
        # Unrouted cards, on OpenRouter and on a first-party API.
        "openrouter/moonshotai/kimi-k3",
        "xai/grok-4.7",
    ],
)
def test_an_unrouted_card_derives_and_reports_no_routing(scenario, model_id):
    own = card_for(model_id)
    assert own is None or own.openrouter_provider is None
    assert provisional_probe_card(model_id) == ModelCard(
        litellm_id=model_id, thinking_budget=True
    )
    calls = []
    with _provider(_answer_every_probe(calls)):
        report = run_gauntlet(model_id, scenario, FULL_VARS)

    assert len(calls) == 2
    assert all("provider" not in call.get("extra_body", {}) for call in calls)
    # The thinking-class card plus the probe findings, as before routing.
    assert report.card == ModelCard(
        litellm_id=model_id,
        answer_contract="tool",
        thinking_budget=True,
        expected_cost_per_scenario_usd=report.card.expected_cost_per_scenario_usd,
        notes=report.card.notes,
    )
    # The report leaves the unset routing out: the card in its dict and in its
    # text are the pre-routing card, field for field and in the same order.
    record = report.to_dict()
    assert "openrouter_provider" not in json.dumps(record)
    pre_routing = {name: getattr(report.card, name) for name in PRE_ROUTING_CARD_FIELDS}
    assert list(record["card"]) == PRE_ROUTING_CARD_FIELDS
    assert record["card"] == pre_routing
    assert list(record["probe_card"]) == PRE_ROUTING_CARD_FIELDS
    text = format_report(report)
    assert "openrouter_provider" not in text
    assert text.endswith(
        f"{SUGGESTED_CARD_HEADING}\n{json.dumps(pre_routing, indent=2)}"
    )
    suggested = _suggested_card(text)
    assert ModelCard(**suggested) == report.card


@pytest.mark.parametrize("variant", ["nitro", "floor"])
def test_a_card_less_variant_of_a_routed_model_is_refused_before_any_probe(
    scenario, variant
):
    model_id = f"openrouter/amazon/ergo-1.0:{variant}"
    assert card_for(model_id) is None
    cards_before = dict(MODEL_CARDS)
    calls = []
    with _provider(_answer_every_probe(calls)):
        with pytest.raises(ValueError, match="openrouter_provider"):
            provisional_probe_card(model_id)
        with pytest.raises(ValueError, match="openrouter_provider"):
            run_gauntlet(model_id, scenario, FULL_VARS)

    assert calls == []
    assert MODEL_CARDS == cards_before
    # A variant of an unrouted card is probed as any card-less id is.
    with _provider(_answer_every_probe(calls)):
        report = run_gauntlet(
            f"openrouter/moonshotai/kimi-k3:{variant}", scenario, FULL_VARS
        )
    assert len(calls) == 2
    assert report.probe_card_provisional is True
    assert all("provider" not in call.get("extra_body", {}) for call in calls)


class _MalformedResponse:
    """A provider response whose every field read fails outside the probe's
    request guard, so the error escapes run_gauntlet."""

    def __getattr__(self, name):
        raise ValueError(f"malformed provider response: no {name}")


def _scripted_provider(model_id, outcomes, seen_cards):
    script = iter(outcomes)

    def respond(**kwargs):
        seen_cards.append(card_for(model_id))
        outcome = next(script)
        variables = _tool_variables(kwargs) if kwargs.get("tools") else FULL_VARS
        responses_api = "input" in kwargs
        if outcome == "refuse":
            raise RuntimeError("BadRequestError: tool_choice is not supported")
        if outcome == "credits":
            raise RuntimeError("This request requires more credits")
        if outcome == "interrupt":
            raise KeyboardInterrupt
        if outcome == "malformed":
            return _MalformedResponse()
        if outcome == "burn":
            budget = completion_budget_from_kwargs(kwargs)
            if responses_api:
                return fake_responses_incomplete(budget)
            return fake_response(tokens=budget, finish="length", empty=True)
        if responses_api:
            if kwargs.get("tools"):
                return fake_responses_response(variables)
            return fake_responses_json_response(variables)
        return fake_response(variables=variables, tool_call=bool(kwargs.get("tools")))

    return respond


GAUNTLET_OUTCOMES = ("answer", "burn", "refuse", "credits", "malformed", "interrupt")
OUTCOME_MODEL_IDS = (
    CARDLESS_GPT6,
    "openrouter/example/reasoner",
    "xai/grok-onboard-test",
    "gpt-6.1-sol",
    "claude-sonnet-4-6",
    "openrouter/moonshotai/kimi-k3",
)


@pytest.mark.parametrize("model_id", OUTCOME_MODEL_IDS)
@pytest.mark.parametrize(
    ("first_probe", "escapes"),
    [
        ("refuse", None),
        ("credits", None),
        ("malformed", ValueError),
        ("interrupt", KeyboardInterrupt),
    ],
)
def test_model_cards_unchanged_when_a_probe_raises(
    scenario, model_id, first_probe, escapes
):
    before = dict(MODEL_CARDS)
    own_card = card_for(model_id)
    seen_cards = []
    respond = _scripted_provider(model_id, [first_probe, "refuse"], seen_cards)

    with _provider(respond):
        if escapes is None:
            report = run_gauntlet(model_id, scenario, FULL_VARS)
            assert report.card is None
        else:
            with pytest.raises(escapes):
                run_gauntlet(model_id, scenario, FULL_VARS)

    # The probe ran under the card in effect, and that card is gone again.
    assert seen_cards[0] == (own_card or provisional_probe_card(model_id))
    assert MODEL_CARDS.keys() == before.keys()
    assert all(MODEL_CARDS[key] is card for key, card in before.items())
    assert card_for(model_id) is own_card


@settings(max_examples=150, deadline=None)
@given(
    model_id=st.sampled_from(OUTCOME_MODEL_IDS),
    outcomes=st.lists(st.sampled_from(GAUNTLET_OUTCOMES), min_size=3, max_size=3),
)
def test_model_cards_unchanged_after_any_gauntlet_outcome(scenario, model_id, outcomes):
    """Invariant: whatever the probes return or raise, run_gauntlet leaves
    MODEL_CARDS exactly as it found it, and every probe ran under the card
    in effect (the model's own, else the provisional one)."""
    before = dict(MODEL_CARDS)
    own_card = card_for(model_id)
    seen_cards = []
    with _provider(_scripted_provider(model_id, outcomes, seen_cards)):
        try:
            run_gauntlet(model_id, scenario, FULL_VARS)
        except (ValueError, KeyboardInterrupt):
            pass

    assert seen_cards
    assert set(seen_cards) == {own_card or provisional_probe_card(model_id)}
    assert MODEL_CARDS.keys() == before.keys()
    assert all(MODEL_CARDS[key] is card for key, card in before.items())
    assert card_for(model_id) is own_card


CARDLESS_PREFIXES = (
    "gpt-6.",
    "gpt-5.",
    "claude-",
    "xai/",
    "gemini/",
    "deepseek/",
    "openrouter/example/",
    "",
)


@settings(max_examples=80, deadline=None)
@given(
    prefix=st.sampled_from(CARDLESS_PREFIXES),
    suffix=st.text(alphabet="abcdefghijklmnopqrstuvwxyz0123456789-.", max_size=8),
    variable_count=st.integers(min_value=3, max_value=24),
)
def test_automatic_probe_card_matches_a_hand_written_provisional_card(
    scenario, prefix, suffix, variable_count
):
    """Differential: probing a card-less model sends exactly the requests the
    old workaround did (a hand-written thinking-budget card registered before
    onboarding), and derives the same card."""
    model_id = f"{prefix}onboard-{suffix}"
    assert card_for(model_id) is None
    variables = [f"var_{i}" for i in range(variable_count)]

    automatic_calls = []
    with _provider(_answer_every_probe(automatic_calls)):
        automatic = run_gauntlet(model_id, scenario, variables)
    assert card_for(model_id) is None

    hand_written_calls = []
    hand_written_card = ModelCard(litellm_id=model_id, thinking_budget=True)
    with (
        patch.dict(MODEL_CARDS, {model_id: hand_written_card}),
        _provider(_answer_every_probe(hand_written_calls)),
    ):
        hand_written = run_gauntlet(model_id, scenario, variables)

    assert automatic_calls == hand_written_calls
    assert automatic.card == hand_written.card
    assert automatic.probe_card == hand_written.probe_card == hand_written_card
    assert automatic.probe_card_provisional is True
    assert hand_written.probe_card_provisional is False
    # The derived card is the probe card plus the probe findings.
    assert (
        replace(
            automatic.card,
            answer_contract=None,
            request_timeout_seconds=None,
            expected_cost_per_scenario_usd=None,
            notes="",
        )
        == automatic.probe_card
    )


def test_report_records_the_provisional_probe_card(scenario):
    calls = []
    with _provider(_answer_every_probe(calls)):
        report = run_gauntlet(CARDLESS_GPT6, scenario, FULL_VARS)
    text = format_report(report)

    assert (
        "Probe card: provisional (thinking_budget=True). The model has no card" in text
    )
    assert "s of 300s, tokens=200 of 16384, finish=" in text
    payload = json.loads(json.dumps(report.to_dict()))
    assert payload["probe_card"] == _pre_routing_record(
        provisional_probe_card(CARDLESS_GPT6)
    )
    assert payload["probe_card_provisional"] is True
    assert [probe["completion_budget"] for probe in payload["probes"]] == [
        16_384,
        16_384,
    ]
    assert [probe["timeout_seconds"] for probe in payload["probes"]] == [300, 300]


def test_report_records_the_existing_probe_card(scenario):
    calls = []
    with _provider(_answer_every_probe(calls)):
        report = run_gauntlet("claude-sonnet-4-6", scenario, FULL_VARS)
    text = format_report(report)

    assert (
        "Probe card: the model's card in policybench/model_cards.py "
        "(provider_max_completion_tokens=64000)." in text
    )
    assert "tokens=200 of 4096" in text
    payload = report.to_dict()
    assert payload["probe_card"] == _pre_routing_record(
        MODEL_CARDS["claude-sonnet-4-6"]
    )
    assert payload["probe_card_provisional"] is False


@pytest.mark.parametrize(
    ("first_probe", "verdict"),
    [
        ("answer", "Suggested ModelCard"),
        ("credits", "ABORTED"),
        ("burn", "NOT SCORABLE"),
    ],
)
def test_every_verdict_names_the_probe_card(scenario, first_probe, verdict):
    seen_cards = []
    outcomes = [first_probe, first_probe, first_probe]
    with _provider(_scripted_provider(CARDLESS_GPT6, outcomes, seen_cards)):
        report = run_gauntlet(CARDLESS_GPT6, scenario, FULL_VARS)
    text = format_report(report)

    assert verdict in text
    assert "Probe card: provisional (thinking_budget=True)" in text


def test_probe_that_fails_before_sending_records_no_budget(scenario):
    with patch(
        "policybench.onboard._probe_request",
        side_effect=RuntimeError("could not build the request"),
    ):
        report = run_gauntlet("openrouter/example/broken", scenario, FULL_VARS)

    assert report.probes[0].completion_budget is None
    assert report.probes[0].timeout_seconds is None
    assert "s of ?, tokens=None of ?," in format_report(report)
    assert card_for("openrouter/example/broken") is None


def test_failed_request_records_the_budget_and_timeout_it_was_sent_with(scenario):
    """A probe whose request raises (a refusal, a timeout) still records the
    budget and timeout it ran under, so a timed-out probe can be diagnosed."""
    with patch(
        "policybench.onboard.completion",
        side_effect=RuntimeError("BadRequestError: tool_choice is not supported"),
    ):
        report = run_gauntlet("openrouter/example/refuser", scenario, FULL_VARS)

    assert [probe.name for probe in report.probes] == ["tool-3var", "json-3var"]
    assert all(probe.error for probe in report.probes)
    assert [(p.completion_budget, p.timeout_seconds) for p in report.probes] == [
        (16_384, 300),
        (16_384, 300),
    ]
    assert "s of 300s, tokens=None of 16384, finish=None)" in format_report(report)


def test_derived_card_follows_the_provisional_probe_card(scenario):
    """The suggested card is the provisional card plus the probe findings, so
    any field the probes ran under carries into the suggestion."""
    model_id = "openrouter/example/long-reasoner"
    capped = ModelCard(
        litellm_id=model_id, thinking_budget=True, completion_token_cap=49_152
    )
    calls = []
    with (
        patch("policybench.onboard.provisional_probe_card", return_value=capped),
        _provider(_answer_every_probe(calls)),
    ):
        report = run_gauntlet(model_id, scenario, FULL_VARS)

    assert [call["max_completion_tokens"] for call in calls] == [49_152, 49_152]
    assert report.probe_card is capped
    assert report.card.completion_token_cap == 49_152
    assert report.card.thinking_budget is True
    assert card_for(model_id) is None


def test_dated_ergo_alias_probes_under_us_pin_and_refuses_nitro(scenario):
    dated_id = "openrouter/amazon/ergo-1.0-20261201"
    expected_routing = {
        "only": ["amazon-bedrock/us"],
        "allow_fallbacks": False,
        "require_parameters": True,
    }
    calls = []
    with _provider(_answer_every_probe(calls)):
        report = run_gauntlet(dated_id, scenario, FULL_VARS)

    assert len(calls) == 2
    assert all(call["extra_body"]["provider"] == expected_routing for call in calls)
    assert report.probe_card is MODEL_CARDS["openrouter/amazon/ergo-1.0"]
    assert report.probe_card_provisional is False
    assert report.card.openrouter_provider == "amazon-bedrock/us"
    assert dated_id not in MODEL_CARDS

    refused_calls = []
    with _provider(_answer_every_probe(refused_calls)):
        with pytest.raises(ValueError, match="openrouter_provider"):
            run_gauntlet(f"{dated_id}:nitro", scenario, FULL_VARS)
    assert refused_calls == []
    assert f"{dated_id}:nitro" not in MODEL_CARDS


@pytest.mark.parametrize(
    "error_message",
    [
        'NotFoundError: OpenrouterException - {"error":{"message":'
        '"No endpoints found that can handle the requested parameters","code":404}}',
        "BadRequestError: OpenrouterException - No allowed providers are available "
        "for the selected model.",
        # Error marker past character 300 must still be classified accurately.
        "BadRequestError: "
        + ("x" * 310)
        + " No endpoints found that can handle the requested parameters",
    ],
    ids=["404-require-parameters", "400-no-allowed-providers", "marker-past-300-chars"],
)
def test_routing_or_parameter_refusal_aborts_without_contract_or_credits_misdiagnosis(
    scenario, error_message
):
    expected_routing = {
        "only": ["amazon-bedrock/us"],
        "allow_fallbacks": False,
        "require_parameters": True,
    }
    calls = []

    def respond(**kwargs):
        calls.append(kwargs)
        raise RuntimeError(error_message)

    with patch("policybench.onboard.completion", side_effect=respond):
        report = run_gauntlet("openrouter/amazon/ergo-1.0", scenario, FULL_VARS)

    assert len(calls) == 1
    assert calls[0]["extra_body"]["provider"] == expected_routing
    assert [probe.name for probe in report.probes] == ["tool-3var"]
    assert report.card is None
    assert report.unscorable_reason is None
    assert report.aborted is not None
    assert "routing or shared-parameter refusal" in report.aborted
    assert "environment error" not in report.aborted
    # The raw probe sees the NotFoundError marker. The routed abort takes
    # precedence when the provider reports that no endpoint matches.
    assert report.probes[0].environment_error == ("NotFoundError" in error_message)
    text = format_report(report)
    assert "ABORTED" in text
    assert "NOT SCORABLE" not in text
    assert "credits, keys" not in text
    assert "OpenRouter provider routing" in text


@pytest.mark.parametrize(
    "model_id",
    ["openrouter/amazon/ergo-1.0", "openrouter/amazon/ergo-1.0-20261201"],
)
@pytest.mark.parametrize(
    "refusal",
    [
        "Unsupported parameter 'max_completion_tokens'; use 'max_tokens'",
        "Unsupported parameters: max_completion_tokens",
    ],
)
def test_cap_field_refusal_retries_with_max_tokens_preserving_pin_and_budget(
    scenario, model_id, refusal
):
    expected_routing = {
        "only": ["amazon-bedrock/us"],
        "allow_fallbacks": False,
        "require_parameters": True,
    }
    calls = []

    def respond(**kwargs):
        calls.append(kwargs)
        if "max_completion_tokens" in kwargs:
            raise RuntimeError(f"BadRequestError: {refusal}")
        variables = _tool_variables(kwargs)
        return fake_response(variables=variables)

    with patch("policybench.onboard.completion", side_effect=respond):
        report = run_gauntlet(model_id, scenario, FULL_VARS)

    assert report.model_id == model_id
    assert report.aborted is None
    assert report.card is not None
    assert report.card.litellm_id == "openrouter/amazon/ergo-1.0"
    assert report.card.answer_contract == "tool"
    assert report.card.openrouter_provider == "amazon-bedrock/us"
    assert report.card.completion_budget_field == "max_tokens"
    assert "max_tokens" in report.card.notes
    # Call 1 failed on max_completion_tokens; Call 2 retried tool-3var with
    # max_tokens; Call 3 ran tool-full directly with max_tokens.
    assert len(calls) == 3
    assert calls[0]["max_completion_tokens"] == 65_536
    assert "max_tokens" not in calls[0]
    assert calls[0]["extra_body"]["provider"] == expected_routing
    for retried in calls[1:]:
        assert retried["max_tokens"] == 65_536
        assert "max_completion_tokens" not in retried
        assert retried["extra_body"]["provider"] == expected_routing
    # Installing the derived card makes the board harness replay the exact
    # max_tokens request shape the probes validated.
    suggested = _suggested_card(format_report(report))
    assert suggested["completion_budget_field"] == "max_tokens"
    restored = ModelCard(**suggested)
    assert restored == report.card
    with patch.dict(MODEL_CARDS, {restored.litellm_id: restored}):
        assert card_for(model_id) is restored
        _, board_kwargs = harness._chat_completion_request_kwargs(
            scenario, FULL_VARS[:3], model_id
        )
    assert board_kwargs["max_tokens"] == 16_384
    assert "max_completion_tokens" not in board_kwargs
    assert board_kwargs["extra_body"]["provider"] == expected_routing


@pytest.mark.parametrize(
    "retry_error",
    [
        "NotFoundError: No endpoints found that can handle the requested parameters",
        "BadRequestError: Unsupported parameter 'max_tokens'",
        "BadRequestError: Unsupported parameters: max_tokens",
    ],
    ids=["404-no-endpoints", "400-unsupported-max-tokens", "400-unsupported-list"],
)
def test_cap_field_retry_that_still_fails_aborts_with_provider_error(
    scenario, retry_error
):
    expected_routing = {
        "only": ["amazon-bedrock/us"],
        "allow_fallbacks": False,
        "require_parameters": True,
    }
    calls = []

    def respond(**kwargs):
        calls.append(kwargs)
        if "max_completion_tokens" in kwargs:
            raise RuntimeError(
                "NotFoundError: No endpoints found that can handle the requested "
                "parameters: max_completion_tokens"
            )
        raise RuntimeError(retry_error)

    with patch("policybench.onboard.completion", side_effect=respond):
        report = run_gauntlet("openrouter/amazon/ergo-1.0", scenario, FULL_VARS)

    assert len(calls) == 2
    assert all(call["extra_body"]["provider"] == expected_routing for call in calls)
    assert "max_completion_tokens" in calls[0]
    assert calls[1]["max_tokens"] == 65_536
    assert report.card is None
    assert report.unscorable_reason is None
    assert report.aborted is not None
    assert "routing or shared-parameter refusal" in report.aborted
    assert "NOT SCORABLE" not in format_report(report)
    assert "credits, keys" not in format_report(report)


def test_tool_refusal_listing_supported_cap_field_still_falls_back_to_json(scenario):
    expected_routing = {
        "only": ["amazon-bedrock/us"],
        "allow_fallbacks": False,
        "require_parameters": True,
    }
    calls = []

    def respond(messages, **kwargs):
        calls.append(kwargs)
        if kwargs.get("tools"):
            raise RuntimeError(
                "BadRequestError: Unsupported parameter 'tool_choice'; "
                "supported parameters: max_completion_tokens, tools"
            )
        text = messages[0]["content"]
        requested = [
            v for v in (FULL_VARS + ["payroll_tax", "snap", "ssi"]) if v in text
        ]
        return fake_response(variables=requested, tool_call=False)

    with patch("policybench.onboard.completion", side_effect=respond):
        report = run_gauntlet("openrouter/amazon/ergo-1.0", scenario, FULL_VARS)

    assert report.aborted is None
    assert report.card is not None
    assert report.card.answer_contract == "json"
    assert report.card.completion_budget_field is None
    assert [probe.name for probe in report.probes] == [
        "tool-3var",
        "json-3var",
        "json-full",
    ]
    assert all(call["extra_body"]["provider"] == expected_routing for call in calls)
    assert all("max_completion_tokens" in call for call in calls)


def test_unrouted_responses_incidental_cap_mention_does_not_abort(scenario):
    """Incidental mentions of max_output_tokens on an unrouted model must keep
    the pre-routing contract fallback rather than triggering routed-refusal
    abort logic."""

    def respond(**kwargs):
        if kwargs.get("tools"):
            raise RuntimeError(
                "BadRequestError: tool_choice invalid alongside max_output_tokens"
            )
        requested = [variable for variable in FULL_VARS if variable in kwargs["input"]]
        return fake_responses_json_response(requested)

    with (
        patch("policybench.onboard.responses", side_effect=respond),
        patch(
            "policybench.onboard.completion",
            side_effect=AssertionError("GPT probes must not use Chat Completions"),
        ),
    ):
        report = run_gauntlet("gpt-5.6-sol", scenario, FULL_VARS)

    assert report.aborted is None
    assert report.card is not None
    assert report.card.answer_contract == "json"
