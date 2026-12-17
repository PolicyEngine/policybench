"""Exercise the evaluation and onboarding exit paths with synthetic calls only."""

import json
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

import httpx
import litellm
import pandas as pd
import pytest
from hypothesis import given
from hypothesis import strategies as st

from policybench import cache, cli, onboard, scenarios
from policybench import eval_no_tools as ev
from policybench.spend_ledger import read_spend_ledger, spend_ledger_path


def answer(value):
    outputs = {} if value is None else {"income_tax": {"value": value}}
    fn = SimpleNamespace(
        name="submit_outputs", arguments=json.dumps({"outputs": outputs})
    )
    message = SimpleNamespace(content=None, tool_calls=[SimpleNamespace(function=fn)])
    return SimpleNamespace(
        choices=[SimpleNamespace(message=message, finish_reason="stop")],
        usage=litellm.Usage(prompt_tokens=10, completion_tokens=2, total_tokens=12),
    )


@pytest.fixture(params=[False, True], ids=["batch", "single-output"])
def evaluation(request, monkeypatch, simple_single_scenario, tmp_path):
    output = tmp_path / "predictions.csv"
    provider = Mock()
    monkeypatch.setattr(ev, "_run_request_with_wall_timeout", provider)
    monkeypatch.setattr(ev, "resolve_policyengine_bundles", lambda *a, **kw: {})
    monkeypatch.setattr(ev, "MAX_REPAIR_ROUNDS", 1)
    monkeypatch.setattr(cache, "enable_cache", lambda: None)
    monkeypatch.setattr(
        cli, "_load_eval_scenarios", lambda args: [simple_single_scenario]
    )
    monkeypatch.setattr(cli, "get_programs", lambda *args: ["income_tax"])
    monkeypatch.setattr(cli, "MODELS", {"fake": "claude-opus-4-6"})
    argv = ["policybench", "eval-no-tools", "--no-explanations", "-o", str(output)]
    if request.param:
        argv.append("--single-output")
    monkeypatch.setattr(sys, "argv", argv)
    return provider, output


@pytest.mark.parametrize(
    "failure",
    [
        litellm.AuthenticationError,
        litellm.PermissionDeniedError,
        litellm.BadRequestError,
    ],
)
def test_fatal_repair_exits_without_worker_csv_and_resume_retries(
    evaluation, monkeypatch, failure, capsys
):
    provider, output = evaluation
    monkeypatch.setattr(ev, "_format_error", lambda error: "redacted")
    kwargs = {}
    if failure is litellm.PermissionDeniedError:
        kwargs["response"] = httpx.Response(
            403, request=httpx.Request("POST", "https://example.invalid")
        )
    provider.side_effect = [
        answer(None),
        failure(message="failed", llm_provider="fake", model="fake", **kwargs),
        answer(42),
    ]
    with pytest.raises(SystemExit) as stopped:
        cli.main()
    assert stopped.value.code == 1
    assert "metadata" in capsys.readouterr().out
    assert not output.exists()
    assert Path(f"{output}.meta.json").exists()
    assert len(read_spend_ledger(spend_ledger_path(output))) == 2

    cli.main()
    assert provider.call_count == 3
    assert pd.read_csv(output)["prediction"].tolist() == [42]


def test_quota_stop_preserves_partial_checkpoint(evaluation, monkeypatch, capsys):
    provider, output = evaluation
    monkeypatch.setattr(
        cli, "MODELS", {"first": "claude-opus-4-6", "next": "claude-opus-4-6"}
    )
    provider.side_effect = [
        litellm.RateLimitError(
            message="insufficient_quota", llm_provider="fake", model="fake"
        ),
        answer(42),
    ]
    with pytest.raises(SystemExit) as stopped:
        cli.main()
    assert stopped.value.code == 1
    assert str(output) in capsys.readouterr().out
    assert pd.read_csv(output)["model"].tolist() == ["next"]


@pytest.mark.parametrize("phase", ["initial", "repair", "final"])
def test_ledger_failure_never_becomes_a_miss(evaluation, monkeypatch, phase):
    provider, output = evaluation
    provider.side_effect = (
        [answer(None), answer(42)] if phase == "repair" else [answer(42)]
    )
    # Only the first failing write raises. A second write would succeed.
    fail_at = 1 if phase == "initial" else 2
    writes = Mock(side_effect=[None] * (fail_at - 1) + [OSError("disk full"), None])
    monkeypatch.setattr(ev, "upsert_spend_ledger", writes)
    with pytest.raises(OSError, match="disk full"):
        cli.main()
    assert writes.call_count == fail_at
    assert provider.call_count == (2 if phase == "repair" else 1)
    assert not output.exists()


@pytest.mark.parametrize("save", [False, True])
def test_onboard_abort_after_report(
    monkeypatch, simple_single_scenario, tmp_path, save, capsys
):
    report = onboard.GauntletReport("fake", aborted="request failed")
    monkeypatch.setattr(onboard, "run_gauntlet", lambda *args: report)
    monkeypatch.setattr(
        scenarios, "load_scenarios_from_manifest", lambda path: [simple_single_scenario]
    )
    output = tmp_path / "report.txt"
    argv = [
        "policybench",
        "onboard",
        "--model-id",
        "fake",
        "--scenario-manifest",
        "fake",
    ]
    if save:
        argv.extend(["--report-output", str(output)])
    monkeypatch.setattr(sys, "argv", argv)
    with pytest.raises(SystemExit) as stopped:
        cli.main()
    assert stopped.value.code == 1
    text = capsys.readouterr().out
    assert "ABORTED" in text
    if save:
        assert output.read_text() == onboard.format_report(report)
        assert str(output) in text
    else:
        assert not output.exists()


@given(st.integers(min_value=0, max_value=10**6))
def test_chunked_write_failure_escapes_with_valid_answer(value):
    scenario = scenarios.Scenario(
        id="synthetic",
        state="CA",
        filing_status="single",
        adults=[scenarios.Person(name="adult1", age=35, employment_income=50_000)],
        year=2026,
    )
    persist = Mock(side_effect=OSError("disk full"))
    with (
        patch.object(ev, "_required_explanation_chunk_size", return_value=1),
        patch.object(ev, "_run_request_with_wall_timeout", return_value=answer(value)),
        pytest.raises(OSError, match="disk full"),
    ):
        ev.run_single_no_tools(
            scenario,
            ["income_tax", "federal_refundable_credits"],
            "claude-opus-4-6",
            include_explanations=False,
            _spend_callback=persist,
        )
    persist.assert_called_once()


def test_resume_metadata_replace_failure_preserves_previous_file(monkeypatch, tmp_path):
    output = str(tmp_path / "predictions.csv")
    metadata = Path(f"{output}.meta.json")
    ev._write_resume_metadata(output, {"version": 1})
    previous = metadata.read_bytes()

    def fail_replace(source, target):
        assert target == metadata
        assert source.parent == metadata.parent
        assert json.loads(source.read_text())["version"] == 2
        raise OSError("rename failed")

    monkeypatch.setattr(Path, "replace", fail_replace)
    with pytest.raises(OSError, match="rename failed"):
        ev._write_resume_metadata(output, {"version": 2})
    assert metadata.read_bytes() == previous
    assert list(tmp_path.iterdir()) == [metadata]


@pytest.mark.parametrize("with_output", [False, True])
def test_missing_sidecar_keeps_ledger_and_output(tmp_path, with_output):
    output = tmp_path / "predictions.csv"
    ledger = spend_ledger_path(output)
    ledger.write_text("{}\n")
    if with_output:
        output.write_text("prediction\n42\n")
    with pytest.raises(ValueError, match="Keep both") as error:
        ev._validate_resume_metadata(str(output), {}, [])
    assert str(ledger) in str(error.value)
    assert "fresh" in str(error.value)
    assert ledger.read_text() == "{}\n"
    assert output.exists() == with_output


def test_explanation_repair_propagates_fatal_error_and_prior_spend(
    monkeypatch, simple_single_scenario
):
    monkeypatch.setattr(ev, "MAX_REPAIR_ROUNDS", 0)
    failure = litellm.BadRequestError(
        message="failed", llm_provider="fake", model="fake"
    )
    provider = Mock(side_effect=[answer(42), failure])
    monkeypatch.setattr(ev, "_run_request_with_wall_timeout", provider)
    with pytest.raises(litellm.BadRequestError) as stopped:
        ev.run_single_no_tools(simple_single_scenario, "income_tax", "claude-opus-4-6")
    assert [r["phase"] for r in stopped.value.spend_ledger] == [
        "initial",
        "explanation_repair",
    ]


def test_contract_miss_still_completes(evaluation):
    provider, output = evaluation
    provider.side_effect = [answer(None), answer(None)]
    cli.main()
    row = pd.read_csv(output).iloc[0]
    assert pd.isna(row["prediction"])
    assert "Missing predictions" in row["error"]
    assert not ev.is_infrastructure_error_text(row["error"])
