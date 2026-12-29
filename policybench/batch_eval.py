"""Batch-API evaluation: identical requests to the sync path at ~50% cost.

Anthropic, OpenAI, and Gemini expose async batch endpoints at half their
synchronous prices. This module submits the same request bodies the sync
harness builds (``eval_no_tools``), polls until the provider finishes, and
writes the same chunk CSVs the chunked runner produces — so resume, retries,
merging, scoring, the runstore, and the dashboard export all work unchanged.

Semantics that differ from sync mode, by design:

- ``elapsed_seconds`` / ``request_started_at`` / ``request_completed_at`` are
  empty on batch rows: a batch round-trip includes provider queue time, which
  is not model latency. Models evaluated in batch mode show no latency on the
  leaderboard rather than a misleading one. Batch turnaround is recorded in
  the run's ``batches/`` state files.
- ``live_calls`` counts the batch entries that came back without an error for
  the requests covering a row's cell, summed over repair rounds, whether or not
  an entry held that cell's value. It stays 0 when every entry errored or went
  missing. ``cache_hit_calls`` is always 0: batch requests bypass the LiteLLM
  disk cache. ``live_elapsed_seconds`` is empty, like ``elapsed_seconds``.
- Cost columns are reconstructed from token usage at standard synchronous
  rates (litellm's price map plus ``PRICE_OVERRIDES_PER_1M``), matching the
  leaderboard's comparison basis. Actual spend is ~half of the reported
  figure; the state file records that the run used the batch endpoint.
- Repair rounds merge cells through the same helper as sync's value and
  explanation repair rounds, so the same responses yield the same values and
  explanations. Round control differs:
  - a batch runs its remaining repair rounds after a failed request, where
    sync stops repairing a request group (the scenario, or one chunk of a
    chunked model) once a request still fails after its in-place retries;
  - a batch does not re-request a length-truncated response at a larger
    completion budget within the round, as sync does (sync then stops
    repairing cells exhausted at the budget ceiling); it repairs them in the
    next round instead;
  - a batch has no counterpart to the explanation-only request sync makes
    when every value is present but some explanations are still missing.

A batch row's ``error`` holds only a provider error or a missing batch entry.
Sync also writes a note into the ``error`` of every row of a scenario whose
repairs left a cell without a value or an explanation (for example
``Missing explanations after repair: eitc``, or
``budget_exhausted_at_ceiling: eitc`` for a cell left without a value at the
budget ceiling); batch writes no such note.

xAI and DeepSeek have no batch APIs; use the sync chunked runner for them.
"""

from __future__ import annotations

import errno
import hashlib
import json
import os
import sys
import tempfile
import time
from contextlib import ExitStack, contextmanager, nullcontext

try:
    import fcntl
except ImportError:  # pragma: no cover - Windows
    fcntl = None

try:
    import msvcrt
except ImportError:
    msvcrt = None
from dataclasses import asdict, dataclass, field
from pathlib import Path
from types import SimpleNamespace
from typing import Iterable, Iterator, Protocol

import pandas as pd

from policybench.eval_no_tools import (
    MAX_REPAIR_ROUNDS,
    _aggregate_request_results,
    _answer_contract_for_model,
    _anthropic_thinking_tokens,
    _bounded_thinking_tokens,
    _chat_completion_request_kwargs,
    _chunk_variables,
    _enforce_explanation_value_contract,
    _initial_completion_budget_tokens,
    _merge_repair_response,
    _reconstruct_token_cost,
    _required_explanation_chunk_size,
    _responses_request_kwargs,
    _scenario_hash,
    _serialize_response_payload,
    _thinking_configuration,
    _uses_responses_api,
    extract_explanations,
    extract_predictions,
)
from policybench.model_cards import PROMPT_CONTRACT_VERSION
from policybench.redaction import redact
from policybench.saved_csv import read_csv
from policybench.scenarios import Scenario
from policybench.spec import expand_programs_for_scenario
from policybench.spend_ledger import (
    read_spend_ledger,
    replace_spend_ledger,
    upsert_spend_ledger,
)
from policybench.spend_ledger import (
    spend_ledger_path as ledger_path_for,
)

BATCH_STATE_DIRNAME = "batches"
DEFAULT_POLL_SECONDS = 30
DEFAULT_MAX_WAIT_SECONDS = 4 * 60 * 60


@dataclass
class BatchUnit:
    """One provider request: a scenario and the variable chunk it asks for."""

    scenario_id: str
    variables: list[str]
    chunk_index: int
    repair: bool = False

    @property
    def custom_id(self) -> str:
        # Anthropic custom_ids allow [a-zA-Z0-9_-], max 64 chars. Variable
        # names are too long to embed, so the state manifest carries the
        # decode table and the id stays structural.
        prefix = "r" if self.repair else "u"
        return f"{self.scenario_id}__{prefix}{self.chunk_index:03d}"


@dataclass
class NormalizedResult:
    """Provider-agnostic view of one batch result entry."""

    custom_id: str
    content: str | None = None
    tool_calls: list | None = None
    prompt_tokens: int | None = None
    completion_tokens: int | None = None
    reasoning_tokens: int | None = None
    cached_prompt_tokens: int | None = None
    cache_write_prompt_tokens: int | None = None
    provider_response_id: str | None = None
    provider_resolved_model: str | None = None
    error: str | None = None


def _tool_call_shim(name: str, arguments: str):
    """Minimal object with the attributes the sync extractors read."""
    return SimpleNamespace(
        function=SimpleNamespace(name=name, arguments=arguments),
        id=None,
        type="function",
    )


class BatchProviderAdapter(Protocol):
    """One provider's batch endpoint behind a uniform surface."""

    provider: str

    def supports(self, model_id: str) -> bool: ...

    def build_request_body(
        self, scenario: Scenario, unit: BatchUnit, model_id: str
    ) -> dict: ...

    def submit(self, requests: list[tuple[str, dict]], model_id: str) -> str: ...

    def status(self, batch_id: str) -> str:
        """Return "in_progress", "ended", or "failed"."""
        ...

    def results(self, batch_id: str) -> Iterator[NormalizedResult]: ...


class AnthropicBatchAdapter:
    """Anthropic Message Batches (JSON request array, results as JSONL).

    Request bodies are built from the sync path's OpenAI-format kwargs and
    translated to Messages-API params, so a batch-run model sees the same
    prompt, the same forced tool call, and the same token ceiling as a
    sync-run one.
    """

    provider = "anthropic"

    def __init__(self, client=None):
        self._client = client

    @property
    def client(self):
        if self._client is None:
            import anthropic

            self._client = anthropic.Anthropic()
        return self._client

    def supports(self, model_id: str) -> bool:
        if not model_id.startswith("claude-"):
            return False
        if (
            _answer_contract_for_model(model_id) != "tool"
            or os.environ.get("POLICYBENCH_TOOL_CHOICE") == "auto"
        ):
            raise ValueError(
                "Anthropic batch adapter supports the forced tool contract only; "
                f"run {model_id} through the supervisor"
            )
        return True

    def build_request_body(
        self, scenario: Scenario, unit: BatchUnit, model_id: str
    ) -> dict:
        if not self.supports(model_id):
            raise ValueError(f"Anthropic batch adapter does not support {model_id}")
        _, kwargs = _chat_completion_request_kwargs(
            scenario=scenario,
            variables=unit.variables,
            model_id=model_id,
            repair=unit.repair,
            include_explanations=True,
        )
        return _openai_kwargs_to_anthropic_params(kwargs)

    def submit(self, requests: list[tuple[str, dict]], model_id: str) -> str:
        batch = self.client.messages.batches.create(
            requests=[
                {"custom_id": custom_id, "params": params}
                for custom_id, params in requests
            ]
        )
        return batch.id

    def status(self, batch_id: str) -> str:
        batch = self.client.messages.batches.retrieve(batch_id)
        if batch.processing_status == "ended":
            return "ended"
        if batch.processing_status in ("canceling", "canceled"):
            return "failed"
        return "in_progress"

    def results(self, batch_id: str) -> Iterator[NormalizedResult]:
        for entry in self.client.messages.batches.results(batch_id):
            yield _normalize_anthropic_entry(entry)


def _openai_kwargs_to_anthropic_params(kwargs: dict) -> dict:
    """Translate the sync path's litellm kwargs into Messages-API params.

    Only the shapes the no-tools harness produces are handled: a single user
    message, one forced function tool, and a completion-token ceiling. A new
    request feature must be added here and covered by the parity test before
    batch runs may use it.
    """
    params: dict = {
        "model": kwargs["model"],
        "max_tokens": kwargs["max_completion_tokens"],
        "messages": [
            {"role": message["role"], "content": message["content"]}
            for message in kwargs["messages"]
        ],
    }
    tools = kwargs.get("tools") or []
    if tools:
        params["tools"] = [
            {
                "name": tool["function"]["name"],
                "description": tool["function"].get("description", ""),
                "input_schema": tool["function"]["parameters"],
            }
            for tool in tools
        ]
    tool_choice = kwargs.get("tool_choice")
    if isinstance(tool_choice, dict) and tool_choice.get("type") == "function":
        params["tool_choice"] = {
            "type": "tool",
            "name": tool_choice["function"]["name"],
        }
    unsupported = set(kwargs) - {
        "model",
        "messages",
        "max_completion_tokens",
        "tools",
        "tool_choice",
        "caching",
        "timeout",
    }
    if unsupported:
        raise ValueError(
            "Sync request uses parameters the batch translation does not "
            f"cover yet: {sorted(unsupported)}. Extend "
            "_openai_kwargs_to_anthropic_params and its parity test."
        )
    return params


def _normalize_anthropic_entry(entry) -> NormalizedResult:
    result = entry.result
    if result.type != "succeeded":
        error = getattr(result, "error", None)
        detail = getattr(error, "message", None) or getattr(error, "type", None)
        return NormalizedResult(
            custom_id=entry.custom_id,
            error=f"batch_{result.type}: {redact(detail) or 'no detail'}",
        )
    message = result.message
    text_parts: list[str] = []
    tool_calls: list = []
    for block in message.content:
        block_type = getattr(block, "type", None)
        if block_type == "text":
            text_parts.append(block.text)
        elif block_type == "tool_use":
            tool_calls.append(_tool_call_shim(block.name, json.dumps(block.input)))
    usage = message.usage
    uncached_input_tokens = getattr(usage, "input_tokens", None)
    cached_input_tokens = getattr(usage, "cache_read_input_tokens", None)
    cache_write_tokens = getattr(usage, "cache_creation_input_tokens", None)
    prompt_tokens = None
    if uncached_input_tokens is not None:
        # Anthropic reports uncached input separately from cache reads/writes;
        # normalize to the inclusive prompt-token convention used elsewhere.
        prompt_tokens = (
            uncached_input_tokens
            + (cached_input_tokens or 0)
            + (cache_write_tokens or 0)
        )
    completion_tokens = getattr(usage, "output_tokens", None)
    return NormalizedResult(
        custom_id=entry.custom_id,
        content="\n".join(text_parts) or None,
        tool_calls=tool_calls or None,
        prompt_tokens=prompt_tokens,
        completion_tokens=completion_tokens,
        # Anthropic's own count of the output tokens the response spent on
        # thinking (``usage.output_tokens_details.thinking_tokens``), as the
        # SDK's types hold it. ``output_tokens`` already includes them, so
        # the count moves no cost column. Empty when the entry carries no
        # count, or one that is no whole number in ``[0, output_tokens]``.
        reasoning_tokens=_bounded_thinking_tokens(
            _anthropic_thinking_tokens(usage), completion_tokens
        ),
        cached_prompt_tokens=cached_input_tokens,
        cache_write_prompt_tokens=cache_write_tokens,
        provider_response_id=getattr(message, "id", None),
        provider_resolved_model=getattr(message, "model", None),
    )


class OpenAIBatchAdapter:
    """OpenAI Batch API over the responses endpoint the gpt-5.x path uses.

    OpenAI batches take a JSONL file where each line carries a custom_id and
    a raw request body for the target endpoint. The harness's gpt-5.x models
    go through ``litellm.responses``, so bodies are built by the same
    ``_responses_request_kwargs`` used sync.
    """

    provider = "openai"
    endpoint = "/v1/responses"

    def __init__(self, client=None):
        self._client = client

    @property
    def client(self):
        if self._client is None:
            import openai

            self._client = openai.OpenAI()
        return self._client

    def supports(self, model_id: str) -> bool:
        return _uses_responses_api(model_id)

    def build_request_body(
        self, scenario: Scenario, unit: BatchUnit, model_id: str
    ) -> dict:
        _, kwargs = _responses_request_kwargs(
            scenario=scenario,
            variables=unit.variables,
            model_id=model_id,
            repair=unit.repair,
            include_explanations=True,
        )
        kwargs.pop("timeout", None)
        connection_keys = {
            "api_base",
            "api_key",
            "base_url",
            "custom_llm_provider",
        }
        leaked = connection_keys & kwargs.keys()
        if leaked:
            raise ValueError(
                "Provider connection settings must never enter a batch body: "
                f"{', '.join(sorted(leaked))}"
            )
        return kwargs

    def submit(self, requests: list[tuple[str, dict]], model_id: str) -> str:
        lines = "\n".join(
            json.dumps(
                {
                    "custom_id": custom_id,
                    "method": "POST",
                    "url": self.endpoint,
                    "body": body,
                }
            )
            for custom_id, body in requests
        )
        batch_file = self.client.files.create(
            file=("policybench_batch.jsonl", lines.encode("utf-8")),
            purpose="batch",
        )
        batch = self.client.batches.create(
            input_file_id=batch_file.id,
            endpoint=self.endpoint,
            completion_window="24h",
        )
        return batch.id

    def status(self, batch_id: str) -> str:
        batch = self.client.batches.retrieve(batch_id)
        if batch.status == "completed":
            return "ended"
        if batch.status in ("failed", "expired", "cancelled", "cancelling"):
            return "failed"
        return "in_progress"

    def results(self, batch_id: str) -> Iterator[NormalizedResult]:
        batch = self.client.batches.retrieve(batch_id)
        raw = self.client.files.content(batch.output_file_id).text
        for line in raw.splitlines():
            if line.strip():
                yield _normalize_openai_entry(json.loads(line))


def _normalize_openai_entry(entry: dict) -> NormalizedResult:
    custom_id = entry.get("custom_id", "")
    response = entry.get("response") or {}
    if entry.get("error") or response.get("status_code", 200) >= 400:
        detail = entry.get("error") or response.get("body")
        return NormalizedResult(
            custom_id=custom_id,
            error=f"batch_errored: {json.dumps(redact(detail))[:200]}",
        )
    body = response.get("body") or {}
    text_parts: list[str] = []
    tool_calls: list = []
    for item in body.get("output", []):
        item_type = item.get("type")
        if item_type == "message":
            for part in item.get("content", []):
                if part.get("type") == "output_text":
                    text_parts.append(part.get("text", ""))
        elif item_type == "function_call":
            tool_calls.append(
                _tool_call_shim(item.get("name", ""), item.get("arguments", "{}"))
            )
    usage = body.get("usage") or {}
    output_details = usage.get("output_tokens_details") or {}
    input_details = usage.get("input_tokens_details") or {}
    return NormalizedResult(
        custom_id=custom_id,
        content="\n".join(text_parts) or None,
        tool_calls=tool_calls or None,
        prompt_tokens=usage.get("input_tokens"),
        completion_tokens=usage.get("output_tokens"),
        reasoning_tokens=output_details.get("reasoning_tokens"),
        cached_prompt_tokens=input_details.get("cached_tokens"),
        cache_write_prompt_tokens=input_details.get("cache_write_tokens")
        or input_details.get("cache_creation_tokens"),
        provider_response_id=body.get("id"),
        provider_resolved_model=body.get("model"),
    )


class GeminiBatchAdapter:
    """Gemini developer-API inline batches via google-genai.

    The harness's ``gemini/`` models use the developer API, whose batch mode
    accepts inline requests (no GCS staging). Marked experimental until the
    first paid gemini batch run validates it end to end (#85).
    """

    provider = "gemini"

    def __init__(self, client=None):
        self._client = client

    @property
    def client(self):
        if self._client is None:
            from google import genai

            self._client = genai.Client()
        return self._client

    def supports(self, model_id: str) -> bool:
        return model_id.startswith("gemini/")

    def build_request_body(
        self, scenario: Scenario, unit: BatchUnit, model_id: str
    ) -> dict:
        _, kwargs = _chat_completion_request_kwargs(
            scenario=scenario,
            variables=unit.variables,
            model_id=model_id,
            repair=unit.repair,
            include_explanations=True,
        )
        prompt = kwargs["messages"][0]["content"]
        return {
            "contents": [{"role": "user", "parts": [{"text": prompt}]}],
            "config": {
                "max_output_tokens": kwargs["max_completion_tokens"],
                "response_mime_type": "application/json",
            },
        }

    def submit(self, requests: list[tuple[str, dict]], model_id: str) -> str:
        model = model_id.split("/", 1)[1]
        job = self.client.batches.create(
            model=model,
            src=[
                {**body, "metadata": {"custom_id": custom_id}}
                for custom_id, body in requests
            ],
        )
        return job.name

    def status(self, batch_id: str) -> str:
        job = self.client.batches.get(name=batch_id)
        state = str(getattr(job, "state", ""))
        if "SUCCEEDED" in state:
            return "ended"
        if any(word in state for word in ("FAILED", "CANCELLED", "EXPIRED")):
            return "failed"
        return "in_progress"

    def results(self, batch_id: str) -> Iterator[NormalizedResult]:
        job = self.client.batches.get(name=batch_id)
        for inline in job.dest.inlined_responses:
            metadata = getattr(inline, "metadata", None) or {}
            custom_id = metadata.get("custom_id", "")
            if getattr(inline, "error", None):
                yield NormalizedResult(
                    custom_id=custom_id,
                    error=f"batch_errored: {redact(str(inline.error))}",
                )
                continue
            response = inline.response
            text = getattr(response, "text", None)
            usage = getattr(response, "usage_metadata", None)
            yield NormalizedResult(
                custom_id=custom_id,
                content=text,
                prompt_tokens=getattr(usage, "prompt_token_count", None),
                completion_tokens=getattr(usage, "candidates_token_count", None),
                reasoning_tokens=getattr(usage, "thoughts_token_count", None),
                provider_resolved_model=getattr(response, "model_version", None),
            )


ADAPTERS: tuple[type, ...] = (
    AnthropicBatchAdapter,
    OpenAIBatchAdapter,
    GeminiBatchAdapter,
)


def adapter_for_model(model_id: str, adapters: Iterable | None = None):
    """Return the adapter that owns ``model_id``, or None (sync-only model)."""
    candidates = list(adapters) if adapters is not None else [a() for a in ADAPTERS]
    for adapter in candidates:
        if adapter.supports(model_id):
            return adapter
    return None


@dataclass
class BatchRunState:
    """Persisted per-round record so interrupted runs re-poll, not resubmit."""

    model: str
    round_index: int
    batch_id: str
    provider: str
    submitted_at: float
    units: dict[str, dict] = field(default_factory=dict)
    completed_at: float | None = None
    model_id: str | None = None
    provenance: dict | None = None

    def path(self, run_dir: Path) -> Path:
        return (
            run_dir / BATCH_STATE_DIRNAME / f"{self.model}.round{self.round_index}.json"
        )

    def save(self, run_dir: Path) -> None:
        path = self.path(run_dir)
        path.parent.mkdir(parents=True, exist_ok=True)
        with _staged_batch_file(path) as staged:
            staged.write_text(json.dumps(self.__dict__, indent=2), encoding="utf-8")
            os.replace(staged, path)

    @classmethod
    def load(cls, run_dir: Path, model: str, round_index: int):
        path = run_dir / BATCH_STATE_DIRNAME / f"{model}.round{round_index}.json"
        if not path.exists():
            return None
        return cls(**json.loads(path.read_text(encoding="utf-8")))

    def validate_resume(
        self,
        model_id: str,
        provider: str,
        provenance: dict | None = None,
    ) -> None:
        if self.model_id != model_id:
            raise ValueError(
                "Cannot resume batch: state field 'model_id' differs "
                f"(stored={self.model_id!r}, requested={model_id!r})."
            )
        if self.provider != provider:
            raise ValueError(
                "Cannot resume batch: state field 'provider' differs "
                f"(stored={self.provider!r}, requested={provider!r})."
            )
        if provenance is not None:
            if not isinstance(self.provenance, dict):
                raise ValueError(
                    "Cannot resume batch: saved round state is missing evaluation "
                    "identity. Use a new --output-dir."
                )
            changed = [
                key
                for key, value in provenance.items()
                if self.provenance.get(key) != value
            ]
            if changed:
                raise ValueError(
                    "Cannot resume batch: evaluation identity differs for "
                    f"{', '.join(changed)}. Use a new --output-dir."
                )


def build_units(
    scenarios: list[Scenario],
    programs: list[str],
    model_id: str,
    completed_keys: set[tuple[str, str]] | None = None,
) -> list[BatchUnit]:
    """Expand scenarios into per-request units, mirroring sync chunking."""
    completed = completed_keys or set()
    chunk_size = _required_explanation_chunk_size(model_id, True)
    units: list[BatchUnit] = []
    for scenario in scenarios:
        expanded = expand_programs_for_scenario(programs, scenario)
        chunks = _chunk_variables(expanded, chunk_size) if chunk_size else [expanded]
        for index, chunk in enumerate(chunks):
            if all((scenario.id, variable) in completed for variable in chunk):
                continue
            units.append(
                BatchUnit(scenario_id=scenario.id, variables=chunk, chunk_index=index)
            )
    return units


def parse_unit_result(
    unit: BatchUnit, result: NormalizedResult
) -> tuple[dict, dict, str | None, str | None]:
    """Run the sync extractors over a normalized result.

    Returns (predictions, explanations, raw_response, error).
    """
    if result.error:
        empty = {variable: None for variable in unit.variables}
        return empty, dict(empty), None, result.error
    raw_response = _serialize_response_payload(
        content=result.content,
        tool_calls=result.tool_calls,
        function_call=None,
    )
    predictions = extract_predictions(
        content=result.content,
        variables=unit.variables,
        tool_calls=result.tool_calls,
        function_call=None,
    )
    explanations = extract_explanations(
        content=result.content,
        variables=unit.variables,
        tool_calls=result.tool_calls,
        function_call=None,
    )
    predictions, explanations = _enforce_explanation_value_contract(
        predictions, explanations, unit.variables
    )
    return predictions, explanations, raw_response, None


def rows_from_unit(
    *,
    model_name: str,
    model_id: str,
    unit: BatchUnit,
    predictions: dict,
    explanations: dict,
    raw_response: str | None,
    error: str | None,
    result: NormalizedResult | None,
    run_id: str | None = None,
) -> list[dict]:
    """Emit CSV rows in the sync schema, usage apportioned across the chunk."""
    size = len(unit.variables)
    prompt_tokens = result.prompt_tokens if result else None
    completion_tokens = result.completion_tokens if result else None
    reconstructed = _reconstruct_token_cost(
        model_name=model_name,
        model_id=model_id,
        prompt_tokens=prompt_tokens,
        completion_tokens=completion_tokens,
        cached_prompt_tokens=(result.cached_prompt_tokens if result else None),
        cache_write_prompt_tokens=(
            result.cache_write_prompt_tokens if result else None
        ),
    )
    total_tokens = (
        prompt_tokens + completion_tokens
        if prompt_tokens is not None and completion_tokens is not None
        else None
    )

    def split(value):
        return value / size if value is not None else None

    call_id = ":".join(
        part for part in [run_id, model_name, unit.scenario_id] if part is not None
    )
    rows = []
    for variable in unit.variables:
        rows.append(
            {
                **({"run_id": run_id} if run_id is not None else {}),
                "call_id": call_id,
                "model": model_name,
                "scenario_id": unit.scenario_id,
                "variable": variable,
                "prediction": predictions.get(variable),
                "explanation": explanations.get(variable),
                "raw_response": raw_response,
                "error": error,
                # Batch round-trips include provider queue time, which is not
                # model latency; leave the latency fields empty rather than
                # publish a misleading number.
                "elapsed_seconds": None,
                "request_started_at": None,
                "request_completed_at": None,
                "prompt_tokens": split(prompt_tokens),
                "completion_tokens": split(completion_tokens),
                "total_tokens": split(total_tokens),
                "reasoning_tokens": split(result.reasoning_tokens if result else None),
                "cached_prompt_tokens": split(
                    result.cached_prompt_tokens if result else None
                ),
                "cache_write_prompt_tokens": split(
                    result.cache_write_prompt_tokens if result else None
                ),
                "provider_reported_cost_usd": None,
                "reconstructed_cost_usd": split(reconstructed.usd),
                "total_cost_usd": split(reconstructed.usd),
                "cost_is_estimated": reconstructed.is_estimated,
                "estimated_cost_usd": split(reconstructed.usd),
                "provider_response_id": result.provider_response_id if result else None,
                "provider_system_fingerprint": None,
                "provider_resolved_model": (
                    result.provider_resolved_model if result else None
                ),
                # A batch request goes to the provider's batch endpoint, never
                # through the LiteLLM disk cache, so its one response is live.
                # It is untimed, like elapsed_seconds.
                "live_calls": 1 if result is not None else 0,
                "cache_hit_calls": 0,
                "live_elapsed_seconds": None,
            }
        )
    return rows


def merge_attempt_rows(
    rows_by_key: dict[tuple[str, str], dict],
    attempts_by_key: dict[tuple[str, str], list[dict]],
    rows: list[dict],
    disagreements: list[dict],
    *,
    result_missing: bool = False,
) -> None:
    """Fold one round's rows into the rows earlier rounds built, cell by cell.

    ``prediction`` and ``explanation`` merge through the sync repair merge
    (``_merge_repair_response``): a present value is never replaced, a missing
    one is filled from the later round, and an errored, missing or empty
    result changes nothing. Usage and provenance sum over every attempt at the
    cell with the sync aggregator, so ``raw_response`` keeps the response each
    stored value came from.

    ``error`` keeps the rule of the old row-level merge: it comes from the
    latest attempt that returned a result entry while the cell was still
    broken, and a missing entry (``result_missing``) records its error only on
    a cell no earlier attempt reached. A complete cell keeps the error of the
    attempt that completed it (none).
    """
    for row in rows:
        key = (row["scenario_id"], row["variable"])
        attempts = attempts_by_key.setdefault(key, [])
        attempts.append(row)
        existing = rows_by_key.get(key)
        variable = row["variable"]
        predictions, explanations = _merge_repair_response(
            {variable: existing["prediction"] if existing else None},
            {variable: existing["explanation"] if existing else None},
            {variable: row["prediction"]},
            {variable: row["explanation"]},
            disagreements=disagreements,
        )
        if existing is None:
            merged = dict(row)
        else:
            existing_complete = existing["prediction"] is not None and bool(
                str(existing["explanation"] or "").strip()
            )
            merged = {
                **existing,
                **_aggregate_request_results(attempts),
                "error": (
                    existing["error"]
                    if result_missing or existing_complete
                    else row["error"]
                ),
            }
        merged["prediction"] = predictions[variable]
        merged["explanation"] = explanations[variable]
        rows_by_key[key] = merged


def _batch_spend_record(
    *,
    state: BatchRunState,
    unit: BatchUnit,
    model_name: str,
    model_id: str,
    result: NormalizedResult | None,
    predictions: dict,
    explanations: dict,
    error: str | None,
    status_override: str | None = None,
) -> dict:
    """Return one accounting record for one physical batch request."""
    prompt_tokens = result.prompt_tokens if result else None
    completion_tokens = result.completion_tokens if result else None
    reconstructed = _reconstruct_token_cost(
        model_name=model_name,
        model_id=model_id,
        prompt_tokens=prompt_tokens,
        completion_tokens=completion_tokens,
        cached_prompt_tokens=(result.cached_prompt_tokens if result else None),
        cache_write_prompt_tokens=(
            result.cache_write_prompt_tokens if result else None
        ),
    )
    total_tokens = (
        prompt_tokens + completion_tokens
        if prompt_tokens is not None and completion_tokens is not None
        else None
    )
    if status_override is not None:
        status = status_override
    elif result is None:
        status = "missing"
    elif result.error:
        status = "provider_error"
    elif any(predictions.get(variable) is None for variable in unit.variables) or any(
        not str(explanations.get(variable) or "").strip() for variable in unit.variables
    ):
        status = "parse_error"
    else:
        status = "ok"

    return {
        "call_key": f"batch:{state.batch_id}:{unit.custom_id}",
        "mode": "batch",
        "phase": "repair" if unit.repair else "initial",
        "status": status,
        "provider": state.provider,
        "batch_id": state.batch_id,
        "custom_id": unit.custom_id,
        "round_index": state.round_index,
        "model": model_name,
        "model_id": model_id,
        "scenario_id": unit.scenario_id,
        "variables": list(unit.variables),
        "error": error,
        # Batch queue time is not model latency, so these remain explicitly null.
        "elapsed_seconds": None,
        "request_started_at": None,
        "request_completed_at": None,
        "prompt_tokens": prompt_tokens,
        "completion_tokens": completion_tokens,
        "total_tokens": total_tokens,
        "reasoning_tokens": result.reasoning_tokens if result else None,
        "cached_prompt_tokens": result.cached_prompt_tokens if result else None,
        "cache_write_prompt_tokens": (
            result.cache_write_prompt_tokens if result else None
        ),
        "provider_reported_cost_usd": None,
        "reconstructed_cost_usd": reconstructed.usd,
        "total_cost_usd": reconstructed.usd,
        "cost_is_estimated": reconstructed.is_estimated,
        "estimated_cost_usd": reconstructed.usd,
        "provider_response_id": result.provider_response_id if result else None,
        "provider_system_fingerprint": None,
        "provider_resolved_model": result.provider_resolved_model if result else None,
    }


def _apply_spend_ledger_costs(frame: pd.DataFrame, records: list[dict]) -> None:
    """Apportion every paid batch attempt across its requested output cells."""
    costs: dict[tuple[str, str], float] = {}
    flags: dict[tuple[str, str], list[bool | None]] = {}
    for record in records:
        raw_cost = record.get("total_cost_usd")
        variables = record.get("variables")
        scenario_id = record.get("scenario_id")
        if raw_cost is None or not variables or scenario_id is None:
            continue
        try:
            cost = float(raw_cost)
        except (TypeError, ValueError):
            continue
        if pd.isna(cost):
            continue
        share = cost / len(variables)
        for variable in variables:
            key = (str(scenario_id), str(variable))
            costs[key] = costs.get(key, 0.0) + share
            flags.setdefault(key, []).append(record.get("cost_is_estimated"))

    for index, row in frame.iterrows():
        key = (str(row["scenario_id"]), str(row["variable"]))
        if key not in costs:
            continue
        frame.at[index, "reconstructed_cost_usd"] = costs[key]
        frame.at[index, "total_cost_usd"] = costs[key]
        frame.at[index, "estimated_cost_usd"] = costs[key]
        cell_flags = flags[key]
        frame.at[index, "cost_is_estimated"] = (
            True
            if any(flag is True for flag in cell_flags)
            else False
            if any(flag is False for flag in cell_flags)
            else None
        )


def batch_lock_path(output: Path) -> Path:
    """Return the per-model lock path under ``batches/`` without mkdir."""
    if output.parent.name == "by_model":
        return output.parent.parent / BATCH_STATE_DIRNAME / f".{output.stem}.lock"
    return output.parent / f".{output.stem}.lock"


@contextmanager
def _batch_output_lock(output: Path) -> Iterator[None]:
    lock_path = batch_lock_path(output)
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    waiting = f"[{output.stem}] waiting for the batch lock"
    with lock_path.open("a+b") as lock:
        if fcntl is not None:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                print(waiting, file=sys.stderr, flush=True)
                fcntl.flock(lock, fcntl.LOCK_EX)
            yield
        elif msvcrt is not None:  # pragma: no cover - Windows
            lock.seek(0, os.SEEK_END)
            if lock.tell() == 0:
                lock.write(b"0")
                lock.flush()
            # LK_LOCK gives up long before a polling batch releases the lock.
            announced = False
            while True:
                lock.seek(0)
                try:
                    msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
                    break
                except OSError as exc:
                    if exc.errno not in (errno.EACCES, errno.EAGAIN):
                        raise
                    if not announced:
                        print(waiting, file=sys.stderr, flush=True)
                        announced = True
                    time.sleep(1)
            try:
                yield
            finally:
                lock.seek(0)
                msvcrt.locking(lock.fileno(), msvcrt.LK_UNLCK, 1)
        else:  # pragma: no cover - unsupported platform
            raise RuntimeError("Batch locking requires fcntl or msvcrt")


@contextmanager
def _staged_batch_file(path: Path, *, prefix: str | None = None) -> Iterator[Path]:
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(
        dir=path.parent,
        prefix=prefix or f".{path.name}.",
        suffix=".tmp",
        delete=False,
    ) as temporary:
        staged = Path(temporary.name)
    try:
        yield staged
    finally:
        staged.unlink(missing_ok=True)


def _file_sha256(path: Path) -> str:
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def _sha256_or_none(path: Path) -> str | None:
    """Return a file's sha256, or None when nothing exists at ``path``."""
    try:
        return _file_sha256(path)
    except FileNotFoundError:
        return None


def _batch_request_settings(model_id: str, units: list[BatchUnit]) -> dict:
    """Effective request shape settings excluding repair cap."""
    answer_contract = _answer_contract_for_model(model_id)
    first_variables = units[0].variables if units else None
    return {
        "answer_contract": answer_contract,
        "tool_choice_mode": (
            None
            if answer_contract != "tool"
            else (
                "auto"
                if os.environ.get("POLICYBENCH_TOOL_CHOICE") == "auto"
                else "forced"
            )
        ),
        "chunk_size": _required_explanation_chunk_size(model_id, True),
        "prompt_contract_version": PROMPT_CONTRACT_VERSION,
        "initial_completion_budget_tokens": _initial_completion_budget_tokens(
            model_id, first_variables
        ),
        "thinking": _thinking_configuration(model_id),
    }


def _batch_provenance(
    scenarios: list[Scenario],
    programs: list[str],
    model_id: str,
    provider: str,
    units: list[BatchUnit],
) -> dict:
    return {
        "model_id": model_id,
        "provider": provider,
        "programs": list(programs),
        "scenario_hash": _scenario_hash(scenarios),
        "request_settings": _batch_request_settings(model_id, units),
    }


def _identity_path(run_dir: Path, model_name: str) -> Path:
    return run_dir / BATCH_STATE_DIRNAME / f"{model_name}.identity.json"


def _staged_csv_path(output: Path) -> Path:
    """Return the hidden recovery path for a staged CSV beside ``output``."""
    return output.parent / f".{output.name}.staged"


def _write_json_atomic(path: Path, payload: dict) -> None:
    with _staged_batch_file(path) as staged:
        staged.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
        os.replace(staged, path)


def _validate_identity_if_present(
    run_dir: Path, model_name: str, provenance: dict
) -> bool:
    """Validate persisted evaluation identity when present. Return True if found."""
    path = _identity_path(run_dir, model_name)
    if not path.exists():
        return False
    try:
        stored = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise ValueError(
            f"Cannot resume batch: unreadable evaluation identity {path}. "
            "Use a new --output-dir."
        ) from exc
    if not isinstance(stored, dict):
        raise ValueError(
            f"Cannot resume batch: invalid evaluation identity {path}. "
            "Use a new --output-dir."
        )
    changed = [key for key, value in provenance.items() if stored.get(key) != value]
    if changed:
        raise ValueError(
            "Cannot resume batch: evaluation identity differs for "
            f"{', '.join(changed)}. Use a new --output-dir."
        )
    return True


def _persist_identity(run_dir: Path, model_name: str, provenance: dict) -> None:
    """Persist evaluation identity atomically before the first batch submission."""
    _write_json_atomic(_identity_path(run_dir, model_name), provenance)


def _restore_spend_mirror(
    mirror_path: Path,
    spend_ledger_path: Path | None,
    expected_sha256: str,
) -> bool:
    """Restore a missing or damaged spend mirror from the verified batch ledger."""
    if spend_ledger_path is None or not spend_ledger_path.is_file():
        return False
    if _file_sha256(spend_ledger_path) == expected_sha256:
        with _staged_batch_file(mirror_path) as staged:
            staged.write_bytes(spend_ledger_path.read_bytes())
            if _file_sha256(staged) != expected_sha256:
                return False
            os.replace(staged, mirror_path)
        return True
    records = read_spend_ledger(spend_ledger_path)
    with _staged_batch_file(mirror_path) as staged:
        replace_spend_ledger(staged, records)
        if _file_sha256(staged) != expected_sha256:
            return False
        os.replace(staged, mirror_path)
    return True


def _verify_or_restore_spend_mirror(
    output: Path,
    stored: dict,
    log,
    refuse,
    *,
    spend_ledger_path: Path | None = None,
) -> bool:
    """Return whether a verified mirror exists after trying the batch ledger."""
    expected_mirror_sha = stored.get("spend_mirror_sha256")
    if not isinstance(expected_mirror_sha, str) or not expected_mirror_sha:
        raise refuse("missing spend mirror checksum in batch provenance")
    mirror_path = ledger_path_for(output)
    mirror_valid = (
        mirror_path.is_file() and _file_sha256(mirror_path) == expected_mirror_sha
    )
    if not mirror_valid:
        if spend_ledger_path is None and output.parent.name == "by_model":
            spend_ledger_path = (
                output.parent.parent
                / BATCH_STATE_DIRNAME
                / f"{output.stem}.spend.jsonl"
            )
        if _restore_spend_mirror(mirror_path, spend_ledger_path, expected_mirror_sha):
            log(
                f"[{output.stem}] restored missing or damaged spend mirror "
                "from verified batch ledger"
            )
        else:
            return False
    return True


def _read_csv_with_digest(
    path: Path, *expected_sha256: str | None, allow_empty: bool = True
) -> tuple[str, pd.DataFrame | None]:
    with path.open("rb") as csv:
        digest = hashlib.file_digest(csv, "sha256").hexdigest()
        if digest not in expected_sha256:
            return digest, None
        csv.seek(0)
        try:
            frame = read_csv(csv)
        except pd.errors.EmptyDataError:
            if not allow_empty:
                raise
            frame = pd.DataFrame()
    return digest, frame


def _read_completed_batch(
    output: Path,
    provenance: dict,
    log,
    *,
    spend_ledger_path: Path | None = None,
) -> pd.DataFrame | None:
    """Check and read a completed publication while holding its model lock."""
    provenance_path = output.with_suffix(".batch.json")

    def refuse(reason: str) -> ValueError:
        return ValueError(
            f"Cannot reuse batch CSV {output}: {reason}. "
            "Use a new --output-dir to keep this CSV intact."
        )

    if not output.exists():
        # A surviving marker must match the evaluation identity. Even with a
        # matching staged CSV, replay must re-poll if neither ledger verifies.
        if provenance_path.exists():
            try:
                stored = json.loads(provenance_path.read_text(encoding="utf-8"))
            except (OSError, ValueError) as exc:
                raise refuse("unreadable batch provenance") from exc
            if not isinstance(stored, dict):
                raise refuse("invalid batch provenance")
            changed = [
                key for key, value in provenance.items() if stored.get(key) != value
            ]
            if changed:
                raise refuse(f"batch provenance differs for {', '.join(changed)}")
            staged_csv = _staged_csv_path(output)
            if staged_csv.is_file():
                try:
                    _, staged_frame = _read_csv_with_digest(
                        staged_csv, stored.get("csv_sha256")
                    )
                except (OSError, UnicodeError, pd.errors.ParserError):
                    staged_frame = None
                if staged_frame is not None and len(staged_frame) == stored.get(
                    "row_count"
                ):
                    if not _verify_or_restore_spend_mirror(
                        output,
                        stored,
                        log,
                        refuse,
                        spend_ledger_path=spend_ledger_path,
                    ):
                        # Leave the staged CSV in place until replay verifies
                        # both the CSV and the reconstructed ledger.
                        return None
                    os.replace(staged_csv, output)
                    missing = (
                        staged_frame["prediction"].isna().sum()
                        if not staged_frame.empty
                        else 0
                    )
                    log(
                        f"[{output.stem}] recovered staged CSV {output} "
                        f"({len(staged_frame):,} rows, {missing:,} missing predictions)"
                    )
                    return staged_frame
        return None

    try:
        stored = json.loads(provenance_path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise refuse("missing batch provenance") from exc
    except (OSError, ValueError) as exc:
        raise refuse("unreadable batch provenance") from exc
    if not isinstance(stored, dict):
        raise refuse("invalid batch provenance")
    changed = [key for key, value in provenance.items() if stored.get(key) != value]
    if changed:
        raise refuse(f"batch provenance differs for {', '.join(changed)}")

    pending = stored.get("pending_reparse")
    try:
        digest, frame = _read_csv_with_digest(
            output,
            stored.get("csv_sha256"),
            pending.get("csv_sha256") if isinstance(pending, dict) else None,
        )
    except (OSError, UnicodeError, pd.errors.ParserError) as exc:
        raise refuse("unreadable CSV") from exc
    if frame is None:
        raise refuse("CSV sha256 differs from batch provenance")

    matched_primary = stored.get("csv_sha256") == digest and stored.get(
        "row_count"
    ) == len(frame)
    matched_pending = (
        isinstance(pending, dict)
        and pending.get("csv_sha256") == digest
        and pending.get("row_count") == len(frame)
    )
    if not matched_primary and not matched_pending:
        raise refuse("row count differs from batch provenance")

    if not _verify_or_restore_spend_mirror(
        output,
        stored,
        log,
        refuse,
        spend_ledger_path=spend_ledger_path,
    ):
        raise refuse("missing or damaged spend mirror")

    if matched_pending:
        finalized = {
            key: value for key, value in stored.items() if key != "pending_reparse"
        }
        finalized["csv_sha256"] = digest
        finalized["row_count"] = len(frame)
        _write_json_atomic(provenance_path, finalized)
    elif "pending_reparse" in stored:
        cleaned = {
            key: value for key, value in stored.items() if key != "pending_reparse"
        }
        _write_json_atomic(provenance_path, cleaned)

    missing = frame["prediction"].isna().sum() if not frame.empty else 0
    log(
        f"[{output.stem}] already complete: {len(frame):,} rows, "
        f"{missing:,} missing predictions. Use a new --output-dir to redo."
    )
    return frame


def _publish_batch_output(
    output: Path,
    frame: pd.DataFrame,
    ledger: list[dict],
    provenance: dict,
    log,
    *,
    locked: bool = False,
    spend_ledger_path: Path | None = None,
) -> pd.DataFrame:
    lock_cm = nullcontext() if locked else _batch_output_lock(output)
    with lock_cm:
        completed = _read_completed_batch(
            output, provenance, log, spend_ledger_path=spend_ledger_path
        )
        if completed is not None:
            return completed

        output.parent.mkdir(parents=True, exist_ok=True)
        provenance_path = output.with_suffix(".batch.json")
        mirror_path = ledger_path_for(output)
        staged_csv = _staged_csv_path(output)
        if provenance_path.exists():
            # run_batch_eval recovers a surviving completion record before any
            # round (_recover_recorded_batch_locked); publication never
            # revises one.
            raise ValueError(
                f"Cannot publish batch CSV {output}: a completion record exists "
                "without its CSV. Use a new --output-dir to keep this completion "
                "record intact."
            )

        marker_installed = False
        try:
            with _staged_batch_file(output) as temp_csv:
                frame.to_csv(temp_csv, index=False)
                csv_digest = _file_sha256(temp_csv)
                os.replace(temp_csv, staged_csv)
            replace_spend_ledger(mirror_path, ledger)
            mirror_digest = _file_sha256(mirror_path)
            with _staged_batch_file(provenance_path) as staged_provenance:
                staged_provenance.write_text(
                    json.dumps(
                        {
                            **provenance,
                            "row_count": len(frame),
                            "csv_sha256": csv_digest,
                            "spend_mirror_sha256": mirror_digest,
                        },
                        indent=2,
                    )
                    + "\n",
                    encoding="utf-8",
                )
                # Install mirror and marker before renaming the CSV last so a
                # stop never strands a complete CSV without provenance and can
                # still recover staged_csv without losing repairs.
                os.replace(staged_provenance, provenance_path)
                marker_installed = True
            os.replace(staged_csv, output)
        except Exception:
            if not marker_installed:
                staged_csv.unlink(missing_ok=True)
            raise

    log(f"[{output.stem}] wrote {output} ({len(frame):,} rows)")
    return frame


def run_batch_eval(
    *,
    scenarios: list[Scenario],
    programs: list[str],
    model_name: str,
    model_id: str,
    run_dir: Path,
    adapter=None,
    poll_seconds: int = DEFAULT_POLL_SECONDS,
    max_wait_seconds: int = DEFAULT_MAX_WAIT_SECONDS,
    sleep=time.sleep,
    clock=time.time,
    log=print,
) -> pd.DataFrame:
    """Submit, poll, collect, and repair one model's run via its batch API.

    Writes ``<run_dir>/by_model/<model>.csv`` in the sync schema and returns
    the frame. An existing CSV is reused only after checking its provenance.
    Rounds beyond the first re-request only units whose response violated
    the answer contract, mirroring the sync repair loop, and merge cell
    by cell as it does (see ``merge_attempt_rows``).
    """
    adapter = adapter or adapter_for_model(model_id)
    if adapter is None:
        raise ValueError(
            f"{model_id} has no batch adapter — use the sync chunked runner."
        )
    if not adapter.supports(model_id):
        raise ValueError(
            f"{adapter.provider} batch adapter does not support {model_id}"
        )

    output = run_dir / "by_model" / f"{model_name}.csv"
    spend_ledger_path = run_dir / BATCH_STATE_DIRNAME / f"{model_name}.spend.jsonl"
    units = build_units(scenarios, programs, model_id)
    provenance = _batch_provenance(
        scenarios, programs, model_id, adapter.provider, units
    )

    with _batch_output_lock(output):
        completed = _read_completed_batch(
            output, provenance, log, spend_ledger_path=spend_ledger_path
        )
        if completed is not None:
            return completed

        identity_persisted = _validate_identity_if_present(
            run_dir, model_name, provenance
        )

        round_kwargs = dict(
            scenarios=scenarios,
            programs=programs,
            model_name=model_name,
            model_id=model_id,
            run_dir=run_dir,
            units=units,
            provenance=provenance,
            identity_persisted=identity_persisted,
            adapter=adapter,
            poll_seconds=poll_seconds,
            max_wait_seconds=max_wait_seconds,
            sleep=sleep,
            clock=clock,
            log=log,
        )
        if output.with_suffix(".batch.json").exists():
            # _read_completed_batch matched this completion record to the
            # evaluation but found no CSV it could install.
            return _recover_recorded_batch_locked(
                output=output, spend_ledger_path=spend_ledger_path, **round_kwargs
            )
        frame, ledger = _run_batch_rounds_locked(
            spend_ledger_path=spend_ledger_path, **round_kwargs
        )
        return _publish_batch_output(
            output,
            frame,
            ledger,
            provenance,
            log,
            locked=True,
            spend_ledger_path=spend_ledger_path,
        )


def _recover_recorded_batch_locked(
    *, output: Path, spend_ledger_path: Path, log, **round_kwargs
) -> pd.DataFrame:
    """Rebuild a CSV lost after its completion record was installed.

    Recovery collects only the rounds already saved and never submits a new
    one, whatever the current repair cap. It replays against a disposable copy
    of the spend ledger, so neither ``batches/<model>.spend.jsonl`` nor the
    ``by_model`` mirror changes during replay. The CSV and any ledger bytes for
    the mirror are checked against the completion record before anything is
    installed. A missing batch ledger and a missing or damaged mirror then
    receive the checksum-matched original bytes, and the CSV goes last; an
    existing batch ledger is never overwritten.

    ``eval-no-tools-chunked`` writes the same CSV and mirror without taking the
    batch lock. The caller found no CSV while holding the lock, so a CSV that
    exists when recovery starts was published without it, and recovery
    refuses. Recovery also refuses if the CSV or the mirror appeared,
    disappeared or changed by the re-check just before the renames. Either
    refusal installs nothing. A publication that lands between that re-check
    and the renames is still replaced: the check narrows the race to that
    moment but does not close it.
    """
    mirror_path = ledger_path_for(output)
    destinations = {path: _sha256_or_none(path) for path in (output, mirror_path)}
    provenance_path = output.with_suffix(".batch.json")
    stored = json.loads(provenance_path.read_text(encoding="utf-8"))

    def refuse(reason: str) -> ValueError:
        return ValueError(
            f"Cannot publish replayed batch CSV {output}: {reason}. "
            "Use a new --output-dir to keep this completion record intact."
        )

    if destinations[output] is not None:
        # The caller found no CSV under the batch lock, and every writer that
        # takes the lock is shut out until recovery ends.
        raise refuse(
            f"{output.name} appeared after this run found it missing, so it was "
            "published without taking the batch lock (eval-no-tools-chunked "
            "writes it that way). Nothing was installed"
        )

    expected_mirror_sha = stored.get("spend_mirror_sha256")
    if not isinstance(expected_mirror_sha, str) or not expected_mirror_sha:
        raise refuse("missing spend mirror checksum in batch provenance")

    def verified_ledger_bytes(path: Path) -> bytes | None:
        if not path.is_file():
            return None
        data = path.read_bytes()
        if hashlib.sha256(data).hexdigest() != expected_mirror_sha:
            return None
        return data

    def concurrent_changes() -> list[str]:
        changes = []
        for path, before in destinations.items():
            after = _sha256_or_none(path)
            if after != before:
                if before is None:
                    changes.append(f"{path.name} appeared")
                elif after is None:
                    changes.append(f"{path.name} disappeared")
                else:
                    changes.append(f"{path.name} changed")
        return changes

    original_ledger = verified_ledger_bytes(mirror_path)
    if original_ledger is None:
        original_ledger = verified_ledger_bytes(spend_ledger_path)
    # Without a verified copy, only replayed bytes that pass the checksum
    # below may restore the mirror.
    mirror_source = (
        "verified batch ledger"
        if original_ledger is not None
        else "a replay that matched the recorded checksum"
    )
    if original_ledger is not None:
        seed = original_ledger
    elif spend_ledger_path.is_file():
        seed = spend_ledger_path.read_bytes()
    else:
        seed = b""
    # A short name leaves room for the temporary suffix of each upsert.
    with _staged_batch_file(spend_ledger_path, prefix=".replay-") as replay_ledger:
        replay_ledger.write_bytes(seed)
        frame, _ = _run_batch_rounds_locked(
            spend_ledger_path=replay_ledger, log=log, replay_only=True, **round_kwargs
        )
        if original_ledger is None:
            # No verified copy survived; the replayed ledger may stand in only
            # if it reproduces the recorded bytes.
            original_ledger = verified_ledger_bytes(replay_ledger)

    staged_csv = _staged_csv_path(output)
    with ExitStack() as staging:
        temp_csv = staging.enter_context(_staged_batch_file(output))
        frame.to_csv(temp_csv, index=False)
        if _file_sha256(temp_csv) != stored.get("csv_sha256"):
            raise refuse("CSV sha256 differs from batch provenance")
        if len(frame) != stored.get("row_count"):
            raise refuse("row count differs from batch provenance")
        # Base the install decision on the snapshot we re-check. A verified
        # mirror may appear and disappear again while recovery is running.
        install_mirror = destinations[mirror_path] != expected_mirror_sha
        install_ledger = original_ledger is not None and not spend_ledger_path.exists()
        if install_ledger:
            temp_ledger = staging.enter_context(_staged_batch_file(spend_ledger_path))
            temp_ledger.write_bytes(original_ledger)
        if install_mirror and original_ledger is not None:
            temp_mirror = staging.enter_context(_staged_batch_file(mirror_path))
            temp_mirror.write_bytes(original_ledger)
        changed = concurrent_changes()
        if changed:
            raise refuse(
                f"concurrent publication while replay polled ({', '.join(changed)}); "
                "eval-no-tools-chunked writes these paths without taking the "
                "batch lock. Nothing was installed"
            )
        if install_mirror and original_ledger is None:
            raise refuse("missing or damaged spend mirror")
        # Install the verified ledger bytes first and the CSV last, with nothing
        # but the renames after the re-check; log once they are done.
        if install_ledger:
            os.replace(temp_ledger, spend_ledger_path)
        if install_mirror:
            os.replace(temp_mirror, mirror_path)
        os.replace(temp_csv, staged_csv)
        os.replace(staged_csv, output)
    if install_ledger:
        log(
            f"[{output.stem}] recreated missing batch spend ledger from bytes "
            "that match the recorded checksum"
        )
    if install_mirror:
        log(
            f"[{output.stem}] restored missing or damaged spend mirror "
            f"from {mirror_source}"
        )
    log(f"[{output.stem}] wrote {output} ({len(frame):,} rows)")
    return frame


def _run_batch_rounds_locked(
    *,
    scenarios: list[Scenario],
    programs: list[str],
    model_name: str,
    model_id: str,
    run_dir: Path,
    spend_ledger_path: Path,
    units: list[BatchUnit],
    provenance: dict,
    identity_persisted: bool,
    adapter,
    poll_seconds: int,
    max_wait_seconds: int,
    sleep,
    clock,
    log,
    replay_only: bool = False,
) -> tuple[pd.DataFrame, list[dict]]:
    """Run or resume the rounds; return the merged frame and its spend ledger.

    With ``replay_only`` the loop collects saved rounds and stops at the first
    round with no saved state instead of submitting it.
    """
    scenario_by_id = {scenario.id: scenario for scenario in scenarios}
    rows_by_key: dict[tuple[str, str], dict] = {}
    attempts_by_key: dict[tuple[str, str], list[dict]] = {}
    repair_disagreements: list[dict] = []

    round_index = 0
    state = BatchRunState.load(run_dir, model_name, round_index)
    # A changed earlier result can eliminate every target of a saved repair.
    # Still validate that round before publishing or accounting for its calls.
    while units or state is not None:
        unit_index = {unit.custom_id: unit for unit in units}
        manifest = {key: asdict(unit) for key, unit in unit_index.items()}
        if state is None:
            if replay_only or round_index > MAX_REPAIR_ROUNDS:
                break
            requests = [
                (
                    unit.custom_id,
                    adapter.build_request_body(
                        scenario_by_id[unit.scenario_id], unit, model_id
                    ),
                )
                for unit in units
            ]
            if not identity_persisted:
                _persist_identity(run_dir, model_name, provenance)
                identity_persisted = True
            log(
                f"[{model_name}] round {round_index}: submitting "
                f"{len(requests)} requests via {adapter.provider} batch"
            )
            batch_id = adapter.submit(requests, model_id)
            state = BatchRunState(
                model=model_name,
                model_id=model_id,
                round_index=round_index,
                batch_id=batch_id,
                provider=adapter.provider,
                submitted_at=clock(),
                units=manifest,
                provenance=provenance,
            )
            state.save(run_dir)
        else:
            state.validate_resume(model_id, adapter.provider, provenance=provenance)
            if not units or state.units != manifest:
                guidance = (
                    "Repair targets differ. Check for changes to the saved round, "
                    "the parser or earlier results. Try resuming with the version "
                    "of PolicyBench that started the run. "
                    "A new --output-dir repeats the spend for the whole run."
                    if round_index
                    else "Use a new --output-dir."
                )
                raise ValueError(
                    f"Cannot resume batch: saved round {round_index} units differ "
                    f"from the current workload. {guidance}"
                )
            log(f"[{model_name}] round {round_index}: resuming batch {state.batch_id}")

        def record_unreturned_units(status: str, error: str) -> None:
            records = []
            for unit in unit_index.values():
                missing = {variable: None for variable in unit.variables}
                records.append(
                    _batch_spend_record(
                        state=state,
                        unit=unit,
                        model_name=model_name,
                        model_id=model_id,
                        result=None,
                        predictions=missing,
                        explanations=missing,
                        error=error,
                        status_override=status,
                    )
                )
            upsert_spend_ledger(spend_ledger_path, records)

        record_unreturned_units(
            "pending",
            f"Batch {state.batch_id} submitted; result not yet collected",
        )
        deadline = clock() + max_wait_seconds
        while True:
            status = adapter.status(state.batch_id)
            if status == "ended":
                break
            if status == "failed":
                error = f"Batch {state.batch_id} for {model_name} ended as failed"
                record_unreturned_units("provider_error", error)
                raise RuntimeError(error)
            if clock() > deadline:
                error = (
                    f"Batch {state.batch_id} for {model_name} still running "
                    f"after {max_wait_seconds}s; rerun to resume polling"
                )
                record_unreturned_units("pending", error)
                raise TimeoutError(error)
            sleep(poll_seconds)

        seen: set[str] = set()
        disagreements_before_round = len(repair_disagreements)
        for result in adapter.results(state.batch_id):
            unit = unit_index.get(result.custom_id)
            # A provider returns one entry per request; if it repeats one,
            # keep the first so the request is not merged or counted twice.
            # (If the first were an error and a repeat a success, the cell
            # stays broken and is simply re-requested next round.)
            if unit is None or result.custom_id in seen:
                continue
            seen.add(result.custom_id)
            predictions, explanations, raw_response, error = parse_unit_result(
                unit, result
            )
            upsert_spend_ledger(
                spend_ledger_path,
                [
                    _batch_spend_record(
                        state=state,
                        unit=unit,
                        model_name=model_name,
                        model_id=model_id,
                        result=result,
                        predictions=predictions,
                        explanations=explanations,
                        error=error,
                    )
                ],
            )
            rows = rows_from_unit(
                model_name=model_name,
                model_id=model_id,
                unit=unit,
                predictions=predictions,
                explanations=explanations,
                raw_response=raw_response,
                error=error,
                result=result if not result.error else None,
            )
            merge_attempt_rows(rows_by_key, attempts_by_key, rows, repair_disagreements)
        for custom_id, unit in unit_index.items():
            if custom_id in seen:
                continue
            missing_error = "batch_missing: no result entry returned"
            missing_predictions = {variable: None for variable in unit.variables}
            missing_explanations = dict(missing_predictions)
            upsert_spend_ledger(
                spend_ledger_path,
                [
                    _batch_spend_record(
                        state=state,
                        unit=unit,
                        model_name=model_name,
                        model_id=model_id,
                        result=None,
                        predictions=missing_predictions,
                        explanations=missing_explanations,
                        error=missing_error,
                    )
                ],
            )
            rows = rows_from_unit(
                model_name=model_name,
                model_id=model_id,
                unit=unit,
                predictions=missing_predictions,
                explanations=missing_explanations,
                raw_response=None,
                error=missing_error,
                result=None,
            )
            merge_attempt_rows(
                rows_by_key,
                attempts_by_key,
                rows,
                repair_disagreements,
                result_missing=True,
            )

        state.completed_at = clock()
        state.save(run_dir)
        log(
            f"[{model_name}] round {round_index}: collected "
            f"{len(seen)}/{len(unit_index)} results in "
            f"{state.completed_at - state.submitted_at:.0f}s"
        )
        if len(repair_disagreements) > disagreements_before_round:
            log(
                f"[{model_name}] round {round_index}: kept the original value "
                f"in {len(repair_disagreements) - disagreements_before_round} "
                "cells where the repair response disagreed"
            )

        units = _repair_targets(scenario_by_id, programs, model_id, rows_by_key)
        next_round = round_index + 1
        state = BatchRunState.load(run_dir, model_name, next_round)
        if units and (
            (not replay_only and next_round <= MAX_REPAIR_ROUNDS) or state is not None
        ):
            log(
                f"[{model_name}] round {round_index}: {len(units)} units "
                "violate the answer contract; scheduling repair round"
            )
        round_index = next_round

    frame = pd.DataFrame(list(rows_by_key.values()))
    ledger = read_spend_ledger(spend_ledger_path)
    _apply_spend_ledger_costs(frame, ledger)
    return frame, ledger


def _repair_targets(
    scenario_by_id: dict,
    programs: list[str],
    model_id: str,
    rows_by_key: dict[tuple[str, str], dict],
) -> list[BatchUnit]:
    """Units whose rows are missing a parsed value or a nonempty explanation."""
    broken: dict[str, list[str]] = {}
    for (scenario_id, variable), row in rows_by_key.items():
        if (
            row.get("prediction") is None
            or not str(row.get("explanation") or "").strip()
        ):
            broken.setdefault(scenario_id, []).append(variable)
    chunk_size = _required_explanation_chunk_size(model_id, True)
    units: list[BatchUnit] = []
    for scenario_id, variables in sorted(broken.items()):
        ordered = [
            variable
            for variable in expand_programs_for_scenario(
                programs, scenario_by_id[scenario_id]
            )
            if variable in set(variables)
        ]
        chunks = _chunk_variables(ordered, chunk_size) if chunk_size else [ordered]
        for index, chunk in enumerate(chunks):
            units.append(
                BatchUnit(
                    scenario_id=scenario_id,
                    variables=chunk,
                    chunk_index=index,
                    repair=True,
                )
            )
    return units
