"""The board additions' verdict dating step
(scripts/date_adds1125_judge_verdicts.py).

This release rules no exclusion, so the step adds no ruled wave. It fills
release 20261111's two uncommitted waves (2026-11-01 and 2026-11-11) with
that release's merge, and restates each committed decision on a case the
five new models re-opened.

MOCK DATA: the decision, its verdict, its sidecar and the provenance record
below are synthetic and live in pytest's temporary directory, and a test that
pairs the spec with release 20261111's record or evidence reads a copy with no
triage decision (no_triage). The triage-wave tests (review r5,
r5-round-diff-1) read a copy with one MOCK triage decision (triage_spec),
whose case, verdict and sidecar are synthetic too. Review r6's tests add a
second MOCK triage decision on a case release 20261111's evidence lists
(LISTED_CASE): the case id is that evidence's, and its decision, verdict and
sidecar are synthetic. Release 20261111's record and evidence are read from
git at the base commit and only read.
"""

from __future__ import annotations

import ast
import copy
import datetime as dt
import hashlib
import importlib.util
import json
import re
import sys
from pathlib import Path
from unittest import mock

import pytest
from hypothesis import example, given, settings
from hypothesis import strategies as st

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
    return bound_stage(tmp_path, monkeypatch, [CASE])


def bound_stage(root: Path, monkeypatch, reopened: list[str]) -> Path:
    """``root``/stage, a MOCK exported stage whose receipt binds a MOCK
    provenance record, ``root``/judge_provenance.json, that names the cases
    ``reopened`` as re-opened; driver.JUDGE_PROVENANCE points at it."""
    record = root / "judge_provenance.json"
    record.write_text(json.dumps({"verdicts": [{"case_id": c} for c in reopened]}))
    monkeypatch.setattr(driver, "JUDGE_PROVENANCE", record)
    stage = root / "stage"
    stage.mkdir(exist_ok=True)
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


# --- This release's triage wave (review r5, r5-round-diff-1) -----------------
#
# Fable 5.2's tests of new_waves' per-wave checks (its ruled wave's), ported to
# the triage wave, the one wave this release can add: the wave decides exactly
# the spec's cases, the spec names a real written day, the wave was not
# written before it was decided, and the record's date conventions state the
# spec's day (review r1, M14). Then updated_evidence's branch that adds the
# wave. MOCK: the triage decision, its case, its verdict and its sidecar, and
# the spec, the committed one with the decision and its two days
# (triage_spec). The record is release 20261111's, from git at BASE_COMMIT,
# with the decision appended by driver.triage_adjudications, as
# tests/test_freeze_adds1125.py's _record_stage(written=...) builds it.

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
TRIAGE_JUDGED_AT = "2026-11-26T09:00:00Z"
# Review r6, r6-round-diff-1: a second MOCK triage decision, on the first case
# release 20261111's evidence lists and its record does not decide
# (listed_undecided_cases). The base evidence gives that case 'current',
# 'previous' and 'published', and driver.triage_adjudications refuses only a
# case the record decides, so the wave can decide it. TRIAGE_CASE is in no
# base file.
LISTED_ITEM = {
    **TRIAGE_ITEM,
    "scenario_id": "scenario_003",
    "variable": "federal_income_tax_before_refundable_credits",
}
LISTED_CASE = "us__scenario_003__federal_income_tax_before_refundable_credits"


def triage_spec(
    written=TRIAGE_DAY, decided: str = TRIAGE_DAY, items=(TRIAGE_ITEM,)
) -> dict:
    """MOCK: the committed spec with the triage decisions ``items`` (the one
    on TRIAGE_CASE by default), dated by the wave ``decided`` and written on
    ``written``."""
    spec = json.loads((REPO / driver.SPEC_PATH).read_text())
    spec.update(
        triage_adjudications=[{**item, "adjudicated_on": decided} for item in items],
        triage_decided_on=decided,
        triage_adjudications_written_on=written,
    )
    return spec


def write_triage_case(cases: Path, case: str = TRIAGE_CASE, **verdict_changes) -> dict:
    """A MOCK verdict for ``case`` (TRIAGE_CASE by default) that flags its
    reference, judged at TRIAGE_JUDGED_AT, and its sha256-binding sidecar,
    which is returned."""
    folder = cases / case
    folder.mkdir(parents=True, exist_ok=True)
    verdict = {
        "reference_suspect": True,
        "case_failure_source": "llm_error",
        "case_failure_subtype": "thresholds_rates",
        "models": [],
        **verdict_changes,
    }
    raw = json.dumps(verdict).encode()
    (folder / "verdict.json").write_bytes(raw)
    meta = {
        "verdict_sha256": sha(raw),
        "judge_model_requested": driver.JUDGE_MODEL,
        "judge_model_reported": [driver.JUDGE_MODEL],
        "judged_at_utc": TRIAGE_JUDGED_AT,
    }
    (folder / "verdict.meta.json").write_text(json.dumps(meta))
    return meta


def triage_record(stage: Path, written: str = TRIAGE_DAY, items=(TRIAGE_ITEM,)) -> dict:
    """Release 20261111's record with the MOCK triage decisions ``items``
    appended by driver.triage_adjudications on triage_spec(written,
    items=items), from the cases in ``stage``: the record the freeze commits,
    its date conventions naming the wave as written on ``written``."""
    spec = triage_spec(written, items=items)
    with mock.patch.object(driver, "load_spec", lambda: copy.deepcopy(spec)):
        return driver.triage_adjudications(
            driver.base_adjudication_record(),
            stage / "audit" / "cases",
            driver.triage_items(),
        )


def triage_entry_of(record: dict) -> dict:
    (entry,) = [e for e in record["adjudications"] if dating.case_id(e) == TRIAGE_CASE]
    return entry


@pytest.fixture(scope="module")
def triage_stage(tmp_path_factory) -> Path:
    """A MOCK stage holding the verdicts and sidecars of the two triage
    cases, TRIAGE_CASE and LISTED_CASE. This section's tests share it (so
    the Hypothesis tests take no function-scoped fixture) and only read
    it."""
    stage = tmp_path_factory.mktemp("triage-stage")
    for case in (TRIAGE_CASE, LISTED_CASE):
        write_triage_case(stage / "audit" / "cases", case)
    return stage


def test_the_triage_wave_is_written_on_the_specs_day(triage_stage):
    record = triage_record(triage_stage)
    entry = triage_entry_of(record)
    assert (entry["adjudicated_on"], entry["judged_on_utc"]) == (TRIAGE_DAY,) * 2
    assert dating.new_waves(record, triage_spec()) == {TRIAGE_DAY: TRIAGE_DAY}
    later = triage_record(triage_stage, "2026-11-28")
    assert dating.new_waves(later, triage_spec("2026-11-28")) == {
        TRIAGE_DAY: "2026-11-28"
    }


def test_the_record_without_the_triage_decision_is_refused():
    """The record before the freeze: release 20261111's, which names no
    triage wave, read on the MOCK triage spec."""
    with pytest.raises(SystemExit, match=r"decides the waves \['2026-11-26'\]"):
        dating.new_waves(driver.base_adjudication_record(), triage_spec())


def _another_case(record: dict) -> None:
    triage_entry_of(record)["variable"] = "snap"


def _an_extra_case(record: dict) -> None:
    record["adjudications"].append(
        {**triage_entry_of(record), "scenario_id": "scenario_951"}
    )


def _an_extra_wave(record: dict) -> None:
    record["adjudications"].append(
        {**triage_entry_of(record), "adjudicated_on": "2026-11-27"}
    )


WAVE_FAULTS = {
    "another case": (_another_case, {}, "the 2026-11-26 wave decides"),
    "an extra case": (_an_extra_case, {}, "the 2026-11-26 wave decides"),
    "an extra wave": (
        _an_extra_wave,
        {},
        r"but the record names \['2026-11-26', '2026-11-27'\]",
    ),
    "the spec's wave on another day": (
        None,
        {"decided": "2026-11-27", "written": "2026-11-27"},
        r"decides the waves \['2026-11-27'\]",
    ),
    "a placeholder written day": (
        None,
        {"written": "[LEAD: the UTC day]"},
        "names no day",
    ),
    "no written day": (None, {"written": None}, "names no day"),
    "a written day before the wave": (
        None,
        {"written": "2026-11-25"},
        "was written before it",
    ),
}


@pytest.mark.parametrize("fault", list(WAVE_FAULTS))
def test_a_triage_wave_other_than_the_spec_says_is_refused(triage_stage, fault):
    edit, spec_changes, message = WAVE_FAULTS[fault]
    record = triage_record(triage_stage)
    if edit is not None:
        edit(record)
    with pytest.raises(SystemExit, match=message):
        dating.new_waves(record, triage_spec(**spec_changes))


def stating_triage_written_day(record: dict, day: str) -> dict:
    """``record`` with its conventions edited by hand to say the triage wave
    was written on ``day``, a day the driver refuses to write before the
    wave."""
    old = f" written on {TRIAGE_DAY} UTC"
    assert record["date_conventions"].count(old) == 1
    record["date_conventions"] = record["date_conventions"].replace(
        old, f" written on {day} UTC"
    )
    return record


@settings(max_examples=80, deadline=None)
@given(day=st.one_of(st.dates().map(str), st.text(max_size=12)))
@example(day="2026-11-25")
@example(day=TRIAGE_DAY)
@example(day="2026-11-2")
@example(day="[LEAD: the UTC day]")
def test_any_real_day_on_or_after_the_triage_wave_is_accepted_and_no_other(
    triage_stage, day
):
    """A day before the wave is refused even when the frozen record states
    it too, so the wave's own check is the one that stops it."""
    spec = triage_spec(day)
    if driver.utc_day(day) is None:
        with pytest.raises(SystemExit, match="names no day"):
            dating.new_waves(triage_record(triage_stage), spec)
    elif day >= TRIAGE_DAY:
        # The frozen record states the same day the spec does.
        record = triage_record(triage_stage, day)
        assert dating.new_waves(record, spec) == {TRIAGE_DAY: day}
    else:
        record = stating_triage_written_day(triage_record(triage_stage), day)
        with pytest.raises(SystemExit, match="was written before it"):
            dating.new_waves(record, spec)


@settings(max_examples=60, deadline=None)
@given(
    recorded=st.dates(min_value=dt.date(2026, 11, 26), max_value=dt.date(2027, 12, 31)),
    spec_day=st.dates(min_value=dt.date(2026, 11, 26), max_value=dt.date(2027, 12, 31)),
)
def test_the_spec_and_the_frozen_record_must_state_the_same_triage_day(
    triage_stage, recorded, spec_day
):
    record = triage_record(triage_stage, str(recorded))
    spec = triage_spec(str(spec_day))
    if recorded == spec_day:
        assert dating.new_waves(record, spec) == {TRIAGE_DAY: str(spec_day)}
    else:
        with pytest.raises(SystemExit, match="the spec changed since the freeze"):
            dating.new_waves(record, spec)


def test_a_spec_moved_after_the_freeze_is_refused_on_the_triage_wave(triage_stage):
    record = triage_record(triage_stage, TRIAGE_DAY)
    with pytest.raises(
        SystemExit, match=r"written on '2026-11-26' and the spec says '2026-11-27'"
    ):
        dating.new_waves(record, triage_spec("2026-11-27"))


@pytest.mark.parametrize("conventions", ["base", "missing"])
def test_a_record_that_does_not_name_the_triage_waves_day_is_refused(
    triage_stage, conventions
):
    record = triage_record(triage_stage)
    if conventions == "base":
        record["date_conventions"] = driver.base_adjudication_record()[
            "date_conventions"
        ]
    else:
        del record["date_conventions"]
    with pytest.raises(SystemExit, match=r"written on None and the spec says"):
        dating.new_waves(record, triage_spec())


@pytest.mark.parametrize(
    "affirms, resolves",
    [(True, False), (False, True), (True, True)],
    ids=["affirms", "resolves", "both"],
)
def test_the_dating_parser_reads_the_triage_day_the_driver_writes(
    monkeypatch, affirms, resolves
):
    """A differential check: driver.release_date_conventions writes the
    triage wave's plural sentence, in each of its forms, and the dating step
    reads its day back."""
    monkeypatch.setattr(driver, "load_spec", lambda: triage_spec("2026-11-28"))
    conventions = driver.release_date_conventions(
        driver.base_adjudication_record()["date_conventions"],
        driver.DecisionWave(TRIAGE_DAY, affirms=affirms, resolves=resolves),
    )
    assert f"The {TRIAGE_DAY} wave's decisions keep scored outputs" in conventions
    assert "and were written on 2026-11-28 UTC." in conventions
    record = {"date_conventions": conventions}
    assert dating.recorded_written_day(record, TRIAGE_DAY) == "2026-11-28"


def test_the_triage_wave_joins_the_evidence_uncommitted_with_its_verdict(
    triage_stage, no_triage, monkeypatch
):
    """updated_evidence's branch for this release's wave, written on a day
    after the wave's: the evidence is the filled one (filled_evidence, on the
    MOCK spec of no_triage) with the wave added, uncommitted, and the case's
    stage verdict ('current') added. A second pass keeps it."""
    filled = filled_evidence()
    written = "2026-11-27"
    spec = triage_spec(written)
    monkeypatch.setattr(driver, "load_spec", lambda: copy.deepcopy(spec))
    record = triage_record(triage_stage, written)
    meta = json.loads(
        (triage_stage / "audit/cases" / TRIAGE_CASE / "verdict.meta.json").read_text()
    )
    out = dating.updated_evidence(dating.base_evidence(), triage_stage, record)
    assert list(out["wave_releases"]) == [*dating.BASE_WAVES, TRIAGE_DAY]
    assert out["wave_releases"] == {
        **filled["wave_releases"],
        TRIAGE_DAY: {
            "commit": None,
            "release": driver.RELEASE_TAG,
            "pull_request": None,
            "adjudications_written_on": written,
        },
    }
    assert TRIAGE_CASE not in filled["cases"]
    assert out["cases"] == {
        **filled["cases"],
        TRIAGE_CASE: {
            "current": {
                "tree": "stage",
                "judge_model": driver.JUDGE_MODEL,
                "case_failure_source": "llm_error",
                "case_failure_subtype": "thresholds_rates",
                "reference_suspect": True,
                "judged_at_utc": TRIAGE_JUDGED_AT,
                "verdict_sha256": meta["verdict_sha256"],
            }
        },
    }
    rest = ("wave_releases", "cases")
    assert {k: v for k, v in out.items() if k not in rest} == {
        k: v for k, v in filled.items() if k not in rest
    }
    again = dating.updated_evidence(copy.deepcopy(out), triage_stage, record)
    assert again == out


def test_a_triage_decision_that_does_not_name_its_stage_verdict_is_refused(
    tmp_path, monkeypatch
):
    """The stage's verdict changed after the record was written: the wave's
    decision names a verdict the stage no longer holds."""
    stage = tmp_path / "stage"
    write_triage_case(stage / "audit" / "cases")
    record = triage_record(stage)
    write_triage_case(stage / "audit" / "cases", case_failure_subtype="MOCK")
    monkeypatch.setattr(driver, "load_spec", triage_spec)
    with pytest.raises(
        SystemExit, match=f"{TRIAGE_CASE}: the decision does not name its verdict"
    ):
        dating.updated_evidence(dating.base_evidence(), stage, record)


# --- A triage decision on a case the base evidence lists (review r6) ----------
#
# Review r6, r6-round-diff-1: updated_evidence's two branches for a wave's case
# that release 20261111's evidence already lists. verify_base_cases holds the
# case's carried fields ('previous') to that evidence's, and updated_evidence
# drops the case's 'published' when the stage verdict becomes its 'current'.
# TRIAGE_CASE is in no base file, so the tests above reach neither. MOCK: the
# decision on LISTED_CASE, its verdict and its sidecar; the case's base fields
# are release 20261111's, read from git at BASE_COMMIT.


def listed_undecided_cases() -> list[str]:
    """The cases release 20261111's evidence lists and its record does not
    decide, sorted, both read from git at BASE_COMMIT: the cases on which
    driver.triage_adjudications takes a triage decision that this step finds
    in the base evidence."""
    decided = {
        dating.case_id(e) for e in driver.base_adjudication_record()["adjudications"]
    }
    return sorted(set(dating.base_evidence()["cases"]) - decided)


def test_the_listed_triage_case_is_the_first_case_the_base_lists_undecided():
    base = dating.base_evidence()["cases"]
    assert listed_undecided_cases()[0] == LISTED_CASE
    assert dating.case_id({"country": "us", **LISTED_ITEM}) == LISTED_CASE
    assert set(base[LISTED_CASE]) == {"current", "previous", "published"}
    assert TRIAGE_CASE not in base


def stage_current(stage: Path, case: str) -> dict:
    """The 'current' the evidence gives ``case``: its MOCK verdict in
    ``stage`` (write_triage_case's), spelled out."""
    meta = json.loads((stage / "audit/cases" / case / "verdict.meta.json").read_text())
    return {
        "tree": "stage",
        "judge_model": driver.JUDGE_MODEL,
        "case_failure_source": "llm_error",
        "case_failure_subtype": "thresholds_rates",
        "reference_suspect": True,
        "judged_at_utc": TRIAGE_JUDGED_AT,
        "verdict_sha256": meta["verdict_sha256"],
    }


def test_a_listed_triage_case_keeps_its_carried_fields_and_drops_published(
    triage_stage, no_triage, monkeypatch
):
    """The wave decides TRIAGE_CASE and LISTED_CASE. LISTED_CASE keeps
    release 20261111's 'previous', loses its 'published' (the stage verdict
    is not published yet) and takes the stage verdict as 'current'.
    TRIAGE_CASE gains only 'current', and every other case is the filled
    evidence's (filled_evidence, on the MOCK spec of no_triage). A second
    pass keeps it."""
    filled = filled_evidence()
    base = dating.base_evidence()["cases"][LISTED_CASE]
    assert filled["cases"][LISTED_CASE] == base
    items = (TRIAGE_ITEM, LISTED_ITEM)
    spec = triage_spec(items=items)
    monkeypatch.setattr(driver, "load_spec", lambda: copy.deepcopy(spec))
    record = triage_record(triage_stage, items=items)
    out = dating.updated_evidence(dating.base_evidence(), triage_stage, record)
    assert out["cases"][LISTED_CASE] == {
        **{k: v for k, v in base.items() if k != "published"},
        "current": stage_current(triage_stage, LISTED_CASE),
    }
    assert out["cases"] == {
        **filled["cases"],
        TRIAGE_CASE: {"current": stage_current(triage_stage, TRIAGE_CASE)},
        LISTED_CASE: {
            "current": stage_current(triage_stage, LISTED_CASE),
            "previous": base["previous"],
        },
    }
    assert list(out["wave_releases"]) == [*dating.BASE_WAVES, TRIAGE_DAY]
    again = dating.updated_evidence(copy.deepcopy(out), triage_stage, record)
    assert again == out


CARRIED_EDITS = {
    "the listed case's previous edited": (
        LISTED_CASE,
        lambda cases: cases[LISTED_CASE]["previous"].update(
            case_failure_subtype="MOCK"
        ),
    ),
    "the listed case's previous dropped": (
        LISTED_CASE,
        lambda cases: cases[LISTED_CASE].pop("previous"),
    ),
    "a field added to the listed case": (
        LISTED_CASE,
        lambda cases: cases[LISTED_CASE].update(MOCK="field"),
    ),
    # Review r7, r7-round-diff-1: the step would otherwise recreate the case
    # with only 'current' and lose release 20261111's 'previous'.
    "the listed case dropped": (
        LISTED_CASE,
        lambda cases: cases.pop(LISTED_CASE),
    ),
    # Fable 5.2's CASE_EDITS row "the ruled case with a carried field".
    "the unlisted case with a carried field": (
        TRIAGE_CASE,
        lambda cases: cases.setdefault(TRIAGE_CASE, {}).update(
            previous={"judge_model": "MOCK"}
        ),
    ),
}


@pytest.mark.parametrize("second_pass", [False, True], ids=["first", "second"])
@pytest.mark.parametrize("edit", list(CARRIED_EDITS))
def test_a_triage_case_off_release_20261111s_carried_fields_is_refused(
    triage_stage, monkeypatch, edit, second_pass
):
    """The evidence the step reads, release 20261111's or (second pass) the
    step's own output, with a wave case's carried fields edited, or with the
    listed case dropped (review r7, r7-round-diff-1), is refused. The step
    would otherwise write the edit into the evidence: nothing downstream
    holds a triage case's 'previous'."""
    case, change = CARRIED_EDITS[edit]
    items = (TRIAGE_ITEM, LISTED_ITEM)
    spec = triage_spec(items=items)
    monkeypatch.setattr(driver, "load_spec", lambda: copy.deepcopy(spec))
    record = triage_record(triage_stage, items=items)
    evidence = dating.base_evidence()
    if second_pass:
        evidence = dating.updated_evidence(evidence, triage_stage, record)
    change(evidence["cases"])
    with pytest.raises(
        SystemExit,
        match=re.escape(f"the evidence's cases ['{case}'] are not release 20261111's"),
    ):
        dating.updated_evidence(evidence, triage_stage, record)


@pytest.mark.parametrize(
    "items, reopened, sentence",
    [
        (
            (TRIAGE_ITEM,),
            [TRIAGE_CASE],
            " The 2026-11-26 wave's decision is new and restates nothing.",
        ),
        (
            (TRIAGE_ITEM, LISTED_ITEM),
            [TRIAGE_CASE, LISTED_CASE],
            " The 2026-11-26 wave's 2 decisions are new and restate nothing.",
        ),
        (
            (TRIAGE_ITEM, LISTED_ITEM),
            [TRIAGE_CASE],
            " The 2026-11-26 wave's decision is new and restates nothing.",
        ),
    ],
    ids=["one decision", "two decisions", "two decisions, one re-opened"],
)
def test_the_restatements_note_says_the_triage_waves_decisions_restate_nothing(
    tmp_path, monkeypatch, items, reopened, sentence
):
    """Review r6, r6-round-diff-2: Fable 5.2's
    test_a_decision_on_a_reopened_case_is_restated_with_its_verdict, ported
    to the triage wave. The note docs/adds1125/judge_verdicts_<day>.json
    publishes ends with one sentence on the wave, which counts the wave's
    decisions on re-opened cases. MOCK: the stage, its two cases' verdicts
    and the provenance record its receipt binds (bound_stage)."""
    stage = bound_stage(tmp_path, monkeypatch, reopened)
    metas = {
        case: write_triage_case(stage / "audit" / "cases", case)
        for case in (TRIAGE_CASE, LISTED_CASE)
    }
    spec = triage_spec(items=items)
    monkeypatch.setattr(driver, "load_spec", lambda: copy.deepcopy(spec))
    out = dating.restatements(stage, triage_record(stage, items=items))
    assert out["cases"] == {
        case: {
            "judge_model": driver.JUDGE_MODEL,
            "case_failure_source": "llm_error",
            "case_failure_subtype": "thresholds_rates",
            "reference_suspect": True,
            "judged_at_utc": TRIAGE_JUDGED_AT,
            "verdict_sha256": metas[case]["verdict_sha256"],
        }
        for case in reopened
    }
    assert out["note"].endswith(sentence)
    assert out["note"].count(" wave's ") == 1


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
