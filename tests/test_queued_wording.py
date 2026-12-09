"""Wording amendments queued for a later board release (docs/queued_wording.json).

The committed files publish each queued amendment's old text only while the live
pointer names the release the queue follows, or a release that deferred it with
a reason. A board release that moves the pointer applies the queue or records
its deferral. The negative controls start from release 20261206's committed
record and case notes, which the tests read from git, so every test holds
before and after a release applies the queue, and after a later release drops
or re-decides a queued case.
"""

from __future__ import annotations

import copy
import csv
import gzip
import io
import json
import subprocess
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
# Release dashboard-data-20261206, the release the queue follows.
RELEASE_20261206_COMMIT = "4246d1217d4a58cdf409789c03567c9a30a80fdd"
RECORD = ANNOTATIONS / "us_adjudications.json"
QUEUE = ROOT / "docs/queued_wording.json"
POINTER = ROOT / "app/src/data.artifact.json"
PAYLOAD = ROOT / "paper/snapshot/20260501/runs" / RUN_LABEL / "data.json.gz"
LATER = "dashboard-data-29991231"
# The annotation CSVs a release publishes; the amendment trail keeps old texts.
ANNOTATION_CSVS = (
    "us_case_notes.csv",
    "us_audit_row_annotations.csv",
    "us_case_reference_explanations.csv",
)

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


def _read(path: Path) -> str:
    """A committed text file, its line endings kept as the driver reads them."""
    with open(path, encoding="utf-8", newline="") as stream:
        return stream.read()


def _rows(text: str) -> list[dict[str, str]]:
    """CSV rows read as the driver reads them: pandas, every field as text."""
    frame = pd.read_csv(io.StringIO(text, newline=""), dtype=str, keep_default_na=False)
    return frame.to_dict("records")


def _notes(text: str) -> dict[str, str]:
    return {
        f"{row['country']}__{row['scenario_id']}__{row['variable']}": row[
            "case_annotation"
        ]
        for row in _rows(text)
    }


@cache
def _case_notes() -> dict[str, str]:
    return _notes(_read(ANNOTATIONS / "us_case_notes.csv"))


@cache
def _base_file(name: str) -> str:
    """An annotation file as release 20261206 committed it."""
    path = f"annotations/{RUN_LABEL}/{name}"
    shown = subprocess.run(
        ["git", "-C", str(ROOT), "show", f"{RELEASE_20261206_COMMIT}:{path}"],
        capture_output=True,
    )
    assert shown.returncode == 0, (
        f"{path} at {RELEASE_20261206_COMMIT[:12]} needs git history; fetch "
        f"full history. {shown.stderr.decode(errors='replace')}"
    )
    # Decoded from bytes, so any CRLF inside a field stays as committed.
    return shown.stdout.decode("utf-8")


def _pointer_tag() -> str:
    return json.loads(POINTER.read_text())["tag"]


def _pending_state() -> tuple[list[dict], dict[str, str]]:
    """Release 20261206's record entries and case notes, every queued text pending."""
    record = json.loads(_base_file("us_adjudications.json"))
    return copy.deepcopy(record["adjudications"]), _notes(
        _base_file("us_case_notes.csv")
    )


def _applied_state() -> tuple[list[dict], dict[str, str]]:
    entries, notes = _pending_state()
    for entry in entries:
        entry["reasoning"] = entry["reasoning"].replace(OLD, NEW)
    return entries, {k: v.replace(OLD, NEW) for k, v in notes.items()}


def _problems(entries, notes, tag, queue=None, payload=None, published=None):
    return queue_problems(
        _queue() if queue is None else queue,
        record_entries=entries,
        case_notes=notes,
        pointer_tag=tag,
        payload=payload,
        published=published,
    )


def test_the_queue_holds_the_twelve_prompt_ambiguity_amendments():
    queue = _queue()
    assert queue["queued_after"] == "dashboard-data-20261206"
    amendments = queued_amendments(queue)
    assert {item["case_id"] for item in amendments} == CASES
    assert all(item["field"] == "reasoning" for item in amendments)
    assert {(item["old"], item["new"]) for item in amendments} == {(OLD, NEW)}
    # The amendment trail publishes each reason, so no reason may hold a contrast.
    assert all(", not " not in item["reason"] for item in amendments)


def test_release_20261206_holds_each_queued_text_once():
    """The queue matches the release it follows: every item is pending there."""
    entries, notes = _pending_state()
    by_case = {case_id(e): e for e in entries}
    for item in _queue()["amendments"]:
        entry = by_case[item["case_id"]]
        assert entry["reasoning"].count(item["old"]) == 1
        assert item["new"] not in entry["reasoning"]
        assert notes[item["case_id"]].endswith(adjudication_sentence(entry))
    assert pending_amendments(_queue(), entries) == queued_amendments(_queue())
    assert _problems(entries, notes, "dashboard-data-20261206") == []


def test_the_committed_files_follow_the_queue_rule():
    """The record, case notes and, after a release, the payload obey the queue.

    The test parses the payload (a gzip of about 8 MB, 157 MB inflated) only
    once the pointer names a release that may not publish the old text.
    """
    tag = _pointer_tag()
    payload = None
    if not pending_allowed(_queue(), tag):
        payload = json.loads(gzip.decompress(PAYLOAD.read_bytes()))
    published = [_read(ANNOTATIONS / name) for name in ANNOTATION_CSVS]
    problems = _problems(
        _record()["adjudications"],
        _case_notes(),
        tag,
        payload=payload,
        published=published,
    )
    assert problems == []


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
    rows = pd.read_csv(io.StringIO(_base_file("us_audit_row_annotations.csv")))
    cases = pd.read_csv(io.StringIO(_base_file("us_case_notes.csv")))
    new_rows, new_cases, _ = apply_adjudications(rows, cases, amended)
    verify_adjudications_applied(new_rows, new_cases, amended)
    pd.testing.assert_frame_equal(new_rows, rows)
    key = new_cases.country + "__" + new_cases.scenario_id + "__" + new_cases.variable
    queued = key.isin(CASES)
    pd.testing.assert_frame_equal(new_cases[~queued], cases[~queued])
    for note in new_cases.case_annotation[queued]:
        assert NEW in note and OLD not in note
    notes = dict(zip(key, new_cases.case_annotation, strict=True))
    published = [
        new_cases.to_csv(index=False),
        new_rows.to_csv(index=False),
        _base_file("us_case_reference_explanations.csv"),
    ]
    assert _problems(entries, notes, LATER, published=published) == []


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
    """Checked on stand-in payloads, parsed from ASCII-escaped JSON."""
    entries, notes = _applied_state()
    stale = json.loads(json.dumps({"cells": [{"caseAnnotation": "§ " + OLD}]}))
    problems = _problems(entries, notes, LATER, payload=stale)
    assert len(problems) == 1 and "payload" in problems[0]
    fresh = json.loads(json.dumps({"cells": [{"caseAnnotation": "§ " + NEW}]}))
    assert _problems(entries, notes, LATER, payload=fresh) == []


def _synthetic_queue(old: str, new: str) -> dict:
    return {
        "queued_after": "dashboard-data-20261206",
        "deferred_by": [],
        "amendments": [
            {
                "case_id": "us__scenario_000__ssi",
                "field": "reasoning",
                "old": old,
                "new": new,
                "reason": "A stated reason.",
            }
        ],
    }


@pytest.mark.parametrize(
    "text",
    [
        # Escapes json.dumps never writes still decode to the old text.
        '{"a": "\\u0074' + OLD[1:] + '"}',
        '{"a": "' + OLD.replace("_", "\\u005F") + '"}',
        '{"a": "' + OLD.replace(" ", "\\u0020", 1) + '"}',
        # A key, and a string nested in a list.
        '{"' + OLD + '": 1}',
        '{"a": [[1, "x ' + OLD + '"]]}',
    ],
)
def test_the_payload_check_reads_decoded_strings(text):
    problems = _problems([], {}, LATER, payload=json.loads(text))
    assert len(problems) == 1 and "payload" in problems[0]


@pytest.mark.parametrize("ensure_ascii", [True, False])
def test_the_payload_check_finds_a_non_ascii_old_text_either_way(ensure_ascii):
    old, new = "§ 1382 says the reference, not the model\x7f", "§ 1382 says it"
    queue = _synthetic_queue(old, new)
    stale = json.dumps({"caseAnnotation": "a " + old}, ensure_ascii=ensure_ascii)
    problems = _problems([], {}, LATER, queue=queue, payload=json.loads(stale))
    assert len(problems) == 1 and "1 times" in problems[0]
    fresh = json.dumps({"caseAnnotation": "a " + new}, ensure_ascii=ensure_ascii)
    assert _problems([], {}, LATER, queue=queue, payload=json.loads(fresh)) == []


def test_literal_escape_text_is_not_a_hit():
    """A string holding the six characters of an escape is not the character."""
    queue = _synthetic_queue("§", "section")
    payload = json.loads('{"a": "\\\\u00a7"}')
    assert payload == {"a": "\\u00a7"}
    assert _problems([], {}, LATER, queue=queue, payload=payload) == []


def test_an_unqueued_case_with_the_old_text_fails():
    entries, notes = _pending_state()
    other = next(e for e in entries if case_id(e) not in CASES)
    other["reasoning"] += " " + OLD + "."
    assert any("unqueued" in p for p in _problems(entries, notes, LATER))


def test_an_unqueued_case_note_with_the_old_text_fails():
    entries, notes = _applied_state()
    other = next(case for case in notes if case not in CASES)
    notes[other] += " " + OLD + "."
    problems = _problems(entries, notes, LATER)
    assert any("case notes hold" in p and other in p for p in problems)


@pytest.mark.parametrize("column", ["reference_bug_hypothesis", "case_annotation"])
def test_an_annotation_field_with_the_old_text_fails(column):
    """Any column of the annotation CSVs counts, not only the case note."""
    entries, notes = _applied_state()
    frame = pd.read_csv(
        io.StringIO(_base_file("us_case_notes.csv"), newline=""),
        dtype=str,
        keep_default_na=False,
    ).map(lambda value: value.replace(OLD, NEW))
    assert _problems(entries, notes, LATER, published=[frame.to_csv(index=False)]) == []
    frame.loc[0, column] = f'The judge wrote "that {OLD}".'
    published = [frame.to_csv(index=False)]
    problems = _problems(entries, notes, LATER, published=published)
    assert any("annotation files publish" in p and "1 times" in p for p in problems)
    deferred = _problems(entries, notes, "dashboard-data-20261206", published=published)
    assert not any("annotation files" in p for p in deferred)


@pytest.mark.parametrize(
    "field",
    [
        # Past the csv module's 131,072-character field limit.
        "x" * 140_000 + " " + OLD,
        # pandas ends a field at a NUL; the raw text keeps what follows.
        "Valid diagnosis.\x00" + OLD,
        # A field with quotes and a line break.
        'He said "' + OLD + '".\r\nNext line.',
    ],
)
def test_the_csv_check_reads_raw_text_whatever_a_parser_does(field):
    text = pd.DataFrame({"country": ["us"], "annotation": [field]}).to_csv(index=False)
    problems = _problems([], {}, LATER, published=[text])
    assert any("annotation files publish" in p and "1 times" in p for p in problems)


def test_a_queued_text_with_a_quote_is_found_with_its_quotes_doubled():
    old = 'the "reference" alone'
    queue = _synthetic_queue(old, "the reference")
    text = pd.DataFrame({"a": ["x " + old]}).to_csv(index=False)
    assert '""reference""' in text
    problems = _problems([], {}, LATER, queue=queue, published=[text])
    assert any("annotation files publish" in p for p in problems)


def test_a_crlf_inside_a_note_survives_the_reader(tmp_path):
    """The tests read CSVs as the driver does, keeping a CRLF inside a field."""
    entries, notes = _applied_state()
    case = sorted(CASES)[0]
    entry = next(e for e in entries if case_id(e) == case)
    entry["reasoning"] = entry["reasoning"].replace(". ", ".\r\n", 1)
    prose = notes[case].split(" Developer adjudication (")[0]
    note = prose + adjudication_sentence(entry)
    country, scenario, variable = case.split("__")
    path = tmp_path / "notes.csv"
    with open(path, "w", encoding="utf-8", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(["country", "scenario_id", "variable", "case_annotation"])
        writer.writerow([country, scenario, variable, note])
    read = _notes(_read(path))
    assert "\r\n" in read[case]
    notes[case] = read[case]
    assert _problems(entries, notes, LATER) == []


def test_a_note_amendment_after_the_adjudication_sentence_passes():
    """A release's own case-note amendment may append text after the sentence."""
    entries, notes = _applied_state()
    case = sorted(CASES)[0]
    notes[case] += " This case remains excluded."
    assert _problems(entries, notes, LATER) == []


def test_note_prose_may_keep_the_new_wording_after_the_reasoning_moves_on():
    """A release may reword the queued result and amend the note's own prose."""
    entries, notes = _applied_state()
    case = sorted(CASES)[0]
    entry = next(e for e in entries if case_id(e) == case)
    entry["reasoning"] = entry["reasoning"].replace(
        NEW, "the prompt_ambiguity class marks an indeterminate reference"
    )
    prose = notes[case].split(" Developer adjudication (")[0]
    notes[case] = f"{prose} In this case {NEW}." + adjudication_sentence(entry)
    assert _problems(entries, notes, LATER) == []


def test_an_applied_note_without_its_adjudication_sentence_fails():
    entries, notes = _applied_state()
    case = sorted(CASES)[0]
    notes[case] = notes[case].split(" Developer adjudication (")[0] + " " + NEW
    problems = _problems(entries, notes, LATER)
    assert any("adjudication sentence" in p for p in problems)


def test_a_queued_case_that_leaves_or_is_re_decided_passes():
    """A later release may drop a queued decision or give it new reasoning."""
    entries, notes = _applied_state()
    dropped, redecided = sorted(CASES)[:2]
    entries = [e for e in entries if case_id(e) != dropped]
    notes[dropped] = notes[dropped].split(" Developer adjudication (")[0]
    entry = next(e for e in entries if case_id(e) == redecided)
    entry["reasoning"] = "The prompt leaves the reference open."
    notes[redecided] = notes[redecided].split(" Developer adjudication (")[0] + (
        adjudication_sentence(entry)
    )
    assert _problems(entries, notes, LATER) == []
    assert pending_amendments(_queue(), entries) == []


def test_a_doubled_or_partial_amendment_fails():
    entries, notes = _pending_state()
    target = next(e for e in entries if case_id(e) in CASES)
    target["reasoning"] += " " + NEW + "."
    assert any("both" in p for p in _problems(entries, notes, _pointer_tag()))
    target["reasoning"] += " " + OLD + "."
    assert any("2 times" in p for p in _problems(entries, notes, _pointer_tag()))


def test_a_doubled_new_text_fails():
    entries, notes = _applied_state()
    target = next(e for e in entries if case_id(e) in CASES)
    target["reasoning"] += " " + NEW + "."
    notes[case_id(target)] = notes[case_id(target)].split(" Developer adjudication (")[
        0
    ] + adjudication_sentence(target)
    problems = _problems(entries, notes, LATER)
    assert any("new text 2 times" in p for p in problems)


@pytest.mark.parametrize(
    "mutate",
    [
        lambda q: q.pop("deferred_by"),
        lambda q: q["amendments"][0].update(field="case_annotation"),
        lambda q: q["amendments"][0].update(field=[]),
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
