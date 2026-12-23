"""AI-alone evaluation using LiteLLM (no tools provided)."""

import copy
import functools
import hashlib
import json
import logging
import math
import os
import re
import signal
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Iterable
from uuid import uuid4

import litellm
import pandas as pd
from litellm import completion, responses

from policybench.completion_budget import (
    MAX_ESCALATED_COMPLETION_TOKENS,
    completion_budget_from_kwargs,
    next_completion_budget,
    with_completion_budget,
)
from policybench.config import (
    GPT_RESPONSES_MODELS,
    MODELS,
    PRICE_OVERRIDES_PER_1M,
    PROGRAMS,
)
from policybench.model_cards import (
    PROMPT_CONTRACT_VERSION,
    answer_contract_for,
    card_for,
    completion_budget_ceiling_for,
    explanation_chunk_size_for,
    openrouter_routing_for,
    resolve_openrouter_alias,
)
from policybench.policyengine_runtime import resolve_policyengine_bundles
from policybench.prompts import (
    get_variable_description,
    make_explanation_repair_prompt,
    make_no_tools_batch_prompt,
    make_no_tools_batch_repair_prompt,
)
from policybench.redaction import redact
from policybench.scenarios import Scenario, scenario_to_dict
from policybench.spec import expand_programs_for_scenario, metric_type_for_output
from policybench.spend_ledger import (
    count_budget_escalations,
    read_spend_ledger,
    spend_ledger_path,
    upsert_spend_ledger,
)

logger = logging.getLogger(__name__)

# Where the responses behind a row came from. ``live_calls`` counts the
# responses the provider answered and ``cache_hit_calls`` the ones the LiteLLM
# disk cache (policybench/cache.py) replayed, over the request group whose time
# the row's ``elapsed_seconds`` apportions. Every row of one group repeats the
# counts, so they are never summed across rows. ``live_elapsed_seconds`` is the
# live calls' share of ``elapsed_seconds``, apportioned the same way; a replay
# contributes its cache lookup to ``elapsed_seconds`` and nothing here. Failed
# attempts appear only in the spend ledger. Rows written before these columns
# existed leave all three empty (docs/runbook.md, "Call provenance").
NO_TOOLS_CALL_PROVENANCE_COLUMNS = (
    "live_calls",
    "cache_hit_calls",
    "live_elapsed_seconds",
)

# Canonical columns emitted by both no-tools result writers. ``run_id`` is
# added only by repeated runs. Keep the worker-schema parity test in sync.
NO_TOOLS_RESULT_COLUMNS = (
    "call_id",
    "model",
    "scenario_id",
    "variable",
    "prediction",
    "explanation",
    "failure_source",
    "raw_response",
    "error",
    "elapsed_seconds",
    "request_started_at",
    "request_completed_at",
    "prompt_tokens",
    "completion_tokens",
    "total_tokens",
    "reasoning_tokens",
    "cached_prompt_tokens",
    "cache_write_prompt_tokens",
    "provider_reported_cost_usd",
    "reconstructed_cost_usd",
    "total_cost_usd",
    "cost_is_estimated",
    "estimated_cost_usd",
    "provider_response_id",
    "provider_system_fingerprint",
    "provider_resolved_model",
    *NO_TOOLS_CALL_PROVENANCE_COLUMNS,
)

# litellm resolves an unprefixed model's provider (and prices it) through its
# model-cost map, whose remote refresh can time out mid-run and whose bundled
# backup lags brand-new models. Register the Claude models litellm does not
# yet price locally so provider routing and cost reconstruction never depend
# on the remote fetch.
# Prices come from the canonical per-million overrides so registration and
# PolicyBench's reconstruction cannot drift apart.
_LOCAL_CLAUDE_MODELS = (
    "claude-fable-5",
    "claude-fable-5.1",
    "claude-fable-5.2",
    "claude-opus-5.5",
    "claude-sonnet-5.5",
    "claude-opus-5.6",
    "claude-sonnet-5.6",
    "claude-haiku-5.5",
)
for _display_id in _LOCAL_CLAUDE_MODELS:
    _model_id = MODELS[_display_id]
    if _model_id in litellm.model_cost:
        continue
    _prices = PRICE_OVERRIDES_PER_1M[_display_id]
    litellm.register_model(
        {
            _model_id: {
                "max_tokens": 128000,
                "max_input_tokens": 1000000,
                "max_output_tokens": 128000,
                "input_cost_per_token": _prices["input"] / 1_000_000,
                "output_cost_per_token": _prices["output"] / 1_000_000,
                "cache_read_input_token_cost": _prices["cache_read"] / 1_000_000,
                "cache_creation_input_token_cost": (_prices["cache_write"] / 1_000_000),
                "litellm_provider": "anthropic",
                "mode": "chat",
                "supports_function_calling": True,
                "supports_tool_choice": True,
                "supports_reasoning": True,
                "supports_vision": True,
                "supports_prompt_caching": True,
            }
        }
    )


def _gpt_responses_cache_rates(prices: dict[str, float]) -> tuple[float, float]:
    """Per-token cache read and write rates of a Responses-API GPT model.

    The default is the GPT-5.6 line's structure: cache reads at a tenth of
    input and cache writes at 1.25x. GPT-6.1 Sol, GPT-6.1 Terra, GPT-6.2 Astra,
    GPT-6.2 Sol and GPT-6.3 Astra list cache reads at a twentieth of input.
    For GPT-6.3 Astra, see https://developers.openai.com/api/docs/pricing,
    read 2026-12-11. A ``PRICE_OVERRIDES_PER_1M`` entry's own ``cache_read``
    or ``cache_write`` rate replaces the default. The caller doubles both
    above 272k prompt tokens, as it does input.
    """
    read = prices.get("cache_read", prices["input"] * 0.1) / 1_000_000
    write = prices.get("cache_write", prices["input"] * 1.25) / 1_000_000
    return read, write


# Each Responses-API GPT id's maximum input tokens. OpenAI's model page for
# every id lists a 1,050,000-token context window, "Maximum input tokens:
# 922,000" and 128,000 maximum output tokens
# (developers.openai.com/api/docs/models/<id>; read 2026-11-20 for the
# GPT-5.6, GPT-6 and GPT-6.1 ids and 2026-11-17 for the GPT-6.2 ids).
# GPT-6.3 Astra lists the same limits
# (https://developers.openai.com/api/docs/models/gpt-6.3-astra, read 2026-12-11).
# LiteLLM's max_input_tokens is the input limit, not the context window.
# No PolicyBench request takes its size from the value (checked against
# litellm 1.95.0). PolicyBench sends these ids to the Responses API, through
# litellm.responses or OpenAI Batch, with its own max_output_tokens. LiteLLM
# copies the value into the model info it loads for a call, but its routing
# and its price for these ids come out the same whatever the value is. And
# PolicyBench calls neither litellm.trim_messages nor LiteLLM's Router.
GPT_RESPONSES_MAX_INPUT_TOKENS = {
    "gpt-5.6-sol": 922_000,
    "gpt-5.6-terra": 922_000,
    "gpt-5.6-luna": 922_000,
    "gpt-6-astra": 922_000,
    "gpt-6-sol": 922_000,
    "gpt-6-luna": 922_000,
    "gpt-6.1-sol": 922_000,
    "gpt-6.1-terra": 922_000,
    "gpt-6.2-astra": 922_000,
    "gpt-6.2-sol": 922_000,
    "gpt-6.3-astra": 922_000,
}


def _gpt_responses_model_entry(model_id: str) -> dict:
    """The local LiteLLM model-map entry of a Responses-API GPT id."""
    prices = PRICE_OVERRIDES_PER_1M[model_id]
    input_cost = prices["input"] / 1_000_000
    output_cost = prices["output"] / 1_000_000
    cache_read_cost, cache_write_cost = _gpt_responses_cache_rates(prices)
    return {
        "max_tokens": 128000,
        "max_input_tokens": GPT_RESPONSES_MAX_INPUT_TOKENS[model_id],
        "max_output_tokens": 128000,
        "input_cost_per_token": input_cost,
        "output_cost_per_token": output_cost,
        "cache_read_input_token_cost": cache_read_cost,
        "cache_creation_input_token_cost": cache_write_cost,
        "input_cost_per_token_above_272k_tokens": input_cost * 2,
        "cache_read_input_token_cost_above_272k_tokens": cache_read_cost * 2,
        "output_cost_per_token_above_272k_tokens": output_cost * 1.5,
        "litellm_provider": "openai",
        "mode": "chat",
        "supported_endpoints": [
            "/v1/chat/completions",
            "/v1/batch",
            "/v1/responses",
        ],
        "supports_function_calling": True,
        "supports_parallel_function_calling": True,
        "supports_prompt_caching": True,
        "supports_reasoning": True,
        "supports_response_schema": True,
        "supports_tool_choice": True,
        "supports_vision": True,
    }


def _register_gpt_responses_models() -> None:
    """Register each Responses-API GPT id LiteLLM's model map lacks.

    LiteLLM's bundled model map can lag a new GPT release (litellm 1.95.0's
    carries GPT-5.6 Sol, Terra and Luna but no GPT-6 id). Without a local
    entry it cannot infer that the unprefixed public API ids belong to
    OpenAI, so requests fail before reaching the provider. Keep these entries
    minimal and grounded in OpenAI's published model/pricing pages; a LiteLLM
    map entry takes precedence automatically.
    """
    for model_id in GPT_RESPONSES_MODELS.values():
        if model_id in litellm.model_cost:
            continue
        litellm.register_model({model_id: _gpt_responses_model_entry(model_id)})


_register_gpt_responses_models()


def _env_int(name: str, default: int, env: dict | None = None) -> int:
    source = os.environ if env is None else env
    value = source.get(name)
    if value is None:
        return default
    try:
        return int(value)
    except ValueError:
        return default


MAX_ATTEMPTS = _env_int("POLICYBENCH_MAX_ATTEMPTS", 2)
RETRY_BASE_DELAY = _env_int("POLICYBENCH_RETRY_BASE_DELAY", 2)
REQUEST_TIMEOUT_SECONDS = _env_int("POLICYBENCH_REQUEST_TIMEOUT_SECONDS", 20)
GEMINI_PRO_REQUEST_TIMEOUT_SECONDS = _env_int(
    "POLICYBENCH_GEMINI_PRO_REQUEST_TIMEOUT_SECONDS", 60
)
XAI_REQUEST_TIMEOUT_SECONDS = _env_int("POLICYBENCH_XAI_REQUEST_TIMEOUT_SECONDS", 420)
# Gemini emits ~5-6k tokens for a full large-household answer (its higher token
# cap); that generation exceeds the 20s default, so all Gemini models get a
# longer request timeout, not just the pro model.
GEMINI_REQUEST_TIMEOUT_SECONDS = _env_int(
    "POLICYBENCH_GEMINI_REQUEST_TIMEOUT_SECONDS", 120
)
# Claude opus/sonnet run adaptive thinking, which can exceed 20s on hard
# scenarios; the default would time out mid-think and never complete the chunk.
CLAUDE_REQUEST_TIMEOUT_SECONDS = _env_int(
    "POLICYBENCH_CLAUDE_REQUEST_TIMEOUT_SECONDS", 120
)
# Claude models whose requests run thinking without us asking: the Fable line
# cannot disable it, and Sonnet 5 defaults to adaptive thinking when the
# request omits the thinking param (ours do — models run at their API
# defaults); so does Sonnet 5.5 (a thinking block on a request with no thinking
# param at its 2026-09-28 onboarding), and so does Haiku 5.5 (119 of 123
# output tokens were thinking on the same probe at its 2026-10-08
# onboarding). For Opus 5.6 and Sonnet 5.6, Anthropic documents always-on
# adaptive thinking (https://platform.claude.com/docs/en/models/overview,
# read 2026-12-21). Neither has been probed. Hard single outputs can think for
# minutes, so they get a longer timeout than the rest of the Claude family.
THINKING_DEFAULT_CLAUDE_MODELS = (
    "claude-fable-5",
    "claude-fable-5-1",
    "claude-fable-5-2",
    "claude-sonnet-5",
    "claude-opus-5",
    "claude-opus-5-5",
    "claude-sonnet-5-5",
    "claude-opus-5-6",
    "claude-sonnet-5-6",
    "claude-haiku-5-5",
)
THINKING_CLAUDE_REQUEST_TIMEOUT_SECONDS = _env_int(
    "POLICYBENCH_THINKING_CLAUDE_REQUEST_TIMEOUT_SECONDS", 300
)
REQUEST_WALL_TIMEOUT_GRACE_SECONDS = 30
REQUEST_WALL_TIMEOUT_MULTIPLIER = 1.5
CHECKPOINT_EVERY_ROWS = 25
DEFAULT_MAX_REPAIR_ROUNDS = 2


def _max_repair_rounds(env: dict | None = None) -> int:
    return _env_int(
        "POLICYBENCH_MAX_REPAIR_ROUNDS",
        DEFAULT_MAX_REPAIR_ROUNDS,
        env,
    )


MAX_REPAIR_ROUNDS = _max_repair_rounds()
RESUME_METADATA_VERSION = 7
DEFAULT_MAX_COMPLETION_TOKENS = 64
EXTENDED_MAX_COMPLETION_TOKENS = 256
EXPLANATION_MAX_COMPLETION_TOKENS = 4096
GEMINI_JSON_MAX_COMPLETION_TOKENS = 16384
GEMINI_PRO_JSON_MAX_COMPLETION_TOKENS = 16384
MAX_COMPLETION_TOKENS_CAP = 4096
# Large households request ~56 per-person outputs; with required explanations a
# verbose model (Gemini) needs ~5-6k completion tokens. The 4096 cap truncated
# Gemini mid-output, silently dropping the tail of the per-person keys, so it
# gets a higher ceiling. Terser models finish well under 4096 and are untouched.
GEMINI_MAX_COMPLETION_TOKENS_CAP = 16384
# Thinking-by-default Claude models bill thinking against the same completion
# budget as the tool-call answer, so the shared 4096 cap could truncate
# mid-answer after a long think. Extra headroom costs nothing when unused.
THINKING_CLAUDE_MAX_COMPLETION_TOKENS_CAP = 16384
# Per-model reasoning-effort overrides sent as `reasoning={"effort": ...}`.
# Models absent from this mapping receive NO reasoning-control parameters:
# whatever an unconfigured API call does is what the benchmark measures.
# EMPTY since 2026-07-03: gpt-5.5 ran with effort "low" from the May 2026
# launch through the v1.x runs (recorded in the manuscript's snapshot
# config); the pin was removed so every model runs unconfigured.
REASONING_EFFORT_OVERRIDES: dict[str, str] = {}
# Sensitivity-run escape hatch, sibling of POLICYBENCH_TOOL_CHOICE:
# POLICYBENCH_REASONING_EFFORT_OVERRIDE=<litellm id>=<effort> (for example
# claude-opus-5-5=high) sends one Claude model Anthropic's effort parameter
# for the run, as the `effort` member of `output_config` on the chat
# transport. litellm 1.95.0 passes that member through. With its bundled
# model map (LITELLM_LOCAL_MODEL_COST_MAP=True), which the sensitivity runs
# used, it also adds the `anthropic-beta: effort-2025-11-24` header; it adds
# none when the loaded map marks the model as supporting adaptive thinking,
# as the remote map it loads otherwise may.
# Unset, nothing changes: the board sends no reasoning control. Never set for
# leaderboard runs: the snapshot freeze, the treatment check every release
# freezer runs and the board exports refuse to run while it is set
# (policybench.analysis.refuse_reasoning_effort_override).
REASONING_EFFORT_OVERRIDE_ENV = "POLICYBENCH_REASONING_EFFORT_OVERRIDE"
# The levels litellm 1.95.0 sends for the locally registered Claude ids; it
# refuses "xhigh" and "max" for them with BadRequestError before any request.
ANTHROPIC_EFFORT_LEVELS = ("low", "medium", "high")
# Per-model serving treatments (answer contract, chunking, timeouts,
# thinking-class budgets) live in policybench/model_cards.py; family-prefix
# heuristics below are the fallback for models without a card.
ANSWER_TOKENS_PER_VARIABLE = 48
EXPLANATION_TOKENS_PER_VARIABLE = 96
ANSWER_COMPLETION_BUFFER_TOKENS = 96
ANSWER_FUNCTION_NAME = "submit_outputs"
EXPLANATION_FUNCTION_NAME = "submit_explanations"


class RequestWallTimeoutError(TimeoutError):
    """Raised when a provider request exceeds PolicyBench's local wall timeout."""


WALL_TIMEOUT_MESSAGE = "Provider request exceeded {seconds}s wall-clock timeout"


class SensitivityKnobError(ValueError):
    """Raised when a serving sensitivity knob is unsupported by a transport."""


NON_RETRYABLE_ERRORS = (
    RequestWallTimeoutError,
    SensitivityKnobError,
    litellm.AuthenticationError,
    litellm.BadRequestError,
    litellm.ContextWindowExceededError,
    litellm.InvalidRequestError,
    litellm.PermissionDeniedError,
    litellm.UnsupportedParamsError,
    litellm.UnprocessableEntityError,
)
MODEL_FATAL_ERRORS = (
    litellm.AuthenticationError,
    litellm.BadRequestError,
    litellm.ContextWindowExceededError,
    litellm.InvalidRequestError,
    litellm.NotFoundError,
    litellm.PermissionDeniedError,
    litellm.UnsupportedParamsError,
    litellm.UnprocessableEntityError,
)
RETRYABLE_PROVIDER_ERRORS = (
    RequestWallTimeoutError,
    litellm.APIConnectionError,
    litellm.APIError,
    litellm.APIResponseValidationError,
    litellm.BadGatewayError,
    litellm.InternalServerError,
    litellm.RateLimitError,
    litellm.ServiceUnavailableError,
    litellm.Timeout,
)
PROVIDER_ERROR_TEXT_MARKERS = (
    "APIConnectionError",
    "APIError",
    "APIResponseValidationError",
    "BadGatewayError",
    "Connection timed out",
    "InternalServerError",
    "RateLimitError",
    "RequestWallTimeoutError",
    "ServiceUnavailableError",
    "Timeout",
    "temporarily unavailable",
)
FATAL_ERROR_TEXT_MARKERS = (
    "AuthenticationError",
    "BadRequestError",
    "ContextWindowExceededError",
    "InvalidRequestError",
    "NotFoundError",
    "PermissionDeniedError",
    "UnsupportedParamsError",
    "UnprocessableEntityError",
)
STANDALONE_NUMBER_RE = re.compile(r"^\$?-?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?$")
EXPLANATION_VALUE_RE = re.compile(
    r"\bvalue\s*=\s*(\$?-?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?)\s*\.?\s*$",
    re.IGNORECASE,
)


def _format_error(error: Exception) -> str:
    message = redact(str(error)).replace("\n", " ")
    return f"{type(error).__name__}: {message[:500]}"


def _is_insufficient_quota_error(error: Exception) -> bool:
    return "insufficient_quota" in str(error)


def _is_fatal_error_text(error: str | None) -> bool:
    return bool(error and "insufficient_quota" in error)


def _should_retry(error: Exception) -> bool:
    if _is_insufficient_quota_error(error):
        return False
    return not isinstance(error, NON_RETRYABLE_ERRORS)


def _is_model_fatal_error(error: Exception) -> bool:
    return isinstance(error, MODEL_FATAL_ERRORS) or _is_insufficient_quota_error(error)


def is_retryable_provider_error_text(error: str | None) -> bool:
    """Return whether an error string reflects provider transport instability."""
    if not error:
        return False
    if _is_insufficient_quota_error(Exception(error)):
        return False
    error_lower = error.lower()
    return any(marker.lower() in error_lower for marker in PROVIDER_ERROR_TEXT_MARKERS)


def is_infrastructure_error_text(error: str | None) -> bool:
    """Return whether a stored row error should not count as a model miss."""
    if not error:
        return False
    if _is_fatal_error_text(error):
        return True
    error_lower = error.lower()
    if any(marker.lower() in error_lower for marker in FATAL_ERROR_TEXT_MARKERS):
        return True
    return is_retryable_provider_error_text(error)


# What a provider request timeout leaves in a worker's log (its stdout and
# stderr). litellm.Timeout's str and repr both begin "litellm.Timeout: ", so
# it survives the 60-character "Retry" line as well as the ERROR line and
# the traceback; litellm raises it for a client-side timeout and for a
# provider's HTTP 408 or 504. The SIGALRM wall timeout usually fires inside a
# socket read, where httpcore re-raises it as ReadTimeout and litellm then as
# litellm.Timeout; elsewhere it surfaces under its own class name. Its message
# is kept in the traceback either way. Deliberately not a bare "Timeout" or
# "timed out": every worker's `import litellm` logs "Failed to fetch remote
# model cost map from <url>: timed out" (or "504 Gateway Timeout") when that
# fetch fails, and no request timed out.
REQUEST_TIMEOUT_LOG_PATTERN = re.compile(
    "|".join(
        (
            r"\blitellm\.Timeout: ",
            rf"\b{RequestWallTimeoutError.__name__}\b",
            re.escape(WALL_TIMEOUT_MESSAGE).replace(re.escape("{seconds}"), r"\S+"),
        )
    )
)


def log_shows_request_timeout(text: str) -> bool:
    """Return whether a worker log records a provider request that timed out."""
    return REQUEST_TIMEOUT_LOG_PATTERN.search(text) is not None


def _is_retryable_provider_error(error: Exception) -> bool:
    if _is_model_fatal_error(error):
        return False
    return isinstance(
        error,
        RETRYABLE_PROVIDER_ERRORS,
    ) or is_retryable_provider_error_text(_format_error(error))


def _get_usage_value(obj, key: str):
    if obj is None:
        return None
    if isinstance(obj, dict):
        return obj.get(key)
    return getattr(obj, key, None)


@dataclass(frozen=True)
class ReconstructedCost:
    """A token-cost reconstruction and whether it came from LiteLLM's map."""

    usd: float | None
    is_estimated: bool | None


def _price_override_for(
    model_name: str, model_id: str
) -> tuple[str, dict[str, float]] | None:
    """Resolve a canonical price by display name, provider id, or roster alias."""
    resolved_id = resolve_openrouter_alias(model_id)
    candidates = [model_name, model_id, resolved_id]
    # An admitted OpenRouter variant of a routed card (pinned to the same
    # endpoint as its canonical base) bills at the same endpoint rates.
    if resolved_id.startswith("openrouter/") and ":" in resolved_id:
        if openrouter_routing_for(model_id) is not None:
            candidates.append(resolved_id.split(":", 1)[0])
    for candidate in candidates:
        override = PRICE_OVERRIDES_PER_1M.get(candidate)
        if override is not None:
            return candidate, override
    for display_name, configured_id in MODELS.items():
        if configured_id in candidates:
            override = PRICE_OVERRIDES_PER_1M.get(display_name)
            if override is not None:
                return display_name, override
    return None


def _reconstruct_token_cost(
    *,
    model_name: str,
    model_id: str,
    prompt_tokens: int | None,
    completion_tokens: int | None,
    cached_prompt_tokens: int | None = None,
    cache_write_prompt_tokens: int | None = None,
) -> ReconstructedCost:
    """Reconstruct standard synchronous token cost from provider usage.

    PolicyBench's explicit prices are authoritative. LiteLLM's mutable model
    map is used only when no override exists, and that fallback is marked as
    estimated. Responses-API GPT overrides take their documented cache and
    long-context pricing (``_gpt_responses_cache_rates``). Other overrides
    can declare cache-read and cache-write rates; overrides without them
    apply their standard rate to the inclusive prompt-token count.
    """
    if prompt_tokens is None or completion_tokens is None:
        return ReconstructedCost(None, None)
    cached = max(0, min(int(cached_prompt_tokens or 0), int(prompt_tokens)))
    cache_write = max(
        0,
        min(int(cache_write_prompt_tokens or 0), int(prompt_tokens) - cached),
    )

    resolved_override = _price_override_for(model_name, model_id)
    if resolved_override is not None:
        override_name, rates = resolved_override
        input_rate = rates["input"] / 1_000_000
        output_rate = rates["output"] / 1_000_000
        if override_name in GPT_RESPONSES_MODELS:
            cache_read_rate, cache_write_rate = _gpt_responses_cache_rates(rates)
            if prompt_tokens > 272_000:
                input_rate *= 2
                cache_read_rate *= 2
                cache_write_rate *= 2
                output_rate *= 1.5
            uncached = int(prompt_tokens) - cached - cache_write
            cost = (
                uncached * input_rate
                + cached * cache_read_rate
                + cache_write * cache_write_rate
                + int(completion_tokens) * output_rate
            )
        elif "cache_read" in rates or "cache_write" in rates:
            uncached = int(prompt_tokens) - cached - cache_write
            cache_read_rate = rates.get("cache_read", rates["input"]) / 1_000_000
            cache_write_rate = rates.get("cache_write", rates["input"]) / 1_000_000
            cost = (
                uncached * input_rate
                + cached * cache_read_rate
                + cache_write * cache_write_rate
                + int(completion_tokens) * output_rate
            )
        else:
            cost = (
                int(prompt_tokens) * input_rate + int(completion_tokens) * output_rate
            )
        return ReconstructedCost(float(cost), False)

    try:
        input_cost, output_cost = litellm.cost_per_token(
            model=model_id,
            prompt_tokens=int(prompt_tokens),
            completion_tokens=int(completion_tokens),
            cache_read_input_tokens=cached,
            cache_creation_input_tokens=cache_write,
        )
        return ReconstructedCost(float(input_cost + output_cost), True)
    except Exception:
        return ReconstructedCost(None, None)


def _extract_provider_fingerprint(response) -> dict:
    """Capture the provider response id, system fingerprint, and resolved model.

    These fields make it possible to audit which underlying model build a
    provider routed an alias to (e.g. ``claude-opus-4-7`` resolving to a
    dated weights revision). Providers that do not report a particular field
    return ``None`` for that field.
    """
    return {
        "provider_response_id": _get_usage_value(response, "id"),
        "provider_system_fingerprint": _get_usage_value(response, "system_fingerprint"),
        "provider_resolved_model": _get_usage_value(response, "model"),
    }


def _response_cache_hit(response) -> bool:
    hidden = (
        response.get("_hidden_params")
        if isinstance(response, dict)
        else getattr(response, "_hidden_params", None)
    )
    return isinstance(hidden, dict) and hidden.get("cache_hit") is True


def _request_call_provenance(elapsed_seconds: float, cache_hit: bool) -> dict:
    """Provenance of one answered request: a provider call or a cache replay."""
    return {
        "live_calls": 0 if cache_hit else 1,
        "cache_hit_calls": 1 if cache_hit else 0,
        "live_elapsed_seconds": 0.0 if cache_hit else elapsed_seconds,
    }


def _aggregate_call_provenance(results: list[dict]) -> dict:
    """Sum request provenance over the responses a row's time is summed from.

    No responses means zero calls of either kind and no live time, matching
    ``elapsed_seconds``, which is then empty too. A result without provenance
    (one built before the fields existed) makes the whole aggregate unknown
    rather than undercounting it.
    """
    if any(
        result.get("live_calls") is None or result.get("cache_hit_calls") is None
        for result in results
    ):
        return dict.fromkeys(NO_TOOLS_CALL_PROVENANCE_COLUMNS)
    return {
        "live_calls": sum(int(result["live_calls"]) for result in results),
        "cache_hit_calls": sum(int(result["cache_hit_calls"]) for result in results),
        "live_elapsed_seconds": _sum_optional_numbers(
            result.get("live_elapsed_seconds") for result in results
        ),
    }


# Anthropic reports how many of a response's output tokens went to thinking in
# ``usage.output_tokens_details.thinking_tokens``. The anthropic SDK's
# docstrings (types/usage.py, types/output_tokens_details.py) say that
# ``output_tokens`` stays the inclusive total Anthropic bills, that the
# thinking count never exceeds it, and that Anthropic computes the count by
# re-tokenizing the raw reasoning, delimiter tokens included, so it can differ
# from the model's exact generation count by a few tokens.
#
# litellm 1.95.0 builds an Anthropic response's usage in
# ``AnthropicConfig.calculate_usage`` and never reads that field: it sets
# ``completion_tokens_details.reasoning_tokens`` by tokenizing the thinking
# text the response returns, and the usage it builds has no
# ``output_tokens_details``. litellm 1.101.3 reads ``thinking_tokens`` natively,
# but clamps out-of-range counts to ``[0, output_tokens]`` and coerces strings
# or booleans via Pydantic validation instead of recording impossible counts as
# unknown (and still drops ``output_tokens_details`` from ``usage``).
#
# The capture below copies the raw provider count onto litellm's usage under
# this name so PolicyBench can enforce its exact-or-empty bound without clamping.
# The usage object serializes it, so a LiteLLM cache replay keeps it. litellm's
# Azure, Vertex AI and Bedrock Anthropic configs and its Databricks chat config
# subclass ``AnthropicConfig`` and inherit the wrapped method; PolicyBench
# routes Claude through none of them.
ANTHROPIC_THINKING_TOKENS_FIELD = "anthropic_thinking_tokens"

# LiteLLM 1.101.3 maps refusal to content_filter and an unrecognized
# schema_enforcement_failed to stop, the same value as a normal end_turn.
# Keep the original reason on the cacheable usage object, for every Claude model.
_ANTHROPIC_FAILURE_STOPS = ("refusal", "schema_enforcement_failed")


def _token_count(value) -> int | None:
    """Return ``value`` as a whole, non-negative, finite token count, or None."""
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value if value >= 0 else None
    if isinstance(value, float) and value.is_integer() and value >= 0:
        return int(value)
    return None


def _anthropic_thinking_tokens(usage):
    """Return the thinking-token count Anthropic's own usage reports.

    ``usage`` is Anthropic's usage as raw JSON (a dict) or as the anthropic
    SDK's ``Usage``. Returns None when the response carries no count.
    """
    details = _get_usage_value(usage, "output_tokens_details")
    return _get_usage_value(details, "thinking_tokens")


def _bounded_thinking_tokens(thinking, output_tokens) -> int | None:
    """Return Anthropic's thinking count, or None when it cannot be right.

    Anthropic counts thinking inside ``output_tokens``. When a count is not a
    whole number in ``[0, output_tokens]``, or comes without an output count,
    the harness records it as unknown; clamping it would record a number
    Anthropic never reported. The bound holds for Anthropic's count only: the
    harness passes every other provider's reasoning count on as reported.
    """
    count = _token_count(thinking)
    ceiling = _token_count(output_tokens)
    if count is None or ceiling is None or count > ceiling:
        if thinking is not None:
            logger.warning(
                "Recording reasoning_tokens as unknown: Anthropic reported %r "
                "thinking tokens against %r output tokens.",
                thinking,
                output_tokens,
            )
        return None
    return count


def _capture_anthropic_thinking_tokens(usage, usage_object):
    """Copy Anthropic's thinking count onto litellm's ``usage``; never raise.

    ``usage_object`` is the raw usage litellm received. The count stays as
    Anthropic sent it, except that a float JSON cannot carry (NaN, an
    infinity) becomes its text, so that a cache replay reads back the value
    the live call saw.
    """
    try:
        thinking = _anthropic_thinking_tokens(usage_object)
        if isinstance(thinking, float) and not math.isfinite(thinking):
            thinking = repr(thinking)
        if thinking is not None:
            setattr(usage, ANTHROPIC_THINKING_TOKENS_FIELD, thinking)
    except Exception as error:  # an odd usage shape must not fail the request
        logger.warning(
            "Could not record Anthropic's thinking-token count on litellm's "
            "usage (%s); reasoning_tokens falls back to litellm's count.",
            error,
        )
    return usage


def _recorded_anthropic_thinking_tokens(usage):
    """Return the count the capture left on litellm's ``usage``, if any.

    The capture stores a JSON value. Anything else under the name, such as
    the attribute a ``MagicMock`` usage invents, is no provider count.
    """
    value = _get_usage_value(usage, ANTHROPIC_THINKING_TOKENS_FIELD)
    if isinstance(value, (bool, int, float, str, list, dict)):
        return value
    return None


def _with_thinking_capture(calculate_usage):
    """Keep the thinking count and Anthropic's failure reasons on usage.

    The wrapper passes its arguments through untouched and changes no field
    litellm set. litellm 1.95.0 hands the raw usage over as ``usage_object``,
    by keyword, at each of its four call sites. If a later release renames
    that parameter, the wrapper finds no raw usage and returns litellm's
    result as it is.
    """

    @functools.wraps(calculate_usage)
    def calculate_usage_with_thinking(self, *args, **kwargs):
        usage = calculate_usage(self, *args, **kwargs)
        raw = kwargs.get("completion_response")
        if isinstance(raw, dict) and raw.get("stop_reason") in _ANTHROPIC_FAILURE_STOPS:
            usage.anthropic_stop_reason = raw["stop_reason"]
        usage_object = kwargs.get("usage_object", args[0] if args else None)
        return _capture_anthropic_thinking_tokens(usage, usage_object)

    calculate_usage_with_thinking._policybench_thinking_capture = True
    return calculate_usage_with_thinking


def _install_anthropic_thinking_token_capture() -> bool:
    """Put the capture on litellm's ``AnthropicConfig.calculate_usage``.

    A second call changes nothing. Returns True when litellm's builder carries
    the wrapper. If a litellm release drops ``AnthropicConfig.calculate_usage``
    or renames its ``usage_object`` parameter, rows fall back to litellm's own
    reasoning count and tests/test_anthropic_thinking_tokens.py fails.
    """
    try:
        from litellm.llms.anthropic.chat.transformation import AnthropicConfig
    except ImportError:  # pragma: no cover - only on a litellm layout change
        logger.warning(
            "litellm has no AnthropicConfig, so PolicyBench cannot read "
            "Anthropic's thinking-token count."
        )
        return False
    calculate_usage = getattr(AnthropicConfig, "calculate_usage", None)
    if calculate_usage is None:  # pragma: no cover - same
        logger.warning(
            "litellm's AnthropicConfig has no calculate_usage, so PolicyBench "
            "cannot read Anthropic's thinking-token count."
        )
        return False
    if getattr(calculate_usage, "_policybench_thinking_capture", False):
        return True
    AnthropicConfig.calculate_usage = _with_thinking_capture(calculate_usage)
    return True


ANTHROPIC_THINKING_CAPTURE_INSTALLED = _install_anthropic_thinking_token_capture()


def _extract_usage_metadata(
    response, model_id: str, messages: list[dict], content: str
) -> dict:
    usage = getattr(response, "usage", None)
    prompt_tokens_details = _get_usage_value(usage, "prompt_tokens_details")
    if prompt_tokens_details is None:
        prompt_tokens_details = _get_usage_value(usage, "input_tokens_details")
    completion_tokens_details = _get_usage_value(usage, "completion_tokens_details")
    if completion_tokens_details is None:
        completion_tokens_details = _get_usage_value(usage, "output_tokens_details")
    reasoning_tokens = _get_usage_value(usage, "reasoning_tokens")
    if reasoning_tokens is None:
        reasoning_tokens = _get_usage_value(
            completion_tokens_details, "reasoning_tokens"
        )

    prompt_tokens = _get_usage_value(usage, "prompt_tokens") or _get_usage_value(
        usage, "input_tokens"
    )
    completion_tokens = _get_usage_value(
        usage, "completion_tokens"
    ) or _get_usage_value(usage, "output_tokens")
    # Anthropic's own count, when the response carried one, replaces litellm's
    # count of the returned thinking text (see ANTHROPIC_THINKING_TOKENS_FIELD).
    # The bound is the completion count the usage itself reports:
    # ``completion_tokens`` above stays empty for a response that reports 0.
    anthropic_thinking_tokens = _recorded_anthropic_thinking_tokens(usage)
    if anthropic_thinking_tokens is not None:
        reported_completion_tokens = _get_usage_value(usage, "completion_tokens")
        if reported_completion_tokens is None:
            reported_completion_tokens = _get_usage_value(usage, "output_tokens")
        reasoning_tokens = _bounded_thinking_tokens(
            anthropic_thinking_tokens, reported_completion_tokens
        )
    cached_prompt_tokens = _get_usage_value(prompt_tokens_details, "cached_tokens")
    cache_write_prompt_tokens = _get_usage_value(
        prompt_tokens_details, "cache_write_tokens"
    )
    if cache_write_prompt_tokens is None:
        cache_write_prompt_tokens = _get_usage_value(
            prompt_tokens_details, "cache_creation_tokens"
        )

    provider_reported_cost_usd = _get_usage_value(usage, "cost")
    override = _price_override_for(model_id, model_id)
    reconstructed = _reconstruct_token_cost(
        model_name=model_id,
        model_id=model_id,
        prompt_tokens=prompt_tokens,
        completion_tokens=completion_tokens,
        cached_prompt_tokens=cached_prompt_tokens,
        cache_write_prompt_tokens=cache_write_prompt_tokens,
    )
    reconstructed_cost_usd = reconstructed.usd

    if override is not None and reconstructed_cost_usd is not None:
        total_cost_usd = reconstructed_cost_usd
        cost_is_estimated = False
    elif reconstructed_cost_usd is not None:
        total_cost_usd = reconstructed_cost_usd
        cost_is_estimated = reconstructed.is_estimated
    else:
        total_cost_usd = provider_reported_cost_usd
        cost_is_estimated = False if provider_reported_cost_usd is not None else None

    metadata = {
        "prompt_tokens": prompt_tokens,
        "completion_tokens": completion_tokens,
        "total_tokens": _get_usage_value(usage, "total_tokens"),
        "reasoning_tokens": reasoning_tokens,
        "cached_prompt_tokens": cached_prompt_tokens,
        "cache_write_prompt_tokens": cache_write_prompt_tokens,
        "provider_reported_cost_usd": provider_reported_cost_usd,
        "reconstructed_cost_usd": reconstructed_cost_usd,
        "total_cost_usd": total_cost_usd,
        "cost_is_estimated": cost_is_estimated,
        "estimated_cost_usd": total_cost_usd,
        **_extract_provider_fingerprint(response),
    }
    reason = _get_usage_value(usage, "anthropic_stop_reason")
    if reason in _ANTHROPIC_FAILURE_STOPS:
        metadata["anthropic_stop_reason"] = reason
    return metadata


_SPEND_LEDGER_USAGE_FIELDS = (
    "prompt_tokens",
    "completion_tokens",
    "total_tokens",
    "reasoning_tokens",
    "cached_prompt_tokens",
    "cache_write_prompt_tokens",
    "provider_reported_cost_usd",
    "reconstructed_cost_usd",
    "total_cost_usd",
    "cost_is_estimated",
    "estimated_cost_usd",
    "provider_response_id",
    "provider_system_fingerprint",
    "provider_resolved_model",
)


def _spend_ledger_record(
    *,
    call_key: str,
    phase: str,
    attempt: int,
    status: str,
    scenario: Scenario,
    variables: list[str],
    model_id: str,
    request_started_at: float | None,
    request_completed_at: float | None,
    elapsed_seconds: float | None,
    usage: dict | None = None,
    error: str | None = None,
    cache_hit: bool = False,
    completion_budget_tokens: int | None = None,
    escalated_from_budget_tokens: int | None = None,
) -> dict:
    """Build one audit row for a physical synchronous provider request."""
    usage = usage or {}
    usage_fields = {field: usage.get(field) for field in _SPEND_LEDGER_USAGE_FIELDS}
    if status == "parse_error":
        error = usage.get("anthropic_stop_reason", error)
    cached_response_cost_usd = None
    if cache_hit:
        cached_response_cost_usd = usage_fields["total_cost_usd"]
        for field in (
            "provider_reported_cost_usd",
            "reconstructed_cost_usd",
            "total_cost_usd",
            "estimated_cost_usd",
        ):
            usage_fields[field] = 0.0
        usage_fields["cost_is_estimated"] = False
    return {
        "call_key": call_key,
        "mode": "sync",
        "phase": phase,
        "attempt": attempt,
        "status": status,
        "model_id": model_id,
        "scenario_id": scenario.id,
        "variables": list(variables),
        "request_started_at": request_started_at,
        "request_completed_at": request_completed_at,
        "elapsed_seconds": elapsed_seconds,
        "error": error,
        "cache_hit": cache_hit,
        "cached_response_cost_usd": cached_response_cost_usd,
        "completion_budget_tokens": completion_budget_tokens,
        "escalated_from_budget_tokens": escalated_from_budget_tokens,
        **usage_fields,
    }


def _spend_records(source) -> list[dict]:
    records = (
        source.get("spend_ledger", [])
        if isinstance(source, dict)
        else getattr(source, "spend_ledger", [])
    )
    return [dict(record) for record in records]


def _attach_spend_records(error: Exception, records: list[dict]) -> None:
    error.spend_ledger = [*records, *_spend_records(error)]


def _emit_spend_records(
    spend_callback: Callable[[list[dict]], None] | None,
    records: list[dict],
) -> None:
    """Persist records without letting storage errors masquerade as call errors."""
    if spend_callback is None:
        return
    try:
        spend_callback(records)
    except Exception as error:
        _attach_spend_records(error, records)
        error._policybench_spend_persistence_failure = True
        raise


def _parse_standalone_number(text: str) -> float | None:
    cleaned = text.strip()
    if not cleaned or not STANDALONE_NUMBER_RE.fullmatch(cleaned):
        return None
    return float(cleaned.replace(",", "").replace("$", ""))


def _required_explanation_chunk_size(
    model_id: str,
    include_explanations: bool,
    env: dict | None = None,
) -> int | None:
    if not include_explanations:
        return None
    # Sensitivity-run escape hatch, sibling of POLICYBENCH_TOOL_CHOICE:
    # POLICYBENCH_CHUNK_OVERRIDE=none runs grandfathered chunked models on
    # the canonical whole-scenario request so their sensitivity runs are
    # shaped like the rest of the roster. Never set for leaderboard runs.
    source = os.environ if env is None else env
    return explanation_chunk_size_for(
        model_id,
        chunk_override=source.get("POLICYBENCH_CHUNK_OVERRIDE"),
    )


def _chunk_variables(variables: list[str], chunk_size: int) -> list[list[str]]:
    return [variables[i : i + chunk_size] for i in range(0, len(variables), chunk_size)]


def _sum_optional_field(results: list[dict], field: str) -> float | int | None:
    values = [result.get(field) for result in results if result.get(field) is not None]
    if not values:
        return None
    return sum(values)


def _completion_token_budget(
    base_tokens: int,
    variables: list[str] | None,
    include_explanations: bool,
    cap: int = MAX_COMPLETION_TOKENS_CAP,
) -> int:
    variable_count = len(variables or [])
    per_variable = (
        EXPLANATION_TOKENS_PER_VARIABLE
        if include_explanations
        else ANSWER_TOKENS_PER_VARIABLE
    )
    dynamic_tokens = ANSWER_COMPLETION_BUFFER_TOKENS + per_variable * variable_count
    return min(max(base_tokens, dynamic_tokens), cap)


def _uncapped_completion_controls(
    model_id: str,
    include_explanations: bool = True,
    variables: list[str] | None = None,
) -> dict:
    card = card_for(model_id)
    if model_id.startswith("gemini/"):
        cap = GEMINI_MAX_COMPLETION_TOKENS_CAP
        if card is not None and card.completion_token_cap is not None:
            # A gemini/ card that sets completion_token_cap starts there, as
            # a thinking-budget card does in the branch below (base and cap
            # both). Every other gemini/ id keeps the family's 16,384.
            base_tokens = cap = card.completion_token_cap
        elif model_id == "gemini/gemini-3.1-pro-preview":
            base_tokens = GEMINI_PRO_JSON_MAX_COMPLETION_TOKENS
        else:
            base_tokens = GEMINI_JSON_MAX_COMPLETION_TOKENS
        return {
            "max_completion_tokens": _completion_token_budget(
                base_tokens,
                variables,
                include_explanations,
                cap=cap,
            )
        }
    # A thinking-budget card outranks the legacy xai/ family branch:
    # grok-4.5 reasons by default (14k tokens on the 16-variable probe),
    # while grok-4.3 has no card and keeps the flat family budget.
    if model_id.startswith("xai/") and not (card is not None and card.thinking_budget):
        if include_explanations:
            base_tokens = EXPLANATION_MAX_COMPLETION_TOKENS
        else:
            base_tokens = EXTENDED_MAX_COMPLETION_TOKENS
        return {
            "max_tokens": _completion_token_budget(
                base_tokens, variables, include_explanations
            )
        }
    if card is not None and card.thinking_budget:
        # Reasoning-by-default models bill reasoning against the same
        # completion budget as the answer, and the reasoning spend does not
        # depend on whether explanations were requested — an answers-only
        # request (--no-explanations, repairs) needs the same headroom the
        # explanation path got in #101, or default-effort reasoning exhausts
        # the small dynamic budget before any output. Unused headroom is
        # free.
        cap = (
            card.completion_token_cap
            if card.completion_token_cap is not None
            else THINKING_CLAUDE_MAX_COMPLETION_TOKENS_CAP
        )
        budget = _completion_token_budget(
            cap,
            variables,
            include_explanations,
            cap=cap,
        )
        # xAI rejects max_completion_tokens outright (litellm
        # UnsupportedParamsError); cards may also select max_tokens when an
        # endpoint listing advertises only max_tokens under require_parameters.
        if model_id.startswith("xai/") or card.completion_budget_field == "max_tokens":
            return {"max_tokens": budget}
        return {"max_completion_tokens": budget}
    if model_id.startswith("gpt-5"):
        if include_explanations:
            base_tokens = EXPLANATION_MAX_COMPLETION_TOKENS
        else:
            base_tokens = EXTENDED_MAX_COMPLETION_TOKENS
        return {
            "max_completion_tokens": _completion_token_budget(
                base_tokens, variables, include_explanations
            )
        }
    if model_id in THINKING_DEFAULT_CLAUDE_MODELS:
        if include_explanations:
            base_tokens = THINKING_CLAUDE_MAX_COMPLETION_TOKENS_CAP
        else:
            base_tokens = EXTENDED_MAX_COMPLETION_TOKENS
        return {
            "max_completion_tokens": _completion_token_budget(
                base_tokens,
                variables,
                include_explanations,
                cap=THINKING_CLAUDE_MAX_COMPLETION_TOKENS_CAP,
            )
        }
    if model_id.startswith("claude-"):
        if include_explanations:
            base_tokens = EXPLANATION_MAX_COMPLETION_TOKENS
        else:
            base_tokens = EXTENDED_MAX_COMPLETION_TOKENS
        return {
            "max_completion_tokens": _completion_token_budget(
                base_tokens, variables, include_explanations
            )
        }
    return {
        "max_completion_tokens": _completion_token_budget(
            DEFAULT_MAX_COMPLETION_TOKENS, variables, include_explanations
        )
    }


def _completion_budget_ceiling(model_id: str) -> int:
    """Return the largest completion budget PolicyBench may request."""
    return completion_budget_ceiling_for(model_id)


def _completion_controls(
    model_id: str,
    include_explanations: bool = True,
    variables: list[str] | None = None,
) -> dict:
    """Return initial controls capped by a documented provider maximum."""
    controls = _uncapped_completion_controls(
        model_id,
        include_explanations=include_explanations,
        variables=variables,
    )
    budget = completion_budget_from_kwargs(controls)
    ceiling = _completion_budget_ceiling(model_id)
    if budget is not None and budget > ceiling:
        return with_completion_budget(controls, ceiling)
    return controls


def _initial_completion_budget_tokens(
    model_id: str,
    variables: list[str] | None,
    include_explanations: bool = True,
) -> int | None:
    """Return the budget sent on an initial request for concrete outputs.

    ``variables`` must already reflect single-output mode or the first chunk,
    if either applies. This deliberately records the first API request rather
    than claiming to summarize later repair or escalation requests.
    """
    if variables is None:
        return None
    return completion_budget_from_kwargs(
        _completion_controls(
            model_id,
            include_explanations=include_explanations,
            variables=variables,
        )
    )


def _request_timeout_seconds(model_id: str, env: dict | None = None) -> int:
    def configured(name: str, current: int, default: int) -> int:
        if env is None:
            return current
        value = env.get(name)
        if value is None:
            return default
        try:
            return int(value)
        except (TypeError, ValueError):
            return default

    card = card_for(model_id)
    if card is not None and card.request_timeout_seconds is not None:
        return card.request_timeout_seconds
    if card is not None and card.thinking_budget:
        return configured(
            "POLICYBENCH_THINKING_CLAUDE_REQUEST_TIMEOUT_SECONDS",
            THINKING_CLAUDE_REQUEST_TIMEOUT_SECONDS,
            300,
        )
    if model_id.startswith("gemini/"):
        return configured(
            "POLICYBENCH_GEMINI_REQUEST_TIMEOUT_SECONDS",
            GEMINI_REQUEST_TIMEOUT_SECONDS,
            120,
        )
    if model_id == "gpt-5.5":
        return configured(
            "POLICYBENCH_GEMINI_PRO_REQUEST_TIMEOUT_SECONDS",
            GEMINI_PRO_REQUEST_TIMEOUT_SECONDS,
            60,
        )
    if model_id.startswith("xai/"):
        return configured(
            "POLICYBENCH_XAI_REQUEST_TIMEOUT_SECONDS",
            XAI_REQUEST_TIMEOUT_SECONDS,
            420,
        )
    if model_id in THINKING_DEFAULT_CLAUDE_MODELS:
        return configured(
            "POLICYBENCH_THINKING_CLAUDE_REQUEST_TIMEOUT_SECONDS",
            THINKING_CLAUDE_REQUEST_TIMEOUT_SECONDS,
            300,
        )
    if model_id.startswith("claude-"):
        return configured(
            "POLICYBENCH_CLAUDE_REQUEST_TIMEOUT_SECONDS",
            CLAUDE_REQUEST_TIMEOUT_SECONDS,
            120,
        )
    return configured(
        "POLICYBENCH_REQUEST_TIMEOUT_SECONDS",
        REQUEST_TIMEOUT_SECONDS,
        20,
    )


def _request_wall_timeout_seconds(request_kwargs: dict) -> float:
    """Return a local hard timeout slightly above the provider timeout."""
    provider_timeout = request_kwargs.get("timeout") or REQUEST_TIMEOUT_SECONDS
    provider_timeout = float(provider_timeout)
    return max(
        provider_timeout + REQUEST_WALL_TIMEOUT_GRACE_SECONDS,
        provider_timeout * REQUEST_WALL_TIMEOUT_MULTIPLIER,
    )


def _litellm_call_kwargs(request_kwargs: dict) -> dict:
    """Return the keyword arguments to hand LiteLLM for one call.

    With no key pinned, a call that misses the cache and goes on to store its
    response makes LiteLLM compute its cache key twice from the arguments it
    is given: once to look a stored answer up before the call, and again to
    store the response after it. In between it can rewrite those arguments in
    place. For the board's
    ``gemini/`` function tools, LiteLLM 1.95.0 removes
    ``additionalProperties: false`` from each object in the schema and the
    integer ``enum: [0, 1]`` of the binary outputs (it keeps an ``enum`` only
    on a string field, or where an ``anyOf`` allows a string). The response is
    then stored under a key that no freshly built request looks up, and a
    re-sent request is paid for again.

    Two things prevent that. LiteLLM gets a deep copy, so the caller's request
    stays as built and a retry sends the same request. And while the disk
    cache is on, ``cache_key`` pins the key of the request as built, which
    LiteLLM then uses for the lookup and for the store.

    The harness sends one user message through a synchronous, non-streaming
    ``completion`` call or a native ``responses`` call. For those requests the
    pinned key is the key LiteLLM looks up by itself, so a freshly built
    request finds every answer LiteLLM stored under the key it looked up, as
    before the pin. The pin does not reach three things:

    - Answers that ``gemini/`` tool requests stored before the pin. They sit
      under the rewritten schema's key. A freshly built request never found
      them. A retry that reused a request object LiteLLM had already
      rewritten could; the deep copy now leaves that object as built, so the
      retry pins the as-built key and no longer finds them. A request built
      with the rewritten schema still pins the rewritten key.
    - A request LiteLLM normalizes before its own lookup, such as a chat
      request to a target other than Gemini whose tool-call ids carry a
      Gemini thought signature, which LiteLLM strips first. The pin is taken
      before that, so it is not the key LiteLLM would compute.
    - A ``responses`` call LiteLLM bridges through ``completion``. Both calls
      would get the same pinned key.

    No caller sends the last two with the cache on.
    """
    call_kwargs = copy.deepcopy(request_kwargs)
    if litellm.cache is not None and "cache_key" not in call_kwargs:
        call_kwargs["cache_key"] = litellm.cache.get_cache_key(**call_kwargs)
    return call_kwargs


def _run_request_with_wall_timeout(request_fn, request_kwargs: dict):
    """Run one LiteLLM request with a process-local wall-clock timeout.

    Some provider clients can outlive the configured request timeout. The CLI
    runs requests on the main thread, so SIGALRM gives the runner a last-resort
    escape hatch while preserving normal behavior in non-main-thread contexts.

    LiteLLM never gets the caller's own request: see ``_litellm_call_kwargs``.
    """
    call_kwargs = _litellm_call_kwargs(request_kwargs)
    if (
        threading.current_thread() is not threading.main_thread()
        or not hasattr(signal, "SIGALRM")
        or not hasattr(signal, "setitimer")
    ):
        return request_fn(**call_kwargs)

    wall_timeout_seconds = _request_wall_timeout_seconds(request_kwargs)
    previous_handler = signal.getsignal(signal.SIGALRM)
    previous_timer = signal.getitimer(signal.ITIMER_REAL)

    def _raise_timeout(_signum, _frame):
        raise RequestWallTimeoutError(
            WALL_TIMEOUT_MESSAGE.format(seconds=wall_timeout_seconds)
        )

    signal.signal(signal.SIGALRM, _raise_timeout)
    signal.setitimer(signal.ITIMER_REAL, wall_timeout_seconds)
    try:
        return request_fn(**call_kwargs)
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, previous_handler)
        if previous_timer[0] > 0:
            signal.setitimer(signal.ITIMER_REAL, *previous_timer)


def _answer_contract_for_model(model_id: str, env: dict | None = None) -> str:
    # Sensitivity-run escape hatch, sibling of POLICYBENCH_TOOL_CHOICE and
    # POLICYBENCH_CHUNK_OVERRIDE: POLICYBENCH_CONTRACT_OVERRIDE=tool runs a
    # JSON-contract model with the answer tool declared, so a tool_choice=auto
    # sensitivity run has a tool for the model to choose. Never set for
    # leaderboard runs.
    source = os.environ if env is None else env
    return answer_contract_for(
        model_id,
        contract_override=source.get("POLICYBENCH_CONTRACT_OVERRIDE"),
    )


def _tool_choice_for(function_name: str) -> str | dict:
    """Return the tool_choice every chat-path builder sends for its tool.

    The canonical board forces the tool. POLICYBENCH_TOOL_CHOICE=auto is the
    sensitivity-run escape hatch that lets the model decide when to call it:
    Anthropic models skip thinking when the tool is forced (verified on
    claude-opus-5: forced tool or forced tool + explicit adaptive produce no
    thinking blocks; tool_choice auto produces them), so the board runs those
    Claudes without thinking while reasoning-by-default providers reason
    regardless. Never set this for leaderboard runs; scores under auto are
    not comparable to the board. The answer and explanation-repair builders
    both call this so a sensitivity run never mixes modes mid-scenario.
    """
    if os.environ.get("POLICYBENCH_TOOL_CHOICE") == "auto":
        return "auto"
    return {"type": "function", "function": {"name": function_name}}


def _uses_responses_api(model_id: str) -> bool:
    return model_id.startswith("gpt-5") or model_id.startswith("gpt-6")


@dataclass(frozen=True)
class ReasoningEffortOverride:
    """The one Claude model and effort level a sensitivity run sends."""

    model_id: str
    effort: str


def resolve_reasoning_effort_override(env) -> ReasoningEffortOverride | None:
    """Parse and validate ``POLICYBENCH_REASONING_EFFORT_OVERRIDE`` in ``env``.

    Unset means no override. A set value, the empty string included, must be
    ``<Claude litellm id>=<effort>`` with the id from config.MODELS and a level
    in ANTHROPIC_EFFORT_LEVELS; anything else raises SensitivityKnobError, for
    any model's run, rather than letting a run send the board's request under
    a sensitivity record. A set value also refuses LITELLM_DROP_PARAMS (litellm
    turns drop_params on for any non-empty value), under which litellm drops
    the field for these ids with only a warning.
    """
    if REASONING_EFFORT_OVERRIDE_ENV not in env:
        return None
    raw = env[REASONING_EFFORT_OVERRIDE_ENV]
    model_id, separator, effort = raw.partition("=")
    if (
        not separator
        or not model_id.startswith("claude-")
        or model_id not in set(MODELS.values())
        or effort not in ANTHROPIC_EFFORT_LEVELS
    ):
        raise SensitivityKnobError(
            f"{REASONING_EFFORT_OVERRIDE_ENV}={raw!r}: expected "
            "<Claude litellm id>=<effort>, with the id from config.MODELS and "
            f"the effort one of {', '.join(ANTHROPIC_EFFORT_LEVELS)}; unset the "
            "variable to send the board's request"
        )
    if env.get("LITELLM_DROP_PARAMS"):
        raise SensitivityKnobError(
            f"{REASONING_EFFORT_OVERRIDE_ENV} is set but so is "
            "LITELLM_DROP_PARAMS, under which litellm drops output_config for "
            f"{model_id} with only a warning; unset LITELLM_DROP_PARAMS"
        )
    return ReasoningEffortOverride(model_id, effort)


# What this process resolved from its own environment, as (the variable's
# text, the override): the first read fixes it for the process, so a worker's
# recorded treatment and every request it builds carry one value.
_PROCESS_REASONING_EFFORT_OVERRIDE: list[
    tuple[str | None, ReasoningEffortOverride | None]
] = []


def _reasoning_effort_override(
    env: dict | None = None,
) -> ReasoningEffortOverride | None:
    """The run's effort override.

    With ``env`` (the supervisor's worker environment), resolved from it.
    Without, resolved once from this process's environment: a later read that
    finds the variable changed raises SensitivityKnobError instead of sending
    a second value.
    """
    if env is not None:
        return resolve_reasoning_effort_override(env)
    text = os.environ.get(REASONING_EFFORT_OVERRIDE_ENV)
    if not _PROCESS_REASONING_EFFORT_OVERRIDE:
        override = resolve_reasoning_effort_override(os.environ)
        _PROCESS_REASONING_EFFORT_OVERRIDE.append((text, override))
    resolved_text, override = _PROCESS_REASONING_EFFORT_OVERRIDE[0]
    if text != resolved_text:
        raise SensitivityKnobError(
            f"{REASONING_EFFORT_OVERRIDE_ENV} changed from {resolved_text!r} to "
            f"{text!r} after this process resolved it; a run's recorded "
            "treatment and its requests must carry one value"
        )
    return override


def _thinking_configuration(model_id: str, env: dict | None = None) -> dict | None:
    """Describe the reasoning control used by the request builders.

    A provider-default entry means the harness sends no reasoning-control
    parameter for a model known to reason by default. ``None`` means the
    harness applies no thinking treatment for that model. Keeping explicit
    reasoning overrides behind this helper makes request construction and
    persisted treatment metadata share one source of truth.
    """
    return _thinking_for(model_id, _reasoning_effort_override(env))


def _thinking_for(
    model_id: str, override: ReasoningEffortOverride | None
) -> dict | None:
    """``_thinking_configuration`` for an already resolved effort override."""
    if override is not None and override.model_id == model_id:
        return {"reasoning_effort": override.effort}
    if model_id in REASONING_EFFORT_OVERRIDES:
        return {"reasoning_effort": REASONING_EFFORT_OVERRIDES[model_id]}
    card = card_for(model_id)
    if (card is not None and card.thinking_budget) or (
        model_id in THINKING_DEFAULT_CLAUDE_MODELS
    ):
        return {"mode": "provider_default"}
    return None


def _first_request_variables(
    model_id: str,
    variables: list[str],
    include_explanations: bool,
    *,
    single_output: bool = False,
    chunk_override: str | None = None,
) -> list[str]:
    """Select the outputs included in a model's first API request."""
    if single_output:
        return variables[:1]
    chunk_size = (
        explanation_chunk_size_for(model_id, chunk_override=chunk_override)
        if include_explanations
        else None
    )
    if chunk_size is not None:
        return variables[:chunk_size]
    return variables


def _apply_thinking_configuration(request_kwargs: dict, model_id: str) -> None:
    """Apply the explicit part of ``_thinking_configuration`` in place."""
    thinking = _thinking_configuration(model_id)
    if thinking is None or "reasoning_effort" not in thinking:
        return
    effort = thinking["reasoning_effort"]
    if not model_id.startswith("claude-"):
        request_kwargs["reasoning"] = {"effort": effort}
        return
    # Anthropic's Messages API takes effort as output_config.effort (a
    # `reasoning` dict would reach the API as an unknown field). litellm
    # passes the member through (with its bundled model map, also its effort
    # beta header; see REASONING_EFFORT_OVERRIDE_ENV), unless drop_params is
    # on: then it drops the field for these ids with only a warning, so the
    # request would not be the one recorded.
    if litellm.drop_params or request_kwargs.get("drop_params"):
        raise SensitivityKnobError(
            f"litellm drop_params is on, so litellm would drop output_config "
            f"for {model_id} while the run records effort {effort!r}"
        )
    output_config = dict(request_kwargs.get("output_config") or {})
    if output_config.get("effort", effort) != effort:
        raise SensitivityKnobError(
            f"{model_id}'s request already sets output_config.effort to "
            f"{output_config['effort']!r}; the run records {effort!r}"
        )
    request_kwargs["output_config"] = {**output_config, "effort": effort}
    # litellm's cache key leaves output_config out, so the disk cache would
    # replay a board answer for this request (and this answer for a board
    # request). The effort's own namespace keeps the two apart.
    request_kwargs["cache"] = {
        **(request_kwargs.get("cache") or {}),
        "namespace": _effort_cache_namespace(model_id, effort),
    }


def _effort_cache_namespace(model_id: str, effort: str) -> str:
    """The disk-cache namespace of a request that sends an explicit effort."""
    base = getattr(litellm.cache, "namespace", None) or (
        f"policybench:{PROMPT_CONTRACT_VERSION}"
    )
    return f"{base}:{model_id}:effort={effort}"


def _apply_openrouter_routing(request_kwargs: dict, model_id: str) -> None:
    """Add the card's OpenRouter provider routing to a request, in place.

    Every request builder calls this once the rest of the request is built:
    the answer and explanation requests on the chat and Responses transports
    here, and both branches of the onboarding probe. A model whose card sets
    no ``openrouter_provider`` gets nothing: no key is added, so its request,
    disk-cache key and namespace are byte for byte what they were before
    routing existed.

    With routing, the preferences go in ``extra_body``. LiteLLM 1.95.0 merges
    ``extra_body`` into the top level of the body it sends OpenRouter, so the
    request carries ``provider``. Its cache key leaves ``extra_body`` out, so
    a routed request and an unrouted one for the same prompt would share a
    key, and the disk cache would replay an answer from a host the routing
    excludes. The routing's own namespace keeps the two apart, as the effort
    override's does. A second call on the same request changes nothing.
    Raises ValueError (``openrouter_routing_for``) for routing on an id
    OpenRouter does not serve, or for a card-less variant of a routed model.
    """
    routing = openrouter_routing_for(model_id)
    if routing is None:
        return
    extra_body = dict(request_kwargs.get("extra_body") or {})
    if extra_body.get("provider", routing) != routing:
        raise ValueError(
            f"{model_id}'s request already carries OpenRouter provider "
            f"preferences {extra_body['provider']!r}; its card records {routing!r}"
        )
    request_kwargs["extra_body"] = {**extra_body, "provider": routing}
    cache = dict(request_kwargs.get("cache") or {})
    request_kwargs["cache"] = {
        **cache,
        "namespace": _openrouter_routing_cache_namespace(
            model_id, routing, namespace=cache.get("namespace")
        ),
    }


def _openrouter_routing_cache_namespace(
    model_id: str, routing: dict, *, namespace: str | None = None
) -> str:
    """The disk-cache namespace of a request that carries OpenRouter routing.

    ``namespace`` is one the request already has (an effort override's, which
    names the model); without one the routing extends the cache's own. A
    namespace that already ends with this routing is returned as it is, so
    routing a request twice gives the namespace of routing it once.
    """
    preferences = json.dumps(routing, sort_keys=True, separators=(",", ":"))
    suffix = f":openrouter_provider={preferences}"
    if namespace is None:
        base = getattr(litellm.cache, "namespace", None) or (
            f"policybench:{PROMPT_CONTRACT_VERSION}"
        )
        namespace = f"{base}:{model_id}"
    elif namespace.endswith(suffix):
        return namespace
    return f"{namespace}{suffix}"


def _chat_completion_request_kwargs(
    scenario: Scenario,
    variables: list[str],
    model_id: str,
    repair: bool = False,
    include_explanations: bool = True,
) -> tuple[list[dict], dict]:
    answer_contract = _answer_contract_for_model(model_id)
    prompt_builder = (
        make_no_tools_batch_repair_prompt if repair else make_no_tools_batch_prompt
    )
    prompt = prompt_builder(
        scenario,
        variables,
        answer_contract=answer_contract,
        include_explanations=include_explanations,
    )
    messages = [{"role": "user", "content": prompt}]
    request_kwargs = {
        "model": model_id,
        "messages": messages,
        "caching": True,
        "timeout": _request_timeout_seconds(model_id),
        **_completion_controls(
            model_id,
            include_explanations=include_explanations,
            variables=variables,
        ),
    }
    if answer_contract == "tool":
        tool = _build_answer_tool(
            variables,
            country=scenario.country,
            include_explanations=include_explanations,
        )
        request_kwargs.update(
            {"tools": [tool], "tool_choice": _tool_choice_for(ANSWER_FUNCTION_NAME)}
        )
    else:
        request_kwargs["response_format"] = {"type": "json_object"}
    _apply_thinking_configuration(request_kwargs, model_id)
    _apply_openrouter_routing(request_kwargs, model_id)
    return messages, request_kwargs


def _responses_request_kwargs(
    scenario: Scenario,
    variables: list[str],
    model_id: str,
    repair: bool = False,
    include_explanations: bool = True,
) -> tuple[list[dict], dict]:
    _reject_sensitivity_knobs_for_responses(model_id)
    answer_contract = _answer_contract_for_model(model_id)
    prompt_builder = (
        make_no_tools_batch_repair_prompt if repair else make_no_tools_batch_prompt
    )
    prompt = prompt_builder(
        scenario,
        variables,
        answer_contract=answer_contract,
        include_explanations=include_explanations,
    )
    request_kwargs = {
        "model": model_id,
        "input": prompt,
        "timeout": _request_timeout_seconds(model_id),
        "max_output_tokens": _completion_controls(
            model_id,
            include_explanations=include_explanations,
            variables=variables,
        )["max_completion_tokens"],
    }
    if answer_contract == "tool":
        request_kwargs.update(
            {
                "tools": [
                    _responses_tool_schema(
                        variables,
                        country=scenario.country,
                        include_explanations=include_explanations,
                    )
                ],
                "tool_choice": {
                    "type": "function",
                    "name": ANSWER_FUNCTION_NAME,
                },
            }
        )
    _apply_thinking_configuration(request_kwargs, model_id)
    _apply_openrouter_routing(request_kwargs, model_id)
    return [{"role": "user", "content": prompt}], request_kwargs


def _build_answer_tool(
    variables: list[str],
    country: str = "us",
    include_explanations: bool = True,
) -> dict:
    def value_schema(variable: str) -> dict:
        schema = {
            "type": "number",
            "description": get_variable_description(variable, country=country),
        }
        if metric_type_for_output(variable) == "binary":
            schema.update(
                {
                    "type": "integer",
                    "enum": [0, 1],
                    "description": (
                        get_variable_description(variable, country=country)
                        + " Use 1 for yes/eligible and 0 for no/not eligible."
                    ),
                }
            )
        return schema

    if include_explanations:
        outputs_schema = {
            "type": "object",
            "properties": {
                variable: {
                    "type": "object",
                    "properties": {
                        "value": value_schema(variable),
                        "explanation": {
                            "type": "string",
                            "description": (
                                "Brief explanation supporting this exact value"
                            ),
                        },
                    },
                    "required": ["value", "explanation"],
                    "additionalProperties": False,
                }
                for variable in variables
            },
            "required": list(variables),
            "additionalProperties": False,
        }
    else:
        outputs_schema = {
            "type": "object",
            "properties": {variable: value_schema(variable) for variable in variables},
            "required": list(variables),
            "additionalProperties": False,
        }
    parameters = outputs_schema
    if include_explanations:
        parameters = {
            "type": "object",
            "properties": {
                "outputs": outputs_schema,
            },
            "required": ["outputs"],
            "additionalProperties": False,
        }
    return {
        "type": "function",
        "function": {
            "name": ANSWER_FUNCTION_NAME,
            "description": (
                "Submit all requested benchmark outputs. "
                "Every requested key is required, including keys whose value is 0."
            ),
            "parameters": parameters,
        },
    }


def _build_explanation_tool(
    variables: list[str],
    country: str = "us",
) -> dict:
    parameters = {
        "type": "object",
        "properties": {
            variable: {
                "type": "string",
                "description": (
                    f"Brief explanation for the estimated {variable} value: "
                    f"{get_variable_description(variable, country=country)}"
                ),
            }
            for variable in variables
        },
        "required": list(variables),
        "additionalProperties": False,
    }
    return {
        "type": "function",
        "function": {
            "name": EXPLANATION_FUNCTION_NAME,
            "description": (
                "Submit explanations for already-returned numeric benchmark answers."
            ),
            "parameters": parameters,
        },
    }


def _responses_explanation_tool_schema(
    variables: list[str],
    country: str = "us",
) -> dict:
    function_schema = _build_explanation_tool(variables, country=country)["function"]
    return {
        "type": "function",
        "name": function_schema["name"],
        "description": function_schema["description"],
        "parameters": function_schema["parameters"],
    }


def _responses_tool_schema(
    variables: list[str],
    country: str = "us",
    include_explanations: bool = True,
) -> dict:
    function_schema = _build_answer_tool(
        variables,
        country=country,
        include_explanations=include_explanations,
    )["function"]
    return {
        "type": "function",
        "name": function_schema["name"],
        "description": function_schema["description"],
        "parameters": function_schema["parameters"],
    }


def _normalize_variables(variables: str | Iterable[str]) -> list[str]:
    if isinstance(variables, str):
        return [variables]
    return list(variables)


def _sum_optional_numbers(values: Iterable[float | int | None]) -> float | None:
    present = [float(value) for value in values if value is not None]
    if not present:
        return None
    return sum(present)


def _min_optional_numbers(values: Iterable[float | int | None]) -> float | None:
    present = [float(value) for value in values if value is not None]
    if not present:
        return None
    return min(present)


def _max_optional_numbers(values: Iterable[float | int | None]) -> float | None:
    present = [float(value) for value in values if value is not None]
    if not present:
        return None
    return max(present)


def _first_non_null(values: Iterable):
    for value in values:
        if value is not None and value != "":
            return value
    return None


def _combine_raw_responses(raw_responses: list[str | None]) -> str | None:
    present = [raw_response for raw_response in raw_responses if raw_response]
    if not present:
        return None
    if len(present) == 1:
        return present[0]
    return json.dumps({"responses": present})


def _missing_variables(predictions: dict[str, float | None]) -> list[str]:
    return [variable for variable, value in predictions.items() if value is None]


def _merge_predictions(
    base: dict[str, float | None],
    incoming: dict[str, float | None],
) -> dict[str, float | None]:
    merged = dict(base)
    for variable, value in incoming.items():
        if value is not None:
            merged[variable] = value
    return merged


def _combined_cost_is_estimated(results: list[dict]) -> bool | None:
    flags = [
        result.get("cost_is_estimated")
        for result in results
        if result.get("total_cost_usd") is not None
    ]
    if any(flag is True for flag in flags):
        return True
    if any(flag is False for flag in flags):
        return False
    return None


def _aggregate_request_results(results: list[dict]) -> dict:
    if not results:
        return {
            "raw_response": None,
            "elapsed_seconds": None,
            "request_started_at": None,
            "request_completed_at": None,
            "prompt_tokens": None,
            "completion_tokens": None,
            "total_tokens": None,
            "reasoning_tokens": None,
            "cached_prompt_tokens": None,
            "cache_write_prompt_tokens": None,
            "provider_reported_cost_usd": None,
            "reconstructed_cost_usd": None,
            "total_cost_usd": None,
            "cost_is_estimated": None,
            "estimated_cost_usd": None,
            "provider_response_id": None,
            "provider_system_fingerprint": None,
            "provider_resolved_model": None,
            **_aggregate_call_provenance([]),
        }

    return {
        "raw_response": _combine_raw_responses(
            [result.get("raw_response") for result in results]
        ),
        "elapsed_seconds": _sum_optional_numbers(
            result.get("elapsed_seconds") for result in results
        ),
        "request_started_at": _min_optional_numbers(
            result.get("request_started_at") for result in results
        ),
        "request_completed_at": _max_optional_numbers(
            result.get("request_completed_at") for result in results
        ),
        "prompt_tokens": _sum_optional_numbers(
            result.get("prompt_tokens") for result in results
        ),
        "completion_tokens": _sum_optional_numbers(
            result.get("completion_tokens") for result in results
        ),
        "total_tokens": _sum_optional_numbers(
            result.get("total_tokens") for result in results
        ),
        "reasoning_tokens": _sum_optional_numbers(
            result.get("reasoning_tokens") for result in results
        ),
        "cached_prompt_tokens": _sum_optional_numbers(
            result.get("cached_prompt_tokens") for result in results
        ),
        "cache_write_prompt_tokens": _sum_optional_numbers(
            result.get("cache_write_prompt_tokens") for result in results
        ),
        "provider_reported_cost_usd": _sum_optional_numbers(
            result.get("provider_reported_cost_usd") for result in results
        ),
        "reconstructed_cost_usd": _sum_optional_numbers(
            result.get("reconstructed_cost_usd") for result in results
        ),
        "total_cost_usd": _sum_optional_numbers(
            result.get("total_cost_usd") for result in results
        ),
        "cost_is_estimated": _combined_cost_is_estimated(results),
        "estimated_cost_usd": _sum_optional_numbers(
            result.get("estimated_cost_usd") for result in results
        ),
        "provider_response_id": _first_non_null(
            result.get("provider_response_id") for result in results
        ),
        "provider_system_fingerprint": _first_non_null(
            result.get("provider_system_fingerprint") for result in results
        ),
        "provider_resolved_model": _first_non_null(
            result.get("provider_resolved_model") for result in results
        ),
        **_aggregate_call_provenance(results),
    }


def _empty_failed_result(
    variables: list[str],
    error: Exception,
) -> dict:
    spend_records = _spend_records(error)
    return {
        "predictions": {variable: None for variable in variables},
        "explanations": {variable: None for variable in variables},
        "prediction": None,
        "error": _format_error(error),
        "repair_disagreements": [],
        "failure_sources": {},
        "budget_escalation_count": count_budget_escalations(spend_records),
        "spend_ledger": spend_records,
        **_aggregate_request_results([]),
    }


def extract_number(text: str) -> float | None:
    """Extract a numeric value from a standalone numeric payload."""
    if not text:
        return None

    full_match = _parse_standalone_number(text)
    if full_match is not None:
        return full_match

    return None


def _coerce_prediction_value(value) -> float | None:
    if isinstance(value, dict):
        return _coerce_prediction_value(value.get("value"))
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        try:
            value = float(value)
        except OverflowError:
            return None
    elif isinstance(value, str):
        value = extract_number(value)
    else:
        return None
    return value if value is not None and math.isfinite(value) else None


def _parse_json_object_string(value):
    if not isinstance(value, str):
        return value
    try:
        parsed = json.loads(value)
    except Exception:
        stripped = value.strip()
        if not stripped.startswith(("{", "[")):
            return value
        try:
            parsed, end = json.JSONDecoder().raw_decode(stripped)
        except Exception:
            return value
        trailing = stripped[end:].strip()
        if trailing and set(trailing) - {'"', "'"}:
            return value
        return parsed
    return parsed


def _json_text_candidates(value: str) -> list[str]:
    """Return JSON-like text variants for provider-escaped partial payloads."""
    candidates = [value]
    if '\\"' in value:
        unescaped = (
            value.replace('\\"', '"').replace("\\\\n", "\n").replace("\\\\t", "\t")
        )
        if unescaped not in candidates:
            candidates.append(unescaped)
    return candidates


def _balanced_json_object_at(text: str, start: int) -> str | None:
    """Return the complete JSON object starting at start, or None if truncated."""
    if start < 0 or start >= len(text) or text[start] != "{":
        return None

    depth = 0
    in_string = False
    escaped = False
    for index in range(start, len(text)):
        char = text[index]
        if in_string:
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == '"':
                in_string = False
            continue
        if char == '"':
            in_string = True
            continue
        if char == "{":
            depth += 1
            continue
        if char == "}":
            depth -= 1
            if depth == 0:
                return text[start : index + 1]
    return None


def _extract_complete_variable_objects_from_text(
    text: str,
    variables: list[str],
) -> dict[str, dict]:
    """Extract complete keyed JSON objects from otherwise invalid JSON text."""
    extracted: dict[str, dict] = {}
    for candidate in _json_text_candidates(text):
        for variable in variables:
            if variable in extracted:
                continue
            pattern = re.compile(rf'"{re.escape(variable)}"\s*:\s*{{')
            match = pattern.search(candidate)
            if not match:
                continue
            object_start = match.end() - 1
            object_text = _balanced_json_object_at(candidate, object_start)
            if object_text is None:
                continue
            try:
                parsed = json.loads(object_text)
            except json.JSONDecodeError:
                continue
            if isinstance(parsed, dict):
                extracted[variable] = parsed
    return extracted


def _find_variable_entries(payload, variables: list[str]) -> dict[str, dict]:
    """Find requested variable answer objects in nested provider payloads."""
    found: dict[str, dict] = {}

    def visit(value) -> None:
        if len(found) == len(variables):
            return
        if isinstance(value, str):
            parsed = _parse_json_object_string(value)
            if parsed is not value:
                visit(parsed)
            for variable, entry in _extract_complete_variable_objects_from_text(
                value,
                variables,
            ).items():
                found.setdefault(variable, entry)
            return
        if isinstance(value, list):
            for item in value:
                visit(item)
            return
        if not isinstance(value, dict):
            return
        for variable in variables:
            entry = value.get(variable)
            if isinstance(entry, dict):
                found.setdefault(variable, entry)
            elif entry is not None:
                found.setdefault(variable, {"value": entry})
        if "outputs" in value:
            visit(value.get("outputs"))
        for item in value.values():
            visit(item)

    visit(_extract_outputs_payload(payload))
    return found


def _extract_outputs_payload(payload):
    """Return the nested outputs object from a provider payload, if present."""
    if isinstance(payload, str):
        payload = _parse_json_object_string(payload)

    if not isinstance(payload, dict):
        return payload

    outputs = payload.get("outputs")
    if outputs is None:
        return payload

    outputs = _parse_json_object_string(outputs)
    if isinstance(outputs, dict):
        return outputs
    return payload


def _extract_terminal_explanation_value(explanation: str) -> float | None:
    match = EXPLANATION_VALUE_RE.search(explanation.strip())
    if not match:
        return None
    return _coerce_prediction_value(match.group(1))


def _numeric_values_match(left: float, right: float) -> bool:
    return abs(left - right) <= 1e-6 * max(1.0, abs(left), abs(right))


def _merge_repair_cells(
    base: dict,
    repair: dict,
    *,
    field: str,
    disagreements: list[dict],
) -> dict:
    """Fill invalid cells from a repair response without changing valid cells."""
    merged = dict(base)
    for variable, repair_value in repair.items():
        if repair_value is None:
            continue
        original_value = merged.get(variable)
        if original_value is None:
            merged[variable] = repair_value
            continue

        if field == "prediction":
            disagrees = not _numeric_values_match(
                float(original_value), float(repair_value)
            )
        else:
            disagrees = original_value != repair_value
        if not disagrees:
            continue

        diagnostic = {
            "variable": variable,
            "field": field,
            "original": original_value,
            "repair": repair_value,
        }
        disagreements.append(diagnostic)
        logger.warning(
            "Ignoring repair disagreement for %s %s: original=%r repair=%r",
            variable,
            field,
            original_value,
            repair_value,
        )
    return merged


def _nonblank_explanations(explanations: dict) -> dict:
    return {
        variable: (
            explanation
            if isinstance(explanation, str) and explanation.strip()
            else None
        )
        for variable, explanation in explanations.items()
    }


def _merge_repair_response(
    predictions: dict[str, float | None],
    explanations: dict[str, str | None],
    response_predictions: dict[str, float | None],
    response_explanations: dict[str, str | None],
    *,
    disagreements: list[dict],
) -> tuple[dict[str, float | None], dict[str, str | None]]:
    """Merge one repair response into the cells earlier responses produced.

    Sync's value and explanation repair rounds and the batch runner both merge
    through this, so the two harnesses keep the same cells for the same
    responses. (Sync's explanation-only pass merges its explanations with
    ``_merge_repair_cells`` directly.) Each field merges
    independently via ``_merge_repair_cells``: a present value is never replaced,
    a missing one is filled from the response, and a missing response value
    changes nothing. A blank explanation counts as missing, as it does in
    ``_missing_explanations``.
    """
    merged_predictions = _merge_repair_cells(
        predictions,
        response_predictions,
        field="prediction",
        disagreements=disagreements,
    )
    merged_explanations = _merge_repair_cells(
        _nonblank_explanations(explanations),
        _nonblank_explanations(response_explanations),
        field="explanation",
        disagreements=disagreements,
    )
    return merged_predictions, merged_explanations


def _enforce_explanation_value_contract(
    predictions: dict[str, float | None],
    explanations: dict[str, str | None],
    variables: list[str],
) -> tuple[dict[str, float | None], dict[str, str | None]]:
    """Use the terminal explanation value only when structured output is unusable.

    The response contract requires every explanation to end with a ``value = X``
    line. A valid structured/tool value is canonical. The explanation trailer only
    rescues a missing or unparseable structured value; disagreements are logged and
    leave the structured value unchanged. A structured value whose explanation has
    no usable trailer drops the explanation rather than the value.
    """
    checked_predictions = dict(predictions)
    checked_explanations = dict(explanations)
    for variable in variables:
        explanation = checked_explanations.get(variable)
        if not isinstance(explanation, str) or not explanation.strip():
            continue
        explanation_value = _extract_terminal_explanation_value(explanation)
        if explanation_value is None:
            checked_explanations[variable] = None
            continue
        prediction = checked_predictions.get(variable)
        if prediction is None:
            checked_predictions[variable] = explanation_value
        elif not _numeric_values_match(prediction, explanation_value):
            logger.warning(
                "Structured value disagrees with explanation trailer for %s: "
                "structured=%r explanation=%r; keeping structured value",
                variable,
                prediction,
                explanation_value,
            )
    return checked_predictions, checked_explanations


def _extract_predictions_from_payload(
    payload,
    variables: list[str],
) -> dict[str, float | None]:
    predictions = {variable: None for variable in variables}
    entries = _find_variable_entries(payload, variables)
    for variable, entry in entries.items():
        predictions[variable] = _coerce_prediction_value(entry)

    return predictions


def _extract_explanations_from_payload(
    payload,
    variables: list[str],
) -> dict[str, str | None]:
    explanations = {variable: None for variable in variables}
    entries = _find_variable_entries(payload, variables)
    for variable, entry in entries.items():
        explanation = entry.get("explanation")
        if isinstance(explanation, str):
            cleaned = explanation.strip()
            explanations[variable] = cleaned or None
    return explanations


def _missing_explanations(
    explanations: dict[str, str | None],
    variables: list[str],
) -> list[str]:
    return [
        variable
        for variable in variables
        if not isinstance(explanations.get(variable), str)
        or not explanations.get(variable, "").strip()
    ]


def _get_tool_call_function(tool_call):
    if tool_call is None:
        return None
    if isinstance(tool_call, dict):
        return tool_call.get("function")
    return getattr(tool_call, "function", None)


def _get_function_name(function_call) -> str | None:
    if function_call is None:
        return None
    if isinstance(function_call, dict):
        return function_call.get("name")
    return getattr(function_call, "name", None)


def _get_function_arguments(function_call):
    if function_call is None:
        return None
    if isinstance(function_call, dict):
        return function_call.get("arguments")
    return getattr(function_call, "arguments", None)


def _serialize_function_call(function_call) -> dict | None:
    name = _get_function_name(function_call)
    arguments = _get_function_arguments(function_call)
    if not isinstance(name, str):
        name = None
    if isinstance(arguments, (dict, list)):
        pass
    elif not isinstance(arguments, str):
        arguments = None

    if name is None and arguments is None:
        return None
    if function_call is None:
        return None
    return {
        "name": name,
        "arguments": arguments,
    }


def _serialize_response_payload(
    content, tool_calls=None, function_call=None
) -> str | None:
    payload = {}
    if content is not None:
        payload["content"] = content

    serialized_tool_calls = []
    for tool_call in tool_calls or []:
        function = _get_tool_call_function(tool_call)
        serialized_tool_calls.append(
            {
                "name": _get_function_name(function),
                "arguments": _get_function_arguments(function),
            }
        )
    if serialized_tool_calls:
        payload["tool_calls"] = serialized_tool_calls

    serialized_function_call = _serialize_function_call(function_call)
    if serialized_function_call is not None:
        payload["function_call"] = serialized_function_call

    if not payload:
        return None
    if set(payload) == {"content"} and isinstance(content, str):
        return content
    return json.dumps(payload)


def _get_response_item_attr(item, key: str):
    if item is None:
        return None
    if isinstance(item, dict):
        return item.get(key)
    return getattr(item, key, None)


def _responses_content_and_tool_calls(response) -> tuple[str | None, list[dict]]:
    output = getattr(response, "output", None) or []
    content_segments = []
    tool_calls = []
    for item in output:
        item_type = _get_response_item_attr(item, "type")
        if item_type == "function_call":
            tool_calls.append(
                {
                    "function": {
                        "name": _get_response_item_attr(item, "name"),
                        "arguments": _get_response_item_attr(item, "arguments"),
                    }
                }
            )
            continue
        if item_type != "message":
            continue
        for part in _get_response_item_attr(item, "content") or []:
            if _get_response_item_attr(part, "type") != "output_text":
                continue
            text = _get_response_item_attr(part, "text")
            if text:
                content_segments.append(text)

    content = getattr(response, "output_text", None)
    if not content and content_segments:
        content = "\n".join(content_segments)
    return content, tool_calls


def _response_finish_reason(
    response,
    *,
    responses_api: bool,
    completion_budget_tokens: int | None = None,
) -> str | None:
    """Normalize provider completion-limit signals to ``length``."""
    if not responses_api:
        choices = getattr(response, "choices", None) or []
        if not choices:
            return None
        reason = _get_response_item_attr(choices[0], "finish_reason")
        return str(reason) if isinstance(reason, str) else None

    reason = _get_response_item_attr(response, "finish_reason")
    if reason == "length":
        return "length"
    status = _get_response_item_attr(response, "status")
    details = _get_response_item_attr(response, "incomplete_details")
    incomplete_reason = _get_response_item_attr(details, "reason")
    if status == "incomplete" and incomplete_reason in {
        "max_output_tokens",
        "max_tokens",
        "length",
    }:
        return "length"
    if (
        status == "incomplete"
        and incomplete_reason is None
        and completion_budget_tokens is not None
    ):
        usage = _get_response_item_attr(response, "usage")
        output_tokens = _get_usage_value(usage, "completion_tokens")
        if output_tokens is None:
            output_tokens = _get_usage_value(usage, "output_tokens")
        if (
            isinstance(output_tokens, (int, float))
            and not isinstance(output_tokens, bool)
            and output_tokens >= completion_budget_tokens
        ):
            # LiteLLM's chat-to-Responses adapter currently drops the
            # underlying chat ``finish_reason``. A bare incomplete response
            # that consumed the requested output budget is the remaining
            # observable completion-cap signal; lower-token incomplete
            # responses (for example filters/refusals) are not escalated.
            return "length"
    if status == "length":
        return "length"
    if status == "completed":
        return "stop"
    if isinstance(reason, str):
        return reason
    return str(status) if isinstance(status, str) else None


def extract_predictions(
    content: str | None,
    variables: list[str],
    tool_calls=None,
    function_call=None,
) -> dict[str, float | None]:
    """Extract a mapping of variable -> prediction from tool output or valid JSON."""
    for tool_call in tool_calls or []:
        function = _get_tool_call_function(tool_call)
        if _get_function_name(function) != ANSWER_FUNCTION_NAME:
            continue
        arguments = _get_function_arguments(function)
        predictions = _extract_predictions_from_payload(arguments, variables)
        if any(value is not None for value in predictions.values()):
            return predictions

    if _get_function_name(function_call) == ANSWER_FUNCTION_NAME:
        arguments = _get_function_arguments(function_call)
        predictions = _extract_predictions_from_payload(arguments, variables)
        if any(value is not None for value in predictions.values()):
            return predictions

    return _extract_predictions_from_payload(content, variables)


def extract_explanations(
    content: str | None,
    variables: list[str],
    tool_calls=None,
    function_call=None,
) -> dict[str, str | None]:
    """Extract optional per-variable explanations from structured output."""
    for tool_call in tool_calls or []:
        function = _get_tool_call_function(tool_call)
        if _get_function_name(function) != ANSWER_FUNCTION_NAME:
            continue
        arguments = _get_function_arguments(function)
        explanations = _extract_explanations_from_payload(arguments, variables)
        if any(value is not None for value in explanations.values()):
            return explanations

    if _get_function_name(function_call) == ANSWER_FUNCTION_NAME:
        arguments = _get_function_arguments(function_call)
        explanations = _extract_explanations_from_payload(arguments, variables)
        if any(value is not None for value in explanations.values()):
            return explanations

    return _extract_explanations_from_payload(content, variables)


def _extract_explanation_repair_payload(payload, variables: list[str]) -> dict:
    if isinstance(payload, str):
        try:
            payload = json.loads(payload)
        except json.JSONDecodeError:
            return {variable: None for variable in variables}
    if not isinstance(payload, dict):
        return {variable: None for variable in variables}
    return {
        variable: (
            value.strip()
            if isinstance((value := payload.get(variable)), str) and value.strip()
            else None
        )
        for variable in variables
    }


def _extract_repaired_explanations(
    content: str | None,
    variables: list[str],
    tool_calls=None,
    function_call=None,
) -> dict:
    for tool_call in tool_calls or []:
        function = _get_tool_call_function(tool_call)
        if _get_function_name(function) != EXPLANATION_FUNCTION_NAME:
            continue
        explanations = _extract_explanation_repair_payload(
            _get_function_arguments(function), variables
        )
        if any(value is not None for value in explanations.values()):
            return explanations

    if _get_function_name(function_call) == EXPLANATION_FUNCTION_NAME:
        explanations = _extract_explanation_repair_payload(
            _get_function_arguments(function_call), variables
        )
        if any(value is not None for value in explanations.values()):
            return explanations

    return _extract_explanation_repair_payload(content, variables)


def _request_explanations_once(
    scenario: Scenario,
    variables: list[str],
    answers: dict[str, float],
    model_id: str,
    spend_callback: Callable[[list[dict]], None] | None = None,
    *,
    completion_budget_tokens: int | None = None,
    escalated_from_budget_tokens: int | None = None,
) -> dict:
    answer_contract = _answer_contract_for_model(model_id)
    prompt = make_explanation_repair_prompt(
        scenario,
        variables,
        answers,
        answer_contract=answer_contract,
    )
    if _uses_responses_api(model_id):
        _reject_sensitivity_knobs_for_responses(model_id)
        messages = [{"role": "user", "content": prompt}]
        request_kwargs = {
            "model": model_id,
            "input": prompt,
            "timeout": _request_timeout_seconds(model_id),
            "max_output_tokens": _completion_controls(
                model_id,
                include_explanations=True,
                variables=variables,
            )["max_completion_tokens"],
            "tools": [
                _responses_explanation_tool_schema(
                    variables,
                    country=scenario.country,
                )
            ],
            "tool_choice": {
                "type": "function",
                "name": EXPLANATION_FUNCTION_NAME,
            },
        }
        _apply_thinking_configuration(request_kwargs, model_id)
        _apply_openrouter_routing(request_kwargs, model_id)
        request_fn = responses
    else:
        messages = [{"role": "user", "content": prompt}]
        request_kwargs = {
            "model": model_id,
            "messages": messages,
            "caching": True,
            "timeout": _request_timeout_seconds(model_id),
            **_completion_controls(
                model_id,
                include_explanations=True,
                variables=variables,
            ),
        }
        if answer_contract == "tool":
            request_kwargs.update(
                {
                    "tools": [
                        _build_explanation_tool(
                            variables,
                            country=scenario.country,
                        )
                    ],
                    "tool_choice": _tool_choice_for(EXPLANATION_FUNCTION_NAME),
                }
            )
        else:
            request_kwargs["response_format"] = {"type": "json_object"}
        _apply_thinking_configuration(request_kwargs, model_id)
        _apply_openrouter_routing(request_kwargs, model_id)
        request_fn = completion

    if completion_budget_tokens is not None:
        request_kwargs = with_completion_budget(
            request_kwargs,
            completion_budget_tokens,
        )
    request_completion_budget = completion_budget_from_kwargs(request_kwargs)
    call_key = f"sync:{uuid4().hex}"
    request_started_at = time.time()
    started_at = time.perf_counter()
    usage: dict = {}
    try:
        response = _run_request_with_wall_timeout(request_fn, request_kwargs)
        elapsed_seconds = time.perf_counter() - started_at
        request_completed_at = time.time()
        if _uses_responses_api(model_id):
            content, tool_calls = _responses_content_and_tool_calls(response)
            function_call = None
        else:
            message = response.choices[0].message
            content = getattr(message, "content", None)
            tool_calls = getattr(message, "tool_calls", None)
            function_call = getattr(message, "function_call", None)
        finish_reason = _response_finish_reason(
            response,
            responses_api=_uses_responses_api(model_id),
            completion_budget_tokens=request_completion_budget,
        )
        raw_response = _serialize_response_payload(
            content=content,
            tool_calls=tool_calls,
            function_call=function_call,
        )
        explanations = _extract_repaired_explanations(
            content,
            variables,
            tool_calls=tool_calls,
            function_call=function_call,
        )
        for variable in variables:
            explanation = explanations.get(variable)
            if not isinstance(explanation, str) or not explanation.strip():
                explanations[variable] = None
                continue
            explanation_value = _extract_terminal_explanation_value(explanation)
            answer = answers.get(variable)
            if explanation_value is None or answer is None:
                explanations[variable] = None
                continue
            if not _numeric_values_match(explanation_value, float(answer)):
                explanations[variable] = None
        usage = _extract_usage_metadata(response, model_id, messages, content or "")
        cache_hit = _response_cache_hit(response)
        spend_record = _spend_ledger_record(
            call_key=call_key,
            phase="explanation_repair",
            attempt=1,
            status=(
                "parse_error"
                if any(explanations.get(variable) is None for variable in variables)
                else "ok"
            ),
            scenario=scenario,
            variables=variables,
            model_id=model_id,
            request_started_at=request_started_at,
            request_completed_at=request_completed_at,
            elapsed_seconds=elapsed_seconds,
            usage=usage,
            cache_hit=cache_hit,
            completion_budget_tokens=request_completion_budget,
            escalated_from_budget_tokens=escalated_from_budget_tokens,
        )
        _emit_spend_records(spend_callback, [spend_record])
        return {
            "explanations": explanations,
            "raw_response": raw_response,
            "elapsed_seconds": elapsed_seconds,
            "request_started_at": request_started_at,
            "request_completed_at": request_completed_at,
            "finish_reason": finish_reason,
            "completion_budget": request_completion_budget,
            **usage,
            **_request_call_provenance(elapsed_seconds, cache_hit),
            "spend_ledger": [spend_record],
        }
    except SensitivityKnobError:
        raise
    except Exception as error:
        if getattr(error, "_policybench_spend_persistence_failure", False):
            raise
        request_completed_at = time.time()
        spend_record = _spend_ledger_record(
            call_key=call_key,
            phase="explanation_repair",
            attempt=1,
            status="provider_error",
            scenario=scenario,
            variables=variables,
            model_id=model_id,
            request_started_at=request_started_at,
            request_completed_at=request_completed_at,
            elapsed_seconds=time.perf_counter() - started_at,
            usage=usage,
            error=_format_error(error),
            completion_budget_tokens=request_completion_budget,
            escalated_from_budget_tokens=escalated_from_budget_tokens,
        )
        _emit_spend_records(spend_callback, [spend_record])
        _attach_spend_records(error, [spend_record])
        raise


def _request_explanations_with_budget_escalation(
    scenario: Scenario,
    variables: list[str],
    answers: dict[str, float],
    model_id: str,
    *,
    base_explanations: dict[str, str | None],
    repair_disagreements: list[dict],
    spend_callback: Callable[[list[dict]], None] | None,
) -> dict:
    """Repair explanations, escalating length-truncated missing cells."""
    explanations = dict(base_explanations)
    request_results: list[dict] = []
    exhausted_variables: set[str] = set()
    escalation_count = 0
    request_variables = list(variables)
    budget_override: int | None = None
    escalated_from: int | None = None

    while True:
        try:
            result = _request_explanations_once(
                scenario,
                request_variables,
                {variable: answers[variable] for variable in request_variables},
                model_id,
                spend_callback=spend_callback,
                completion_budget_tokens=budget_override,
                escalated_from_budget_tokens=escalated_from,
            )
        except SensitivityKnobError:
            raise
        except Exception as error:
            prior_spend = [
                record
                for prior_result in request_results
                for record in _spend_records(prior_result)
            ]
            if prior_spend:
                _attach_spend_records(error, prior_spend)
            error._policybench_partial_explanation_round = {
                "explanations": explanations,
                "request_results": request_results,
                "exhausted_variables": exhausted_variables,
                "budget_escalation_count": escalation_count,
            }
            raise

        request_results.append(result)
        explanations = _merge_repair_cells(
            explanations,
            result.get("explanations", {}),
            field="explanation",
            disagreements=repair_disagreements,
        )
        remaining = [
            variable
            for variable in request_variables
            if not str(explanations.get(variable) or "").strip()
        ]
        if result.get("finish_reason") != "length" or not remaining:
            break

        current_budget = result.get("completion_budget")
        if current_budget is None:
            break
        next_budget = next_completion_budget(
            int(current_budget),
            _completion_budget_ceiling(model_id),
        )
        if next_budget is None:
            exhausted_variables.update(remaining)
            break

        logger.warning(
            "Escalating completion budget: model=%s scenario=%s "
            "from_budget=%s to_budget=%s",
            model_id,
            scenario.id,
            current_budget,
            next_budget,
        )
        escalation_count += 1
        if any(
            str(result["explanations"].get(variable) or "").strip()
            for variable in request_variables
        ):
            request_variables = remaining
        budget_override = next_budget
        escalated_from = int(current_budget)

    return {
        "explanations": explanations,
        "request_results": request_results,
        "exhausted_variables": exhausted_variables,
        "budget_escalation_count": escalation_count,
    }


def _request_predictions_once(
    scenario: Scenario,
    variables: list[str],
    model_id: str,
    *,
    repair: bool = False,
    include_explanations: bool = True,
    spend_callback: Callable[[list[dict]], None] | None = None,
    completion_budget_tokens: int | None = None,
    escalated_from_budget_tokens: int | None = None,
) -> dict:
    if _uses_responses_api(model_id):
        messages, request_kwargs = _responses_request_kwargs(
            scenario=scenario,
            variables=variables,
            model_id=model_id,
            repair=repair,
            include_explanations=include_explanations,
        )
        request_fn = responses
    else:
        messages, request_kwargs = _chat_completion_request_kwargs(
            scenario=scenario,
            variables=variables,
            model_id=model_id,
            repair=repair,
            include_explanations=include_explanations,
        )
        request_fn = completion

    if completion_budget_tokens is not None:
        request_kwargs = with_completion_budget(
            request_kwargs,
            completion_budget_tokens,
        )
    request_completion_budget = completion_budget_from_kwargs(request_kwargs)
    spend_records = []
    phase = "repair" if repair else "initial"
    for attempt in range(MAX_ATTEMPTS):
        call_key = f"sync:{uuid4().hex}"
        request_started_at = time.time()
        started_at = time.perf_counter()
        usage: dict = {}
        try:
            response = _run_request_with_wall_timeout(request_fn, request_kwargs)
            elapsed_seconds = time.perf_counter() - started_at
            request_completed_at = time.time()
            if _uses_responses_api(model_id):
                content, tool_calls = _responses_content_and_tool_calls(response)
                function_call = None
            else:
                message = response.choices[0].message
                content = getattr(message, "content", None)
                tool_calls = getattr(message, "tool_calls", None)
                function_call = getattr(message, "function_call", None)
            finish_reason = _response_finish_reason(
                response,
                responses_api=_uses_responses_api(model_id),
                completion_budget_tokens=request_completion_budget,
            )
            raw_response = _serialize_response_payload(
                content=content,
                tool_calls=tool_calls,
                function_call=function_call,
            )
            predictions = extract_predictions(
                content=content,
                variables=variables,
                tool_calls=tool_calls,
                function_call=function_call,
            )
            explanations = extract_explanations(
                content=content,
                variables=variables,
                tool_calls=tool_calls,
                function_call=function_call,
            )
            predictions, explanations = _enforce_explanation_value_contract(
                predictions,
                explanations,
                variables,
            )
            usage = _extract_usage_metadata(
                response,
                model_id,
                messages,
                raw_response or content,
            )
            cache_hit = _response_cache_hit(response)
            has_parse_error = any(
                predictions.get(variable) is None for variable in variables
            ) or (
                include_explanations
                and any(
                    not str(explanations.get(variable) or "").strip()
                    for variable in variables
                )
            )
            spend_records.append(
                _spend_ledger_record(
                    call_key=call_key,
                    phase=phase,
                    attempt=attempt + 1,
                    status="parse_error" if has_parse_error else "ok",
                    scenario=scenario,
                    variables=variables,
                    model_id=model_id,
                    request_started_at=request_started_at,
                    request_completed_at=request_completed_at,
                    elapsed_seconds=elapsed_seconds,
                    usage=usage,
                    cache_hit=cache_hit,
                    completion_budget_tokens=request_completion_budget,
                    escalated_from_budget_tokens=(
                        escalated_from_budget_tokens if attempt == 0 else None
                    ),
                )
            )
            _emit_spend_records(spend_callback, [spend_records[-1]])
            return {
                "predictions": predictions,
                "explanations": explanations,
                "raw_response": raw_response,
                "elapsed_seconds": elapsed_seconds,
                "request_started_at": request_started_at,
                "request_completed_at": request_completed_at,
                "finish_reason": finish_reason,
                "completion_budget": request_completion_budget,
                "budget_escalation_count": int(
                    escalated_from_budget_tokens is not None
                ),
                **usage,
                **_request_call_provenance(elapsed_seconds, cache_hit),
                "spend_ledger": spend_records,
            }
        except SensitivityKnobError:
            raise
        except Exception as e:
            if getattr(e, "_policybench_spend_persistence_failure", False):
                raise
            request_completed_at = time.time()
            elapsed_seconds = time.perf_counter() - started_at
            spend_records.append(
                _spend_ledger_record(
                    call_key=call_key,
                    phase=phase,
                    attempt=attempt + 1,
                    status="provider_error",
                    scenario=scenario,
                    variables=variables,
                    model_id=model_id,
                    request_started_at=request_started_at,
                    request_completed_at=request_completed_at,
                    elapsed_seconds=elapsed_seconds,
                    usage=usage,
                    error=_format_error(e),
                    completion_budget_tokens=request_completion_budget,
                    escalated_from_budget_tokens=(
                        escalated_from_budget_tokens if attempt == 0 else None
                    ),
                )
            )
            _emit_spend_records(spend_callback, [spend_records[-1]])
            if attempt == MAX_ATTEMPTS - 1 or not _should_retry(e):
                _attach_spend_records(e, spend_records)
                raise
            delay = RETRY_BASE_DELAY * (2**attempt)
            print(f"  Retry {attempt + 1}: {e!r:.60s}... {delay}s")
            time.sleep(delay)

    raise RuntimeError("Request loop exited unexpectedly")


def _request_predictions_with_budget_escalation(
    scenario: Scenario,
    variables: list[str],
    model_id: str,
    *,
    repair: bool,
    include_explanations: bool,
    base_predictions: dict[str, float | None],
    base_explanations: dict[str, str | None],
    repair_disagreements: list[dict],
    spend_callback: Callable[[list[dict]], None] | None,
) -> dict:
    """Run one logical request, escalating only length-truncated misses."""
    predictions = dict(base_predictions)
    explanations = dict(base_explanations)
    request_results: list[dict] = []
    exhausted_variables: set[str] = set()
    escalation_count = 0
    request_variables = list(variables)
    request_is_repair = repair
    budget_override: int | None = None
    escalated_from: int | None = None

    while True:
        try:
            result = _request_predictions_once(
                scenario,
                request_variables,
                model_id,
                repair=request_is_repair,
                include_explanations=include_explanations,
                spend_callback=spend_callback,
                completion_budget_tokens=budget_override,
                escalated_from_budget_tokens=escalated_from,
            )
        except SensitivityKnobError:
            raise
        except Exception as error:
            prior_spend = [
                record
                for prior_result in request_results
                for record in _spend_records(prior_result)
            ]
            if prior_spend:
                _attach_spend_records(error, prior_spend)
            error._policybench_partial_budget_round = {
                "predictions": predictions,
                "explanations": explanations,
                "request_results": request_results,
                "exhausted_variables": exhausted_variables,
                "budget_escalation_count": escalation_count,
            }
            raise

        request_results.append(result)
        predictions, explanations = _merge_repair_response(
            predictions,
            explanations,
            result["predictions"],
            result.get("explanations", {}),
            disagreements=repair_disagreements,
        )

        remaining = [
            variable
            for variable in request_variables
            if predictions.get(variable) is None
            or (
                include_explanations
                and not str(explanations.get(variable) or "").strip()
            )
        ]
        if result.get("finish_reason") != "length" or not remaining:
            break

        current_budget = result.get("completion_budget")
        if current_budget is None:
            break
        next_budget = next_completion_budget(
            int(current_budget),
            _completion_budget_ceiling(model_id),
        )
        if next_budget is None:
            exhausted_variables.update(remaining)
            break

        logger.warning(
            "Escalating completion budget: model=%s scenario=%s "
            "from_budget=%s to_budget=%s",
            model_id,
            scenario.id,
            current_budget,
            next_budget,
        )
        escalation_count += 1
        yielded_valid_cell = any(
            result["predictions"].get(variable) is not None
            or (
                include_explanations
                and bool(str(result["explanations"].get(variable) or "").strip())
            )
            for variable in request_variables
        )
        if yielded_valid_cell:
            request_variables = remaining
            request_is_repair = True
        budget_override = next_budget
        escalated_from = int(current_budget)

    return {
        "predictions": predictions,
        "explanations": explanations,
        "request_results": request_results,
        "exhausted_variables": exhausted_variables,
        "budget_escalation_count": escalation_count,
    }


def run_single_no_tools(
    scenario: Scenario,
    variable: str | Iterable[str],
    model_id: str,
    include_explanations: bool = True,
    _allow_chunking: bool = True,
    _spend_callback: Callable[[list[dict]], None] | None = None,
) -> dict:
    """Run a single scenario for one or more variables without tools."""
    variables = _normalize_variables(variable)
    chunk_size = _required_explanation_chunk_size(model_id, include_explanations)
    if _allow_chunking and chunk_size and len(variables) > chunk_size:
        chunk_results = []
        predictions = {}
        explanations = {}
        errors = []
        for chunk in _chunk_variables(variables, chunk_size):
            try:
                chunk_result = run_single_no_tools(
                    scenario,
                    chunk,
                    model_id,
                    include_explanations=include_explanations,
                    _allow_chunking=False,
                    _spend_callback=_spend_callback,
                )
            except SensitivityKnobError:
                raise
            except Exception as error:
                if getattr(error, "_policybench_spend_persistence_failure", False):
                    raise
                if _is_model_fatal_error(error):
                    _attach_spend_records(
                        error,
                        [
                            record
                            for result in chunk_results
                            for record in _spend_records(result)
                        ],
                    )
                    raise
                chunk_result = _empty_failed_result(chunk, error)
            chunk_results.append(chunk_result)
            predictions.update(chunk_result["predictions"])
            explanations.update(
                {
                    variable: value
                    for variable, value in chunk_result.get("explanations", {}).items()
                    if value is not None
                }
            )
            if chunk_result.get("error"):
                errors.append(chunk_result["error"])

        raw_response = json.dumps(
            {
                "chunked_responses": [
                    {
                        "variables": chunk,
                        "raw_response": result.get("raw_response"),
                    }
                    for chunk, result in zip(
                        _chunk_variables(variables, chunk_size),
                        chunk_results,
                        strict=True,
                    )
                ]
            }
        )
        return {
            "predictions": predictions,
            "explanations": explanations,
            "prediction": predictions[variables[0]] if len(variables) == 1 else None,
            "error": "; ".join(errors) if errors else None,
            "raw_response": raw_response,
            "elapsed_seconds": _sum_optional_field(chunk_results, "elapsed_seconds"),
            "request_started_at": _min_optional_numbers(
                result.get("request_started_at") for result in chunk_results
            ),
            "request_completed_at": _max_optional_numbers(
                result.get("request_completed_at") for result in chunk_results
            ),
            "prompt_tokens": _sum_optional_field(chunk_results, "prompt_tokens"),
            "completion_tokens": _sum_optional_field(
                chunk_results, "completion_tokens"
            ),
            "total_tokens": _sum_optional_field(chunk_results, "total_tokens"),
            "reasoning_tokens": _sum_optional_field(chunk_results, "reasoning_tokens"),
            "cached_prompt_tokens": _sum_optional_field(
                chunk_results, "cached_prompt_tokens"
            ),
            "cache_write_prompt_tokens": _sum_optional_field(
                chunk_results, "cache_write_prompt_tokens"
            ),
            "provider_reported_cost_usd": _sum_optional_field(
                chunk_results, "provider_reported_cost_usd"
            ),
            "reconstructed_cost_usd": _sum_optional_field(
                chunk_results, "reconstructed_cost_usd"
            ),
            "total_cost_usd": _sum_optional_field(chunk_results, "total_cost_usd"),
            "cost_is_estimated": _combined_cost_is_estimated(chunk_results),
            "estimated_cost_usd": _sum_optional_field(
                chunk_results, "estimated_cost_usd"
            ),
            "provider_response_id": _first_non_null(
                result.get("provider_response_id") for result in chunk_results
            ),
            "provider_system_fingerprint": _first_non_null(
                result.get("provider_system_fingerprint") for result in chunk_results
            ),
            "provider_resolved_model": _first_non_null(
                result.get("provider_resolved_model") for result in chunk_results
            ),
            **_aggregate_call_provenance(chunk_results),
            "repair_disagreements": [
                disagreement
                for result in chunk_results
                for disagreement in result.get("repair_disagreements", [])
            ],
            "failure_sources": {
                variable: source
                for result in chunk_results
                for variable, source in result.get("failure_sources", {}).items()
            },
            "budget_escalation_count": sum(
                int(result.get("budget_escalation_count", 0))
                for result in chunk_results
            ),
            "spend_ledger": [
                record for result in chunk_results for record in _spend_records(result)
            ],
        }

    request_results: list[dict] = []
    spend_records: list[dict] = []
    predictions = {variable: None for variable in variables}
    explanations = {variable: None for variable in variables}
    repair_errors = []
    repair_disagreements: list[dict] = []
    exhausted_variables: set[str] = set()
    budget_escalation_count = 0
    request_failed = False

    try:
        initial_round = _request_predictions_with_budget_escalation(
            scenario,
            variables,
            model_id,
            repair=False,
            include_explanations=include_explanations,
            base_predictions=predictions,
            base_explanations=explanations,
            repair_disagreements=repair_disagreements,
            spend_callback=_spend_callback,
        )
    except SensitivityKnobError:
        raise
    except Exception as error:
        if getattr(
            error, "_policybench_spend_persistence_failure", False
        ) or _is_model_fatal_error(error):
            raise
        partial_round = getattr(error, "_policybench_partial_budget_round", None)
        has_valid_partial = partial_round and any(
            value is not None for value in partial_round["predictions"].values()
        )
        if not has_valid_partial:
            raise
        initial_round = partial_round
        spend_records.extend(_spend_records(error))
        repair_errors.append(_format_error(error))
        request_failed = True
    request_results.extend(initial_round["request_results"])
    if not request_failed:
        spend_records.extend(
            record
            for result in initial_round["request_results"]
            for record in _spend_records(result)
        )
    predictions = initial_round["predictions"]
    explanations = initial_round["explanations"]
    exhausted_variables.update(initial_round["exhausted_variables"])
    budget_escalation_count += initial_round["budget_escalation_count"]

    missing = _missing_variables(predictions)
    missing_explanations = (
        _missing_explanations(explanations, variables) if include_explanations else []
    )
    for _ in range(0 if request_failed else MAX_REPAIR_ROUNDS):
        repair_targets = sorted(
            (set(missing) | set(missing_explanations)) - exhausted_variables
        )
        if not repair_targets:
            break
        try:
            repair_round = _request_predictions_with_budget_escalation(
                scenario,
                repair_targets,
                model_id,
                repair=True,
                include_explanations=include_explanations,
                base_predictions=predictions,
                base_explanations=explanations,
                repair_disagreements=repair_disagreements,
                spend_callback=_spend_callback,
            )
        except SensitivityKnobError:
            raise
        except Exception as error:
            if getattr(
                error, "_policybench_spend_persistence_failure", False
            ) or _is_model_fatal_error(error):
                _attach_spend_records(error, spend_records)
                raise
            spend_records.extend(_spend_records(error))
            request_failed = True
            partial_round = getattr(
                error,
                "_policybench_partial_budget_round",
                None,
            )
            if partial_round:
                request_results.extend(partial_round["request_results"])
                predictions = partial_round["predictions"]
                explanations = partial_round["explanations"]
                exhausted_variables.update(partial_round["exhausted_variables"])
                budget_escalation_count += partial_round["budget_escalation_count"]
                missing = _missing_variables(predictions)
                missing_explanations = (
                    _missing_explanations(explanations, variables)
                    if include_explanations
                    else []
                )
            repair_errors.append(_format_error(error))
            break
        request_results.extend(repair_round["request_results"])
        spend_records.extend(
            record
            for result in repair_round["request_results"]
            for record in _spend_records(result)
        )
        predictions = repair_round["predictions"]
        explanations = repair_round["explanations"]
        exhausted_variables.update(repair_round["exhausted_variables"])
        budget_escalation_count += repair_round["budget_escalation_count"]
        missing = _missing_variables(predictions)
        missing_explanations = (
            _missing_explanations(explanations, variables)
            if include_explanations
            else []
        )

    if (
        include_explanations
        and not request_failed
        and not missing
        and missing_explanations
    ):
        explanation_answers = {
            variable: predictions[variable]
            for variable in missing_explanations
            if predictions.get(variable) is not None
            and variable not in exhausted_variables
        }
        if explanation_answers:
            try:
                explanation_round = _request_explanations_with_budget_escalation(
                    scenario,
                    list(explanation_answers),
                    explanation_answers,
                    model_id,
                    base_explanations=explanations,
                    repair_disagreements=repair_disagreements,
                    spend_callback=_spend_callback,
                )
                request_results.extend(explanation_round["request_results"])
                spend_records.extend(
                    record
                    for result in explanation_round["request_results"]
                    for record in _spend_records(result)
                )
                explanations = explanation_round["explanations"]
                exhausted_variables.update(explanation_round["exhausted_variables"])
                budget_escalation_count += explanation_round["budget_escalation_count"]
                missing_explanations = _missing_explanations(explanations, variables)
            except SensitivityKnobError:
                raise
            except Exception as error:
                if getattr(
                    error, "_policybench_spend_persistence_failure", False
                ) or _is_model_fatal_error(error):
                    _attach_spend_records(error, spend_records)
                    raise
                spend_records.extend(_spend_records(error))
                partial_round = getattr(
                    error,
                    "_policybench_partial_explanation_round",
                    None,
                )
                if partial_round:
                    request_results.extend(partial_round["request_results"])
                    explanations = partial_round["explanations"]
                    exhausted_variables.update(partial_round["exhausted_variables"])
                    budget_escalation_count += partial_round["budget_escalation_count"]
                    missing_explanations = _missing_explanations(
                        explanations,
                        variables,
                    )
                repair_errors.append(_format_error(error))

    if missing or missing_explanations:
        for result in request_results:
            reason = result.get("anthropic_stop_reason")
            if reason and reason not in repair_errors:
                repair_errors.append(reason)

    exhausted_missing = sorted(set(missing) & exhausted_variables)
    ordinary_missing = sorted(set(missing) - exhausted_variables)
    if exhausted_missing:
        repair_errors.append(
            "budget_exhausted_at_ceiling: " + ", ".join(exhausted_missing)
        )
    if ordinary_missing:
        repair_errors.append(
            "Missing predictions after repair: " + ", ".join(ordinary_missing)
        )
    ordinary_missing_explanations = sorted(
        set(missing_explanations) - exhausted_variables
    )
    exhausted_missing_explanations = sorted(
        (set(missing_explanations) & exhausted_variables) - set(missing)
    )
    if include_explanations and exhausted_missing_explanations:
        repair_errors.append(
            "budget_exhausted_at_ceiling (explanation): "
            + ", ".join(exhausted_missing_explanations)
        )
    if include_explanations and ordinary_missing_explanations:
        repair_errors.append(
            "Missing explanations after repair: "
            + ", ".join(ordinary_missing_explanations)
        )

    aggregated = _aggregate_request_results(request_results)
    return {
        "predictions": predictions,
        "explanations": explanations,
        "prediction": predictions[variables[0]] if len(variables) == 1 else None,
        "error": "; ".join(repair_errors) if repair_errors else None,
        "repair_disagreements": repair_disagreements,
        "failure_sources": {
            variable: "budget_exhausted_at_ceiling" for variable in exhausted_missing
        },
        "budget_escalation_count": budget_escalation_count,
        "spend_ledger": spend_records,
        **aggregated,
    }


def expected_output_counts(outputs_by_scenario: Iterable[list[str]]) -> list[int]:
    """Keep manifest offsets for workers and reject runs with no rows to merge."""
    counts = [len(outputs) for outputs in outputs_by_scenario]
    if not any(counts):
        raise ValueError("No applicable outputs for any scenario in the manifest.")
    return counts


def _load_existing_rows(
    output_path: str | None,
    scenarios: list[Scenario],
    programs: list[str],
    include_explanations: bool = True,
) -> tuple[list[dict], set[tuple[str, str]]]:
    if not output_path:
        return [], set()

    path = Path(output_path)
    existing = _read_existing_output(path)
    if existing is None:
        return [], set()

    if existing.empty:
        return [], set()

    group_columns = ["model", "scenario_id"]
    completed_keys: set[tuple[str, str]] = set()
    keep_mask = pd.Series(False, index=existing.index)
    expected_programs = {
        scenario.id: set(expand_programs_for_scenario(programs, scenario))
        for scenario in scenarios
    }

    for key, group in existing.groupby(group_columns):
        has_all_programs = set(group["variable"]) >= expected_programs.get(
            key[1],
            set(programs),
        )
        has_infrastructure_error = (
            "error" in group.columns
            and group["error"]
            .fillna("")
            .astype(str)
            .map(is_infrastructure_error_text)
            .any()
        )
        has_explanation_column = not include_explanations or (
            "explanation" in group.columns
        )
        if has_all_programs and has_explanation_column and not has_infrastructure_error:
            completed_keys.add((key[0], key[1]))
            keep_mask.loc[group.index] = True

    retained = existing.loc[keep_mask].copy()
    rows = retained.to_dict("records")
    return rows, completed_keys


def _output_metadata_path(output_path: str | None) -> Path | None:
    if not output_path:
        return None
    return Path(f"{output_path}.meta.json")


def _response_id_or_none(value: str) -> str | None:
    """A response id read from a CSV cell, kept as written.

    An id such as ``NA`` or ``null`` is an id; only an empty cell is none.
    """
    return value or None


# Read a CSV's response ids as written rather than as pandas' missing values.
_RESPONSE_ID_CONVERTERS = {"provider_response_id": _response_id_or_none}


def _read_existing_output(path: Path) -> pd.DataFrame | None:
    if not path.exists() or path.stat().st_size == 0:
        return None
    try:
        return pd.read_csv(path, converters=_RESPONSE_ID_CONVERTERS)
    except pd.errors.EmptyDataError:
        return None


def _package_file_sha256(filename: str) -> str:
    return hashlib.sha256(Path(__file__).with_name(filename).read_bytes()).hexdigest()


def _response_contract_metadata() -> dict:
    return {
        "prompt_contract_version": PROMPT_CONTRACT_VERSION,
        "answer_function_name": ANSWER_FUNCTION_NAME,
        "explanation_function_name": EXPLANATION_FUNCTION_NAME,
        "response_shape": "outputs.{variable}.{value,explanation}",
        "explanation_value_contract": "terminal explanation value equals numeric value",
        "prompt_template_sha256": _package_file_sha256("prompts.py"),
        "benchmark_spec_sha256": _package_file_sha256("benchmark_specs.json"),
    }


def _serialize_scenario(scenario: Scenario) -> str:
    return json.dumps(
        scenario_to_dict(scenario),
        separators=(",", ":"),
        sort_keys=True,
    )


def _scenario_hash(scenarios: list[Scenario]) -> str:
    scenario_signature = json.dumps(
        [
            {
                "scenario_id": scenario.id,
                "scenario_json": _serialize_scenario(scenario),
            }
            for scenario in scenarios
        ],
        separators=(",", ":"),
        sort_keys=True,
    )
    return hashlib.sha256(scenario_signature.encode("utf-8")).hexdigest()


def _scenario_countries(scenarios: list[Scenario]) -> set[str]:
    return {(scenario.country or "us").lower() for scenario in scenarios}


def _build_resume_metadata(
    *,
    task: str,
    scenarios: list[Scenario],
    models: dict[str, str],
    programs: list[str],
    run_id: str | None,
    include_explanations: bool,
    env: dict | None = None,
    policyengine_bundles: dict | None = None,
) -> dict:
    """Metadata recorded beside a resumable output and compared on resume.

    ``policyengine_bundles``, when given, holds already-computed bundles keyed
    by country (the supervisor's copy of its run's provenance file); otherwise
    they are resolved for this process.
    """
    countries = _scenario_countries(scenarios)
    first_scenario_variables = next(
        (
            variables
            for scenario in scenarios
            if (variables := expand_programs_for_scenario(programs, scenario))
        ),
        None,
    )
    return {
        "metadata_version": RESUME_METADATA_VERSION,
        "task": task,
        "run_id": run_id,
        "include_explanations": include_explanations,
        "scenario_count": len(scenarios),
        "scenario_hash": _scenario_hash(scenarios),
        "programs": sorted(programs),
        "models": {name: models[name] for name in sorted(models)},
        "treatment": _treatment_metadata(
            models,
            include_explanations,
            first_scenario_variables=first_scenario_variables,
            single_output=task == "eval_no_tools_single_output",
            env=env,
        ),
        "policyengine_bundles": (
            resolve_policyengine_bundles(countries, env=env)
            if policyengine_bundles is None
            else {
                country: policyengine_bundles[country] for country in sorted(countries)
            }
        ),
        "response_contract": _response_contract_metadata(),
        "completion_budget_escalation": {
            "strategy": "double_on_length_with_missing_payload",
            "default_ceiling": MAX_ESCALATED_COMPLETION_TOKENS,
            "model_ceilings": {
                name: _completion_budget_ceiling(models[name])
                for name in sorted(models)
            },
        },
    }


def _treatment_metadata(
    models: dict[str, str],
    include_explanations: bool,
    *,
    first_scenario_variables: list[str] | None = None,
    single_output: bool = False,
    env: dict | None = None,
) -> dict:
    """Effective per-model serving treatment recorded beside a resumable output.

    A resumed file must not mix rows from different answer contracts,
    tool_choice modes, or chunk sizes: the sensitivity knobs
    (POLICYBENCH_TOOL_CHOICE, POLICYBENCH_CONTRACT_OVERRIDE,
    POLICYBENCH_CHUNK_OVERRIDE) change the request without changing the model
    id, so the resume check compares this block too.
    """
    source = os.environ if env is None else env
    max_repair_rounds = MAX_REPAIR_ROUNDS if env is None else _max_repair_rounds(source)
    treatment = {}
    for name, model_id in sorted(models.items()):
        answer_contract = _answer_contract_for_model(model_id, env=env)
        treatment[name] = {
            "answer_contract": answer_contract,
            "tool_choice_mode": (
                None
                if answer_contract != "tool"
                else (
                    "auto"
                    if source.get("POLICYBENCH_TOOL_CHOICE") == "auto"
                    else "forced"
                )
            ),
            "explanation_chunk_size": _required_explanation_chunk_size(
                model_id,
                include_explanations,
                env=env,
            ),
            "contract_override": source.get("POLICYBENCH_CONTRACT_OVERRIDE"),
            "max_repair_rounds": max_repair_rounds,
            "initial_completion_budget_tokens": _initial_completion_budget_tokens(
                model_id,
                (
                    _first_request_variables(
                        model_id,
                        first_scenario_variables,
                        include_explanations,
                        single_output=single_output,
                        chunk_override=source.get("POLICYBENCH_CHUNK_OVERRIDE"),
                    )
                    if first_scenario_variables is not None
                    else None
                ),
                include_explanations=include_explanations,
            ),
            "thinking": _thinking_configuration(model_id, env=env),
            "request_timeout_seconds": _request_timeout_seconds(model_id, env=env),
        }
        # Only a routed model records routing, so every other model's resume
        # metadata is unchanged; a change of routing then fails the resume.
        routing = openrouter_routing_for(model_id)
        if routing is not None:
            treatment[name]["openrouter_provider"] = routing
    return treatment


def _reject_sensitivity_knobs_for_responses(
    model_id: str, env: dict | None = None
) -> None:
    """Refuse the sensitivity knobs on the Responses API transport.

    The Responses builders (initial answer and explanation repair) send the
    forced answer tool only; POLICYBENCH_TOOL_CHOICE=auto and
    POLICYBENCH_CONTRACT_OVERRIDE are implemented for the chat transport alone.
    Failing fast keeps a run from being fingerprinted as auto/JSON while every
    request it sent was forced-tool (policybench#139 tracks the Responses
    equivalents).
    """
    source = os.environ if env is None else env
    knobs = sorted(
        key
        for key in ("POLICYBENCH_TOOL_CHOICE", "POLICYBENCH_CONTRACT_OVERRIDE")
        if source.get(key)
    )
    if knobs and _uses_responses_api(model_id):
        raise SensitivityKnobError(
            f"{model_id} runs on the Responses API transport, which sends the "
            f"forced answer tool only; {', '.join(knobs)} are not implemented "
            "for it (policybench#139). Unset them or choose a chat-transport model."
        )


def _write_resume_metadata(output_path: str | None, metadata: dict) -> None:
    metadata_path = _output_metadata_path(output_path)
    if metadata_path is None:
        return
    runtime_metadata = dict(metadata)
    runtime_metadata["budget_escalation_count"] = count_budget_escalations(
        read_spend_ledger(spend_ledger_path(output_path))
    )
    metadata_path.parent.mkdir(parents=True, exist_ok=True)
    temporary = metadata_path.with_name(f".{metadata_path.name}.{uuid4().hex}.tmp")
    try:
        temporary.write_text(
            json.dumps(runtime_metadata, indent=2, sort_keys=True),
            encoding="utf-8",
        )
        temporary.replace(metadata_path)
    finally:
        temporary.unlink(missing_ok=True)


def _validate_resume_metadata(
    output_path: str | None, expected: dict, scenarios: list[Scenario]
) -> None:
    if not output_path:
        return

    path = Path(output_path)
    metadata_path = _output_metadata_path(output_path)
    if metadata_path is None:
        return

    ledger_path = spend_ledger_path(path)
    has_output = path.exists() and path.stat().st_size > 0
    has_ledger = ledger_path.exists() and ledger_path.stat().st_size > 0
    if not has_output and not has_ledger:
        return
    if not metadata_path.exists():
        raise ValueError(
            f"Existing run is missing its resume metadata sidecar at {metadata_path}. "
            f"Keep both the output ({path}) and the spend ledger ({ledger_path}) "
            "if present. Restore the matching sidecar or use a fresh output path."
        )

    existing = json.loads(metadata_path.read_text(encoding="utf-8"))
    mismatches = []
    for key in (
        "metadata_version",
        "task",
        "run_id",
        "include_explanations",
        "scenario_count",
        "scenario_hash",
        "programs",
        "models",
        "treatment",
        "policyengine_bundles",
        "response_contract",
        "completion_budget_escalation",
    ):
        if existing.get(key) != expected.get(key):
            mismatches.append(key)

    if (
        mismatches == ["treatment"]
        and scenarios
        and not expand_programs_for_scenario(expected["programs"], scenarios[0])
    ):
        # Legacy sidecars budgeted for the first household's empty output list.
        legacy_treatment = _treatment_metadata(
            expected["models"],
            expected["include_explanations"],
            first_scenario_variables=[],
            single_output=expected["task"] == "eval_no_tools_single_output",
        )
        if existing["treatment"] == legacy_treatment:
            return

    if mismatches:
        mismatch_list = ", ".join(mismatches)
        raise ValueError(
            f"Existing output at {path} does not match the requested benchmark "
            f"settings ({mismatch_list}). Use a fresh output path instead of "
            "resuming this file."
        )


def _save_checkpoint(
    output_path: str | None,
    rows: list[dict],
    metadata: dict,
) -> None:
    if not output_path:
        return
    path = Path(output_path)
    if not rows:
        if path.exists():
            path.unlink()
        _write_resume_metadata(output_path, metadata)
        return
    pd.DataFrame(rows).to_csv(path, index=False)
    _write_resume_metadata(output_path, metadata)


def _persist_spend_records(
    output_path: str | None,
    source,
    *,
    model_name: str,
    model_id: str,
    scenario_id: str,
    run_id: str | None,
) -> None:
    if not output_path:
        return
    records = _spend_records(source)
    if not records:
        return
    for record in records:
        record.setdefault("model", model_name)
        record.setdefault("model_id", model_id)
        record.setdefault("scenario_id", scenario_id)
        if run_id is not None:
            record.setdefault("run_id", run_id)
    upsert_spend_ledger(spend_ledger_path(output_path), records)


def _make_spend_callback(
    output_path: str | None,
    *,
    model_name: str,
    model_id: str,
    scenario_id: str,
    run_id: str | None,
) -> Callable[[list[dict]], None] | None:
    if not output_path:
        return None

    def persist(records: list[dict]) -> None:
        _persist_spend_records(
            output_path,
            {"spend_ledger": records},
            model_name=model_name,
            model_id=model_id,
            scenario_id=scenario_id,
            run_id=run_id,
        )

    return persist


def _load_existing_single_output_rows(
    output_path: str | None,
    include_explanations: bool = True,
) -> tuple[list[dict], set[tuple[str, str, str]]]:
    if not output_path:
        return [], set()

    existing = _read_existing_output(Path(output_path))
    if existing is None:
        return [], set()
    required_columns = {"model", "scenario_id", "variable", "prediction"}
    if not required_columns.issubset(existing.columns):
        return [], set()

    infrastructure_error_mask = (
        existing["error"].fillna("").astype(str).map(is_infrastructure_error_text)
        if "error" in existing.columns
        else pd.Series(False, index=existing.index)
    )
    if include_explanations and "explanation" not in existing.columns:
        return [], set()

    keep_mask = ~infrastructure_error_mask
    retained = existing.loc[keep_mask].copy()
    completed_keys = {
        (str(row.model), str(row.scenario_id), str(row.variable))
        for row in retained.itertuples()
    }
    return retained.to_dict("records"), completed_keys


def run_no_tools_eval(
    scenarios: list[Scenario],
    models: dict[str, str] | None = None,
    programs: list[str] | None = None,
    output_path: str | None = None,
    run_id: str | None = None,
    include_explanations: bool = True,
) -> pd.DataFrame:
    """Run the AI-alone evaluation across all models.

    If output_path is provided, saves incrementally every
    ``CHECKPOINT_EVERY_ROWS`` rows.

    Returns DataFrame with columns:
        model, scenario_id, variable, prediction, explanation, failure_source,
        raw_response, error, elapsed_seconds, prompt_tokens, completion_tokens,
        total_tokens, reasoning_tokens, cached_prompt_tokens,
        cache_write_prompt_tokens, estimated_cost_usd
    """
    if models is None:
        models = MODELS
    if programs is None:
        programs = PROGRAMS

    for model_id in models.values():
        _reject_sensitivity_knobs_for_responses(model_id)

    resume_metadata = _build_resume_metadata(
        task="eval_no_tools_batch",
        scenarios=scenarios,
        models=models,
        programs=programs,
        run_id=run_id,
        include_explanations=include_explanations,
    )
    _validate_resume_metadata(output_path, resume_metadata, scenarios)
    _write_resume_metadata(output_path, resume_metadata)
    all_rows, completed = _load_existing_rows(
        output_path,
        scenarios,
        programs,
        include_explanations=include_explanations,
    )
    applicable_scenarios = []
    for scenario in scenarios:
        scenario_programs = expand_programs_for_scenario(programs, scenario)
        if scenario_programs:
            applicable_scenarios.append((scenario, scenario_programs))
    applicable_scenario_ids = {scenario.id for scenario, _ in applicable_scenarios}
    total = len(models) * len(applicable_scenario_ids)
    done = sum(
        model_name in models and scenario_id in applicable_scenario_ids
        for model_name, scenario_id in completed
    )

    fatal_models = []
    for model_name, model_id in models.items():
        for scenario, scenario_programs in applicable_scenarios:
            key = (model_name, scenario.id)
            if key in completed:
                continue
            try:
                result = run_single_no_tools(
                    scenario,
                    scenario_programs,
                    model_id,
                    include_explanations=include_explanations,
                    _spend_callback=_make_spend_callback(
                        output_path,
                        model_name=model_name,
                        model_id=model_id,
                        scenario_id=scenario.id,
                        run_id=run_id,
                    ),
                )
            except SensitivityKnobError:
                raise
            except Exception as e:
                if getattr(e, "_policybench_spend_persistence_failure", False):
                    raise
                _persist_spend_records(
                    output_path,
                    e,
                    model_name=model_name,
                    model_id=model_id,
                    scenario_id=scenario.id,
                    run_id=run_id,
                )
                error = _format_error(e)
                print(f"  ERROR [{model_name}] {scenario.id}: {error}")
                if _is_model_fatal_error(e):
                    fatal_models.append(model_name)
                    print(
                        f"  Stopping {model_name} due to fatal error; "
                        "unattempted rows will be retried on resume."
                    )
                    if output_path:
                        _save_checkpoint(output_path, all_rows, resume_metadata)
                    break
                if _is_retryable_provider_error(e):
                    if output_path:
                        _save_checkpoint(output_path, all_rows, resume_metadata)
                    raise
                result = {
                    "predictions": {variable: None for variable in scenario_programs},
                    "explanations": {variable: None for variable in scenario_programs},
                    "raw_response": None,
                    "error": error,
                    "elapsed_seconds": None,
                    "prompt_tokens": None,
                    "completion_tokens": None,
                    "total_tokens": None,
                    "reasoning_tokens": None,
                    "cached_prompt_tokens": None,
                    "cache_write_prompt_tokens": None,
                    "provider_reported_cost_usd": None,
                    "reconstructed_cost_usd": None,
                    "total_cost_usd": None,
                    "cost_is_estimated": None,
                    "estimated_cost_usd": None,
                    **_aggregate_call_provenance([]),
                    "failure_sources": {},
                    "budget_escalation_count": 0,
                }
            else:
                _persist_spend_records(
                    output_path,
                    result,
                    model_name=model_name,
                    model_id=model_id,
                    scenario_id=scenario.id,
                    run_id=run_id,
                )
                error = result.get("error")
                if is_retryable_provider_error_text(error):
                    if output_path:
                        _save_checkpoint(output_path, all_rows, resume_metadata)
                    raise RuntimeError(error)
                if is_infrastructure_error_text(error):
                    fatal_models.append(model_name)
                    print(
                        f"  Stopping {model_name} due to fatal error; "
                        "unattempted rows will be retried on resume."
                    )
                    if output_path:
                        _save_checkpoint(output_path, all_rows, resume_metadata)
                    break

            batch_size = len(scenario_programs)
            call_id = ":".join(
                [part for part in [run_id, model_name, scenario.id] if part is not None]
            )
            elapsed_seconds = result.get("elapsed_seconds")
            prompt_tokens = result.get("prompt_tokens")
            completion_tokens = result.get("completion_tokens")
            total_tokens = result.get("total_tokens")
            reasoning_tokens = result.get("reasoning_tokens")
            cached_prompt_tokens = result.get("cached_prompt_tokens")
            cache_write_prompt_tokens = result.get("cache_write_prompt_tokens")
            provider_reported_cost_usd = result.get("provider_reported_cost_usd")
            reconstructed_cost_usd = result.get("reconstructed_cost_usd")
            total_cost_usd = result.get("total_cost_usd")
            cost_is_estimated = result.get("cost_is_estimated")
            estimated_cost_usd = result.get("estimated_cost_usd")
            live_elapsed_seconds = result.get("live_elapsed_seconds")
            for variable in scenario_programs:
                prediction = result["predictions"].get(variable)
                explanation = result.get("explanations", {}).get(variable)
                all_rows.append(
                    {
                        **({"run_id": run_id} if run_id is not None else {}),
                        "call_id": call_id,
                        "model": model_name,
                        "scenario_id": scenario.id,
                        "variable": variable,
                        "prediction": prediction,
                        "explanation": explanation,
                        "failure_source": result.get("failure_sources", {}).get(
                            variable
                        ),
                        "raw_response": result["raw_response"],
                        "error": error,
                        "elapsed_seconds": (
                            elapsed_seconds / batch_size
                            if elapsed_seconds is not None
                            else None
                        ),
                        # Absolute epoch bounds of the response's provider
                        # call(s); shared verbatim by every row in the batch so
                        # wall-clock spans can be derived downstream (#80).
                        "request_started_at": result.get("request_started_at"),
                        "request_completed_at": result.get("request_completed_at"),
                        "prompt_tokens": (
                            prompt_tokens / batch_size
                            if prompt_tokens is not None
                            else None
                        ),
                        "completion_tokens": (
                            completion_tokens / batch_size
                            if completion_tokens is not None
                            else None
                        ),
                        "total_tokens": (
                            total_tokens / batch_size
                            if total_tokens is not None
                            else None
                        ),
                        "reasoning_tokens": (
                            reasoning_tokens / batch_size
                            if reasoning_tokens is not None
                            else None
                        ),
                        "cached_prompt_tokens": (
                            cached_prompt_tokens / batch_size
                            if cached_prompt_tokens is not None
                            else None
                        ),
                        "cache_write_prompt_tokens": (
                            cache_write_prompt_tokens / batch_size
                            if cache_write_prompt_tokens is not None
                            else None
                        ),
                        "provider_reported_cost_usd": (
                            provider_reported_cost_usd / batch_size
                            if provider_reported_cost_usd is not None
                            else None
                        ),
                        "reconstructed_cost_usd": (
                            reconstructed_cost_usd / batch_size
                            if reconstructed_cost_usd is not None
                            else None
                        ),
                        "total_cost_usd": (
                            total_cost_usd / batch_size
                            if total_cost_usd is not None
                            else None
                        ),
                        "cost_is_estimated": cost_is_estimated,
                        "estimated_cost_usd": (
                            estimated_cost_usd / batch_size
                            if estimated_cost_usd is not None
                            else None
                        ),
                        "provider_response_id": result.get("provider_response_id"),
                        "provider_system_fingerprint": result.get(
                            "provider_system_fingerprint"
                        ),
                        "provider_resolved_model": result.get(
                            "provider_resolved_model"
                        ),
                        # Counts cover the household's whole request group,
                        # so every row repeats them; live time splits like
                        # elapsed_seconds.
                        "live_calls": result.get("live_calls"),
                        "cache_hit_calls": result.get("cache_hit_calls"),
                        "live_elapsed_seconds": (
                            live_elapsed_seconds / batch_size
                            if live_elapsed_seconds is not None
                            else None
                        ),
                    }
                )

            completed.add(key)
            done += 1
            if done < total and done % CHECKPOINT_EVERY_ROWS == 0:
                print(f"  Progress: {done}/{total} ({done * 100 // total}%)")
                if output_path:
                    _save_checkpoint(output_path, all_rows, resume_metadata)

    df = pd.DataFrame(all_rows)
    if fatal_models:
        df.attrs["fatal_models"] = fatal_models
    if output_path:
        _save_checkpoint(output_path, all_rows, resume_metadata)
    if total and done == total:
        print(f"  Progress: {done}/{total} (100%)")
    return df


def run_no_tools_single_output_eval(
    scenarios: list[Scenario],
    models: dict[str, str] | None = None,
    programs: list[str] | None = None,
    output_path: str | None = None,
    run_id: str | None = None,
    include_explanations: bool = True,
) -> pd.DataFrame:
    """Run AI-alone evaluation one output at a time."""
    if models is None:
        models = MODELS
    if programs is None:
        programs = PROGRAMS

    for model_id in models.values():
        _reject_sensitivity_knobs_for_responses(model_id)

    resume_metadata = _build_resume_metadata(
        task="eval_no_tools_single_output",
        scenarios=scenarios,
        models=models,
        programs=programs,
        run_id=run_id,
        include_explanations=include_explanations,
    )
    _validate_resume_metadata(output_path, resume_metadata, scenarios)
    _write_resume_metadata(output_path, resume_metadata)
    all_rows, completed = _load_existing_single_output_rows(
        output_path,
        include_explanations=include_explanations,
    )
    scenario_programs_by_id = {
        scenario.id: expand_programs_for_scenario(programs, scenario)
        for scenario in scenarios
    }
    total = len(models) * sum(
        len(scenario_programs) for scenario_programs in scenario_programs_by_id.values()
    )
    done = len(completed)

    fatal_models = []
    for model_name, model_id in models.items():
        for scenario in scenarios:
            for variable in scenario_programs_by_id[scenario.id]:
                key = (model_name, scenario.id, variable)
                if key in completed:
                    continue
                try:
                    result = run_single_no_tools(
                        scenario,
                        variable,
                        model_id,
                        include_explanations=include_explanations,
                        _spend_callback=_make_spend_callback(
                            output_path,
                            model_name=model_name,
                            model_id=model_id,
                            scenario_id=scenario.id,
                            run_id=run_id,
                        ),
                    )
                except SensitivityKnobError:
                    raise
                except Exception as e:
                    if getattr(e, "_policybench_spend_persistence_failure", False):
                        raise
                    _persist_spend_records(
                        output_path,
                        e,
                        model_name=model_name,
                        model_id=model_id,
                        scenario_id=scenario.id,
                        run_id=run_id,
                    )
                    error = _format_error(e)
                    print(f"  ERROR [{model_name}] {scenario.id} {variable}: {error}")
                    if _is_model_fatal_error(e):
                        fatal_models.append(model_name)
                        print(
                            f"  Stopping {model_name} due to fatal error; "
                            "unattempted rows will be retried on resume."
                        )
                        if output_path:
                            _save_checkpoint(output_path, all_rows, resume_metadata)
                        break
                    if _is_retryable_provider_error(e):
                        if output_path:
                            _save_checkpoint(output_path, all_rows, resume_metadata)
                        raise
                    result = {
                        "predictions": {variable: None},
                        "explanations": {variable: None},
                        "raw_response": None,
                        "error": error,
                        "elapsed_seconds": None,
                        "prompt_tokens": None,
                        "completion_tokens": None,
                        "total_tokens": None,
                        "reasoning_tokens": None,
                        "cached_prompt_tokens": None,
                        "cache_write_prompt_tokens": None,
                        "provider_reported_cost_usd": None,
                        "reconstructed_cost_usd": None,
                        "total_cost_usd": None,
                        "cost_is_estimated": None,
                        "estimated_cost_usd": None,
                        "provider_response_id": None,
                        "provider_system_fingerprint": None,
                        "provider_resolved_model": None,
                        **_aggregate_call_provenance([]),
                        "failure_sources": {},
                        "budget_escalation_count": 0,
                    }
                else:
                    _persist_spend_records(
                        output_path,
                        result,
                        model_name=model_name,
                        model_id=model_id,
                        scenario_id=scenario.id,
                        run_id=run_id,
                    )
                    error = result.get("error")
                    if is_retryable_provider_error_text(error):
                        if output_path:
                            _save_checkpoint(output_path, all_rows, resume_metadata)
                        raise RuntimeError(error)
                    if is_infrastructure_error_text(error):
                        fatal_models.append(model_name)
                        print(
                            f"  Stopping {model_name} due to fatal error; "
                            "unattempted rows will be retried on resume."
                        )
                        if output_path:
                            _save_checkpoint(output_path, all_rows, resume_metadata)
                        break

                call_id = ":".join(
                    [
                        part
                        for part in [run_id, model_name, scenario.id, variable]
                        if part is not None
                    ]
                )
                all_rows.append(
                    {
                        **({"run_id": run_id} if run_id is not None else {}),
                        "call_id": call_id,
                        "model": model_name,
                        "scenario_id": scenario.id,
                        "variable": variable,
                        "prediction": result["predictions"].get(variable),
                        "explanation": result.get("explanations", {}).get(variable),
                        "failure_source": result.get("failure_sources", {}).get(
                            variable
                        ),
                        "raw_response": result["raw_response"],
                        "error": error,
                        "elapsed_seconds": result.get("elapsed_seconds"),
                        "request_started_at": result.get("request_started_at"),
                        "request_completed_at": result.get("request_completed_at"),
                        "prompt_tokens": result.get("prompt_tokens"),
                        "completion_tokens": result.get("completion_tokens"),
                        "total_tokens": result.get("total_tokens"),
                        "reasoning_tokens": result.get("reasoning_tokens"),
                        "cached_prompt_tokens": result.get("cached_prompt_tokens"),
                        "cache_write_prompt_tokens": result.get(
                            "cache_write_prompt_tokens"
                        ),
                        "provider_reported_cost_usd": result.get(
                            "provider_reported_cost_usd"
                        ),
                        "reconstructed_cost_usd": result.get("reconstructed_cost_usd"),
                        "total_cost_usd": result.get("total_cost_usd"),
                        "cost_is_estimated": result.get("cost_is_estimated"),
                        "estimated_cost_usd": result.get("estimated_cost_usd"),
                        "provider_response_id": result.get("provider_response_id"),
                        "provider_system_fingerprint": result.get(
                            "provider_system_fingerprint"
                        ),
                        "provider_resolved_model": result.get(
                            "provider_resolved_model"
                        ),
                        "live_calls": result.get("live_calls"),
                        "cache_hit_calls": result.get("cache_hit_calls"),
                        "live_elapsed_seconds": result.get("live_elapsed_seconds"),
                    }
                )

                completed.add(key)
                done += 1
                if done % CHECKPOINT_EVERY_ROWS == 0:
                    print(f"  Progress: {done}/{total} ({done * 100 // total}%)")
                    if output_path:
                        _save_checkpoint(output_path, all_rows, resume_metadata)

            if model_name in fatal_models:
                break

    df = pd.DataFrame(all_rows)
    if fatal_models:
        df.attrs["fatal_models"] = fatal_models
    if output_path:
        _save_checkpoint(output_path, all_rows, resume_metadata)
    return df


def _repeat_cache_namespace(base: str | None, run_id: str) -> str:
    """The disk-cache namespace of one repeat of a repeated run."""
    return f"{base}:repeat={run_id}" if base else f"repeat={run_id}"


# Held while a repeat runs. The cache's namespace is process-wide, so two
# repeats running at once in one process would share it.
_REPEAT_NAMESPACE_LOCK = threading.Lock()
# What a repeat finds when something removed the cache's namespace attribute.
_NO_NAMESPACE = object()


class _OwnCacheNamespace:
    """Give one repeat its own LiteLLM disk-cache namespace while it runs.

    Every repeat builds the same first-round requests from the same inputs,
    and LiteLLM keys its disk cache on the request, so without this the cache
    the CLI turns on can answer repeats 2..N with repeat 1's responses.
    LiteLLM prefixes each key it computes, for the lookup and for the store,
    with the cache's ``namespace`` attribute, read on each call
    (``Cache._add_namespace_to_cache_key`` in LiteLLM 1.95.0), unless the
    request names its own namespace (in ``cache`` or
    ``metadata["redis_namespace"]``) or brings its own ``cache_key``. The one
    namespace the harness puts on a request, for an effort override
    (``_effort_cache_namespace``), is built from the attribute while the
    repeat runs, so it keeps the repeat.

    So a repeat looks up and stores its answers under its own namespace,
    which no other repeat of its set uses, and a rerun of the same repeat on
    the same cache looks up under the namespace that repeat stored under. (A
    second set run on the same cache directory shares the first set's
    namespaces repeat by repeat; that is what lets a rerun replay.) The rerun
    replays an answer only if LiteLLM computes the same key for the rebuilt
    request's lookup as it did for the original's store: a freshly built
    request that LiteLLM rewrites between its lookup and its store (a
    ``gemini/`` tool request whose key the harness leaves to LiteLLM) does
    not find its answer, in a repeat or out of one. A household's
    first-round requests (its first request, or each explanation chunk) are
    rebuilt from the same inputs every time. A follow-up request is built
    from the answers before it (a repair round from the outputs they left
    out, an explanation-only request from their values), so a rerun rebuilds
    the same follow-up only where those answers lead to it again.

    The namespace is an attribute of the cache, which is process-wide, so a
    repeat must be the only evaluation in its process (the CLI runs one),
    and nothing may call ``enable_cache()`` or assign ``litellm.cache`` while
    it runs: any other request sent while a repeat runs uses the repeat's
    namespace, and a replaced cache gives the repeat's later requests
    another namespace. Entering a repeat while another runs raises
    RuntimeError, and a repeat that cannot set its namespace releases the
    lock before it raises. A repeat that ends to find ``litellm.cache``
    replaced, or its namespace changed or removed, puts the namespace back
    and raises RuntimeError naming ``output_name``, whose rows may hold
    answers looked up under another namespace and which a rerun into the
    same directory would keep, unless the repeat is already raising, when
    its own error goes on. The check runs only when the repeat ends. Without
    a cache the namespace is left alone.
    """

    def __init__(self, run_id: str, output_name: str | None = None) -> None:
        self._run_id = run_id
        self._output_name = output_name
        self._cache = None
        self._base: str | None = None
        self._namespace: str | None = None

    def __enter__(self) -> None:
        if not _REPEAT_NAMESPACE_LOCK.acquire(blocking=False):
            raise RuntimeError(
                f"Cannot start repeat {self._run_id}: another repeat is running "
                "in this process, and the two would share one cache namespace."
            )
        try:
            self._cache = litellm.cache
            if self._cache is not None:
                self._base = self._cache.namespace
                self._namespace = _repeat_cache_namespace(self._base, self._run_id)
                self._cache.namespace = self._namespace
        except BaseException:
            # Python calls no __exit__ after a failed __enter__.
            _REPEAT_NAMESPACE_LOCK.release()
            raise

    def __exit__(self, exc_type, *_exc) -> None:
        try:
            changed = litellm.cache is not self._cache
            if self._cache is not None:
                found = getattr(self._cache, "namespace", _NO_NAMESPACE)
                self._cache.namespace = self._base
                changed = changed or found != self._namespace
        finally:
            _REPEAT_NAMESPACE_LOCK.release()
        if changed and exc_type is None:
            output = (
                f" Use a new output directory: a rerun into this one would keep "
                f"{self._output_name}'s rows, which may hold answers looked up "
                "under another namespace."
                if self._output_name
                else ""
            )
            raise RuntimeError(
                "The disk cache was replaced, or its namespace changed, while "
                f"repeat {self._run_id} ran, so its requests may not have used "
                f"its own namespace.{output} Run nothing else in this process "
                "while a repeat runs, and do not call enable_cache() or assign "
                "litellm.cache."
            )


def _response_sources(
    frame: pd.DataFrame, single_output: bool = False
) -> tuple[int, int, int]:
    """Where the responses behind a run's rows came from.

    A request group is what one logical request answers: a model and a
    household in the batch runner, and also an output in the single-output
    runner. Every row of a group carries the group's counts. Returns the
    responses the provider answered and the responses the disk cache
    replayed, summed over the groups that record both counts, and the number
    of groups that lack either count.
    """
    if frame.empty:
        return 0, 0, 0
    unit = (
        ["model", "scenario_id", "variable"]
        if single_output
        else ["model", "scenario_id"]
    )
    groups = frame.drop_duplicates(unit)
    if not {"live_calls", "cache_hit_calls"} <= set(groups.columns):
        return 0, 0, len(groups)
    live = pd.to_numeric(groups["live_calls"], errors="coerce")
    replayed = pd.to_numeric(groups["cache_hit_calls"], errors="coerce")
    unrecorded = live.isna() | replayed.isna()
    return (
        int(live[~unrecorded].sum()),
        int(replayed[~unrecorded].sum()),
        int(unrecorded.sum()),
    )


# The files the check below reads: every CSV in the output directory, as
# ``load_repeated_predictions`` (``analyze --runs-dir``) does.
_RUNS_DIR_FILES = "*.csv"


def _ledger_responses(csv_path: Path) -> tuple[set[tuple[str, str]], dict[str, str]]:
    """The responses a CSV file's spend ledger records, and its model ids.

    Returns the (model id, response id) pairs of every request the ledger
    records a response for, replays included, and the model id it records
    for each model name the file's rows use. The ledger records the requests
    made for the file's path, including those of rows a resume replaced or a
    deleted file held. A ledger that is absent, cannot be read, or lost a
    record records less.
    """
    try:
        records = read_spend_ledger(spend_ledger_path(csv_path))
    except (OSError, UnicodeDecodeError, ValueError, RecursionError):
        # ValueError covers json's limits (an over-long integer) as well as
        # JSONDecodeError on a line read_spend_ledger does not skip.
        return set(), {}
    responses: set[tuple[str, str]] = set()
    model_ids: dict[str, str] = {}
    for record in records:
        name = record.get("model")
        model_id = record.get("model_id") or name
        if not isinstance(model_id, str) or not model_id:
            continue
        if isinstance(name, str) and name:
            model_ids.setdefault(name, model_id)
        response_id = record.get("provider_response_id")
        if isinstance(response_id, str) and response_id:
            responses.add((model_id, response_id))
    return responses, model_ids


def _refuse_shared_responses(output_path: Path) -> None:
    """Refuse a directory where two CSV files hold the same provider response.

    A response is a model and a response id (the provider's id, or one
    LiteLLM generated when the provider gave none), and a cache replay
    returns the stored response with its id. So two files whose requests got
    the same model and response id got one answer twice, whatever wrote
    them. The responses of each CSV file that holds rows are:

    - the ``provider_response_id`` of its rows: the first id among the
      responses a row's request group got (a household, or one of its
      outputs with ``single_output``);
    - every response its spend ledger (``<file>.spend.jsonl``) records for
      the requests made for that path, replays included, written by this
      code and by the code since ea67093d. That includes requests of rows a
      resume replaced or a deleted file held.

    A row's response counts under its model name and under its model id:
    the one the ledger records for the name, else the one ``MODELS`` gives
    it, else the name. A ledger's response counts under the model id it
    records. So the check finds every pair the CSV rows alone would show,
    and more. Without a readable ledger it sees only each request group's
    first id, so a replayed later response (a later explanation chunk, or a
    follow-up), or one model under two names ``MODELS`` does not know, goes
    unseen.

    A row that holds an answer (or may: the file has no prediction column)
    but no id cannot be checked, so a file holding one is refused; code from
    before the column was added (c7bf2db0), or a write cut short, leaves such
    rows. So is a CSV file that cannot be read. The check reads the
    directory as it is when it runs.
    """
    columns = {"model", "prediction", "provider_response_id"}
    holders: dict[tuple[str, str], str] = {}
    shared: dict[tuple[str, str], set[str]] = {}
    for path in sorted(output_path.glob(_RUNS_DIR_FILES)):
        try:
            frame = pd.read_csv(
                path,
                dtype={"model": str, "prediction": str},
                usecols=lambda name: name in columns,
                converters=_RESPONSE_ID_CONVERTERS,
            )
        except pd.errors.EmptyDataError:
            continue
        except (OSError, UnicodeDecodeError, pd.errors.ParserError) as error:
            raise ValueError(
                f"{path} cannot be read ({error}), so this command cannot check "
                "that its rows are not another repeat's answers. Use a new "
                "output directory."
            ) from error
        if frame.empty:
            continue
        ids = frame.get("provider_response_id", pd.Series(pd.NA, index=frame.index))
        answered = (
            frame["prediction"].notna()
            if "prediction" in frame.columns
            else pd.Series(True, index=frame.index)
        )
        unchecked = int((answered & ids.isna()).sum())
        if unchecked:
            hold = (
                "hold an answer"
                if "prediction" in frame.columns
                else "may hold an answer (the file has no prediction column)"
            )
            raise ValueError(
                f"{path} has {unchecked} rows that {hold} but no provider "
                "response id, so this command cannot check that they are not "
                "another repeat's answers. Use a new output directory."
            )
        responses, model_ids = _ledger_responses(path)
        names = frame.get("model", pd.Series("", index=frame.index)).fillna("")
        for name, response_id in zip(names[ids.notna()], ids[ids.notna()]):
            # Under the name too, so files that agree on a name match whatever
            # their ledgers record.
            responses.add((name, response_id))
            model = model_ids.get(name) or MODELS.get(name) or name
            responses.add((model, response_id))
        for key in responses:
            holder = holders.setdefault(key, path.name)
            if holder != path.name:
                shared.setdefault((holder, path.name), set()).add(key[1])
    if shared:
        pairs = "; ".join(
            f"{first} and {second}: {len(response_ids)}"
            for (first, second), response_ids in sorted(shared.items())
        )
        raise ValueError(
            f"CSV files in {output_path} hold the same provider responses, in "
            f"their rows or their spend ledgers (same model and response id; "
            f"{pairs}), so each pair got one answer twice and cannot be two "
            "independent repeats. Use a new output directory."
        )


def _rows_kept_on_resume(
    run_output_path: Path,
    scenarios: list[Scenario],
    programs: list[str] | None,
    include_explanations: bool,
    single_output: bool,
) -> pd.DataFrame:
    """The rows of an existing repeat file that its runner keeps, asking
    nothing for them: the runner's own loader, given what the runner gives it."""
    if single_output:
        rows, _ = _load_existing_single_output_rows(
            str(run_output_path), include_explanations=include_explanations
        )
    else:
        rows, _ = _load_existing_rows(
            str(run_output_path),
            scenarios,
            PROGRAMS if programs is None else programs,
            include_explanations=include_explanations,
        )
    return pd.DataFrame(rows)


def run_repeated_no_tools_eval(
    scenarios: list[Scenario],
    repeats: int,
    output_dir: str,
    models: dict[str, str] | None = None,
    programs: list[str] | None = None,
    include_explanations: bool = True,
    single_output: bool = False,
) -> pd.DataFrame:
    """Run repeated AI-alone evaluations, saving one artifact per run.

    Each repeat runs under its own disk-cache namespace
    (``_OwnCacheNamespace``), so, with nothing else running in the process
    and nothing replacing the cache, it never looks up another repeat's
    answers, and a rerun on the same cache looks up only under its own
    namespace. Before the first request and after each repeat, it checks the
    CSV files then in the directory and raises ValueError where two hold the
    same provider response, or a file holds an answer without an id or cannot
    be read (``_refuse_shared_responses``). A file written while a check
    reads the directory, or after the last one, is not checked.
    After each repeat, one line says where its rows' responses came from, and
    how many of them it kept from an existing file.
    """
    output_path = Path(output_dir)
    output_path.mkdir(parents=True, exist_ok=True)
    _refuse_shared_responses(output_path)

    frames = []
    for run_index in range(repeats):
        run_id = f"run_{run_index:03d}"
        run_output_path = output_path / f"{run_id}.csv"
        print(f"=== Starting {run_id} ===")
        kept = _rows_kept_on_resume(
            run_output_path, scenarios, programs, include_explanations, single_output
        )
        runner = run_no_tools_single_output_eval if single_output else run_no_tools_eval
        with _OwnCacheNamespace(run_id, run_output_path.name):
            frame = runner(
                scenarios,
                models=models,
                programs=programs,
                output_path=str(run_output_path),
                run_id=run_id,
                include_explanations=include_explanations,
            )
        if "run_id" not in frame.columns:
            frame = frame.copy()
            frame["run_id"] = run_id
            frame.to_csv(run_output_path, index=False)
        live, replayed, unrecorded = _response_sources(frame, single_output)
        sources = f"{run_id}: provider responses {live}, cache replays {replayed}"
        if unrecorded:
            sources += f", request groups with no record {unrecorded}"
        if not kept.empty:
            # The runner sent nothing for these rows; their counts are what
            # they recorded when the file was written.
            kept_live, kept_replayed, _ = _response_sources(kept, single_output)
            sources += (
                f"; of these, kept from {run_output_path.name}: provider "
                f"responses {kept_live}, cache replays {kept_replayed}"
            )
        print(sources)
        # Another writer may have changed the directory while this repeat ran.
        _refuse_shared_responses(output_path)
        frames.append(frame)

    if not frames:
        return pd.DataFrame()
    return pd.concat(frames, ignore_index=True)


def load_repeated_predictions(runs_dir: str) -> pd.DataFrame:
    """Load per-run prediction CSVs from a directory into one DataFrame."""
    from policybench.full_run_export import PREDICTION_KEY_DTYPES

    runs_path = Path(runs_dir)
    files = sorted(runs_path.glob("*.csv"))
    if not files:
        raise FileNotFoundError(f"No run CSVs found in {runs_path}")

    frames = []
    for path in files:
        # A label such as "NA" must match NA.csv. Only run_id bypasses
        # pandas' usual missing-value parsing.
        frame = pd.read_csv(
            path, dtype=PREDICTION_KEY_DTYPES, converters={"run_id": str}
        )
        if "run_id" not in frame.columns:
            frame["run_id"] = path.stem
        frame["run_id"] = frame["run_id"].astype("string")
        if frame["run_id"].fillna("").str.strip().eq("").any():
            raise ValueError(f"{path}: blank or missing run_id")
        frames.append(frame)

    return pd.concat(frames, ignore_index=True)
