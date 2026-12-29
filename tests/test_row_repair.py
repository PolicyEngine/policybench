import json
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import pandas as pd
import pytest

from policybench import eval_no_tools, row_repair
from policybench.model_cards import MODEL_CARDS, ModelCard
from policybench.row_repair import (
    merge_row_repair_predictions,
    prepare_row_repair_round,
    row_repair_targets,
    run_row_repair_round,
)
from policybench.spend_ledger import read_spend_ledger, spend_ledger_path
from policybench.supervisor import Supervisor


def _source_predictions() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "model": ["model_a", "model_a", "model_b"],
            "scenario_id": ["s1", "s1", "s1"],
            "variable": ["tax", "benefit", "tax"],
            "prediction": [1.0, None, 3.0],
            "explanation": ["Tax. value = 1", None, "Tax. value = 3"],
            "raw_response": [None, None, None],
            "error": [None, "Missing prediction after repair: benefit", None],
        }
    )


def _clean_predictions() -> pd.DataFrame:
    frame = _source_predictions()
    frame["prediction"] = frame["prediction"].fillna(2.0)
    frame["explanation"] = frame["explanation"].fillna("Benefit. value = 2")
    frame["error"] = None
    return frame


def _scenario_manifest() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "scenario_id": ["s1"],
            "country": ["us"],
            "scenario_json": ["{}"],
        }
    )


def test_row_repair_targets_selects_individual_broken_rows() -> None:
    targets = row_repair_targets(_source_predictions())

    assert targets.to_dict("records") == [
        {
            "model": "model_a",
            "scenario_id": "s1",
            "variable": "benefit",
        }
    ]


def test_prepare_row_repair_round_reparses_and_writes_targets(tmp_path: Path) -> None:
    predictions_path = tmp_path / "predictions.csv"
    scenarios_path = tmp_path / "scenarios.csv"
    _source_predictions().to_csv(predictions_path, index=False)
    _scenario_manifest().to_csv(scenarios_path, index=False)

    preparation = prepare_row_repair_round(
        source_predictions=predictions_path,
        scenario_manifest=scenarios_path,
        output_dir=tmp_path / "repair",
        country="us",
    )

    assert preparation.target_rows.to_dict("records") == [
        {
            "model": "model_a",
            "scenario_id": "s1",
            "variable": "benefit",
        }
    ]
    assert preparation.target_rows_path.exists()
    assert preparation.reparsed_source_predictions.exists()


def test_prepare_row_repair_round_preserves_source_without_merge_name_collision(
    tmp_path: Path,
) -> None:
    predictions_path = tmp_path / "merged_predictions.csv.gz"
    scenarios_path = tmp_path / "scenarios.csv"
    _source_predictions().to_csv(predictions_path, index=False)
    _scenario_manifest().to_csv(scenarios_path, index=False)

    preparation = prepare_row_repair_round(
        source_predictions=predictions_path,
        scenario_manifest=scenarios_path,
        output_dir=tmp_path / "repair",
        country="us",
    )
    outputs = merge_row_repair_predictions(
        source_predictions=preparation.reparsed_source_predictions,
        repair_predictions=tmp_path / "does_not_exist.csv",
        output_dir=preparation.output_dir,
    )

    assert preparation.source_predictions_copy.name == "source_predictions.csv.gz"
    assert preparation.source_predictions_copy.exists()
    assert outputs["merged_predictions"].name == "merged_predictions.csv.gz"
    assert preparation.source_predictions_copy != outputs["merged_predictions"]


def test_merge_row_repair_predictions_replaces_only_valid_rows(
    tmp_path: Path,
) -> None:
    source_path = tmp_path / "source.csv"
    repair_path = tmp_path / "repair.csv"
    source = _source_predictions().astype({"prediction": object})
    # A hair over $1 from $100. The merge writes this row out again.
    source.loc[0, "prediction"] = "101.00000000000001"
    source.to_csv(source_path, index=False)
    pd.DataFrame(
        {
            "country": ["us", "us"],
            "attempt": [1, 1],
            "model": ["model_a", "model_b"],
            "scenario_id": ["s1", "s1"],
            "variable": ["benefit", "tax"],
            "prediction": [22.0, None],
            "explanation": ["Repair benefit. value = 22", ""],
            "raw_response": ["raw", "raw"],
            "error": [None, "Missing prediction after repair: tax"],
        }
    ).to_csv(repair_path, index=False)

    outputs = merge_row_repair_predictions(
        source_predictions=source_path,
        repair_predictions=repair_path,
        output_dir=tmp_path / "merged",
    )

    written = pd.read_csv(outputs["merged_predictions"], dtype=str)
    assert "101.00000000000001" in set(written["prediction"])
    merged = pd.read_csv(outputs["merged_predictions"])
    repaired = merged[
        (merged["model"] == "model_a") & (merged["variable"] == "benefit")
    ].iloc[0]
    untouched = merged[
        (merged["model"] == "model_b") & (merged["variable"] == "tax")
    ].iloc[0]
    assert repaired["prediction"] == 22.0
    assert repaired["explanation"] == "Repair benefit. value = 22"
    assert untouched["prediction"] == 3.0
    assert untouched["explanation"] == "Tax. value = 3"
    rejected = pd.read_csv(outputs["rejected_row_repair_rows"])
    assert rejected.empty


def test_run_row_repair_round_with_no_targets_writes_merged_copy(
    tmp_path: Path,
) -> None:
    predictions_path = tmp_path / "predictions.csv"
    scenarios_path = tmp_path / "scenarios.csv"
    clean_predictions = _clean_predictions()
    clean_predictions.to_csv(predictions_path, index=False)
    _scenario_manifest().to_csv(scenarios_path, index=False)

    outputs = run_row_repair_round(
        country="us",
        source_predictions=predictions_path,
        scenario_manifest=scenarios_path,
        output_dir=tmp_path / "repair",
    )

    merged = pd.read_csv(outputs["merged_predictions"])
    sort_columns = ["model", "scenario_id", "variable"]
    expected = (
        pd.read_csv(predictions_path).sort_values(sort_columns).reset_index(drop=True)
    )
    pd.testing.assert_frame_equal(
        merged.drop(columns=["error"]),
        expected.drop(columns=["error"]),
        check_dtype=False,
    )
    assert merged["error"].isna().all()


@pytest.fixture
def repair_inputs(tmp_path, monkeypatch):
    """Two broken rows and a fake routed model."""
    model_id = "openrouter/test/repair"
    card = ModelCard(
        litellm_id=model_id,
        openrouter_provider="first",
        request_timeout_seconds=60,
    )
    monkeypatch.setitem(row_repair.MODELS, "model_a", model_id)
    monkeypatch.setitem(MODEL_CARDS, model_id, card)
    monkeypatch.setattr(
        Supervisor, "_credits_usage", lambda _: pytest.fail("unexpected balance lookup")
    )
    monkeypatch.setattr(
        row_repair, "load_scenarios_from_manifest", lambda _: [SimpleNamespace(id="s1")]
    )
    calls = []

    def answer(scenario, variable, model, **kwargs):
        calls.append(variable)
        return {
            "predictions": {variable: 2},
            "explanations": {variable: "Repair. value = 2"},
        }

    monkeypatch.setattr(row_repair, "run_single_no_tools", answer)
    source = _source_predictions()
    source.loc[source.model == "model_a", ["prediction", "explanation"]] = None
    source.to_csv(tmp_path / "predictions.csv", index=False)
    _scenario_manifest().to_csv(tmp_path / "scenarios.csv", index=False)
    options = dict(
        country="us",
        source_predictions=tmp_path / "predictions.csv",
        scenario_manifest=tmp_path / "scenarios.csv",
        output_dir=tmp_path / "repair",
        parallel=2,
    )
    return options, card, calls


@pytest.fixture
def partial_repair(repair_inputs):
    options, card, calls = repair_inputs
    run_row_repair_round(**options, max_rows=1)
    assert calls == ["benefit"]
    calls.clear()
    return options, card, calls


def test_resume_only_requests_pending_rows(partial_repair):
    options, _, calls = partial_repair
    outputs = run_row_repair_round(**options)
    assert calls == ["tax"]
    assert "treatment_fingerprint" not in pd.read_csv(outputs["merged_predictions"])
    run_row_repair_round(**options)
    assert calls == ["tax"]


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("openrouter_provider", "second"),
        ("openrouter_provider", None),
        ("request_timeout_seconds", 90),
    ],
)
def test_resume_rejects_changed_treatment_before_requests(
    partial_repair, monkeypatch, field, value
):
    options, card, calls = partial_repair
    monkeypatch.setitem(MODEL_CARDS, card.litellm_id, replace(card, **{field: value}))
    with pytest.raises(ValueError, match=field):
        run_row_repair_round(**options)
    assert calls == []


def test_resume_rejects_changed_prompt_template(partial_repair, monkeypatch):
    options, _, calls = partial_repair
    file_hash = eval_no_tools._package_file_sha256
    monkeypatch.setattr(
        eval_no_tools,
        "_package_file_sha256",
        lambda name: "0" * 64 if name == "prompts.py" else file_hash(name),
    )
    with pytest.raises(ValueError, match="response_contract"):
        run_row_repair_round(**options)
    assert calls == []


def test_resume_rejects_changed_explanation_mode_before_writing(partial_repair):
    options, _, calls = partial_repair
    metadata = options["output_dir"] / "row_repair_metadata.json"
    before = metadata.read_bytes()
    with pytest.raises(ValueError, match="include_explanations"):
        run_row_repair_round(**options, require_explanations=False)
    assert metadata.read_bytes() == before
    assert calls == []


@pytest.mark.parametrize("stored", [None, "bad JSON", "[]", "{}"])
def test_resume_requires_a_complete_fingerprint(partial_repair, stored):
    options, _, calls = partial_repair
    path = options["output_dir"] / "row_repair_predictions.csv"
    rows = pd.read_csv(path)
    if stored is None:
        rows = rows.drop(columns="treatment_fingerprint", errors="ignore")
    else:
        rows["treatment_fingerprint"] = stored
    rows.to_csv(path, index=False)
    with pytest.raises(ValueError, match="treatment_fingerprint"):
        run_row_repair_round(**options)
    assert calls == []


def test_finished_legacy_round_merges_again_without_requests(partial_repair):
    options, _, calls = partial_repair
    outputs = run_row_repair_round(**options)
    expected = pd.read_csv(outputs["merged_predictions"])
    outputs["merged_predictions"].unlink()
    path = outputs["row_repair_predictions"]
    pd.read_csv(path).drop(columns="treatment_fingerprint").to_csv(path, index=False)
    calls.clear()

    resumed = run_row_repair_round(**options)
    assert calls == []
    pd.testing.assert_frame_equal(pd.read_csv(resumed["merged_predictions"]), expected)


@pytest.mark.parametrize("contents", [b"\xff", b'key,value\n"unterminated'])
def test_resume_explains_unreadable_repairs(partial_repair, contents):
    options, _, calls = partial_repair
    path = options["output_dir"] / "row_repair_predictions.csv"
    path.write_bytes(contents)
    with pytest.raises(ValueError, match="Use a fresh repair directory"):
        run_row_repair_round(**options)
    assert calls == []


def test_resume_checks_every_completed_row_before_new_work(repair_inputs):
    options, _, calls = repair_inputs
    source = pd.read_csv(options["source_predictions"])
    extra = source.iloc[[0]].assign(variable="income")
    pd.concat([source, extra]).to_csv(options["source_predictions"], index=False)
    path = run_row_repair_round(**options, max_rows=2)["row_repair_predictions"]
    assert sorted(calls) == ["benefit", "income"]
    calls.clear()
    rows = pd.read_csv(path)
    fingerprint = json.loads(rows.loc[1, "treatment_fingerprint"])
    del fingerprint["openrouter_provider"]
    rows.loc[1, "treatment_fingerprint"] = json.dumps(fingerprint)
    rows.to_csv(path, index=False)

    with pytest.raises(ValueError, match="openrouter_provider"):
        run_row_repair_round(**options)
    assert calls == []


def _assert_refused(options, calls, **kwargs):
    def snapshot():
        return {p.name: p.read_bytes() for p in options["output_dir"].iterdir()}

    before = snapshot()
    with pytest.raises(ValueError, match="fresh repair directory"):
        run_row_repair_round(**options, **kwargs)
    assert snapshot() == before
    assert calls == []


@pytest.mark.parametrize("input_name", ["source_predictions", "scenario_manifest"])
@pytest.mark.parametrize("selection", [{}, {"prepare_only": True}, {"max_rows": 0}])
def test_resume_checks_both_input_hashes_before_writes(
    partial_repair, input_name, selection
):
    options, _, calls = partial_repair
    path = options[input_name]
    path.write_bytes(path.read_bytes() + b"\n")
    _assert_refused(options, calls, **selection)


def test_prepared_folder_cannot_be_rebound_to_different_inputs(repair_inputs):
    options, _, calls = repair_inputs
    run_row_repair_round(**options, prepare_only=True)
    _clean_predictions().to_csv(options["source_predictions"], index=False)
    _assert_refused(options, calls, prepare_only=True)


@pytest.mark.parametrize(
    "name", ["merged_predictions.csv.gz", "source_predictions.csv"]
)
def test_orphaned_outputs_require_metadata(repair_inputs, name):
    options, _, calls = repair_inputs
    directory = options["output_dir"]
    directory.mkdir()
    _clean_predictions().to_csv(directory / name, index=False)
    _assert_refused(options, calls)


def test_empty_first_selection_can_expand(repair_inputs):
    options, _, calls = repair_inputs
    outputs = run_row_repair_round(**options, max_rows=0)
    assert calls == []
    assert pd.read_csv(outputs["row_repair_predictions"]).empty
    assert pd.read_csv(options["output_dir"] / "row_repair_attempts.csv").empty
    outputs = run_row_repair_round(**options, max_rows=1)
    assert calls == ["benefit"]
    assert pd.read_csv(outputs["accepted_row_repair_rows"]).variable.tolist() == [
        "benefit"
    ]


@pytest.mark.parametrize("contents", [None, b"{", b"[]", b"{}"])
def test_completed_repair_needs_verifiable_metadata(partial_repair, contents):
    options, _, calls = partial_repair
    metadata = options["output_dir"] / "row_repair_metadata.json"
    if contents is None:
        metadata.unlink()
    else:
        metadata.write_bytes(contents)
    _assert_refused(options, calls, max_rows=1)


@pytest.mark.parametrize(
    "name", ["row_repair_predictions.csv", "row_repair_attempts.csv"]
)
@pytest.mark.parametrize(
    "contents",
    [
        b"",
        b'model,scenario_id,variable,prediction,explanation\n"unfinished',
        b"model,variable,prediction,explanation\n",
        b"model,scenario_id,variable,explanation\n",
        b"model,scenario_id,variable,prediction\n",
    ],
)
def test_resume_rejects_damaged_repair_files(partial_repair, name, contents):
    options, _, calls = partial_repair
    (options["output_dir"] / name).write_bytes(contents)
    _assert_refused(options, calls)


@pytest.mark.parametrize("input_name", ["source_predictions", "scenario_manifest"])
def test_dispatch_rechecks_prepared_inputs(repair_inputs, input_name):
    options, _, calls = repair_inputs
    preparation = prepare_row_repair_round(
        **{k: v for k, v in options.items() if k != "parallel"}
    )
    options[input_name].write_text("changed")
    with pytest.raises(ValueError, match=input_name):
        row_repair.run_row_repair_models(
            preparation=preparation, country="us", parallel=2
        )
    assert calls == []


def test_filter_and_limit_apply_before_reparse(repair_inputs, monkeypatch):
    options, _, calls = repair_inputs
    source = _source_predictions()
    source.loc[2, ["prediction", "explanation"]] = None
    extra = source.iloc[[1]].assign(variable="income")
    outside = source.iloc[[1]].assign(variable="other")
    source = pd.concat([source, extra, outside], ignore_index=True)
    source["live_calls"] = 7
    source["error"] = "Original diagnostic"
    source["raw_response"] = [
        json.dumps({var: {"value": 8, "explanation": "From raw. value = 8"}})
        if var != "income"
        else None
        for var in source.variable
    ]
    source.to_csv(options["source_predictions"], index=False)
    reparsed = []
    reparse = row_repair.reparse_predictions_frame

    def record_candidates(frame, **kwargs):
        reparsed.extend(zip(frame.model, frame.variable))
        return reparse(frame, **kwargs)

    monkeypatch.setattr(row_repair, "reparse_predictions_frame", record_candidates)
    outputs = run_row_repair_round(**options, models=["model_a"], max_rows=2)
    assert {model for model, _ in reparsed} == {"model_a"}
    assert calls == ["income"]
    assert pd.read_csv(outputs["target_rows"]).variable.tolist() == ["income"]
    for name in ("accepted_row_repair_rows", "replaced_original_rows"):
        assert pd.read_csv(outputs[name]).variable.tolist() == ["income"]
    assert pd.read_csv(outputs["rejected_row_repair_rows"]).empty
    for name in ("reparsed_source_predictions", "merged_predictions"):
        frame = pd.read_csv(outputs[name])
        assert frame.loc[frame.variable == "benefit", "prediction"].item() == 8
        untouched = frame.variable.isin(["tax", "other"])
        expected = source[source.variable.isin(["tax", "other"])]
        pd.testing.assert_frame_equal(
            frame.loc[untouched, source.columns].sort_values(
                row_repair.KEY_COLUMNS, ignore_index=True
            ),
            expected.sort_values(row_repair.KEY_COLUMNS, ignore_index=True),
            check_dtype=False,
        )


def test_broken_rows_are_parsed_with_their_whole_response(repair_inputs):
    """A later answer call must not fill an output the first call left blank."""
    options, _, calls = repair_inputs

    def answer_call(**values):
        outputs = {
            name: {"value": value, "explanation": f"Answer. value = {value}"}
            for name, value in values.items()
        }
        return {
            "name": eval_no_tools.ANSWER_FUNCTION_NAME,
            "arguments": json.dumps({"outputs": outputs}),
        }

    source = _source_predictions().iloc[:2].copy()
    source["raw_response"] = json.dumps(
        {"tool_calls": [answer_call(tax=1), answer_call(tax=5, benefit=999)]}
    )
    source.to_csv(options["source_predictions"], index=False)

    outputs = run_row_repair_round(**options)

    whole = row_repair.reparse_predictions_frame(source).set_index("variable")
    assert pd.isna(whole.loc["benefit", "prediction"])
    assert calls == ["benefit"]
    merged = pd.read_csv(outputs["merged_predictions"]).set_index("variable")
    assert merged.prediction.to_dict() == {"benefit": 2, "tax": 1}


@pytest.mark.parametrize(
    ("selection", "selected"),
    [
        ({"max_rows": 1}, ["benefit"]),
        ({"models": ["model_b"]}, ["income"]),
        ({"max_rows": 0}, []),
        ({"models": []}, []),
    ],
)
def test_narrower_merge_preserves_prior_work(
    repair_inputs, monkeypatch, selection, selected
):
    options, card, calls = repair_inputs
    monkeypatch.setitem(row_repair.MODELS, "model_b", card.litellm_id)
    source = pd.read_csv(options["source_predictions"])
    source.loc[2, ["variable", "prediction", "explanation"]] = ["income", None, None]
    source["live_calls"] = 4
    source["error"] = "Original diagnostic"
    source.to_csv(options["source_predictions"], index=False)
    run_row_repair_round(**options)
    assert sorted(calls) == ["benefit", "income", "tax"]
    calls.clear()
    paths = [
        options["output_dir"] / name
        for name in ("row_repair_predictions.csv", "row_repair_attempts.csv")
    ]
    before = [path.read_bytes() for path in paths]
    outputs = run_row_repair_round(**options, **selection)
    assert calls == []
    assert [path.read_bytes() for path in paths] == before
    for name in ("target_rows", "accepted_row_repair_rows", "replaced_original_rows"):
        assert pd.read_csv(outputs[name]).variable.tolist() == selected
    assert pd.read_csv(outputs["rejected_row_repair_rows"]).empty
    merged = pd.read_csv(outputs["merged_predictions"])
    assert merged.loc[merged.prediction.notna(), "variable"].tolist() == selected
    untouched = merged.loc[~merged.variable.isin(selected), source.columns]
    expected = source[~source.variable.isin(selected)]
    pd.testing.assert_frame_equal(
        untouched.sort_values("variable", ignore_index=True),
        expected.sort_values("variable", ignore_index=True),
        check_dtype=False,
    )
    run_row_repair_round(**options)
    assert calls == []


def test_rejected_rows_only_include_unresolved_targets(repair_inputs, monkeypatch):
    options, _, _ = repair_inputs
    monkeypatch.setattr(row_repair, "run_single_no_tools", lambda *a, **kw: {})
    outputs = run_row_repair_round(**options, attempts_per_row=1, max_rows=1)
    assert pd.read_csv(outputs["rejected_row_repair_rows"]).variable.tolist() == [
        "benefit"
    ]
    assert pd.read_csv(outputs["accepted_row_repair_rows"]).empty
    assert pd.read_csv(outputs["replaced_original_rows"]).empty


def _answer(variable, records):
    return {
        "predictions": {variable: 2},
        "explanations": {variable: "Repair. value = 2"},
        "spend_ledger": records,
    }


def test_parallel_repairs_serialize_spend_updates(repair_inputs, monkeypatch):
    options, card, _ = repair_inputs
    ready = threading.Barrier(2)
    writing = threading.Lock()
    upsert = eval_no_tools.upsert_spend_ledger
    ledger = spend_ledger_path(options["output_dir"] / "row_repair_predictions.csv")

    def checked_upsert(path, records):
        assert writing.acquire(blocking=False), "overlapping ledger writes"
        try:
            time.sleep(0.01)
            return upsert(path, records)
        finally:
            writing.release()

    def answer(scenario, variable, model, **kwargs):
        records = [{"call_key": variable, "total_cost_usd": 0.1}]
        ready.wait(timeout=5)
        kwargs["_spend_callback"](records)
        assert variable in {r["call_key"] for r in read_spend_ledger(ledger)}
        return _answer(variable, records)

    monkeypatch.setattr(eval_no_tools, "upsert_spend_ledger", checked_upsert)
    monkeypatch.setattr(row_repair, "run_single_no_tools", answer)
    outputs = run_row_repair_round(**options, attempts_per_row=1)
    assert len(pd.read_csv(outputs["accepted_row_repair_rows"])) == 2
    records = read_spend_ledger(ledger)
    assert sorted(r["call_key"] for r in records) == ["benefit", "tax"]
    for record in records:
        assert record["model"] == "model_a"
        assert record["model_id"] == card.litellm_id
        assert record["scenario_id"] == "s1"


def test_charged_failure_and_success_keep_distinct_calls(repair_inputs, monkeypatch):
    options, _, calls = repair_inputs
    failed = {"call_key": "failed", "elapsed_seconds": 3, "total_cost_usd": 0.2}
    cached = {
        "call_key": "cached",
        "cache_hit": True,
        "elapsed_seconds": 1,
        "total_cost_usd": 0,
    }
    success = {"call_key": "success", "elapsed_seconds": 2, "total_cost_usd": 0.1}

    def answer(scenario, variable, model, **kwargs):
        calls.append(variable)
        if len(calls) == 1:
            kwargs["_spend_callback"]([failed])
            error = RuntimeError("failed after charge")
            error.spend_ledger = [cached, failed, failed]
            raise error
        return _answer(variable, [success])

    monkeypatch.setattr(row_repair, "run_single_no_tools", answer)
    outputs = run_row_repair_round(**options, max_rows=1)
    assert calls == ["benefit", "benefit"]
    ledger = spend_ledger_path(outputs["row_repair_predictions"])
    records = read_spend_ledger(ledger)
    assert sorted(r["call_key"] for r in records) == ["cached", "failed", "success"]
    attempts = pd.read_csv(options["output_dir"] / "row_repair_attempts.csv")
    assert attempts.total_cost_usd.tolist() == [0.2, 0.1]
    assert attempts.live_calls.tolist() == [1, 1]
    assert attempts.cache_hit_calls.tolist() == [1, 0]
    assert attempts.live_elapsed_seconds.tolist() == [3, 2]
    assert "failed after charge" in attempts.error.iloc[0]
    assert pd.read_csv(outputs["row_repair_predictions"]).attempt.item() == 2


def test_repair_attempt_error_masks_credentials(repair_inputs, monkeypatch):
    options, _, _ = repair_inputs
    key = "sk-" + "a1B2" * 12

    def answer(scenario, variable, model, **kwargs):
        # The key crosses the 500-character limit, so masking must come first.
        raise RuntimeError("x" * 470 + f" rejected {key}")

    monkeypatch.setattr(row_repair, "run_single_no_tools", answer)
    run_row_repair_round(**options, max_rows=1)
    attempts = pd.read_csv(options["output_dir"] / "row_repair_attempts.csv")
    assert len(attempts) > 0
    assert attempts.error.str.contains("[REDACTED]", regex=False).all()
    for path in options["output_dir"].rglob("*"):
        if path.is_file():
            assert "sk-a1B2" not in path.read_text(errors="replace"), path


def test_spend_write_failure_stops_retries(repair_inputs, monkeypatch):
    options, _, calls = repair_inputs
    writes = []

    def fail_write(path, records):
        writes.append(records)
        if len(writes) == 1:  # Stop even if a second write would work.
            raise OSError("ledger unavailable")

    def answer(scenario, variable, model, **kwargs):
        calls.append(variable)
        kwargs["_spend_callback"]([{"call_key": "failed"}])

    monkeypatch.setattr(eval_no_tools, "upsert_spend_ledger", fail_write)
    monkeypatch.setattr(row_repair, "run_single_no_tools", answer)
    with pytest.raises(OSError, match="ledger unavailable"):
        run_row_repair_round(**options, max_rows=1)
    assert calls == ["benefit"]
    assert not (options["output_dir"] / "row_repair_predictions.csv").exists()
    assert not (options["output_dir"] / "row_repair_attempts.csv").exists()


def test_spend_write_failure_cancels_queued_requests(repair_inputs, monkeypatch):
    options, _, calls = repair_inputs
    source = pd.concat(
        [_source_predictions().iloc[[1]].assign(variable=f"v{i}") for i in range(6)]
    )
    source.to_csv(options["source_predictions"], index=False)
    stopping = threading.Event()
    shutdown = ThreadPoolExecutor.shutdown

    def record_shutdown(self, wait=True, *, cancel_futures=False):
        shutdown(self, wait=False, cancel_futures=cancel_futures)
        stopping.set()
        shutdown(self, wait=wait)

    def fail_write(path, records):
        raise OSError("ledger unavailable")

    def answer(scenario, variable, model, **kwargs):
        calls.append(variable)
        if len(calls) > 1:  # The worker may start one more before the stop.
            assert stopping.wait(timeout=5)
        kwargs["_spend_callback"]([{"call_key": variable}])

    monkeypatch.setattr(ThreadPoolExecutor, "shutdown", record_shutdown)
    monkeypatch.setattr(eval_no_tools, "upsert_spend_ledger", fail_write)
    monkeypatch.setattr(row_repair, "run_single_no_tools", answer)
    with pytest.raises(OSError, match="ledger unavailable"):
        run_row_repair_round(**{**options, "parallel": 1})
    assert len(calls) <= 2
