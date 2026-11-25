"""The board additions' verdict dating step
(scripts/date_adds1125_judge_verdicts.py).

This release rules no exclusion, so the step adds no ruled wave. It fills
release 20261111's two uncommitted waves (2026-11-01 and 2026-11-11) with
that release's merge, and restates each committed decision on a case the
five new models re-opened.

MOCK DATA: the decision, its verdict, its sidecar and the provenance record
below are synthetic and live in pytest's temporary directory. Release
20261111's evidence is read from git at the base commit and only read.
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

EVIDENCE_PATH = dating.EVIDENCE.relative_to(REPO)
ENTRY = {
    "country": "us",
    "scenario_id": "scenario_900",
    "variable": "snap",
    "adjudicated_on": "2026-10-14",
    "judge_model": driver.JUDGE_MODEL,
    "judge_failure_source": "llm_error",
    "judge_failure_subtype": "thresholds_rates",
    "judged_on_utc": "2026-11-26",
    "judge_reference_suspect": False,
}
CASE = "us__scenario_900__snap"


def sha(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def base_waves() -> dict:
    return copy.deepcopy(dating.base_evidence()["wave_releases"])


# --- Release 20261111's two waves, filled with its merge ----------------------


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


def test_a_wave_beyond_the_bases_without_triage_is_refused():
    record = {"adjudications": [{**ENTRY, "adjudicated_on": "2026-11-26"}]}
    with pytest.raises(SystemExit, match="but the record names"):
        dating.new_waves(record, driver.load_spec())


# --- Restatements: each committed decision on a re-opened case ----------------


def write_verdict(stage: Path, **changes) -> dict:
    """A MOCK verdict for CASE and its sha256-binding sidecar."""
    folder = stage / "audit" / "cases" / CASE
    folder.mkdir(parents=True, exist_ok=True)
    verdict = {
        "case_failure_source": "llm_error",
        "case_failure_subtype": "thresholds_rates",
        "reference_suspect": False,
        **changes,
    }
    raw = json.dumps(verdict).encode()
    (folder / "verdict.json").write_bytes(raw)
    meta = {
        "verdict_sha256": sha(raw),
        "judge_model_requested": driver.JUDGE_MODEL,
        "judged_at_utc": "2026-11-26T03:04:05Z",
    }
    (folder / "verdict.meta.json").write_text(json.dumps(meta))
    return meta


@pytest.fixture
def stage(tmp_path, monkeypatch):
    """A MOCK exported stage whose receipt binds a provenance record that
    names CASE as re-opened."""
    record = tmp_path / "judge_provenance.json"
    record.write_text(json.dumps({"verdicts": [{"case_id": CASE}]}))
    monkeypatch.setattr(driver, "JUDGE_PROVENANCE", record)
    stage = tmp_path / "stage"
    stage.mkdir()
    (stage / "release-ready.json").write_text(
        json.dumps(
            {
                "judge_provenance": {
                    "path": driver.JUDGE_PROVENANCE_PATH,
                    "sha256": sha(record.read_bytes()),
                }
            }
        )
    )
    return stage


def test_a_reopened_decision_is_restated_with_its_bound_verdict(stage):
    meta = write_verdict(stage)
    out = dating.restatements(stage, {"adjudications": [ENTRY]})
    assert out["release"] == driver.RELEASE_TAG
    assert out["base_commit"] == driver.BASE_COMMIT
    assert out["cases"] == {
        CASE: {
            "judge_model": driver.JUDGE_MODEL,
            "case_failure_source": "llm_error",
            "case_failure_subtype": "thresholds_rates",
            "reference_suspect": False,
            "judged_at_utc": meta["judged_at_utc"],
            "verdict_sha256": meta["verdict_sha256"],
        }
    }
    assert "restate nothing" not in out["note"]


def test_a_verdict_its_sidecar_does_not_bind_is_refused(stage):
    write_verdict(stage)
    (stage / "audit/cases" / CASE / "verdict.json").write_text("{}")
    with pytest.raises(SystemExit, match="the sidecar does not bind this verdict"):
        dating.restatements(stage, {"adjudications": [ENTRY]})


def test_a_decision_that_does_not_name_its_verdict_is_refused(stage):
    write_verdict(stage, case_failure_source="reference_error")
    with pytest.raises(SystemExit, match="does not name its verdict"):
        dating.restatements(stage, {"adjudications": [ENTRY]})


def test_no_decision_on_a_reopened_case_stops_the_step(stage):
    write_verdict(stage)
    other = {**ENTRY, "scenario_id": "scenario_901"}
    with pytest.raises(SystemExit, match="no committed decision is on a re-opened"):
        dating.restatements(stage, {"adjudications": [other]})


def test_a_provenance_record_the_receipt_does_not_bind_is_refused(stage):
    write_verdict(stage)
    driver.JUDGE_PROVENANCE.write_text(json.dumps({"verdicts": []}))
    with pytest.raises(SystemExit, match="is not the judge provenance record"):
        dating.restatements(stage, {"adjudications": [ENTRY]})


def test_the_step_fills_the_base_waves_and_writes_both_files(
    stage, tmp_path, monkeypatch
):
    """main on the MOCK stage, with ROOT moved to tmp_path so both outputs
    land there: the restatements name the re-opened decision, and the
    evidence is release 20261111's with its two waves filled and no new
    wave. The base evidence and the fill are read from git first, since
    they read the repository at ROOT."""
    write_verdict(stage)
    known, fill = dating.base_evidence(), dating.fill_release()
    monkeypatch.setattr(dating, "base_evidence", lambda: copy.deepcopy(known))
    monkeypatch.setattr(dating, "fill_release", lambda: dict(fill))
    base = driver.base_commit_blob(EVIDENCE_PATH)
    evidence = tmp_path / EVIDENCE_PATH
    evidence.parent.mkdir(parents=True)
    evidence.write_bytes(base)
    out = tmp_path / dating.OUT.relative_to(REPO)
    out.parent.mkdir(parents=True)
    monkeypatch.setattr(dating, "ROOT", tmp_path)
    monkeypatch.setattr(dating, "EVIDENCE", evidence)
    monkeypatch.setattr(dating, "OUT", out)
    monkeypatch.setattr(dating, "committed_record", lambda: {"adjudications": [ENTRY]})
    dating.main(["--stage-dir", str(stage)])
    assert list(json.loads(out.read_text())["cases"]) == [CASE]
    written = json.loads(evidence.read_text())
    before = json.loads(base)
    assert written["cases"] == before["cases"]
    assert list(written["wave_releases"]) == dating.BASE_WAVES
    for wave in dating.FILL_WAVES:
        assert written["wave_releases"][wave] == fill


# --- Kept code: identical to Fable 5.2's dating step --------------------------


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


@pytest.mark.parametrize(
    "name",
    [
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
    ],
)
def test_kept_dating_code_is_fable52s(name):
    rename = {"20261111": "20261027", "adds1125": "fable52"}
    mine = _functions(REPO / "scripts/date_adds1125_judge_verdicts.py", rename)
    theirs = _functions(REPO / "scripts/date_fable52_judge_verdicts.py", {})
    assert mine[name] == theirs[name]
