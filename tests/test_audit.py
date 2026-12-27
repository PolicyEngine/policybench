"""Tests for the model-assisted failure audit (deterministic halves)."""

from __future__ import annotations

import json
from pathlib import Path
from unittest import mock

import pandas as pd
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from policybench import audit
from policybench.annotation_taxonomy import (
    FAILURE_SOURCE_VALUES,
    FAILURE_SUBTYPE_VALUES,
)
from policybench.audit import (
    AUDIT_OUTPUT_SCHEMA,
    MISSING_VALUE,
    AuditCase,
    WrongModel,
    _row_failure_source,
    build_audit_cases,
    collect_audit,
    is_hedged,
    parse_verdict,
    prepare_audit,
    render_case_prompt,
)
from policybench.judge_template import CURRENT_TEMPLATE_VERSION
from policybench.spec import metric_type_for_output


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


def _parsed(model: str) -> WrongModel:
    return WrongModel(model, "$250.00", "Derived 0, submitted 250. value = 250")


def _missing(model: str, recorded: str = "") -> WrongModel:
    return WrongModel(model, MISSING_VALUE, "", failure_source=recorded)


def _judged_case(
    audit_dir: Path,
    wrong_models: list[WrongModel],
    case_source: str,
    model_sources: dict[str, str],
    case_subtype: str = "other",
    model_subtypes: dict[str, str] | None = None,
) -> dict:
    """Write one case's manifest row and verdict as prepare_audit and a judge
    leave them, and return the manifest row. A model absent from
    ``model_sources`` has no per-model entry in the verdict."""
    case = AuditCase(
        case_id="us__s0__snap",
        country="us",
        scenario_id="s0",
        variable="snap",
        metric_type=metric_type_for_output("snap"),
        reference_value="$0.00",
        reference_derivation="",
        question="",
        wrong_models=tuple(wrong_models),
    )
    meta = case.to_manifest_row()
    case_dir = audit_dir / "cases" / case.case_id
    case_dir.mkdir(parents=True, exist_ok=True)
    (audit_dir / "cases.jsonl").write_text(json.dumps(meta) + "\n")
    verdict = {
        "reference_suspect": False,
        "reference_bug_hypothesis": "",
        "case_failure_source": case_source,
        "case_failure_subtype": case_subtype,
        "rationale": "The submitted value contradicts the derivation.",
        "models": [
            {
                "model": model,
                "failure_source": source,
                "failure_subtype": (model_subtypes or {}).get(model, "other"),
                "diagnosis": f"{model} submitted a value its derivation rejects.",
            }
            for model, source in model_sources.items()
        ],
    }
    (case_dir / "verdict.json").write_text(json.dumps(verdict))
    return meta


def _collect(audit_dir: Path) -> dict[str, pd.DataFrame]:
    return collect_audit(audit_dir.parent / "us", audit_dir)


def test_judged_case_label_needs_a_missing_model(tmp_path: Path):
    """The published shape of 012, 015 and 044 at bc305793: the only wrong model
    derived 0, submitted 1, and the judge called case and row a parse failure."""
    audit_dir = tmp_path / "audit"
    meta = _judged_case(
        audit_dir,
        [_parsed("m1")],
        "parse_contract_failure",
        {"m1": "parse_contract_failure"},
    )
    assert not meta["parse_failure_only"]

    out = _collect(audit_dir)

    assert out["row"]["failure_source"].tolist() == ["llm_error"]
    note = out["case"].iloc[0]
    assert note["case_failure_source"] == "llm_error"
    assert note["case_failure_subtype"] == "other"
    assert note["case_annotation"] == "The submitted value contradicts the derivation."


@pytest.mark.parametrize(
    ("needs", "case_source"),
    [("any", "parse_contract_failure"), ("all", "llm_error")],
)
def test_mixed_case_label_follows_the_d1514_option(
    tmp_path: Path, needs: str, case_source: str
):
    """080 head CHIP at bc305793: one model returned nothing, one derived 0 and
    submitted 1. Option 1 ("any") keeps the judge's parse failure; option 2
    ("all") makes it an LLM error. The rows are the same either way."""
    audit_dir = tmp_path / "audit"
    _judged_case(
        audit_dir,
        [_parsed("claude"), _missing("glm")],
        "parse_contract_failure",
        {"claude": "llm_error", "glm": "parse_contract_failure"},
        model_subtypes={"glm": "missing_output"},
    )

    with mock.patch.object(audit, "CASE_PARSE_FAILURE_NEEDS_MISSING", needs):
        out = _collect(audit_dir)

    assert out["case"].iloc[0]["case_failure_source"] == case_source
    rows = out["row"].set_index("model")
    assert rows["failure_source"].to_dict() == {
        "claude": "llm_error",
        "glm": "parse_contract_failure",
    }
    assert rows.loc["glm", "failure_subtype"] == "missing_output"


def test_case_label_may_match_no_row_while_a_model_is_missing(tmp_path: Path):
    """Intended under option 1, and why no property says a case's class is
    among its rows' (sol_review_r3 finding 4): a parsed miss becomes an LLM
    error and a missing answer keeps its recorded ceiling exhaustion, so the
    judge's case-level parse failure stands while no row carries it."""
    audit_dir = tmp_path / "audit"
    _judged_case(
        audit_dir,
        [_parsed("m1"), _missing("m2", recorded="budget_exhausted_at_ceiling")],
        "parse_contract_failure",
        {"m1": "parse_contract_failure", "m2": "parse_contract_failure"},
    )

    out = _collect(audit_dir)

    assert out["row"].set_index("model")["failure_source"].to_dict() == {
        "m1": "llm_error",
        "m2": "budget_exhausted_at_ceiling",
    }
    assert out["case"].iloc[0]["case_failure_source"] == "parse_contract_failure"


def test_unlabelled_row_falls_back_to_the_judges_case_class(tmp_path: Path):
    """The demotion is the case note's only: a model the verdict leaves
    unlabelled takes the judge's case class, so a missing model stays a parse
    failure even when option 2 makes its case an LLM error."""
    audit_dir = tmp_path / "audit"
    _judged_case(
        audit_dir,
        [_parsed("m1"), _missing("m2")],
        "parse_contract_failure",
        {},
    )

    with mock.patch.object(audit, "CASE_PARSE_FAILURE_NEEDS_MISSING", "all"):
        out = _collect(audit_dir)

    assert out["case"].iloc[0]["case_failure_source"] == "llm_error"
    assert out["row"].set_index("model")["failure_source"].to_dict() == {
        "m1": "llm_error",
        "m2": "parse_contract_failure",
    }


def test_other_judged_case_classes_publish_unchanged(tmp_path: Path):
    for source in FAILURE_SOURCE_VALUES:
        if source in ("parse_contract_failure", "budget_exhausted_at_ceiling"):
            continue
        audit_dir = tmp_path / source / "audit"
        _judged_case(audit_dir, [_parsed("m1")], source, {"m1": source})
        assert _collect(audit_dir)["case"].iloc[0]["case_failure_source"] == source


_MODELS = ["m1", "m2", "m3", "m4"]


@st.composite
def _judged_cases(draw):
    """A case of one to four wrong models, each with or without a value (a
    missing one may record ceiling exhaustion), and any verdict the schema
    allows: any case class and, per model, any class and subtype or no
    entry at all."""
    wrong = []
    for model in _MODELS[: draw(st.integers(1, len(_MODELS)))]:
        if draw(st.booleans()):
            wrong.append(_parsed(model))
        else:
            recorded = draw(st.sampled_from(["", "budget_exhausted_at_ceiling"]))
            wrong.append(_missing(model, recorded))
    sources = st.sampled_from(FAILURE_SOURCE_VALUES)
    subtypes = st.sampled_from(FAILURE_SUBTYPE_VALUES)
    labelled = [m.model for m in wrong if draw(st.booleans())]
    return {
        "wrong_models": wrong,
        "case_source": draw(sources),
        "case_subtype": draw(subtypes),
        "model_sources": {model: draw(sources) for model in labelled},
        "model_subtypes": {model: draw(subtypes) for model in labelled},
    }


@settings(max_examples=300, deadline=None)
@given(case=_judged_cases())
def test_judged_case_parse_label_properties(tmp_path_factory, case):
    """For any judged case:
    - option 1 (the default): with no wrong model in missing_models, the
      published case_failure_source is never parse_contract_failure;
    - option 2: with any wrong model holding a value, it never is;
    - each option changes only case_failure_source, and only from the
      judge's parse_contract_failure to llm_error: the rows, and every other
      case column, are what collect_audit published before the rule.
    """
    audit_dir = tmp_path_factory.mktemp("case") / "audit"
    meta = _judged_case(audit_dir, **case)
    missing = set(meta["missing_models"])
    wrong = meta["wrong_models"]

    with mock.patch.object(audit, "_case_failure_source", lambda meta, s: s):
        before = _collect(audit_dir)
    after = {}
    for needs in ("any", "all"):
        with mock.patch.object(audit, "CASE_PARSE_FAILURE_NEEDS_MISSING", needs):
            after[needs] = _collect(audit_dir)
    pd.testing.assert_frame_equal(_collect(audit_dir)["case"], after["any"]["case"])

    source = after["any"]["case"].iloc[0]["case_failure_source"]
    if meta["parse_failure_only"]:
        # Classified without a judge; the rule does not reach these.
        assert source == before["case"].iloc[0]["case_failure_source"]
    elif not missing:
        assert source != "parse_contract_failure"
    if not meta["parse_failure_only"]:
        assert after["all"]["case"].iloc[0]["case_failure_source"] != (
            "parse_contract_failure"
        )

    judged = before["case"].iloc[0]["case_failure_source"]
    for needs, out in after.items():
        pd.testing.assert_frame_equal(out["row"], before["row"])
        others = [c for c in before["case"].columns if c != "case_failure_source"]
        pd.testing.assert_frame_equal(out["case"][others], before["case"][others])
        published = out["case"].iloc[0]["case_failure_source"]
        if published != judged:
            assert (judged, published) == ("parse_contract_failure", "llm_error")
            kept = (any if needs == "any" else all)(m in missing for m in wrong)
            assert not kept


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
