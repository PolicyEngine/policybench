"""The release driver that adds Claude Opus 5.6 and Claude Sonnet 5.6
(scripts/finish_claude56.py).

MOCK DATA: every run, answer, verdict, ruling and gate record below is made up.
Base files (references, the adjudication record, the seed digest) are read from git
at the base commit. Nothing here calls a provider, runs a gate on a real run or
reads a new model's answer. Tags, days and engine versions come from
docs/claude56/release.json, so the tests hold whatever that file says.
"""

from __future__ import annotations

import copy
import csv
import dataclasses
import datetime as dt
import functools
import hashlib
import importlib
import inspect
import io
import itertools
import json
import math
import re
import shutil
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pandas as pd
import pytest
from hypothesis import assume, example, given, settings
from hypothesis import strategies as st

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "scripts"))

import finish_claude56 as driver  # noqa: E402
import run_gates_claude56 as gates  # noqa: E402
from restate_claude56_adjudications import JUDGE_FIELDS  # noqa: E402

from policybench.accepted_engines import FILENAME as ENGINES_CHECK  # noqa: E402
from policybench.accepted_engines import compared, comparison_text  # noqa: E402
from policybench.cents import to_cents  # noqa: E402
from policybench.full_run_export import (  # noqa: E402
    CASE_VALUE_COLUMNS,
    ROW_VALUE_COLUMNS,
    SCORED_AGAINST,
)
from policybench.judge_answer import (  # noqa: E402
    ACCEPTED,
    ANSWER_TOOL_DESCRIPTION,
    form_sha256,
)
from policybench.locked_lists import digest, read_lock  # noqa: E402
from policybench.outside_review import APPROVED, reviewed_line  # noqa: E402
from policybench.publication_check import (  # noqa: E402
    COMPARED,
    LEFT_OVER,
    figures,
    still_newest,
)
from policybench.reference_record import ANOTHER_REASON  # noqa: E402
from policybench.release_facts import ReleaseFactsError  # noqa: E402
from policybench.reviewed_files import (  # noqa: E402
    PLACE,
    REPORT,
    REVIEWED,
    SENT,
    WORDING,
    as_they_stand,
    in_checkout,
)
from policybench.saved_csv import read_csv  # noqa: E402
from tests.mock_lock import MockLock, table  # noqa: E402
from tests.mock_lock import review as outside_review  # noqa: E402

SNAPSHOT_PATH = driver.SNAPSHOT.relative_to(REPO)
NEW_MODELS = {"opus": "claude-opus-5.6", "sonnet": "claude-sonnet-5.6"}
NEW = NEW_MODELS["opus"]


def base_blob(path: Path) -> bytes:
    return driver.base_commit_blob(path)


def base_references(directory: Path) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    for name in driver.REFERENCE_FILES:
        (directory / name).write_bytes(base_blob(SNAPSHOT_PATH / name))
    return directory


def spec() -> dict:
    return json.loads((REPO / driver.SPEC_PATH).read_text())


def stops(message: str):
    """The step stops, and its message holds ``message`` as written."""
    return pytest.raises(SystemExit, match=re.escape(message))


@pytest.fixture
def real_release(monkeypatch):
    """release.json as it reads on release day: no stand-ins."""
    facts = dataclasses.replace(driver.FACTS, rehearsal=False)
    monkeypatch.setattr(driver, "FACTS", facts)
    return facts


def rescore(patch, *, returned=(), listed=(), corrected=()) -> None:
    """The outputs this release scores in another way than the base release, by how:
    back from the drops, with several accepted answers, or with a new reference."""
    patch.setattr(driver, "returned_exclusions", lambda: dict.fromkeys(returned))
    patch.setattr(driver, "readings_outputs", lambda: set(listed))
    moved = {"old": 0.0, "new": 1.0}
    patch.setattr(
        driver, "corrected_references", lambda: dict.fromkeys(corrected, moved)
    )


def drop_nothing(patch) -> None:
    rescore(patch)
    patch.setattr(driver, "ruled_exclusions", lambda: [])
    patch.setattr(driver, "expected_exclusion_entries", lambda *a: {})
    patch.setattr(driver, "verify_resolutions", lambda *a: {})
    patch.setattr(driver, "flagged_decisions", lambda *a: {})


@pytest.fixture
def no_drops(monkeypatch):
    """A release that drops nothing, for the checks that don't concern drops."""
    drop_nothing(monkeypatch)


# --- The run gates' record: committed, passing, on the pinned files -----------


CAP = next(iter(spec()["caps"]))


def passing_record() -> dict:
    blocks = spec()["runs"]
    return {
        "note": "MOCK",
        "manifest_sha256": "0" * 64,
        "runs": {
            slug: {
                "model": model,
                "run": blocks[slug]["run"],
                "spec_block_sha256": gates.block_sha256(blocks[slug]),
                "files_sha256": {
                    "predictions.csv": f"{index}" * 64,
                    "run_state.json": f"{index + 5}" * 64,
                    "supervisor.log": "a" * 64,
                    "scenarios": "b" * 64,
                },
                "gates": {n: "pass" for n in gates.GATES if n != "10"},
                "card": "pass",
                "repriced_usd": 1.0,
                "unknown_calls_at_ceiling_usd": 0.0,
            }
            for index, (slug, model) in enumerate(NEW_MODELS.items())
        },
        "caps": {
            ruling: {
                "cap_usd": cap["cap_usd"],
                "models": sorted(cap["models"]),
                "runs_repriced_usd": 1.0,
                "unknown_calls_at_ceiling_usd": 0.0,
                "outside_runs_usd": cap["outside_runs_usd"],
                "bound_usd": 1.0,
                "verified_bound_usd": cap["verified_bound_usd"],
                "gate": "pass",
            }
            for ruling, cap in spec()["caps"].items()
        },
    }


@pytest.fixture
def committed(tmp_path, monkeypatch):
    """HEAD's blobs for the gate record, the spec and the input pins, served
    from a dict; the working-tree files are temp copies."""
    blobs = {}

    def head_blob(path):
        if path not in blobs:
            raise SystemExit(f"{path} is not committed at HEAD")
        return blobs[path]

    def commit(record=None, pins=None, spec_value=None):
        if record is not None:
            text = (json.dumps(record, indent=2, sort_keys=True) + "\n").encode()
            blobs[driver.RUN_GATES_PATH] = text
            (tmp_path / "run_gates.json").write_bytes(text)
        if pins is not None:
            text = (json.dumps(pins, indent=2, sort_keys=True) + "\n").encode()
            blobs[driver.INPUT_PINS_PATH] = text
            (tmp_path / "input_pins.json").write_bytes(text)
        value = spec() if spec_value is None else spec_value
        text = (json.dumps(value, indent=2) + "\n").encode()
        blobs[driver.SPEC_PATH.as_posix()] = text
        (tmp_path / driver.SPEC_PATH).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / driver.SPEC_PATH).write_bytes(text)

    monkeypatch.setattr(driver, "head_blob", head_blob)
    monkeypatch.setattr(driver, "ROOT", tmp_path)
    monkeypatch.setattr(driver, "RUN_GATES", tmp_path / "run_gates.json")
    monkeypatch.setattr(driver, "INPUT_PINS", tmp_path / "input_pins.json")
    return commit


def pins_for(record) -> dict:
    return {
        "note": "MOCK",
        "inputs": {
            slug: {
                "run": run["run"],
                "sha256": {
                    name: run["files_sha256"][name] for name in driver.PINNED_INPUTS
                },
            }
            for slug, run in record["runs"].items()
        },
    }


def test_a_passing_committed_record_on_the_pinned_files_passes(committed):
    record = passing_record()
    committed(record, pins_for(record))
    assert driver.committed_run_gates() == record
    driver.verify_run_gate_pins()


@pytest.mark.parametrize(
    "fault",
    ["a gate failed", "the card failed", "a cap failed", "a gate is missing"],
)
def test_a_record_with_a_failed_gate_is_refused(committed, fault):
    record = passing_record()
    run = record["runs"]["opus"]
    if fault == "a gate failed":
        run["gates"]["7"] = "fail"
    elif fault == "the card failed":
        run["card"] = "fail"
    elif fault == "a cap failed":
        record["caps"][CAP]["gate"] = "fail"
    else:
        del run["gates"]["11"]
    committed(record, pins_for(record))
    with pytest.raises(SystemExit, match="failed run gate"):
        driver.committed_run_gates()
    with pytest.raises(SystemExit, match="failed run gate"):
        driver.verify_run_gate_pins()


def test_a_record_of_another_spec_is_refused(committed):
    record = passing_record()
    changed = spec()
    changed["runs"]["sonnet"]["spent_usd"] = 0.5  # MOCK
    committed(record, pins_for(record), changed)
    with pytest.raises(SystemExit, match="another spec"):
        driver.committed_run_gates()


def test_an_uncommitted_record_or_spec_is_refused(committed, tmp_path):
    record = passing_record()
    committed(record, pins_for(record))
    (tmp_path / "run_gates.json").write_text("{}\n")
    with pytest.raises(SystemExit, match="differs from its HEAD commit"):
        driver.committed_run_gates()
    committed(record, pins_for(record))
    (tmp_path / driver.SPEC_PATH).write_text("{}\n")
    with pytest.raises(SystemExit, match="differs from its HEAD commit"):
        driver.committed_run_gates()


def test_pins_of_files_the_gates_did_not_read_are_refused(committed):
    record = passing_record()
    pins = pins_for(record)
    pins["inputs"]["sonnet"]["sha256"]["predictions.csv"] = "f" * 64
    committed(record, pins)
    with pytest.raises(SystemExit, match="did not gate"):
        driver.verify_run_gate_pins()


def test_prepare_refuses_run_folders_that_no_longer_give_the_record(
    committed, monkeypatch
):
    record = passing_record()
    committed(record, pins_for(record))
    rerun = copy.deepcopy(record)
    monkeypatch.setattr(
        driver,
        "run_gates_result",
        lambda root: {"record": rerun, "failures": [], "caps": {}},
    )
    driver.verify_run_gates(Path("runs"))
    rerun["runs"]["opus"]["files_sha256"]["predictions.csv"] = "e" * 64
    with pytest.raises(SystemExit, match="no longer give the record"):
        driver.verify_run_gates(Path("runs"))
    monkeypatch.setattr(
        driver,
        "run_gates_result",
        lambda root: {"record": record, "failures": ["opus gate 7"], "caps": {}},
    )
    with pytest.raises(SystemExit, match="opus gate 7"):
        driver.verify_run_gates(Path("runs"))


def test_the_run_gates_step_writes_the_record_and_stops_on_a_failure(
    committed, monkeypatch, tmp_path, capsys
):
    record = passing_record()
    caps = {  # MOCK figures
        CAP: {
            "bound_usd": 11.0,
            "cap_usd": 120.0,
            "runs_repriced_usd": 10.0,
            "unknown_calls_at_ceiling_usd": 0.0,
            "outside_runs_usd": 1.0,
        }
    }
    result = {"record": record, "failures": [], "caps": caps}
    monkeypatch.setattr(driver, "run_gates_result", lambda root: result)
    driver.write_run_gates(SimpleNamespace(runs_root=tmp_path))
    assert json.loads((tmp_path / "run_gates.json").read_text()) == record
    assert f"cap {CAP}: bound $11.000000 of $120.0" in capsys.readouterr().out
    result["failures"] = ["sonnet gate 9 (pricing): MOCK"]
    with pytest.raises(SystemExit, match="sonnet gate 9"):
        driver.write_run_gates(SimpleNamespace(runs_root=tmp_path))


@pytest.mark.parametrize(
    "edit",
    [
        lambda caps: caps[CAP].update(outside_runs_usd=118.0),
        lambda caps: caps[CAP].update(cap_usd=400.0),
        lambda caps: caps[CAP].update(verified_bound_usd=0.123),
        lambda caps: caps[CAP].update(models=["opus"]),
        lambda caps: caps.update(d9999=dict(caps[CAP])),
    ],
    ids=["outside spend", "cap", "verified bound", "runs", "a made-up ruling"],
)
def test_a_caps_edit_after_the_record_stops_export(committed, edit):
    """The record binds the spec's
    caps as it binds the run blocks, so a caps edit committed after prepare
    stops export and the freeze (verify_run_gate_pins)."""
    record = passing_record()
    changed = spec()
    edit(changed["caps"])
    committed(record, pins_for(record), changed)
    with pytest.raises(SystemExit, match="other caps"):
        driver.committed_run_gates()
    with pytest.raises(SystemExit, match="other caps"):
        driver.verify_run_gate_pins()


def test_a_record_of_caps_other_than_the_rulings_is_refused(committed):
    """A spec and a record that agree on a cap nobody ruled still stop."""
    changed = spec()
    changed["caps"][CAP]["cap_usd"] = 400.0
    record = passing_record()
    record["caps"][CAP]["cap_usd"] = 400.0
    committed(record, pins_for(record), changed)
    with pytest.raises(SystemExit, match="not the ruled ones"):
        driver.committed_run_gates()


def test_the_run_gates_step_holds_the_run_paths_and_the_rulings(monkeypatch):
    """--step run-gates reads only <runs>/<slug>/run folders and passes the ruled
    caps to the gates."""
    seen = {}

    def run_gates(spec_value, models, runs_root, manifest, rulings=None):
        seen.update(rulings=rulings, models=models)
        return {"record": {}, "failures": [], "caps": {}}

    monkeypatch.setattr(gates, "run_gates", run_gates)
    driver.run_gates_result(Path("runs"))
    assert seen == {"rulings": gates.RULING_CAPS, "models": dict(NEW_MODELS)}
    bad = spec()
    bad["runs"]["opus"]["run"] = "../elsewhere/opus/run"
    monkeypatch.setattr(driver, "load_spec", lambda: bad)
    seen.clear()
    with pytest.raises(SystemExit, match="opus run"):
        driver.run_gates_result(Path("runs"))
    assert seen == {}


def test_pin_inputs_requires_the_gated_files(committed, monkeypatch, tmp_path):
    record = passing_record()
    committed(record)
    pins = pins_for(record)
    monkeypatch.setattr(driver, "input_pins_record", lambda root: pins)
    driver.pin_inputs(SimpleNamespace(runs_root=tmp_path))
    assert json.loads((tmp_path / "input_pins.json").read_text()) == pins
    pins["inputs"]["opus"]["sha256"]["run_state.json"] = "d" * 64
    with pytest.raises(SystemExit, match="not the ones"):
        driver.pin_inputs(SimpleNamespace(runs_root=tmp_path))


def test_the_steps_that_need_runs_require_runs_root():
    for step in ("run-gates", "pin-inputs", "prepare"):
        with pytest.raises(SystemExit):
            driver.parse_args(["--step", step, "--stage-dir", "x"])
    args = driver.parse_args(["--step", "run-gates", "--runs-root", "r"])
    assert args.stage_dir is None


# --- Preparation: prepare_inputs folds two MOCK complete runs ----------------


def _mock_run_rows(reference: pd.DataFrame, model: str) -> pd.DataFrame:
    """A MOCK complete run of ``model``: every reference key, each answered
    with its reference value, with the runner's call provenance, usage and
    provider identity."""
    from policybench.config import MODELS as registry

    frame = reference[driver.KEY].copy()
    frame.insert(0, "model", model)
    frame["prediction"] = reference["value"].to_numpy()
    frame["explanation"] = 'MOCK answer, with "quotes".'
    frame["error"] = None
    frame["raw_response"] = '{"answer": 1}'
    frame["live_calls"] = 1
    frame["cache_hit_calls"] = 0
    frame["live_elapsed_seconds"] = 1.5
    frame["elapsed_seconds"] = 1.5
    frame["estimated_cost_usd"] = 0.001
    frame["total_tokens"] = 900
    frame["provider_resolved_model"] = driver.resolved_model_id(registry[model])
    frame["provider_response_id"] = [f"resp_mock_{i}" for i in range(len(frame))]
    return frame


def _prepare_and_check(root, count, value, missing, blank_model) -> None:
    import freeze_gpt61sol
    import freeze_snapshot as freezer

    from policybench.config import MODELS as registry

    snapshot = base_references(root / "snapshot")
    reference = pd.read_csv(snapshot / "reference_outputs.csv")
    assert len(reference) == driver.BASE_OUTPUTS
    annotations = root / "annotations"
    annotations.mkdir()
    for name in driver.ANNOTATION_FILES:
        (annotations / name).write_text(f"MOCK {name}\n")
    incumbents = [f"mock-incumbent-{index}" for index in range(count)]
    base = pd.concat(
        [
            reference[driver.KEY].assign(
                model=model,
                prediction=float(value),
                explanation='MOCK answer, with "quotes".',
                raw_response="{}",
                provider_resolved_model=model,
                prompt_tokens=100.0,
                completion_tokens=25.0,
                error=None,
            )
            for model in incumbents
        ],
        ignore_index=True,
    )[["model", *driver.KEY, *freezer.PREDICTION_EVIDENCE_COLUMNS[2:]]]
    sources = {}
    for slug, model in NEW_MODELS.items():
        frame = _mock_run_rows(reference, model)
        if model == blank_model:
            gaps = sorted(missing)
            frame.loc[gaps, "prediction"] = None
            frame.loc[gaps, "error"] = "budget_exhausted_at_ceiling: MOCK"
        run_dir = root / "runs" / driver.run_paths()[slug]
        run_dir.mkdir(parents=True)
        frame.to_csv(run_dir / "predictions.csv", index=False)
        state = {
            "model": model,
            "completed": 100,
            "total": 100,
            "stopped_reason": None,
            "treatment_fingerprint": {"model_id": registry[model]},
        }
        driver.write_json(run_dir / "run_state.json", state)
        sources[model] = run_dir / "predictions.csv"
    stage, checked = root / "stage", []
    args = SimpleNamespace(stage_dir=stage, partial=False)
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(driver, "SNAPSHOT", snapshot)
        patch.setattr(driver, "ANNOTATIONS", annotations)
        patch.setattr(driver, "BOARD_MODELS", count + len(NEW_MODELS))
        patch.setattr(
            freeze_gpt61sol,
            "validate_treatment",
            lambda freezer, state, path, scenarios: checked.append(path),
        )
        runs = driver.discover_new_models(root / "runs")
        bundle = driver.prepare_inputs(args, runs, base, reference)
    assert sorted(checked) == sorted(
        p.with_name("run_state.json") for p in sources.values()
    )
    assert set(NEW_MODELS.values()) <= set(
        pd.read_csv(bundle / "us/predictions.csv").model
    )
    folded = pd.read_csv(bundle / "us/predictions.csv", low_memory=False)
    assert sorted(set(folded.model)) == sorted([*incumbents, *NEW_MODELS.values()])
    keys = set(reference[driver.KEY].itertuples(index=False, name=None))
    text = functools.partial(pd.read_csv, dtype=str, keep_default_na=False)
    restored = text(bundle / "us/predictions.csv")
    provenance = json.loads((stage / "model-provenance.json").read_text())
    for model, path in sources.items():
        rows = folded[folded.model == model]
        assert len(rows) == driver.BASE_OUTPUTS
        assert set(rows[driver.KEY].itertuples(index=False, name=None)) == keys
        gaps = sorted(missing) if model == blank_model else []
        assert set(
            rows[rows.prediction.isna()][driver.KEY].itertuples(index=False, name=None)
        ) == {(reference.scenario_id[row], reference.variable[row]) for row in gaps}
        source = text(path).set_index(driver.KEY)
        mine = restored[restored.model == model].set_index(driver.KEY)
        assert mine[list(source.columns)].sort_index().equals(source.sort_index())
        assert provenance[model]["rows"] == driver.BASE_OUTPUTS
        assert provenance[model]["households"] == 100
    excluded = {
        driver.spec_key(r) for r in driver.base_exclusion_record()["exclusions"]
    }
    assert excluded <= keys
    staged_base = pd.read_csv(io.StringIO(base.to_csv(index=False)))
    for model in incumbents:
        assert freezer._model_prediction_rows_sha256(
            folded, model
        ) == freezer._model_prediction_rows_sha256(staged_base, model)
    assert len(folded) == driver.BASE_OUTPUTS * (count + len(NEW_MODELS))


@example(count=1, value=0, missing={0, driver.BASE_OUTPUTS - 1}, blank_model=NEW)
@settings(max_examples=3, deadline=None)
@given(
    count=st.integers(1, 2),
    value=st.integers(-10000, 10000),
    missing=st.sets(st.integers(0, driver.BASE_OUTPUTS - 1), max_size=8),
    blank_model=st.sampled_from(sorted(NEW_MODELS.values())),
)
def test_the_fold_adds_exactly_1984_rows_for_each_new_model(
    tmp_path_factory, count, value, missing, blank_model
):
    """prepare_inputs, for any incumbent count and any blank answers of any
    one new model: the fold keeps every incumbent row byte for byte and adds
    exactly one row per output for each new model, on the reference key set,
    the blanks blank and every cell the run's own text. The outputs the
    base release drops are left out of scoring, never out of the fold."""
    root = tmp_path_factory.getbasetemp() / "claude56-prepare"
    shutil.rmtree(root, ignore_errors=True)
    try:
        _prepare_and_check(root, count, value, missing, blank_model)
    finally:
        shutil.rmtree(root, ignore_errors=True)


def test_discovery_refuses_a_missing_or_unfinished_run(tmp_path):
    from policybench.config import MODELS as registry

    for slug, model in NEW_MODELS.items():
        run_dir = tmp_path / driver.run_paths()[slug]
        run_dir.mkdir(parents=True)
        (run_dir / "predictions.csv").write_text("model\n")
        driver.write_json(
            run_dir / "run_state.json",
            {
                "model": model,
                "completed": 100,
                "total": 100,
                "stopped_reason": None,
                "treatment_fingerprint": {"model_id": registry[model]},
            },
        )
    assert [r.slug for r in driver.discover_new_models(tmp_path)] == list(NEW_MODELS)
    state = tmp_path / driver.run_paths()["sonnet"] / "run_state.json"
    driver.write_json(
        state, {**json.loads(state.read_text()), "completed": 99, "stopped_reason": "x"}
    )
    with pytest.raises(SystemExit, match="sonnet: 99/100"):
        driver.discover_new_models(tmp_path)


# --- Export: incumbents byte for byte, new rows costed -------------------------


def _row(model, **changes):
    return {
        "model": model,
        "condition": "no_tools",
        "n": driver.BASE_SCORED,
        "exact": 40.0,
        "score": 50.0,
        "costUsd": 1.25,
        "totalTokens": 1000,
        **changes,
    }


def test_the_driver_and_the_publisher_carry_the_same_usage():
    """One list says which models' cost, tokens and latency the last board gives."""
    from policybench import carried_usage, publish_dashboard

    held = carried_usage.CARRIED_USAGE
    assert driver.CARRIED_USAGE is held and publish_dashboard.CARRIED_USAGE is held
    assert held == {"claude-fable-5": publish_dashboard.USAGE}


INCUMBENTS = ["mock-incumbent-a", "mock-incumbent-b"]


def _export(tmp_path, monkeypatch, stats):
    """_build_payload_in_scratch on ``stats`` (export_full_run's MOCK
    modelStats), against a MOCK base of two incumbents."""
    import policybench.dashboard_schema as schema
    import policybench.full_run_export as full_run_export

    bundle = tmp_path / "bundle"
    (bundle / "us").mkdir(parents=True, exist_ok=True)
    (bundle / "us/predictions.csv").write_text("model\n")
    live = {"countries": {"us": {"modelStats": [_row(m) for m in INCUMBENTS]}}}
    payload = {"countries": {"us": {"modelStats": copy.deepcopy(stats)}}}
    monkeypatch.setattr(full_run_export, "export_full_run", lambda *a, **k: payload)
    monkeypatch.setattr(schema, "validate_dashboard_payload", lambda *a, **k: [])
    monkeypatch.setattr(driver, "base_restoration_problems", lambda *a, **k: [])
    monkeypatch.setattr(driver, "require_output_grid", lambda *a, **k: None)
    monkeypatch.setattr(driver, "verify_recount", lambda *a: None)
    monkeypatch.setattr(driver, "BASE_MODELS", len(INCUMBENTS))
    monkeypatch.setattr(driver, "BOARD_MODELS", len(INCUMBENTS) + len(NEW_MODELS))
    monkeypatch.setattr(driver, "CARRIED_USAGE", {})
    monkeypatch.setattr(driver, "export_on_base_references", lambda *a, **k: payload)
    spent = {"runs": {slug: {"spent_usd": 1.25} for slug in NEW_MODELS}}
    monkeypatch.setattr(driver, "load_spec", lambda: driver.with_spec_defaults(spent))
    return driver._build_payload_in_scratch(bundle, live)


def test_export_passes_byte_identical_incumbents_and_costed_new_rows(
    tmp_path, monkeypatch
):
    stats = [_row(m) for m in INCUMBENTS] + [_row(m) for m in NEW_MODELS.values()]
    payload = _export(tmp_path, monkeypatch, stats)
    assert len(payload["countries"]["us"]["modelStats"]) == 4


@pytest.mark.parametrize(
    "drift",
    [{"exact": 40.000001}, {"costUsd": 1.26}, {"rank": 3}, {"score": 50}],
    ids=["a score", "a cost", "an added key", "an int for a float"],
)
def test_export_refuses_incumbent_drift(tmp_path, monkeypatch, drift):
    stats = [_row(INCUMBENTS[0], **drift), _row(INCUMBENTS[1])]
    stats += [_row(m) for m in NEW_MODELS.values()]
    with pytest.raises(SystemExit, match="incumbent modelStats drift"):
        _export(tmp_path, monkeypatch, stats)


@pytest.mark.parametrize(
    "cost", [None, float("nan"), float("inf"), -0.01, 0, 0.0, True, "1.0"], ids=repr
)
@pytest.mark.parametrize("model", sorted(NEW_MODELS.values()))
def test_export_refuses_a_new_row_without_a_cost(tmp_path, monkeypatch, model, cost):
    stats = [_row(m) for m in INCUMBENTS]
    stats += [
        _row(m, costUsd=cost) if m == model else _row(m) for m in NEW_MODELS.values()
    ]
    if cost is None:
        # export_full_run leaves costUsd out when it has none.
        for row in stats:
            if row["model"] == model:
                del row["costUsd"]
    with stops("a new model's row does not carry its gated cost"):
        _export(tmp_path, monkeypatch, stats)


@pytest.mark.parametrize("model", sorted(NEW_MODELS.values()))
def test_a_new_rows_cost_is_the_spend_the_gates_verified(tmp_path, monkeypatch, model):
    def export(cost):
        stats = [_row(m) for m in INCUMBENTS]
        stats += [
            _row(m, costUsd=cost if m == model else 1.25) for m in NEW_MODELS.values()
        ]
        return _export(tmp_path, monkeypatch, stats)

    for cost in (1.2451, 1.2549):
        export(cost)
    for cost in (1.2449, 1.2551, 2.5, 0.625):
        with stops("a new model's row does not carry its gated cost"):
            export(cost)


@settings(max_examples=40, deadline=None)
@given(
    added=st.sets(st.sampled_from(sorted(NEW_MODELS.values()))),
    moved=st.one_of(st.none(), st.sampled_from(INCUMBENTS)),
    delta=st.floats(1e-9, 10, allow_nan=False),
)
def test_export_takes_only_the_full_roster_with_every_incumbent_unmoved(
    tmp_path_factory, added, moved, delta
):
    """Hypothesis, on MOCK modelStats (export_full_run stubbed): export's
    roster and drift gates pass exactly when the roster is the incumbents
    plus both additions and every incumbent's stats are the base's byte
    for byte. A roster missing any addition fails the model count; with the
    full roster, an incumbent moved by any amount fails the drift gate. The
    real exporter's effect on incumbents is not exercised here; the drift
    gate holds it on the real export."""
    stats = [_row(m, exact=40.0 + delta) if m == moved else _row(m) for m in INCUMBENTS]
    stats += [_row(m) for m in sorted(added)]
    tmp = tmp_path_factory.mktemp("export")
    try:
        with pytest.MonkeyPatch.context() as patch:
            if added == set(NEW_MODELS.values()) and moved is None:
                _export(tmp, patch, stats)
                return
            message = (
                "did not contain all"
                if added != set(NEW_MODELS.values())
                else "incumbent modelStats drift"
            )
            with pytest.raises(SystemExit, match=message):
                _export(tmp, patch, stats)
    finally:
        shutil.rmtree(tmp)


# --- The run gates' wiring, run ------------------------
#
# MOCK: each step before the check under test is a stub that records its
# call, and the first step after it raises Reached, so each test shows the
# check stops the step on a failing record and lets a passing one on.


class Reached(Exception):
    """The step went past the check under test."""


def _reached(*args, **kwargs):
    raise Reached


def _prepare_stubs(monkeypatch, calls):
    for name in ("validate_stage_path", "verify_upgrade", "check_seed"):
        monkeypatch.setattr(driver, name, lambda *a, n=name, **kw: calls.append(n))
    monkeypatch.setattr(
        driver, "discover_new_models", lambda root: calls.append("discover") or []
    )
    monkeypatch.setattr(driver, "resolve_base", _reached)


PREPARE_FLAGS = pytest.mark.parametrize(
    "flags",
    [[], ["--early"], ["--early", "--partial"]],
    ids=["release", "early", "partial"],
)


def _prepare(tmp_path, flags):
    driver.main(
        [
            "--step",
            "prepare",
            "--runs-root",
            str(tmp_path / "runs"),
            "--stage-dir",
            str(tmp_path / "stage"),
            "--audit-seed",
            str(tmp_path / "seed"),
            "--grounding",
            str(tmp_path / "grounding.csv"),
            *(["--rehearsal"] if driver.FACTS.rehearsal else []),
            *flags,
        ]
    )


@PREPARE_FLAGS
def test_prepare_stops_before_any_fold_on_a_failed_committed_record(
    committed, monkeypatch, tmp_path, flags
):
    record = passing_record()
    record["runs"]["sonnet"]["gates"]["5"] = "fail"
    committed(record, pins_for(record))
    calls = []
    _prepare_stubs(monkeypatch, calls)
    rerun = {"record": record, "failures": [], "caps": {}}
    monkeypatch.setattr(driver, "run_gates_result", lambda root: rerun)
    with pytest.raises(SystemExit, match="failed run gate"):
        _prepare(tmp_path, flags)
    assert calls[-1] == "discover"
    assert not (tmp_path / "stage").exists()


@PREPARE_FLAGS
def test_prepare_stops_before_any_fold_when_the_gates_fail_again(
    committed, monkeypatch, tmp_path, flags
):
    record = passing_record()
    committed(record, pins_for(record))
    calls = []
    _prepare_stubs(monkeypatch, calls)
    rerun = {"record": record, "failures": ["opus gate 7 (MOCK)"], "caps": {}}
    monkeypatch.setattr(driver, "run_gates_result", lambda root: rerun)
    with pytest.raises(SystemExit, match="opus gate 7"):
        _prepare(tmp_path, flags)
    rerun["failures"] = []
    rerun["record"] = copy.deepcopy(record)
    rerun["record"]["runs"]["sonnet"]["files_sha256"]["supervisor.log"] = "e" * 64
    with pytest.raises(SystemExit, match="no longer give the record"):
        _prepare(tmp_path, flags)
    rerun["record"] = record
    with pytest.raises(Reached):
        _prepare(tmp_path, flags)


def _export_stubs(monkeypatch, calls):
    for name in (
        "require_combined_predictions",
        "verify_verdict_inventory",
        "stage_upgrade",
        "verify_snapshot_reference_pins",
        "verify_reference_pins",
        "verify_staged_explanations",
        "verify_parse_failure_flags",
        "verify_new_model_inputs",
        "verify_no_cache_replays",
        "load_seed",
        "verify_rendered_audit",
    ):
        monkeypatch.setattr(driver, name, lambda *a, n=name, **kw: calls.append(n))
    monkeypatch.setattr(driver, "rejudged_cases", lambda stage: frozenset())
    monkeypatch.setattr(driver, "verify_judge_provenance", _reached)


def test_export_stops_on_pins_the_record_did_not_gate(committed, monkeypatch, tmp_path):
    record = passing_record()
    pins = pins_for(record)
    pins["inputs"]["sonnet"]["sha256"]["run_state.json"] = "f" * 64
    committed(record, pins)
    calls = []
    _export_stubs(monkeypatch, calls)
    args = SimpleNamespace(early=False, partial=False, stage_dir=tmp_path / "stage")
    with pytest.raises(SystemExit, match="did not gate"):
        driver.export(args, tmp_path / "bundle", {})
    committed(record, pins_for(record))
    with pytest.raises(Reached):
        driver.export(args, tmp_path / "bundle", {})
    assert calls[-4:] == [
        "verify_new_model_inputs",
        "verify_no_cache_replays",
        "load_seed",
        "verify_rendered_audit",
    ]


def test_export_stops_on_a_failed_committed_record(committed, monkeypatch, tmp_path):
    record = passing_record()
    record["caps"][CAP]["gate"] = "fail"
    committed(record, pins_for(record))
    _export_stubs(monkeypatch, [])
    args = SimpleNamespace(early=False, partial=False, stage_dir=tmp_path / "stage")
    with pytest.raises(SystemExit, match="failed run gate"):
        driver.export(args, tmp_path / "bundle", {})


@pytest.mark.parametrize("step", ["run-gates", "pin-inputs"])
def test_main_runs_the_run_gate_steps_without_a_stage(monkeypatch, tmp_path, step):
    seen = []
    monkeypatch.setattr(driver, "write_run_gates", lambda args: seen.append("gates"))
    monkeypatch.setattr(driver, "pin_inputs", lambda args: seen.append("pins"))
    driver.main(["--step", step, "--runs-root", str(tmp_path)])
    assert seen == ["gates" if step == "run-gates" else "pins"]


# --- No new model's row is a cache replay -------------


def _staged_rows(stage: Path, edit=None) -> None:
    import pandas as pd

    for slug in NEW_MODELS:
        frame = pd.DataFrame(
            {
                "scenario_id": ["MOCK_000", "MOCK_000", "MOCK_001"],
                "live_calls": [1, 1, 2],
                "cache_hit_calls": [0, 0, 0],
            }
        )
        if edit is not None and slug == "opus":
            edit(frame)
        path = stage / "inputs" / slug / "predictions.csv"
        path.parent.mkdir(parents=True, exist_ok=True)
        frame.to_csv(path, index=False)


def test_staged_rows_without_cache_replays_pass(tmp_path):
    _staged_rows(tmp_path)
    driver.verify_no_cache_replays(tmp_path)


def _set(**columns):
    def edit(frame):
        for name, values in columns.items():
            if values is None:
                frame.drop(columns=name, inplace=True)
            else:
                frame[name] = values

    return edit


REPLAYED = _set(live_calls=[0, 0, 2], cache_hit_calls=[1, 1, 0])


def test_the_provenance_check_alone_takes_a_replayed_row(tmp_path):
    """Why the check below exists: verify_call_provenance (kept) needs only
    live + replay > 0."""
    import pandas as pd

    _staged_rows(tmp_path, REPLAYED)
    frame = pd.read_csv(tmp_path / "inputs/opus/predictions.csv")
    frame = frame.assign(live_elapsed_seconds=0.0, elapsed_seconds=1.0)
    driver.verify_call_provenance(frame, NEW)


@pytest.mark.parametrize(
    ("edit", "message"),
    [
        (REPLAYED, "counts cache replays on 2 rows"),
        (_set(cache_hit_calls=[0, 0, 1]), "counts cache replays on 1 rows"),
        (_set(cache_hit_calls=None), "missing call provenance"),
        (_set(cache_hit_calls=[0, float("nan"), 0]), "counts cache replays on 1"),
        (_set(cache_hit_calls=[0, 0, -1]), "counts cache replays on 1 rows"),
        (_set(cache_hit_calls=[0, 0, 0.5]), "counts cache replays on 1 rows"),
        (_set(cache_hit_calls=["0", "0", "x"]), "counts cache replays on 1 rows"),
    ],
    ids=[
        "replayed household",
        "one replayed row",
        "no column",
        "blank",
        "negative",
        "fraction",
        "text",
    ],
)
def test_a_staged_cache_replay_is_refused(tmp_path, edit, message):
    _staged_rows(tmp_path, edit)
    with pytest.raises(SystemExit, match=message):
        driver.verify_no_cache_replays(tmp_path)


def _on(frame, scenario, variable):
    mask = (frame.scenario_id == scenario) & (frame.variable == variable)
    assert mask.sum() == 1
    return frame.index[mask][0]


def _row_reworded(rows, cases):
    at = rows.index[rows.annotation.astype(str).str.len() > 0][0]
    rows.at[at, "annotation"] = str(rows.at[at, "annotation"]) + " MOCK edit."


def _decision_sentence_dropped(rows, cases):
    from policybench.adjudications import adjudication_sentence

    for entry in driver.base_adjudications():
        sentence = adjudication_sentence(entry)
        at = _on(cases, entry["scenario_id"], entry["variable"])
        if sentence in cases.at[at, "case_annotation"]:
            break
    else:
        pytest.fail("no case note holds its decision's sentence")
    cases.at[at, "case_annotation"] = cases.at[at, "case_annotation"].replace(
        sentence, ""
    )


def _case_note_changed(rows, cases):
    cases.at[cases.index[0], "case_annotation"] += " MOCK edit."


def test_the_kept_gate_takes_the_base_releases_own_files():
    """With no case re-opened, the committed files pass the gate as they stand,
    with no decision and with the base release's decisions applied again."""
    rows, cases = driver.base_annotation_frames()
    decisions = driver.base_adjudications()
    assert driver.kept_annotation_problems(rows, cases, frozenset(), []) == []
    assert driver.kept_annotation_problems(rows, cases, frozenset(), decisions) == []
    driver.verify_kept_annotations(rows, cases, frozenset(), decisions)
    # The columns this release may add take no part. Any other one is refused.
    added = (
        rows.assign(**dict.fromkeys(ROW_VALUE_COLUMNS, "$1.00")),
        cases.assign(**dict.fromkeys(CASE_VALUE_COLUMNS, "$1.00")),
    )
    driver.verify_kept_annotations(*added, frozenset(), decisions)
    with stops("the row annotations' columns"):
        driver.verify_kept_annotations(
            rows.assign(MOCK=""), cases, frozenset(), decisions
        )


@pytest.mark.parametrize(
    "fault", [_row_reworded, _decision_sentence_dropped, _case_note_changed]
)
def test_the_kept_gate_refuses_wording_off_the_base_release(fault):
    rows, cases = driver.base_annotation_frames()
    fault(rows, cases)
    with pytest.raises(SystemExit, match="must carry the row annotations"):
        driver.verify_kept_annotations(
            rows, cases, frozenset(), driver.base_adjudications()
        )


# --- Verdicts: a bound sidecar and the template version its case requires -----


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _verdict(models, source="llm_error"):
    return {
        "reference_suspect": False,
        "reference_bug_hypothesis": "",
        "case_failure_source": source,
        "case_failure_subtype": "thresholds_rates",
        "rationale": "The models applied an outdated threshold.",
        "models": [
            {
                "model": m,
                "failure_source": source,
                "failure_subtype": "thresholds_rates",
                "diagnosis": "The model used the prior year's threshold.",
            }
            for m in models
        ],
    }


def _event(kind, **fields):
    return {"type": kind, **fields}


def _attachment(kind, **fields):
    return _event("attachment", attachment={"type": kind, **fields})


def _identity(model_id, name):
    return {
        "modelId": model_id,
        "marketingName": name,
        "knowledgeCutoff": "June 2026",
    }


MOCK_SYSTEM = ["You are MOCK."]


@pytest.fixture(autouse=True)
def mock_system_prompt(monkeypatch):
    """The MOCK judges read a MOCK system prompt, and it is the approved one."""
    monkeypatch.setattr(driver, "JUDGE_SYSTEM_SHA256", form_sha256(MOCK_SYSTEM))


def _clean_transcript(prompt, models, effort="xhigh", form=None):
    schema = {"name": "StructuredOutput", "description": ANSWER_TOOL_DESCRIPTION}
    schema["input_schema"] = form
    call = {
        "type": "tool_use",
        "id": "call-1",
        "name": "StructuredOutput",
        "input": _verdict(list(models)),
    }
    result = {"type": "tool_result", "tool_use_id": "call-1", "content": ACCEPTED}
    return [
        _event("user", message={"content": prompt}),
        _attachment("environment", snapshot={"isGitRepo": False}),
        _attachment("model", identity=_identity(driver.JUDGE_MODEL, "Opus 5.5")),
        _attachment("session_context", context={}),
        _attachment("date"),
        _attachment(
            "prompt_snapshot",
            systemPrompt=MOCK_SYSTEM,
            tools=[{"name": "StructuredOutput", "schema": schema}],
        ),
        *(
            _event(
                "assistant",
                effort=effort,
                message={"model": driver.JUDGE_MODEL, "content": [part]},
            )
            for part in ({"type": "text"}, call)
        ),
        _attachment("structured_output", data=call["input"], toolUseID="call-1"),
        _event("user", message={"content": [result]}),
    ]


def write_verdict(case, verdict, **meta):
    path = case / "verdict.json"
    form = None
    if (case.parents[1] / "schema.json").is_file():
        form = driver.judge_answer_forms(case.parents[1]).get(case.name)
        meta = {"judge_schema_sha256": form and form_sha256(form), **meta}
    driver.write_json(path, verdict)
    driver.write_json(
        case / "verdict.meta.json",
        {
            k: v
            for k, v in {
                "verdict_sha256": _sha(path),
                "prompt_sha256": _sha(case / "prompt.md"),
                "judge_runner": "scripts/run_audit_claude.sh",
                "judge_model_requested": driver.JUDGE_MODEL,
                "judge_model_reported": [driver.JUDGE_MODEL],
                "judged_at_utc": "2027-03-02T12:00:00+00:00",
                "judge_template_version": driver.JUDGE_TEMPLATE_VERSION,
                "judge_isolation": {"tools": "none (--tools '')"},
                "judge_auth": {"method": "oauth_token", "account": None, "org": None},
                "judge_account_declared": (
                    "claude setup-token login (token sha256 6a6daf56361b), "
                    "Max 2026-09-30"
                ),
                "judge_effort": "xhigh",
                **meta,
            }.items()
            if v is not None
        },
    )
    models = [m["model"] for m in verdict["models"]]
    effort = meta.get("judge_effort", "xhigh")
    events = _clean_transcript((case / "prompt.md").read_text(), models, effort, form)
    events[7]["message"]["content"][0]["input"] = verdict
    events[8]["attachment"]["data"] = verdict
    (case / "claude.transcript.jsonl").write_text(
        "".join(json.dumps(event) + "\n" for event in events)
    )


def _audit(root: Path, wrong_models, version=2) -> Path:
    from policybench.audit import AUDIT_OUTPUT_SCHEMA
    from policybench.judge_template import template_header

    case = root / "cases/us__s1__snap"
    case.mkdir(parents=True)
    (case / "prompt.md").write_text(template_header(version) + "\nMOCK question.\n")
    driver.write_json(root / "schema.json", AUDIT_OUTPUT_SCHEMA)
    (root / "cases.jsonl").write_text(
        json.dumps(
            {
                "case_id": case.name,
                "wrong_models": wrong_models,
                "parse_failure_only": False,
            }
        )
        + "\n"
    )
    return case


@pytest.fixture(params=[[NEW], sorted(NEW_MODELS.values())], ids=["one", "both"])
def audit(tmp_path, request):
    root = tmp_path / "audit"
    case = _audit(root, request.param)
    verdict = _verdict(request.param)
    write_verdict(case, verdict)
    return root, case, verdict


def test_the_judges_answer_form_is_the_one_the_runner_builds(audit):
    """judge_forms gives the sha256 of the bytes run_audit_claude.sh passes as
    --json-schema: its own Python, run on this audit."""
    root, case, _ = audit
    runner = (REPO / "scripts/run_audit_claude.sh").read_text()
    start = runner.index("import json", runner.index("case_schema_json=$("))
    code = runner[start : runner.index("\nPY\n", start)]
    args = [REPO / "scripts", root / "schema.json", root / "cases.jsonl", case.name]
    made = subprocess.run(
        [sys.executable, "-", *map(str, args)],
        input=code.encode(),
        capture_output=True,
        check=True,
    ).stdout
    form = hashlib.sha256(made.rstrip(b"\n")).hexdigest()
    assert driver.judge_forms(root) == {case.name: form}


@pytest.mark.parametrize("form", [None, "0" * 64, "the base form"])
def test_a_verdict_given_on_another_answer_form_is_judged_again(audit, form):
    root, case, verdict = audit
    if form == "the base form":
        form = hashlib.sha256(
            json.dumps(json.loads((root / "schema.json").read_text())).encode()
        ).hexdigest()
    write_verdict(case, verdict, judge_schema_sha256=form)
    reasons = {}
    assert driver.validate_verdicts(root, reasons=reasons) == [case.name]
    assert "the judge read another answer form" in reasons[case.name]


def _seed(case: Path) -> dict:
    return {
        case.name: {
            "prompt_sha256": _sha(case / "prompt.md"),
            "verdict_sha256": _sha(case / "verdict.json"),
        }
    }


def test_a_bound_v2_verdict_on_the_new_models_passes(audit):
    assert driver.JUDGE_TEMPLATE_VERSION == 2
    assert driver.validate_verdicts(audit[0]) == []


def test_a_new_verdict_without_its_sidecar_is_pending_and_set_aside(audit):
    root, case, _ = audit
    (case / "verdict.meta.json").unlink()
    assert driver.validate_verdicts(root) == [case.name]
    assert driver.validate_verdicts(root, remove_invalid=True) == [case.name]
    assert not (case / "verdict.json").exists()


def test_a_carried_verdict_without_its_sidecar_is_refused(audit):
    root, case, _ = audit
    seed = _seed(case)
    (case / "verdict.meta.json").unlink()
    with pytest.raises(SystemExit, match="carried-over verdicts differ"):
        driver.validate_verdicts(root, seed=seed)


@pytest.mark.parametrize("effort", ["high", "max", None])
def test_a_new_verdict_at_another_effort_is_pending(audit, effort):
    """Or at none its sidecar names. A verdict carried over stays as it was."""
    root, case, verdict = audit
    write_verdict(case, verdict, judge_effort=effort)
    assert driver.validate_verdicts(root) == [case.name]
    assert driver.validate_verdicts(root, seed=_seed(case)) == []


@pytest.mark.parametrize("version", [1, 3, None])
def test_a_new_verdict_on_another_template_version_is_pending(audit, version):
    root, case, verdict = audit
    write_verdict(case, verdict, judge_template_version=version)
    assert driver.validate_verdicts(root) == [case.name]


def test_a_reopened_case_cannot_pass_on_a_v1_prompt(audit):
    from policybench.judge_template import template_header

    root, case, verdict = audit
    (case / "prompt.md").write_text(template_header(1) + "\nMOCK question.\n")
    write_verdict(case, verdict)
    assert driver.validate_verdicts(root) == [case.name]


def test_a_verdict_sidecar_that_does_not_bind_its_verdict_is_pending(audit):
    root, case, verdict = audit
    write_verdict(case, verdict)
    verdict["rationale"] += " Changed."
    driver.write_json(case / "verdict.json", verdict)
    assert driver.validate_verdicts(root) == [case.name]


def test_carried_verdicts_keep_the_seeds_bytes(audit):
    root, case, verdict = audit
    seed = _seed(case)
    assert driver.validate_verdicts(root, seed=seed) == []
    verdict["rationale"] += " Changed."
    write_verdict(case, verdict)
    with pytest.raises(SystemExit, match="carried-over verdicts differ"):
        driver.validate_verdicts(root, seed=seed)


def test_the_seeds_verdict_never_stands_on_a_case_judged_again(audit):
    """Even where the prompt is the seed's: the verdict there answered on another
    reference, or on one answer where several now count."""
    root, case, verdict = audit
    seed, again = _seed(case), frozenset({case.name})
    reasons = {}
    assert driver.validate_verdicts(root, seed=seed, reasons=reasons, again=again) == [
        case.name
    ]
    assert f"the verdict is still {driver.BASE_RELEASE}'s" in reasons[case.name]
    verdict["rationale"] += " Changed."
    write_verdict(case, verdict)
    assert driver.validate_verdicts(root, seed=seed, again=again) == []
    with pytest.raises(SystemExit, match="carried-over verdicts differ"):
        driver.validate_verdicts(root, seed=seed)


@pytest.mark.parametrize("installed", [False, True])
def test_a_stage_on_this_releases_references_says_what_is_judged_again(
    audit, monkeypatch, installed
):
    root, case, _ = audit
    driver.write_json(root.parent / "stage.json", {})
    monkeypatch.setattr(driver, "references_installed", lambda stage: installed)
    monkeypatch.setattr(driver, "rejudged_always", lambda: frozenset({case.name}))
    pending = driver.validate_verdicts(root, seed=_seed(case))
    assert pending == ([case.name] if installed else [])


def test_triage_refuses_a_stage_with_a_pending_verdict(audit, tmp_path, monkeypatch):
    """A new verdict without its bound sidecar is pending, and triage refuses the
    stage before it reads the bundle."""
    root, case, _ = audit
    assert root == tmp_path / "audit"
    (case / "verdict.meta.json").unlink()
    monkeypatch.setattr(driver, "load_seed", lambda stage: {})
    args = SimpleNamespace(stage_dir=tmp_path)
    with stops(f"run judge. 1 cases: {case.name} (the sidecar is not bound"):
        driver.triage(args, tmp_path / "no-bundle")
    write_verdict(case, json.loads((case / "verdict.json").read_text()))
    with (case / "prompt.md").open("a") as prompt:
        prompt.write("MOCK: one more line.\n")
    with stops(f"{case.name} (a new verdict is not bound to this prompt)"):
        driver.triage(args, tmp_path / "no-bundle")
    (case / "verdict.json").unlink()
    with stops(f"{case.name} (no verdict)"):
        driver.triage(args, tmp_path / "no-bundle")


TRIAGE_DAY = "2027-03-02"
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
TRIAGE_KEY = (TRIAGE_ITEM["scenario_id"], TRIAGE_ITEM["variable"])
TRIAGE_CASE = "us__scenario_950__mock_output"
# Identity fields: editing one moves the entry to another case.
IDENTITY = ("country", "scenario_id", "variable")
JSON_VALUES = st.recursive(
    st.none() | st.booleans() | st.integers() | st.text(max_size=8),
    lambda children: (
        st.lists(children, max_size=3)
        | st.dictionaries(st.text(max_size=5), children, max_size=3)
    ),
    max_leaves=6,
)


@functools.cache
def _base_record_text() -> str:
    return json.dumps(driver.base_adjudication_record())


def base_entries() -> list[dict]:
    """The base release's decisions, parsed, a fresh copy each call."""
    from policybench.adjudications import parse_adjudications

    return parse_adjudications(json.loads(_base_record_text()), "MOCK base")


def triage_spec(written=TRIAGE_DAY, item=TRIAGE_ITEM) -> dict:
    """A MOCK spec with one triage decision and its two days."""
    return driver.with_spec_defaults(
        {
            "triage_adjudications": [dict(item)],
            "triage_decided_on": item["adjudicated_on"],
            "triage_adjudications_written_on": written,
        }
    )


def mock_case(cases: Path, name=TRIAGE_CASE, judged_at="2027-03-02T09:00:00+00:00"):
    """A MOCK case with a bound verdict that flags its reference."""
    case = cases / name
    case.mkdir(parents=True)
    verdict = _verdict([NEW])
    verdict["reference_suspect"] = True
    path = case / "verdict.json"
    driver.write_json(path, verdict)
    driver.write_json(
        case / "verdict.meta.json",
        {
            "verdict_sha256": _sha(path),
            "judge_model_requested": driver.JUDGE_MODEL,
            "judge_model_reported": [driver.JUDGE_MODEL],
            "judged_at_utc": judged_at,
        },
    )
    return case


@pytest.fixture
def decided(tmp_path, no_drops):
    """The base's decisions, a MOCK case for the triage decision and the
    entry triage_entry builds for it."""
    cases = tmp_path / "cases"
    mock_case(cases)
    triage = driver.triage_items(triage_spec())
    return SimpleNamespace(
        base=base_entries(),
        cases=cases,
        triage=triage,
        entry=driver.triage_entry(triage[0], cases / TRIAGE_CASE),
    )


def changes(decided, staged, rejudged=(), amendments=(), triage=()):
    return driver.verify_adjudication_changes(
        decided.base,
        staged,
        frozenset(rejudged),
        list(amendments),
        decided.cases,
        triage=triage,
    )


def test_the_base_record_passes_as_it_stands(decided):
    assert decided.base
    every = {driver.case_id(entry) for entry in decided.base}
    assert changes(decided, base_entries()) == 0
    assert changes(decided, base_entries(), rejudged=every) == 0


def test_the_triage_decision_passes_as_triage_entry_builds_it(decided):
    staged = base_entries() + [decided.entry]
    assert changes(decided, staged, {TRIAGE_CASE}, triage=decided.triage) == 0
    after = {driver.case_id(e): e for e in staged}
    assert driver.ruled_adjudication_problems({}, after, decided.cases, ()) == []
    assert (
        driver.ruled_adjudication_problems({}, after, decided.cases, decided.triage)
        == []
    )


@pytest.mark.parametrize("reopened", [False, True])
def test_a_dropped_decision_is_refused(decided, reopened):
    staged = base_entries()
    dropped = driver.case_id(staged.pop(10))
    rejudged = {dropped} if reopened else ()
    with pytest.raises(
        SystemExit, match=re.escape(f"drop recorded decisions: ['{dropped}']")
    ):
        changes(decided, staged, rejudged)


def test_a_decision_on_a_rescored_output_leaves_the_record_for_good(
    decided, monkeypatch
):
    """It was made on another reference, or on one answer where several now count."""
    every = base_entries()
    keys = [driver.spec_key(every[place]) for place in (3, 10, 20)]
    kinds = zip(("returned", "listed", "corrected"), keys, strict=True)
    rescore(monkeypatch, **{kind: [key] for kind, key in kinds})
    decided.base = driver.carried_adjudications()
    assert decided.base == [e for e in every if driver.spec_key(e) not in keys]
    assert changes(decided, driver.carried_adjudications()) == 0
    case = driver.output_case(keys[1])
    staged = [
        entry for entry in every if driver.spec_key(entry) not in {keys[0], keys[2]}
    ]
    for rejudged in ((), {case}):
        with stops(
            f"Staged adjudications add decisions the spec does not list: ['{case}']"
        ):
            changes(decided, staged, rejudged)


@pytest.mark.parametrize("move", [(3, 4), (0, 9), (9, 0)])
def test_a_reordered_record_is_refused(decided, move):
    staged = base_entries()
    staged.insert(move[1], staged.pop(move[0]))
    every = {driver.case_id(entry) for entry in staged}
    for rejudged in ((), every):
        with pytest.raises(SystemExit, match="change the committed entry order"):
            changes(decided, staged, rejudged)


def _swap_adjacent(entry: dict, names: list[str]) -> dict:
    """``entry`` with the first two adjacent ``names`` swapped in key order."""
    keys = list(entry)
    for a, b in zip(keys, keys[1:], strict=False):
        if a in names and b in names:
            i = keys.index(a)
            keys[i], keys[i + 1] = keys[i + 1], keys[i]
            return {key: entry[key] for key in keys}
    raise AssertionError("no two adjacent fields to swap")


NON_JUDGE_EDITS = {
    "the reasoning": lambda e: e.update(reasoning=e["reasoning"] + " MOCK edit."),
    "the decided subtype": lambda e: e.update(adjudicated_failure_subtype="MOCK"),
    "the decision day": lambda e: e.update(adjudicated_on="2027-03-02"),
    "the reference basis": lambda e: e.update(reference_basis="MOCK basis"),
    "an added field": lambda e: e.update(x_mock="MOCK"),
    "a dropped field": lambda e: e.pop("reference_basis"),
}


@pytest.mark.parametrize("edit", sorted(NON_JUDGE_EDITS))
@pytest.mark.parametrize("reopened", [False, True])
def test_a_moved_decision_field_is_refused_on_any_case(decided, edit, reopened):
    """Only a re-opened case's judge fields may change: a decision field
    edited, added or dropped stops the record, re-opened or not."""
    staged = base_entries()
    NON_JUDGE_EDITS[edit](staged[10])
    rejudged = {driver.case_id(staged[10])} if reopened else ()
    with pytest.raises(SystemExit, match="beyond the re-judged cases' judge fields"):
        changes(decided, staged, rejudged)


@pytest.mark.parametrize("reopened", [False, True])
def test_a_decision_fields_key_order_is_held(decided, reopened):
    staged = base_entries()
    names = [k for k in staged[10] if k not in JUDGE_FIELDS]
    staged[10] = _swap_adjacent(staged[10], names)
    rejudged = {driver.case_id(staged[10])} if reopened else ()
    with pytest.raises(SystemExit, match="beyond the re-judged cases' judge fields"):
        changes(decided, staged, rejudged)


def test_a_reopened_cases_judge_fields_may_be_restated(decided):
    staged = base_entries()
    entry = staged[10]
    present = sorted(JUDGE_FIELDS & set(entry))
    assert present
    for name in present:
        entry[name] = f"MOCK restated {name}"
    entry["judge_reference_suspect_source"] = "MOCK added judge field"
    case = driver.case_id(entry)
    assert changes(decided, staged, {case}) == 0
    with pytest.raises(SystemExit, match="beyond the re-judged cases' judge fields"):
        changes(decided, staged)


@settings(max_examples=150, deadline=None)
@given(data=st.data(), reopened=st.booleans())
def test_any_edit_of_a_recorded_decision_stands_exactly_on_a_reopened_judge_field(
    data, reopened
):
    """For every entry, field and new value: the edit passes when the case is
    re-opened and the field is a judge field, and stops the record otherwise."""
    base = base_entries()
    staged = base_entries()
    index = data.draw(st.integers(0, len(staged) - 1))
    entry = staged[index]
    name = data.draw(st.sampled_from([k for k in entry if k not in IDENTITY]))
    value = data.draw(JSON_VALUES)
    assume(json.dumps(value) != json.dumps(entry[name]))
    entry[name] = value
    rejudged = frozenset({driver.case_id(entry)} if reopened else ())
    check = driver.verify_adjudication_changes
    with pytest.MonkeyPatch.context() as patch:
        drop_nothing(patch)
        if reopened and name in JUDGE_FIELDS:
            assert check(base, staged, rejudged, [], Path("no-cases")) == 0
        else:
            with pytest.raises(SystemExit, match="beyond the re-judged"):
                check(base, staged, rejudged, [], Path("no-cases"))


@pytest.mark.parametrize("reopened", [False, True])
def test_a_new_decision_the_spec_does_not_list_is_refused(decided, reopened):
    """A decision no triage item lists would bypass triage's own limits."""
    staged = base_entries() + [decided.entry]
    with stops("add decisions the spec does not list"):
        changes(decided, staged, {TRIAGE_CASE} if reopened else ())


def test_a_triage_decision_on_a_case_no_new_model_reopened_is_refused(decided):
    staged = base_entries() + [decided.entry]
    with pytest.raises(
        SystemExit, match="triage decisions name cases this stage did not re-open"
    ):
        changes(decided, staged, triage=decided.triage)


def test_a_triage_decision_that_replaces_a_recorded_one_is_refused(decided):
    staged = base_entries()
    entry = staged[10]
    case = driver.case_id(entry)
    mock_case(decided.cases, case)
    item = {**TRIAGE_ITEM, "scenario_id": entry["scenario_id"]}
    item["variable"] = entry["variable"]
    triage = driver.triage_items(triage_spec(item=item))
    with pytest.raises(SystemExit, match="a triage decision replaces a recorded"):
        changes(decided, staged, {case}, triage=triage)


def test_a_listed_triage_decision_missing_from_the_record_is_refused(decided):
    with pytest.raises(
        SystemExit,
        match=re.escape(f"['{TRIAGE_CASE}: its decision is not staged']"),
    ):
        changes(decided, base_entries(), {TRIAGE_CASE}, triage=decided.triage)


TRIAGE_EDITS = {
    "the reasoning": lambda e: e.update(reasoning=e["reasoning"] + " MOCK edit."),
    "the decided source": lambda e: e.update(
        adjudicated_failure_source="parse_contract_failure"
    ),
    "the basis": lambda e: e.update(reference_basis="MOCK other basis"),
    "the decision day": lambda e: e.update(adjudicated_on="2027-03-03"),
    "the adjudicator": lambda e: e.update(adjudicator="MOCK adjudicator"),
    "the judge": lambda e: e.update(judge_model="claude-opus-5"),
    "the judge's subtype": lambda e: e.update(judge_failure_subtype="MOCK"),
    "the judged day": lambda e: e.update(judged_on_utc="2027-03-01"),
    "an added field": lambda e: e.update(x_mock="MOCK"),
    "a dropped field": lambda e: e.pop("reference_basis"),
}


@pytest.mark.parametrize("edit", [*sorted(TRIAGE_EDITS), "the key order"])
def test_a_triage_decision_off_its_built_entry_is_refused(decided, edit):
    """Each field of the triage entry, its key order included, is what
    triage_entry builds from the spec's item and the case's bound verdict."""
    entry = copy.deepcopy(decided.entry)
    if edit == "the key order":
        entry = _swap_adjacent(entry, list(entry))
    else:
        TRIAGE_EDITS[edit](entry)
    assert json.dumps(entry) != json.dumps(decided.entry)
    staged = base_entries() + [entry]
    after = {driver.case_id(e): e for e in staged}
    assert driver.ruled_adjudication_problems(
        {}, after, decided.cases, decided.triage
    ) == [f"{TRIAGE_CASE}: differs from its ruling or triage decision"]
    with pytest.raises(SystemExit, match="differs from its ruling or triage decision"):
        changes(decided, staged, {TRIAGE_CASE}, triage=decided.triage)


def _amendment(entry: dict, **changes) -> dict:
    old = entry["reasoning"][:48]
    assert entry["reasoning"].count(old) == 1
    return {
        "case_id": driver.case_id(entry),
        "field": "reasoning",
        "old": old,
        "new": "MOCK amended wording",
        "reason": "MOCK reason",
        **changes,
    }


def test_a_listed_reasoning_amendment_is_the_only_wording_change(decided):
    staged = base_entries()
    entry = staged[10]
    case = driver.case_id(entry)
    amendment = _amendment(entry)
    # Not applied: the record keeps the old wording the amendment changes.
    with pytest.raises(SystemExit, match="beyond the re-judged"):
        changes(decided, staged, {case}, [amendment])
    entry["reasoning"] = entry["reasoning"].replace(amendment["old"], amendment["new"])
    assert changes(decided, staged, {case}, [amendment]) == 0
    # Applied, but not listed.
    with pytest.raises(SystemExit, match="beyond the re-judged"):
        changes(decided, staged, {case})
    # Applied otherwise than it says.
    entry["reasoning"] += " MOCK"
    with pytest.raises(SystemExit, match="beyond the re-judged"):
        changes(decided, staged, {case}, [amendment])


def test_an_amendment_of_a_case_without_a_recorded_decision_is_refused(decided):
    staged = base_entries() + [decided.entry]
    amendment = _amendment(decided.entry)
    with pytest.raises(
        SystemExit, match="Wording amendments name cases with no recorded decision"
    ):
        changes(decided, staged, {TRIAGE_CASE}, [amendment], triage=decided.triage)


def _dated(key, judged, rejudged=None) -> dict:
    """A MOCK entry for ``key`` whose recorded verdict is dated ``judged``
    (judged_on_utc), or ``rejudged`` (judge_rejudged_on) when given."""
    entry = {"country": "us", "scenario_id": key[0], "variable": key[1]}
    if judged is not None:
        entry["judged_on_utc"] = judged
    if rejudged is not None:
        entry["judge_rejudged_on"] = rejudged
    return entry


OTHER_KEY = ("scenario_067", "ssi")


@pytest.mark.parametrize(
    "judged, rejudged, written, today, message",
    [
        ("2027-03-02", None, "2027-03-02", "2027-03-02", None),
        ("2027-03-01", None, "2027-03-03", None, None),
        ("2027-03-03", "2027-03-01", "2027-03-02", None, None),
        ("2027-03-03", None, "2027-03-02", None, "precedes the day of a verdict"),
        ("2027-02-20", "2027-03-03", "2027-03-02", None, "precedes the day"),
        ("2027-03-02", None, "2027-03-04", "2027-03-03", "falls after today's UTC"),
        (None, None, "2027-03-02", None, "names no day"),
        ("[LEAD: day]", None, "2027-03-02", None, "names no day"),
    ],
)
def test_the_triage_wave_is_written_after_its_verdicts_and_by_today(
    no_drops, judged, rejudged, written, today, message
):
    """A decision outside the wave (an earlier release's, judged later than
    the written day here) never counts."""
    spec = triage_spec(written=written)
    entries = [
        _dated(OTHER_KEY, "2027-04-30"),
        _dated(TRIAGE_KEY, judged, rejudged),
    ]
    if message is None:
        driver.verify_written_days(entries, spec, today=today)
    else:
        with pytest.raises(SystemExit, match=message):
            driver.verify_written_days(entries, spec, today=today)


@pytest.mark.parametrize(
    "written", ["[LEAD: the UTC day the triage decisions were written]", "", None]
)
def test_a_triage_wave_without_a_written_day_is_refused(no_drops, written):
    spec = triage_spec(written=written)
    with pytest.raises(SystemExit, match="names no triage_adjudications_written_on"):
        driver.verify_written_days([_dated(TRIAGE_KEY, TRIAGE_DAY)], spec)


def test_with_no_decision_of_its_own_no_written_day_is_needed(no_drops):
    """With nothing dropped and nothing triaged, no written day is read."""
    late = [_dated(OTHER_KEY, "2027-04-30"), _dated(TRIAGE_KEY, None)]
    driver.verify_written_days(late, driver.with_spec_defaults({}), today="2027-03-02")


DAYS = st.dates(min_value=dt.date(2027, 2, 1), max_value=dt.date(2027, 3, 31))


@settings(max_examples=150, deadline=None)
@given(
    judged=DAYS,
    rejudged=st.none() | DAYS,
    written=DAYS,
    today=st.none() | DAYS,
    other=DAYS,
)
@example(
    judged=dt.date(2027, 3, 3),
    rejudged=None,
    written=dt.date(2027, 3, 2),
    today=None,
    other=dt.date(2027, 2, 1),
)
def test_the_triage_wave_is_accepted_exactly_when_its_days_order(
    judged, rejudged, written, today, other
):
    """Accepted exactly when the triage entry's recorded verdict (its
    judge_rejudged_on when present, else judged_on_utc) falls on or before
    the written day and, with ``today``, the written day on or before
    today."""
    spec = triage_spec(written=written.isoformat())
    entries = [
        _dated(OTHER_KEY, other.isoformat()),
        _dated(
            TRIAGE_KEY,
            judged.isoformat(),
            None if rejudged is None else rejudged.isoformat(),
        ),
    ]
    day = judged if rejudged is None else rejudged
    on = None if today is None else today.isoformat()
    with pytest.MonkeyPatch.context() as patch:
        drop_nothing(patch)
        if today is not None and written > today:
            with pytest.raises(SystemExit, match="falls after today's UTC date"):
                driver.verify_written_days(entries, spec, today=on)
        elif day > written:
            with pytest.raises(SystemExit, match="precedes the day of a verdict"):
                driver.verify_written_days(entries, spec, today=on)
        else:
            driver.verify_written_days(entries, spec, today=on)


@pytest.fixture
def triage_stage(tmp_path, monkeypatch, no_drops):
    """A MOCK stage holding the base release's record and the MOCK triage case,
    its verdict judged 2027-03-02. The steps before adjudicate are stubbed: their
    own tests run them."""
    import policybench.adjudications as adjudications

    kept = driver.base_adjudication_record()["exclusion_decisions"]
    monkeypatch.setattr(
        adjudications, "no_verdict_decisions", lambda *a, **k: copy.deepcopy(kept)
    )
    monkeypatch.setattr(driver, "restated_entries", lambda stage, seed, base: base)
    stage = tmp_path / "stage"
    path = stage / "publish" / driver.RUN_NAME / "annotations" / driver.ADJUDICATIONS
    path.parent.mkdir(parents=True)
    path.write_bytes(
        base_blob(Path("annotations") / driver.RUN_NAME / driver.ADJUDICATIONS)
    )
    mock_case(stage / "audit" / "cases")
    monkeypatch.setattr(driver, "stage_upgrade", lambda stage: None)
    return stage, path


@pytest.mark.parametrize(
    "written, today, message",
    [
        ("2027-03-03", "2027-03-02", "falls after today's UTC date"),
        ("2027-03-03", "2027-03-03", None),
        ("2027-03-02", "2027-03-02", None),
    ],
)
def test_adjudicate_holds_the_written_day_and_writes_nothing_on_a_stop(
    triage_stage, monkeypatch, written, today, message
):
    """The adjudicate step runs verify_written_days with today's UTC date
    (MOCK) before it writes; on a stop the staged record keeps its bytes."""
    stage, path = triage_stage
    monkeypatch.setattr(driver, "load_spec", lambda: triage_spec(written=written))
    monkeypatch.setattr(driver, "utc_today", lambda: today)
    before = path.read_bytes()
    if message is not None:
        with pytest.raises(SystemExit, match=message):
            driver.adjudicate(SimpleNamespace(stage_dir=stage, audit_seed=stage))
        assert path.read_bytes() == before
        return
    driver.adjudicate(SimpleNamespace(stage_dir=stage, audit_seed=stage))
    record = json.loads(path.read_text())
    assert record["adjudications"][:-1] == json.loads(before)["adjudications"]
    entry = record["adjudications"][-1]
    assert driver.spec_key(entry) == TRIAGE_KEY
    assert entry["judged_on_utc"] == "2027-03-02"
    assert f"written on {written} UTC" in record["date_conventions"]


def test_adjudicate_stops_on_a_verdict_judged_after_the_written_day(
    triage_stage, monkeypatch
):
    """The MOCK verdict is re-judged 2027-03-03, after the written day."""
    stage, path = triage_stage
    case = stage / "audit" / "cases" / TRIAGE_CASE
    shutil.rmtree(case)
    mock_case(stage / "audit" / "cases", judged_at="2027-03-03T01:00:00+00:00")
    monkeypatch.setattr(driver, "load_spec", lambda: triage_spec(written=TRIAGE_DAY))
    monkeypatch.setattr(driver, "utc_today", lambda: "2027-03-03")
    before = path.read_bytes()
    with pytest.raises(SystemExit, match="precedes the day of a verdict"):
        driver.adjudicate(SimpleNamespace(stage_dir=stage, audit_seed=stage))
    assert path.read_bytes() == before


def test_judge_isolation_accepts_first_party_api_key_and_rejects_unlisted_methods(
    tmp_path,
):
    """First-party api_key verdicts pass judge_isolation_problems
    and PROVENANCE_GROUPS while claude.ai and api_key_helper stay refused."""
    declared = "claude api_key login (first-party ANTHROPIC_API_KEY), Max 2026-12-03"
    assert driver.PROVENANCE_GROUPS[declared] == "isolated: first-party api_key"

    case = _audit(tmp_path, [NEW])
    verdict = _verdict([NEW])
    write_verdict(
        case,
        verdict,
        judge_auth={"method": "api_key", "account": None, "org": None},
        judge_account_declared=declared,
    )
    meta = json.loads((case / "verdict.meta.json").read_text())
    prompt = (case / "prompt.md").read_bytes()

    form = driver.judge_forms(tmp_path)[case.name]
    assert driver.judge_isolation_problems(case, meta, prompt, verdict, form) == []

    for bad_method in ("claude.ai", "api_key_helper", None):
        bad_meta = {
            **meta,
            "judge_auth": {"method": bad_method, "account": None, "org": None},
        }
        problems = driver.judge_isolation_problems(
            case, bad_meta, prompt, verdict, form
        )
        assert any("oauth_token/api_key" in p for p in problems), (bad_method, problems)


# --- The release's facts and the base release ----------------------------------


def test_every_fact_is_read_and_none_is_typed():
    facts = json.loads((REPO / "docs/claude56/release.json").read_text())
    assert driver.RELEASE_TAG == facts["release_tag"]
    assert driver.BASE_TAG == facts["base_tag"]
    assert driver.BASE_SHA256 == facts["base_sha256"]
    assert driver.BASE_COMMIT == facts["base_commit"]
    assert driver.RELEASE_ENGINE == f"policyengine-us {facts['engine_version']}"
    assert driver.REFERENCE_AUDIT == Path("reference_audit") / facts["audit_dir"]
    for name in ("finish_claude56.py", "restate_claude56_adjudications.py"):
        source = (REPO / "scripts" / name).read_text()
        assert not re.search(r"dashboard-data-\d", source), name
        assert not re.search(r"\b\d+\.\d{2,}\.\d+\b", source), name
        assert facts["base_sha256"] not in source and facts["base_commit"] not in source


def test_the_base_releases_counts_are_its_own_files():
    record = json.loads(base_blob(SNAPSHOT_PATH / "reference_exclusions.json"))
    rows = list(
        csv.DictReader(
            base_blob(SNAPSHOT_PATH / "reference_outputs.csv").decode().splitlines()
        )
    )
    assert driver.BASE_OUTPUTS == len(rows)
    assert driver.BASE_EXCLUSIONS == len(record["exclusions"])
    assert driver.BASE_SCORED == len(rows) - len(record["exclusions"])
    assert driver.BOARD_MODELS == driver.BASE_MODELS + 2
    assert driver.MODELS == NEW_MODELS
    assert (
        driver.RELEASE_SCORED
        == driver.BASE_SCORED - driver.NEW_EXCLUSIONS + driver.RETURNED_EXCLUSIONS
        == driver.BASE_OUTPUTS - driver.RELEASE_EXCLUSIONS
    )


@pytest.mark.parametrize(
    "path, edit, message",
    [
        (
            "app/src/data.artifact.json",
            lambda d: d.update(sha256="0" * 64),
            "doesn't hold the base release",
        ),
        (
            str(driver.SNAPSHOT_MANIFEST),
            lambda d: d["published_dashboard_artifact"].update(tag="MOCK"),
            "doesn't hold the base release",
        ),
        (
            str(SNAPSHOT_PATH / "reference_outputs.csv.meta.json"),
            lambda d: d.update(mock=True),
            "reference sidecar does not match its manifest",
        ),
    ],
)
def test_a_commit_that_is_not_the_base_release_is_refused(
    monkeypatch, path, edit, message
):
    real = driver.base_commit_blob

    def blob(name):
        raw = real(name)
        if str(name) != path:
            return raw
        value = json.loads(raw)
        edit(value)
        return json.dumps(value).encode()

    monkeypatch.setattr(driver, "base_commit_blob", blob)
    with stops(message):
        driver.read_base()


def test_a_base_with_a_correction_that_still_stands_is_refused(monkeypatch):
    """``published_corrections`` lists this release's own, so an earlier one's would
    stop the export after the paid judging. The base says so at import."""
    real = driver.base_commit_blob
    name = str(SNAPSHOT_PATH / "reference_outputs.csv.meta.json")
    sidecar = json.loads(real(name))
    sidecar["revisions"][-1]["changed"].append(
        {"scenario_id": "s001", "variable": "snap", "authorities": ["MOCK law"]}
    )
    raw = json.dumps(sidecar).encode()
    manifest = json.loads(real(driver.SNAPSHOT_MANIFEST))
    files = manifest["source_run_artifacts"][driver.RUN_NAME]["files"]
    files["reference_outputs.csv.meta.json"] = hashlib.sha256(raw).hexdigest()
    edited = {name: raw, str(driver.SNAPSHOT_MANIFEST): json.dumps(manifest).encode()}
    monkeypatch.setattr(
        driver, "base_commit_blob", lambda path: edited.get(str(path)) or real(path)
    )
    with stops("has corrected references that still stand"):
        driver.read_base()


def test_a_base_file_git_does_not_hold_is_named():
    with stops("cannot read no/such/file at base commit"):
        driver.base_commit_blob("no/such/file")


def test_an_exclusion_record_off_its_pin_is_refused(monkeypatch):
    monkeypatch.setitem(
        driver.BASE_REFERENCE_SHA256, "reference_exclusions.json", "0" * 64
    )
    with stops("exclusion record does not match its pin"):
        driver.base_exclusion_record()


def test_the_base_payload_must_be_the_published_bytes(monkeypatch):
    live = {"countries": {"us": {"modelStats": [{"model": "mock"}]}}}
    with stops("base payload SHA256 mismatch"):
        driver.checked_base_payload(live)
    raw = json.dumps(live).encode()
    monkeypatch.setattr(driver, "BASE_BYTES", len(raw))
    monkeypatch.setattr(driver, "BASE_SHA256", hashlib.sha256(raw).hexdigest())
    with stops(f"base must have {driver.BASE_MODELS} models"):
        driver.checked_base_payload(live)
    monkeypatch.setattr(driver, "BASE_MODELS", 1)
    assert driver.checked_base_payload(live) is live


@pytest.fixture
def small_base(tmp_path, monkeypatch):
    """resolve_base's inputs with one MOCK incumbent in place of the board's."""
    import gzip

    snapshot = base_references(tmp_path / "snapshot")
    reference = pd.read_csv(snapshot / "reference_outputs.csv")
    answers = reference[driver.KEY].assign(model="mock", prediction=0.0)
    path = snapshot / "predictions.csv.gz"

    def pin():
        base = dataclasses.replace(driver.BASE, predictions_sha256=driver.digest(path))
        monkeypatch.setattr(driver, "BASE", base)

    def write(frame):
        frame.to_csv(path, index=False)
        pin()

    write(answers)
    payload = tmp_path / "payload.json.gz"
    payload.write_bytes(gzip.compress(b'{"modelStats": []}'))
    monkeypatch.setattr(driver, "SNAPSHOT", snapshot)
    monkeypatch.setattr(driver, "BASE_MODELS", 1)
    monkeypatch.setattr(driver, "checked_base_payload", lambda live: live)
    monkeypatch.setattr(
        driver,
        "live_pointer",
        lambda: {"tag": driver.BASE_TAG, "sha256": driver.BASE_SHA256},
    )
    args = SimpleNamespace(base_payload=payload, base_predictions=path, partial=False)
    return SimpleNamespace(args=args, answers=answers, write=write, snapshot=snapshot)


def test_the_base_is_read_from_the_committed_snapshot(small_base, monkeypatch):
    base, reference, live = driver.resolve_base(small_base.args)
    assert len(base) == len(reference) == driver.BASE_OUTPUTS
    assert live == {"countries": {"us": {"modelStats": []}}}


@pytest.mark.parametrize(
    "fault, message",
    [
        ("pointer", "base pointer changed; review the base"),
        ("reference", "committed reference reference_outputs.csv is not"),
        ("manifest", "committed base predictions fail"),
        ("alternative", "base predictions differ from"),
        ("model count", "base predictions must have 1 models"),
        ("missing key", "prediction keys differ from reference: mock"),
        ("repeated key", "duplicate prediction keys: mock"),
        ("outputs", "unexpected reference universe"),
        ("exclusions", "exclusions"),
        ("scored", "scored outputs"),
    ],
)
def test_a_base_that_is_not_the_release_is_refused(
    small_base, monkeypatch, tmp_path, fault, message
):
    answers = small_base.answers
    if fault == "pointer":
        monkeypatch.setattr(driver, "live_pointer", lambda: {"tag": "x", "sha256": "y"})
    elif fault == "reference":
        with (small_base.snapshot / "reference_outputs.csv").open("a") as stream:
            stream.write("\n")
    elif fault == "manifest":
        answers.head(5).to_csv(small_base.args.base_predictions, index=False)
    elif fault == "alternative":
        other = tmp_path / "other.csv"
        answers.head(5).to_csv(other, index=False)
        small_base.args.base_predictions = other
    elif fault == "model count":
        small_base.write(pd.concat([answers, answers.assign(model="mock-2")]))
    elif fault == "missing key":
        small_base.write(answers.iloc[1:])
    elif fault == "repeated key":
        small_base.write(pd.concat([answers, answers.head(1)]))
    elif fault == "outputs":
        monkeypatch.setattr(driver, "BASE_OUTPUTS", 1)
    elif fault == "exclusions":
        monkeypatch.setattr(driver, "BASE_EXCLUSIONS", 1)
        message = "expected 1 exclusions"
    else:
        monkeypatch.setattr(driver, "BASE_SCORED", 1)
        message = "expected 1 scored outputs"
    with stops(message):
        driver.resolve_base(small_base.args)


def test_an_export_after_the_freeze_reads_the_base_from_git(monkeypatch):
    """The pointer is this release's by then."""
    base = {"MOCK": "the base release's payload"}
    monkeypatch.setattr(driver, "base_payload_from_commit", lambda: base)
    monkeypatch.setattr(driver, "live_pointer", lambda: {"tag": driver.RELEASE_TAG})
    assert driver.resolve_live_base(None) is base
    monkeypatch.setattr(driver, "live_pointer", lambda: {"tag": "MOCK"})
    with stops("base pointer changed; review the base"):
        driver.resolve_live_base(None)


# --- The engine upgrade, the ruled drops and the outputs scored in another way ----


# The one earlier defect whose rule a household's own figures show at work.
IRA = "r02_ira_219g"
FIXED_IRA = {
    "traditional_ira_contributions": 5000.0,
    "traditional_ira_deduction": 0.0,
    "traditional_401k_contributions": 0.0,
    "traditional_403b_contributions": 9000.0,
    "adjusted_gross_income": 200000.0,
}
ON_ENGINE = "value_on_" + driver.FACTS.engine_version.replace(".", "_")


def accepted_answers(household: str, *rows: dict) -> dict:
    """A MOCK household whose question leaves one fact open: each of ``rows`` gives
    every output its answer under one reading, the reference's first."""
    outputs = sorted(rows[0])
    readings = [{"text": f"MOCK reading {k}", "source": "MOCK"} for k in range(9)]
    fact = {"fact": "MOCK fact", "outputs": outputs}
    return {
        "scenario_id": household,
        "facts": [{**fact, "readings": readings[: len(rows)]}],
        "outputs": outputs,
        "rows": [
            {"readings": [k], "values": [row[name] for name in outputs]}
            for k, row in enumerate(rows)
        ],
    }


@functools.lru_cache(maxsize=None)
def always_zero(outputs: bytes, dropped: frozenset, accepted: bytes) -> float:
    from policybench.paper_results import always_zero_weighted_rates

    ids = {"scenario_id": str}
    frame = read_csv(io.BytesIO(outputs), dtype=ids)
    keys = zip(frame["scenario_id"], frame["variable"], strict=True)
    scored = frame[[key not in dropped for key in keys]]
    scenarios = read_csv(
        io.BytesIO(base_blob(SNAPSHOT_PATH / "scenarios.csv")), dtype=ids
    )
    households = json.loads(accepted)["households"]
    return always_zero_weighted_rates(scored, scenarios, households)["exact"]


class Build:
    """A MOCK build of the audit folder: the base release's references, three drops,
    one output with two accepted answers (``open``), and records that agree with each
    other. A test edits a part, or has an earlier drop return, a reference corrected
    or an output take several answers, and seals the build again. With ``folder`` the
    rulings and what they rest on are the audit folder's own."""

    WRITTEN = {
        "rulings": "rulings.json",
        "accepted_readings": driver.READINGS_NAME,
        "final_actions": "final_actions.json",
        "reviewed": "REVIEWED.json",
        "review_report": REPORT,
        "review_sent": SENT,
        "lock": "locked_lists.json",
        "guessing": "verification/guessing_controls.json",
        "state_tables": "state_tables.json",
        "timing": "verification/sweep_timing.json",
        "defect_check": "evidence/defect_check.json",
        "computed.csv": "reference-build/computed.csv",
        "reference_traces.json": "reference-build/reference_traces.json",
        **{n: f"reference-build/{n}" for n in driver.RELEASE_REFERENCE_FILES},
    }

    def __init__(self, root: Path, patch, folder: bool = False):
        self.root, self.patch = root, patch
        self.importer = driver.load_audit_script("importer")
        base = driver.base_exclusion_record()
        self.before = {driver.spec_key(item): item for item in base["exclusions"]}
        self.references = driver.base_reference_values()
        self.outputs = base_blob(SNAPSHOT_PATH / driver.CSV_NAME)
        self.engine = dict(self.references)
        # What a test puts in the sidecar in place of the build's own.
        self.sidecar: dict = {}
        self.hand: dict = {}
        self.exclusions = {
            **base,
            "derivation": base["derivation"] + " MOCK: this release's drops.",
        }
        self.revision = {
            "previous_engine_version": driver.BASE_ENGINE,
            "engine_version": driver.RELEASE_ENGINE,
            "changed": [],
            "excluded_outputs_rechecked": [],
        }
        self.actions, self.traces = {}, {}
        if folder:
            inputs = self.importer.read_inputs()
            self.rulings = inputs.rulings
            self.accepted = inputs.accepted
            self.accepted_raw = inputs.accepted_raw
            self.drops = self.importer.approved_records(
                inputs, self.references, set(self.before), driver.FACTS
            )
        else:
            self.drops = self.mock_drops()
            self.accepted = {"engine": driver.RELEASE_ENGINE, "households": []}
            self.rulings = {
                "note": "MOCK",
                "rulings": {"MOCK-1": {"by": "MOCK", "scope": "MOCK"}},
                "approved": [
                    {name: item[name] for name in (*driver.KEY, *WHY)}
                    for item in self.drops
                ],
                "returned": [],
                "corrected": [],
                "rule": "MOCK: an output with a short list of right answers is scored.",
            }
            patch.setattr(driver, "load_spec", self.spec_on_the_first_key())
            # The folder's own tests cover how a record follows from its evidence.
            patch.setattr(self.importer, "read_inputs", self.inputs)
            patch.setattr(
                self.importer, "approved_records", lambda *a: copy.deepcopy(self.drops)
            )
        back = {driver.spec_key(item) for item in self.rulings["returned"]}
        self.exclusions["exclusions"] = [
            item for key, item in self.before.items() if key not in back
        ] + copy.deepcopy(self.drops)
        if not folder:
            # A release always lists a household with several accepted answers. No
            # test's model misses this one's output.
            self.open = scored_amounts(self)[-1]
            self.accept(self.open)
        self.exclusions["rule"] = self.rulings["rule"]
        for item in self.rulings["corrected"]:
            self.put_right(item)
        meta = json.loads(base_blob(SNAPSHOT_PATH / driver.META_NAME))
        self.earlier = meta.pop("revisions")
        engine = driver.RELEASE_ENGINE.removeprefix(driver.ENGINE_PREFIX)
        meta["policyengine_bundles"]["us"]["model_version"] = engine
        self.meta = meta
        self.provenance, self.final_build, self.check, self.pypi = {}, {}, {}, {}
        self.timing = {}
        self.defects = [
            {
                **dict(zip(driver.KEY, driver.spec_key(item), strict=True)),
                "root_cause": item["root_cause"],
                **(
                    {"defect_present": False, "figures": dict(FIXED_IRA)}
                    if item["root_cause"] == IRA
                    else {"defect_present": None, "figures": None}
                ),
            }
            for item in base["exclusions"]
            if item["reason_code"] == "reference_engine_defect"
        ]
        self.defect_record = {}
        # What a test changes in the paper's two records.
        self.guessed: dict = {}
        self.tables: dict = {}
        # What a test changes in the list of what the outside reader was sent, by a
        # file's place in the checkout, and in the reader's report.
        self.reviewed: dict = {}
        self.verdict = APPROVED
        # What a test changes in the file that names the lock.
        self.lock: dict = {}
        self.folder = folder
        # The lock's manifest and the reader's folders are in the home folder.
        patch.setenv("HOME", str(root))
        self.locked = MockLock(
            root, old=self.accepted["engine"], new=driver.RELEASE_ENGINE
        )
        self.seal()

    def spec_on_the_first_key(self):
        """load_spec for a build that keeps the base release's references. Of the
        release's texts it has only those that the driver itself asks for, so that none
        lands on an output that a test picks, and one on an output that the folder's
        rulings correct states the reference from before."""
        load = driver.load_spec
        rulings = json.loads((REPO / driver.RULINGS_PATH).read_text())
        corrected = {driver.spec_key(item) for item in rulings["corrected"]}

        def on_the_first_key() -> dict:
            spec, wording = load(), []
            for item in spec["wording"]:
                if item["old_sha256"] not in driver.KNOWN_CORRECTIONS:
                    continue
                key = driver.spec_key(item)
                if key in corrected and not driver.unwritten(item["new"]):
                    value = self.references[key]
                    flag = key[1].endswith("_eligible")
                    answer = driver.load_audit_script("narratives").answer_sentence
                    new = answer(key[1], value)
                    item = {**item, "new": new, "states": int(value) if flag else new}
                wording.append(item)
            return {**spec, "wording": wording}

        return on_the_first_key

    def mock_drops(self) -> list[dict]:
        """One drop for each reason, on amounts no decision or earlier drop is on,
        ruled the day after the base release's last wave."""
        waves = driver.date_convention_waves(
            driver.base_adjudication_record()["date_conventions"]
        )[0]
        day = dt.date.fromisoformat(waves[-1]) + dt.timedelta(days=1)
        decided = {driver.spec_key(entry) for entry in base_entries()}
        free = [
            key
            for key, value in self.references.items()
            if value > 1000
            and key not in self.before | dict.fromkeys(decided)
            and not key[1].endswith("_eligible")
        ]
        return sorted(
            (
                {
                    **mock_drop(code, *key),
                    "decided_on": day.isoformat(),
                    "frozen_value": self.references[key],
                }
                for code, key in zip(MOCK_DROPS, free[-len(MOCK_DROPS) :], strict=True)
            ),
            key=driver.spec_key,
        )

    def inputs(self):
        """What the audit folder's own check reads, as this build has it."""
        raw = self.path("accepted_readings").read_bytes()
        rulings = json.loads(self.path("rulings").read_bytes())
        return self.importer.Inputs(rulings, {}, {}, {}, {}, json.loads(raw), raw, {})

    def dropped(self) -> set[tuple[str, str]]:
        return {driver.spec_key(item) for item in self.exclusions["exclusions"]}

    def path(self, name: str) -> Path:
        return self.root / "audit" / self.WRITTEN[name]

    def put(self, name: str, text: str | bytes) -> str:
        path = self.path(name)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(text.encode() if isinstance(text, str) else text)
        return driver.digest(path)

    def grid(self) -> str:
        lines = ["scenario_id,variable,frozen,recomputed,moved"]
        for (scenario, variable), value in self.engine.items():
            before = self.references[scenario, variable]
            lines.append(f"{scenario},{variable},{before},{value},{value != before}")
        return "\n".join(lines) + "\n"

    def seal(self) -> None:
        committed = {"rulings", "accepted_readings"} if self.folder else set()
        written = self.WRITTEN.keys() - committed
        files = {
            name: self.path(name) if name in written else path
            for name, path in FOLDER.items()
        }
        pins = {
            name: driver.digest(REPO / path)
            for name, path in files.items()
            if name not in written
        }
        if not self.folder:
            pins["rulings"] = self.put("rulings", json.dumps(self.rulings))
            self.accepted_raw = json.dumps(self.accepted).encode()
            pins["accepted_readings"] = self.put("accepted_readings", self.accepted_raw)
        pins[driver.READINGS_NAME] = self.put(driver.READINGS_NAME, self.accepted_raw)
        hand = self.root / "audit/hand_corrected_narratives.json"
        if self.hand:
            hand.write_text(json.dumps(self.hand))
        pins["final_actions"] = self.put("final_actions", json.dumps(self.actions))
        pins["reference_traces.json"] = self.put(
            "reference_traces.json", json.dumps(self.traces)
        )
        pins["computed.csv"] = self.put("computed.csv", self.grid())
        pins[driver.CSV_NAME] = self.put(driver.CSV_NAME, self.outputs)
        pins[driver.EXCLUSIONS_NAME] = self.put(
            driver.EXCLUSIONS_NAME, driver.exclusions_text(self.exclusions)
        )
        households = self.accepted["households"]
        revision = {
            **self.revision,
            "returned_exclusions": [
                {
                    **{name: item[name] for name in (*driver.KEY, "because")},
                    "decision": item["decision"],
                    "record": self.before.get(driver.spec_key(item)),
                }
                for item in self.rulings["returned"]
            ],
            "accepted_readings": {
                "sha256": pins[driver.READINGS_NAME],
                "households": len(households),
                "outputs": sum(len(entry["outputs"]) for entry in households),
                "engine_version": self.accepted.get("engine"),
            },
            **self.sidecar,
            "provenance": {
                "builder_sha256": pins["builder"],
                "actions_sha256": pins["final_actions"],
                "decisions_sha256": pins["rulings"],
                "importer_sha256": pins["importer"],
                "evidence_sha256": pins["evidence"],
                "public_text_sha256": pins["public_text"],
                "readings_sha256": pins["readings"],
                "reference_readings_sha256": pins["accepted_readings"],
                "alternative_values_sha256": pins["alternative_values"],
                "list_sha256": driver.FACTS.list_sha256,
                "base_commit": driver.BASE_COMMIT,
                **self.provenance,
            },
        }
        meta = {
            **self.meta,
            "reference_csv_sha256": pins[driver.CSV_NAME],
            "revisions": [*self.earlier, revision],
        }
        pins[driver.META_NAME] = self.put(driver.META_NAME, json.dumps(meta))
        conventions = "reference_audit/2026-09-28/fixes/latest_final.py"
        items = [
            {"engine_value": self.engine[driver.spec_key(item)], **item}
            for item in self.defects
        ]
        defects = {
            "kind": "defect_still_fixed_evidence",
            "engine": driver.RELEASE_ENGINE,
            "generator": str(files["defect_script"]),
            "generator_sha256": pins["defect_script"],
            "builder_sha256": pins["builder"],
            "checked_reform_sha256": pins["checked_reform"],
            "base_commit": driver.BASE_COMMIT,
            "conventions": conventions,
            "conventions_sha256": driver.digest(REPO / conventions),
            "computed_csv_sha256": pins["computed.csv"],
            "items": items,
            **self.defect_record,
        }
        pins["defect_check"] = self.put("defect_check", json.dumps(defects))
        built = ("computed.csv", *driver.RELEASE_REFERENCE_FILES)
        version = driver.RELEASE_ENGINE.removeprefix(driver.ENGINE_PREFIX)
        added, back = len(self.rulings["approved"]), len(self.rulings["returned"])
        excluded = driver.BASE_EXCLUSIONS - back + added
        timing = {
            **self.timing,
            "reference_sweep": {
                **self.timing.get("reference_sweep", {}),
                "engine": version,
            },
            "final_build": {
                "engine": version,
                "builder_sha256": pins["builder"],
                "checked_reform_sha256": pins["checked_reform"],
                "actions_sha256": pins["final_actions"],
                "build_sha256": {
                    name: pins[name] for name in (*built, "reference_traces.json")
                },
                **self.final_build,
            },
            "publication_check": {
                "engine": version,
                "result": still_newest(version),
                "scored_outputs": driver.BASE_OUTPUTS - excluded,
                "build": str(self.root / "audit/reference-build"),
                "build_sha256": {
                    "builder": pins["builder"],
                    **{name: pins[name] for name in built},
                },
                **self.check,
            },
            "pypi": {
                "source": "https://pypi.org/pypi/policyengine-us/json",
                "newest_at_read": version,
                "read_at_utc": f"{driver.FACTS.snapshot_date}T00:00:00Z",
                **self.pypi,
            },
        }
        # A test takes a key out of the check with None.
        check = timing["publication_check"]
        timing["publication_check"] = {
            k: v for k, v in check.items() if k != "result" or v is not None
        }
        pins["timing"] = self.put("timing", json.dumps(timing))
        folder = self.root / "audit"
        guesses = {**self.guesses(pins["accepted_readings"]), **self.guessed}
        pins["guessing"] = self.put("guessing", json.dumps(guesses))
        tables = {**self.state_tables(pins["accepted_readings"]), **self.tables}
        pins["state_tables"] = self.put("state_tables", json.dumps(tables))
        self.name_lock()
        pins["lock"] = driver.digest(self.path("lock"))
        self.review(pins)
        for name, value in {
            "NEW_EXCLUSIONS": added,
            "RETURNED_EXCLUSIONS": back,
            "RELEASE_EXCLUSIONS": excluded,
            "RELEASE_SCORED": driver.BASE_OUTPUTS - excluded,
            "AUDIT_FILES": files,
            "AUDIT_SHA256": pins,
            "RELEASE_REFERENCE_SHA256": {
                **driver.BASE_REFERENCE_SHA256,
                **{n: pins[n] for n in driver.RELEASE_REFERENCE_FILES},
            },
            "BUILT_REVISION": revision,
            "UPGRADED_CASES": driver.changed_cases(revision),
            "SWEEP_TIMING_PATH": files["timing"],
            "FINAL_ACTIONS_PATH": files["final_actions"],
            "DEFECT_CHECK_PATH": files["defect_check"],
            "GUESSING_PATH": files["guessing"],
            "STATE_TABLES_PATH": files["state_tables"],
            "REVIEWED_PATH": files["reviewed"],
            "REFERENCE_AUDIT": folder,
            "LOCK_PATH": files["lock"],
            "LISTS_SWEEP_PATH": folder / "verification/lists_first_sweep.csv",
            "ACCEPTED_CHECK_PATH": folder / ENGINES_CHECK,
            "REFERENCE_BUILD_DIR": folder / "reference-build",
            "HAND_NARRATIVES_PATH": hand,
        }.items():
            self.patch.setattr(driver, name, value)
        clear_caches()

    def name_lock(self) -> None:
        """MOCK: a lock of this build's accepted answers, and the first sweep of the
        engine that they were worked out with: this build's own, or the one in the
        audit folder where that is another one."""
        sweep = self.root / "audit/verification/lists_first_sweep.csv"
        if not sweep.is_file():
            sweep = self.path("computed.csv")
        self.locked.record = self.accepted_raw
        self.locked.old = self.accepted.get("engine")
        self.locked.swept(sweep.read_bytes())
        self.locked.freeze(table())
        self.locked.lock(**self.lock)

    def review(self, pins: dict) -> None:
        """MOCK: an outside reader's job read every file as it is here, but for what a
        test changes, and approved."""
        try:
            self.spec = driver.load_spec()
        except ReleaseFactsError:
            # The tree's spec still has stand-ins, and release.json now says that this
            # is no rehearsal. The approval stays as the rehearsal had it.
            pass
        now = as_they_stand(self.root / "audit", self.spec)
        sent = {place: digest(raw) for place, raw in now.items()} | self.reviewed
        lines = "".join(f"{sha}  ./files/W/{place}\n" for place, sha in sent.items())
        said = reviewed_line(digest(lines.encode()), REVIEWED)
        report, packet = f"{self.verdict}\n\n{said}\n", self.root / "packet"
        outside_review(self.root, packet, "mock-1", report)
        (packet / "SENT.sha256").write_text(lines)
        for place, raw in now.items():
            path = packet / PLACE / place
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(raw)
        record = {
            "schema_version": 2,
            "rehearsal": driver.FACTS.rehearsal,
            "packet": "~/packet",
            "job": "mock-1",
        }
        pins["review_report"] = self.put("review_report", report)
        pins["review_sent"] = self.put("review_sent", lines)
        pins["reviewed"] = self.put("reviewed", json.dumps(record))

    def guesses(self, readings: str) -> dict:
        """A MOCK record of what made-up answers score: always zero what this build's
        key gives it, whichever way it is scored, and every other guess nothing."""
        from policybench.paper_results import GUESSES, GUESSING_TRIALS, GUESSING_WAYS

        gains = {f"gain over {way}": 0.0 for way in GUESSING_WAYS[1:]}
        nothing, zero = (
            {**dict.fromkeys(GUESSING_WAYS, score), **gains}
            for score in (0.0, self.always_zero())
        )
        shares = {
            "mean weight where yes and no both count": 0.0,
            "mean weight of amounts that can match $0": 0.0,
            "of them accept several": sum(
                len(entry["outputs"]) for entry in self.accepted["households"]
            ),
        }
        return {
            "reference_readings_sha256": readings,
            "trials": GUESSING_TRIALS,
            "controls": {
                **dict.fromkeys(GUESSES, nothing),
                "zeros, all no": zero,
                "shares": shares,
            },
        }

    def state_tables(self, readings: str) -> dict:
        """A MOCK record of the states' tax tables: no open fact is about one."""
        others: dict[str, list[int]] = {}
        for entry in self.accepted["households"]:
            for i, fact in enumerate(entry["facts"]):
                if STATE_TAX in fact["outputs"]:
                    others.setdefault(entry["scenario_id"], []).append(i)
        return {
            "reference_readings_sha256": readings,
            "tax_methods": [],
            "other_facts": others,
            "unsettled": [],
        }

    def always_zero(self) -> float:
        """What always answering zero scores on this build's key, by the package. A key
        that can't be scored gives 0: the driver refuses it before it reads this."""
        try:
            return always_zero(
                self.outputs, frozenset(self.dropped()), self.accepted_raw
            )
        except Exception:
            return 0.0

    def recheck(self, key: tuple[str, str], **changes) -> None:
        """Explain a drop whose engine value moved, as the build does."""
        item = {**dict(zip(driver.KEY, key, strict=True)), "reason": "MOCK reason"}
        self.actions = {"excluded_rechecked": [dict(item)]}
        item["kept_value"] = self.references[key]
        item[ON_ENGINE] = self.engine[key]
        self.revision["excluded_outputs_rechecked"] = [{**item, **changes}]
        self.seal()

    def move(self, key: tuple[str, str], by: float, *, listed: bool = True) -> None:
        """Move one output's reference, in the engine's sweep and in the file."""
        self.engine[key] = self.references[key] + by
        self.write_value(key, self.engine[key])
        if listed:
            item = dict(zip(driver.KEY, key, strict=True))
            self.revision["changed"].append({**item, "regenerated": self.engine[key]})
            self.traces["|".join(key)] = {"trace": "MOCK trace"}

    def write_value(self, key: tuple[str, str], value: float) -> None:
        rows = list(csv.reader(self.outputs.decode().splitlines()))
        column = rows[0].index("value")
        for row in rows[1:]:
            if (row[0], row[1]) == key:
                row[column] = repr(float(value))
        text = io.StringIO()
        csv.writer(text, lineterminator="\n").writerows(rows)
        self.outputs = text.getvalue().encode()

    def value(self, key: tuple[str, str]) -> float:
        """The build's reference as scoring reads it."""
        frame = read_csv(io.BytesIO(self.outputs))
        return frame[(frame.scenario_id == key[0]) & (frame.variable == key[1])][
            "value"
        ].item()

    def bring_back(self, key: tuple[str, str], because: str = driver.BY_TEXT) -> dict:
        """An earlier release's drop goes back in the score."""
        item = {**dict(zip(driver.KEY, key, strict=True)), "decision": "MOCK-1"}
        self.exclusions["exclusions"].remove(self.before[key])
        self.rule("returned", {**item, "because": because})
        return self.rulings["returned"]

    def rule(self, name: str, item: dict) -> None:
        self.rulings[name] = sorted(
            [*self.rulings[name], item], key=lambda item: driver.spec_key(item)
        )

    def correct(
        self, key: tuple[str, str], new: float, gives=None, whole: bool = False
    ) -> dict:
        """A ruling corrects a reference. ``gives`` is what the engine gives where it
        isn't ``new``, which then rests on the law alone, or on the question's
        ``whole`` dollars. ``new`` can then be the published value, kept against the
        engine's."""
        own = new if gives is None else gives
        source = driver.FROM_ENGINE if gives is None else ANOTHER_REASON
        item = {
            **dict(zip(driver.KEY, key, strict=True)),
            "decision": "MOCK-1",
            "old": self.references[key],
            "new": new,
            "source": driver.FROM_WHOLE_DOLLARS if whole else source,
            "cause": driver.WHOLE_DOLLARS_CAUSE if whole else "mock_cause",
            "basis": "MOCK basis",
            "authorities": ["MOCK law, section 3"],
            "with_cents": own if whole else new,
            "on_whole_dollars": new,
            "engine_with_cents": own,
            "engine_on_whole_dollars": new if whole else own,
            **({} if gives is None else {"engine_value": gives}),
        }
        self.rule("corrected", item)
        self.put_right(item)
        return item

    def put_right(self, item: dict) -> None:
        """Write a ruled correction as the build does. A kept value is only listed: its
        row and its explanation stay."""
        key, new = driver.spec_key(item), float(item["new"])
        self.engine[key] = float(item.get("engine_value", new))
        self.revision["changed"].append(
            {
                **dict(zip(driver.KEY, key, strict=True)),
                "previous": item["old"],
                "regenerated": new,
                **{name: item[name] for name in ("cause", "basis", "authorities")},
                **(
                    {}
                    if item["source"] == driver.FROM_ENGINE
                    else {"engine_value": self.engine[key]}
                ),
            }
        )
        if new == item["old"]:
            return
        self.write_value(key, new)
        flag = key[1].endswith("_eligible")
        answer = ("yes" if new else "no") if flag else f"${new:,.2f}"
        said = f"The corrected answer is {answer}"
        self.traces["|".join(key)] = {"trace": "MOCK trace"}
        self.hand["|".join(key)] = {
            "text": f"{said}. A MOCK text.",
            "states": int(new) if flag else said,
        }

    def accept(self, *keys: tuple[str, str], other=()) -> None:
        """Two accepted answers on each of these outputs, whose households list no
        others: the build's reference and ``other``'s, or another made up here."""
        households: dict[str, list[str]] = {}
        for household, variable in sorted(keys):
            households.setdefault(household, []).append(variable)

        def second(key, value):
            if key in other:
                return other[key]
            return 1 - value if key[1].endswith("_eligible") else value + 25

        for household, names in households.items():
            first = {name: self.value((household, name)) for name in names}
            entry = accepted_answers(
                household,
                first,
                {name: second((household, name), x) for name, x in first.items()},
            )
            self.accepted["households"].append(entry)


# What a drop's record repeats from its ruling.
WHY = ("reason_code", "decision")
FOLDER = dict(driver.AUDIT_FILES)


def clear_caches() -> None:
    for cached in (
        driver.moved_references,
        driver._ruled_exclusions,
        driver._release_explanations,
        driver._second_run_holds,
    ):
        cached.cache_clear()


@pytest.fixture
def build(tmp_path, monkeypatch):
    monkeypatch.setattr(driver, "head_blob", lambda path: (REPO / path).read_bytes())
    monkeypatch.setattr(driver, "verify_engine_pins", lambda engine, root=None: None)
    made = Build(tmp_path / "built", monkeypatch)
    yield made
    monkeypatch.undo()
    clear_caches()


def scored_amounts(build) -> list[tuple[str, str]]:
    """Amounts over $100 that neither release drops, in households whose questions
    have one accepted answer each."""
    dropped = build.dropped() | build.before.keys()
    several = {entry["scenario_id"] for entry in build.accepted["households"]}
    return [
        key
        for key, value in build.references.items()
        if key not in dropped
        and key[0] not in several
        and value > 100
        and not key[1].endswith("_eligible")
    ]


def a_scored_amount(build) -> tuple[str, str]:
    return scored_amounts(build)[0]


def earlier_amounts(build) -> list[tuple[str, str]]:
    """Amounts over $100 an earlier release dropped."""
    return [
        key
        for key in sorted(build.before)
        if build.references[key] > 100 and not key[1].endswith("_eligible")
    ]


def test_a_build_whose_records_agree_passes(build):
    driver.verify_upgrade()
    assert len(driver.ruled_exclusions()) == driver.NEW_EXCLUSIONS == 3
    assert driver.moved_references() == {}
    assert driver.rescored_outputs() == {build.open}
    assert driver.rejudged_always() == {driver.output_case(build.open)}
    assert driver.UPGRADED_EXPLANATIONS_SHA256 == driver.upgraded_explanations_sha256()
    with pytest.raises(AttributeError):
        driver.NO_SUCH_NAME


def second_run(build, audit: Path, **changes) -> Path:
    """MOCK: every reading behind the accepted answers ran again on the references'
    engine and gave the same amounts. Writes the comparison into ``audit``, names it in
    the sidecar and seals the build."""
    build.name_lock()
    check, *_ = compared(
        read_lock(audit),
        build.accepted_raw,
        driver.RELEASE_ENGINE,
        build.locked.results(),
        rehearsal=driver.FACTS.rehearsal,
    )
    path = audit / ENGINES_CHECK
    path.write_text(comparison_text({**check, **changes}))
    households = build.accepted["households"]
    build.sidecar["accepted_readings"] = {
        "sha256": digest(build.accepted_raw),
        "households": len(households),
        "outputs": sum(len(entry["outputs"]) for entry in households),
        "engine_version": build.accepted["engine"],
        "run_again": {
            "engine_version": driver.RELEASE_ENGINE,
            "readings": sum(map(len, check["readings"].values())),
            "sha256": driver.digest(path),
        },
    }
    build.seal()
    return path


def test_a_build_from_the_folders_own_rulings_passes(tmp_path, monkeypatch):
    """The drops, returns, corrections and accepted answers the folder holds are ones
    this driver can release, whatever their number and whichever engine the answers
    were worked out with."""
    sweep = REPO / driver.LISTS_SWEEP_PATH
    monkeypatch.setattr(driver, "head_blob", lambda path: (REPO / path).read_bytes())
    monkeypatch.setattr(driver, "verify_engine_pins", lambda engine, root=None: None)
    build = Build(tmp_path / "built", monkeypatch, folder=True)
    if build.accepted["engine"] != driver.RELEASE_ENGINE:
        audit = build.root / "audit"
        (audit / "verification/lists_first_sweep.csv").write_bytes(sweep.read_bytes())
        second_run(build, audit)
        # The made-up run has one household, so it can't give the references that come
        # from whole dollars. Every step of a release holds them to the real run.
        holds = driver._second_run_holds
        monkeypatch.setattr(
            driver, "_second_run_holds", lambda files, whole: holds(files, ())
        )
    driver.verify_upgrade()
    rulings = json.loads((REPO / driver.RULINGS_PATH).read_text())
    assert driver.RELEASE_EXCLUSIONS == len(build.exclusions["exclusions"])
    assert len(driver.ruled_exclusions()) == len(rulings["approved"])
    assert len(driver.returned_exclusions()) == len(rulings["returned"])
    assert len(driver.corrected_references()) == len(rulings["corrected"])
    monkeypatch.undo()
    clear_caches()


def test_the_defect_check_carries_this_release_s_engine_in_its_name():
    """The script that writes it and the paper's own test use the same name."""
    name = f"evidence/pe{driver.FACTS.engine_version}_defect_check.json"
    assert driver.AUDIT_FILES["defect_check"] == driver.REFERENCE_AUDIT / name
    script = (REPO / driver.AUDIT_FILES["defect_script"]).read_text()
    assert 'f"evidence/pe{facts.engine_version}_defect_check.json"' in script
    assert driver.DEFECT_CHECK_PATH in driver.REPOSITORY_INPUT_FILES


def test_the_paper_s_records_are_checked_before_anything_is_installed(build):
    """The paper would refuse each of these too, but only after the freeze."""
    driver.verify_upgrade()
    build.guessed = {"reference_readings_sha256": "0" * 64}
    build.seal()
    with stops("about other accepted answers"):
        driver.verify_upgrade()
    build.guessed = {"trials": 10}
    build.seal()
    with stops("10 trials, not 1000"):
        driver.verify_upgrade()
    # An earlier drop goes back in the score. The accepted answers stay as they are.
    on_the_first_key = build.guesses("")["controls"]
    build.bring_back(earlier_amounts(build)[2])
    build.guessed = {"controls": on_the_first_key}
    build.seal()
    with stops("always zero scores"):
        driver.verify_upgrade()
    build.guessed = {}
    build.seal()
    driver.verify_upgrade()
    for tables, why in (
        ({"unsettled": [["scenario_000", "snap"]]}, "doesn't fit the release"),
        ({"reference_readings_sha256": "0" * 64}, "is about other accepted answers"),
        ({"more": []}, "needs exactly"),
    ):
        build.tables = tables
        build.seal()
        with stops(f"state_tables.json {why}"):
            driver.verify_upgrade()
    build.tables = {}
    build.seal()
    driver.GUESSING_PATH.unlink()
    with stops("the reader had these, and they aren't there"):
        driver.verify_upgrade()
    with stops("is missing or about other accepted answers"):
        driver.verify_paper_records()


def test_nothing_is_staged_that_the_outside_reader_has_not_approved(build, monkeypatch):
    """Each of these fits every other file, so only what the reader had can tell. The
    corrected explanations are what the site shows, and a fact moved to the state tax
    methods changes the paper's count."""
    build.correct(a_scored_amount(build), 5000.0)
    build.seal()
    driver.verify_upgrade()
    audit = driver.REVIEWED_PATH.parent
    for name in (
        "hand_corrected_narratives.json",
        "locked_lists.json",
        "state_tables.json",
        "verification/guessing_controls.json",
    ):
        path, place = audit / name, in_checkout(audit, name)
        good = path.read_bytes()
        path.write_bytes(good + b"\n")
        with stops(f"these changed after the review: {place}"):
            driver.verify_upgrade()
        path.write_bytes(good)
        build.reviewed = {place: "0" * 64}
        build.seal()
        with stops(f"these changed after the review: {place}"):
            driver.verify_upgrade()
        build.reviewed = {}
        build.seal()
    (audit / ENGINES_CHECK).write_text("{}")
    with stops(f"the reader never had these: {in_checkout(audit, ENGINES_CHECK)}"):
        driver.verify_reviewed()
    (audit / ENGINES_CHECK).unlink()
    # The spec's texts, whatever else the release adds to the spec later.
    value = driver.load_spec()
    more = {**value, "resolutions": [*value["resolutions"], {"note": "MOCK"}]}
    monkeypatch.setattr(driver, "load_spec", lambda: more)
    driver.verify_reviewed()
    items = copy.deepcopy(value["wording"])
    items[0]["reason"] += " MOCK"
    monkeypatch.setattr(driver, "load_spec", lambda: {**value, "wording": items})
    with stops(f"these changed after the review: {in_checkout(audit, WORDING)}"):
        driver.verify_reviewed()
    monkeypatch.setattr(driver, "load_spec", lambda: value)
    # Each has to be the committed file, and the review has to be there.
    committed, path = driver.head_blob, audit / "state_tables.json"
    monkeypatch.setattr(
        driver, "head_blob", lambda p: b"MOCK" if p == path else committed(p)
    )
    with stops("state_tables.json differs from its HEAD commit; commit it"):
        driver.verify_reviewed()
    monkeypatch.setattr(driver, "head_blob", committed)
    driver.verify_reviewed()
    driver.REVIEWED_PATH.unlink()
    with stops("so nobody has approved the release's own texts and lists"):
        driver.verify_reviewed()


def test_a_missing_review_is_named_before_any_file_that_is_not_built(
    build, monkeypatch
):
    monkeypatch.setitem(driver.AUDIT_SHA256, "computed.csv", driver.UNSET)
    with stops("upgrade isn't built yet"):
        driver.verify_upgrade()
    driver.REVIEWED_PATH.unlink()
    with stops("so nobody has approved the release's own texts and lists"):
        driver.verify_upgrade()


def test_a_review_that_does_not_approve_stops_every_step(build):
    build.verdict = "VERDICT: REQUEST_CHANGES"
    build.seal()
    with stops("the outside reader hasn't approved"):
        driver.verify_upgrade()
    # Nor does the lead's own word in the copy of the report.
    report = build.path("review_report")
    report.write_text(report.read_text().replace(build.verdict, APPROVED))
    with stops("isn't what job mock-1's last attempt delivered"):
        driver.verify_upgrade()


@pytest.mark.parametrize("fault", ["never sent", "listed and not there", "changed"])
def test_the_reader_had_the_rulings_themselves(build, fault):
    """release.json gives the sha256 of rulings.json, and nobody can tell who set it."""
    place = next(
        p for p in as_they_stand(build.root / "audit", build.spec) if "rulings" in p
    )
    packed = build.root / "packet" / PLACE / place
    if fault == "changed":
        build.reviewed = {place: "0" * 64}
        build.seal()
        message = f"changed after the review: .*{re.escape(place)}"
    elif fault == "listed and not there":
        packed.unlink()
        message = f"lacks these at {PLACE}, or has them otherwise: {re.escape(place)}"
    else:
        packed.unlink()
        sent = build.root / "packet/SENT.sha256"
        lines = [x for x in sent.read_text().splitlines() if not x.endswith(place)]
        sent.write_text("".join(f"{x}\n" for x in lines))
        said = reviewed_line(digest(sent.read_bytes()), REVIEWED)
        report = f"{APPROVED}\n\n{said}\n"
        outside_review(build.root, build.root / "packet", "mock-1", report)
        build.path("review_report").write_text(report)
        build.path("review_sent").write_bytes(sent.read_bytes())
        message = f"the reader never had these: {re.escape(place)}"
    with pytest.raises(SystemExit, match=message):
        driver.verify_reviewed()


def test_the_receipts_name_the_review(build):
    """A stage and an export are bound to one review, so nobody can put another report,
    list, table or control under them afterwards."""
    first = driver.expected_upgrade_record()["review"]
    assert (
        first
        == driver.review_digests()
        == {
            "report_sha256": driver.digest(build.path("review_report")),
            "sent_sha256": driver.digest(build.path("review_sent")),
        }
    )
    build.reviewed = {"files/more.md": "0" * 64}
    build.seal()
    driver.verify_upgrade()
    again = driver.review_digests()
    assert all(first[name] != again[name] for name in first)
    assert '"review": review_digests()' in inspect.getsource(driver.export)
    bound = {str(path) for path in driver.REPOSITORY_INPUT_FILES}
    for name in ("REVIEWED.json", REPORT, SENT, "locked_lists.json"):
        assert str(FOLDER["reviewed"].parent / name) in bound
    for name in ("rulings.json", "state_tables.json"):
        assert str(FOLDER["reviewed"].parent / name) in bound
    assert (
        str(FOLDER["reviewed"].parent / "verification/guessing_controls.json") in bound
    )
    kept = {path.name for path in driver.OPTIONAL_INPUT_FILES}
    assert {"hand_corrected_narratives.json", Path(ENGINES_CHECK).name} <= kept


@pytest.mark.parametrize("flagged", [True, False])
def test_a_release_takes_no_made_up_approval(build, monkeypatch, flagged):
    """The rehearsal's record, on the files as they stand. A release refuses it by its
    flag, and without a packet and a job where somebody changed the flag alone."""
    record = json.loads(driver.REVIEWED_PATH.read_text())
    record |= {"rehearsal": flagged, "packet": None, "job": None}
    driver.REVIEWED_PATH.write_text(json.dumps(record))
    # The spec can still hold stand-ins of its own here, which stop a release sooner.
    spec = driver.load_spec()
    monkeypatch.setattr(driver, "load_spec", lambda: spec)
    facts = dataclasses.replace(driver.FACTS, rehearsal=False)
    monkeypatch.setattr(driver, "FACTS", facts)
    with stops("says rehearsal True" if flagged else "isn't in the form"):
        driver.verify_reviewed()


def test_the_reviewed_files_are_held_before_staging_and_before_publishing():
    """Every step that stages or publishes goes through verify_upgrade."""
    names = "verify_reviewed", "verify_upgrade", "stage_upgrade"
    calls = {n: inspect.getsource(getattr(driver, n)) for n in names[1:]}
    assert "verify_reviewed()" in calls["verify_upgrade"]
    assert "verify_upgrade()" in calls["stage_upgrade"]
    for step in (driver.prepare, driver.install_references):
        assert "verify_upgrade()" in inspect.getsource(step)
    assert "stage_upgrade(stage)" in inspect.getsource(driver.main)
    freeze = (REPO / "scripts/freeze_claude56.py").read_text()
    # Before it writes the snapshot, and with --finalize.
    assert freeze.count("driver.stage_upgrade(stage)") == 2


def test_the_driver_puts_what_the_reader_has_to_approve_into_the_packet(
    build, capsys, tmp_path
):
    packet = tmp_path / "packet-2"
    driver.main(["--step", "review-files", "--packet", str(packet)])
    # A rehearsal's first line says that it is one.
    lines = capsys.readouterr().out.splitlines()[driver.FACTS.rehearsal :]
    said = {name.partition("/files/W/")[2]: sha for sha, name in map(str.split, lines)}
    sent = build.path("review_sent").read_text().splitlines()
    assert said == {line[68:].removeprefix("files/W/"): line[:64] for line in sent}
    for place, sha in said.items():
        assert driver.digest(packet / "files/W" / place) == sha
    assert any(place.endswith("/rulings.json") for place in said)
    for argv in (["--packet", str(packet)], ["--step", "review-files"]):
        with pytest.raises(SystemExit):
            driver.parse_args(argv)


def test_a_state_table_answer_was_left_out_before(build, monkeypatch):
    """The paper says so of each, and would refuse another only after the freeze."""
    taxes = [key for key in build.references if key[1] == STATE_TAX]
    old = next(key for key in taxes if key in build.before)
    new = next(key for key in taxes if key not in build.dropped())
    record = driver.release_exclusion_record()
    both = [*record["exclusions"], dict(zip(driver.KEY, new, strict=True))]
    monkeypatch.setattr(
        driver, "release_exclusion_record", lambda: {**record, "exclusions": both}
    )
    build.tables = {"unsettled": [old]}
    build.seal()
    driver.verify_paper_records()
    build.tables = {"unsettled": [old, new]}
    build.seal()
    with stops("state_tables.json doesn't fit the release"):
        driver.verify_paper_records()


def test_every_fact_behind_a_state_income_tax_is_named(build):
    """The paper couldn't say what an unnamed one is. The MOCK fact counts as a tax
    method by its place, whatever its words."""
    home, _ = next(key for key in scored_amounts(build) if key[1] == STATE_TAX)
    build.accept((home, STATE_TAX))
    build.seal()
    driver.verify_paper_records()
    others = build.state_tables("")["other_facts"]
    assert others.pop(home) == [0]
    build.tables = {"other_facts": others}
    build.seal()
    with stops(f"which move a state income tax: [('{home}', 0)]"):
        driver.verify_paper_records()
    build.tables["tax_methods"] = [[home, 0, ["schedule", "table"], True]]
    build.seal()
    driver.verify_paper_records()
    build.tables["tax_methods"][0][3] = False
    build.seal()
    with stops(f"more than $1 from the schedule is wrong for [('{home}', 0)]"):
        driver.verify_paper_records()
    build.tables["tax_methods"] = [[home, 1, ["schedule", "table"], True]]
    build.seal()
    with stops(f"which move no state income tax: [('{home}', 1)]"):
        driver.verify_paper_records()


def test_true_is_no_place_of_a_fact(build):
    home, _ = next(key for key in scored_amounts(build) if key[1] == STATE_TAX)
    build.accept((home, STATE_TAX))
    build.tables = {"other_facts": {home: [False]}}
    build.seal()
    with stops("counts a fact as"):
        driver.verify_paper_records()


def test_a_release_without_the_defect_check_stops(build):
    (REPO / driver.DEFECT_CHECK_PATH).unlink()
    driver.AUDIT_SHA256["defect_check"] = driver.UNSET
    with stops("defect_check.json"):
        driver.verify_upgrade()


@pytest.mark.parametrize(
    "edit",
    [
        {"engine": "policyengine-us 0.0.0"},
        {"generator_sha256": "0" * 64},
        {"builder_sha256": "0" * 64},
        {"checked_reform_sha256": "0" * 64},
        {"computed_csv_sha256": "0" * 64},
        {"base_commit": "0" * 40},
        {"conventions": None},
        # Another file, with its own hash beside it.
        {
            "conventions": "policybench/recount.py",
            "conventions_sha256": driver.digest(REPO / "policybench/recount.py"),
        },
        {"conventions_sha256": "0" * 64},
    ],
    ids=lambda edit: next(iter(edit)),
)
def test_a_defect_check_of_another_build_is_refused(build, edit):
    build.defect_record = edit
    build.seal()
    with stops("is not a check of this build"):
        driver.verify_upgrade()


@pytest.mark.parametrize("fault", ["missing", "twice", "cause", "value"])
def test_a_defect_check_that_does_not_cover_the_drops_is_refused(build, fault):
    first = build.defects[0]
    if fault == "missing":
        build.defects.remove(first)
    elif fault == "twice":
        build.defects.append(first)
    else:
        first |= {"cause": {"root_cause": "x"}, "value": {"engine_value": 0.5}}[fault]
    build.seal()
    with stops("does not cover every output an earlier release dropped"):
        driver.verify_upgrade()


@pytest.mark.parametrize(
    "ira, said, figures",
    [
        (True, True, FIXED_IRA),
        (True, None, FIXED_IRA),
        (True, True, None),
        (True, None, None),
        (True, False, None),
        (True, False, {}),
        (True, False, {**FIXED_IRA, "traditional_ira_deduction": 5000.0}),
        (False, True, None),
        (False, False, None),
        (False, False, FIXED_IRA),
    ],
)
def test_a_defect_that_may_be_back_stops_the_release(build, ira, said, figures):
    """Where the script has a rule, the household's figures have to show it at work.
    Elsewhere the record can't say, and never says the defect is there."""
    item = next(i for i in build.defects if (i["root_cause"] == IRA) is ira)
    item |= {"defect_present": said, "figures": figures}
    build.seal()
    with stops("does not say the defect is gone"):
        driver.verify_upgrade()


UNRULED = "moves scored answers by more than a cent and no ruling corrects them (1): "


@pytest.mark.parametrize("by", [0.0101, -0.0101, 0.9995, 25.0])
def test_a_scored_answer_that_moves_stops_the_release(build, by):
    """A place in the sidecar approves no move. Only a ruling does."""
    build.move(a_scored_amount(build), by)
    build.seal()
    with stops(f"engine {UNRULED}"):
        driver.verify_upgrade()


def test_a_move_the_reference_file_hides_stops_the_release(build):
    build.engine[a_scored_amount(build)] += 1
    build.seal()
    with stops(f"engine {UNRULED}"):
        driver.verify_upgrade()


def test_a_move_the_engine_does_not_make_stops_the_release(build):
    key = a_scored_amount(build)
    build.move(key, 1)
    build.engine[key] = build.references[key]
    build.seal()
    with stops(f"reference file {UNRULED}"):
        driver.verify_upgrade()


def a_new_drop(build) -> tuple[str, str]:
    return driver.spec_key(build.drops[0])


def test_an_answer_this_release_drops_may_move_with_a_reason(build):
    """It no longer counts. Its record keeps the published value, and the sidecar
    has to say why it stays dropped."""
    key = a_new_drop(build)
    build.engine[key] += 5
    build.seal()
    with stops("the build rechecks 0 drops, and 1 have another engine value"):
        driver.verify_upgrade()
    build.recheck(key)
    driver.verify_upgrade()


def test_the_reference_file_keeps_a_new_drops_value(build):
    key = a_new_drop(build)
    build.move(key, 5)
    build.recheck(key)
    with stops("the build changes excluded references"):
        driver.verify_upgrade()


def test_a_flipped_yes_or_no_stops_the_release(build):
    key = next(
        k
        for k in build.references
        if k[1].endswith("_eligible") and k not in build.before
    )
    build.engine[key] = 1 - build.references[key]
    build.seal()
    with stops(f"engine {UNRULED}"):
        driver.verify_upgrade()


def test_a_move_within_a_cent_must_be_listed(build):
    key = a_scored_amount(build)
    build.move(key, 0.009, listed=False)
    build.seal()
    with stops("the build's sidecar does not list the references it changed"):
        driver.verify_reference_moves()
    build.revision["changed"] = [dict(zip(driver.KEY, key, strict=True))]
    build.seal()
    driver.verify_reference_moves()
    assert driver.moved_references() == {key: build.engine[key]}


def test_an_excluded_reference_keeps_its_value(build):
    key = sorted(build.before)[0]
    build.move(key, 5)
    build.engine[key] = build.references[key]
    build.seal()
    with stops("the build changes excluded references"):
        driver.verify_reference_moves()


@pytest.mark.parametrize("by", [50, 0.02, 0.01])
def test_an_earlier_drop_with_another_engine_value_needs_a_reason(build, by):
    """One cent off is another value: a scored answer may move that far by itself, and
    nothing published may say the engine gives what it doesn't."""
    key = next(k for k in sorted(build.before) if not k[1].endswith("_eligible"))
    build.engine[key] += by
    build.seal()
    with stops("the build rechecks 0 drops, and 1 have another engine value"):
        driver.verify_upgrade()
    build.recheck(key)
    driver.verify_upgrade()


@pytest.mark.parametrize(
    "change",
    [
        {"kept_value": 77},
        {"kept_value": None},
        {ON_ENGINE: 123},
        {ON_ENGINE: None},
        {"reason": None},
        {"reason": " "},
        {"reason": "MOCK another reason"},
    ],
    ids=str,
)
def test_a_recheck_gives_the_builds_own_values_and_the_approved_reason(build, change):
    key = next(k for k in sorted(build.before) if not k[1].endswith("_eligible"))
    build.engine[key] += 50
    build.recheck(key, **change)
    said = "the build's rechecks give another value or reason than"
    if None in (change.get("kept_value", 0), change.get(ON_ENGINE, 0)):
        said = f"gives {key[0]} {key[1]} no number for ['{next(iter(change))}']"
    with stops(said):
        driver.verify_upgrade()


@pytest.mark.parametrize("reason", [None, " "])
def test_a_recheck_needs_a_reason_even_where_the_actions_give_none(build, reason):
    key = next(k for k in sorted(build.before) if not k[1].endswith("_eligible"))
    build.engine[key] += 50
    build.recheck(key, reason=reason)
    build.actions["excluded_rechecked"][0]["reason"] = reason
    build.seal()
    with stops("the build's rechecks give another value or reason than"):
        driver.verify_upgrade()


@pytest.mark.parametrize("fault", ["missing", "repeated", "not a number"])
def test_a_reference_file_must_give_every_output_once(build, fault):
    lines = build.outputs.decode().splitlines()
    if fault == "missing":
        lines.pop()
    elif fault == "repeated":
        lines[-1] = lines[-2]
    else:
        cells = lines[-1].split(",")
        cells[lines[0].split(",").index("value")] = "nan"
        lines[-1] = ",".join(cells)
    build.outputs = ("\n".join(lines) + "\n").encode()
    build.seal()
    with stops("outputs one finite value"):
        driver.verify_reference_moves()


def test_the_engines_sweep_must_cover_every_output(build):
    key = a_scored_amount(build)
    value = build.engine.pop(key)
    build.seal()
    with stops("does not cover every output once"):
        driver.verify_reference_moves()
    build.engine["scenario_999", "mock"] = value
    build.references["scenario_999", "mock"] = value
    build.seal()
    with stops("covers other outputs than"):
        driver.verify_reference_moves()


@pytest.mark.parametrize("name", sorted(driver.AUDIT_FILES))
def test_every_audit_file_must_exist_and_be_the_committed_copy(
    build, monkeypatch, name
):
    monkeypatch.setattr(
        driver, "head_blob", lambda path: (REPO / path).read_bytes() + b" "
    )
    with stops("differs from its HEAD commit; commit it"):
        driver.require_audit_files()
    pins = {**driver.AUDIT_SHA256, name: "0" * 64}
    monkeypatch.setattr(driver, "AUDIT_SHA256", pins)
    monkeypatch.setattr(driver, "head_blob", lambda path: (REPO / path).read_bytes())
    with stops("changed during a step"):
        driver.require_audit_files()
    pins[name] = driver.UNSET
    with stops("upgrade isn't built yet: "):
        driver.require_audit_files()


def test_a_missing_audit_script_is_named(build, monkeypatch):
    monkeypatch.setitem(driver.AUDIT_FILES, "narratives", Path("no/such/script.py"))
    with stops("no/such/script.py is missing"):
        driver.load_audit_script("narratives")


@pytest.mark.parametrize(
    "name",
    [
        "builder_sha256",
        "actions_sha256",
        "decisions_sha256",
        "importer_sha256",
        "evidence_sha256",
        "public_text_sha256",
        "readings_sha256",
        "reference_readings_sha256",
        "alternative_values_sha256",
        "list_sha256",
        "base_commit",
    ],
)
def test_a_build_from_other_files_is_refused(build, name):
    build.provenance = {name: "0" * 64}
    build.seal()
    with stops(f"the build's sidecar was made from other files: ['{name}']"):
        driver.require_release_pins()


def test_a_rehearsals_build_cannot_be_released(build, real_release):
    build.provenance = {"rehearsal": True}
    build.seal()
    with stops("the build is a rehearsal's; the release needs its own"):
        driver.require_release_pins()


def test_a_rehearsals_timing_record_cannot_be_released(build, real_release):
    """It is refused with a final build and a publication check that fit."""
    driver.require_release_pins()
    driver.verify_publication_record()
    build.timing = {"rehearsal": True}
    build.seal()
    day = driver.FACTS.snapshot_date
    for check in (
        driver.require_release_pins,
        driver.verify_publication_record,
        lambda: driver.verify_publication_record(checked_on_or_after=day),
    ):
        with stops("sweep_timing.json is a rehearsal's; the release needs its own"):
            check()


@pytest.mark.parametrize(
    "change",
    [
        {"engine": "0.0.1"},
        {"builder_sha256": "0" * 64},
        {"actions_sha256": "0" * 64},
        {"build_sha256": {}},
    ],
)
def test_the_timing_record_must_name_the_committed_build(build, change):
    build.final_build = change
    build.seal()
    with stops("final build is not the committed reference-build/"):
        driver.require_release_pins()


def test_the_sidecar_must_add_one_upgrade_to_the_base_releases(build, monkeypatch):
    message = "the build's sidecar does not add one upgrade"
    good = list(build.earlier)
    for edit in (
        lambda: build.earlier.pop(),
        lambda: build.earlier.append({"engine_version": "MOCK"}),
        lambda: build.revision.update(engine_version="MOCK"),
        lambda: build.revision.update(previous_engine_version="MOCK"),
    ):
        edit()
        build.seal()
        with stops(message):
            driver.verify_base_engine()
        build.earlier = list(good)
        build.revision.update(
            engine_version=driver.RELEASE_ENGINE,
            previous_engine_version=driver.BASE_ENGINE,
        )
    build.seal()
    driver.verify_base_engine()
    with build.path(driver.META_NAME).open("a") as stream:
        stream.write(" ")
    with stops("is off its pin"):
        driver.verify_base_engine()


def test_a_file_changed_since_the_script_started_is_refused(build):
    with build.path(driver.EXCLUSIONS_NAME).open("a") as stream:
        stream.write(" ")
    with stops("does not match its pin"):
        driver.release_exclusion_record()


@pytest.mark.parametrize(
    "edit, message",
    [
        (lambda rows: rows.pop(), "missing: "),
        (lambda rows: rows.append({**rows[-1], "variable": "mock"}), "extra: "),
        (lambda rows: rows[-1].update(frozen_value=1.5), "substituted: "),
        (lambda rows: rows[-1].update(decision="MOCK"), "substituted: "),
        (lambda rows: rows[-1].update(reason_code="MOCK"), "substituted: "),
        (lambda rows: rows[0].update(mock=1), "the board's earlier records changed"),
    ],
)
def test_only_the_approved_drops_pass(build, edit, message):
    """The audit folder's own check decides; its tests break it every way."""
    edit(build.exclusions["exclusions"])
    build.seal()
    with stops(message):
        driver.verify_upgrade()


def test_the_drops_must_number_the_rulings(build, monkeypatch):
    monkeypatch.setattr(driver, "NEW_EXCLUSIONS", driver.NEW_EXCLUSIONS + 1)
    with stops("answers and the rulings"):
        driver.release_exclusion_record()


@pytest.mark.parametrize(
    "edit",
    [
        lambda doc: doc.update(mock=1),
        lambda doc: doc.update(derivation="MOCK"),
        lambda doc: doc.update(derivation=driver.base_exclusion_record()["derivation"]),
    ],
)
def test_the_exclusion_record_changes_only_its_list_and_its_history(build, edit):
    edit(build.exclusions)
    build.seal()
    with stops("record than its list, its approved rule and the end of its derivation"):
        driver.release_exclusion_record()


def test_the_records_rule_is_the_approved_one(build):
    message = "record than its list, its approved rule and the end of its derivation"
    rule = build.rulings["rule"]
    assert driver.release_exclusion_record()["rule"] == rule
    for written in (driver.base_exclusion_record()["rule"], f"{rule} MOCK: more."):
        build.exclusions["rule"] = written
        build.seal()
        with stops(message):
            driver.release_exclusion_record()


@pytest.mark.parametrize("spaces", [" ", "  ", "\n"])
def test_the_base_releases_rule_is_no_rule_for_this_release(build, spaces):
    """It drops an answer that another reading would change, and this release scores
    some of those against several accepted answers."""
    rule = driver.base_exclusion_record()["rule"].replace(" ", spaces)
    build.rulings["rule"] = build.exclusions["rule"] = rule
    build.seal()
    with stops("release scores against several accepted ones"):
        driver.release_exclusion_record()
    with stops("release scores against several accepted ones"):
        driver.verify_upgrade()


@pytest.mark.parametrize("rule", ["no key", None, "", " ", 3, [], "[LEAD: the rule]"])
def test_rulings_with_no_rule_say_what_to_add(build, rule):
    build.rulings["rule"] = rule
    if rule == "no key":
        del build.rulings["rule"]
    build.seal()
    for read in (driver.release_rulings, driver.rescored_outputs):
        with stops(f"{driver.RULINGS_PATH} needs a rule"):
            read()


# --- Outputs this release scores in another way --------------------------------------


@pytest.fixture
def rescored(build):
    """A MOCK build with every kind: a drop back with several answers, one back with
    a corrected reference and one back on its own text, a reference corrected to the
    engine's value, one to the law's and one the law keeps against the engine's, and
    a scored output with several answers."""
    listed, fixed, plain = earlier_amounts(build)[:3]
    engine, law, several, held = scored_amounts(build)[:4]
    build.correct(fixed, build.references[fixed] + 40)
    build.correct(engine, build.references[engine] + 30.5)
    build.correct(law, build.references[law] - 20, gives=build.references[law] + 3)
    build.correct(held, build.references[held], gives=build.references[held] + 60)
    build.accept(listed, several)
    build.bring_back(listed, driver.BY_READINGS)
    build.bring_back(fixed, driver.BY_CORRECTION)
    build.bring_back(plain)
    build.seal()
    return SimpleNamespace(
        build=build,
        listed=listed,
        fixed=fixed,
        plain=plain,
        engine=engine,
        law=law,
        several=several,
        held=held,
    )


def test_every_kind_of_rescored_output_passes(rescored):
    build, references = rescored.build, rescored.build.references
    driver.verify_upgrade()
    assert driver.returned_exclusions().keys() == {
        rescored.listed,
        rescored.fixed,
        rescored.plain,
    }
    assert driver.readings_outputs() == {
        build.open,
        rescored.listed,
        rescored.several,
    }
    # The kept value is a correction, and nothing moves.
    assert driver.corrected_references().keys() == {
        rescored.fixed,
        rescored.engine,
        rescored.law,
        rescored.held,
    }
    assert driver.moved_references() == {
        rescored.fixed: references[rescored.fixed] + 40,
        rescored.engine: references[rescored.engine] + 30.5,
        rescored.law: references[rescored.law] - 20,
    }
    everything = {value for name, value in vars(rescored).items() if name != "build"}
    everything.add(build.open)
    assert driver.rescored_outputs() == everything
    assert driver.rejudged_always() == set(map(driver.output_case, everything))
    assert driver.rejudged_always() <= driver.reworked_cases()
    assert driver.RELEASE_EXCLUSIONS == driver.BASE_EXCLUSIONS
    assert driver.dropped_outputs() == build.dropped()
    record = driver.expected_upgrade_record()
    assert record["accepted_answers_engines"] == {
        "engine_version": driver.RELEASE_ENGINE
    }
    assert record["rescored_cases"] == sorted(driver.rejudged_always())
    assert record["sha256"][driver.READINGS_NAME] == driver.digest(
        build.path(driver.READINGS_NAME)
    )


def test_a_corrected_references_explanation_states_the_new_value(rescored, monkeypatch):
    # The release's own texts are for the release's own references, not for these.
    none = driver.with_spec_defaults({"wording": []})
    monkeypatch.setattr(driver, "load_spec", lambda: none)
    monkeypatch.setattr(driver, "KNOWN_CORRECTIONS", frozenset())
    rows = driver.changed_explanations()
    assert rows.keys() == {rescored.fixed, rescored.engine, rescored.law}
    for key, text in rows.items():
        assert f"${driver.moved_references()[key]:,.2f}" in text
    rescored.build.hand.pop("|".join(rescored.engine))
    rescored.build.seal()
    with stops("the explanation doesn't state"):
        driver.release_explanations()


def test_a_corrected_text_in_the_spec_needs_no_second_text(rescored, monkeypatch):
    """The spec's text is held to the new value, so the audit folder's script takes
    it as it stands, though it names the old value too."""
    key, build = rescored.engine, rescored.build
    old, new = build.references[key], driver.moved_references()[key]
    said = f"The corrected answer is ${new:,.2f}"
    text = f"{said}. MOCK: the answer was ${old:,.2f}."
    item = {
        **dict(zip(driver.KEY, key, strict=True)),
        "old_sha256": driver.text_sha256(explanation(key)),
        "new": text,
        "states": said,
        "reason": "MOCK",
    }
    value = driver.with_spec_defaults({"wording": [item]})
    monkeypatch.setattr(driver, "load_spec", lambda: value)
    monkeypatch.setattr(driver, "KNOWN_CORRECTIONS", frozenset())
    build.hand.pop("|".join(key))
    build.seal()
    assert driver.changed_explanations()[key] == text
    for words, fits in ((text, True), ("MOCK: another text.", False)):
        build.hand["|".join(key)] = {"text": words, "states": said}
        build.seal()
        if fits:
            assert driver.changed_explanations()[key] == text
            continue
        with stops("two texts"):
            driver.release_explanations()


def put_back(case) -> None:
    case.build.exclusions["exclusions"].append(case.build.before[case.plain])


def take_away(case) -> None:
    gone = earlier_amounts(case.build)[3]
    case.build.exclusions["exclusions"].remove(case.build.before[gone])


def ruling(kind: str, name: str, **changes):
    """One of the rulings' items, changed. The build stays as it was."""

    def edit(case) -> None:
        for item in case.build.rulings[kind]:
            if driver.spec_key(item) == getattr(case, name):
                item.update(changes)

    return edit


def without(kind: str, name: str, field: str):
    def edit(case) -> None:
        for item in case.build.rulings[kind]:
            if driver.spec_key(item) == getattr(case, name):
                item.pop(field)

    return edit


def from_base(case, by: float) -> None:
    """A ruling starts from another value than the base release's."""
    ruling("corrected", "engine", old=case.build.references[case.engine] + by)(case)


def a_cent_more(case) -> None:
    """A correction no larger than the engine may make by itself. A ruling can make
    one, but the build has to give it."""
    new = case.build.references[case.engine] + 0.009
    ruling("corrected", "engine", new=new)(case)


def engine_agrees(by: float):
    """A value kept against an engine that gives it to the cent, in its own digits
    where ``by`` is 0."""

    def edit(case) -> None:
        value = case.build.references[case.held]
        value = round(value, 2) + by if by else value
        ruling("corrected", "held", engine_value=value)(case)

    return edit


def the_engines_own(case) -> None:
    """The published value given as the engine's correction of itself."""
    without("corrected", "held", "engine_value")(case)
    ruling("corrected", "held", source=driver.FROM_ENGINE)(case)


def drop_a_corrected(case) -> None:
    item = case.build.drops[0]
    new = item["frozen_value"] + 7
    case.build.correct(driver.spec_key(item), new)


def return_a_scored(case) -> None:
    item = dict(zip(driver.KEY, scored_amounts(case.build)[5], strict=True))
    case.build.rule("returned", {**item, "decision": "MOCK-1", "because": "settled"})


NO_CORRECTION = "without release"
OTHER_REASON = "for another reason than the accepted answers and the corrections give"
RESCORING_FAULTS = {
    "a returned record still there": (put_back, "goes back in the score and is still"),
    "a record nobody returned": (take_away, "left the record and no ruling returns it"),
    "a scored output returned": (return_a_scored, "and the board doesn't drop it"),
    "returned as settled, with answers": (
        ruling("returned", "listed", because=driver.BY_TEXT),
        OTHER_REASON,
    ),
    "returned as settled, corrected": (
        ruling("returned", "fixed", because=driver.BY_TEXT),
        OTHER_REASON,
    ),
    "returned with answers it lacks": (
        ruling("returned", "plain", because=driver.BY_READINGS),
        OTHER_REASON,
    ),
    "returned under no ruling": (
        ruling("returned", "plain", decision="MOCK-9"),
        "returned gives no ruling for",
    ),
    "corrected under no ruling": (
        ruling("corrected", "engine", decision="MOCK-9"),
        "corrected gives no ruling for",
    ),
    "an extra field": (
        ruling("returned", "plain", MOCK=1),
        "returned must be items with",
    ),
    "a missing field": (
        without("corrected", "engine", "basis"),
        "corrected must be items with",
    ),
    "from another value": (lambda case: from_base(case, 1), NO_CORRECTION),
    "within a cent, and not built": (
        a_cent_more,
        "the build doesn't give the corrected references of",
    ),
    "with no run behind it": (
        without("corrected", "law", "with_cents"),
        "corrected must be items with",
    ),
    "with the cause of whole dollars": (
        ruling("corrected", "law", cause=driver.WHOLE_DOLLARS_CAUSE),
        NO_CORRECTION,
    ),
    "kept where the engine agrees": (engine_agrees(0), NO_CORRECTION),
    "kept where the engine agrees to the cent": (engine_agrees(0.003), NO_CORRECTION),
    "kept by the engine": (the_engines_own, "the engine doesn't give what"),
    "kept with no engine value": (
        without("corrected", "held", "engine_value"),
        NO_CORRECTION,
    ),
    "kept with no authority": (
        ruling("corrected", "held", authorities=[]),
        NO_CORRECTION,
    ),
    "from nowhere": (ruling("corrected", "engine", source="MOCK"), NO_CORRECTION),
    "the engine's, with an engine value": (
        ruling("corrected", "engine", engine_value=1.0),
        NO_CORRECTION,
    ),
    "the law's, with no engine value": (
        without("corrected", "law", "engine_value"),
        NO_CORRECTION,
    ),
    "no basis": (ruling("corrected", "law", basis=" "), NO_CORRECTION),
    "no authority": (ruling("corrected", "law", authorities=[]), NO_CORRECTION),
    "an unwritten authority": (
        ruling("corrected", "law", authorities=["[LEAD: the law]"]),
        NO_CORRECTION,
    ),
    "a corrected drop": (drop_a_corrected, "corrects outputs this release drops"),
}


@pytest.mark.parametrize("fault", RESCORING_FAULTS)
def test_a_ruling_that_does_not_fit_the_build_is_refused(rescored, fault):
    edit, message = RESCORING_FAULTS[fault]
    edit(rescored)
    rescored.build.seal()
    with stops(message):
        driver.verify_upgrade()


def test_a_reference_from_whole_dollars_is_neither_corrected_nor_the_laws(build):
    """It moves as its ruling says, and the payload lists it apart. The driver works
    the source out of the amounts, whatever the ruling calls it."""
    whole, law = scored_amounts(build)[3:5]
    for key, more in ((whole, {"whole": True}), (law, {})):
        value = build.references[key]
        build.correct(key, value + 3, gives=value, **more)
    build.seal()
    driver.verify_upgrade()
    assert driver.published_differences() == sorted(
        (
            {
                "scenarioId": key[0],
                "variable": key[1],
                "source": source,
                "basis": "MOCK basis",
            }
            for key, source in ((whole, "whole dollars"), (law, "another reason"))
        ),
        key=lambda item: (item["scenarioId"], item["variable"]),
    )
    assert driver.published_corrections() == []
    rows = build.rulings["corrected"]
    held = {driver.spec_key(row): dict(row) for row in rows}
    engines = held[whole]["engine_on_whole_dollars"]
    for key, change in (
        (whole, {"source": ANOTHER_REASON}),
        (whole, {"source": ANOTHER_REASON, "cause": "mock_cause"}),
        (law, {"source": driver.FROM_WHOLE_DOLLARS}),
        (
            law,
            {
                "source": driver.FROM_WHOLE_DOLLARS,
                "cause": driver.WHOLE_DOLLARS_CAUSE,
            },
        ),
        # The engine has to give it from the whole dollars, to the cent.
        (whole, {"engine_on_whole_dollars": engines + 0.01}),
        (whole, {"with_cents": held[whole]["with_cents"] + 0.01}),
    ):
        for row in rows:
            row.update(held[driver.spec_key(row)])
            row.update(change if driver.spec_key(row) == key else {})
        build.seal()
        with stops(NO_CORRECTION):
            driver.corrected_references()


@pytest.mark.parametrize("cents, kept", [(0.3, False), (1, True), (-1, True)])
def test_a_reference_is_kept_where_the_engine_gives_another_amount(build, cents, kept):
    """A cent apart is another amount, and other digits of one cent aren't."""
    key = scored_amounts(build)[3]
    value = build.references[key]
    build.correct(key, value, gives=round(value, 2) + cents / 100)
    build.seal()
    if not kept:
        with stops(NO_CORRECTION):
            driver.corrected_references()
        return
    driver.verify_upgrade()
    assert driver.corrected_references().keys() == {key}
    assert not driver.moved_references()


@pytest.mark.parametrize("name", ["returned", "corrected"])
@pytest.mark.parametrize("fault", ["another order", "twice"])
def test_a_ruled_list_names_each_output_once_in_order(rescored, name, fault):
    items = rescored.build.rulings[name]
    items[:] = items[::-1] if fault == "another order" else [items[0], *items]
    rescored.build.seal()
    law = frozenset({"engine_value"})
    with stops(f"{name} must be sorted and name each output once"):
        driver.ruled_items(name, frozenset(items[0]) - law, law)


def test_the_driver_counts_the_drops_and_returns_itself(rescored, monkeypatch):
    """With the audit folder's own check silenced, it still refuses."""
    build = rescored.build
    monkeypatch.setattr(
        build.importer,
        "release_drops",
        lambda built, base, facts: [
            item for item in built if driver.spec_key(item) not in build.before
        ],
    )
    held = list(build.exclusions["exclusions"])

    def refused(message, *records):
        build.exclusions["exclusions"] = list(records)
        build.seal()
        with stops(message):
            driver.release_exclusion_record()

    drops = f"the build drops {len(build.drops)} answers and the rulings"
    refused(drops, *held, build.before[rescored.plain])
    refused(drops, *held[1:])
    refused("the build drops 2 answers and the rulings 3", *held[:-1])
    earlier = f"earlier records are not {driver.BASE_RELEASE}'s, less the returned ones"
    refused(earlier, build.before[rescored.plain], *held[1:])
    refused(earlier, held[1], held[0], *held[2:])
    refused(earlier, {**held[0], "reason": "MOCK"}, *held[1:])
    build.exclusions["exclusions"] = held
    build.seal()
    assert driver.release_exclusion_record()["exclusions"] == held
    return_a_scored(rescored)
    build.seal()
    with stops(f"returns outputs {driver.BASE_RELEASE} scores"):
        driver.returned_exclusions()


@pytest.mark.parametrize("name", ["rulings", driver.READINGS_NAME])
def test_the_rulings_and_the_accepted_answers_stay_at_their_pins(build, name):
    """A file edited while a step runs isn't read."""
    path = build.path(name)
    path.write_bytes(path.read_bytes() + b"\n")
    with stops(f"{path.name} does not match its pin"):
        driver.rescored_outputs()


@pytest.mark.parametrize(
    "by, message",
    [
        (0, "sidecar does not list the references it changed"),
        (1, "the build doesn't give the corrected references of"),
    ],
)
def test_a_correction_the_build_does_not_make_is_refused(rescored, by, message):
    build = rescored.build
    build.write_value(rescored.law, build.references[rescored.law] + by)
    build.seal()
    with stops(message):
        driver.verify_reference_moves()


@pytest.mark.parametrize(
    "name, by",
    [
        ("engine", 0.02),
        ("engine", 0.01),
        ("engine", -0.01),
        ("law", 0.01),
        ("law", -23),
        ("held", 0.01),
    ],
)
def test_the_engine_must_give_what_a_correction_says(rescored, name, by):
    """That is the new value where the engine is its source, and another where the
    law is, or where a ruling keeps the published value. Each is held to the cent."""
    rescored.build.engine[getattr(rescored, name)] += by
    rescored.build.seal()
    with stops("the engine doesn't give what "):
        driver.verify_reference_moves()


def test_a_value_that_the_engine_gives_isnt_kept_against_it(rescored):
    build, k = rescored.build, rescored.held
    build.engine[k] = build.references[k]
    build.seal()
    with stops("or not at all, to the engine's own value, which needs no correction"):
        driver.verify_reference_moves()


def test_a_correction_may_round_the_engines_value_to_the_cent(rescored):
    """The engine's own number has more digits than an amount in dollars and cents."""
    key, build = rescored.engine, rescored.build
    item = next(i for i in build.rulings["corrected"] if driver.spec_key(i) == key)
    build.engine[key] = item["engine_with_cents"] = float(to_cents(item["new"]))
    assert build.engine[key] != item["new"]
    build.seal()
    driver.verify_reference_moves()


@pytest.mark.parametrize(
    "change",
    [
        lambda item: item.pop("authorities"),
        lambda item: item.update(previous=1.0),
        lambda item: item.update(basis="MOCK another basis"),
        lambda item: item.update(engine_value=item.pop("engine_value", 0) + 0.001),
    ],
)
@pytest.mark.parametrize("name", ["engine", "law"])
def test_the_sidecar_gives_each_correction_as_ruled(rescored, name, change):
    says = "sidecar does not give the rulings' corrections"
    for item in rescored.build.revision["changed"]:
        if driver.spec_key(item) == getattr(rescored, name):
            change(item)
            if "engine_value" in item and "authorities" not in item:
                # Refused before that, as every reader of the sidecar refuses it.
                says = "an engine_value and no authorities, so no ruling keeps it"
    rescored.build.seal()
    with stops(says):
        driver.verify_reference_moves()


@pytest.mark.parametrize("fault", ["corrected twice", "also the engine's own move"])
def test_the_sidecar_names_a_corrected_reference_once(rescored, fault):
    """Each reader keeps one of two entries, and the paper's count would keep both."""
    changed = rescored.build.revision["changed"]
    item = next(i for i in changed if driver.spec_key(i) == rescored.law)
    stale = {**item, "basis": "MOCK: a stale basis"}
    if fault != "corrected twice":
        stale = {k: v for k, v in item.items() if k in (*driver.KEY, "regenerated")}
    changed.insert(0, stale)
    rescored.build.seal()
    with stops("more than once"):
        driver.verify_reference_moves()


def test_true_is_no_amount_in_the_sidecar(build):
    key = next(
        k
        for k in sorted(build.references)
        if k[1].endswith("_eligible") and k not in build.dropped()
    )
    old = build.references[key]
    build.correct(key, 1 - old, gives=old)
    build.seal()
    driver.verify_reference_moves()
    good = dict(build.revision["changed"][-1])
    for name in ("previous", "regenerated", "engine_value"):
        build.revision["changed"][-1] = {**good, name: bool(good[name])}
        build.seal()
        with stops(f"no number for ['{name}']"):
            driver.verify_reference_moves()


def test_a_reference_keeps_its_last_digits_by_a_ruling(build):
    """The newer engine gives the approved amount to the cent, in other digits, and
    would be published. Without a ruling the build moves it, and with one it stays."""
    key = a_scored_amount(build)
    value = round(build.references[key], 2)
    build.write_value(key, value)
    build.references[key] = value
    driver_base = {**driver.base_reference_values(), key: value}
    build.patch.setattr(driver, "base_reference_values", lambda: driver_base)
    item = build.correct(key, value)
    build.engine[key] = item["engine_with_cents"] = value + 0.004
    build.seal()
    driver.verify_reference_moves()
    assert driver.output_case(key) not in driver.UPGRADED_CASES
    assert driver.published_corrections() == driver.published_differences() == []
    # The engine's own digits need no ruling, and neither does another amount.
    build.engine[key] = item["engine_with_cents"] = value
    build.seal()
    with stops("or not at all, to the engine's own value, which needs no correction"):
        driver.verify_reference_moves()
    build.engine[key] = value + 0.02
    build.seal()
    with stops("the engine doesn't give what "):
        driver.verify_reference_moves()


def test_a_move_of_a_cent_or_less_to_the_engines_value_is_no_correction(build):
    """The importer refuses it too: the build moves such a reference itself."""
    key = a_scored_amount(build)
    old = build.references[key]
    build.correct(key, old + 0.004)
    build.seal()
    with stops("by a cent or less, or not at all, to the engine's own value"):
        driver.verify_reference_moves()
    found = driver.load_audit_script("importer")
    assert not found.moved(key[1], old, old + 0.004)
    # The engine's own value two cents off is one, and so is the same move to an amount
    # that the engine doesn't give.
    for new, more in ((old + 0.02, {}), (old + 0.004, {"gives": old + 3})):
        build.rulings["corrected"], build.revision["changed"] = [], []
        build.correct(key, new, **more)
        build.seal()
        driver.verify_reference_moves()


def test_the_sidecar_gives_a_kept_value_as_ruled(rescored):
    """It names what the engine gives, and calls the value neither gone nor new."""
    key, revision = rescored.held, rescored.build.revision
    item = next(i for i in revision["changed"] if driver.spec_key(i) == key)
    assert item["previous"] == item["regenerated"] == rescored.build.references[key]
    assert driver.output_case(key) not in driver.UPGRADED_CASES
    held = dict(item)
    for changes in ({"engine_value": held["engine_value"] + 0.001}, {"basis": "MOCK"}):
        item.update({**held, **changes})
        rescored.build.seal()
        with stops("sidecar does not give the rulings' corrections"):
            driver.verify_reference_moves()
    # An entry that calls it a move, or none at all, isn't the file's either.
    item.update({**held, "previous": 1.0})
    rescored.build.seal()
    with stops("sidecar does not list the references it changed"):
        driver.verify_reference_moves()
    revision["changed"].remove(item)
    rescored.build.seal()
    with stops("sidecar does not give the rulings' corrections"):
        driver.verify_reference_moves()


def first_row(case) -> None:
    """The record starts from another value than the reference."""
    case.build.accepted["households"][0]["rows"][0]["values"][0] += 1


def a_dropped_answer(case) -> None:
    case.build.accept(driver.spec_key(case.build.drops[0]))


@pytest.mark.parametrize(
    "edit, message",
    [
        (first_row, "the accepted answers don't fit the build's references"),
        (a_dropped_answer, "is in the readings record and dropped"),
        (
            lambda case: case.build.sidecar.update(accepted_readings=None),
            "sidecar has the wrong accepted_readings for its own files",
        ),
        (
            lambda case: case.build.sidecar.update(returned_exclusions=[]),
            "sidecar has the wrong returned_exclusions for its own files",
        ),
        # The publication check recomputes the references alone, so answers from
        # another engine, or from one nobody names, would pass everything else.
        (
            lambda case: case.build.accepted.update(engine=driver.BASE_ENGINE),
            f"worked out with {driver.BASE_ENGINE} and the references come from "
            f"{driver.RELEASE_ENGINE}: run every reading again on that",
        ),
        (
            lambda case: case.build.accepted.pop("engine"),
            "must say, as engine, which engine they were worked out with; it says None",
        ),
    ],
)
def test_accepted_answers_that_do_not_fit_the_build_are_refused(
    rescored, edit, message
):
    edit(rescored)
    rescored.build.seal()
    with stops(message):
        driver.verify_upgrade()


def test_the_sidecar_names_the_accepted_answers_engine(rescored):
    """A sidecar that leaves it out is refused, though the record has it."""
    build = rescored.build
    held = json.loads(build.path(driver.META_NAME).read_text())["revisions"][-1]
    accepted = dict(held["accepted_readings"])
    assert accepted.pop("engine_version") == driver.RELEASE_ENGINE
    build.sidecar["accepted_readings"] = accepted
    build.seal()
    with stops("sidecar has the wrong accepted_readings for its own files"):
        driver.verify_readings()


@pytest.fixture
def two_engines(rescored):
    """MOCK: the accepted answers were worked out with an earlier engine, and every
    reading behind them ran again on the references' own with the same amounts."""
    build = rescored.build
    old, audit = "policyengine-us 0.0.1", driver.REVIEWED_PATH.parent
    build.accepted["engine"] = old
    build.locked = MockLock(build.root / "two", audit, old, driver.RELEASE_ENGINE)
    build.patch.setenv("HOME", str(build.root / "two"))
    # The earlier engine's own sweep: here it gives what this one gives.
    (audit / "verification/lists_first_sweep.csv").write_text(build.grid())

    def seal(**changes):
        build.accepted_raw = json.dumps(build.accepted).encode()
        second_run(build, audit, **changes)

    path = audit / ENGINES_CHECK
    return SimpleNamespace(build=build, seal=seal, path=path)


def test_accepted_answers_of_an_earlier_engine_need_the_run_on_this_one(two_engines):
    """The driver takes both engines from the check's file, and stops without it."""
    two_engines.seal()
    driver.verify_readings()
    driver.verify_lock()
    assert driver.engines_said(driver.accepted_answers_engines()) == (
        "worked out with policyengine-us 0.0.1 and run again on "
        f"{driver.RELEASE_ENGINE.removeprefix(driver.ENGINE_PREFIX)} with the same "
        "results"
    )
    for changes, message in (
        ({"run_again_on": "policyengine-us 0.0.2"}, "run_again_on is"),
        ({"reference_readings_sha256": "0" * 64}, "reference_readings_sha256 is"),
        ({"freeze_sha256": "0" * 64}, "freeze_sha256 is"),
        ({"largest_difference": 0.01}, "it has to be 0"),
        ({"rehearsal": not driver.FACTS.rehearsal}, "says rehearsal"),
    ):
        two_engines.seal(**changes)
        with stops(message):
            driver.verify_readings()
    two_engines.seal()
    two_engines.path.unlink()
    with stops("run every reading again on that"):
        driver.verify_readings()


def test_the_driver_works_the_run_on_this_engine_out_itself(two_engines):
    """A file that fits its form can still leave a reading out, or say that one didn't
    move. The lock and the engines' own results tell."""
    two_engines.seal()
    check = json.loads(two_engines.path.read_text())
    readings = dict(check["readings"]["001"])
    readings.popitem()
    two_engines.seal(readings={"001": readings}, amounts=6)
    two_engines.build.sidecar["accepted_readings"]["run_again"]["readings"] = 2
    two_engines.build.seal()
    driver.verify_readings()
    with stops("it lacks 1 readings that the lists rest on"):
        driver.verify_lock()


def test_the_driver_goes_by_the_lock_that_counts(two_engines, monkeypatch):
    build = two_engines.build
    two_engines.seal()
    driver.verify_lock()
    # The newer engine's sweep in place of the older one's has the same form.
    sweep = driver.LISTS_SWEEP_PATH
    good = sweep.read_text()
    sweep.write_text(good + "\n")
    with stops("isn't policyengine-us 0.0.1's own sweep of the references"):
        driver.verify_lock()
    sweep.unlink()
    with stops("lists_first_sweep.csv is missing: it is policyengine-us 0.0.1's own"):
        driver.verify_lock()
    sweep.write_text(good)
    # A correction names an amount that this sweep doesn't have.
    item = build.rulings["corrected"][0]
    item["engine_with_cents"] += 0.001
    two_engines.seal()
    with stops("gives other amounts than its sweep has"):
        driver.verify_lock()
    item["engine_with_cents"] -= 0.001
    # Nobody outside has read this lock, and this is no rehearsal.
    monkeypatch.setattr(
        driver, "FACTS", dataclasses.replace(driver.FACTS, rehearsal=False)
    )
    build.lock = {"review": None}
    two_engines.seal()
    with stops("locked_lists.json names no outside review of the lock"):
        driver.verify_lock()
    build.lock = {}
    # The manifest has to be there, with the sha256 that the file names.
    two_engines.seal()
    manifest = build.locked.work / "FREEZE.json"
    manifest.write_bytes(manifest.read_bytes() + b" ")
    with stops("another lock counts"):
        driver.verify_lock()


def test_accepted_answers_that_no_lock_names_are_a_rehearsals_only(build, monkeypatch):
    build.locked.record = b"MOCK: other lists"
    build.locked.freeze(table())
    build.locked.lock(first_sweep_sha256=driver.digest(build.path("computed.csv")))
    monkeypatch.setattr(
        driver, "FACTS", dataclasses.replace(driver.FACTS, rehearsal=True)
    )
    driver.verify_lock()
    engines = driver.accepted_answers_engines()
    monkeypatch.setattr(driver, "accepted_answers_engines", lambda: engines)
    monkeypatch.setattr(
        driver, "FACTS", dataclasses.replace(driver.FACTS, rehearsal=False)
    )
    with stops("the lock names 0 files reference_readings.json"):
        driver.verify_lock()


def test_a_whole_dollar_reference_can_have_two_engines(two_engines):
    """The engine behind the accepted answers and the references' own can give the
    household's exact amounts another last digit. The question's whole dollars are still
    all there is between them and the reference."""
    build = two_engines.build
    key = scored_amounts(build)[5]
    value = build.references[key]
    item = build.correct(key, value + 3, gives=value + 0.004, whole=True)
    item.update(with_cents=value, engine_with_cents=value)
    two_engines.seal()
    driver.verify_reference_moves()
    assert (key[0], "whole dollars") in {
        (item["scenarioId"], item["source"]) for item in driver.published_differences()
    }
    # The two engines may be a cent apart, and no more.
    item.update(engine_with_cents=value - 0.01, with_cents=value - 0.01)
    two_engines.seal()
    with stops(NO_CORRECTION):
        driver.corrected_references()


def test_one_engine_has_one_run(rescored):
    """Where one engine gave the references and the accepted answers, its two amounts
    for an output can't differ."""
    build = rescored.build
    key = scored_amounts(build)[5]
    value = build.references[key]
    item = build.correct(key, value + 3, gives=value + 0.004, whole=True)
    build.seal()
    driver.verify_reference_moves()
    item.update(with_cents=value, engine_with_cents=value)
    build.seal()
    with stops("the engine doesn't give what"):
        driver.verify_reference_moves()


def test_the_builds_accepted_answers_are_the_approved_ones(rescored):
    """The built record is the ruled one's bytes."""
    path = rescored.build.path(driver.READINGS_NAME)
    path.write_bytes(path.read_bytes() + b"\n")
    driver.AUDIT_SHA256[driver.READINGS_NAME] = driver.digest(path)
    driver.RELEASE_REFERENCE_SHA256[driver.READINGS_NAME] = driver.digest(path)
    with stops("is not a copy of"):
        driver.verify_readings()


def test_a_first_answer_is_the_reference_to_the_last_digit(build):
    """pandas' fast reader gives three references another last place, and the record
    gives the value that is written and scored."""
    fast = pd.read_csv(io.BytesIO(build.outputs)).set_index(["scenario_id", "variable"])
    key = next(
        key
        for key, value in build.references.items()
        if key not in build.dropped() and fast["value"][key] != value
    )
    build.accept(key)
    build.seal()
    driver.verify_upgrade()
    first = driver.accepted_readings()[-1]["rows"][0]["values"]
    assert first == [build.value(key)] == [build.references[key]]


def test_a_record_of_no_household_stops_the_release(build):
    """The package's reader refuses one, so no step gets as far as writing."""
    build.accepted["households"] = []
    build.seal()
    message = f"{driver.READINGS_NAME}: 'households' must be a nonempty list"
    for read in (
        driver.accepted_readings,
        driver.readings_outputs,
        driver.rescored_outputs,
        driver.verify_readings,
        driver.verify_upgrade,
    ):
        with stops(message):
            read()


def test_the_project_must_pin_the_release_engine(tmp_path):
    engine = f"{driver.ENGINE_PREFIX}9.8.7"

    def pin(project, lock, wanted):
        (tmp_path / "pyproject.toml").write_text(
            f'[project]\ndependencies = ["policyengine-us=={project}"]\n'
        )
        (tmp_path / "uv.lock").write_text(
            f'[[package]]\nname = "policyengine-us"\nversion = "{lock}"\n'
            "[package.metadata]\n"
            f'requires-dist = [{{name="policyengine-us", specifier="=={wanted}"}}]\n'
        )

    pin("9.8.7", "9.8.7", "9.8.7")
    driver.verify_engine_pins(engine, root=tmp_path)
    pin("9.8.6", "9.8.7", "9.8.7")
    with stops("pyproject policyengine-us pin disagrees with installed engine"):
        driver.verify_engine_pins(engine, root=tmp_path)
    for lock, wanted in (("9.8.6", "9.8.7"), ("9.8.7", "9.8.6")):
        pin("9.8.7", lock, wanted)
        with stops("uv.lock policyengine-us pin disagrees with installed engine"):
            driver.verify_engine_pins(engine, root=tmp_path)


def test_only_a_rehearsal_may_keep_the_base_engines_pin(build, monkeypatch):
    asked = []

    def pinned_on_the_base(engine, root=None):
        asked.append(engine)
        if engine != driver.BASE_ENGINE:
            raise SystemExit("MOCK: the project pins the base release's engine")

    monkeypatch.setattr(driver, "verify_engine_pins", pinned_on_the_base)
    for rehearsal in (True, False):
        facts = dataclasses.replace(driver.FACTS, rehearsal=rehearsal)
        monkeypatch.setattr(driver, "FACTS", facts)
        if rehearsal:
            driver.verify_base_engine()
            assert driver.RELEASE_ENGINE not in asked
        else:
            with stops("MOCK: the project pins"):
                driver.verify_base_engine()


def test_the_publication_record_must_match_the_build(build):
    driver.verify_publication_record(checked_on_or_after=driver.FACTS.snapshot_date)
    good = json.loads(build.path("timing").read_text())["publication_check"]
    for named in ("reference_audit/2026-12-20-engine-upgrade/reference-build", None):
        build.check = {"build": named}
        build.seal()
        with stops("run the check again on that folder"):
            driver.verify_publication_record()
    for change, message in (
        ({"scored_differ": ["MOCK"]}, "moves scored outputs ['MOCK']"),
        ({"scored_differ": []}, "has ['scored_differ'] too many"),
        ({"scored_same": 0}, "has ['scored_same'] too many"),
        ({"moves_refused": "MOCK"}, "has ['moves_refused'] too many"),
        ({"result": "MOCK"}, "and it writes"),
        ({"result": None}, "lacks ['result']"),
        ({"engine": "0.0.1"}, "run the check again"),
    ):
        build.check = change
        build.seal()
        with stops(message):
            driver.verify_publication_record()
    build.check = {}
    build.seal()
    for name in LEFT_OVER:
        left = driver.REVIEWED_PATH.parent / name
        left.write_text("{}")
        with stops(f"{name}, and no release may stay on an engine"):
            driver.verify_publication_record()
        left.unlink()
    for change in (
        {"scored_outputs": driver.BASE_SCORED},
        {"build_sha256": {**good["build_sha256"], "builder": "0" * 64}},
        {"build_sha256": {**good["build_sha256"], "computed.csv": "0" * 64}},
        {"build_sha256": {"builder": good["build_sha256"]["builder"]}},
    ):
        build.check = change
        build.seal()
        with stops("the audit's publication record disagrees with"):
            driver.verify_publication_record()
    build.check = {"build_sha256": None}
    build.seal()
    with stops("holds no publication_check record with build hashes"):
        driver.verify_publication_record()


def test_the_publication_check_reads_pypis_newest_on_the_release_day(build):
    day = driver.FACTS.snapshot_date
    message = "does not check the newest policyengine-us on or after"
    for change in (
        {"read_at_utc": "2020-01-01T00:00:00Z"},
        {"read_at_utc": f"{day} 00:00:00"},
        {"newest_at_read": "9999.0.0"},
        {"source": "MOCK"},
    ):
        build.pypi = change
        build.seal()
        driver.verify_publication_record()
        with stops(message):
            driver.verify_publication_record(checked_on_or_after=day)
    build.pypi = {}
    build.seal()
    with stops("no day to hold the publication check to"):
        driver.verify_publication_record(checked_on_or_after="[LEAD: day]")


@pytest.fixture
def newer(build):
    """A newer engine's comparison, on the outputs this release scores."""
    version = driver.RELEASE_ENGINE.removeprefix(driver.ENGINE_PREFIX)
    newest = "9999.0.0"
    path = build.root / "audit/verification/publication_check_9999_0_0.csv"
    rows = []

    def compare():
        """Each output on the newer engine against what this release's gave."""
        rows[:] = [
            "scenario_id,variable,reference_engine,engine,reference_value,value,delta,"
            "same,scored"
        ]
        for (scenario, variable), value in build.engine.items():
            rows.append(
                f"{scenario},{variable},{version},{newest},{value},{value},0,True,"
                f"{(scenario, variable) not in build.dropped()}"
            )

    compare()

    def check(lines=None, **changes):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("\n".join(rows if lines is None else lines) + "\n")
        table = list(csv.DictReader(path.read_text().splitlines()))
        sweep = build.root / "newer.csv"
        sweep.write_text(
            "scenario_id,variable,recomputed\n"
            + "".join(
                f"{r['scenario_id']},{r['variable']},{r['value']}\n" for r in table
            )
        )
        build.check = {
            **dict.fromkeys(COMPARED - {"build", "build_sha256", "scored_outputs"}),
            "engine": newest,
            "result": None,
            **figures(path.read_bytes()),
            "check_computed": str(sweep),
            "check_computed_sha256": driver.digest(sweep),
            "output": str(path),
            "output_sha256": driver.digest(path),
            "check_sweep": {
                "builder_sha256": driver.AUDIT_SHA256["builder"],
                "checked_reform_sha256": driver.AUDIT_SHA256["checked_reform"],
                "engine_install": {
                    "version": newest,
                    "editable": False,
                    "imported_from_package": True,
                    "fresh_bytecode_cache": True,
                    "files_verified": 1,
                },
            },
            **changes,
        }
        build.pypi = {"newest_at_read": newest}
        build.seal()
        return driver.verify_publication_record(
            checked_on_or_after=driver.FACTS.snapshot_date
        )

    return SimpleNamespace(check=check, rows=rows, compare=compare)


def test_a_newer_engine_is_compared_with_what_this_releases_engine_gave(
    newer, rescored
):
    """A reference corrected to the law's value isn't what either engine gives."""
    newer.compare()
    assert newer.check()["scored_same"] == driver.RELEASE_SCORED
    build, key = rescored.build, rescored.law
    at = next(i for i, r in enumerate(newer.rows) if r.startswith(",".join(key) + ","))
    cells = newer.rows[at].split(",")
    cells[4] = cells[5] = str(build.references[key] - 20)
    newer.rows[at] = ",".join(cells)
    with stops("the audit's publication record disagrees with"):
        newer.check()


def test_a_newer_engine_must_give_every_scored_answer_the_same_value(newer):
    """The comparison covers this release's scored outputs, not the base's."""
    assert newer.check()["scored_same"] == driver.RELEASE_SCORED
    message = "the audit's publication record disagrees with"
    scored = next(i for i, r in enumerate(newer.rows) if r.endswith("True,True"))
    dropped = next(i for i, r in enumerate(newer.rows) if r.endswith("True,False"))
    cells = newer.rows[scored].split(",")
    moved = [*cells[:5], str(float(cells[4]) + 1), "1.0", "False", "True"]
    as_base = [r.removesuffix(",False") + ",True" for r in newer.rows[1:]]
    with stops("moves scored outputs ["):
        newer.check([*newer.rows[:scored], ",".join(moved), *newer.rows[scored + 1 :]])
    for lines in (
        newer.rows[:-1],
        [*newer.rows[:-1], newer.rows[1]],
        [r.replace(",True,True", ",True,False") for r in newer.rows],
        [newer.rows[0], *as_base],
    ):
        with stops(message):
            newer.check(lines)
    # A drop that moved is no less a move where the table starts from the new value too:
    # its summary fits, and only the build's own sweep tells.
    cells = newer.rows[dropped].split(",")
    gone = str(float(cells[4]) + 1)
    lines = [*newer.rows[:dropped], ",".join([*cells[:4], gone, gone, *cells[6:]])]
    with stops(message):
        newer.check([*lines, *newer.rows[dropped + 1 :]])
    # What a drop gives doesn't count, however little it moves.
    cells = newer.rows[dropped].split(",")
    before = float(cells[4])
    after = before + max(abs(before), 1.0) * 1e-15
    assert 0 < after - before < 1e-9
    moved = [*cells[:5], repr(after), repr(after - before), "False", "False"]
    lines = [*newer.rows[:dropped], ",".join(moved), *newer.rows[dropped + 1 :]]
    found = newer.check(lines)
    assert (found["same"], len(found["excluded_differ"])) == (
        driver.BASE_OUTPUTS - 1,
        1,
    )
    # A record that keeps it quiet doesn't pass, nor one of another sweep.
    with stops("doesn't fit its table, in ['excluded_differ']"):
        newer.check(lines, excluded_differ=[])
    with stops("isn't the sweep that the check read"):
        newer.check(lines, check_computed_sha256="0" * 64)
    for changes, why in (
        ({"scored_differ": ["MOCK"]}, "moves scored outputs ['MOCK']"),
        ({"scored_differ": None}, "scored outputs the same value"),
        ({"scored_same": 1}, "gives 1 of"),
        ({"moves": {}}, "has ['moves'] too many"),
    ):
        with stops(why):
            newer.check(**changes)
    for changes in (
        {"scored_same": driver.BASE_SCORED, "scored_outputs": driver.BASE_SCORED},
        {"outputs": 1},
        {"same": 1},
    ):
        with stops("the publication check's record doesn't fit its table"):
            newer.check(**changes)
    with stops(message):
        newer.check(check_sweep=None)
    with stops("isn't the check's table"):
        newer.check(output_sha256="0" * 64)
    # The committed table is the one at the place that the check writes to.
    with stops("as its table, and it writes"):
        newer.check(output="reference_audit/elsewhere.csv")


def test_the_sweep_that_a_movement_starts_from_has_each_output_once(newer, build):
    """The builder writes it so. One with another set of outputs shows nothing."""
    same = newer.check()["same"]
    table = build.root / "audit/verification/publication_check_9999_0_0.csv"
    sweep = build.path("computed.csv")

    def holds() -> bool:
        return driver._verify_newer_engine_comparison_csv(
            table, sweep.parent, "9999.0.0", same
        )

    assert holds()
    text = sweep.read_text()
    last = text.splitlines()[-1] + "\n"
    for other in (text + last, text.removesuffix(last)):
        sweep.write_text(other)
        assert not holds()


@pytest.mark.parametrize("script", ["builder", "checked_reform"])
@pytest.mark.parametrize("fault", ["missing", "stale"])
def test_a_newer_engine_ran_this_releases_scripts(newer, script, fault):
    """The check's own sweep names the builder and the script that guards the engine's
    parameters."""
    sweep = dict(newer.check()["check_sweep"])
    if fault == "missing":
        del sweep[f"{script}_sha256"]
    else:
        sweep[f"{script}_sha256"] = "0" * 64
    with stops("the audit's publication record disagrees with"):
        newer.check(check_sweep=sweep)


def test_a_newer_engines_comparison_is_committed(newer, monkeypatch):
    newer.check()
    path = json.loads((driver.ROOT / driver.SWEEP_TIMING_PATH).read_text())
    path = path["publication_check"]["output"]
    committed = driver.head_blob
    monkeypatch.setattr(
        driver, "head_blob", lambda p: b"MOCK" if p == path else committed(p)
    )
    with stops(f"{path} differs from its HEAD commit; commit it"):
        driver.verify_publication_record()


# --- Corrected reference explanations ------------------------------------------------


def explanation(key: tuple[str, str]) -> str:
    text = base_blob(driver.REFERENCE_EXPLANATIONS).decode()
    return next(
        row["explanation"]
        for row in csv.DictReader(io.StringIO(text))
        if driver.spec_key(row) == key
    )


@pytest.fixture
def wording(build, monkeypatch):
    """A MOCK correction of one published explanation."""
    key = a_scored_amount(build)
    old = explanation(key)
    answer = f"The answer is ${driver.base_reference_values()[key]:,.2f}"
    item = {
        **dict(zip(driver.KEY, key, strict=True)),
        "old_sha256": driver.text_sha256(old),
        "new": f"{answer}. MOCK: a step gives $1.23.",
        "states": answer,
        "reason": "MOCK reason",
    }
    value = driver.with_spec_defaults({"wording": [item]})
    monkeypatch.setattr(driver, "load_spec", lambda: value)
    monkeypatch.setattr(driver, "KNOWN_CORRECTIONS", frozenset(), raising=False)
    return SimpleNamespace(key=key, old=old, item=item, spec=value)


@pytest.mark.parametrize("rehearsal", [True, False])
def test_the_two_known_corrections_are_required(monkeypatch, rehearsal):
    """The spec lists both, and a release or a rehearsal without one stops."""
    facts = dataclasses.replace(driver.FACTS, rehearsal=rehearsal)
    monkeypatch.setattr(driver, "FACTS", facts)
    known = [
        "1b1643a7aeaed832a20cdfc9c172e7e2e97cd7bc2cf83f9ce24d87ebbc4bf9e8",
        "d8b7a41f3c2a092c6f9872dfbe3cc84ec9c9381b5f4b4baa88fd339ac7d2390c",
    ]
    items = [
        {
            **item,
            "new": "MOCK: a corrected text.",
            "states": 1 if item["variable"].endswith("_eligible") else "MOCK",
        }
        for item in spec()["wording"]
        if item["old_sha256"] in known
    ]
    assert sorted(item["old_sha256"] for item in items) == known
    driver.corrected_explanations({"wording": items})
    for value, missing in (
        (driver.with_spec_defaults({}), known),
        ({"wording": []}, known),
        ({"wording": items[:1]}, [items[1]["old_sha256"]]),
        ({"wording": items[1:]}, [items[0]["old_sha256"]]),
    ):
        with stops(f"wording replaces no text with these sha256s: {missing}"):
            driver.corrected_explanations(value)


def test_a_correction_changes_one_explanation_and_reopens_its_case(wording):
    before = driver.explanation_rows(base_blob(driver.REFERENCE_EXPLANATIONS))
    after = driver.explanation_rows(driver.release_explanations())
    assert {key for key in after if before[key] != after[key]} == {wording.key}
    assert driver.changed_explanations() == {wording.key: wording.item["new"]}
    always = driver.rejudged_always()
    assert driver.output_case(wording.key) not in always
    assert driver.reworked_cases() == {driver.output_case(wording.key)} | always
    assert driver.expected_upgrade_record()["corrected_explanations"] == [
        driver.output_case(wording.key)
    ]


def test_with_no_correction_the_explanations_keep_their_bytes(wording):
    wording.spec["wording"] = []
    assert driver.release_explanations() == base_blob(driver.REFERENCE_EXPLANATIONS)
    assert driver.changed_explanations() == {}


@pytest.mark.parametrize(
    "change, message",
    [
        ({"old_sha256": "0" * 64}, "replaces a text the base release doesn't hold"),
        ({"old_sha256": "MOCK"}, "needs the old text's sha256 and a reason"),
        ({"reason": " "}, "needs the old text's sha256 and a reason"),
        ({"new": "MOCK: no figure."}, "doesn't state the reference"),
        ({"states": "MOCK: a step gives $1.23"}, "doesn't state the reference"),
        ({"states": "MOCK"}, "doesn't state the reference"),
        ({"states": None}, "the text's own words for its answer on an amount"),
        ({"states": 1}, "the text's own words for its answer on an amount"),
        ({"scenario_id": "scenario_999"}, "names outputs with no explanation"),
        ({"extra": 1}, "wording must be items with"),
    ],
)
def test_a_correction_that_does_not_fit_is_refused(wording, change, message):
    wording.item.update(change)
    clear_caches()
    with stops(message):
        driver.release_explanations()


def test_an_amounts_text_has_to_open_with_the_reference(wording):
    """The right words are in each of these texts, after another answer or before more
    figures."""
    said = wording.item["states"]
    for new in (
        f"MOCK: a step gives $1.23. {said}.",
        f"The answer is $1.23. {said}.",
        f"{said}0. A MOCK text.",
        f"{said} million. A MOCK text.",
        f"{said}, which is wrong. A MOCK text.",
    ):
        wording.item["new"] = new
        clear_caches()
        with stops("doesn't state the reference"):
            driver.release_explanations()


def test_a_yes_or_no_text_says_which_side_it_takes(wording):
    """The item says which side its text takes, and so does the text's opening
    sentence. Both have to be the reference's."""
    key = next(
        k
        for k, v in driver.base_reference_values().items()
        if v == 1.0 and k[1].endswith("_eligible")
    )
    old = explanation(key)
    item = {
        **dict(zip(driver.KEY, key, strict=True)),
        "old_sha256": driver.text_sha256(old),
        "new": "The answer is yes. MOCK: a corrected sentence.",
        "reason": "MOCK reason",
    }
    for side, message in (
        ({}, "needs 'states': 0 or 1 on a yes/no output"),
        ({"states": None}, "needs 'states': 0 or 1 on a yes/no output"),
        ({"states": True}, "needs 'states': 0 or 1 on a yes/no output"),
        ({"states": 0}, "doesn't state the reference"),
        (
            {"states": 1, "new": "The answer is no. A MOCK text."},
            "doesn't state the reference",
        ),
        (
            {"states": 1, "new": "MOCK: the child is ineligible."},
            "doesn't state the reference",
        ),
    ):
        wording.spec["wording"] = [{**item, **side}]
        clear_caches()
        with stops(message):
            driver.release_explanations()
    wording.spec["wording"] = [{**item, "states": 1}]
    clear_caches()
    driver.release_explanations()
    assert driver.changed_explanations() == {key: item["new"]}
    wording.spec["wording"] = [{**item, "states": "is eligible"}]
    with stops("needs 'states': 0 or 1 on a yes/no output"):
        driver.corrected_explanations()


def test_a_correction_that_changes_only_the_spacing_is_refused(wording):
    wording.item["new"] = wording.old.replace(" ", "  ", 1) + " "
    with stops("changes only the spacing"):
        driver.release_explanations()


@pytest.mark.parametrize("hand", [None, "same", "other"])
def test_a_corrected_output_the_engine_also_moved_states_the_new_value(
    wording, monkeypatch, tmp_path, hand
):
    """The engine moves the output by under a cent, but the cents it prints change. The
    spec names the published text and its new text states the new value."""
    base = driver.base_reference_values()[wording.key]
    cents = round(base, 2)
    value = cents + 0.006 if base >= cents else cents - 0.006
    name = "|".join(wording.key)
    change = {**dict(zip(driver.KEY, wording.key, strict=True)), "regenerated": value}
    monkeypatch.setitem(driver.BUILT_REVISION, "changed", [change])
    wording.item["states"] = f"The corrected answer is ${value:,.2f}"
    wording.item["new"] = f"{wording.item['states']}. A MOCK text."
    given = {
        None: {},
        "same": {name: wording.item["new"]},
        "other": {name: f"MOCK: another text, ${value:,.2f}."},
    }[hand]
    traces, narratives = tmp_path / "traces.json", tmp_path / "narratives.json"
    traces.write_text(json.dumps({name: {"trace": "MOCK trace"}}))
    narratives.write_text(json.dumps(given))
    monkeypatch.setitem(driver.AUDIT_FILES, "reference_traces.json", traces)
    monkeypatch.setattr(driver, "HAND_NARRATIVES_PATH", narratives)
    clear_caches()
    pins = (hand or "none",)
    if hand == "other":
        with stops("two texts"):
            driver._release_explanations(pins)
        return
    rows = {
        driver.spec_key(row): row
        for row in csv.DictReader(
            io.StringIO(driver._release_explanations(pins).decode())
        )
    }
    row = rows[wording.key]
    assert row["explanation"] == wording.item["new"]
    assert float(row["reference_value"]) == value
    if hand is None:
        wording.item["states"] = f"The corrected answer is ${base:,.2f}"
        wording.item["new"] = f"{wording.item['states']}. A MOCK text."
        clear_caches()
        with stops("doesn't state the reference"):
            driver._release_explanations(("stale",))


def test_a_correction_must_change_the_text_and_be_listed_once(wording):
    wording.spec["wording"] = [wording.item, dict(wording.item)]
    with stops("wording names an output more than once"):
        driver.corrected_explanations()
    wording.spec["wording"] = [{**wording.item, "new": wording.old}]
    with stops("changes nothing"):
        driver.corrected_explanations()


def test_an_explanations_file_that_repeats_the_output_is_refused(wording):
    text = base_blob(driver.REFERENCE_EXPLANATIONS).decode()
    narratives = driver.load_audit_script("narratives")
    _, body = narratives.parse_rows(text)
    row = next(raw for fields, raw in body if (fields[1], fields[2]) == wording.key)
    with stops("the explanations list"):
        driver.correct_explanations(text + row, {wording.key: wording.item})


@pytest.mark.parametrize("new", ["[LEAD: the text]", "", "  ", None])
def test_a_text_still_to_be_written_stops_a_release(wording, monkeypatch, new):
    wording.item["new"] = new
    for rehearsal in (True, False):
        facts = dataclasses.replace(driver.FACTS, rehearsal=rehearsal)
        monkeypatch.setattr(driver, "FACTS", facts)
        if rehearsal:
            assert driver.corrected_explanations() == {}
        else:
            with stops("wording has no text yet for"):
                driver.corrected_explanations()


MARKED = {
    "rulings.engine": lambda s: s["rulings"].update(engine="[LEAD: the ruling]"),
    "a key in rulings": lambda s: s["rulings"].update({"STAND-IN": "MOCK"}),
    "runs.sonnet.sources.mock": lambda s: s["runs"]["sonnet"].update(
        sources={"mock": "STAND-IN: made up"}
    ),
    f"caps.{CAP}.sources.mock": lambda s: s["caps"][CAP].update(
        sources={"mock": "from the log, STAND-IN"}
    ),
    "wording[0].reason": lambda s: s.update(wording=[{"reason": "STAND-IN: why"}]),
}


@pytest.fixture
def unmarked(committed, monkeypatch):
    """The spec with every text written, as the file and as HEAD's copy of it."""
    held = json.loads(
        re.sub(r"STAND-IN|\[LEAD: ", "MOCK ", (REPO / driver.SPEC_PATH).read_text())
    )

    def release(rehearsal, mark=None):
        facts = dataclasses.replace(driver.FACTS, rehearsal=rehearsal)
        monkeypatch.setattr(driver, "FACTS", facts)
        value = copy.deepcopy(held)
        if mark is not None:
            MARKED[mark](value)
        record = passing_record()
        for slug, block in value["runs"].items():
            record["runs"][slug]["spec_block_sha256"] = gates.block_sha256(block)
        committed(record, pins_for(record), value)
        return value

    return release


@pytest.mark.parametrize("mark", MARKED)
def test_made_up_text_in_the_spec_stops_a_release(unmarked, mark):
    """A rehearsal's spec is full of it. In a release no reader of the spec takes a
    mark, in a key or a value, whatever else has been filled in."""
    for rehearsal in (True, False):
        value = unmarked(rehearsal)
        assert driver.load_spec() == value
        driver.committed_run_gates()
    value = unmarked(True, mark)
    assert driver.load_spec() == value
    driver.committed_run_gates()
    unmarked(False, mark)
    for read in (driver.load_spec, driver.committed_run_gates):
        with stops(
            f"{driver.SPEC_PATH}: 1 place still holds stand-in or placeholder "
            f"text: {mark}"
        ):
            read()


def test_hand_written_narratives_must_be_committed(build, monkeypatch):
    driver.HAND_NARRATIVES_PATH.write_text('{"MOCK": 1}')
    monkeypatch.setattr(driver, "head_blob", lambda path: b"other")
    with stops("hand_corrected_narratives.json differs from its HEAD commit"):
        driver.release_explanations()


@pytest.mark.parametrize("mark", ["[LEAD: the text]", "STAND-IN"])
def test_no_hand_written_narrative_is_still_to_be_written(wording, real_release, mark):
    hand = json.dumps({"scenario_951 mock_amount": f"MOCK {mark}"})
    driver.HAND_NARRATIVES_PATH.write_text(hand)
    clear_caches()
    with stops("hand_corrected_narratives.json: 1 place still holds stand-in or"):
        driver.release_explanations()


def test_the_historical_text_is_the_one_the_spec_names():
    """Each correction names a text the base release published."""
    for item in spec()["wording"]:
        assert item["old_sha256"] == driver.text_sha256(
            explanation(driver.spec_key(item))
        )


# --- What this release decides --------------------------------------------------------


@pytest.mark.parametrize(
    "value, message",
    [
        ([], "is not a JSON object"),
        ({"release_tag": "MOCK"}, "holds keys this release does not read"),
        ({"base_sha256": "MOCK"}, "holds keys this release does not read"),
        ({"snapshot_date": "MOCK"}, "holds keys this release does not read"),
        ({"proposals": []}, "holds keys this release does not read"),
        ({"wording": {}}, "must be lists"),
        ({"resolutions": None}, "must be lists"),
        ({"ruled_exclusions": "other.json"}, "takes its drops from 'other.json'"),
    ],
)
def test_the_spec_holds_only_what_the_release_reads(
    tmp_path, monkeypatch, value, message
):
    path = tmp_path / "spec.json"
    path.write_text(json.dumps(value))
    monkeypatch.setattr(driver, "SPEC_PATH", path)
    with stops(message):
        driver.load_spec()


SPEC_DEFAULTS = {
    "ruled_exclusions": str(driver.RULINGS_PATH),
    "restated_adjudications": [],
    "triage_adjudications": [],
    "wording": [],
    "resolutions": [],
}


@pytest.mark.parametrize("left_out", [*SPEC_DEFAULTS, None])
def test_a_field_the_spec_leaves_out_reads_as_its_default(
    tmp_path, monkeypatch, left_out
):
    """One field at a time, then all of them. No reader needs a default of its own."""
    path = tmp_path / "spec.json"
    kept = {k: v for k, v in SPEC_DEFAULTS.items() if left_out not in (k, None)}
    path.write_text(json.dumps({**kept, "note": "MOCK"}))
    monkeypatch.setattr(driver, "SPEC_PATH", path)
    value = driver.load_spec()
    assert value == {**SPEC_DEFAULTS, "note": "MOCK"}
    assert driver.triage_items(value) == []
    assert driver.resolution_items(value) == {}
    value["wording"].append("MOCK")
    assert driver.load_spec()["wording"] == []


def test_the_committed_spec_loads():
    value = driver.load_spec()
    assert set(value) <= driver.SPEC_KEYS
    assert all(isinstance(value[name], list) for name in driver.SPEC_LISTS)
    assert driver.triage_items(value) or value["triage_adjudications"] == []


def test_run_blocks_must_be_the_two_new_models():
    value = spec()
    del value["runs"]["sonnet"]
    with stops("must hold one run block for each of ['opus', 'sonnet']"):
        driver.run_paths(value)


TRIAGE_FAULTS = {
    "a missing field": (
        lambda s: s["triage_adjudications"][0].pop("reasoning"),
        "triage_adjudications must be items with",
    ),
    "not a list": (
        lambda s: s.update(triage_adjudications={}),
        "triage_adjudications must be items with",
    ),
    "twice": (
        lambda s: s["triage_adjudications"].append(dict(TRIAGE_ITEM)),
        "a triage decision is listed twice",
    ),
    "a drop": (
        lambda s: s["triage_adjudications"][0].update(
            reference_verdict="engine_defect"
        ),
        "an exclusion is ruled",
    ),
    "no basis": (
        lambda s: s["triage_adjudications"][0].update(reference_basis=" "),
        "an exclusion is ruled",
    ),
    "no wave": (
        lambda s: s.update(triage_decided_on=None),
        "names no triage_decided_on",
    ),
    "another day": (
        lambda s: s["triage_adjudications"][0].update(adjudicated_on="2027-03-09"),
        "a triage decision is dated by this release's wave",
    ),
}


@pytest.mark.parametrize("fault", sorted(TRIAGE_FAULTS))
def test_a_malformed_triage_decision_is_refused(fault):
    edit, message = TRIAGE_FAULTS[fault]
    value = triage_spec()
    edit(value)
    with stops(message):
        driver.triage_items(value)


def test_a_triage_decision_must_answer_its_verdict(tmp_path, monkeypatch):
    """An affirmation needs a flag; a decision without one needs an open class."""
    case = mock_case(tmp_path / "cases")
    settles = {**TRIAGE_ITEM, "reference_verdict": None, "reference_basis": None}
    with stops("affirms the reference exactly when the case's verdict flags it"):
        driver.triage_entry(settles, case)

    def rewrite(**changes):
        verdict = {**json.loads((case / "verdict.json").read_text()), **changes}
        driver.write_json(case / "verdict.json", verdict)
        meta = json.loads((case / "verdict.meta.json").read_text())
        meta["verdict_sha256"] = driver.digest(case / "verdict.json")
        driver.write_json(case / "verdict.meta.json", meta)

    rewrite(reference_suspect=False)
    with stops("affirms the reference exactly when the case's verdict flags it"):
        driver.triage_entry(TRIAGE_ITEM, case)
    with stops("the verdict leaves triage nothing to decide"):
        driver.triage_entry(settles, case)
    rewrite(case_failure_source="prompt_ambiguity")
    entry = driver.triage_entry(settles, case)
    assert "reference_verdict" not in entry and not entry["judge_reference_suspect"]
    monkeypatch.setattr(driver, "TRIAGE_FIELDS", tuple(reversed(driver.TRIAGE_FIELDS)))
    rewrite(reference_suspect=True)
    with stops("triage entry fields out of order"):
        driver.triage_entry(TRIAGE_ITEM, case)


def test_a_triage_decision_cannot_replace_a_recorded_one():
    record = driver.base_adjudication_record()
    recorded = record["adjudications"][0]
    item = {**TRIAGE_ITEM, **{name: recorded[name] for name in driver.KEY}}
    with stops("a triage decision on a case that already has a decision"):
        driver.triage_adjudications(record, Path("cases"), [item])


def test_triage_decisions_share_one_day():
    items = [dict(TRIAGE_ITEM), {**TRIAGE_ITEM, "adjudicated_on": "2027-03-09"}]
    with stops("the triage decisions name several days"):
        driver.decision_wave(items)


# A drop's record, for each reason, and the verdict a judge gave its case.
MOCK_DROPS = {
    "reference_depends_on_unlisted_input": {
        "unlisted_input": "whether the MOCK input holds",
        "alternative_reading": "The MOCK input holds.",
    },
    "reference_engine_defect": {
        "root_cause": "MOCK: a skipped step",
        "defect": "The MOCK engine skips a step",
        "law": "MOCK law, section 1",
        "upstream": "MOCK",
        "alternative_reading": "The step applies.",
    },
    "reference_law_published_after_freeze": {
        "root_cause": "MOCK: a later notice",
        "law": "MOCK law, section 2",
        "published": "MOCK notice of a later day",
        "alternative_reading": "The MOCK notice governs",
    },
}
DROP_DAY = "2027-02-10"


def mock_drop(code: str, scenario="scenario_951", variable="mock_amount") -> dict:
    return {
        "scenario_id": scenario,
        "variable": variable,
        "reason_code": code,
        "decision": "MOCK-1",
        "decided_by": "developer",
        "decided_on": DROP_DAY,
        "frozen_value": 1200.5,
        "alternative_value": 0.5,
        "engine_version": driver.BASE_ENGINE,
        **MOCK_DROPS[code],
    }


@pytest.mark.parametrize(
    "code, verdict, basis, says",
    [
        (
            "reference_depends_on_unlisted_input",
            "unlisted_input",
            "whether the MOCK input holds",
            "leaves whether the MOCK input holds unsettled",
        ),
        (
            "reference_engine_defect",
            "engine_defect",
            "MOCK law, section 1",
            "The MOCK engine skips a step. The reference is 1,200.50; the corrected",
        ),
        (
            "reference_law_published_after_freeze",
            "later_law",
            "MOCK notice of a later day",
            "was published after the reference freeze. The reference is 1,200.50",
        ),
    ],
)
def test_a_judged_drop_gets_an_adjudication_for_its_reason(
    tmp_path, code, verdict, basis, says
):
    from policybench.adjudications import parse_adjudications

    case = mock_case(tmp_path, "us__scenario_951__mock_amount")
    entry = driver.exclusion_entry(mock_drop(code), case, DROP_DAY)
    parse_adjudications({"adjudications": [entry]}, "MOCK")
    assert entry["excluded_from_scoring"] is True
    assert entry["reference_verdict"] == verdict
    assert entry["reference_basis"] == basis
    assert entry["adjudicated_on"] == DROP_DAY
    assert says in entry["reasoning"]


def test_a_drop_without_a_ruling_or_a_dated_verdict_is_refused(tmp_path):
    case = mock_case(tmp_path, "us__scenario_951__mock_amount")
    record = mock_drop("reference_engine_defect")
    for change in ({"decision": ""}, {"decided_by": "MOCK"}):
        with stops("missing ruling or verdict day"):
            driver.exclusion_entry({**record, **change}, case, DROP_DAY)
    meta = json.loads((case / "verdict.meta.json").read_text())
    driver.write_json(case / "verdict.meta.json", {**meta, "judged_at_utc": "MOCK"})
    with stops("missing ruling or verdict day"):
        driver.exclusion_entry(record, case, DROP_DAY)


def test_a_drop_keeps_the_decision_it_replaces_whole(tmp_path):
    case = mock_case(tmp_path, "us__scenario_951__mock_amount")
    record = mock_drop("reference_engine_defect")
    previous = {
        "country": "us",
        "scenario_id": "scenario_951",
        "variable": "mock_amount",
        "judge_model": driver.JUDGE_MODEL,
        "judge_failure_source": "llm_error",
        "judge_failure_subtype": "thresholds_rates",
        "judge_reference_suspect": True,
        "judged_on_utc": "2027-03-02",
        "reasoning": "MOCK: the earlier decision.",
    }
    entry = driver.exclusion_entry(record, case, DROP_DAY, previous, dict(previous))
    assert entry["previous_adjudication"] == previous
    with stops("cannot replace an excluded decision"):
        driver.exclusion_entry(
            record, case, DROP_DAY, {**previous, "excluded_from_scoring": True}, {}
        )
    for change in (
        {"judge_model": "MOCK"},
        {"judge_failure_subtype": "MOCK"},
        {"judged_on_utc": "2027-03-01"},
        {"judge_reference_suspect": False},
    ):
        with stops("restatement does not name the current verdict"):
            driver.exclusion_entry(
                record, case, DROP_DAY, previous, {**previous, **change}
            )


@pytest.fixture
def ruled(tmp_path, monkeypatch):
    """A MOCK audit with one ruled drop on a case the base release decided, one
    on a new case, one nobody missed, and an earlier drop missed for the first
    time."""
    record = driver.base_adjudication_record()
    replaced = next(
        entry
        for entry in base_entries()
        if not entry.get("excluded_from_scoring")
        and not entry.get("judge_reference_suspect_source")
        and entry["judge_model"] == driver.JUDGE_MODEL
    )
    first = record["exclusion_decisions"][0]
    code = "reference_engine_defect"
    drops = [
        mock_drop(code, replaced["scenario_id"], replaced["variable"]),
        mock_drop(code),
        mock_drop(code, "scenario_952"),
    ]
    cases = tmp_path / "audit/cases"
    names = [
        driver.case_id(replaced),
        "us__scenario_951__mock_amount",
        driver.output_case(driver.spec_key(first)),
    ]
    for name in names:
        mock_case(cases, name)
    named = replaced.get("judge_rejudged_on") or replaced["judged_on_utc"]
    case = cases / names[0]
    verdict = {
        **json.loads((case / "verdict.json").read_text()),
        "case_failure_source": replaced["judge_failure_source"],
        "case_failure_subtype": replaced["judge_failure_subtype"],
        "reference_suspect": bool(replaced.get("judge_reference_suspect")),
    }
    driver.write_json(case / "verdict.json", verdict)
    meta = json.loads((case / "verdict.meta.json").read_text())
    meta["judged_at_utc"] = f"{named}T09:00:00+00:00"
    meta["verdict_sha256"] = driver.digest(case / "verdict.json")
    driver.write_json(case / "verdict.meta.json", meta)
    (tmp_path / "audit/cases.jsonl").write_text(
        "".join(
            json.dumps({"case_id": name, "parse_failure_only": False}) + "\n"
            for name in names
        )
    )
    value = driver.with_spec_defaults(
        {
            "ruled_decided_on": DROP_DAY,
            "ruled_adjudications_written_on": "2027-03-05",
            "restated_adjudications": [{k: replaced[k] for k in driver.KEY}],
        }
    )
    rescore(monkeypatch)
    monkeypatch.setattr(driver, "ruled_exclusions", lambda: drops)
    monkeypatch.setattr(driver, "load_spec", lambda: value)
    base = {driver.case_id(entry): entry for entry in base_entries()}
    return SimpleNamespace(
        base=base,
        cases=cases,
        drops=drops,
        first=first,
        names=names,
        replaced=replaced,
        spec=value,
        entries=lambda: driver.expected_exclusion_entries(base, dict(base), cases),
    )


def test_each_judged_drop_gets_one_decision(ruled):
    entries = ruled.entries()
    assert sorted(entries) == sorted(ruled.names)
    old, new, first = (entries[name] for name in ruled.names)
    assert old["previous_adjudication"] == ruled.replaced
    assert "previous_adjudication" not in new and new["adjudicated_on"] == DROP_DAY
    # A drop some model misses at last keeps its decision and its day.
    assert first["previous_exclusion_decision"] == ruled.first
    assert first["adjudicated_on"] == ruled.first["decided_on"]
    assert first["decision"] == ruled.first["decision"]


@pytest.mark.parametrize("listed", [[], [{"scenario_id": "x", "variable": "y"}]])
def test_a_drop_that_replaces_a_decision_must_be_named(ruled, listed):
    ruled.spec["restated_adjudications"] = listed
    with stops("must name the drops that replace a recorded decision"):
        ruled.entries()


def test_an_earlier_drop_must_name_the_decision_it_was_made_under(ruled, monkeypatch):
    record = driver.base_adjudication_record()
    record["exclusion_decisions"][0]["decided_on"] = "2020-01-01"
    monkeypatch.setattr(driver, "base_adjudication_record", lambda: record)
    with stops("its exclusion does not name the decision it was made under"):
        ruled.entries()


def test_a_returned_output_gets_no_decision_as_a_drop(ruled, monkeypatch):
    """Its case is judged again and triaged as any scored one is."""
    rescore(monkeypatch, returned=[driver.spec_key(ruled.first)])
    assert sorted(ruled.entries()) == sorted(ruled.names[:2])


def test_the_drops_wave_is_the_last_rulings_day(ruled):
    assert driver.ruled_day() == DROP_DAY
    ruled.drops[0]["decided_on"] = "2027-02-20"
    with stops("the last ruling behind the drops is of 2027-02-20"):
        driver.ruled_day()


def conventions() -> str:
    return driver.base_adjudication_record()["date_conventions"]


def test_the_date_conventions_name_every_new_wave(ruled):
    """The earlier waves stay listed: a triage wave once replaced the last one."""
    known, _, _ = driver.date_convention_waves(conventions())
    ruled.spec.update(triage_spec(written="2027-03-05"))
    wave = driver.DecisionWave(TRIAGE_DAY, affirms=True, resolves=True)
    out = driver.release_date_conventions(
        conventions(),
        wave,
        entries=[{"previous_exclusion_decision": 1}, {"reference_answers": [1]}],
    )
    waves, _, _ = driver.date_convention_waves(out)
    assert waves == [*known, DROP_DAY, TRIAGE_DAY]
    assert (
        f"The {DROP_DAY} wave's decisions exclude outputs whose reference holds an "
        "engine defect, and were written on 2027-03-05 UTC." in out
    )
    assert (
        f"The {TRIAGE_DAY} wave's decision keeps a scored output on a case this "
        "release re-opened, affirming a reference the case's verdict "
        "flagged or resolving rows the judge gave a class outside the final set, "
        "and was written on 2027-03-05 UTC." in out
    )
    assert "previous_exclusion_decision keeps the evidence" in out
    assert "reference_answers keeps each answer" in out


def test_the_date_conventions_count_the_decisions_taken_out(ruled, monkeypatch):
    """Of either kind, on an answer or on a drop nobody missed. An output with no
    decision takes none out."""
    plain = driver.release_date_conventions(conventions())
    assert "out of this record" not in plain
    record = driver.base_adjudication_record()
    decided = list(map(driver.spec_key, record["adjudications"]))
    unmissed = driver.spec_key(record["exclusion_decisions"][0])
    rescore(monkeypatch, listed=[("scenario_950", "mock_amount")])
    assert driver.release_date_conventions(conventions()) == plain
    rescore(monkeypatch, returned=[unmissed])
    one = driver.release_date_conventions(conventions())
    assert one.startswith(plain)
    assert "took 1 earlier decision out of this record, because its output" in one
    assert f"{driver.BASE_RELEASE.capitalize()} still holds it, and" in one
    rescore(monkeypatch, returned=[unmissed], corrected=decided[:2])
    many = driver.release_date_conventions(conventions())
    assert "took 3 earlier decisions out of this record, because their" in many
    assert f"{driver.BASE_RELEASE.capitalize()} still holds them, and" in many


def test_two_decisions_on_one_day_share_one_written_day(ruled):
    item = {**TRIAGE_ITEM, "adjudicated_on": DROP_DAY}
    ruled.spec.update(triage_spec(written="2027-03-05", item=item))
    wave = driver.DecisionWave(DROP_DAY, affirms=True, resolves=False)
    out = driver.release_date_conventions(conventions(), wave)
    assert out.count(f"The {DROP_DAY} wave's decisions exclude outputs") == 1
    ruled.spec["triage_adjudications_written_on"] = "2027-03-06"
    with stops("they need one written day, not 2027-03-05 and 2027-03-06"):
        driver.release_date_conventions(conventions(), wave)


def test_a_wave_needs_a_new_day_and_a_written_day(ruled):
    known, _, _ = driver.date_convention_waves(conventions())
    ruled.spec["ruled_adjudications_written_on"] = "2027-02-09"
    with stops("precedes the decisions it records"):
        driver.release_date_conventions(conventions())
    ruled.spec["ruled_adjudications_written_on"] = "[LEAD: day]"
    with stops("names no ruled_adjudications_written_on"):
        driver.release_date_conventions(conventions())
    for drop in ruled.drops:
        drop["decided_on"] = known[-1]
    ruled.spec.update(
        ruled_decided_on=known[-1], ruled_adjudications_written_on="2027-03-05"
    )
    with stops(f"the {known[-1]} wave is not a new day"):
        driver.release_date_conventions(conventions())
    with stops("wave decides nothing"):
        driver.release_waves(driver.DecisionWave(TRIAGE_DAY, False, False))
    with stops("date conventions are not"):
        driver.release_date_conventions(conventions() + " MOCK")


def test_a_record_with_unreadable_waves_is_refused():
    text = conventions()
    waves, listed, _ = driver.date_convention_waves(text)
    with stops("the record's date conventions list no waves"):
        driver.date_convention_waves("MOCK")
    swapped = listed.replace(waves[0], "2099-01-01", 1)
    with stops("waves are out of order"):
        driver.date_convention_waves(text.replace(listed, swapped))
    with stops(f"do not say when the {waves[-1]} wave was written"):
        driver.date_convention_waves(text.replace(f"The {waves[-1]} wave's", "MOCK"))


def test_the_staged_record_changes_only_its_entries_and_its_waves(no_drops):
    record = driver.base_adjudication_record()
    text = driver.record_text(record)
    driver.verify_record_form(text, record)
    with stops("is not in the committed form"):
        driver.verify_record_form(text.replace("{\n", "{\n ", 1), record)
    for change in ({"note": "MOCK"}, {"mock": 1}, {"date_conventions": "MOCK"}):
        with stops("changes its note, schema or date conventions"):
            driver.verify_record_form(driver.record_text({**record, **change}), record)


@pytest.mark.parametrize("mark", ["[LEAD: the reasoning]", "STAND-IN"])
def test_the_staged_record_holds_no_text_still_to_be_written(
    no_drops, real_release, monkeypatch, mark
):
    monkeypatch.setattr(driver, "load_spec", spec)
    record = driver.base_adjudication_record()
    driver.verify_record_form(driver.record_text(record), record)
    record["adjudications"][-1]["reference_basis"] = f"MOCK {mark}"
    with stops(f"{driver.ADJUDICATIONS}: 1 place still holds stand-in or placeholder"):
        driver.verify_record_form(driver.record_text(record), record)


def test_a_case_decided_twice_is_refused(decided):
    staged = base_entries()
    with stops("a case is adjudicated twice"):
        changes(decided, [*staged, staged[0]])


# --- A new question about a decided case ---------------------------------------------


def write_case(case: Path, day: str, **changes) -> None:
    """A MOCK case with a verdict judged on ``day``."""
    case.mkdir(parents=True, exist_ok=True)
    driver.write_json(case / "verdict.json", {**_verdict([NEW]), **changes})
    driver.write_json(
        case / "verdict.meta.json",
        {
            "verdict_sha256": driver.digest(case / "verdict.json"),
            "judge_model_requested": driver.JUDGE_MODEL,
            "judge_model_reported": [driver.JUDGE_MODEL],
            "judged_at_utc": f"{day}T09:00:00+00:00",
        },
    )


# What a scored decision said of its reference: nothing, that it stands, or that a
# regenerated value replaced it.
REFERENCE_DECISIONS = (None, "affirmed", "regenerated")


@pytest.fixture
def asked(request, tmp_path, monkeypatch):
    """A MOCK stage in which a new model re-opens one decided case beside one kept
    case. The decision keeps its output scored and never judged the reference, unless
    the test asks for one of REFERENCE_DECISIONS, or for a "dropped" output whose
    decision names no reference verdict."""
    kind = getattr(request, "param", None)
    entries = [
        entry
        for entry in base_entries()
        if entry.get("reference_verdict") == (None if kind == "dropped" else kind)
        and bool(entry.get("excluded_from_scoring")) == (kind == "dropped")
        and entry["judge_model"] == driver.JUDGE_MODEL
    ]
    entry, kept = entries[0], base_entries()[-1]
    case, stage, seed = driver.case_id(entry), tmp_path / "stage", tmp_path / "seed"
    day = entry.get("judge_rejudged_on") or entry["judged_on_utc"]
    write_case(
        seed / "cases" / case,
        day,
        case_failure_source=entry["judge_failure_source"],
        case_failure_subtype=entry["judge_failure_subtype"],
        # A flag with a source was raised by an earlier run, not by this verdict.
        reference_suspect=bool(entry.get("judge_reference_suspect"))
        and not entry.get("judge_reference_suspect_source"),
    )
    for root in (seed / "cases", stage / "audit/cases"):
        write_case(root / driver.case_id(kept), day)
    (stage / driver.PROMPT_CHANGES).write_text(
        json.dumps({"kept": [driver.case_id(kept)], "changed": [case], "added": []})
    )
    value = driver.with_spec_defaults({})
    monkeypatch.setattr(driver, "load_spec", lambda: value)
    monkeypatch.setattr(driver, "ruled_exclusions", lambda: [])
    monkeypatch.setattr(driver, "load_seed", lambda stage: {})

    def judge(**changes):
        write_case(stage / "audit/cases" / case, "2027-03-02", **changes)

    return SimpleNamespace(
        entry=entry,
        case=case,
        judge=judge,
        spec=value,
        stage=stage,
        cases=stage / "audit/cases",
        answer=lambda **changes: {
            **{name: entry[name] for name in driver.KEY},
            "verdict_sha256": driver.digest(
                stage / "audit/cases" / case / "verdict.json"
            ),
            "reference_verdict": "affirmed",
            "reference_basis": "MOCK: why the reference stands.",
            "resolved_on": "2027-03-04",
            **changes,
        },
        restate=lambda: driver.restated_entries(stage, seed, base_entries()),
    )


def test_a_new_verdict_is_kept_beside_the_decision(asked, capsys):
    asked.judge(case_failure_subtype="other")
    entries = {driver.case_id(e): e for e in asked.restate()}
    entry = entries.pop(asked.case)
    assert entries == {driver.case_id(e): e for e in base_entries() if e != asked.entry}
    kept = {k: v for k, v in asked.entry.items() if k not in JUDGE_FIELDS}
    assert {k: v for k, v in entry.items() if k not in JUDGE_FIELDS} == kept
    assert entry["judge_rejudged_on"] == "2027-03-02"
    assert entry["judge_failure_subtype"] == "other"
    assert len(entry["judge_previous"]) == 1 + len(
        asked.entry.get("judge_previous", [])
    )
    listed = json.loads((asked.stage / driver.RESTATED).read_text())["cases"]
    assert set(listed) == {asked.case}
    assert f"restated {asked.case}" in capsys.readouterr().out
    driver.verify_restatements(
        base_entries(),
        [entry],
        frozenset({asked.case}),
        asked.cases,
    )


@pytest.mark.parametrize("asked", REFERENCE_DECISIONS, indirect=True)
def test_a_new_question_on_a_decided_case_stops_until_it_is_answered(asked, capsys):
    """Neither the decision nor the question is dropped, whatever the decision said
    of its reference before."""
    asked.judge(reference_suspect=True)
    with stops(
        "a new verdict says the key may be wrong on a case that is already decided: "
        f"['{asked.case}']"
    ):
        asked.restate()
    asked.spec["resolutions"] = [asked.answer()]
    entry = {driver.case_id(e): e for e in asked.restate()}[asked.case]
    assert entry["judge_reference_suspect"] is True
    kept = {k: v for k, v in asked.entry.items() if k not in JUDGE_FIELDS}
    assert {k: v for k, v in entry.items() if k not in JUDGE_FIELDS} == kept
    assert f"flagged again {asked.case}" in capsys.readouterr().out
    # The answer goes beside the earlier verdict and basis, which keep their words.
    answered = driver.resolved_entry(entry, asked.answer())
    assert kept.items() <= answered.items()
    first = asked.entry.get("reference_verdict")
    assert answered["reference_verdict"] == (first or "affirmed")
    assert answered["reference_answers"] == [
        {
            "verdict_sha256": asked.answer()["verdict_sha256"],
            "reference_verdict": "affirmed",
            "reference_basis": "MOCK: why the reference stands.",
            "answered_on": "2027-03-04",
        }
    ]
    # The step can run again, and an answer that is already recorded holds for its
    # own verdict only.
    assert {driver.case_id(e): e for e in asked.restate()}[asked.case] == entry
    open_flags = functools.partial(
        driver.unanswered_flags, [answered], frozenset({asked.case}), asked.cases
    )
    assert open_flags() == {}
    asked.judge(reference_suspect=True, case_failure_subtype="other")
    assert open_flags() == {asked.case: answered}
    with stops("answer another verdict than the case's own"):
        asked.restate()


@pytest.mark.parametrize("asked", ["dropped"], indirect=True)
def test_an_output_that_is_not_scored_needs_no_answer(asked):
    """Its own exclusion already says why the reference isn't used, and the entry
    then says so in the form a flagged case needs."""
    from policybench.adjudications import parse_adjudications

    asked.judge(reference_suspect=True)
    entry = {driver.case_id(e): e for e in asked.restate()}[asked.case]
    assert entry["judge_reference_suspect"] is True
    assert entry["reference_verdict"] == "unlisted_input"
    assert entry["reference_basis"] == asked.entry["unlisted_input"]
    kept = {k: v for k, v in asked.entry.items() if k not in JUDGE_FIELDS}
    assert kept.items() <= entry.items()
    parse_adjudications({"adjudications": [entry]}, "MOCK")
    asked.spec["resolutions"] = [asked.answer()]
    with stops("resolutions answer no open question on"):
        asked.restate()


@pytest.mark.parametrize(
    "change, message",
    [
        ({"verdict_sha256": "0" * 64}, "answer another verdict than the case's own"),
        ({"verdict_sha256": "MOCK"}, "needs the verdict's sha256, the basis in words"),
        ({"resolved_on": None}, "needs the verdict's sha256, the basis in words"),
        ({"reference_basis": "[LEAD: x]"}, "needs the verdict's sha256, the basis in"),
        ({"mock": 1}, "resolutions must be items with"),
        ({"reference_verdict": "regenerated"}, "may only say that the reference is"),
        ({"reference_verdict": "engine_defect"}, "may only say that the reference is"),
    ],
)
def test_an_answer_that_does_not_fit_is_refused(asked, real_release, change, message):
    asked.judge(reference_suspect=True)
    asked.spec["resolutions"] = [asked.answer(**change)]
    with stops(message):
        asked.restate()


def test_an_answer_to_no_question_is_refused(asked):
    asked.judge()
    asked.spec["resolutions"] = [asked.answer()]
    with stops("resolutions answer no open question on"):
        asked.restate()


def test_a_drop_answers_the_question_itself(asked, monkeypatch):
    asked.judge(reference_suspect=True)
    drop = mock_drop(
        "reference_engine_defect",
        asked.entry["scenario_id"],
        asked.entry["variable"],
    )
    monkeypatch.setattr(driver, "ruled_exclusions", lambda: [drop])
    entry = {driver.case_id(e): e for e in asked.restate()}[asked.case]
    assert entry["judge_reference_suspect"] is True


def test_an_answer_is_dated_on_or_after_its_verdict(asked):
    asked.judge(reference_suspect=True)
    entry = {**asked.entry, "judge_rejudged_on": "2027-03-02"}

    def answered_on(day, **given):
        value = driver.with_spec_defaults(
            {"resolutions": [asked.answer(resolved_on=day)]}
        )
        driver.verify_written_days([entry], value, **given)

    with stops("resolutions (2027-03-01) precedes the day of a verdict"):
        answered_on("2027-03-01")
    answered_on("2027-03-04", today="2027-03-04")
    with stops("falls after today's UTC date"):
        answered_on("2027-03-04", today="2027-03-03")


def test_a_re_opened_entry_must_name_its_new_verdict(asked):
    asked.judge()
    good = {driver.case_id(e): e for e in asked.restate()}[asked.case]
    message = "re-opened adjudications do not name their new verdict"
    for staged in (
        asked.entry,
        {**good, "judge_model": "MOCK"},
        {**good, "judge_rejudged_on": "2027-03-01"},
        {**good, "judge_previous": good["judge_previous"][:-1]},
        {
            **good,
            "judge_previous": [
                *good["judge_previous"][:-1],
                {**good["judge_previous"][-1], "judged_on": "2020-01-01"},
            ],
        },
    ):
        with stops(message):
            driver.verify_restatements(
                base_entries(), [staged], frozenset({asked.case}), asked.cases
            )
    new = {**good, "scenario_id": "scenario_951"}
    write_case(asked.cases / driver.case_id(new), "2027-03-02")
    with stops(message):
        driver.verify_restatements(
            base_entries(),
            [{**new, "judged_on_utc": "2027-03-01"}],
            frozenset({driver.case_id(new)}),
            asked.cases,
        )


def test_the_restatement_script_stops_on_an_unanswered_question(asked, tmp_path):
    """restate_claude56_adjudications.py holds the rule on its own too, and gives
    back an entry whose empty answer it filled while it ran."""
    import restate_claude56_adjudications as restate

    asked.judge(reference_suspect=True)
    args = (asked.cases, tmp_path / "seed/cases", {asked.case})
    with stops("answer the question in docs/claude56/spec.json's resolutions"):
        restate.restate_entries([asked.entry], *args)
    entry = {**asked.entry, "reference_verdict": None}
    (restated,), lines = restate.restate_entries([entry], *args, {asked.case})
    assert restated["reference_verdict"] is None and len(lines) == 1
    assert [k for k in restated if k not in JUDGE_FIELDS] == [
        k for k in entry if k not in JUDGE_FIELDS
    ]
    shutil.rmtree(asked.cases / asked.case)
    with stops("no bound verdict in the stage; run judge"):
        restate.restate_entries([asked.entry], *args)


def test_adjudicate_needs_the_seed(tmp_path):
    with stops("adjudicate needs --audit-seed"):
        driver.adjudicate(SimpleNamespace(stage_dir=tmp_path, audit_seed=None))


def test_the_record_must_stand_behind_every_drop(tmp_path, monkeypatch, no_drops):
    import policybench.adjudications as adjudications

    path = tmp_path / driver.ADJUDICATIONS
    path.write_text(driver.record_text(driver.base_adjudication_record()))
    keys = {("scenario_951", "mock_amount")}
    monkeypatch.setattr(adjudications, "verified_exclusion_keys", lambda *a: keys)
    with stops(f"stands behind 1 drops, not {driver.RELEASE_EXCLUSIONS}"):
        driver.stage_adjudications(path, frozenset(), [], tmp_path)


# --- Wording amendments of the stage -----------------------------------------------


@pytest.fixture
def amend(tmp_path, monkeypatch):
    monkeypatch.setattr(driver, "pending_queued_amendments", lambda *a: [])

    def load(value):
        (tmp_path / driver.AMENDMENTS).write_text(json.dumps(value))
        return driver.load_amendments(tmp_path, frozenset({"us__s1__snap"}))

    return load


AMENDMENT = {
    "case_id": "us__s1__snap",
    "field": "case_annotation",
    "old": "MOCK old",
    "new": "MOCK new",
    "reason": "MOCK reason",
}


def test_a_well_formed_amendment_loads(amend, tmp_path):
    assert driver.load_amendments(tmp_path, frozenset()) == []
    assert amend({"amendments": [AMENDMENT]}) == [AMENDMENT]


@pytest.mark.parametrize(
    "items, message",
    [
        (None, "'amendments' is not a list"),
        (["MOCK"], "is not an object"),
        ([{**AMENDMENT, "field": "exact"}], "field 'exact' is not wording"),
        ([{**AMENDMENT, "field": "annotation"}], "an amendment of annotation has keys"),
        ([{**AMENDMENT, "case_id": "us__s2__snap"}], "was not re-judged in this stage"),
        ([{**AMENDMENT, "reason": " "}], "reason must be non-empty text"),
        ([{**AMENDMENT, "new": "MOCK old"}], "an amendment changes nothing"),
    ],
)
def test_a_malformed_amendment_is_refused(amend, items, message):
    with stops(message):
        amend({"amendments": items})


@pytest.mark.parametrize(
    "value",
    [
        {"amendments": [{**AMENDMENT, "new": "[LEAD: rewrite]"}]},
        {"amendments": [{**AMENDMENT, "reason": "MOCK [LEAD: why]"}]},
        {"amendments": [AMENDMENT], "note": "STAND-IN"},
    ],
    ids=["the text", "the reason", "beside the list"],
)
def test_no_amendment_is_still_to_be_written(amend, real_release, value):
    with stops(f"{driver.AMENDMENTS}: 1 place still holds stand-in or placeholder"):
        amend(value)


def test_an_amendment_finds_its_text_once():
    notes = pd.DataFrame(
        [
            {
                "country": "us",
                "scenario_id": "s1",
                "variable": "snap",
                "case_annotation": "MOCK old text",
            }
        ]
    )
    driver.amend_annotations(notes.iloc[:0], notes, [AMENDMENT])
    assert notes.case_annotation.item() == "MOCK new text"
    with stops("the old text of a wording amendment occurs 0 times, not once"):
        driver.amend_annotations(notes.iloc[:0], notes, [AMENDMENT])
    with stops("matches 0 rows; exactly one is required"):
        driver.amend_annotations(
            notes, notes, [{**AMENDMENT, "case_id": "us__s2__snap"}]
        )


# --- The stage and its inputs --------------------------------------------------------


def test_a_release_reads_repository_files_as_committed(real_release):
    held = driver.git_output("show", "HEAD:pyproject.toml").stdout
    assert driver.head_blob("pyproject.toml") == held != b""
    with stops("no/such/file is not committed at HEAD; commit it"):
        driver.head_blob("no/such/file")


def test_a_rehearsal_reads_the_working_tree(monkeypatch):
    facts = dataclasses.replace(driver.FACTS, rehearsal=True)
    monkeypatch.setattr(driver, "FACTS", facts)
    assert driver.head_blob("pyproject.toml") == (REPO / "pyproject.toml").read_bytes()
    with stops("no/such/file is missing"):
        driver.head_blob("no/such/file")


@pytest.fixture
def staged(tmp_path, monkeypatch):
    """A MOCK stage as prepare leaves it: each run's files, the bundle's, and the
    records that bind them."""
    stage = tmp_path / "stage"
    us = stage / "publish" / driver.RUN_NAME / "us"
    us.mkdir(parents=True)
    provenance, files = {}, []
    for slug, model in NEW_MODELS.items():
        inputs = stage / "inputs" / slug
        inputs.mkdir(parents=True)
        (inputs / "predictions.csv").write_text(f"MOCK,{model}\n")
        fingerprint = {"model_id": model}
        driver.write_json(
            inputs / "run_state.json", {"treatment_fingerprint": fingerprint}
        )
        provenance[model] = {
            "predictions_sha256": driver.digest(inputs / "predictions.csv"),
            "treatment_fingerprint": fingerprint,
        }
        files += [inputs / name for name in driver.PINNED_INPUTS]
    for name in (*driver.REFERENCE_FILES, "predictions.csv"):
        (us / name).write_text(f"MOCK {name}\n")
        files.append(us / name)
    driver.write_json(stage / "model-provenance.json", provenance)
    receipt = {
        "partial": False,
        "early": False,
        "rehearsal": driver.FACTS.rehearsal,
        "base_tag": driver.BASE_TAG,
        "base_commit": driver.BASE_COMMIT,
        "files": {str(path.relative_to(stage)): driver.digest(path) for path in files},
    }

    def write(**changes):
        driver.write_json(stage / "stage.json", {**receipt, **changes})

    write()
    monkeypatch.setattr(driver, "_upgrade_target_hashes", lambda: {})
    return SimpleNamespace(
        stage=stage, us=us, receipt=receipt, provenance=provenance, write=write
    )


PREPARED_FAULTS = {
    "no files": (lambda s: s.write(files=None), "records no prepared files"),
    "a file short": (
        lambda s: s.write(
            files={k: v for k, v in s.receipt["files"].items() if "opus" not in k}
        ),
        "stage.json does not record ['inputs/opus/predictions.csv'",
    ),
    "changed": (
        lambda s: (s.us / "predictions.csv").write_text("other"),
        "staged input changed since prepare: publish/",
    ),
    "outside": (
        lambda s: s.write(files={**s.receipt["files"], "../x": "0" * 64}),
        "staged input changed since prepare: ../x",
    ),
    "another roster": (
        lambda s: driver.write_json(
            s.stage / "model-provenance.json", {NEW: s.provenance[NEW]}
        ),
        "model-provenance.json does not describe exactly",
    ),
    "another run": (
        lambda s: driver.write_json(
            s.stage / "model-provenance.json",
            {**s.provenance, NEW: {**s.provenance[NEW], "predictions_sha256": "0"}},
        ),
        "model-provenance.json disagrees with",
    ),
}


@pytest.mark.parametrize("fault", sorted(PREPARED_FAULTS))
@pytest.mark.parametrize("check", ["verify_prepared_inputs", "_verify_install_inputs"])
def test_a_stage_whose_records_do_not_hold_is_refused(staged, fault, check):
    getattr(driver, check)(staged.stage)
    edit, message = PREPARED_FAULTS[fault]
    edit(staged)
    with stops(message):
        getattr(driver, check)(staged.stage)


def test_the_stage_holds_the_pinned_runs(staged, tmp_path, monkeypatch, real_release):
    pins = tmp_path / "input_pins.json"
    record = {
        "inputs": {
            slug: {
                "sha256": {
                    name: driver.digest(staged.stage / "inputs" / slug / name)
                    for name in driver.PINNED_INPUTS
                }
            }
            for slug in NEW_MODELS
        }
    }
    monkeypatch.setattr(driver, "INPUT_PINS", pins)
    monkeypatch.setattr(driver, "head_blob", lambda path: pins.read_bytes())
    driver.write_json(pins, record)
    driver.verify_input_pins(staged.stage)
    (staged.stage / "inputs/sonnet/predictions.csv").write_text("other")
    with stops("staged inputs/sonnet/predictions.csv is not the run file"):
        driver.verify_input_pins(staged.stage)
    del record["inputs"]["opus"]
    driver.write_json(pins, record)
    with stops("does not pin"):
        driver.verify_input_pins(staged.stage)
    monkeypatch.setattr(driver, "head_blob", lambda path: b"{}")
    with stops("input_pins.json differs from its HEAD commit; commit it"):
        driver.verify_input_pins(staged.stage)


def test_the_new_models_rows_must_be_their_runs(tmp_path, monkeypatch):
    monkeypatch.setattr(driver, "verify_input_pins", lambda stage: None)
    monkeypatch.setattr(driver, "verify_prepared_inputs", lambda stage: None)
    reference = pd.DataFrame(
        [["s1", "snap", 1.0], ["s2", "snap", 2.0]], columns=[*driver.KEY, "value"]
    )
    frames = []
    for slug, model in NEW_MODELS.items():
        frame = _mock_run_rows(reference, model)
        (tmp_path / "inputs" / slug).mkdir(parents=True)
        frame.to_csv(tmp_path / "inputs" / slug / "predictions.csv", index=False)
        frames.append(frame)
    us = tmp_path / "publish" / driver.RUN_NAME / "us"
    us.mkdir(parents=True)
    board = pd.concat(frames)

    def write(edit=lambda frame: None, rows=board):
        rows = rows.reset_index(drop=True).copy()
        edit(rows)
        rows.to_csv(us / "predictions.csv", index=False)

    write()
    driver.verify_new_model_inputs(tmp_path)

    def answer(rows):
        rows.loc[0, "prediction"] = 5.0

    def cost(rows):
        rows["estimated_cost_usd"] = 0.0005

    def extra(rows):
        rows["MOCK"] = "x"

    def lose_column(rows):
        rows.drop(columns="total_tokens", inplace=True)

    for edit in (answer, cost, extra, lose_column):
        write(edit)
        with stops("rows in the bundle's predictions are not the pinned run's"):
            driver.verify_new_model_inputs(tmp_path)
    write(rows=board.iloc[1:])
    with stops("rows in the bundle's predictions are not the pinned run's"):
        driver.verify_new_model_inputs(tmp_path)


@pytest.mark.parametrize(
    "column, value, message",
    [
        ("live_calls", None, "missing call provenance: "),
        ("live_calls", float("nan"), "invalid call provenance: "),
        ("elapsed_seconds", -1, "invalid call provenance: "),
        ("live_calls", 0.5, "inconsistent call provenance: "),
        ("live_calls", 0, "inconsistent call provenance: "),
        ("live_elapsed_seconds", 9.0, "inconsistent call provenance: "),
        ("total_tokens", None, "missing total_tokens: "),
        ("estimated_cost_usd", -1, "invalid estimated_cost_usd: "),
        ("estimated_cost_usd", "MOCK", "invalid estimated_cost_usd: "),
    ],
)
def test_call_records_that_do_not_add_up_are_refused(column, value, message):
    reference = pd.DataFrame([["s1", "snap", 1.0]], columns=[*driver.KEY, "value"])
    frame = _mock_run_rows(reference, NEW)
    driver.verify_call_provenance(frame, NEW)
    driver.verify_usage(frame, NEW)
    if value is None:
        frame = frame.drop(columns=column)
    else:
        frame[column] = value
    with stops(message + NEW):
        driver.verify_call_provenance(frame, NEW)
        driver.verify_usage(frame, NEW)


def test_folded_rows_get_their_runs_text_back(tmp_path):
    run = tmp_path / "run.csv"
    run.write_text("model,scenario_id,variable,live_calls\nMOCK,s1,snap,1\n")
    runs = [driver.NewRun("mock", "MOCK", tmp_path, run, {})]
    path = tmp_path / "predictions.csv"
    header = "model,scenario_id,variable,live_calls\n"
    base = "base,s1,snap,\n"

    def fold(text):
        path.write_text(text)
        driver.restore_run_row_text(path, runs)

    fold(header + base + "MOCK,s1,snap,1.0\n")
    rows = list(csv.DictReader(path.open()))
    assert [row["live_calls"] for row in rows] == ["", "1"]
    for text, message in (
        ("", "folded predictions lack a header"),
        (header + base, "fold lost new-model outputs"),
        (header + "MOCK,s2,snap,1.0\n", "fold changed output keys: MOCK"),
        (header + "MOCK,s1,snap,1\n" * 2, "fold changed output keys: MOCK"),
        ("model,scenario_id,variable\nMOCK,s1,snap\n", "fold lost run columns: MOCK"),
    ):
        with stops(message):
            fold(text)
        assert not list(tmp_path.glob("*.restoring"))
    run.write_text(run.read_text() + "MOCK,s1,snap,1\n")
    with stops("duplicate source keys: MOCK"):
        fold(header + "MOCK,s1,snap,1\n")


def test_nothing_may_shadow_the_combined_predictions(tmp_path):
    with stops("missing combined predictions.csv"):
        driver.require_combined_predictions(tmp_path)
    driver.require_combined_predictions(tmp_path, require_file=False)
    (tmp_path / "us/by_model").mkdir(parents=True)
    (tmp_path / "us/predictions.csv").write_text("MOCK")
    with stops("by_model would shadow combined predictions: ['us/by_model']"):
        driver.require_combined_predictions(tmp_path)


def test_a_stage_lives_in_scratch_and_away_from_its_sources(tmp_path, monkeypatch):
    monkeypatch.setattr(driver, "ROOT", tmp_path)
    scratch = tmp_path / "results/local"
    stage = scratch / "stage"
    stage.mkdir(parents=True)
    driver.validate_stage_path(stage, [tmp_path / "runs"])
    with stops("stage-dir must be below"):
        driver.validate_stage_path(tmp_path / "stage", [])
    for source in (stage, stage / "x", scratch):
        with stops("stage-dir overlaps input: "):
            driver.validate_stage_path(stage, [source])
    (stage / "link").symlink_to(tmp_path)
    with stops("symlink in stage-dir"):
        driver.validate_stage_path(stage, [])


GOOD_STAGE = {
    "early": False,
    "partial": False,
    "rehearsal": driver.FACTS.rehearsal,
    "base_tag": driver.BASE_TAG,
    "base_commit": driver.BASE_COMMIT,
}


@pytest.mark.parametrize(
    "receipt, message",
    [
        ([], "early/partial stage cannot become a release"),
        ({"early": True, "partial": False}, "early/partial stage cannot become"),
        ({"early": False, "partial": True}, "early/partial stage cannot become"),
        ({"early": False}, "early/partial stage cannot become a release"),
        ({"early": 0, "partial": False}, "early/partial stage cannot become"),
        ({"early": False, "partial": False}, "the stage records rehearsal 'missing'"),
        (
            {
                "early": False,
                "partial": False,
                "rehearsal": not driver.FACTS.rehearsal,
            },
            "prepare a new stage",
        ),
        ({**GOOD_STAGE, "base_tag": "MOCK"}, "prepared on another base release"),
        ({**GOOD_STAGE, "base_commit": "MOCK"}, "prepared on another base release"),
        (
            {k: v for k, v in GOOD_STAGE.items() if k != "base_tag"},
            "'base_tag': 'missing'",
        ),
    ],
)
def test_a_preview_or_another_facts_stage_is_refused(receipt, message):
    with stops(message):
        driver.require_release_stage(receipt)
    driver.require_release_stage(GOOD_STAGE)


def test_a_fold_with_another_models_rows_is_refused():
    frame = pd.DataFrame([["MOCK", "s1", "snap"]], columns=["model", *driver.KEY])
    with stops(f"unexpected model rows for {NEW}"):
        driver.validate_keys(frame, frame, NEW)


@pytest.fixture
def incoming(tmp_path, monkeypatch):
    """prepare_inputs' arguments: a MOCK complete run of each new model."""
    import freeze_gpt61sol

    from policybench.config import MODELS as registry

    treated = []
    monkeypatch.setattr(
        freeze_gpt61sol, "validate_treatment", lambda *args: treated.append(args)
    )
    # The checkout's own snapshot is this release's once it is frozen.
    snapshot = base_references(tmp_path / "snapshot")
    monkeypatch.setattr(driver, "SNAPSHOT", snapshot)
    reference = pd.read_csv(snapshot / "reference_outputs.csv")
    runs, frames = [], {}
    for slug, model in NEW_MODELS.items():
        folder = tmp_path / "runs" / slug
        folder.mkdir(parents=True)
        state = {
            "total": 100,
            "treatment_fingerprint": {"model_id": registry[model]},
        }
        driver.write_json(folder / "run_state.json", state)
        frames[slug] = _mock_run_rows(reference, model)
        path = folder / "predictions.csv"
        runs.append(driver.NewRun(slug, model, folder, path, state))
    args = SimpleNamespace(stage_dir=tmp_path / "stage", partial=False)

    def go():
        for run in runs:
            frames[run.slug].to_csv(run.predictions, index=False)
        return driver.prepare_inputs(args, runs, reference.iloc[:0], reference)

    return SimpleNamespace(args=args, runs=runs, frames=frames, go=go, treated=treated)


def _frame(incoming, **columns):
    incoming.frames["opus"] = incoming.frames["opus"].assign(**columns)


INCOMING_FAULTS = {
    "count": (
        lambda i: i.runs[0].state.update(total=99),
        "state/CSV household mismatch: ",
    ),
    "household": (
        lambda i: _frame(
            i,
            scenario_id=i.frames["opus"].scenario_id.replace(
                "scenario_000", "scenario_999"
            ),
        ),
        "unknown households: ",
    ),
    "synthetic": (
        lambda i: i.runs[0].state.update(synthetic_partial=True),
        "synthetic run state is partial only",
    ),
    "treatment": (
        lambda i: i.runs[0].state.update(treatment_fingerprint={"model_id": "MOCK"}),
        "missing/mismatched treatment fingerprint: ",
    ),
    "response id": (
        lambda i: _frame(i, provider_response_id=None),
        "missing provider_response_id: ",
    ),
    "provider's model": (
        lambda i: _frame(i, provider_resolved_model="MOCK"),
        "unexpected provider-resolved model: ",
    ),
}


@pytest.mark.parametrize("fault", sorted(INCOMING_FAULTS))
def test_a_run_that_is_not_the_boards_is_not_folded(incoming, fault):
    edit, message = INCOMING_FAULTS[fault]
    edit(incoming)
    with stops(message):
        incoming.go()


def test_a_run_of_part_of_the_households_is_a_preview_only(incoming):
    frame = incoming.frames["opus"]
    short = frame[frame.scenario_id != "scenario_000"]
    incoming.frames["opus"] = short
    incoming.runs[0].state.update(total=short.scenario_id.nunique())
    with stops("full release requires 100 households: "):
        incoming.go()


def test_a_new_model_needs_its_registration_and_price(incoming, monkeypatch):
    import policybench.config as config

    monkeypatch.setattr(config, "PRICE_OVERRIDES_PER_1M", {})
    with stops("missing model registration/pricing: "):
        incoming.go()


def test_a_fold_that_leaves_a_model_out_is_refused(incoming, monkeypatch):
    import policybench.fold_board as fold

    result = {"excluded": [NEW], "models": driver.BOARD_MODELS}
    monkeypatch.setattr(fold, "fold_board", lambda *args, **kwargs: result)
    with stops("fold refused additions: "):
        incoming.go()
    assert len(incoming.treated) == 2
    result["excluded"] = []
    us = incoming.args.stage_dir / "publish" / driver.RUN_NAME / "us"
    (us / "by_model").mkdir(parents=True)
    with stops("by_model would shadow combined predictions"):
        incoming.go()


def test_a_preview_needs_households_every_addition_finished(incoming):
    incoming.args.partial = True
    first, second = incoming.runs
    incoming.frames["opus"] = incoming.frames["opus"].query(
        "scenario_id == 'scenario_000'"
    )
    incoming.frames["sonnet"] = incoming.frames["sonnet"].query(
        "scenario_id == 'scenario_001'"
    )
    first.state.update(total=1)
    second.state.update(total=1)
    with stops("no households completed by every addition"):
        incoming.go()


def test_a_copied_input_is_its_own_file(tmp_path):
    """A stage keeps its bytes when the run folder's file is written again."""
    source, target = tmp_path / "source", tmp_path / "target"
    source.write_text("MOCK one")
    driver.clone_or_copy(source, target)
    assert target.stat().st_ino != source.stat().st_ino
    source.write_text("MOCK two")
    assert target.read_text() == "MOCK one"


def test_a_staged_reference_off_its_pin_is_refused(tmp_path, build):
    base = base_references(tmp_path / "base")
    driver.verify_base_reference_pins(base, "MOCK")
    accepted = base / driver.READINGS_NAME
    shutil.copyfile(build.path(driver.READINGS_NAME), accepted)
    with stops(f"{driver.READINGS_NAME} is not {driver.BASE_RELEASE}'s, which has"):
        driver.verify_base_reference_pins(base, "MOCK")
    accepted.unlink()
    with stops("MOCK reference_outputs.csv"):
        (base / "reference_outputs.csv").write_text("MOCK")
        driver.verify_base_reference_pins(base, "MOCK")
    built = base_references(tmp_path / "built-stage")
    with stops("MOCK "):
        driver.verify_reference_pins(built, "MOCK")
    for name in driver.UPGRADED_REFERENCE_FILES:
        shutil.copyfile(build.path(name), built / name)
    with stops(f"MOCK {driver.READINGS_NAME} does not match its pin"):
        driver.verify_reference_pins(built, "MOCK")
    shutil.copyfile(build.path(driver.READINGS_NAME), built / driver.READINGS_NAME)
    driver.verify_reference_pins(built, "MOCK")


def test_the_staged_explanations_are_the_installed_ones(tmp_path, wording):
    path = tmp_path / "annotations" / driver.REFERENCE_EXPLANATIONS.name
    path.parent.mkdir()
    path.write_bytes(base_blob(driver.REFERENCE_EXPLANATIONS))
    driver.verify_staged_explanations(tmp_path, upgraded=False)
    with stops("explanations.csv does not match this release's explanations"):
        driver.verify_staged_explanations(tmp_path)
    path.write_bytes(driver.release_explanations())
    driver.verify_staged_explanations(tmp_path)
    with stops(f"explanations.csv is not {driver.BASE_RELEASE}'s"):
        driver.verify_staged_explanations(tmp_path, upgraded=False)


# --- The seed and what may re-open a case ---------------------------------------------


@pytest.fixture
def seeded(tmp_path, monkeypatch):
    """A MOCK seed audit of two cases, standing for the base release's."""
    cases = tmp_path / "seed/cases"
    for name in ("us__s1__snap", "us__s2__snap"):
        write_case(cases / name, "2027-03-02")
        (cases / name / "prompt.md").write_text(f"MOCK {name}\n")
    (cases / "us__s3__snap").mkdir()
    seed = driver.seed_digest(cases.parent)
    text = driver.seed_digest_text(seed)
    monkeypatch.setattr(driver, "_published_seed_text", lambda: text)
    grounding = tmp_path / "grounding.csv"
    grounding.write_text("MOCK\n")
    monkeypatch.setattr(driver, "GROUNDING_SHA256", driver.digest(grounding))
    args = SimpleNamespace(audit_seed=cases.parent, grounding=grounding)
    return SimpleNamespace(cases=cases, seed=seed, args=args, grounding=grounding)


def test_the_seed_must_be_the_published_audit(seeded, capsys):
    assert set(seeded.seed) == {"us__s1__snap", "us__s2__snap"}
    driver.check_seed(seeded.args)
    assert "2 judged cases" in capsys.readouterr().out
    seeded.grounding.write_text("other\n")
    with stops("grounding differs from the one every judged case was rendered with"):
        driver.check_seed(seeded.args)
    (seeded.cases / "us__s1__snap/prompt.md").write_text("other")
    with stops("differ on 1 cases: ['us__s1__snap']"):
        driver.check_seed(seeded.args)
    (seeded.cases / "us__s1__snap/verdict.json").unlink()
    with stops("seed case unjudged: us__s1__snap"):
        driver.check_seed(seeded.args)
    seeded.args.audit_seed = None
    with stops("bind-seed needs --audit-seed"):
        driver.check_seed(seeded.args)


@pytest.mark.parametrize("change", ["drop", "add"])
def test_a_seed_with_other_cases_is_refused(seeded, change):
    if change == "drop":
        seeded.seed.popitem()
    else:
        seeded.seed["us__s9__snap"] = seeded.seed["us__s1__snap"]
    with stops(f"the audit seed is not {driver.BASE_RELEASE}'s"):
        driver.verify_seed(seeded.seed)


def test_the_published_seed_is_the_base_releases_own_files(monkeypatch):
    driver._published_seed_text.cache_clear()
    text = driver._published_seed_text()
    manifest = json.loads(base_blob(driver.SNAPSHOT_MANIFEST))
    judged = manifest["audit_annotation_artifacts"]["judge_provenance"]["cases_judged"]
    assert len(text.splitlines()) == judged + 1
    real = driver.base_commit_blob

    def blob(path):
        raw = real(path)
        if path == driver.SNAPSHOT_MANIFEST:
            manifest["audit_annotation_artifacts"]["judge_provenance"][
                "cases_judged"
            ] = 1
            return json.dumps(manifest).encode()
        return raw

    monkeypatch.setattr(driver, "base_commit_blob", blob)
    driver._published_seed_text.cache_clear()
    with stops("judged cases, and its manifest counts 1"):
        driver._published_seed_text()
    driver._published_seed_text.cache_clear()


def _manifest(*wrong) -> list[dict]:
    return [
        {
            "case_id": f"us__s{i}__snap",
            "parse_failure_only": models is None,
            "wrong_models": models or [],
        }
        for i, models in enumerate(wrong)
    ]


def test_only_a_new_model_or_this_releases_own_change_reopens_a_case():
    cases = _manifest(["base"], ["base", NEW], [NEW], None, ["base"])
    prompts = {item["case_id"]: "new" for item in cases}
    prompts["us__s0__snap"] = "old"
    before = {"us__s0__snap": "old", "us__s1__snap": "old", "us__s4__snap": "old"}
    reworded = frozenset({"us__s4__snap", "us__s9__nobody_missed"})
    assert driver.classify_prompt_changes(cases, prompts, before, reworded) == {
        "kept": ["us__s0__snap"],
        "changed": ["us__s1__snap", "us__s4__snap"],
        "added": ["us__s2__snap"],
        "settled": [],
    }
    with stops("incumbent-only case prompts changed against the seed"):
        driver.classify_prompt_changes(cases, prompts, before, frozenset())
    # A move the prompt doesn't show re-opens nothing.
    assert driver.classify_prompt_changes(
        cases, prompts, before, reworded | {"us__s0__snap"}
    )["kept"] == ["us__s0__snap"]
    gone = {**before, "us__s8__snap": "old"}
    with stops("vanished from the audit, and their verdicts with them: ['us__s8"):
        driver.classify_prompt_changes(cases, prompts, gone, reworded)


def test_a_case_scored_in_another_way_is_judged_again_or_settled():
    """The first keeps its prompt, the second has a new one, the third is new, and
    nobody misses the last one's output any more."""
    cases = _manifest(["base"], ["base"], ["base"])
    names = [item["case_id"] for item in cases]
    prompts = dict(zip(names, ("old", "new", "new"), strict=True))
    before = {names[0]: "old", names[1]: "old", "us__s8__snap": "old"}
    again = frozenset([*names, "us__s8__snap", "us__s9__nobody_missed"])
    classify = functools.partial(
        driver.classify_prompt_changes, cases, prompts, before, frozenset()
    )
    assert classify(again) == {
        "kept": [],
        "changed": names[:2],
        "added": [names[2]],
        "settled": ["us__s8__snap"],
    }
    with stops("vanished from the audit, and their verdicts with them: ['us__s8"):
        classify(again - {"us__s8__snap"})
    with stops(f"(grounding, references or annotations differ): ['{names[2]}']"):
        classify(again - {names[2]})


def test_a_case_is_settled_only_by_this_releases_references(reopening, monkeypatch):
    """A stage still on the base release's references has no settled case, and one on
    this release's names each."""
    stage = reopening.stage
    seed = json.loads((stage / "stage.json").read_text())["seed"]
    rescore(monkeypatch, listed=[("s8", "snap")])
    seed["us__s8__snap"] = {"prompt_sha256": "0" * 64}
    driver.write_json(stage / "stage.json", {"seed": seed})
    with stops("vanished from the audit"):
        driver.settled_cases(stage)
    monkeypatch.setattr(driver, "references_installed", lambda stage: True)
    monkeypatch.setattr(driver, "reworked_cases", driver.rejudged_always)
    with stops("prompt-changes.json disagrees with the stage's prompts"):
        driver.settled_cases(stage)
    path = stage / driver.PROMPT_CHANGES
    changes = json.loads(path.read_text())
    path.write_text(json.dumps({**changes, "settled": ["us__s8__snap"]}))
    assert driver.settled_cases(stage) == {"us__s8__snap"}
    assert driver.rejudged_cases(stage) == {"us__s1__snap"}


def test_no_explanation_changed_since_the_seed(monkeypatch):
    assert driver.reworded_since_seed() == frozenset()
    real = driver.git_output
    raw = base_blob(driver.REFERENCE_EXPLANATIONS)
    header, first, rest = raw.split(b"\n", 2)

    def seed_release(edited: bytes | None):
        def git(*args):
            result = real(*args)
            if not args[-1].startswith(driver.SEED_RELEASE_COMMIT):
                return result
            code = 1 if edited is None else 0
            return SimpleNamespace(
                returncode=code, stdout=edited, stderr=b"MOCK: no such commit"
            )

        monkeypatch.setattr(driver, "git_output", git)

    monkeypatch.setattr(driver, "SEED_RELEASE_COMMIT", "0" * 40)
    seed_release(None)
    with stops("cannot read annotations/"):
        driver.reworded_since_seed()
    seed_release(b"\n".join([header, rest]))
    with stops("explanation keys changed since the seed"):
        driver.reworded_since_seed()
    seed_release(b"\n".join([header, first.replace(b" ", b"  ", 1), rest]))
    with stops("reference explanations changed since the seed outside the pinned"):
        driver.reworded_since_seed()


@pytest.fixture
def reopening(tmp_path, monkeypatch):
    """A MOCK stage: one kept case, one a new model re-opens, one parse-only."""
    audit = tmp_path / "audit"
    kept, joined, blank = ("us__s0__snap", "us__s1__snap", "us__s2__snap")
    manifest = [
        {"case_id": kept, "parse_failure_only": False, "wrong_models": ["base"]},
        {
            "case_id": joined,
            "parse_failure_only": False,
            "wrong_models": ["base", NEW],
        },
        {"case_id": blank, "parse_failure_only": True, "wrong_models": ["base"]},
    ]
    (tmp_path / "publish" / driver.RUN_NAME / "us").mkdir(parents=True)
    (tmp_path / "publish" / driver.RUN_NAME / "us/predictions.csv").write_text("MOCK")
    wrong = [
        ("base", "s0", 5.0),
        ("base", "s1", 5.0),
        (NEW, "s1", 5.0),
        ("base", "s2", None),
    ]

    def score(rows=wrong):
        frame = pd.DataFrame(
            [(model, s, "snap", value) for model, s, value in rows],
            columns=["model", *driver.KEY, "prediction"],
        )
        # Whatever takes the function from there has to have it first.
        importlib.import_module("policybench.audit")
        monkeypatch.setattr(
            "policybench.case_annotations.wrong_prediction_rows",
            lambda *args, **kwargs: frame,
        )

    def write(items=manifest):
        audit.mkdir(exist_ok=True)
        (audit / "cases.jsonl").write_text(
            "".join(json.dumps(item) + "\n" for item in items)
        )

    for name in (kept, joined):
        write_case(audit / "cases" / name, "2027-03-02")
        (audit / "cases" / name / "prompt.md").write_text(f"MOCK {name}\n")
    score()
    write()
    seed = {
        name: {"prompt_sha256": driver.digest(audit / "cases" / name / "prompt.md")}
        for name in (kept, joined)
    }
    seed[joined] = {"prompt_sha256": "0" * 64}
    (tmp_path / driver.PROMPT_CHANGES).write_text(
        json.dumps({"kept": [kept], "changed": [joined], "added": [], "settled": []})
    )
    driver.write_json(tmp_path / "stage.json", {"seed": seed})
    monkeypatch.setattr(driver, "verify_seed", lambda seed: None)
    return SimpleNamespace(
        stage=tmp_path, manifest=manifest, score=score, write=write, wrong=wrong
    )


def test_the_prompt_changes_are_the_stages_own(reopening):
    stage = reopening.stage
    assert driver.rejudged_cases(stage) == {"us__s1__snap"}
    path = stage / driver.PROMPT_CHANGES
    good = path.read_text()
    path.write_text(
        json.dumps({"kept": ["us__s0__snap", "us__s1__snap"], "changed": []})
    )
    with stops("prompt-changes.json disagrees with the stage's prompts"):
        driver.load_seed(stage)
    path.write_text(good)
    driver.write_json(stage / "stage.json", {})
    with stops("stage.json does not bind the audit seed"):
        driver.load_seed(stage)


def test_the_manifests_wrong_models_must_be_the_predictions(reopening):
    message = "the audit manifest's wrong models disagree with the staged"
    # A kept case the new model also misses, and a re-opened case it doesn't.
    reopening.score([*reopening.wrong, (NEW, "s0", 5.0)])
    with stops(message):
        driver.load_seed(reopening.stage)
    reopening.score([row for row in reopening.wrong if row[0] != NEW])
    with stops(message):
        driver.load_seed(reopening.stage)


def test_a_case_with_a_numeric_answer_is_not_parse_only(reopening):
    message = "audit parse_failure_only disagrees with staged predictions"
    reopening.score([*reopening.wrong[:-1], ("base", "s2", 5.0)])
    with stops(message):
        driver.load_seed(reopening.stage)
    reopening.score(reopening.wrong[:-1])
    with stops(message):
        driver.load_seed(reopening.stage)


def test_prepare_cases_needs_its_read_only_sources():
    with stops("prepare needs --audit-seed and --grounding"):
        driver.prepare_cases(SimpleNamespace(audit_seed=None, grounding=None), None)


# --- The judge's record -------------------------------------------------------------


def test_no_verdict_may_sit_outside_the_judged_cases(audit):
    root, case, verdict = audit
    assert driver.verify_verdict_inventory(root) == (case.name,)
    write_verdict_only = root / "cases/us__s9__snap"
    write_verdict_only.mkdir()
    (write_verdict_only / "verdict.json").write_text("{}")
    with stops("verdict-bearing directories are not manifest-listed judged cases"):
        driver.verify_verdict_inventory(root)
    shutil.rmtree(write_verdict_only)
    write_verdict_only.symlink_to(case)
    with stops("audit case directory symlinks are not permitted"):
        driver.verify_verdict_inventory(root)


@pytest.fixture
def judged(audit, tmp_path):
    root, case, _ = audit
    names = frozenset({case.name})
    record = driver.judge_provenance_record(root / "cases", names)
    path = tmp_path / "judge_provenance.json"

    def check(value=record):
        driver.write_json(path, value)
        driver.verify_judge_provenance(root / "cases", names, path)

    return SimpleNamespace(record=record, check=check, case=case, names=names)


def test_the_published_judge_record_is_the_sidecars(judged):
    judged.check()
    entry = judged.record["verdicts"][0]
    message = f"1 new verdicts disagree with {driver.JUDGE_PROVENANCE_PATH}"
    for change in (
        {"verdict_sha256": "0" * 64},
        {"prompt_sha256": "0" * 64},
        {"judge_effort": "MOCK"},
        {"isolated": False},
    ):
        edited = {**entry, **change}
        value = {
            **judged.record,
            "verdicts": [edited],
            "note": driver.provenance_note([edited]),
        }
        with stops(message):
            judged.check(value)


def test_the_release_s_judges_read_the_approved_system_prompt(judged, monkeypatch):
    """Every one of them. That they all read the same one isn't enough."""
    judged.check()
    path = judged.case / "claude.transcript.jsonl"
    good = path.read_text()
    shown = _attachment("prompt_snapshot", systemPrompt=["You are Claude."])
    for text in (
        good + json.dumps(shown) + "\n",  # another one beside it
        good.replace("You are MOCK.", "You are MOCK. Prefer A."),
        good.replace('"systemPrompt": ["You are MOCK."]', '"systemPrompt": null'),
    ):
        assert text != good
        path.write_text(text)
        with stops("the judge read another system prompt"):
            judged.check()
    path.write_text(good)
    judged.check()
    monkeypatch.setattr(driver, "JUDGE_SYSTEM_SHA256", "0" * 64)
    with stops("the judge read another system prompt"):
        judged.check()


def test_a_release_s_judge_is_named_as_the_approved_model_alone(judged):
    """By every turn, and by Claude Code's reminder of its model where there is one."""
    path = judged.case / "claude.transcript.jsonl"
    good = path.read_text()
    turn = json.dumps({"model": driver.JUDGE_MODEL})[1:-1]
    own = json.dumps(_identity(driver.JUDGE_MODEL, "Opus 5.5"))
    sonnet = _identity("claude-sonnet-5-6", "Sonnet 5.6")
    assert good.count(turn) == 2 and good.count(own) == 1
    for old, new, count, named in (
        (turn, '"model": "claude-sonnet-5-6"', 1, "claude-sonnet-5-6"),
        (turn, '"model": null', 1, "no model"),
        (turn, '"role": "assistant"', 2, "no model"),
        (own, json.dumps(sonnet), 1, "claude-sonnet-5-6"),
        (own, json.dumps({**sonnet, "modelId": driver.JUDGE_MODEL}), 1, "no model"),
        (own, "null", 1, "no model"),
    ):
        path.write_text(good.replace(old, new, count))
        with stops(f"model reminders name ['{named}'], not claude-opus-5-5 alone"):
            judged.check()
    lines = [line for line in good.splitlines(keepends=True) if own not in line]
    path.write_text("".join(lines))
    judged.check()


def test_the_judge_step_names_the_approved_system_prompt():
    """The runner stops at the first judge that reads another one."""
    text = Path(driver.__file__).read_text()
    assert '"AUDIT_SYSTEM_SHA256": JUDGE_SYSTEM_SHA256' in text
    assert re.search(r'JUDGE_SYSTEM_SHA256 = "[0-9a-f]{64}"\n', text)


@pytest.mark.parametrize(
    "change, message",
    [
        ({"verdicts": None}, "lists no verdicts"),
        ({"mock": 1}, "has keys ["),
        ({"note": "MOCK someone@example.com"}, "is public and names"),
        ({"verdicts": []}, "does not list each re-opened case once"),
        ({"counts": {}}, "are not the tally of its entries' groups"),
        ({"note": "MOCK"}, "'s note is not the one its entries give"),
    ],
)
def test_a_judge_record_that_says_something_else_is_refused(judged, change, message):
    with stops(driver.JUDGE_PROVENANCE_PATH):
        judged.check({**judged.record, **change})
    with pytest.raises(SystemExit, match=re.escape(message)):
        judged.check({**judged.record, **change})


def test_a_verdict_of_an_unlisted_account_or_runner_is_not_recorded(judged):
    path = judged.case / "verdict.meta.json"
    meta = json.loads(path.read_text())
    cases = judged.case.parent
    driver.write_json(path, {k: v for k, v in meta.items() if k != "judge_isolation"})
    with stops("the verdict is not isolated"):
        driver.judge_provenance_record(cases, judged.names)
    driver.write_json(path, {**meta, "judge_account_declared": "MOCK"})
    with stops("no provenance group for the declared account"):
        driver.judge_provenance_record(cases, judged.names)


def test_the_provenance_step_writes_a_checked_record(
    judged, tmp_path, monkeypatch, capsys
):
    target = tmp_path / "docs/judge_provenance.json"
    target.parent.mkdir()
    pending: list[str] = ["us__s1__snap"]
    monkeypatch.setattr(driver, "JUDGE_PROVENANCE", target)
    monkeypatch.setattr(driver, "rejudged_cases", lambda stage: judged.names)
    monkeypatch.setattr(driver, "load_seed", lambda stage: {})
    monkeypatch.setattr(driver, "validate_verdicts", lambda *a, **k: pending)
    args = SimpleNamespace(stage_dir=judged.case.parents[2])
    with stops("missing or invalid verdicts; run judge"):
        driver.write_judge_provenance(args)
    assert not target.exists()
    pending.clear()
    driver.write_judge_provenance(args)
    assert json.loads(target.read_text()) == json.loads(json.dumps(judged.record))
    assert "1 verdicts" in capsys.readouterr().out
    assert [path.name for path in target.parent.iterdir()] == [target.name]


def test_a_runner_that_stops_keeps_its_verdicts_and_says_how_to_go_on(
    tmp_path, monkeypatch
):
    def fails(*args, **kwargs):
        assert kwargs["env"]["AUDIT_PARALLEL"] == "1"
        assert kwargs["env"]["AUDIT_MODEL"] == driver.JUDGE_MODEL
        raise driver.subprocess.CalledProcessError(75, args[0])

    monkeypatch.setattr(driver, "load_seed", lambda stage: {})
    monkeypatch.setattr(driver, "validate_verdicts", lambda *a, **k: ["us__s1__snap"])
    monkeypatch.setattr(driver, "verify_rendered_audit", lambda *a: None, raising=False)
    monkeypatch.setattr(driver.subprocess, "run", fails)
    args = SimpleNamespace(stage_dir=tmp_path)
    with stops("stopped with exit code 75; 1 cases still need a verdict"):
        driver.judge(args, tmp_path)


def test_the_caller_can_not_change_what_is_judged_or_how(tmp_path, monkeypatch):
    """Of the runner's own settings, the caller's name the login's account and the
    program."""
    machine = {"AUDIT_ACCOUNT": "MOCK account", "AUDIT_CLAUDE_BIN": "/mock/claude"}
    judging = {
        "AUDIT_ONLY": "us__s1__snap",
        "AUDIT_EFFORT": "low",
        "AUDIT_MODEL": "MOCK",
        "AUDIT_PARALLEL": "9",
        "AUDIT_SYSTEM_SHA256": "0" * 64,
        "AUDIT_PYTHON": "/mock/python",
        "AUDIT_MOCK": "MOCK",
    }
    for name, value in {**machine, **judging, "MOCK_OTHER": "kept"}.items():
        monkeypatch.setenv(name, value)
    given = {}

    def stop(command, **options):
        given.update(options["env"])
        raise Reached

    monkeypatch.setattr(driver, "load_seed", lambda stage: {})
    monkeypatch.setattr(driver, "validate_verdicts", lambda *a, **k: [])
    monkeypatch.setattr(driver, "verify_rendered_audit", lambda *a: None, raising=False)
    monkeypatch.setattr(driver.subprocess, "run", stop)
    with pytest.raises(Reached):
        driver.judge(SimpleNamespace(stage_dir=tmp_path), tmp_path)
    assert given["MOCK_OTHER"] == "kept"
    assert {k: v for k, v in given.items() if k.startswith("AUDIT_")} == {
        **machine,
        "AUDIT_EFFORT": "xhigh",
        "AUDIT_MODEL": driver.JUDGE_MODEL,
        "AUDIT_PARALLEL": "1",
        "AUDIT_SYSTEM_SHA256": driver.JUDGE_SYSTEM_SHA256,
        "AUDIT_PYTHON": sys.executable,
    }


def test_the_judge_step_gives_up_after_three_passes(tmp_path, monkeypatch):
    import policybench.audit

    passes, renders = [], []
    out = {
        "hedged": pd.DataFrame({"case_id": ["us__s1__snap"]}),
        "missing": pd.DataFrame(),
    }
    monkeypatch.setattr(driver, "load_seed", lambda stage: {})
    monkeypatch.setattr(driver, "validate_verdicts", lambda *a, **k: [])
    monkeypatch.setattr(
        driver, "verify_rendered_audit", lambda *a: renders.append(1), raising=False
    )
    monkeypatch.setattr(driver.subprocess, "run", lambda *a, **k: passes.append(1))
    monkeypatch.setattr(policybench.audit, "collect_audit", lambda *args: out)
    args = SimpleNamespace(stage_dir=tmp_path)
    with stops("audit missing/hedged after three passes"):
        driver.judge(args, tmp_path)
    assert len(passes) == 3
    out["hedged"] = out["hedged"].iloc[:0]
    driver.judge(args, tmp_path)
    assert len(passes) == len(renders) == 4


# --- Triage -------------------------------------------------------------------------


@pytest.fixture
def triaging(tmp_path, monkeypatch):
    """triage() over MOCK collected rows and notes of two cases."""
    import policybench.adjudications as adjudications
    import policybench.audit
    import policybench.reference_exclusions as exclusions

    bundle = tmp_path / "bundle"
    (bundle / "annotations").mkdir(parents=True)
    (bundle / "annotations" / driver.ADJUDICATIONS).write_text("{}")
    base = {"country": "us", "variable": "snap"}
    rows = pd.DataFrame(
        [
            {**base, "scenario_id": s, "model": NEW, "failure_source": "llm_error"}
            for s in ("s1", "s2")
        ]
    )
    cases = pd.DataFrame(
        [
            {
                **base,
                "scenario_id": s,
                "wrong_model_count": 1,
                "reference_suspect": False,
            }
            for s in ("s1", "s2")
        ]
    )
    out = {
        "row": rows,
        "case": cases,
        "missing": pd.DataFrame(),
        "hedged": pd.DataFrame(),
    }
    excluded: set = set()
    verified: set = set()
    for name, value in {
        "validate_verdicts": lambda *a, **k: [],
        "load_seed": lambda stage: {},
        "rejudged_cases": lambda stage: frozenset(),
        "settled_cases": lambda stage: frozenset(),
        "stage_queued_amendments": lambda stage: None,
        "load_amendments": lambda *a: [],
        "stage_upgrade": lambda stage: {},
        "triage_items": lambda: [],
        "stage_adjudications": lambda *a, **k: {},
        "annotation_frames": lambda *a: (rows, cases),
        "verify_kept_annotations": lambda *a: None,
        "annotation_csv_text": lambda frame: "MOCK\n",
    }.items():
        monkeypatch.setattr(driver, name, value)
    monkeypatch.setattr(policybench.audit, "collect_audit", lambda *args: out)
    monkeypatch.setattr(adjudications, "verify_adjudications_applied", lambda *a: None)
    monkeypatch.setattr(adjudications, "verified_exclusion_keys", lambda *a: verified)
    monkeypatch.setattr(exclusions, "load_reference_exclusions", lambda path: {})
    monkeypatch.setattr(exclusions, "exclusion_keys", lambda value: excluded)
    args = SimpleNamespace(stage_dir=tmp_path)
    return SimpleNamespace(
        go=lambda: driver.triage(args, bundle),
        rows=rows,
        cases=cases,
        out=out,
        excluded=excluded,
        verified=verified,
        stage=tmp_path,
    )


def test_triage_ends_when_nothing_is_open(triaging, capsys):
    triaging.go()
    assert "Triage complete: 2 rows / 2 cases" in capsys.readouterr().out


def test_an_open_flag_or_class_stops_triage_and_names_its_case(triaging):
    """The stop says where the answer goes."""
    triaging.cases.loc[0, "reference_suspect"] = True
    triaging.rows.loc[1, "failure_source"] = "prompt_ambiguity"
    with stops("triage required on ['us__s1__snap', 'us__s2__snap']: read reference-"):
        triaging.go()
    with pytest.raises(SystemExit) as stop:
        triaging.go()
    # resolutions answers a decision that still stands. One that left the record
    # because its output is scored anew has its new decision among the others.
    _, others, standing = re.split(
        "write each decision in|resolutions take only", str(stop.value)
    )
    dates = ("triage_decided_on", "triage_adjudications_written_on")
    for name in ("triage_adjudications,", *dates):
        assert name in others and name not in standing
    for name in (
        "that --step adjudicate names",
        "sha256 of the verdict",
        "resolved_on",
    ):
        assert name in standing and name not in others
    assert "s1" in (triaging.stage / "reference-flags.csv").read_text()
    assert "s2" in (triaging.stage / "unresolved-rows.csv").read_text()


def test_an_excluded_cases_class_needs_no_decision(triaging):
    triaging.rows.loc[1, "failure_source"] = "reference_engine_defect"
    triaging.excluded.add(("s2", "snap"))
    with stops("adjudication exclusions differ from frozen scoring exclusions"):
        triaging.go()
    triaging.verified.add(("s2", "snap"))
    triaging.go()


def test_triage_refuses_an_audit_that_is_not_whole(triaging):
    triaging.cases.loc[0, "wrong_model_count"] = 2
    with stops("case wrong_model_count disagrees with collected rows"):
        triaging.go()
    triaging.out["hedged"] = pd.DataFrame({"case_id": ["us__s1__snap"]})
    with stops("missing/hedged audit; run judge"):
        triaging.go()


# --- The published figures -----------------------------------------------------------

STATE_TAX = "state_income_tax_before_refundable_credits"
CREDITS = "state_refundable_credits"
SMALL_OUTPUTS = [
    ("scenario_001", STATE_TAX, 4500.5),
    ("scenario_002", STATE_TAX, 789.75),
    ("scenario_003", CREDITS, 0.0),
    ("scenario_004", CREDITS, 100.0),
    ("scenario_004", STATE_TAX, 100.0),
    ("scenario_003", "snap", 2376.0),
    ("scenario_001", "snap", 0.0),
    ("scenario_003", "head_medicaid_eligible", 0.0),
    ("scenario_003", "child1_medicaid_eligible", 1.0),
    ("scenario_002", "snap", 480.0),
    ("scenario_001", CREDITS, 250.0),
    ("scenario_002", CREDITS, 310.0),
]
EARLIER = ("scenario_001", CREDITS)
DROPPED = [("scenario_002", "snap"), ("scenario_001", STATE_TAX)]
# An earlier drop is back with two accepted answers, a scored output has two, and
# a ruling corrects a reference. The engine moves another by half a cent.
RETURNED, SEVERAL = ("scenario_002", CREDITS), ("scenario_004", STATE_TAX)
CORRECTED = ("scenario_002", STATE_TAX)
MOVED = {("scenario_004", CREDITS): 100.005, CORRECTED: 798.0}
SMALL_READINGS = [
    accepted_answers(RETURNED[0], {CREDITS: 310.0}, {CREDITS: 340.0}),
    accepted_answers(SEVERAL[0], {STATE_TAX: 100.0}, {STATE_TAX: 90.0}),
]
# mock-far gives the second answer on both. Its 90 on scenario_004's credits is
# within 10% of 100 and not of 100.005.
SMALL_ANSWERS = {
    "mock-near": [4500, 789, 0, 100, 99, 2376, 0, 0, 1, 480, 250, 309.5],
    "mock-far": [4800, 798, 119, 90, 90, 2391, 5, 1, 0, 0, 240, 340],
    "mock-blank": [None, None, 0, None, 0, 0, None, 0, None, 470, 0, None],
    NEW_MODELS["opus"]: [4500, 791, 1, 55, 98, 2376, 0, 1, 1, 100, 250, 333],
    NEW_MODELS["sonnet"]: [0, 780, None, 100, 100, 2300, 0, 0, None, 480, 1, 310],
}


def small_record(key, code) -> dict:
    values = {(s, v): value for s, v, value in SMALL_OUTPUTS}
    return {**mock_drop(code, *key), "frozen_value": values[key]}


SMALL_EARLIER = [
    small_record(EARLIER, "reference_law_published_after_freeze"),
    small_record(RETURNED, "reference_depends_on_unlisted_input"),
]
SMALL_DROPS = [
    small_record(DROPPED[0], "reference_depends_on_unlisted_input"),
    small_record(DROPPED[1], "reference_engine_defect"),
]


@pytest.fixture(scope="module")
def small_board():
    """A MOCK board of three incumbents and the two new models on twelve outputs,
    published three ways: the base release's payload, this release's, and this
    release's answers on the base's references."""
    from policybench.analysis import analyze_no_tools, build_dashboard_payload
    from policybench.reference_exclusions import split_reference

    reference = pd.DataFrame(SMALL_OUTPUTS, columns=[*driver.KEY, "value"])
    moved = reference.copy()
    for key, value in MOVED.items():
        mask = (moved.scenario_id == key[0]) & (moved.variable == key[1])
        moved.loc[mask, "value"] = value
    scenarios = pd.DataFrame(
        {
            "scenario_id": reference.scenario_id.unique(),
            "country": "us",
            "num_adults": 1,
            "num_children": [0, 0, 1, 0],
            "state": ["WI", "WI", "NJ", "NJ"],
            "total_income": 50000,
        }
    )
    answers = pd.concat(
        [
            reference[driver.KEY].assign(model=model, prediction=values)
            for model, values in SMALL_ANSWERS.items()
        ],
        ignore_index=True,
    )
    new = answers.model.isin(NEW_MODELS.values())
    answers.loc[new, ["total_cost_usd", "total_tokens"]] = [0.25, 10.55]
    incumbents = answers[~new]

    def payload(grid, exclusions, engine, predictions, readings=None):
        scored, excluded = split_reference(grid, exclusions)
        country = build_dashboard_payload(
            scored,
            predictions,
            analyze_no_tools(
                scored, predictions, scenarios=scenarios, reference_readings=readings
            ),
            scenarios,
            policyengine_bundles={
                "us": {"model_version": engine.removeprefix(driver.ENGINE_PREFIX)}
            },
            excluded_reference=excluded,
            reference_exclusions=exclusions,
            reference_readings=readings,
        )
        return {"countries": {"us": country}}

    record = [SMALL_EARLIER[0], *SMALL_DROPS]
    return SimpleNamespace(
        reference=reference,
        moved=moved,
        scenarios=scenarios,
        answers=answers,
        record=record,
        live=payload(reference, SMALL_EARLIER, driver.BASE_ENGINE, incumbents),
        restored=payload(reference, SMALL_EARLIER, driver.BASE_ENGINE, answers),
        exported=payload(moved, record, driver.RELEASE_ENGINE, answers, SMALL_READINGS),
        export=lambda: payload(
            moved, record, driver.RELEASE_ENGINE, answers, SMALL_READINGS
        ),
    )


@pytest.fixture
def published(small_board, monkeypatch, tmp_path):
    """The payload build on the MOCK board. Nothing it checks is replaced but the
    exporter, whose three payloads a test can edit."""
    from policybench import dashboard_schema, full_run_export

    blobs = {
        driver.CSV_NAME: small_board.reference.to_csv(index=False).encode(),
        "scenarios.csv": small_board.scenarios.to_csv(index=False).encode(),
        "predictions.csv.gz": small_board.answers[
            ~small_board.answers.model.isin(NEW_MODELS.values())
        ],
    }

    def frame(name, **options):
        blob = blobs[name]
        if isinstance(blob, bytes):
            return pd.read_csv(io.BytesIO(blob), **options)
        return blob[options["usecols"]].reset_index(drop=True)

    us = tmp_path / "bundle/us"
    us.mkdir(parents=True)
    small_board.answers.to_csv(us / "predictions.csv", index=False)
    small_board.moved.to_csv(us / driver.CSV_NAME, index=False)
    small_board.scenarios.to_csv(us / "scenarios.csv", index=False)
    driver.write_json(us / driver.EXCLUSIONS_NAME, {"exclusions": small_board.record})
    driver.write_json(us / driver.READINGS_NAME, {"households": SMALL_READINGS})
    rescore(
        monkeypatch,
        returned=[RETURNED],
        listed=[RETURNED, SEVERAL],
        corrected=[CORRECTED],
    )
    boards = {
        name: json.loads(json.dumps(getattr(small_board, name)))
        for name in ("live", "restored", "exported")
    }
    boards["as_then"] = copy.deepcopy(boards["restored"])
    own = {"source": driver.FROM_ENGINE}
    boards["exported"]["countries"]["us"]["referenceCorrections"] = [
        {"scenarioId": CORRECTED[0], "variable": CORRECTED[1], **own}
    ]
    for name, value in {
        "corrected_references": lambda: {CORRECTED: {**own, "old": 0.0, "new": 1.0}},
        "BASE_MODELS": 3,
        "BOARD_MODELS": 5,
        "CARRIED_USAGE": {},
        "BASE_OUTPUTS": 12,
        "BASE_SCORED": 10,
        "RELEASE_SCORED": 9,
        "RELEASE_EXCLUSIONS": 3,
        "RELEASE_REFERENCE_SHA256": {
            driver.READINGS_NAME: driver.digest(us / driver.READINGS_NAME)
        },
        "UPGRADED_CASES": frozenset(map(driver.output_case, MOVED)),
        "base_snapshot_frame": frame,
        "base_exclusion_record": lambda: {"exclusions": SMALL_EARLIER},
        "release_exclusion_record": lambda: {"exclusions": small_board.record},
        "ruled_exclusions": lambda: SMALL_DROPS,
        "accepted_readings": lambda: SMALL_READINGS,
        "moved_references": lambda: MOVED,
        "changed_explanations": lambda: {},
        "export_on_base_references": lambda bundle, live, base_reader=False: boards[
            "as_then" if base_reader else "restored"
        ],
        "load_spec": lambda: {
            **spec(),
            "runs": {slug: {"spent_usd": 3.0} for slug in NEW_MODELS},
        },
    }.items():
        monkeypatch.setattr(driver, name, value)
    monkeypatch.setattr(
        full_run_export, "export_full_run", lambda *a, **k: boards["exported"]
    )
    monkeypatch.setattr(
        dashboard_schema, "validate_dashboard_payload", lambda *a, **k: []
    )

    def check(installed=True, **options):
        return driver._build_payload_in_scratch(
            tmp_path / "bundle",
            boards["live"],
            upgraded=driver.UPGRADED_CASES if installed else None,
            **options,
        )

    return SimpleNamespace(
        check=check,
        boards=boards,
        us=us,
        blobs=blobs,
        **{name: boards[name]["countries"]["us"] for name in boards},
    )


def stats_row(country, model):
    return next(row for row in country["modelStats"] if row["model"] == model)


def table_row(country, variable, model=None):
    table = "heatmap" if model else "programStats"
    return next(
        row
        for row in country[table]
        if row["variable"] == variable and row.get("model") == model
    )


def output_cells(country, key) -> dict:
    return country["scenarioPredictions"][key[0]][key[1]]


def test_the_small_board_passes_whole(published):
    """Every kind of change this release makes to an output, a move under a cent and
    two new models, with every check running."""
    country = published.check()["countries"]["us"]
    assert {row["n"] for row in country["modelStats"]} == {9}
    assert {row["n"] for row in published.live["modelStats"]} == {10}
    for key in DROPPED:
        cells = output_cells(country, key).values()
        assert not any(cell["scored"] for cell in cells)
    cells = [output_cells(country, key)["mock-far"] for key in (RETURNED, SEVERAL)]
    assert [cell["acceptedValue"] for cell in cells] == [340.0, 90.0]
    fixed = output_cells(country, CORRECTED)["mock-far"]
    assert fixed["groundTruth"] == 798.0 and "acceptedValue" not in fixed
    for cell in (*cells, fixed):
        assert cell["scored"] and cell["score"] == cell["exact"] == 100
        assert not any(name.startswith("excluded") for name in cell)
    assert output_cells(country, RETURNED)["mock-near"]["exact"] == 100


def test_the_last_releases_reader_is_its_own_for_a_while_only(tmp_path, monkeypatch):
    """MOCK: long decimals that pandas' own reader gives a last bit away, a saved
    answer among them, read through the export's own function."""
    from policybench import full_run_export, saved_csv

    names = dict.fromkeys(("model", *driver.KEY), "string")
    path, text = tmp_path / "predictions.csv", "101.00000000000001"
    path.write_text(f"model,scenario_id,variable,prediction,n\nm,001,v,{text},{text}\n")
    ways = {
        "plain": lambda: pd.read_csv(path, dtype=names),
        "export": lambda: full_run_export.load_predictions(tmp_path),
        "driver": lambda: driver.read_csv(path, dtype=names),
        "module": lambda: saved_csv.read_csv(path, dtype=names),
    }

    def read(way):
        [row] = ways[way]().to_dict("records")
        assert row["scenario_id"] == "001"
        return row["prediction"], row["n"]

    exact, plain = (float(text),) * 2, read("plain")
    assert exact[0] not in plain
    assert {read(way) for way in ways if way != "plain"} == {exact}
    holders = [m for m in sys.modules.values() if m and vars(m).get("read_csv")]
    before = [m.read_csv for m in holders]
    with pytest.raises(KeyError), driver.base_releases_reader():
        assert {read(way) for way in ways} == {plain}
        # A module that is loaded meanwhile doesn't keep the plain reader.
        late = SimpleNamespace(read_csv=saved_csv.read_csv)
        monkeypatch.setitem(sys.modules, "mock_late_module", late)
        raise KeyError
    assert late.read_csv is saved_csv.read_csv
    assert [m.read_csv for m in holders] == before
    assert {read(way) for way in ways if way != "plain"} == {exact}


def test_nothing_of_todays_reader_works_under_the_last_releases(tmp_path, monkeypatch):
    """MOCK: a whole export with today's converters and checks out of order."""
    from policybench import full_run_export, saved_csv
    from tests.test_accepted_readings_in_run import name_the_record, write_run

    us = write_run(tmp_path / "run", 1, "us")
    (us / "reference_readings.json").unlink()
    name_the_record(us)

    def export():
        return full_run_export.build_country(us, provenance=False)[0]

    def broken(*_, **__):
        raise ZeroDivisionError

    export()
    for name in ("_name", "_answer", "_refuse_misread"):
        monkeypatch.setattr(saved_csv, name, broken)
    with pytest.raises(ZeroDivisionError):
        export()
    with driver.base_releases_reader():
        assert export()["modelStats"]


def moved_floats(value, by):
    """``value`` with ``by`` applied to every float in it."""
    if isinstance(value, dict):
        return {name: moved_floats(x, by) for name, x in value.items()}
    if isinstance(value, list):
        return [moved_floats(x, by) for x in value]
    return by(value) if type(value) is float else value


BOARD_PARTS = ("modelStats", "heatmap", "scenarioPredictions", "scenarios")


def before_install(published) -> None:
    """The MOCK stage as prepare --early exports it: on the base's own references."""
    published.boards["exported"] = published.boards["restored"]
    published.us.joinpath(driver.EXCLUSIONS_NAME).write_text(
        json.dumps({"exclusions": SMALL_EARLIER})
    )
    path = published.us / driver.CSV_NAME
    path.write_bytes(published.blobs[driver.CSV_NAME])
    (published.us / driver.READINGS_NAME).unlink()


@pytest.mark.parametrize("installed", [True, False])
def test_the_last_boards_decimals_may_be_its_own_readers(published, installed):
    """The boards before version 1.2 were exported with a reader that can move the
    last bit of a long decimal. Read so again, the saved files give those figures,
    whether or not this release's references are in."""
    if not installed:
        before_install(published)
    for part in BOARD_PARTS:
        for board in (published.live, published.as_then):
            board[part] = moved_floats(
                board[part], lambda x: math.nextafter(x, math.inf)
            )
    published.check(installed)


@pytest.mark.parametrize("installed", [True, False])
@pytest.mark.parametrize("reader", ["both the same", "another", "elsewhere"])
@pytest.mark.parametrize("part", BOARD_PARTS)
def test_any_other_gap_to_the_last_board_stops(published, part, reader, installed):
    """However small it is: a figure that neither reader gives, or that the last
    release's reader gives in another place only."""
    if not installed:
        before_install(published)
    published.check(installed)
    held = published.live[part]
    published.live[part] = moved_floats(held, lambda x: math.nextafter(x, math.inf))
    assert held != published.live[part], f"{part} has no float"
    if reader == "another":
        published.as_then[part] = moved_floats(
            held, lambda x: math.nextafter(x, -math.inf)
        )
    elif reader == "elsewhere":
        for other in {*BOARD_PARTS} - {part}:
            published.as_then[other] = moved_floats(
                published.as_then[other], lambda x: math.nextafter(x, math.inf)
            )
    with pytest.raises(SystemExit):
        published.check(installed)


@pytest.mark.parametrize("fault", ["lost", "none", "another source", "one more"])
def test_the_payload_lists_the_corrections_as_the_rulings_do(published, fault):
    shown = published.exported["referenceCorrections"]
    if fault == "lost":
        del published.exported["referenceCorrections"]
    elif fault == "none":
        shown.clear()
    elif fault == "another source":
        shown[0]["source"] = ANOTHER_REASON
    else:
        shown.append({**shown[0], "variable": CREDITS})
    with stops("the payload's referenceCorrections are not "):
        published.check()


def test_the_payload_gives_each_other_reference_with_its_basis(published, monkeypatch):
    """The ones that the engine's own run doesn't give: none is called corrected."""
    rulings = {
        SEVERAL: (driver.FROM_WHOLE_DOLLARS, "whole dollars", "MOCK basis one"),
        RETURNED: (ANOTHER_REASON, "another reason", "MOCK basis two"),
    }
    ruled = {CORRECTED: {"source": driver.FROM_ENGINE, "old": 0.0, "new": 1.0}}
    ruled |= {k: {"source": x, "basis": why} for k, (x, _, why) in rulings.items()}
    monkeypatch.setattr(driver, "corrected_references", lambda: ruled)
    right = [
        {"scenarioId": key[0], "variable": key[1], "source": said, "basis": why}
        for key, (_, said, why) in sorted(rulings.items())
    ]
    published.exported["referenceDifferences"] = right
    published.check()
    first, second = right
    for wrong in (
        None,
        [],
        [first],
        [first, second, second],
        [second, first],
        [first, {**second, "source": first["source"]}],
        [first, {**second, "basis": first["basis"]}],
        [first, {k: v for k, v in second.items() if k != "basis"}],
    ):
        if wrong is None:
            del published.exported["referenceDifferences"]
        else:
            published.exported["referenceDifferences"] = wrong
        with stops("the payload's referenceDifferences are not "):
            published.check()


@pytest.mark.parametrize(
    "field, by",
    [("costUsd", 0.003), ("costPerHousehold", 0.001), ("totalTokens", 2)],
)
@pytest.mark.parametrize("fault", ["changed", "missing"])
def test_a_new_rows_cost_and_tokens_are_what_its_answers_add_up_to(
    published, field, by, fault
):
    """The spend is held to the cent by the gates' figure and to the last digit by
    the staged answers."""
    row = stats_row(published.exported, NEW)
    assert (row["costUsd"], row["costPerHousehold"]) == (3.0, 3.0 / 4)
    assert row["totalTokens"] == 126
    if fault == "missing":
        del row[field]
        message = field
    else:
        row[field] += by
        message = f"modelStats {NEW}.{field}: {row[field]} published, the saved rows"
    with stops(message):
        published.check()


@pytest.mark.parametrize("column", ["total_cost_usd", "total_tokens"])
def test_the_staged_answers_hold_the_usage_the_board_publishes(published, column):
    path = published.us / "predictions.csv"
    answers = pd.read_csv(path)
    answers.loc[answers.model == NEW, column] *= 2
    answers.to_csv(path, index=False)
    with stops("The separate recount disagrees with the payload"):
        published.check()


def reordered(weights: dict) -> dict:
    return {
        view: dict(reversed(list(table.items()))) for view, table in weights.items()
    }


def test_the_groups_may_come_in_another_order(published):
    """A drop can change which group a scored output names first. The weights are
    the same ones."""
    weights = published.exported["globalWeights"]
    published.exported["globalWeights"] = moved = reordered(weights)
    assert moved == weights and json.dumps(moved) != json.dumps(weights)
    published.check()


@pytest.mark.parametrize("fault", ["value", "sign", "text", "group", "view", "swap"])
def test_a_weight_that_differs_is_refused_in_any_order(published, fault):
    weights = published.exported["globalWeights"]
    changed = reordered(weights)
    view = next(name for name in changed if len(set(changed[name].values())) > 1)
    table = changed[view]
    low, high = min(table, key=table.get), max(table, key=table.get)
    assert driver.same_weights(changed, weights)
    if fault == "value":
        table[low] += 1e-9
    elif fault == "sign":
        table[low] = -table[low]
    elif fault == "text":
        table[low] = str(table[low])
    elif fault == "group":
        del table[low]
    elif fault == "view":
        del changed[view]
    else:
        table[low], table[high] = table[high], table[low]
    assert not driver.same_weights(changed, weights)


def test_every_reasons_count_of_drops_must_add_up(published):
    """The counts are checked reason by reason."""
    items = published.exported["referenceExclusions"]
    assert len({item["reasonCode"] for item in items}) == 3
    old = items[1]["reasonCode"]
    items[1]["reasonCode"] = items[2]["reasonCode"]
    with stops("the payload's drops by reason are"):
        published.check()
    items[1]["reasonCode"] = old
    items.pop()
    with stops("the payload's drops by reason are"):
        published.check()


def test_a_drops_own_words_must_be_the_records(published):
    item = published.exported["referenceExclusions"][-1]
    field = next(name for name in item if isinstance(item[name], str))
    item[field] += " MOCK"
    with pytest.raises(SystemExit):
        published.check()


ROSTER_FAULTS = {
    "a model short": (
        lambda p: p.exported["modelStats"].pop(),
        "export did not contain all 5 models",
    ),
    "a stranger": (
        lambda p: stats_row(p.exported, NEW).update(model="MOCK"),
        "export roster is not the incumbents plus the additions",
    ),
    "a base with a new model": (
        lambda p: stats_row(p.live, "mock-far").update(model=NEW),
        "base must hold the 3 incumbents only",
    ),
    "a count": (
        lambda p: stats_row(p.exported, "mock-far").update(n=10),
        "every model must be scored on 9 outputs",
    ),
    "no cost": (
        lambda p: stats_row(p.exported, NEW).pop("costUsd"),
        "a new model's row does not carry its gated cost",
    ),
    "a lost model on the base references": (
        lambda p: p.restored["modelStats"].pop(),
        "the export on the base references lost a model",
    ),
    "drift on the base references": (
        lambda p: stats_row(p.restored, "mock-far").update(score=0.0),
        "references put back, incumbent modelStats drift: ['mock-far']",
    ),
}


@pytest.mark.parametrize("fault", sorted(ROSTER_FAULTS))
def test_a_board_with_other_models_or_counts_is_refused(published, fault):
    edit, message = ROSTER_FAULTS[fault]
    edit(published)
    with stops(message):
        published.check()


def test_a_payload_the_schema_refuses_is_not_released(published, monkeypatch):
    from policybench import dashboard_schema

    monkeypatch.setattr(
        dashboard_schema, "validate_dashboard_payload", lambda *a, **k: ["MOCK"]
    )
    with stops("payload validation failed: ['MOCK']"):
        published.check()


@pytest.mark.parametrize("model", ["mock-near", "mock-far", "mock-blank", NEW])
def test_no_figure_of_any_model_may_drift(published, model):
    """An incumbent's figure is its stored answers', a new model's too."""
    published.check()
    row = stats_row(published.exported, model)
    for field in row.keys() & driver.MODEL_COLUMNS.keys() - {"n"}:
        if not isinstance(row[field], int | float):
            continue
        old = row[field]
        row[field] = old + 2e-6
        with pytest.raises(SystemExit):
            published.check()
        row[field] = old
    published.check()


@pytest.mark.parametrize("field", ["costUsd", "totalTokens", "latencySeconds"])
@pytest.mark.parametrize("fault", ["another value", "missing", "added", "moved"])
def test_an_incumbents_other_fields_are_the_base_releases_bytes(
    published, field, fault
):
    """No reference moves a model's cost, tokens or latency."""
    names = ("live", "restored", "exported")
    rows = [stats_row(getattr(published, name), "mock-far") for name in names]
    for row in rows:
        row.pop(field, None)
        if fault != "added":
            row[field] = 1.5
    published.check()
    row = rows[-1]
    if fault == "moved":
        row["model"] = row.pop("model")
    elif fault == "missing":
        del row[field]
    else:
        row[field] = 1.5000001
    with stops(
        f"a field no score decides is not {driver.BASE_RELEASE}'s in the rows of "
        "['mock-far']"
    ):
        published.check()


@pytest.mark.parametrize("field", sorted(driver.HIT_COLUMNS))
def test_the_same_mistake_in_the_scorer_and_the_export_is_caught(
    published, small_board, monkeypatch, field
):
    """The direct household weighting reads the answers, not the scorer. Here the
    scorer counts every answer to one output as right, in the payload and in the
    scoring it is checked against."""
    import policybench.analysis as analysis

    real, column = analysis.row_hit_scores, driver.HIT_COLUMNS[field]
    monkeypatch.setattr(
        analysis,
        "row_hit_scores",
        lambda variable, truth, answer: {
            **real(variable, truth, answer),
            **({column: 1.0} if variable == "snap" else {}),
        },
    )
    made = small_board.export()
    corrections = published.exported["referenceCorrections"]
    made["countries"]["us"]["referenceCorrections"] = corrections
    published.boards["exported"] = made
    for name in ("require_heatmap_rates", "require_program_stats"):
        monkeypatch.setattr(driver, name, lambda *a, **k: None)
    with stops(f".{field} disagrees with independent household weighting"):
        published.check()


def test_the_direct_count_reads_the_accepted_answer(published):
    """mock-far is right on the second answer to two outputs, and the direct count
    against the references alone would call both wrong."""
    for key in (RETURNED, SEVERAL):
        cell = output_cells(published.exported, key)["mock-far"]
        value = cell.pop("acceptedValue")
        groups = driver.scored_output_groups(published.exported)
        with stops("mock-far.exact disagrees with independent household weighting"):
            driver.require_exact_changes(published.exported, published.live, groups)
        cell["acceptedValue"] = value
    driver.require_exact_changes(published.exported, published.live, groups)


@pytest.mark.parametrize(
    "key, value",
    [
        (RETURNED, 333.0),
        (RETURNED, 310.0),
        (CORRECTED, 789.75),
        (("scenario_004", CREDITS), 100.0),
    ],
)
def test_a_cell_is_scored_only_on_an_answer_its_output_accepts(published, key, value):
    """That is another value than the reference, from the output's own list."""
    names = [m for m in SMALL_ANSWERS if m not in NEW_MODELS.values()]
    problems = functools.partial(
        driver.base_restoration_problems,
        published.boards["exported"],
        published.boards["live"],
        set(names),
        upgraded=driver.UPGRADED_CASES,
        explanations={},
    )
    assert problems() == []
    output_cells(published.exported, key)["mock-far"]["acceptedValue"] = value
    assert problems() == [
        f"scenarioPredictions {(*key, 'mock-far')} takes no accepted answer"
    ]


READING_FAULTS = {
    "no record in the folder": (
        lambda p: (p.us / driver.READINGS_NAME).unlink(),
        "reference_readings.json is not the record the payload was scored with",
    ),
    "a record the payload doesn't show": (
        lambda p: p.exported.pop("referenceReadings"),
        "reference_readings.json is not the record the payload was scored with",
    ),
    "a pick nobody shows": (
        lambda p: p.exported["readingPicks"]["mock-far"].pop("scenario_004"),
        "reference_readings.json is not the record the payload was scored with",
    ),
    "another model's pick": (
        lambda p: p.exported["readingPicks"].update(
            {NEW: dict(p.exported["readingPicks"]["mock-far"])}
        ),
        "readingPicks disagree with the saved predictions and this release's",
    ),
    "an accepted value where none is listed": (
        lambda p: output_cells(p.exported, CORRECTED)["mock-far"].update(
            acceptedValue=789.75
        ),
        f"scenarioPredictions {CORRECTED[0]} {CORRECTED[1]} mock-far reference, "
        "prediction or scoring status changed",
    ),
    "the old reason for a returned output": (
        lambda p: output_cells(p.exported, RETURNED)["mock-far"].update(
            driver.excluded_cell_fields(SMALL_EARLIER[1])
        ),
        f"scenarioPredictions {RETURNED[0]} {RETURNED[1]} mock-far reference, "
        "prediction or scoring status changed",
    ),
    "a returned output still unscored": (
        lambda p: output_cells(p.exported, RETURNED)["mock-far"].update(scored=False),
        f"scenarioPredictions {RETURNED[0]} {RETURNED[1]} mock-far reference, "
        "prediction or scoring status changed",
    ),
    "the old reference of a corrected output": (
        lambda p: output_cells(p.exported, CORRECTED)["mock-far"].update(
            groundTruth=789.75
        ),
        f"scenarioPredictions {CORRECTED[0]} {CORRECTED[1]} mock-far reference, "
        "prediction or scoring status changed",
    ),
    "a returned output in the payload's drops": (
        lambda p: p.exported["referenceExclusions"].append(
            p.live["referenceExclusions"][-1]
        ),
        "the payload's drops by reason are",
    ),
    "a rescored cell's score": (
        lambda p: output_cells(p.exported, RETURNED)["mock-far"].update(score=99.0),
        "disagrees with scorer",
    ),
    "a rescored cell's text": (
        lambda p: output_cells(p.exported, RETURNED)["mock-far"].update(MOCK="MOCK"),
        "disagrees with scorer",
    ),
}


@pytest.mark.parametrize("fault", READING_FAULTS)
def test_the_payload_shows_what_each_answer_was_scored_on(published, fault):
    edit, message = READING_FAULTS[fault]
    edit(published)
    with stops(message):
        published.check()


def test_the_export_scores_on_the_pinned_accepted_answers(
    published, tmp_path, monkeypatch
):
    """The base release's export takes a scratch copy of its own files. The accepted
    answers join it only with this release's references, and at their pin."""
    import release_20261006 as release

    seen = []

    def built(working, live, **options):
        names = {path.name for path in (working / "us").iterdir()}
        seen.append(driver.READINGS_NAME in names)
        return {}

    monkeypatch.setattr(release, "EXPORT_INPUTS", ("us/predictions.csv",))
    monkeypatch.setattr(driver, "require_combined_predictions", lambda bundle: None)
    monkeypatch.setattr(driver, "_build_payload_in_scratch", built)
    build = functools.partial(driver.build_payload, tmp_path / "bundle", {})
    path = published.us / driver.READINGS_NAME
    good = path.read_bytes()
    build(upgraded=frozenset())
    with stops(f"holds {driver.READINGS_NAME} beside {driver.BASE_RELEASE}'s"):
        build(upgraded=None)
    path.write_bytes(good + b"\n")
    missing = f"the stage's {driver.READINGS_NAME} is missing or off its pin"
    with stops(missing):
        build(upgraded=frozenset())
    path.unlink()
    with stops(missing):
        build(upgraded=frozenset())
    build(upgraded=None)
    assert seen == [True, False]


def test_the_recount_reads_the_pinned_accepted_answers(published):
    """It gets their hash from the driver's pin, and without one refuses a folder that
    holds any."""
    folder, pin = published.us, driver.RELEASE_REFERENCE_SHA256[driver.READINGS_NAME]
    driver.verify_recount(published.exported, folder, pin)
    for wrong in ("0" * 64, None):
        with pytest.raises(SystemExit, match=re.escape(driver.READINGS_NAME)):
            driver.verify_recount(published.exported, folder, wrong)


def test_the_scorers_figures_are_worked_out_again(published):
    stats_row(published.exported, "mock-far")["score"] += 1e-6
    with stops("mock-far.score disagrees with independent scoring"):
        published.check()


def test_the_separate_recount_runs_in_the_release_check(published, monkeypatch):
    """With every scorer check silenced, it still refuses."""
    for name in ("verify_release_scores", "base_restoration_problems"):
        monkeypatch.setattr(driver, name, lambda *a, **k: None)
    published.check()
    row = stats_row(published.exported, NEW)
    row["exact"] += 1
    with stops("The separate recount disagrees with the payload in"):
        published.check()
    row["exact"] -= 1
    path = published.us / "predictions.csv"
    path.write_text(path.read_text().replace("4800.0", "4500.0"))
    with stops("The separate recount disagrees with the payload in"):
        published.check()


GRID_FAULTS = {
    "a household": (
        lambda c: c["scenarioPredictions"].pop("scenario_001"),
        "scenarioPredictions households changed",
    ),
    "an output": (
        lambda c: c["scenarioPredictions"]["scenario_003"].pop("snap"),
        "scenarioPredictions outputs changed for scenario_003",
    ),
    "a model": (
        lambda c: c["scenarioPredictions"]["scenario_003"]["snap"].pop(NEW),
        "scenarioPredictions scenario_003 snap model keys changed",
    ),
    "a reference": (
        lambda c: c["scenarioPredictions"]["scenario_003"]["snap"][NEW].update(
            groundTruth=1
        ),
        "reference, prediction or scoring status changed",
    ),
    "an answer": (
        lambda c: c["scenarioPredictions"]["scenario_003"]["snap"]["mock-far"].update(
            prediction=1
        ),
        "reference, prediction or scoring status changed",
    ),
    "a scored output": (
        lambda c: c["scenarioPredictions"]["scenario_003"]["snap"][NEW].update(
            scored=False
        ),
        "reference, prediction or scoring status changed",
    ),
    "a scored drop": (
        lambda c: c["scenarioPredictions"]["scenario_002"]["snap"][NEW].update(
            scored=True
        ),
        "reference, prediction or scoring status changed",
    ),
    "a drop's reason": (
        lambda c: c["scenarioPredictions"]["scenario_002"]["snap"][NEW].update(
            excludedReason="MOCK"
        ),
        "reference, prediction or scoring status changed",
    ),
    "a condition": (
        lambda c: c["heatmap"][0].update(condition="tools"),
        "condition must be no_tools",
    ),
    "a repeated row": (
        lambda c: c["heatmap"].append(dict(c["heatmap"][0])),
        "duplicate heatmap row",
    ),
    "a missing row": (
        lambda c: c["heatmap"].pop(),
        "heatmap model or variable keys changed",
    ),
    "a program": (
        lambda c: c["programStats"].pop(),
        "programStats row count changed",
    ),
    "a program's rate": (
        lambda c: table_row(c, "snap").update(within1pct=1.0),
        "programStats snap disagrees on ['within1pct'",
    ),
    "a heatmap rate": (
        lambda c: table_row(c, "snap", NEW).update(score=1.0),
        f"heatmap {NEW} snap disagrees with scenarioPredictions on ['score']",
    ),
    "a heatmap field": (
        lambda c: table_row(c, "snap", NEW).update(MOCK=1.0),
        f"heatmap {NEW} snap disagrees with scenarioPredictions on fields",
    ),
    "the engine": (
        lambda c: c["policyengineBundles"]["us"].update(model_version="MOCK"),
        "policyengineBundles changed",
    ),
    "the failure slices": (
        lambda c: c["failureModes"].clear(),
        "failureModes disagree with the saved predictions",
    ),
    "an incumbent's cell": (
        lambda c: c["scenarioPredictions"]["scenario_003"]["snap"]["mock-far"].update(
            score=1.0
        ),
        "scenarioPredictions scenario_003 snap mock-far changed",
    ),
    "a moved cell": (
        lambda c: c["scenarioPredictions"]["scenario_004"][CREDITS]["mock-far"].update(
            score=1.0
        ),
        "disagrees with scorer",
    ),
    "an explanation": (
        lambda c: c["scenarioPredictions"]["scenario_003"]["snap"]["mock-far"].update(
            referenceExplanation="MOCK"
        ),
        "scenarioPredictions scenario_003 snap mock-far changed",
    ),
}


@pytest.mark.parametrize("fault", sorted(GRID_FAULTS))
def test_a_changed_cell_row_or_section_is_refused(published, fault):
    edit, message = GRID_FAULTS[fault]
    edit(published.exported)
    with stops(message):
        published.check()


def test_a_corrected_explanation_shows_on_every_answer_to_its_output(
    published, monkeypatch
):
    monkeypatch.setattr(
        driver, "changed_explanations", lambda: {("scenario_003", "snap"): "MOCK new"}
    )
    for name in ("live", "exported"):
        cells = getattr(published, name)["scenarioPredictions"]["scenario_003"]["snap"]
        for cell in cells.values():
            cell["referenceExplanation"] = "MOCK old"
    with stops("the payload is not"):
        published.check()
    for cell in cells.values():
        cell["referenceExplanation"] = "MOCK new"
    published.check()


def test_the_saved_answers_must_be_the_whole_grid(published):
    path = published.us / "predictions.csv"
    lines = path.read_text().splitlines(keepends=True)
    path.write_text("".join(lines[:-1]))
    with stops("incomplete or duplicate scored grid"):
        published.check()
    edited = [line.replace("4800", "4801") for line in lines]
    path.write_text("".join(edited))
    with stops("differs from saved row"):
        published.check()


def test_a_move_the_base_does_not_hold_is_refused(published, monkeypatch):
    board = published.boards["exported"]["countries"]["us"]
    monkeypatch.setattr(driver, "moved_references", lambda: {("x", "y"): 1.0})
    with stops("missing or repeated reference x y"):
        driver.verify_new_grid(published.us.parent, board, board)


def test_a_model_that_answers_a_program_nowhere_has_no_mean_error(published):
    """Its rates are 0, its mean error is null, and a 0 there is refused."""
    outputs = published.live["scenarioPredictions"]
    for scenario in outputs.values():
        for cells in scenario.values():
            cells["mock-far"]["prediction"] = None
    rows = [r for r in published.live["heatmap"] if r["model"] == "mock-far"]
    for row in rows:
        rates = {key: 0.0 for key, value in row.items() if type(value) is float}
        row.update(rates, mae=None, nParsed=0)
    groups = driver.scored_output_groups(published.live)
    driver.require_heatmap_rates(published.live, groups)
    rows[0]["mae"] = 0.0
    with stops("disagrees with scenarioPredictions on ['mae']"):
        driver.require_heatmap_rates(published.live, groups)


def test_the_base_references_admit_no_change(published):
    """Before install-references nothing may differ from the base release."""
    record = (published.us / driver.READINGS_NAME).read_bytes()
    before_install(published)
    (published.us / driver.READINGS_NAME).write_bytes(record)
    with stops(driver.READINGS_NAME):
        published.check(installed=False)
    (published.us / driver.READINGS_NAME).unlink()
    published.check(installed=False)
    # With either reader. A gap that only today's has is the last bit of a decimal.
    for board in (published.restored, published.as_then):
        row = stats_row(board, "mock-far")
        row["exact"] = math.nextafter(row["exact"], math.inf)
    with stops("incumbent modelStats drift: ['mock-far']"):
        published.check(installed=False)
    payload = published.boards["restored"]
    with stops("this release's references come with the changes they explain"):
        driver.base_restoration_problems(payload, payload, set(), upgraded=frozenset())
    with stops("this release's references come with the changes they explain"):
        driver.base_restoration_problems(
            payload, payload, set(), explanations={("s", "v"): "MOCK"}
        )


def test_a_reworded_case_frees_only_its_own_fields(published):
    cell = published.exported["scenarioPredictions"]["scenario_003"]["snap"]["mock-far"]
    cell["failureSource"] = "MOCK"
    case = "us__scenario_003__snap"
    with stops("the payload is not"):
        published.check()
    with stops("the payload is not"):
        published.check(reworded_notes=frozenset({case}))
    published.check(decided=frozenset({case}))
    published.check(reopened=frozenset({case}))
    cell["failureReason"] = "MOCK"
    with stops("the payload is not"):
        published.check(decided=frozenset({case}))


def test_queued_wording_the_release_leaves_out_is_refused(tmp_path, monkeypatch):
    import policybench.queued_wording as queued

    folder = tmp_path / "annotations"
    folder.mkdir()
    rows, notes = driver.ANNOTATION_CSV_NAMES
    (folder / rows).write_text("MOCK\n")
    (folder / notes).write_text("country,scenario_id,variable,case_annotation\n")
    (folder / driver.REFERENCE_EXPLANATIONS.name).write_text("MOCK\n")
    (folder / driver.ADJUDICATIONS).write_text('{"adjudications": []}')
    found: list[str] = []
    monkeypatch.setattr(queued, "load_queue", lambda path: {})
    monkeypatch.setattr(queued, "queue_problems", lambda *a, **k: found)
    driver.verify_queued_wording(tmp_path, {})
    found.append("MOCK problem")
    with stops("queued wording check failed on "):
        driver.verify_queued_wording(tmp_path, {})


# --- The whole release on a small board ---------------------------------------------


class Snapshot(type(Path())):
    """A MOCK snapshot folder that names its files as the repository's own."""

    def relative_to(self, other, *more):
        parts = self.parts[self.parts.index("snapshot") + 1 :]
        return SNAPSHOT_PATH.joinpath(*parts)


class SmallRelease:
    """A MOCK base release of one incumbent and a MOCK complete run of each new
    model, on the real references and decisions and the build's drops. The steps run
    through main as on release day; only the run gates, the paid judge and the base
    release's own hashes are stood in for. ``missed`` are more outputs the incumbent
    gets wrong, by the output."""

    INCUMBENT = "mock-one"
    SEED_TEMPLATE = driver.JUDGE_TEMPLATE_VERSION

    def __init__(self, root: Path, build, patch, missed=()):
        self.root, self.build, self.patch = root, build, patch
        self.today = dt.datetime.now(dt.timezone.utc)
        self.flagged: set[str] = set()
        self.rescored = driver.rescored_outputs()
        self.choose()
        self.missed[self.INCUMBENT] += [
            key for key in missed if key not in self.missed[self.INCUMBENT]
        ]
        self.write_base()
        self.write_runs()
        self.stand_ins()

    # The outputs, by what happens to each.
    def choose(self) -> None:
        entries = base_entries()
        decided = {driver.spec_key(entry) for entry in entries}
        ruled = [driver.spec_key(item) for item in self.build.drops]
        values = self.build.references
        amounts = iter(
            key
            for key, value in values.items()
            if key not in self.build.before.keys() | decided | {*ruled, *self.rescored}
            and value > 1000
            and not key[1].endswith("_eligible")
        )
        self.kept, self.joined, self.added, self.reworded, self.blank = (
            next(amounts) for _ in range(5)
        )
        self.decision = next(
            entry
            for entry in entries
            if not entry.get("excluded_from_scoring")
            and not entry.get("judge_reference_suspect")
            and entry["judge_model"] == driver.JUDGE_MODEL
            and driver.spec_key(entry) not in {*ruled, *self.rescored}
        )
        self.earlier = [e for e in entries if e.get("excluded_from_scoring")]
        self.drop = next(key for key in ruled if key not in decided)
        first = driver.base_adjudication_record()["exclusion_decisions"][0]
        self.first = driver.spec_key(first)
        self.missed = {
            self.INCUMBENT: [
                self.kept,
                self.joined,
                self.reworded,
                self.drop,
                driver.spec_key(self.decision),
                *map(driver.spec_key, self.earlier),
            ],
            NEW: [
                self.joined,
                self.added,
                driver.spec_key(self.decision),
                self.first,
            ],
            NEW_MODELS["sonnet"]: [],
        }

        # A case's prompt asks for every output group some model missed, so the base
        # misses one output of each, as the board's does.
        from policybench.analysis import output_group_id

        missed = self.missed[self.INCUMBENT]
        taken = decided | {*ruled, *self.rescored} | self.build.before.keys()
        taken.update(key for keys in self.missed.values() for key in keys)
        for group in dict.fromkeys(output_group_id(key[1]) for key in values):
            if group not in {output_group_id(key[1]) for key in missed}:
                missed.append(
                    next(
                        key
                        for key in values
                        if output_group_id(key[1]) == group
                        and key not in taken | {self.blank}
                    )
                )

    @staticmethod
    def a_miss(value: float, variable: str) -> float:
        return 1 - value if variable.endswith("_eligible") else value * 2 + 50

    def answers(self, frame: pd.DataFrame, model: str) -> pd.DataFrame:
        """The incumbent answered on the base release's references, and the new models
        know this release's."""
        keys = list(frame[driver.KEY].itertuples(index=False, name=None))
        wrong = set(self.missed[model])
        values = dict(self.build.references)
        if model != self.INCUMBENT:
            values |= driver.moved_references()
        frame["total_cost_usd"] = frame["estimated_cost_usd"]
        frame["prediction"] = [
            self.a_miss(values[key], key[1]) if key in wrong else values[key]
            for key in keys
        ]
        if model == NEW:
            blank = [keys.index(self.blank)]
            frame.loc[blank, "prediction"] = None
            frame.loc[blank, "error"] = "budget_exhausted_at_ceiling: MOCK"
        return frame

    def write_base(self) -> None:
        import release_20261006 as release

        import policybench.audit as audits
        from policybench.adjudications import apply_adjudications

        root = self.root
        self.snapshot = base_references(root / "snapshot")
        reference = pd.read_csv(self.snapshot / driver.CSV_NAME)
        frame = _mock_run_rows(reference, NEW).assign(model=self.INCUMBENT)
        frame["provider_resolved_model"] = self.INCUMBENT
        frame["failure_source"] = None
        frame = self.answers(frame, self.INCUMBENT)
        frame.to_csv(self.snapshot / "predictions.csv.gz", index=False)
        bundle = root / "base" / driver.RUN_NAME
        shutil.copytree(self.snapshot, bundle / "us")
        (bundle / "us/predictions.csv.gz").unlink()
        frame.to_csv(bundle / "us/predictions.csv", index=False)
        self.annotations = bundle / "annotations"
        self.annotations.mkdir()
        (self.annotations / driver.REFERENCE_EXPLANATIONS.name).write_bytes(
            base_blob(driver.REFERENCE_EXPLANATIONS)
        )
        self.grounding = root / "grounding.csv"
        facts = [f"MOCK grounding of {s} {v}" for s, v in self.build.references]
        reference[driver.KEY].assign(grounding=facts).to_csv(
            self.grounding, index=False
        )
        self.seed = root / "seed"
        audits.prepare_audit(
            bundle / "us",
            self.seed,
            grounding_lookup=driver.grounding_lookup(self.grounding, ()),
            template_version=self.SEED_TEMPLATE,
        )
        judged = {
            driver.case_id(entry): entry
            for entry in base_entries()
            if driver.spec_key(entry) in self.missed[self.INCUMBENT]
        }
        for item in self.manifest(self.seed):
            entry = judged.get(item["case_id"], {})
            verdict = _verdict(item["wrong_models"])
            verdict["case_failure_source"] = entry.get(
                "judge_failure_source", "llm_error"
            )
            verdict["case_failure_subtype"] = entry.get(
                "judge_failure_subtype", "thresholds_rates"
            )
            verdict["reference_suspect"] = bool(entry.get("judge_reference_suspect"))
            day = entry.get("judge_rejudged_on") or entry.get("judged_on_utc")
            judge = entry.get("judge_model", driver.JUDGE_MODEL)
            write_verdict(
                self.seed / "cases" / item["case_id"],
                verdict,
                judged_at_utc=f"{day or '2026-12-01'}T09:00:00+00:00",
                judge_model_requested=judge,
                judge_model_reported=[judge],
                judge_template_version=self.SEED_TEMPLATE,
            )
        record = driver.base_adjudication_record()
        record["adjudications"] = [
            entry
            for entry in record["adjudications"]
            if driver.case_id(entry) in judged
        ]
        (self.annotations / driver.ADJUDICATIONS).write_text(driver.record_text(record))
        out = audits.collect_audit(bundle / "us", self.seed)
        rows, cases, _ = apply_adjudications(
            out["row"],
            out["case"].rename(
                columns={
                    "case_failure_source": "case_failure_sources",
                    "case_failure_subtype": "case_failure_subtypes",
                }
            ),
            record["adjudications"],
        )
        for name, held in zip(driver.ANNOTATION_CSV_NAMES, (rows, cases), strict=True):
            (self.annotations / name).write_text(driver.annotation_csv_text(held))
        self.patch.setattr(release, "CARRIED_USAGE", {})
        self.patch.setattr(driver, "CARRIED_USAGE", {})
        self.live = release.export_payload(
            bundle, {"countries": {"us": {"modelStats": []}}}
        )
        self.payload = root / "payload.json"
        self.payload.write_text(json.dumps(self.live))

    @staticmethod
    def manifest(audit: Path) -> list[dict]:
        lines = (audit / "cases.jsonl").read_text().splitlines()
        return [m for m in map(json.loads, lines) if not m["parse_failure_only"]]

    def write_runs(self) -> None:
        from policybench.config import MODELS as registry

        reference = pd.read_csv(self.snapshot / driver.CSV_NAME)
        self.runs = self.root / "runs"
        for slug, model in NEW_MODELS.items():
            folder = self.runs / driver.run_paths()[slug]
            folder.mkdir(parents=True)
            self.answers(_mock_run_rows(reference, model), model).to_csv(
                folder / "predictions.csv", index=False
            )
            state = {
                "model": model,
                "completed": 100,
                "total": 100,
                "stopped_reason": None,
                "treatment_fingerprint": {"model_id": registry[model]},
            }
            driver.write_json(folder / "run_state.json", state)

    def stand_ins(self) -> None:
        import freeze_gpt61sol

        patch, root = self.patch, self.root
        stamp = self.today.strftime("%Y-%m-%d")
        text = explanation(self.reworded)
        value = driver.base_reference_values()[self.reworded]
        answer = f"The corrected answer is ${value:,.2f}."
        self.spec = {
            **spec(),
            "rulings": {name: "MOCK ruling." for name in spec()["rulings"]},
            "ruled_decided_on": max(i["decided_on"] for i in self.build.drops),
            "ruled_adjudications_written_on": stamp,
            "runs": {
                slug: {**block, "spent_usd": 0.001 * driver.BASE_OUTPUTS}
                for slug, block in spec()["runs"].items()
            },
            "wording": [
                {
                    **dict(zip(driver.KEY, self.reworded, strict=True)),
                    "old_sha256": driver.text_sha256(text),
                    "new": f"{answer} MOCK: {text}",
                    "states": answer,
                    "reason": "MOCK",
                }
            ],
            "restated_adjudications": [],
            "resolutions": [],
            "triage_adjudications": [],
        }
        served = {
            Path("annotations") / driver.RUN_NAME / name: self.annotations / name
            for name in driver.ANNOTATION_FILES
        }
        name = "predictions.csv.gz"
        served[SNAPSHOT_PATH / name] = self.snapshot / name
        real = driver.base_commit_blob
        pins, gate_record = root / "input_pins.json", root / "run_gates.json"
        gate_record.write_text("{}")
        gates = {
            slug: {
                "files_sha256": {
                    name: driver.digest(self.runs / path / name)
                    for name in driver.PINNED_INPUTS
                }
            }
            for slug, path in driver.run_paths().items()
        }
        seed = driver.seed_digest(self.seed)

        def committed_copy(path):
            return (
                pins if path == driver.INPUT_PINS_PATH else REPO / path
            ).read_bytes()

        for name, value in {
            "base_commit_blob": lambda path: (
                served[Path(path)].read_bytes() if Path(path) in served else real(path)
            ),
            "SNAPSHOT": Snapshot(self.snapshot),
            "ANNOTATIONS": self.annotations,
            "BASE": dataclasses.replace(
                driver.BASE,
                predictions_sha256=driver.digest(self.snapshot / "predictions.csv.gz"),
            ),
            "BASE_MODELS": 1,
            "BOARD_MODELS": 3,
            "GROUNDING_SHA256": driver.digest(self.grounding),
            "INPUT_PINS": pins,
            "JUDGE_PROVENANCE": root / "judge_provenance.json",
            "head_blob": committed_copy,
            "load_spec": lambda: self.spec,
            "checked_base_payload": lambda live: live,
            "live_pointer": lambda: {
                "tag": driver.BASE_TAG,
                "sha256": driver.BASE_SHA256,
            },
            "_published_seed_text": lambda: driver.seed_digest_text(seed),
            "validate_stage_path": lambda stage, sources: None,
            "verify_run_gates": lambda runs: None,
            "committed_run_gates": lambda: {"runs": gates},
            "repository_input_hashes": lambda: {},
            "RUN_GATES": gate_record,
        }.items():
            patch.setattr(driver, name, value)
        known = frozenset({driver.text_sha256(text)})
        patch.setattr(driver, "KNOWN_CORRECTIONS", known, raising=False)
        # The outside reader had this spec's explanations.
        self.build.review(driver.AUDIT_SHA256)
        clear_caches()
        patch.setattr(freeze_gpt61sol, "validate_treatment", lambda *args: None)
        run = driver.subprocess.run

        def judge(command, *args, **kwargs):
            if command[0] != "bash":
                return run(command, *args, **kwargs)
            audit = Path(command[-1])
            for item in self.manifest(audit):
                case = audit / "cases" / item["case_id"]
                if not (case / "verdict.json").is_file():
                    verdict = _verdict(item["wrong_models"])
                    verdict["rationale"] += " Judged for this release."
                    verdict["reference_suspect"] = item["case_id"] in self.flagged
                    write_verdict(case, verdict, judged_at_utc=self.today.isoformat())

        patch.setattr(driver.subprocess, "run", judge)

    def step(self, name: str, *options: str) -> None:
        paths = {
            "--runs-root": self.runs,
            "--stage-dir": self.root / "stage",
            "--audit-seed": self.seed,
            "--grounding": self.grounding,
            "--base-predictions": self.snapshot / "predictions.csv.gz",
            "--base-payload": self.payload,
        }
        given = [str(part) for pair in paths.items() for part in pair]
        if name == "prepare" and driver.FACTS.rehearsal:
            given.append("--rehearsal")
        driver.main(["--step", name, *given, *options])


@pytest.fixture
def small_release(tmp_path, build, monkeypatch):
    return SmallRelease(tmp_path / "small", build, monkeypatch)


def test_an_early_look_takes_the_last_boards_decimals(small_release):
    """prepare --early on a base that was exported with the last release's reader,
    whose decimals of the same saved files aren't all today's."""
    import release_20261006

    release, bundle = small_release, small_release.root / "base" / driver.RUN_NAME
    with driver.base_releases_reader():
        live = release_20261006.export_payload(
            bundle, {"countries": {"us": {"modelStats": []}}}
        )
    base, today = (x["countries"]["us"] for x in (live, release.live))
    assert base["scenarioPredictions"] != today["scenarioPredictions"]
    release.payload.write_text(json.dumps(live))
    release.step("pin-inputs")
    release.step("prepare", "--early")
    path = release.root / "stage" / f"data-board{driver.BOARD_MODELS}.json"
    shown = json.loads(path.read_text())["countries"]["us"]["scenarioPredictions"]
    for scenario, outputs in today["scenarioPredictions"].items():
        for variable, cells in outputs.items():
            cell = shown[scenario][variable][release.INCUMBENT]
            assert cell == cells[release.INCUMBENT]


def test_a_small_release_goes_through_every_step(small_release, capsys):
    """prepare to export, with every check of the driver running."""
    release, stage = small_release, small_release.root / "stage"
    case, decided = driver.output_case, driver.case_id(small_release.decision)
    for step in ("pin-inputs", "bind-seed", "prepare"):
        release.step(step)
    changes = json.loads((stage / driver.PROMPT_CHANGES).read_text())
    assert set(changes["changed"]) == {case(release.joined), decided}
    assert set(changes["added"]) == {case(release.added), case(release.first)}
    seeded = driver.seed_digest(release.seed)
    release.step("install-references")
    # A corrected explanation re-opens the case a model missed.
    changes = json.loads((stage / driver.PROMPT_CHANGES).read_text())
    reopened = {case(release.joined), case(release.reworded), decided}
    assert set(changes["changed"]) == reopened
    for step in ("judge", "provenance", "adjudicate", "triage", "export"):
        release.step(step)
    # Every kept verdict is the base release's, byte for byte.
    now = driver.seed_digest(stage / "audit")
    assert {name: now[name] for name in changes["kept"]} == {
        name: seeded[name] for name in seeded.keys() - reopened
    }
    bundle = stage / "publish" / driver.RUN_NAME
    record = json.loads((bundle / "annotations" / driver.ADJUDICATIONS).read_text())
    entries = {driver.case_id(entry): entry for entry in record["adjudications"]}
    assert entries[case(release.drop)]["excluded_from_scoring"] is True
    assert entries[case(release.first)]["previous_exclusion_decision"]
    kept = {k: v for k, v in release.decision.items() if k not in JUDGE_FIELDS}
    assert kept.items() <= entries[decided].items()
    assert len(record["exclusion_decisions"]) + sum(
        bool(entry.get("excluded_from_scoring")) for entry in entries.values()
    ) == (driver.RELEASE_EXCLUSIONS)
    # No miss was judged against another accepted answer, so no column says so.
    header = (bundle / "annotations" / driver.ANNOTATION_CSV_NAMES[0]).read_text()
    assert SCORED_AGAINST not in header.splitlines()[0].split(",")
    country = json.loads((bundle / "data.json").read_text())["countries"]["us"]
    rows = {row["model"]: row for row in country["modelStats"]}
    assert rows.keys() == {release.INCUMBENT, *NEW_MODELS.values()}
    assert {row["n"] for row in rows.values()} == {driver.RELEASE_SCORED}
    assert rows[NEW_MODELS["sonnet"]]["exact"] == 100 > rows[NEW]["exact"]
    assert rows[NEW]["nParsed"] == driver.RELEASE_SCORED - 1
    cells = country["scenarioPredictions"]
    text = release.spec["wording"][0]["new"]
    assert cells[release.reworded[0]][release.reworded[1]][release.INCUMBENT][
        "referenceExplanation"
    ] == (text)
    ready = json.loads((stage / "release-ready.json").read_text())
    assert ready["release_tag"] == driver.RELEASE_TAG
    assert ready["rehearsal"] is driver.FACTS.rehearsal
    assert ready["payload_sha256"] == driver.digest(bundle / "data.json")
    assert all(
        driver.digest(stage / name) == pin for name, pin in ready["files"].items()
    )
    # The record is rebuilt from the base release's, so the step can run again,
    # and a later step takes the stage's readiness away.
    path = bundle / "annotations" / driver.ADJUDICATIONS
    before = path.read_bytes()
    release.step("adjudicate")
    assert path.read_bytes() == before
    assert not (stage / "release-ready.json").exists()
    capsys.readouterr()


@pytest.fixture
def rescoring(tmp_path, build, monkeypatch):
    """A MOCK release with an output of each kind it scores in another way, each with
    a decision in the base release's record but the last four:

    - ``settled``: an earlier drop back with two answers, one the incumbent's
    - ``plain``: one back as it was, which the incumbent still misses
    - ``fixed``: one back with a corrected reference, still missed
    - ``first``: a drop nobody had missed, back, which a new model misses
    - ``decided``: a decided output with a corrected reference, still missed
    - ``right``: a corrected reference that makes the incumbent's answer right
    - ``several``: a scored output with two answers, still missed
    - ``stood``: a published value kept against the engine's, still missed
    - ``law``: a corrected reference the incumbent now misses
    """
    miss = SmallRelease.a_miss
    values, entries = build.references, base_entries()
    settled, plain, fixed = [
        driver.spec_key(entry)
        for entry in entries
        if entry.get("excluded_from_scoring")
        and values[driver.spec_key(entry)] > 100
        and not entry["variable"].endswith("_eligible")
    ][:3]
    first = driver.spec_key(driver.base_adjudication_record()["exclusion_decisions"][0])
    amounts = scored_amounts(build)
    held = {driver.spec_key(entry) for entry in entries}
    decided = [key for key in amounts if key in held][-1]
    stood, right, several, law = [key for key in amounts if key not in held][-4:]
    build.correct(fixed, values[fixed] + 40)
    build.correct(decided, values[decided] + 40)
    build.correct(right, miss(values[right], right[1]))
    build.correct(law, values[law] + 40, gives=values[law])
    build.correct(stood, values[stood], gives=0.0)
    build.accept(settled, other={settled: miss(values[settled], settled[1])})
    build.accept(several)
    build.bring_back(settled, driver.BY_READINGS)
    build.bring_back(fixed, driver.BY_CORRECTION)
    build.bring_back(plain)
    build.bring_back(first)
    build.seal()
    missed = (decided, right, several, stood)
    return SimpleNamespace(
        release=SmallRelease(tmp_path / "small", build, monkeypatch, missed),
        settled=settled,
        plain=plain,
        fixed=fixed,
        first=first,
        decided=decided,
        right=right,
        several=several,
        stood=stood,
        law=law,
    )


def test_a_release_that_rescores_outputs_goes_through_every_step(rescoring, capsys):
    release, case = rescoring.release, driver.output_case
    stage = release.root / "stage"
    for step in ("pin-inputs", "bind-seed", "prepare"):
        release.step(step)
    # Every output this release rescores loses its engine facts already here, on the
    # base release's references. The new models know the corrected ones, so they miss
    # some of the base release's.
    changes = json.loads((stage / driver.PROMPT_CHANGES).read_text())
    seeded = driver.seed_digest(release.seed)
    lost = set(map(case, release.rescored)) & seeded.keys()
    assert len(lost) == 7
    assert set(changes["changed"]) == {
        case(release.joined),
        driver.case_id(release.decision),
        *lost,
    }
    assert changes["settled"] == []
    release.step("install-references")
    printed = capsys.readouterr().out
    assert "2 settled; pending" in printed
    assert f"worked out with {driver.RELEASE_ENGINE}. The publication check" in printed
    changes = json.loads((stage / driver.PROMPT_CHANGES).read_text())
    again = {
        rescoring.plain,
        rescoring.fixed,
        rescoring.decided,
        rescoring.several,
        rescoring.stood,
    }
    assert set(changes["changed"]) == {
        case(release.joined),
        case(release.reworded),
        driver.case_id(release.decision),
        *map(case, again),
    }
    assert set(changes["added"]) == set(
        map(case, (release.added, rescoring.first, rescoring.law))
    )
    gone = set(map(case, (rescoring.settled, rescoring.right)))
    assert set(changes["settled"]) == gone
    assert not any((stage / "audit/cases" / name).exists() for name in gone)
    pending = json.loads((stage / "pending.json").read_text())
    assert set(pending) == {*changes["changed"], *changes["added"]}
    for step in ("judge", "provenance", "adjudicate", "triage", "export"):
        release.step(step)

    # The record drops the decisions on those outputs, and says how many.
    bundle = stage / "publish" / driver.RUN_NAME
    record = json.loads((bundle / "annotations" / driver.ADJUDICATIONS).read_text())
    held = map(
        driver.spec_key, (*record["adjudications"], *record["exclusion_decisions"])
    )
    assert not release.rescored & set(held)
    assert "took 5 earlier decisions out of this record" in record["date_conventions"]
    country = json.loads((bundle / "data.json").read_text())["countries"]["us"]
    assert {row["n"] for row in country["modelStats"]} == {driver.RELEASE_SCORED}
    assert {item["scenarioId"] for item in country["referenceReadings"]} == {
        release.build.open[0],
        rescoring.settled[0],
        rescoring.several[0],
    }

    sources = {
        **dict.fromkeys(
            (rescoring.fixed, rescoring.decided, rescoring.right), "engine"
        ),
        **dict.fromkeys((rescoring.law, rescoring.stood), "another reason"),
    }
    lists = {"referenceCorrections": [], "referenceDifferences": []}
    for (s, v), source in sorted(sources.items()):
        item = {"scenarioId": s, "variable": v, "source": source}
        if source == "engine":
            lists["referenceCorrections"].append(item)
        else:
            lists["referenceDifferences"].append({**item, "basis": "MOCK basis"})
    assert {name: country[name] for name in lists} == lists

    def cell(key):
        return output_cells(country, key)[release.INCUMBENT]

    values = release.build.references
    for key in (rescoring.settled, rescoring.right):
        assert cell(key)["exact"] == 100 and "annotation" not in cell(key)
    assert cell(rescoring.settled)["acceptedValue"] != values[rescoring.settled]
    assert cell(rescoring.law)["groundTruth"] == values[rescoring.law] + 40
    assert cell(rescoring.stood)["groundTruth"] == values[rescoring.stood]
    for key in (*again, rescoring.law):
        assert cell(key)["scored"] and cell(key)["exact"] == 0
        assert cell(key)["annotation"] and "acceptedValue" not in cell(key)
    ready = json.loads((stage / "release-ready.json").read_text())
    name = f"publish/{driver.RUN_NAME}/us/{driver.READINGS_NAME}"
    assert ready["files"][name] == driver.RELEASE_REFERENCE_SHA256[driver.READINGS_NAME]
    # The step can run again on its own output, and a stage without the accepted
    # answers goes nowhere.
    capsys.readouterr()
    release.step("install-references")
    assert "2 settled; pending verdicts (0): []" in capsys.readouterr().out
    held = (stage / name).read_bytes()
    for blob in (None, held + b"\n"):
        (stage / name).unlink(missing_ok=True)
        if blob is not None:
            (stage / name).write_bytes(blob)
        for step in ("judge", "provenance", "adjudicate", "triage", "export"):
            with stops(driver.READINGS_NAME):
                release.step(step)
    (stage / name).write_bytes(held)
    for step in ("judge", "provenance", "adjudicate", "triage", "export"):
        release.step(step)
    capsys.readouterr()


def test_a_miss_names_the_accepted_answer_it_was_judged_on(
    tmp_path, build, monkeypatch, capsys
):
    """Two outputs of one household rest on the same open fact. The incumbent has the
    second answer to one right, so its miss on the other is read against the second
    answer there too. The row annotations say so, and the payload keeps the note
    beside that answer."""
    held = {driver.spec_key(entry) for entry in base_entries()}
    keys = sorted(key for key in scored_amounts(build) if key not in held)
    first, other = next(
        pair for pair in itertools.pairwise(keys) if pair[0][0] == pair[1][0]
    )
    miss = SmallRelease.a_miss(build.references[first], first[1])
    build.accept(first, other, other={first: miss})
    build.seal()
    release = SmallRelease(tmp_path / "small", build, monkeypatch, (first, other))
    stage = release.root / "stage"
    for step in ("pin-inputs", "prepare", "install-references", "judge"):
        release.step(step)
    for step in ("provenance", "adjudicate", "triage"):
        release.step(step)
    path = stage / "publish" / driver.RUN_NAME / "annotations"
    rows = pd.read_csv(path / driver.ANNOTATION_CSV_NAMES[0], keep_default_na=False)
    named = rows[rows[SCORED_AGAINST] != ""]
    answer = build.references[other] + 25
    assert named[[*driver.KEY, "model", *ROW_VALUE_COLUMNS]].values.tolist() == [
        [
            *other,
            release.INCUMBENT,
            f"${build.references[other]:,.2f}",
            f"${answer:,.2f}",
        ]
    ]
    release.step("export")
    payload = json.loads((path.parent / "data.json").read_text())
    country = payload["countries"]["us"]
    miss = output_cells(country, other)[release.INCUMBENT]
    assert miss["acceptedValue"] == pytest.approx(answer) != miss["groundTruth"]
    assert miss["scored"] and miss["exact"] == 0
    (note,) = named["annotation"]
    assert miss["annotation"] == note.strip() != ""
    assert output_cells(country, first)[release.INCUMBENT]["exact"] == 100
    capsys.readouterr()


def test_the_base_releases_verdict_put_back_is_judged_again(rescoring, capsys):
    """The case of an output that returned as it was has a new prompt, without the
    engine's facts. The verdict on its old prompt doesn't stand, restored by hand or
    with a sidecar that names the new one."""
    release, stage = rescoring.release, rescoring.release.root / "stage"
    for step in ("pin-inputs", "prepare", "install-references", "judge"):
        release.step(step)
    path = Path("cases") / driver.output_case(rescoring.plain)
    case, old = stage / "audit" / path, release.seed / path
    for name in ("verdict.json", "verdict.meta.json"):
        shutil.copyfile(old / name, case / name)
    with stops("missing or invalid verdicts; run judge"):
        release.step("provenance")
    verdict = json.loads((old / "verdict.json").read_text())
    write_verdict(case, verdict, judged_at_utc=release.today.isoformat())
    with stops("missing or invalid verdicts; run judge"):
        release.step("provenance")
    capsys.readouterr()


# --- The engine facts a prompt leaves out --------------------------------------------


def with_facts(audit: Path) -> set[str]:
    """The judged cases of an audit whose prompts give their own engine facts."""
    found = set()
    for item in SmallRelease.manifest(audit):
        facts = f"MOCK grounding of {item['scenario_id']} {item['variable']}"
        text = (audit / "cases" / item["case_id"] / "prompt.md").read_text()
        if facts in text.splitlines():
            found.add(item["case_id"])
        else:
            assert "MOCK grounding" not in text
    return found


def test_a_rescored_output_loses_its_engine_facts_and_no_other_does(rescoring, capsys):
    """In every render: prepare's, install-references', and the one the judge step and
    the freeze hold the stage to. A case that keeps its verdict keeps its prompt byte
    for byte, facts included."""
    release, stage = rescoring.release, rescoring.release.root / "stage"
    judged = {item["case_id"] for item in release.manifest(release.seed)}
    assert with_facts(release.seed) == judged
    out = sorted(map(driver.output_case, release.rescored))
    seeded = driver.seed_digest(release.seed)
    release.step("pin-inputs")
    for step in ("prepare", "install-references", "judge"):
        release.step(step)
        now = {item["case_id"] for item in release.manifest(stage / "audit")}
        assert now & set(out)
        assert with_facts(stage / "audit") == now - set(out)
        receipt = json.loads((stage / "stage.json").read_text())
        assert receipt[driver.UNGROUNDED] == out
        changes = json.loads((stage / driver.PROMPT_CHANGES).read_text())
        assert changes["kept"] and not set(changes["kept"]) & set(out)
        for name in changes["kept"]:
            held = Path("cases") / name / "prompt.md"
            blob = (stage / "audit" / held).read_bytes()
            assert blob == (release.seed / held).read_bytes(), name
    driver.verify_rendered_audit(stage, seeded)
    # The file itself stays whole.
    copy = stage / driver.GROUNDING_COPY
    assert copy.read_bytes() == release.grounding.read_bytes()
    capsys.readouterr()


def test_a_grounding_lookup_only_loses_the_rows_it_is_told_to(tmp_path):
    path = tmp_path / "grounding.csv"
    path.write_text("scenario_id,variable,grounding\ns1,snap,MOCK a\ns2,snap,MOCK b\n")
    whole = {("s1", "snap"): "MOCK a", ("s2", "snap"): "MOCK b"}
    assert driver.grounding_lookup(path, ()) == whole
    left = driver.grounding_lookup(path, {("s1", "snap"), ("s9", "snap")})
    assert left == {("s2", "snap"): "MOCK b"}


def tree_bytes(folder: Path) -> dict[str, bytes]:
    files = (path for path in folder.rglob("*") if path.is_file())
    return {str(path.relative_to(folder)): path.read_bytes() for path in files}


def test_a_ruling_made_after_prepare_needs_a_new_stage(small_release, build, capsys):
    """Prepare has already dropped, or carried, the verdicts by the rows it left out."""
    release, stage = small_release, small_release.root / "stage"
    for step in ("pin-inputs", "prepare"):
        release.step(step)
    before = tree_bytes(stage)
    build.correct(release.kept, build.references[release.kept] + 40)
    build.seal()
    with stops(f"now: ['{driver.output_case(release.kept)}']; prepare a new stage"):
        release.step("install-references")
    assert tree_bytes(stage) == before
    capsys.readouterr()


def test_the_record_of_the_rows_left_out_is_checked_at_every_step(
    small_release, capsys
):
    release, stage = small_release, small_release.root / "stage"
    receipt = stage / "stage.json"
    for step in ("pin-inputs", "prepare"):
        release.step(step)

    def refused(*steps):
        good = json.loads(receipt.read_text())
        missing = {k: v for k, v in good.items() if k != driver.UNGROUNDED}
        for value in (missing, {**good, driver.UNGROUNDED: []}):
            driver.write_json(receipt, value)
            for step in steps:
                with stops("prepare a new stage"):
                    release.step(step)
        driver.write_json(receipt, good)

    refused("install-references")
    release.step("install-references")
    refused("judge")
    for step in ("judge", "provenance", "adjudicate", "triage"):
        release.step(step)
    refused("export")
    release.step("export")
    capsys.readouterr()


def test_a_case_without_its_facts_may_change_before_the_references_do(reopening):
    """Prepare renders on the base release's references, where nothing else may change
    an incumbent's prompt. No case it leaves without facts keeps its verdict."""
    audit, name = reopening.stage / "audit", "us__s0__snap"
    seeded = {
        case: item["prompt_sha256"]
        for case, item in json.loads((reopening.stage / "stage.json").read_text())[
            "seed"
        ].items()
    }
    assert name in driver.check_prompt_changes(audit, seeded)["kept"]
    with stops(f"no engine facts in its prompt any more: ['{name}']"):
        driver.check_prompt_changes(audit, seeded, ungrounded=frozenset({name}))
    (audit / "cases" / name / "prompt.md").write_text("MOCK: no facts\n")
    with stops("incumbent-only case prompts changed against the seed"):
        driver.check_prompt_changes(audit, seeded)
    changes = driver.check_prompt_changes(audit, seeded, ungrounded=frozenset({name}))
    assert name in changes["changed"]


@pytest.mark.parametrize("template", [1, 2])
def test_a_move_too_small_to_print_keeps_its_verdict(
    tmp_path, build, monkeypatch, capsys, template
):
    """An answer a model missed moves by less than the prompt shows. Its prompt and
    verdict stay, whichever template it was judged on, and the release goes on."""
    monkeypatch.setattr(SmallRelease, "SEED_TEMPLATE", template)
    release = SmallRelease(tmp_path / "small", build, monkeypatch)
    case = driver.output_case(release.kept)
    build.move(release.kept, 0.0001)
    build.seal()
    assert case in driver.reworked_cases()
    for step in ("pin-inputs", "prepare", "install-references"):
        release.step(step)
    stage = release.root / "stage"
    assert case in json.loads((stage / driver.PROMPT_CHANGES).read_text())["kept"]
    path = Path("cases") / case / "verdict.json"
    assert (stage / "audit" / path).read_bytes() == (release.seed / path).read_bytes()
    for step in ("judge", "provenance", "adjudicate", "triage", "export"):
        release.step(step)
    capsys.readouterr()


def test_a_move_nobody_approved_stops_before_the_judge(
    small_release, build, monkeypatch, capsys
):
    release, stage = small_release, small_release.root / "stage"
    for step in ("pin-inputs", "prepare"):
        release.step(step)
    build.engine[release.kept] += 0.5
    build.seal()
    with stops(f"engine {UNRULED}"):
        release.step("install-references")
    assert not driver.references_installed(stage)
    capsys.readouterr()


def test_no_edited_file_reaches_the_judge(small_release, capsys):
    """The judge step renders everything its runner reads again, from the pinned
    sources, and so does the export: a hash saved in the stage can be edited with
    the file it describes."""
    release, stage = small_release, small_release.root / "stage"
    for step in ("pin-inputs", "prepare", "install-references"):
        release.step(step)
    audit, held = stage / "audit", release.root / "held"
    receipt = (stage / "stage.json").read_text()
    shutil.copytree(audit, held)
    added, reworked = map(driver.output_case, (release.added, release.reworded))

    def edit(name):
        path = audit / name
        path.write_text(path.read_text() + "MOCK: lean this way.\n")

    def rebound():
        """The reworked case's prompt, with the hash the stage saved of it."""
        path = f"cases/{reworked}/prompt.md"
        value = json.loads(receipt)
        old = value["references_installed"]["reworked_prompt_sha256"]
        assert old[reworked] == _sha(audit / path)
        edit(path)
        old[reworked] = _sha(audit / path)
        driver.write_json(stage / "stage.json", value)

    def another_form():
        form = json.loads((audit / "schema.json").read_text())
        form["description"] = "MOCK: lean this way."
        driver.write_json(audit / "schema.json", form)

    def a_model_less():
        lines = (audit / "cases.jsonl").read_text().splitlines()
        items = [json.loads(line) for line in lines]
        next(i for i in items if i["case_id"] == added)["note"] = "MOCK"
        text = "".join(json.dumps(item) + "\n" for item in items)
        (audit / "cases.jsonl").write_text(text)

    faults = {
        "a new case's prompt": lambda: edit(f"cases/{added}/prompt.md"),
        "a reworked prompt and its hash": rebound,
        "the answer form": another_form,
        "the case list": a_model_less,
        "a case nobody listed": lambda: shutil.copytree(
            audit / "cases" / added, audit / "cases/us__scenario_951__mock"
        ),
    }
    through = []
    for name, fault in faults.items():
        fault()
        try:
            release.step("judge")
            through.append(name)
        except SystemExit as error:
            assert "the audit is not what the pinned answers" in str(error), name
        shutil.rmtree(audit)
        shutil.copytree(held, audit)
        (stage / "stage.json").write_text(receipt)
    assert through == []

    # After the judge, an edited prompt with a verdict written on it.
    for step in ("judge", "provenance", "adjudicate", "triage", "export"):
        release.step(step)
    case = audit / "cases" / added
    edit(f"cases/{added}/prompt.md")
    write_verdict(
        case,
        json.loads((case / "verdict.json").read_text()),
        judged_at_utc=release.today.isoformat(),
    )
    for step in ("provenance", "adjudicate", "triage"):
        release.step(step)
    with stops("the audit is not what the pinned answers"):
        release.step("export")
    capsys.readouterr()


def test_the_grounding_the_audit_is_rendered_from_is_pinned(small_release, capsys):
    release, stage = small_release, small_release.root / "stage"
    for step in ("pin-inputs", "prepare", "install-references"):
        release.step(step)
    path = stage / "grounding.csv"
    path.write_text(path.read_text().replace("MOCK grounding", "MOCK other", 1))
    with pytest.raises(SystemExit, match="grounding"):
        release.step("judge")
    path.unlink()
    with stops("the stage has no grounding.csv; prepare again"):
        release.step("judge")
    capsys.readouterr()


def test_open_questions_stop_the_release_until_the_spec_answers_them(
    small_release, capsys
):
    """A judge flags a decided case, a drop and a new case: the first needs a
    resolution, the ruling answers the second, and the third needs a decision."""
    release, stage = small_release, small_release.root / "stage"
    decided, added = driver.case_id(release.decision), driver.output_case(release.added)
    release.flagged = {decided, added, driver.output_case(release.first)}
    for step in ("pin-inputs", "prepare", "install-references", "judge", "provenance"):
        release.step(step)
    record = stage / "publish" / driver.RUN_NAME / "annotations" / driver.ADJUDICATIONS
    before = record.read_bytes()
    with stops("a new verdict says the key may be wrong on a case that is already"):
        release.step("adjudicate")
    assert record.read_bytes() == before
    stamp = release.today.strftime("%Y-%m-%d")
    verdict = stage / "audit/cases" / decided / "verdict.json"
    release.spec["resolutions"] = [
        {
            **{name: release.decision[name] for name in driver.KEY},
            "verdict_sha256": driver.digest(verdict),
            "reference_verdict": "affirmed",
            "reference_basis": "MOCK: why the reference stands.",
            "resolved_on": stamp,
        }
    ]
    release.step("adjudicate")
    with stops(f"triage required on ['{added}']: read reference-flags.csv"):
        release.step("triage")
    item = {**TRIAGE_ITEM, **dict(zip(driver.KEY, release.added, strict=True))}
    # Two waves may not share a day, unless they name one written day too.
    decided_now = triage_spec(stamp, {**item, "adjudicated_on": stamp})
    release.spec.update(
        {k: v for k, v in decided_now.items() if k.startswith("triage")}
    )
    for step in ("adjudicate", "triage", "export"):
        release.step(step)
    entries = {
        driver.case_id(entry): entry
        for entry in json.loads(record.read_text())["adjudications"]
    }
    assert entries[decided]["reference_verdict"] == "affirmed"
    assert entries[decided]["judge_reference_suspect"] is True
    assert entries[decided]["reasoning"] == release.decision["reasoning"]
    assert entries[added]["adjudicated_on"] == stamp
    restated = json.loads((stage / driver.RESTATED).read_text())["cases"]
    assert set(restated) == {decided}
    capsys.readouterr()


def test_a_step_out_of_order_or_on_a_changed_stage_is_refused(small_release, capsys):
    release, stage = small_release, small_release.root / "stage"
    receipt = stage / "stage.json"
    us = stage / "publish" / driver.RUN_NAME / "us"
    with stops("judge needs a prepared stage; run --step prepare"):
        release.step("judge")
    for step in ("pin-inputs", "prepare"):
        release.step(step)
    with stops("stage already prepared; use a fresh stage-dir"):
        release.step("prepare")
    with stops("run --step install-references"):
        release.step("judge")
    held = receipt.read_text()
    driver.write_json(
        receipt, {k: v for k, v in json.loads(held).items() if k != "seed"}
    )
    with stops("stage.json does not bind the audit seed"):
        release.step("install-references")
    receipt.write_text(held)
    release.step("install-references")
    # An interrupted install can run again.
    release.step("install-references")

    path = us / "predictions.csv"
    answers = path.read_bytes()
    path.write_bytes(answers + b" ")
    with stops("staged input missing or changed: publish/"):
        release.step("judge")
    path.write_bytes(answers)

    held = receipt.read_text()
    good = json.loads(held)["references_installed"]

    def installed(**changes):
        value = {**json.loads(held), "references_installed": {**good, **changes}}
        driver.write_json(receipt, value)

    name = driver.output_case(release.reworded)
    for wrong in ({"engine_version": "MOCK"}, {"rescored_cases": []}):
        installed(**wrong)
        with stops("the stage does not record the pinned "):
            release.step("judge")
    files = json.loads(held)["files"]
    accepted = f"publish/{driver.RUN_NAME}/us/{driver.READINGS_NAME}"
    assert files.pop(accepted) == good["sha256"][driver.READINGS_NAME]
    driver.write_json(receipt, {**json.loads(held), "files": files})
    with stops(f"stage.json does not record ['{accepted}']"):
        release.step("judge")
    installed(reworked_prompt_sha256={})
    with stops("references_installed does not bind the prompts this release rebuilt"):
        release.step("judge")
    installed(reworked_prompt_sha256={name: "0" * 64})
    with stops(f"reworked case {name}'s prompt.md is missing or off its bound hash"):
        release.step("judge")
    receipt.write_text(held)
    copy_path = stage / driver.BUILD_COPY / driver.CSV_NAME
    blob = copy_path.read_bytes()
    copy_path.write_bytes(b"MOCK")
    with stops(f"staged {driver.BUILD_COPY}/{driver.CSV_NAME} is missing or off its"):
        release.step("judge")
    copy_path.write_bytes(blob)
    # The scoring copy is not in stage.json's files; its own pin holds it.
    (stage / "scoring" / driver.CSV_NAME).write_bytes(b"MOCK")
    with stops("staged scoring reference_outputs.csv does not match its pin"):
        release.step("judge")
    capsys.readouterr()


def test_installing_needs_the_stage_and_the_grounding(tmp_path, monkeypatch):
    args = SimpleNamespace(stage_dir=tmp_path, grounding=None)
    with stops("install-references requires --grounding"):
        driver.install_references(args)
    args.grounding = tmp_path / "grounding.csv"
    args.grounding.write_text("MOCK")
    monkeypatch.setattr(driver, "GROUNDING_SHA256", driver.digest(args.grounding))
    with stops("install-references needs a prepared stage"):
        driver.install_references(args)
    with stops("stage lacks stage.json; run --step prepare"):
        driver.stage_upgrade(tmp_path)


def test_a_prompt_that_is_not_the_rebuilt_one_is_refused(small_release, monkeypatch):
    import policybench.audit as audits

    for step in ("pin-inputs", "prepare"):
        small_release.step(step)
    monkeypatch.setattr(
        audits, "render_case_prompt", lambda case, template_version: "MOCK"
    )
    monkeypatch.setattr(audits, "prepare_audit", lambda *args, **kwargs: [])
    with stops("prompt.md disagrees with its rebuilt hash"):
        small_release.step("install-references")


def test_prepare_needs_its_read_only_sources(tmp_path, monkeypatch):
    monkeypatch.setattr(driver, "verify_upgrade", lambda: None)
    monkeypatch.setattr(driver, "discover_new_models", lambda runs: [])
    monkeypatch.setattr(driver, "verify_run_gates", lambda runs: None)
    args = SimpleNamespace(
        stage_dir=tmp_path,
        partial=False,
        early=False,
        runs_root=tmp_path,
        audit_seed=None,
        grounding=None,
    )
    with stops("prepare needs --audit-seed and --grounding (read-only sources)"):
        driver.prepare(args)


def test_a_missing_repository_input_is_named(tmp_path):
    with stops("Repository input is missing: pyproject.toml"):
        driver.repository_input_hashes(tmp_path)


STAGE = ["--stage-dir", "stage"]
RUNS = ["--runs-root", "runs"]


@pytest.mark.parametrize(
    "argv, message",
    [
        (["--partial", *RUNS, *STAGE], "--partial requires --early"),
        (["--step", "judge", "--early", *STAGE], "--early only applies to prepare"),
        (
            ["--step", "judge", "--rehearsal", *STAGE],
            "--rehearsal only applies to prepare; the stage remembers it",
        ),
        (["--step", "pin-inputs"], "pin-inputs requires --runs-root"),
        (["--step", "bind-seed"], "bind-seed requires --audit-seed"),
        (["--step", "adjudicate", *STAGE], "adjudicate requires --audit-seed"),
        (["--step", "triage"], "triage requires --stage-dir"),
        (["--step", "restate"], "invalid choice: 'restate'"),
    ],
)
def test_the_command_line_names_what_is_missing(capsys, argv, message):
    with pytest.raises(SystemExit):
        driver.parse_args(argv)
    assert message in capsys.readouterr().err


def test_prepare_says_whether_the_facts_are_stand_ins(monkeypatch, capsys):
    for rehearsal in (True, False):
        facts = dataclasses.replace(driver.FACTS, rehearsal=rehearsal)
        monkeypatch.setattr(driver, "FACTS", facts)
        right = ["--rehearsal"] if rehearsal else []
        assert driver.parse_args([*RUNS, *STAGE, *right]).rehearsal is rehearsal
        with pytest.raises(SystemExit):
            driver.parse_args([*RUNS, *STAGE, *([] if rehearsal else ["--rehearsal"])])
        message = "prepare needs --rehearsal" if rehearsal else "drop --rehearsal"
        assert message in capsys.readouterr().err
