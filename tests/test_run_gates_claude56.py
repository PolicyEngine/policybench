"""The run-folder gates of the Claude Opus 5.6 and Sonnet 5.6 release.

The harness writes two MOCK runs of three households each, one per model, with
its own supervisor, eval loop and ledger. Only the provider's reply, the clock
and the worker process are replaced. Every gate passes on those runs, and each
test below breaks one thing in a copy and expects the refusal that names it.
"""

import contextlib
import copy
import csv
import json
import os
import shutil
import sys
from pathlib import Path
from types import SimpleNamespace

import litellm
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import run_gates_claude56 as gates  # noqa: E402

from policybench import eval_no_tools as harness  # noqa: E402
from policybench import supervisor as supervising  # noqa: E402
from policybench.config import MODELS, get_programs  # noqa: E402
from policybench.policyengine_runtime import POLICYENGINE_PROVENANCE_ENV  # noqa: E402
from policybench.release_facts import ReleaseFacts, load_release_facts  # noqa: E402

RELEASE_MODELS = {"opus": "claude-opus-5.6", "sonnet": "claude-sonnet-5.6"}
SPEC_PATH = ROOT / "docs/claude56/spec.json"
BOARD_MANIFEST = ROOT / "paper/snapshot/20260501/us_scenarios.csv"
HOUSEHOLDS = 3
HEAD = "c" * 40
# USD per 1M tokens, and what a mock call of 2,000 tokens in and 3,000 out costs.
RATES = {
    "opus": {"input": 4.0, "output": 20.0, "cache_read": 0.2, "cache_write": 5.0},
    "sonnet": {"input": 2.0, "output": 10.0, "cache_read": 0.1, "cache_write": 2.5},
}
CALL_USD = {"opus": 0.068, "sonnet": 0.034}


class Clock:
    """A clock that only the harness's own waits and calls move."""

    def __init__(self):
        self.now = 1_700_000_000.0

    def time(self):
        return self.now

    perf_counter = monotonic = time

    def sleep(self, seconds):
        self.now += seconds


def mock_run(root, manifest, slug, patch):
    """One MOCK run folder, written by the harness."""
    model = RELEASE_MODELS[slug]
    place = root / f"claude56-runs/{slug}"
    clock, current, calls = Clock(), {}, []

    def reply(**kwargs):
        calls.append(kwargs["model"])
        clock.sleep(30)
        answers = {
            variable: {"value": n, "explanation": f"MOCK {variable}.\nvalue = {n}"}
            for n, variable in enumerate(current["outputs"])
        }
        return litellm.ModelResponse(
            id=f"msg_MOCK_{slug}_{len(calls)}",
            model=MODELS[model].split("/")[-1],
            choices=[
                {
                    "index": 0,
                    "finish_reason": "stop",
                    "message": {
                        "role": "assistant",
                        "content": json.dumps({"outputs": answers}),
                    },
                }
            ],
            usage=litellm.Usage(
                prompt_tokens=2000, completion_tokens=3000, total_tokens=5000
            ),
        )

    class InProcess(supervising.Supervisor):
        def _spawn(self, index):
            out = self.scenario_csv(index)
            out.parent.mkdir(parents=True, exist_ok=True)
            current["outputs"] = self._expected_outputs_for_scenario(index)
            handoff = self.env[POLICYENGINE_PROVENANCE_ENV]
            with (
                out.with_suffix(".log").open("w") as log,
                contextlib.redirect_stdout(log),
                pytest.MonkeyPatch.context() as env,
            ):
                env.setenv(POLICYENGINE_PROVENANCE_ENV, handoff)
                harness.run_no_tools_eval(
                    [self.scenarios[index]],
                    models={model: MODELS[model]},
                    programs=get_programs("us"),
                    output_path=str(out),
                ).to_csv(out, index=False)
            return SimpleNamespace(poll=lambda: 0)

    patch.setattr(harness, "completion", reply)
    patch.setattr(harness, "time", clock)
    patch.setattr(supervising, "time", clock)
    state = InProcess(
        model, manifest, place / "run", env={"PYTHONPATH": str(ROOT)}
    ).run()
    assert state.stopped_reason is None and len(calls) == HOUSEHOLDS
    (place / "supervisor.log").write_text(
        f"=== 2026-01-01T00:00:00Z start {model} head {HEAD} dirty 0\n"
        f"=== 2026-01-01T00:00:00Z model {model} workers 4 MOCK\n"
        "a line the harness printed\n"
        f"=== 2026-01-01T00:10:00Z exited rc=0 head {HEAD} dirty 0\n"
    )


@pytest.fixture(scope="module")
def mock_runs(tmp_path_factory):
    root = tmp_path_factory.mktemp("claude56")
    manifest = root / "scenarios.csv"
    with BOARD_MANIFEST.open(newline="") as stream:
        rows = list(csv.reader(stream))
    with manifest.open("w", newline="") as stream:
        csv.writer(stream).writerows(rows[: HOUSEHOLDS + 1])
    with pytest.MonkeyPatch.context() as patch:
        for name in [n for n in os.environ if n.startswith("POLICYBENCH_")]:
            patch.delenv(name)
        for slug in RELEASE_MODELS:
            mock_run(root, manifest, slug, patch)
    return root


def mock_spec(manifest):
    outputs = sum(map(len, gates.Harness.load(manifest).outputs.values()))
    runs = {
        slug: {
            "model": model,
            "run": f"claude56-runs/{slug}/run",
            "head": HEAD,
            "answer_contract": "json",
            "initial_completion_budget_tokens": 16384,
            "completion_budget_ceiling": 128000,
            "input_ceiling_tokens": 1_000_000,
            "households": HOUSEHOLDS,
            "outputs": outputs,
            "spent_usd": round(HOUSEHOLDS * CALL_USD[slug], 4),
            "ledger_records": HOUSEHOLDS,
            "provider_errors_without_model": 0,
            "priced_calls": HOUSEHOLDS,
            "unknown_cost_calls": 0,
            "repriced_total_usd": round(HOUSEHOLDS * CALL_USD[slug], 6),
            "rates_per_1m": RATES[slug],
            "escalations": 0,
            "empty_responses": 0,
            "responses_with_text": 0,
            "exhausted_outputs": 0,
            "blank_outputs": {"budget_exhausted_at_ceiling": 0, "unlabelled": 0},
            "ruling": "d4498",
            "sources": {"every figure": "MOCK"},
        }
        for slug, model in RELEASE_MODELS.items()
    }
    cap = {
        "cap_usd": 25.0,
        "models": ["opus", "sonnet"],
        "outside_runs_usd": 0.0,
        "verified_bound_usd": None,
        "sources": {"every figure": "MOCK"},
    }
    return {"runs": runs, "caps": {"d4498": cap}}


class Runs:
    """A copy of both mock runs and their spec, with ways to break one."""

    def __init__(self, root):
        self.root, self.manifest = root, root / "scenarios.csv"
        self.spec = mock_spec(self.manifest)

    def place(self, slug="opus"):
        return self.root / f"claude56-runs/{slug}"

    def household(self, suffix, slug="opus"):
        return self.place(slug) / f"run/scenarios/scenario_001{suffix}"

    def edit_json(self, path, change):
        held = json.loads(path.read_text())
        change(held)
        path.write_text(json.dumps(held, indent=2))

    def edit_state(self, **fields):
        self.edit_json(self.place() / "run/run_state.json", lambda s: s.update(fields))

    def edit_sidecar(self, change):
        self.edit_json(self.household(".csv.meta.json"), change)

    def edit_ledger(self, **fields):
        path = self.household(".csv.spend.jsonl")
        (line,) = path.read_text().splitlines()
        record = {**json.loads(line), **fields}
        path.write_text(
            json.dumps(record, separators=(",", ":"), sort_keys=True) + "\n"
        )

    def edit_rows(self, change, combined_only=False):
        """Change the household's rows in its own file and in the combined one."""
        files = (self.place() / "run/predictions.csv", self.household(".csv"))
        for path in files[: 1 if combined_only else 2]:
            header, rows = gates.read_csv(path)
            for row in rows:
                if row["scenario_id"] == self.scenario:
                    change(row)
            with path.open("w", newline="") as stream:
                writer = csv.DictWriter(stream, header, lineterminator="\n")
                writer.writeheader()
                writer.writerows(rows)

    def edit_first_row(self, **fields):
        first = gates.Harness.load(self.manifest).outputs[self.scenario][0]
        self.edit_rows(lambda r: r["variable"] == first and r.update(fields))

    def edit_log(self, old, new):
        path = self.place() / "supervisor.log"
        text = path.read_text()
        assert old in text
        path.write_text(text.replace(old, new, 1))

    @property
    def scenario(self):
        return gates.Harness.load(self.manifest).scenario_ids[1]

    def check(self, rulings=None):
        return gates.run_gates(
            self.spec, RELEASE_MODELS, self.root, self.manifest, rulings
        )


def set_rehearsal(monkeypatch, rehearsal):
    """The gates read the committed release facts, rehearsal or not."""
    facts = vars(load_release_facts(gates.RELEASE_FACTS))
    held = ReleaseFacts(**{**facts, "rehearsal": rehearsal})
    monkeypatch.setattr(gates, "load_release_facts", lambda _: held)


@pytest.fixture
def runs(mock_runs, tmp_path, monkeypatch):
    for name in [n for n in os.environ if n.startswith("POLICYBENCH_")]:
        monkeypatch.delenv(name)
    copied = tmp_path / "runs"
    shutil.copytree(mock_runs, copied)
    return Runs(copied)


# The mock runs' own total, every call at its ceiling.
MOCK_BOUND_USD = HOUSEHOLDS * (0.068 + 0.034)


@pytest.mark.parametrize("bound", [None, MOCK_BOUND_USD])
def test_both_mock_runs_pass_every_gate(runs, monkeypatch, bound):
    """In a rehearsal, whose cap carries no bound, and in a release, whose cap does."""
    set_rehearsal(monkeypatch, bound is None)
    ruling = {**gates.RULING_CAPS["d4498"], "verified_bound_usd": bound}
    monkeypatch.setattr(gates, "RULING_CAPS", {"d4498": ruling})
    runs.spec["caps"]["d4498"]["verified_bound_usd"] = bound
    result = runs.check(gates.RULING_CAPS)
    assert result["failures"] == []
    record = result["record"]
    assert gates.record_passes(record)
    for slug in RELEASE_MODELS:
        assert set(record["runs"][slug]["gates"]) == {
            *(str(n) for n in range(1, 10)),
            "11",
        }
        assert record["runs"][slug]["repriced_usd"] == pytest.approx(
            HOUSEHOLDS * CALL_USD[slug]
        )
    cap = record["caps"]["d4498"]
    assert cap["bound_usd"] == pytest.approx(MOCK_BOUND_USD)
    assert cap["gate"] == "pass"


def test_a_run_behind_a_folder_link_passes(runs, tmp_path):
    """The release links each run's folder under --runs-root and leaves it in place."""
    for slug in RELEASE_MODELS:
        place, away = runs.place(slug), tmp_path / f"board-{slug}"
        place.rename(away)
        place.symlink_to(away, target_is_directory=True)
    assert runs.check()["failures"] == []


def scaled(factor, *names):
    """Scale these figures in every row, in the household's file and the combined."""

    def edit(row):
        row.update({name: repr(float(row[name]) * factor) for name in names})

    return lambda runs: runs.edit_rows(edit)


def outputs_reply(change):
    """Break the household's stored reply the same way in every row."""

    def edit(row):
        held = json.loads(row["raw_response"])
        change(held)
        row["raw_response"] = json.dumps(held)

    return lambda runs: runs.edit_rows(edit)


def billed_with_no_answer(runs):
    """A provider error the lab billed: in the ledger and the spend, on no row."""
    path = runs.household(".csv.spend.jsonl")
    record = json.loads(path.read_text())
    error = {"status": "provider_error", "total_cost_usd": 0.01, "call_key": "MOCK"}
    path.write_text(
        "".join(json.dumps(r) + "\n" for r in (record, {**record, **error}))
    )
    state = json.loads((runs.place() / "run/run_state.json").read_text())
    spent = round(state["spent_usd"] + 0.01, 6)
    runs.edit_state(spent_usd=spent)
    runs.spec["runs"]["opus"].update(spent_usd=spent)


BREAKS = [
    # 1. One start of this model at this commit on a clean tree, one clean exit.
    ("1", lambda r: r.edit_log("dirty 0\n", "dirty 1\n"), "started on a dirty tree"),
    ("1", lambda r: r.edit_log("exited rc=0", "exited rc=1"), "exited rc=1"),
    (
        "1",
        lambda r: r.edit_log("start claude-opus-5.6", "start claude-opus-5.5"),
        "started claude-opus-5.5",
    ),
    (
        "1",
        lambda r: r.edit_log("a line", "=== 2026-01-01T00:05:00Z resume\na line"),
        "1 resume or continue lines",
    ),
    (
        "1",
        lambda r: r.edit_log("a line", "=== 2026-01-01T00:05:00Z HARD STOP\na line"),
        "1 stop lines",
    ),
    (
        "1",
        lambda r: r.edit_state(failed_counts={"scenario_001": 1}),
        "failed_counts is {'scenario_001': 1}, not empty",
    ),
    # 2. The run's total is the ledger's and the spec's.
    ("2", lambda r: r.edit_state(spent_usd=0.3), "is not the ledger total"),
    (
        "2",
        lambda r: r.spec["runs"]["opus"].update(spent_usd=0.2041),
        "is not the spec's 0.2041",
    ),
    (
        "2",
        billed_with_no_answer,
        "so the board's cost can't equal the spec's",
    ),
    # 3. The ledger is whole, and nothing in it is a cache replay.
    (
        "3",
        lambda r: r.edit_ledger(cache_hit=True),
        "scenario_001 has a ledger record of a cache replay",
    ),
    (
        "3",
        lambda r: r.edit_rows(lambda row: row.update(cache_hit_calls="1")),
        "scenario_001's rows count cache replays",
    ),
    ("3", lambda r: r.household(".csv.spend.jsonl").unlink(), "no ledger"),
    # The board's cost, tokens and speed add up the rows, which are the ledger's.
    (
        "3",
        scaled(2, "prompt_tokens", "completion_tokens", "total_tokens"),
        "scenario_001's rows don't carry its ledger's ['prompt_tokens', "
        "'completion_tokens', 'total_tokens']",
    ),
    (
        "3",
        scaled(1.001, "total_cost_usd"),
        "scenario_001's rows don't carry its ledger's ['total_cost_usd']",
    ),
    (
        "3",
        lambda r: r.edit_first_row(reasoning_tokens="100.0"),
        "scenario_001's rows don't carry its ledger's ['reasoning_tokens']",
    ),
    (
        "3",
        scaled(0.5, "elapsed_seconds"),
        "scenario_001's rows don't carry its ledger's ['elapsed_seconds']",
    ),
    (
        "3",
        lambda r: r.edit_rows(lambda row: row.update(request_completed_at="1.0")),
        "scenario_001's rows don't carry its ledger's ['request_completed_at']",
    ),
    # 4. Every call reached this model, at an exact price.
    (
        "4",
        lambda r: r.edit_ledger(provider_resolved_model="claude-opus-5-5"),
        "resolved to 'claude-opus-5-5', not 'claude-opus-5-6'",
    ),
    ("4", lambda r: r.edit_ledger(cost_is_estimated=True), "cost is estimated"),
    # 5. The reply is plain JSON, and the cells are its values and words.
    (
        "5",
        lambda r: r.edit_first_row(prediction="7.5"),
        "the cell is not the response's value",
    ),
    (
        "5",
        lambda r: r.edit_first_row(explanation="Other words.\nvalue = 0"),
        "the explanation is not the response's",
    ),
    (
        "5",
        outputs_reply(
            lambda held: held.update(tool_calls=[{"name": "submit_outputs"}])
        ),
        "scenario_001 response 1 answers through a tool",
    ),
    # 6. Every answered call left a reply that holds the outputs.
    (
        "6",
        lambda r: r.edit_rows(lambda row: row.update(raw_response="")),
        "scenario_001 has 1 responses with no payload",
    ),
    (
        "6",
        lambda r: r.edit_rows(lambda row: row.update(raw_response='{"answer": 1}')),
        "scenario_001 response 1 is not an outputs object",
    ),
    # 7. The card's budgets, and no blank the spec doesn't count.
    (
        "7",
        lambda r: r.edit_ledger(completion_budget_tokens=32768),
        "scenario_001 record 1 starts at 32768, not the card's 16384",
    ),
    (
        "7",
        lambda r: r.edit_first_row(prediction=""),
        "blank outputs by label are {'budget_exhausted_at_ceiling': 0, "
        "'unlabelled': 1}",
    ),
    ("7", lambda r: r.edit_state(budget_escalation_count=1), "counts 1 escalations"),
    # 8. The sidecars hold the manifest's household and the card's treatment.
    (
        "8",
        lambda r: r.edit_sidecar(lambda m: m.update(scenario_hash="0" * 64)),
        "scenario_001's scenario_hash is not the manifest's",
    ),
    (
        "8",
        lambda r: r.edit_sidecar(
            lambda m: m["treatment"]["claude-opus-5.6"].update(thinking=None)
        ),
        "scenario_001's treatment differs from the card: ['thinking']",
    ),
    ("8", lambda r: r.edit_state(workload={}), "workload is not the manifest's"),
    # 9. The ledger's costs are the tokens at the configured rates.
    ("9", lambda r: r.edit_ledger(prompt_tokens=2500), "reprices to 0.070000"),
    (
        "9",
        lambda r: r.spec["runs"]["opus"].update(rates_per_1m=RATES["sonnet"]),
        "the config prices claude-opus-5.6 at",
    ),
    (
        "9",
        lambda r: r.edit_ledger(total_cost_usd=None),
        "2 priced and 1 unknown-cost calls, the spec says 3 and 0",
    ),
    # 11. The combined file is the household files, and nothing sits beside them.
    (
        "11",
        lambda r: (r.place() / "run/predictions.csv").write_text(
            (r.place() / "run/predictions.csv").read_text().replace("MOCK", "Mock", 1)
        ),
        "predictions.csv row 1 explanation differs",
    ),
    (
        "11",
        lambda r: r.edit_rows(
            lambda row: row.update(total_tokens="9.0"), combined_only=True
        ),
        "total_tokens differs",
    ),
    (
        "11",
        lambda r: (r.place() / "run/extra.csv").touch(),
        "the run folder holds other files: ['extra.csv']",
    ),
    (
        "11",
        lambda r: r.household(".csv").unlink(),
        "scenario_001 does not hold the manifest's outputs",
    ),
    # The card itself.
    (
        "card",
        lambda r: r.spec["runs"]["opus"].update(answer_contract="tool"),
        "the spec's answer_contract is 'tool', the card's 'json'",
    ),
    (
        "card",
        lambda r: r.edit_state(
            treatment_fingerprint={"model_id": "anthropic/claude-opus-5-5"}
        ),
        "run_state's treatment names another model id",
    ),
]


@pytest.mark.parametrize(
    "gate,change,message", BREAKS, ids=[f"{g}-{m[:32]}" for g, _, m in BREAKS]
)
def test_a_broken_run_is_refused_by_name(runs, gate, change, message):
    change(runs)
    result = runs.check()
    found = [f for f in result["failures"] if f.startswith(f"opus gate {gate} (")]
    assert found and message in found[0], result["failures"]
    assert not gates.record_passes(result["record"])
    # The other run is untouched and still passes everything.
    assert not [f for f in result["failures"] if f.startswith("sonnet")]


def test_every_gate_has_a_broken_input():
    assert {gate for gate, *_ in BREAKS} | {"10"} == set(gates.GATES) | {"card"}


# --- Gate 10 and the input window -------------------------------------------


def cap_failure(runs):
    (found,) = [f for f in runs.check()["failures"] if f.startswith("cap ")]
    assert found.startswith("cap d4498 (gate 10")
    return found


def test_the_cap_covers_both_runs_and_spending_outside_them(runs):
    runs.spec["caps"]["d4498"]["outside_runs_usd"] = 25.0
    assert "bound $25.306000 exceeds the $25.0 cap" in cap_failure(runs)


@pytest.mark.parametrize(
    "verified,message",
    [(0.4, "falls below the verified $0.4"), (0.2, "exceeds the verified $0.2")],
)
def test_the_bound_must_be_the_spending_logs(runs, verified, message):
    runs.spec["caps"]["d4498"]["verified_bound_usd"] = verified
    assert message in cap_failure(runs)


def test_a_call_of_unknown_cost_counts_the_whole_input_window(runs):
    """1M tokens written to the cache at $5.00 and 16,384 out at $20.00."""
    runs.edit_ledger(total_cost_usd=None)
    result = runs.check()
    unknown = result["caps"]["d4498"]["unknown_calls_at_ceiling_usd"]
    assert unknown == pytest.approx(5.0 + 16384 * 20 / 1e6)


def test_the_input_windows_are_the_harness_own():
    assert set(gates.CLAUDE_INPUT_WINDOWS) == set(RELEASE_MODELS.values())
    for model, window in gates.CLAUDE_INPUT_WINDOWS.items():
        registered = litellm.model_cost[MODELS[model].split("/")[-1]]
        assert registered["max_input_tokens"] == window == gates.input_window(model)
    assert gates.input_window("claude-opus-5.5") is None


# --- The spec, before any run is read ---------------------------------------


def edit_block(**fields):
    return lambda spec: spec["runs"]["opus"].update(fields)


def edit_cap(**fields):
    return lambda spec: spec["caps"]["d4498"].update(fields)


@pytest.mark.parametrize(
    "change,message",
    [
        (edit_block(input_ceiling_tokens=200_000), "the model's input window 1000000"),
        (edit_block(extra=0), "run block opus must hold exactly"),
        (lambda s: s["runs"]["opus"].pop("escalations"), "must hold exactly"),
        (lambda s: s["runs"].pop("sonnet"), "one block for each of"),
        (edit_block(sources={"a": "[LEAD: confirm]"}), "placeholders"),
        (edit_block(ledger_records=3.0), "ledger_records"),
        (edit_block(model="claude-opus-5.5"), "names 'claude-opus-5.5'"),
        (edit_cap(cap_usd=26.0), "the spec's caps are not the approved ones"),
        (edit_cap(models=["opus"]), "covers ['opus'], its runs are"),
        (edit_cap(verified_bound_usd=1.0), "the spec's caps are not the approved ones"),
        (edit_cap(outside_runs_usd=-1.0), "below zero"),
    ],
)
def test_a_wrong_spec_stops_before_the_runs(runs, change, message):
    change(runs.spec)
    shutil.rmtree(runs.root / "claude56-runs")
    with pytest.raises(gates.GateError) as refused:
        runs.check(gates.RULING_CAPS)
    assert message in str(refused.value)


def test_the_committed_spec_names_both_runs_under_the_approved_cap():
    spec = json.loads(SPEC_PATH.read_text())
    gates.validate_spec(spec, RELEASE_MODELS, gates.RULING_CAPS)
    for slug, block in spec["runs"].items():
        assert block["run"] == f"claude56-runs/{slug}/run"
        assert block["rates_per_1m"] == RATES[slug]


def test_a_release_needs_a_verified_bound(runs, monkeypatch):
    caps = copy.deepcopy(gates.RULING_CAPS)
    monkeypatch.setattr(gates, "RULING_CAPS", caps)
    set_rehearsal(monkeypatch, False)
    caps["d4498"]["verified_bound_usd"] = None
    with pytest.raises(gates.GateError, match="carry no verified bound"):
        runs.check(caps)
    bound = HOUSEHOLDS * (0.068 + 0.034)
    caps["d4498"]["verified_bound_usd"] = bound
    runs.spec["caps"]["d4498"]["verified_bound_usd"] = bound
    assert runs.check(caps)["failures"] == []


def test_made_up_sources_stop_a_release(runs, monkeypatch):
    """The gates refuse a figure whose source is a stand-in, in any block."""
    sources = runs.spec["runs"]["opus"]["sources"]
    runs.spec["runs"]["opus"]["sources"] = {"every figure": "STAND-IN: made up"}
    for rehearsal in (True, False):
        set_rehearsal(monkeypatch, rehearsal)
        if rehearsal:
            assert runs.check()["failures"] == []
        else:
            with pytest.raises(SystemExit, match="runs.opus.sources.every figure"):
                runs.check()
    runs.spec["runs"]["opus"]["sources"] = sources
    assert runs.check()["failures"] == []


def test_a_harness_setting_in_the_environment_stops_the_gates(runs, monkeypatch):
    monkeypatch.setenv("POLICYBENCH_MOCK_SETTING", "1")
    with pytest.raises(gates.GateError, match="unset the harness overrides"):
        runs.check()


def reply_as(shape):
    """Store the household's reply as ``shape`` makes it, the same in every row."""
    return lambda row: row.update(raw_response=shape(row["raw_response"]))


@pytest.mark.parametrize(
    "shape",
    [
        lambda held: f"```json\n{held}\n```",
        lambda held: f"I worked these out by hand.\n\n```json\n{held}\n```",
        lambda held: f"First, the answers.\n```\n{held}```\n\nTANF is a guess.",
    ],
    ids=["fence", "words before", "words around"],
)
def test_words_around_one_fenced_answer_pass_as_they_do_on_the_board(runs, shape):
    runs.edit_rows(reply_as(shape))
    result = runs.check()
    assert not result["failures"]


@pytest.mark.parametrize(
    "shape",
    [
        lambda held: f"My answers: {held}",
        lambda held: f"A draft.\n```json\n{held}\n```\nThen:\n```json\n{held}\n```",
        lambda held: f"My answers.\n```json\n{held[:-1]}\n```",
        lambda held: f"My answers.\n```json\n{held}\n",
    ],
    ids=["no fence", "two fences", "cut off", "fence left open"],
)
def test_any_other_words_around_an_answer_are_refused(runs, shape):
    runs.edit_rows(reply_as(shape))
    found = runs.check()["failures"]
    assert any("response 1 is not an outputs object" in f for f in found), found


@pytest.mark.parametrize(
    "words",
    [
        lambda v: (f'Example: "{v}": {{"value": 0, "explanation": "No."}}\n\n', ""),
        lambda v: ("", f'\n\nOr "{v}": {{"value": 0, "explanation": "No."}}'),
        lambda v: (f'Say \\"{v}\\": {{\\"value\\": 7}}.\n\n', ""),
    ],
    ids=["before", "after", "escaped"],
)
def test_an_answer_in_the_words_around_the_fence_is_refused(runs, words):
    """The harness scored the example's $0 while the gate had checked the $500."""

    def shape(held):
        before, after = words(next(iter(json.loads(held)["outputs"])))
        return f"{before}```json\n{held}\n```{after}"

    runs.edit_rows(reply_as(shape))
    found = runs.check()["failures"]
    assert any("can be read two ways" in f for f in found), found


def test_other_answers_reads_what_the_harness_reads():
    from policybench.eval_no_tools import extract_predictions

    held = '{"outputs": {"snap": {"value": 500, "explanation": "Yes."}}}'
    reply = f"""Example: "snap": {{"value": 0, "explanation": "No."}}
```json
{held}
```"""
    assert gates.outputs_object(reply)["outputs"]["snap"]["value"] == 500
    assert extract_predictions(reply, ["snap"]) == {"snap": 0}
    assert gates.other_answers(reply, ["snap"]) == ["snap"]
    plain = f"Worked by hand; SNAP is the hard one.\n```json\n{held}\n```\nDone."
    assert gates.other_answers(plain, ["snap"]) == []
    assert gates.other_answers(held, ["snap"]) == []


def test_the_published_replies_with_words_around_their_answer_read_one_way():
    """The rule's precedents: seven Claude Opus 5.5 replies on the published board.
    Each cell there is the answer inside the fence."""
    import gzip

    snapshot = ROOT / "paper/snapshot/20260501/runs"
    (path,) = snapshot.glob("us_full_run_20260612_*/predictions.csv.gz")
    replies: dict = {}
    with gzip.open(path, "rt", newline="") as handle:
        for row in csv.DictReader(handle):
            if row["model"] == "claude-opus-5.5":
                replies.setdefault(row["scenario_id"], {})[row["variable"]] = row
    worded = {}
    for scenario, rows in replies.items():
        raw = next((r["raw_response"] for r in rows.values() if r["raw_response"]), "")
        content = gates.response_parts(raw)[0]
        if isinstance(content, str) and gates.reply_parts(content)[1]:
            worded[scenario] = (content, rows)
    assert sorted(worded) == [
        f"scenario_{n}" for n in ("005", "008", "023", "056", "067", "068", "082")
    ]
    cells = 0
    for content, rows in worded.values():
        answers = gates.outputs_object(content)["outputs"]
        assert gates.other_answers(content, sorted(rows)) == []
        for variable, row in rows.items():
            assert gates.same_value(
                gates.number(row["prediction"]), answers[variable]["value"]
            )
            cells += 1
    assert cells == 170


def test_the_spend_gate_and_the_export_hold_the_cost_to_one_rule():
    """The gate passed $6.21977 of answered calls against the spec's $6.2248, which
    the export then refused: half a cent apart, by way of a total between the two."""
    assert gates.cost_matches(6.2248, 6.2248)
    assert gates.cost_matches(6.2199, 6.2248)
    assert not gates.cost_matches(6.21977, 6.2248)
    run = SimpleNamespace(
        state={"spent_usd": 6.22476},
        households=[
            SimpleNamespace(
                records=[
                    {
                        "total_cost_usd": 6.21977,
                        "status": sorted(gates.RESPONSE_STATUSES)[0],
                    }
                ]
            )
        ],
    )
    (problem,) = gates.gate_spend(run, {"spent_usd": 6.2248}, None, {})
    assert "so the board's cost can't equal the spec's 6.2248" in problem
