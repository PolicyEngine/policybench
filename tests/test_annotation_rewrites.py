"""Committed rewrites of frozen audit annotations stay in force and stay wording-only.

reference_audit/2026-10-05-medicaid-031-annotations/rewrites.json corrects the text
that explained scenario_031's head Medicaid reference with a Medicare Part B premium
the engine never subtracts. A later release that rebuilds the annotation files from
an older base must carry these rewrites (or supersede the ledger), or these tests
fail. A later release that re-judges the case supersedes the rewrites of the text
its new verdict writes (row annotations and the case note), and records the
re-judging in its committed judge provenance; the rewritten reference
explanation, which no verdict writes, stays in force, and the corrected error
must not return.

A later release may also replace the rewritten explanation itself, when the engine's
own rule changed. It lists the replacement in its spec's ``wording``, bound to the
sha256 of the text it replaces. The case's notes are then the later release's, and
are held to its new explanation: the corrected error stays out of them, the income
the dropped rule gave stays out of them, and the case note gives the new figures.
The rows stay model errors while the answer is scored. A later release may also stop
scoring it, and the rows then take the class of the reason its exclusion record gives.
Or it may accept both yes and no. No answer is wrong then, and the case's rows and its
note have to be gone.
"""

from __future__ import annotations

import csv
import hashlib
import json
import re
from pathlib import Path

import pytest

from policybench.reference_readings import run_readings

ROOT = Path(__file__).resolve().parents[1]
AUDIT = ROOT / "reference_audit" / "2026-10-05-medicaid-031-annotations"
MANIFEST = ROOT / "paper" / "snapshot" / "20260501" / "manifest.json"
KEYS = {
    "us_audit_row_annotations.csv": ("scenario_id", "variable", "model"),
    "us_case_notes.csv": ("scenario_id", "variable"),
    "us_case_reference_explanations.csv": ("scenario_id", "variable"),
}
# Later releases' committed judge provenance: the cases each re-judged.
LATER_JUDGE_PROVENANCE = (ROOT / "docs" / "haiku55" / "judge_provenance.json",)
# The files a verdict writes; a re-judged case's new verdict replaces them.
VERDICT_FILES = {"us_audit_row_annotations.csv", "us_case_notes.csv"}
FIELDS = {
    "us_audit_row_annotations.csv": "annotation",
    "us_case_notes.csv": "case_annotation",
    "us_case_reference_explanations.csv": "explanation",
}


# Later releases' lists of the reference explanations they replace.
LATER_WORDING = (ROOT / "docs" / "claude56" / "spec.json",)
# The sha256 of a published explanation they replace that no rewrite here touches.
OTHER_WRONG_TEXT = "d8b7a41f3c2a092c6f9872dfbe3cc84ec9c9381b5f4b4baa88fd339ac7d2390c"
# How a release's spec marks a text nobody has written yet.
UNWRITTEN = "[LEAD: "


def _rewrites() -> list[dict]:
    return json.loads((AUDIT / "rewrites.json").read_text())["rewrites"]


def _annotation_dir() -> Path:
    manifest = json.loads(MANIFEST.read_text())
    return ROOT / manifest["audit_annotation_artifacts"]["path"]


def _rows(name: str) -> list[dict]:
    with (_annotation_dir() / name).open(newline="") as source:
        return list(csv.DictReader(source))


def _rejudged() -> set[tuple[str, str]]:
    """(scenario, output) of every case a later release re-judged."""
    cases = set()
    for path in LATER_JUDGE_PROVENANCE:
        for verdict in json.loads(path.read_text())["verdicts"]:
            _, scenario, variable = verdict["case_id"].split("__", 2)
            cases.add((scenario, variable))
    return cases


CASE = ("scenario_031", "head_medicaid_eligible")
# The words of the corrected error: the engine subtracted no such premium.
CORRECTED_ERROR = ("part b", "premium")
TO_THE_CENT = re.compile(r"\$[\d,]+\.\d{2}")


def _amount(value: float) -> str:
    return f"${value:,.2f}"


def _blank(row: dict) -> bool:
    """Whether a note is about answers a model left out. Those are misses whatever
    counts, and say nothing of the reference."""
    return "missing_output" in (
        row.get("failure_subtype"),
        row.get("case_failure_subtypes"),
    )


def _case_texts(both: bool = False) -> tuple[str, dict[str, list[str]]]:
    """The committed explanation of the case, and its notes by file. Once yes and no
    ``both`` count, a note on a blank answer isn't one of them."""
    texts = {
        name: [
            row[field]
            for row in _rows(name)
            if (row["scenario_id"], row["variable"]) == CASE
            and not (both and _blank(row))
        ]
        for name, field in FIELDS.items()
    }
    (explanation,) = texts.pop("us_case_reference_explanations.csv")
    return explanation, texts


def _households() -> list[dict]:
    """The committed release's households with several accepted answers."""
    (path,) = MANIFEST.parent.glob("runs/*/reference_exclusions.json")
    return run_readings(path.parent)


# MOCK: the readings record of a release that accepts yes and no for the case.
BOTH_COUNT = {
    "scenario_id": CASE[0],
    "outputs": [CASE[1]],
    "rows": [{"readings": [0], "values": [0]}, {"readings": [1], "values": [1]}],
}


def _both_count() -> bool:
    """Whether yes and no both count for the case, so that nobody misses it."""
    return any(
        {row["values"][home["outputs"].index(CASE[1])] for row in home["rows"]}
        == {0, 1}
        for home in _households()
        if home["scenario_id"] == CASE[0] and CASE[1] in home["outputs"]
    )


@pytest.fixture(params=["as committed", "yes and no both count"])
def release(request, monkeypatch):
    """The committed release, and the same one once yes and no both count for the
    case: no answer to it is wrong, so its rows and its note are gone."""
    if request.param == "as committed":
        return
    committed = _rows

    def rows(name: str) -> list[dict]:
        return [
            row
            for row in committed(name)
            if name not in VERDICT_FILES
            or (row["scenario_id"], row["variable"]) != CASE
        ]

    monkeypatch.setitem(globals(), "_households", lambda: [BOTH_COUNT])
    monkeypatch.setitem(globals(), "_rows", rows)


def _summary() -> dict:
    record = json.loads((AUDIT / "verification" / "engine_values.json").read_text())
    return record["summary"]


def _rewritten_explanation() -> str:
    (item,) = [i for i in _rewrites() if i["file"] not in VERDICT_FILES]
    return item["new"]


def _note_faults(
    explanation: str, notes: dict[str, list[str]], both: bool = False
) -> list[str]:
    """Where the case's notes disagree with the explanation in force. Once yes and no
    ``both`` count, any note at all is one that should be gone."""
    if both:
        return [f"{name} still holds {len(old)}" for name, old in notes.items() if old]
    summary, faults = _summary(), []
    (case_note,) = notes["us_case_notes.csv"]
    everything = [text for texts in notes.values() for text in texts]
    for word in CORRECTED_ERROR:
        if word not in explanation.lower() and any(
            word in text.lower() for text in everything
        ):
            faults.append(f"a note brings back {word!r}")
    for name in ("gross_unearned_income", "countable_income", "income_limit"):
        figure = _amount(summary[name])
        if figure in explanation and figure not in case_note:
            faults.append(f"the case note leaves out {name}, {figure}")
    # The income the old rule gave, by the year and by the month.
    dropped = summary["countable_income"]
    if _amount(dropped) not in explanation:
        for figure in (_amount(dropped), _amount(dropped / 12)):
            if any(figure in text for text in everything):
                faults.append(f"a note still counts {figure}")
    new = set(TO_THE_CENT.findall(explanation)) - set(
        TO_THE_CENT.findall(_rewritten_explanation())
    )
    if new and not any(figure in case_note for figure in new):
        faults.append(f"the case note gives none of the new figures {sorted(new)}")
    return faults


def _wording() -> list[dict]:
    return [
        item
        for path in LATER_WORDING
        for item in json.loads(path.read_text())["wording"]
    ]


def _accepted(item: dict, wording: list[dict]) -> set[str]:
    """The texts one rewrite allows: its own, and any later release's replacement
    of exactly that text."""
    replaced = hashlib.sha256(item["new"].encode()).hexdigest()
    return {item["new"]} | {
        later["new"]
        for later in wording
        if item["file"] == "us_case_reference_explanations.csv"
        and (later["scenario_id"], later["variable"])
        == (item["scenario_id"], item["variable"])
        and later["old_sha256"] == replaced
        and not later["new"].startswith(UNWRITTEN)
    }


@pytest.mark.parametrize("path", LATER_WORDING, ids=lambda path: path.parent.name)
def test_a_later_spec_replaces_both_explanations_known_to_be_wrong(path):
    """The rewritten one credits a disregard the engine no longer applies, and
    another reaches the right value by the wrong steps."""
    replaced = {i["old_sha256"] for i in json.loads(path.read_text())["wording"]}
    rewritten = hashlib.sha256(_rewritten_explanation().encode()).hexdigest()
    assert {rewritten, OTHER_WRONG_TEXT} <= replaced


def test_only_a_replacement_of_the_rewritten_text_supersedes_it():
    (item,) = [i for i in _rewrites() if i["file"] not in VERDICT_FILES]
    later = {
        "scenario_id": item["scenario_id"],
        "variable": item["variable"],
        "old_sha256": hashlib.sha256(item["new"].encode()).hexdigest(),
        "new": "MOCK: the corrected text",
        "reason": "MOCK",
    }
    own = {item["new"]}
    assert _accepted(item, []) == own
    assert _accepted(item, [later]) == own | {later["new"]}
    for fault in (
        {"old_sha256": hashlib.sha256(item["old"].encode()).hexdigest()},
        {"variable": "spouse_medicaid_eligible"},
        {"scenario_id": "scenario_032"},
        {"new": UNWRITTEN + "the corrected text]"},
    ):
        assert _accepted(item, [{**later, **fault}]) == own, fault
    note = next(i for i in _rewrites() if i["file"] == "us_case_notes.csv")
    own_note = {**later, "old_sha256": hashlib.sha256(note["new"].encode()).hexdigest()}
    assert _accepted(note, [own_note]) == {note["new"]}


def test_every_rewrite_is_in_force(release):
    rejudged, wording, both = _rejudged(), _wording(), _both_count()
    for name, key_columns in KEYS.items():
        items = [item for item in _rewrites() if item["file"] == name]
        rows = _rows(name)
        index = {}
        for row in rows:
            index.setdefault(tuple(row[c] for c in key_columns), []).append(row)
        for item in items:
            key = tuple(item[c] for c in key_columns)
            if name in VERDICT_FILES and both:
                assert all(map(_blank, index.get(key, []))), (name, key)
                continue
            assert len(index.get(key, [])) == 1, (name, key)
            if name in VERDICT_FILES and key[:2] in rejudged:
                continue  # the later verdict's text supersedes the rewrite
            assert index[key][0][FIELDS[name]] in _accepted(item, wording), (name, key)


def test_a_rejudged_case_drops_the_error_and_fits_its_explanation(release):
    """scenario_031's case was re-judged after the rewrites (the Claude Haiku
    5.5 release). The judge read the rewritten reference explanation, so its new
    text no longer explains the reference with the Medicare Part B premium the
    engine never subtracts. A release that replaces the explanation, because the
    engine now applies another rule, has its notes held to the new one. One that
    accepts yes and no has none left."""
    cases = {(item["scenario_id"], item["variable"]) for item in _rewrites()}
    assert cases == {CASE}
    assert cases <= _rejudged()
    both = _both_count()
    assert _note_faults(*_case_texts(both), both) == []
    assert _blank({"failure_subtype": "missing_output"})
    assert _blank({"case_failure_subtypes": "missing_output"})
    assert not _blank({"case_failure_subtypes": "eligibility; missing_output"})


REPLACED = (
    "MOCK: Social Security ($9,445.47), the pension ($13,608) and the IRA "
    "distribution ($800) total $23,853.47. Less $2,000.00 under the MOCK rule, "
    "$21,853.47 is within the $22,024.80 limit."
)
# Notes that fit REPLACED.
FITTING = {
    "us_case_notes.csv": [
        "MOCK: the engine counts $23,853.47 less $2,000.00, or $21,853.47, under the "
        "$22,024.80 limit."
    ],
    "us_audit_row_annotations.csv": ["MOCK: it compared $23,853 with the limit."],
}


def _faulty(name: str, extra: str) -> dict[str, list[str]]:
    return {**FITTING, name: [FITTING[name][0] + " " + extra]}


def test_notes_that_fit_a_replaced_explanation_pass():
    assert _note_faults(REPLACED, FITTING) == []


@pytest.mark.parametrize("name", sorted(VERDICT_FILES))
@pytest.mark.parametrize(
    "extra, fault",
    [
        ("The engine subtracts the Medicare Part B premium.", "brings back 'part b'"),
        ("The engine subtracts a health premium.", "brings back 'premium'"),
        ("Countable income is $21,093.47.", "still counts $21,093.47"),
        ("That is $1,757.79 a month.", "still counts $1,757.79"),
    ],
)
def test_the_old_errors_are_still_refused_once_the_explanation_is_replaced(
    name, extra, fault
):
    faults = _note_faults(REPLACED, _faulty(name, extra))
    assert any(fault in item for item in faults), faults


@pytest.mark.parametrize(
    "note, fault",
    [
        ("MOCK: $23,853.47 is under the $22,024.80 limit.", "none of the new figures"),
        ("MOCK: $21,853.47 is under the limit.", "leaves out gross_unearned_income"),
        ("MOCK: $23,853.47 less $2,000.00.", "leaves out income_limit"),
    ],
)
def test_a_case_note_that_misses_the_new_explanation_s_figures_is_refused(note, fault):
    faults = _note_faults(REPLACED, {**FITTING, "us_case_notes.csv": [note]})
    assert any(fault in item for item in faults), faults


def test_a_premium_is_allowed_where_the_explanation_in_force_subtracts_one():
    explanation = REPLACED + " The MOCK rule subtracts the Part B premium."
    notes = _faulty("us_case_notes.csv", "The rule subtracts the Part B premium.")
    assert _note_faults(explanation, notes) == []


@pytest.mark.parametrize("name", sorted(VERDICT_FILES))
def test_a_row_or_a_note_left_behind_is_refused_once_yes_and_no_count(name):
    gone = {left: [] for left in VERDICT_FILES}
    assert _note_faults(REPLACED, gone, True) == []
    left = {**gone, name: FITTING[name]}
    assert _note_faults(REPLACED, left, True) == [f"{name} still holds 1"]


def test_only_yes_and_no_for_the_case_itself_settle_it(monkeypatch):
    for change, settled in (
        ({}, True),
        ({"scenario_id": "scenario_032"}, False),
        ({"outputs": ["spouse_medicaid_eligible"]}, False),
        ({"rows": BOTH_COUNT["rows"][:1]}, False),
    ):
        home = {**BOTH_COUNT, **change}
        monkeypatch.setitem(globals(), "_households", lambda home=home: [home])
        assert _both_count() is settled, change
    monkeypatch.setitem(globals(), "_households", lambda: [])
    assert not _both_count()


def test_no_rewritten_text_survives_anywhere():
    old_texts = {item["old"] for item in _rewrites()}
    for name, field in FIELDS.items():
        for row in _rows(name):
            assert row[field] not in old_texts, (name, row["scenario_id"])


def test_rewrites_are_wording_only_and_well_formed():
    rewrites = _rewrites()
    assert rewrites
    keys = set()
    for item in rewrites:
        assert item["file"] in KEYS
        assert item["field"] == FIELDS[item["file"]]
        assert item["old"] != item["new"]
        assert item["reason"].strip()
        key = (item["file"], *(item[c] for c in KEYS[item["file"]]))
        assert key not in keys, key
        keys.add(key)
        # A rewrite carries text only: no class, source or subtype field.
        assert set(item) <= {
            "file",
            "field",
            "scenario_id",
            "variable",
            "model",
            "old",
            "new",
            "reason",
        }


# The failure class of a dropped answer's rows, by its record's reason code.
CLASS_FOR_REASON = {
    "reference_depends_on_unlisted_input": "prompt_ambiguity",
    "reference_engine_defect": "reference_engine_defect",
    "reference_law_published_after_freeze": "reference_later_law",
}


def _class_in_force(case: tuple[str, str], exclusions: list[dict]) -> str:
    """A model error while the case is scored, and its exclusion's class after."""
    reasons = [
        CLASS_FOR_REASON[record["reason_code"]]
        for record in exclusions
        if (record["scenario_id"], record["variable"]) == case
    ]
    assert len(reasons) <= 1
    return reasons[0] if reasons else "llm_error"


def _class_faults(rows: list[dict], exclusions: list[dict]) -> list[tuple]:
    """The rewritten rows whose failure class is not the one in force."""
    return [
        (row["model"], row["failure_source"], row["reference_suspect"])
        for row in rows
        if (row["failure_source"], row["reference_suspect"])
        != (_class_in_force((row["scenario_id"], row["variable"]), exclusions), "False")
    ]


def test_rewritten_rows_keep_their_classes(release):
    """The rows stay model errors, whichever explanation is in force, until a release
    stops scoring the answer. They go once it accepts yes and no."""
    rewritten = {
        (item["scenario_id"], item["variable"], item["model"])
        for item in _rewrites()
        if item["file"] == "us_audit_row_annotations.csv"
    }
    rows = [
        row
        for row in _rows("us_audit_row_annotations.csv")
        if (row["scenario_id"], row["variable"], row["model"]) in rewritten
    ]
    assert rewritten and len(rows) == (0 if _both_count() else len(rewritten))
    (exclusions_path,) = MANIFEST.parent.glob("runs/*/reference_exclusions.json")
    committed = json.loads(exclusions_path.read_text())["exclusions"]
    assert _class_faults(rows, committed) == []
    # The same rule on both sides of a drop, with a made-up class for each row.
    columns = KEYS["us_audit_row_annotations.csv"]
    rows = [
        {**dict(zip(columns, key)), "reference_suspect": "False"}
        for key in sorted(rewritten)
    ]
    scored = [
        record
        for record in committed
        if (record["scenario_id"], record["variable"]) != CASE
    ]
    assert {(row["scenario_id"], row["variable"]) for row in rows} == {CASE}
    for reason in (None, *CLASS_FOR_REASON):
        dropped = {
            **dict(zip(("scenario_id", "variable"), CASE)),
            "reason_code": reason,
        }
        exclusions = [*scored, dropped] if reason else scored
        right = CLASS_FOR_REASON.get(reason, "llm_error")
        held = [{**row, "failure_source": right} for row in rows]
        assert _class_faults(held, exclusions) == []
        for change in (
            {"failure_source": "benchmark_issue"},
            {"failure_source": "llm_error" if reason else "prompt_ambiguity"},
            {"reference_suspect": "True"},
        ):
            assert (
                len(_class_faults([{**held[0], **change}, *held[1:]], exclusions)) == 1
            )


def test_engine_record_backs_the_figures_the_text_states():
    """The recomputed engine values are the ones the rewritten texts give."""
    record = json.loads((AUDIT / "verification" / "engine_values.json").read_text())
    summary = record["summary"]
    assert record["published_reference"] == 1.0
    assert summary["countable_income"] <= summary["income_limit"]
    for reading in ("no_part_b", "not_enrolled"):
        assert (
            record["readings"][reading][
                "medicaid_optional_senior_or_disabled_countable_income"
            ]
            == record["readings"]["modeled"][
                "medicaid_optional_senior_or_disabled_countable_income"
            ]
        )
    texts = [
        item["new"]
        for item in _rewrites()
        if item["file"] in ("us_case_notes.csv", "us_case_reference_explanations.csv")
    ]
    assert len(texts) == 2
    for name in ("gross_unearned_income", "countable_income", "income_limit"):
        assert all(_amount(summary[name]) in text for text in texts), name
