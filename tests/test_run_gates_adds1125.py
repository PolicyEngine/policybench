"""The eleven run-folder gates of the 2026-11-26 board additions.

MOCK DATA: every run folder below is synthetic. Each mock run takes the first
three households of the frozen manifest and the real model card at HEAD, in
the shape of one of the five board runs:

- Gemini 4 Hydrogen (tool contract) and Gemini 4 Carbon (JSON contract, a
  household left at its 32,768 ceiling), under the Carbon and Hydrogen
  launcher's log lines;
- GPT-6.2 Sol and Astra (tool contract, 128,000 ceiling), under the GPT-6.2
  launcher's start and exit lines;
- Gemini 4 Neon (tool contract, starting at its 65,536 ceiling, a household
  left there by its one request), under the Neon launcher's lines.

Every answer, ledger record, sidecar and log line is invented. Each check of
each gate is shown to fail on a fault planted for it, on every shape the
fault applies to (review r1, r1-gates-2). The mocks open each request at the
card's start, cost each call and write each sidecar's response contract from
the literals below (CARDS, RATES, CONTRACT), which come from the spec's run
blocks, the config's price comments and the runs' reads, so the tests at the
end hold the harness helpers the gates use to those literals (review r1,
r1-tests-docs-5). Nothing reads a real run folder unless PB_RELEASE_RUNS_ROOT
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
# Each board run's model and the launcher whose log lines its mock writes.
SHAPES = {
    "carbon": ("gemini-4-carbon", "carbon"),
    "hydrogen": ("gemini-4-hydrogen", "carbon"),
    "sol": ("gpt-6.2-sol", "gpt"),
    "astra": ("gpt-6.2-astra", "gpt"),
    "neon": ("gemini-4-neon", "neon"),
}
# Each card's contract, start budget and ceiling, and the model's input
# window, as the spec's run blocks and the runs' reads give them.
CARDS = {
    "carbon": ("json", 16384, 32768, 1048576),
    "hydrogen": ("tool", 16384, 65536, 1048576),
    "sol": ("tool", 16384, 128000, 922000),
    "astra": ("tool", 16384, 128000, 922000),
    "neon": ("tool", 65536, 65536, 1048576),
}
# The config's override rates per 1M tokens (policybench/config.py's comments
# give each provider page), and for an unknown-cost call at the GPT-6.2 input
# window, the rates "for the whole request above 272k input tokens": the
# long-context cache write and output.
RATES = {
    "carbon": {"input": 2.0, "output": 10.0, "cache_read": 0.1},
    "hydrogen": {"input": 1.5, "output": 7.5, "cache_read": 0.075},
    "sol": {"input": 2.0, "output": 10.0, "cache_read": 0.1},
    "astra": {"input": 8.0, "output": 40.0, "cache_read": 0.4},
    "neon": {"input": 3.0, "output": 15.0, "cache_read": 0.15},
}
LONG_CONTEXT = {"sol": (5.0, 15.0), "astra": (20.0, 60.0)}
# The response contract every run's sidecars record (the reads' gate 8 rows).
CONTRACT = {
    "prompt_contract_version": "2026-08-09-v2-scoring-contract",
    "answer_function_name": "submit_outputs",
    "explanation_function_name": "submit_explanations",
    "response_shape": "outputs.{variable}.{value,explanation}",
    "explanation_value_contract": "terminal explanation value equals numeric value",
    "prompt_template_sha256": (
        "aa2f0c617227717ad1a923d5ac7b5579a8ae6b291d03d1c03845396e252d7d25"
    ),
    "benchmark_spec_sha256": (
        "89067ba731e85b2948f4b9d8a1ed6da1a841a519d50288a4db0a4202cee285e7"
    ),
}
ALL = tuple(sorted(SHAPES))
CARBON_LOG = ("carbon", "hydrogen")
TIMED_LOG = ("astra", "neon", "sol")
TOOL = ("astra", "hydrogen", "neon", "sol")
ESCALATING = ("astra", "carbon", "hydrogen", "sol")
EXHAUSTING = ("carbon", "neon")
TRIPLING = ("astra", "hydrogen", "sol")  # 3 x start stays under the ceiling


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


def _cost(slug: str, prompt: int, completion: int) -> float:
    """A call's cost at the config's rates, by hand (no cache)."""
    rates = RATES[slug]
    return (prompt * rates["input"] + completion * rates["output"]) / 1e6


def _log(slug: str, model: str) -> str:
    """The supervisor.log lines each launcher writes for a run that went
    start to finish (~/reviews/policybench-gemini-4-carbon/board-run/carbon/
    launch_board_run.sh, ~/reviews/policybench-gpt-6-2-astra/board-run/
    launch_board_run.sh:35-38, ~/reviews/policybench-gemini-4-neon/board-run/
    launch_board_run.sh:520-525)."""
    launcher = SHAPES[slug][1]
    if launcher == "carbon":
        lines = [
            f"=== 2026-11-16T13:25:08Z start head {HEAD} tree clean checkout /mock",
            f"=== 2026-11-16T13:25:08Z model {model} workers 2 budget-usd 25 (MOCK)",
            "=== 2026-11-16T13:25:08Z free 120 GB; power: AC (MOCK)",
            "=== 2026-11-16T13:25:09Z preflight MOCK ok",
            "=== 2026-11-16T13:25:09Z watchdog: supervisor pid 123 (MOCK)",
            "worker output",
            "=== 2026-11-16T14:51:50Z CSV and JSON files written in the 15 seconds "
            "before the end (MOCK): run_state.json",
            "=== 2026-11-16T14:51:51Z disk: the last measurement that passed (MOCK)",
            "=== 2026-11-16T14:51:51Z exited rc=0; check it with check_board_run.py "
            "/mock",
        ]
    elif launcher == "gpt":
        lines = [
            f"=== 2026-11-19T22:44:04Z start {model} head {HEAD} dirty 0 budget 25 "
            "workers 2",
            "Provider List: https://docs.litellm.ai/docs/providers",
            "worker output",
            f"=== 2026-11-19T23:12:13Z exited rc=0 head {HEAD} dirty 0",
        ]
    else:
        lines = [
            f"=== 2026-11-24T18:00:00Z start {model} head {HEAD} dirty 0 budget 100 "
            "workers 2 rounds 2 hard-stop 110 ruling MOCK manifest MOCK",
            "=== 2026-11-24T18:00:01Z watchdog: supervisor pid 123 in process group "
            "123 (MOCK)",
            "worker output",
            "=== 2026-11-24T20:31:00Z watchdog: last reading $1 (MOCK)",
            f"=== 2026-11-24T20:31:05Z exited rc=0 head {HEAD} dirty 0",
        ]
    return "\n".join(lines) + "\n"


class MockRun:
    """A synthetic supervised run folder in one board run's shape, and the
    spec block it satisfies."""

    def __init__(self, root: Path, slug: str, harness: gates.Harness):
        from policybench.config import MODELS

        self.slug, (self.model, self.launcher) = slug, SHAPES[slug]
        self.model_id = MODELS[self.model]
        self.contract, start, ceiling, window = CARDS[slug]
        self.card = harness.card(self.model)
        self.harness = harness
        self.runs_root = root / "runs"
        self.run_dir = self.runs_root / f"{slug}-runs" / slug / "run"
        (self.run_dir / "scenarios").mkdir(parents=True)
        self.households = []
        self.exhausted = 0
        for index, scenario_id in enumerate(harness.scenario_ids):
            variables = harness.outputs[scenario_id]
            self.households.append(
                self._household(index, scenario_id, variables, start, ceiling)
            )
        self.write()
        records = [r for h in self.households for r in h["records"]]
        self.block = {
            "model": self.model,
            "run": f"{slug}-runs/{slug}/run",
            "head": HEAD,
            "answer_contract": self.contract,
            "initial_completion_budget_tokens": start,
            "completion_budget_ceiling": ceiling,
            "input_ceiling_tokens": window,
            "households": len(self.households),
            "outputs": sum(len(h["rows"]) for h in self.households),
            "spent_usd": round(self.spent, 4),
            "ledger_records": len(records),
            "provider_errors_without_model": 1,
            "priced_calls": len(records) - 1,
            "unknown_cost_calls": 1,
            "repriced_total_usd": round(self.spent, 4),
            "rates_per_1m": dict(RATES[slug]),
            "escalations": self.escalations,
            "empty_responses": 2 if self.contract == "json" else 1,
            "responses_with_text": 1 if self.contract == "tool" else 0,
            "exhausted_outputs": self.exhausted,
            "ruling": f"cap-{slug}",
            "sources": {"all": "MOCK"},
        }

    @property
    def escalations(self) -> int:
        return int(self.slug in ESCALATING)

    # One household per shape: an answer on the first request; a
    # length-truncated request (the tool runs that start below their ceiling
    # answer at the doubled budget, Carbon exhausts its ceiling, and Neon's one
    # request at its ceiling uses all of it); and a provider error retried,
    # answered with text beside the tool call (tool) or inside a Markdown
    # fence (JSON).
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
            cost = _cost(self.slug, 1200, completion) if costed else None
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

        tool = self.contract == "tool"
        if index == 0:
            record("ok", start, 2000)
            responses.append(
                _tool_response(outputs) if tool else _json_response(outputs)
            )
        elif index == 1:
            if start >= ceiling:
                record("parse_error", ceiling, ceiling)
                exhausted = True
            elif tool:
                record("parse_error", start, start)
                record("ok", min(2 * start, ceiling), 3000, came_from=start)
                responses.append(_tool_response(outputs))
            else:
                record("parse_error", start, start)
                record("parse_error", ceiling, ceiling, came_from=start)
                exhausted = True
        else:
            record("provider_error", start, 0)
            record("ok", start, 2500, attempt=2)
            responses.append(
                _tool_response(outputs, text="MOCK text beside the call")
                if tool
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
            "response_contract": dict(CONTRACT),
            "completion_budget_escalation": {
                "model_ceilings": {self.model: ceiling},
            },
            "treatment": {
                self.model: {
                    name: self.card[key] for name, key in gates.TREATMENT_FIELDS.items()
                }
            },
            "budget_escalation_count": int(index == 1 and self.escalations > 0),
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
            "budget_escalation_count": self.escalations,
            "workload": self.harness.workload,
            "treatment_fingerprint": {"model_id": self.model_id},
        }
        (self.run_dir / "run_state.json").write_text(json.dumps(state))
        self.log.write_text(_log(self.slug, self.model))

    @property
    def log(self) -> Path:
        return self.run_dir.parent / "supervisor.log"

    def path(self, index: int, suffix: str = "") -> Path:
        return self.run_dir / "scenarios" / f"scenario_{index:03d}.csv{suffix}"

    def spec(self, **cap) -> dict:
        return {
            "runs": {self.slug: copy.deepcopy(self.block)},
            "caps": {
                f"cap-{self.slug}": {
                    "cap_usd": 60.0,
                    "models": [self.slug],
                    "outside_runs_usd": 0.5,
                    "verified_bound_usd": None,
                    "sources": {"all": "MOCK"},
                    **cap,
                }
            },
        }

    def rulings(self, **cap) -> dict:
        """The mock's rulings, as RULING_CAPS holds Max's."""
        return {
            f"cap-{self.slug}": {
                "cap_usd": 60.0,
                "models": [self.slug],
                "verified_bound_usd": None,
                **cap,
            }
        }


def _csv_text(rows: list[dict], header=HEADER) -> str:
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=header, lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    return buffer.getvalue()


def _edit_csv(path: Path, edit) -> None:
    header, rows = gates.read_csv(path)
    edit(rows)
    path.write_text(_csv_text(rows, header))


def _rebuild_predictions(run: MockRun) -> None:
    all_rows = []
    for i in range(len(run.households)):
        all_rows += gates.read_csv(run.path(i))[1]
    (run.run_dir / "predictions.csv").write_text(_csv_text(all_rows))


def _edit_both(run: MockRun, index: int, edit) -> None:
    """Edit a household file and predictions.csv alike, so gate 11 holds."""
    _edit_csv(run.path(index), edit)
    _rebuild_predictions(run)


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


def _edit_log(run: MockRun, edit) -> None:
    lines = run.log.read_text().splitlines()
    edit(lines)
    run.log.write_text("\n".join(lines) + "\n")


def _before_exit(run: MockRun, *added: str) -> None:
    """Lines written before the log's exit line."""

    def edit(lines):
        lines[len(lines) - 1 : len(lines) - 1] = list(added)

    _edit_log(run, edit)


def _tool_payload(row: dict) -> tuple[dict, dict]:
    payload = json.loads(row["raw_response"])
    return payload, json.loads(payload["tool_calls"][0]["arguments"])


@pytest.fixture(params=ALL)
def run(request, tmp_path, harness) -> MockRun:
    return MockRun(tmp_path, request.param, harness)


def failures(run: MockRun, harness, block=None) -> dict[str, list[str]]:
    block = run.block if block is None else block
    report = gates.check_run(run.slug, run.model, run.runs_root, block, harness)
    return report.failures


def test_the_mock_runs_pass_every_gate(run, harness):
    """The clean mock run of each shape passes all eleven gates."""
    assert failures(run, harness) == {}
    record = gates.run_gates(
        run.spec(),
        {run.slug: run.model},
        run.runs_root,
        harness.manifest,
        run.rulings(),
    )
    assert record["failures"] == []
    assert gates.record_passes(record["record"])


def test_the_mock_runs_take_each_runs_shapes(run, harness):
    """The fixture holds what the gates must allow: an empty length-truncated
    response, a provider error retried at the same budget, an escalation
    (below the ceiling), text beside the call (tool) or a fenced answer
    (JSON), and a household left at the ceiling (Carbon after an escalation,
    Neon by its one request at its start, which is its ceiling)."""
    responses = [
        gates.split_responses(h["rows"][0]["raw_response"]) for h in run.households
    ]
    records = [h["records"] for h in run.households]
    _, start, ceiling, _ = CARDS[run.slug]
    assert run.card["initial_completion_budget_tokens"] == start
    assert run.card["completion_budget_ceiling"] == ceiling
    if run.slug == "neon":
        assert start == ceiling
        assert [len(r) for r in responses] == [1, 0, 1]
        assert len(records[1]) == 1
        assert records[1][0]["completion_tokens"] == ceiling
        assert run.exhausted == len(run.households[1]["rows"]) > 0
    elif run.contract == "tool":
        assert [len(r) for r in responses] == [1, 1, 1]
        assert run.exhausted == 0
    else:
        assert [len(r) for r in responses] == [1, 0, 1]
        assert responses[2][0].startswith("```json")
        assert run.exhausted == len(run.households[1]["rows"]) > 0
    if run.contract == "tool":
        assert json.loads(responses[2][0])["content"]
    last = run.log.read_text().splitlines()[-1]
    assert gates.EXIT.match(last)["rc"] == "0"
    assert (gates.EXIT.match(last)["head"] == HEAD) == (run.launcher != "carbon")


# --- Each check fails on its planted fault, on every shape it applies to ----


def _no_log(run):
    run.log.unlink()


def _two_starts(run):
    _edit_log(run, lambda lines: lines.insert(1, lines[0]))


def _other_head(run):
    run.log.write_text(run.log.read_text().replace(HEAD, "f" * 40, 1))


def _started_other_model(run):
    run.log.write_text(
        run.log.read_text().replace(f"start {run.model} ", "start gemini-4-argon ", 1)
    )


def _carbon_dirty(run):
    run.log.write_text(run.log.read_text().replace("tree clean", "tree dirty"))


def _dirty_start(run):
    run.log.write_text(
        run.log.read_text().replace(" dirty 0 budget", " dirty 2 budget", 1)
    )


def _resume(run):
    _before_exit(run, f"=== 2026-11-16T14:00:00Z resume head {HEAD} tree clean")


def _continue(run):
    """Neon's continue_board_run.sh line, with no exit line before it."""
    _before_exit(
        run,
        f"=== 2026-11-24T19:00:00Z continue {run.model} head {HEAD} dirty 0 kind "
        "refill budget 100",
    )


def _continue_with_exits(run):
    """A Neon continue after a budget stop: two exit lines."""
    _before_exit(
        run,
        f"=== 2026-11-24T19:00:00Z exited rc=1 head {HEAD} dirty 0",
        f"=== 2026-11-24T19:01:00Z continue {run.model} head {HEAD} dirty 0 kind "
        "budget budget 100",
    )


def _hard_stop(run):
    _before_exit(
        run,
        "=== 2026-11-16T14:00:00Z HARD STOP: the watchdog reads $16.30, at or past"
        " $16.25; ending the supervisor",
    )


def _disk_stop(run):
    _before_exit(run, "=== 2026-11-16T14:00:00Z DISK STOP: over the grant")


def _warning(run):
    _before_exit(
        run,
        "=== 2026-11-16T14:00:00Z WARNING: the supervisor exited while processes of "
        "its group still ran; ending them",
    )


def _signal(run):
    _before_exit(
        run,
        "=== 2026-11-16T14:00:00Z SIGNAL: the launch script was told to stop; "
        "ending the supervisor (pid 123) and its workers",
    )


def _exit_trap(run):
    _before_exit(
        run,
        "=== EXIT: the launch script is exiting while the supervisor's process "
        "group 123 still has processes",
    )


def _ends_after_exit(run):
    _edit_log(run, lambda lines: lines.append("=== 2026-11-16T15:00:00Z disk: MOCK"))


def _rc1(run):
    run.log.write_text(run.log.read_text().replace("exited rc=0", "exited rc=1"))


def _exit_other_head(run):
    _edit_log(
        run, lambda lines: lines.__setitem__(-1, lines[-1].replace(HEAD, "f" * 40))
    )


def _exit_dirty(run):
    _edit_log(
        run,
        lambda lines: lines.__setitem__(-1, lines[-1].replace("dirty 0", "dirty 7")),
    )


def _exit_without_head(run):
    _edit_log(
        run,
        lambda lines: lines.__setitem__(
            -1, lines[-1].split(" head ")[0] + "; check it with check_board_run.py"
        ),
    )


def _failed_counts(run):
    _edit_json(
        run.run_dir / "run_state.json", lambda s: s.update(failed_counts={"1": 1})
    )


def _spent_text(run):
    _edit_json(
        run.run_dir / "run_state.json",
        lambda s: s.update(spent_usd=str(s["spent_usd"])),
    )


def _spent_missing(run):
    _edit_json(run.run_dir / "run_state.json", lambda s: s.pop("spent_usd"))


def _spent_off(run):
    _edit_json(
        run.run_dir / "run_state.json", lambda s: s.update(spent_usd=s["spent_usd"] + 1)
    )


def _doubled_cost(run):
    _edit_ledger(
        run, 0, lambda r: r[0].update(total_cost_usd=2 * r[0]["total_cost_usd"])
    )


def _bad_line(run):
    path = run.path(0, ".spend.jsonl")
    path.write_text(path.read_text() + "not json\n")


def _dropped_record(run):
    _edit_ledger(run, 0, lambda records: records.clear())


def _drop_provider_error(run):
    """The unknown-cost line cut from the ledger."""
    _edit_ledger(run, 2, lambda r: r.pop(0))


def _repeated_key(run):
    key = _ledger(run, 0)[0]["call_key"]
    _edit_ledger(run, 2, lambda r: r[1].update(call_key=key))


def _wrong_model_id(run):
    _edit_ledger(run, 0, lambda r: r[0].update(model_id="gemini/gemini-4-argon"))


def _wrong_model_field(run):
    _edit_ledger(run, 0, lambda r: r[0].update(model="gemini-4-argon"))


def _wrong_resolved(run):
    _edit_ledger(
        run, 0, lambda r: r[0].update(provider_resolved_model="other-model-2026")
    )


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


def _moved_explanation(run):
    """Both files carry an explanation the response does not."""

    def edit(rows):
        rows[0]["explanation"] = "MOCK an explanation no response gave"

    _edit_both(run, 0, edit)


def _tool_value_string(run):
    """A submit_outputs value that is text (a schema break)."""

    def edit(rows):
        for row in rows:
            payload, arguments = _tool_payload(row)
            first = sorted(arguments["outputs"])[0]
            arguments["outputs"][first]["value"] = "lots"
            payload["tool_calls"][0]["arguments"] = json.dumps(arguments)
            row["raw_response"] = json.dumps(payload)

    _edit_both(run, 0, edit)


def _tool_extra_property(run):
    def edit(rows):
        for row in rows:
            payload, arguments = _tool_payload(row)
            first = sorted(arguments["outputs"])[0]
            arguments["outputs"][first]["confidence"] = 0.9
            payload["tool_calls"][0]["arguments"] = json.dumps(arguments)
            row["raw_response"] = json.dumps(payload)

    _edit_both(run, 0, edit)


def _tool_prose_only(run):
    """A tool run's response that is prose with no tool call."""

    def edit(rows):
        for row in rows:
            _, arguments = _tool_payload(row)
            row["raw_response"] = "Here you go: " + json.dumps(arguments)

    _edit_both(run, 0, edit)


def _legacy_function_call(run):
    """A tool run's response that carries a legacy function_call beside its
    tool calls."""

    def edit(rows):
        for row in rows:
            payload = json.loads(row["raw_response"])
            payload["function_call"] = {"name": "submit_outputs", "arguments": "{}"}
            row["raw_response"] = json.dumps(payload)

    _edit_both(run, 0, edit)


def _explanations_beside_values(run, index=0):
    """A tool run's only call is submit_explanations (schema-valid), with the
    values in JSON text beside it (review r1, r1-gates-6)."""

    def edit(rows):
        for row in rows:
            _, arguments = _tool_payload(row)
            row["raw_response"] = json.dumps(
                {
                    "content": json.dumps(arguments),
                    "tool_calls": [
                        {
                            "name": "submit_explanations",
                            "arguments": json.dumps(
                                {
                                    v: entry["explanation"]
                                    for v, entry in arguments["outputs"].items()
                                }
                            ),
                        }
                    ],
                }
            )

    _edit_both(run, index, edit)


def _json_through_tool(run):
    def edit(rows):
        for row in rows:
            text = row["raw_response"]
            row["raw_response"] = json.dumps(
                {
                    "content": text,
                    "tool_calls": [{"name": "submit_outputs", "arguments": text}],
                }
            )

    _edit_both(run, 0, edit)


def _prose(run):
    """JSON: a response that is prose. Tool: a response lost from a
    household that has no length-truncated request to explain it."""

    def edit(rows):
        for row in rows:
            row["raw_response"] = (
                "The answers are below." if run.contract == "json" else ""
            )

    _edit_both(run, 0, edit)


def _json_prose_before(run):
    def edit(rows):
        for row in rows:
            row["raw_response"] = "Sure! " + row["raw_response"]

    _edit_both(run, 0, edit)


def _extra_response(run):
    """Two responses for the household's one answered request."""

    def edit(rows):
        for row in rows:
            row["raw_response"] = json.dumps(
                {"responses": [row["raw_response"], row["raw_response"]]}
            )

    _edit_both(run, 0, edit)


def _jump(run):
    ceiling = run.card["completion_budget_ceiling"]
    start = run.card["initial_completion_budget_tokens"]

    def edit(records):
        records[1]["completion_budget_tokens"] = ceiling
        records[1]["escalated_from_budget_tokens"] = start // 2

    _edit_ledger(run, 1, edit)


def _triple(run):
    """An escalation that follows a length-truncated request at its budget
    but asks three times it (the doubling rule broken)."""
    start = run.households[1]["records"][0]["completion_budget_tokens"]
    _edit_ledger(run, 1, lambda r: r[1].update(completion_budget_tokens=3 * start))


def _late_start(run):
    """The household's first request opens off the card's start."""
    _edit_ledger(
        run,
        0,
        lambda r: r[0].update(
            completion_budget_tokens=r[0]["completion_budget_tokens"] - 1024
        ),
    )


def _over_ceiling(run):
    ceiling = run.card["completion_budget_ceiling"]
    _edit_ledger(run, 0, lambda r: r[0].update(completion_budget_tokens=ceiling + 1))


def _not_initial(run):
    _edit_ledger(run, 0, lambda r: r[0].update(phase="repair"))


def _retry_of_nothing(run):
    """A retry at another budget than the provider error it follows."""
    _edit_ledger(
        run,
        2,
        lambda r: r[1].update(
            completion_budget_tokens=r[1]["completion_budget_tokens"] - 1024
        ),
    )


def _escalate_after_ok(run):
    """An escalation that follows an answered request."""

    def edit(records):
        extra = dict(records[0])
        extra["call_key"] = "sync:" + "9" * 31
        extra["escalated_from_budget_tokens"] = records[0]["completion_budget_tokens"]
        extra["completion_budget_tokens"] = min(
            2 * records[0]["completion_budget_tokens"],
            run.card["completion_budget_ceiling"],
        )
        records.append(extra)

    _edit_ledger(run, 0, edit)


def _escalation_from_ceiling(run):
    """Neon: an escalation from the request that used its whole ceiling."""

    def edit(records):
        again = dict(records[0])
        again["call_key"] = "sync:" + "7" * 31
        again["escalated_from_budget_tokens"] = records[0]["completion_budget_tokens"]
        records.append(again)

    _edit_ledger(run, 1, edit)


def _exhausted_low(run):
    def edit(rows):
        rows[0]["failure_source"] = gates.EXHAUSTED
        rows[0]["prediction"] = ""
        rows[0]["explanation"] = ""

    _edit_both(run, 0, edit)


def _exhausted_with_value(run):
    _edit_both(run, 1, lambda rows: rows[0].update(prediction="1.0"))


def _exhausted_below_ceiling(run):
    """The request that left the household at the ceiling used less of it."""

    def edit(records):
        records[-1]["completion_tokens"] -= 1

    _edit_ledger(run, 1, edit)


def _state_escalations(run):
    _edit_json(
        run.run_dir / "run_state.json",
        lambda s: s.update(budget_escalation_count=s["budget_escalation_count"] + 1),
    )


def _scenario_hash(run):
    _edit_json(run.path(0, ".meta.json"), lambda m: m.update(scenario_hash="0" * 64))


def _prompt_hash(run):
    _edit_json(
        run.path(2, ".meta.json"),
        lambda m: m["response_contract"].update(prompt_template_sha256="0" * 64),
    )


def _treatment_changed(run):
    _edit_json(
        run.path(0, ".meta.json"),
        lambda m: m["treatment"][run.model].update(request_timeout_seconds=12345),
    )


def _programs_changed(run):
    _edit_json(run.path(1, ".meta.json"), lambda m: m["programs"].pop())


def _models_changed(run):
    _edit_json(
        run.path(0, ".meta.json"),
        lambda m: m.update(models={run.model: "gemini/gemini-4-argon"}),
    )


def _ceiling_changed(run):
    _edit_json(
        run.path(0, ".meta.json"),
        lambda m: m["completion_budget_escalation"]["model_ceilings"].update(
            {run.model: 2 * run.card["completion_budget_ceiling"]}
        ),
    )


def _no_sidecar(run):
    run.path(0, ".meta.json").unlink()


def _workload_changed(run):
    _edit_json(
        run.run_dir / "run_state.json",
        lambda s: s["workload"].update(manifest_sha256="0" * 64),
    )


def _costed_without_tokens(run):
    _edit_ledger(run, 0, lambda r: r[0].update(prompt_tokens=None))


def _costed_unpriced(run):
    """A costed call the ledger leaves without a cost: one more unknown-cost
    call than the spec counts."""
    _edit_ledger(run, 0, lambda r: r[0].update(total_cost_usd=None))


def _explanation_cell(run):
    path = run.run_dir / "predictions.csv"
    _edit_csv(path, lambda rows: rows[0].update(explanation="MOCK edited"))


def _raw_only(run):
    path = run.run_dir / "predictions.csv"
    _edit_csv(
        path, lambda rows: rows[0].update(raw_response=rows[0]["raw_response"] + " ")
    )


def _failure_source_only(run):
    path = run.run_dir / "predictions.csv"
    _edit_csv(path, lambda rows: rows[0].update(failure_source="parse_error"))


def _error_only(run):
    path = run.run_dir / "predictions.csv"
    _edit_csv(path, lambda rows: rows[0].update(error="x"))


def _number_text(run):
    path = run.run_dir / "predictions.csv"
    _edit_csv(path, lambda rows: rows[0].update(prediction=rows[0]["prediction"] + "1"))


def _prediction_text(run):
    """The same number in other digits: a prediction is held as text."""
    path = run.run_dir / "predictions.csv"
    _edit_csv(path, lambda rows: rows[0].update(prediction=rows[0]["prediction"] + "0"))


def _header_reordered(run):
    path = run.run_dir / "predictions.csv"
    header, rows = gates.read_csv(path)
    path.write_text(_csv_text(rows, list(reversed(header))))


def _row_dropped(run):
    path = run.run_dir / "predictions.csv"
    _edit_csv(path, lambda rows: rows.pop())


def _rows_reordered(run):
    _edit_both(run, 0, lambda rows: rows.reverse())


def _extra_file(run):
    (run.run_dir / "notes.txt").write_text("MOCK\n")


def _retry_artifact(run):
    (run.run_dir / "row_repair_predictions.csv").write_text("model\n")


def _row_repair_beside(run):
    """A row repair's output in the run's model folder, beside the run."""
    (run.run_dir.parent / "repair").mkdir()
    (run.run_dir.parent / "repair" / "row_repair_predictions.csv").write_text("x\n")


def _retry_beside(run):
    """A response retry's manifests beside the run."""
    (run.run_dir.parent / "retry" / "scenario_manifests").mkdir(parents=True)


def _fingerprint_changed(run):
    _edit_json(
        run.run_dir / "run_state.json",
        lambda s: s.update(treatment_fingerprint={"model_id": "gemini/gemini-4-argon"}),
    )


# (gate, fault, the shapes it applies to)
FAULTS = [
    ("1", _no_log, ALL),
    ("1", _two_starts, ALL),
    ("1", _other_head, ALL),
    ("1", _started_other_model, TIMED_LOG),
    ("1", _carbon_dirty, CARBON_LOG),
    ("1", _dirty_start, TIMED_LOG),
    ("1", _resume, ALL),
    ("1", _continue, ALL),
    ("1", _continue_with_exits, ("neon",)),
    ("1", _hard_stop, ALL),
    ("1", _disk_stop, ALL),
    ("1", _warning, ALL),
    ("1", _signal, ALL),
    ("1", _exit_trap, ALL),
    ("1", _ends_after_exit, ALL),
    ("1", _rc1, ALL),
    ("1", _exit_other_head, TIMED_LOG),
    ("1", _exit_dirty, TIMED_LOG),
    ("1", _exit_without_head, TIMED_LOG),
    ("1", _failed_counts, ALL),
    ("2", _spent_text, ALL),
    ("2", _spent_missing, ALL),
    ("2", _spent_off, ALL),
    ("2", _doubled_cost, ALL),
    ("3", _bad_line, ALL),
    ("3", _dropped_record, ALL),
    ("3", _drop_provider_error, ALL),
    ("3", _repeated_key, ALL),
    ("4", _wrong_model_id, ALL),
    ("4", _wrong_model_field, ALL),
    ("4", _wrong_resolved, ALL),
    ("4", _estimated, ALL),
    ("5", _renamed_tool, ALL),
    ("5", _moved_value, ALL),
    ("5", _moved_explanation, ALL),
    ("5", _tool_value_string, TOOL),
    ("5", _tool_extra_property, TOOL),
    ("5", _tool_prose_only, TOOL),
    ("5", _legacy_function_call, TOOL),
    ("5", _explanations_beside_values, TOOL),
    ("5", _json_through_tool, ("carbon",)),
    ("6", _prose, ALL),
    ("6", _json_prose_before, ("carbon",)),
    ("6", _extra_response, ALL),
    ("7", _jump, ESCALATING),
    ("7", _triple, TRIPLING),
    ("7", _late_start, ALL),
    ("7", _over_ceiling, ALL),
    ("7", _not_initial, ALL),
    ("7", _retry_of_nothing, ALL),
    ("7", _escalate_after_ok, ALL),
    ("7", _escalation_from_ceiling, ("neon",)),
    ("7", _exhausted_low, ALL),
    ("7", _exhausted_with_value, EXHAUSTING),
    ("7", _exhausted_below_ceiling, EXHAUSTING),
    ("7", _state_escalations, ALL),
    ("8", _scenario_hash, ALL),
    ("8", _prompt_hash, ALL),
    ("8", _treatment_changed, ALL),
    ("8", _programs_changed, ALL),
    ("8", _models_changed, ALL),
    ("8", _ceiling_changed, ALL),
    ("8", _no_sidecar, ALL),
    ("8", _workload_changed, ALL),
    ("9", _doubled_cost, ALL),
    ("9", _costed_without_tokens, ALL),
    ("9", _costed_unpriced, ALL),
    ("11", _explanation_cell, ALL),
    ("11", _raw_only, ALL),
    ("11", _failure_source_only, ALL),
    ("11", _error_only, ALL),
    ("11", _number_text, ALL),
    ("11", _prediction_text, ALL),
    ("11", _header_reordered, ALL),
    ("11", _row_dropped, ALL),
    ("11", _rows_reordered, ALL),
    ("11", _extra_file, ALL),
    ("11", _retry_artifact, ALL),
    ("11", _row_repair_beside, ALL),
    ("11", _retry_beside, ALL),
    ("card", _fingerprint_changed, ALL),
]


@pytest.mark.parametrize(
    ("slug", "gate", "fault"),
    [
        pytest.param(slug, gate, fault, id=f"{slug}-{gate}-{fault.__name__}")
        for gate, fault, shapes in FAULTS
        for slug in shapes
    ],
)
def test_each_check_fails_on_its_planted_fault(tmp_path, harness, slug, gate, fault):
    """Every check refuses its own fault on each shape it applies to, and the
    step's record then fails."""
    run = MockRun(tmp_path, slug, harness)
    fault(run)
    found = failures(run, harness)
    assert gate in found, (gate, found)
    record = gates.run_gates(
        run.spec(), {run.slug: run.model}, run.runs_root, harness.manifest
    )
    assert any(f" gate {gate} " in line for line in record["failures"])
    assert not gates.record_passes(record["record"])


# Review r1's mutants of the fixed gates: three checks whose faults another
# check of the same gate also refuses survived a test that asks only which
# gate failed. These faults must meet their own check.
OWN_MESSAGES = [
    ("5", _legacy_function_call, "response 1 has no tool call", TOOL),
    ("7", _over_ceiling, "record 1 asks", ALL),
    ("9", _costed_without_tokens, "is costed without its tokens", ALL),
]


@pytest.mark.parametrize(
    ("slug", "gate", "fault", "message"),
    [
        pytest.param(slug, gate, fault, message, id=f"{slug}-{fault.__name__}")
        for gate, fault, message, shapes in OWN_MESSAGES
        for slug in shapes
    ],
)
def test_a_fault_another_check_also_refuses_meets_its_own_check(
    tmp_path, harness, slug, gate, fault, message
):
    run = MockRun(tmp_path, slug, harness)
    fault(run)
    found = failures(run, harness)
    assert any(message in line for line in found.get(gate, [])), found


def test_every_shape_meets_a_fault_of_every_gate():
    """Each gate's faults reach each of the five shapes."""
    for gate in [*(g for g in gates.GATES if g != "10"), "card"]:
        reached = {s for g, _, shapes in FAULTS if g == gate for s in shapes}
        assert reached == set(ALL), gate


# --- Former gaps of review r1: each fault now fails its gate ----------------


def test_the_exit_line_yields_its_head_and_tree():
    """Review r1, r1-gates-1: the GPT-6.2 and Neon exit line's head and tree
    are read; Carbon's "rc=0; ..." and a signal's "rc=143: ..." still match,
    and an exit line in neither form does not."""
    other = "f" * 40
    match = gates.EXIT.match(
        f"=== 2026-11-19T23:12:13Z exited rc=0 head {other} dirty 7"
    )
    assert (match["rc"], match["head"], match["dirty"]) == ("0", other, "7")
    match = gates.EXIT.match(
        "=== 2026-11-16T14:51:51Z exited rc=0; check it with check_board_run.py /x"
    )
    assert (match["rc"], match["head"]) == ("0", None)
    assert gates.EXIT.match("=== 2026-11-16T14:51:51Z exited rc=143: told to stop")
    assert not gates.EXIT.match("=== 2026-11-16T14:51:51Z exited rc=0 and more")
    assert not gates.EXIT.match("=== EXIT: the launch script is exiting")


@pytest.mark.parametrize("slug", EXHAUSTING)
def test_a_request_after_one_that_used_the_ceiling_fails_gate_7(
    tmp_path, harness, slug
):
    """Review r1, r1-gates-5: nothing follows a request that used the whole
    ceiling. Here a second request at the ceiling follows it, and the spec's
    counts include it, so only gate 7 can refuse it."""
    run = MockRun(tmp_path, slug, harness)
    ceiling = run.card["completion_budget_ceiling"]
    last = run.households[1]["records"][-1]

    def edit(records):
        again = dict(records[-1])
        again["call_key"] = "sync:" + "8" * 31
        again["escalated_from_budget_tokens"] = None
        again["completion_budget_tokens"] = ceiling
        records.append(again)

    _edit_ledger(run, 1, edit)
    cost = last["total_cost_usd"]
    spent = round(run.spent + cost, 4)
    _edit_json(run.run_dir / "run_state.json", lambda s: s.update(spent_usd=spent))
    block = copy.deepcopy(run.block)
    block["ledger_records"] += 1
    block["priced_calls"] += 1
    block["spent_usd"] = block["repriced_total_usd"] = spent
    block["empty_responses"] += 1
    found = failures(run, harness, block)
    assert set(found) == {"7"}, found
    assert any("used the whole ceiling" in line for line in found["7"])


def test_a_parse_error_at_the_ceiling_that_used_less_may_be_repaired(tmp_path, harness):
    """Neon starts at its ceiling, so a parse error there that did not use all
    of it is an ordinary one, and a repair may follow it."""
    run = MockRun(tmp_path, "neon", harness)
    ceiling = run.card["completion_budget_ceiling"]
    record = {"status": "parse_error", "completion_budget_tokens": ceiling}
    assert gates.exhausted_request(dict(record, completion_tokens=ceiling), ceiling)
    assert not gates.exhausted_request(
        dict(record, completion_tokens=ceiling - 1), ceiling
    )
    assert not gates.exhausted_request(
        dict(record, status="ok", completion_tokens=ceiling), ceiling
    )


@pytest.mark.parametrize("slug", ["astra", "hydrogen", "sol"])
def test_a_tool_run_never_takes_its_values_from_the_text_beside_a_call(
    tmp_path, harness, slug
):
    """Review r1, r1-gates-6: a tool run's rows must equal its tool arguments.
    Household 1's answering request becomes an explanation repair whose only
    call is submit_explanations, with the values in JSON text beside it, and
    the spec counts the text: the explanation-repair count allows the call,
    so only the cells, read from the tool arguments alone, refuse it."""
    run = MockRun(tmp_path, slug, harness)
    _edit_ledger(run, 1, lambda r: r[1].update(phase="explanation_repair"))
    _explanations_beside_values(run, 1)
    block = copy.deepcopy(run.block)
    block["responses_with_text"] += 1
    found = failures(run, harness, block)
    assert set(found) == {"5"}, found
    assert any("the cell is not the response's value" in p for p in found["5"])
    assert not any("no submit_outputs call" in p for p in found["5"])
    responses = gates.split_responses(gates.read_csv(run.path(1))[1][0]["raw_response"])
    variables = harness.outputs[harness.scenario_ids[1]]
    with_text, _, _ = gates.response_cells(responses, variables)
    tool_only, _, _ = gates.response_cells(responses, variables, tool_only=True)
    assert all(value is not None for value in with_text.values())
    assert all(value is None for value in tool_only.values())


@pytest.mark.parametrize("slug", TOOL)
def test_a_lone_explanation_call_outside_an_explanation_repair_fails_gate_5(
    tmp_path, harness, slug
):
    """Only an explanation repair answers through submit_explanations alone;
    the spec counts the text beside the call, so the count cannot refuse it."""
    run = MockRun(tmp_path, slug, harness)
    _explanations_beside_values(run)
    block = copy.deepcopy(run.block)
    block["responses_with_text"] += 1
    found = failures(run, harness, block)
    assert any("no submit_outputs call" in p for p in found.get("5", [])), found


@pytest.mark.parametrize("slug", TOOL)
def test_a_lost_response_without_a_truncated_request_fails_gate_6(
    tmp_path, harness, slug
):
    """The spec counts the lost response, so only the rule that each lost
    response belongs to a length-truncated request refuses it."""
    run = MockRun(tmp_path, slug, harness)
    _prose(run)
    block = copy.deepcopy(run.block)
    block["empty_responses"] += 1
    found = failures(run, harness, block)
    assert any("length-truncated" in p for p in found.get("6", [])), found


# --- Gate 10 and the spec ------------------------------------------------------


def _hand_bound(slug: str, budget: int) -> float:
    """An unknown-cost call at the whole input window and its output budget,
    by hand: Gemini at its input and output rates; GPT-6.2 at its long-context
    cache-write and output rates, the dearest a request of that size pays."""
    window = CARDS[slug][3]
    if slug in LONG_CONTEXT:
        write, output = LONG_CONTEXT[slug]
    else:
        write, output = RATES[slug]["input"], RATES[slug]["output"]
    return (window * write + budget * output) / 1e6


def test_gate_10_bounds_each_unknown_call_at_its_ceilings(run, harness):
    """The unknown-cost call counts at the whole input window and its output
    budget, never at $0, and the cap gate fails once the bound passes it."""
    unknown = run.households[2]["records"][0]
    assert unknown["total_cost_usd"] is None
    expected = _hand_bound(run.slug, unknown["completion_budget_tokens"])
    report = gates.check_run(run.slug, run.model, run.runs_root, run.block, harness)
    assert report.unknown_bound_usd == pytest.approx(expected, abs=1e-9)
    assert report.known_usd == pytest.approx(run.spent, abs=1e-9)
    bound = report.known_usd + report.unknown_bound_usd + 0.5
    caps = gates.cap_bounds({run.slug: report}, run.spec())
    assert caps[f"cap-{run.slug}"]["bound_usd"] == pytest.approx(bound, abs=1e-6)
    assert caps[f"cap-{run.slug}"]["problems"] == []
    tight = gates.cap_bounds({run.slug: report}, run.spec(cap_usd=bound - 0.01))
    assert tight[f"cap-{run.slug}"]["problems"]
    verified = gates.cap_bounds(
        {run.slug: report}, run.spec(verified_bound_usd=bound - 0.01)
    )
    assert verified[f"cap-{run.slug}"]["problems"]
    record = gates.run_gates(
        run.spec(cap_usd=bound - 0.01),
        {run.slug: run.model},
        run.runs_root,
        harness.manifest,
    )
    assert any("gate 10" in line for line in record["failures"])
    assert not gates.record_passes(record["record"])
    # The input window is a figure gate 10 reads: a wider one bounds higher.
    wide = dict(run.block, input_ceiling_tokens=2 * CARDS[run.slug][3])
    assert (
        gates.check_run(
            run.slug, run.model, run.runs_root, wide, harness
        ).unknown_bound_usd
        > report.unknown_bound_usd
    )


def test_gate_10_never_bounds_an_unknown_call_at_zero(run, harness):
    """An unknown-cost call that records no budget takes the card's ceiling."""
    record = run.households[2]["records"][0]
    assert record["total_cost_usd"] is None
    bare = dict(record, completion_budget_tokens=None)
    with_budget = gates.unknown_call_bound(run.model, run.model_id, record, run.block)
    at_ceiling = gates.unknown_call_bound(run.model, run.model_id, bare, run.block)
    assert 0 < with_budget <= at_ceiling
    assert at_ceiling == pytest.approx(
        _hand_bound(run.slug, CARDS[run.slug][2]), abs=1e-9
    )


@pytest.mark.parametrize(
    ("figure", "gate"),
    [
        ("head", "1"),
        ("spent_usd", "2"),
        ("ledger_records", "3"),
        ("provider_errors_without_model", "4"),
        ("responses_with_text", "5"),
        ("empty_responses", "6"),
        ("escalations", "7"),
        ("exhausted_outputs", "7"),
        ("priced_calls", "9"),
        ("unknown_cost_calls", "9"),
        ("repriced_total_usd", "9"),
        ("rates_per_1m", "9"),
        ("outputs", "11"),
        ("households", "11"),
    ],
)
def test_a_figure_off_the_spec_fails_its_gate(run, harness, figure, gate):
    """Review r1, r1-tests-docs-12: each figure fails the gate that owns it."""
    block = copy.deepcopy(run.block)
    if figure == "head":
        block[figure] = "f" * 40
    elif figure == "rates_per_1m":
        block[figure] = dict(block[figure], input=2 * block[figure]["input"])
    else:
        block[figure] = block[figure] + 1
    found = failures(run, harness, block)
    assert gate in found, (gate, found)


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


@pytest.mark.parametrize("text", ["[LEAD: x]", "[lead: x]", "[ Lead x]", "x [LEAD"])
def test_a_spec_placeholder_stops_every_gate_before_any_read(run, tmp_path, text):
    """Any spelling of the placeholder, in a run block or a cap (review r1,
    r1-gates-9)."""
    spec = run.spec()
    spec["runs"][run.slug]["input_ceiling_tokens"] = text
    with pytest.raises(SystemExit, match="LEAD"):
        gates.run_gates(spec, {run.slug: run.model}, tmp_path / "nowhere", MANIFEST)
    spec = run.spec(outside_runs_usd=text)
    with pytest.raises(SystemExit, match="LEAD"):
        gates.run_gates(spec, {run.slug: run.model}, tmp_path / "nowhere", MANIFEST)


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("escalations", 1.0),
        ("escalations", True),
        ("escalations", "1"),
        ("escalations", -1),
        ("input_ceiling_tokens", None),
        ("spent_usd", "13.79"),
        ("spent_usd", -1.0),
        ("spent_usd", float("nan")),
        ("head", "0123abc"),
        ("answer_contract", "text"),
        ("rates_per_1m", {}),
        ("rates_per_1m", {"input": "2"}),
        ("sources", {}),
        ("sources", {"all": ""}),
        ("run", ""),
        ("ruling", 3),
    ],
)
def test_a_figure_of_the_wrong_type_stops_the_gates(run, tmp_path, key, value):
    """Review r1, r1-gates-9: each run figure is of its type, and the block
    names its sources."""
    spec = run.spec()
    spec["runs"][run.slug][key] = value
    with pytest.raises(SystemExit, match=f"run block {run.slug}"):
        gates.run_gates(spec, {run.slug: run.model}, tmp_path / "nowhere", MANIFEST)


def test_every_run_figure_has_a_type():
    typed = gates.COUNT_KEYS | gates.DOLLAR_KEYS | gates.TEXT_KEYS
    assert typed | {"head", "answer_contract", "rates_per_1m", "sources"} == (
        gates.RUN_KEYS
    )
    assert not (gates.COUNT_KEYS & gates.DOLLAR_KEYS)


def test_a_cap_without_sources_stops_the_gates(run, tmp_path):
    with pytest.raises(SystemExit, match="sources"):
        gates.run_gates(
            run.spec(sources={}), {run.slug: run.model}, tmp_path / "nowhere", MANIFEST
        )


@pytest.mark.parametrize(
    "edit",
    [
        {"cap_usd": 1e9},
        {"verified_bound_usd": 1e9},
        {"models": []},
    ],
)
def test_a_cap_other_than_the_ruling_stops_the_gates(run, harness, edit):
    """Review r1, r1-gates-8: with the rulings passed, the spec's caps must be
    theirs; without them (the mock tests), any cap stands."""
    if "models" in edit:
        spec, rulings = run.spec(), run.rulings(models=["other"])
    else:
        spec, rulings = run.spec(**edit), run.rulings()
    with pytest.raises(SystemExit, match="not Max's rulings"):
        gates.run_gates(
            spec, {run.slug: run.model}, run.runs_root, harness.manifest, rulings
        )
    extra = dict(run.rulings(), other=dict(run.rulings()[f"cap-{run.slug}"]))
    with pytest.raises(SystemExit, match="not Max's rulings"):
        gates.run_gates(
            run.spec(), {run.slug: run.model}, run.runs_root, harness.manifest, extra
        )


def test_a_harness_override_in_the_environment_stops_the_gates(
    run, harness, monkeypatch
):
    monkeypatch.setenv("POLICYBENCH_CONTRACT_OVERRIDE", "json")
    with pytest.raises(SystemExit, match="POLICYBENCH_CONTRACT_OVERRIDE"):
        gates.run_gates(run.spec(), {run.slug: run.model}, run.runs_root, MANIFEST)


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
    slug = data.draw(st.sampled_from(ALL))
    household = data.draw(st.integers(0, 2))
    records = LEDGERS[slug][household]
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
    for slug in ALL:
        root = tmp_path_factory.mktemp(f"ledgers-{slug}")
        LEDGERS[slug] = [h["records"] for h in MockRun(root, slug, harness).households]


LEDGERS: dict[str, list[list[dict]]] = {}


def test_a_ledger_line_the_strict_read_refuses_fails_gate_3(run, harness):
    path = run.path(2, ".spend.jsonl")
    lines = path.read_text().splitlines(keepends=True)
    path.write_text(lines[0].replace('":', '": ', 1) + "".join(lines[1:]))
    assert gates.parse_ledger(path.read_text())[1]
    assert "3" in failures(run, harness)


# --- The helpers the mocks share with the gates, held to literals -------------


@pytest.mark.parametrize("slug", ALL)
def test_each_card_is_its_runs(harness, slug):
    """Review r1, r1-tests-docs-5: the card at HEAD gives each run's contract,
    start budget and ceiling as the spec's run blocks and the runs' reads
    record them, and the harness opens each mock household's request at the
    start."""
    model = SHAPES[slug][0]
    contract, start, ceiling, window = CARDS[slug]
    card = harness.card(model)
    assert card["answer_contract"] == contract
    assert card["initial_completion_budget_tokens"] == start
    assert card["completion_budget_ceiling"] == ceiling
    assert card["chunk_size"] is None
    assert [
        gates.start_budget(model, harness.outputs[s]) for s in harness.scenario_ids
    ] == [start] * 3
    block = SPEC["runs"][slug]
    assert (
        block["answer_contract"],
        block["initial_completion_budget_tokens"],
        block["completion_budget_ceiling"],
        block["input_ceiling_tokens"],
        block["rates_per_1m"],
    ) == (contract, start, ceiling, window, RATES[slug])


def test_the_response_contract_is_the_runs():
    """The sidecars' response contract, as the reads give it."""
    assert gates.response_contract() == CONTRACT


@pytest.mark.parametrize("slug", ALL)
def test_the_reprice_is_the_hand_figure(slug):
    """One call per card at 1,200 prompt and 2,000 output tokens, by hand:
    uncached; with 1,000 prompt tokens read from the cache; and for GPT-6.2,
    with 1,000 written to it at 1.25 times the input rate."""
    from policybench.config import MODELS

    model = SHAPES[slug][0]
    rates = RATES[slug]
    record = {"prompt_tokens": 1200, "completion_tokens": 2000}
    cost, estimated = gates.reprice(model, MODELS[model], record)
    assert not estimated
    assert cost == pytest.approx(_cost(slug, 1200, 2000), abs=1e-12)
    cached, _ = gates.reprice(
        model, MODELS[model], dict(record, cached_prompt_tokens=1000)
    )
    hand = 200 * rates["input"] + 1000 * rates["cache_read"] + 2000 * rates["output"]
    assert cached == pytest.approx(hand / 1e6, abs=1e-12)
    if slug in LONG_CONTEXT:
        written, _ = gates.reprice(
            model,
            MODELS[model],
            dict(record, cached_prompt_tokens=0, cache_write_prompt_tokens=1000),
        )
        hand = (
            200 * rates["input"] + 1000 * 1.25 * rates["input"] + 2000 * rates["output"]
        )
        assert written == pytest.approx(hand / 1e6, abs=1e-12)


def test_the_unknown_call_bounds_are_the_hand_figures():
    """At 16,384 output tokens: Carbon $2.260992, Hydrogen $1.695744, Neon
    $3.391488 (read r1's figures for the first two), Sol $4.85576 and Astra
    $19.42304."""
    from policybench.config import MODELS

    expected = {
        "carbon": 2.260992,
        "hydrogen": 1.695744,
        "neon": 3.391488,
        "sol": 4.85576,
        "astra": 19.42304,
    }
    for slug, figure in expected.items():
        model = SHAPES[slug][0]
        block = SPEC["runs"][slug]
        record = {"completion_budget_tokens": 16384}
        bound = gates.unknown_call_bound(model, MODELS[model], record, block)
        assert bound == pytest.approx(figure, abs=1e-9), slug
        assert _hand_bound(slug, 16384) == pytest.approx(figure, abs=1e-9), slug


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
    assert gates.ruling_cap_problems(SPEC["caps"], gates.RULING_CAPS) == []


def test_the_ruling_caps_are_maxs_rulings():
    """d2873 ($60, Carbon and Hydrogen, read r1's verified $54.495381), d3214
    ($40, Sol and Astra) and d3251 ($120, Neon), held in code."""
    assert gates.RULING_CAPS == {
        "d2873": {
            "cap_usd": 60.0,
            "models": ["carbon", "hydrogen"],
            "verified_bound_usd": 54.495381,
        },
        "d3214": {
            "cap_usd": 40.0,
            "models": ["astra", "sol"],
            "verified_bound_usd": None,
        },
        "d3251": {"cap_usd": 120.0, "models": ["neon"], "verified_bound_usd": None},
    }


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
    for slug in ALL:
        assert (
            PRICE_OVERRIDES_PER_1M[runs[slug]["model"]] == runs[slug]["rates_per_1m"]
        ), slug


def test_decembers_carbon_rates_fail_the_pricing_gate(tmp_path, harness, monkeypatch):
    """A Carbon-shaped mock run fails gate 9 once the config moves Carbon to
    December's $4/$20/$0.20."""
    from policybench.config import PRICE_OVERRIDES_PER_1M

    run = MockRun(tmp_path, "carbon", harness)
    assert failures(run, harness) == {}
    monkeypatch.setitem(
        PRICE_OVERRIDES_PER_1M,
        "gemini-4-carbon",
        {"input": 4.0, "output": 20.0, "cache_read": 0.2},
    )
    assert "9" in failures(run, harness)


def test_a_model_the_config_cannot_price_fails_its_gates(run, harness, monkeypatch):
    """Every costed call is unpriced once the config drops the model's entry:
    gate 9 fails, or the bound of an unknown-cost call stops the step."""
    from policybench.config import PRICE_OVERRIDES_PER_1M

    monkeypatch.delitem(PRICE_OVERRIDES_PER_1M, run.model)
    try:
        found = failures(run, harness)
    except SystemExit as stop:  # run_bound refuses an unpriceable bound
        assert "no override prices" in str(stop)
    else:
        assert "9" in found, found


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
