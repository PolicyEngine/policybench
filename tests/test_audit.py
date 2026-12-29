"""Tests for the model-assisted failure audit (deterministic halves)."""

from __future__ import annotations

import json
import re
from pathlib import Path

import pandas as pd
import pytest

from policybench.annotation_taxonomy import (
    FAILURE_SOURCE_VALUES,
    FAILURE_SUBTYPE_VALUES,
)
from policybench.audit import (
    ACCEPTED_VALUES_NOTE,
    AUDIT_OUTPUT_SCHEMA,
    REFERENCE_NOTES,
    _row_failure_source,
    build_audit_cases,
    collect_audit,
    is_hedged,
    parse_verdict,
    prepare_audit,
    render_case_prompt,
)
from policybench.judge_template import CURRENT_TEMPLATE_VERSION
from policybench.reference_record import (
    ANOTHER_REASON,
    FROM_ENGINE,
    SOURCES,
    WHOLE_DOLLARS_CAUSE,
)


@pytest.fixture
def country_dir(tmp_path: Path) -> Path:
    """A minimal US run with two wrong cases over three models."""
    d = tmp_path / "us"
    d.mkdir()
    pd.DataFrame(
        [
            {"scenario_id": "s0", "variable": "snap", "value": 0.0},
            {"scenario_id": "s1", "variable": "snap", "value": 300.0},
        ]
    ).to_csv(d / "reference_outputs.csv", index=False)
    # s0/snap: two models wrong; s1/snap: one model wrong, one right.
    pd.DataFrame(
        [
            {
                "model": "m1",
                "scenario_id": "s0",
                "variable": "snap",
                "prediction": 250.0,
                "explanation": "Estimated benefit from income.",
                "error": None,
            },
            {
                "model": "m2",
                "scenario_id": "s0",
                "variable": "snap",
                "prediction": 400.0,
                "explanation": "Used gross income test.",
                "error": None,
            },
            {
                "model": "m1",
                "scenario_id": "s1",
                "variable": "snap",
                "prediction": 300.0,
                "explanation": "Matched the allotment.",
                "error": None,
            },
            {
                "model": "m2",
                "scenario_id": "s1",
                "variable": "snap",
                "prediction": 0.0,
                "explanation": "Assumed ineligible.",
                "error": None,
            },
        ]
    ).to_csv(d / "predictions.csv", index=False)
    return d


def test_build_audit_cases_groups_wrong_by_case(country_dir: Path):
    cases = build_audit_cases(country_dir)
    by_key = {(c.scenario_id, c.variable): c for c in cases}
    # s0/snap has both models wrong; s1/snap only m2.
    assert set(by_key) == {("s0", "snap"), ("s1", "snap")}
    assert {m.model for m in by_key[("s0", "snap")].wrong_models} == {"m1", "m2"}
    assert {m.model for m in by_key[("s1", "snap")].wrong_models} == {"m2"}
    assert by_key[("s0", "snap")].reference_value == "$0.00"


def test_render_case_prompt_includes_reference_and_models(country_dir: Path):
    case = next(c for c in build_audit_cases(country_dir) if c.scenario_id == "s0")
    prompt = render_case_prompt(case, template_version=CURRENT_TEMPLATE_VERSION)
    assert "POLICYENGINE REFERENCE VALUE: $0.00" in prompt
    assert "m1: answered $250.00" in prompt
    assert "Used gross income test." in prompt
    assert "reference_suspect" in prompt  # instructs the PE-bug judgment


def test_schema_enums_stay_in_sync_with_taxonomy():
    props = AUDIT_OUTPUT_SCHEMA["properties"]
    assert props["case_failure_source"]["enum"] == list(FAILURE_SOURCE_VALUES)
    assert props["case_failure_subtype"]["enum"] == list(FAILURE_SUBTYPE_VALUES)
    model_props = props["models"]["items"]["properties"]
    assert model_props["failure_source"]["enum"] == list(FAILURE_SOURCE_VALUES)


def test_parse_verdict_tolerates_prose_around_json(tmp_path: Path):
    f = tmp_path / "verdict.json"
    f.write_text(
        'Here is my verdict:\n{"case_failure_source": "llm_error", "models": []}\nDone.'
    )
    parsed = parse_verdict(f)
    assert parsed["case_failure_source"] == "llm_error"
    assert parse_verdict(tmp_path / "absent.json") is None


def test_prepare_audit_writes_layout(country_dir: Path, tmp_path: Path):
    audit_dir = tmp_path / "audit"
    cases = prepare_audit(
        country_dir, audit_dir, template_version=CURRENT_TEMPLATE_VERSION
    )
    assert (audit_dir / "schema.json").exists()
    assert (audit_dir / "cases.jsonl").exists()
    for case in cases:
        assert (audit_dir / "cases" / case.case_id / "prompt.md").exists()
    manifest = (audit_dir / "cases.jsonl").read_text().splitlines()
    assert len(manifest) == len(cases)


def test_collect_audit_folds_verdicts_and_tracks_missing(
    country_dir: Path, tmp_path: Path
):
    audit_dir = tmp_path / "audit"
    cases = prepare_audit(
        country_dir, audit_dir, template_version=CURRENT_TEMPLATE_VERSION
    )
    # Write a verdict for the s0 case only; leave s1 missing.
    s0 = next(c for c in cases if c.scenario_id == "s0")
    verdict = {
        "reference_suspect": False,
        "reference_bug_hypothesis": "",
        "case_failure_source": "llm_error",
        "case_failure_subtype": "categorical_eligibility",
        "rationale": "Both models misjudged the income test.",
        "models": [
            {
                "model": "m1",
                "failure_source": "llm_error",
                "failure_subtype": "thresholds_rates",
            },
            {
                "model": "m2",
                "failure_source": "llm_error",
                "failure_subtype": "categorical_eligibility",
            },
        ],
    }
    (audit_dir / "cases" / s0.case_id / "verdict.json").write_text(json.dumps(verdict))

    out = collect_audit(country_dir, audit_dir)
    assert set(out["missing"]["case_id"]) == {
        c.case_id for c in cases if c.scenario_id == "s1"
    }
    rows = out["row"]
    assert len(rows) == 2  # m1, m2 on the s0 case
    m1 = rows[rows["model"] == "m1"].iloc[0]
    assert m1["failure_subtype"] == "thresholds_rates"
    assert m1["annotation"] == "Both models misjudged the income test."
    assert bool(m1["reference_suspect"]) is False
    case_rows = out["case"]
    assert case_rows.iloc[0]["case_failure_source"] == "llm_error"


def _judged_against(country_dir: Path, audit_dir: Path, **against) -> dict:
    """collect_audit's frames for a MOCK audit whose s0 case scores each model on
    ``against``, and s1's on its reference."""
    cases = prepare_audit(
        country_dir, audit_dir, template_version=CURRENT_TEMPLATE_VERSION
    )
    for case in cases:
        verdict = {
            "case_failure_source": "llm_error",
            "case_failure_subtype": "other",
            "rationale": "MOCK.",
            "models": [],
        }
        path = audit_dir / "cases" / case.case_id / "verdict.json"
        path.write_text(json.dumps(verdict))
    items = [case.to_manifest_row() for case in cases]
    if against:
        items[0]["scored_against"] = against
    (audit_dir / "cases.jsonl").write_text(
        "".join(json.dumps(item) + "\n" for item in items)
    )
    return collect_audit(country_dir, audit_dir)


def test_collected_notes_name_the_accepted_answer_they_were_judged_against(
    country_dir: Path, tmp_path: Path
):
    """Only an audit with a miss judged on another accepted answer than the reference
    gets the columns that say what each note is about."""
    audit = tmp_path / "audit"
    plain = _judged_against(country_dir, audit)
    assert list(plain["row"].columns) == [
        "country",
        "scenario_id",
        "variable",
        "model",
        "failure_source",
        "failure_subtype",
        "reference_suspect",
        "annotation",
    ]
    assert list(plain["case"].columns) == [
        "country",
        "scenario_id",
        "variable",
        "wrong_model_count",
        "case_failure_source",
        "case_failure_subtype",
        "reference_suspect",
        "reference_bug_hypothesis",
        "case_annotation",
    ]
    for against, rows in (
        ({"m1": "$0.00", "m2": "$0.00"}, ["", "", ""]),
        ({"m1": "$0.00", "m2": "$90.00"}, ["", "$90.00", ""]),
        ({"m1": "$80.00", "m2": "$90.00"}, ["$80.00", "$90.00", ""]),
        ({"m1": "$90.00", "m2": "$90.00"}, ["$90.00", "$90.00", ""]),
    ):
        got = _judged_against(country_dir, audit, **against)
        for name in ("row", "case"):
            assert got[name][list(plain[name])].equals(plain[name])
        assert got["row"]["model"].tolist() == ["m1", "m2", "m2"]
        assert got["row"]["scored_against"].tolist() == rows
        assert got["row"]["judged_reference"].tolist() == ["$0.00", "$0.00", "$300.00"]
        named, other = got["case"]["case_scored_against"]
        assert json.loads(named) == against and other == ""
        assert got["case"]["case_judged_reference"].tolist() == ["$0.00", "$300.00"]


def test_collect_audit_rejects_invalid_failure_source(
    country_dir: Path, tmp_path: Path
):
    audit_dir = tmp_path / "audit"
    cases = prepare_audit(
        country_dir, audit_dir, template_version=CURRENT_TEMPLATE_VERSION
    )
    s0 = next(c for c in cases if c.scenario_id == "s0")
    (audit_dir / "cases" / s0.case_id / "verdict.json").write_text(
        json.dumps(
            {
                "case_failure_source": "not_a_real_source",
                "case_failure_subtype": "other",
                "rationale": "x",
                "models": [],
            }
        )
    )
    with pytest.raises(ValueError):
        collect_audit(country_dir, audit_dir)


def test_reference_derivation_reaches_the_prompt(tmp_path: Path):
    """The PE-derivation narrative must appear in the prompt when present.

    Regression for the column-name bug: load_case_reference_explanations
    renames ``explanation`` -> ``reference_explanation``; reading the wrong
    column silently dropped this core classifier input.
    """
    d = tmp_path / "us"
    d.mkdir()
    pd.DataFrame([{"scenario_id": "s0", "variable": "snap", "value": 0.0}]).to_csv(
        d / "reference_outputs.csv", index=False
    )
    pd.DataFrame(
        [
            {
                "model": "m1",
                "scenario_id": "s0",
                "variable": "snap",
                "prediction": 250.0,
                "explanation": "x",
                "error": None,
            }
        ]
    ).to_csv(d / "predictions.csv", index=False)
    annotations = tmp_path / "annotations"
    annotations.mkdir()
    pd.DataFrame(
        [
            {
                "scenario_id": "s0",
                "variable": "snap",
                "explanation": "PolicyEngine found the household over the income test.",
            }
        ]
    ).to_csv(annotations / "us_case_reference_explanations.csv", index=False)

    case = build_audit_cases(d)[0]
    assert "over the income test" in case.reference_derivation
    assert "HOW POLICYENGINE DERIVED THE REFERENCE" in render_case_prompt(
        case, template_version=CURRENT_TEMPLATE_VERSION
    )


@pytest.mark.parametrize("derived", [True, False])
def test_the_judge_is_told_when_the_engines_run_does_not_give_a_reference(
    country_dir: Path, derived: bool
):
    """A correction the engine gives too keeps the prompt every other case has."""
    if derived:
        folder = country_dir.parent / "annotations"
        folder.mkdir()
        pd.DataFrame(
            [
                {"scenario_id": s, "variable": "snap", "explanation": "MOCK reasons."}
                for s in ("s0", "s1")
            ]
        ).to_csv(folder / "us_case_reference_explanations.csv", index=False)

    def prompts() -> dict[str, str]:
        return {
            case.scenario_id: render_case_prompt(
                case, template_version=CURRENT_TEMPLATE_VERSION
            )
            for case in build_audit_cases(country_dir)
        }

    plain = prompts()
    change = {
        "variable": "snap",
        "frozen": 1.0,
        "previous": 1.0,
        "basis": "MOCK basis of one reference.",
        "cause": "MOCK",
        "authorities": ["MOCK law"],
    }
    changed = [
        {**change, "scenario_id": "s0", "regenerated": 0.0, "engine_value": 40.0},
        {**change, "scenario_id": "s1", "regenerated": 300.0},
    ]
    (country_dir / "reference_outputs.csv.meta.json").write_text(
        json.dumps({"revisions": [{"kind": "engine_upgrade", "changed": changed}]})
    )
    told = prompts()
    assert told["s1"] == plain["s1"]
    # The value isn't PolicyEngine's, so the heading doesn't say that it is.
    assert "\nPOLICYENGINE REFERENCE VALUE: $0.00" in plain["s0"]
    assert "\nREFERENCE VALUE: $0.00" in told["s0"]
    assert "POLICYENGINE REFERENCE VALUE" not in told["s0"]
    trace = "(generated from the engine's computation trace)"
    assert (trace in plain["s0"]) == derived
    assert trace not in told["s0"]
    reason = "\nThe reason: MOCK basis of one reference.\n"
    assert (
        "the reference and PolicyEngine differ here, for the reason below."
        in (told["s0"])
    )
    # The reason is this reference's own. Nothing says that the law is, for the group.
    assert reason in told["s0"] and "the law" not in REFERENCE_NOTES[ANOTHER_REASON]
    assert ("HOW THE REFERENCE WAS DERIVED:\nMOCK reasons." in told["s0"]) == derived
    held = [case.to_manifest_row() for case in build_audit_cases(country_dir)]
    assert [row.get("reference_source") for row in held] == [ANOTHER_REASON, None]
    basis = [change["basis"], None]
    assert [row.get("reference_basis") for row in held] == basis
    # The engine gives one worked out from the question's whole dollars too, from what
    # the model saw. Its own basis follows as well: it can say more than that.
    changed[0]["cause"] = WHOLE_DOLLARS_CAUSE
    (country_dir / "reference_outputs.csv.meta.json").write_text(
        json.dumps({"revisions": [{"kind": "engine_upgrade", "changed": changed}]})
    )
    whole = prompts()
    assert whole["s1"] == plain["s1"]
    told = "WHERE THIS REFERENCE COMES FROM: the whole dollars that the question shows."
    assert told in whole["s0"] and reason in whole["s0"]
    assert "PolicyEngine gives the same amount when it gets the same" in whole["s0"]
    assert trace not in whole["s0"]
    held = [case.to_manifest_row() for case in build_audit_cases(country_dir)]
    assert [row.get("reference_source") for row in held] == ["whole dollars", None]


def test_every_source_but_the_engines_own_run_has_a_note_for_the_judge():
    assert REFERENCE_NOTES.keys() == set(SOURCES) - {FROM_ENGINE}


def test_the_judge_is_told_how_several_answers_are_scored():
    """The rule is one set of answers for the whole household, and a table, a rounding
    or SNAP's October amounts can be the only reason for several."""
    for words in (
        "a printed table or a rounding that gives another amount",
        "SNAP's amounts from October 2026, which count beside the earlier ones",
        "one combination of readings for the whole household",
        "the highest weighted exact-match rate",
        "the one in its selected combination. Diagnose the answer against that value.",
    ):
        assert words in ACCEPTED_VALUES_NOTE
    assert "most credit" not in ACCEPTED_VALUES_NOTE


def test_the_judge_may_report_a_reading_that_the_record_leaves_out():
    """The note says what the record has. It can't say that every reading is in it, and
    it tells the judge neither to pass over a doubt nor to find one."""
    assert (
        "If the prompt and the law support a reading that the record leaves out, "
        "report it as prompt_ambiguity and name the reading."
    ) in ACCEPTED_VALUES_NOTE
    for note in (ACCEPTED_VALUES_NOTE, *REFERENCE_NOTES.values()):
        assert not re.search(
            r"every reading|already accepted|don't use|do not use|treat .* as correct",
            note,
            re.I,
        )


def test_binary_variable_renders_yes_no(tmp_path: Path):
    d = tmp_path / "us"
    d.mkdir()
    pd.DataFrame(
        [{"scenario_id": "s0", "variable": "person_medicaid_eligible", "value": 1.0}]
    ).to_csv(d / "reference_outputs.csv", index=False)
    pd.DataFrame(
        [
            {
                "model": "m1",
                "scenario_id": "s0",
                "variable": "person_medicaid_eligible",
                "prediction": 0.0,
                "explanation": "Assumed over the limit.",
                "error": None,
            }
        ]
    ).to_csv(d / "predictions.csv", index=False)
    case = build_audit_cases(d)[0]
    assert case.reference_value == "Yes"
    assert case.wrong_models[0].prediction == "No"


def test_missing_prediction_renders_as_missing(tmp_path: Path):
    """A model with no prediction for a cell (cross-join NaN) reads 'missing'."""
    d = tmp_path / "us"
    d.mkdir()
    pd.DataFrame([{"scenario_id": "s0", "variable": "snap", "value": 0.0}]).to_csv(
        d / "reference_outputs.csv", index=False
    )
    pd.DataFrame(
        [
            {
                "model": "answered",
                "scenario_id": "s0",
                "variable": "snap",
                "prediction": 250.0,
                "explanation": "e",
                "error": None,
            },
            # 'silent' answers a different cell, so it is missing on s0/snap.
            {
                "model": "silent",
                "scenario_id": "s9",
                "variable": "snap",
                "prediction": 5.0,
                "explanation": "e",
                "error": None,
            },
        ]
    ).to_csv(d / "predictions.csv", index=False)
    pd.DataFrame(
        [
            {"scenario_id": "s0", "variable": "snap", "value": 0.0},
            {"scenario_id": "s9", "variable": "snap", "value": 5.0},
        ]
    ).to_csv(d / "reference_outputs.csv", index=False)
    case = next(c for c in build_audit_cases(d) if c.scenario_id == "s0")
    silent = next(m for m in case.wrong_models if m.model == "silent")
    assert silent.prediction == "missing"
    assert "answered missing" in render_case_prompt(
        case, template_version=CURRENT_TEMPLATE_VERSION
    )


def test_collect_defaults_missing_model_to_case_source(
    country_dir: Path, tmp_path: Path
):
    """When the verdict omits a wrong model, its row inherits the case source."""
    audit_dir = tmp_path / "audit"
    cases = prepare_audit(
        country_dir, audit_dir, template_version=CURRENT_TEMPLATE_VERSION
    )
    s0 = next(c for c in cases if c.scenario_id == "s0")
    (audit_dir / "cases" / s0.case_id / "verdict.json").write_text(
        json.dumps(
            {
                "reference_suspect": False,
                "reference_bug_hypothesis": "",
                "case_failure_source": "prompt_ambiguity",
                "case_failure_subtype": "other",
                "rationale": "ambiguous",
                # Only m1 is classified; m2 is omitted by the model.
                "models": [
                    {
                        "model": "m1",
                        "failure_source": "llm_error",
                        "failure_subtype": "thresholds_rates",
                    }
                ],
            }
        )
    )
    rows = collect_audit(country_dir, audit_dir)["row"]
    m2 = rows[rows["model"] == "m2"].iloc[0]
    assert m2["failure_source"] == "prompt_ambiguity"  # inherited from case
    assert m2["failure_subtype"] == "other"


@pytest.mark.parametrize("filename", ["predictions.csv", "predictions.csv.gz"])
def test_duplicate_model_rows_are_deduped(tmp_path: Path, filename: str):
    """Keep the first miss even when the first answer was correct."""
    d = tmp_path / "us"
    d.mkdir()
    pd.DataFrame([{"scenario_id": "s0", "variable": "snap", "value": 0.0}]).to_csv(
        d / "reference_outputs.csv", index=False
    )
    pd.DataFrame(
        [
            {
                "model": "m1",
                "scenario_id": "s0",
                "variable": "snap",
                "prediction": 0.0,
                "explanation": "correct",
                "error": None,
            },
            {
                "model": "m1",
                "scenario_id": "s0",
                "variable": "snap",
                "prediction": 250.0,
                "explanation": "run a",
                "error": None,
            },
            {
                "model": "m1",
                "scenario_id": "s0",
                "variable": "snap",
                "prediction": 260.0,
                "explanation": "run b",
                "error": None,
            },
        ]
    ).to_csv(d / filename, index=False)
    original = (d / filename).read_bytes()
    case = build_audit_cases(d)[0]
    assert [(m.model, m.explanation) for m in case.wrong_models] == [("m1", "run a")]
    assert (d / filename).read_bytes() == original

    # A release pins a single input. Its rows must be unique.
    with pytest.raises(ValueError, match="Duplicate prediction rows"):
        build_audit_cases(
            d, prediction_reader=lambda path: pd.read_csv(path / filename)
        )


def test_duplicate_model_shards_still_fail_audit(country_dir: Path):
    shards = country_dir / "by_model"
    shards.mkdir()
    original = (country_dir / "predictions.csv").read_bytes()
    for name in ["first.csv", "second.csv"]:
        (shards / name).write_bytes(original)
    with pytest.raises(ValueError, match="Duplicate prediction rows"):
        build_audit_cases(country_dir)
    assert (country_dir / "predictions.csv").read_bytes() == original


def test_collect_empty_wrong_set_keeps_header(tmp_path: Path):
    """No wrong cases still yields headered (empty) annotation frames."""
    d = tmp_path / "us"
    d.mkdir()
    pd.DataFrame([{"scenario_id": "s0", "variable": "snap", "value": 100.0}]).to_csv(
        d / "reference_outputs.csv", index=False
    )
    pd.DataFrame(
        [
            {
                "model": "m1",
                "scenario_id": "s0",
                "variable": "snap",
                "prediction": 100.0,
                "explanation": "correct",
                "error": None,
            }
        ]
    ).to_csv(d / "predictions.csv", index=False)
    audit_dir = tmp_path / "audit"
    prepare_audit(d, audit_dir, template_version=CURRENT_TEMPLATE_VERSION)
    out = collect_audit(d, audit_dir)
    assert list(out["row"].columns) and "failure_source" in out["row"].columns
    assert list(out["case"].columns) and "case_failure_source" in out["case"].columns


def test_parse_failure_only_case_skips_codex_and_is_deterministic(tmp_path: Path):
    """A case whose only wrong model returned no value needs no classifier."""
    d = tmp_path / "us"
    d.mkdir()
    pd.DataFrame(
        [
            {"scenario_id": "s0", "variable": "snap", "value": 0.0},
            {"scenario_id": "s9", "variable": "snap", "value": 0.0},
        ]
    ).to_csv(d / "reference_outputs.csv", index=False)
    pd.DataFrame(
        [
            # m1 is correct on s0; m2 only answers s9, so it is missing on s0/snap.
            {
                "model": "m1",
                "scenario_id": "s0",
                "variable": "snap",
                "prediction": 0.0,
                "explanation": "ineligible",
                "error": None,
            },
            {
                "model": "m2",
                "scenario_id": "s9",
                "variable": "snap",
                "prediction": 0.0,
                "explanation": "ineligible",
                "error": None,
            },
        ]
    ).to_csv(d / "predictions.csv", index=False)
    audit_dir = tmp_path / "audit"
    cases = prepare_audit(d, audit_dir, template_version=CURRENT_TEMPLATE_VERSION)
    s0 = next(c for c in cases if c.scenario_id == "s0")
    # No prompt is written for a parse-failure-only case (no Codex call).
    assert not (audit_dir / "cases" / s0.case_id / "prompt.md").exists()

    out = collect_audit(d, audit_dir)
    assert out["missing"].empty  # not "missing" — classified deterministically
    s0_rows = out["row"][out["row"]["scenario_id"] == "s0"]
    assert list(s0_rows["model"]) == ["m2"]
    assert s0_rows.iloc[0]["failure_source"] == "parse_contract_failure"
    assert s0_rows.iloc[0]["failure_subtype"] == "missing_output"


def test_budget_exhaustion_source_survives_deterministic_missing_audit(
    tmp_path: Path,
):
    d = tmp_path / "us"
    d.mkdir()
    pd.DataFrame([{"scenario_id": "s0", "variable": "snap", "value": 0.0}]).to_csv(
        d / "reference_outputs.csv", index=False
    )
    pd.DataFrame(
        [
            {
                "model": "m1",
                "scenario_id": "s0",
                "variable": "snap",
                "prediction": None,
                "explanation": None,
                "error": "budget_exhausted_at_ceiling: snap",
                "failure_source": "budget_exhausted_at_ceiling",
            }
        ]
    ).to_csv(d / "predictions.csv", index=False)
    audit_dir = tmp_path / "audit"

    prepare_audit(d, audit_dir, template_version=CURRENT_TEMPLATE_VERSION)
    out = collect_audit(d, audit_dir)

    assert out["row"].iloc[0]["failure_source"] == "budget_exhausted_at_ceiling"


def test_classifier_cannot_invent_budget_exhaustion_source():
    missing_meta = {"missing_models": ["m1"], "recorded_failure_sources": {}}
    parsed_meta = {"missing_models": [], "recorded_failure_sources": {}}

    assert (
        _row_failure_source(
            missing_meta,
            "m1",
            "budget_exhausted_at_ceiling",
        )
        == "parse_contract_failure"
    )
    assert (
        _row_failure_source(
            parsed_meta,
            "m1",
            "budget_exhausted_at_ceiling",
        )
        == "llm_error"
    )


def test_reprepare_drops_stale_verdict_when_case_changed(tmp_path: Path):
    """A verdict is invalidated when the case content (prompt) changes."""
    d = tmp_path / "us"
    d.mkdir()
    pd.DataFrame([{"scenario_id": "s0", "variable": "snap", "value": 0.0}]).to_csv(
        d / "reference_outputs.csv", index=False
    )
    pd.DataFrame(
        [
            {
                "model": "m1",
                "scenario_id": "s0",
                "variable": "snap",
                "prediction": 250.0,
                "explanation": "first answer",
                "error": None,
            }
        ]
    ).to_csv(d / "predictions.csv", index=False)
    audit_dir = tmp_path / "audit"
    cases = prepare_audit(d, audit_dir, template_version=CURRENT_TEMPLATE_VERSION)
    s0 = cases[0]
    verdict_path = audit_dir / "cases" / s0.case_id / "verdict.json"
    verdict_path.write_text('{"case_failure_source": "llm_error", "models": []}')
    meta_path = verdict_path.with_name("verdict.meta.json")
    meta_path.write_text('{"judge_model_requested": "opus"}')

    # Re-run m1 with a different wrong answer -> the case prompt changes.
    pd.DataFrame(
        [
            {
                "model": "m1",
                "scenario_id": "s0",
                "variable": "snap",
                "prediction": 999.0,
                "explanation": "different answer",
                "error": None,
            }
        ]
    ).to_csv(d / "predictions.csv", index=False)
    prepare_audit(d, audit_dir, template_version=CURRENT_TEMPLATE_VERSION)
    assert not verdict_path.exists()  # stale verdict dropped
    assert not meta_path.exists()  # and its provenance sidecar with it

    # An unchanged case keeps its verdict, judged on the prompt's template
    # (the re-opened case's prompt is the current version's).
    verdict_path.write_text('{"case_failure_source": "llm_error", "models": []}')
    meta_path.write_text(json.dumps({"judge_template_version": 2}))
    prepare_audit(d, audit_dir, template_version=CURRENT_TEMPLATE_VERSION)
    assert verdict_path.exists()
    # A verdict whose sidecar records no version was judged on v1, so the
    # current version's prompt is not the one it was judged on.
    meta_path.write_text('{"judge_model_requested": "opus"}')
    prepare_audit(d, audit_dir, template_version=CURRENT_TEMPLATE_VERSION)
    assert not verdict_path.exists()
    assert not meta_path.exists()


def test_collect_audit_coerces_parse_source_for_parsed_predictions(tmp_path: Path):
    """Classifier parse labels should not survive on parsed, substantive misses."""
    d = tmp_path / "us"
    d.mkdir()
    pd.DataFrame([{"scenario_id": "s0", "variable": "snap", "value": 0.0}]).to_csv(
        d / "reference_outputs.csv", index=False
    )
    pd.DataFrame(
        [
            {
                "model": "m1",
                "scenario_id": "s0",
                "variable": "snap",
                "prediction": 250.0,
                "explanation": "Too high. value = 250",
                "error": None,
            }
        ]
    ).to_csv(d / "predictions.csv", index=False)

    audit_dir = tmp_path / "audit"
    cases = prepare_audit(d, audit_dir, template_version=CURRENT_TEMPLATE_VERSION)
    case = cases[0]
    verdict_path = audit_dir / "cases" / case.case_id / "verdict.json"
    verdict_path.write_text(
        json.dumps(
            {
                "reference_suspect": False,
                "reference_bug_hypothesis": "",
                "case_failure_source": "llm_error",
                "case_failure_subtype": "other",
                "rationale": "The parsed value is wrong.",
                "models": [
                    {
                        "model": "m1",
                        "failure_source": "parse_contract_failure",
                        "failure_subtype": "other",
                    }
                ],
            }
        )
    )

    out = collect_audit(d, audit_dir)

    assert out["row"].iloc[0]["failure_source"] == "llm_error"


def test_parse_verdict_survives_brace_in_leading_prose(tmp_path: Path):
    f = tmp_path / "verdict.json"
    f.write_text(
        "I considered the set {A, B} of options.\n"
        '{"case_failure_source": "llm_error", "models": []}'
    )
    parsed = parse_verdict(f)
    assert parsed is not None
    assert parsed["case_failure_source"] == "llm_error"


def make_verdict(m1_diagnosis: str, m2_diagnosis: str, rationale: str) -> dict:
    return {
        "reference_suspect": False,
        "reference_bug_hypothesis": "",
        "case_failure_source": "llm_error",
        "case_failure_subtype": "categorical_eligibility",
        "rationale": rationale,
        "models": [
            {
                "model": "m1",
                "failure_source": "llm_error",
                "failure_subtype": "thresholds_rates",
                "diagnosis": m1_diagnosis,
            },
            {
                "model": "m2",
                "failure_source": "llm_error",
                "failure_subtype": "categorical_eligibility",
                "diagnosis": m2_diagnosis,
            },
        ],
    }


def test_collect_uses_per_model_diagnosis_for_row_annotation(
    country_dir: Path, tmp_path: Path
):
    audit_dir = tmp_path / "audit"
    cases = prepare_audit(
        country_dir, audit_dir, template_version=CURRENT_TEMPLATE_VERSION
    )
    s0 = next(c for c in cases if c.scenario_id == "s0")
    verdict = make_verdict(
        "Applied the net-income allotment formula without the earned income "
        "deduction, overstating the benefit by $250.",
        "Applied the 130% FPL gross income test to a household that is "
        "categorically eligible under BBCE, concluding ineligibility.",
        "Both models skipped the categorical-eligibility screen that "
        "controls this household's SNAP outcome.",
    )
    (audit_dir / "cases" / s0.case_id / "verdict.json").write_text(json.dumps(verdict))

    out = collect_audit(country_dir, audit_dir)
    rows = out["row"]
    m1 = rows[rows["model"] == "m1"].iloc[0]
    m2 = rows[rows["model"] == "m2"].iloc[0]
    assert m1["annotation"].startswith("Applied the net-income allotment")
    assert m2["annotation"].startswith("Applied the 130% FPL gross income test")
    assert out["case"].iloc[0]["case_annotation"].startswith("Both models skipped")
    assert out["hedged"].empty


def test_collect_flags_hedged_verdicts_for_rejudging(country_dir: Path, tmp_path: Path):
    # The shipped 20260707c failure class: the judge answers "is the
    # reference wrong?" instead of diagnosing the model.
    audit_dir = tmp_path / "audit"
    cases = prepare_audit(
        country_dir, audit_dir, template_version=CURRENT_TEMPLATE_VERSION
    )
    s0 = next(c for c in cases if c.scenario_id == "s0")
    verdict = make_verdict(
        "The reference is plausible under the stated PolicyEngine "
        "derivation; there is not enough concrete evidence here to call "
        "the PolicyEngine reference wrong.",
        "The model may have used a stale threshold.",
        "Hard to verify without more information.",
    )
    (audit_dir / "cases" / s0.case_id / "verdict.json").write_text(json.dumps(verdict))

    out = collect_audit(country_dir, audit_dir)
    assert list(out["hedged"]["case_id"]) == [s0.case_id]


def test_is_hedged_separates_verdict_voice_from_legal_optionality():
    # Reference-adjudication and self-doubt: rejected.
    assert is_hedged(
        "The reference is plausible under the stated PolicyEngine derivation"
    )
    assert is_hedged("There is not enough concrete evidence to call it wrong")
    assert is_hedged("The model may have applied 2023 thresholds")
    assert is_hedged("It is unclear which pathway the model used")
    assert is_hedged("We cannot determine the exact computation")
    # Definitive diagnosis, including legal-optionality phrasing: allowed.
    assert not is_hedged(
        "Treated the 138% FPL MAGI limit as the only Medicaid pathway and "
        "never applied the aged/disabled income test, which deducts the "
        "Medicare Part B premium from countable income."
    )
    assert not is_hedged("Excess shelter costs are deductible; the model omitted them.")
    assert not is_hedged("")
    assert not is_hedged(None)


def test_prompt_treats_reference_as_verified_and_demands_diagnosis(
    country_dir: Path,
):
    case = next(c for c in build_audit_cases(country_dir) if c.scenario_id == "s0")
    prompt = render_case_prompt(case, template_version=CURRENT_TEMPLATE_VERSION)
    assert "Treat the reference and its derivation as correct" in prompt
    assert "diagnosis" in prompt
    assert "mechanically rejected" in prompt
    assert "concrete contradiction" in prompt


def test_grounding_lookup_renders_engine_facts_block(country_dir: Path):
    lookup = {("s0", "snap"): "- medicaid_category: SENIOR_OR_DISABLED\n- age: 67"}
    cases = build_audit_cases(country_dir, grounding_lookup=lookup)
    grounded = next(c for c in cases if c.scenario_id == "s0")
    bare = next(c for c in cases if c.scenario_id == "s1")
    assert "AUTHORITATIVE ENGINE FACTS" in render_case_prompt(
        grounded, template_version=CURRENT_TEMPLATE_VERSION
    )
    assert "SENIOR_OR_DISABLED" in render_case_prompt(
        grounded, template_version=CURRENT_TEMPLATE_VERSION
    )
    assert "AUTHORITATIVE ENGINE FACTS" not in render_case_prompt(
        bare, template_version=CURRENT_TEMPLATE_VERSION
    )


def test_schema_requires_per_model_diagnosis():
    items = AUDIT_OUTPUT_SCHEMA["properties"]["models"]["items"]
    assert "diagnosis" in items["properties"]
    assert "diagnosis" in items["required"]
