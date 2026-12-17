"""Batch-mode eval: request parity, result normalization, repair, resume."""

import errno
import hashlib
import itertools
import json
import random
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import litellm
import pandas as pd
import pytest

from policybench import batch_eval
from policybench.batch_eval import (
    AnthropicBatchAdapter,
    BatchRunState,
    BatchUnit,
    NormalizedResult,
    OpenAIBatchAdapter,
    _normalize_anthropic_entry,
    _normalize_openai_entry,
    _openai_kwargs_to_anthropic_params,
    adapter_for_model,
    build_units,
    merge_attempt_rows,
    parse_unit_result,
    rows_from_unit,
    run_batch_eval,
)
from policybench.eval_no_tools import (
    _chat_completion_request_kwargs,
    _merge_repair_response,
    _required_explanation_chunk_size,
    is_infrastructure_error_text,
    run_single_no_tools,
)
from policybench.reparse_predictions import parse_serialized_response
from policybench.scenarios import Person, Scenario
from policybench.spec import expand_programs_for_scenario
from policybench.spend_ledger import read_spend_ledger, spend_ledger_path


@pytest.fixture
def scenario():
    return Scenario(
        id="scenario_000",
        state="CA",
        filing_status="single",
        adults=[Person(name="adult1", age=35, employment_income=50_000.0)],
        year=2026,
    )


@pytest.fixture
def second_scenario():
    return Scenario(
        id="scenario_001",
        state="TX",
        filing_status="single",
        adults=[Person(name="adult1", age=40, employment_income=30_000.0)],
        year=2026,
    )


def test_anthropic_request_translation_matches_sync_shape(scenario):
    """The batch body must carry the same prompt, forced tool, and token
    ceiling the sync path sends, in Messages-API form."""
    _, kwargs = _chat_completion_request_kwargs(
        scenario=scenario,
        variables=["eitc"],
        model_id="claude-sonnet-5",
        repair=False,
        include_explanations=True,
    )
    params = _openai_kwargs_to_anthropic_params(kwargs)

    assert params["model"] == "claude-sonnet-5"
    assert params["max_tokens"] == 16384
    assert [message["role"] for message in params["messages"]] == ["user"]
    assert params["messages"][0]["content"] == kwargs["messages"][0]["content"]
    (tool,) = params["tools"]
    assert tool["name"] == "submit_outputs"
    outputs_schema = tool["input_schema"]["properties"]["outputs"]
    assert outputs_schema["properties"]["eitc"]["required"] == [
        "value",
        "explanation",
    ]
    assert params["tool_choice"] == {"type": "tool", "name": "submit_outputs"}


def test_anthropic_translation_rejects_unknown_parameters():
    """A new sync request feature must be translated deliberately, not
    silently dropped from batch requests."""
    with pytest.raises(ValueError, match="response_format"):
        _openai_kwargs_to_anthropic_params(
            {
                "model": "claude-sonnet-5",
                "messages": [{"role": "user", "content": "hi"}],
                "max_completion_tokens": 100,
                "response_format": {"type": "json_object"},
            }
        )


def test_adapter_routing():
    assert isinstance(adapter_for_model("claude-fable-5"), AnthropicBatchAdapter)
    assert adapter_for_model("gpt-5.5").provider == "openai"
    for model_id in ("gpt-5.6-sol", "gpt-5.6-terra", "gpt-5.6-luna"):
        assert adapter_for_model(model_id).provider == "openai"
    assert adapter_for_model("gemini/gemini-3.5-flash").provider == "gemini"
    assert adapter_for_model("xai/grok-4.3") is None
    assert adapter_for_model("deepseek/deepseek-v4-pro") is None


def test_anthropic_batch_preflight_rejects_json_contract():
    with pytest.raises(
        ValueError,
        match=(
            "batch adapter supports the forced tool contract only; "
            "run claude-fable-5-1 through the supervisor"
        ),
    ):
        adapter_for_model("claude-fable-5-1")


def test_batch_cli_reports_json_contract_error_before_dispatch(
    monkeypatch, scenario, tmp_path
):
    from policybench.cli import main

    monkeypatch.setattr(
        "policybench.scenarios.load_scenarios_from_manifest", lambda _path: [scenario]
    )
    monkeypatch.setattr(
        "policybench.batch_eval.run_batch_eval",
        lambda **_kwargs: pytest.fail("unsupported model dispatched batch work"),
    )
    monkeypatch.setattr(
        "sys.argv",
        [
            "policybench",
            "eval-no-tools-batch",
            "--model",
            "claude-fable-5.1",
            "--scenario-manifest",
            str(tmp_path / "scenarios.csv"),
            "--output-dir",
            str(tmp_path / "batch"),
            "--country",
            "us",
        ],
    )

    with pytest.raises(SystemExit, match="forced tool contract only.*supervisor"):
        main()


@pytest.mark.parametrize("explicit_adapter", [False, True])
def test_anthropic_json_contract_is_rejected_before_batch_work(
    tmp_path, scenario, explicit_adapter
):
    client = MagicMock()
    run_dir = tmp_path / "batch"

    with pytest.raises(ValueError, match="forced tool contract only"):
        run_batch_eval(
            scenarios=[scenario],
            programs=["eitc"],
            model_name="claude-fable-5.1",
            model_id="claude-fable-5-1",
            run_dir=run_dir,
            adapter=AnthropicBatchAdapter(client=client) if explicit_adapter else None,
        )

    client.messages.batches.create.assert_not_called()
    assert not run_dir.exists()


@pytest.mark.parametrize(
    "knob,value",
    [("POLICYBENCH_CONTRACT_OVERRIDE", "json"), ("POLICYBENCH_TOOL_CHOICE", "auto")],
)
def test_anthropic_batch_preflight_uses_effective_contract(monkeypatch, knob, value):
    monkeypatch.setenv(knob, value)

    with pytest.raises(ValueError, match="forced tool contract only"):
        adapter_for_model("claude-fable-5")


def test_openai_batch_body_rejects_connection_secrets(monkeypatch, scenario):
    monkeypatch.setattr(
        "policybench.batch_eval._responses_request_kwargs",
        lambda **_: (
            [],
            {
                "model": "gpt-5.6-sol",
                "api_key": "must-not-enter-body",
            },
        ),
    )
    adapter = OpenAIBatchAdapter(client=MagicMock())
    unit = BatchUnit(scenario.id, ["eitc"], 0)

    with pytest.raises(ValueError, match="must never enter a batch body"):
        adapter.build_request_body(scenario, unit, "gpt-5.6-sol")


def test_run_batch_rejects_explicit_adapter_model_mismatch(tmp_path, scenario):
    adapter = OpenAIBatchAdapter(client=MagicMock())

    with pytest.raises(ValueError, match="does not support"):
        run_batch_eval(
            scenarios=[scenario],
            programs=["eitc"],
            model_name="grok-4.3",
            model_id="xai/grok-4.3",
            run_dir=tmp_path,
            adapter=adapter,
        )


def test_gpt_56_batch_body_uses_public_responses_id(scenario):
    adapter = adapter_for_model("gpt-5.6-sol")
    unit = BatchUnit(scenario.id, ["eitc"], 0)

    body = adapter.build_request_body(scenario, unit, "gpt-5.6-sol")

    assert body["model"] == "gpt-5.6-sol"
    assert body["max_output_tokens"] == 16_384
    assert body["tool_choice"] == {"type": "function", "name": "submit_outputs"}
    assert "timeout" not in body


def test_build_units_mirrors_sync_chunking(scenario):
    programs = ["eitc", "snap", "medicaid_eligible"]
    units = build_units([scenario], programs, "claude-sonnet-5")
    expanded = expand_programs_for_scenario(programs, scenario)
    # Claude explanation runs chunk one output per request.
    assert [unit.variables for unit in units] == [[v] for v in expanded]
    assert all(len(unit.custom_id) <= 64 for unit in units)
    assert all(c.isalnum() or c in "_-" for unit in units for c in unit.custom_id)
    # Completed keys are skipped.
    done = {(scenario.id, expanded[0])}
    remaining = build_units([scenario], programs, "claude-sonnet-5", done)
    assert len(remaining) == len(units) - 1


def test_normalize_anthropic_entry_success_and_error():
    entry = SimpleNamespace(
        custom_id="scenario_000__u000",
        result=SimpleNamespace(
            type="succeeded",
            message=SimpleNamespace(
                id="msg_01",
                model="claude-sonnet-5",
                content=[
                    SimpleNamespace(type="text", text="working"),
                    SimpleNamespace(
                        type="tool_use",
                        name="submit_outputs",
                        input={
                            "outputs": {"eitc": {"value": 4022.0, "explanation": "ok"}}
                        },
                    ),
                ],
                usage=SimpleNamespace(
                    input_tokens=100,
                    output_tokens=50,
                    cache_read_input_tokens=20,
                    cache_creation_input_tokens=10,
                ),
            ),
        ),
    )
    normalized = _normalize_anthropic_entry(entry)
    assert normalized.prompt_tokens == 130
    assert normalized.cached_prompt_tokens == 20
    assert normalized.cache_write_prompt_tokens == 10
    assert normalized.tool_calls[0].function.name == "submit_outputs"
    assert json.loads(normalized.tool_calls[0].function.arguments) == {
        "outputs": {"eitc": {"value": 4022.0, "explanation": "ok"}}
    }

    errored = SimpleNamespace(
        custom_id="scenario_000__u001",
        result=SimpleNamespace(
            type="errored", error=SimpleNamespace(type="rate_limit", message="slow")
        ),
    )
    assert "rate_limit" in _normalize_anthropic_entry(errored).error or (
        "slow" in _normalize_anthropic_entry(errored).error
    )


@pytest.mark.parametrize("provider", ["anthropic", "openai", "openai-body", "gemini"])
def test_batch_errors_mask_credentials(provider):
    key = "sk-" + "a1B2" * 12
    # Put the key across each truncation point, so masking must come first.
    message = "x" * 150 + f" rejected {key} for this project"
    if provider == "anthropic":
        error = SimpleNamespace(type="authentication_error", message=message)
        entry = SimpleNamespace(
            custom_id="u0", result=SimpleNamespace(type="errored", error=error)
        )
        result = _normalize_anthropic_entry(entry)
    elif provider == "gemini":
        inline = SimpleNamespace(metadata={"custom_id": "u0"}, error=message)
        job = SimpleNamespace(dest=SimpleNamespace(inlined_responses=[inline]))
        client = SimpleNamespace(batches=SimpleNamespace(get=lambda *, name: job))
        adapter = batch_eval.GeminiBatchAdapter(client)
        (result,) = adapter.results("batch")
    else:
        detail = {"message": message}
        entry = {"custom_id": "u0", "error": detail}
        if provider == "openai-body":
            entry = {
                "custom_id": "u0",
                "response": {"status_code": 401, "body": detail},
            }
        result = _normalize_openai_entry(entry)
    assert result.custom_id == "u0"
    assert result.error.startswith("batch_errored: ")
    assert "sk-" not in result.error
    assert "[REDACTED]" in result.error


def test_normalize_openai_entry_responses_shape():
    entry = {
        "custom_id": "scenario_000__u000",
        "response": {
            "status_code": 200,
            "body": {
                "id": "resp_01",
                "model": "gpt-5.5",
                "output": [
                    {
                        "type": "function_call",
                        "name": "submit_outputs",
                        "arguments": json.dumps(
                            {"eitc": {"value": 1.0, "explanation": "x"}}
                        ),
                    }
                ],
                "usage": {
                    "input_tokens": 10,
                    "output_tokens": 5,
                    "input_tokens_details": {
                        "cached_tokens": 4,
                        "cache_write_tokens": 3,
                    },
                    "output_tokens_details": {"reasoning_tokens": 2},
                },
            },
        },
    }
    normalized = _normalize_openai_entry(entry)
    assert normalized.reasoning_tokens == 2
    assert normalized.cached_prompt_tokens == 4
    assert normalized.cache_write_prompt_tokens == 3
    assert normalized.tool_calls[0].function.name == "submit_outputs"


def test_parse_unit_result_roundtrip(scenario):
    unit = BatchUnit(scenario_id=scenario.id, variables=["eitc"], chunk_index=0)
    result = NormalizedResult(
        custom_id=unit.custom_id,
        tool_calls=[
            SimpleNamespace(
                function=SimpleNamespace(
                    name="submit_outputs",
                    arguments=json.dumps(
                        {
                            "outputs": {
                                "eitc": {
                                    "value": 4022.0,
                                    "explanation": "34% of earned. value = 4022",
                                }
                            }
                        }
                    ),
                )
            )
        ],
    )
    predictions, explanations, raw, error = parse_unit_result(unit, result)
    assert error is None
    assert predictions == {"eitc": 4022.0}
    assert explanations["eitc"] == "34% of earned. value = 4022"
    assert "submit_outputs" in raw


def test_rows_apportion_usage_and_omit_latency():
    unit = BatchUnit(
        scenario_id="scenario_000",
        variables=["eitc", "snap", "ssi"],
        chunk_index=0,
    )
    result = NormalizedResult(
        custom_id=unit.custom_id, prompt_tokens=300, completion_tokens=30
    )
    rows = rows_from_unit(
        model_name="gpt-5.5",
        model_id="gpt-5.5",
        unit=unit,
        predictions={"eitc": 1.0, "snap": 2.0, "ssi": 3.0},
        explanations={"eitc": "a", "snap": "b", "ssi": "c"},
        raw_response="{}",
        error=None,
        result=result,
    )
    assert len(rows) == 3
    assert all(row["prompt_tokens"] == 100 for row in rows)
    assert all(row["elapsed_seconds"] is None for row in rows)
    assert all(row["request_started_at"] is None for row in rows)
    # Cost reconstructed at standard sync rates for leaderboard parity.
    assert rows[0]["reconstructed_cost_usd"] is not None
    assert rows[0]["total_cost_usd"] == rows[0]["reconstructed_cost_usd"]
    assert rows[0]["cost_is_estimated"] is True


def test_anthropic_batch_cost_uses_policybench_price_override():
    unit = BatchUnit("scenario_000", ["eitc"], 0)
    result = NormalizedResult(
        custom_id=unit.custom_id,
        prompt_tokens=130,
        completion_tokens=50,
        cached_prompt_tokens=20,
        cache_write_prompt_tokens=10,
    )
    rows = rows_from_unit(
        model_name="claude-sonnet-5",
        model_id="claude-sonnet-5",
        unit=unit,
        predictions={"eitc": 1.0},
        explanations={"eitc": "x"},
        raw_response="{}",
        error=None,
        result=result,
    )
    expected = 130 * 3e-6 + 50 * 15e-6

    assert rows[0]["reconstructed_cost_usd"] == pytest.approx(expected)
    assert rows[0]["cost_is_estimated"] is False
    assert rows[0]["cache_write_prompt_tokens"] == 10


@pytest.mark.parametrize(
    ("prompt_tokens", "completion_tokens", "cached", "cache_write", "expected"),
    [
        (100_000, 0, 0, 100_000, 0.625),
        (300_000, 10_000, 0, 300_000, 4.2),
        (100_000, 0, 100_000, 0, 0.05),
    ],
)
def test_gpt_56_batch_cost_uses_cache_and_long_context_rates(
    prompt_tokens, completion_tokens, cached, cache_write, expected
):
    unit = BatchUnit("scenario_000", ["eitc"], 0)
    result = NormalizedResult(
        custom_id=unit.custom_id,
        prompt_tokens=prompt_tokens,
        completion_tokens=completion_tokens,
        cached_prompt_tokens=cached,
        cache_write_prompt_tokens=cache_write,
    )
    rows = rows_from_unit(
        model_name="gpt-5.6-sol",
        model_id="gpt-5.6-sol",
        unit=unit,
        predictions={"eitc": 1.0},
        explanations={"eitc": "x"},
        raw_response="{}",
        error=None,
        result=result,
    )

    assert rows[0]["reconstructed_cost_usd"] == pytest.approx(expected)
    assert rows[0]["cache_write_prompt_tokens"] == cache_write


class FakeAdapter:
    """Scripted adapter: first round breaks one unit, repair round fixes it."""

    provider = "fake"

    def __init__(self):
        self.submissions: list[list[tuple[str, dict]]] = []
        self.status_calls = 0

    def supports(self, model_id: str) -> bool:
        return True

    def build_request_body(self, scenario, unit, model_id):
        return {"scenario": scenario.id, "variables": unit.variables}

    def submit(self, requests, model_id):
        self.submissions.append(requests)
        return f"batch_{len(self.submissions)}"

    def status(self, batch_id):
        self.status_calls += 1
        return "ended"

    def results(self, batch_id):
        round_index = int(batch_id.split("_")[1]) - 1
        for custom_id, body in self.submissions[round_index]:
            variables = body["variables"]
            good = {
                "outputs": {
                    variable: {
                        "value": 1000.0,
                        "explanation": f"repaired {variable}. value = 1000",
                    }
                    for variable in variables
                }
            }
            if round_index == 0 and custom_id.endswith("u001"):
                # Missing explanation -> violates the contract -> repair target.
                yield NormalizedResult(
                    custom_id=custom_id,
                    tool_calls=[
                        SimpleNamespace(
                            function=SimpleNamespace(
                                name="submit_outputs",
                                arguments=json.dumps(
                                    {
                                        "outputs": {
                                            variable: {
                                                "value": 7.0,
                                                "explanation": "",
                                            }
                                            for variable in variables
                                        }
                                    }
                                ),
                            )
                        )
                    ],
                    prompt_tokens=10,
                    completion_tokens=5,
                )
                continue
            yield NormalizedResult(
                custom_id=custom_id,
                tool_calls=[
                    SimpleNamespace(
                        function=SimpleNamespace(
                            name="submit_outputs", arguments=json.dumps(good)
                        )
                    )
                ],
                prompt_tokens=10,
                completion_tokens=5,
            )


def test_run_batch_eval_end_to_end_with_repair(tmp_path, scenario, second_scenario):
    adapter = FakeAdapter()
    frame = run_batch_eval(
        scenarios=[scenario, second_scenario],
        programs=["eitc", "snap"],
        model_name="claude-sonnet-5",
        model_id="claude-sonnet-5",
        run_dir=tmp_path,
        adapter=adapter,
        poll_seconds=0,
        sleep=lambda _s: None,
        log=lambda *_a, **_k: None,
    )

    expanded = expand_programs_for_scenario(["eitc", "snap"], scenario)
    assert len(frame) == 2 * len(expanded)
    # Every row satisfies the answer contract after the repair round.
    assert frame["prediction"].notna().all()
    assert frame["explanation"].astype(str).str.strip().ne("").all()
    # The broken unit was re-requested in a second, smaller submission.
    assert len(adapter.submissions) == 2
    assert len(adapter.submissions[1]) == 2  # one broken unit per scenario
    # Chunk-of-one repair carries the repaired explanation.
    repaired = frame[frame["explanation"].astype(str).str.startswith("repaired")]
    assert len(repaired) == len(frame)
    # The repair merges per cell, as sync does: it fills the missing
    # explanation but keeps the round-0 value it disagreed with (7 vs 1000),
    # and the stored raw response holds both source responses.
    kept = frame[frame["prediction"] == 7.0]
    assert len(kept) == 2
    assert kept["explanation"].str.endswith("value = 1000").all()
    for raw_response in kept["raw_response"]:
        assert len(json.loads(raw_response)["responses"]) == 2
    assert (frame.loc[frame["prediction"] != 7.0, "prediction"] == 1000.0).all()
    # State files persisted for both rounds.
    assert (tmp_path / "batches" / "claude-sonnet-5.round0.json").exists()
    assert (tmp_path / "batches" / "claude-sonnet-5.round1.json").exists()
    ledger_path = tmp_path / "batches" / "claude-sonnet-5.spend.jsonl"
    ledger = read_spend_ledger(ledger_path)
    assert len(ledger) == len(adapter.submissions[0]) + len(adapter.submissions[1])
    assert len({record["call_key"] for record in ledger}) == len(ledger)
    assert {record["phase"] for record in ledger} == {"initial", "repair"}
    assert any(record["status"] == "parse_error" for record in ledger)
    repaired_calls = [record for record in ledger if record["phase"] == "repair"]
    assert repaired_calls
    assert all(record["status"] == "ok" for record in repaired_calls)
    assert all(record["total_cost_usd"] is not None for record in ledger)
    assert all("provider_reported_cost_usd" in record for record in ledger)
    assert all("provider_resolved_model" in record for record in ledger)
    assert frame["total_cost_usd"].sum() == pytest.approx(
        sum(record["total_cost_usd"] for record in ledger)
    )
    assert (tmp_path / "by_model" / "claude-sonnet-5.csv").exists()
    model_output = tmp_path / "by_model" / "claude-sonnet-5.csv"
    written = pd.read_csv(model_output)
    assert read_spend_ledger(spend_ledger_path(model_output)) == ledger
    assert set(written.columns) >= {
        "call_id",
        "model",
        "scenario_id",
        "variable",
        "prediction",
        "explanation",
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
    }


class ResumeAdapter(FakeAdapter):
    """Round 0 already submitted by a prior process; results retrievable."""

    def __init__(self, prior_requests):
        super().__init__()
        self.submissions = [prior_requests]

    def submit(self, requests, model_id):
        self.submissions.append(requests)
        return f"batch_{len(self.submissions)}"


def test_run_batch_eval_resumes_existing_round_without_resubmitting(tmp_path, scenario):
    programs = ["eitc"]
    units = build_units([scenario], programs, "claude-sonnet-5")
    prior_requests = [(unit.custom_id, {"variables": unit.variables}) for unit in units]
    state = BatchRunState(
        model="claude-sonnet-5",
        model_id="claude-sonnet-5",
        round_index=0,
        batch_id="batch_1",
        provider="fake",
        submitted_at=0.0,
        units={
            unit.custom_id: {
                "scenario_id": unit.scenario_id,
                "variables": unit.variables,
                "chunk_index": unit.chunk_index,
                "repair": False,
            }
            for unit in units
        },
        provenance=batch_eval._batch_provenance(
            [scenario], programs, "claude-sonnet-5", "fake", units
        ),
    )
    state.save(tmp_path)

    adapter = ResumeAdapter(prior_requests)
    frame = run_batch_eval(
        scenarios=[scenario],
        programs=programs,
        model_name="claude-sonnet-5",
        model_id="claude-sonnet-5",
        run_dir=tmp_path,
        adapter=adapter,
        poll_seconds=0,
        sleep=lambda _s: None,
        log=lambda *_a, **_k: None,
    )
    # The pre-existing round was polled and collected, not resubmitted:
    # submissions grew only if a repair round was needed (it wasn't).
    assert len(adapter.submissions) == 1
    assert frame["prediction"].notna().all()

    ledger_path = tmp_path / "batches" / "claude-sonnet-5.spend.jsonl"
    first_ledger = read_spend_ledger(ledger_path)
    assert len(first_ledger) == len(prior_requests)

    # Simulate a stop before the final CSV was published. Re-polling the
    # collected batch must not charge the same physical calls twice.
    output = tmp_path / "by_model" / "claude-sonnet-5.csv"
    output.unlink()
    output.with_suffix(".batch.json").unlink()
    second_adapter = ResumeAdapter(prior_requests)
    run_batch_eval(
        scenarios=[scenario],
        programs=programs,
        model_name="claude-sonnet-5",
        model_id="claude-sonnet-5",
        run_dir=tmp_path,
        adapter=second_adapter,
        poll_seconds=0,
        sleep=lambda _s: None,
        log=lambda *_a, **_k: None,
    )
    assert second_adapter.status_calls == 1
    second_ledger = read_spend_ledger(ledger_path)
    assert len(second_ledger) == len(first_ledger)
    assert {record["call_key"] for record in second_ledger} == {
        record["call_key"] for record in first_ledger
    }


def test_batch_resume_rejects_changed_model_id(tmp_path, scenario):
    units = build_units([scenario], ["eitc"], "claude-sonnet-5")
    prior_requests = [(unit.custom_id, {"variables": unit.variables}) for unit in units]
    state = BatchRunState(
        model="claude-sonnet-5",
        model_id="different-provider/model",
        round_index=0,
        batch_id="batch_1",
        provider="fake",
        submitted_at=0.0,
        units={
            unit.custom_id: {
                "scenario_id": unit.scenario_id,
                "variables": unit.variables,
                "chunk_index": unit.chunk_index,
                "repair": False,
            }
            for unit in units
        },
    )
    state.save(tmp_path)

    with pytest.raises(ValueError, match="model_id"):
        run_batch_eval(
            scenarios=[scenario],
            programs=["eitc"],
            model_name="claude-sonnet-5",
            model_id="claude-sonnet-5",
            run_dir=tmp_path,
            adapter=ResumeAdapter(prior_requests),
            poll_seconds=0,
            sleep=lambda _s: None,
            log=lambda *_a, **_k: None,
        )


def test_batch_spend_ledger_records_provider_errors_and_missing_results(
    tmp_path, scenario, monkeypatch
):
    class ErrorAndMissingAdapter(FakeAdapter):
        def results(self, batch_id):
            custom_id, _body = self.submissions[0][0]
            yield NormalizedResult(custom_id=custom_id, error="batch_errored: denied")

    monkeypatch.setattr("policybench.batch_eval.MAX_REPAIR_ROUNDS", 0)
    adapter = ErrorAndMissingAdapter()
    run_batch_eval(
        scenarios=[scenario],
        programs=["eitc", "snap"],
        model_name="claude-sonnet-5",
        model_id="claude-sonnet-5",
        run_dir=tmp_path,
        adapter=adapter,
        poll_seconds=0,
        sleep=lambda _s: None,
        log=lambda *_a, **_k: None,
    )

    ledger = read_spend_ledger(tmp_path / "batches" / "claude-sonnet-5.spend.jsonl")
    assert len(ledger) == 2
    assert {record["status"] for record in ledger} == {
        "provider_error",
        "missing",
    }
    for record in ledger:
        assert record["prompt_tokens"] is None
        assert record["completion_tokens"] is None
        assert record["total_cost_usd"] is None
        assert record["provider_response_id"] is None
        assert record["provider_resolved_model"] is None


def test_terminal_batch_failure_records_submitted_calls(tmp_path, scenario):
    class FailedBatchAdapter(FakeAdapter):
        def status(self, batch_id):
            return "failed"

    adapter = FailedBatchAdapter()
    with pytest.raises(RuntimeError, match="ended as failed"):
        run_batch_eval(
            scenarios=[scenario],
            programs=["eitc"],
            model_name="claude-sonnet-5",
            model_id="claude-sonnet-5",
            run_dir=tmp_path,
            adapter=adapter,
            poll_seconds=0,
            sleep=lambda _s: None,
            log=lambda *_a, **_k: None,
        )

    ledger = read_spend_ledger(tmp_path / "batches" / "claude-sonnet-5.spend.jsonl")
    assert len(ledger) == len(adapter.submissions[0])
    assert {record["status"] for record in ledger} == {"provider_error"}
    assert all(record["total_cost_usd"] is None for record in ledger)


def test_batch_result_iteration_failure_preserves_all_submitted_calls(
    tmp_path, scenario
):
    class InterruptedResultsAdapter(FakeAdapter):
        def results(self, batch_id):
            results = super().results(batch_id)
            yield next(results)
            raise RuntimeError("result stream interrupted")

    adapter = InterruptedResultsAdapter()
    with pytest.raises(RuntimeError, match="result stream interrupted"):
        run_batch_eval(
            scenarios=[scenario],
            programs=["eitc", "snap"],
            model_name="claude-sonnet-5",
            model_id="claude-sonnet-5",
            run_dir=tmp_path,
            adapter=adapter,
            poll_seconds=0,
            sleep=lambda _s: None,
            log=lambda *_a, **_k: None,
        )

    ledger = read_spend_ledger(tmp_path / "batches" / "claude-sonnet-5.spend.jsonl")
    assert len(ledger) == len(adapter.submissions[0])
    assert ledger[0]["status"] == "ok"
    assert {record["status"] for record in ledger[1:]} == {"pending"}


# Repair merging. Invariants, for any sequence of round results:
#   1. A present prediction or explanation is never replaced or cleared.
#   2. A missing one takes the first value any later round supplies.
#   3. An errored, missing or empty result changes no cell.
#   4. Merging is idempotent: re-applying a response changes nothing.
#   5. Batch and sync keep the same cells for the same scripted responses.

WHOLE_SCENARIO_MODEL = "claude-opus-4-6"
CHUNKED_MODEL = "claude-sonnet-5"
ERROR = "error"  # scripted round: every request in it fails
MISSING = "missing"  # scripted round: the provider returns no result entry
PREDICTION_DOMAIN = (None, 1.0, 2.0)
EXPLANATION_DOMAIN = (None, "", "  ", "First. value = 1", "Second. value = 2")
CELL_DOMAIN = list(itertools.product(PREDICTION_DOMAIN, EXPLANATION_DOMAIN))


def _present(explanation) -> bool:
    return isinstance(explanation, str) and explanation.strip() != ""


def _cell_value(value):
    return None if value is None or pd.isna(value) else value


def _answer_tool_call(outputs: dict) -> SimpleNamespace:
    return SimpleNamespace(
        function=SimpleNamespace(
            name="submit_outputs",
            arguments=json.dumps({"outputs": outputs}),
        )
    )


class ScriptedAdapter(FakeAdapter):
    """Answers round k from ``script[k]``.

    A round is ERROR, MISSING, or a mapping from variable to the output entry
    the model returns for it; a variable absent from the mapping is absent
    from the response.
    """

    def __init__(self, script, error_text="batch_errored: scripted failure"):
        super().__init__()
        self.script = script
        self.error_text = error_text

    def build_request_body(self, scenario, unit, model_id):
        return {"variables": unit.variables, "repair": unit.repair}

    def results(self, batch_id):
        round_index = int(batch_id.split("_")[1]) - 1
        answers = self.script[round_index]
        for custom_id, body in self.submissions[round_index]:
            if answers == MISSING:
                continue
            if answers == ERROR:
                yield NormalizedResult(custom_id=custom_id, error=self.error_text)
                continue
            outputs = {
                variable: answers[variable]
                for variable in body["variables"]
                if variable in answers
            }
            yield NormalizedResult(
                custom_id=custom_id,
                tool_calls=[_answer_tool_call(outputs)],
                prompt_tokens=10,
                completion_tokens=5,
                provider_response_id=f"{batch_id}/{custom_id}",
            )

    def requested_rounds(self) -> list[list[str]]:
        return [
            sorted(variable for _, body in requests for variable in body["variables"])
            for requests in self.submissions
        ]


def _run_batch_script(
    run_dir,
    scenario,
    programs,
    script,
    *,
    model_id,
    adapter=None,
    log=None,
    model_name=None,
):
    adapter = adapter or ScriptedAdapter(script)
    frame = run_batch_eval(
        scenarios=[scenario],
        programs=programs,
        model_name=model_name or model_id,
        model_id=model_id,
        run_dir=run_dir,
        adapter=adapter,
        poll_seconds=0,
        sleep=lambda _s: None,
        log=log or (lambda *_a, **_k: None),
    )
    cells = {
        row["variable"]: (
            _cell_value(row["prediction"]),
            _cell_value(row["explanation"]),
        )
        for row in frame.to_dict("records")
    }
    return frame, cells, adapter


def _run_sync_script(scenario, variables, script):
    """Run the sync repair loop over the same scripted responses."""
    requested_rounds: list[list[str]] = []

    def fake_completion(**kwargs):
        (tool,) = kwargs["tools"]
        outputs_schema = tool["function"]["parameters"]["properties"]["outputs"]
        requested = list(outputs_schema["properties"])
        answers = script[len(requested_rounds)]
        requested_rounds.append(sorted(requested))
        if answers in (ERROR, MISSING):
            # A batch result that never arrives is modeled as a sync request
            # that raises.
            raise RuntimeError("scripted failure")
        message = SimpleNamespace(
            content=None,
            tool_calls=[
                _answer_tool_call(
                    {v: answers[v] for v in requested if v in answers},
                )
            ],
            function_call=None,
        )
        return SimpleNamespace(
            choices=[SimpleNamespace(message=message, finish_reason="stop")],
            usage=litellm.Usage(prompt_tokens=10, completion_tokens=5, total_tokens=15),
        )

    def no_explanation_only_pass(*_args, base_explanations, **_kwargs):
        # Batch has no counterpart to sync's explanation-only request, so it
        # answers nothing here and the comparison covers the rounds both run.
        return {
            "explanations": dict(base_explanations),
            "request_results": [],
            "exhausted_variables": set(),
            "budget_escalation_count": 0,
        }

    with (
        patch("policybench.eval_no_tools.completion", side_effect=fake_completion),
        patch("policybench.eval_no_tools.MAX_ATTEMPTS", 1),
        patch(
            "policybench.eval_no_tools._request_explanations_with_budget_escalation",
            side_effect=no_explanation_only_pass,
        ),
    ):
        result = run_single_no_tools(
            scenario,
            variables,
            WHOLE_SCENARIO_MODEL,
            include_explanations=True,
            _allow_chunking=False,
        )
    cells = {
        variable: (result["predictions"][variable], result["explanations"][variable])
        for variable in variables
    }
    return cells, requested_rounds, result


def _reference_cells(variables, script, rounds):
    """First-value-wins oracle: which cells the repair loop should end with.

    Responses go through the production parser (not what is under test); the
    merge is the closed form of invariants 1-3. Also returns the variables
    each round should request: every cell in round 0, then the broken ones.
    """
    cells = {variable: [None, None] for variable in variables}
    requested_rounds = []
    for round_index in range(rounds):
        targets = sorted(
            variable
            for variable, (prediction, explanation) in cells.items()
            if prediction is None or not _present(explanation)
        )
        if not targets:
            break
        requested_rounds.append(targets)
        answers = script[round_index]
        if answers in (ERROR, MISSING):
            continue
        unit = BatchUnit(scenario_id="s", variables=targets, chunk_index=0)
        predictions, explanations, _, _ = parse_unit_result(
            unit,
            NormalizedResult(
                custom_id=unit.custom_id,
                tool_calls=[
                    _answer_tool_call(
                        {v: answers[v] for v in targets if v in answers},
                    )
                ],
            ),
        )
        for variable in targets:
            if cells[variable][0] is None:
                cells[variable][0] = predictions[variable]
            if not _present(cells[variable][1]) and _present(explanations[variable]):
                cells[variable][1] = explanations[variable]
    return {v: tuple(cell) for v, cell in cells.items()}, requested_rounds


ENTRY_KINDS = (
    "absent",
    "value_only",
    "agreeing_explanation",
    "disagreeing_explanation",
    "explanation_only",
    "explanation_without_value",
    "blank_explanation",
)


def _scripted_entry(kind: str, round_index: int, value: float, other: float):
    reason = f"Round {round_index} reason."
    return {
        "absent": None,
        "value_only": {"value": value},
        "agreeing_explanation": {
            "value": value,
            "explanation": f"{reason} value = {value:g}",
        },
        "disagreeing_explanation": {
            "value": value,
            "explanation": f"{reason} value = {other:g}",
        },
        "explanation_only": {"explanation": f"{reason} value = {value:g}"},
        "explanation_without_value": {"value": value, "explanation": reason},
        "blank_explanation": {"value": value, "explanation": "   "},
    }[kind]


def _random_round(rng: random.Random, variables, round_index: int) -> dict:
    answers = {}
    for variable in variables:
        value, other = rng.sample([100.0, 250.0, 4022.0], 2)
        entry = _scripted_entry(rng.choice(ENTRY_KINDS), round_index, value, other)
        if entry is not None:
            answers[variable] = entry
    return answers


@pytest.fixture
def repair_rounds():
    """Pin both harnesses to two repair rounds so scripts have three rounds."""
    with (
        patch("policybench.eval_no_tools.MAX_REPAIR_ROUNDS", 2),
        patch("policybench.batch_eval.MAX_REPAIR_ROUNDS", 2),
    ):
        yield 3


def test_merge_repair_response_invariants_exhaustive():
    """Invariants 1-4 for every pair of cells over a small complete domain."""
    for (base_p, base_e), (repair_p, repair_e) in itertools.product(
        CELL_DOMAIN, repeat=2
    ):
        disagreements = []
        predictions, explanations = _merge_repair_response(
            {"v": base_p},
            {"v": base_e},
            {"v": repair_p},
            {"v": repair_e},
            disagreements=disagreements,
        )
        merged = (predictions["v"], explanations["v"])
        case = f"base={(base_p, base_e)!r} repair={(repair_p, repair_e)!r}"

        # 1. Present values are kept exactly.
        if base_p is not None:
            assert merged[0] == base_p, case
        if _present(base_e):
            assert merged[1] == base_e, case
        # 2. Missing values take the repair's (blank counts as missing).
        if base_p is None:
            assert merged[0] == repair_p, case
        if not _present(base_e):
            assert merged[1] == (repair_e if _present(repair_e) else None), case
        # Disagreements are recorded exactly when two present values differ.
        expected = []
        if base_p is not None and repair_p is not None and base_p != repair_p:
            expected.append(
                {
                    "variable": "v",
                    "field": "prediction",
                    "original": base_p,
                    "repair": repair_p,
                }
            )
        if _present(base_e) and _present(repair_e) and base_e != repair_e:
            expected.append(
                {
                    "variable": "v",
                    "field": "explanation",
                    "original": base_e,
                    "repair": repair_e,
                }
            )
        assert disagreements == expected, case

        # 3. An empty response is a no-op.
        empty_p, empty_e = _merge_repair_response(
            {"v": base_p},
            {"v": base_e},
            {"v": None},
            {"v": None},
            disagreements=[],
        )
        assert (empty_p["v"], empty_e["v"]) == (
            base_p,
            base_e if _present(base_e) else None,
        ), case
        # 4. Idempotent.
        again_p, again_e = _merge_repair_response(
            predictions,
            explanations,
            {"v": repair_p},
            {"v": repair_e},
            disagreements=[],
        )
        assert (again_p["v"], again_e["v"]) == merged, case


def _attempt_rows(attempt, index: int) -> list[dict]:
    """Rows for one attempt at cell ("s", "v"): a (prediction, explanation)
    pair, ERROR for a provider failure, or MISSING for no result entry."""
    unit = BatchUnit(scenario_id="s", variables=["v"], chunk_index=0)
    if attempt in (ERROR, MISSING):
        prefix = "batch_errored" if attempt == ERROR else "batch_missing"
        return rows_from_unit(
            model_name=CHUNKED_MODEL,
            model_id=CHUNKED_MODEL,
            unit=unit,
            predictions={"v": None},
            explanations={"v": None},
            raw_response=None,
            error=f"{prefix}: attempt {index}",
            result=None,
        )
    prediction, explanation = attempt
    return rows_from_unit(
        model_name=CHUNKED_MODEL,
        model_id=CHUNKED_MODEL,
        unit=unit,
        predictions={"v": prediction},
        explanations={"v": explanation},
        raw_response=f"raw {index}",
        error=None,
        result=NormalizedResult(
            custom_id=unit.custom_id, prompt_tokens=10 + index, completion_tokens=1
        ),
    )


def test_merge_attempt_rows_exhaustive_over_three_attempts():
    """Invariants 1-3 for every sequence of three attempts at one cell, plus
    the metadata rules: raw responses and usage aggregate over attempts, and
    error follows the latest attempt that returned a result entry."""
    failures = (ERROR, MISSING)
    attempts_domain = [*CELL_DOMAIN, *failures]
    for sequence in itertools.product(attempts_domain, repeat=3):
        rows_by_key: dict = {}
        attempts_by_key: dict = {}
        disagreements: list = []
        first_prediction = None
        first_explanation = None
        expected_error = None
        for index, attempt in enumerate(sequence):
            before = dict(rows_by_key.get(("s", "v"), {}))
            merge_attempt_rows(
                rows_by_key,
                attempts_by_key,
                _attempt_rows(attempt, index),
                disagreements,
                result_missing=attempt == MISSING,
            )
            row = rows_by_key[("s", "v")]
            case = f"sequence={sequence!r} step={index}"
            if attempt not in failures:
                if first_prediction is None:
                    first_prediction = attempt[0]
                if first_explanation is None and _present(attempt[1]):
                    first_explanation = attempt[1]
            before_complete = before.get("prediction") is not None and _present(
                before.get("explanation")
            )
            if before_complete:
                pass  # a complete cell keeps its error (none)
            elif attempt == ERROR:
                expected_error = f"batch_errored: attempt {index}"
            elif attempt != MISSING:
                expected_error = None
            elif not before:
                expected_error = f"batch_missing: attempt {index}"
            # 1. Nothing present is ever replaced or cleared.
            if before.get("prediction") is not None:
                assert row["prediction"] == before["prediction"], case
            if _present(before.get("explanation")):
                assert row["explanation"] == before["explanation"], case
            # 2-3. Each field holds the first value supplied for it; a blank
            # explanation counts as missing from the first attempt on.
            assert row["prediction"] == first_prediction, case
            assert row["explanation"] == first_explanation, case
            assert row["error"] == expected_error, case

        raws = [
            f"raw {i}" for i, attempt in enumerate(sequence) if attempt not in failures
        ]
        expected_raw = (
            None
            if not raws
            else raws[0]
            if len(raws) == 1
            else json.dumps({"responses": raws})
        )
        assert row["raw_response"] == expected_raw, sequence
        expected_prompt_tokens = [
            10 + i for i, attempt in enumerate(sequence) if attempt not in failures
        ]
        assert row["prompt_tokens"] == (
            sum(expected_prompt_tokens) if expected_prompt_tokens else None
        ), sequence


@pytest.mark.parametrize("failure", [ERROR, MISSING])
def test_failed_repairs_never_erase_a_valid_prediction(
    tmp_path, scenario, repair_rounds, failure
):
    """Regression: round 0 returns 123.0 without an explanation and every
    repair fails. Row-level merging replaced the row with an errored repair's
    empty one, so the final row lost the valid 123.0. (It already kept the row
    when the repair's result entry was missing; that still holds.)"""
    script = [{"eitc": {"value": 123.0}}, failure, failure]
    frame, cells, adapter = _run_batch_script(
        tmp_path, scenario, ["eitc"], script, model_id=WHOLE_SCENARIO_MODEL
    )

    assert cells == {"eitc": (123.0, None)}
    # The cell stayed broken, so every repair round re-requested it.
    assert adapter.requested_rounds() == [["eitc"], ["eitc"], ["eitc"]]
    (row,) = frame.to_dict("records")
    # A missing entry never overwrites the error of an attempt that returned
    # one, here round 0's (none).
    assert row["error"] == (
        "batch_errored: scripted failure" if failure == ERROR else None
    )
    # The stored raw response still reproduces the value it kept.
    predictions, _ = parse_serialized_response(row["raw_response"], ["eitc"])
    assert predictions == {"eitc": 123.0}
    # Sync keeps the same cell for the same responses.
    sync_cells, _, sync_result = _run_sync_script(scenario, ["eitc"], script)
    assert sync_cells == cells
    assert "scripted failure" in sync_result["error"]


def test_missing_repairs_keep_an_earlier_infrastructure_error(
    tmp_path, scenario, repair_rounds
):
    """A provider timeout followed by repairs whose entries never come back
    stays an infrastructure error, so resume and retries still see it."""
    script = [ERROR, MISSING, MISSING]
    frame, cells, _ = _run_batch_script(
        tmp_path,
        scenario,
        ["eitc"],
        script,
        model_id=WHOLE_SCENARIO_MODEL,
        adapter=ScriptedAdapter(script, error_text="batch_errored: request Timeout"),
    )

    assert cells == {"eitc": (None, None)}
    (row,) = frame.to_dict("records")
    assert row["error"] == "batch_errored: request Timeout"
    assert is_infrastructure_error_text(row["error"])


def test_completed_batch_keeps_repairs_when_rerun_with_lower_cap(
    tmp_path, scenario, monkeypatch
):
    programs = ["eitc", "snap"]
    script = [MISSING, {"eitc": {"value": 5.0, "explanation": "A. value = 5"}}]
    monkeypatch.setattr("policybench.batch_eval.MAX_REPAIR_ROUNDS", 1)
    _, cells, adapter = _run_batch_script(
        tmp_path, scenario, programs, script, model_id=WHOLE_SCENARIO_MODEL
    )
    assert cells == {"eitc": (5.0, "A. value = 5"), "snap": (None, None)}

    output = tmp_path / "by_model" / f"{WHOLE_SCENARIO_MODEL}.csv"
    published = output.read_bytes()
    status_calls = adapter.status_calls
    monkeypatch.setattr("policybench.batch_eval.MAX_REPAIR_ROUNDS", 0)
    _, rerun_cells, _ = _run_batch_script(
        tmp_path,
        scenario,
        programs,
        script,
        model_id=WHOLE_SCENARIO_MODEL,
        adapter=adapter,
    )

    assert output.read_bytes() == published
    assert rerun_cells == cells
    assert adapter.status_calls == status_calls


@pytest.mark.parametrize(
    ("change", "reason"),
    [
        ("programs", "programs"),
        ("scenarios", "scenario_hash"),
        ("provenance", "missing batch provenance"),
        ("csv", "CSV sha256"),
        ("malformed_csv", "CSV sha256"),
        ("mirror", "missing or damaged spend mirror"),
    ],
)
def test_batch_cli_refuses_unverified_output(
    tmp_path, scenario, monkeypatch, change, reason
):
    from policybench.cli import main

    programs = ["eitc"]
    script = [{"eitc": {"value": 5.0, "explanation": "A. value = 5"}}]
    _, _, adapter = _run_batch_script(
        tmp_path, scenario, programs, script, model_id=CHUNKED_MODEL
    )
    output = tmp_path / "by_model" / f"{CHUNKED_MODEL}.csv"
    if change == "programs":
        programs = ["snap"]
    elif change == "scenarios":
        scenario.adults[0].employment_income += 1_000.0
    elif change == "provenance":
        output.with_suffix(".batch.json").unlink(missing_ok=True)
    elif change == "csv":
        output.write_bytes(output.read_bytes() + b"\n")
    elif change == "malformed_csv":
        output.write_bytes(b'prediction\n"unterminated\n')
    elif change == "mirror":
        spend_ledger_path(output).unlink()
        (tmp_path / "batches" / f"{CHUNKED_MODEL}.spend.jsonl").unlink()

    candidate = output.read_bytes()
    status_calls = adapter.status_calls
    monkeypatch.setattr("policybench.cli.get_programs", lambda *_: programs)
    monkeypatch.setattr(
        "policybench.scenarios.load_scenarios_from_manifest", lambda _path: [scenario]
    )
    monkeypatch.setattr(batch_eval, "adapter_for_model", lambda _model_id: adapter)
    monkeypatch.setattr(
        "sys.argv",
        [
            "policybench",
            "eval-no-tools-batch",
            "--model",
            CHUNKED_MODEL,
            "--scenario-manifest",
            str(tmp_path / "scenarios.csv"),
            "--output-dir",
            str(tmp_path),
            "--country",
            "us",
        ],
    )
    with pytest.raises(SystemExit, match=reason) as exc:
        main()

    assert "Use a new --output-dir" in str(exc.value)
    assert "remove the CSV" not in str(exc.value)
    assert adapter.status_calls == status_calls
    assert output.read_bytes() == candidate


def test_batch_publication_keeps_first_writer(tmp_path, monkeypatch):
    fcntl = pytest.importorskip("fcntl")
    output = tmp_path / "by_model" / "model.csv"
    mirror = spend_ledger_path(output)
    provenance_path = output.with_suffix(".batch.json")
    provenance = {
        "model_id": "model-id",
        "provider": "fake",
        "programs": ["eitc"],
        "scenario_hash": "scenario-hash",
        "request_settings": {"chunk_size": None},
    }
    winner = pd.DataFrame({"prediction": [5.0]})
    loser = pd.DataFrame({"prediction": [1.0]})
    ledger = [{"call_key": "initial"}, {"call_key": "repair"}]
    replaced = []
    replace = batch_eval.os.replace
    replace_mirror = batch_eval.replace_spend_ledger

    def assert_model_locked():
        lock_file = batch_eval.batch_lock_path(output)
        assert lock_file.parent == tmp_path / "batches"
        with lock_file.open("rb") as lock:
            with pytest.raises(BlockingIOError):
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)

    def record_mirror(path, records):
        assert_model_locked()
        assert not output.exists()
        assert not provenance_path.exists()
        replaced.append(path)
        return replace_mirror(path, records)

    def record_replace(source, destination):
        if destination in (output, provenance_path):
            assert_model_locked()
            assert source.parent == output.parent
            assert not destination.exists()
            replaced.append(destination)
        return replace(source, destination)

    monkeypatch.setattr(batch_eval, "replace_spend_ledger", record_mirror)
    monkeypatch.setattr(batch_eval.os, "replace", record_replace)
    batch_eval._publish_batch_output(output, winner, ledger, provenance, print)
    assert replaced == [mirror, provenance_path, output]
    published = output.read_bytes()
    mirrored = mirror.read_bytes()
    marker = provenance_path.read_bytes()
    assert json.loads(marker) == {
        **provenance,
        "row_count": len(winner),
        "csv_sha256": hashlib.sha256(published).hexdigest(),
        "spend_mirror_sha256": hashlib.sha256(mirrored).hexdigest(),
    }

    # The losing writer already computed its frame and stale ledger snapshot.
    result = batch_eval._publish_batch_output(
        output, loser, ledger[:1], provenance, print
    )

    pd.testing.assert_frame_equal(result, winner)
    assert replaced == [mirror, provenance_path, output]
    assert output.read_bytes() == published
    assert mirror.read_bytes() == mirrored
    assert provenance_path.read_bytes() == marker


@pytest.mark.parametrize("change", ["scenario_hash", "programs", "units"])
def test_interrupted_batch_rejects_changed_inputs_before_polling(
    tmp_path, scenario, change
):
    programs = ["snap"]
    script = [MISSING]

    class InterruptingAdapter(ScriptedAdapter):
        def status(self, batch_id):
            self.status_calls += 1
            raise RuntimeError("simulated interruption before collection")

    first = InterruptingAdapter(script)
    with pytest.raises(RuntimeError, match="simulated interruption"):
        run_batch_eval(
            scenarios=[scenario],
            programs=programs,
            model_name=WHOLE_SCENARIO_MODEL,
            model_id=WHOLE_SCENARIO_MODEL,
            run_dir=tmp_path,
            adapter=first,
            poll_seconds=0,
            sleep=lambda _s: None,
            log=lambda *_a, **_k: None,
        )
    # Lock lives under batches/, never creating by_model/ before publication.
    assert not (tmp_path / "by_model").exists()
    assert (tmp_path / "batches" / f".{WHOLE_SCENARIO_MODEL}.lock").exists()

    if change == "scenario_hash":
        scenario.adults[0].employment_income += 5_000.0
    elif change == "programs":
        # This childless scenario produces no units. The identity check
        # rejects the program change before the round manifest check.
        programs = ["person_head_start_eligible"]
        assert build_units([scenario], programs, WHOLE_SCENARIO_MODEL) == []
    else:
        # The round claims the current identity but carries stale request units.
        state = BatchRunState.load(tmp_path, WHOLE_SCENARIO_MODEL, 0)
        (unit,) = state.units.values()
        unit["variables"] = ["eitc"]
        state.save(tmp_path)
    second = InterruptingAdapter(script)
    with pytest.raises(ValueError, match=change):
        run_batch_eval(
            scenarios=[scenario],
            programs=programs,
            model_name=WHOLE_SCENARIO_MODEL,
            model_id=WHOLE_SCENARIO_MODEL,
            run_dir=tmp_path,
            adapter=second,
            poll_seconds=0,
            sleep=lambda _s: None,
            log=lambda *_a, **_k: None,
        )
    assert second.status_calls == 0
    assert second.submissions == []


@pytest.mark.parametrize("change", ["none", "dropped", "complete", "edited"])
def test_resume_checks_saved_repair_before_polling(
    tmp_path, scenario, second_scenario, monkeypatch, change
):
    # Round 0 initially answers only the second scenario. On replay, losing
    # that answer makes the saved repair a strict subset of the new targets.
    answer = {"snap": {"value": 5.0, "explanation": "A. value = 5"}}
    adapter = ScriptedAdapter([answer, answer])
    results = adapter.results
    resuming = False

    def replay(batch_id):
        if batch_id == "batch_1":
            first, second = results(batch_id)
            if change == "complete" and resuming:
                yield first
            if change != "dropped" or not resuming:
                yield second
        elif not resuming:
            raise RuntimeError("interrupted repair")
        else:
            yield from results(batch_id)

    monkeypatch.setattr(adapter, "results", replay)
    monkeypatch.setattr(batch_eval, "MAX_REPAIR_ROUNDS", 1)

    def run():
        return run_batch_eval(
            scenarios=[scenario, second_scenario],
            programs=["snap"],
            model_name=WHOLE_SCENARIO_MODEL,
            model_id=WHOLE_SCENARIO_MODEL,
            run_dir=tmp_path,
            adapter=adapter,
        )

    with pytest.raises(RuntimeError, match="interrupted repair"):
        run()
    resuming = True
    state = BatchRunState.load(tmp_path, WHOLE_SCENARIO_MODEL, 1)
    (unit,) = state.units.values()
    assert unit["scenario_id"] == scenario.id
    if change == "edited":
        unit["variables"] = ["eitc"]
        state.save(tmp_path)

    ledger = tmp_path / "batches" / f"{WHOLE_SCENARIO_MODEL}.spend.jsonl"
    before = read_spend_ledger(ledger)
    if change == "none":
        assert run()["prediction"].tolist() == [5.0, 5.0]
        assert adapter.status_calls == 4
    else:
        with pytest.raises(ValueError, match="saved round 1 units differ") as exc:
            run()
        assert "saved round" in str(exc.value)
        assert "parser or earlier results" in str(exc.value)
        assert "of PolicyBench that started the run" in str(exc.value)
        assert "new --output-dir repeats the spend for the whole run" in str(exc.value)
        assert adapter.status_calls == 3  # Only round 0 on resume.
        assert not (tmp_path / "by_model").exists()
        assert read_spend_ledger(ledger)[-1] == before[-1]
    assert len(adapter.submissions) == 2
    after = read_spend_ledger(ledger)
    assert len(before) == 3
    assert [r["call_key"] for r in after] == [r["call_key"] for r in before]


def test_surviving_marker_blocks_csv_removal_replay_on_changed_inputs(
    tmp_path, scenario
):
    programs = ["eitc"]
    script = [{"eitc": {"value": 5.0, "explanation": "A. value = 5"}}]
    _, _, adapter = _run_batch_script(
        tmp_path, scenario, programs, script, model_id=WHOLE_SCENARIO_MODEL
    )
    output = tmp_path / "by_model" / f"{WHOLE_SCENARIO_MODEL}.csv"
    output.unlink()
    # Remove identity and round state so only the surviving .batch.json marker
    # can raise on changed inputs.
    (tmp_path / "batches" / f"{WHOLE_SCENARIO_MODEL}.identity.json").unlink()
    (tmp_path / "batches" / f"{WHOLE_SCENARIO_MODEL}.round0.json").unlink()
    scenario.adults[0].employment_income += 2_000.0
    status_calls = adapter.status_calls
    with pytest.raises(ValueError, match="batch provenance differs for scenario_hash"):
        _run_batch_script(
            tmp_path,
            scenario,
            programs,
            script,
            model_id=WHOLE_SCENARIO_MODEL,
            adapter=adapter,
        )
    assert adapter.status_calls == status_calls


def _stop_publication_before_csv_rename(
    tmp_path, scenario, monkeypatch, script, *, model_name=WHOLE_SCENARIO_MODEL
):
    """Run at cap 1 until publication stops after the marker, before the CSV."""
    monkeypatch.setattr("policybench.batch_eval.MAX_REPAIR_ROUNDS", 1)
    adapter = ScriptedAdapter(script)
    output = tmp_path / "by_model" / f"{model_name}.csv"
    real_replace = batch_eval.os.replace

    def fail_on_csv_rename(src, dst):
        if Path(dst) == output:
            raise OSError("simulated crash after mirror and marker install")
        return real_replace(src, dst)

    monkeypatch.setattr(batch_eval.os, "replace", fail_on_csv_rename)
    with pytest.raises(OSError, match="simulated crash"):
        _run_batch_script(
            tmp_path,
            scenario,
            ["eitc", "snap"],
            script,
            model_id=WHOLE_SCENARIO_MODEL,
            adapter=adapter,
            model_name=model_name,
        )
    monkeypatch.setattr(batch_eval.os, "replace", real_replace)
    assert batch_eval._staged_csv_path(output).exists()
    assert not output.exists()

    def refuse_submit(requests, model_id):
        raise AssertionError("recovery from a completion record submitted a round")

    monkeypatch.setattr(adapter, "submit", refuse_submit)
    return adapter, output


def _record_installs(monkeypatch, *destinations):
    """Record, in order, every ``os.replace`` onto one of ``destinations``."""
    installs = []
    real_replace = batch_eval.os.replace

    def recording_replace(src, dst):
        if Path(dst) in destinations:
            installs.append(Path(dst))
        return real_replace(src, dst)

    monkeypatch.setattr(batch_eval.os, "replace", recording_replace)
    return installs


def _temporary_files(run_dir):
    """Names of temporary files left in ``batches/`` and ``by_model/``."""
    return sorted(
        path.name
        for folder in (run_dir / "batches", run_dir / "by_model")
        for path in folder.iterdir()
        if path.suffix == ".tmp"
    )


@pytest.mark.parametrize(
    ("keep_staged_csv", "rerun_cap", "replayed_repair"),
    [
        (True, 0, "same"),
        (False, 0, "same"),
        (False, 2, "same"),
        (False, 0, "dropped"),
        (False, 0, "changed"),
    ],
    ids=[
        "staged-csv",
        "replay-lower-cap",
        "replay-higher-cap",
        "replay-dropped-repair",
        "replay-changed-repair",
    ],
)
def test_publication_interruption_before_csv_rename_recovers_only_recorded_result(
    tmp_path, scenario, monkeypatch, keep_staged_csv, rerun_cap, replayed_repair
):
    programs = ["eitc", "snap"]
    script = [MISSING, {"eitc": {"value": 5.0, "explanation": "A. value = 5"}}]
    adapter, output = _stop_publication_before_csv_rename(
        tmp_path, scenario, monkeypatch, script
    )
    marker = output.with_suffix(".batch.json")
    recorded = marker.read_bytes()
    mirror = spend_ledger_path(output)
    mirrored = mirror.read_bytes()
    ledger = tmp_path / "batches" / f"{WHOLE_SCENARIO_MODEL}.spend.jsonl"
    ledger_bytes = ledger.read_bytes()
    staged = batch_eval._staged_csv_path(output)
    published = staged.read_bytes()
    if not keep_staged_csv:
        staged.unlink()

    status_calls_before = adapter.status_calls
    submissions_before = len(adapter.submissions)
    # A lower cap must keep the saved repair; a higher cap must not add a round.
    monkeypatch.setattr("policybench.batch_eval.MAX_REPAIR_ROUNDS", rerun_cap)
    if replayed_repair == "same":
        _, cells, _ = _run_batch_script(
            tmp_path,
            scenario,
            programs,
            script,
            model_id=WHOLE_SCENARIO_MODEL,
            adapter=adapter,
        )
        assert output.read_bytes() == published
        if keep_staged_csv:
            assert adapter.status_calls == status_calls_before
        assert cells == {"eitc": (5.0, "A. value = 5"), "snap": (None, None)}
    else:
        # On re-poll the service omits the saved repair, or returns a
        # different terminal response for it (the record holds a parse_error).
        script[1] = (
            MISSING
            if replayed_repair == "dropped"
            else {
                "eitc": {"value": 6.0, "explanation": "A. value = 6"},
                "snap": {"value": 10.0, "explanation": "B. value = 10"},
            }
        )
        with pytest.raises(ValueError, match="replayed batch CSV.*sha256 differs"):
            _run_batch_script(
                tmp_path,
                scenario,
                programs,
                script,
                model_id=WHOLE_SCENARIO_MODEL,
                adapter=adapter,
            )
        assert not output.exists()
        assert adapter.status_calls > status_calls_before
    assert not staged.exists()
    assert len(adapter.submissions) == submissions_before
    assert marker.read_bytes() == recorded
    assert mirror.read_bytes() == mirrored
    assert ledger.read_bytes() == ledger_bytes


def test_completion_record_replay_keeps_noncanonical_ledger_bytes(
    tmp_path, scenario, monkeypatch
):
    programs = ["eitc", "snap"]
    script = [MISSING, {"eitc": {"value": 5.0, "explanation": "A. value = 5"}}]
    adapter, output = _stop_publication_before_csv_rename(
        tmp_path, scenario, monkeypatch, script
    )
    staged = batch_eval._staged_csv_path(output)
    published = staged.read_bytes()
    staged.unlink()
    mirror = spend_ledger_path(output)
    mirror.unlink()
    ledger = tmp_path / "batches" / f"{WHOLE_SCENARIO_MODEL}.spend.jsonl"
    # Leading whitespace is valid JSONL but would be lost on reserialization.
    source = b"".join(b" " + line + b"\n" for line in ledger.read_bytes().splitlines())
    ledger.write_bytes(source)
    marker = output.with_suffix(".batch.json")
    record = json.loads(marker.read_text(encoding="utf-8"))
    record["spend_mirror_sha256"] = hashlib.sha256(source).hexdigest()
    marker.write_text(json.dumps(record), encoding="utf-8")
    recorded = marker.read_bytes()

    source_unchanged_during_replay = []
    replay_results = adapter.results

    def results(batch_id):
        source_unchanged_during_replay.append(ledger.read_bytes() == source)
        yield from replay_results(batch_id)

    monkeypatch.setattr(adapter, "results", results)
    monkeypatch.setattr("policybench.batch_eval.MAX_REPAIR_ROUNDS", 0)
    submissions_before = len(adapter.submissions)
    _, cells, _ = _run_batch_script(
        tmp_path,
        scenario,
        programs,
        script,
        model_id=WHOLE_SCENARIO_MODEL,
        adapter=adapter,
    )

    assert source_unchanged_during_replay == [True, True]
    assert ledger.read_bytes() == source
    assert mirror.read_bytes() == source
    assert output.read_bytes() == published
    assert marker.read_bytes() == recorded
    assert len(adapter.submissions) == submissions_before
    assert cells == {"eitc": (5.0, "A. value = 5"), "snap": (None, None)}


@pytest.mark.parametrize("replayed_repair", ["dropped", "changed"])
def test_divergent_replay_with_lost_mirror_installs_nothing(
    tmp_path, scenario, monkeypatch, replayed_repair
):
    programs = ["eitc", "snap"]
    script = [MISSING, {"eitc": {"value": 5.0, "explanation": "A. value = 5"}}]
    adapter, output = _stop_publication_before_csv_rename(
        tmp_path, scenario, monkeypatch, script
    )
    batch_eval._staged_csv_path(output).unlink()
    mirror = spend_ledger_path(output)
    mirror.unlink()
    ledger = tmp_path / "batches" / f"{WHOLE_SCENARIO_MODEL}.spend.jsonl"
    ledger_bytes = ledger.read_bytes()
    marker = output.with_suffix(".batch.json")
    recorded = marker.read_bytes()

    # The batches ledger still verifies, so bytes for the mirror exist; the
    # divergent CSV must refuse the run before they are installed.
    script[1] = (
        MISSING
        if replayed_repair == "dropped"
        else {
            "eitc": {"value": 6.0, "explanation": "A. value = 6"},
            "snap": {"value": 10.0, "explanation": "B. value = 10"},
        }
    )
    monkeypatch.setattr("policybench.batch_eval.MAX_REPAIR_ROUNDS", 0)
    with pytest.raises(ValueError, match="replayed batch CSV.*sha256 differs"):
        _run_batch_script(
            tmp_path,
            scenario,
            programs,
            script,
            model_id=WHOLE_SCENARIO_MODEL,
            adapter=adapter,
        )

    assert not mirror.exists()
    assert sorted(path.name for path in output.parent.iterdir()) == [marker.name]
    assert marker.read_bytes() == recorded
    assert ledger.read_bytes() == ledger_bytes


@pytest.mark.parametrize("keep_staged_csv", [False, True])
@pytest.mark.parametrize("transient_mirror", [False, True])
def test_replay_restores_mirror_when_both_ledger_copies_are_lost(
    tmp_path, scenario, monkeypatch, keep_staged_csv, transient_mirror
):
    programs = ["eitc", "snap"]
    script = [MISSING, {"eitc": {"value": 5.0, "explanation": "A. value = 5"}}]
    adapter, output = _stop_publication_before_csv_rename(
        tmp_path, scenario, monkeypatch, script
    )
    staged = batch_eval._staged_csv_path(output)
    published = staged.read_bytes()
    if not keep_staged_csv:
        staged.unlink()
    mirror = spend_ledger_path(output)
    mirrored = mirror.read_bytes()
    mirror.unlink()
    ledger = tmp_path / "batches" / f"{WHOLE_SCENARIO_MODEL}.spend.jsonl"
    ledger.unlink()
    marker = output.with_suffix(".batch.json")
    recorded = marker.read_bytes()
    installs = _record_installs(monkeypatch, ledger, mirror, staged, output)

    if transient_mirror:
        # Another writer restores a verified mirror during replay, then removes
        # it while recovery stages the batch ledger, before the final re-check.
        replay_results = adapter.results
        real_staged = batch_eval._staged_batch_file

        def results(batch_id):
            mirror.write_bytes(mirrored)
            yield from replay_results(batch_id)

        @contextmanager
        def stage(path, **kwargs):
            with real_staged(path, **kwargs) as temporary:
                if path == ledger and not kwargs.get("prefix"):
                    assert mirror.read_bytes() == mirrored
                    mirror.unlink()
                yield temporary

        monkeypatch.setattr(adapter, "results", results)
        monkeypatch.setattr(batch_eval, "_staged_batch_file", stage)

    monkeypatch.setattr("policybench.batch_eval.MAX_REPAIR_ROUNDS", 2)
    submissions_before = len(adapter.submissions)
    messages = []
    _, cells, _ = _run_batch_script(
        tmp_path,
        scenario,
        programs,
        script,
        model_id=WHOLE_SCENARIO_MODEL,
        adapter=adapter,
        log=messages.append,
    )

    # Each copy arrives by rename: both ledger copies first, the CSV last.
    assert installs == [ledger, mirror, staged, output]
    # The replayed ledger reproduces spend_mirror_sha256, so it stands in for
    # both copies.
    assert mirror.read_bytes() == mirrored
    assert ledger.exists()
    assert ledger.read_bytes() == mirrored
    assert output.read_bytes() == published
    assert marker.read_bytes() == recorded
    assert len(adapter.submissions) == submissions_before
    assert cells == {"eitc": (5.0, "A. value = 5"), "snap": (None, None)}
    assert (
        f"[{WHOLE_SCENARIO_MODEL}] restored missing or damaged spend mirror "
        "from a replay that matched the recorded checksum"
    ) in messages
    assert (
        f"[{WHOLE_SCENARIO_MODEL}] recreated missing batch spend ledger from "
        "bytes that match the recorded checksum"
    ) in messages

    # With the batch ledger back, a later loss of the mirror needs no replay.
    mirror.unlink()
    status_calls_before = adapter.status_calls
    messages.clear()
    _, cells, _ = _run_batch_script(
        tmp_path,
        scenario,
        programs,
        script,
        model_id=WHOLE_SCENARIO_MODEL,
        adapter=adapter,
        log=messages.append,
    )

    assert adapter.status_calls == status_calls_before
    assert len(adapter.submissions) == submissions_before
    assert mirror.read_bytes() == mirrored
    assert ledger.read_bytes() == mirrored
    assert output.read_bytes() == published
    assert marker.read_bytes() == recorded
    assert cells == {"eitc": (5.0, "A. value = 5"), "snap": (None, None)}
    assert (
        f"[{WHOLE_SCENARIO_MODEL}] restored missing or damaged spend mirror "
        "from verified batch ledger"
    ) in messages


def test_replay_never_overwrites_an_existing_batch_ledger(
    tmp_path, scenario, monkeypatch
):
    programs = ["eitc", "snap"]
    script = [MISSING, {"eitc": {"value": 5.0, "explanation": "A. value = 5"}}]
    adapter, output = _stop_publication_before_csv_rename(
        tmp_path, scenario, monkeypatch, script
    )
    staged = batch_eval._staged_csv_path(output)
    published = staged.read_bytes()
    staged.unlink()
    mirror = spend_ledger_path(output)
    mirrored = mirror.read_bytes()
    ledger = tmp_path / "batches" / f"{WHOLE_SCENARIO_MODEL}.spend.jsonl"
    # The mirror verifies; the batch ledger exists but no longer matches.
    ledger_bytes = ledger.read_bytes()
    damaged = ledger_bytes[: len(ledger_bytes) // 2]
    ledger.write_bytes(damaged)
    marker = output.with_suffix(".batch.json")
    recorded = marker.read_bytes()

    monkeypatch.setattr("policybench.batch_eval.MAX_REPAIR_ROUNDS", 0)
    submissions_before = len(adapter.submissions)
    _, cells, _ = _run_batch_script(
        tmp_path,
        scenario,
        programs,
        script,
        model_id=WHOLE_SCENARIO_MODEL,
        adapter=adapter,
    )

    assert ledger.read_bytes() == damaged
    assert mirror.read_bytes() == mirrored
    assert output.read_bytes() == published
    assert marker.read_bytes() == recorded
    assert len(adapter.submissions) == submissions_before
    assert cells == {"eitc": (5.0, "A. value = 5"), "snap": (None, None)}


def test_replay_recreates_a_lost_batch_ledger_from_the_verified_mirror(
    tmp_path, scenario, monkeypatch
):
    programs = ["eitc", "snap"]
    script = [MISSING, {"eitc": {"value": 5.0, "explanation": "A. value = 5"}}]
    adapter, output = _stop_publication_before_csv_rename(
        tmp_path, scenario, monkeypatch, script
    )
    staged = batch_eval._staged_csv_path(output)
    published = staged.read_bytes()
    staged.unlink()
    mirror = spend_ledger_path(output)
    # Reserializing the replay records would lose the leading whitespace.
    mirrored = b"".join(
        b" " + line + b"\n" for line in mirror.read_bytes().splitlines()
    )
    mirror.write_bytes(mirrored)
    # The mirror survives and verifies; only the batch ledger is lost.
    ledger = tmp_path / "batches" / f"{WHOLE_SCENARIO_MODEL}.spend.jsonl"
    ledger.unlink()
    marker = output.with_suffix(".batch.json")
    record = json.loads(marker.read_text(encoding="utf-8"))
    record["spend_mirror_sha256"] = hashlib.sha256(mirrored).hexdigest()
    marker.write_text(json.dumps(record), encoding="utf-8")
    recorded = marker.read_bytes()
    installs = _record_installs(monkeypatch, ledger, mirror, staged, output)

    monkeypatch.setattr("policybench.batch_eval.MAX_REPAIR_ROUNDS", 0)
    submissions_before = len(adapter.submissions)
    messages = []
    _, cells, _ = _run_batch_script(
        tmp_path,
        scenario,
        programs,
        script,
        model_id=WHOLE_SCENARIO_MODEL,
        adapter=adapter,
        log=messages.append,
    )

    # The batch ledger arrives by rename before the CSV; the mirror is kept.
    assert installs == [ledger, staged, output]
    assert ledger.read_bytes() == mirrored
    assert mirror.read_bytes() == mirrored
    assert output.read_bytes() == published
    assert marker.read_bytes() == recorded
    assert len(adapter.submissions) == submissions_before
    assert cells == {"eitc": (5.0, "A. value = 5"), "snap": (None, None)}
    assert (
        f"[{WHOLE_SCENARIO_MODEL}] recreated missing batch spend ledger from "
        "bytes that match the recorded checksum"
    ) in messages
    assert _temporary_files(tmp_path) == []


@pytest.mark.parametrize("batch_ledger", ["kept", "lost"])
def test_replay_refuses_csv_and_mirror_published_while_it_polls(
    tmp_path, scenario, monkeypatch, batch_ledger
):
    programs = ["eitc", "snap"]
    script = [MISSING, {"eitc": {"value": 5.0, "explanation": "A. value = 5"}}]
    adapter, output = _stop_publication_before_csv_rename(
        tmp_path, scenario, monkeypatch, script
    )
    batch_eval._staged_csv_path(output).unlink()
    mirror = spend_ledger_path(output)
    ledger = tmp_path / "batches" / f"{WHOLE_SCENARIO_MODEL}.spend.jsonl"
    ledger_bytes = ledger.read_bytes()
    if batch_ledger == "lost":
        # The mirror verifies when replay starts, so recovery stages a new
        # batch ledger from it; the refusal must discard that copy.
        ledger.unlink()
    marker = output.with_suffix(".batch.json")
    recorded = marker.read_bytes()

    # eval-no-tools-chunked does not take the batch lock, so it can publish
    # the same model's CSV and mirror while replay polls the saved rounds.
    chunked_csv = b"model,scenario_id,variable,prediction\nchunked,s1,eitc,1.0\n"
    chunked_mirror = b'{"call_key":"chunked","status":"ok"}\n'
    replay_results = adapter.results

    def results(batch_id):
        if not output.exists():
            output.write_bytes(chunked_csv)
            mirror.write_bytes(chunked_mirror)
        yield from replay_results(batch_id)

    monkeypatch.setattr(adapter, "results", results)
    monkeypatch.setattr("policybench.batch_eval.MAX_REPAIR_ROUNDS", 0)
    submissions_before = len(adapter.submissions)
    with pytest.raises(
        ValueError,
        match=(
            r"concurrent publication while replay polled "
            rf"\({WHOLE_SCENARIO_MODEL}\.csv appeared, "
            rf"{WHOLE_SCENARIO_MODEL}\.csv\.spend\.jsonl changed\)"
        ),
    ):
        _run_batch_script(
            tmp_path,
            scenario,
            programs,
            script,
            model_id=WHOLE_SCENARIO_MODEL,
            adapter=adapter,
        )

    assert output.read_bytes() == chunked_csv
    assert mirror.read_bytes() == chunked_mirror
    assert sorted(path.name for path in output.parent.iterdir()) == sorted(
        [output.name, mirror.name, marker.name]
    )
    assert marker.read_bytes() == recorded
    if batch_ledger == "kept":
        assert ledger.read_bytes() == ledger_bytes
    else:
        assert not ledger.exists()
    assert _temporary_files(tmp_path) == []
    assert len(adapter.submissions) == submissions_before


def test_replay_refuses_a_mirror_deleted_while_it_polls(
    tmp_path, scenario, monkeypatch
):
    programs = ["eitc", "snap"]
    script = [MISSING, {"eitc": {"value": 5.0, "explanation": "A. value = 5"}}]
    adapter, output = _stop_publication_before_csv_rename(
        tmp_path, scenario, monkeypatch, script
    )
    batch_eval._staged_csv_path(output).unlink()
    mirror = spend_ledger_path(output)
    ledger = tmp_path / "batches" / f"{WHOLE_SCENARIO_MODEL}.spend.jsonl"
    ledger_bytes = ledger.read_bytes()
    marker = output.with_suffix(".batch.json")
    recorded = marker.read_bytes()
    replay_results = adapter.results

    def results(batch_id):
        mirror.unlink(missing_ok=True)
        yield from replay_results(batch_id)

    monkeypatch.setattr(adapter, "results", results)
    monkeypatch.setattr("policybench.batch_eval.MAX_REPAIR_ROUNDS", 0)
    submissions_before = len(adapter.submissions)
    refusal = None
    try:
        _run_batch_script(
            tmp_path,
            scenario,
            programs,
            script,
            model_id=WHOLE_SCENARIO_MODEL,
            adapter=adapter,
        )
    except ValueError as error:
        refusal = str(error)

    # File state first: a re-check that missed the deletion would restore the
    # mirror, install the CSV and return normally.
    assert not mirror.exists()
    assert not output.exists()
    assert sorted(path.name for path in output.parent.iterdir()) == [marker.name]
    assert ledger.read_bytes() == ledger_bytes
    assert marker.read_bytes() == recorded
    assert _temporary_files(tmp_path) == []
    assert len(adapter.submissions) == submissions_before
    assert refusal is not None
    assert (
        "concurrent publication while replay polled "
        f"({WHOLE_SCENARIO_MODEL}.csv.spend.jsonl disappeared)"
    ) in refusal


def test_replay_refuses_mirror_written_while_unverifiable_replay_polls(
    tmp_path, scenario, monkeypatch
):
    programs = ["eitc", "snap"]
    script = [MISSING, {"eitc": {"value": 5.0, "explanation": "A. value = 5"}}]
    adapter, output = _stop_publication_before_csv_rename(
        tmp_path, scenario, monkeypatch, script
    )
    batch_eval._staged_csv_path(output).unlink()
    mirror = spend_ledger_path(output)
    mirror.unlink()
    ledger = tmp_path / "batches" / f"{WHOLE_SCENARIO_MODEL}.spend.jsonl"
    # Neither ledger copy survives, and replay rebuilds the same records but
    # cannot reproduce these noncanonical recorded bytes.
    source = b"".join(b" " + line + b"\n" for line in ledger.read_bytes().splitlines())
    ledger.unlink()
    marker = output.with_suffix(".batch.json")
    record = json.loads(marker.read_text(encoding="utf-8"))
    record["spend_mirror_sha256"] = hashlib.sha256(source).hexdigest()
    marker.write_text(json.dumps(record), encoding="utf-8")
    recorded = marker.read_bytes()

    # Another writer puts the recorded bytes at the mirror path while replay
    # polls, so the mirror verifies at the output checks although recovery
    # holds no verified bytes of its own.
    replay_results = adapter.results

    def results(batch_id):
        if not mirror.exists():
            mirror.write_bytes(source)
        yield from replay_results(batch_id)

    monkeypatch.setattr(adapter, "results", results)
    monkeypatch.setattr("policybench.batch_eval.MAX_REPAIR_ROUNDS", 0)
    submissions_before = len(adapter.submissions)
    with pytest.raises(
        ValueError,
        match=(
            r"concurrent publication while replay polled "
            rf"\({WHOLE_SCENARIO_MODEL}\.csv\.spend\.jsonl appeared\)"
        ),
    ):
        _run_batch_script(
            tmp_path,
            scenario,
            programs,
            script,
            model_id=WHOLE_SCENARIO_MODEL,
            adapter=adapter,
        )

    assert mirror.read_bytes() == source
    assert not ledger.exists()
    assert sorted(path.name for path in output.parent.iterdir()) == sorted(
        [mirror.name, marker.name]
    )
    assert marker.read_bytes() == recorded
    assert _temporary_files(tmp_path) == []
    assert len(adapter.submissions) == submissions_before


def test_replay_refuses_a_csv_published_before_it_starts(
    tmp_path, scenario, monkeypatch
):
    programs = ["eitc", "snap"]
    script = [MISSING, {"eitc": {"value": 5.0, "explanation": "A. value = 5"}}]
    adapter, output = _stop_publication_before_csv_rename(
        tmp_path, scenario, monkeypatch, script
    )
    batch_eval._staged_csv_path(output).unlink()
    mirror = spend_ledger_path(output)
    ledger = tmp_path / "batches" / f"{WHOLE_SCENARIO_MODEL}.spend.jsonl"
    ledger_bytes = ledger.read_bytes()
    marker = output.with_suffix(".batch.json")
    recorded = marker.read_bytes()

    # eval-no-tools-chunked skips the batch lock, so it can publish after the
    # completion check finds no CSV and before recovery starts.
    chunked_csv = b"model,scenario_id,variable,prediction\nchunked,s1,eitc,1.0\n"
    chunked_mirror = b'{"call_key":"chunked","status":"ok"}\n'
    real_validate = batch_eval._validate_identity_if_present

    def validate_then_publish(*args, **kwargs):
        persisted = real_validate(*args, **kwargs)
        output.write_bytes(chunked_csv)
        mirror.write_bytes(chunked_mirror)
        return persisted

    monkeypatch.setattr(
        batch_eval, "_validate_identity_if_present", validate_then_publish
    )
    monkeypatch.setattr("policybench.batch_eval.MAX_REPAIR_ROUNDS", 0)
    submissions_before = len(adapter.submissions)
    status_calls_before = adapter.status_calls
    with pytest.raises(
        ValueError,
        match=(
            rf"{WHOLE_SCENARIO_MODEL}\.csv appeared after this run found it "
            r"missing, so it was published without taking the batch lock"
        ),
    ):
        _run_batch_script(
            tmp_path,
            scenario,
            programs,
            script,
            model_id=WHOLE_SCENARIO_MODEL,
            adapter=adapter,
        )

    assert output.read_bytes() == chunked_csv
    assert mirror.read_bytes() == chunked_mirror
    assert sorted(path.name for path in output.parent.iterdir()) == sorted(
        [output.name, mirror.name, marker.name]
    )
    assert marker.read_bytes() == recorded
    assert ledger.read_bytes() == ledger_bytes
    assert _temporary_files(tmp_path) == []
    # Refused before replay: nothing polled, nothing submitted.
    assert adapter.status_calls == status_calls_before
    assert len(adapter.submissions) == submissions_before


def test_replay_runs_only_the_renames_after_the_recheck(
    tmp_path, scenario, monkeypatch
):
    """After its last read of the destinations, recovery only renames."""
    programs = ["eitc", "snap"]
    script = [MISSING, {"eitc": {"value": 5.0, "explanation": "A. value = 5"}}]
    adapter, output = _stop_publication_before_csv_rename(
        tmp_path, scenario, monkeypatch, script
    )
    staged = batch_eval._staged_csv_path(output)
    published = staged.read_bytes()
    staged.unlink()
    mirror = spend_ledger_path(output)
    mirror.unlink()
    ledger = tmp_path / "batches" / f"{WHOLE_SCENARIO_MODEL}.spend.jsonl"
    ledger.unlink()

    events = []
    real_replace = batch_eval.os.replace
    real_sha = batch_eval._sha256_or_none
    real_staged = batch_eval._staged_batch_file
    real_write = Path.write_bytes

    def recording_write(path, data):
        events.append(("write", path))
        return real_write(path, data)

    def recording_replace(src, dst):
        events.append(("replace", Path(dst)))
        return real_replace(src, dst)

    def recording_sha(path):
        events.append(("read", Path(path)))
        return real_sha(path)

    @contextmanager
    def recording_staged(path, **kwargs):
        events.append(("stage", Path(path)))
        with real_staged(path, **kwargs) as temporary:
            yield temporary

    monkeypatch.setattr(Path, "write_bytes", recording_write)
    monkeypatch.setattr(batch_eval.os, "replace", recording_replace)
    monkeypatch.setattr(batch_eval, "_sha256_or_none", recording_sha)
    monkeypatch.setattr(batch_eval, "_staged_batch_file", recording_staged)
    monkeypatch.setattr("policybench.batch_eval.MAX_REPAIR_ROUNDS", 2)
    _run_batch_script(
        tmp_path,
        scenario,
        programs,
        script,
        model_id=WHOLE_SCENARIO_MODEL,
        adapter=adapter,
        log=lambda message: events.append(("log", message)),
    )

    last_read = max(i for i, event in enumerate(events) if event[0] == "read")
    assert events[last_read + 1 : last_read + 5] == [
        ("replace", ledger),
        ("replace", mirror),
        ("replace", staged),
        ("replace", output),
    ]
    assert output.read_bytes() == published


def test_replay_fits_a_220_character_model_name(tmp_path, scenario, monkeypatch):
    # Every name recovery writes must fit a 255-byte filename limit, including
    # the temporary suffix that each upsert adds to the disposable ledger.
    model_name = "m" * 220
    programs = ["eitc", "snap"]
    script = [MISSING, {"eitc": {"value": 5.0, "explanation": "A. value = 5"}}]
    adapter, output = _stop_publication_before_csv_rename(
        tmp_path, scenario, monkeypatch, script, model_name=model_name
    )
    staged = batch_eval._staged_csv_path(output)
    published = staged.read_bytes()
    staged.unlink()
    batches = tmp_path / "batches"
    ledger_bytes = (batches / f"{model_name}.spend.jsonl").read_bytes()

    monkeypatch.setattr("policybench.batch_eval.MAX_REPAIR_ROUNDS", 0)
    submissions_before = len(adapter.submissions)
    _, cells, _ = _run_batch_script(
        tmp_path,
        scenario,
        programs,
        script,
        model_id=WHOLE_SCENARIO_MODEL,
        adapter=adapter,
        model_name=model_name,
    )

    assert output.read_bytes() == published
    assert (batches / f"{model_name}.spend.jsonl").read_bytes() == ledger_bytes
    assert len(adapter.submissions) == submissions_before
    assert cells == {"eitc": (5.0, "A. value = 5"), "snap": (None, None)}
    assert not [path.name for path in batches.iterdir() if path.suffix == ".tmp"]


@pytest.mark.parametrize("keep_staged_csv", [False, True])
def test_replay_refuses_unverifiable_ledger_when_both_copies_are_lost(
    tmp_path, scenario, monkeypatch, keep_staged_csv
):
    programs = ["eitc", "snap"]
    script = [MISSING, {"eitc": {"value": 5.0, "explanation": "A. value = 5"}}]
    adapter, output = _stop_publication_before_csv_rename(
        tmp_path, scenario, monkeypatch, script
    )
    staged = batch_eval._staged_csv_path(output)
    published = staged.read_bytes()
    if not keep_staged_csv:
        staged.unlink()
    mirror = spend_ledger_path(output)
    mirror.unlink()
    ledger = tmp_path / "batches" / f"{WHOLE_SCENARIO_MODEL}.spend.jsonl"
    # The recorded ledger had leading whitespace; replay rebuilds the same
    # records but cannot reproduce its bytes.
    source = b"".join(b" " + line + b"\n" for line in ledger.read_bytes().splitlines())
    ledger.unlink()
    marker = output.with_suffix(".batch.json")
    record = json.loads(marker.read_text(encoding="utf-8"))
    record["spend_mirror_sha256"] = hashlib.sha256(source).hexdigest()
    marker.write_text(json.dumps(record), encoding="utf-8")
    recorded = marker.read_bytes()

    monkeypatch.setattr("policybench.batch_eval.MAX_REPAIR_ROUNDS", 0)
    with pytest.raises(
        ValueError, match="replayed batch CSV.*missing or damaged spend mirror"
    ):
        _run_batch_script(
            tmp_path,
            scenario,
            programs,
            script,
            model_id=WHOLE_SCENARIO_MODEL,
            adapter=adapter,
        )

    assert not mirror.exists()
    assert not ledger.exists()
    expected = {marker}
    if keep_staged_csv:
        expected.add(staged)
        assert staged.read_bytes() == published
    assert set(output.parent.iterdir()) == expected
    assert marker.read_bytes() == recorded


def test_replay_replaces_damaged_mirror_with_verified_bytes(
    tmp_path, scenario, monkeypatch
):
    programs = ["eitc", "snap"]
    script = [MISSING, {"eitc": {"value": 5.0, "explanation": "A. value = 5"}}]
    adapter, output = _stop_publication_before_csv_rename(
        tmp_path, scenario, monkeypatch, script
    )
    staged = batch_eval._staged_csv_path(output)
    published = staged.read_bytes()
    staged.unlink()
    mirror = spend_ledger_path(output)
    mirrored = mirror.read_bytes()
    mirror.write_bytes(mirrored[: len(mirrored) // 2])
    ledger = tmp_path / "batches" / f"{WHOLE_SCENARIO_MODEL}.spend.jsonl"
    ledger_bytes = ledger.read_bytes()
    marker = output.with_suffix(".batch.json")
    recorded = marker.read_bytes()

    monkeypatch.setattr("policybench.batch_eval.MAX_REPAIR_ROUNDS", 0)
    submissions_before = len(adapter.submissions)
    messages = []
    _, cells, _ = _run_batch_script(
        tmp_path,
        scenario,
        programs,
        script,
        model_id=WHOLE_SCENARIO_MODEL,
        adapter=adapter,
        log=messages.append,
    )

    assert mirror.read_bytes() == mirrored
    assert output.read_bytes() == published
    assert ledger.read_bytes() == ledger_bytes
    assert marker.read_bytes() == recorded
    assert len(adapter.submissions) == submissions_before
    assert cells == {"eitc": (5.0, "A. value = 5"), "snap": (None, None)}
    assert (
        f"[{WHOLE_SCENARIO_MODEL}] restored missing or damaged spend mirror "
        "from verified batch ledger"
    ) in messages


def test_legacy_run_without_identity_refuses_without_advising_csv_removal(
    tmp_path, scenario
):
    programs = ["eitc"]
    script = [{"eitc": {"value": 5.0, "explanation": "A. value = 5"}}]
    _, _, adapter = _run_batch_script(
        tmp_path, scenario, programs, script, model_id=WHOLE_SCENARIO_MODEL
    )
    output = tmp_path / "by_model" / f"{WHOLE_SCENARIO_MODEL}.csv"
    output.with_suffix(".batch.json").unlink()
    (tmp_path / "batches" / f"{WHOLE_SCENARIO_MODEL}.identity.json").unlink()
    round0 = tmp_path / "batches" / f"{WHOLE_SCENARIO_MODEL}.round0.json"
    legacy_state = json.loads(round0.read_text(encoding="utf-8"))
    legacy_state.pop("provenance", None)
    round0.write_text(json.dumps(legacy_state, indent=2), encoding="utf-8")

    status_calls = adapter.status_calls
    with pytest.raises(ValueError, match="missing batch provenance") as exc:
        _run_batch_script(
            tmp_path,
            scenario,
            programs,
            script,
            model_id=WHOLE_SCENARIO_MODEL,
            adapter=adapter,
        )
    assert "remove the CSV" not in str(exc.value)
    assert adapter.status_calls == status_calls

    # Even if a caller manually removed the CSV, legacy round state without
    # evaluation identity refuses before polling.
    output.unlink()
    with pytest.raises(ValueError, match="missing evaluation identity"):
        _run_batch_script(
            tmp_path,
            scenario,
            programs,
            script,
            model_id=WHOLE_SCENARIO_MODEL,
            adapter=adapter,
        )
    assert adapter.status_calls == status_calls


def test_identity_persisted_after_request_build_and_before_submit(
    tmp_path, scenario, monkeypatch
):
    programs = ["eitc"]
    script = [{"eitc": {"value": 5.0, "explanation": "A. value = 5"}}]
    identity_file = tmp_path / "batches" / f"{WHOLE_SCENARIO_MODEL}.identity.json"

    class RejectingBuildAdapter(ScriptedAdapter):
        def build_request_body(self, scenario, unit, model_id):
            raise ValueError("rejected transport setting")

    with pytest.raises(ValueError, match="rejected transport setting"):
        _run_batch_script(
            tmp_path,
            scenario,
            programs,
            script,
            model_id=WHOLE_SCENARIO_MODEL,
            adapter=RejectingBuildAdapter(script),
        )
    assert not identity_file.exists()

    seen_before_submit = []

    class IdentityCheckingAdapter(ScriptedAdapter):
        def submit(self, requests, model_id):
            seen_before_submit.append(identity_file.exists())
            return super().submit(requests, model_id)

    _run_batch_script(
        tmp_path,
        scenario,
        programs,
        script,
        model_id=WHOLE_SCENARIO_MODEL,
        adapter=IdentityCheckingAdapter(script),
    )
    assert seen_before_submit == [True]

    # Corrupt identity file refuses before polling if CSV is absent.
    (tmp_path / "by_model" / f"{WHOLE_SCENARIO_MODEL}.csv").unlink()
    (tmp_path / "by_model" / f"{WHOLE_SCENARIO_MODEL}.batch.json").unlink()
    identity_file.write_text("{not-json", encoding="utf-8")
    fresh = ScriptedAdapter(script)
    with pytest.raises(ValueError, match="unreadable evaluation identity"):
        _run_batch_script(
            tmp_path,
            scenario,
            programs,
            script,
            model_id=WHOLE_SCENARIO_MODEL,
            adapter=fresh,
        )
    assert fresh.status_calls == 0


def test_fcntl_batch_lock_reports_contention_once(tmp_path, monkeypatch, capsys):
    fcntl = pytest.importorskip("fcntl")
    output = tmp_path / "model.csv"
    flock = fcntl.flock
    with batch_eval.batch_lock_path(output).open("a+b") as holder:
        flock(holder, fcntl.LOCK_EX)

        def release_before_blocking(lock, mode):
            if mode == fcntl.LOCK_EX:
                assert capsys.readouterr().err == "[model] waiting for the batch lock\n"
                flock(holder, fcntl.LOCK_UN)
            return flock(lock, mode)

        monkeypatch.setattr(fcntl, "flock", release_before_blocking)
        with batch_eval._batch_output_lock(output):
            with pytest.raises(BlockingIOError):
                flock(holder, fcntl.LOCK_EX | fcntl.LOCK_NB)
    with batch_eval._batch_output_lock(output):
        pass
    assert capsys.readouterr().err == ""


def test_windows_batch_lock_waits_for_the_same_byte(tmp_path, monkeypatch, capsys):
    attempts = []
    waits = []

    def locking(fd, mode, size):
        assert batch_eval.os.lseek(fd, 0, 1) == 0
        assert size == 1
        attempts.append(mode)
        if len(attempts) <= 12:
            raise OSError(errno.EACCES, "lock held")

    fake = SimpleNamespace(LK_LOCK=1, LK_NBLCK=2, LK_UNLCK=0, locking=locking)
    monkeypatch.setattr(batch_eval, "fcntl", None)
    monkeypatch.setattr(batch_eval, "msvcrt", fake)
    monkeypatch.setattr(batch_eval.time, "sleep", waits.append)
    with batch_eval._batch_output_lock(tmp_path / "model.csv"):
        assert attempts == [fake.LK_NBLCK] * 13
        assert waits == [1] * 12
    assert attempts == [fake.LK_NBLCK] * 13 + [fake.LK_UNLCK]
    assert capsys.readouterr().err == "[model] waiting for the batch lock\n"

    def broken_lock(fd, mode, size):
        if len(waits) > 12:
            pytest.fail("retried an unexpected lock error")
        raise OSError(errno.EBADF, "bad descriptor")

    fake.locking = broken_lock
    with pytest.raises(OSError, match="bad descriptor"):
        with batch_eval._batch_output_lock(tmp_path / "model.csv"):
            pytest.fail("entered without the lock")
    assert capsys.readouterr().err == ""


def test_run_batch_eval_holds_model_lock_during_rounds_and_publication(
    tmp_path, scenario
):
    fcntl = pytest.importorskip("fcntl")
    lock_file = tmp_path / "batches" / f".{WHOLE_SCENARIO_MODEL}.lock"
    probed = []

    def assert_locked(phase: str):
        with lock_file.open("rb") as lock:
            with pytest.raises(BlockingIOError):
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        probed.append(phase)

    class LockProbingAdapter(ScriptedAdapter):
        def submit(self, requests, model_id):
            assert_locked("submit")
            return super().submit(requests, model_id)

        def status(self, batch_id):
            assert_locked("status")
            return super().status(batch_id)

        def results(self, batch_id):
            assert_locked("results")
            return super().results(batch_id)

    script = [{"eitc": {"value": 5.0, "explanation": "A. value = 5"}}]
    _run_batch_script(
        tmp_path,
        scenario,
        ["eitc"],
        script,
        model_id=WHOLE_SCENARIO_MODEL,
        adapter=LockProbingAdapter(script),
    )
    assert probed == ["submit", "status", "results"]


@pytest.mark.parametrize("damage", ["missing", "truncated"])
def test_completed_batch_restores_spend_mirror_keeping_repairs(
    tmp_path, scenario, monkeypatch, damage
):
    programs = ["eitc", "snap"]
    script = [MISSING, {"eitc": {"value": 5.0, "explanation": "A. value = 5"}}]
    monkeypatch.setattr("policybench.batch_eval.MAX_REPAIR_ROUNDS", 1)
    _, cells, adapter = _run_batch_script(
        tmp_path, scenario, programs, script, model_id=WHOLE_SCENARIO_MODEL
    )
    output = tmp_path / "by_model" / f"{WHOLE_SCENARIO_MODEL}.csv"
    mirror = spend_ledger_path(output)
    published_csv = output.read_bytes()
    # Leading whitespace is valid JSONL but would be lost on reserialization.
    published_mirror = b"".join(
        b" " + line + b"\n" for line in mirror.read_bytes().splitlines()
    )
    ledger = tmp_path / "batches" / f"{WHOLE_SCENARIO_MODEL}.spend.jsonl"
    ledger.write_bytes(published_mirror)
    assert read_spend_ledger(ledger) == read_spend_ledger(mirror)
    mirror.write_bytes(published_mirror)
    provenance_path = output.with_suffix(".batch.json")
    provenance = json.loads(provenance_path.read_text(encoding="utf-8"))
    provenance["spend_mirror_sha256"] = hashlib.sha256(published_mirror).hexdigest()
    provenance_path.write_text(json.dumps(provenance), encoding="utf-8")
    if damage == "missing":
        mirror.unlink()
    else:
        mirror.write_bytes(published_mirror[: len(published_mirror) // 2])

    status_calls = adapter.status_calls
    monkeypatch.setattr("policybench.batch_eval.MAX_REPAIR_ROUNDS", 0)
    _, rerun_cells, _ = _run_batch_script(
        tmp_path,
        scenario,
        programs,
        script,
        model_id=WHOLE_SCENARIO_MODEL,
        adapter=adapter,
    )
    assert rerun_cells == cells
    assert output.read_bytes() == published_csv
    assert mirror.read_bytes() == published_mirror
    assert adapter.status_calls == status_calls


def test_completed_batch_refuses_changed_chunk_override(
    tmp_path, scenario, monkeypatch
):
    programs = ["eitc", "snap"]
    script = [
        {
            "eitc": {"value": 5.0, "explanation": "A. value = 5"},
            "snap": {"value": 10.0, "explanation": "B. value = 10"},
        }
    ]
    monkeypatch.setenv("POLICYBENCH_CHUNK_OVERRIDE", "none")
    _, _, adapter = _run_batch_script(
        tmp_path, scenario, programs, script, model_id=CHUNKED_MODEL
    )
    monkeypatch.delenv("POLICYBENCH_CHUNK_OVERRIDE")
    status_calls = adapter.status_calls
    with pytest.raises(ValueError, match="request_settings") as exc:
        _run_batch_script(
            tmp_path,
            scenario,
            programs,
            script,
            model_id=CHUNKED_MODEL,
            adapter=adapter,
        )
    assert "Use a new --output-dir" in str(exc.value)
    assert "remove the CSV" not in str(exc.value)
    assert adapter.status_calls == status_calls


def test_repeated_result_entries_are_merged_once(tmp_path, scenario, repair_rounds):
    """A provider repeating a request's entry (even as an error) neither
    doubles its usage nor pins the repeat's error on the completed cell."""

    class RepeatingAdapter(ScriptedAdapter):
        def results(self, batch_id):
            for result in super().results(batch_id):
                yield result
                yield result
                yield NormalizedResult(custom_id=result.custom_id, error="dup")

    script = [{"eitc": {"value": 5.0, "explanation": "A. value = 5"}}, ERROR, ERROR]
    frame, cells, adapter = _run_batch_script(
        tmp_path,
        scenario,
        ["eitc"],
        script,
        model_id=WHOLE_SCENARIO_MODEL,
        adapter=RepeatingAdapter(script),
    )

    assert cells == {"eitc": (5.0, "A. value = 5")}
    assert adapter.requested_rounds() == [["eitc"]]
    (row,) = frame.to_dict("records")
    assert pd.isna(row["error"])
    assert row["prompt_tokens"] == 10.0
    # The ledger keeps the first entry too, so the cell's cost is not lost to
    # a trailing errored repeat.
    ledger = read_spend_ledger(
        tmp_path / "batches" / f"{WHOLE_SCENARIO_MODEL}.spend.jsonl"
    )
    assert [record["status"] for record in ledger] == ["ok"]
    assert ledger[0]["prompt_tokens"] == 10
    assert row["total_cost_usd"] == pytest.approx(ledger[0]["total_cost_usd"])


def test_repair_fills_only_missing_cells_like_sync(tmp_path, scenario, repair_rounds):
    """A disagreeing repair fills the missing explanation but not the value."""
    script = [
        {"eitc": {"value": 123.0, "explanation": "No terminal value."}},
        {"eitc": {"value": 999.0, "explanation": "Recomputed. value = 999"}},
        ERROR,
    ]
    frame, cells, adapter = _run_batch_script(
        tmp_path, scenario, ["eitc"], script, model_id=WHOLE_SCENARIO_MODEL
    )

    assert cells == {"eitc": (123.0, "Recomputed. value = 999")}
    assert adapter.requested_rounds() == [["eitc"], ["eitc"]]
    # Usage sums both attempts, costs come from the ledger, and the provider
    # response id is the first attempt's, as in a sync row.
    (row,) = frame.to_dict("records")
    ledger = read_spend_ledger(
        tmp_path / "batches" / f"{WHOLE_SCENARIO_MODEL}.spend.jsonl"
    )
    assert len(ledger) == 2
    assert row["total_tokens"] == 30.0
    assert row["total_cost_usd"] == pytest.approx(
        sum(record["total_cost_usd"] for record in ledger)
    )
    first_custom_id = adapter.submissions[0][0][0]
    assert row["provider_response_id"] == f"batch_1/{first_custom_id}"
    assert len(json.loads(row["raw_response"])["responses"]) == 2
    sync_cells, sync_rounds, sync_result = _run_sync_script(scenario, ["eitc"], script)
    assert sync_cells == cells
    assert sync_rounds == adapter.requested_rounds()
    assert sync_result["repair_disagreements"] == [
        {"variable": "eitc", "field": "prediction", "original": 123.0, "repair": 999.0}
    ]


def test_batch_and_sync_repair_merges_agree_on_scripted_rounds(
    tmp_path, scenario, repair_rounds
):
    """Differential: identical scripted responses, identical final cells and
    repair requests. A round that fails is followed only by failing rounds,
    since sync stops repairing the (unchunked) scenario at its first failed
    request while batch runs its remaining rounds, which then fail too.
    Responses are never length-truncated, so sync's budget escalation, which
    batch lacks, does not apply."""
    assert _required_explanation_chunk_size(WHOLE_SCENARIO_MODEL, True) is None
    programs = ["eitc", "snap"]
    variables = expand_programs_for_scenario(programs, scenario)
    rng = random.Random(20260928)
    for case in range(150):
        first_failure = rng.choice([None, None, 1, 2])
        script = [
            ERROR
            if first_failure is not None and round_index >= first_failure
            else _random_round(rng, variables, round_index)
            for round_index in range(repair_rounds)
        ]
        _, batch_cells, adapter = _run_batch_script(
            tmp_path / f"case{case}",
            scenario,
            programs,
            script,
            model_id=WHOLE_SCENARIO_MODEL,
        )
        sync_cells, sync_rounds, _ = _run_sync_script(scenario, variables, script)
        expected_cells, expected_rounds = _reference_cells(
            variables, script, repair_rounds
        )
        assert batch_cells == sync_cells == expected_cells, (case, script)
        batch_rounds = adapter.requested_rounds()
        assert sync_rounds == batch_rounds[: len(sync_rounds)], (case, script)
        assert batch_rounds == expected_rounds, (case, script)


@pytest.mark.parametrize(
    ("model_id", "cases"), [(WHOLE_SCENARIO_MODEL, 60), (CHUNKED_MODEL, 15)]
)
def test_batch_repair_matches_first_value_oracle(
    tmp_path, scenario, second_scenario, repair_rounds, model_id, cases
):
    """Property check over random scripts with failures and missing results
    anywhere, whole-scenario and chunked: final cells and each round's repair
    targets match the first-value-wins oracle. A completed rerun returns its
    persisted output, and replaying saved rounds reconstructs the full frame."""
    assert _required_explanation_chunk_size(model_id, True) == (
        None if model_id == WHOLE_SCENARIO_MODEL else 1
    )
    programs = ["eitc", "snap"]
    variables = expand_programs_for_scenario(programs, scenario)
    assert expand_programs_for_scenario(programs, second_scenario) == variables
    rng = random.Random(f"{model_id}-oracle")
    for case in range(cases):
        script = [
            rng.choice([ERROR, MISSING])
            if rng.random() < 0.2
            else _random_round(rng, variables, round_index)
            for round_index in range(repair_rounds)
        ]
        run_dir = tmp_path / f"case{case}"
        adapter = ScriptedAdapter(script)
        run_kwargs = dict(
            scenarios=[scenario, second_scenario],
            programs=programs,
            model_name=model_id,
            model_id=model_id,
            run_dir=run_dir,
            adapter=adapter,
            poll_seconds=0,
            sleep=lambda _s: None,
            log=lambda *_a, **_k: None,
        )
        frame = run_batch_eval(**run_kwargs)
        expected_cells, expected_rounds = _reference_cells(
            variables, script, repair_rounds
        )
        for scenario_id in (scenario.id, second_scenario.id):
            rows = frame[frame["scenario_id"] == scenario_id].to_dict("records")
            cells = {
                row["variable"]: (
                    _cell_value(row["prediction"]),
                    _cell_value(row["explanation"]),
                )
                for row in rows
            }
            assert cells == expected_cells, (case, scenario_id, script)
        assert [sorted(set(r)) for r in adapter.requested_rounds()] == (
            expected_rounds
        ), (case, script)
        # Row usage sums every attempt at each cell, so it adds back up to the
        # per-request usage in the spend ledger.
        ledger = read_spend_ledger(run_dir / "batches" / f"{model_id}.spend.jsonl")
        for column in ("prompt_tokens", "completion_tokens"):
            assert frame[column].fillna(0).sum() == pytest.approx(
                sum(record[column] or 0 for record in ledger)
            ), (case, column)

        output = run_dir / "by_model" / f"{model_id}.csv"
        published = pd.read_csv(output)
        submissions = len(adapter.submissions)
        status_calls = adapter.status_calls
        rerun = run_batch_eval(**run_kwargs)
        assert len(adapter.submissions) == submissions
        assert adapter.status_calls == status_calls
        pd.testing.assert_frame_equal(rerun, published)

        output.unlink()
        output.with_suffix(".batch.json").unlink()
        replayed = run_batch_eval(**run_kwargs)
        assert len(adapter.submissions) == submissions
        assert adapter.status_calls == status_calls + submissions
        pd.testing.assert_frame_equal(replayed, frame)
