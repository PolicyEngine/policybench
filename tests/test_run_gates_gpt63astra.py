"""Exercise the Astra gates without needing a private run folder."""

import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import finish_gpt63astra as driver  # noqa: E402
import run_gates_gpt63astra as gates  # noqa: E402

SLUG = "gpt63astra"
MODEL = "gpt-6.3-astra"


def test_run_figures_and_committed_inputs_agree(monkeypatch):
    spec = driver.load_spec()
    gates.validate_spec(spec, driver.MODELS, gates.RULING_CAPS)
    block = spec["runs"][SLUG]
    assert (
        block["ledger_records"] == block["priced_calls"] == block["response_ids"] == 100
    )
    assert block["repairs"] == block["escalations"] == block["unknown_cost_calls"] == 0
    assert block["outputs"] == 1984
    assert block["rates_per_1m"] == {"input": 8, "output": 40, "cache_read": 0.4}
    assert block["cache_write_per_1m"] == 10
    assert block["input_ceiling_tokens"] == 922000
    assert block["head"] == "84f4f47c24bdb11b0e847f1876bc3494a43cc313"
    monkeypatch.setattr(driver, "head_blob", lambda path: (ROOT / path).read_bytes())
    record = driver.committed_run_gates()
    assert gates.record_passes(record)
    assert record["manifest_sha256"] == driver.digest(ROOT / driver.MANIFEST_PATH)
    for key, value in driver.committed_input_pins()[SLUG].items():
        assert record["runs"][SLUG]["files_sha256"][key] == value


@pytest.mark.parametrize("missing_from", ["record", "spec"])
def test_committed_caps_require_an_explicit_null_bound(
    tmp_path, monkeypatch, missing_from
):
    spec = driver.load_spec()
    run = {
        "model": MODEL,
        "card": "pass",
        "gates": dict.fromkeys(gates.GATES.keys() - {"10"}, "pass"),
        "spec_block_sha256": gates.block_sha256(spec["runs"][SLUG]),
    }
    record = {
        "runs": {SLUG: run},
        "caps": {"d4061": dict(gates.RULING_CAPS["d4061"], gate="pass")},
    }
    monkeypatch.setattr(driver, "ROOT", tmp_path)
    monkeypatch.setattr(driver, "RUN_GATES", tmp_path / driver.RUN_GATES_PATH)
    monkeypatch.setattr(
        driver, "head_blob", lambda path: (tmp_path / path).read_bytes()
    )
    driver.RUN_GATES.parent.mkdir(parents=True)

    def check():
        (tmp_path / driver.SPEC_PATH).write_text(json.dumps(spec))
        driver.RUN_GATES.write_text(json.dumps(record))
        return driver.committed_run_gates()

    assert check() == record
    source = record if missing_from == "record" else spec
    del source["caps"]["d4061"]["verified_bound_usd"]
    with pytest.raises(SystemExit, match="bounded other caps"):
        check()


@pytest.fixture
def run():
    block = driver.load_spec()["runs"][SLUG]
    block.update(
        ledger_live_usd=0.051516,
        ledger_records=1,
        priced_calls=1,
        response_ids=1,
        households=1,
        outputs=1,
        spent_usd=0.0515,
        repriced_total_usd=0.051516,
    )
    head = block["head"]
    harness = gates.Harness.load(ROOT / driver.MANIFEST_PATH)
    card = harness.card(MODEL)
    sid = harness.scenario_ids[0]
    state = dict(
        model=MODEL,
        completed=1,
        total=1,
        spent_usd=0.0515,
        workers=2,
        budget_usd=15,
        budget_escalation_count=0,
        failed_counts={},
        stopped_reason=None,
        workload=harness.workload,
        treatment_fingerprint=dict(
            card,
            fingerprint_version=3,
            prompt_contract_version=harness.workload["prompt_contract_version"],
        ),
    )
    rec = dict(
        call_key="one",
        scenario_id=sid,
        phase="initial",
        attempt=1,
        completion_budget_tokens=16384,
        variables=["snap"],
        model=MODEL,
        model_id=MODEL,
        status="ok",
        provider_resolved_model=MODEL,
        provider_response_id="resp_one",
        total_cost_usd=0.051516,
        cost_is_estimated=False,
        cache_hit=False,
        prompt_tokens=2046,
        completion_tokens=783,
        cached_prompt_tokens=0,
        cache_write_prompt_tokens=1914,
    )
    row = dict(
        model=MODEL,
        provider_resolved_model=MODEL,
        provider_response_id="resp_one",
        total_cost_usd="0.051516",
        cost_is_estimated="False",
        live_calls="1",
        cache_hit_calls="0",
        error="",
        raw_response="tool call",
        failure_source="",
        prediction="1",
    )
    meta = dict(
        scenario_hash=harness.scenario_hash(0),
        response_contract=gates.response_contract(),
        programs=harness.programs[sid],
        models={MODEL: MODEL},
        completion_budget_escalation={"model_ceilings": {MODEL: 128000}},
        treatment={
            MODEL: {key: card[field] for key, field in gates.TREATMENT_FIELDS.items()}
        },
    )
    hh = gates.Household(0, sid, [], [row], "", [rec], meta)
    log = (
        f"=== 2026-12-12T02:17:05Z start {MODEL} head {head} dirty 0 "
        "budget 15 workers 2\n"
        f"=== 2026-12-12T02:31:15Z exited rc=0 head {head} dirty 0"
    )
    return (
        gates.RunData(SLUG, MODEL, Path("."), log, state, [hh], [], [row]),
        block,
        harness,
        card,
    )


@pytest.mark.parametrize(
    "gate,target,key,value",
    [
        ("1", "state", "workers", 3),
        ("1", "state", "budget_usd", 25),
        ("1", "state", "model", "other"),
        ("1", "state", "completed", 0),
        ("1", "state", "stopped_reason", "budget"),
        ("2", "state", "spent_usd", 0.0),
        ("2", "row", "total_cost_usd", "0"),
        ("2", "block", "ledger_live_usd", 0.051515),
        ("3", "rec", "cache_hit", True),
        ("3", "rec", "cached_response_cost_usd", 0.1),
        ("3", "row", "cache_hit_calls", "1"),
        ("3", "row", "live_calls", "0"),
        ("3", "block", "repairs", 1),
        ("4", "rec", "provider_resolved_model", "other"),
        ("4", "row", "provider_resolved_model", "other"),
        ("4", "row", "provider_response_id", "resp_other"),
        ("4", "row", "error", "provider error"),
        ("4", "rec", "status", "provider_error"),
        ("4", "rec", "provider_response_id", ""),
        ("4", "rec", "cost_is_estimated", True),
        ("4", "row", "cost_is_estimated", "True"),
        ("4", "block", "response_ids", 2),
        ("4", "fp", "openrouter_provider", {"only": ["other"]}),
        ("6", "row", "raw_response", ""),
        ("7", "rec", "completion_budget_tokens", 65536),
        ("7", "row", "prediction", ""),
        ("8", "treatment", "openrouter_provider", {"only": ["other"]}),
        ("8", "fp", "initial_completion_budget_tokens", 65536),
        ("9", "rec", "cache_write_prompt_tokens", 0),
        ("9", "rec", "total_cost_usd", 0.051518),
        ("9", "block", "cache_write_per_1m", 8),
        ("9", "block", "repriced_total_usd", 0.05152),
    ],
)
def test_direct_run_rejects_drift(run, gate, target, key, value):
    data, block, _, _ = run
    check = gates.GATE_FUNCTIONS[gate]
    assert check(*run) == []
    hh = data.households[0]
    sources = dict(
        state=data.state,
        block=block,
        rec=hh.records[0],
        row=hh.rows[0],
        fp=data.state["treatment_fingerprint"],
        treatment=hh.meta["treatment"][MODEL],
    )
    sources[target][key] = value
    assert check(*run)


@pytest.mark.parametrize(
    "change",
    [
        "dirty 1 budget 15 workers 2",
        "",
        "dirty 0 budget 25 workers 2",
        "dirty 0 budget 15 workers 3",
    ],
)
def test_supervisor_requires_clean_start_and_exit_and_budget(run, change):
    data = run[0]
    assert not gates.gate_supervisor(*run)
    data.log_text = data.log_text.replace("dirty 0 budget 15 workers 2", change, 1)
    assert gates.gate_supervisor(*run)


@pytest.mark.parametrize(
    "event,reason",
    [
        ("watchdog: running", "lines a run that went start to finish never writes"),
        ("WARNING", "lines a run that went start to finish never writes"),
        ("resume", "resume or continue lines"),
        ("HARD STOP", "stop lines"),
    ],
)
def test_supervisor_rejects_extra_events(run, event, reason):
    data = run[0]
    start, end = data.log_text.splitlines()
    data.log_text = f"{start}\n=== 2026-12-12T02:20:00Z {event}\n{end}"
    assert any(reason in p for p in gates.gate_supervisor(*run))


def test_supervisor_refuses_two_starts(run):
    data = run[0]
    start, end = data.log_text.splitlines()
    data.log_text = f"{start}\n{start}\n{end}"
    assert gates.gate_supervisor(*run) == ["2 start lines, not one"]


def test_supervisor_requires_the_exit_to_be_last(run):
    data = run[0]
    start, end = data.log_text.splitlines()
    data.log_text = f"{end}\n{start}"
    assert gates.gate_supervisor(*run) == ["the log does not end on its one exit line"]


def test_supervisor_checks_the_start_model(run):
    data = run[0]
    data.log_text = data.log_text.replace(MODEL, "other")
    assert gates.gate_supervisor(*run) == ["started other"]


def test_supervisor_checks_the_exit_status(run):
    data = run[0]
    data.log_text = data.log_text.replace("rc=0", "rc=1")
    assert gates.gate_supervisor(*run) == ["exited rc=1"]


def test_supervisor_checks_the_exit_head(run):
    data, block, *_ = run
    start, end = data.log_text.splitlines()
    data.log_text = start + "\n" + end.replace(block["head"], "a" * 40)
    assert gates.gate_supervisor(*run) == ["exited on another head or a dirty tree"]


def test_supervisor_refuses_missing_exit_tree(run):
    data = run[0]
    data.log_text = data.log_text.rsplit(" head", 1)[0]
    assert gates.gate_supervisor(*run)


def test_no_settlement_lag(run):
    data, block, *_ = run
    # Exercise the exact conditions for Ergo's final-call allowance in gate 2.
    block["openrouter_provider"] = {"only": ["example"]}
    first = data.households[0].records[0]
    first["request_completed_at"] = 1
    last_cost = 0.012345
    last = dict(first, call_key="two", request_completed_at=2, total_cost_usd=last_cost)
    data.households[0].records.append(last)
    total = first["total_cost_usd"] + last_cost
    data.rows[0]["total_cost_usd"] = str(total)
    block["ledger_live_usd"] = round(total, 6)
    block["spent_usd"] = data.state["spent_usd"] = round(total, 4)
    assert gates.gate_spend(*run) == []
    block["spent_usd"] = data.state["spent_usd"] = round(total - last_cost, 4)
    assert any("spent_usd" in p for p in gates.gate_spend(*run))


def test_spend_rounds_the_ledger_once(run):
    data, block, *_ = run
    block["ledger_live_usd"] = 0.054999
    data.households[0].records[0]["total_cost_usd"] = block["ledger_live_usd"]
    data.rows[0]["total_cost_usd"] = "0.054999"
    block["spent_usd"] = data.state["spent_usd"] = 0.055
    assert gates.gate_spend(*run) == []


def test_strict_tool_schema():
    args = {"outputs": {"snap": {"value": 1, "explanation": "one"}}}
    call = {"function": {"name": "submit_outputs", "arguments": args}}
    assert not gates.tool_argument_problems(call, ["snap"])
    args["outputs"]["snap"]["extra"] = "ignored by a permissive parser"
    assert gates.tool_argument_problems(call, ["snap"])


@pytest.fixture
def tool_response(run):
    data, _, harness, _ = run
    hh = data.households[0]
    harness.outputs[hh.scenario_id] = ["snap"]
    explanation = "Mock benefit.\nvalue = 1"
    args = {"outputs": {"snap": {"value": 1, "explanation": explanation}}}
    payload = {
        "tool_calls": [{"name": "submit_outputs", "arguments": json.dumps(args)}]
    }
    row = hh.rows[0]
    row.update(
        variable="snap", explanation=explanation, raw_response=json.dumps(payload)
    )
    assert gates.gate_transport(*run) == []
    return row, payload


def test_transport_rejects_text_beside_the_call(run, tool_response):
    row, payload = tool_response
    row["raw_response"] = json.dumps(dict(payload, content="also one"))
    assert gates.gate_transport(*run) == [
        "1 tool responses carry text beside the call, the spec says 0"
    ]


def test_transport_requires_submit_outputs_for_an_initial_call(run, tool_response):
    row, payload = tool_response
    payload["tool_calls"] = [
        {
            "name": "submit_explanations",
            "arguments": json.dumps({"snap": row["explanation"]}),
        }
    ]
    row.update(prediction="", raw_response=json.dumps(payload))
    assert gates.gate_transport(*run) == [
        "scenario_000: 1 responses carry no submit_outputs call, "
        "and the household made 0 explanation repairs"
    ]


def test_transport_checks_the_row_against_the_tool_arguments(run, tool_response):
    row, _ = tool_response
    row["prediction"] = "2"
    assert gates.gate_transport(*run) == [
        "scenario_000 snap: the cell is not the response's value"
    ]


def test_prediction_equality_includes_the_response_id(run, tmp_path):
    data, _, harness, _ = run
    data.run_dir = tmp_path / "run"
    data.run_dir.mkdir()
    hh = data.households[0]
    harness.outputs[hh.scenario_id] = ["snap"]
    hh.rows[0].update(scenario_id=hh.scenario_id, variable="snap")
    data.header = hh.header = list(hh.rows[0])
    data.rows = [hh.rows[0].copy()]
    assert not gates.gate_equality(*run)
    data.rows[0]["provider_response_id"] = "resp_other"
    assert gates.gate_equality(*run)


@pytest.mark.parametrize(
    "extra,reason",
    [
        ("retry_predictions.csv", "retry or row-repair artifacts beside the run"),
        ("run/extra.csv", "the run folder holds other files"),
        ("run/scenarios/extra.csv", "scenarios/ holds other files"),
    ],
)
def test_layout_rejects_retry_and_extra_files(tmp_path, extra, reason):
    run_dir = tmp_path / "run"
    scenarios = run_dir / "scenarios"
    scenarios.mkdir(parents=True)
    (scenarios / "scenario_000.csv").touch()
    assert gates.layout_problems(run_dir, 1) == []
    (tmp_path / extra).touch()
    assert any(reason in p for p in gates.layout_problems(run_dir, 1))


def test_duplicate_response_ids_and_board_overrun_fail(run):
    import copy

    data, block, *_ = run
    data.households.append(copy.deepcopy(data.households[0]))
    block["response_ids"] = 2
    assert any("repeated" in p for p in gates.gate_identity(*run))
    data.households.pop()
    block["ledger_live_usd"] = block["spent_usd"] = data.state["spent_usd"] = 16
    data.households[0].records[0]["total_cost_usd"] = 16
    data.rows[0]["total_cost_usd"] = "16"
    assert gates.gate_spend(*run) == ["ledger exceeds the d4061 board budget"]


def test_spec_requires_the_harness_input_window():
    spec = driver.load_spec()
    spec["runs"][SLUG]["input_ceiling_tokens"] -= 1
    with pytest.raises(gates.GateError, match="model's input window"):
        gates.validate_spec(spec, driver.MODELS, gates.RULING_CAPS)


@pytest.mark.parametrize("change", ["extra", "missing"])
def test_spec_requires_exact_run_keys(change):
    spec = driver.load_spec()
    block = spec["runs"][SLUG]
    if change == "extra":
        block["extra"] = 0
    else:
        del block["repairs"]
    with pytest.raises(gates.GateError, match="run block gpt63astra must hold exactly"):
        gates.validate_spec(spec, driver.MODELS, gates.RULING_CAPS)


def test_spec_rejects_a_placeholder_in_a_source():
    spec = driver.load_spec()
    spec["runs"][SLUG]["sources"]["figures"] = "[LEAD: confirm figures]"
    with pytest.raises(gates.GateError, match="placeholders"):
        gates.validate_spec(spec, driver.MODELS, gates.RULING_CAPS)


def test_cap_includes_probe_and_smoke_without_an_independent_reading():
    spec = driver.load_spec()
    assert spec["caps"]["d4061"]["verified_bound_usd"] is None
    gates.validate_spec(spec, driver.MODELS, gates.RULING_CAPS)
    report = SimpleNamespace(known_usd=5.892142, unknown_bound_usd=0.0)
    result = gates.cap_bounds({SLUG: report}, spec)["d4061"]
    assert not result["problems"]
    assert result["verified_bound_usd"] is None
    assert result["bound_usd"] == 7.346542
    assert result["cap_usd"] == 25
    assert result["outside_runs_usd"] == pytest.approx(1.36 + 0.0944)
    report.known_usd = 24
    assert any(
        "cap" in p for p in gates.cap_bounds({SLUG: report}, spec)["d4061"]["problems"]
    )


@pytest.mark.parametrize(
    "key,value",
    [("cap_usd", 26), ("outside_runs_usd", 0), ("verified_bound_usd", 7.346542)],
)
def test_spec_binds_the_cap_to_the_ruling(key, value):
    spec = driver.load_spec()
    spec["caps"]["d4061"][key] = value
    with pytest.raises(gates.GateError, match=key):
        gates.validate_spec(spec, driver.MODELS, gates.RULING_CAPS)


def test_cap_rejects_a_total_below_an_independent_reading():
    spec = driver.load_spec()
    spec["caps"]["d4061"]["verified_bound_usd"] = 8
    report = SimpleNamespace(known_usd=5.892142, unknown_bound_usd=0.0)
    result = gates.cap_bounds({SLUG: report}, spec)["d4061"]
    assert any("falls below the verified" in p for p in result["problems"])


@pytest.mark.parametrize("budget", [16384, None])
def test_cap_prices_unknown_calls_at_their_ceilings(run, budget):
    data, block, *_ = run
    record = data.households[0].records[0]
    record.update(total_cost_usd=None, completion_budget_tokens=budget)
    known, unknown = gates.run_bound(data, block)
    # At the full input window, cache writes cost $20/M and output costs $60/M.
    expected = (922_000 * 20 + (budget or 128_000) * 60) / 1_000_000
    assert known == 0
    assert unknown == pytest.approx(expected)
    report = SimpleNamespace(known_usd=known, unknown_bound_usd=unknown)
    result = gates.cap_bounds({SLUG: report}, driver.load_spec())["d4061"]
    assert result["bound_usd"] == pytest.approx(expected + 1.4544)
    assert bool(result["problems"]) == (expected + 1.4544 > 25)


def test_failed_run_writes_nothing(monkeypatch, tmp_path):
    path = tmp_path / "run_gates.json"
    monkeypatch.setattr(driver, "RUN_GATES", path)
    monkeypatch.setattr(
        driver,
        "run_gates_result",
        lambda _: dict(record={}, caps={}, failures=["failed"]),
    )
    with pytest.raises(SystemExit, match="failed"):
        driver.write_run_gates(SimpleNamespace(runs_root=tmp_path))
    assert not path.exists()
