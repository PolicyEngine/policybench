"""Every reader of a miss follows the reading the board scored the model under."""

import hashlib
import importlib.util
import itertools
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from policybench import analysis, annotation_validation, case_annotations, recount
from policybench.audit import (
    build_audit_cases,
    collect_audit,
    prepare_audit,
    render_case_prompt,
)
from policybench.case_annotations import _format_value, cases_that_fit, value_words
from policybench.consensus import ConsensusParams, consensus_flags
from policybench.dashboard_schema import validate_dashboard_payload
from policybench.fold_board import fold_board
from policybench.full_run_export import (
    CASE_JUDGED_REFERENCE,
    CASE_SCORED_AGAINST,
    CASE_VALUE_COLUMNS,
    JUDGED_REFERENCE,
    ROW_VALUE_COLUMNS,
    SCORED_AGAINST,
    load_annotations,
    load_case_annotations,
    merge_annotations,
    merge_case_annotations,
)
from policybench.manuscript_views import flatten_scored_predictions
from policybench.reference_adversary import build_adversary_cases
from policybench.reference_exclusions import (
    load_reference_exclusions,
    split_reference,
)
from policybench.reference_readings import (
    ReferenceReadingError,
    load_reference_readings,
    run_readings,
    verify_payload_readings,
)
from policybench.saved_csv import read_csv
from policybench.unlisted_input_sweep import accepted_rows

OUTPUTS = ("snap", "ssi", "tanf", "head_medicaid_eligible")
EXCLUDED = ("s2", "ssi")
KEY = ["model", "scenario_id", "variable"]


def household(truth: dict, scenario: str, facts: dict) -> dict:
    """A record entry with a row for every combination of the facts' readings."""
    outputs = sorted(v for _, moved in facts.values() for v in moved)
    rows = []
    for picks in itertools.product(*(range(size) for size, _ in facts.values())):
        moves = {
            v: k
            for k, (_, moved) in zip(picks, facts.values(), strict=True)
            for v in moved
        }
        rows.append(
            {
                "readings": list(picks),
                "values": [
                    abs(truth[scenario, v] - moves[v])
                    if v.endswith("eligible")
                    else truth[scenario, v] + 100.0 * moves[v] * (n + 1)
                    for n, v in enumerate(outputs)
                ],
            }
        )
    return {
        "scenario_id": scenario,
        "facts": [
            {
                "fact": f"Not stated: {fact}.",
                "outputs": sorted(moved),
                "readings": [
                    {"text": f"Reading {k} of {fact}.", "source": "test"}
                    for k in range(size)
                ],
            }
            for fact, (size, moved) in facts.items()
        ],
        "outputs": outputs,
        "rows": rows,
    }


def name_the_record(us: Path) -> None:
    """The reference sidecar as a release leaves it: it names the readings record
    that is in the folder, or none."""
    record, revisions = us / "reference_readings.json", []
    if record.exists():
        entries = json.loads(record.read_text())["households"]
        named = {
            "sha256": hashlib.sha256(record.read_bytes()).hexdigest(),
            "households": len(entries),
            "outputs": sum(len(entry["outputs"]) for entry in entries),
        }
        revisions = [{"accepted_readings": named}]
    (us / "reference_outputs.csv.meta.json").write_text(
        json.dumps({"revisions": revisions})
    )


def write_run(folder: Path, seed: int, name: str = "us_full_run") -> Path:
    """Three households, two with readings; answers drawn from the accepted amounts."""
    rng = np.random.default_rng(seed)
    us = folder / name
    us.mkdir(parents=True)
    truth = {
        (f"s{i}", v): float(rng.integers(0, 2))
        if v.endswith("eligible")
        else float(rng.integers(0, 4) * 1000)
        for i in range(3)
        for v in OUTPUTS
    }
    pd.DataFrame(
        [(s, v, x) for (s, v), x in truth.items()],
        columns=["scenario_id", "variable", "value"],
    ).to_csv(us / "reference_outputs.csv", index=False)
    households = [
        # Two facts, one of which also decides an eligibility answer.
        household(
            truth, "s0", {"who paid": (2, OUTPUTS[::2]), "whose": (2, OUTPUTS[1::2])}
        ),
        # One fact with three readings, which leaves eligibility alone.
        household(truth, "s1", {"what kind": (3, OUTPUTS[:3])}),
    ]
    (us / "reference_readings.json").write_text(json.dumps({"households": households}))
    name_the_record(us)
    # One output of the third household is excluded.
    exclusion = {
        "scenario_id": EXCLUDED[0],
        "variable": EXCLUDED[1],
        "reason_code": "reference_depends_on_unlisted_input",
        "unlisted_input": "an input",
        "alternative_reading": "test",
        "frozen_value": truth[EXCLUDED],
        "alternative_value": truth[EXCLUDED] + 5,
        "engine_version": "0",
        "decided_on": "2026-12-22",
        "decided_by": "test",
    }
    (us / "reference_exclusions.json").write_text(
        json.dumps({"exclusions": [exclusion]})
    )
    # The reference, $7 off, within $1 but outside 1% of a small amount, and blank.
    pool = {
        key: [x, x + 7.0, x + 0.6, float("nan")]
        + [
            row["values"][h["outputs"].index(key[1])]
            for h in households
            if h["scenario_id"] == key[0] and key[1] in h["outputs"]
            for row in h["rows"][1:]
        ]
        for key, x in truth.items()
    }
    pd.DataFrame(
        [
            (f"m{m}", s, v, pool[s, v][int(rng.integers(0, len(pool[s, v])))])
            for m in range(6)
            for s, v in truth
        ],
        columns=[*KEY, "prediction"],
    ).to_csv(us / "predictions.csv", index=False)
    pd.DataFrame(
        {
            "scenario_id": ["s0", "s1", "s2"],
            "country": "us",
            "state": ["WI", "CA", "TX"],
            "filing_status": "SINGLE",
            "num_adults": 1,
            "num_children": 0,
            "total_income": [100.0, 90000.0, 20000.0],
        }
    ).to_csv(us / "scenarios.csv", index=False)
    return us


def analyzed(us: Path, **options) -> tuple:
    types = dict.fromkeys(KEY, str)
    exclusions = load_reference_exclusions(us / "reference_exclusions.json")
    truth, excluded = split_reference(
        read_csv(us / "reference_outputs.csv", dtype=types), exclusions
    )
    answers = read_csv(us / "predictions.csv", dtype=types)
    scenarios = read_csv(us / "scenarios.csv", dtype=types)
    readings = load_reference_readings(us)
    result = analysis.analyze_no_tools(
        truth, answers, scenarios=scenarios, reference_readings=readings, **options
    )
    return truth, answers, result, scenarios, readings, excluded, exclusions


def payload_for(us: Path, notes: pd.DataFrame | None = None) -> dict:
    truth, answers, result, scenarios, readings, excluded, exclusions = analyzed(us)
    if notes is not None:
        answers = answers.merge(notes, on=KEY, how="left")
    return analysis.build_dashboard_payload(
        truth,
        answers,
        result,
        scenarios,
        policyengine_bundles={},
        reference_readings=readings,
        excluded_reference=excluded,
        reference_exclusions=exclusions,
    )


def board_misses(payload: dict, scored_only=True) -> set[tuple[str, str, str]]:
    """The rows below full credit on the audit's threshold, which is stricter than
    Exact for a small amount and is what the site compares annotations with."""
    return {
        (model, scenario, variable)
        for scenario, outputs in payload["scenarioPredictions"].items()
        for variable, cells in outputs.items()
        for model, cell in cells.items()
        if cell["thresholdScore"] < 100 and (cell["scored"] or not scored_only)
    }


def keys(frame: pd.DataFrame) -> set[tuple[str, str, str]]:
    return set(frame[KEY].astype(str).itertuples(index=False, name=None))


NOTE_FIELDS = ("annotation", "failureSource", "failureSubtype")
CASE_FIELDS = ("caseAnnotation", "caseFailureSources", "caseFailureSubtypes")


def judged(us: Path, audit: Path) -> tuple[pd.DataFrame, pd.DataFrame]:
    """The row annotations and case notes a release's triage writes for a run, from a
    MOCK verdict on every case."""
    for case in prepare_audit(us, audit, template_version=2):
        if case.to_manifest_row()["parse_failure_only"]:
            continue
        mock = {"failure_source": "llm_error", "failure_subtype": "other"}
        verdict = {
            **{f"case_{name}": value for name, value in mock.items()},
            "rationale": f"MOCK note on {case.case_id}.",
            "models": [
                {**mock, "model": m.model, "diagnosis": f"MOCK note on {m.model}."}
                for m in case.wrong_models
            ],
        }
        path = audit / "cases" / case.case_id / "verdict.json"
        path.write_text(json.dumps(verdict))
    out = collect_audit(us, audit)
    assert out["missing"].empty and out["hedged"].empty
    names = {f"case_failure_{x}": f"case_failure_{x}s" for x in ("source", "subtype")}
    return out["row"], out["case"].rename(columns=names)


def write_notes(us: Path, rows: pd.DataFrame, cases: pd.DataFrame) -> Path:
    folder = us.parent / "annotations"
    folder.mkdir(exist_ok=True)
    rows.to_csv(folder / "us_audit_row_annotations.csv", index=False)
    cases.to_csv(folder / "us_case_notes.csv", index=False)
    return folder


def noted_cells(us: Path) -> tuple[dict[tuple[str, str, str], dict], set]:
    """The payload's cells with the notes of the run's own files, by answer, and the
    misses the publishing check refuses for want of a judge's class."""
    answers = read_csv(us / "predictions.csv", dtype=dict.fromkeys(KEY, str))[KEY]
    notes = merge_annotations(answers, load_annotations(us))
    notes = merge_case_annotations(notes, load_case_annotations(us))
    payload = json.loads(json.dumps(payload_for(us, notes)))
    errors = validate_dashboard_payload(
        {"countries": {"us": payload}}, require_failure_annotations=True
    )
    cells = {
        (model, scenario, variable): cell
        for scenario, outputs in payload["scenarioPredictions"].items()
        for variable, by_model in outputs.items()
        for model, cell in by_model.items()
    }
    unread = {
        key
        for key, cell in cells.items()
        if cell["thresholdScore"] < 100 and "failureSource" not in cell
    }
    assert len([e for e in errors if "no judged failureSource" in e]) == len(unread)
    return cells, unread


def shows(cell: dict, fields: tuple[str, ...]) -> bool:
    """Whether the cell has the whole note. It never has a part of one."""
    held = [field in cell for field in fields]
    assert all(held) or not any(held)
    return all(held)


@pytest.mark.parametrize("seed", range(6))
def test_the_audit_lists_exactly_the_rows_below_full_credit(tmp_path, seed):
    us = write_run(tmp_path, seed)
    payload = payload_for(us)
    missed = board_misses(payload)

    assert payload["readingPicks"]
    assert keys(annotation_validation.wrong_prediction_rows(us)) == missed
    # The case list also names an excluded output's misses, against the reference.
    wrong = case_annotations.wrong_prediction_rows(us)
    assert keys(wrong) == board_misses(payload, scored_only=False)
    assert {k for k in keys(wrong) if k[1:] != EXCLUDED} == missed
    # The row carries both amounts: what the model was scored against and the key's.
    truth = read_csv(us / "reference_outputs.csv").set_index(
        ["scenario_id", "variable"]
    )["value"]
    for row in wrong.itertuples():
        cell = payload["scenarioPredictions"][row.scenario_id][row.variable][row.model]
        assert row.reference_value == truth[row.scenario_id, row.variable]
        if (row.scenario_id, row.variable) == EXCLUDED:
            assert row.value == row.reference_value
            continue
        assert row.value == cell.get("acceptedValue", cell["groundTruth"])


def test_the_picks_use_population_weights_whatever_the_folder_is_called(tmp_path):
    named = [write_run(tmp_path / n, 1, n) for n in ("us", "us_full_run_2026")]
    first, second = (
        keys(annotation_validation.wrong_prediction_rows(u)) for u in named
    )
    assert first == second == board_misses(payload_for(named[0]))


@pytest.mark.parametrize("seed", range(6))
def test_the_recount_agrees_and_sees_a_changed_pick(tmp_path, seed):
    us = write_run(tmp_path, seed)
    payload = payload_for(us)
    reference = recount.read_reference(us / "reference_outputs.csv")
    answers: dict = {}
    for row in read_csv(us / "predictions.csv").itertuples(index=False):
        answers.setdefault(row.model, {})[row.scenario_id, row.variable] = (
            recount.as_number(row.prediction)
        )
    record = recount.read_readings(us / "reference_readings.json")

    def problems(p, r=record):
        return recount.payload_problems(p, reference, {EXCLUDED}, answers, record=r)

    assert problems(payload) == []
    assert problems(payload, [])
    # Each published statement about the readings is checked, not only the scores.
    for name in ("referenceReadings", "readingPicks", "zeroAcceptedValues"):
        without = {k: v for k, v in payload.items() if k != name}
        assert any(name in p for p in problems(without)), name
    other = json.loads(json.dumps(payload))
    model, picked = next(iter(other["readingPicks"].items()))
    scenario = next(iter(picked))
    offered = {"s0": ("0-1", "1-0"), "s1": ("1", "2")}[scenario]
    picked[scenario] = next(name for name in offered if name != picked[scenario])
    assert any("readingPicks" in p for p in problems(other))
    other = json.loads(json.dumps(payload))
    other["referenceReadings"][0]["facts"][0]["readings"][0]["text"] = "Another text."
    assert any("referenceReadings" in p for p in problems(other))
    cell = next(
        cell
        for outputs in payload["scenarioPredictions"].values()
        for cells in outputs.values()
        for cell in cells.values()
        if "acceptedValue" in cell
    )
    cell["acceptedValue"] += 5
    assert problems(payload)


def test_the_release_names_the_readings_file_it_was_built_with(tmp_path):
    us = write_run(tmp_path, 1)
    payload, path = payload_for(us), us / "reference_readings.json"
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    recount.verify_board(payload, us, readings_sha256=digest)
    with pytest.raises(recount.RecountError, match="the release names None"):
        recount.verify_board(payload, us)
    path.unlink()
    with pytest.raises(recount.RecountError, match="the run has None"):
        recount.verify_board(payload, us, readings_sha256=digest)


def test_a_repeated_amount_stops_the_recount_too(tmp_path):
    path = tmp_path / "reference_readings.json"
    path.write_text('{"households": [{"rows": 1, "rows": 2}]}')
    with pytest.raises(recount.RecountError, match="given twice"):
        recount.read_readings(path)


def test_no_note_goes_out_that_does_not_say_what_it_is_about(tmp_path):
    us = write_run(tmp_path, 0)
    plain = tmp_path / "plain"
    plain.mkdir()
    for name in ("reference_outputs.csv", "reference_exclusions.json"):
        (plain / name).write_text((us / name).read_text())
    for name in ("predictions.csv", "scenarios.csv"):
        (plain / name).write_text((us / name).read_text())
    # The notes of a board scored against the reference alone.
    noted = pd.DataFrame(
        sorted(board_misses(payload_for(plain), scored_only=False)), columns=KEY
    ).assign(
        annotation="Too high.",
        failure_source="llm_error",
        failure_subtype="other",
        case_annotation="Both too high.",
        case_failure_sources="llm_error",
        case_failure_subtypes="other",
    )
    payload = json.loads(json.dumps(payload_for(us, noted)))
    cells = [
        cell
        for outputs in payload["scenarioPredictions"].values()
        for by_model in outputs.values()
        for cell in by_model.values()
    ]
    names = {
        "annotation",
        "failureSource",
        "failureSubtype",
        "caseAnnotation",
        "caseFailureSources",
        "caseFailureSubtypes",
    }
    # The files of a run without a record don't name the reference they were judged
    # on, and here an answer can be scored on another amount.
    assert {"acceptedValue" in c for c in cells} == {True, False}
    assert not any(names & set(c) for c in cells)
    # A miss left without its note can't be published until a judge has read it.
    bundle = {"countries": {"us": payload}}
    errors = validate_dashboard_payload(bundle, require_failure_annotations=True)
    unread = [e for e in errors if "no judged failureSource" in e]
    assert len(unread) == sum(c["thresholdScore"] < 100 for c in cells)


@pytest.mark.parametrize("seed", range(4))
def test_a_note_on_an_earlier_reference_goes_out_with_no_answer(tmp_path, seed):
    """MOCK: $150 was judged too high for a reference of $100. The reference is then
    corrected to $200, for which it is too low."""
    us, output = write_run(tmp_path, seed, "us"), ("s2", "snap")
    answer_all(us, output, 150.0)

    def refer_to(value: float) -> None:
        truth = read_csv(us / "reference_outputs.csv")
        truth.loc[(truth[KEY[1:]] == output).all(axis=1), "value"] = value
        truth.to_csv(us / "reference_outputs.csv", index=False)

    refer_to(100.0)
    rows, cases = judged(us, tmp_path / "audit")
    write_notes(us, rows, cases)
    before, unread = noted_cells(us)
    assert not unread
    for cell in before.values():
        missed = cell["thresholdScore"] < 100
        assert shows(cell, NOTE_FIELDS) == shows(cell, CASE_FIELDS) == missed
    audit = annotation_validation.validate_run_audit(us)
    assert {name: len(frame) for name, frame in audit.items()} == dict.fromkeys(
        ("missing_rows", "missing_cases", "extra_rows", "extra_cases"), 0
    ) | {"unresolved_rows": 0}

    refer_to(200.0)
    after, unread = noted_cells(us)
    corrected = {key for key in after if key[1:] == output}
    assert unread == corrected != set()
    assert not any(shows(after[key], CASE_FIELDS) for key in corrected)
    assert all(after[key] == before[key] for key in after.keys() - corrected)
    audit = annotation_validation.validate_run_audit(us)
    assert keys(audit["missing_rows"]) == corrected
    assert audit["missing_cases"][KEY[1:]].values.tolist() == [list(output)]
    assert audit["extra_rows"].empty and audit["extra_cases"].empty

    # The rows judged again, beside the case note that wasn't.
    rows, again = judged(us, tmp_path / "again")
    write_notes(us, rows, cases)
    cells, unread = noted_cells(us)
    assert not unread
    assert all(shows(cells[key], NOTE_FIELDS) for key in corrected)
    assert not any(shows(cells[key], CASE_FIELDS) for key in corrected)
    audit = annotation_validation.validate_run_audit(us)
    assert audit["missing_rows"].empty and len(audit["missing_cases"]) == 1
    write_notes(us, rows, again)
    assert annotation_validation.validate_run_audit(us)["missing_cases"].empty


def test_a_note_names_its_reference_where_no_miss_is_on_another_answer(tmp_path):
    us = write_run(tmp_path, 0, "us")
    for *key, value in read_csv(us / "reference_outputs.csv").values.tolist():
        answer_all(us, tuple(key), value + 7 * (key == ["s2", "snap"]))
    rows, cases = judged(us, tmp_path / "audit")
    assert JUDGED_REFERENCE in rows and SCORED_AGAINST not in rows
    assert CASE_JUDGED_REFERENCE in cases and CASE_SCORED_AGAINST not in cases
    write_notes(us, rows, cases)
    cells, unread = noted_cells(us)
    assert not unread
    assert {key[1:] for key, cell in cells.items() if shows(cell, CASE_FIELDS)} == {
        ("s2", "snap")
    }


@pytest.mark.parametrize("seed", range(4))
def test_a_case_note_is_held_to_every_answer_its_misses_were_judged_on(tmp_path, seed):
    us = write_run(tmp_path, seed, "us")
    rows, cases = judged(us, tmp_path / "audit")
    others = cases[CASE_SCORED_AGAINST] != ""
    assert others.any() and not others.all()
    several = set(cases.loc[others, KEY[1:]].itertuples(index=False, name=None))
    listed = {(e["scenario_id"], v) for e in run_readings(us) for v in e["outputs"]}
    assert several <= listed
    # Without its list, the note on a question with several answers goes out nowhere.
    # On any other question, no list is what the audit writes.
    for blank in ("", "{}"):
        write_notes(us, rows, cases.assign(**{CASE_SCORED_AGAINST: blank}))
        cells, unread = noted_cells(us)
        assert not unread
        for key, cell in cells.items():
            missed = cell["thresholdScore"] < 100
            assert shows(cell, NOTE_FIELDS) == missed
            assert shows(cell, CASE_FIELDS) == (missed and key[1:] not in several)
        unnamed = annotation_validation.validate_run_audit(us)["missing_cases"]
        assert set(unnamed[KEY[1:]].itertuples(index=False, name=None)) == several


def test_the_notes_of_a_board_with_one_answer_each_still_go_out(tmp_path):
    """The files of the releases before this kind of run name no value at all."""
    us = write_run(tmp_path, 0, "us")
    (us / "reference_readings.json").unlink()
    name_the_record(us)
    rows, cases = judged(us, tmp_path / "audit")
    assert not {*ROW_VALUE_COLUMNS, *CASE_VALUE_COLUMNS} & {*rows.columns, *cases}
    write_notes(us, rows, cases)
    cells, unread = noted_cells(us)
    assert not unread
    for cell in cells.values():
        missed = cell["thresholdScore"] < 100
        assert shows(cell, NOTE_FIELDS) == shows(cell, CASE_FIELDS) == missed
    audit = annotation_validation.validate_run_audit(us)
    assert all(frame.empty for frame in audit.values())


def test_a_case_note_goes_when_one_of_its_misses_is_scored_on_another_value():
    """MOCK: accepted $100 and $200. A note on a miss judged against $200 can't stay
    beside that answer scored against $100, nor beside another model's miss once the
    first one is right. A later miss needs a value the note covers. A note that names
    no miss can't say when one of its own is gone."""
    accepted = {("s", "snap"): {100.0: "$100.00", 200.0: "$200.00"}}

    def fits(
        judged: dict | str, now: dict, reference="$100.00", words=accepted
    ) -> bool:
        held = judged if isinstance(judged, str) else json.dumps(judged)
        case = {CASE_JUDGED_REFERENCE: reference, CASE_SCORED_AGAINST: held}
        rows = [
            {
                **{"scenario_id": "s", "variable": "snap", "model": model},
                **{"value": value, "reference_value": 100.0, **case},
            }
            for model, value in now.items()
        ]
        found = cases_that_fit(rows, "us", words)
        assert found <= {("s", "snap")}
        return bool(found)

    one, two = {"a": "$200.00"}, {"a": "$200.00", "b": "$100.00"}
    assert fits(one, {"a": 200.0}) and fits(two, {"a": 200.0, "b": 100.0})
    assert not fits(one, {"a": 100.0})
    assert not fits(two, {"b": 100.0})
    assert not fits(two, {"a": 100.0, "b": 200.0})
    assert fits(one, {"a": 200.0, "new": 200.0})
    assert not fits(one, {"a": 200.0, "new": 100.0})
    for none in ("", "{}"):
        assert not fits(none, {"a": 100.0})
        # With one accepted answer, each miss is on the reference.
        assert fits(none, {"a": 100.0}, words={})
    assert not fits(one, {"a": 200.0}, reference="$200.00")
    assert not fits("$200.00", {"a": 200.0}) and not fits('["$200.00"]', {"a": 200.0})


@pytest.mark.parametrize("readings", [True, False])
def test_misses_without_any_note_are_listed_as_missing(tmp_path, readings):
    """An annotation file with its column names alone reads as none."""
    us = write_run(tmp_path, 0, "us")
    if not readings:
        (us / "reference_readings.json").unlink()
        name_the_record(us)
    rows, cases = judged(us, tmp_path / "audit")
    write_notes(us, rows.iloc[:0], cases.iloc[:0])
    audit = annotation_validation.validate_run_audit(us)
    assert len(audit["missing_rows"]) and len(audit["missing_cases"])


@pytest.mark.parametrize("frozen", [True, False])
def test_every_miss_has_one_note_and_nothing_else_has_any(
    tmp_path, monkeypatch, capsys, frozen
):
    """From a run folder and from a frozen snapshot, whose predictions are zipped."""
    us = write_run(tmp_path / "runs", 0, "us")
    truth = read_csv(us / "reference_outputs.csv").set_index(KEY[1:])["value"]
    answer_all(us, ("s2", "tanf"), truth["s2", "tanf"])
    rows, cases = judged(us, tmp_path / "audit")
    folder = write_notes(us, rows, cases)
    options = ["--run-dir", str(us.parent)]
    if frozen:
        answers = read_csv(us / "predictions.csv")
        answers.to_csv(us / "predictions.csv.gz", index=False)
        (us / "predictions.csv").unlink()
        manifest = {"source_run_labels": {"us": "us"}}
        (tmp_path / "manifest.json").write_text(json.dumps(manifest))
        options = ["--snapshot-dir", str(tmp_path), "--annotations-dir", str(folder)]

    def says() -> list[str]:
        monkeypatch.setattr(sys, "argv", ["validate", *options, "--country", "us"])
        try:
            annotation_validation.main()
        except SystemExit as stopped:
            assert stopped.code == 1
            lines = capsys.readouterr().out.splitlines()
            return [line for line in lines if "isn't" in line]
        return ["whole"]

    assert says() == ["whole"]
    # Notes on answers that are right, each naming the value those are scored on.
    right = {"scenario_id": "s2", "variable": "tanf"}
    named = f"${truth['s2', 'tanf']:,.2f}"
    row = {**rows.iloc[0], **right, "model": "m0", JUDGED_REFERENCE: named}
    case = {**cases.iloc[0], **right, CASE_JUDGED_REFERENCE: named}
    row[SCORED_AGAINST] = case[CASE_SCORED_AGAINST] = ""
    more_rows = pd.concat([rows, pd.DataFrame([row])])
    more_cases = pd.concat([cases, pd.DataFrame([case])])
    about = "notes on something that isn't a miss, or repeated"
    write_notes(us, more_rows, cases)
    assert says() == [f"us: 1 row {about}"]
    write_notes(us, rows, more_cases)
    assert says() == [f"us: 1 case {about}"]
    if not frozen:
        write_notes(us, more_rows, more_cases)
        cells, unread = noted_cells(us)
        assert not unread and not shows(cells["m0", "s2", "tanf"], NOTE_FIELDS)
    # A file can't settle a miss twice either.
    write_notes(us, pd.concat([rows, rows.iloc[[0]]]), cases)
    if frozen:
        assert says() == [f"us: 1 row {about}"]
    else:
        with pytest.raises(ValueError, match="Duplicate annotations"):
            says()


@pytest.mark.parametrize("seed", range(3))
def test_two_accepted_answers_within_a_cent_stay_apart(tmp_path, seed):
    """MOCK: a second answer $0.004 above the reference. The judge, the files and the
    payload tell the two apart, and the words of every other amount stay."""
    us, output = write_run(tmp_path, seed, "us"), ("s1", "snap")
    path = us / "reference_readings.json"
    record = json.loads(path.read_text())
    entry = record["households"][1]
    spot = entry["outputs"].index(output[1])
    own = entry["rows"][0]["values"][spot]
    near = own + 0.004
    entry["rows"][1]["values"][spot] = near
    path.write_text(json.dumps(record))
    name_the_record(us)
    answer_all(us, output, near + 7)
    # The rest of m0's answers are the second row's, so that it is scored on that one.
    answers = read_csv(us / "predictions.csv")
    for variable, value in zip(
        entry["outputs"], entry["rows"][1]["values"], strict=True
    ):
        if variable != output[1]:
            mine = (answers[KEY] == ["m0", "s1", variable]).all(axis=1)
            answers.loc[mine, "prediction"] = value
    answers.to_csv(us / "predictions.csv", index=False)

    case = next(
        c for c in build_audit_cases(us) if (c.scenario_id, c.variable) == output
    )
    prompt = render_case_prompt(case, template_version=2)
    first, second = f"${own:,.3f}", f"${near:,.3f}"
    third = f"${entry['rows'][2]['values'][spot]:,.2f}"
    assert first != second
    assert f"Every accepted value: {first}, {second}, {third}" in prompt
    assert f"\nREFERENCE VALUE: {first}\n" in prompt
    assert case.to_manifest_row()["scored_against"]["m0"] == second

    rows, cases = judged(us, tmp_path / "audit")
    write_notes(us, rows, cases)
    cells, unread = noted_cells(us)
    assert not unread and cells["m0", *output]["acceptedValue"] == near
    mine = (rows[KEY].astype(str) == ["m0", *output]).all(axis=1)
    rows.loc[mine, SCORED_AGAINST] = ""
    write_notes(us, rows, cases)
    assert noted_cells(us)[1] == {("m0", *output)}


def test_different_values_never_share_their_words():
    rng = np.random.default_rng(0)
    for scale in (0, 1, 1e-3, 1e-9, 1e-18):
        for base in (0.0, 100.0, 99.995, 1234567.894):
            values = [base, *(base + scale * rng.uniform(-9, 9, 40)).tolist()]
            words = value_words(values, "us", "snap")
            assert set(words) == set(values)
            assert len(set(words.values())) == len(words)
            for value, text in words.items():
                usual = _format_value(value, "us", "snap")
                alone = sum(_format_value(v, "us", "snap") == usual for v in words) == 1
                assert (text == usual) == alone


def test_sample_weights_are_refused_with_a_record(tmp_path):
    with pytest.raises(ValueError, match="sample weights"):
        analyzed(write_run(tmp_path, 0), sample_weights=True)


def test_a_fold_carries_the_record_and_clears_an_old_one(tmp_path):
    source, out = write_run(tmp_path / "source", 0), tmp_path / "out"
    answers = read_csv(source / "predictions.csv")
    base, new = tmp_path / "base.csv", tmp_path / "new.csv"
    answers[answers["model"] != "m5"].to_csv(base, index=False)
    answers[answers["model"] == "m5"].to_csv(new, index=False)
    fold = lambda: fold_board(base, [new], source, out, export=False)  # noqa: E731
    fold()
    record = "reference_readings.json"
    assert (out / "us" / record).read_text() == (source / record).read_text()
    (source / record).unlink()
    fold()
    assert not (out / "us" / record).exists()


def test_a_payload_scored_under_readings_passes_the_schema(tmp_path):
    payload = payload_for(write_run(tmp_path, 2))
    assert payload["referenceReadings"][1]["rowCount"] == 3
    bundle = {"countries": {"us": payload}}
    before = validate_dashboard_payload(bundle)
    assert not [error for error in before if "scenarioPredictions" in error]
    payload["scenarioPredictions"]["s0"]["snap"]["m0"]["acceptedValue"] = float("nan")
    added = set(validate_dashboard_payload(bundle)) - set(before)
    assert any("acceptedValue must be a finite" in error for error in added)


def amount_errors(payload: dict) -> list[str]:
    """What the schema check says about the amounts answers were scored against."""
    errors = validate_dashboard_payload({"countries": {"us": payload}})
    about = ("scenarioPredictions", "reading", "Reading", "zeroAcceptedValues")
    return [e for e in errors if any(name in e for name in about)]


def cell_of(payload: dict, moved: bool, scenario: str = "s0") -> tuple[dict, str, str]:
    """One amount scored against the reference, or against another amount."""
    for variable, cells in payload["scenarioPredictions"][scenario].items():
        for model, cell in cells.items():
            if ("acceptedValue" in cell) == moved and not variable.endswith("eligible"):
                return cell, variable, model
    raise AssertionError("no such cell")


@pytest.mark.parametrize("seed", range(6))
def test_the_schema_accepts_every_payload_the_board_builds(tmp_path, seed):
    us = write_run(tmp_path, seed)
    assert not amount_errors(json.loads(json.dumps(payload_for(us))))
    (us / "reference_readings.json").unlink()
    assert not amount_errors(json.loads(json.dumps(payload_for(us))))


def test_the_schema_refuses_an_amount_no_reading_gives(tmp_path):
    us = write_run(tmp_path, 2)
    clean = json.dumps(payload_for(us))

    def refused(change) -> bool:
        payload = json.loads(clean)
        change(payload)
        return bool(amount_errors(payload))

    assert not refused(lambda p: None)
    # An amount the pick does not give, on a moved cell and on an unmoved one.
    assert refused(lambda p: cell_of(p, True)[0].update(acceptedValue=123456.0))
    assert refused(lambda p: cell_of(p, False)[0].update(acceptedValue=200.0))
    # The other reading's amount: a household mixing two readings.
    entry = json.loads(clean)["referenceReadings"][0]

    def mixed(p):
        cell, variable, model = cell_of(p, True)
        cell["acceptedValue"] = next(
            value
            for value in (*entry["acceptedValues"][variable], 1.0)
            if value not in (cell["acceptedValue"], cell["groundTruth"])
        )

    assert refused(mixed)
    # The amount is missing, or sits on an answer that is not scored.
    assert refused(lambda p: cell_of(p, True)[0].pop("acceptedValue"))
    assert refused(lambda p: cell_of(p, True)[0].update(scored=False))
    # No record, no picks, a pick that is not published, or one that is missing.
    assert refused(lambda p: p.pop("referenceReadings"))
    assert refused(lambda p: p.pop("readingPicks"))
    picks = json.loads(clean)["readingPicks"]
    model, scenario = next((m, s) for m, own in picks.items() for s in own)
    assert refused(lambda p: p["readingPicks"][model].update({scenario: "9-9"}))
    assert refused(lambda p: p["readingPicks"][model].update(s2="1"))
    assert refused(lambda p: p["readingPicks"].update(ghost={scenario: "1"}))
    assert refused(lambda p: p["readingPicks"][model].pop(scenario))
    # A record that no longer fits its answers.
    first = lambda p: p["referenceReadings"][0]  # noqa: E731
    assert refused(lambda p: first(p).pop("acceptedValues"))
    assert refused(lambda p: first(p)["acceptedValues"]["snap"].insert(0, 5.5))
    assert refused(lambda p: first(p)["acceptedValues"].update(rent=[1.0, 2.0]))
    assert refused(lambda p: next(iter(first(p)["pickedRows"].values())).pop("snap"))
    assert refused(
        lambda p: next(iter(first(p)["pickedRows"].values())).update(snap=5.5)
    )


@pytest.mark.parametrize(
    "name", ["acceptedValues", "pickedRows", "zeroAcceptedValues", "acceptedValue"]
)
@pytest.mark.parametrize("kind", ["true or false", "text", "a last bit apart"])
def test_the_schema_refuses_a_value_that_is_not_the_number_itself(tmp_path, name, kind):
    """Python counts false as 0 and true as 1, so comparing them says nothing."""
    payload = json.loads(json.dumps(payload_for(write_run(tmp_path, 4))))
    assert not amount_errors(payload)
    flag = "head_medicaid_eligible"
    entry = payload["referenceReadings"][0]
    cells = payload["scenarioPredictions"]["s0"][flag].values()
    holders = {
        "acceptedValues": [(entry["acceptedValues"][flag], 0)],
        "pickedRows": [(row, flag) for row in entry["pickedRows"].values()],
        "zeroAcceptedValues": [(payload["zeroAcceptedValues"]["s0"], flag)],
        "acceptedValue": [(cell, name) for cell in cells if name in cell],
    }[name]
    assert holders
    for holder, key in holders:
        value = holder[key]
        assert value in (0, 1)
        holder[key] = {
            "true or false": bool(value),
            "text": str(value),
            "a last bit apart": value + 1e-10,
        }[kind]
    assert amount_errors(payload)


@pytest.mark.parametrize("variable", ["head_medicaid_eligible", "snap"])
def test_the_schema_reads_every_models_reference(tmp_path, variable):
    """Not only the first model's: a blank answer misses whatever it is held to, so
    no score shows that its reference moved."""
    payload = json.loads(json.dumps(payload_for(write_run(tmp_path, 1))))
    cells = payload["scenarioPredictions"]["s2"][variable]
    last = cells[max(cells)]
    last.update(prediction=None, error=None, parsed=False)
    before = amount_errors(payload)
    last["groundTruth"] += 1e-10
    found = [error for error in amount_errors(payload) if error not in before]
    assert any(max(cells) in error for error in found)


def test_the_schema_reads_the_zero_lines_values(tmp_path):
    clean = json.dumps(payload_for(write_run(tmp_path, 4)))
    listed = json.loads(clean)["referenceReadings"][0]["acceptedValues"]["snap"]
    for value in (listed[0], 123456.0):
        payload = json.loads(clean)
        payload["zeroAcceptedValues"].setdefault("s0", {})["snap"] = value
        assert any("zeroAcceptedValues.s0.snap" in e for e in amount_errors(payload))
    payload = json.loads(clean)
    payload["zeroAcceptedValues"]["s2"] = {"snap": 0.0}
    assert any("zeroAcceptedValues.s2.snap" in e for e in amount_errors(payload))


def test_an_override_without_a_record_is_refused(tmp_path):
    """The outside reader's case: reference 100, answer 200, full credit, no record."""
    us = write_run(tmp_path, 3)
    (us / "reference_readings.json").unlink()
    payload = json.loads(json.dumps(payload_for(us)))
    cell, _, _ = cell_of(payload, False)
    cell.update(groundTruth=100.0, prediction=200.0, acceptedValue=200.0)
    cell.update(thresholdScore=100.0)
    cell.pop("failureSource", None)
    bundle = {"countries": {"us": payload}}
    for strict in (False, True):
        errors = validate_dashboard_payload(bundle, require_failure_annotations=strict)
        assert any("its row gives" in error for error in errors)


def test_the_export_refuses_picks_these_answers_do_not_get(tmp_path):
    truth, answers, result, scenarios, readings, excluded, exclusions = analyzed(
        write_run(tmp_path, 2)
    )
    picks = result["reading_picks"]
    first = picks.index[picks["scenario_id"] == "s0"][0]
    other = "0-1" if picks.loc[first, "reading"] != "0-1" else "1-0"
    changed = {**result, "reading_picks": picks.copy()}
    changed["reading_picks"].loc[first, "reading"] = other

    def build(analysis_):
        return analysis.build_dashboard_payload(
            truth,
            answers,
            analysis_,
            scenarios,
            policyengine_bundles={},
            reference_readings=readings,
            excluded_reference=excluded,
            reference_exclusions=exclusions,
        )

    build(result)
    with pytest.raises(ValueError, match="picked other readings"):
        build(changed)


def built(us: Path, change=lambda **parts: None) -> dict:
    """The payload of a run, with ``change`` made after its analysis."""
    truth, answers, result, scenarios, readings, excluded, exclusions = analyzed(us)
    result = {name: table.copy() for name, table in result.items()}
    change(truth=truth, answers=answers, result=result)
    return analysis.build_dashboard_payload(
        truth,
        answers,
        result,
        scenarios,
        policyengine_bundles={},
        reference_readings=readings,
        excluded_reference=excluded,
        reference_exclusions=exclusions,
    )


@pytest.mark.parametrize("readings", [True, False])
def test_the_export_refuses_an_analysis_of_other_answers(tmp_path, readings):
    """MOCK: an answer and a reference that change after the analysis, neither of
    which moves a pick, would leave the published statistics about the old ones."""
    us = write_run(tmp_path, 2)
    if not readings:
        (us / "reference_readings.json").unlink()
    built(us)

    def answer(answers, **_):
        row = answers.index[(answers[KEY] == ["m0", "s2", "snap"]).all(axis=1)]
        answers.loc[row, "prediction"] = 987654.0

    def reference(truth, **_):
        row = truth.index[(truth[KEY[1:]] == ["s2", "snap"]).all(axis=1)]
        truth.loc[row, "value"] = 987654.0

    for change in (answer, reference):
        with pytest.raises(ValueError, match="made from other answers or references"):
            built(us, change)


@pytest.mark.parametrize("name", ["metrics", "model_summary", "bounded_summary"])
def test_the_export_refuses_a_table_these_answers_do_not_give(tmp_path, name):
    us = write_run(tmp_path, 2)
    column = {
        "metrics": "exact",
        "model_summary": "mean_mae",
        "bounded_summary": "weighted_exact",
    }[name]

    def nudged(result, **_):
        table = result[name]
        table.loc[table.index[-1], column] += 1e-6

    def dropped(result, **_):
        result[name] = result[name].iloc[:-1]

    def narrowed(result, **_):
        result[name] = result[name].drop(columns=column)

    def missing(result, **_):
        del result[name]

    for change in (nudged, dropped, narrowed, missing):
        with pytest.raises(ValueError, match=f"references: its {name}"):
            built(us, change)
    # The same rows in another order say the same thing.
    built(us, lambda result, **_: result.update({name: result[name].iloc[::-1]}))


def test_no_household_leaves_the_board_without_a_word(tmp_path, monkeypatch):
    """MOCK: s2 keeps one output, which is then excluded or has no weight. Every
    score is a mean over the households with a weight, so it would drop out."""
    us = write_run(tmp_path, 3)
    truth = read_csv(us / "reference_outputs.csv")
    answers = read_csv(us / "predictions.csv")
    scenarios = read_csv(us / "scenarios.csv")
    readings = load_reference_readings(us)
    truth, answers = (
        table[(table["scenario_id"] != "s2") | (table["variable"] == "ssi")]
        for table in (truth, answers)
    )
    exclusions = load_reference_exclusions(us)
    scored, excluded = split_reference(truth, exclusions)

    def build(truth, **more):
        result = analysis.analyze_no_tools(
            truth, answers, scenarios=scenarios, reference_readings=readings
        )
        return analysis.build_dashboard_payload(
            truth,
            answers,
            result,
            scenarios,
            policyengine_bundles={},
            reference_readings=readings,
            **more,
        )

    build(truth)
    with pytest.raises(ValueError, match=r"No scored output with a weight.*\['s2'\]"):
        build(scored, excluded_reference=excluded, reference_exclusions=exclusions)
    weights = analysis.required_population_weight_series
    monkeypatch.setattr(
        analysis,
        "required_population_weight_series",
        lambda *args: weights(*args).where(lambda w: w.index != "ssi", 0.0),
    )
    with pytest.raises(ValueError, match=r"No scored output with a weight.*\['s2'\]"):
        build(truth)


@pytest.mark.parametrize("readings", [True, False])
@pytest.mark.parametrize("blank", ["a model", "a program", "the run"])
def test_answers_nobody_could_read_have_no_error_to_publish(tmp_path, readings, blank):
    us = write_run(tmp_path, 1)
    if not readings:
        (us / "reference_readings.json").unlink()
    answers = read_csv(us / "predictions.csv")
    rows = {
        "a model": answers["model"] == "m0",
        "a program": answers["variable"] == "snap",
        "the run": answers["model"] != "",
    }[blank]
    answers.loc[rows, "prediction"] = float("nan")
    answers.to_csv(us / "predictions.csv", index=False)
    payload = payload_for(us)
    payload = json.loads(json.dumps(payload, allow_nan=False))
    models = {row["model"]: row["mae"] for row in payload["modelStats"]}
    programs = {row["variable"]: row["mae"] for row in payload["programStats"]}
    assert {m for m, mae in models.items() if mae is None} == {
        "a model": {"m0"},
        "a program": set(),
        "the run": set(models),
    }[blank]
    assert {v for v, mae in programs.items() if mae is None} == {
        "a model": set(),
        "a program": {"snap"},
        "the run": set(programs),
    }[blank]
    empty = {"programs": [], "households": []}
    assert (payload["failureModes"] == empty) == (blank == "the run")
    assert not validate_dashboard_payload({"countries": {"us": payload}})


@pytest.mark.parametrize("countries", ([None] * 3, ["us", "uk", "us"]))
def test_a_run_without_one_country_is_refused(tmp_path, countries):
    us = write_run(tmp_path, 0)
    truth = read_csv(us / "reference_outputs.csv")
    answers = read_csv(us / "predictions.csv")
    scored = truth[~((truth["scenario_id"] == "s2") & (truth["variable"] == "ssi"))]
    assert analysis.accepted_readings_in_run(us, scored, answers) is not None
    scenarios = read_csv(us / "scenarios.csv").assign(country=countries)
    scenarios.to_csv(us / "scenarios.csv", index=False)
    with pytest.raises(ReferenceReadingError, match="one named country"):
        analysis.accepted_readings_in_run(us, scored, answers)


def test_a_folder_that_lost_its_record_is_refused(tmp_path):
    us = write_run(tmp_path, 1)
    payload = json.loads(json.dumps(payload_for(us)))
    path = us / "reference_readings.json"
    verify_payload_readings(payload, us)
    text = path.read_text()
    path.write_text(text.replace("Reading 0 of whose.", "Reading zero."))
    with pytest.raises(ReferenceReadingError, match="not the record"):
        verify_payload_readings(payload, us)
    path.unlink()
    with pytest.raises(ReferenceReadingError, match="not the record"):
        verify_payload_readings(payload, us)
    plain = payload_for(us)
    verify_payload_readings(plain, us)
    path.write_text(text)
    with pytest.raises(ReferenceReadingError, match="not the record"):
        verify_payload_readings(plain, us)


@pytest.mark.parametrize(
    ("spoil", "says"),
    [
        ("lost", "is missing, and the reference sidecar names it"),
        ("unnamed", "the reference sidecar names no record"),
        ("no sidecar", "the reference sidecar names no record"),
        ("another", "is not the record the reference sidecar names"),
        ("miscounted", "the reference sidecar says otherwise"),
    ],
)
def test_every_reader_of_a_run_asks_its_sidecar_for_the_record(tmp_path, spoil, says):
    """A folder that lost its record would be read as one answer for each question."""
    us = write_run(tmp_path, 1)
    record, sidecar = (
        us / name
        for name in ("reference_readings.json", "reference_outputs.csv.meta.json")
    )
    truth = read_csv(us / "reference_outputs.csv")
    scored, _ = split_reference(truth, load_reference_exclusions(us))
    answers = read_csv(us / "predictions.csv")
    readers = {
        "run_readings": lambda: run_readings(us),
        "picks": lambda: analysis.accepted_readings_in_run(us, scored, answers),
        "audit": lambda: build_audit_cases(us),
        "misses": lambda: case_annotations.wrong_prediction_rows(us),
        "validation": lambda: annotation_validation.wrong_prediction_rows(us),
        "sweep": lambda: accepted_rows(us),
    }
    for read in readers.values():
        assert len(read() if read != readers["picks"] else read().entries)
    if spoil == "lost":
        record.unlink()
    elif spoil == "unnamed":
        sidecar.write_text(json.dumps({"revisions": [{"kind": "engine_upgrade"}]}))
    elif spoil == "no sidecar":
        sidecar.unlink()
    elif spoil == "another":
        text = record.read_text()
        record.write_text(text.replace("Reading 0 of whose.", "Reading zero."))
    else:
        named = json.loads(sidecar.read_text())
        named["revisions"][0]["accepted_readings"]["outputs"] += 1
        sidecar.write_text(json.dumps(named))
    for name, read in readers.items():
        with pytest.raises(ReferenceReadingError, match=says):
            read()
            raise AssertionError(name)


def test_two_answers_for_one_output_are_refused(tmp_path):
    us = write_run(tmp_path, 0)
    answers = read_csv(us / "predictions.csv")
    truth = read_csv(us / "reference_outputs.csv")
    with pytest.raises(ReferenceReadingError, match="one answer per model"):
        analysis.accepted_readings_in_run(us, truth, pd.concat([answers, answers]))


@pytest.mark.parametrize("seed", range(3))
def test_the_judge_sees_every_accepted_value_and_what_each_answer_met(tmp_path, seed):
    us = write_run(tmp_path, seed, "us")
    payload, record = payload_for(us), load_reference_readings(us)
    listed = {
        (entry["scenario_id"], variable): entry
        for entry in record
        for variable in entry["outputs"]
    }
    cases = {(c.scenario_id, c.variable): c for c in build_audit_cases(us)}
    assert cases.keys() == {k[1:] for k in board_misses(payload, scored_only=False)}
    for key, case in cases.items():
        prompt = render_case_prompt(case, template_version=2)
        row = case.to_manifest_row()
        if key not in listed:
            assert "ACCEPTED VALUES" not in prompt and "scored against" not in prompt
            assert not {"accepted", "scored_against"} & set(row)
            continue
        entry, column = listed[key], listed[key]["outputs"].index(key[1])
        for number in {r["values"][column] for r in entry["rows"]}:
            assert _format_value(number, country="us", variable=key[1]) in prompt
        cells = payload["scenarioPredictions"][key[0]][key[1]]
        for model in case.wrong_models:
            cell = cells[model.model]
            shown = _format_value(
                cell.get("acceptedValue", cell["groundTruth"]), "us", key[1]
            )
            assert (
                f"{model.model}: answered {model.prediction} (scored against {shown})"
                in prompt
            )
            assert row["scored_against"][model.model] == shown
        for fact in entry["facts"]:
            assert (fact["fact"] in prompt) == (key[1] in fact["outputs"])


def test_what_cannot_yet_name_a_reading_refuses_the_run(tmp_path):
    us = write_run(tmp_path, 0)
    with pytest.raises(NotImplementedError, match="which reading"):
        case_annotations.build_case_annotations(us)
    with pytest.raises(NotImplementedError, match="accepted readings"):
        build_adversary_cases(payload_for(us), [])


def script(monkeypatch, name: str):
    """A script of this checkout, loaded as a module."""
    path = Path(__file__).resolve().parents[1] / "scripts" / f"{name}.py"
    spec = importlib.util.spec_from_file_location(f"{name}_for_readings", path)
    module = importlib.util.module_from_spec(spec)
    monkeypatch.setitem(sys.modules, spec.name, module)
    spec.loader.exec_module(module)
    return module


def test_the_frozen_impact_summary_follows_the_picks(tmp_path, monkeypatch):
    us = write_run(tmp_path, 1)
    truth, answers, *_ = analyzed(us)
    # Every model answers under each household's last row.
    amounts = {(s, v): x for s, v, x in truth.itertuples(index=False)}
    for entry in load_reference_readings(us):
        last = entry["rows"][-1]["values"]
        for variable, value in zip(entry["outputs"], last, strict=True):
            amounts[entry["scenario_id"], variable] = value
    keys = zip(answers["scenario_id"], answers["variable"], strict=True)
    answers["prediction"] = [amounts.get(key, 0.0) for key in keys]
    accepted = analysis.accepted_readings_in_run(us, truth, answers)
    summary = script(monkeypatch, "freeze_snapshot").household_impact_summary_by_model
    followed = summary(truth, answers, accepted=accepted)["mean_impact_score"]
    alone = summary(truth, answers)["mean_impact_score"]
    # As good as a model that answers the reference everywhere.
    exact = truth.rename(columns={"value": "prediction"}).assign(model="m")
    best = summary(truth, exact)["mean_impact_score"].iloc[0]
    assert followed.to_numpy() == pytest.approx(best)
    assert (alone < best - 0.01).all()


@pytest.mark.parametrize(
    ("name", "call"),
    [
        ("america_gov_note", lambda module, us: module.references()),
        ("tool_pilot_note", lambda module, us: module.references()),
        ("astra_vs_sol_rows", lambda module, us: module.main()),
        ("bbce_household_rows", lambda module, us: module.main()),
        ("tool_pilot_argon", lambda module, us: module.load_board(us)),
    ],
)
def test_a_note_written_for_one_board_refuses_a_run_with_readings(
    tmp_path, monkeypatch, name, call
):
    module = script(monkeypatch, name)
    us = write_run(tmp_path, 0)
    monkeypatch.setattr(module, "RUN_DIR", us, raising=False)
    with pytest.raises(NotImplementedError, match="can't follow"):
        call(module, us)


def test_a_run_without_the_record_is_read_as_before(tmp_path):
    us = write_run(tmp_path, 3)
    (us / "reference_readings.json").unlink()
    name_the_record(us)
    wrong = case_annotations.wrong_prediction_rows(us)
    assert "reference_value" not in wrong.columns
    payload = payload_for(us)
    assert keys(wrong) == board_misses(payload, scored_only=False)
    assert keys(annotation_validation.wrong_prediction_rows(us)) == board_misses(
        payload
    )
    names = {"referenceReadings", "readingPicks", "zeroAcceptedValues"}
    assert not names & set(payload)
    recount.verify_board(payload, us)


def test_ids_that_look_like_numbers_stay_text(tmp_path):
    us = write_run(tmp_path, 4)
    for path in us.iterdir():
        text = path.read_text()
        path.write_text(text.replace("s0", "000").replace("s1", "001"))
    name_the_record(us)
    wrong = keys(case_annotations.wrong_prediction_rows(us))
    assert {s for _, s, _ in wrong} >= {"000", "001"}
    assert {k for k in wrong if k[1:] != EXCLUDED} == keys(
        annotation_validation.wrong_prediction_rows(us)
    )


def test_an_answer_right_on_the_board_can_still_be_on_the_audit_list(tmp_path):
    us = write_run(tmp_path, 0)
    truth = read_csv(us / "reference_outputs.csv")
    small = (truth["scenario_id"] == "s2") & (truth["variable"] == "snap")
    truth.loc[small, "value"] = 10.0
    truth.to_csv(us / "reference_outputs.csv", index=False)
    answers = read_csv(us / "predictions.csv")
    rows = (answers["scenario_id"] == "s2") & (answers["variable"] == "snap")
    answers.loc[rows, "prediction"] = 11.0
    answers.to_csv(us / "predictions.csv", index=False)
    cells = payload_for(us)["scenarioPredictions"]["s2"]["snap"]
    assert {c["exact"] for c in cells.values()} == {100.0}
    listed = keys(annotation_validation.wrong_prediction_rows(us))
    assert {(m, "s2", "snap") for m in cells} <= listed


def answer_all(us: Path, key: tuple[str, str], value: float) -> None:
    """Every model gives the same answer to one output."""
    answers = read_csv(us / "predictions.csv")
    rows = (answers["scenario_id"] == key[0]) & (answers["variable"] == key[1])
    answers.loc[rows, "prediction"] = value
    answers.to_csv(us / "predictions.csv", index=False)


def flagged(us: Path) -> dict[tuple[str, str], dict]:
    flags = consensus_flags(payload_for(us), ConsensusParams(min_models=5))
    return {(f["scenario_id"], f["variable"]): f for f in flags}


def test_models_agreeing_on_a_listed_amount_are_not_a_wrong_cluster(tmp_path):
    us = write_run(tmp_path, 5)
    record = json.loads((us / "reference_readings.json").read_text())["households"]
    value = record[1]["rows"][2]["values"][record[1]["outputs"].index("ssi")]
    answer_all(us, ("s1", "ssi"), value)
    assert ("s1", "ssi") not in flagged(us)
    # The same agreement a few dollars away is still flagged,
    answer_all(us, ("s1", "ssi"), value + 7)
    assert flagged(us)["s1", "ssi"]["models_exact"] == 0
    # and so is an amount between two listed ones,
    answer_all(us, ("s1", "ssi"), value - 50)
    assert flagged(us)["s1", "ssi"]["models_exact"] == 0
    # and the listed amount itself once the run has no record.
    answer_all(us, ("s1", "ssi"), value)
    (us / "reference_readings.json").unlink()
    assert flagged(us)["s1", "ssi"]["clusters"][0]["answer"] == value


def test_either_answer_to_an_open_eligibility_question_counts(tmp_path):
    us = write_run(tmp_path, 3)
    truth = read_csv(us / "reference_outputs.csv").set_index(
        ["scenario_id", "variable"]
    )["value"]
    # With the rest right, so that only this question chooses the row.
    for variable in OUTPUTS[:3]:
        answer_all(us, ("s0", variable), truth["s0", variable])
    for answer, right in ((0, 100), (1, 100), (0.5, 0)):
        answer_all(us, ("s0", "head_medicaid_eligible"), answer)
        cells = payload_for(us)["scenarioPredictions"]["s0"]["head_medicaid_eligible"]
        assert {cell["exact"] for cell in cells.values()} == {right}


@pytest.mark.parametrize("seed", range(3))
def test_the_papers_views_score_each_row_as_the_board_does(tmp_path, seed):
    us = write_run(tmp_path, seed)
    payload = payload_for(us)
    rows = flatten_scored_predictions("us", payload)
    assert (rows.groupby(["scenario_id", "variable"])["truth"].nunique() == 1).all()
    reread = 0
    for row in rows.itertuples():
        cell = payload["scenarioPredictions"][row.scenario_id][row.variable][row.model]
        reread += "acceptedValue" in cell
        against = cell.get("acceptedValue", cell["groundTruth"])
        assert (row.score == 100) == (cell["prediction"] == against)
    assert reread
