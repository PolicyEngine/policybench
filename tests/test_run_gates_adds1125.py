"""The eleven run-folder gates of the 2026-11-26 board additions.

MOCK DATA: every run folder below is synthetic. Each mock run takes the first
three households of the frozen manifest and the real model cards at HEAD (a
tool-contract card, Gemini 4 Hydrogen's, and a JSON-contract card, Gemini 4
Carbon's), and invents every answer, ledger record, sidecar and log line. Each
gate is shown to pass on the clean run and to fail on a fault planted for it,
on both contracts. Nothing reads a real run folder unless PB_RELEASE_RUNS_ROOT
names one (test_the_real_runs_reprice_to_their_pinned_totals), and nothing
calls a provider.
"""

from __future__ import annotations

import copy
import csv
import io
import json
import os
import sys
from pathlib import Path

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import run_gates_adds1125 as gates  # noqa: E402

REPO = Path(__file__).resolve().parents[1]
MANIFEST = REPO / "paper/snapshot/20260501/us_scenarios.csv"
SPEC = json.loads((REPO / "docs/adds1125/spec.json").read_text())
HEAD = "0123456789abcdef0123456789abcdef01234567"
HEADER = [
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
    "live_calls",
    "cache_hit_calls",
    "live_elapsed_seconds",
]
# The two contracts: a mock run of each card's model.
KINDS = {"tool": "gemini-4-hydrogen", "json": "gemini-4-carbon"}


@pytest.fixture(scope="module")
def manifest(tmp_path_factory) -> Path:
    """The frozen manifest's first three households."""
    lines = MANIFEST.read_text().splitlines(keepends=True)
    path = tmp_path_factory.mktemp("manifest") / "us_scenarios.csv"
    path.write_text("".join(lines[:4]))
    return path


@pytest.fixture(scope="module")
def harness(manifest) -> gates.Harness:
    return gates.Harness.load(manifest)


def _value(variable: str, index: int) -> float:
    from policybench.spec import metric_type_for_output

    if metric_type_for_output(variable) == "binary":
        return float(index % 2)
    return float(1000 + 37 * index)


def _answer(variables, offset=0) -> dict:
    return {
        variable: {
            "value": int(v) if v.is_integer() else v,
            "explanation": f"MOCK reasoning for {variable}.\nvalue = {v:g}",
        }
        for i, variable in enumerate(variables)
        for v in [_value(variable, i + offset)]
    }


def _tool_response(outputs: dict, text: str | None = None) -> str:
    payload = {}
    if text is not None:
        payload["content"] = text
    payload["tool_calls"] = [
        {"name": "submit_outputs", "arguments": json.dumps({"outputs": outputs})}
    ]
    return json.dumps(payload)


def _json_response(outputs: dict, fenced: bool = False) -> str:
    text = json.dumps({"outputs": outputs})
    return f"```json\n{text}\n```" if fenced else text


class MockRun:
    """A synthetic supervised run folder and the spec block it satisfies."""

    def __init__(self, root: Path, kind: str, harness: gates.Harness):
        from policybench.config import MODELS, PRICE_OVERRIDES_PER_1M

        self.kind, self.model = kind, KINDS[kind]
        self.model_id = MODELS[self.model]
        self.card = harness.card(self.model)
        self.harness = harness
        self.runs_root = root / "runs"
        self.run_dir = self.runs_root / f"{kind}-runs" / kind / "run"
        (self.run_dir / "scenarios").mkdir(parents=True)
        start = self.card["initial_completion_budget_tokens"]
        ceiling = self.card["completion_budget_ceiling"]
        self.households = []
        self.exhausted = 0
        for index, scenario_id in enumerate(harness.scenario_ids):
            variables = harness.outputs[scenario_id]
            # The harness opens each request at the card's start raised for
            # the request's outputs (gates.start_budget).
            opening = gates.start_budget(self.model, list(variables))
            self.households.append(
                self._household(index, scenario_id, variables, opening, ceiling)
            )
        self.write()
        records = [r for h in self.households for r in h["records"]]
        self.block = {
            "model": self.model,
            "run": f"{kind}-runs/{kind}/run",
            "head": HEAD,
            "answer_contract": self.card["answer_contract"],
            "initial_completion_budget_tokens": start,
            "completion_budget_ceiling": ceiling,
            "input_ceiling_tokens": 1048576,
            "households": len(self.households),
            "outputs": sum(len(h["rows"]) for h in self.households),
            "spent_usd": round(self.spent, 4),
            "ledger_records": len(records),
            "provider_errors_without_model": 1,
            "priced_calls": len(records) - 1,
            "unknown_cost_calls": 1,
            "repriced_total_usd": round(self.spent, 4),
            "rates_per_1m": PRICE_OVERRIDES_PER_1M[self.model],
            "escalations": 1,
            "empty_responses": 1 if kind == "tool" else 2,
            "responses_with_text": 1 if kind == "tool" else 0,
            "exhausted_outputs": self.exhausted,
            "ruling": f"cap-{kind}",
            "sources": {"all": "MOCK"},
        }

    # One household per shape: an answer on the first request; an escalation
    # (the tool run answers at the second budget, the JSON run exhausts its
    # ceiling); and a provider error retried, answered with text beside the
    # tool call (tool) or inside a Markdown fence (JSON).
    def _household(self, index, scenario_id, variables, start, ceiling) -> dict:
        records, responses, outputs = [], [], _answer(variables, index)
        exhausted = False

        def record(status, budget, completion, **fields):
            costed = status != "provider_error"
            usage = {
                "prompt_tokens": 1200 if costed else None,
                "completion_tokens": completion if costed else None,
                "cached_prompt_tokens": None,
                "cache_write_prompt_tokens": None,
            }
            cost = None
            if costed:
                cost, _ = gates.reprice(self.model, self.model_id, usage)
            records.append(
                {
                    "attempt": fields.get("attempt", 1),
                    "cache_hit": False,
                    "cached_response_cost_usd": None,
                    "call_key": f"sync:{index:03d}{len(records):02d}{'0' * 26}",
                    "completion_budget_tokens": budget,
                    "cost_is_estimated": False if costed else None,
                    "elapsed_seconds": 12.5,
                    "error": None if costed else "Timeout: MOCK",
                    "escalated_from_budget_tokens": fields.get("came_from"),
                    "estimated_cost_usd": cost,
                    "mode": "sync",
                    "model": self.model,
                    "model_id": self.model_id,
                    "phase": "initial",
                    "provider_reported_cost_usd": None,
                    "provider_resolved_model": (
                        self.model_id.split("/")[-1] if costed else None
                    ),
                    "provider_response_id": (
                        f"resp_{index}_{len(records)}" if costed else None
                    ),
                    "provider_system_fingerprint": None,
                    "reasoning_tokens": None,
                    "reconstructed_cost_usd": cost,
                    "request_completed_at": 1794836536.5 + len(records),
                    "request_started_at": 1794836524.0 + len(records),
                    "scenario_id": scenario_id,
                    "status": status,
                    "total_cost_usd": cost,
                    "total_tokens": (1200 + completion) if costed else None,
                    "variables": list(variables),
                    **usage,
                }
            )

        if index == 0:
            record("ok", start, 2000)
            responses.append(
                _tool_response(outputs)
                if self.kind == "tool"
                else _json_response(outputs)
            )
        elif index == 1:
            record("parse_error", start, start)
            if self.kind == "tool":
                record("ok", min(2 * start, ceiling), 3000, came_from=start)
                responses.append(_tool_response(outputs))
            else:
                record("parse_error", ceiling, ceiling, came_from=start)
                exhausted = True
        else:
            record("provider_error", start, 0)
            record("ok", start, 2500, attempt=2)
            responses.append(
                _tool_response(outputs, text="MOCK text beside the call")
                if self.kind == "tool"
                else _json_response(outputs, fenced=True)
            )
        raw = (
            responses[0]
            if len(responses) == 1
            else (json.dumps({"responses": responses}) if responses else "")
        )
        rows = []
        for variable in variables:
            entry = outputs[variable]
            rows.append(
                {
                    "call_id": f"call-{index}",
                    "model": self.model,
                    "scenario_id": scenario_id,
                    "variable": variable,
                    "prediction": "" if exhausted else repr(float(entry["value"])),
                    "explanation": "" if exhausted else entry["explanation"],
                    "failure_source": gates.EXHAUSTED if exhausted else "",
                    "raw_response": raw,
                    "error": "budget_exhausted_at_ceiling: MOCK" if exhausted else "",
                    "elapsed_seconds": "0.6944444444444444",
                    "request_started_at": "1794836524.0",
                    "request_completed_at": "1794836536.5",
                    "prompt_tokens": "1200.0",
                    "completion_tokens": "2000.0",
                    "total_tokens": "3200.0",
                    "reasoning_tokens": "",
                    "cached_prompt_tokens": "",
                    "cache_write_prompt_tokens": "",
                    "provider_reported_cost_usd": "",
                    "reconstructed_cost_usd": "0.0011111111111111111",
                    "total_cost_usd": "0.0011111111111111111",
                    "cost_is_estimated": "False",
                    "estimated_cost_usd": "0.0011111111111111111",
                    "provider_response_id": f"resp_{index}",
                    "provider_system_fingerprint": "",
                    "provider_resolved_model": self.model_id.split("/")[-1],
                    "live_calls": "1",
                    "cache_hit_calls": "0",
                    "live_elapsed_seconds": "0.6944444444444444",
                }
            )
        if exhausted:
            self.exhausted += len(rows)
        meta = {
            "scenario_hash": self.harness.scenario_hash(index),
            "programs": self.harness.programs[scenario_id],
            "models": {self.model: self.model_id},
            "response_contract": gates.response_contract(),
            "completion_budget_escalation": {
                "model_ceilings": {self.model: ceiling},
            },
            "treatment": {
                self.model: {
                    name: self.card[key] for name, key in gates.TREATMENT_FIELDS.items()
                }
            },
            "budget_escalation_count": int(index == 1),
        }
        return {"records": records, "rows": rows, "meta": meta}

    @property
    def spent(self) -> float:
        return sum(
            r["total_cost_usd"]
            for h in self.households
            for r in h["records"]
            if r["total_cost_usd"] is not None
        )

    def write(self) -> None:
        scenarios = self.run_dir / "scenarios"
        all_rows = []
        for index, household in enumerate(self.households):
            base = scenarios / f"scenario_{index:03d}.csv"
            base.write_text(_csv_text(household["rows"]))
            Path(f"{base}.spend.jsonl").write_text(
                "".join(
                    json.dumps(r, separators=(",", ":"), sort_keys=True) + "\n"
                    for r in household["records"]
                )
            )
            Path(f"{base}.meta.json").write_text(json.dumps(household["meta"]))
            base.with_suffix(".log").write_text("MOCK worker log\n")
            all_rows += household["rows"]
        (self.run_dir / "predictions.csv").write_text(_csv_text(all_rows))
        (self.run_dir / "policyengine_provenance.json").write_text("{}\n")
        state = {
            "model": self.model,
            "total": len(self.households),
            "completed": len(self.households),
            "stopped_reason": None,
            "failed_counts": {},
            "spent_usd": round(self.spent, 4),
            "budget_escalation_count": 1,
            "workload": self.harness.workload,
            "treatment_fingerprint": {"model_id": self.model_id},
        }
        (self.run_dir / "run_state.json").write_text(json.dumps(state))
        (self.run_dir.parent / "supervisor.log").write_text(
            f"=== 2026-11-16T13:25:08Z start head {HEAD} tree clean checkout /mock\n"
            "=== 2026-11-16T13:25:08Z model MOCK workers 2\n"
            "worker output\n"
            "=== 2026-11-16T14:51:51Z exited rc=0; check it with check_board_run.py\n"
        )

    def path(self, index: int, suffix: str = "") -> Path:
        return self.run_dir / "scenarios" / f"scenario_{index:03d}.csv{suffix}"

    def spec(self, **cap) -> dict:
        return {
            "runs": {self.kind: copy.deepcopy(self.block)},
            "caps": {
                f"cap-{self.kind}": {
                    "cap_usd": 60.0,
                    "models": [self.kind],
                    "outside_runs_usd": 0.5,
                    "verified_bound_usd": None,
                    "sources": {"all": "MOCK"},
                    **cap,
                }
            },
        }


def _csv_text(rows: list[dict]) -> str:
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=HEADER, lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    return buffer.getvalue()


def _edit_csv(path: Path, edit) -> None:
    header, rows = gates.read_csv(path)
    edit(rows)
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=header, lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    path.write_text(buffer.getvalue())


def _edit_both(run: MockRun, index: int, edit) -> None:
    """Edit a household file and predictions.csv alike, so gate 11 holds."""
    _edit_csv(run.path(index), edit)
    all_rows = []
    for i in range(len(run.households)):
        all_rows += gates.read_csv(run.path(i))[1]
    (run.run_dir / "predictions.csv").write_text(_csv_text(all_rows))


def _ledger(run: MockRun, index: int) -> list[dict]:
    return [
        json.loads(line)
        for line in run.path(index, ".spend.jsonl").read_text().splitlines()
    ]


def _write_ledger(run: MockRun, index: int, records: list[dict]) -> None:
    run.path(index, ".spend.jsonl").write_text(
        "".join(
            json.dumps(r, separators=(",", ":"), sort_keys=True) + "\n" for r in records
        )
    )


def _edit_ledger(run: MockRun, index: int, edit) -> None:
    records = _ledger(run, index)
    edit(records)
    _write_ledger(run, index, records)


def _edit_json(path: Path, edit) -> None:
    value = json.loads(path.read_text())
    edit(value)
    path.write_text(json.dumps(value))


@pytest.fixture(params=sorted(KINDS))
def run(request, tmp_path, harness) -> MockRun:
    return MockRun(tmp_path, request.param, harness)


def failures(run: MockRun, harness, block=None) -> dict[str, list[str]]:
    block = run.block if block is None else block
    report = gates.check_run(run.kind, run.model, run.runs_root, block, harness)
    return report.failures


def test_the_mock_runs_pass_every_gate(run, harness):
    """The clean mock run of each contract passes all eleven gates."""
    assert failures(run, harness) == {}
    record = gates.run_gates(
        run.spec(), {run.kind: run.model}, run.runs_root, harness.manifest
    )
    assert record["failures"] == []
    assert gates.record_passes(record["record"])


def test_the_mock_runs_take_each_contracts_shapes(run, harness):
    """The fixture holds what the gates must allow: an empty length-truncated
    response, a provider error retried at the same budget, an escalation, and
    (tool) text beside the call or (JSON) a fenced answer; the JSON run also
    leaves a household at its ceiling."""
    responses = [
        gates.split_responses(h["rows"][0]["raw_response"]) for h in run.households
    ]
    if run.kind == "tool":
        assert [len(r) for r in responses] == [1, 1, 1]
        assert json.loads(responses[2][0])["content"]
        assert run.exhausted == 0
    else:
        assert [len(r) for r in responses] == [1, 0, 1]
        assert responses[2][0].startswith("```json")
        assert run.exhausted == len(run.households[1]["rows"]) > 0


# --- Each gate fails on its planted fault, on both contracts ---------------


def _resume(run):
    log = run.run_dir.parent / "supervisor.log"
    lines = log.read_text().splitlines(keepends=True)
    lines.insert(2, f"=== 2026-11-16T14:00:00Z resume head {HEAD} tree clean\n")
    log.write_text("".join(lines))


def _rc1(run):
    log = run.run_dir.parent / "supervisor.log"
    log.write_text(log.read_text().replace("exited rc=0", "exited rc=1"))


def _other_head(run):
    log = run.run_dir.parent / "supervisor.log"
    log.write_text(log.read_text().replace(HEAD, "f" * 40, 1))


def _failed_counts(run):
    _edit_json(
        run.run_dir / "run_state.json", lambda s: s.update(failed_counts={"1": 1})
    )


def _spent_text(run):
    _edit_json(
        run.run_dir / "run_state.json",
        lambda s: s.update(spent_usd=str(s["spent_usd"])),
    )


def _spent_off(run):
    _edit_json(
        run.run_dir / "run_state.json", lambda s: s.update(spent_usd=s["spent_usd"] + 1)
    )


def _bad_line(run):
    path = run.path(0, ".spend.jsonl")
    path.write_text(path.read_text() + "not json\n")


def _dropped_record(run):
    _edit_ledger(run, 0, lambda records: records.clear())


def _wrong_model_id(run):
    _edit_ledger(run, 0, lambda r: r[0].update(model_id="gemini/gemini-4-argon"))


def _estimated(run):
    _edit_ledger(run, 0, lambda r: r[0].update(cost_is_estimated=True))


def _renamed_tool(run):
    def edit(rows):
        for row in rows:
            payload = json.loads(row["raw_response"])
            if "tool_calls" in payload:
                payload["tool_calls"][0]["name"] = "submit_answer"
            else:
                payload = {
                    "tool_calls": [{"name": "submit_outputs", "arguments": "{}"}]
                }
            row["raw_response"] = json.dumps(payload)

    _edit_both(run, 0, edit)


def _moved_value(run):
    def edit(rows):
        rows[0]["prediction"] = repr(float(rows[0]["prediction"]) + 1)

    _edit_both(run, 0, edit)


def _prose(run):
    """JSON: a response that is prose. Tool: a response lost from a
    household that has no length-truncated request to explain it."""

    def edit(rows):
        for row in rows:
            row["raw_response"] = "The answers are below." if run.kind == "json" else ""

    _edit_both(run, 0, edit)


def _jump(run):
    ceiling = run.card["completion_budget_ceiling"]
    start = run.card["initial_completion_budget_tokens"]

    def edit(records):
        records[1]["completion_budget_tokens"] = ceiling
        records[1]["escalated_from_budget_tokens"] = start // 2

    _edit_ledger(run, 1, edit)


def _late_start(run):
    """The household's first request opens above the card's start."""
    _edit_ledger(
        run,
        0,
        lambda r: r[0].update(
            completion_budget_tokens=r[0]["completion_budget_tokens"] + 1024
        ),
    )


def _exhausted_low(run):
    def edit(rows):
        rows[0]["failure_source"] = gates.EXHAUSTED
        rows[0]["prediction"] = ""
        rows[0]["explanation"] = ""

    _edit_both(run, 0, edit)


def _scenario_hash(run):
    _edit_json(run.path(0, ".meta.json"), lambda m: m.update(scenario_hash="0" * 64))


def _prompt_hash(run):
    _edit_json(
        run.path(2, ".meta.json"),
        lambda m: m["response_contract"].update(prompt_template_sha256="0" * 64),
    )


def _doubled_cost(run):
    _edit_ledger(
        run, 0, lambda r: r[0].update(total_cost_usd=2 * r[0]["total_cost_usd"])
    )


def _costed_without_tokens(run):
    _edit_ledger(run, 0, lambda r: r[0].update(prompt_tokens=None))


def _explanation_cell(run):
    path = run.run_dir / "predictions.csv"
    _edit_csv(path, lambda rows: rows[0].update(explanation="MOCK edited"))


def _retry_artifact(run):
    (run.run_dir / "row_repair_predictions.csv").write_text("model\n")


def _row_repair_beside(run):
    """A row repair's output in the run's model folder, beside the run."""
    (run.run_dir.parent / "repair").mkdir()
    (run.run_dir.parent / "repair" / "row_repair_predictions.csv").write_text("x\n")


def _retry_beside(run):
    """A response retry's manifests beside the run."""
    (run.run_dir.parent / "retry" / "scenario_manifests").mkdir(parents=True)


def _number_text(run):
    path = run.run_dir / "predictions.csv"
    _edit_csv(path, lambda rows: rows[0].update(prediction=rows[0]["prediction"] + "1"))


FAULTS = {
    "1": [_resume, _rc1, _other_head, _failed_counts],
    "2": [_spent_text, _spent_off],
    "3": [_bad_line, _dropped_record],
    "4": [_wrong_model_id, _estimated],
    "5": [_renamed_tool, _moved_value],
    "6": [_prose],
    "7": [_jump, _late_start, _exhausted_low],
    "8": [_scenario_hash, _prompt_hash],
    "9": [_doubled_cost, _costed_without_tokens],
    "11": [
        _explanation_cell,
        _retry_artifact,
        _row_repair_beside,
        _retry_beside,
        _number_text,
    ],
}


@pytest.mark.parametrize(
    ("gate", "fault"),
    [(gate, fault) for gate, faults in FAULTS.items() for fault in faults],
    ids=[
        f"{gate}-{fault.__name__}"
        for gate, faults in FAULTS.items()
        for fault in faults
    ],
)
def test_each_gate_fails_on_its_planted_fault(run, harness, gate, fault):
    """Every gate refuses its own fault, on a tool-contract and a
    JSON-contract run, and the step's record then fails."""
    fault(run)
    found = failures(run, harness)
    assert gate in found, (gate, found)
    record = gates.run_gates(
        run.spec(), {run.kind: run.model}, run.runs_root, harness.manifest
    )
    assert any(f" gate {gate} " in line for line in record["failures"])
    assert not gates.record_passes(record["record"])


def test_gate_10_bounds_each_unknown_call_at_its_ceilings(run, harness):
    """The unknown-cost call counts at the whole input window and its output
    budget, never at $0, and the cap gate fails once the bound passes it."""
    from policybench.config import PRICE_OVERRIDES_PER_1M

    rates = PRICE_OVERRIDES_PER_1M[run.model]
    unknown = run.households[2]["records"][0]
    assert unknown["total_cost_usd"] is None
    budget = unknown["completion_budget_tokens"]
    expected = (1048576 * rates["input"] + budget * rates["output"]) / 1e6
    report = gates.check_run(run.kind, run.model, run.runs_root, run.block, harness)
    assert report.unknown_bound_usd == pytest.approx(expected, abs=1e-9)
    assert report.known_usd == pytest.approx(run.spent, abs=1e-9)
    bound = report.known_usd + report.unknown_bound_usd + 0.5
    caps = gates.cap_bounds({run.kind: report}, run.spec())
    assert caps[f"cap-{run.kind}"]["bound_usd"] == pytest.approx(bound, abs=1e-6)
    assert caps[f"cap-{run.kind}"]["problems"] == []
    tight = gates.cap_bounds({run.kind: report}, run.spec(cap_usd=bound - 0.01))
    assert tight[f"cap-{run.kind}"]["problems"]
    verified = gates.cap_bounds(
        {run.kind: report}, run.spec(verified_bound_usd=bound - 0.01)
    )
    assert verified[f"cap-{run.kind}"]["problems"]
    record = gates.run_gates(
        run.spec(cap_usd=bound - 0.01),
        {run.kind: run.model},
        run.runs_root,
        harness.manifest,
    )
    assert any("gate 10" in line for line in record["failures"])
    assert not gates.record_passes(record["record"])


def test_gate_10_never_bounds_an_unknown_call_at_zero(run, harness):
    """An unknown-cost call that records no budget takes the card's ceiling."""
    record = run.households[2]["records"][0]
    assert record["total_cost_usd"] is None
    bare = dict(record, completion_budget_tokens=None)
    with_budget = gates.unknown_call_bound(run.model, run.model_id, record, run.block)
    at_ceiling = gates.unknown_call_bound(run.model, run.model_id, bare, run.block)
    assert 0 < with_budget <= at_ceiling


@pytest.mark.parametrize(
    "figure",
    [
        "spent_usd",
        "ledger_records",
        "provider_errors_without_model",
        "priced_calls",
        "repriced_total_usd",
        "escalations",
        "empty_responses",
        "responses_with_text",
        "exhausted_outputs",
        "outputs",
    ],
)
def test_a_figure_off_the_spec_fails_its_gate(run, harness, figure):
    block = copy.deepcopy(run.block)
    block[figure] = block[figure] + 1
    assert failures(run, harness, block)


@pytest.mark.parametrize(
    "field",
    [
        "answer_contract",
        "initial_completion_budget_tokens",
        "completion_budget_ceiling",
    ],
)
def test_the_spec_must_follow_the_card(run, harness, field):
    """The contract, start budget and ceiling come from the card at HEAD;
    a spec that names others is refused."""
    block = copy.deepcopy(run.block)
    block[field] = (
        "tool"
        if block[field] == "json"
        else ("json" if block[field] == "tool" else block[field] * 2)
    )
    assert "card" in failures(run, harness, block)


def test_a_spec_placeholder_stops_every_gate_before_any_read(run, harness, tmp_path):
    spec = run.spec()
    spec["runs"][run.kind]["spent_usd"] = "[LEAD: the run's spend]"
    with pytest.raises(SystemExit, match="LEAD"):
        gates.run_gates(spec, {run.kind: run.model}, tmp_path / "nowhere", MANIFEST)
    spec = run.spec(outside_runs_usd="[LEAD: spend outside the runs]")
    with pytest.raises(SystemExit, match="LEAD"):
        gates.run_gates(spec, {run.kind: run.model}, tmp_path / "nowhere", MANIFEST)


def test_a_harness_override_in_the_environment_stops_the_gates(
    run, harness, monkeypatch
):
    monkeypatch.setenv("POLICYBENCH_CONTRACT_OVERRIDE", "json")
    with pytest.raises(SystemExit, match="POLICYBENCH_CONTRACT_OVERRIDE"):
        gates.run_gates(run.spec(), {run.kind: run.model}, run.runs_root, MANIFEST)


def test_the_gates_allow_float_reserialization_but_not_text_changes(run, harness):
    """predictions.csv may differ from the household files in a number's last
    digits (pandas rewrites them) but never in a text column."""
    path = run.run_dir / "predictions.csv"

    def reserialize(rows):
        for row in rows:
            row["total_cost_usd"] = repr(float(row["total_cost_usd"]) * (1 + 2e-16))
            row["request_started_at"] = row["request_started_at"].removesuffix(".0")

    _edit_csv(path, reserialize)
    assert failures(run, harness) == {}
    _edit_csv(path, lambda rows: rows[0].update(total_cost_usd="0.0012"))
    assert "11" in failures(run, harness)


@settings(max_examples=200, deadline=None)
@given(data=st.data())
def test_the_strict_ledger_read_never_skips_a_line(harness, data):
    """Hypothesis: after any one byte of a mock ledger changes, either the
    strict read reports a problem (and gate 3 fails on it) or the records it
    returns write back to exactly the changed text: no line is dropped or
    read loosely, as read_spend_ledger would."""
    kind = data.draw(st.sampled_from(sorted(KINDS)))
    household = data.draw(st.integers(0, 2))
    records = LEDGERS[kind][household]
    original = "".join(
        json.dumps(r, separators=(",", ":"), sort_keys=True) + "\n" for r in records
    ).encode()
    where = data.draw(st.integers(0, len(original) - 1))
    changed = bytearray(original)
    changed[where] ^= data.draw(st.integers(1, 255))
    try:
        text = bytes(changed).decode("utf-8")
    except UnicodeDecodeError:
        return  # read_run's read_text raises: the gates stop on it
    parsed, problems = gates.parse_ledger(text)
    if problems:
        return
    assert (
        "".join(
            json.dumps(r, separators=(",", ":"), sort_keys=True) + "\n" for r in parsed
        )
        == text
    )


@pytest.fixture(scope="module", autouse=True)
def _ledgers(tmp_path_factory, harness):
    """The mock runs' ledgers, built once for the Hypothesis property."""
    for kind in KINDS:
        root = tmp_path_factory.mktemp(f"ledgers-{kind}")
        LEDGERS[kind] = [h["records"] for h in MockRun(root, kind, harness).households]


LEDGERS: dict[str, list[list[dict]]] = {}


def test_a_ledger_line_the_strict_read_refuses_fails_gate_3(run, harness):
    path = run.path(1, ".spend.jsonl")
    lines = path.read_text().splitlines(keepends=True)
    path.write_text(lines[0].replace('":', '": ', 1) + "".join(lines[1:]))
    assert gates.parse_ledger(path.read_text())[1]
    assert "3" in failures(run, harness)


# --- The real spec ------------------------------------------------------------


def test_the_spec_names_each_run_once_with_its_cap():
    import finish_adds1125 as driver

    assert set(SPEC["runs"]) == set(driver.MODELS)
    for slug, block in SPEC["runs"].items():
        assert set(block) == gates.RUN_KEYS, slug
        assert block["model"] == driver.MODELS[slug]
        assert block["run"].endswith(f"/{slug}/run")
        assert block["households"] == 100 and block["outputs"] == 1984
    assert {r: sorted(c["models"]) for r, c in SPEC["caps"].items()} == {
        "d2873": ["carbon", "hydrogen"],
        "d3214": ["astra", "sol"],
        "d3251": ["neon"],
    }
    assert {r: c["cap_usd"] for r, c in SPEC["caps"].items()} == {
        "d2873": 60.0,
        "d3214": 40.0,
        "d3251": 120.0,
    }
    assert SPEC["caps"]["d2873"]["verified_bound_usd"] == 54.495381


def test_carbon_stays_at_novembers_rates_and_both_totals_are_pinned():
    """Carbon's run ended 2026-11-16, so its row prices at November's
    $2/$10/$0.10 per 1M. The spec pins Carbon's repriced total at $13.7955
    and Hydrogen's at $19.1865; gate 9 compares the config's rates with the
    spec's and the repriced total with the pin, so a config change that
    would reprice either run fails here and in the gate."""
    from policybench.config import PRICE_OVERRIDES_PER_1M

    runs = SPEC["runs"]
    assert runs["carbon"]["rates_per_1m"] == {
        "input": 2.0,
        "output": 10.0,
        "cache_read": 0.1,
    }
    assert (
        runs["carbon"]["repriced_total_usd"],
        runs["hydrogen"]["repriced_total_usd"],
    ) == (
        13.7955,
        19.1865,
    )
    for slug in ("carbon", "hydrogen", "sol", "astra", "neon"):
        assert (
            PRICE_OVERRIDES_PER_1M[runs[slug]["model"]] == runs[slug]["rates_per_1m"]
        ), slug


def test_decembers_carbon_rates_fail_the_pricing_gate(tmp_path, harness, monkeypatch):
    """A JSON-contract mock run priced at Carbon's rates fails gate 9 once the
    config moves Carbon to December's $4/$20/$0.20."""
    from policybench.config import PRICE_OVERRIDES_PER_1M

    run = MockRun(tmp_path, "json", harness)
    assert failures(run, harness) == {}
    monkeypatch.setitem(
        PRICE_OVERRIDES_PER_1M,
        "gemini-4-carbon",
        {"input": 4.0, "output": 20.0, "cache_read": 0.2},
    )
    assert "9" in failures(run, harness)


@pytest.mark.skipif(
    not os.environ.get("PB_RELEASE_RUNS_ROOT"),
    reason="reads the real run folders only when PB_RELEASE_RUNS_ROOT names them",
)
def test_the_real_runs_reprice_to_their_pinned_totals():
    """The lead's check on the real folders (not run by the builder): Carbon
    reprices to $13.7955 and Hydrogen to $19.1865 at the config's rates."""
    root = Path(os.environ["PB_RELEASE_RUNS_ROOT"])
    harness = gates.Harness.load(MANIFEST)
    for slug in ("carbon", "hydrogen"):
        block = SPEC["runs"][slug]
        data = gates.read_run(
            slug, block["model"], root / block["run"], harness.scenario_ids
        )
        known, _ = gates.run_bound(data, block)
        assert round(known, 4) == block["repriced_total_usd"], slug
