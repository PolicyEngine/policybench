"""The eleven run-folder gates of the 2026-12-06 Amazon Ergo 1.0 release.

The supervised run this release adds (Amazon Ergo 1.0, routed to Amazon
Bedrock US via OpenRouter) is read from its run folder and held to its block
in docs/ergo/spec.json and to its model card at HEAD:

1. Supervisor history: one start, of the run's model (on the start line or,
   for the Carbon and Hydrogen launcher, its one "model" line), no resume,
   continue or stop, no line of a kind a run that went start to finish never
   writes (a WARNING, SIGNAL or "=== EXIT:" line among them), the pinned
   head on a clean tree at the start and, where the launcher records it, at
   the exit, one final exit with rc 0, and empty ``failed_counts``.
2. Spend in run_state: ``spent_usd`` is a number, equal to the ledger total to
   the cent and to the spec's figure.
3. Strict ledger parse: every line is a JSON object in the writer's form, no
   call key repeats, the record count is the spec's, no record or row is a
   cache replay, and each household's rows count as live calls its ledger's
   answered requests.
4. Identity: every record names the model and its id, every response record
   the provider's resolved model, provider errors without one are counted, and
   no costed record is estimated.
5. Answer transport: a tool-contract run answers through submit_outputs or
   submit_explanations with schema-valid arguments (submit_explanations
   alone only in an explanation repair), a JSON-contract run never through a
   tool (no response holds a tool_calls or function_call key), and the
   values the responses carry (a tool run's from its tool arguments alone)
   are the household files' cells, exactly.
6. Response parse: a JSON-contract run's every response parses as an outputs
   object, and on either contract the responses with no recorded payload are
   counted and length-truncated.
7. Budget sequence: each request starts at the card's start budget, each
   escalation doubles a length-truncated request's budget up to the card's
   ceiling, nothing escalates from the ceiling, no request follows one that
   used the whole ceiling, the outputs left at the ceiling
   (``budget_exhausted_at_ceiling``) are counted, no row carries another
   failure_source, and the blank outputs are counted by label.
8. Sidecars: every household's sidecar holds the manifest's scenario hash, the
   harness's response contract and programs, the model and the card's
   treatment, and run_state's workload is the manifest's.
9. Pricing coverage: costed and unknown-cost calls are counted, no costed call
   lacks its tokens, every costed call reprices within $0.000001 at the
   config's rates, and those rates and the repriced total are the spec's.
10. Release cap: per ruling, the repriced runs plus each unknown-cost call at
    its input and output ceilings plus the spec's spend outside the run
    folders stays under the cap (and under a verified bound, where one is
    given). The bound is printed.
11. Prediction equality: predictions.csv is the household files, row for row,
    text columns byte for byte and numbers within float re-serialization.

The module reads only; it writes nothing and calls no provider. A spec block
holding a "[LEAD: ...]" placeholder (in a value or a key), a figure of the
wrong type, an input window other than the model's, a negative spend outside
the runs, or (when the driver passes RULING_CAPS) a cap other than Max's
ruling stops every gate before it reads a run.
"""

from __future__ import annotations

import csv
import hashlib
import json
import math
import os
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path

csv.field_size_limit(sys.maxsize)

GATES = {
    "1": "supervisor history",
    "2": "spend in run_state",
    "3": "strict ledger parse",
    "4": "identity on every record",
    "5": "answer transport",
    "6": "response parse and empty responses",
    "7": "budget sequence",
    "8": "sidecars and workload",
    "9": "pricing coverage",
    "10": "release cap",
    "11": "prediction equality",
}
# "[LEAD: ...]" as the brief spells it, and any spacing or case of it.
PLACEHOLDER = re.compile(r"\[\s*lead\b", re.I)
# The run block's keys, each a figure or setting a gate reads. "sources"
# names where each figure comes from.
RUN_KEYS = frozenset(
    {
        "model",
        "run",
        "head",
        "answer_contract",
        "initial_completion_budget_tokens",
        "completion_budget_ceiling",
        "input_ceiling_tokens",
        "openrouter_provider",
        "households",
        "outputs",
        "spent_usd",
        "ledger_live_usd",
        "smoke_cache_hits",
        "ledger_records",
        "provider_errors_without_model",
        "priced_calls",
        "unknown_cost_calls",
        "repriced_total_usd",
        "rates_per_1m",
        "escalations",
        "empty_responses",
        "responses_with_text",
        "responses_with_extra_properties",
        "supervisor_tree_unlogged",
        "exhausted_outputs",
        "blank_outputs",
        "ruling",
        "sources",
    }
)
# Each run figure's type: a count, a dollar figure, a token budget or a
# setting (review r1, r1-gates-9).
COUNT_KEYS = frozenset(
    {
        "initial_completion_budget_tokens",
        "completion_budget_ceiling",
        "input_ceiling_tokens",
        "households",
        "outputs",
        "ledger_records",
        "provider_errors_without_model",
        "priced_calls",
        "unknown_cost_calls",
        "escalations",
        "empty_responses",
        "responses_with_text",
        "responses_with_extra_properties",
        "exhausted_outputs",
    }
)
DOLLAR_KEYS = frozenset({"spent_usd", "ledger_live_usd", "repriced_total_usd"})
TEXT_KEYS = frozenset({"model", "run", "ruling"})
CAP_KEYS = frozenset(
    {"cap_usd", "models", "outside_runs_usd", "verified_bound_usd", "sources"}
)
# Max's spend ruling on this run: cap, model list and verified spend bound,
# held in code so that a spec edit cannot raise a cap. finish_ergo passes
# them to validate_spec.
RULING_CAPS = {
    "d3730": {
        "cap_usd": 28.0,
        "models": ["ergo"],
        "verified_bound_usd": 12.811683,
    },
}
# The two audited sequential onboarding smoke cache hits pinned in code so a
# spec edit cannot widen the cache-replay allowlist.
PINNED_SMOKE_CACHE_HITS: dict[str, dict[str, dict[str, object]]] = {
    "ergo-1.0": {
        "scenario_000": {
            "provider_response_id": "gen-1796586715-ozgMqynPXoHIeEEzym2N",
            "cached_response_cost_usd": 0.091926032,
        },
        "scenario_001": {
            "provider_response_id": "gen-1796586785-AKMwOaIwkNV7r2menTGy",
            "cached_response_cost_usd": 0.050083,
        },
    }
}
# Each model's input window, held in code so that a spec edit cannot shrink
# the bound gate 10 gives an unknown-cost call.
MODEL_INPUT_WINDOWS = {
    "ergo-1.0": 1_048_576,
}
GEMINI_INPUT_WINDOWS = MODEL_INPUT_WINDOWS
ANSWER_FUNCTION = "submit_outputs"
EXPLANATION_FUNCTION = "submit_explanations"
RESPONSE_STATUSES = ("ok", "parse_error")
# Columns predictions.csv must hold byte for byte; every other column may
# differ only by float re-serialization (supervisor.combine rewrites the
# household files through pandas), within NUMBER_TOLERANCE relative.
NUMBER_TOLERANCE = 1e-12
TEXT_COLUMNS = frozenset(
    {
        "prediction",
        "call_id",
        "model",
        "scenario_id",
        "variable",
        "explanation",
        "failure_source",
        "raw_response",
        "error",
        "provider_response_id",
        "provider_system_fingerprint",
        "provider_resolved_model",
        "cost_is_estimated",
    }
)
EXHAUSTED = "budget_exhausted_at_ceiling"
# The failure_source labels the harness writes on a row: none, or EXHAUSTED
# for an output left at the ceiling (run_single_no_tools' failure_sources).
# analysis.py publishes any other label as the row's failureSource, so gate 7
# refuses it (review r2, r2-gates-3).
FAILURE_SOURCES = frozenset({"", EXHAUSTED})
# blank_outputs counts a run's blank predictions by their label: EXHAUSTED,
# or "unlabelled" for an empty failure_source.
BLANK_LABELS = {EXHAUSTED: EXHAUSTED, "unlabelled": ""}
# The only files a supervised run folder holds; a retry or row-repair
# artifact (retry_eval, row_repair) or any other file there stops gate 11.
RUN_FILES = frozenset(
    {"policyengine_provenance.json", "predictions.csv", "run_state.json", "scenarios"}
)
HOUSEHOLD_SUFFIXES = (".csv", ".csv.meta.json", ".csv.spend.jsonl", ".log")
# What retry_eval (response_retry_units) and row_repair (row_repair_targets)
# write: both select blank outputs and answer them again. A new model's rows
# are the supervised run's alone, so gate 11 refuses any of these beside the
# run (in its model folder, the run folder's parent, at any depth).
REPAIR_ARTIFACTS = frozenset(
    {
        "retry_predictions.csv",
        "target_units.csv",
        "scenario_manifests",
        "row_repair_predictions.csv",
        "row_repair_attempts.csv",
        "target_rows.csv",
        "rejected_row_repair_rows.csv",
    }
)
REPRICE_TOLERANCE_USD = 1e-6
# The supervisor logs' "===" lines. Carbon's and Hydrogen's launcher writes
# "start head <sha> tree clean checkout ..." and "exited rc=0; check it with
# ..."; the GPT-6.2 and Neon launchers write "start <model> head <sha> dirty N
# ..." and "exited rc=N head <sha> dirty N".
STAMP = r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z"
START = re.compile(
    rf"^=== (?P<at>{STAMP}) start (?:(?P<model>\S+) )?head (?P<head>[0-9a-f]{{40}})"
    r"(?: (?:tree (?P<tree>\S+)(?: .*)?|dirty (?P<dirty>\d+)(?: .*)?)| ===)$"
)
# Review r1 (r1-gates-4): Neon's continue_board_run.sh writes "continue",
# which is a resume.
RESUME = re.compile(rf"^=== {STAMP} (?:resume|continue)\b")
STOP = re.compile(rf"^=== {STAMP} (?:HARD|DISK) STOP\b")
# Review r1 (r1-gates-1): the head group is tried before the free tail, so
# an exit line in the GPT-6.2 and Neon form always yields its head and tree.
EXIT = re.compile(
    rf"^=== (?P<at>{STAMP}) exited rc=(?P<rc>-?\d+)"
    r"(?:(?: head (?P<head>[0-9a-f]{40}) dirty (?P<dirty>\d+))| ===|[;:].*)?$"
)
# The other "===" lines a run that went start to finish writes: the Carbon
# launcher's model, free-space, preflight, watchdog and disk lines, and the
# Neon launcher's watchdog lines. Any other line (a WARNING, SIGNAL, NO
# GROUP, REFUSED or "=== EXIT:" line, a process-group ending, the Carbon
# launcher's list of files written in the last 15 s, which it writes only
# after a stop or a signal (review r2, r2-gates-9), an exit line in neither
# form) fails gate 1.
INFO = re.compile(rf"^=== {STAMP} (?:model|free|preflight|watchdog:|disk:) ")
# The Carbon and Hydrogen launcher names the model on its "model" line, not
# its start line, so gate 1 reads the model there (review r2, r2-gates-6).
MODEL_LINE = re.compile(rf"^=== {STAMP} model (?P<model>\S+) ")


class GateError(SystemExit):
    """A gate refused; the message names the gate, the run and the fault."""


def placeholders(value, at: str = "") -> list[str]:
    """Every path in ``value`` whose string, or whose key, holds a "[LEAD:
    ...]" placeholder (review r2, r2-gates-8: a sources key is text too)."""
    found = []
    if isinstance(value, str):
        if PLACEHOLDER.search(value):
            found.append(at or "<value>")
    elif isinstance(value, dict):
        for key, item in value.items():
            path = f"{at}.{key}" if at else str(key)
            if PLACEHOLDER.search(str(key)):
                found.append(f"{path} (the key)")
            found += placeholders(item, path)
    elif isinstance(value, list):
        for index, item in enumerate(value):
            found += placeholders(item, f"{at}[{index}]")
    return found


def is_number(value) -> bool:
    return (
        isinstance(value, int | float)
        and not isinstance(value, bool)
        and math.isfinite(value)
    )


def block_sha256(block: dict) -> str:
    return hashlib.sha256(
        json.dumps(block, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()


def is_count(value) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value >= 0


def is_text(value) -> bool:
    return isinstance(value, str) and bool(value.strip())


def sources_problems(sources) -> list[str]:
    """``sources`` names where the figures come from: a non-empty object of
    text. Its keys are the spec's own groups ("figures", "contract_and_budgets"),
    so the check cannot tie each figure to a key."""
    if not isinstance(sources, dict) or not sources:
        return ["sources must name where its figures come from"]
    if not all(is_text(k) and is_text(v) for k, v in sources.items()):
        return ["each source must be text"]
    return []


def figure_problems(block: dict) -> list[str]:
    """Each run figure's type (review r1, r1-gates-9)."""
    problems = [
        f"{k} is {block[k]!r}, not a count"
        for k in COUNT_KEYS
        if not is_count(block[k])
    ]
    problems += [
        f"{k} is {block[k]!r}, not a dollar figure"
        for k in DOLLAR_KEYS
        if not is_number(block[k]) or block[k] < 0
    ]
    problems += [
        f"{k} is {block[k]!r}, not text" for k in TEXT_KEYS if not is_text(block[k])
    ]
    if not (
        isinstance(block["head"], str) and re.fullmatch(r"[0-9a-f]{40}", block["head"])
    ):
        problems.append(f"head is {block['head']!r}, not a 40-hex commit")
    if not isinstance(block["supervisor_tree_unlogged"], bool):
        problems.append(
            f"supervisor_tree_unlogged is {block['supervisor_tree_unlogged']!r}, "
            "not bool"
        )
    if block["answer_contract"] not in ("tool", "json"):
        problems.append(f"answer_contract is {block['answer_contract']!r}")
    rates = block["rates_per_1m"]
    if not (
        isinstance(rates, dict)
        and rates
        and all(is_text(k) and is_number(v) and v >= 0 for k, v in rates.items())
    ):
        problems.append(f"rates_per_1m is {rates!r}, not an object of prices")
    blanks = block["blank_outputs"]
    if not (
        isinstance(blanks, dict)
        and set(blanks) == set(BLANK_LABELS)
        and all(is_count(v) for v in blanks.values())
    ):
        problems.append(
            f"blank_outputs is {blanks!r}, not a count for each of "
            f"{sorted(BLANK_LABELS)}"
        )
    elif blanks[EXHAUSTED] != block["exhausted_outputs"]:
        problems.append(
            f"blank_outputs counts {blanks[EXHAUSTED]} {EXHAUSTED} outputs, "
            f"exhausted_outputs {block['exhausted_outputs']!r}"
        )
    return problems + sources_problems(block["sources"])


def input_window(model: str) -> int | None:
    """The model's input window as code holds it (GEMINI_INPUT_WINDOWS, or
    the harness's GPT_RESPONSES_MAX_INPUT_TOKENS), or None."""
    from policybench.eval_no_tools import GPT_RESPONSES_MAX_INPUT_TOKENS

    return GEMINI_INPUT_WINDOWS.get(model, GPT_RESPONSES_MAX_INPUT_TOKENS.get(model))


def ruling_cap_problems(caps: dict, rulings: dict) -> list[str]:
    """The spec's caps against Max's rulings (RULING_CAPS): the same rulings,
    each with its cap, its runs and its verified bound."""
    if set(caps) != set(rulings):
        return [f"the spec's caps are {sorted(caps)}, the rulings {sorted(rulings)}"]
    problems = []
    for ruling, held in rulings.items():
        cap = caps[ruling]
        for key in ("cap_usd", "verified_bound_usd"):
            if cap[key] != held[key]:
                problems.append(
                    f"cap {ruling}'s {key} is {cap[key]!r}, the ruling's {held[key]!r}"
                )
        if sorted(cap["models"]) != sorted(held["models"]):
            problems.append(
                f"cap {ruling} covers {cap['models']}, the ruling {held['models']}"
            )
    return problems


def validate_spec(
    spec: dict, models: dict[str, str], rulings: dict | None = None
) -> None:
    """The spec's run and cap blocks: one run block per model with exactly
    RUN_KEYS, every figure filled (no "[LEAD" placeholder in any spelling)
    and of its type, and one cap block per ruling the run blocks name,
    covering exactly its runs. With ``rulings`` (RULING_CAPS, which
    finish_ergo passes), the caps must be the rulings' own."""
    runs, caps = spec.get("runs"), spec.get("caps")
    if not isinstance(runs, dict) or set(runs) != set(models):
        raise GateError(
            f"the spec's runs must be one block for each of {sorted(models)}"
        )
    if not isinstance(caps, dict):
        raise GateError("the spec names no caps")
    held = placeholders({"runs": runs, "caps": caps})
    if held:
        raise GateError(
            "the spec still holds [LEAD: ...] placeholders, so no run gate can "
            f"pass: {held}"
        )
    for slug, block in runs.items():
        if not isinstance(block, dict) or set(block) != RUN_KEYS:
            raise GateError(f"run block {slug} must hold exactly {sorted(RUN_KEYS)}")
        if block["model"] != models[slug]:
            raise GateError(f"run block {slug} names {block['model']!r}")
        problems = figure_problems(block)
        if problems:
            raise GateError(f"run block {slug}: {'; '.join(problems)}")
        window = input_window(models[slug])
        if block["input_ceiling_tokens"] != window:
            raise GateError(
                f"run block {slug}: input_ceiling_tokens is "
                f"{block['input_ceiling_tokens']!r}, the model's input window "
                f"{window!r} (review r2, r2-gates-2)"
            )
        if block["ruling"] not in caps:
            raise GateError(f"run block {slug} names no cap ruling the spec lists")
    for ruling, cap in caps.items():
        if not isinstance(cap, dict) or set(cap) != CAP_KEYS:
            raise GateError(f"cap {ruling} must hold exactly {sorted(CAP_KEYS)}")
        if not isinstance(cap["models"], list) or not all(
            isinstance(slug, str) for slug in cap["models"]
        ):
            raise GateError(f"cap {ruling}'s models must be a list of run slugs")
        named = sorted(s for s, b in runs.items() if b["ruling"] == ruling)
        if sorted(cap["models"]) != named:
            raise GateError(
                f"cap {ruling} covers {cap['models']}, its runs are {named}"
            )
        if not is_number(cap["cap_usd"]) or not is_number(cap["outside_runs_usd"]):
            raise GateError(f"cap {ruling} needs numeric cap_usd and outside_runs_usd")
        # Spend outside the run folders only adds to the bound (review r2,
        # r2-gates-2): a negative figure would print a bound below the truth.
        if cap["outside_runs_usd"] < 0:
            raise GateError(
                f"cap {ruling}'s outside_runs_usd is {cap['outside_runs_usd']!r}, "
                "below zero"
            )
        verified = cap["verified_bound_usd"]
        if verified is not None and not is_number(verified):
            raise GateError(f"cap {ruling}'s verified_bound_usd is not a number")
        problems = sources_problems(cap["sources"])
        if problems:
            raise GateError(f"cap {ruling}: {'; '.join(problems)}")
    if rulings is not None:
        problems = ruling_cap_problems(caps, rulings)
        if problems:
            raise GateError(
                "the spec's caps are not Max's rulings: " + "; ".join(problems)
            )


# --- Reading a run folder --------------------------------------------------


@dataclass
class Household:
    index: int
    scenario_id: str
    header: list[str]
    rows: list[dict]
    ledger_text: str
    records: list[dict]
    meta: dict | None
    problems: list[str] = field(default_factory=list)


@dataclass
class RunData:
    slug: str
    model: str
    run_dir: Path
    log_text: str | None
    state: dict | None
    households: list[Household]
    header: list[str]
    rows: list[dict]


def read_csv(path: Path) -> tuple[list[str], list[dict]]:
    """A CSV's header and rows as the file spells them (no number parsing)."""
    with path.open(newline="", encoding="utf-8") as stream:
        reader = csv.DictReader(stream)
        rows = list(reader)
        return list(reader.fieldnames or []), rows


def parse_ledger(text: str) -> tuple[list[dict], list[str]]:
    """The ledger's records, read strictly: every line a JSON object in the
    writer's form (json.dumps(separators=(",", ":"), sort_keys=True)), the
    file ending with a newline. read_spend_ledger skips a bad line; a gate
    must not."""
    problems, records = [], []
    if text and not text.endswith("\n"):
        problems.append("the ledger does not end with a newline")
    for number, line in enumerate(text.split("\n")[:-1] if text else [], 1):
        try:
            record = json.loads(line)
        except json.JSONDecodeError:
            problems.append(f"line {number} is not JSON")
            continue
        if not isinstance(record, dict):
            problems.append(f"line {number} is not a JSON object")
            continue
        if json.dumps(record, separators=(",", ":"), sort_keys=True) != line:
            problems.append(f"line {number} is not in the ledger writer's form")
        records.append(record)
    return records, problems


def read_run(slug: str, model: str, run_dir: Path, scenario_ids: list[str]) -> RunData:
    """Read a supervised run folder: <run>/../supervisor.log, run_state.json,
    predictions.csv and scenarios/scenario_NNN.csv with its .spend.jsonl and
    .meta.json, named by manifest index."""
    log = run_dir.parent / "supervisor.log"
    state_path = run_dir / "run_state.json"
    state = json.loads(state_path.read_text()) if state_path.is_file() else None
    households = []
    for index, scenario_id in enumerate(scenario_ids):
        base = run_dir / "scenarios" / f"scenario_{index:03d}.csv"
        header, rows = read_csv(base) if base.is_file() else ([], [])
        ledger_path = Path(f"{base}.spend.jsonl")
        text = ledger_path.read_text(encoding="utf-8") if ledger_path.is_file() else ""
        records, problems = parse_ledger(text)
        if not ledger_path.is_file():
            problems.append("no ledger")
        meta_path = Path(f"{base}.meta.json")
        meta = json.loads(meta_path.read_text()) if meta_path.is_file() else None
        if not base.is_file():
            problems.append("no household file")
        households.append(
            Household(index, scenario_id, header, rows, text, records, meta, problems)
        )
    predictions = run_dir / "predictions.csv"
    header, rows = read_csv(predictions) if predictions.is_file() else ([], [])
    return RunData(
        slug,
        model,
        run_dir,
        log.read_text(errors="replace") if log.is_file() else None,
        state,
        households,
        header,
        rows,
    )


def folder_hashes(run_dir: Path) -> dict[str, str]:
    """The sha256 of each file the gates read: the run's top-level files, the
    supervisor log and one digest of every scenarios/ file's name and bytes."""
    hashes = {}
    for name in ("predictions.csv", "run_state.json"):
        path = run_dir / name
        hashes[name] = _sha(path) if path.is_file() else None
    log = run_dir.parent / "supervisor.log"
    hashes["supervisor.log"] = _sha(log) if log.is_file() else None
    lines = [
        f"{path.name} {_sha(path)}"
        for path in sorted((run_dir / "scenarios").glob("*"))
        if path.is_file()
    ]
    hashes["scenarios"] = hashlib.sha256("\n".join(lines).encode()).hexdigest()
    return hashes


def _sha(path: Path) -> str:
    value = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1 << 20), b""):
            value.update(block)
    return value.hexdigest()


# --- The harness at HEAD: what the manifest and each card imply -------------


@dataclass
class Harness:
    """What the manifest and the model cards at HEAD imply for one run."""

    manifest: Path
    scenarios: list
    scenario_ids: list[str]
    outputs: dict[str, list[str]]
    programs: dict[str, list[str]]
    workload: dict

    @classmethod
    def load(cls, manifest: Path) -> Harness:
        from policybench.config import get_programs
        from policybench.model_cards import PROMPT_CONTRACT_VERSION
        from policybench.scenarios import load_scenarios_from_manifest
        from policybench.spec import expand_programs_for_scenario

        scenarios = load_scenarios_from_manifest(manifest)
        ids = [scenario.id for scenario in scenarios]
        programs = {s.id: sorted(get_programs(s.country)) for s in scenarios}
        outputs = {
            s.id: list(expand_programs_for_scenario(get_programs(s.country), s))
            for s in scenarios
        }

        def joined(values) -> str:
            return hashlib.sha256("\n".join(values).encode("utf-8")).hexdigest()

        workload = {
            "manifest_sha256": _sha(manifest),
            "scenario_ids_sha256": joined(ids),
            "output_set_sha256": joined(
                sorted({p for s in scenarios for p in get_programs(s.country)})
            ),
            "prompt_contract_version": PROMPT_CONTRACT_VERSION,
        }
        return cls(manifest, scenarios, ids, outputs, programs, workload)

    def card(self, model: str) -> dict:
        """The card's treatment of ``model`` at HEAD, as freeze_adds0928's
        validate_treatment derives it."""
        from policybench.config import MODELS
        from policybench.eval_no_tools import (
            _first_request_variables,
            _initial_completion_budget_tokens,
            _max_repair_rounds,
            _request_timeout_seconds,
            _thinking_configuration,
        )
        from policybench.model_cards import (
            answer_contract_for,
            completion_budget_ceiling_for,
            explanation_chunk_size_for,
            openrouter_routing_for,
        )

        provider_id = MODELS[model]
        contract = answer_contract_for(provider_id)
        variables = _first_request_variables(
            provider_id, self.outputs[self.scenario_ids[0]], include_explanations=True
        )
        return {
            "model_id": provider_id,
            "answer_contract": contract,
            "tool_choice_mode": "forced" if contract == "tool" else None,
            "chunk_size": explanation_chunk_size_for(provider_id),
            "completion_budget_ceiling": completion_budget_ceiling_for(provider_id),
            "initial_completion_budget_tokens": _initial_completion_budget_tokens(
                provider_id, variables
            ),
            "thinking": _thinking_configuration(provider_id),
            "request_timeout_seconds": _request_timeout_seconds(provider_id, env={}),
            "max_repair_rounds": _max_repair_rounds(env={}),
            "openrouter_provider": openrouter_routing_for(provider_id),
        }

    def scenario_hash(self, index: int) -> str:
        from policybench.eval_no_tools import _scenario_hash

        return _scenario_hash([self.scenarios[index]])


def response_contract() -> dict:
    from policybench.eval_no_tools import _response_contract_metadata

    return _response_contract_metadata()


def reprice(model: str, model_id: str, record: dict, **override) -> tuple:
    from policybench.eval_no_tools import _reconstruct_token_cost

    fields = {
        "prompt_tokens": record.get("prompt_tokens"),
        "completion_tokens": record.get("completion_tokens"),
        "cached_prompt_tokens": record.get("cached_prompt_tokens"),
        "cache_write_prompt_tokens": record.get("cache_write_prompt_tokens"),
        **override,
    }
    cost = _reconstruct_token_cost(model_name=model, model_id=model_id, **fields)
    return cost.usd, cost.is_estimated


def unknown_call_bound(model: str, model_id: str, record: dict, block: dict) -> float:
    """An unknown-cost call at its ceilings: the model's whole input window,
    priced uncached or written to the cache, whichever costs more, plus the
    call's own output budget (the card's ceiling when it records none)."""
    window = block["input_ceiling_tokens"]
    budget = record.get("completion_budget_tokens")
    if not isinstance(budget, int) or isinstance(budget, bool) or budget <= 0:
        budget = block["completion_budget_ceiling"]
    costs = []
    for cache_write in (0, window):
        cost, estimated = reprice(
            model,
            model_id,
            {},
            prompt_tokens=window,
            completion_tokens=budget,
            cached_prompt_tokens=0,
            cache_write_prompt_tokens=cache_write,
        )
        if cost is None or estimated:
            raise GateError(f"{model}: no override prices an unknown-cost call's bound")
        costs.append(cost)
    return max(costs)


# --- Responses --------------------------------------------------------------


def split_responses(raw: str) -> list[str]:
    """The present responses _combine_raw_responses joined into ``raw``."""
    if not raw:
        return []
    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError:
        return [raw]
    if (
        isinstance(parsed, dict)
        and set(parsed) == {"responses"}
        and isinstance(parsed["responses"], list)
        and len(parsed["responses"]) > 1
        and all(isinstance(item, str) and item for item in parsed["responses"])
    ):
        return parsed["responses"]
    return [raw]


def response_parts(text: str) -> tuple[object, list[dict] | None, dict | None]:
    """(content, tool_calls, function_call) as _serialize_response_payload
    wrote them: a bare string is content alone; an object holding only
    content, tool_calls and function_call is a payload."""
    try:
        parsed = json.loads(text)
    except json.JSONDecodeError:
        return text, None, None
    if (
        isinstance(parsed, dict)
        and parsed
        and set(parsed) <= {"content", "tool_calls", "function_call"}
        and ("tool_calls" in parsed or "function_call" in parsed)
    ):
        calls = parsed.get("tool_calls")
        tool_calls = None
        if isinstance(calls, list):
            tool_calls = [
                {"function": call} if isinstance(call, dict) else call for call in calls
            ]
        return parsed.get("content"), tool_calls, parsed.get("function_call")
    return text, None, None


def names_a_tool(text: str) -> bool:
    """Whether ``text`` is a JSON object holding a tool_calls or function_call
    key, whatever its value. The harness writes the key only for a call
    (_serialize_response_payload), so a JSON-contract response must hold
    neither (release-driver-gates.md gate 6; review r2, r2-gates-5)."""
    try:
        parsed = json.loads(text)
    except json.JSONDecodeError:
        return False
    return isinstance(parsed, dict) and bool(
        {"tool_calls", "function_call"} & set(parsed)
    )


def outputs_object(text) -> dict | None:
    """``text`` parsed as {"outputs": {...}}, allowing a Markdown code fence
    around it and the trailing quote characters _parse_json_object_string
    allows."""
    from policybench.eval_no_tools import _parse_json_object_string

    if not isinstance(text, str):
        return None
    stripped = text.strip()
    fence = re.fullmatch(r"```[A-Za-z]*\n(.*?)\n?```", stripped, flags=re.S)
    if fence:
        stripped = fence.group(1).strip()
    parsed = _parse_json_object_string(stripped)
    if isinstance(parsed, dict) and isinstance(parsed.get("outputs"), dict):
        return parsed
    return None


def tool_argument_problems(
    call: dict, variables: list[str], *, allow_extra_properties: bool = False
) -> list[str]:
    """A tool call's name and arguments against the harness's tool schemas."""
    import jsonschema

    from policybench.eval_no_tools import _build_answer_tool, _build_explanation_tool

    function = call.get("function") if isinstance(call, dict) else None
    name = function.get("name") if isinstance(function, dict) else None
    if name not in (ANSWER_FUNCTION, EXPLANATION_FUNCTION):
        return [
            f"tool {name!r} is neither {ANSWER_FUNCTION} nor {EXPLANATION_FUNCTION}"
        ]
    arguments = function.get("arguments")
    if isinstance(arguments, str):
        try:
            arguments = json.loads(arguments)
        except json.JSONDecodeError:
            return [f"{name}'s arguments are not JSON"]
    if not isinstance(arguments, dict):
        return [f"{name}'s arguments are not an object"]
    keys = arguments.get("outputs") if name == ANSWER_FUNCTION else arguments
    if not isinstance(keys, dict) or not keys:
        return [f"{name}'s arguments name no output"]
    stray = sorted(set(keys) - set(variables))
    if stray:
        return [f"{name} answers outputs the household lacks: {stray}"]
    if name == ANSWER_FUNCTION:
        schema = _build_answer_tool(sorted(keys), include_explanations=True)
    else:
        schema = _build_explanation_tool(sorted(keys))

    def _relax_additional(node):
        if isinstance(node, dict):
            return {
                k: _relax_additional(v)
                for k, v in node.items()
                if not (k == "additionalProperties" and v is False)
            }
        if isinstance(node, list):
            return [_relax_additional(x) for x in node]
        return node

    params_schema = schema["function"]["parameters"]
    if allow_extra_properties:
        params_schema = _relax_additional(params_schema)

    errors = sorted(
        jsonschema.Draft202012Validator(params_schema).iter_errors(arguments),
        key=lambda error: list(error.path),
    )
    return [
        f"{name}'s arguments break its schema: {error.message}" for error in errors[:3]
    ]


def response_cells(
    responses: list[str], variables: list[str], tool_only: bool = False
) -> tuple[dict, dict, dict]:
    """The cells the harness keeps from ``responses`` in order: each one's
    values and explanations (extract_*, _enforce_explanation_value_contract),
    merged with _merge_repair_response, which never replaces a present value;
    and the explanations each explanation repair offered.

    With ``tool_only`` (a tool-contract run) the cells come from the tool
    arguments alone: the extractors fall back to the response's content when
    no call yields a value, and a tool run's row must equal its arguments
    (review r1, r1-gates-6)."""
    from policybench.eval_no_tools import (
        _enforce_explanation_value_contract,
        _extract_repaired_explanations,
        _merge_repair_response,
        extract_explanations,
        extract_predictions,
    )

    predictions = {variable: None for variable in variables}
    explanations = {variable: None for variable in variables}
    offered: dict[str, list[str]] = {variable: [] for variable in variables}
    for text in responses:
        content, tool_calls, function_call = response_parts(text)
        content = content if isinstance(content, str) and not tool_only else None
        values = extract_predictions(content, variables, tool_calls, function_call)
        texts = extract_explanations(content, variables, tool_calls, function_call)
        values, texts = _enforce_explanation_value_contract(values, texts, variables)
        predictions, explanations = _merge_repair_response(
            predictions, explanations, values, texts, disagreements=[]
        )
        repaired = _extract_repaired_explanations(
            content, variables, tool_calls=tool_calls, function_call=function_call
        )
        for variable, value in repaired.items():
            if value is not None:
                offered[variable].append(value)
    return predictions, explanations, offered


def number(text: str) -> float | None:
    if text is None or text == "":
        return None
    try:
        value = float(text)
    except ValueError:
        return None
    return value if math.isfinite(value) else None


def same_number(a: float | None, b: float | None, rel_tol: float) -> bool:
    if a is None or b is None:
        return a is None and b is None
    return math.isclose(a, b, rel_tol=rel_tol, abs_tol=0.0)


def same_value(cell: float | None, value) -> bool:
    """A household cell against the value its response carries, exactly
    (review r2, r2-gates-7): the harness writes the parsed value as a float
    with to_csv(index=False), whose repr reads back to the same float, so
    only the value's own conversion to float may round it."""
    if cell is None or value is None:
        return cell is None and value is None
    try:
        return cell == float(value)
    except (TypeError, ValueError, OverflowError):
        return False


# --- The gates ----------------------------------------------------------------


def gate_supervisor(
    run: RunData, block: dict, harness: Harness, card: dict
) -> list[str]:
    if run.log_text is None:
        return ["no supervisor.log beside the run"]
    lines = [line for line in run.log_text.splitlines() if line.startswith("===")]
    starts, exits, resumes, stops, strange = [], [], 0, 0, []
    for i, line in enumerate(lines):
        if start := START.match(line):
            starts.append(start)
        elif end := EXIT.match(line):
            exits.append((i, end))
        elif RESUME.match(line):
            resumes += 1
        elif STOP.match(line):
            stops += 1
        elif not INFO.match(line):
            strange.append(line)
    problems = []
    if len(starts) != 1:
        problems.append(f"{len(starts)} start lines, not one")
    for start in starts:
        if start["head"] != block["head"]:
            problems.append(
                f"started at {start['head'][:12]}, not {block['head'][:12]}"
            )
        if start["model"] is not None and start["model"] != run.model:
            problems.append(f"started {start['model']}")
        if start["tree"] is None and start["dirty"] is None:
            if not block.get("supervisor_tree_unlogged"):
                problems.append("start line did not record clean/dirty tree status")
        elif (start["tree"] or "clean") != "clean" or int(start["dirty"] or 0) != 0:
            problems.append("started on a dirty tree")
    named = [m["model"] for line in lines if (m := MODEL_LINE.match(line))]
    if any(name != run.model for name in named):
        problems.append(f"the log's model lines name {named}, not {run.model}")
    if any(start["model"] is None for start in starts) and len(named) not in (0, 1):
        problems.append(
            f"the start line names no model, and the log has {len(named)} model lines"
        )
    if (run.state or {}).get("model") != run.model:
        problems.append(
            f"run_state names {(run.state or {}).get('model')!r}, not {run.model!r}"
        )
    if resumes:
        problems.append(f"{resumes} resume or continue lines")
    if stops:
        problems.append(f"{stops} stop lines")
    if strange:
        problems.append(
            f"{len(strange)} lines a run that went start to finish never writes, "
            f"the first {strange[0][:120]!r}"
        )
    if len(exits) != 1 or exits[-1][0] != len(lines) - 1:
        problems.append("the log does not end on its one exit line")
    for _, match in exits:
        if int(match["rc"]) != 0:
            problems.append(f"exited rc={match['rc']}")
        if match["head"] is not None and (
            match["head"] != block["head"] or int(match["dirty"]) != 0
        ):
            problems.append("exited on another head or a dirty tree")
    # The GPT-6.2 and Neon launchers write "dirty 0" on the start line after
    # their own check, and read the head and tree again for the exit line:
    # that reading is the independent one (review r1, r1-gates-1).
    if any(start["dirty"] is not None for start in starts) and any(
        match["head"] is None for _, match in exits
    ):
        problems.append("the exit line names no head and tree, as its launcher writes")
    state = run.state or {}
    if state.get("failed_counts") != {}:
        problems.append(f"failed_counts is {state.get('failed_counts')!r}, not empty")
    return problems


def costed(record: dict) -> bool:
    return record.get("total_cost_usd") is not None


def all_records(run: RunData) -> list[dict]:
    return [record for household in run.households for record in household.records]


def gate_spend(run: RunData, block: dict, harness: Harness, card: dict) -> list[str]:
    spent = (run.state or {}).get("spent_usd")
    if not is_number(spent):
        return [f"run_state's spent_usd is {spent!r}, not a number"]
    records = all_records(run)
    costs = [r.get("total_cost_usd") for r in records if costed(r)]
    if not all(is_number(cost) for cost in costs):
        return ["a ledger cost is not a number"]
    live_total = math.fsum(costs)
    # OpenRouter /api/v1/credits (which the supervisor reads into spent_usd on
    # OpenRouter-routed runs) can briefly lag the final completed call at exit.
    is_openrouter_run = bool(block.get("openrouter_provider"))
    last_rec = max(
        (
            r
            for r in records
            if not r.get("cache_hit") and r.get("request_completed_at")
        ),
        key=lambda r: float(r["request_completed_at"]),
        default=None,
    )
    last_cost = float(last_rec.get("total_cost_usd") or 0.0) if last_rec else 0.0
    problems = []
    if round(live_total, 6) != round(block["ledger_live_usd"], 6):
        problems.append(
            f"ledger live total {live_total:.6f} is not the spec's "
            f"{block['ledger_live_usd']:.6f}"
        )
    lag_ok = is_openrouter_run and abs(spent - (live_total - last_cost)) < 0.0005
    if abs(spent - live_total) >= 0.005 and not lag_ok:
        problems.append(
            f"spent_usd {spent} disagrees with ledger live total {live_total:.6f} "
            f"(even after final-call settlement lag {last_cost:.6f})"
        )
    if round(spent, 4) != round(block["spent_usd"], 4):
        problems.append(f"spent_usd {spent} is not the spec's {block['spent_usd']}")
    return problems


def gate_ledger(run: RunData, block: dict, harness: Harness, card: dict) -> list[str]:
    problems = []
    for household in run.households:
        problems += [f"scenario_{household.index:03d}: {p}" for p in household.problems]
    keys = [r.get("call_key") for r in all_records(run)]
    if any(not isinstance(key, str) or not key for key in keys):
        problems.append("a record has no call_key")
    elif len(set(keys)) != len(keys):
        problems.append("a call_key repeats")
    count = len(keys)
    if count != block["ledger_records"]:
        problems.append(f"{count} records, the spec says {block['ledger_records']}")
    # The rows' own call counts against the ledger (release-driver-gates.md
    # gate 3; review r2, r2-gates-10). A response the LiteLLM cache replayed
    # was answered by an earlier call this run did not make or bill, so no
    # record and no row may name one. Each row repeats its household's
    # live_calls, the requests the provider answered (_aggregate_call_
    # provenance over every round's results); a provider error appears only in
    # the ledger, so live_calls is the household's ok and parse_error records.
    pinned_smoke = PINNED_SMOKE_CACHE_HITS.get(run.model, {})
    allowed_smoke = block.get("smoke_cache_hits") or {}
    if allowed_smoke != pinned_smoke:
        problems.append(
            f"spec smoke_cache_hits {allowed_smoke!r} disagrees with code pin "
            f"{pinned_smoke!r}"
        )
    seen_smoke = set()
    for household in run.households:
        where = f"scenario_{household.index:03d}"
        answered = sum(r.get("status") in RESPONSE_STATUSES for r in household.records)
        replays = {number(row.get("cache_hit_calls")) for row in household.rows}
        live = {number(row.get("live_calls")) for row in household.rows}
        if where in allowed_smoke:
            pin = allowed_smoke[where]
            if (
                len(household.records) != 1
                or household.records[0].get("cache_hit") is not True
                or household.records[0].get("provider_response_id")
                != pin["provider_response_id"]
                or abs(
                    float(household.records[0].get("cached_response_cost_usd") or 0.0)
                    - float(pin["cached_response_cost_usd"])
                )
                > REPRICE_TOLERANCE_USD
                or float(household.records[0].get("total_cost_usd") or 0.0) != 0.0
            ):
                problems.append(
                    f"{where} smoke cache replay does not match pinned smoke call"
                )
            if replays != {1.0} or live != {0.0}:
                problems.append(
                    f"{where} smoke replay row counts {replays}/{live} unexpected"
                )
            seen_smoke.add(where)
        else:
            if any(
                r.get("cache_hit") is not False
                or r.get("cached_response_cost_usd") is not None
                for r in household.records
            ):
                problems.append(
                    f"{where} has an unpinned ledger record of a cache replay"
                )
            if replays - {0.0}:
                problems.append(
                    f"{where}'s rows count cache replays {sorted(replays, key=str)}"
                )
            if live - {float(answered)}:
                problems.append(
                    f"{where}'s rows count {sorted(live, key=str)} live calls, its "
                    f"ledger {answered} answered requests"
                )
    if seen_smoke != set(allowed_smoke):
        problems.append(
            f"smoke_cache_hits mismatch: seen={sorted(seen_smoke)} "
            f"expected={sorted(allowed_smoke)}"
        )
    return problems


def gate_identity(run: RunData, block: dict, harness: Harness, card: dict) -> list[str]:
    from policybench.config import MODELS

    model_id = MODELS[run.model]
    # finish_fable52.resolved_model_id: a first-party provider reports the
    # route's last segment.
    resolved = (
        model_id.removeprefix("openrouter/")
        if model_id.startswith("openrouter/")
        else model_id.split("/")[-1]
    )
    problems, unnamed = [], 0
    for record in all_records(run):
        where = f"{record.get('scenario_id')} {record.get('call_key')}"
        if record.get("model") != run.model or record.get("model_id") != model_id:
            problems.append(
                f"{where} names {record.get('model')}/{record.get('model_id')}"
            )
        named = record.get("provider_resolved_model")
        if named is None and record.get("status") == "provider_error":
            unnamed += 1
        elif named != resolved:
            problems.append(f"{where} resolved to {named!r}, not {resolved!r}")
        if costed(record) and record.get("cost_is_estimated") is not False:
            problems.append(f"{where}'s cost is estimated")
    fp_routing = ((run.state or {}).get("treatment_fingerprint") or {}).get(
        "openrouter_provider"
    )
    if fp_routing != block.get("openrouter_provider"):
        problems.append(
            f"treatment_fingerprint openrouter_provider {fp_routing!r} != "
            f"{block.get('openrouter_provider')!r}"
        )
    if unnamed != block["provider_errors_without_model"]:
        problems.append(
            f"{unnamed} provider errors name no model, the spec says "
            f"{block['provider_errors_without_model']}"
        )
    return problems


def household_variables(household: Household, harness: Harness) -> list[str]:
    return harness.outputs[household.scenario_id]


def household_raw(household: Household) -> tuple[str | None, list[str]]:
    raws = {row.get("raw_response", "") for row in household.rows}
    if len(raws) > 1:
        return None, ["its rows hold different raw responses"]
    return (raws.pop() if raws else ""), []


def _call_has_extra_properties(call: dict, variables: list[str]) -> bool:
    import jsonschema

    from policybench.eval_no_tools import _build_answer_tool, _build_explanation_tool

    function = call.get("function") if isinstance(call, dict) else None
    name = function.get("name") if isinstance(function, dict) else None
    arguments = function.get("arguments") if isinstance(function, dict) else None
    if isinstance(arguments, str):
        arguments = json.loads(arguments)
    keys = arguments.get("outputs") if name == ANSWER_FUNCTION else arguments
    # Repair calls only cover a subset of household variables, so build the
    # schema on the submitted keys (tool_argument_problems already rejected any
    # stray variable outside ``variables``) and check strictly for
    # additionalProperties violations.
    if not isinstance(keys, dict) or (set(keys) - set(variables)):
        return False
    schema = (
        _build_answer_tool(sorted(keys), include_explanations=True)
        if name == ANSWER_FUNCTION
        else _build_explanation_tool(sorted(keys))
    )
    return any(
        err.validator == "additionalProperties"
        for err in jsonschema.Draft202012Validator(
            schema["function"]["parameters"]
        ).iter_errors(arguments)
    )


def gate_transport(
    run: RunData, block: dict, harness: Harness, card: dict
) -> list[str]:
    problems, with_text, with_extra = [], 0, 0
    tool = card["answer_contract"] == "tool"
    for household in run.households:
        where = f"scenario_{household.index:03d}"
        raw, trouble = household_raw(household)
        if trouble:
            problems += [f"{where}: {t}" for t in trouble]
            continue
        variables = household_variables(household, harness)
        responses = split_responses(raw)
        unanswered = 0
        for number_, text in enumerate(responses, 1):
            content, tool_calls, function_call = response_parts(text)
            if tool:
                if not tool_calls or function_call is not None:
                    problems.append(f"{where} response {number_} has no tool call")
                    continue
                if isinstance(content, str) and content.strip():
                    with_text += 1
                allow_extra = block["responses_with_extra_properties"] > 0
                for call in tool_calls:
                    call_probs = tool_argument_problems(
                        call, variables, allow_extra_properties=allow_extra
                    )
                    problems += [f"{where} response {number_}: {p}" for p in call_probs]
                    if not call_probs and _call_has_extra_properties(call, variables):
                        with_extra += 1
                if not any(
                    isinstance(call, dict)
                    and isinstance(call.get("function"), dict)
                    and call["function"].get("name") == ANSWER_FUNCTION
                    for call in tool_calls
                ):
                    unanswered += 1
            elif (
                tool_calls is not None
                or function_call is not None
                or names_a_tool(text)
            ):
                problems.append(f"{where} response {number_} answers through a tool")
        # Only an explanation repair answers through submit_explanations alone
        # (review r1, r1-gates-6).
        explaining = sum(
            r.get("phase") == "explanation_repair"
            and r.get("status") in RESPONSE_STATUSES
            for r in household.records
        )
        if unanswered > explaining:
            problems.append(
                f"{where}: {unanswered} responses carry no {ANSWER_FUNCTION} call, "
                f"and the household made {explaining} explanation repairs"
            )
        predictions, explanations, offered = response_cells(
            responses, variables, tool_only=tool
        )
        rows = {row.get("variable"): row for row in household.rows}
        for variable in variables:
            row = rows.get(variable)
            if row is None:
                continue
            if not same_value(number(row.get("prediction")), predictions[variable]):
                problems.append(
                    f"{where} {variable}: the cell is not the response's value"
                )
            text = row.get("explanation") or None
            kept = explanations[variable]
            if text != kept and not (kept is None and text in offered[variable]):
                problems.append(
                    f"{where} {variable}: the explanation is not the response's"
                )
    if with_text != block["responses_with_text"]:
        problems.append(
            f"{with_text} tool responses carry text beside the call, the spec says "
            f"{block['responses_with_text']}"
        )
    if with_extra != block["responses_with_extra_properties"]:
        problems.append(
            f"{with_extra} tool responses carry extra properties, the spec says "
            f"{block['responses_with_extra_properties']}"
        )
    return problems


def length_truncated(household: Household, ceiling: int) -> list[int]:
    """Indexes of the household's response records that ended at their
    budget: those an escalation follows and those at the ceiling the harness
    could not escalate (parse errors)."""
    records = household.records
    found = []
    for i, record in enumerate(records):
        if record.get("status") != "parse_error":
            continue
        after = records[i + 1] if i + 1 < len(records) else None
        escalated = (
            after is not None
            and after.get("escalated_from_budget_tokens") is not None
            and after.get("attempt") == 1
        )
        if escalated or record.get("completion_budget_tokens") == ceiling:
            found.append(i)
    return found


def gate_parse(run: RunData, block: dict, harness: Harness, card: dict) -> list[str]:
    problems, empty = [], 0
    for household in run.households:
        where = f"scenario_{household.index:03d}"
        raw, trouble = household_raw(household)
        if trouble:
            problems += [f"{where}: {t}" for t in trouble]
            continue
        responses = split_responses(raw)
        answered = sum(r.get("status") in RESPONSE_STATUSES for r in household.records)
        missing = answered - len(responses)
        if missing < 0:
            problems.append(f"{where} holds more responses than its ledger records")
            continue
        truncated = length_truncated(household, card["completion_budget_ceiling"])
        if missing > len(truncated):
            problems.append(
                f"{where} has {missing} responses with no payload and only "
                f"{len(truncated)} length-truncated requests"
            )
        empty += missing
        if card["answer_contract"] == "json":
            for number_, text in enumerate(responses, 1):
                content, tool_calls, function_call = response_parts(text)
                if (
                    tool_calls is not None
                    or names_a_tool(text)
                    or outputs_object(content) is None
                ):
                    problems.append(
                        f"{where} response {number_} is not an outputs object"
                    )
    if empty != block["empty_responses"]:
        problems.append(
            f"{empty} responses carry no payload, the spec says "
            f"{block['empty_responses']}"
        )
    return problems


def start_budget(model: str, variables) -> int | None:
    """The budget the harness opens a request for ``variables`` at: the
    card's start, raised per output and capped (_completion_controls)."""
    from policybench.completion_budget import completion_budget_from_kwargs
    from policybench.config import MODELS
    from policybench.eval_no_tools import _completion_controls

    if not isinstance(variables, list) or not variables:
        return None
    return completion_budget_from_kwargs(
        _completion_controls(
            MODELS[model], include_explanations=True, variables=variables
        )
    )


def exhausted_request(record: dict, ceiling: int) -> bool:
    """A request that ended at the ceiling having used all of it. The records
    hold no finish_reason, so completion_tokens == budget == ceiling stands
    for it; a parse error at the ceiling that used less (Neon starts there)
    may be repaired."""
    return (
        record.get("status") == "parse_error"
        and record.get("completion_budget_tokens") == ceiling
        and record.get("completion_tokens") == ceiling
    )


def gate_budget(run: RunData, block: dict, harness: Harness, card: dict) -> list[str]:
    ceiling = card["completion_budget_ceiling"]
    problems, escalations, exhausted = [], 0, 0
    blanks = dict.fromkeys(BLANK_LABELS, 0)
    labels = {label: name for name, label in BLANK_LABELS.items()}
    for household in run.households:
        where = f"scenario_{household.index:03d}"
        records = household.records
        for i, record in enumerate(records):
            budget = record.get("completion_budget_tokens")
            came_from = record.get("escalated_from_budget_tokens")
            attempt = record.get("attempt")
            before = records[i - 1] if i else None
            if not isinstance(budget, int) or budget > ceiling:
                problems.append(f"{where} record {i + 1} asks {budget!r} tokens")
                continue
            if i == 0 and (record.get("phase") != "initial" or attempt != 1):
                problems.append(f"{where} does not open on an initial first attempt")
            if isinstance(attempt, int) and attempt > 1:
                if (
                    before is None
                    or before.get("status") != "provider_error"
                    or before.get("attempt") != attempt - 1
                    or before.get("completion_budget_tokens") != budget
                    or before.get("phase") != record.get("phase")
                    or came_from is not None
                ):
                    problems.append(f"{where} record {i + 1} is a retry of nothing")
            elif came_from is not None:
                escalations += 1
                if (
                    before is None
                    or before.get("status") != "parse_error"
                    or before.get("completion_budget_tokens") != came_from
                    or came_from >= ceiling
                    or budget != min(2 * came_from, ceiling)
                ):
                    problems.append(
                        f"{where} record {i + 1} escalates {came_from!r} to {budget} "
                        "without a length-truncated request at that budget below "
                        "the ceiling"
                    )
            elif attempt != 1 or budget != (
                start := start_budget(run.model, record.get("variables"))
            ):
                problems.append(
                    f"{where} record {i + 1} starts at {budget}, not the card's "
                    f"{start if attempt == 1 else 'first attempt'}"
                )
        spent = [i for i, r in enumerate(records) if exhausted_request(r, ceiling)]
        at_ceiling = bool(spent)
        # The harness asks nothing more for the outputs a request left at the
        # ceiling, and nothing else is left to ask (release-driver-gates.md,
        # gate 7; review r1, r1-gates-5).
        if spent and spent[0] < len(records) - 1:
            problems.append(
                f"{where} asks again after record {spent[0] + 1} used the whole ceiling"
            )
        cells = [r for r in household.rows if r.get("failure_source") == EXHAUSTED]
        if cells and not at_ceiling:
            problems.append(f"{where} has outputs exhausted below the ceiling")
        if any(row.get("prediction") not in ("", None) for row in cells):
            problems.append(f"{where} has an exhausted output with a value")
        exhausted += len(cells)
        # Every blank output and every label is counted (review r2,
        # r2-gates-3): the harness labels only an output left at the ceiling.
        for row in household.rows:
            label = row.get("failure_source")
            if label not in FAILURE_SOURCES:
                problems.append(
                    f"{where} {row.get('variable')} carries the failure_source "
                    f"{label!r}, which the harness never writes"
                )
            elif row.get("prediction") in ("", None):
                blanks[labels[label]] += 1
    if blanks != block["blank_outputs"]:
        problems.append(
            f"blank outputs by label are {blanks}, the spec says "
            f"{block['blank_outputs']}"
        )
    state = run.state or {}
    if escalations != block["escalations"]:
        problems.append(
            f"{escalations} escalations, the spec says {block['escalations']}"
        )
    if state.get("budget_escalation_count") != escalations:
        problems.append(
            f"run_state counts {state.get('budget_escalation_count')!r} escalations"
        )
    if exhausted != block["exhausted_outputs"]:
        problems.append(
            f"{exhausted} outputs exhausted at the ceiling, the spec says "
            f"{block['exhausted_outputs']}"
        )
    return problems


TREATMENT_FIELDS = {
    "answer_contract": "answer_contract",
    "tool_choice_mode": "tool_choice_mode",
    "explanation_chunk_size": "chunk_size",
    "initial_completion_budget_tokens": "initial_completion_budget_tokens",
    "max_repair_rounds": "max_repair_rounds",
    "request_timeout_seconds": "request_timeout_seconds",
    "thinking": "thinking",
    "openrouter_provider": "openrouter_provider",
}


def gate_sidecars(run: RunData, block: dict, harness: Harness, card: dict) -> list[str]:
    from policybench.config import MODELS

    contract = response_contract()
    problems = []
    state = run.state or {}
    if state.get("workload") != harness.workload:
        problems.append("run_state's workload is not the manifest's")
    for household in run.households:
        where = f"scenario_{household.index:03d}"
        meta = household.meta
        if not isinstance(meta, dict):
            problems.append(f"{where} has no sidecar")
            continue
        if meta.get("scenario_hash") != harness.scenario_hash(household.index):
            problems.append(f"{where}'s scenario_hash is not the manifest's")
        if meta.get("response_contract") != contract:
            problems.append(f"{where}'s response contract is not the harness's")
        if meta.get("programs") != harness.programs[household.scenario_id]:
            problems.append(f"{where}'s programs are not the harness's")
        if meta.get("models") != {run.model: MODELS[run.model]}:
            problems.append(f"{where} names models {meta.get('models')!r}")
        ceilings = (meta.get("completion_budget_escalation") or {}).get(
            "model_ceilings"
        )
        if ceilings != {run.model: card["completion_budget_ceiling"]}:
            problems.append(f"{where}'s ceiling is not the card's")
        treatment = (meta.get("treatment") or {}).get(run.model) or {}
        wrong = sorted(
            name
            for name, key in TREATMENT_FIELDS.items()
            if treatment.get(name) != card[key]
        )
        if wrong:
            problems.append(f"{where}'s treatment differs from the card: {wrong}")
    return problems


def gate_pricing(run: RunData, block: dict, harness: Harness, card: dict) -> list[str]:
    from policybench.config import MODELS, PRICE_OVERRIDES_PER_1M

    model_id = MODELS[run.model]
    problems = []
    rates = PRICE_OVERRIDES_PER_1M.get(run.model)
    if rates != block["rates_per_1m"]:
        problems.append(
            f"the config prices {run.model} at {rates}, not the run's "
            f"{block['rates_per_1m']}"
        )
    priced, unknown, repriced = 0, 0, []
    for record in all_records(run):
        if not costed(record):
            unknown += 1
            continue
        priced += 1
        where = f"{record.get('scenario_id')} {record.get('call_key')}"
        if (
            record.get("prompt_tokens") is None
            or record.get("completion_tokens") is None
        ):
            problems.append(f"{where} is costed without its tokens")
            continue
        cost, estimated = reprice(run.model, model_id, record)
        if cost is None or estimated:
            problems.append(f"{where} has no override price")
            continue
        recorded_cost = (
            record.get("cached_response_cost_usd")
            if record.get("cache_hit") is True
            else record["total_cost_usd"]
        )
        if (
            recorded_cost is None
            or abs(cost - float(recorded_cost)) > REPRICE_TOLERANCE_USD
        ):
            problems.append(
                f"{where} reprices to {cost:.6f}, the ledger says {recorded_cost}"
            )
        repriced.append(cost)
    if priced != block["priced_calls"] or unknown != block["unknown_cost_calls"]:
        problems.append(
            f"{priced} priced and {unknown} unknown-cost calls, the spec says "
            f"{block['priced_calls']} and {block['unknown_cost_calls']}"
        )
    total = math.fsum(repriced)
    if round(total, 4) != round(block["repriced_total_usd"], 4):
        problems.append(
            f"the repriced total is {total:.6f}, the spec says "
            f"{block['repriced_total_usd']}"
        )
    return problems


def run_bound(run: RunData, block: dict) -> tuple[float, float]:
    """(repriced known cost, unknown-cost calls at their ceilings) of a run."""
    from policybench.config import MODELS

    model_id = MODELS[run.model]
    known, unknown = [], []
    for record in all_records(run):
        if costed(record) and record.get("prompt_tokens") is not None:
            cost, _ = reprice(run.model, model_id, record)
            known.append(cost if cost is not None else record["total_cost_usd"])
        elif costed(record):
            known.append(record["total_cost_usd"])
        else:
            unknown.append(unknown_call_bound(run.model, model_id, record, block))
    return math.fsum(known), math.fsum(unknown)


def layout_problems(run_dir: Path, count: int) -> list[str]:
    """The run folder holds the supervisor's files and nothing else, and no
    retry or row-repair artifact sits beside it (REPAIR_ARTIFACTS)."""
    if not run_dir.is_dir():
        return ["no run folder"]
    problems = []
    extra = sorted({p.name for p in run_dir.iterdir()} - RUN_FILES)
    if extra:
        problems.append(f"the run folder holds other files: {extra[:6]}")
    expected = {
        f"scenario_{index:03d}{suffix}"
        for index in range(count)
        for suffix in HOUSEHOLD_SUFFIXES
    }
    scenarios = run_dir / "scenarios"
    found = {p.name for p in scenarios.iterdir()} if scenarios.is_dir() else set()
    if found - expected:
        problems.append(f"scenarios/ holds other files: {sorted(found - expected)[:6]}")
    repairs = sorted(
        str(path.relative_to(run_dir.parent))
        for path in run_dir.parent.rglob("*")
        if path.name in REPAIR_ARTIFACTS
    )
    if repairs:
        problems.append(f"retry or row-repair artifacts beside the run: {repairs[:6]}")
    return problems


def gate_equality(run: RunData, block: dict, harness: Harness, card: dict) -> list[str]:
    problems = layout_problems(run.run_dir, len(harness.scenario_ids))
    rows = [row for household in run.households for row in household.rows]
    headers = {tuple(h.header) for h in run.households}
    if headers != {tuple(run.header)}:
        problems.append("predictions.csv's columns are not the household files'")
    if len(rows) != len(run.rows):
        problems.append(
            f"predictions.csv has {len(run.rows)} rows, the files {len(rows)}"
        )
    for household in run.households:
        variables = household_variables(household, harness)
        got = [(row.get("scenario_id"), row.get("variable")) for row in household.rows]
        if got != [(household.scenario_id, v) for v in variables]:
            problems.append(
                f"scenario_{household.index:03d} does not hold the manifest's outputs"
            )
    if len(rows) != block["outputs"] or len(run.households) != block["households"]:
        problems.append(
            f"{len(rows)} outputs in {len(run.households)} households, the spec says "
            f"{block['outputs']} in {block['households']}"
        )
    for number_, (left, right) in enumerate(zip(run.rows, rows, strict=False), 1):
        for column in run.header:
            a, b = left.get(column), right.get(column)
            if a == b:
                continue
            if (
                column not in TEXT_COLUMNS
                and number(a) is not None
                and same_number(number(a), number(b), NUMBER_TOLERANCE)
            ):
                continue
            problems.append(f"predictions.csv row {number_} {column} differs")
            break
        if len(problems) > 20:
            break
    return problems


GATE_FUNCTIONS = {
    "1": gate_supervisor,
    "2": gate_spend,
    "3": gate_ledger,
    "4": gate_identity,
    "5": gate_transport,
    "6": gate_parse,
    "7": gate_budget,
    "8": gate_sidecars,
    "9": gate_pricing,
    "11": gate_equality,
}


def card_problems(block: dict, card: dict) -> list[str]:
    """The spec's contract, budgets and ceiling must be the card's."""
    wanted = {
        "answer_contract": card["answer_contract"],
        "initial_completion_budget_tokens": card["initial_completion_budget_tokens"],
        "completion_budget_ceiling": card["completion_budget_ceiling"],
    }
    return [
        f"the spec's {name} is {block[name]!r}, the card's {value!r}"
        for name, value in wanted.items()
        if block[name] != value
    ]


@dataclass
class RunReport:
    slug: str
    model: str
    run: str
    failures: dict[str, list[str]]
    known_usd: float
    unknown_bound_usd: float
    hashes: dict[str, str]
    block_sha256: str


def check_run(
    slug: str, model: str, runs_root: Path, block: dict, harness: Harness
) -> RunReport:
    """Run gates 1-9 and 11 on one run (gate 10 spans a ruling's runs)."""
    run_dir = runs_root / block["run"]
    card = harness.card(model)
    data = read_run(slug, model, run_dir, harness.scenario_ids)
    failures = {}
    problems = card_problems(block, card)
    if (data.state or {}).get("treatment_fingerprint", {}).get("model_id") != card[
        "model_id"
    ]:
        problems.append("run_state's treatment names another model id")
    if problems:
        failures["card"] = problems
    for number_, gate in GATE_FUNCTIONS.items():
        found = gate(data, block, harness, card)
        if found:
            failures[number_] = found
    known, unknown = run_bound(data, block)
    return RunReport(
        slug,
        model,
        block["run"],
        failures,
        known,
        unknown,
        folder_hashes(run_dir),
        block_sha256(block),
    )


def cap_bounds(reports: dict[str, RunReport], spec: dict) -> dict[str, dict]:
    """Gate 10, per ruling: the runs' repriced cost and unknown-call bounds
    plus the spend outside the run folders, against the cap.

    Where the ruling carries a verified bound (d2873's, the read's own total
    of every call with each uncertain call at its ceiling), the bound must
    equal it within REPRICE_TOLERANCE_USD. A bound above it fails, and so
    does one below it (review r3, r3-round-diff-2): the spec's outside_runs_usd
    is the read's total less the runs' own calls, so a figure set below the
    truth lowers the bound under the read's and fails here."""
    bounds = {}
    for ruling, cap in spec["caps"].items():
        known = math.fsum(reports[s].known_usd for s in cap["models"])
        unknown = math.fsum(reports[s].unknown_bound_usd for s in cap["models"])
        total = known + unknown + cap["outside_runs_usd"]
        problems = []
        if total > cap["cap_usd"]:
            problems.append(f"bound ${total:.6f} exceeds the ${cap['cap_usd']} cap")
        verified = cap["verified_bound_usd"]
        if verified is not None and total > verified + REPRICE_TOLERANCE_USD:
            problems.append(f"bound ${total:.6f} exceeds the verified ${verified}")
        if verified is not None and total < verified - REPRICE_TOLERANCE_USD:
            problems.append(
                f"bound ${total:.6f} falls below the verified ${verified}: the "
                "spend outside the runs or a run's figures miss calls the read "
                "counted"
            )
        bounds[ruling] = {
            "cap_usd": cap["cap_usd"],
            "models": sorted(cap["models"]),
            "runs_repriced_usd": round(known, 9),
            "unknown_calls_at_ceiling_usd": round(unknown, 9),
            "outside_runs_usd": cap["outside_runs_usd"],
            "bound_usd": round(total, 6),
            "verified_bound_usd": verified,
            "problems": problems,
        }
    return bounds


def run_gates(
    spec: dict,
    models: dict[str, str],
    runs_root: Path,
    manifest: Path,
    rulings: dict | None = None,
) -> dict:
    """All eleven gates on every run; the record --step run-gates writes.

    Refuses before reading a run when the spec holds a placeholder, when its
    caps are not ``rulings`` (finish_ergo passes RULING_CAPS) or when a
    provider override is set in the environment."""
    validate_spec(spec, models, rulings)
    overrides = sorted(name for name in os.environ if name.startswith("POLICYBENCH_"))
    if overrides:
        raise GateError(f"unset the harness overrides before the gates: {overrides}")
    harness = Harness.load(manifest)
    reports = {
        slug: check_run(slug, model, runs_root, spec["runs"][slug], harness)
        for slug, model in models.items()
    }
    caps = cap_bounds(reports, spec)
    record = {
        "note": (
            "The eleven run-folder gates of the release, written by "
            "scripts/finish_ergo.py --step run-gates from each run folder "
            "and docs/ergo/spec.json. prepare runs the gates again and "
            "requires this record as committed; export requires it to pass on "
            "the run files docs/ergo/input_pins.json pins."
        ),
        "manifest_sha256": harness.workload["manifest_sha256"],
        "runs": {
            slug: {
                "model": report.model,
                "run": report.run,
                "spec_block_sha256": report.block_sha256,
                "files_sha256": report.hashes,
                "gates": {
                    number_: "fail" if number_ in report.failures else "pass"
                    for number_ in GATES
                    if number_ != "10"
                },
                "card": "fail" if "card" in report.failures else "pass",
                "repriced_usd": round(report.known_usd, 9),
                "unknown_calls_at_ceiling_usd": round(report.unknown_bound_usd, 9),
            }
            for slug, report in reports.items()
        },
        "caps": {
            ruling: {k: v for k, v in bound.items() if k != "problems"}
            | {"gate": "fail" if bound["problems"] else "pass"}
            for ruling, bound in caps.items()
        },
    }
    failures = [
        f"{slug} gate {number_} ({GATES.get(number_, 'card')}): {'; '.join(found[:6])}"
        for slug, report in reports.items()
        for number_, found in report.failures.items()
    ] + [
        f"cap {ruling} (gate 10, {GATES['10']}): {'; '.join(bound['problems'])}"
        for ruling, bound in caps.items()
        if bound["problems"]
    ]
    return {"record": record, "failures": failures, "caps": caps}


def record_passes(record: dict) -> bool:
    """Every gate of every run, the card check and every cap passed."""
    runs = record.get("runs") if isinstance(record, dict) else None
    caps = record.get("caps") if isinstance(record, dict) else None
    return (
        isinstance(runs, dict)
        and isinstance(caps, dict)
        and bool(runs)
        and bool(caps)
        and all(
            isinstance(run, dict)
            and run.get("card") == "pass"
            and set(run.get("gates") or {}) == set(GATES) - {"10"}
            and all(value == "pass" for value in run["gates"].values())
            for run in runs.values()
        )
        and all(isinstance(c, dict) and c.get("gate") == "pass" for c in caps.values())
    )
