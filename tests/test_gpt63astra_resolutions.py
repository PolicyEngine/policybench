"""Tiny, synthetic audit trees for d4418's two developer corrections."""

import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

import pandas as pd
import pytest

from policybench import developer_resolutions as dr
from policybench.audit import AuditCase, WrongModel, collect_audit, render_case_prompt

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import finish_gpt63astra as driver  # noqa: E402


@pytest.fixture
def correction(tmp_path, monkeypatch, request):
    audit = tmp_path / "audit"
    count, blanks = getattr(request, "param", (59, {dr.NJ: "kimi-k2.6"}))
    models = ["kimi-k2.6", *(f"model-{i:02}" for i in range(count - 1))]
    manifest = {}
    wrong = []
    for case in sorted(dr.CASES):
        historical = models[1:6] if case == dr.LA else models[:10]
        archive = tmp_path / "rejected-verdicts" / case / "original"
        archive.mkdir(parents=True)
        driver.write_json(
            archive / "verdict.json",
            {"models": [{"model": m} for m in historical]},
        )
        (archive / "prompt.md").write_text("old prompt")
        (archive / "claude.transcript.jsonl").write_text("old transcript")
        driver.write_json(
            archive / "verdict.meta.json",
            {
                "verdict_sha256": driver.digest(archive / "verdict.json"),
                "prompt_sha256": driver.digest(archive / "prompt.md"),
                "judged_at_utc": "2026-12-15T10:30:00Z",
            },
        )
        if case == dr.NJ:
            monkeypatch.setattr(dr, "NJ_PROMPT", driver.digest(archive / "prompt.md"))
        monkeypatch.setitem(
            dr.HISTORY,
            case,
            {name: driver.digest(archive / name) for name in dr.HISTORY[case]},
        )
        folder = audit / "cases" / case
        folder.mkdir(parents=True)
        reference = dr.CORRECTIONS[case]["reference"]
        _, scenario, variable = case.split("__")
        answers = []
        for model in models:
            prediction = 119.38 if model in historical else 0.0
            if model == blanks.get(case):
                prediction = None
            wrong.append((scenario, variable, reference, model, prediction))
            value = "missing" if prediction is None else f"${prediction:,.2f}"
            answers.append(WrongModel(model, value, "explanation"))
        obj = AuditCase(
            case,
            "us",
            scenario,
            variable,
            "amount",
            f"${reference:,.2f}",
            "derivation",
            "question",
            tuple(answers),
        )
        (folder / "prompt.md").write_text(render_case_prompt(obj, template_version=2))
        manifest[case] = obj.to_manifest_row()

    (audit / "cases.jsonl").write_text(
        "".join(json.dumps(row) + "\n" for row in manifest.values())
    )
    grid = tmp_path / "publish" / driver.RUN_NAME / "us" / "predictions.csv"
    grid.parent.mkdir(parents=True)
    frame = pd.DataFrame(
        wrong, columns=["scenario_id", "variable", "value", "model", "prediction"]
    )
    frame.to_csv(grid, index=False)
    driver.write_json(audit / dr.CANDIDATE, dr.candidate(audit, manifest))
    review = {
        "independent": True,
        "approved": True,
        "candidate_sha256": driver.digest(audit / dr.CANDIDATE),
        "reviewed_by": "independent-reviewer",
        "reviewed_on": "2026-12-18",
    }
    monkeypatch.setattr(
        dr,
        "datetime",
        SimpleNamespace(now=lambda tz: datetime(2026, 12, 19, tzinfo=timezone.utc)),
    )
    monkeypatch.setattr(driver, "DEVELOPER_RESOLUTIONS", tmp_path / "public.json")
    monkeypatch.setattr(driver, "load_seed", lambda stage: {})
    review_path = tmp_path / "approval.json"
    driver.write_json(review_path, review)
    driver.review_resolutions(SimpleNamespace(stage_dir=tmp_path, review=review_path))
    return SimpleNamespace(
        stage=tmp_path,
        audit=audit,
        manifest=manifest,
        review=review,
        grid=grid,
        wrong=frame,
    )


def test_corrections_are_developer_evidence_only(correction):
    c = correction
    driver.verify_resolution_grid(c.audit, c.wrong, c.manifest)
    record = driver.verify_developer_resolutions(c.stage)
    assert record["review"] == c.review
    la = record["resolutions"][dr.LA]
    nj = record["resolutions"][dr.NJ]
    assert la["decision"] == "d4418" and nj["decision"] == "d4254"
    assert len(la["supersedes"]["wrong_models"]) == 5
    assert len(nj["supersedes"]["wrong_models"]) == 10
    for case in (la, nj):
        assert case["decided_by"] == "developer"
        assert "judge_model" not in case and "judged_at_utc" not in case
        assert case["prompt_sha256"] != case["supersedes"]["prompt_sha256"]
        assert len(case["wrong_models"]) == 59
    assert c.audit / dr.CANDIDATE in driver.resolution_files(c.stage)
    assert not list(c.audit.rglob("verdict*"))
    out = collect_audit(c.stage / "us", c.audit)
    assert out["missing"].empty and out["hedged"].empty
    assert out["case"].wrong_model_count.tolist() == [59, 59]
    assert len(out["row"]) == 118
    parse = out["row"].query("failure_source == 'parse_contract_failure'")
    assert parse.model.tolist() == ["kimi-k2.6"]
    assert parse.failure_subtype.tolist() == ["missing_output"]
    assert "$265.60" in out["case"].iloc[1].case_annotation
    assert "$288" in out["case"].iloc[0].case_annotation
    assert "119.38" not in json.dumps(record["resolutions"])
    assert "age_disability" not in json.dumps(record["resolutions"])


@pytest.mark.parametrize(
    "field, bad",
    [
        ("independent", False),
        ("approved", False),
        ("reviewed_by", "Astra"),
        ("reviewed_by", "developer"),
        ("candidate_sha256", "a" * 64),
        ("reviewed_on", "2026-12-17"),
        ("reviewed_on", "2026-12-20"),
        ("judge_model", "invented"),
    ],
)
def test_unapproved_correction_refused(correction, field, bad):
    c = correction
    driver.write_json(c.audit / dr.REVIEW, {**c.review, field: bad})
    with pytest.raises(SystemExit, match="review"):
        driver.verify_developer_resolutions(c.stage)


@pytest.mark.parametrize(
    "field",
    [
        "decision",
        "decided_on",
        "decided_by",
        "prompt_sha256",
        "models",
        "supersedes",
        "wrong_models",
        "reference",
        "judge_model",
        "rationale",
    ],
)
def test_altered_resolution_refused_even_with_new_review(correction, field):
    c = correction
    doc = dr.candidate(c.audit, c.manifest)
    doc["resolutions"][dr.LA][field] = "replacement"
    driver.write_json(c.audit / dr.CANDIDATE, doc)
    c.review["candidate_sha256"] = driver.digest(c.audit / dr.CANDIDATE)
    driver.write_json(c.audit / dr.REVIEW, c.review)
    with pytest.raises(SystemExit, match="candidate changed"):
        driver.verify_developer_resolutions(c.stage)


@pytest.mark.parametrize(
    "issue",
    [
        "missing",
        "duplicate",
        "additional",
        "verdict",
        "prompt",
        "history",
        "old-prompt",
        "roster",
        "parse",
        "missing-review",
        "public",
    ],
)
def test_resolution_scope_and_history_refusal(correction, issue):
    c = correction
    path = c.audit / "cases.jsonl"
    folder = c.audit / "cases" / dr.LA
    if issue == "missing":
        path.write_text(json.dumps(c.manifest[dr.LA]))
    elif issue == "duplicate":
        path.write_text(path.read_text() + json.dumps(c.manifest[dr.NJ]))
    elif issue == "additional":
        doc = dr.candidate(c.audit, c.manifest)
        doc["resolutions"]["us__scenario_079__snap"] = doc["resolutions"][dr.LA]
        driver.write_json(c.audit / dr.CANDIDATE, doc)
    elif issue == "verdict":
        (folder / "verdict.json").write_text("{}")
    elif issue == "prompt":
        (folder / "prompt.md").write_text("a different prompt")
    elif issue == "history":
        (dr.archive(c.stage, dr.NJ) / "verdict.json").unlink()
    elif issue == "old-prompt":
        (dr.archive(c.stage, dr.LA) / "prompt.md").write_text("replacement")
    elif issue in {"roster", "parse"}:
        key = "wrong_models" if issue == "roster" else "missing_models"
        c.manifest[dr.NJ][key].pop()
        path.write_text("\n".join(json.dumps(r) for r in c.manifest.values()))
    elif issue == "missing-review":
        (c.audit / dr.REVIEW).unlink()
    elif issue == "public":
        driver.DEVELOPER_RESOLUTIONS.write_text("{}")
    with pytest.raises(SystemExit):
        driver.verify_developer_resolutions(c.stage)


@pytest.mark.parametrize(
    "correction", [(60, {dr.LA: "model-58", dr.NJ: "model-00"})], indirect=True
)
def test_resolution_roster_and_blanks_follow_stage(correction):
    c = correction
    records = driver.verify_developer_resolutions(c.stage)["resolutions"]
    for case, record in records.items():
        assert len(record["wrong_models"]) == 60
        blanks = [
            row["model"]
            for row in record["models"]
            if row["failure_subtype"] == "missing_output"
        ]
        assert blanks == ["model-00" if case == dr.NJ else "model-58"]


@pytest.mark.parametrize("issue", ["uncovered", "filled", "duplicate", "absent"])
def test_resolution_refuses_grid_drift_without_rescore(correction, issue):
    c = correction
    grid = c.wrong.copy()
    message = "corrected wrong models or predictions disagree"
    if issue == "uncovered":
        extra = grid[grid.model == "model-00"].assign(model="new", prediction=0)
        grid = pd.concat([grid, extra])
    elif issue == "filled":
        grid["prediction"] = grid.prediction.fillna(119.38)
    else:
        message = "missing or duplicate prediction"
        if issue == "duplicate":
            grid = pd.concat([grid, grid.iloc[:1]])
        else:
            grid = grid.iloc[1:]
    grid.to_csv(c.grid, index=False)
    with pytest.raises(SystemExit, match=message):
        driver.verify_developer_resolutions(c.stage)


@pytest.mark.parametrize("issue", ["wrong_model", "reference", "answer", "missing"])
def test_grid_must_independently_match(correction, issue):
    c = correction
    if issue == "wrong_model":
        c.wrong.loc[0, "model"] = "substitute"
    elif issue == "reference":
        c.wrong.loc[0, "value"] = 0
    elif issue == "answer":
        c.wrong.loc[0, "prediction"] = 287
    elif issue == "missing":
        c.wrong = c.wrong.iloc[1:]
    message = (
        "rescored answers disagree with the stage grid"
        if issue in {"wrong_model", "answer"}
        else "expected 59 misses against"
    )
    with pytest.raises(SystemExit, match=message):
        driver.verify_resolution_grid(c.audit, c.wrong, c.manifest)


@pytest.mark.parametrize(
    "column, value, message",
    [
        ("model", "", "invalid model roster"),
        ("prediction", float("inf"), "nonfinite prediction"),
    ],
    ids=["roster", "nonfinite"],
)
def test_stage_answers_refuse_invalid_grid(correction, column, value, message):
    correction.wrong.loc[0, column] = value
    correction.wrong.to_csv(correction.grid, index=False)
    with pytest.raises(ValueError, match=message):
        dr._stage_answers(correction.stage)


def test_judge_provenance_excludes_only_two_reviewed_corrections(correction):
    ids = frozenset(str(i) for i in range(96))
    cases = correction.audit / "cases"
    assert driver._judgment_cases(cases, ids | dr.CASES) == ids
    with pytest.raises(SystemExit, match="inventory"):
        driver._judgment_cases(cases, ids | {dr.NJ})


def test_inventory_counts_and_retained_hash_refused_on_drift(correction):
    changes = {
        "kept": [f"k{i}" for i in range(584)],
        "changed": [*dr.CASES, *(f"c{i}" for i in range(96))],
        "added": [],
    }
    driver.verify_resolution_inventory(changes)
    changes["changed"][0] = "substitute"
    with pytest.raises(SystemExit, match="584"):
        driver.verify_resolution_inventory(changes)
    with pytest.raises(SystemExit, match="verified v2"):
        driver.verify_retained_judgments(correction.audit, dr.CASES)


def test_spent_stage_paths_refused():
    for name in ("v1", "v2"):
        with pytest.raises(SystemExit, match="overlaps input"):
            driver.validate_stage_path(
                driver.ROOT / "results/local/gpt63astra-stage" / name, []
            )


@pytest.mark.parametrize("blob", ['{"approved": false, "approved": true}', "null"])
def test_ambiguous_or_empty_review_refused(tmp_path, blob):
    path = tmp_path / "review.json"
    path.write_text(blob)
    with pytest.raises(ValueError, match="review"):
        dr.read_review(path)


def test_install_preserves_v2_history_and_refuses_a_third_change(
    correction, monkeypatch
):
    """Exercise the archive handoff without loading any live stage."""
    c = correction
    la = c.audit / "cases" / dr.LA
    old = dr.archive(c.stage, dr.LA)
    for path in old.iterdir():
        path.replace(la / path.name)
    old.rmdir()
    old.parent.rmdir()
    (la / "codex.log").write_text("historical log")

    rebuilt = {
        case: SimpleNamespace(to_manifest_row=lambda row=row: row)
        for case, row in c.manifest.items()
    }
    # A third case would get pruned by prepare_audit. Stop before moving LA.
    extra = c.audit / "cases/us__scenario_079__snap"
    extra.mkdir()
    with pytest.raises(SystemExit, match="substantive case inventory"):
        driver.prepare_resolution_history(c.audit, rebuilt)
    assert (la / "verdict.json").is_file()
    extra.rmdir()

    # The 680-case inventory check has a separate refusal test above.
    monkeypatch.setattr(driver, "verify_retained_judgments", lambda audit, ids: None)
    driver.prepare_resolution_history(c.audit, rebuilt)
    assert not (la / "verdict.json").exists()
    assert not (la / "verdict.meta.json").exists()
    archived = dr.archive(c.stage, dr.LA)
    assert (archived / "codex.log").read_text() == "historical log"
    assert (archived / "prompt.md").read_text() == "old prompt"
    assert dr.original(archived, dr.LA)["sha256"] == dr.HISTORY[dr.LA]
    driver.prepare_resolution_history(c.audit, rebuilt)
    assert dr.archive(c.stage, dr.LA) == archived


def test_board_model_diagnoses_are_specific_valid_and_unhedged():
    from policybench.annotation_taxonomy import validate_failure_subtype
    from policybench.audit import is_hedged

    la_cases = [
        ("claude-opus-4.8", "$4,218.00", "taxable_income_or_deductions", "mortgage"),
        (
            "claude-sonnet-5",
            "$1,656.00",
            "taxable_income_or_deductions",
            "capital losses",
        ),
        ("gemini-3.7-flash", "$276.00", "other", "contradicted"),
        ("grok-4.3", "$2,400.00", "other", "$2,400"),
        ("grok-4.6", "$276.00", "thresholds_rates", "FY2025"),
        ("claude-sonnet-5.5", "$0.00", "thresholds_rates", "$24/month"),
        ("gemini-3-flash-preview", "$0.00", "categorical_eligibility", "waives"),
        ("minimax-m3", "$0.00", "categorical_eligibility", "$320"),
        ("gpt-6.3-astra", "$0.00", "categorical_eligibility", "200% FPL"),
    ]
    for model, pred, subtype, needle in la_cases:
        out = dr._model_diagnosis(dr.LA, model, pred)
        assert out["failure_source"] == "llm_error"
        assert validate_failure_subtype(out["failure_subtype"]) == subtype
        assert needle in out["diagnosis"]
        assert not is_hedged(out["diagnosis"])

    nj_cases = [
        ("deepseek-v4-pro", "$1,500.00", "state_local_rule", "ANCHOR"),
        ("gpt-6.3-astra", "$119.38", "state_local_rule", "$664"),
        ("claude-haiku-4.5", "$0.00", "credit_phaseout", "Social Security"),
        ("claude-sonnet-5", "$0.00", "state_local_rule", "Social Security"),
        ("ox-alpha", "$0.00", "state_local_rule", "30%"),
        ("claude-fable-5", "$0.00", "state_local_rule", "54A:4-7(a)(4)"),
    ]
    for model, pred, subtype, needle in nj_cases:
        out = dr._model_diagnosis(dr.NJ, model, pred)
        assert out["failure_source"] == "llm_error"
        assert validate_failure_subtype(out["failure_subtype"]) == subtype
        assert needle in out["diagnosis"]
        assert not is_hedged(out["diagnosis"])
        assert "119.38" not in out["diagnosis"]
        assert "age_disability" not in json.dumps(out)
