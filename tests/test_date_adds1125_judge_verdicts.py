"""The board additions' verdict dating step
(scripts/date_adds1125_judge_verdicts.py).

This release rules no exclusion, so the step adds no ruled wave. It fills
release 20261111's two uncommitted waves (2026-11-01 and 2026-11-11) with
that release's merge, and restates each committed decision on a case the
five new models re-opened.

MOCK DATA: the decision, its verdict, its sidecar and the provenance record
below are synthetic and live in pytest's temporary directory, and a test that
pairs the spec with release 20261111's record or evidence reads a copy with no
triage decision (no_triage). Release 20261111's evidence is read from git at
the base commit and only read.
"""

from __future__ import annotations

import ast
import copy
import hashlib
import importlib.util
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


@pytest.fixture
def no_triage(monkeypatch) -> dict:
    """MOCK: the committed spec with no triage decision, for the tests that
    pair it with release 20261111's record or evidence, read from git at
    BASE_COMMIT. That record holds no triage wave, so a decision the lead
    records at design step 5 would stop them; on this copy it moves no pin
    here (review r4, r4-round-diff-1). tests/test_finish_adds1125.py's
    test_the_release_names_its_tag_base_and_five_models pins the committed
    spec's empty list."""
    spec = {**driver.load_spec(), "triage_adjudications": []}
    monkeypatch.setattr(driver, "load_spec", lambda: copy.deepcopy(spec))
    return spec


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


def test_no_triage_decision_adds_no_wave(no_triage):
    record = driver.base_adjudication_record()
    assert dating.new_waves(record, no_triage) == {}
    assert dating.new_waves(record) == {}


def test_a_wave_beyond_the_bases_without_triage_is_refused(no_triage):
    record = {"adjudications": [{**ENTRY, "adjudicated_on": "2026-11-26"}]}
    with pytest.raises(SystemExit, match="but the record names"):
        dating.new_waves(record, no_triage)


# --- The filled waves' decisions: what PR #260 published (review r1, r1-freeze-3)

FILLED = {
    "us__scenario_122__state_refundable_credits": "2026-11-01",
    "us__scenario_039__federal_income_tax_before_refundable_credits": "2026-11-11",
    "us__scenario_100__state_refundable_credits": "2026-11-11",
    "us__scenario_101__federal_income_tax_before_refundable_credits": "2026-11-11",
}


def filled_evidence() -> dict:
    """Release 20261111's evidence after this step, with no wave of its own
    (the MOCK spec of no_triage, which each test calling this requests, lists
    no triage decision): the stage is not read."""
    return dating.updated_evidence(
        dating.base_evidence(),
        Path("MOCK-unread-stage"),
        driver.base_adjudication_record(),
    )


@pytest.mark.usefixtures("no_triage")
def test_every_decision_of_a_committed_wave_names_what_its_release_published():
    """tests/test_adjudications.py's rule, on the filled evidence: a committed
    wave's release published the verdict each of its decisions reviewed."""
    evidence = filled_evidence()
    waves = evidence["wave_releases"]
    assert all(waves[wave]["commit"] for wave in waves)
    record = driver.base_adjudication_record()["adjudications"]
    for entry in record:
        assert "published" in evidence["cases"][dating.case_id(entry)], entry
    fill = dating.fill_release()
    found = {}
    for entry in record:
        if entry["adjudicated_on"] in dating.FILL_WAVES:
            case = dating.case_id(entry)
            found[case] = entry["adjudicated_on"]
            assert evidence["cases"][case]["published"] == {
                "release": "dashboard-data-20261111",
                "commit": fill["commit"],
                "judge_model": entry["judge_model"],
                "case_failure_source": entry["judge_failure_source"],
                "case_failure_subtype": entry["judge_failure_subtype"],
                "judged_on_utc": entry.get("judged_on_utc"),
            }
    assert found == FILLED
    base = dating.base_evidence()["cases"]
    assert {
        case: {k: v for k, v in found.items() if case not in FILLED or k != "published"}
        for case, found in evidence["cases"].items()
    } == base


@pytest.mark.usefixtures("no_triage")
def test_each_filled_case_publishes_release_20261111s_current_verdict():
    """Review r3, r3-tests-docs-3: the fill derives 'published' from each
    decision's own judge fields, so the test above shares its source. Release
    20261111's dating evidence at BASE_COMMIT records each case's current
    verdict on its own ('current': judge, classes, judged_at_utc); each
    filled case's published verdict must be that one."""
    evidence = filled_evidence()
    base = dating.base_evidence()["cases"]
    for case in FILLED:
        published = evidence["cases"][case]["published"]
        current = base[case]["current"]
        assert {
            "judge_model": published["judge_model"],
            "case_failure_source": published["case_failure_source"],
            "case_failure_subtype": published["case_failure_subtype"],
            "judged_on_utc": published["judged_on_utc"],
        } == {
            "judge_model": current["judge_model"],
            "case_failure_source": current["case_failure_source"],
            "case_failure_subtype": current["case_failure_subtype"],
            "judged_on_utc": current["judged_at_utc"][:10],
        }, case


@pytest.mark.parametrize(
    "tag, label",
    [
        ("dashboard-data-20261126", "20261126"),
        ("dashboard-data-20261126b", "20261126"),
        ("dashboard-data-20261201", "20261201"),
    ],
)
def test_the_output_is_named_for_the_tags_day(monkeypatch, tag, label):
    """Review r3, r3-freeze-5: a suffixed tag names the file by its day.
    Review r4, r4-round-diff-2: OUT itself, from a copy of the module loaded
    under each MOCK tag, so round 3's RELEASE_TAG[-8:] fails on the suffixed
    one."""
    assert dating.release_day_label(tag) == label
    assert dating.OUT.name == (
        f"judge_verdicts_{dating.release_day_label(driver.RELEASE_TAG)}.json"
    )
    loaded = dating_under_tag(monkeypatch, tag)
    assert loaded.driver is driver
    assert loaded.OUT == dating.ROOT / "docs/adds1125" / f"judge_verdicts_{label}.json"


def dating_under_tag(monkeypatch, tag: str):
    """A fresh copy of the dating script, loaded while driver.RELEASE_TAG is
    the MOCK ``tag``; the imported module, the tag and sys.path are restored
    after the test."""
    monkeypatch.setattr(driver, "RELEASE_TAG", tag)
    monkeypatch.setattr(sys, "path", list(sys.path))
    name = "date_adds1125_judge_verdicts_mock_tag"
    found = importlib.util.spec_from_file_location(
        name, REPO / "scripts/date_adds1125_judge_verdicts.py"
    )
    module = importlib.util.module_from_spec(found)
    monkeypatch.setitem(sys.modules, name, module)
    found.loader.exec_module(module)
    return module


@pytest.mark.parametrize(
    "tag", ["dashboard-data-2026112", "dashboard-data-20261126bb", "data-20261126"]
)
def test_a_tag_outside_the_freezes_form_names_no_file(monkeypatch, tag):
    with pytest.raises(SystemExit, match="is not dashboard-data-YYYYMMDD"):
        dating.release_day_label(tag)
    with pytest.raises(SystemExit, match="is not dashboard-data-YYYYMMDD"):
        dating_under_tag(monkeypatch, tag)


@pytest.mark.usefixtures("no_triage")
def test_a_second_pass_keeps_the_filled_evidence():
    evidence = filled_evidence()
    again = dating.updated_evidence(
        copy.deepcopy(evidence),
        Path("MOCK-unread-stage"),
        driver.base_adjudication_record(),
    )
    assert again == evidence


@pytest.mark.parametrize(
    "edit",
    [
        lambda found: found["published"].update(judge_model="MOCK judge"),
        lambda found: found.update(MOCK="field"),
    ],
    ids=["another published verdict", "another field"],
)
@pytest.mark.usefixtures("no_triage")
def test_a_filled_case_off_the_fill_is_refused(edit):
    evidence = filled_evidence()
    edit(
        evidence["cases"][
            "us__scenario_101__federal_income_tax_before_refundable_credits"
        ]
    )
    with pytest.raises(SystemExit, match="are not release 20261111's"):
        dating.updated_evidence(
            evidence, Path("MOCK-unread-stage"), driver.base_adjudication_record()
        )


def test_a_base_wave_written_after_its_release_was_committed_is_refused(
    monkeypatch,
):
    """Terra's check, restored: release 20261111's waves were written on
    2026-11-11, before PR #260's merge on 2026-11-13."""
    base = dating.base_evidence()
    assert {
        base["wave_releases"][wave]["adjudications_written_on"]
        for wave in dating.FILL_WAVES
    } == {"2026-11-11"}
    late = copy.deepcopy(base)
    late["wave_releases"]["2026-11-11"]["adjudications_written_on"] = "2026-11-14"
    monkeypatch.setattr(dating, "base_evidence", lambda: copy.deepcopy(late))
    with pytest.raises(SystemExit, match="were written after its release"):
        dating.base_wave_releases(copy.deepcopy(late["wave_releases"]))


def test_the_release_scripts_name_no_earlier_release_in_their_code():
    """Outside docstrings, no string of the three scripts names Fable 5.2's
    release or its folder: each such literal was a pin of the fork's base."""
    stale = []
    for name in (
        "finish_adds1125.py",
        "freeze_adds1125.py",
        "date_adds1125_judge_verdicts.py",
    ):
        tree = ast.parse((REPO / "scripts" / name).read_text())
        docstrings = {
            id(node.body[0].value)
            for node in ast.walk(tree)
            if isinstance(node, ast.Module | ast.FunctionDef | ast.ClassDef)
            and node.body
            and isinstance(node.body[0], ast.Expr)
            and isinstance(node.body[0].value, ast.Constant)
        }
        stale += [
            (name, node.lineno, node.value[:60])
            for node in ast.walk(tree)
            if isinstance(node, ast.Constant)
            and isinstance(node.value, str)
            and id(node) not in docstrings
            and any(
                literal in node.value
                for literal in ("20261027", "fable52", "Fable 5.2", "2026-10-27")
            )
        ]
    assert stale == []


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
def stage(tmp_path, monkeypatch, no_triage):
    """A MOCK exported stage whose receipt binds a provenance record that
    names CASE as re-opened, on the MOCK spec of no_triage."""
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
    fills = dating.fill_published(fill)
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
    assert written["cases"] == {
        case: {**found, **({"published": fills[case]} if case in fills else {})}
        for case, found in before["cases"].items()
    }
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
        "main",
    ],
)
def test_kept_dating_code_is_fable52s(name):
    rename = {"20261111": "20261027", "adds1125": "fable52"}
    mine = _functions(REPO / "scripts/date_adds1125_judge_verdicts.py", rename)
    theirs = _functions(REPO / "scripts/date_fable52_judge_verdicts.py", {})
    assert mine[name] == theirs[name]
    # Review r1, r1-tests-docs-11: the renaming would hide a stale literal.
    own = _functions(REPO / "scripts/date_adds1125_judge_verdicts.py", {})[name]
    assert "20261027" not in own and "fable52" not in own
