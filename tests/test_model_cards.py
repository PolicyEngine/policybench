"""Locks every roster model's serving treatment.

The model-card registry replaced scattered per-model tuples; this table is
the single place that records what each model's treatment IS. A failure here
means a card or heuristic changed a live model's treatment — fine if
deliberate, but it must show up in the diff of this file too.
"""

import pytest

from policybench.config import MODELS, PRICE_OVERRIDES_PER_1M
from policybench.eval_no_tools import (
    _answer_contract_for_model,
    _completion_budget_ceiling,
    _completion_controls,
    _reconstruct_token_cost,
    _request_timeout_seconds,
    _required_explanation_chunk_size,
)
from policybench.model_cards import (
    MODEL_CARDS,
    ModelCard,
    card_for,
    provisional_card,
)

# model_id -> (contract, chunk_size, timeout_s, budget_for_16_vars_with_expl)
EXPECTED = {
    "gpt-5.6-sol": ("tool", None, 300, 16_384),
    "gpt-5.6-terra": ("tool", None, 300, 16_384),
    "gpt-5.6-luna": ("tool", None, 300, 16_384),
    "gpt-5.5": ("tool", 3, 60, 16_384),
    "claude-fable-5": ("tool", 1, 300, 16_384),
    "claude-fable-5-1": ("json", None, 600, 16_384),
    "claude-fable-5-2": ("json", None, 600, 16_384),
    "claude-opus-5-5": ("json", None, 600, 16_384),
    "claude-sonnet-5-5": ("json", None, 600, 16_384),
    "claude-opus-5-6": ("json", None, 600, 16_384),
    "claude-sonnet-5-6": ("json", None, 600, 16_384),
    "claude-haiku-5-5": ("tool", None, 300, 16_384),
    "claude-opus-5": ("tool", None, 300, 16_384),
    "claude-sonnet-5": ("tool", 1, 300, 16_384),
    "claude-opus-4-8": ("tool", 1, 120, 4_096),
    "claude-opus-4-7": ("tool", 1, 120, 4_096),
    "claude-sonnet-4-6": ("tool", 1, 120, 4_096),
    "claude-haiku-4-5-20251001": ("tool", 1, 120, 4_096),
    "gemini/gemini-3.1-pro-preview": ("json", None, 120, 16_384),
    "gemini/gemini-3-flash-preview": ("json", None, 120, 16_384),
    "gemini/gemini-3.5-flash": ("json", None, 120, 16_384),
    "gemini/gemini-3.6-flash": ("tool", None, 300, 16_384),
    "gemini/gemini-3.7-flash": ("tool", None, 300, 16_384),
    "gemini/gemini-3.1-flash-lite-preview": ("json", None, 120, 16_384),
    "gpt-5.4-mini": ("tool", None, 20, 4_096),
    "gpt-5.4-nano": ("tool", None, 20, 4_096),
    "xai/grok-4.3": ("tool", None, 420, 4_096),
    "xai/grok-4.5": ("tool", None, 420, 16_384),
    "xai/grok-4.6": ("tool", None, 600, 16_384),
    "xai/grok-4.7": ("tool", None, 1800, 16_384),
    "openrouter/stealth/ox-alpha": ("tool", None, 600, 16_384),
    "xai/grok-build-0.1": ("tool", None, 420, 4_096),
    "deepseek/deepseek-v4-pro": ("json", None, 300, 16_384),
    "deepseek/deepseek-v4-flash": ("json", None, 300, 16_384),
    "deepseek/deepseek-flash": ("json", None, 300, 16_384),
    "openrouter/moonshotai/kimi-k2.6": ("json", 3, 600, 16_384),
    "openrouter/moonshotai/kimi-k3": ("json", None, 1200, 49_152),
    "openrouter/thinkingmachines/inkling": ("tool", None, 1200, 49_152),
    "openrouter/qwen/qwen3.8-max": ("json", None, 2400, 98_304),
    "openrouter/z-ai/glm-5.2": ("json", 3, 300, 16_384),
    "openrouter/minimax/minimax-m3": ("tool", None, 300, 16_384),
    "openrouter/qwen/qwen3.7-max": ("json", 3, 600, 16_384),
    "openrouter/meta/muse-spark-1.3": ("json", None, 300, 16_384),
    "gemini/gemini-3.8-flash": ("tool", None, 300, 16_384),
    "gemini/gemini-3.5-flash-lite": ("tool", None, 300, 16_384),
    "gpt-6-astra": ("tool", None, 300, 16_384),
    "gpt-6-sol": ("tool", None, 300, 16_384),
    "gpt-6.1-sol": ("tool", None, 300, 16_384),
    "gpt-6.1-terra": ("tool", None, 300, 16_384),
    "gpt-6.2-astra": ("tool", None, 300, 16_384),
    "gpt-6.2-sol": ("tool", None, 300, 16_384),
    "gpt-6.3-astra": ("tool", None, 300, 16_384),
    "gpt-6-luna": ("tool", None, 300, 16_384),
    "openrouter/deepseek/deepseek-v4-pro-0813": ("tool", None, 2400, 98_304),
    "openrouter/deepseek/deepseek-v4-flash-0731": ("tool", None, 2400, 98_304),
    "openrouter/z-ai/glm-5.3": ("tool", None, 2400, 16_384),
    "openrouter/meta/muse-wonder": ("json", None, 300, 16_384),
    "gemini/gemini-4-argon": ("tool", None, 300, 16_384),
    "gemini/gemini-4-carbon": ("json", None, 900, 16_384),
    "gemini/gemini-4-hydrogen": ("tool", None, 600, 16_384),
    "gemini/gemini-helium": ("tool", None, 600, 16_384),
    "gemini/gemini-4-neon": ("tool", None, 600, 65_536),
    "openrouter/amazon/ergo-1.0": ("tool", None, 600, 65_536),
}


def _budget(model_id: str) -> int:
    controls = _completion_controls(
        model_id, include_explanations=True, variables=[f"v{i}" for i in range(16)]
    )
    return (
        controls.get("max_completion_tokens")
        or controls.get("max_tokens")
        or controls.get("max_output_tokens")
    )


def test_every_roster_model_has_an_expected_treatment():
    missing = set(MODELS.values()) - set(EXPECTED)
    assert not missing, f"add treatments for: {sorted(missing)}"


@pytest.mark.parametrize("model_id", sorted(EXPECTED))
def test_treatment_locked(model_id):
    contract, chunk, timeout, budget = EXPECTED[model_id]
    assert _answer_contract_for_model(model_id) == contract
    assert _required_explanation_chunk_size(model_id, True) == chunk
    assert _request_timeout_seconds(model_id) == timeout
    assert _budget(model_id) == budget


@pytest.mark.parametrize(
    "model_id",
    [
        "claude-fable-5-1",
        "claude-fable-5-2",
        "claude-opus-5-5",
        "claude-sonnet-5-5",
        "claude-opus-5-6",
        "claude-sonnet-5-6",
    ],
)
def test_claude_json_cards_carry_the_thinking_budget(model_id):
    """The card's ``thinking_budget`` field has its own check, beside the
    budget EXPECTED locks."""
    assert card_for(model_id).thinking_budget is True


@pytest.mark.parametrize(
    ("model_id", "run_cost"),
    [("claude-opus-5-6", 6.2248), ("claude-sonnet-5-6", 3.82844)],
)
def test_claude_5_6_cards_carry_the_board_runs_measured_cost(model_id, run_cost):
    card = card_for(model_id)
    assert card.expected_cost_per_scenario_usd == round(run_cost / 100, 3)
    assert f"The 100 households cost ${run_cost:.2f} at" in card.notes
    assert card.provider_max_completion_tokens == 128_000
    assert _completion_budget_ceiling(model_id) == 128_000


def test_no_chunking_when_explanations_off():
    for model_id in EXPECTED:
        assert _required_explanation_chunk_size(model_id, False) is None


@pytest.mark.parametrize(
    ("model_id", "expected_cost"),
    [
        ("gpt-5.6-sol", 0.09),
        ("gpt-5.6-terra", 0.039),
        ("gpt-5.6-luna", 0.019),
    ],
)
def test_gpt_56_cards_record_measured_full_run_cost(model_id, expected_cost):
    assert card_for(model_id).expected_cost_per_scenario_usd == expected_cost


@pytest.mark.parametrize(
    ("model_name", "model_id", "prompt_tokens", "completion_tokens", "expected_cost"),
    [
        ("gemini-4-carbon", "gemini/gemini-4-carbon", 1_271, 7_257, 0.075),
        ("gemini-4-hydrogen", "gemini/gemini-4-hydrogen", 2_762, 11_947, 0.094),
    ],
)
def test_gemini_4_carbon_and_hydrogen_cards_record_the_gauntlet_cost(
    model_name, model_id, prompt_tokens, completion_tokens, expected_cost
):
    """Each card carries its card-free gauntlet's whole-scenario cost, rounded
    to three places as ``policybench onboard`` suggests it.

    The token counts are the gauntlet's whole-scenario probe's, and the cost is
    their reconstruction at the model's price override, so the card, the
    counts and the override cannot drift apart. Gemini 4 Hydrogen's gauntlet
    report gives no prompt count: 2,762 is the count Google returned for the
    harness-path probe's forced call on scenario 0, the same request.
    """
    reconstructed = _reconstruct_token_cost(
        model_name=model_name,
        model_id=model_id,
        prompt_tokens=prompt_tokens,
        completion_tokens=completion_tokens,
    )
    assert reconstructed.is_estimated is False
    assert round(reconstructed.usd, 3) == expected_cost
    assert card_for(model_id).expected_cost_per_scenario_usd == expected_cost


def test_gemini_helium_card_records_measured_full_run_cost():
    """The 2026-12-19 100-household board run (157 live calls) used 549,086
    prompt tokens (55,291 implicit-cache reads) and 2,677,412 completion tokens,
    reconstructing to $20.825429 ($0.208/scenario rounded to three places) at
    Google's paid-tier list rates ($1.50/$0.075 cached/$7.50 per 1M).
    """
    model_id = "gemini/gemini-helium"
    card = card_for(model_id)
    assert card.answer_contract == "tool"
    assert card.request_timeout_seconds == 600
    assert card.thinking_budget is True
    assert card.completion_token_cap is None
    assert card.provider_max_completion_tokens == 65_536

    board_run = _reconstruct_token_cost(
        model_name="gemini-helium",
        model_id=model_id,
        prompt_tokens=549_086,
        completion_tokens=2_677_412,
        cached_prompt_tokens=55_291,
    )
    assert board_run.is_estimated is False
    assert board_run.usd == pytest.approx(20.825429)
    assert round(board_run.usd / 100, 3) == 0.208
    assert card.expected_cost_per_scenario_usd == 0.208

    smoke = _reconstruct_token_cost(
        model_name="gemini-helium",
        model_id=model_id,
        prompt_tokens=2_765 + 3_346,
        completion_tokens=14_736 + 13_370,
    )
    assert smoke.is_estimated is False
    assert smoke.usd == pytest.approx(0.2199615)


@pytest.mark.parametrize(
    ("model_id", "completion_tokens", "assumed_usage_cost", "expected_cost"),
    [
        ("gpt-6.2-astra", 870, 0.056896, 0.057),
        ("gpt-6.2-sol", 1_339, 0.018914, 0.019),
    ],
)
def test_gpt_6_2_cards_record_the_gauntlet_cost(
    model_id, completion_tokens, assumed_usage_cost, expected_cost
):
    """Each card carries the cost ``policybench onboard`` suggested from its
    whole-scenario probe on 2026-11-19, rounded to three places, rebuilt
    here at the model's price override as in the Gemini 4 cards' test above.

    The completion tokens are the gauntlet report's. The report gives no
    prompt or cache counts, so the prompt, cache-write and cache-read counts
    here are assumed usage. The probe sends the manifest's first scenario,
    the request the smoke sent as its first household (2,236 prompt tokens),
    and that household read 2,104 tokens from the cache. With 2,236 prompt
    tokens, 2,104 cache writes and zero cache reads, the probe would cost
    0.056896 (Astra) and 0.018914 (Sol). The record does not fix those
    counts: a three-output probe on the same scenario ran first, the smoke's
    read does not show which request wrote the cache, and other write counts
    round to the same values (2,200, for one). With no cache write and no
    cache read the probe would round to 0.053 and 0.018, not the suggested
    costs.
    """
    assumed_prompt_tokens = 2_236
    assumed_cache_write_tokens = 2_104
    assumed_cache_read_tokens = 0
    reconstructed = _reconstruct_token_cost(
        model_name=model_id,
        model_id=model_id,
        prompt_tokens=assumed_prompt_tokens,
        completion_tokens=completion_tokens,
        cached_prompt_tokens=assumed_cache_read_tokens,
        cache_write_prompt_tokens=assumed_cache_write_tokens,
    )
    assert reconstructed.is_estimated is False
    assert reconstructed.usd == pytest.approx(assumed_usage_cost)
    assert round(reconstructed.usd, 3) == expected_cost
    assert card_for(model_id).expected_cost_per_scenario_usd == expected_cost


def test_gpt_6_3_astra_card_records_the_gauntlet_cost():
    """The 2026-12-12 onboarding record gives $0.053 from the whole-scenario
    probe at list rates. The report records completion tokens as its only
    usage count.

    The synthetic pricing example assumes 10,000 prompt tokens, 2,000 completion
    tokens, 5,000 cache writes and zero cache reads. It uses Standard rates
    from https://developers.openai.com/api/docs/pricing, read 2026-12-11.
    """
    model_id = "gpt-6.3-astra"
    reconstructed = _reconstruct_token_cost(
        model_name=model_id,
        model_id=model_id,
        prompt_tokens=10_000,
        completion_tokens=2_000,
        cached_prompt_tokens=0,
        cache_write_prompt_tokens=5_000,
    )
    assert reconstructed.is_estimated is False
    assert reconstructed.usd == pytest.approx(0.17)
    assert card_for(model_id).expected_cost_per_scenario_usd == 0.053


@pytest.mark.parametrize(
    ("provider_max", "expected"), [(30_000, 30_000), (200_000, 128_000)]
)
def test_provider_max_limits_escalation_ceiling(monkeypatch, provider_max, expected):
    card = ModelCard(
        litellm_id="provider/model",
        provider_max_completion_tokens=provider_max,
    )
    monkeypatch.setattr("policybench.model_cards.card_for", lambda _model_id: card)

    assert _completion_budget_ceiling("provider/model") == expected


def test_provider_max_clamps_initial_completion_budget(monkeypatch):
    card = ModelCard(
        litellm_id="gpt-5-provider-capped",
        provider_max_completion_tokens=2_000,
    )
    monkeypatch.setattr("policybench.model_cards.card_for", lambda _model_id: card)

    assert _completion_controls(
        "gpt-5-provider-capped",
        include_explanations=True,
        variables=["income_tax"],
    ) == {"max_completion_tokens": 2_000}


@pytest.mark.parametrize(
    ("model_id", "expected"),
    [
        ("claude-sonnet-4-6", 64_000),
        ("claude-haiku-4-5-20251001", 64_000),
        ("gemini/gemini-3.1-pro-preview", 65_536),
        ("gemini/gemini-3.1-flash-lite-preview", 65_536),
        ("gemini/gemini-3.5-flash", 65_535),
        ("gemini/gemini-3-flash-preview", 65_535),
        ("gemini/gemini-3.6-flash", 65_536),
        ("gemini/gemini-4-argon", 32_768),
        ("gemini/gemini-4-carbon", 32_768),
        ("gemini/gemini-4-hydrogen", 65_536),
        ("gemini/gemini-helium", 65_536),
        ("gemini/gemini-4-neon", 65_536),
    ],
)
def test_roster_model_provider_maximums_limit_escalation(model_id, expected):
    assert _completion_budget_ceiling(model_id) == expected


def test_every_card_belongs_to_a_roster_model_under_its_own_id():
    """A card keyed off a mistyped or retired id silently falls back to the
    family heuristic; keep every card attached to a live roster id."""
    roster_ids = set(MODELS.values())
    orphans = sorted(set(MODEL_CARDS) - roster_ids)
    assert not orphans, f"cards for models not in config.MODELS: {orphans}"
    for model_id, card in MODEL_CARDS.items():
        assert card.litellm_id == model_id


def test_every_price_override_names_a_roster_model():
    unknown = sorted(set(PRICE_OVERRIDES_PER_1M) - set(MODELS))
    assert not unknown, f"price overrides for unknown display ids: {unknown}"


def test_contract_override_is_the_sensitivity_escape_hatch(monkeypatch):
    """POLICYBENCH_CONTRACT_OVERRIDE=tool lets a JSON-contract model run with
    the answer tool declared, so a tool_choice=auto sensitivity run has a tool
    for the model to choose. Unset, the card decides."""
    assert _answer_contract_for_model("claude-fable-5-1") == "json"

    monkeypatch.setenv("POLICYBENCH_CONTRACT_OVERRIDE", "tool")
    assert _answer_contract_for_model("claude-fable-5-1") == "tool"

    monkeypatch.setenv("POLICYBENCH_CONTRACT_OVERRIDE", "xml")
    with pytest.raises(ValueError, match="POLICYBENCH_CONTRACT_OVERRIDE"):
        _answer_contract_for_model("claude-fable-5-1")


def test_provisional_card_is_served_only_inside_the_block():
    card = ModelCard(litellm_id="provider/new-model", thinking_budget=True)
    assert card_for(card.litellm_id) is None
    # Card-less, the harness falls back to its default family heuristic.
    assert _budget(card.litellm_id) == 1_632
    assert _request_timeout_seconds(card.litellm_id) == 20

    with provisional_card(card) as in_effect:
        assert in_effect is card
        assert card_for(card.litellm_id) is card
        assert _budget(card.litellm_id) == 16_384
        assert _request_timeout_seconds(card.litellm_id) == 300

    assert card_for(card.litellm_id) is None
    assert card.litellm_id not in MODEL_CARDS
    assert _budget(card.litellm_id) == 1_632


def test_provisional_card_never_shadows_an_existing_card():
    own = MODEL_CARDS["claude-sonnet-4-6"]
    provisional = ModelCard(litellm_id="claude-sonnet-4-6", thinking_budget=True)

    with provisional_card(provisional) as in_effect:
        assert in_effect is own
        assert card_for("claude-sonnet-4-6") is own
        assert _budget("claude-sonnet-4-6") == 4_096

    assert MODEL_CARDS["claude-sonnet-4-6"] is own


@pytest.mark.parametrize("error", [RuntimeError("probe failed"), KeyboardInterrupt()])
def test_provisional_card_is_removed_when_the_block_raises(error):
    card = ModelCard(litellm_id="provider/new-model", thinking_budget=True)
    before = dict(MODEL_CARDS)

    with pytest.raises(type(error)):
        with provisional_card(card):
            assert card_for(card.litellm_id) is card
            raise error

    assert card_for(card.litellm_id) is None
    assert MODEL_CARDS == before
