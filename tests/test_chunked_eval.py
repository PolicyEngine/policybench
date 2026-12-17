"""Tests for chunked no-tools evaluation orchestration."""

from dataclasses import replace
from pathlib import Path

import pandas as pd
import pytest
from hypothesis import given
from hypothesis import strategies as st

from policybench.chunked_eval import (
    chunk_is_complete,
    chunk_scenario_ranges,
    merge_chunks,
    merge_model_outputs,
    run_chunk,
    run_chunk_with_retries,
    run_chunked_eval,
    run_model_chunks,
)
from policybench.scenarios import scenario_manifest
from policybench.spend_ledger import (
    read_spend_ledger,
    spend_ledger_path,
    upsert_spend_ledger,
)


def test_chunk_is_complete_requires_expected_rows(tmp_path):
    path = tmp_path / "chunk.csv"
    pd.DataFrame(
        {
            "model": ["m", "m"],
            "scenario_id": ["s1", "s1"],
            "variable": ["income_tax", "federal_refundable_credits"],
            "prediction": [1.0, 2.0],
            "explanation": ["Wages drive tax.", "Income is too high."],
            "error": [None, None],
        }
    ).to_csv(path, index=False)

    assert chunk_is_complete(path, scenario_program_counts=[2])
    assert not chunk_is_complete(path, scenario_program_counts=[3])


def test_chunk_is_complete_keeps_model_contract_errors_as_benchmark_outcomes(
    tmp_path,
):
    path = tmp_path / "chunk.csv"
    pd.DataFrame(
        {
            "model": ["m", "m"],
            "scenario_id": ["s1", "s1"],
            "variable": ["income_tax", "federal_refundable_credits"],
            "prediction": [1.0, None],
            "explanation": ["Wages drive tax.", "Income is too high."],
            "error": [None, "Missing predictions after repair: foo"],
        }
    ).to_csv(path, index=False)

    assert chunk_is_complete(path, scenario_program_counts=[2])


def test_chunk_is_complete_rejects_provider_errors(tmp_path):
    path = tmp_path / "chunk.csv"
    pd.DataFrame(
        {
            "model": ["m", "m"],
            "scenario_id": ["s1", "s1"],
            "variable": ["income_tax", "federal_refundable_credits"],
            "prediction": [1.0, None],
            "explanation": ["Wages drive tax.", ""],
            "error": [None, "RequestWallTimeoutError: Provider request timed out"],
        }
    ).to_csv(path, index=False)

    assert not chunk_is_complete(path, scenario_program_counts=[2])


def test_chunk_is_complete_keeps_missing_explanations_as_benchmark_outcomes(
    tmp_path,
):
    path = tmp_path / "chunk.csv"
    pd.DataFrame(
        {
            "model": ["m", "m"],
            "scenario_id": ["s1", "s1"],
            "variable": ["income_tax", "federal_refundable_credits"],
            "prediction": [1.0, 2.0],
            "explanation": ["Wages drive tax.", ""],
            "error": [None, None],
        }
    ).to_csv(path, index=False)

    assert chunk_is_complete(path, scenario_program_counts=[2])
    assert chunk_is_complete(
        path,
        scenario_program_counts=[2],
        require_explanations=False,
    )


def test_chunk_is_complete_rejects_missing_prediction_column(tmp_path):
    path = tmp_path / "chunk.csv"
    pd.DataFrame(
        {
            "model": ["m"],
            "scenario_id": ["s1"],
            "variable": ["income_tax"],
            "explanation": ["Wages drive tax."],
            "error": [None],
        }
    ).to_csv(path, index=False)

    assert not chunk_is_complete(path, scenario_program_counts=[1])


def test_chunk_scenario_ranges_builds_stable_paths(tmp_path):
    chunks = chunk_scenario_ranges(
        scenario_count=25,
        chunk_size=10,
        chunk_dir=tmp_path / "chunks",
    )

    assert [(chunk.start, chunk.end, chunk.path.name) for chunk in chunks] == [
        (0, 10, "s0000_0010.csv"),
        (10, 20, "s0010_0020.csv"),
        (20, 25, "s0020_0025.csv"),
    ]


def test_run_chunk_invokes_package_cli(monkeypatch, tmp_path):
    calls = []

    def fake_run(cmd, check):
        calls.append((cmd, check))

    monkeypatch.setattr("policybench.chunked_eval.subprocess.run", fake_run)

    run_chunk(
        country="us",
        model="gpt-5.5",
        program_set="headline",
        scenario_manifest=tmp_path / "scenarios.csv",
        scenario_count=100,
        output=tmp_path / "chunk.csv",
        start=20,
        end=30,
        include_explanations=True,
        single_output=False,
    )

    cmd, check = calls[0]
    assert check is True
    assert cmd[1:4] == ["-m", "policybench.cli", "eval-no-tools"]
    assert "--scenario-start" in cmd
    assert cmd[cmd.index("--scenario-start") + 1] == "20"
    assert "--scenario-end" in cmd
    assert cmd[cmd.index("--scenario-end") + 1] == "30"
    assert "--model" in cmd
    assert cmd[cmd.index("--model") + 1] == "gpt-5.5"
    assert "--no-explanations" not in cmd


def test_run_chunk_adds_ablation_flags(monkeypatch, tmp_path):
    calls = []

    def fake_run(cmd, check):
        calls.append((cmd, check))

    monkeypatch.setattr("policybench.chunked_eval.subprocess.run", fake_run)

    run_chunk(
        country="us",
        model="gpt-5.5",
        program_set="headline",
        scenario_manifest=tmp_path / "scenarios.csv",
        scenario_count=100,
        output=tmp_path / "chunk.csv",
        start=0,
        end=1,
        include_explanations=False,
        single_output=True,
    )

    cmd, _ = calls[0]
    assert "--no-explanations" in cmd
    assert "--single-output" in cmd


def test_run_chunk_with_retries_keeps_row_level_failures(monkeypatch, tmp_path):
    output = tmp_path / "chunk.csv"
    calls = []

    def fake_run_chunk(**kwargs):
        calls.append(kwargs)
        pd.DataFrame(
            {
                "model": ["gpt-5.5"],
                "scenario_id": ["s1"],
                "variable": ["income_tax"],
                "prediction": [None],
                "explanation": [""],
                "error": ["Missing prediction"],
            }
        ).to_csv(output, index=False)

    monkeypatch.setattr("policybench.chunked_eval.run_chunk", fake_run_chunk)

    run_chunk_with_retries(
        country="us",
        model="gpt-5.5",
        program_set="headline",
        scenario_manifest=tmp_path / "scenarios.csv",
        scenario_count=1,
        output=output,
        start=0,
        end=1,
        include_explanations=True,
        single_output=False,
        scenario_program_counts=[1],
        attempts=2,
    )

    assert len(calls) == 1
    assert chunk_is_complete(output, scenario_program_counts=[1])


def test_run_chunk_with_retries_retries_provider_failures(monkeypatch, tmp_path):
    output = tmp_path / "chunk.csv"
    calls = []

    def fake_run_chunk(**kwargs):
        calls.append(kwargs)
        if len(calls) == 1:
            pd.DataFrame(
                {
                    "model": ["gpt-5.5"],
                    "scenario_id": ["s1"],
                    "variable": ["income_tax"],
                    "prediction": [None],
                    "explanation": [""],
                    "error": ["RateLimitError: provider overloaded"],
                }
            ).to_csv(output, index=False)
            return
        pd.DataFrame(
            {
                "model": ["gpt-5.5"],
                "scenario_id": ["s1"],
                "variable": ["income_tax"],
                "prediction": [123.0],
                "explanation": ["Wage income drives tax. value = 123"],
                "error": [None],
            }
        ).to_csv(output, index=False)

    monkeypatch.setattr("policybench.chunked_eval.run_chunk", fake_run_chunk)

    run_chunk_with_retries(
        country="us",
        model="gpt-5.5",
        program_set="headline",
        scenario_manifest=tmp_path / "scenarios.csv",
        scenario_count=1,
        output=output,
        start=0,
        end=1,
        include_explanations=True,
        single_output=False,
        scenario_program_counts=[1],
        attempts=2,
    )

    assert len(calls) == 2
    assert chunk_is_complete(output, scenario_program_counts=[1])


def test_merge_model_outputs_writes_combined_predictions(tmp_path):
    first = tmp_path / "first.csv"
    second = tmp_path / "second.csv"
    pd.DataFrame(
        {
            "model": ["m1"],
            "scenario_id": ["s1"],
            "variable": ["income_tax"],
            "prediction": [1.0],
        }
    ).to_csv(first, index=False)
    pd.DataFrame(
        {
            "model": ["m2"],
            "scenario_id": ["s1"],
            "variable": ["income_tax"],
            "prediction": [2.0],
        }
    ).to_csv(second, index=False)

    output = merge_model_outputs(
        model_output_paths=[first, second],
        output_path=tmp_path / "predictions.csv",
    )

    combined = pd.read_csv(output)
    assert combined["model"].tolist() == ["m1", "m2"]
    assert combined["prediction"].tolist() == [1.0, 2.0]


def test_chunk_and_model_merges_preserve_call_ledgers(tmp_path):
    chunks = [tmp_path / "chunk0.csv", tmp_path / "chunk1.csv"]
    for index, path in enumerate(chunks):
        pd.DataFrame(
            {
                "model": ["m"],
                "scenario_id": [f"s{index}"],
                "variable": ["income_tax"],
                "prediction": [float(index)],
            }
        ).to_csv(path, index=False)
        upsert_spend_ledger(
            spend_ledger_path(path),
            [
                {
                    "call_key": f"sync:{index}",
                    "phase": "repair" if index else "initial",
                    "status": "ok",
                    "total_cost_usd": 0.1,
                }
            ],
        )

    model_output = tmp_path / "by_model" / "m.csv"
    merge_chunks(model="m", chunk_paths=chunks, output_path=model_output)
    model_ledger = read_spend_ledger(spend_ledger_path(model_output))
    assert {record["call_key"] for record in model_ledger} == {"sync:0", "sync:1"}

    upsert_spend_ledger(
        spend_ledger_path(model_output),
        [
            {
                "call_key": "sync:stale",
                "phase": "initial",
                "status": "ok",
                "total_cost_usd": 99.0,
            }
        ],
    )
    merge_chunks(model="m", chunk_paths=chunks, output_path=model_output)
    model_ledger = read_spend_ledger(spend_ledger_path(model_output))
    assert {record["call_key"] for record in model_ledger} == {"sync:0", "sync:1"}

    combined_output = tmp_path / "predictions.csv"
    merge_model_outputs(
        model_output_paths=[model_output],
        output_path=combined_output,
    )
    combined_ledger = read_spend_ledger(spend_ledger_path(combined_output))
    assert combined_ledger == model_ledger


def test_run_chunked_eval_runs_requested_models_and_merges(monkeypatch, tmp_path):
    calls = []

    def fake_run_model_chunks(**kwargs):
        calls.append(kwargs)
        output = Path(kwargs["output_dir"]) / "by_model" / (kwargs["model"] + ".csv")
        output.parent.mkdir(parents=True, exist_ok=True)
        pd.DataFrame(
            {
                "model": [kwargs["model"]],
                "scenario_id": ["s1"],
                "variable": ["income_tax"],
                "prediction": [1.0],
            }
        ).to_csv(output, index=False)
        return output

    monkeypatch.setattr(
        "policybench.chunked_eval.run_model_chunks",
        fake_run_model_chunks,
    )

    output = run_chunked_eval(
        scenario_manifest=tmp_path / "scenarios.csv",
        output_dir=tmp_path / "predictions",
        country="us",
        models=["gpt-5.5", "grok-4.3"],
        program_set="headline",
        chunk_size=10,
        parallel=2,
        model_parallel=1,
        chunk_attempts=1,
        include_explanations=True,
        single_output=False,
    )

    assert [call["model"] for call in calls] == ["gpt-5.5", "grok-4.3"]
    assert output.parent == tmp_path / "predictions" / "cohorts"
    assert not (tmp_path / "predictions" / "predictions.csv").exists()
    assert pd.read_csv(output)["model"].tolist() == ["gpt-5.5", "grok-4.3"]


def test_run_chunked_eval_can_parallelize_models(monkeypatch, tmp_path):
    calls = []

    def fake_run_model_chunks(**kwargs):
        calls.append(kwargs)
        output = Path(kwargs["output_dir"]) / "by_model" / (kwargs["model"] + ".csv")
        output.parent.mkdir(parents=True, exist_ok=True)
        pd.DataFrame(
            {
                "model": [kwargs["model"]],
                "scenario_id": ["s1"],
                "variable": ["income_tax"],
                "prediction": [1.0],
            }
        ).to_csv(output, index=False)
        return output

    monkeypatch.setattr(
        "policybench.chunked_eval.run_model_chunks",
        fake_run_model_chunks,
    )

    output = run_chunked_eval(
        scenario_manifest=tmp_path / "scenarios.csv",
        output_dir=tmp_path / "predictions",
        country="us",
        models=["gpt-5.5", "grok-4.3"],
        program_set="headline",
        chunk_size=10,
        parallel=2,
        model_parallel=2,
        chunk_attempts=3,
        include_explanations=True,
        single_output=False,
    )

    assert sorted(call["model"] for call in calls) == [
        "gpt-5.5",
        "grok-4.3",
    ]
    assert {call["chunk_attempts"] for call in calls} == {3}
    assert output.parent == tmp_path / "predictions" / "cohorts"
    assert not (tmp_path / "predictions" / "predictions.csv").exists()


def test_chunked_cli_requires_model_before_evaluation(monkeypatch, capsys):
    from policybench import cli

    monkeypatch.setattr(
        "policybench.chunked_eval.run_chunked_eval",
        lambda **kw: pytest.fail("unexpected evaluation"),
    )
    monkeypatch.setattr(
        "sys.argv", ["policybench", "eval-no-tools-chunked", "--country", "us"]
    )
    with pytest.raises(SystemExit) as exc:
        cli.main()
    assert exc.value.code == 2
    assert "--model" in capsys.readouterr().err


@pytest.mark.parametrize(
    "contents",
    [
        None,
        "",
        'not json\n{"call_key":"second"}\n',
        '{"model":"other","call_key":"first"}\n',
        '{"model":"m"}\n',
    ],
)
def test_bad_cohort_ledger_preserves_predictions_and_spend(tmp_path, contents):
    source = tmp_path / "m.csv"
    source.write_text("model,scenario_id,variable,prediction\nm,s,x,1\n")
    if contents is not None:
        spend_ledger_path(source).write_text(contents)
    output = tmp_path / "predictions.csv"
    output.write_bytes(b"old rows")
    ledger = spend_ledger_path(output)
    ledger.write_bytes(b'{"call_key":"prior"}\n')
    with pytest.raises(ValueError):
        merge_model_outputs(
            model_output_paths=[source], expected_models=["m"], output_path=output
        )
    assert output.read_bytes() == b"old rows"
    assert ledger.read_bytes() == b'{"call_key":"prior"}\n'


def test_cohort_rolls_back_spend_on_csv_rename_failure(tmp_path, monkeypatch):
    source = tmp_path / "m.csv"
    source.write_text("model,scenario_id,variable,prediction\nm,s,x,1\n")
    upsert_spend_ledger(spend_ledger_path(source), [{"call_key": "new"}])
    output = tmp_path / "predictions.csv"
    output.write_bytes(b"old rows")
    ledger = spend_ledger_path(output)
    ledger.write_bytes(b'{"call_key":"prior"}\n')
    replace = Path.replace

    def fail_csv(self, target):
        if target == output:
            raise OSError("cannot replace CSV")
        return replace(self, target)

    monkeypatch.setattr(Path, "replace", fail_csv)
    with pytest.raises(OSError, match="cannot replace CSV"):
        merge_model_outputs(
            model_output_paths=[source], expected_models=["m"], output_path=output
        )
    assert output.read_bytes() == b"old rows"
    assert ledger.read_bytes() == b'{"call_key":"prior"}\n'


def test_explicit_merge_after_separate_calls_never_runs_models(monkeypatch, tmp_path):
    from policybench import cli

    def fake_run(*, model, **kwargs):
        path = tmp_path / "by_model" / f"{model}.csv"
        path.parent.mkdir(exist_ok=True)
        path.write_text(f"model,scenario_id,variable,prediction\n{model},001,tax,1\n")
        upsert_spend_ledger(spend_ledger_path(path), [{"call_key": model}])
        return path

    monkeypatch.setattr("policybench.chunked_eval.run_model_chunks", fake_run)
    combined = tmp_path / "predictions.csv"
    combined.write_text("previous merge")
    models = ["gpt-5.5", "grok-4.3"]
    for model in models:
        output = run_chunked_eval(
            scenario_manifest=tmp_path / "unused.csv",
            output_dir=tmp_path,
            country="us",
            models=[model],
        )
        assert output == tmp_path / "by_model" / f"{model}.csv"
        assert combined.read_text() == "previous merge"

    def forbidden(**kwargs):
        pytest.fail("merge attempted provider work")

    monkeypatch.setattr("policybench.chunked_eval.run_model_chunks", forbidden)
    monkeypatch.setattr("policybench.chunked_eval.run_chunked_eval", forbidden)
    args = [
        "policybench",
        "merge-model-outputs",
        "-o",
        str(tmp_path),
        "--model",
        models[0],
        "--model",
        models[1],
    ]
    monkeypatch.setattr("sys.argv", args + ["--model", "gpt-5.4-mini"])
    with pytest.raises(SystemExit, match="gpt-5.4-mini"):
        cli.main()
    assert combined.read_text() == "previous merge"
    other = fake_run(model="gpt-5.4-mini")
    other.write_text(other.read_text().replace("001", "002"))
    with pytest.raises(SystemExit, match="different scenario"):
        cli.main()
    assert combined.read_text() == "previous merge"
    monkeypatch.setattr("sys.argv", args)
    cli.main()
    rows = pd.read_csv(combined, dtype=str)
    assert rows.model.tolist() == models
    assert rows.scenario_id.tolist() == ["001", "001"]
    ledger = read_spend_ledger(spend_ledger_path(combined))
    assert {call["call_key"] for call in ledger} == set(models)


@pytest.mark.parametrize("existing", [False, True])
def test_skip_empty_chunks_and_keep_mixed_ranges(
    monkeypatch, tmp_path, simple_single_scenario, family_scenario, existing
):
    from policybench import eval_no_tools

    model = "gpt-5.5"
    programs = ["person_head_start_eligible"]
    scenarios = [
        replace(simple_single_scenario, id=f"single_{i}") for i in range(3)
    ] + [family_scenario]
    manifest = tmp_path / "manifest.csv"
    scenario_manifest(scenarios).to_csv(manifest, index=False)
    monkeypatch.setattr("policybench.chunked_eval.get_programs", lambda *_: programs)
    empty = tmp_path / "chunks" / model / "s0000_0002.csv"
    if existing:
        empty.parent.mkdir(parents=True)
        empty.write_text("\n")
        upsert_spend_ledger(spend_ledger_path(empty), [{"call_key": "stale"}])

    dispatched = []

    def worker(*, start, end, output, **kwargs):
        dispatched.append((start, end))
        output.parent.mkdir(parents=True, exist_ok=True)
        eval_no_tools.run_no_tools_eval(
            scenarios[start:end],
            models={model: eval_no_tools.MODELS[model]},
            programs=programs,
            output_path=str(output),
        )

    def response(_scenario, variables, _model, **kwargs):
        return {"predictions": dict.fromkeys(variables, 1.0), "raw_response": None}

    monkeypatch.setattr(eval_no_tools, "run_single_no_tools", response)
    monkeypatch.setattr("policybench.chunked_eval.run_chunk", worker)
    options = dict(
        scenario_manifest=manifest,
        output_dir=tmp_path,
        country="us",
        model=model,
        chunk_size=2,
        parallel=1,
    )
    output = run_model_chunks(**options)
    assert pd.read_csv(output).scenario_id.tolist() == [family_scenario.id] * 2
    assert not read_spend_ledger(spend_ledger_path(output))
    assert run_model_chunks(**options) == output
    assert dispatched == [(2, 4)]
    assert empty.exists() == existing


def test_reject_empty_chunk_workload_before_dispatch(
    monkeypatch, tmp_path, simple_single_scenario
):
    manifest = tmp_path / "manifest.csv"
    scenario_manifest([simple_single_scenario]).to_csv(manifest, index=False)
    monkeypatch.setattr(
        "policybench.chunked_eval.get_programs",
        lambda *_: ["person_head_start_eligible"],
    )
    monkeypatch.setattr(
        "policybench.chunked_eval.run_chunk", lambda **_: pytest.fail("dispatched")
    )
    with pytest.raises(ValueError, match="No applicable outputs"):
        run_model_chunks(
            scenario_manifest=manifest,
            output_dir=tmp_path,
            country="us",
            model="gpt-5.5",
            parallel=1,
        )


@pytest.mark.parametrize(
    "change",
    [
        "scenario",
        "variable",
        "model",
        "duplicate",
        "sidecar",
        "missing",
        "single_output",
        "partial",
        "ledger_only",
        "wrong_after_dispatch",
        None,
    ],
)
def test_resume_checks_workload_before_dispatch_or_merge(
    monkeypatch, tmp_path, simple_single_scenario, change
):
    from policybench import eval_no_tools

    model = "gpt-5.5"
    scenarios = [simple_single_scenario]
    programs = ["income_tax", "federal_refundable_credits"]
    manifest = tmp_path / "manifest.csv"
    scenario_manifest(scenarios).to_csv(manifest, index=False)
    monkeypatch.setattr("policybench.chunked_eval.get_programs", lambda *_: programs)
    monkeypatch.setattr(
        eval_no_tools, "resolve_policyengine_bundles", lambda *_a, **_k: {}
    )
    path = tmp_path / "chunks" / model / "s0000_0001.csv"
    path.parent.mkdir(parents=True)
    frame = pd.DataFrame(
        {
            "model": model,
            "scenario_id": simple_single_scenario.id,
            "variable": programs[::-1],
            "prediction": [1, 2],
            "explanation": "synthetic",
        }
    )
    if change == "scenario":
        frame.loc[0, "scenario_id"] = "stale"
    elif change == "variable":
        frame.loc[0, "variable"] = "stale"
    elif change == "model":
        frame.loc[0, "model"] = "other"
    elif change == "duplicate":
        frame.loc[0, "variable"] = frame.loc[1, "variable"]
    frame.to_csv(path, index=False)
    metadata = eval_no_tools._build_resume_metadata(
        task="eval_no_tools_batch",
        scenarios=scenarios,
        models={model: eval_no_tools.MODELS[model]},
        programs=programs,
        run_id=None,
        include_explanations=True,
    )
    if change == "sidecar":
        metadata["scenario_hash"] = "different"
    if change != "missing":
        eval_no_tools._write_resume_metadata(str(path), metadata)
    dispatches = []
    if change in {"partial", "wrong_after_dispatch"}:
        frame.iloc[:1].to_csv(path, index=False)
    elif change == "ledger_only":
        path.unlink()
        upsert_spend_ledger(spend_ledger_path(path), [{"call_key": "first"}])

    def worker(**kwargs):
        assert change in {"partial", "ledger_only", "wrong_after_dispatch"}
        assert kwargs["output"] == path
        dispatches.append(path)
        if change == "wrong_after_dispatch":
            frame.loc[0, "variable"] = "unexpected"
        frame.to_csv(path, index=False)

    monkeypatch.setattr("policybench.chunked_eval.run_chunk_with_retries", worker)
    kwargs = dict(
        scenario_manifest=manifest,
        output_dir=tmp_path,
        country="us",
        model=model,
        parallel=1,
        single_output=change == "single_output",
    )
    if change in {None, "partial", "ledger_only"}:
        assert (
            pd.read_csv(run_model_chunks(**kwargs)).variable.tolist() == programs[::-1]
        )
        assert dispatches == ([] if change is None else [path])
    else:
        with pytest.raises(ValueError, match="row keys|metadata|scenario_hash|task"):
            run_model_chunks(**kwargs)
        assert dispatches == ([path] if change == "wrong_after_dispatch" else [])
        assert not (tmp_path / "by_model").exists()


@given(st.permutations(["001", "1", "NA"]), st.sampled_from(["001", "1", "NA"]))
def test_exact_keys_preserve_literal_ids_and_reject_substitution(order, replace):
    from tempfile import TemporaryDirectory

    with TemporaryDirectory() as directory:
        path = Path(directory) / "chunk.csv"
        frame = pd.DataFrame(
            {
                "model": "m",
                "scenario_id": order,
                "variable": "tax",
                "prediction": 1,
                "explanation": "ok",
            }
        )
        expected = {("m", key, "tax") for key in order}
        frame.to_csv(path, index=False)
        assert chunk_is_complete(
            path, scenario_program_counts=[1] * 3, expected_keys=expected
        )
        frame.loc[frame.scenario_id == replace, "scenario_id"] = "other"
        frame.to_csv(path, index=False)
        with pytest.raises(ValueError, match="row keys"):
            chunk_is_complete(
                path, scenario_program_counts=[1] * 3, expected_keys=expected
            )


def test_run_model_chunks_rejects_parallel_claude(tmp_path):
    with pytest.raises(ValueError, match="must run with --parallel 1"):
        run_model_chunks(
            scenario_manifest=tmp_path / "missing.csv",
            output_dir=tmp_path / "predictions",
            country="us",
            model="claude-opus-4.7",
            program_set="headline",
            chunk_size=10,
            parallel=2,
            chunk_attempts=1,
            include_explanations=True,
            single_output=False,
        )


def test_run_chunked_eval_rejects_model_parallel_claude(tmp_path):
    with pytest.raises(ValueError, match="--model-parallel 1"):
        run_chunked_eval(
            scenario_manifest=tmp_path / "missing.csv",
            output_dir=tmp_path / "predictions",
            country="us",
            models=["gpt-5.5", "claude-opus-4.7"],
            program_set="headline",
            chunk_size=10,
            parallel=1,
            model_parallel=2,
            chunk_attempts=1,
            include_explanations=True,
            single_output=False,
        )
