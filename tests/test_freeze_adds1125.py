"""The board additions' freeze (scripts/freeze_adds1125.py) and verdict
dating step (scripts/date_adds1125_judge_verdicts.py).

MOCK DATA: stages, receipts and gate records below are synthetic; base files
come from git at the base commit. Nothing freezes, renders, dates a real
stage or calls a provider.
"""

from __future__ import annotations

import ast
import copy
import hashlib
import json
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "scripts"))

import date_adds1125_judge_verdicts as dating  # noqa: E402
import finish_adds1125 as driver  # noqa: E402
import freeze_adds1125 as freeze  # noqa: E402

EXCLUSIONS = "reference_exclusions.json"
BOUND = f"publish/{driver.RUN_NAME}/us/{EXCLUSIONS}"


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
    return driver.exclusions_text(driver.base_exclusion_record())


def test_the_stage_scores_on_the_bases_exclusion_record(tmp_path):
    stage, receipt = _stage(tmp_path, base_text())
    assert (
        freeze.verify_base_exclusions(stage, receipt, base_text())
        == driver.BASE_REFERENCE_SHA256[EXCLUSIONS]
    )


def test_an_exclusion_record_that_is_not_the_bases_is_refused(tmp_path):
    record = driver.base_exclusion_record()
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


def test_verify_receipt_and_main_read_the_run_gates():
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
    assert "verify_run_gates_bound" in calls["verify_receipt"]
    assert "verify_receipt" in calls["main"]
    assert "verify_base_exclusions" in calls["main"]
    assert "validate_treatment" in calls["main"]


# --- The spec and the version description --------------------------------------


def test_the_freeze_refuses_the_specs_snapshot_placeholder():
    """The committed spec holds "[LEAD: ...]" for the snapshot day until the
    lead fills it at the freeze."""
    assert driver.load_spec()["snapshot_date"].startswith("[LEAD")
    with pytest.raises(SystemExit, match="snapshot_date"):
        freeze.release_spec(driver.RELEASE_TAG)


def test_the_freeze_takes_a_filled_spec_that_names_this_release(monkeypatch):
    spec = {**driver.load_spec(), "snapshot_date": "2026-11-26"}
    monkeypatch.setattr(driver, "load_spec", lambda: spec)
    assert freeze.release_spec(driver.RELEASE_TAG) == spec
    with pytest.raises(SystemExit, match="another release"):
        freeze.release_spec("dashboard-data-20261127")


def test_the_live_description_keeps_its_counts_and_names_57_models():
    """Release 20261111's description counts its 50 records by engine; this
    release adds none, so only the model count and snapshot label change."""
    exclusions = driver.base_exclusion_record()["exclusions"]
    base = json.loads(driver.base_commit_blob(freeze.VERSIONS))
    (live,) = [v for v in base["versions"] if v["id"] == base["default"]]
    assert (
        freeze.count_exclusions(live["description"], exclusions)
        == (live["description"])
    )
    out = freeze.release_versions(base, exclusions, "2026-11-26")
    (new,) = [v for v in out["versions"] if v["id"] == out["default"]]
    assert new["description"] == live["description"].replace(
        " - 52 models", " - 57 models"
    )
    assert new["snapshotLabel"] == "Snapshot 2026-11-26"
    assert freeze.release_versions(out, exclusions, "2026-11-26") == out


# --- Kept code: identical to Fable 5.2's freeze -------------------------------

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
    "dating_preview",
    "verify_references",
    "verify_explanations",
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
    "count_exclusions",
    "release_versions",
    "manifest_problems",
    "verify_committed_references",
    "verify_frozen",
    "configure_freezer",
)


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


# --- The dating step: release 20261111's two waves filled ----------------------


def base_waves() -> dict:
    return copy.deepcopy(dating.base_evidence()["wave_releases"])


def test_fill_release_names_pr_260s_merge():
    assert dating.fill_release() == {
        "commit": driver.BASE_COMMIT,
        "release": "dashboard-data-20261111",
        "pull_request": 260,
        "committed_on": "2026-11-13",
    }


def test_the_base_waves_are_filled_once_and_kept_after():
    waves = base_waves()
    assert list(waves) == dating.BASE_WAVES
    assert [w for w in waves if waves[w]["commit"] is None] == list(dating.FILL_WAVES)
    out = dating.base_wave_releases(waves)
    for wave in dating.FILL_WAVES:
        assert out[wave] == dating.fill_release()
    for wave in dating.BASE_WAVES[:7]:
        assert out[wave] == waves[wave]
    # A second pass reads the filled form and keeps it.
    assert dating.base_wave_releases(out) == out
    # This release's own uncommitted waves from an earlier pass are dropped.
    later = {
        **out,
        "2026-11-27": {"commit": None, "release": driver.RELEASE_TAG},
    }
    assert dating.base_wave_releases(later) == out


@pytest.mark.parametrize("wave", ["2026-10-14", "2026-11-01"])
def test_a_changed_base_wave_is_refused(wave):
    waves = base_waves()
    waves[wave] = {**waves[wave], "pull_request": 999}
    with pytest.raises(SystemExit, match="are not"):
        dating.base_wave_releases(waves)


def test_no_triage_decision_adds_no_wave():
    record = driver.base_adjudication_record()
    assert dating.new_waves(record, driver.load_spec()) == {}


def test_kept_dating_code_is_fable52s():
    rename = {"20261111": "20261027", "adds1125": "fable52"}
    mine = _functions(REPO / "scripts/date_adds1125_judge_verdicts.py", rename)
    theirs = _functions(REPO / "scripts/date_fable52_judge_verdicts.py", {})
    for name in (
        "case_id",
        "bound_verdict",
        "judge_disagreements",
        "committed_record",
        "recorded_written_day",
        "bound_provenance",
        "reopened_decisions",
        "base_evidence",
        "verify_base_cases",
        "updated_evidence",
        "main",
    ):
        assert mine[name] == theirs[name], name


# --- Committed wording amendments survive the freeze ---------------------------


def test_the_committed_amendments_survive_unchanged_without_a_stage_list(tmp_path):
    """Release 20261111's committed record (Terra's 1,578 amendments) is what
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
