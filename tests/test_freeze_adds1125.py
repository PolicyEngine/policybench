"""The board additions' freeze (scripts/freeze_adds1125.py).

MOCK DATA: stages, receipts and gate records below are synthetic; base files
come from git at the base commit. Nothing freezes, renders or calls a
provider.
"""

from __future__ import annotations

import ast
import copy
import hashlib
import inspect
import json
import re
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "scripts"))

import date_adds1125_judge_verdicts as dating  # noqa: E402
import finish_adds1125 as driver  # noqa: E402
import freeze_adds1125 as freeze  # noqa: E402

EXCLUSIONS = "reference_exclusions.json"
BOUND = f"publish/{driver.RUN_NAME}/us/{EXCLUSIONS}"


def no_triage_spec(monkeypatch) -> dict:
    """MOCK: the committed spec with no triage decision, for the tests that
    pair it with release 20261111's record, read from git at BASE_COMMIT.
    That record holds no triage wave, so a decision the lead records at
    design step 5 would stop them; on this copy it moves no pin here (review
    r4, r4-round-diff-1). tests/test_finish_adds1125.py's
    test_the_release_names_its_tag_base_and_five_models pins the committed
    spec's empty list."""
    spec = {**driver.load_spec(), "triage_adjudications": []}
    monkeypatch.setattr(driver, "load_spec", lambda: copy.deepcopy(spec))
    return spec


def test_the_freeze_adds_the_drivers_five_models():
    assert freeze.NEW_MODELS == driver.MODELS
    assert len(freeze.NEW_MODELS) == 5
    assert freeze.BOARD_MODELS == 57
    assert freeze.driver is driver and freeze.dating is dating


# --- The exclusion record: release 20261111's, unchanged -----------------------


def _stage(tmp_path, text: str, **receipt):
    stage = tmp_path / "stage"
    path = stage / BOUND
    path.parent.mkdir(parents=True)
    path.write_text(text)
    sha = hashlib.sha256(text.encode()).hexdigest()
    freeze.write_json(stage / "stage.json", {"files": {BOUND: sha}, **receipt})
    return stage, {"files": {BOUND: sha}}


def base_text() -> str:
    return driver.exclusions_text(driver.release_exclusion_record())


def test_the_stage_scores_on_the_bases_exclusion_record(tmp_path):
    stage, receipt = _stage(tmp_path, base_text())
    assert (
        freeze.verify_base_exclusions(stage, receipt, base_text())
        == driver.RELEASE_REFERENCE_SHA256[EXCLUSIONS]
    )


def test_an_exclusion_record_that_is_not_the_bases_is_refused(tmp_path):
    record = driver.release_exclusion_record()
    record["exclusions"] = record["exclusions"][:-1]
    stage, receipt = _stage(tmp_path, driver.exclusions_text(record))
    with pytest.raises(SystemExit, match="rules no exclusion"):
        freeze.verify_base_exclusions(stage, receipt, base_text())
    with pytest.raises(SystemExit, match="does not match its pin"):
        freeze.verify_base_exclusions(stage, receipt, driver.exclusions_text(record))


def test_a_stage_that_records_an_exclusion_install_is_refused(tmp_path):
    stage, receipt = _stage(
        tmp_path, base_text(), exclusions_installed={"sha256": "0" * 64}
    )
    with pytest.raises(SystemExit, match="records an exclusion install"):
        freeze.verify_base_exclusions(stage, receipt, base_text())


def test_a_receipt_that_does_not_bind_the_record_is_refused(tmp_path):
    stage, _ = _stage(tmp_path, base_text())
    with pytest.raises(SystemExit, match="does not bind"):
        freeze.verify_base_exclusions(stage, {"files": {}}, base_text())


# --- The run gates' record, bound by the receipt -------------------------------


def test_the_receipt_must_bind_the_committed_run_gate_record(tmp_path, monkeypatch):
    record = tmp_path / "run_gates.json"
    record.write_text("{}\n")
    monkeypatch.setattr(driver, "RUN_GATES", record)
    checked = []
    monkeypatch.setattr(driver, "verify_run_gate_pins", lambda: checked.append(1))
    bound = {"path": driver.RUN_GATES_PATH, "sha256": freeze.digest(record)}
    freeze.verify_run_gates_bound({"run_gates": bound})
    assert checked == [1]
    for wrong in (None, {**bound, "sha256": "0" * 64}, {**bound, "path": "x"}):
        with pytest.raises(SystemExit, match="does not bind"):
            freeze.verify_run_gates_bound({"run_gates": wrong})
    assert checked == [1]


def _receipt_stage(tmp_path, monkeypatch):
    """MOCK: a stage holding a tiny file at every path verify_receipt
    requires bound, its receipt binding each, and the committed run-gate
    record a temp file; the verdict inventory and the pins check are stubs
    that record their calls."""
    stage = (tmp_path / "stage").resolve()
    bundle = Path("publish") / freeze.RUN
    names = [bundle / "us" / name for name in driver.REFERENCE_FILES]
    names += [
        bundle / "us/predictions.csv",
        bundle / "annotations" / freeze.ADJUDICATIONS,
    ]
    names += [bundle / "annotations" / name for name in freeze.ANNOTATION_CSVS]
    names += [bundle / "annotations" / freeze.EXPLANATIONS]
    names += [
        Path("inputs") / slug / name
        for slug in freeze.NEW_MODELS
        for name in driver.PINNED_INPUTS
    ]
    names += [
        Path(driver.BUILD_COPY) / name
        for name in (
            *driver.BUILD_REFERENCE_FILES,
            "final_actions.json",
            freeze.EXPLANATIONS,
        )
    ]
    names += [Path("model-provenance.json"), Path(driver.PROMPT_CHANGES)]
    names += [Path("stage.json"), Path("audit/schema.json")]
    for name in names:
        (stage / name).parent.mkdir(parents=True, exist_ok=True)
        (stage / name).write_text(f"MOCK {name}\n")
    (stage / "audit/cases.jsonl").write_text("")  # no judged case
    names.append(Path("audit/cases.jsonl"))
    payload = stage / f"data-board{freeze.BOARD_MODELS}.json"
    payload.write_text("{}\n")
    record = tmp_path / "run_gates.json"
    record.write_text('{"MOCK": "record"}\n')
    monkeypatch.setattr(driver, "RUN_GATES", record)
    calls = []
    monkeypatch.setattr(
        driver, "verify_verdict_inventory", lambda audit: calls.append("inventory")
    )
    monkeypatch.setattr(driver, "verify_run_gate_pins", lambda: calls.append("pins"))
    receipt = {
        "payload_sha256": freeze.digest(payload),
        "models": freeze.BOARD_MODELS,
        "partial": False,
        "release_tag": driver.RELEASE_TAG,
        "base_tag": driver.BASE_TAG,
        "base_sha256": driver.BASE_SHA256,
        "files": {str(name): freeze.digest(stage / name) for name in names},
        "run_gates": {"path": driver.RUN_GATES_PATH, "sha256": freeze.digest(record)},
    }
    return stage, payload, receipt, calls


def test_the_receipt_check_holds_the_run_gate_record(tmp_path, monkeypatch):
    """Review r2, r2-gates-1: verify_receipt itself, on a receipt that binds
    everything else, stops on a run-gate record at other bytes, and on a
    bound record it holds the committed pins to the record."""
    stage, payload, receipt, calls = _receipt_stage(tmp_path, monkeypatch)
    freeze.write_json(stage / "release-ready.json", receipt)
    assert freeze.verify_receipt(stage, payload, driver.RELEASE_TAG) == receipt
    assert calls == ["inventory", "pins"]
    calls.clear()
    for wrong in (
        {**receipt["run_gates"], "sha256": "0" * 64},
        {**receipt["run_gates"], "path": "docs/adds1125/other.json"},
        None,
    ):
        freeze.write_json(stage / "release-ready.json", {**receipt, "run_gates": wrong})
        with pytest.raises(SystemExit, match="does not bind docs/adds1125/run_gates"):
            freeze.verify_receipt(stage, payload, driver.RELEASE_TAG)
    assert "pins" not in calls


def test_the_receipt_check_stops_when_the_pins_are_not_the_records(
    tmp_path, monkeypatch
):
    stage, payload, receipt, _ = _receipt_stage(tmp_path, monkeypatch)
    freeze.write_json(stage / "release-ready.json", receipt)

    def pins():
        raise SystemExit("MOCK: the pins name run files the record did not gate")

    monkeypatch.setattr(driver, "verify_run_gate_pins", pins)
    with pytest.raises(SystemExit, match="did not gate"):
        freeze.verify_receipt(stage, payload, driver.RELEASE_TAG)


def test_main_reads_the_exclusions_and_the_treatment():
    tree = ast.parse((REPO / "scripts/freeze_adds1125.py").read_text())
    calls = {
        node.name: {
            c.func.id if isinstance(c.func, ast.Name) else c.func.attr
            for c in ast.walk(node)
            if isinstance(c, ast.Call)
        }
        for node in tree.body
        if isinstance(node, ast.FunctionDef)
    }
    assert "verify_base_exclusions" in calls["main"]
    assert "validate_treatment" in calls["main"]


# --- Each run's treatment against its card (review r3, r3-freeze-1, -2) -------
#
# Each run's treatment fingerprint as the supervisor at its run commit
# (29d3ca92 for Carbon and Hydrogen, 8fb3a6b8 for Sol and Astra, 8226785d for
# Neon) writes it, from the cards there: literals, so a card change at HEAD
# that moves a run's treatment fails here. The build found the five cards'
# treatment the same at each run commit and at 8226785d; nothing here reads a
# run's run_state.json.
PROMPT_CONTRACT = "2026-08-09-v2-scoring-contract"
TREATMENTS = {  # model_id, contract, tool choice, first budget, ceiling, timeout
    "carbon": ("gemini/gemini-4-carbon", "json", None, 16384, 32768, 900),
    "hydrogen": ("gemini/gemini-4-hydrogen", "tool", "forced", 16384, 65536, 600),
    "sol": ("gpt-6.2-sol", "tool", "forced", 16384, 128000, 300),
    "astra": ("gpt-6.2-astra", "tool", "forced", 16384, 128000, 300),
    "neon": ("gemini/gemini-4-neon", "tool", "forced", 65536, 65536, 600),
}
SCENARIOS = REPO / "paper/snapshot/20260501/us_scenarios.csv"


def run_fingerprint(slug: str) -> dict:
    model_id, contract, choice, first, ceiling, timeout = TREATMENTS[slug]
    return {
        "fingerprint_version": 3,
        "model_id": model_id,
        "answer_contract": contract,
        "tool_choice_mode": choice,
        "chunk_size": None,
        "prompt_contract_version": PROMPT_CONTRACT,
        "completion_budget_ceiling": ceiling,
        "initial_completion_budget_tokens": first,
        "thinking": {"mode": "provider_default"},
        "request_timeout_seconds": timeout,
        "max_repair_rounds": 2,
    }


def run_state(slug: str, fingerprint: dict) -> dict:
    return {
        "model": driver.MODELS[slug],
        "completed": 100,
        "total": 100,
        "stopped_reason": None,
        "treatment_fingerprint": fingerprint,
    }


TREATMENT_CHANGES = {
    "model_id": lambda fp: "MOCK/other-model",
    "answer_contract": lambda fp: {"tool": "json", "json": "tool"}[
        fp["answer_contract"]
    ],
    "tool_choice_mode": lambda fp: "auto",
    "chunk_size": lambda fp: 8,
    "prompt_contract_version": lambda fp: "MOCK-contract",
    "completion_budget_ceiling": lambda fp: fp["completion_budget_ceiling"] + 1,
    "initial_completion_budget_tokens": lambda fp: (
        fp["initial_completion_budget_tokens"] + 1
    ),
    "thinking": lambda fp: {"mode": "MOCK"},
    "request_timeout_seconds": lambda fp: fp["request_timeout_seconds"] + 1,
    "max_repair_rounds": lambda fp: 3,
}


@pytest.mark.parametrize("slug", sorted(TREATMENTS))
def test_each_runs_treatment_is_its_card_at_head(slug, tmp_path):
    import freeze_snapshot as freezer

    assert set(TREATMENTS) == set(driver.MODELS)
    path = tmp_path / slug / "run_state.json"
    state = run_state(slug, run_fingerprint(slug))
    freeze.verify_fingerprint_fields(freezer, state, path)
    freeze.validate_treatment(freezer, state, path, SCENARIOS)


@pytest.mark.parametrize("field", sorted(TREATMENT_CHANGES))
@pytest.mark.parametrize("slug", sorted(TREATMENTS))
def test_a_treatment_field_off_the_card_stops_the_freeze(slug, field, tmp_path):
    """Each of the ten compared fields, changed alone, is refused by the
    freeze's treatment check; the version-3 field check still passes it."""
    import freeze_snapshot as freezer

    fingerprint = run_fingerprint(slug)
    fingerprint[field] = TREATMENT_CHANGES[field](fingerprint)
    assert fingerprint != run_fingerprint(slug)
    path = tmp_path / slug / "run_state.json"
    state = run_state(slug, fingerprint)
    freeze.verify_fingerprint_fields(freezer, state, path)
    with pytest.raises(SystemExit, match="Run-state treatment disagrees with registry"):
        freeze.validate_treatment(freezer, state, path, SCENARIOS)


FINGERPRINT_FAULTS = {
    "an extra field": (lambda fp: fp.update(x_mock=1), "beyond and lacks"),
    "no version label": (lambda fp: fp.pop("fingerprint_version"), "version is None"),
    "version 2": (lambda fp: fp.update(fingerprint_version=2), "version is 2"),
    "version 2 without the repair rounds": (
        lambda fp: (fp.update(fingerprint_version=2), fp.pop("max_repair_rounds")),
        "version is 2",
    ),
    "version 1": (lambda fp: fp.update(fingerprint_version=1), "version is 1"),
    "version 3 as text": (lambda fp: fp.update(fingerprint_version="3"), "is '3'"),
    "version 3 as a float": (lambda fp: fp.update(fingerprint_version=3.0), "3.0"),
    "version true": (lambda fp: fp.update(fingerprint_version=True), "is True"),
    "no repair rounds": (lambda fp: fp.pop("max_repair_rounds"), "beyond and lacks"),
    "no thinking": (lambda fp: fp.pop("thinking"), "beyond and lacks"),
}


@pytest.mark.parametrize("fault", sorted(FINGERPRINT_FAULTS))
@pytest.mark.parametrize("slug", sorted(TREATMENTS))
def test_a_fingerprint_other_than_version_3s_stops_the_freeze(slug, fault, tmp_path):
    """Review r3, r3-freeze-2: the shared check takes an extra field, an
    unlabelled fingerprint and version 2; the freeze's own field check stops
    each, naming the version or the fields."""
    import freeze_snapshot as freezer

    fingerprint = run_fingerprint(slug)
    edit, message = FINGERPRINT_FAULTS[fault]
    edit(fingerprint)
    with pytest.raises(SystemExit, match=re.escape(message)):
        freeze.verify_fingerprint_fields(
            freezer, run_state(slug, fingerprint), tmp_path / "run_state.json"
        )


def test_main_checks_the_fingerprint_fields_before_the_treatment():
    source = inspect.getsource(freeze.main)
    fields = source.index("verify_fingerprint_fields(freezer, state, state_path)")
    treatment = source.index("validate_treatment(freezer, state, state_path,")
    assert fields < treatment


# --- The snapshot day (review r3, r3-freeze-4) --------------------------------


@pytest.mark.parametrize(
    "snapshot, today, message",
    [
        ("2026-11-26", "2026-11-26", None),
        ("2026-11-25", "2026-11-26", None),
        ("2026-11-26", "2026-11-28", None),
        ("2026-11-24", "2026-11-26", "on or after the last answer's UTC date"),
        ("2026-11-11", "2026-11-26", "on or after the last answer's UTC date"),
        ("2026-11-27", "2026-11-26", "no later than today's UTC date"),
    ],
)
def test_the_snapshot_day_falls_between_the_last_answer_and_today(
    snapshot, today, message
):
    """MOCK window: the last answer on 2026-11-25."""
    window = "2026-06-12 to 2026-11-25"
    if message is None:
        freeze.verify_snapshot_day(snapshot, window, today)
    else:
        with pytest.raises(SystemExit, match=message):
            freeze.verify_snapshot_day(snapshot, window, today)


@pytest.mark.parametrize("window", ["MOCK window", "2026-06-12 to", "", None])
def test_a_window_without_an_end_day_stops_the_freeze(window):
    with pytest.raises(SystemExit, match="does not end on a day"):
        freeze.verify_snapshot_day("2026-11-26", window, "2026-11-26")


def test_main_checks_the_snapshot_day_once_the_window_is_dated():
    source = inspect.getsource(freeze.main)
    window = source.index("window = freezer.model_response_window(")
    day = source.index("verify_snapshot_day(snapshot_date, window, driver.utc_today())")
    dry = source.index("if args.dry_run:")
    assert window < day < dry


# --- The spec and the version description --------------------------------------


@pytest.mark.parametrize(
    "day", ["[LEAD: the UTC day of the freeze, YYYY-MM-DD]", "", "2026-11-1", None]
)
def test_the_freeze_refuses_a_spec_without_a_real_snapshot_day(monkeypatch, day):
    """The spec holds "[LEAD: ...]" for the snapshot day until the lead fills
    it at the freeze. The spec here is a MOCK copy, so the test holds after
    the lead commits the day (review r1, r1-freeze-4)."""
    spec = {**driver.load_spec(), "snapshot_date": day}
    monkeypatch.setattr(driver, "load_spec", lambda: spec)
    with pytest.raises(SystemExit, match="snapshot_date"):
        freeze.release_spec(driver.RELEASE_TAG)


def test_the_freeze_takes_a_filled_spec_that_names_this_release(monkeypatch):
    spec = {**driver.load_spec(), "snapshot_date": "2026-11-26"}
    monkeypatch.setattr(driver, "load_spec", lambda: spec)
    assert freeze.release_spec(driver.RELEASE_TAG) == spec
    with pytest.raises(SystemExit, match="another release"):
        freeze.release_spec("dashboard-data-20261127")


def test_the_live_description_keeps_its_counts_and_names_57_models():
    """Release 20261111's 50 exclusion records keep their engine breakdown;
    the reference engine and re-review clause upgrade from 2.60.0 to 2.165.7,
    and the model count advances from 52 to 57."""
    exclusions = driver.release_exclusion_record()["exclusions"]
    base = json.loads(driver.base_commit_blob(freeze.VERSIONS))
    (live,) = [v for v in base["versions"] if v["id"] == base["default"]]
    expected_desc = (
        live["description"]
        .replace(
            "Scored reference outputs from policyengine-us 2.60.0 (",
            "Scored reference outputs from policyengine-us 2.165.7 (",
        )
        .replace(
            "and the 16 that move on 2.60.0 were re-reviewed and stay excluded",
            "and the 16 that move on 2.165.7 were re-reviewed and stay excluded",
        )
    )
    assert freeze.count_exclusions(live["description"], exclusions) == expected_desc
    assert freeze.count_exclusions(expected_desc, exclusions) == expected_desc
    out = freeze.release_versions(base, exclusions, "2026-12-03")
    (new,) = [v for v in out["versions"] if v["id"] == out["default"]]
    assert new["description"] == expected_desc.replace(" - 52 models", " - 57 models")
    assert new["snapshotLabel"] == "Snapshot 2026-12-03"
    assert freeze.release_versions(out, exclusions, "2026-12-03") == out


# --- Kept code: identical to Fable 5.2's freeze -------------------------------
# (The four functions intentionally updated for the 2026-12-03 policyengine-us
# 2.165.7 upgrade — verify_references, verify_explanations, count_exclusions,
# configure_freezer — are covered by direct tests in this module.)

FREEZE_KEPT = (
    "read_json",
    "write_json",
    "manifest_core_digest",
    "well_formed_sha256",
    "digest",
    "judged_cases",
    "verify_freezer_destinations",
    "verify_held_references",
    "reference_engine_setup",
    "verify_verdicts",
    "repository_input_changes",
    "verify_repository_inputs",
    "verify_scored_outputs",
    "verify_judge_provenance",
    "verify_adjudication_record",
    "payload_differences",
    "base_prediction_rows",
    "base_serving_config",
    "annotation_differences",
    "verify_annotation_amendments",
    "amendments_text",
    "committed_amendments",
    "freeze_amendments",
    "evidence_runs",
    "serving_problems",
    "merge_serving",
    "release_pointer",
    "release_versions",
    "manifest_problems",
)
# Review r1 (r1-freeze-1, r1-freeze-5): an AST match cannot see a callee or a
# constant that changed under it. verify_committed_references and
# verify_frozen call the driver's two-argument verify_reference_pins and
# finalize binds more, so the tests below run them instead, and
# test_every_call_between_the_release_scripts_fits_its_callee holds every
# call's arity.


def _functions(path: Path, rename: dict[str, str]) -> dict[str, str]:
    source = path.read_text()
    for old, new in rename.items():
        source = source.replace(old, new)
    out = {}
    for node in ast.parse(source).body:
        if isinstance(node, ast.FunctionDef):
            body = node.body
            if (
                body
                and isinstance(body[0], ast.Expr)
                and isinstance(body[0].value, ast.Constant)
                and isinstance(body[0].value.value, str)
            ):
                node.body = body[1:] or [ast.Pass()]
            out[node.name] = ast.dump(node)
    return out


@pytest.mark.parametrize("name", FREEZE_KEPT)
def test_kept_freeze_code_is_fable52s(name):
    """The freeze's gates are Fable 5.2's code, docstrings aside, with the
    committed wording amendments (committed_amendments) and the treatment
    check among them, once the base's tag and folder names read as Fable's."""
    rename = {"20261111": "20261027", "adds1125": "fable52"}
    mine = _functions(REPO / "scripts/freeze_adds1125.py", rename)
    theirs = _functions(REPO / "scripts/freeze_fable52.py", {})
    assert mine[name] == theirs[name]
    # Review r1, r1-tests-docs-11: the renaming would hide a stale literal.
    own = _functions(REPO / "scripts/freeze_adds1125.py", {})[name]
    assert "20261027" not in own and "fable52" not in own


# --- Committed wording amendments survive the freeze ---------------------------


def test_the_committed_amendments_survive_unchanged_without_a_stage_list(tmp_path):
    """Release 20261111's committed record (its 2,448 amendments) is what
    the freeze commits when the stage lists none, as triage leaves it."""
    base = driver.base_commit_blob(freeze.ANNOTATIONS / freeze.COMMITTED_AMENDMENTS)
    assert freeze.committed_amendments(tmp_path) == base
    (tmp_path / driver.AMENDMENTS).write_text('{"amendments": []}\n')
    assert freeze.committed_amendments(tmp_path) == base
    freeze.freeze_amendments(tmp_path, tmp_path)
    assert (tmp_path / freeze.COMMITTED_AMENDMENTS).read_bytes() == base


def test_a_stage_list_follows_every_committed_amendment(tmp_path):
    base = json.loads(
        driver.base_commit_blob(freeze.ANNOTATIONS / freeze.COMMITTED_AMENDMENTS)
    )
    item = {"case_id": "us__scenario_000__snap", "field": "reasoning", "old": "a"}
    (tmp_path / driver.AMENDMENTS).write_text(json.dumps({"amendments": [item]}))
    merged = json.loads(freeze.committed_amendments(tmp_path))
    assert merged["amendments"] == base["amendments"] + [item]
    assert merged["note"].startswith(base["note"])
    assert f"after the first {len(base['amendments'])}" in merged["note"]


def test_the_base_amendments_record_holds_2448_amendments():
    record = json.loads(
        driver.base_commit_blob(freeze.ANNOTATIONS / freeze.COMMITTED_AMENDMENTS)
    )
    assert len(record["amendments"]) == 2448


# --- Calls between the release scripts (review r1, r1-freeze-1) ----------------

SCRIPTS = {
    "finish_adds1125.py": driver,
    "freeze_adds1125.py": freeze,
    "date_adds1125_judge_verdicts.py": dating,
}


def _calls(module):
    """Each call in ``module``'s file of one of its own module-level functions,
    or of driver.X or dating.X: (line, name, callee or None, positional
    count, keyword names). Calls with *args or **kwargs are left out."""
    path = Path(module.__file__)
    tree = ast.parse(path.read_text())
    own = {node.name for node in tree.body if isinstance(node, ast.FunctionDef)}
    named = {"driver": driver, "dating": dating}
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        if any(isinstance(a, ast.Starred) for a in node.args) or any(
            k.arg is None for k in node.keywords
        ):
            continue
        func = node.func
        if (
            isinstance(func, ast.Attribute)
            and isinstance(func.value, ast.Name)
            and func.value.id in named
        ):
            name = f"{func.value.id}.{func.attr}"
            callee = getattr(named[func.value.id], func.attr, None)
        elif isinstance(func, ast.Name) and func.id in own:
            name, callee = func.id, getattr(module, func.id)
        else:
            continue
        yield node.lineno, name, callee, len(node.args), [k.arg for k in node.keywords]


def test_every_call_between_the_release_scripts_fits_its_callee():
    """Every driver.X and dating.X call of the three scripts, and every call
    of a script's own function, names a function that takes its arguments.
    Fable 5.2's freeze passed verify_reference_pins a third argument the fork
    removed, and finalize and the freeze crashed on it."""
    wrong, checked = [], 0
    for file, module in SCRIPTS.items():
        for line, name, callee, positional, keywords in _calls(module):
            if callee is None:
                wrong.append(f"{file}:{line} {name} does not exist")
                continue
            if not inspect.isfunction(callee):
                continue
            checked += 1
            try:
                inspect.signature(callee).bind(
                    *[None] * positional, **dict.fromkeys(keywords)
                )
            except TypeError as error:
                wrong.append(f"{file}:{line} {name}: {error}")
    assert wrong == []
    assert checked > 500


def test_the_arity_check_finds_a_stale_call(tmp_path, monkeypatch):
    stale = tmp_path / "stale.py"
    stale.write_text(
        "def main():\n"
        "    driver.verify_reference_pins(1, 2, 3)\n"
        "    driver.no_such_function()\n"
    )
    module = SimpleNamespace(__file__=str(stale))
    found = [(name, callee is None) for _, name, callee, *_ in _calls(module)]
    assert found == [
        ("driver.verify_reference_pins", False),
        ("driver.no_such_function", True),
    ]
    callee = driver.verify_reference_pins
    with pytest.raises(TypeError):
        inspect.signature(callee).bind(None, None, None)


# --- The committed references (review r1, r1-freeze-1) --------------------------

FROZEN = freeze.SNAPSHOT / "runs" / freeze.RUN
SNAPSHOT_FILES = (
    *(FROZEN / name for name in driver.REFERENCE_FILES),
    freeze.SNAPSHOT / "us_reference_outputs.csv",
)


def committed_snapshot(root: Path) -> Path:
    """A copy of the snapshot's reference files as this release freezes them:
    the 2026-12-03 engine upgrade's three reference files and scenarios from
    release 20261111."""
    build = REPO / driver.REFERENCE_BUILD_DIR
    for relative in SNAPSHOT_FILES:
        (root / relative).parent.mkdir(parents=True, exist_ok=True)
        if relative.name in driver.UPGRADED_REFERENCE_FILES:
            (root / relative).write_bytes((build / relative.name).read_bytes())
        elif relative.name == "us_reference_outputs.csv":
            (root / relative).write_bytes((build / driver.CSV_NAME).read_bytes())
        else:
            (root / relative).write_bytes(driver.base_commit_blob(relative))
    return root / freeze.SNAPSHOT


def test_the_committed_references_pass_as_release_20261111_left_them(tmp_path):
    freeze.verify_committed_references(committed_snapshot(tmp_path))


@pytest.mark.parametrize("relative", SNAPSHOT_FILES, ids=lambda path: path.name)
def test_a_committed_reference_off_its_pin_is_refused(tmp_path, relative):
    snapshot = committed_snapshot(tmp_path)
    path = tmp_path / relative
    path.write_bytes(path.read_bytes() + b"\n")
    with pytest.raises(
        SystemExit, match="does not match its pin|does not match policyengine-us"
    ):
        freeze.verify_committed_references(snapshot)


# --- What the freeze wrote (review r1, r1-freeze-1, r1-freeze-5, r1-freeze-8) ----

SNAPSHOT_DATE = "2026-12-03"
ARTIFACT_KEYS = ("tag", "asset", "url", "sha256", "bytes")
COPIED = (freeze.ADJUDICATIONS, *freeze.ANNOTATION_CSVS, freeze.EXPLANATIONS)


def base_manifest() -> dict:
    return json.loads(driver.base_commit_blob(freeze.SNAPSHOT / "manifest.json"))


@pytest.fixture
def frozen(tmp_path, monkeypatch):
    no_triage_spec(monkeypatch)
    stage = tmp_path / "stage"
    staged = stage / "publish" / freeze.RUN / "annotations"
    annotations = tmp_path / "frozen-annotations"
    build_copy = stage / driver.BUILD_COPY
    build_copy.mkdir(parents=True)
    for name in driver.BUILD_REFERENCE_FILES:
        (build_copy / name).write_bytes(
            (REPO / driver.REFERENCE_BUILD_DIR / name).read_bytes()
        )
    explanations_path = driver.build_upgraded_explanations(tmp_path)
    explanations_bytes = explanations_path.read_bytes()
    (build_copy / freeze.EXPLANATIONS).write_bytes(explanations_bytes)
    for directory in (staged, annotations):
        directory.mkdir(parents=True)
        for name in COPIED:
            if name == freeze.EXPLANATIONS:
                (directory / name).write_bytes(explanations_bytes)
            else:
                blob = driver.base_commit_blob(freeze.ANNOTATIONS / name)
                (directory / name).write_bytes(blob)
    (annotations / freeze.COMMITTED_AMENDMENTS).write_bytes(
        driver.base_commit_blob(freeze.ANNOTATIONS / freeze.COMMITTED_AMENDMENTS)
    )
    snapshot = committed_snapshot(tmp_path / "root")
    (snapshot / "model_serving_config.json").write_bytes(
        driver.base_commit_blob(freeze.SNAPSHOT / "model_serving_config.json")
    )
    artifact = {key: f"MOCK {key}" for key in ARTIFACT_KEYS}
    manifest = base_manifest()
    manifest.update(
        snapshot_date=SNAPSHOT_DATE,
        model_response_date="MOCK window",
        published_dashboard_artifact=dict(artifact),
    )
    manifest["live_dashboard_artifact"].update(artifact)
    manifest["scope"]["models"] = freeze.BOARD_MODELS
    manifest["source_run_artifacts"][freeze.RUN]["files"].update(
        driver.RELEASE_REFERENCE_SHA256
    )
    manifest["committed_snapshot_artifacts"]["us_reference_outputs.csv"] = (
        driver.RELEASE_REFERENCE_SHA256[driver.CSV_NAME]
    )
    manifest["audit_annotation_artifacts"]["files"][freeze.EXPLANATIONS] = (
        driver.UPGRADED_EXPLANATIONS_SHA256
    )
    manifest["reference_output_refresh"].update(
        freeze.upgraded_reference_refresh(stage)
    )
    freeze.write_json(snapshot / "manifest.json", manifest)
    monkeypatch.setattr(freeze, "serving_problems", lambda *args: [])
    return SimpleNamespace(
        snapshot=snapshot,
        annotations=annotations,
        manifest=manifest,
        arguments={
            "stage": stage,
            "snapshot": snapshot,
            "annotations": annotations,
            "exclusions_sha256": driver.RELEASE_REFERENCE_SHA256[EXCLUSIONS],
            "pointer": artifact,
            "window": "MOCK window",
            "snapshot_date": SNAPSHOT_DATE,
            "previous_serving": {},
            "incumbents": set(),
            "runs": {},
        },
    )


def test_verify_frozen_takes_the_release_the_freeze_writes(frozen):
    freeze.verify_frozen(**frozen.arguments)


def _manifest_edit(change):
    def edit(frozen):
        change(frozen.manifest)
        freeze.write_json(frozen.snapshot / "manifest.json", frozen.manifest)

    return edit


def _append(relative: str):
    def edit(frozen):
        path = frozen.snapshot.parent.parent.parent / relative
        if relative.startswith("annotations/"):
            path = frozen.annotations / relative.removeprefix("annotations/")
        path.write_bytes(path.read_bytes() + b"\n")

    return edit


FROZEN_CHANGES = {
    "a committed reference": (
        _append(str(FROZEN / "scenarios.csv")),
        "does not match its pin",
    ),
    "the committed exclusion record": (
        _append(str(FROZEN / EXCLUSIONS)),
        "does not match its pin",
    ),
    "the committed us_reference_outputs.csv": (
        _append(str(freeze.SNAPSHOT / "us_reference_outputs.csv")),
        "does not match policyengine-us",
    ),
    "a frozen annotation file": (
        _append("annotations/us_case_notes.csv"),
        "is not the staged one",
    ),
    "the frozen amendments record": (
        _append(f"annotations/{freeze.COMMITTED_AMENDMENTS}"),
        "is not release 20261111's record",
    ),
    "an extra annotation file": (
        lambda f: (f.annotations / "MOCK.csv").write_text("MOCK\n"),
        "Frozen annotation files are not the release's",
    ),
    "the manifest's exclusion block": (
        _manifest_edit(
            lambda m: m["reference_exclusions"].update(
                note=m["reference_exclusions"]["note"] + " MOCK"
            )
        ),
        "changes outside the release: \\['reference_exclusions.note'",
    ),
    "the manifest's excluded count": (
        _manifest_edit(lambda m: m["reference_exclusions"].update(outputs=51)),
        "changes outside the release: \\['reference_exclusions.outputs'",
    ),
    "the manifest's snapshot day": (
        _manifest_edit(lambda m: m.update(snapshot_date="2026-11-25")),
        "does not state the release",
    ),
    "the manifest's model count": (
        _manifest_edit(lambda m: m["scope"].update(models=52)),
        "does not state the release",
    ),
    "the manifest's exclusion pin": (
        _manifest_edit(
            lambda m: m["source_run_artifacts"][freeze.RUN]["files"].update(
                {EXCLUSIONS: "0" * 64}
            )
        ),
        "does not state the release",
    ),
    "a pinned reference's manifest pin": (
        _manifest_edit(
            lambda m: m["source_run_artifacts"][freeze.RUN]["files"].update(
                {"scenarios.csv": "0" * 64}
            )
        ),
        "changes outside the release",
    ),
}


@pytest.mark.parametrize("change", sorted(FROZEN_CHANGES))
def test_verify_frozen_refuses_what_is_not_the_release(frozen, change):
    edit, message = FROZEN_CHANGES[change]
    edit(frozen)
    with pytest.raises(SystemExit, match=message):
        freeze.verify_frozen(**frozen.arguments)


def test_the_manifest_keeps_release_20261111s_exclusion_block():
    """Review r1, r1-freeze-8: the release rules no exclusion, so no leaf of
    the manifest's exclusion block may change."""
    base = base_manifest()
    for key, value in (("note", "MOCK"), ("outputs", 51), ("file", None)):
        changed = copy.deepcopy(base)
        changed["reference_exclusions"][key] = value
        assert freeze.manifest_problems(base, changed) == [
            ("reference_exclusions", key)
        ]
    assert ("reference_exclusions",) not in freeze.MANIFEST_CHANGES


# --- Finalize (review r1, r1-freeze-2, r1-freeze-5, r1-freeze-7, r1-freeze-9) ----
#
# Fable 5.2's finalize tests, ported. MOCK: a completed freeze's receipt, the
# repository's hashes and their changes, the predictions asset, the frozen
# manifest and the rendered paper; driver.stage_upgrade and the publication
# record's gate record their calls, except where a test runs the real gate on
# release 20261111's committed publication record.

TIMING = str(driver.REPOSITORY_INPUT_FILES[2])
PUBLICATION_GATE = driver.verify_publication_record
ASSET = "predictions.csv.gz"
FREEZER = SimpleNamespace(rendered_paper_artifacts=lambda: {"MOCK": "rendered"})
BOUND_ANNOTATIONS = COPIED


@pytest.fixture
def finalizing(tmp_path, monkeypatch):
    stage = tmp_path / "stage"
    stage.mkdir()
    freeze.write_json(stage / "stage.json", {"early": False, "partial": False})
    root = tmp_path / "root"
    (root / FROZEN).mkdir(parents=True)
    asset = b"MOCK predictions asset"
    for path in (stage / ASSET, root / FROZEN / ASSET):
        path.write_bytes(asset)
    # MOCK: the pointer and the annotation files the freeze wrote, as the
    # frozen manifest states them (verify_frozen_bindings, review r3).
    pointer = {
        "asset": "dashboard-data.json",
        "bytes": 1234,
        "repo": "PolicyEngine/policybench",
        "sha256": "1" * 64,
        "tag": driver.RELEASE_TAG,
        "url": "https://example.invalid/MOCK/dashboard-data.json",
        "version": 1,
    }
    (root / freeze.POINTER).parent.mkdir(parents=True)
    freeze.write_json(root / freeze.POINTER, pointer)
    (root / freeze.ANNOTATIONS).mkdir(parents=True)
    pins = {}
    for name in BOUND_ANNOTATIONS:
        path = root / freeze.ANNOTATIONS / name
        path.write_text(f"MOCK {name}\n")
        pins[name] = hashlib.sha256(path.read_bytes()).hexdigest()
    manifest = {
        "snapshot_date": SNAPSHOT_DATE,
        "rendered_paper_artifacts": {},
        "live_dashboard_artifact": {
            **{key: pointer[key] for key in ARTIFACT_KEYS},
            "derivation": "MOCK",
        },
        "audit_annotation_artifacts": {
            "path": str(freeze.ANNOTATIONS),
            "files": pins,
        },
    }
    freeze.write_json(root / freeze.SNAPSHOT / "manifest.json", manifest)
    monkeypatch.setattr(freeze, "ROOT", root)
    required = {str(name): "0" * 64 for name in driver.REPOSITORY_INPUT_FILES}
    receipt = {
        "repository_inputs": {
            **required,
            "app/public/paper/policybench.pdf": None,
            "app/public/paper/web/": "directory",
        },
        "repository_postfreeze": {
            str(freeze.SNAPSHOT / "manifest.json"): "0" * 64,
            str(freeze.VERSIONS): "0" * 64,
        },
        "postfreeze_manifest_core": freeze.manifest_core_digest(manifest),
        "predictions_asset_sha256": hashlib.sha256(asset).hexdigest(),
    }
    made = SimpleNamespace(
        stage=stage,
        root=root,
        receipt=receipt,
        manifest=manifest,
        calls=[],
        changed=[],
        publication=[],
        references=[],
    )
    monkeypatch.setattr(freeze, "verify_committed_references", made.references.append)
    monkeypatch.setattr(driver, "stage_upgrade", made.calls.append)
    monkeypatch.setattr(
        driver,
        "verify_publication_record",
        lambda **kwargs: made.publication.append(kwargs),
    )
    monkeypatch.setattr(driver, "repository_input_hashes", lambda root: {})
    monkeypatch.setattr(
        freeze,
        "repository_input_changes",
        lambda receipt, current, accept_postrender: list(made.changed),
    )
    return made


def finalize(made, day=SNAPSHOT_DATE):
    freeze.finalize(made.stage, made.receipt, FREEZER, day)


def test_finalize_regates_a_rewritten_publication_record(finalizing):
    finalizing.changed.append(TIMING)
    # The MOCK render differs from the manifest's pins: the stop after every
    # gate this test is about.
    with pytest.raises(SystemExit, match="Rendered paper differs"):
        finalize(finalizing)
    assert finalizing.references == [finalizing.root / freeze.SNAPSHOT]
    assert finalizing.calls == [finalizing.stage]
    assert finalizing.publication == [{"checked_on_or_after": SNAPSHOT_DATE}]


def test_finalize_refuses_without_a_new_publication_record(finalizing):
    with pytest.raises(SystemExit, match="unchanged since export"):
        finalize(finalizing)
    assert finalizing.calls == [] and finalizing.publication == []


@pytest.mark.parametrize("day", [None, "", "[LEAD: the UTC day of the freeze]"])
def test_finalize_refuses_without_a_snapshot_day(finalizing, day):
    finalizing.changed.append(TIMING)
    with pytest.raises(SystemExit, match="Finalize needs the spec's snapshot_date"):
        finalize(finalizing, day)
    assert finalizing.calls == [] and finalizing.publication == []


def test_finalize_refuses_a_spec_day_the_frozen_manifest_does_not_state(
    finalizing,
):
    """Review r1, r1-freeze-7: a spec committed after the freeze with an
    earlier day would loosen the publication check's currency rule."""
    finalizing.changed.append(TIMING)
    with pytest.raises(SystemExit, match="is not the day the frozen manifest"):
        finalize(finalizing, "2026-11-11")


def test_finalize_refuses_a_change_outside_the_render(finalizing):
    finalizing.changed.extend([TIMING, "uv.lock"])
    with pytest.raises(SystemExit, match="Finalize refuses repository changes"):
        finalize(finalizing)
    assert finalizing.calls == [] and finalizing.publication == []


def test_finalize_refuses_a_rehearsal_stage(finalizing):
    freeze.write_json(
        finalizing.stage / "stage.json", {"early": True, "partial": False}
    )
    with pytest.raises(SystemExit, match="cannot become a release"):
        finalize(finalizing)


def test_finalize_holds_the_committed_references_before_any_other_check(
    finalizing, monkeypatch
):
    with pytest.raises(SystemExit, match="requires the publication check's record"):
        finalize(finalizing)
    assert finalizing.references == [finalizing.root / freeze.SNAPSHOT]

    def refuse(snapshot):
        raise SystemExit("frozen reference scenarios.csv does not match its pin")

    monkeypatch.setattr(freeze, "verify_committed_references", refuse)
    finalizing.changed.extend([TIMING, "uv.lock"])
    with pytest.raises(SystemExit, match="does not match its pin"):
        finalize(finalizing)
    assert finalizing.calls == [] and finalizing.publication == []


def _asset_edit(where):
    def edit(made):
        path = (made.stage if where == "stage" else made.root / FROZEN) / ASSET
        path.write_bytes(path.read_bytes() + b"MOCK")

    return edit


ASSET_CHANGES = {
    "the uploaded asset": (_asset_edit("stage"), "is not the predictions asset"),
    "the frozen predictions": (_asset_edit("frozen"), "is not the predictions asset"),
    "no uploaded asset": (
        lambda made: (made.stage / ASSET).unlink(),
        "is not the predictions asset",
    ),
    "a receipt without the asset's hash": (
        lambda made: made.receipt.pop("predictions_asset_sha256"),
        "Finalize requires a completed freeze",
    ),
    "a malformed hash": (
        lambda made: made.receipt.update(predictions_asset_sha256="MOCK"),
        "Finalize requires a completed freeze",
    ),
}


@pytest.mark.parametrize("change", sorted(ASSET_CHANGES))
def test_finalize_refuses_a_predictions_asset_the_freeze_did_not_write(
    finalizing, change
):
    """Review r1, r1-freeze-9: the freeze records the asset's sha256 in the
    receipt, and finalize holds the asset and the frozen predictions to it."""
    edit, message = ASSET_CHANGES[change]
    finalizing.changed.append(TIMING)
    edit(finalizing)
    with pytest.raises(SystemExit, match=message):
        finalize(finalizing)
    assert finalizing.calls == [] and finalizing.publication == []


def test_the_freeze_records_the_asset_it_compared():
    """main records the asset's sha256 after it compares the asset with the
    frozen predictions and before it writes the receipt."""
    source = inspect.getsource(freeze.main)
    compared = source.index("The predictions asset is not the frozen predictions")
    recorded = source.index('receipt["predictions_asset_sha256"] = digest(asset)')
    written = source.index("write_json(pending_receipt, receipt)")
    assert compared < recorded < written


# --- Finalize holds the pointer and the frozen annotations (review r3,
# r3-freeze-6) ------------------------------------------------------------------


def _pointer_edit(**changes):
    def edit(made):
        path = made.root / freeze.POINTER
        freeze.write_json(path, {**freeze.read_json(path), **changes})

    return edit


def _annotation_edit(name, remove=False):
    def edit(made):
        path = made.root / freeze.ANNOTATIONS / name
        if remove:
            path.unlink()
        else:
            path.write_bytes(path.read_bytes() + b"MOCK edit\n")

    return edit


POINTER_MESSAGE = "is not the frozen manifest's live_dashboard_artifact"
ANNOTATION_MESSAGE = "Frozen annotation files differ from the manifest's pins"
BINDING_CHANGES = {
    **{
        f"the pointer's {key}": (_pointer_edit(**{key: value}), POINTER_MESSAGE)
        for key, value in {
            "tag": "dashboard-data-20261111",
            "asset": "MOCK.json",
            "url": "https://example.invalid/MOCK/other.json",
            "sha256": "2" * 64,
            "bytes": 1235,
        }.items()
    },
    "no pointer": (
        lambda made: (made.root / freeze.POINTER).unlink(),
        POINTER_MESSAGE,
    ),
    **{
        f"an edited {name}": (_annotation_edit(name), ANNOTATION_MESSAGE)
        for name in BOUND_ANNOTATIONS
    },
    "a missing case notes file": (
        _annotation_edit("us_case_notes.csv", remove=True),
        ANNOTATION_MESSAGE,
    ),
}


@pytest.mark.parametrize("change", sorted(BINDING_CHANGES))
def test_finalize_refuses_a_pointer_or_annotation_off_the_frozen_manifest(
    finalizing, change
):
    """A pointer or an annotation file edited between the freeze and
    finalize stops finalize before it binds the render; the MOCK fixture as
    it stands passes this check and stops on the render (the test above)."""
    edit, message = BINDING_CHANGES[change]
    finalizing.changed.append(TIMING)
    edit(finalizing)
    with pytest.raises(SystemExit, match=message):
        finalize(finalizing)
    assert finalizing.publication == [{"checked_on_or_after": SNAPSHOT_DATE}]


def test_the_pointers_other_fields_are_not_bound(finalizing):
    """repo and version are the app's own; the manifest states neither."""
    finalizing.changed.append(TIMING)
    _pointer_edit(repo="MOCK/repo", version=2)(finalizing)
    with pytest.raises(SystemExit, match="Rendered paper differs"):
        finalize(finalizing)


@pytest.mark.parametrize(
    "edit, message",
    [
        (lambda m: m.pop("live_dashboard_artifact"), POINTER_MESSAGE),
        (lambda m: m["live_dashboard_artifact"].pop("bytes"), POINTER_MESSAGE),
        (lambda m: m.pop("audit_annotation_artifacts"), "pins no annotation files"),
        (
            lambda m: m["audit_annotation_artifacts"].update(path="annotations/MOCK"),
            "pins no annotation files",
        ),
        (
            lambda m: m["audit_annotation_artifacts"].update(files={}),
            "pins no annotation files",
        ),
    ],
)
def test_the_bindings_need_the_manifests_own_pins(finalizing, edit, message):
    manifest = copy.deepcopy(finalizing.manifest)
    freeze.verify_frozen_bindings(manifest)
    edit(manifest)
    with pytest.raises(SystemExit, match=message):
        freeze.verify_frozen_bindings(manifest)


def test_the_committed_pointer_and_annotations_are_the_bases_manifests():
    """On this checkout the pointer and the four annotation files are what
    its manifest states: release 20261111's before the freeze, and this
    release's after it (verify_frozen holds the pointer to the manifest, and
    the freezer pins the annotation files it writes)."""
    freeze.verify_frozen_bindings(
        freeze.read_json(REPO / freeze.SNAPSHOT / "manifest.json")
    )


# --- The freeze's record gate runs the record's change and day checks (review
# r3, r3-tests-docs-2) ------------------------------------------------------------
#
# MOCK: the triage decision, its case and its verdict. The base record and
# exclusion record are release 20261111's, read from git at BASE_COMMIT.

TRIAGE_DAY = "2026-11-26"
TRIAGE_ITEM = {
    "scenario_id": "scenario_950",
    "variable": "mock_output",
    "adjudicated_failure_source": "llm_error",
    "adjudicated_failure_subtype": "thresholds_rates",
    "adjudicated_on": TRIAGE_DAY,
    "reference_verdict": "affirmed",
    "reference_basis": "MOCK: the reference's basis",
    "reasoning": "MOCK: the developer affirms the flagged reference.",
}
TRIAGE_CASE = "us__scenario_950__mock_output"


def _record_stage(tmp_path, monkeypatch, written=None, judged_at=None):
    """The staged record and exclusion record; with ``written``, a MOCK spec
    holding the triage decision and the record with its entry, its case's
    MOCK verdict judged at ``judged_at``; without it, release 20261111's
    record on a MOCK spec with no triage decision (no_triage_spec)."""
    if written is None:
        no_triage_spec(monkeypatch)
    source_us = tmp_path / "us"
    source_us.mkdir()
    (source_us / EXCLUSIONS).write_bytes(
        driver.base_commit_blob(freeze.SNAPSHOT / "runs" / freeze.RUN / EXCLUSIONS)
    )
    cases = tmp_path / "cases"
    record = driver.base_adjudication_record()
    rejudged = frozenset()
    if written is not None:
        spec = {
            "triage_adjudications": [dict(TRIAGE_ITEM)],
            "triage_decided_on": TRIAGE_DAY,
            "triage_adjudications_written_on": written,
        }
        monkeypatch.setattr(driver, "load_spec", lambda: copy.deepcopy(spec))
        case = cases / TRIAGE_CASE
        case.mkdir(parents=True)
        verdict = {
            "reference_suspect": True,
            "case_failure_source": "llm_error",
            "case_failure_subtype": "thresholds_rates",
            "models": [],
        }
        freeze.write_json(case / "verdict.json", verdict)
        freeze.write_json(
            case / "verdict.meta.json",
            {
                "verdict_sha256": freeze.digest(case / "verdict.json"),
                "judge_model_requested": driver.JUDGE_MODEL,
                "judge_model_reported": [driver.JUDGE_MODEL],
                "judged_at_utc": judged_at,
            },
        )
        record = driver.triage_adjudications(record, cases, driver.triage_items())
        rejudged = frozenset({TRIAGE_CASE})
    staged = tmp_path / freeze.ADJUDICATIONS
    staged.write_text(driver.record_text(record))
    return SimpleNamespace(
        staged=staged, source_us=source_us, cases=cases, rejudged=rejudged
    )


def _record_gate(made):
    return freeze.verify_adjudication_record(
        made.staged, made.source_us, made.rejudged, [], made.cases
    )


def test_the_record_gate_takes_the_bases_record(tmp_path, monkeypatch):
    assert _record_gate(_record_stage(tmp_path, monkeypatch)) == 0


def test_the_record_gate_refuses_a_dropped_decision(tmp_path, monkeypatch):
    made = _record_stage(tmp_path, monkeypatch)
    record = json.loads(made.staged.read_text())
    dropped = record["adjudications"].pop(10)
    made.staged.write_text(driver.record_text(record))
    with pytest.raises(SystemExit, match="drop recorded decisions"):
        _record_gate(made)
    assert driver.case_id(dropped) == "us__scenario_067__ssi"


def test_the_record_gate_takes_a_triage_wave_written_on_its_verdicts_day(
    tmp_path, monkeypatch
):
    made = _record_stage(
        tmp_path, monkeypatch, written=TRIAGE_DAY, judged_at="2026-11-26T09:00:00Z"
    )
    assert _record_gate(made) == 0


def test_the_record_gate_refuses_a_triage_wave_written_before_its_verdict(
    tmp_path, monkeypatch
):
    """The MOCK verdict is judged 2026-11-27, after the wave's written day."""
    made = _record_stage(
        tmp_path, monkeypatch, written=TRIAGE_DAY, judged_at="2026-11-27T01:00:00Z"
    )
    with pytest.raises(SystemExit, match="precedes the day of a verdict"):
        _record_gate(made)


# --- What the freeze wrote, with a triage wave (review r5, r5-round-diff-2) ----
#
# The frozen fixture on a MOCK triage spec: the staged and the frozen record
# are the record _record_stage(written=TRIAGE_DAY) builds, release 20261111's
# with the MOCK triage decision appended and its wave named. verify_frozen
# must hold the record to conventions naming the spec's wave
# (driver.decision_wave(driver.triage_items())).


def _write_frozen_record(frozen, record: dict) -> None:
    """``record`` as both the staged and the frozen adjudication record."""
    text = driver.record_text(record)
    staged = frozen.arguments["stage"] / "publish" / freeze.RUN / "annotations"
    for directory in (staged, frozen.annotations):
        (directory / freeze.ADJUDICATIONS).write_text(text)


@pytest.fixture
def frozen_triage(frozen, tmp_path, monkeypatch):
    work = tmp_path / "triage"
    work.mkdir()
    made = _record_stage(
        work, monkeypatch, written=TRIAGE_DAY, judged_at="2026-11-26T09:00:00Z"
    )
    record = json.loads(made.staged.read_text())
    _write_frozen_record(frozen, record)
    return SimpleNamespace(frozen=frozen, record=record)


def test_verify_frozen_takes_a_release_with_a_triage_wave(frozen_triage):
    record = frozen_triage.record
    assert [driver.case_id(e) for e in record["adjudications"]][-1] == TRIAGE_CASE
    assert f"The {TRIAGE_DAY} wave's decisions" in record["date_conventions"]
    freeze.verify_frozen(**frozen_triage.frozen.arguments)


@pytest.mark.parametrize(
    "keep_decision", [True, False], ids=["with the decision", "the base record"]
)
def test_verify_frozen_refuses_the_base_conventions_on_a_triage_release(
    frozen_triage, keep_decision
):
    """The frozen record holds release 20261111's date conventions, which
    name no triage wave, with or without the MOCK decision."""
    record = copy.deepcopy(frozen_triage.record)
    base = driver.base_adjudication_record()
    record["date_conventions"] = base["date_conventions"]
    _write_frozen_record(frozen_triage.frozen, record if keep_decision else base)
    with pytest.raises(SystemExit, match="changes its note, schema or date"):
        freeze.verify_frozen(**frozen_triage.frozen.arguments)


def publication_root(root: Path) -> Path:
    """A synthetic checkout root holding the 2026-12-03 publication record
    (checking policyengine-us 2.165.8 on 2026-12-04), its builder, its bound
    comparison output, and the committed reference-build/."""
    timing = driver.REFERENCE_AUDIT / "verification/sweep_timing.json"
    record = json.loads((REPO / timing).read_text())["publication_check"]
    built = [name for name in record["build_sha256"] if name != "builder"]
    extra = [Path(record["output"])] if isinstance(record.get("output"), str) else []
    for relative in (
        timing,
        driver.REFERENCE_AUDIT / "scripts/build_references_upgrade.py",
        *extra,
        *(driver.REFERENCE_BUILD_DIR / name for name in built),
    ):
        (root / relative).parent.mkdir(parents=True, exist_ok=True)
        (root / relative).write_bytes((REPO / relative).read_bytes())
    return root


@pytest.mark.parametrize(
    "day, message",
    [
        ("2026-12-05", "does not check the newest"),
        ("2026-12-04", "Rendered paper differs"),
    ],
)
def test_finalize_runs_the_real_publication_gate_on_the_bases_record(
    finalizing, monkeypatch, tmp_path, day, message
):
    """The 2026-12-03 publication record read PyPI on 2026-12-04, so finalize
    stops on it for a later snapshot day and passes it for 2026-12-04."""
    root = publication_root(tmp_path / "publication")
    monkeypatch.setattr(
        driver,
        "verify_publication_record",
        lambda **kwargs: PUBLICATION_GATE(root, **kwargs),
    )
    PUBLICATION_GATE(root)
    finalizing.manifest["snapshot_date"] = day
    freeze.write_json(
        finalizing.root / freeze.SNAPSHOT / "manifest.json", finalizing.manifest
    )
    finalizing.receipt["postfreeze_manifest_core"] = freeze.manifest_core_digest(
        finalizing.manifest
    )
    finalizing.changed.append(TIMING)
    with pytest.raises(SystemExit, match=message):
        finalize(finalizing, day)
    assert finalizing.calls == [finalizing.stage]


def test_main_hands_finalize_the_specs_snapshot_day(monkeypatch, tmp_path):
    seen = {}
    stage = tmp_path / "stage"
    stage.mkdir()
    spec = {**driver.load_spec(), "snapshot_date": SNAPSHOT_DATE}
    monkeypatch.setattr(freeze, "ROOT", tmp_path)
    monkeypatch.setattr(freeze, "verify_freezer_destinations", lambda freezer: None)
    monkeypatch.setattr(driver, "require_combined_predictions", lambda path: None)
    monkeypatch.setattr(freeze, "verify_receipt", lambda *args: {"MOCK": "receipt"})
    monkeypatch.setattr(driver, "load_spec", lambda: spec)
    monkeypatch.setattr(
        freeze, "finalize", lambda *args: seen.setdefault("finalize", args)
    )
    freeze.main(["--stage-dir", str(stage), "--finalize"])
    assert seen["finalize"][0] == stage.resolve()
    assert seen["finalize"][1] == {"MOCK": "receipt"}
    assert seen["finalize"][3] == SNAPSHOT_DATE


# --- The dry run runs every gate and writes nothing (review r1, r1-freeze-5) ----
#
# MOCK: every gate below records its call and passes, so this test holds
# main's order and its stop before the first write, not the gates themselves
# (the tests above and the driver's run them). The stage, payload stub, run
# states and serving roster are synthetic.

DRY_RUN_GATES = (
    "verify_freezer_destinations",
    "driver.require_combined_predictions",
    "verify_receipt",
    "verify_repository_inputs",
    "release_spec",
    "verify_upgrade",
    "driver.release_exclusion_record",
    "driver.exclusions_text",
    "verify_base_exclusions",
    "driver.verify_new_model_inputs",
    "driver.verify_no_cache_replays",
    "evidence_runs",
    "validate_dashboard_payload",
    "base_serving_config",
    "verify_scored_outputs",
    "verify_references",
    "verify_explanations",
    "verify_held_references",
    "reference_engine_setup",
    "upgraded_reference_refresh",
    "freezer.reference_policyengine_bundles",
    "driver.base_payload_from_commit",
    "rebuild_payload",
    "verify_verdicts",
    "driver.verify_verdict_inventory",
    "driver.rejudged_cases",
    "verify_judge_provenance",
    "driver.load_amendments",
    "verify_adjudication_record",
    "verify_annotation_amendments",
    "base_prediction_rows",
    *(
        name
        for _ in driver.MODELS
        for name in ("verify_fingerprint_fields", "validate_treatment")
    ),
    "freezer.model_response_window",
    "verify_snapshot_day",
    "freezer.load_adjudications",
    "verify_adjudications_applied",
    "freezer.verify_adjudications_keep_judge_verdicts",
    "release_pointer",
    "release_versions",
    "dating_preview",
)


@pytest.mark.parametrize("stop", [None, *driver.MODELS])
def test_the_dry_run_runs_every_gate_and_writes_nothing(
    tmp_path, monkeypatch, capsys, stop
):
    """With ``stop``, validate_treatment refuses that model's run state
    (review r3, r3-freeze-1): main raises its refusal, after the gates before
    it and before the "nothing written" line."""
    import freeze_snapshot as freezer
    import pandas as pd

    import policybench.adjudications as adjudications
    import policybench.dashboard_schema as dashboard_schema

    calls = []

    def gate(name, result=None):
        def run(*args, **kwargs):
            calls.append(name)
            return result

        return run

    def refuse(*args, **kwargs):
        raise AssertionError("the dry run reached a write")

    incumbents = [f"MOCK incumbent {i}" for i in range(driver.BASE_MODELS)]
    stats = [
        {"model": model, "condition": "no_tools"}
        for model in (*incumbents, *driver.MODELS.values())
    ]
    stage = tmp_path / "stage"
    (stage / f"data-board{freeze.BOARD_MODELS}.json").parent.mkdir()
    (stage / f"data-board{freeze.BOARD_MODELS}.json").write_text(
        json.dumps({"countries": {"us": {"modelStats": stats}}})
    )
    for slug, model in driver.MODELS.items():
        path = stage / "inputs" / slug / "run_state.json"
        path.parent.mkdir(parents=True)
        freeze.write_json(
            path,
            {
                "model": model,
                "completed": 100,
                "total": 100,
                "stopped_reason": None,
                "treatment_fingerprint": run_fingerprint(slug),
            },
        )
    for relative in (freeze.VERSIONS, freeze.SNAPSHOT / "manifest.json"):
        (tmp_path / relative).parent.mkdir(parents=True)
        (tmp_path / relative).write_text("{}\n")
    monkeypatch.setattr(freeze, "ROOT", tmp_path)
    spec = {"snapshot_date": SNAPSHOT_DATE}
    results = {
        "verify_receipt": {"MOCK": "receipt"},
        "release_spec": spec,
        "driver.release_exclusion_record": {"exclusions": []},
        "verify_base_exclusions": "0" * 64,
        "evidence_runs": {},
        "validate_dashboard_payload": [],
        "base_serving_config": {"models": incumbents},
        "reference_engine_setup": {
            "convention_count": next(iter(freezer.NUMBER_WORDS))
        },
        "driver.verify_verdict_inventory": [],
        "driver.rejudged_cases": frozenset(),
        "driver.load_amendments": [],
        "verify_adjudication_record": 0,
        "freezer.model_response_window": "MOCK window",
        "freezer.load_adjudications": [],
        "dating_preview": "MOCK dating preview",
    }
    homes = {"driver": driver, "freezer": freezer}
    for name in DRY_RUN_GATES:
        home, _, attribute = name.rpartition(".")
        module = homes.get(home, freeze)
        if name == "validate_dashboard_payload":
            module = dashboard_schema
        if name == "verify_adjudications_applied":
            module = adjudications
        monkeypatch.setattr(module, attribute, gate(name, results.get(name)))
    refusal = "Run-state treatment disagrees with registry for MOCK"

    def treatment(freezer_, state, state_path, scenarios):
        calls.append("validate_treatment")
        assert state["treatment_fingerprint"] == run_fingerprint(state_path.parent.name)
        if stop is not None and state["model"] == driver.MODELS[stop]:
            raise SystemExit(refusal)

    monkeypatch.setattr(freeze, "validate_treatment", treatment)
    monkeypatch.setattr(freezer, "_model_prediction_rows_sha256", lambda *a: "MOCK")
    monkeypatch.setattr(
        freezer, "_run_state_prediction_evidence", lambda *a: {"kind": "run_state"}
    )
    monkeypatch.setattr(pd, "read_csv", lambda *a, **k: "MOCK frame")
    for module, name in (
        (freeze, "configure_freezer"),
        (freeze, "write_json"),
        (freeze, "freeze_amendments"),
        (freeze, "verify_frozen"),
        (freeze.shutil, "copyfile"),
        (freeze.os, "replace"),
        (freezer, "main"),
        (freezer, "gzip_deterministic"),
    ):
        monkeypatch.setattr(module, name, refuse)
    if stop is not None:
        with pytest.raises(SystemExit, match=refusal):
            freeze.main(["--stage-dir", str(stage), "--dry-run"])
        gates = list(DRY_RUN_GATES)
        reached = gates.index("validate_treatment") + 2 * list(driver.MODELS).index(
            stop
        )
        assert calls == gates[: reached + 1]
        assert "nothing written" not in capsys.readouterr().out
        assert sorted(p.name for p in stage.iterdir()) == [
            "data-board57.json",
            "inputs",
        ]
        return
    freeze.main(["--stage-dir", str(stage), "--dry-run"])
    assert calls == list(DRY_RUN_GATES)
    out = capsys.readouterr().out
    assert "nothing written" in out and "MOCK dating preview" in out
    assert sorted(p.name for p in stage.iterdir()) == ["data-board57.json", "inputs"]


# --- The dry run's dating line (review r1, r1-freeze-6) -------------------------


def test_the_dating_line_names_the_restated_cases_or_the_stop(tmp_path):
    record = driver.base_adjudication_record()
    path = tmp_path / freeze.ADJUDICATIONS
    path.write_text(json.dumps(record))
    case = "us__scenario_122__state_refundable_credits"
    assert freeze.dating_preview(path, frozenset({case})) == (
        "Dating step: the record the freeze commits holds decisions on 1 "
        "re-opened case, which date_adds1125_judge_verdicts.py restates: " + case
    )
    line = freeze.dating_preview(path, frozenset({"us__scenario_000__MOCK"}))
    assert "no committed decision is on a re-opened case" in line
    assert "release 20261111's two waves stay unfilled" in line
    assert "docs/adds1125/design.md, By hand" in line
    assert "saved relaxation patch" not in line
    assert "\n## By hand\n" in (REPO / "docs/adds1125/design.md").read_text()
