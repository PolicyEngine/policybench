"""The dating step of the Claude Opus 5.6 and Sonnet 5.6 release.

The base release's record and evidence are the published ones, read from git.
Everything this release adds here is MOCK: made-up rulings, verdicts and a
stage written to a temporary folder. No tag, day or commit is typed: they come
from docs/claude56/release.json and the published record.
"""

import copy
import hashlib
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import date_claude56_judge_verdicts as dating  # noqa: E402

from policybench.release_facts import ReleaseFacts, ReleaseFactsError  # noqa: E402

driver = dating.driver
FACTS = dating.FACTS
RULING = "d0"  # MOCK
DAY = FACTS.snapshot_date


def key(entry):
    return entry["scenario_id"], entry["variable"]


def base_record():
    return driver.base_adjudication_record()


def with_wave(record, day=DAY, written=DAY):
    """The record with a sentence for one more wave in its date conventions."""
    sentence = (
        f" The {day} wave's decisions exclude MOCK outputs and were written on "
        f"{written} UTC."
    )
    return {**record, "date_conventions": record["date_conventions"] + sentence}


def ruled_item(entry, reason=dating.UNLISTED_INPUT):
    return {
        "scenario_id": entry["scenario_id"],
        "variable": entry["variable"],
        "reason_code": reason,
        "decision": RULING,
    }


def ruled_entry(entry, reason=dating.UNLISTED_INPUT):
    return {
        "country": "us",
        "scenario_id": entry["scenario_id"],
        "variable": entry["variable"],
        "judge_model": "claude-opus-5-5",
        "judge_failure_source": "llm_error",
        "judge_failure_subtype": "state_local_rule",
        "judge_reference_suspect": False,
        "judged_on_utc": DAY,
        "adjudicated_failure_source": "prompt_ambiguity",
        "adjudicated_failure_subtype": "state_local_rule",
        "adjudicated_on": DAY,
        "adjudicator": "developer",
        "excluded_from_scoring": True,
        "reference_verdict": dating.REFERENCE_VERDICT[reason],
        "decision": RULING,
        "reasoning": "MOCK",
    }


class Release:
    """A MOCK release on the published record. It excludes three outputs: one
    that had a scored decision, one an engine defect decides, and one no judge
    read."""

    def __init__(self):
        base = base_record()
        self.old = next(
            e for e in base["adjudications"] if not e.get("excluded_from_scoring")
        )
        defect = {"scenario_id": "scenario_mock", "variable": "snap"}
        unread = {"scenario_id": "scenario_mock", "variable": "ssi"}
        self.ruled = [
            ruled_item(self.old),
            ruled_item(defect, dating.ENGINE_DEFECT),
            ruled_item(unread),
        ]
        restated = {**ruled_entry(self.old), "previous_adjudication": self.old}
        self.record = with_wave(base)
        self.record["adjudications"] = [
            restated if key(e) == key(self.old) else e for e in base["adjudications"]
        ] + [ruled_entry(defect, dating.ENGINE_DEFECT)]
        self.record["exclusion_decisions"] = [
            *base["exclusion_decisions"],
            {"country": "us", **unread, "decision": RULING, "decided_on": DAY},
        ]
        self.spec = driver.with_spec_defaults(
            {
                "ruled_decided_on": DAY,
                "ruled_adjudications_written_on": DAY,
                "restated_adjudications": [
                    {field: self.old[field] for field in ("scenario_id", "variable")}
                ],
            }
        )

    @property
    def ours(self):
        return [e for e in self.record["adjudications"] if e["adjudicated_on"] == DAY]


@pytest.fixture
def release(monkeypatch):
    made = Release()
    monkeypatch.setattr(driver, "load_spec", lambda: made.spec)
    monkeypatch.setattr(driver, "ruled_exclusions", lambda: made.ruled)
    monkeypatch.setattr(driver, "rescored_outputs", set)
    return made


@pytest.fixture
def quiet(monkeypatch):
    """A release that decides nothing of its own."""
    monkeypatch.setattr(driver, "load_spec", lambda: driver.with_spec_defaults({}))
    monkeypatch.setattr(driver, "ruled_exclusions", lambda: [])
    monkeypatch.setattr(driver, "rescored_outputs", set)


def write_verdict(stage, entry):
    """The verdict a decision names, with a sidecar that binds it."""
    folder = stage / "audit/cases" / dating.case_id(entry)
    folder.mkdir(parents=True, exist_ok=True)
    flagged = entry.get("judge_reference_suspect") and not entry.get(
        "judge_reference_suspect_source"
    )
    verdict = json.dumps(
        {
            "case_failure_source": entry["judge_failure_source"],
            "case_failure_subtype": entry["judge_failure_subtype"],
            "reference_suspect": bool(flagged),
        }
    )
    (folder / "verdict.json").write_text(verdict)
    day = entry.get("judge_rejudged_on") or entry["judged_on_utc"]
    meta = {
        "judge_model_requested": entry["judge_model"],
        "judge_model_reported": [entry["judge_model"]],
        "judged_at_utc": f"{day}T12:00:00+00:00",
        "verdict_sha256": hashlib.sha256(verdict.encode()).hexdigest(),
    }
    (folder / "verdict.meta.json").write_text(json.dumps(meta))
    (folder / "prompt.md").write_text("MOCK prompt")


def write_stage(stage, record, monkeypatch, reopened=None):
    """An exported MOCK stage: a verdict for every decision, and the receipt.
    ``reopened`` names the cases judged again; by default two decided ones."""
    for entry in record["adjudications"]:
        write_verdict(stage, entry)
    (stage / "audit/cases.jsonl").write_text("MOCK")
    bundle = stage / "publish" / driver.RUN_NAME
    (bundle / "us").mkdir(parents=True)
    (bundle / "annotations").mkdir()
    for name in (
        "predictions.csv",
        "reference_outputs.csv",
        "reference_exclusions.json",
    ):
        (bundle / "us" / name).write_text("MOCK")
    (bundle / "annotations" / driver.ADJUDICATIONS).write_text(
        driver.record_text(record)
    )
    provenance = stage / "provenance.json"
    if reopened is None:
        reopened = [dating.case_id(e) for e in record["adjudications"][:2]]
    provenance.write_text(
        json.dumps({"verdicts": [{"case_id": case} for case in reopened]})
    )
    monkeypatch.setattr(driver, "JUDGE_PROVENANCE", provenance)
    receipt = {
        "release_tag": FACTS.release_tag,
        "judge_provenance": {
            "path": driver.JUDGE_PROVENANCE_PATH,
            "sha256": driver.digest(provenance),
        },
        "repository_inputs": {
            name: driver.digest(dating.ROOT / name)
            for name in (dating.FACTS_PATH, str(driver.SPEC_PATH))
        },
        "files": {
            str(path.relative_to(stage)): driver.digest(path)
            for path in stage.rglob("*")
            if path.is_file()
        },
    }
    (stage / "release-ready.json").write_text(json.dumps(receipt))
    # The finish step's own tests cover these two, which read the full grid.
    monkeypatch.setattr(driver, "verify_written_days", lambda *a, **k: None)
    monkeypatch.setattr(dating, "verified_exclusion_keys", lambda *a: None)


# --- Earlier waves -----------------------------------------------------------


def test_the_published_waves_are_all_dated_and_nothing_is_written(quiet, tmp_path):
    base = dating.base_evidence()
    assert dating.unfilled_waves() == []
    assert dating.base_waves() == sorted(base["wave_releases"])
    assert all(wave["commit"] for wave in base["wave_releases"].values())
    assert dating.updated_evidence(base, tmp_path, base_record()) == base


def test_a_wave_the_base_left_open_gets_its_commit(quiet, tmp_path, monkeypatch):
    evidence = dating.base_evidence()
    wave = dating.base_waves()[-1]
    evidence["wave_releases"][wave] = {
        "commit": None,
        "release": FACTS.base_tag,
        "pull_request": None,
        "adjudications_written_on": wave,
    }
    decided = [
        dating.case_id(e)
        for e in base_record()["adjudications"]
        if e["adjudicated_on"] == wave
    ]
    for case in decided:
        del evidence["cases"][case]["published"]
    monkeypatch.setattr(dating, "base_evidence", lambda: copy.deepcopy(evidence))
    after = dating.updated_evidence(dating.base_evidence(), tmp_path, base_record())
    filled = after["wave_releases"][wave]
    assert filled["commit"] == FACTS.base_commit
    assert filled["release"] == FACTS.base_tag
    assert filled["pull_request"] > 0
    assert decided and all(
        after["cases"][case]["published"]["commit"] == FACTS.base_commit
        for case in decided
    )
    evidence["wave_releases"][wave]["adjudications_written_on"] = "9999-12-31"
    with pytest.raises(SystemExit, match="were written after"):
        dating.updated_evidence(dating.base_evidence(), tmp_path, base_record())
    evidence["wave_releases"][wave]["release"] = "another release"
    with pytest.raises(SystemExit, match="without a commit"):
        dating.unfilled_waves()


@pytest.mark.parametrize("section", ["wave_releases", "cases"])
def test_a_changed_copy_of_the_published_evidence_is_refused(quiet, tmp_path, section):
    evidence = dating.base_evidence()
    evidence[section][next(iter(evidence[section]))] = {}
    with pytest.raises(SystemExit, match="not the base release's published copy"):
        dating.updated_evidence(evidence, tmp_path, base_record())


# --- This release's own decisions --------------------------------------------


def test_the_ruled_wave_joins_the_published_ones(release, tmp_path):
    assert dating.new_waves(release.record) == {DAY: DAY}
    for entry in release.ours:
        write_verdict(tmp_path, entry)
    base = dating.base_evidence()
    after = dating.updated_evidence(base, tmp_path, release.record)
    assert list(after["wave_releases"]) == [*dating.base_waves(), DAY]
    assert after["wave_releases"][DAY] == {
        "commit": None,
        "release": FACTS.release_tag,
        "pull_request": None,
        "adjudications_written_on": DAY,
    }
    ours = {dating.case_id(entry) for entry in release.ours}
    assert len(ours) == 2
    for case in ours:
        assert "published" not in after["cases"][case]
        assert after["cases"][case]["current"]["judged_at_utc"].startswith(DAY)
    for part in ("wave_releases", "cases"):
        for name, held in base[part].items():
            assert name in ours or after[part][name] == held


def test_a_decision_that_misnames_its_verdict_is_refused(release, tmp_path):
    for entry in release.ours:
        write_verdict(tmp_path, entry)
    release.ours[0]["judge_model"] = "developer"
    with pytest.raises(SystemExit, match="does not name its verdict.*judge_model"):
        dating.updated_evidence(dating.base_evidence(), tmp_path, release.record)


WRONG = "incorrectly attributed ruled exclusions"
KEPT = "must keep each decision they replace"


@pytest.mark.parametrize(
    "change,message",
    [
        (lambda r: r.record["adjudications"].pop(), WRONG),
        (
            lambda r: r.record["adjudications"].append(r.record["adjudications"][-1]),
            "duplicate dated decision",
        ),
        (lambda r: r.ours[0].pop("previous_adjudication"), KEPT),
        (
            lambda r: r.ours[0].update(
                previous_adjudication={**r.old, "reasoning": "x"}
            ),
            KEPT,
        ),
        (lambda r: r.spec.update(restated_adjudications=[]), KEPT),
        (lambda r: r.ours[0].update(decision="d1"), WRONG),
        (lambda r: r.ours[0].update(adjudicator="judge"), WRONG),
        (lambda r: r.ours[0].update(excluded_from_scoring=False), WRONG),
        # An engine defect recorded as a fact the prompt leaves out.
        (lambda r: r.ours[1].update(reference_verdict="unlisted_input"), WRONG),
        (
            lambda r: r.record["exclusion_decisions"][-1].update(decision="d1"),
            WRONG,
        ),
        # A judge named for an output no judge read.
        (
            lambda r: r.record["adjudications"].append(
                ruled_entry(r.record["exclusion_decisions"][-1])
            ),
            "cannot also name a judge",
        ),
        (
            lambda r: r.ours[1].update(adjudicated_on=dating.base_waves()[-1]),
            "wave decides",
        ),
        (lambda r: r.spec.update(ruled_decided_on="soon"), "ruled_decided_on"),
        (
            lambda r: r.spec.update(ruled_adjudications_written_on=None),
            "names no day",
        ),
        (
            lambda r: r.spec.update(ruled_adjudications_written_on="9999-12-31"),
            "date conventions say",
        ),
        # The driver's own rulings say what is ruled out, whatever the spec holds.
        (lambda r: r.ruled.clear(), KEPT),
        (
            lambda r: (r.ruled.clear(), r.spec.update(restated_adjudications=[])),
            KEPT,
        ),
    ],
)
def test_a_wrong_ruled_wave_is_refused(release, change, message):
    assert dating.new_waves(release.record)
    change(release)
    with pytest.raises(SystemExit, match=message):
        dating.new_waves(release.record)


def test_dating_reads_a_spec_with_its_optional_fields_left_out(tmp_path, monkeypatch):
    """The spec file names neither where the drops are nor a decision they replace.
    The driver takes it, so dating does too: it still dates the ruled wave."""
    made = Release()
    defect = made.ours[-1]
    del made.ruled[0]
    made.record["adjudications"] = [*base_record()["adjudications"], defect]
    path = tmp_path / "spec.json"
    path.write_text(
        json.dumps({"ruled_decided_on": DAY, "ruled_adjudications_written_on": DAY})
    )
    monkeypatch.setattr(driver, "SPEC_PATH", path)
    monkeypatch.setattr(driver, "ruled_exclusions", lambda: made.ruled)
    monkeypatch.setattr(driver, "rescored_outputs", set)
    assert dating.new_waves(made.record) == {DAY: DAY}


def test_triage_shares_the_ruled_wave_only_on_one_written_day(release, monkeypatch):
    item = {"scenario_id": "scenario_mock", "variable": "tanf"}
    release.spec.update(
        triage_adjudications=[item],
        triage_decided_on=DAY,
        triage_adjudications_written_on=DAY,
    )
    monkeypatch.setattr(driver, "triage_items", lambda spec: [item])
    scored = {**ruled_entry(item), "excluded_from_scoring": False}
    release.record["adjudications"].append(scored)
    assert dating.new_waves(release.record) == {DAY: DAY}
    release.spec["triage_adjudications_written_on"] = "9999-12-31"
    with pytest.raises(SystemExit, match="triage cannot overlap"):
        dating.new_waves(release.record)


def test_exclusions_no_judge_read_make_no_wave(release):
    """With every ruled output decided on the predictions, no verdict is dated."""
    unread = release.ruled[-1]
    release.ruled[:] = [unread]
    release.record["adjudications"] = base_record()["adjudications"]
    release.spec["restated_adjudications"] = []
    assert dating.new_waves(release.record) == {}


def test_a_published_exclusion_that_gains_a_verdict_keeps_its_day(quiet, tmp_path):
    record = base_record()
    held = record["exclusion_decisions"].pop(0)
    entry = {
        **ruled_entry(held),
        "decision": held["decision"],
        "adjudicated_on": held["decided_on"],
    }
    record["adjudications"].append(entry)
    write_verdict(tmp_path, entry)
    base = dating.base_evidence()
    after = dating.updated_evidence(base, tmp_path, record)
    assert after["wave_releases"] == base["wave_releases"]
    added = set(after["cases"]) - set(base["cases"])
    assert added == {dating.case_id(entry)}
    entry["decision"] = RULING
    with pytest.raises(SystemExit, match="no published exclusion stands behind"):
        dating.updated_evidence(base, tmp_path, record)


# --- Outputs this release scores in another way ------------------------------


def take_out(monkeypatch, *entries):
    """The outputs of ``entries`` return, take accepted answers or are corrected."""
    rescored = {key(entry) for entry in entries}
    monkeypatch.setattr(driver, "rescored_outputs", lambda: rescored)


def test_a_new_decision_where_the_old_one_left_replaces_nothing(
    release, tmp_path, monkeypatch
):
    # A published decision that itself replaced an earlier one.
    gone = next(
        e for e in base_record()["adjudications"] if e.get("previous_adjudication")
    )
    item = {field: gone[field] for field in ("scenario_id", "variable")}
    new = {**ruled_entry(item), "excluded_from_scoring": False}
    entries = release.record["adjudications"]
    entries[entries.index(gone)] = new
    release.spec.update(
        triage_adjudications=[item],
        triage_decided_on=DAY,
        triage_adjudications_written_on=DAY,
    )
    monkeypatch.setattr(driver, "triage_items", lambda spec: [item])
    # While the published decision stands, dropping what it replaced is refused.
    assert key(gone) in dating.replaced_decisions(release.record)
    with pytest.raises(SystemExit, match=KEPT):
        dating.new_waves(release.record)
    take_out(monkeypatch, gone)
    assert key(gone) not in dating.replaced_decisions(release.record)
    assert dating.new_waves(release.record) == {DAY: DAY}
    write_stage(tmp_path, release.record, monkeypatch, reopened=[dating.case_id(new)])
    restated, evidence = dating.dating_evidence(tmp_path, release.record)
    assert list(restated["cases"]) == [dating.case_id(new)]
    assert dating.case_id(new) not in restated["superseded_decisions"]
    assert evidence["cases"][dating.case_id(new)]["current"]["judged_at_utc"]


def test_a_decision_that_left_cannot_come_back(quiet, tmp_path, monkeypatch):
    record = base_record()
    old = record["adjudications"][0]
    write_verdict(tmp_path, old)
    base = dating.base_evidence()
    assert dating.updated_evidence(base, tmp_path, record) == base
    take_out(monkeypatch, old)
    with pytest.raises(SystemExit, match="no published exclusion stands behind"):
        dating.updated_evidence(base, tmp_path, record)
    record["adjudications"].remove(old)
    assert dating.updated_evidence(base, tmp_path, record) == base


def test_a_returned_drop_nobody_missed_gains_no_dropped_verdict(
    quiet, tmp_path, monkeypatch
):
    record = base_record()
    held = record["exclusion_decisions"].pop(0)
    entry = {
        **ruled_entry(held),
        "decision": held["decision"],
        "adjudicated_on": held["decided_on"],
    }
    record["adjudications"].append(entry)
    assert dating.newly_judged(record) == [entry]
    take_out(monkeypatch, held)
    with pytest.raises(SystemExit, match="no published exclusion stands behind"):
        dating.newly_judged(record)


@pytest.mark.parametrize("count", [0, 1, 2])
def test_the_note_counts_the_decisions_that_left(release, tmp_path, monkeypatch, count):
    scored = [e for e in release.record["adjudications"] if key(e) != key(release.old)]
    gone = scored[:count]
    record = release.record
    record["adjudications"] = [e for e in record["adjudications"] if e not in gone]
    take_out(monkeypatch, *gone)
    write_stage(tmp_path, record, monkeypatch)
    note = dating.dating_evidence(tmp_path, record)[0]["note"]
    said = {
        0: None,
        1: "1 of release {day}'s decisions is no longer in the record, because this "
        "release scores its output in another way, so nothing here restates it.",
        2: "2 of release {day}'s decisions are no longer in the record, because this "
        "release scores their outputs in another way, so nothing here restates them.",
    }[count]
    assert ("no longer in the record" in note) is bool(said)
    assert said is None or note.endswith(said.format(day=FACTS.base_day))


# --- The stage, the receipt and the files written ----------------------------


def test_the_exported_stage_dates_the_whole_record(release, tmp_path, monkeypatch):
    write_stage(tmp_path, release.record, monkeypatch)
    restated, evidence = dating.dating_evidence(tmp_path, release.record)
    assert restated["release"] == FACTS.release_tag
    assert restated["base_commit"] == FACTS.base_commit
    assert len(restated["cases"]) == 2
    old = dating.case_id(release.old)
    assert restated["superseded_decisions"] == {
        old: {
            "previous_adjudication": release.old,
            "previous_evidence": dating.base_evidence()["cases"][old],
        }
    }
    assert restated["exclusion_decisions"] == release.record["exclusion_decisions"]
    assert list(evidence["wave_releases"])[-1] == DAY


def test_re_opened_cases_may_all_be_undecided(release, tmp_path, monkeypatch):
    case = "us__scenario_mock__undecided"
    write_stage(tmp_path, release.record, monkeypatch, reopened=[case])
    restated, _ = dating.dating_evidence(tmp_path, release.record)
    assert restated["cases"] == {}


def test_a_provenance_record_without_verdicts_dates_nothing(
    release, tmp_path, monkeypatch
):
    write_stage(tmp_path, release.record, monkeypatch, reopened=[])
    with pytest.raises(SystemExit, match="provenance record names no verdict"):
        dating.dating_evidence(tmp_path, release.record)


def test_a_standing_decision_missing_from_the_record_is_refused(
    release, tmp_path, monkeypatch
):
    gone = next(
        e for e in release.record["adjudications"] if key(e) != key(release.old)
    )
    release.record["adjudications"].remove(gone)
    write_stage(tmp_path, release.record, monkeypatch, reopened=[dating.case_id(gone)])
    message = f"lacks a decision that still stands.*{dating.case_id(gone)}"
    with pytest.raises(SystemExit, match=message):
        dating.dating_evidence(tmp_path, release.record)
    take_out(monkeypatch, gone)
    assert dating.dating_evidence(tmp_path, release.record)[0]["cases"] == {}


def edit(path, text="changed"):
    path.write_text(text)


@pytest.mark.parametrize(
    "change,message",
    [
        (
            lambda s, c: edit(c / "prompt.md"),
            "dating evidence changed after strict export: audit/cases/.*prompt.md",
        ),
        (
            lambda s, c: edit(s / "audit/cases.jsonl"),
            "dating evidence changed after strict export: audit/cases.jsonl",
        ),
        (
            lambda s, c: edit(
                s / "publish" / driver.RUN_NAME / "us/reference_exclusions.json"
            ),
            "dating evidence changed after strict export: publish/",
        ),
        (
            lambda s, c: edit(
                s / "publish" / driver.RUN_NAME / "annotations" / driver.ADJUDICATIONS
            ),
            "do not match the strict export",
        ),
        (
            lambda s, c: edit(s / "provenance.json", "{}"),
            "is not the judge provenance record",
        ),
    ],
)
def test_a_stage_changed_after_export_is_refused(
    release, tmp_path, monkeypatch, change, message
):
    write_stage(tmp_path, release.record, monkeypatch)
    change(tmp_path, tmp_path / "audit/cases" / dating.case_id(release.ours[0]))
    with pytest.raises(SystemExit, match=message):
        dating.dating_evidence(tmp_path, release.record)


def test_a_verdict_and_sidecar_edited_together_are_refused(
    release, tmp_path, monkeypatch
):
    write_stage(tmp_path, release.record, monkeypatch)
    entry = {**release.ours[0], "judge_failure_subtype": "other"}
    write_verdict(tmp_path, entry)
    dating.bound_verdict(tmp_path / "audit/cases" / dating.case_id(entry))
    with pytest.raises(SystemExit, match="changed after strict export.*verdict.json"):
        dating.dating_evidence(tmp_path, release.record)


@pytest.mark.parametrize("name", ["release.json", "spec.json"])
def test_facts_or_spec_changed_after_export_are_refused(
    release, tmp_path, monkeypatch, name
):
    write_stage(tmp_path, release.record, monkeypatch)
    path = tmp_path / "release-ready.json"
    receipt = json.loads(path.read_text())
    receipt["repository_inputs"][f"docs/claude56/{name}"] = "0" * 64
    path.write_text(json.dumps(receipt))
    with pytest.raises(SystemExit, match=f"{name} changed after strict export"):
        dating.dating_evidence(tmp_path, release.record)


def test_a_past_audit_folder_must_be_as_published(release, tmp_path, monkeypatch):
    write_stage(tmp_path, release.record, monkeypatch)
    blob = driver.base_commit_blob
    path = dating.base_evidence_path()
    monkeypatch.setattr(
        driver,
        "base_commit_blob",
        lambda p: blob(p) + b" " if Path(p) == path else blob(p),
    )
    with pytest.raises(SystemExit, match="is a past audit's record and has changed"):
        dating.dating_evidence(tmp_path, release.record)


def test_a_sidecar_must_bind_its_verdict(tmp_path):
    (tmp_path / "verdict.json").write_text("{}")
    (tmp_path / "verdict.meta.json").write_text(
        json.dumps({"verdict_sha256": "b" * 64})
    )
    with pytest.raises(SystemExit, match="the sidecar does not bind this verdict"):
        dating.bound_verdict(tmp_path)


@pytest.fixture
def released(release, tmp_path, monkeypatch):
    """The step's files moved to a temporary checkout, on real release facts."""
    monkeypatch.setattr(
        dating, "FACTS", ReleaseFacts(**{**vars(FACTS), "rehearsal": False})
    )
    monkeypatch.setattr(dating, "ROOT", tmp_path)
    monkeypatch.setattr(dating, "OUT", tmp_path / "out.json")
    monkeypatch.setattr(dating, "EVIDENCE", tmp_path / "audit/evidence.json")
    monkeypatch.setattr(driver, "ANNOTATIONS", tmp_path)
    text = driver.record_text(release.record)
    (tmp_path / driver.ADJUDICATIONS).write_text(text)
    monkeypatch.setattr(driver, "head_blob", lambda _: text.encode())
    held = {"evidence": {"MOCK": 1}}
    monkeypatch.setattr(
        dating, "dating_evidence", lambda *_: ({"MOCK": 2}, held["evidence"])
    )
    return held


def test_the_step_writes_both_files(released, tmp_path):
    dating.main(["--stage-dir", str(tmp_path)])
    assert json.loads(dating.OUT.read_text()) == {"MOCK": 2}
    assert json.loads(dating.EVIDENCE.read_text()) == {"MOCK": 1}


def test_with_no_wave_to_add_or_fill_no_evidence_copy_is_written(released, tmp_path):
    released["evidence"] = dating.base_evidence()
    dating.main(["--stage-dir", str(tmp_path)])
    assert dating.OUT.is_file() and not dating.EVIDENCE.exists()
    dating.EVIDENCE.parent.mkdir()
    dating.EVIDENCE.write_text("{}")
    with pytest.raises(SystemExit, match="this release adds nothing"):
        dating.main(["--stage-dir", str(tmp_path)])


def test_an_uncommitted_record_is_not_dated(released, tmp_path, monkeypatch):
    monkeypatch.setattr(driver, "head_blob", lambda _: b"another record")
    with pytest.raises(SystemExit, match="commit the frozen adjudications"):
        dating.main(["--stage-dir", str(tmp_path)])
    assert not dating.OUT.exists() and not dating.EVIDENCE.exists()


def test_a_rehearsals_facts_date_nothing(released, tmp_path, monkeypatch):
    monkeypatch.setattr(
        dating, "FACTS", ReleaseFacts(**{**vars(FACTS), "rehearsal": True})
    )
    with pytest.raises(ReleaseFactsError, match="dating the judge verdicts stops"):
        dating.main(["--stage-dir", str(tmp_path)])
    assert not dating.OUT.exists()


def test_the_files_are_named_from_the_facts():
    assert dating.OUT.name == f"judge_verdicts_{FACTS.release_day}.json"
    assert dating.EVIDENCE.parent.parent.name == FACTS.audit_dir
    assert dating.EVIDENCE != dating.ROOT / dating.base_evidence_path()
    with pytest.raises(SystemExit, match="is not dashboard-data-YYYYMMDD"):
        dating.release_day_label("dashboard-data-latest")
