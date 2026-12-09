"""Wording amendments queued for a later board release (docs/queued_wording.json).

The committed files publish each queued amendment's old text only while the live
pointer names the release the queue was written against, or a release that
deferred it with a reason. A board release that moves the pointer applies the
queue or records its deferral. Every test here holds both before and after a
release applies the queue: the negative controls build their own pending state.
"""

from __future__ import annotations

import copy
import csv
import gzip
import json
import sys
from functools import cache
from pathlib import Path

import pandas as pd
import pytest

from policybench.adjudications import (
    adjudication_sentence,
    apply_adjudications,
    parse_adjudications,
    verify_adjudications_applied,
)
from policybench.queued_wording import (
    QueuedWordingError,
    case_id,
    load_queue,
    parse_queue,
    pending_allowed,
    pending_amendments,
    queue_problems,
    queued_amendments,
)

ROOT = Path(__file__).resolve().parents[1]
RUN_LABEL = "us_full_run_20260612_policyengine_4_16_1_populace"
ANNOTATIONS = ROOT / "annotations" / RUN_LABEL
RECORD = ANNOTATIONS / "us_adjudications.json"
QUEUE = ROOT / "docs/queued_wording.json"
POINTER = ROOT / "app/src/data.artifact.json"
PAYLOAD = ROOT / "paper/snapshot/20260501/runs" / RUN_LABEL / "data.json.gz"
LATER = "dashboard-data-29991231"

OLD = (
    "the class prompt_ambiguity records that the reference, not the model, "
    "is indeterminate here"
)
NEW = "the class prompt_ambiguity records that the reference is indeterminate here"
# The twelve decisions whose reasoning, and so case note, carried OLD at
# release dashboard-data-20261206.
CASES = {
    "us__scenario_007__head_medicare_eligible",
    "us__scenario_073__head_medicare_eligible",
    "us__scenario_074__head_medicare_eligible",
    "us__scenario_079__head_medicare_eligible",
    "us__scenario_084__head_medicare_eligible",
    "us__scenario_023__snap",
    "us__scenario_057__snap",
    "us__scenario_100__snap",
    "us__scenario_057__ssi",
    "us__scenario_064__ssi",
    "us__scenario_067__ssi",
    "us__scenario_023__head_medicaid_eligible",
}


@cache
def _queue() -> dict:
    return load_queue(QUEUE)


@cache
def _record() -> dict:
    return json.loads(RECORD.read_text())


@cache
def _case_notes() -> dict[str, str]:
    with open(ANNOTATIONS / "us_case_notes.csv", newline="", encoding="utf-8") as f:
        return {
            f"{row['country']}__{row['scenario_id']}__{row['variable']}": row[
                "case_annotation"
            ]
            for row in csv.DictReader(f)
        }


def _pointer_tag() -> str:
    return json.loads(POINTER.read_text())["tag"]


def _pending_state() -> tuple[list[dict], dict[str, str]]:
    """The committed record and case notes with every queued text pending.

    Before the queue is applied these are the committed files; after, the
    queued cases' new text is put back to the old.
    """
    entries = copy.deepcopy(_record()["adjudications"])
    notes = dict(_case_notes())
    items = {item["case_id"]: item for item in _queue()["amendments"]}
    for entry in entries:
        item = items.get(case_id(entry))
        if item and item["old"] not in entry["reasoning"]:
            entry["reasoning"] = entry["reasoning"].replace(item["new"], item["old"])
            notes[item["case_id"]] = notes[item["case_id"]].replace(
                item["new"], item["old"]
            )
    return entries, notes


def _applied_state() -> tuple[list[dict], dict[str, str]]:
    entries, notes = _pending_state()
    for entry in entries:
        entry["reasoning"] = entry["reasoning"].replace(OLD, NEW)
    return entries, {k: v.replace(OLD, NEW) for k, v in notes.items()}


def _problems(entries, notes, tag, queue=None, payload=None):
    return queue_problems(
        _queue() if queue is None else queue,
        record_entries=entries,
        case_notes=notes,
        pointer_tag=tag,
        payload_text=payload,
    )


def test_the_queue_holds_the_twelve_prompt_ambiguity_amendments():
    queue = _queue()
    assert queue["queued_after"] == "dashboard-data-20261206"
    amendments = queued_amendments(queue)
    assert {item["case_id"] for item in amendments} == CASES
    assert all(item["field"] == "reasoning" for item in amendments)
    assert {(item["old"], item["new"]) for item in amendments} == {(OLD, NEW)}
    # The reason is published with the amendment trail; it holds no contrast.
    assert all(", not " not in item["reason"] for item in amendments)


def test_the_committed_files_follow_the_queue_rule():
    """The record, case notes and, after a release, the payload obey the queue.

    The payload (a gzip of about 8 MB, 157 MB inflated) is read only once the
    pointer names a release that may not publish the old text.
    """
    tag = _pointer_tag()
    payload = None
    if not pending_allowed(_queue(), tag):
        payload = gzip.decompress(PAYLOAD.read_bytes()).decode("utf-8")
    assert (
        _problems(_record()["adjudications"], _case_notes(), tag, payload=payload) == []
    )


def test_each_queued_case_note_ends_with_its_adjudication_sentence():
    """The case note follows the reasoning, so amending the record suffices."""
    by_case = {case_id(e): e for e in _record()["adjudications"]}
    notes = _case_notes()
    for item in _queue()["amendments"]:
        entry = by_case[item["case_id"]]
        assert notes[item["case_id"]].endswith(adjudication_sentence(entry))


def test_applying_the_queue_rebuilds_the_twelve_notes_and_satisfies_the_rule():
    """Apply each pending amendment as a release's triage would.

    Each old text occurs exactly once in its reasoning (the stage loader's
    amend_text rule); apply_adjudications then rewrites the twelve case notes,
    leaves every other note and row as committed, and the result passes the
    rule under a later pointer.
    """
    entries, _ = _pending_state()
    pending = pending_amendments(_queue(), entries)
    assert {item["case_id"] for item in pending} == CASES
    grouped = {}
    for item in pending:
        grouped.setdefault(item["case_id"], []).append(item)
    for entry in entries:
        for item in grouped.get(case_id(entry), []):
            assert entry["reasoning"].count(item["old"]) == 1
            entry["reasoning"] = entry["reasoning"].replace(item["old"], item["new"])
    assert pending_amendments(_queue(), entries) == []
    amended = parse_adjudications({"adjudications": entries}, "the amended record")
    rows = pd.read_csv(ANNOTATIONS / "us_audit_row_annotations.csv")
    cases = pd.read_csv(ANNOTATIONS / "us_case_notes.csv")
    new_rows, new_cases, _ = apply_adjudications(rows, cases, amended)
    verify_adjudications_applied(new_rows, new_cases, amended)
    pd.testing.assert_frame_equal(new_rows, rows)
    key = new_cases.country + "__" + new_cases.scenario_id + "__" + new_cases.variable
    queued = key.isin(CASES)
    pd.testing.assert_frame_equal(new_cases[~queued], cases[~queued])
    for note in new_cases.case_annotation[queued]:
        assert NEW in note and OLD not in note
    notes = dict(zip(key, new_cases.case_annotation, strict=True))
    assert _problems(entries, notes, LATER) == []


def test_a_later_release_that_still_publishes_the_old_text_fails():
    entries, notes = _pending_state()
    assert _problems(entries, notes, "dashboard-data-20261206") == []
    problems = _problems(entries, notes, LATER)
    assert len([p for p in problems if "still publishes" in p]) == len(CASES)
    assert all(LATER in p for p in problems)


def test_a_recorded_deferral_lets_a_later_release_keep_the_old_text():
    entries, notes = _pending_state()
    queue = copy.deepcopy(_queue())
    queue["deferred_by"].append({"release": LATER, "reason": "A stated reason."})
    assert _problems(entries, notes, LATER, queue=parse_queue(queue)) == []
    # The deferral covers that release only.
    assert _problems(entries, notes, "dashboard-data-30000101", queue=queue)


def test_an_applied_record_with_an_unchanged_note_fails():
    entries, _ = _applied_state()
    _, notes = _pending_state()
    assert any("disagree" in p for p in _problems(entries, notes, LATER))


def test_a_payload_that_still_publishes_the_old_text_fails():
    """Checked on stand-in payloads, with the note in ASCII-escaped JSON."""
    entries, notes = _applied_state()
    stale = json.dumps({"caseAnnotation": "§ " + OLD})
    problems = _problems(entries, notes, LATER, payload=stale)
    assert len(problems) == 1 and "payload" in problems[0]
    fresh = json.dumps({"caseAnnotation": "§ " + NEW})
    assert _problems(entries, notes, LATER, payload=fresh) == []


def test_an_unqueued_case_with_the_old_text_fails():
    entries, notes = _pending_state()
    other = next(e for e in entries if case_id(e) not in CASES)
    other["reasoning"] += " " + OLD + "."
    assert any("unqueued" in p for p in _problems(entries, notes, LATER))


def test_a_doubled_or_partial_amendment_fails():
    entries, notes = _pending_state()
    target = next(e for e in entries if case_id(e) in CASES)
    target["reasoning"] += " " + NEW + "."
    assert any("both" in p for p in _problems(entries, notes, _pointer_tag()))
    target["reasoning"] += " " + OLD + "."
    assert any("2 times" in p for p in _problems(entries, notes, _pointer_tag()))


@pytest.mark.parametrize(
    "mutate",
    [
        lambda q: q.pop("deferred_by"),
        lambda q: q["amendments"][0].update(field="case_annotation"),
        lambda q: q["amendments"][0].update(reason=" "),
        lambda q: q["amendments"][0].pop("reason"),
        lambda q: q["amendments"].append(dict(q["amendments"][0])),
        lambda q: q["amendments"][0].update(new=q["amendments"][0]["old"] + " x"),
        lambda q: q["deferred_by"].append({"release": "dashboard-data-x"}),
        lambda q: q.update(amendments=[]),
    ],
)
def test_a_malformed_queue_is_refused(mutate):
    queue = copy.deepcopy(_queue())
    mutate(queue)
    with pytest.raises(QueuedWordingError):
        parse_queue(queue)


def test_the_stage_loader_takes_the_queue_only_for_re_judged_cases(tmp_path):
    """The queued items fit the newest driver's stage amendment shape.

    finish_ergo.load_amendments accepts them when the stage re-judged every
    case and refuses them otherwise; that refusal is why the queue exists.
    """
    sys.path.insert(0, str(ROOT / "scripts"))
    try:
        import finish_ergo as driver
    finally:
        sys.path.remove(str(ROOT / "scripts"))
    amendments = queued_amendments(_queue())
    (tmp_path / driver.AMENDMENTS).write_text(json.dumps({"amendments": amendments}))
    assert driver.load_amendments(tmp_path, frozenset(CASES)) == amendments
    with pytest.raises(SystemExit, match="was not re-judged"):
        driver.load_amendments(tmp_path, frozenset())
