"""Developer adjudications resolve non-final judge verdicts auditably."""

import copy
import io
import json
import subprocess
from collections import Counter
from functools import cache
from pathlib import Path

import pandas as pd
import pytest

from policybench.adjudications import (
    CASE_KEY,
    NO_VERDICT_KEYS,
    AdjudicationError,
    _strip_adjudication_sentence,
    adjudication_note_problem,
    adjudication_sentence,
    apply_adjudications,
    judge_ever_flagged,
    load_adjudications,
    no_verdict_decisions,
    parse_adjudications,
    unresolved_suspect_cases,
    verified_exclusion_keys,
    verify_adjudications_applied,
    verify_annotation_csv_bytes,
)
from policybench.annotation_taxonomy import (
    FAILURE_SOURCE_VALUES,
    FAILURE_SUBTYPE_VALUES,
)
from tests import release_20261220

ROOT = Path(__file__).resolve().parents[1]
RUN_LABEL = "us_full_run_20260612_policyengine_4_16_1_populace"
ANNOTATIONS = ROOT / "annotations" / RUN_LABEL
# The merge of #182, which froze release dashboard-data-20260929. Release
# 20260930 (GPT-6.1 Sol) restated the judge fields of the decisions on the
# cases GPT-6.1 Sol re-opened; everything else in the record is 20260929's.
RELEASE_20260929_COMMIT = "d616e67c33b6f80dabf5cb7329f069f9a1de069d"
EVIDENCE_20260930 = ROOT / "docs/gpt61sol/judge_verdicts_20260930.json"
# The squash merge of #187, which froze release dashboard-data-20260930. Release
# 20261006 (Max's rulings of 2026-10-05) builds on it and adds the 2026-10-05
# wave's decisions; every earlier entry is 20260930's.
RELEASE_20260930_COMMIT = "8b4c0ca146bb6f66deba6ce24009d49d70d92df2"
# The squash merge of #202, which froze release dashboard-data-20261006.
# Release 20261010 (Claude Haiku 5.5) builds on it: it restates the decisions
# on the cases Claude Haiku 5.5 re-opened (docs/haiku55/judge_verdicts_20261010.json),
# drops the decisions on records its engine upgrade regenerated, and adds the
# 2026-10-06 and 2026-10-10 waves' decisions.
RELEASE_20261006_COMMIT = "9ce4ade8382962a9134860c23f56d92509b5e57f"
(EVIDENCE_20261010,) = sorted((ROOT / "docs/haiku55").glob("judge_verdicts_*.json"))
# The squash merge of #208, which froze release dashboard-data-20261010 and
# committed its 2026-10-06 and 2026-10-10 waves. Release 20261013 (Muse
# Wonder) builds on it: it restates the decisions on the cases Muse Wonder
# re-opened (docs/musewonder/judge_verdicts_20261013.json) and drops the
# decisions on the records its engine upgrade regenerated; it adds no wave.
RELEASE_20261010_COMMIT = "5a8164a001efb27fa55f47fe7ea26666a0de31f8"
(EVIDENCE_20261013,) = sorted((ROOT / "docs/musewonder").glob("judge_verdicts_*.json"))
# The squash merge of #217, which froze release dashboard-data-20261013.
RELEASE_20261013_COMMIT = "bc305793c527531e7b3573dc789a436a7bc883d5"
# The commit whose tree holds release dashboard-data-20261013b (PR #218):
# release 20261013 with five verdicts re-judged. Release 20261014 (Gemini 4
# Argon and Muse Spark 1.3) builds on it: it restates the decisions on the
# cases its new models re-opened (docs/argon/judge_verdicts_20261014.json)
# and adds the 2026-10-14 wave's two triage decisions, which keep their
# outputs scored. The squash merge of #218.
RELEASE_20261013B_COMMIT = "2cb77a17739abeace3ff32391f902a39127843c0"
(EVIDENCE_20261014,) = sorted((ROOT / "docs/argon").glob("judge_verdicts_*.json"))
# The squash merge of #221, which froze release dashboard-data-20261014 and
# committed its 2026-10-14 triage wave. Release 20261027 (GPT-6.1 Terra, with
# the references on policyengine-us 2.60.0) builds on it: it restates the
# decisions on the cases GPT-6.1 Terra or the engine upgrade re-opened
# (docs/terra/judge_verdicts_20261027.json), and drops and adds none.
RELEASE_20261014_COMMIT = "bf845cbe4e92de495150c8660c35ea357d996a8c"
(EVIDENCE_20261027,) = sorted((ROOT / "docs/terra").glob("judge_verdicts_*.json"))
# The squash merge of #247, which froze release dashboard-data-20261027. The
# Claude Fable 5.2 release builds on it: it restates any decision on a case
# Claude Fable 5.2 re-opened (docs/fable52/judge_provenance.json), which its
# dating step lists in docs/fable52/judge_verdicts_<the tag's last eight
# characters>.json; it adds the 2026-11-01 wave's one decision, Max's ruling
# d2180, which excludes scenario_122's Minnesota state_refundable_credits from
# scoring, and, when its spec (docs/fable52/spec.json) lists triage
# decisions, a triage wave that keeps their outputs scored. Its tag is the
# driver's RELEASE_TAG, which tests/test_finish_fable52.py pins; these tests
# read it from the driver (_fable52_driver).
RELEASE_20261027_COMMIT = "875fe1f6f59f4d584b500ca193b60838d3bdf14c"
(EVIDENCE_FABLE52,) = sorted((ROOT / "docs/fable52").glob("judge_verdicts_*.json"))
FABLE52_SPEC = ROOT / "docs/fable52/spec.json"
# The squash merge of #260, which froze release dashboard-data-20261111 and
# committed its 2026-11-01 and 2026-11-11 waves. Release dashboard-data-20261203
# (five models + policyengine-us 2.165.7) builds on it and adds its 2026-12-03
# triage wave (docs/adds1125/spec.json).
RELEASE_20261111_COMMIT = "e61eea4ca98eee51473e86990f5788410d3e028c"
(EVIDENCE_ADDS1125,) = sorted((ROOT / "docs/adds1125").glob("judge_verdicts_*.json"))
ADDS1125_SPEC = ROOT / "docs/adds1125/spec.json"
ADDS1125_TRIAGE_WAVE = "2026-12-03"
# The squash merge of #326, which froze release dashboard-data-20261203 and
# committed its 2026-12-03 wave. Release dashboard-data-20261206 (Amazon Ergo
# 1.0 + policyengine-us 2.173.0) builds on it with no new triage decisions.
RELEASE_20261203_COMMIT = "b49840595777eadeeddacbb59c5d95596d77c149"
(EVIDENCE_ERGO,) = sorted((ROOT / "docs/ergo").glob("judge_verdicts_*.json"))
# The squash merge of #329, which froze release dashboard-data-20261206.
# Release dashboard-data-20261219 (GPT-6.3 Astra + policyengine-us 2.238.19 +
# 93 ruled unlisted-input exclusions) builds on it and adds its 2026-12-18 wave
# (docs/gpt63astra/spec.json), superseding ten earlier scored adjudications
# (preserving each in previous_adjudication, including both 2026-10-14 entries).
RELEASE_20261206_COMMIT = "4246d1217d4a58cdf409789c03567c9a30a80fdd"
(EVIDENCE_GPT63ASTRA,) = sorted(
    (ROOT / "docs/gpt63astra").glob("judge_verdicts_*.json")
)
GPT63ASTRA_SPEC = ROOT / "docs/gpt63astra/spec.json"
GPT63ASTRA_WAVE = "2026-12-18"
# The squash merge of #425, which froze release dashboard-data-20261219 and
# committed its 2026-12-18 wave. Release dashboard-data-20261220 (Gemini
# Helium + policyengine-us 2.239.12 + 12 queued wording amendments) builds on
# it with no new adjudication wave.
RELEASE_20261219_COMMIT = "842eaa57e44a49ad6f8a317e8b7829b9f0c9f950"
(EVIDENCE_HELIUM,) = sorted((ROOT / "docs/helium").glob("judge_verdicts_*.json"))
RULED_WAVE = "2026-11-01"
RULED_CASE = "us__scenario_122__state_refundable_credits"
# The Claude Fable 5.2 release's triage decisions, its 2026-11-11 wave
# (docs/fable52/spec.json's triage_adjudications): each keeps its output
# scored.
FABLE52_TRIAGE_CASES = {
    "us__scenario_039__federal_income_tax_before_refundable_credits",
    "us__scenario_100__state_refundable_credits",
    "us__scenario_101__federal_income_tax_before_refundable_credits",
}
# Release 20261014's triage wave, the last wave a release decided before the
# Claude Fable 5.2 release's waves.
TRIAGE_WAVE = "2026-10-14"
TRIAGE_CASES = {
    "us__scenario_009__federal_income_tax_before_refundable_credits",
    "us__scenario_064__state_income_tax_before_refundable_credits",
}
# The wave of the decisions on the outputs the 2026-10-10 move to
# policyengine-us 2.38.6 newly excluded (the Indiana county outputs).
UPGRADE_WAVE = "2026-10-10"


@cache
def _record_text(commit: str) -> str:
    """The adjudication record as a release commit holds it."""
    shown = subprocess.run(
        [
            "git",
            "-C",
            str(ROOT),
            "show",
            f"{commit}:annotations/{RUN_LABEL}/us_adjudications.json",
        ],
        capture_output=True,
        text=True,
    )
    assert shown.returncode == 0, (
        f"the record at {commit[:12]} needs git history; fetch full history. "
        + shown.stderr
    )
    return shown.stdout


def _entries_at(commit: str, tmp_path: Path) -> list[dict]:
    """A release's adjudication entries, as its commit holds them."""
    path = tmp_path / f"us_adjudications_{commit[:12]}.json"
    path.write_text(_record_text(commit))
    return load_adjudications(path)


def _file_at(commit: str, path: str) -> str:
    """A repository file as a release commit holds it."""
    shown = subprocess.run(
        ["git", "-C", str(ROOT), "show", f"{commit}:{path}"],
        capture_output=True,
        text=True,
    )
    assert shown.returncode == 0, (
        f"{path} at {commit[:12]} needs git history; fetch full history. "
        + shown.stderr
    )
    return shown.stdout


def _fable52_driver():
    """scripts/finish_fable52.py, the Claude Fable 5.2 release's driver: its
    RELEASE_TAG and the rules it writes the record by."""
    import sys

    scripts = str(ROOT / "scripts")
    if scripts not in sys.path:
        sys.path.insert(0, scripts)
    import finish_fable52

    return finish_fable52


def _fable52_triage() -> list[dict]:
    """The triage decisions docs/fable52/spec.json lists, held to the driver's
    rules and in the order it appends them (triage_items: by scenario_id and
    variable), and pinned by name (FABLE52_TRIAGE_CASES)."""
    triage = _fable52_driver().triage_items(json.loads(FABLE52_SPEC.read_text()))
    assert {
        f"us__{item['scenario_id']}__{item['variable']}" for item in triage
    } == FABLE52_TRIAGE_CASES
    return triage


def _entries_20260929(tmp_path: Path) -> list[dict]:
    """Release 20260929's adjudication entries, as its commit holds them."""
    return _entries_at(RELEASE_20260929_COMMIT, tmp_path)


def _entries_20260930(tmp_path: Path) -> list[dict]:
    """Release 20260930's adjudication entries, as its commit holds them."""
    return _entries_at(RELEASE_20260930_COMMIT, tmp_path)


def _entries_20261006(tmp_path: Path) -> list[dict]:
    """Release 20261006's adjudication entries, as its commit holds them."""
    return _entries_at(RELEASE_20261006_COMMIT, tmp_path)


def _entry(**overrides: object) -> dict:
    entry = {
        "country": "us",
        "scenario_id": "scenario_001",
        "variable": "ssi",
        "judge_model": "claude-opus-5",
        "judge_failure_source": "prompt_ambiguity",
        "judge_failure_subtype": "age_disability",
        "adjudicated_failure_source": "llm_error",
        "adjudicated_failure_subtype": "age_disability",
        "adjudicated_on": "2026-09-05",
        "adjudicator": "developer",
        "reasoning": "The prompt fixes unlisted facts to false.",
    }
    entry.update(overrides)
    return entry


def _frames() -> tuple[pd.DataFrame, pd.DataFrame]:
    rows = pd.DataFrame(
        [
            ("us", "scenario_001", "ssi", "m1", "prompt_ambiguity", "age_disability"),
            ("us", "scenario_001", "ssi", "m2", "prompt_ambiguity", "age_disability"),
            (
                "us",
                "scenario_001",
                "ssi",
                "m3",
                "parse_contract_failure",
                "missing_output",
            ),
            ("us", "scenario_002", "snap", "m1", "llm_error", "thresholds_rates"),
        ],
        columns=[
            "country",
            "scenario_id",
            "variable",
            "model",
            "failure_source",
            "failure_subtype",
        ],
    )
    rows["reference_suspect"] = False
    rows["annotation"] = "diagnosis"
    cases = pd.DataFrame(
        [
            (
                "us",
                "scenario_001",
                "ssi",
                3,
                "prompt_ambiguity",
                "age_disability",
                "note one.",
            ),
            (
                "us",
                "scenario_002",
                "snap",
                1,
                "llm_error",
                "thresholds_rates",
                "note two.",
            ),
        ],
        columns=[
            "country",
            "scenario_id",
            "variable",
            "wrong_model_count",
            "case_failure_sources",
            "case_failure_subtypes",
            "case_annotation",
        ],
    )
    return rows, cases


def test_apply_rewrites_only_the_judged_class_and_records_the_adjudication():
    rows, cases = _frames()
    out_rows, out_cases, report = apply_adjudications(rows, cases, [_entry()])

    case_rows = out_rows[out_rows["scenario_id"] == "scenario_001"]
    assert case_rows["failure_source"].tolist() == [
        "llm_error",
        "llm_error",
        "parse_contract_failure",
    ]
    assert out_rows.loc[3, "failure_source"] == "llm_error"
    note = out_cases.loc[0]
    assert note["case_failure_sources"] == "llm_error"
    assert "Developer adjudication (2026-09-05)" in note["case_annotation"]
    assert "returned prompt_ambiguity" in note["case_annotation"]
    assert out_cases.loc[1, "case_annotation"] == "note two."
    assert report == [
        {
            "case": ["us", "scenario_001", "ssi"],
            "rows_rewritten": 2,
            "from": "prompt_ambiguity",
            "to": "llm_error",
        }
    ]
    # The originals are untouched and a second application changes nothing.
    assert rows.loc[0, "failure_source"] == "prompt_ambiguity"
    again_rows, again_cases, _ = apply_adjudications(out_rows, out_cases, [_entry()])
    pd.testing.assert_frame_equal(again_rows, out_rows)
    pd.testing.assert_frame_equal(again_cases, out_cases)


def test_verify_rejects_unapplied_or_missing_cases():
    rows, cases = _frames()
    with pytest.raises(AdjudicationError, match="still carry"):
        verify_adjudications_applied(rows, cases, [_entry()])
    out_rows, out_cases, _ = apply_adjudications(rows, cases, [_entry()])
    verify_adjudications_applied(out_rows, out_cases, [_entry()])
    with pytest.raises(AdjudicationError, match="unknown case"):
        apply_adjudications(rows, cases, [_entry(scenario_id="scenario_999")])


def test_load_validates_the_record(tmp_path: Path):
    path = tmp_path / "us_adjudications.json"
    assert load_adjudications(path) == []
    path.write_text(json.dumps({"adjudications": [_entry()]}))
    assert len(load_adjudications(path)) == 1
    path.write_text(
        json.dumps(
            {"adjudications": [_entry(adjudicated_failure_source="needs_review")]}
        )
    )
    with pytest.raises(AdjudicationError, match="must be final"):
        load_adjudications(path)
    path.write_text(
        json.dumps(
            {"adjudications": [_entry(adjudicated_failure_source="prompt_ambiguity")]}
        )
    )
    with pytest.raises(AdjudicationError, match="excluded_from_scoring"):
        load_adjudications(path)
    path.write_text(
        json.dumps(
            {
                "adjudications": [
                    _entry(
                        adjudicated_failure_source="prompt_ambiguity",
                        excluded_from_scoring=True,
                    )
                ]
            }
        )
    )
    assert load_adjudications(path)[0]["excluded_from_scoring"] is True
    path.write_text(json.dumps({"adjudications": [_entry(excluded_from_scoring=True)]}))
    with pytest.raises(AdjudicationError, match="only valid with"):
        load_adjudications(path)
    path.write_text(json.dumps({"adjudications": [_entry(), _entry()]}))
    with pytest.raises(AdjudicationError, match="duplicate"):
        load_adjudications(path)
    path.write_text(json.dumps({"adjudications": [_entry(reasoning="")]}))
    with pytest.raises(AdjudicationError, match="missing"):
        load_adjudications(path)


def test_committed_record_is_applied_to_the_frozen_annotations(tmp_path):
    """The counts each release has pinned here are release 20261027's; the
    test reads them from that release's commit, with its manifest. The frozen
    annotations carry the working tree's record, the Claude Fable 5.2
    release's, whose counts move from release 20261027's only with d2180's
    decision, the triage decisions its spec lists and the verdicts it
    restates."""
    # Release 20261027's record as its commit holds it (the Claude Fable 5.2
    # release changes the working tree's, which the end of this test checks).
    entries = _entries_at(RELEASE_20261027_COMMIT, tmp_path)
    # 69 through release 20260930; the 2026-10-05 wave added one
    # prompt_ambiguity decision for each of the eight outputs the 2026-10-05
    # audits excluded (77 in release 20261006). Release 20261010 dropped the
    # decisions on the 14 records its engine upgrade regenerated (all
    # engine-defect decisions of the 2026-09-22 wave), decided the six ruled
    # records the upgrade kept (2026-10-06: four unlisted-input scope cells,
    # and Louisiana's two outputs as later law, scenario_051's restated in
    # place from a regenerated-reference decision) and the two Indiana county
    # outputs the upgrade newly excludes (2026-10-10): 70. Release 20261013
    # drops the decisions on the nine 2026-09-22 engine-defect records its
    # engine upgrade regenerated, and adds none: 61. Release 20261014 adds
    # the 2026-10-14 wave's two triage decisions, both llm_error and scored:
    # 63.
    assert len(entries) == 63
    assert Counter(e["adjudicated_failure_source"] for e in entries) == Counter(
        {
            "reference_engine_defect": 5,
            "prompt_ambiguity": 42,
            "llm_error": 14,
            "reference_later_law": 2,
        }
    )
    triage = [e for e in entries if e["adjudicated_on"] == TRIAGE_WAVE]
    assert {_case(e) for e in triage} == TRIAGE_CASES
    assert {
        (_case(e), e.get("reference_verdict"), e["judge_reference_suspect"])
        for e in triage
    } == {
        (
            "us__scenario_009__federal_income_tax_before_refundable_credits",
            None,
            False,
        ),
        (
            "us__scenario_064__state_income_tax_before_refundable_credits",
            "affirmed",
            True,
        ),
    }
    assert not any(e.get("excluded_from_scoring") for e in triage)
    assert Counter(
        (e["adjudicated_on"], e["adjudicated_failure_source"], e["reference_verdict"])
        for e in entries
        if e["adjudicated_on"] in ("2026-10-06", UPGRADE_WAVE)
    ) == Counter(
        {
            ("2026-10-06", "prompt_ambiguity", "unlisted_input"): 4,
            ("2026-10-06", "reference_later_law", "later_law"): 2,
            (UPGRADE_WAVE, "prompt_ambiguity", "unlisted_input"): 2,
        }
    )
    new_wave = [e for e in entries if e["adjudicated_on"] == "2026-10-05"]
    assert len(new_wave) == 8
    assert {
        (
            e["adjudicated_failure_source"],
            e["reference_verdict"],
            e["excluded_from_scoring"],
        )
        for e in new_wave
    } == {("prompt_ambiguity", "unlisted_input", True)}
    # Every excluded output has its adjudication. Eleven llm_error entries
    # are the references a flag questioned and the adjudication affirmed (six,
    # scenario_064 Wisconsin's on 2026-10-14) or replaced with a regenerated
    # reference (five; scenario_051's became a later-law exclusion on
    # 2026-10-06); the other three resolve rows a judge called later law
    # (scenario_007 federal income tax and scenario_008 New Jersey refundable
    # credits on 2026-09-29, scenario_009 federal income tax on 2026-10-14),
    # whose law predates the reference freeze.
    assert sum(bool(e.get("excluded_from_scoring")) for e in entries) == 49
    assert Counter(
        e.get("reference_verdict")
        for e in entries
        if e["adjudicated_failure_source"] == "llm_error"
    ) == Counter({"affirmed": 6, "regenerated": 5, None: 3})
    assert {
        (e["scenario_id"], e["variable"])
        for e in entries
        if e["adjudicated_failure_source"] == "llm_error"
        and e.get("reference_verdict") is None
    } == {
        ("scenario_007", "federal_income_tax_before_refundable_credits"),
        ("scenario_008", "state_refundable_credits"),
        ("scenario_009", "federal_income_tax_before_refundable_credits"),
    }
    keys = {(e["scenario_id"], e["variable"]) for e in entries}
    assert ("scenario_064", "ssi") in keys and (
        "scenario_074",
        "head_medicare_eligible",
    ) in keys
    opus = next(
        e
        for e in entries
        if (e["scenario_id"], e["variable"]) == ("scenario_064", "ssi")
    )
    # GPT-6.1 Sol re-opened 064 SSI; its 2026-09-30 verdict called it an LLM
    # error over the prompt ambiguity release 20260929 recorded. GPT-6.1 Terra
    # re-opened it again: its 2026-10-27 verdict calls it prompt ambiguity, and
    # the 2026-09-30 verdict is the last judge_previous item. The decision
    # itself is unchanged.
    assert opus["judge_failure_source"] == "prompt_ambiguity"
    assert opus["judge_rejudged_on"] == "2026-10-27"
    assert [item["judge_failure_source"] for item in opus["judge_previous"]] == [
        "prompt_ambiguity",
        "prompt_ambiguity",
        "llm_error",
    ]
    assert opus["judge_previous"][-1]["judged_on"] == "2026-09-30"
    rejudged = next(
        e
        for e in entries
        if (e["scenario_id"], e["variable"]) == ("scenario_067", "ssi")
    )
    assert rejudged["judge_model"] == "claude-opus-5-5"
    assert rejudged["reference_verdict"] == "unlisted_input"
    manifest = json.loads(
        _file_at(RELEASE_20261027_COMMIT, "paper/snapshot/20260501/manifest.json")
    )
    block = manifest["audit_annotation_artifacts"]["developer_adjudications"]
    assert block["cases"] == 63
    # The judge's own class for each case (its verdict.json), not the
    # adjudicated one; the freezer refuses a record that differs from it.
    # After the 2026-09-30 restatements (release 20260929 had llm_error 50,
    # prompt_ambiguity 2, reference_data_issue_fixed 1 and
    # reference_model_issue_fixed 16), release 20260930 had llm_error 59; the
    # judge called each of the 2026-10-05 wave's eight cases an LLM error.
    # Release 20261010's Opus 5.5 verdicts on the cases Claude Haiku 5.5
    # re-opened, the decisions it adds and the 14 it drops give its counts
    # (llm_error 59, reference_model_issue_fixed 2). Release 20261013 drops
    # the nine decisions on the records its engine upgrade regenerated (seven
    # the judge had called an LLM error, two reference_model_issue_fixed), and
    # its Opus 5.5 verdicts on the cases Muse Wonder re-opened keep each
    # remaining decision's judge class (llm_error 52, prompt_ambiguity 6, and
    # one each of reference_data_issue_fixed, reference_engine_defect and
    # reference_later_law). Release 20261014's Opus 5.5 verdicts on the cases
    # its new models re-opened move three decisions' judge classes, and its
    # two triage decisions are on cases the judge called LLM errors (llm_error
    # 51, reference_engine_defect 2, reference_model_issue_fixed 2). Release
    # 20261027's verdicts on the cases GPT-6.1 Terra re-opened move seven:
    # two LLM errors to reference_model_issue_fixed, two
    # reference_model_issue_fixed and one LLM error to
    # reference_engine_defect, one LLM error to prompt_ambiguity, and one
    # reference_engine_defect to an LLM error.
    assert block["by_judge_verdict"] == {
        "llm_error": 48,
        "prompt_ambiguity": 7,
        "reference_data_issue_fixed": 1,
        "reference_engine_defect": 4,
        "reference_later_law": 1,
        "reference_model_issue_fixed": 2,
    }
    assert block["by_judge_verdict"] == dict(
        Counter(e["judge_failure_source"] for e in entries)
    )
    # unlisted_input was 20 in release 20260930 and 28 in release 20261006.
    assert block["by_reference_verdict"] == {
        "affirmed": 6,
        "engine_defect": 5,
        "later_law": 2,
        "regenerated": 5,
        "unlisted_input": 34,
    }
    assert block["by_reference_verdict"] == dict(
        Counter(e["reference_verdict"] for e in entries if e.get("reference_verdict"))
    )
    # A case counts as judge-flagged when any verdict the record keeps flagged
    # it (judge_ever_flagged). Release 20261014's re-judge flags one more
    # unlisted-input case (scenario_114's federal income tax); its re-judge of
    # scenario_005's federal income tax, an engine defect, no longer flags it,
    # but the verdict it replaced did (judge_previous), so the case still
    # counts; and its affirmed triage decision answers a flag.
    assert block["judge_flagged_by_reference_verdict"] == {
        "affirmed": 6,
        "engine_defect": 3,
        "later_law": 1,
        "regenerated": 5,
        "unlisted_input": 9,
    }
    assert block["judge_flagged_by_reference_verdict"] == dict(
        Counter(
            e["reference_verdict"]
            for e in entries
            if e.get("reference_verdict") and judge_ever_flagged(e)
        )
    )
    defect = next(
        e
        for e in entries
        if (e["scenario_id"], e["variable"])
        == ("scenario_005", "federal_income_tax_before_refundable_credits")
    )
    assert defect["reference_verdict"] == "engine_defect"
    # Release 20261014's re-judge left it unflagged after release 20261013's
    # flagged it; release 20261027's flags it again.
    assert [item["judge_reference_suspect"] for item in defect["judge_previous"]][
        -2:
    ] == [True, False]
    assert defect["judge_reference_suspect"] is True
    assert defect["judge_rejudged_on"] == "2026-10-27"
    # When the 2026-10-05 wave decided them, the judge had flagged none of its
    # references: every verdict a decision kept from before release 20261014
    # is unflagged. Release 20261014's re-judge of scenario_114's federal
    # income tax flagged its reference, on the inputs the decision's
    # unlisted-input exclusion already names; release 20261027's re-judge
    # does not, so that flag is the one judge_previous item flagged.
    assert not any(e["judge_reference_suspect"] for e in new_wave)
    assert [
        (_case(e), item["judged_on"])
        for e in new_wave
        for item in e.get("judge_previous", [])
        if item["judge_reference_suspect"]
    ] == [
        (
            "us__scenario_114__federal_income_tax_before_refundable_credits",
            "2026-10-14",
        )
    ]
    unlisted = next(e for e in new_wave if e["scenario_id"] == "scenario_114")
    assert unlisted["reference_verdict"] == "unlisted_input"
    assert judge_ever_flagged(unlisted)
    assert manifest["audit_annotation_artifacts"]["files"]["us_adjudications.json"]
    assert manifest["reference_exclusions"]["outputs"] == 49
    # The Claude Fable 5.2 release's record keeps every release 20261027 decision,
    # appends d2180's and then one decision for each triage decision its spec lists
    # (test_the_fable52_release_restates_the_reopened_cases_and_adds_its_waves
    # checks each entry). Whichever verdict the stage binds for d2180's case,
    # d2180 adds one decision: prompt_ambiguity, excluded_from_scoring, with
    # an unlisted-input reference verdict. A triage decision keeps its output
    # scored, adds its adjudicated class and, when it affirms the reference,
    # one more "affirmed" reference verdict.
    triage = _fable52_triage()
    adds1125_triage = json.loads(ADDS1125_SPEC.read_text())["triage_adjudications"]
    gpt63_spec = json.loads(GPT63ASTRA_SPEC.read_text())
    gpt63_triage = gpt63_spec["triage_adjudications"]
    gpt63_restated = gpt63_spec["restated_adjudications"]
    # Release 20261220's record: a later one drops the decisions on the outputs it
    # returns to scoring.
    current = _entries_at(release_20261220.COMMIT, tmp_path)
    # Release 20261219 keeps release 20261206's 69 decisions, supersedes 10
    # scored adjudications with 2026-12-18 ruled exclusions (preserving each in
    # previous_adjudication), adds 79 newly adjudicated ruled exclusions (89
    # judged ruled exclusions total; 4 more have no judge verdict and live in
    # exclusion_decisions), and adds 2 scored triage decisions: 150.
    assert len(current) == 64 + len(triage) + len(adds1125_triage) + 89 - len(
        gpt63_restated
    ) + len(gpt63_triage)
    assert len(current) == 150
    assert Counter(e["adjudicated_failure_source"] for e in current) == Counter(
        {
            "reference_engine_defect": 5,
            "prompt_ambiguity": 132,
            "llm_error": 11,
            "reference_later_law": 2,
        }
    )
    assert sum(bool(e.get("excluded_from_scoring")) for e in current) == 139
    rows, cases = (
        pd.read_csv(
            io.BytesIO(release_20261220.blob(f"annotations/{RUN_LABEL}/{name}"))
        )
        for name in ("us_audit_row_annotations.csv", "us_case_notes.csv")
    )
    verify_adjudications_applied(rows, cases, current)
    ambiguous = rows[rows["failure_source"] == "prompt_ambiguity"]
    assert set(zip(ambiguous["scenario_id"], ambiguous["variable"])) <= {
        (e["scenario_id"], e["variable"]) for e in current
    } | {
        ("scenario_072", "state_refundable_credits"),
        ("scenario_073", "federal_income_tax_before_refundable_credits"),
        ("scenario_074", "federal_income_tax_before_refundable_credits"),
        ("scenario_102", "spouse_medicaid_eligible"),
    }
    frozen = release_20261220.loaded("paper/snapshot/20260501/manifest.json")
    frozen_block = frozen["audit_annotation_artifacts"]["developer_adjudications"]
    assert frozen_block["cases"] == 150
    assert frozen_block["excluded_without_verdict"] == 4
    assert frozen_block["by_reference_verdict"] == {
        "affirmed": 3,
        "engine_defect": 5,
        "later_law": 2,
        "regenerated": 4,
        "unlisted_input": 124,
    }
    assert frozen_block["by_reference_verdict"] == dict(
        Counter(e["reference_verdict"] for e in current if e.get("reference_verdict"))
    )
    assert frozen_block["by_judge_verdict"] == {
        "llm_error": 138,
        "prompt_ambiguity": 5,
        "reference_data_issue_fixed": 1,
        "reference_engine_defect": 3,
        "reference_later_law": 1,
        "reference_model_issue_fixed": 2,
    }
    assert frozen_block["by_judge_verdict"] == dict(
        Counter(e["judge_failure_source"] for e in current)
    )
    assert frozen_block["judge_flagged_by_reference_verdict"] == {
        "affirmed": 3,
        "engine_defect": 5,
        "later_law": 1,
        "regenerated": 4,
        "unlisted_input": 14,
    }
    assert frozen_block["judge_flagged_by_reference_verdict"] == dict(
        Counter(
            e["reference_verdict"]
            for e in current
            if e.get("reference_verdict") and judge_ever_flagged(e)
        )
    )
    assert frozen["audit_annotation_artifacts"]["files"]["us_adjudications.json"]
    assert frozen["reference_exclusions"]["outputs"] == 143


def test_this_trees_record_is_applied_and_counted_in_the_manifest():
    """Whichever release this tree holds: its decisions stand in its annotations, and
    the manifest counts them."""
    entries = load_adjudications(ANNOTATIONS / "us_adjudications.json")
    rows = pd.read_csv(ANNOTATIONS / "us_audit_row_annotations.csv")
    cases = pd.read_csv(ANNOTATIONS / "us_case_notes.csv")
    verify_adjudications_applied(rows, cases, entries)
    manifest = json.loads((ROOT / "paper/snapshot/20260501/manifest.json").read_text())
    block = manifest["audit_annotation_artifacts"]["developer_adjudications"]
    assert block["cases"] == len(entries)
    assert block["by_judge_verdict"] == Counter(
        e["judge_failure_source"] for e in entries
    )
    decided = [e for e in entries if e.get("reference_verdict")]
    assert block["by_reference_verdict"] == Counter(
        e["reference_verdict"] for e in decided
    )
    assert block["judge_flagged_by_reference_verdict"] == Counter(
        e["reference_verdict"] for e in decided if judge_ever_flagged(e)
    )
    left_out = sum(bool(e.get("excluded_from_scoring")) for e in entries)
    assert manifest["reference_exclusions"]["outputs"] == (
        left_out + block.get("excluded_without_verdict", 0)
    )


def test_verify_requires_agreement_with_the_complete_record():
    rows, cases = _frames()
    out_rows, out_cases, _ = apply_adjudications(rows, cases, [_entry()])
    verify_adjudications_applied(out_rows, out_cases, [_entry()])

    # A revised subtype fails until the revision is re-applied.
    revised = _entry(adjudicated_failure_subtype="thresholds_rates")
    with pytest.raises(AdjudicationError, match="subtype other than"):
        verify_adjudications_applied(out_rows, out_cases, [revised])
    re_rows, re_cases, _ = apply_adjudications(out_rows, out_cases, [revised])
    verify_adjudications_applied(re_rows, re_cases, [revised])
    assert re_cases.loc[0, "case_annotation"].count("Developer adjudication") == 1

    # Revised reasoning replaces the sentence rather than accumulating.
    reworded = _entry(reasoning="Different reasoning.")
    with pytest.raises(AdjudicationError, match="does not carry"):
        verify_adjudications_applied(out_rows, out_cases, [reworded])
    rw_rows, rw_cases, _ = apply_adjudications(out_rows, out_cases, [reworded])
    verify_adjudications_applied(rw_rows, rw_cases, [reworded])
    note = rw_cases.loc[0, "case_annotation"]
    assert "Different reasoning." in note
    assert "The prompt fixes unlisted facts to false." not in note

    # A case note edited to disagree with its rows fails closed.
    bad_cases = out_cases.copy()
    bad_cases.loc[0, "case_failure_subtypes"] = "thresholds_rates"
    with pytest.raises(AdjudicationError, match="case note"):
        verify_adjudications_applied(out_rows, bad_cases, [_entry()])
    bad_rows = out_rows.copy()
    bad_rows.loc[1, "failure_subtype"] = "thresholds_rates"
    with pytest.raises(AdjudicationError, match="subtype other than"):
        verify_adjudications_applied(bad_rows, out_cases, [_entry()])


# What a later note amendment may put before an adjudication block: any
# whitespace. apply_adjudications writes a space.
WHITESPACE = [" ", "\n", "\r\n", "\t", " "]
# A marker glued to the text before it, or after a NUL, starts no block but is
# still refused anywhere outside the current sentence.
NOT_WHITESPACE = ["", "\x00"]
# Blocks a note may not keep beside the current decision's: an earlier date,
# an earlier judge, a competing verdict, and a copy of the current sentence.
STALE_BLOCKS = {
    "earlier_date": _entry(adjudicated_on="2026-08-01"),
    "earlier_judge": _entry(judge_model="claude-opus-4"),
    "competing_verdict": _entry(
        adjudicated_failure_source="prompt_ambiguity",
        reasoning="The output stays scored.",
    ),
    "copy": _entry(),
}


def _applied() -> tuple[pd.DataFrame, pd.DataFrame, str, str]:
    """_frames with _entry applied, scenario_001's note, and the bare sentence."""
    rows, cases = _frames()
    rows, cases, _ = apply_adjudications(rows, cases, [_entry()])
    sentence = adjudication_sentence(_entry()).strip()
    assert cases.loc[0, "case_annotation"] == "note one. " + sentence
    return rows, cases, cases.loc[0, "case_annotation"], sentence


def _with_note(cases: pd.DataFrame, index: int, note: str) -> pd.DataFrame:
    cases = cases.copy()
    cases.loc[index, "case_annotation"] = note
    return cases


@pytest.mark.parametrize("separator", WHITESPACE + NOT_WHITESPACE)
@pytest.mark.parametrize("stale", sorted(STALE_BLOCKS))
def test_verify_refuses_a_second_block_after_the_current_one(separator, stale):
    rows, cases, note, _ = _applied()
    block = adjudication_sentence(STALE_BLOCKS[stale]).strip()
    bad = _with_note(cases, 0, note + separator + block)
    with pytest.raises(AdjudicationError, match="holds 2 adjudication blocks"):
        verify_adjudications_applied(rows, bad, [_entry()])


@pytest.mark.parametrize("separator", WHITESPACE)
@pytest.mark.parametrize("stale", sorted(STALE_BLOCKS))
def test_verify_refuses_a_block_before_the_current_one(separator, stale):
    """The first block must be the current sentence, wherever the stale one
    sits: after the prose, or at the very start of the note."""
    rows, cases, _, sentence = _applied()
    block = adjudication_sentence(STALE_BLOCKS[stale]).strip()
    for note in (
        f"note one.{separator}{block} {sentence}",
        f"{block}{separator}note one. {sentence}",
    ):
        bad = _with_note(cases, 0, note)
        if stale == "copy":
            # An exact copy first is the current sentence; the second copy is
            # the extra block.
            match = "holds 2 adjudication blocks"
        else:
            match = "does not carry the recorded adjudication sentence"
        with pytest.raises(AdjudicationError, match=match):
            verify_adjudications_applied(rows, bad, [_entry()])


@pytest.mark.parametrize("separator", NOT_WHITESPACE)
def test_verify_refuses_a_glued_block_before_the_current_one(separator):
    rows, cases, _, sentence = _applied()
    block = adjudication_sentence(STALE_BLOCKS["earlier_date"]).strip()
    bad = _with_note(cases, 0, f"note one.{separator}{block} {sentence}")
    with pytest.raises(AdjudicationError, match="holds 2 adjudication blocks"):
        verify_adjudications_applied(rows, bad, [_entry()])


@pytest.mark.parametrize("stale", ["earlier_date", "earlier_judge"])
def test_verify_refuses_a_note_whose_only_block_is_stale(stale):
    rows, cases, _, _ = _applied()
    block = adjudication_sentence(STALE_BLOCKS[stale])
    bad = _with_note(cases, 0, "note one." + block)
    with pytest.raises(
        AdjudicationError, match="does not carry the recorded adjudication sentence"
    ):
        verify_adjudications_applied(rows, bad, [_entry()])


@pytest.mark.parametrize("separator", WHITESPACE + NOT_WHITESPACE)
def test_verify_refuses_a_block_on_a_case_the_record_does_not_decide(separator):
    """The note of a decision that leaves the record cannot keep its block,
    and no other case's note may carry one."""
    rows, cases, note, sentence = _applied()
    dropped = _with_note(cases, 0, note.replace(" Developer", separator + "Developer"))
    with pytest.raises(AdjudicationError, match="decides no adjudication"):
        verify_adjudications_applied(rows, dropped, [])
    with pytest.raises(AdjudicationError, match="decides no adjudication"):
        verify_adjudications_applied(rows, _with_note(cases, 0, sentence), [])
    stray = _with_note(cases, 1, "note two." + separator + sentence)
    with pytest.raises(AdjudicationError, match=r"scenario_002.*decides no"):
        verify_adjudications_applied(rows, stray, [_entry()])


@pytest.mark.parametrize("separator", WHITESPACE)
def test_verify_accepts_prose_a_note_amendment_adds_after_the_sentence(separator):
    rows, cases, note, _ = _applied()
    amended = _with_note(cases, 0, note + separator + "This case remains excluded.")
    verify_adjudications_applied(rows, amended, [_entry()])


@pytest.mark.parametrize("separator", WHITESPACE)
def test_verify_accepts_the_block_after_any_whitespace(separator):
    rows, cases, _, sentence = _applied()
    moved = _with_note(cases, 0, "note one." + separator + sentence)
    verify_adjudications_applied(rows, moved, [_entry()])
    # A note that is the block alone, at its very start, passes too.
    verify_adjudications_applied(rows, _with_note(cases, 0, sentence), [_entry()])


def test_apply_and_verify_a_note_with_no_prose():
    rows, cases = _frames()
    out_rows, out_cases, _ = apply_adjudications(
        rows, _with_note(cases, 0, ""), [_entry()]
    )
    assert out_cases.loc[0, "case_annotation"] == adjudication_sentence(_entry())
    verify_adjudications_applied(out_rows, out_cases, [_entry()])


def test_reasoning_may_mention_the_marker():
    """The sentence's own reasoning is free text; a marker inside it starts
    no second block, and re-applying replaces the whole sentence."""
    entry = _entry(
        reasoning="As the earlier Developer adjudication (2026-08-01) found, "
        "the prompt fixes unlisted facts to false."
    )
    rows, cases = _frames()
    out_rows, out_cases, _ = apply_adjudications(rows, cases, [entry])
    verify_adjudications_applied(out_rows, out_cases, [entry])
    again_rows, again_cases, _ = apply_adjudications(out_rows, out_cases, [entry])
    pd.testing.assert_frame_equal(again_cases, out_cases)
    note = out_cases.loc[0, "case_annotation"]
    stale = adjudication_sentence(STALE_BLOCKS["earlier_date"])
    with pytest.raises(AdjudicationError, match="holds 2 adjudication blocks"):
        verify_adjudications_applied(
            out_rows, _with_note(out_cases, 0, note + stale), [entry]
        )


@pytest.mark.parametrize("keep_default_na", [True, False])
def test_newlines_survive_a_csv_round_trip(keep_default_na):
    """The drivers write case notes with to_csv and read them with read_csv,
    with and without keep_default_na; a CRLF in the reasoning and a newline
    before the block both survive it."""
    entry = _entry(reasoning="The prompt fixes\r\nunlisted facts to false.")
    rows, cases = _frames()
    out_rows, out_cases, _ = apply_adjudications(rows, cases, [entry])
    note = out_cases.loc[0, "case_annotation"]
    out_cases = _with_note(out_cases, 0, note.replace(" Developer", "\nDeveloper"))
    read = pd.read_csv(
        io.StringIO(out_cases.to_csv(index=False)), keep_default_na=keep_default_na
    )
    assert read.loc[0, "case_annotation"] == out_cases.loc[0, "case_annotation"]
    assert "\r\n" in read.loc[0, "case_annotation"]
    assert "\nDeveloper adjudication (" in read.loc[0, "case_annotation"]
    verify_adjudications_applied(out_rows, read, [entry])


def _nul_notes(cases: pd.DataFrame, note: str) -> pd.DataFrame:
    """The case notes with a stale block after a NUL: on the current note of
    the decided case, and on the undecided case's note."""
    stale = adjudication_sentence(STALE_BLOCKS["earlier_date"])
    cases = _with_note(cases, 0, note + "\x00" + stale)
    return _with_note(cases, 1, "note two.\x00" + stale)


def test_a_nul_hides_a_stale_block_from_pandas_but_not_from_the_byte_check(
    tmp_path,
):
    """pandas' default CSV reader ends a field at a NUL, so the frames the
    verifier sees lose a stale block that the file still publishes; the byte
    check refuses the file."""
    rows, cases, note, _ = _applied()
    path = tmp_path / "us_case_notes.csv"
    _nul_notes(cases, note).to_csv(path, index=False)
    read = pd.read_csv(path)
    assert read["case_annotation"].tolist() == [note, "note two."]
    verify_adjudications_applied(rows, read, [_entry()])
    with pytest.raises(AdjudicationError, match="2 NUL byte"):
        verify_annotation_csv_bytes(path)
    cases.to_csv(path, index=False)
    verify_annotation_csv_bytes(path)


def _freezer():
    import sys

    sys.path.insert(0, str(ROOT / "scripts"))
    try:
        import freeze_snapshot
    finally:
        sys.path.remove(str(ROOT / "scripts"))
    return freeze_snapshot


ANNOTATION_CSVS = (
    "us_audit_row_annotations.csv",
    "us_case_notes.csv",
    "us_case_reference_explanations.csv",
)


@pytest.mark.parametrize("nul_in", [None, *ANNOTATION_CSVS])
def test_the_freeze_refuses_an_annotation_csv_with_a_nul(tmp_path, monkeypatch, nul_in):
    """freeze_annotations, which every release's freeze runs, copies the
    annotation CSVs byte for byte and then reads them with pandas; it refuses
    a NUL in any of them before that read can hide the text after it."""
    freezer = _freezer()
    source, dest = tmp_path / "bundle", tmp_path / "annotations"
    source.mkdir()
    dest.mkdir()
    (dest / freezer.ADJUDICATIONS_NAME).write_text(
        json.dumps({"adjudications": [_entry()]})
    )
    rows, cases, note, _ = _applied()
    # The case notes' production columns, in order, so the row the freezer
    # appends (CASE_NOTE_SUPPLEMENTS) lines up with them.
    cases.insert(6, "reference_suspect", False)
    cases.insert(7, "reference_bug_hypothesis", "")
    assert list(cases.columns) == list(freezer.CASE_NOTE_SUPPLEMENTS[0])
    frames = {
        "us_audit_row_annotations.csv": rows,
        "us_case_notes.csv": cases,
        "us_case_reference_explanations.csv": cases[CASE_KEY],
    }
    for name, frame in frames.items():
        frame.to_csv(source / name, index=False)
    if nul_in == "us_case_notes.csv":
        _nul_notes(cases, note).to_csv(source / nul_in, index=False)
    elif nul_in is not None:
        with (source / nul_in).open("a") as stream:
            stream.write("us,scenario_009\x00,x\n")
    monkeypatch.setattr(freezer, "SOURCE_ANNOTATIONS", source)
    monkeypatch.setattr(freezer, "ANNOTATIONS_DEST", dest)
    if nul_in is None:
        files = freezer.freeze_annotations()
        assert set(files) == {*ANNOTATION_CSVS, freezer.ADJUDICATIONS_NAME}
        # The frozen notes reread whole, the supplement included, and still
        # keep the record.
        frozen = pd.read_csv(dest / "us_case_notes.csv", keep_default_na=False)
        assert list(frozen.columns) == list(cases.columns)
        assert frozen["scenario_id"].tolist() == [
            "scenario_001",
            "scenario_002",
            "scenario_048",
        ]
        verify_adjudications_applied(
            pd.read_csv(dest / "us_audit_row_annotations.csv"), frozen, [_entry()]
        )
    else:
        with pytest.raises(AdjudicationError, match="NUL byte"):
            freezer.freeze_annotations()


def test_an_empty_note_read_as_missing_is_an_empty_note():
    """Several drivers read the case notes with plain pd.read_csv, which
    reads an empty note as missing; an undecided one passes, and a decided
    one fails as a missing sentence, not with a type error."""
    rows, cases, _, _ = _applied()
    read = pd.read_csv(io.StringIO(_with_note(cases, 1, "").to_csv(index=False)))
    assert pd.isna(read.loc[1, "case_annotation"])
    verify_adjudications_applied(rows, read, [_entry()])
    read = pd.read_csv(io.StringIO(_with_note(cases, 0, "").to_csv(index=False)))
    assert pd.isna(read.loc[0, "case_annotation"])
    with pytest.raises(
        AdjudicationError, match="does not carry the recorded adjudication sentence"
    ):
        verify_adjudications_applied(rows, read, [_entry()])


@pytest.mark.parametrize("separator", WHITESPACE)
def test_strip_and_apply_replace_a_block_after_any_whitespace(separator):
    stale = adjudication_sentence(STALE_BLOCKS["earlier_date"]).strip()
    assert _strip_adjudication_sentence("note one." + separator + stale) == (
        "note one."
    )
    assert _strip_adjudication_sentence(stale) == ""
    rows, cases = _frames()
    out_rows, out_cases, _ = apply_adjudications(
        rows, _with_note(cases, 0, "note one." + separator + stale), [_entry()]
    )
    assert out_cases.loc[0, "case_annotation"] == "note one." + adjudication_sentence(
        _entry()
    )
    verify_adjudications_applied(out_rows, out_cases, [_entry()])


def test_strip_cuts_a_canonical_note_where_it_always_did():
    """On a note apply_adjudications wrote, the cut falls on the space before
    the block, as the space-prefixed marker search did. Text after the block
    and any longer run of whitespace before it go too, and a note without a
    block is unchanged."""
    _, _, note, sentence = _applied()
    assert _strip_adjudication_sentence(note) == "note one."
    assert _strip_adjudication_sentence(note + " Added prose.") == "note one."
    assert _strip_adjudication_sentence("note one.  \r\n" + sentence) == "note one."
    assert _strip_adjudication_sentence("note one.") == "note one."


def test_the_committed_case_notes_keep_the_block_rule():
    """Each decided case's committed note holds its one block and every other
    note holds none, under either reader the drivers use."""
    record = load_adjudications(ANNOTATIONS / "us_adjudications.json")
    decided = {tuple(str(e[c]) for c in CASE_KEY): e for e in record}
    for keep_default_na in (True, False):
        cases = pd.read_csv(
            ANNOTATIONS / "us_case_notes.csv", keep_default_na=keep_default_na
        )
        keys = cases[CASE_KEY].astype(str)
        problems = [
            (key, problem)
            for key, note in zip(
                keys.itertuples(index=False, name=None),
                cases["case_annotation"].fillna("").astype(str),
            )
            if (problem := adjudication_note_problem(note, decided.get(key)))
        ]
        assert problems == []
        assert decided.keys() <= set(keys.itertuples(index=False, name=None))
    # pandas' reader would end a field at a NUL; the committed files hold none.
    for name in ANNOTATION_CSVS:
        verify_annotation_csv_bytes(ANNOTATIONS / name)


def _ceiling_frames() -> tuple[pd.DataFrame, pd.DataFrame]:
    """_frames, with m3's missing answer on scenario_001 recorded by the run as
    ceiling exhaustion rather than a parse failure."""
    rows, cases = _frames()
    rows.loc[2, ["failure_source", "failure_subtype"]] = [
        "budget_exhausted_at_ceiling",
        "missing_output",
    ]
    return rows, cases


def test_apply_leaves_a_recorded_ceiling_exhaustion_alone():
    """Like a parse failure, a recorded ceiling exhaustion keeps its class and
    subtype through an adjudication of its case; collect_audit and the
    dashboard export force it onto the row, so the CSVs must keep it too."""
    rows, cases = _ceiling_frames()
    out_rows, out_cases, report = apply_adjudications(rows, cases, [_entry()])

    case_rows = out_rows[out_rows["scenario_id"] == "scenario_001"]
    assert case_rows[["failure_source", "failure_subtype"]].values.tolist() == [
        ["llm_error", "age_disability"],
        ["llm_error", "age_disability"],
        ["budget_exhausted_at_ceiling", "missing_output"],
    ]
    assert report[0]["rows_rewritten"] == 2
    assert out_cases.loc[0, "case_failure_sources"] == "llm_error"
    verify_adjudications_applied(out_rows, out_cases, [_entry()])


def test_verify_does_not_hold_a_ceiling_row_to_the_adjudicated_class():
    """The verifier's substantive rows are apply's: a recorded ceiling row is
    neither off the adjudicated class nor a stray judge verdict, even when the
    judge chose ceiling exhaustion for the case. The rows apply does rewrite
    are still held to the record."""
    rows, cases = _ceiling_frames()
    entry = _entry(judge_failure_source="budget_exhausted_at_ceiling")
    out_rows, out_cases, _ = apply_adjudications(rows, cases, [entry])
    verify_adjudications_applied(out_rows, out_cases, [entry])

    with pytest.raises(AdjudicationError, match="still carry"):
        verify_adjudications_applied(rows, cases, [_entry()])
    bad_rows = out_rows.copy()
    bad_rows.loc[0, "failure_source"] = "reference_model_issue_fixed"
    with pytest.raises(AdjudicationError, match="source other than"):
        verify_adjudications_applied(bad_rows, out_cases, [entry])


# (test_skipping_ceiling_rows_moves_no_committed_annotation removed per its
# own PR #224 note: release 20261203's Gemini 4 Carbon and Neon rows record
# budget_exhausted_at_ceiling in committed adjudicated cases.)


def _suspect_frames() -> tuple[pd.DataFrame, pd.DataFrame]:
    rows, cases = _frames()
    rows.loc[rows["scenario_id"] == "scenario_001", "reference_suspect"] = True
    rows.loc[rows["scenario_id"] == "scenario_001", "failure_source"] = (
        "reference_model_issue_fixed"
    )
    cases["reference_suspect"] = [True, False]
    cases.loc[0, "case_failure_sources"] = "reference_model_issue_fixed"
    return rows, cases


def _verdict_entry(verdict: str, **overrides: object) -> dict:
    source = {
        "affirmed": "llm_error",
        "regenerated": "llm_error",
        "engine_defect": "reference_engine_defect",
        "unlisted_input": "prompt_ambiguity",
        "later_law": "reference_later_law",
    }[verdict]
    entry = _entry(
        judge_failure_source="reference_model_issue_fixed",
        adjudicated_failure_source=source,
        reference_verdict=verdict,
        reference_basis="42 U.S.C. 1382c(a)(3)(A)",
    )
    if verdict not in ("affirmed", "regenerated"):
        entry["excluded_from_scoring"] = True
    entry.update(overrides)
    return entry


@pytest.mark.parametrize(
    "verdict",
    ["affirmed", "regenerated", "engine_defect", "unlisted_input", "later_law"],
)
def test_reference_verdict_clears_the_suspect_flag_and_is_recorded(tmp_path, verdict):
    rows, cases = _suspect_frames()
    entry = _verdict_entry(verdict)
    path = tmp_path / "adj.json"
    path.write_text(json.dumps({"adjudications": [entry]}))
    assert load_adjudications(path)[0]["reference_verdict"] == verdict
    assert unresolved_suspect_cases(cases, [entry | {"reference_verdict": None}]) == [
        ("us", "scenario_001", "ssi")
    ]
    out_rows, out_cases, _ = apply_adjudications(rows, cases, [entry])
    assert not out_rows["reference_suspect"].any()
    assert not out_cases["reference_suspect"].any()
    assert "42 U.S.C. 1382c(a)(3)(A)" in out_cases.loc[0, "case_annotation"]
    verify_adjudications_applied(out_rows, out_cases, [entry])
    assert unresolved_suspect_cases(out_cases, [entry]) == []


def test_reference_verdict_must_match_class_and_scoring(tmp_path):
    path = tmp_path / "adj.json"
    bad = [
        (_verdict_entry("affirmed", excluded_from_scoring=True), "only valid with"),
        (
            _verdict_entry(
                "engine_defect", adjudicated_failure_source="prompt_ambiguity"
            ),
            "requires adjudicated_failure_source",
        ),
        (_verdict_entry("unlisted_input", reference_basis=""), "reference_basis"),
        (_verdict_entry("engine_defect", reference_verdict="maybe"), "unknown"),
        (
            _verdict_entry("engine_defect", reference_verdict=None),
            "requires a reference_verdict",
        ),
    ]
    for entry, message in bad:
        path.write_text(json.dumps({"adjudications": [entry]}))
        with pytest.raises(AdjudicationError, match=message):
            load_adjudications(path)


def test_verification_fails_while_a_verdict_leaves_the_flag_set():
    rows, cases = _suspect_frames()
    entry = _verdict_entry("affirmed")
    out_rows, out_cases, _ = apply_adjudications(rows, cases, [entry])
    out_rows.loc[0, "reference_suspect"] = True
    with pytest.raises(AdjudicationError, match="still carry reference_suspect"):
        verify_adjudications_applied(out_rows, out_cases, [entry])


@pytest.mark.parametrize("release", ["this tree's", "20261220"])
def test_judge_dates_follow_each_judge_release_and_each_other(release, tmp_path):
    """A recorded judge date falls on or after its judge model's release, and a
    re-judged entry's current verdict is dated on or after the verdict it
    replaced (its judge_previous). Every current date is a day the manifest's
    judge provenance records for that judge. A judge_previous item without a
    matching earlier verdict would carry adjudicated_on instead of a judge
    date."""
    from policybench.config import MODELS
    from policybench.paper_results import MODEL_RELEASE_DATES

    board_key = {provider: board for board, provider in MODELS.items()}

    def released(judge: str) -> str:
        return MODEL_RELEASE_DATES[board_key[judge]]

    path = "paper/snapshot/20260501/manifest.json"
    if release == "20261220":
        entries = _entries_at(release_20261220.COMMIT, tmp_path)
        manifest = release_20261220.loaded(path)
    else:
        entries = load_adjudications(ANNOTATIONS / "us_adjudications.json")
        manifest = json.loads((ROOT / path).read_text())
    provenance = manifest["audit_annotation_artifacts"]["judge_provenance"]["by_judge"]
    rejudged = 0
    for entry in entries:
        key = (entry["scenario_id"], entry["variable"])
        if "judged_on_utc" in entry and "judge_rejudged_on" in entry:
            assert entry["judged_on_utc"] == entry["judge_rejudged_on"], key
        current = entry.get("judge_rejudged_on") or entry.get("judged_on_utc")
        if current is not None:
            assert current >= released(entry["judge_model"]), key
            assert current in provenance[entry["judge_model"]]["judged_on_utc"], key
        previous = entry.get("judge_previous", [])
        if previous:
            rejudged += 1
            assert entry.get("judge_rejudged_on"), key
        for item in previous:
            assert ("judged_on" in item) != ("adjudicated_on" in item), key
            if "judged_on" in item:
                assert item["judged_on"] >= released(item["judge_model"]), key
                assert item["judged_on"] <= entry["judge_rejudged_on"], key
    # 54 in release 20260929. The 2026-09-30 restatements gave four more
    # entries their first judge_previous item: 008 state refundable credits,
    # 078 and 117 federal income tax, and 100 federal refundable credits (58
    # in release 20261006). Release 20261010 drops 14 of them with the
    # decisions on the records its engine upgrade regenerated, and its
    # restatements of the cases Claude Haiku 5.5 re-opened gave 12 more
    # theirs: 56. Release 20261013 drops the decisions on the nine records its
    # engine upgrade regenerated and restates those on the cases Muse Wonder
    # re-opened: 57. Release 20261027's restatements on the cases GPT-6.1
    # Release 20261027's restatements on the cases GPT-6.1
    # Terra re-opened give one more its first: the 2026-10-14 triage decision
    # on 064 Wisconsin income tax (58). Release 20261203's restatements give
    # release 20261111's four decisions their first judge_previous item (62).
    # Release 20261206's restatements give release 20261203's two triage
    # decisions their first judge_previous item (64).
    # Release 20261220's restatements across the cases Gemini Helium and the
    # 2.239.12 upgrade re-opened give 23 more entries their first
    # judge_previous item (87).
    if release == "20261220":
        assert rejudged == 87


def _write_case(root: Path, case: str, verdict: dict, meta: dict) -> None:
    import hashlib

    directory = root / case
    directory.mkdir(parents=True)
    blob = json.dumps(verdict).encode()
    (directory / "verdict.json").write_bytes(blob)
    meta = {**meta, "verdict_sha256": hashlib.sha256(blob).hexdigest()}
    (directory / "verdict.meta.json").write_text(json.dumps(meta))


def test_judge_dates_come_from_bound_verdict_sidecars(tmp_path):
    """scripts/date_adds0928_judge_verdicts.py dates the current verdict and a
    matching previous verdict from their sidecars, and renames a previous date
    it cannot bind to a verdict adjudicated_on."""
    import sys

    sys.path.insert(0, str(ROOT / "scripts"))
    from date_adds0928_judge_verdicts import date_entries

    current, previous = tmp_path / "current", tmp_path / "previous"
    classes = {"case_failure_source": "llm_error", "case_failure_subtype": "x"}
    opus55 = {"judge_model_requested": "claude-opus-5-5"}
    for n in ("1", "2"):
        _write_case(
            current,
            f"us__scenario_00{n}__snap",
            classes,
            {**opus55, "judged_at_utc": "2026-09-29T01:49:57+00:00"},
        )
    _write_case(
        previous,
        "us__scenario_001__snap",
        classes,
        {**opus55, "judged_at_utc": "2026-09-23T00:27:09+00:00"},
    )
    # The second case's previous verdict has another class than the record.
    _write_case(
        previous,
        "us__scenario_002__snap",
        {**classes, "case_failure_subtype": "y"},
        {**opus55, "judged_at_utc": "2026-09-23T00:27:09+00:00"},
    )

    def entry(n: str) -> dict:
        return {
            "country": "us",
            "scenario_id": f"scenario_00{n}",
            "variable": "snap",
            "judge_model": "claude-opus-5-5",
            "judge_failure_source": "llm_error",
            "judge_failure_subtype": "x",
            "judged_on_utc": "2026-09-23",
            "judge_rejudged_on": "2026-09-28",
            "judge_previous": [
                {
                    "judge_model": "claude-opus-5-5",
                    "judge_failure_source": "llm_error",
                    "judge_failure_subtype": "x",
                    "judged_on": "2026-09-05",
                }
            ],
        }

    entries = [entry("1"), entry("2")]
    changes = date_entries(entries, current, previous)
    for record in entries:
        assert record["judge_rejudged_on"] == record["judged_on_utc"] == "2026-09-29"
    assert entries[0]["judge_previous"][0]["judged_on"] == "2026-09-23"
    assert entries[1]["judge_previous"][0] == {
        "judge_model": "claude-opus-5-5",
        "judge_failure_source": "llm_error",
        "judge_failure_subtype": "x",
        "adjudicated_on": "2026-09-05",
    }
    assert len(changes) == 6
    # Idempotent: a second pass changes nothing.
    assert date_entries(entries, current, previous) == []


# --- The verdicts the record's dates and flags name ---------------------------

VERIFICATION = ROOT / "reference_audit" / "2026-09-28" / "verification"
VERIFICATION_1218 = (
    ROOT / "reference_audit" / "2026-12-18-engine-upgrade" / "verification"
)


def _judge_evidence() -> dict:
    """The verdicts scripts/date_adds0928_judge_verdicts.py bound the record's
    dates to, committed beside the upgrade (verification/judge_verdicts.json),
    as each later release brought it up to date (release 20261006's driver,
    scripts/date_haiku55_judge_verdicts.py)."""
    return json.loads((VERIFICATION / "judge_verdicts.json").read_text())


def _judge_evidence_1218() -> dict:
    """Cumulative judge verdict evidence through release 20261219."""
    return json.loads((VERIFICATION_1218 / "judge_verdicts.json").read_text())


@cache
def _judge_evidence_at(commit: str) -> dict:
    """verification/judge_verdicts.json as a release commit holds it."""
    shown = subprocess.run(
        [
            "git",
            "-C",
            str(ROOT),
            "show",
            f"{commit}:reference_audit/2026-09-28/verification/judge_verdicts.json",
        ],
        capture_output=True,
        text=True,
    )
    assert shown.returncode == 0, (
        f"the evidence at {commit[:12]} needs git history; fetch full history. "
        + shown.stderr
    )
    return json.loads(shown.stdout)


def _case(entry: dict) -> str:
    return f"{entry['country']}__{entry['scenario_id']}__{entry['variable']}"


def _wave_written_day(sentence: str, wave: str) -> str:
    """The day a later wave's date-convention sentence says its decisions
    were written. A wave of several decisions reads "The {wave} wave's
    decisions ... were written on {day} UTC"; a wave of one reads "The {wave}
    wave's decision ... was written on {day} UTC", the form the Claude Fable
    5.2 release's driver (scripts/finish_fable52.py) writes for its one ruled
    record. The number of the noun must match the verb's."""
    if sentence.startswith(f"The {wave} wave's decisions"):
        verb = " were written on "
    else:
        assert sentence.startswith(f"The {wave} wave's decision "), sentence
        verb = " was written on "
    assert verb in sentence, sentence
    return sentence.rsplit(verb, 1)[1].removesuffix(" UTC")


RULED_WAVE_SENTENCE = (
    "The 2026-11-01 wave's decision follows Max's ruling of 2026-11-01 "
    "(21:06 UTC) and was written on 2026-11-10 UTC"
)
WAVE_SENTENCES = {
    "several": (
        "The 2026-10-06 wave's decisions follow Max's rulings of 2026-10-06 "
        "(17:11 UTC) and were written on 2026-10-09 UTC",
        "2026-10-06",
        "2026-10-09",
    ),
    "one": (RULED_WAVE_SENTENCE, "2026-11-01", "2026-11-10"),
    "one with were": (
        RULED_WAVE_SENTENCE.replace(" was written", " were written"),
        "2026-11-01",
        None,
    ),
    "several with was": (
        RULED_WAVE_SENTENCE.replace("decision follows", "decisions follow"),
        "2026-11-01",
        None,
    ),
    "another wave": (RULED_WAVE_SENTENCE, "2026-10-14", None),
    "no written day": (
        RULED_WAVE_SENTENCE.split(" and was written")[0],
        "2026-11-01",
        None,
    ),
}


@pytest.mark.parametrize(
    "sentence, wave, day", WAVE_SENTENCES.values(), ids=WAVE_SENTENCES
)
def test_a_wave_sentence_states_its_written_day_in_either_number(sentence, wave, day):
    """A wave of one decision may say "decision ... was written"; a sentence
    whose noun and verb disagree in number, that names another wave or that
    states no written day is refused."""
    if day is None:
        with pytest.raises(AssertionError):
            _wave_written_day(sentence, wave)
    else:
        assert _wave_written_day(sentence, wave) == day


def test_each_judge_flag_is_the_flag_of_the_verdict_its_date_names(tmp_path):
    """A recorded verdict carries its bound verdict's judge, classes, UTC day
    and reference-suspect flag. A flag the dated verdict does not raise is
    kept only with judge_reference_suspect_source, and only for a case an
    earlier run of the 2026-09-22 wave flagged (flagged_sept22_wave.json).

    The evidence describes release 20260929's record, so this reads that
    record from its commit, and the evidence as release 20261006 committed
    it (a later wave that restates a decision in place gives its case new
    evidence); test_each_restatement_names_its_20260930_verdict checks what
    release 20260930 changed."""
    evidence = _judge_evidence_at(RELEASE_20261006_COMMIT)["cases"]
    wave_flags = set(
        json.loads((VERIFICATION / "flagged_sept22_wave.json").read_text())
    )
    entries = _entries_20260929(tmp_path)
    explained = 0
    for entry in entries:
        case, key = _case(entry), f"{entry['scenario_id']}:{entry['variable']}"
        current = evidence[case]["current"]
        assert (
            current["judge_model"],
            current["case_failure_source"],
            current["case_failure_subtype"],
        ) == (
            entry["judge_model"],
            entry["judge_failure_source"],
            entry["judge_failure_subtype"],
        ), case
        day = current["judged_at_utc"][:10]
        for field in ("judged_on_utc", "judge_rejudged_on"):
            if field in entry:
                assert entry[field] == day, case
        assert "judged_on_utc" in entry or "judge_rejudged_on" in entry, case
        flag = bool(entry.get("judge_reference_suspect"))
        if flag != current["reference_suspect"]:
            assert flag and entry.get("judge_reference_suspect_source"), case
            assert key in wave_flags, case
            explained += 1
        else:
            assert "judge_reference_suspect_source" not in entry, case
        for item in entry.get("judge_previous", []):
            if "adjudicated_on" in item:
                continue
            previous = evidence[case]["previous"]
            assert (
                previous["judge_model"],
                previous["case_failure_source"],
                previous["case_failure_subtype"],
                previous["judged_at_utc"][:10],
            ) == (
                item["judge_model"],
                item["judge_failure_source"],
                item["judge_failure_subtype"],
                item["judged_on"],
            ), case
            item_flag = bool(item.get("judge_reference_suspect"))
            if item_flag != previous["reference_suspect"]:
                assert item_flag and item.get("judge_reference_suspect_source"), case
                assert key in wave_flags, case
                explained += 1
            else:
                assert "judge_reference_suspect_source" not in item, case
    # Flags kept from an earlier judge run: sixteen at the top level, and the
    # eight judge_previous items whose 2026-09-23 verdict does not flag the
    # reference (005 state, 028, 030, 042 federal, 051, 064 federal, 109, 112).
    assert explained == 24


def test_each_restatement_names_its_20260930_verdict(tmp_path):
    """Release 20260930 changed the record only on decisions about cases
    GPT-6.1 Sol re-opened, and each such entry names that case's 2026-09-30
    verdict (docs/gpt61sol/judge_verdicts_20260930.json): its judge, classes
    and UTC day. Its judge_previous is release 20260929's, with 20260929's own
    verdict appended. A flag the new verdict does not raise is kept as release
    20260929 kept flags: with judge_reference_suspect_source, for a case an
    earlier 2026-09-22 run flagged.

    This reads release 20260930's record from its commit, and then checks that
    release 20261006's record keeps every one of those entries unchanged and
    adds only the 2026-10-05 wave's decisions."""
    evidence = json.loads(EVIDENCE_20260930.read_text())
    assert evidence["base_commit"] == RELEASE_20260929_COMMIT
    restated = evidence["cases"]
    wave_flags = set(
        json.loads((VERIFICATION / "flagged_sept22_wave.json").read_text())
    )
    base = {_case(e): e for e in _entries_20260929(tmp_path)}
    entries = _entries_20260930(tmp_path)
    assert {_case(e) for e in entries} == set(base)
    kept_flags = 0
    for entry in entries:
        case = _case(entry)
        before = base[case]
        if case not in restated:
            assert entry == before, case
            continue
        current = restated[case]
        assert (
            current["judge_model"],
            current["case_failure_source"],
            current["case_failure_subtype"],
            current["judged_at_utc"][:10],
        ) == (
            entry["judge_model"],
            entry["judge_failure_source"],
            entry["judge_failure_subtype"],
            entry["judge_rejudged_on"],
        ), case
        decision = {
            k: v
            for k, v in entry.items()
            if not k.startswith("judge") and k != "reasoning"
        }
        assert decision == {
            k: v
            for k, v in before.items()
            if not k.startswith("judge") and k != "reasoning"
        }, case
        history = entry["judge_previous"]
        assert history[:-1] == before.get("judge_previous", []), case
        assert (
            history[-1]["judge_model"],
            history[-1]["judge_failure_source"],
            history[-1]["judge_failure_subtype"],
            history[-1]["judged_on"],
        ) == (
            before["judge_model"],
            before["judge_failure_source"],
            before["judge_failure_subtype"],
            before.get("judge_rejudged_on") or before.get("judged_on_utc"),
        ), case
        flag = bool(entry.get("judge_reference_suspect"))
        if flag != current["reference_suspect"]:
            assert flag and entry.get("judge_reference_suspect_source"), case
            assert f"{entry['scenario_id']}:{entry['variable']}" in wave_flags, case
            kept_flags += 1
        else:
            assert "judge_reference_suspect_source" not in entry, case
    assert len(restated) == 54
    # Flags raised by an earlier 2026-09-22 run that the 2026-09-30 verdict
    # does not raise.
    assert kept_flags == 22
    # Release 20261006 leaves each of release 20260930's entries as it was and
    # appends the 2026-10-05 wave's eight decisions.
    committed = _entries_20261006(tmp_path)
    assert committed[: len(entries)] == entries
    added = committed[len(entries) :]
    assert len(added) == 8
    assert {e["adjudicated_on"] for e in added} == {"2026-10-05"}
    assert not {_case(e) for e in added} & set(base)


def test_each_decision_records_the_verdict_it_reviewed_by_its_wave_release():
    """adjudicated_on names the audit wave (date_conventions). A committed
    wave's decisions were written up to the day its release was committed; a
    wave whose release has no commit yet records the day its adjudications
    were written (release 20261027 adds no wave and commits release
    20261014's; the Claude Fable 5.2 release adds the 2026-11-01 wave, d2180's
    one decision, and a triage wave when its spec lists triage decisions,
    which the next release commits). So the verdict each decision
    reviewed -- adjudicated_verdict where a later
    wave replaced it, otherwise the earliest verdict the entry keeps -- is
    dated on or before that day, and a committed wave's decision reviewed the
    verdict its release published.

    Intended exceptions to "on or before adjudicated_on": 31 decisions of the
    2026-09-22 wave reviewed verdicts its own judge runs finished on
    2026-09-23 UTC, before its release was committed that day (46 in release
    20261006, of which release 20261010 drops 14 with the records its engine
    upgrade regenerated and moves scenario_051's to the 2026-10-06 wave, and
    release 20261013 drops those of the ten it regenerates); and five of the
    2026-10-06 wave's six decisions reviewed verdicts release 20261010's judge
    runs finished on 2026-10-08 and 2026-10-09 UTC, before they were written
    (scenario_051's, restated in place, reviewed an earlier verdict it
    keeps); and d2180's decision (2026-11-01) reviews the verdict the stage
    binds for its case, which postdates the ruling only when the Claude Fable
    5.2 release's judge step re-opened the case: its dating evidence
    (docs/fable52/judge_verdicts_*.json) then lists the case. A verdict
    carried from release 20261027 predates the wave. A triage decision is no
    exception: it reviews the verdict the dating evidence lists for its case,
    dated on or before its wave.

    The record is release 20261220's. A later one drops the decisions on the outputs
    it returns to scoring (test_this_trees_decisions_name_the_verdict_they_reviewed)."""
    record = json.loads(_record_text(release_20261220.COMMIT))
    evidence = _judge_evidence_1218()
    listed = json.loads(EVIDENCE_FABLE52.read_text())["cases"]
    listed_adds1125 = json.loads(EVIDENCE_ADDS1125.read_text())["cases"]
    driver = _fable52_driver()
    triage_wave = driver.decision_wave(_fable52_triage())
    triage_day = triage_wave.day if triage_wave else None
    fable_waves = [RULED_WAVE] + ([triage_day] if triage_day else [])
    adds1125_waves = [ADDS1125_TRIAGE_WAVE]
    gpt63astra_waves = [GPT63ASTRA_WAVE]
    ours: list[str] = []
    released, uncommitted = {}, []
    for wave, release in evidence["wave_releases"].items():
        if release["commit"] is None:
            # Not committed yet: the day the adjudications were written, and
            # no commit or pull request until the next release fills them.
            assert "committed_on" not in release and release["pull_request"] is None
            released[wave] = release["adjudications_written_on"]
            uncommitted.append(wave)
        else:
            assert "adjudications_written_on" not in release
            assert release["pull_request"] is not None, wave
            released[wave] = release["committed_on"]
        # A wave's decisions are written on or after the wave's own date.
        assert wave <= released[wave], wave
    waves = list(released)
    assert waves == sorted(waves)
    assert uncommitted == ours
    assert waves[
        -2
        - len(fable_waves)
        - len(adds1125_waves)
        - len(gpt63astra_waves)
        - len(ours) :
    ] == [
        UPGRADE_WAVE,
        TRIAGE_WAVE,
        *fable_waves,
        *adds1125_waves,
        *gpt63astra_waves,
        *ours,
    ]
    assert evidence["wave_releases"][TRIAGE_WAVE]["commit"] == RELEASE_20261014_COMMIT
    for wave in fable_waves:
        assert evidence["wave_releases"][wave]["commit"] == RELEASE_20261111_COMMIT
        assert evidence["wave_releases"][wave]["release"] == driver.RELEASE_TAG
    assert (
        evidence["wave_releases"][ADDS1125_TRIAGE_WAVE]["commit"]
        == RELEASE_20261203_COMMIT
    )
    assert (
        evidence["wave_releases"][ADDS1125_TRIAGE_WAVE]["release"]
        == "dashboard-data-20261203"
    )
    assert (
        evidence["wave_releases"][GPT63ASTRA_WAVE]["commit"] == RELEASE_20261219_COMMIT
    )
    assert (
        evidence["wave_releases"][GPT63ASTRA_WAVE]["release"]
        == "dashboard-data-20261219"
    )
    committed = [wave for wave in waves if wave not in uncommitted]
    assert len(committed) == 11
    # The record's decisions come from these waves; release 20261219 superseded
    # both of the 2026-10-14 triage decisions with 2026-12-18 ruled exclusions
    # and preserved each under previous_adjudication.
    assert {e["adjudicated_on"] for e in record["adjudications"]} == set(waves) - {
        TRIAGE_WAVE
    }
    superseded_triage = {
        _case(e)
        for e in record["adjudications"]
        if (e.get("previous_adjudication") or {}).get("adjudicated_on") == TRIAGE_WAVE
    }
    assert superseded_triage == TRIAGE_CASES
    # The record's date conventions name the waves and state the same days.
    assert (
        "adjudicated_on names the audit wave that made the decision "
        f"({', '.join(waves[:-1])} or {waves[-1]})."
    ) in record["date_conventions"]
    # The 2026-09-29 wave's reference sweep began on the wave's own date, on
    # or before the day its release was committed.
    timing = json.loads((VERIFICATION / "sweep_timing.json").read_text())
    sweep_day = timing["reference_sweep"]["first_output_at_utc"][:10]
    assert sweep_day == "2026-09-29" <= released["2026-09-29"]
    # Release 20260929 wrote this sentence for the first three waves.
    committed_days = (
        f"The {committed[0]}, {committed[1]} and {committed[2]} waves' decisions "
        "were written up to the day each wave's release was committed "
        f"({released[committed[0]]}, {released[committed[1]]} and "
        f"{released[committed[2]]}); the 2026-09-29 wave's reference sweep "
        f"began on {sweep_day} UTC, before its decisions were written. "
    )
    assert record["date_conventions"].count(committed_days) == 1
    # One sentence per later wave follows, in order, giving the day its
    # decisions were written: for release 20261006's wave, on or before the
    # day that release was committed; for this release's waves, the day the
    # evidence records. How each describes Max's rulings is pinned by its
    # release's driver tests, not here, so the tests cannot require
    # different texts.
    rest = record["date_conventions"].split(committed_days, 1)[1]
    for wave in waves[3:]:
        sentence, rest = rest.split(". ", 1)
        written = _wave_written_day(sentence, wave)
        if wave in uncommitted:
            assert written == released[wave], sentence
        else:
            assert wave <= written <= released[wave], sentence
    later_than_wave = later_than_own_wave = later_than_ruling = 0
    for entry in record["adjudications"]:
        case, wave = _case(entry), entry["adjudicated_on"]
        kept = [
            (
                entry["judge_model"],
                entry["judge_failure_source"],
                entry["judge_failure_subtype"],
                entry.get("judge_rejudged_on") or entry["judged_on_utc"],
            )
        ] + [
            (
                item["judge_model"],
                item["judge_failure_source"],
                item["judge_failure_subtype"],
                item["judged_on"],
            )
            for item in entry.get("judge_previous", [])
            if "judged_on" in item
        ]
        reviewed = entry.get("adjudicated_verdict")
        if reviewed is None:
            day = min(verdict[3] for verdict in kept)
        else:
            day = reviewed["judged_on"]
        assert day <= released[wave], case
        if wave == triage_day:
            # The verdict the dating evidence lists for the case, which the
            # chain below holds on or before the triage wave.
            assert day == listed[case]["judged_at_utc"][:10], case
        elif wave == ADDS1125_TRIAGE_WAVE:
            assert day == listed_adds1125[case]["judged_at_utc"][:10], case
        if day > wave and wave == "2026-10-06":
            # Release 20261010's judge runs (2026-10-08 and 2026-10-09 UTC)
            # re-judged the cases its 2026-10-06 rulings decide, before those
            # decisions were written (checked above).
            assert day in ("2026-10-08", "2026-10-09"), case
            later_than_own_wave += 1
        elif day > wave and wave == RULED_WAVE:
            # d2180's decision names the verdict the Claude Fable 5.2 release's
            # judge step wrote on re-opening its case, after the ruling and no
            # later than its wave's written day (checked above).
            assert case == RULED_CASE and case in listed, case
            assert day == listed[case]["judged_at_utc"][:10], case
            later_than_ruling += 1
        elif day > wave:
            assert (wave, day) == ("2026-09-22", "2026-09-23"), case
            later_than_wave += 1
        published = evidence["cases"][case].get("published")
        # A committed wave's release published the verdict each of its
        # decisions reviewed; this release's own waves have published nothing.
        assert (published is None) == (wave in uncommitted), case
        if published is None:
            assert reviewed is None, case
            continue
        published_verdict = (
            published["judge_model"],
            published["case_failure_source"],
            published["case_failure_subtype"],
        )
        if published_verdict in {verdict[:3] for verdict in kept}:
            assert reviewed is None, case
        else:
            assert reviewed is not None, case
            assert (
                reviewed["judge_model"],
                reviewed["judge_failure_source"],
                reviewed["judge_failure_subtype"],
                reviewed["judged_on"],
            ) == (*published_verdict, published["judged_on_utc"]), case
            assert published["release"] in reviewed["recorded_in"], case
    # 31 in release 20261010; eight of the nine decisions release 20261013
    # drops with the records its engine upgrade regenerated were among them (23);
    # release 20261219 superseded three scored 2026-09-22 decisions with
    # 2026-12-18 ruled exclusions (20).
    assert later_than_wave == 20
    assert later_than_own_wave == 5
    # One when the judge step re-opened d2180's case, none when the stage
    # carries release 20261027's verdict for it.
    assert later_than_ruling == int(RULED_CASE in listed)


def _named(item: dict, day: str) -> tuple[str, str, str, str]:
    """The verdict that a decision's record names: judge, classes and UTC day."""
    judge, source, subtype = (
        item[f"judge_{name}"] for name in ("model", "failure_source", "failure_subtype")
    )
    return judge, source, subtype, day


def _evidenced(verdict: dict) -> tuple[str, str, str, str]:
    """The same of a verdict that the dating evidence read from its files."""
    return (
        verdict["judge_model"],
        verdict["case_failure_source"],
        verdict["case_failure_subtype"],
        verdict["judged_at_utc"][:10],
    )


def _verdicts(case: str, evidence: dict, restated: list[dict]) -> list[dict]:
    """The verdicts on ``case`` that the evidence and the releases' lists have, the
    latest last."""
    found = evidence["cases"].get(case, {})
    verdicts = [found[at] for at in ("current", "previous") if at in found]
    verdicts += [
        listed["cases"][case] for listed in restated if case in listed["cases"]
    ]
    return sorted(verdicts, key=lambda verdict: verdict["judged_at_utc"])


def _decision_problems(
    record: dict, evidence: dict | None, last: dict, restated: list[dict]
) -> list[str]:
    """Where ``record``'s decisions depart from the dating evidence.

    ``evidence`` is the release's own cumulative file. It may be missing only if the
    release adds no wave and fills none that the last release left without its commit;
    then ``last``, the last release's file, stands for it. What ``last`` says was
    published stays. ``restated`` are the releases' lists of the verdicts of re-opened
    decisions (docs/*/judge_verdicts_*.json).

    A published wave's decision reviewed the verdict that its release published: the
    record keeps that one, by judge, classes and day, or names it under
    adjudicated_verdict. A new wave's decision names the case's present verdict. Every
    decision's own verdict is the latest that the evidence has for its case, whichever
    release judged that last: the cumulative file's or a list's."""
    waves = {entry["adjudicated_on"] for entry in record["adjudications"]}
    added = waves - last["wave_releases"].keys()
    unfilled = {
        wave for wave, x in last["wave_releases"].items() if x["commit"] is None
    }
    if evidence is None:
        if added or unfilled:
            return [f"no evidence of the waves {sorted(added | unfilled)}"]
        evidence = last
    releases, cases = evidence["wave_releases"], evidence["cases"]
    problems = [
        f"{wave}: another release than was published"
        for wave, release in last["wave_releases"].items()
        if wave not in unfilled and releases.get(wave) != release
    ]
    new = {wave for wave in added if releases.get(wave, {}).get("commit", "") is None}
    decided_anew = {
        _case(entry)
        for entry in record["adjudications"]
        if entry["adjudicated_on"] in new
    }
    problems += [
        f"{case}: another verdict than was published"
        for case, found in last["cases"].items()
        if "published" in found
        and case not in decided_anew
        and cases.get(case, {}).get("published") != found["published"]
    ]
    for entry in record["adjudications"]:
        case, wave = _case(entry), entry["adjudicated_on"]
        if wave not in releases:
            problems.append(f"{case}: no evidence of its wave, {wave}")
            continue
        found = cases.get(case, {})
        own = _named(entry, entry.get("judge_rejudged_on") or entry["judged_on_utc"])
        verdicts = _verdicts(case, evidence, restated)
        dated = set(map(_evidenced, verdicts))
        if not verdicts or own != _evidenced(verdicts[-1]):
            problems.append(f"{case}: its verdict isn't the evidence's latest")
        reviewed, published = entry.get("adjudicated_verdict"), found.get("published")
        if wave in new:
            if reviewed or published or "current" not in found:
                problems.append(f"{case}: a new decision with a published verdict")
            elif own != _evidenced(found["current"]):
                problems.append(f"{case}: a new decision on another verdict")
            continue
        if published is None:
            problems.append(f"{case}: no published verdict")
            continue
        kept = [own] + [
            _named(item, item["judged_on"])
            for item in entry.get("judge_previous", [])
            if "judged_on" in item
        ]
        classes = (
            published["judge_model"],
            published["case_failure_source"],
            published["case_failure_subtype"],
        )
        fits = [verdict for verdict in kept if verdict[:3] == classes]
        if reviewed:
            if fits:
                problems.append(f"{case}: it keeps the verdict that it says it lost")
            fits = [_named(reviewed, reviewed["judged_on"])]
        else:
            fits = [verdict for verdict in fits if verdict in dated]
        day = published["judged_on_utc"]
        if not any(x[:3] == classes and day in (None, x[3]) for x in fits):
            problems.append(f"{case}: it reviewed another verdict than was published")
    return problems


LAST_EVIDENCE = (
    "reference_audit/2026-12-18-engine-upgrade/verification/judge_verdicts.json"
)


def _restated_verdicts(until: str = "~") -> list[dict]:
    """The releases' lists of re-opened decisions' verdicts, up to release ``until``."""
    paths = (ROOT / "docs").glob("*/judge_verdicts_*.json")
    listed = [json.loads(path.read_text()) for path in sorted(paths)]
    return [one for one in listed if one["release"] <= until]


def test_this_trees_decisions_name_the_verdict_they_reviewed():
    """Each decision names the verdict that the evidence has, by judge, classes and
    day (_decision_problems), and none is later than the day its wave was written or
    committed. A release that adds a wave or fills one brings its evidence."""
    from policybench.paper_results import PaperResults

    path = ROOT / PaperResults().engine_upgrade_audit_dir
    path /= "verification/judge_verdicts.json"
    last = release_20261220.loaded(LAST_EVIDENCE)
    evidence = json.loads(path.read_text()) if path.is_file() else None
    record = json.loads((ANNOTATIONS / "us_adjudications.json").read_text())
    assert _decision_problems(record, evidence, last, _restated_verdicts()) == []
    evidence = evidence or last
    waves = evidence["wave_releases"]
    names = [*waves]
    assert names == sorted(names)
    assert f"({', '.join(names[:-1])} or {names[-1]})." in record["date_conventions"]
    for entry in record["adjudications"]:
        case, wave = _case(entry), waves[entry["adjudicated_on"]]
        new = wave["commit"] is None
        written = wave["adjudications_written_on" if new else "committed_on"]
        assert entry["adjudicated_on"] <= written, case
        kept = [entry.get("judge_rejudged_on") or entry["judged_on_utc"]]
        kept += [
            item["judged_on"]
            for item in entry.get("judge_previous", [])
            if "judged_on" in item
        ]
        reviewed = entry.get("adjudicated_verdict")
        assert (reviewed["judged_on"] if reviewed else min(kept)) <= written, case
        # A decision that this release makes was in no earlier one.
        assert (evidence["cases"][case].get("published") is None) == new, case


MOCK_WAVE = "2030-01-02"
_ON_TWO = ("published", "new")


def _MOCK_decisions() -> tuple[dict, dict, dict, dict[str, dict]]:
    """MOCK: release 20261220's record with one decision more, on a case of its own in
    a new wave, and evidence that fits. The two decisions that the faults go to: a
    published one whose publication has a day, and the new one."""
    record = copy.deepcopy(
        release_20261220.loaded(f"{release_20261220.ANNOTATIONS}/us_adjudications.json")
    )
    last = copy.deepcopy(release_20261220.loaded(LAST_EVIDENCE))
    old = next(
        entry
        for entry in record["adjudications"]
        if last["cases"][_case(entry)]["published"]["judged_on_utc"]
        and not entry.get("adjudicated_verdict")
        and not entry.get("judge_previous")
    )
    new = {
        **copy.deepcopy(old),
        "scenario_id": "scenario_MOCK",
        "adjudicated_on": MOCK_WAVE,
        "judged_on_utc": MOCK_WAVE,
    }
    new.pop("judge_rejudged_on", None)
    record["adjudications"].append(new)
    evidence = copy.deepcopy(last)
    evidence["wave_releases"][MOCK_WAVE] = {"commit": None, "release": "MOCK"}
    evidence["cases"][_case(new)] = {
        "current": {
            "judge_model": new["judge_model"],
            "case_failure_source": new["judge_failure_source"],
            "case_failure_subtype": new["judge_failure_subtype"],
            "judged_at_utc": f"{MOCK_WAVE}T03:04:05+00:00",
        }
    }
    return record, evidence, last, {"published": old, "new": new}


def test_a_new_wave_with_its_evidence_has_no_problem():
    record, evidence, last, _ = _MOCK_decisions()
    restated = _restated_verdicts("dashboard-data-20261220")
    assert _decision_problems(record, evidence, last, restated) == []
    # Without that decision the last release's evidence is enough.
    del record["adjudications"][-1]
    assert _decision_problems(record, None, last, restated) == []


def test_a_wave_that_is_added_or_filled_needs_its_evidence():
    record, _, last, _ = _MOCK_decisions()
    restated = _restated_verdicts("dashboard-data-20261220")
    assert _decision_problems(record, None, last, restated) == [
        f"no evidence of the waves ['{MOCK_WAVE}']"
    ]
    del record["adjudications"][-1]
    last["wave_releases"]["2026-12-18"]["commit"] = None
    assert _decision_problems(record, None, last, restated) == [
        "no evidence of the waves ['2026-12-18']"
    ]


@pytest.mark.parametrize("which", _ON_TWO)
@pytest.mark.parametrize(
    "field",
    ["judge_model", "judge_failure_source", "judge_failure_subtype", "judged_on_utc"],
)
def test_a_decision_that_names_another_verdict_is_a_problem(which, field):
    """MOCK: a judge, a class or a day changed in the record, and then in the evidence
    alone. The evidence's change is made in the last release's too, so that it isn't
    only the change of what was published that tells."""
    restated = _restated_verdicts("dashboard-data-20261220")
    record, evidence, last, entries = _MOCK_decisions()
    entry = entries[which]
    entry[field] = "2030-01-03" if field == "judged_on_utc" else "MOCK"
    entry.pop("judge_rejudged_on", None)
    assert any(
        said.startswith(_case(entry))
        for said in _decision_problems(record, evidence, last, restated)
    )
    record, evidence, last, entries = _MOCK_decisions()
    case, at = _case(entries[which]), "published" if which == "published" else "current"
    field = field.replace("judge_failure", "case_failure")
    if which == "new" and field == "judged_on_utc":
        field = "judged_at_utc"
    for found in (evidence, last) if which == "published" else (evidence,):
        found["cases"][case][at][field] = "2030-01-03T00:00"
    problems = _decision_problems(record, evidence, last, restated)
    assert problems and all(said.startswith(case) for said in problems)


def test_a_decision_on_a_verdict_that_was_replaced_is_a_problem():
    """MOCK: it names a verdict that the evidence has, and not the present one."""
    record, evidence, last, entries = _MOCK_decisions()
    restated = _restated_verdicts("dashboard-data-20261220")
    case = _case(entries["new"])
    found = evidence["cases"][case]
    found["previous"] = found["current"]
    found["current"] = {**found["previous"], "judged_at_utc": "2030-01-03T00:00"}
    problems = _decision_problems(record, evidence, last, restated)
    assert problems == [
        f"{case}: its verdict isn't the evidence's latest",
        f"{case}: a new decision on another verdict",
    ]


@pytest.mark.parametrize("later", [False, True], ids=["", "a later release"])
@pytest.mark.parametrize("dated", [True, False], ids=["an older one", "an undated one"])
def test_a_published_decision_names_its_cases_present_verdict(dated, later):
    """MOCK: a decision on a case that was judged again later. The verdict it reviewed
    stays, and the present one becomes the one before it or one that nothing dates. A
    later release that lists another case alone changes nothing."""
    record, evidence, last, entries = _MOCK_decisions()
    restated = _restated_verdicts("dashboard-data-20261220")
    newest = max(restated, key=lambda listed: listed["release"])["cases"]
    if later:
        other = evidence["cases"][_case(entries["new"])]["current"]
        cases = {_case(entries["new"]): other}
        restated.append({"release": "dashboard-data-20300102", "cases": cases})
    says = "{}: its verdict isn't the evidence's latest"
    alone = set()
    for entry in record["adjudications"]:
        case, held = _case(entry), dict(entry)
        before = [x for x in entry.get("judge_previous", []) if "judged_on" in x]
        if not before:
            continue
        for name in ("model", "failure_source", "failure_subtype"):
            entry[f"judge_{name}"] = before[-1][f"judge_{name}"] if dated else "MOCK"
        entry["judged_on_utc"] = entry["judge_rejudged_on"] = before[-1]["judged_on"]
        now = _named(entry, entry["judged_on_utc"])
        problems = _decision_problems(record, evidence, last, restated)
        entry.clear()
        entry.update(held)
        if now == _evidenced(_verdicts(case, evidence, restated)[-1]):
            continue
        assert says.format(case) in problems
        if len(problems) == 1:
            alone.add(case in newest)
    # In some cases nothing else tells, whether the last release judged them or not.
    assert alone == {True, False}


@pytest.mark.parametrize(
    ("change", "says"),
    [
        (
            lambda evidence, case: evidence["cases"][case].pop("published"),
            "another verdict than was published",
        ),
        (
            lambda evidence, case: evidence["wave_releases"]["2026-12-18"].update(
                commit="MOCK"
            ),
            "2026-12-18: another release than was published",
        ),
        (
            lambda evidence, case: evidence["wave_releases"].pop(MOCK_WAVE),
            "no evidence of its wave, 2030-01-02",
        ),
    ],
)
def test_the_evidence_keeps_what_was_published(change, says):
    record, evidence, last, entries = _MOCK_decisions()
    change(evidence, _case(entries["published"]))
    restated = _restated_verdicts("dashboard-data-20261220")
    problems = _decision_problems(record, evidence, last, restated)
    assert any(says in said for said in problems), problems


def test_published_verdicts_in_the_evidence_match_each_wave_release():
    """Differential check of the evidence against git: the judge verdict each
    earlier wave's release published for each decision."""
    import subprocess

    evidence = _judge_evidence()
    record_path = f"annotations/{RUN_LABEL}/us_adjudications.json"
    published = {}
    for wave, release in evidence["wave_releases"].items():
        if release["commit"] is None:
            continue
        shown = subprocess.run(
            ["git", "-C", str(ROOT), "show", f"{release['commit']}:{record_path}"],
            capture_output=True,
        )
        if shown.returncode != 0:
            pytest.skip(f"git history unavailable: {release['commit'][:10]}")
        for entry in json.loads(shown.stdout)["adjudications"]:
            if entry["adjudicated_on"] == wave:
                published[_case(entry)] = (release["release"], entry)
    # A decision a later, uncommitted wave restated in place (scenario_051's
    # Louisiana output, 2026-10-06) is now that wave's: its evidence names
    # the verdict the new decision reviewed, which no release has published.
    record = {
        _case(e): e for e in load_adjudications(ANNOTATIONS / "us_adjudications.json")
    }
    uncommitted = {
        wave for wave, r in evidence["wave_releases"].items() if r["commit"] is None
    }
    restated = {
        case
        for case in published
        if case in record and record[case]["adjudicated_on"] in uncommitted
    }
    # The Claude Fable 5.2 release's waves (2026-11-01 and 2026-11-11) are
    # uncommitted. scenario_039's federal income tax and scenario_100's
    # Montana state refundable credits had 2026-09-22 engine-defect
    # decisions, published in release 20260922, which release 20261010
    # (scenario_039) and release 20261013 (scenario_100) dropped when their
    # engine upgrades regenerated the references; the 2026-11-11 triage wave
    # decides both cases anew, so their evidence names the verdicts the new
    # decisions reviewed. scenario_064 Wisconsin income tax had a 2026-09-22
    # engine-defect decision, published in release 20260922, which release
    # 20261013 dropped when its engine upgrade regenerated the reference;
    # release 20261014's triage wave decided the case anew, and that release
    # published it, so its evidence is compared with release 20261014's
    # publication. scenario_051's decision, which release 20261010's
    # 2026-10-06 wave restated in place, is compared with that release's
    # publication.
    # Release 20261111 committed its 2026-11-01 and 2026-11-11 waves (#260).
    # Release 20261203's 2026-12-03 triage wave decides two cases with no prior
    # published adjudication, so no published case is restated uncommitted.
    assert restated == set()
    wisconsin = "us__scenario_064__state_income_tax_before_refundable_credits"
    assert published[wisconsin][0] == "dashboard-data-20261014"
    louisiana = "us__scenario_051__state_income_tax_before_refundable_credits"
    assert published[louisiana][0] == "dashboard-data-20261010"
    compared = 0
    for case, found in evidence["cases"].items():
        if "published" not in found:
            assert case not in published or case in restated, case
            continue
        release, entry = published[case]
        assert found["published"] == {
            "release": release,
            "commit": next(
                r["commit"]
                for r in evidence["wave_releases"].values()
                if r["release"] == release
            ),
            "judge_model": entry["judge_model"],
            "case_failure_source": entry["judge_failure_source"],
            "case_failure_subtype": entry["judge_failure_subtype"],
            "judged_on_utc": entry.get("judged_on_utc"),
        }, case
        compared += 1
    assert compared == len(published) - len(restated)


def _script():
    import sys

    sys.path.insert(0, str(ROOT / "scripts"))
    import date_adds0928_judge_verdicts

    return date_adds0928_judge_verdicts


def test_a_previous_flag_its_dated_verdict_lacks_names_the_run_that_raised_it(
    tmp_path,
):
    """date_entries binds a judge_previous item to its verdict by judge and
    classes, and then compares the flag: a flag the bound verdict does not
    raise is kept with judge_reference_suspect_source when an earlier run of
    the wave flagged the case, and stops the script otherwise."""
    script = _script()
    current, previous = tmp_path / "current", tmp_path / "previous"
    classes = {"case_failure_source": "llm_error", "case_failure_subtype": "x"}
    opus55 = {"judge_model_requested": "claude-opus-5-5"}
    case = "us__scenario_001__snap"
    _write_case(
        current, case, classes, {**opus55, "judged_at_utc": "2026-09-29T01:49:57Z"}
    )
    _write_case(
        previous,
        case,
        {**classes, "reference_suspect": False},
        {**opus55, "judged_at_utc": "2026-09-23T12:00:01Z"},
    )

    def entry() -> dict:
        return {
            "country": "us",
            "scenario_id": "scenario_001",
            "variable": "snap",
            "judge_model": "claude-opus-5-5",
            "judge_failure_source": "llm_error",
            "judge_failure_subtype": "x",
            "judge_rejudged_on": "2026-09-28",
            "judge_previous": [
                {
                    "judge_model": "claude-opus-5-5",
                    "judge_failure_source": "llm_error",
                    "judge_failure_subtype": "x",
                    "judge_reference_suspect": True,
                    "judged_on": "2026-09-22",
                }
            ],
        }

    with pytest.raises(SystemExit, match="no earlier run raised it"):
        script.date_entries([entry()], current, previous)
    entries = [entry()]
    evidence: dict = {}
    script.date_entries(
        entries, current, previous, frozenset({"scenario_001:snap"}), evidence
    )
    (item,) = entries[0]["judge_previous"]
    assert item["judged_on"] == "2026-09-23"
    assert item["judge_reference_suspect"] is True
    assert item["judge_reference_suspect_source"] == script.ITEM_FLAG_SOURCE
    assert evidence[case]["previous"]["reference_suspect"] is False
    assert (
        script.date_entries(
            entries, current, previous, frozenset({"scenario_001:snap"})
        )
        == []
    )


from hypothesis import given, settings  # noqa: E402
from hypothesis import strategies as st  # noqa: E402

_CLASSES = st.sampled_from(["x", "y"])
_DAYS = st.sampled_from(["2026-09-05", "2026-09-22", "2026-09-23", "2026-09-29"])


@st.composite
def _judged_cases(draw):
    """Entries with a bound current verdict, and for some a previous verdict
    that may or may not carry the recorded classes and flag."""
    cases = []
    for n in range(draw(st.integers(1, 4))):
        subtype = draw(_CLASSES)
        rejudged = draw(st.booleans())
        case = {
            "n": n,
            "subtype": subtype,
            "current_day": draw(_DAYS),
            "rejudged": rejudged,
            "previous": None,
            # The top-level flag, the current verdict's flag, and whether the
            # entry names an earlier run as the flag's source.
            "top_flag": draw(st.booleans()),
            "verdict_flag": draw(st.booleans()),
            "top_source": draw(st.booleans()),
        }
        if rejudged:
            case["previous"] = {
                "exists": draw(st.booleans()),
                "subtype": draw(_CLASSES),
                "recorded_subtype": draw(_CLASSES),
                "day": draw(_DAYS),
                "flag": draw(st.booleans()),
                "recorded_flag": draw(st.booleans()),
                "stale_day": draw(_DAYS),
            }
        cases.append(case)
    return cases


@settings(max_examples=60, deadline=None)
@given(cases=_judged_cases(), in_wave=st.booleans())
def test_date_entries_properties(tmp_path_factory, cases, in_wave):
    """For any record: every judge_previous item ends with exactly one of
    judged_on and adjudicated_on; it keeps judged_on exactly when a bound
    previous verdict carries its judge and classes, and then takes that
    verdict's UTC day; a flag mismatch, at the top level or on a dated
    judge_previous item, is either explained (the recorded flag is set, the
    entry names its source, and an earlier run of the wave flagged the case)
    or stops the script; a source survives exactly where it explains a
    mismatch; the change lines count the fields that changed; and a second
    pass changes nothing."""
    script = _script()
    root = tmp_path_factory.mktemp("cases")
    current, previous = root / "current", root / "previous"
    entries, wave = [], set()
    for case in cases:
        sid = f"scenario_{case['n']:03d}"
        name = f"us__{sid}__snap"
        if in_wave:
            wave.add(f"{sid}:snap")
        _write_case(
            current,
            name,
            {
                "case_failure_source": "llm_error",
                "case_failure_subtype": case["subtype"],
                "reference_suspect": case["verdict_flag"],
            },
            {
                "judge_model_requested": "claude-opus-5-5",
                "judged_at_utc": f"{case['current_day']}T12:00:00Z",
            },
        )
        entry = {
            "country": "us",
            "scenario_id": sid,
            "variable": "snap",
            "judge_model": "claude-opus-5-5",
            "judge_failure_source": "llm_error",
            "judge_failure_subtype": case["subtype"],
            "judge_reference_suspect": case["top_flag"],
        }
        if case["top_source"]:
            entry["judge_reference_suspect_source"] = script.FLAG_SOURCE_EARLIER_RUN
        prior = case["previous"]
        if prior is not None:
            if prior["exists"]:
                _write_case(
                    previous,
                    name,
                    {
                        "case_failure_source": "llm_error",
                        "case_failure_subtype": prior["subtype"],
                        "reference_suspect": prior["flag"],
                    },
                    {
                        "judge_model_requested": "claude-opus-5-5",
                        "judged_at_utc": f"{prior['day']}T12:00:00Z",
                    },
                )
            entry["judge_rejudged_on"] = "2026-09-28"
            entry["judge_previous"] = [
                {
                    "judge_model": "claude-opus-5-5",
                    "judge_failure_source": "llm_error",
                    "judge_failure_subtype": prior["recorded_subtype"],
                    "judge_reference_suspect": prior["recorded_flag"],
                    "judged_on": prior["stale_day"],
                }
            ]
        entries.append(entry)

    def bound(prior) -> bool:
        return prior["exists"] and prior["subtype"] == prior["recorded_subtype"]

    def top_mismatch(case) -> bool:
        return case["top_flag"] != case["verdict_flag"]

    unexplained_top = any(
        top_mismatch(case) and not (case["top_flag"] and case["top_source"] and in_wave)
        for case in cases
    )
    unexplained_previous = any(
        case["previous"] is not None
        and bound(case["previous"])
        and case["previous"]["recorded_flag"] != case["previous"]["flag"]
        and not (case["previous"]["recorded_flag"] and in_wave)
        for case in cases
    )
    unexplained = unexplained_top or unexplained_previous
    if unexplained:
        with pytest.raises(SystemExit):
            script.date_entries(entries, current, previous, frozenset(wave))
        return
    changes = script.date_entries(entries, current, previous, frozenset(wave))
    for case, entry in zip(cases, entries):
        day = case["current_day"]
        prior = case["previous"]
        # The top-level flag never changes; its source stays exactly where it
        # explains a flag the current verdict does not raise.
        assert entry["judge_reference_suspect"] is case["top_flag"]
        assert ("judge_reference_suspect_source" in entry) == top_mismatch(case)
        if prior is None:
            assert entry["judged_on_utc"] == day
            assert "judge_previous" not in entry
            continue
        assert entry["judge_rejudged_on"] == day
        (item,) = entry["judge_previous"]
        assert ("judged_on" in item) != ("adjudicated_on" in item)
        if bound(prior):
            assert item["judged_on"] == prior["day"]
            mismatch = prior["recorded_flag"] != prior["flag"]
            assert ("judge_reference_suspect_source" in item) == mismatch
        else:
            assert item["adjudicated_on"] == prior["stale_day"]
            assert "judge_reference_suspect_source" not in item
    assert len(changes) == len(set(changes))
    assert script.date_entries(entries, current, previous, frozenset(wave)) == []


def test_each_restatement_names_its_20261010_verdict(tmp_path):
    """Release 20261010 changed release 20261006's record in three ways. Each
    decision on a case Claude Haiku 5.5 re-opened names that case's new
    verdict (docs/haiku55/judge_verdicts_20261010.json): its judge, classes
    and UTC day, with release 20261006's verdict appended to judge_previous
    when the new one replaces it. The decisions on records its engine upgrade
    regenerated are dropped (the #178 precedent). The 2026-10-06 and
    2026-10-10 waves' decisions are added, or restated in place where a ruled
    output already had a decision. Everything else is release 20261006's."""
    evidence = json.loads(EVIDENCE_20261010.read_text())
    assert evidence["base_commit"] == RELEASE_20261006_COMMIT
    verdicts = evidence["cases"]
    base = {_case(e): e for e in _entries_20261006(tmp_path)}
    # Release 20261010's record and sidecar, as its commit holds them.
    entries = {_case(e): e for e in _entries_at(RELEASE_20261010_COMMIT, tmp_path)}
    sidecar = json.loads(
        subprocess.run(
            [
                "git",
                "-C",
                str(ROOT),
                "show",
                f"{RELEASE_20261010_COMMIT}:paper/snapshot/20260501/runs/"
                f"{RUN_LABEL}/reference_outputs.csv.meta.json",
            ],
            capture_output=True,
            text=True,
            check=True,
        ).stdout
    )
    upgrade = [r for r in sidecar["revisions"] if r["kind"] == "engine_upgrade"][-1]
    assert upgrade["engine_version"] == "policyengine-us 2.38.6"
    regenerated = {
        f"us__{item['scenario_id']}__{item['variable']}"
        for item in upgrade["regenerated_exclusions"]
    }
    new_waves = {"2026-10-06", UPGRADE_WAVE}
    assert set(base) - set(entries) == regenerated & set(base)
    added = set(entries) - set(base)
    assert added and {entries[c]["adjudicated_on"] for c in added} <= new_waves
    moved = {
        c
        for c in set(base) & set(entries)
        if entries[c]["adjudicated_on"] != base[c]["adjudicated_on"]
    }
    assert {entries[c]["adjudicated_on"] for c in moved} <= new_waves
    replaced = 0
    for case in sorted(set(base) & set(entries)):
        before, entry = base[case], entries[case]
        if case not in verdicts:
            if case not in moved:
                assert entry == before, case
            continue
        current = verdicts[case]
        assert (
            entry["judge_model"],
            entry["judge_failure_source"],
            entry["judge_failure_subtype"],
            entry.get("judge_rejudged_on") or entry.get("judged_on_utc"),
        ) == (
            current["judge_model"],
            current["case_failure_source"],
            current["case_failure_subtype"],
            current["judged_at_utc"][:10],
        ), case
        assert _flag_agrees(entry, current["reference_suspect"]), case
        if case not in moved:
            decision = {
                k: v
                for k, v in entry.items()
                if not k.startswith("judge") and k != "reasoning"
            }
            assert decision == {
                k: v
                for k, v in before.items()
                if not k.startswith("judge") and k != "reasoning"
            }, case
        history = entry.get("judge_previous", [])
        assert history[:-1] == before.get("judge_previous", []), case
        assert (
            history[-1]["judge_model"],
            history[-1]["judge_failure_source"],
            history[-1]["judge_failure_subtype"],
        ) == (
            before["judge_model"],
            before["judge_failure_source"],
            before["judge_failure_subtype"],
        ), case
        replaced += 1
    # Every verdict the evidence lists belongs to a committed decision: the 49
    # restated ones, and the new waves' seven added decisions (56 verdicts).
    assert set(verdicts) <= set(entries)
    assert replaced == 49
    assert len(verdicts) == 56
    assert set(verdicts) - set(base) == added
    # The judge evidence release 20261010 committed names, for each of the
    # new waves' decisions, the verdict that decision carries (its "current"
    # verdict).
    judged = _judge_evidence_at(RELEASE_20261010_COMMIT)["cases"]
    for case, entry in entries.items():
        if entry["adjudicated_on"] not in new_waves:
            continue
        current = judged[case]["current"]
        assert "published" not in judged[case], case
        assert (
            entry["judge_model"],
            entry["judge_failure_source"],
            entry["judge_failure_subtype"],
            entry.get("judge_rejudged_on") or entry.get("judged_on_utc"),
        ) == (
            current["judge_model"],
            current["case_failure_source"],
            current["case_failure_subtype"],
            current["judged_at_utc"][:10],
        ), case
        assert current["verdict_sha256"] == verdicts[case]["verdict_sha256"], case
        assert _flag_agrees(entry, current["reference_suspect"]), case


def _flag_agrees(entry: dict, flagged_now: bool) -> bool:
    """A decision's reference flag is its verdict's, or set from an earlier
    run the verdict does not repeat, which judge_reference_suspect_source
    must say."""
    flagged = bool(entry.get("judge_reference_suspect"))
    if flagged == bool(flagged_now):
        return True
    return (
        flagged
        and not flagged_now
        and bool(entry.get("judge_reference_suspect_source"))
    )


def test_the_evidence_script_rewrites_this_releases_waves_each_pass():
    """MOCK wave releases: scripts/date_haiku55_judge_verdicts.py keeps release
    20261006's waves and drops every later one, so a wave an earlier pass wrote
    (here a rehearsal's 2026-10-09) does not survive into the evidence unless
    the record still decides it."""
    import importlib.util

    spec = importlib.util.spec_from_file_location(
        "date_haiku55_judge_verdicts", ROOT / "scripts/date_haiku55_judge_verdicts.py"
    )
    dating = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(dating)

    base = {wave: {"commit": f"MOCK {wave}"} for wave in dating.BASE_WAVES}
    stale = {
        **base,
        "2026-10-06": {"commit": None, "release": "MOCK"},
        "2026-10-09": {"commit": None, "release": "MOCK rehearsal"},
    }
    assert dating.base_wave_releases(stale) == base
    assert list(dating.base_wave_releases(stale)) == dating.BASE_WAVES
    reordered = dict(reversed(list(base.items())))
    with pytest.raises(SystemExit, match="not release 20261006's"):
        dating.base_wave_releases(reordered)


def test_the_evidence_script_refuses_a_decision_that_does_not_name_its_verdict():
    """MOCK decision and verdict: scripts/date_haiku55_judge_verdicts.py
    finds each way a decision's judge fields can depart from the verdict it
    names, and accepts a flag set from an earlier run only with its source."""
    import importlib.util

    spec = importlib.util.spec_from_file_location(
        "date_haiku55_judge_verdicts", ROOT / "scripts/date_haiku55_judge_verdicts.py"
    )
    dating = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(dating)

    verdict = {
        "case_failure_source": "llm_error",
        "case_failure_subtype": "thresholds_rates",
        "reference_suspect": False,
    }
    meta = {
        "judge_model_requested": "claude-opus-5-5",
        "judged_at_utc": "2026-10-10T03:00:00Z",
    }
    entry = {
        "judge_model": "claude-opus-5-5",
        "judge_failure_source": "llm_error",
        "judge_failure_subtype": "thresholds_rates",
        "judge_rejudged_on": "2026-10-10",
        "judge_reference_suspect": False,
    }
    assert dating.judge_disagreements(entry, verdict, meta) == []
    for field, value, found in (
        ("judge_model", "claude-sonnet-5-5", "judge_model"),
        ("judge_failure_subtype", "other", "judge_failure_subtype"),
        ("judge_rejudged_on", "2026-10-09", "judged on"),
        ("judge_reference_suspect", True, "reference flag"),
    ):
        problems = dating.judge_disagreements({**entry, field: value}, verdict, meta)
        assert len(problems) == 1 and found in problems[0], (field, problems)
    earlier = {
        **entry,
        "judge_reference_suspect": True,
        "judge_reference_suspect_source": "MOCK earlier run",
    }
    assert dating.judge_disagreements(earlier, verdict, meta) == []
    unflagged = dating.judge_disagreements(
        entry, {**verdict, "reference_suspect": True}, meta
    )
    assert unflagged and "reference flag" in unflagged[0]


def test_release_20261013_restates_only_the_cases_muse_wonder_reopened(tmp_path):
    """Release 20261013 changes release 20261010's record in two ways. Each
    decision on a case Muse Wonder re-opened names that case's new verdict
    (docs/musewonder/judge_verdicts_20261013.json), with release 20261010's
    verdict appended to judge_previous when the new one replaces it. The
    decisions on the records its engine upgrade regenerated are dropped.
    Everything else, every decision included, is release 20261010's."""
    evidence = json.loads(EVIDENCE_20261013.read_text())
    assert evidence["base_commit"] == RELEASE_20261010_COMMIT
    verdicts = evidence["cases"]
    base = {_case(e): e for e in _entries_at(RELEASE_20261010_COMMIT, tmp_path)}
    # Release 20261013's record as its commit holds it (later releases change
    # the working tree's).
    entries = {_case(e): e for e in _entries_at(RELEASE_20261013_COMMIT, tmp_path)}
    sidecar = json.loads(
        (
            ROOT
            / "paper/snapshot/20260501/runs"
            / RUN_LABEL
            / "reference_outputs.csv.meta.json"
        ).read_text()
    )
    # Release 20261013's move, to 2.41.0 (later releases add later moves).
    (upgrade,) = [
        r
        for r in sidecar["revisions"]
        if r["kind"] == "engine_upgrade"
        and r["engine_version"] == "policyengine-us 2.41.0"
    ]
    regenerated = {
        f"us__{item['scenario_id']}__{item['variable']}"
        for item in upgrade["regenerated_exclusions"]
    }
    assert set(base) - set(entries) == regenerated & set(base) != set()
    assert set(entries) <= set(base)
    assert set(verdicts) <= set(entries)
    replaced = 0
    for case, entry in entries.items():
        before = base[case]
        decision = {
            k: v
            for k, v in entry.items()
            if not k.startswith("judge") and k != "reasoning"
        }
        assert decision == {
            k: v
            for k, v in before.items()
            if not k.startswith("judge") and k != "reasoning"
        }, case
        if case not in verdicts:
            assert entry == before, case
            continue
        current = verdicts[case]
        assert (
            entry["judge_model"],
            entry["judge_failure_source"],
            entry["judge_failure_subtype"],
            entry.get("judge_rejudged_on") or entry.get("judged_on_utc"),
        ) == (
            current["judge_model"],
            current["case_failure_source"],
            current["case_failure_subtype"],
            current["judged_at_utc"][:10],
        ), case
        assert current["judged_at_utc"][:10] == "2026-10-13", case
        assert _flag_agrees(entry, current["reference_suspect"]), case
        history = entry.get("judge_previous", [])
        if history[:-1] == before.get("judge_previous", []) and history:
            replaced += 1
    assert replaced == len(verdicts) == 50


# The rows an adjudication skips, spelled out so the oracle below does not
# share the module's constant. They are drawn more often than their share of
# the taxonomy, so most examples hold a row an adjudication must skip.
_SKIPPED = ("budget_exhausted_at_ceiling", "parse_contract_failure")
_ROW_SOURCES = st.one_of(
    st.sampled_from(_SKIPPED),
    st.sampled_from(FAILURE_SOURCE_VALUES),
)
_SUBTYPES = st.sampled_from(FAILURE_SUBTYPE_VALUES)
# Every adjudicated class a valid record admits, each with the reference
# verdicts parse_adjudications accepts beside it (None: no verdict) and whether
# it removes the output from scoring. Spelled out, like _SKIPPED, so the
# generator does not share the module's constants.
_OUTCOMES = {
    "llm_error": ((None, "affirmed", "regenerated"), False),
    "parse_contract_failure": ((None, "affirmed", "regenerated"), False),
    "prompt_ambiguity": ((None, "unlisted_input"), True),
    "reference_engine_defect": (("engine_defect",), True),
    "reference_later_law": (("later_law",), True),
}
# Distinct cases drawn from two values in each key column, so the cases of
# one example often differ in a single column (country, scenario or variable)
# and an adjudication must stay inside its own case.
_CASE_KEYS = st.lists(
    st.tuples(
        st.sampled_from(("us", "uk")),
        st.sampled_from(("scenario_000", "scenario_001")),
        st.sampled_from(("ssi", "snap")),
    ),
    min_size=1,
    max_size=3,
    unique=True,
)


@st.composite
def _adjudicated_annotations(draw):
    """Row annotations and case notes for one to three distinct cases of one
    to four rows, each row of any class, subtype and reference-suspect flag,
    and a valid adjudication of any judge verdict, to any adjudicated class
    with any reference verdict that class admits, for some of the cases."""
    rows, cases, entries = [], [], []
    for n, (country, scenario, variable) in enumerate(draw(_CASE_KEYS)):
        count = draw(st.integers(1, 4))
        for m in range(count):
            rows.append(
                (
                    country,
                    scenario,
                    variable,
                    f"m{m}",
                    draw(_ROW_SOURCES),
                    draw(_SUBTYPES),
                    draw(st.booleans()),
                )
            )
        cases.append(
            (
                country,
                scenario,
                variable,
                count,
                draw(_ROW_SOURCES),
                draw(_SUBTYPES),
                f"note {n}.",
                draw(st.booleans()),
            )
        )
        if draw(st.booleans()):
            adjudicated = draw(st.sampled_from(sorted(_OUTCOMES)))
            verdicts, excluded = _OUTCOMES[adjudicated]
            entry = _entry(
                country=country,
                scenario_id=scenario,
                variable=variable,
                judge_failure_source=draw(st.sampled_from(FAILURE_SOURCE_VALUES)),
                judge_failure_subtype=draw(_SUBTYPES),
                adjudicated_failure_source=adjudicated,
                adjudicated_failure_subtype=draw(_SUBTYPES),
            )
            if excluded:
                entry["excluded_from_scoring"] = True
            verdict = draw(st.sampled_from(verdicts))
            if verdict is not None:
                entry["reference_verdict"] = verdict
                entry["reference_basis"] = "recorded basis"
                entry["judge_reference_suspect"] = draw(st.booleans())
            entries.append(entry)
    row_frame = pd.DataFrame(
        rows,
        columns=[
            "country",
            "scenario_id",
            "variable",
            "model",
            "failure_source",
            "failure_subtype",
            "reference_suspect",
        ],
    )
    row_frame["annotation"] = "diagnosis"
    case_frame = pd.DataFrame(
        cases,
        columns=[
            "country",
            "scenario_id",
            "variable",
            "wrong_model_count",
            "case_failure_sources",
            "case_failure_subtypes",
            "case_annotation",
            "reference_suspect",
        ],
    )
    return row_frame, case_frame, parse_adjudications({"adjudications": entries}, "")


def _case_key(item) -> tuple[str, str, str]:
    """The case of a row, case note or entry, spelled out like _SKIPPED."""
    return (item["country"], item["scenario_id"], item["variable"])


def _check_adjudication(
    rows: pd.DataFrame, cases: pd.DataFrame, entries: list[dict]
) -> None:
    """The oracle the property and the outcome-by-outcome test share. A case
    is its country, scenario and variable together:
    - a parse-failure or ceiling-exhaustion row keeps its class and subtype,
      and a row of a case no entry decides is untouched;
    - every other row of a decided case takes the adjudicated class;
    - a reference verdict clears the flag on every row of its case, skipped
      rows included, and on its case note, and touches no other row's or
      note's flag;
    - the case note of a case no entry decides is untouched in every column;
    - the report counts exactly the rows whose class or subtype changed;
    - the verifier accepts what apply builds, and a second apply changes
      nothing.
    """
    out_rows, out_cases, report = apply_adjudications(rows, cases, entries)

    decided = {_case_key(e): e for e in entries}
    classes = ["failure_source", "failure_subtype"]
    expected = rows.copy()
    for index, row in rows.iterrows():
        entry = decided.get(_case_key(row))
        if entry and row["failure_source"] not in _SKIPPED:
            expected.loc[index, classes] = [
                entry["adjudicated_failure_source"],
                entry["adjudicated_failure_subtype"],
            ]
        if entry and entry.get("reference_verdict"):
            expected.loc[index, "reference_suspect"] = False
    pd.testing.assert_frame_equal(out_rows, expected)
    expected_flags = cases["reference_suspect"].copy()
    for index, case in cases.iterrows():
        entry = decided.get(_case_key(case))
        if entry and entry.get("reference_verdict"):
            expected_flags.loc[index] = False
    pd.testing.assert_series_equal(out_cases["reference_suspect"], expected_flags)
    undecided = [_case_key(case) not in decided for _, case in cases.iterrows()]
    pd.testing.assert_frame_equal(out_cases.loc[undecided], cases.loc[undecided])
    changed = (rows[classes] != out_rows[classes]).any(axis=1)
    row_keys = [_case_key(row) for _, row in rows.iterrows()]
    assert [item["rows_rewritten"] for item in report] == [
        int(changed[[key == _case_key(e) for key in row_keys]].sum()) for e in entries
    ]

    verify_adjudications_applied(out_rows, out_cases, entries)
    again_rows, again_cases, _ = apply_adjudications(out_rows, out_cases, entries)
    pd.testing.assert_frame_equal(again_rows, out_rows)
    pd.testing.assert_frame_equal(again_cases, out_cases)


@settings(max_examples=300, deadline=None)
@given(data=_adjudicated_annotations())
def test_adjudication_skips_non_substantive_rows_properties(data):
    """For any annotations and valid record, whatever class it adjudicates,
    apply meets the oracle in _check_adjudication."""
    _check_adjudication(*data)


@pytest.mark.parametrize(
    ("judge_source", "judge_subtype"),
    [
        ("budget_exhausted_at_ceiling", "missing_output"),
        ("needs_review", "other"),
    ],
)
@pytest.mark.parametrize(
    ("adjudicated", "verdict"),
    [
        (adjudicated, verdict)
        for adjudicated, (verdicts, _) in sorted(_OUTCOMES.items())
        for verdict in verdicts
    ],
)
def test_every_outcome_and_verdict_leaves_skipped_rows_alone(
    adjudicated, verdict, judge_source, judge_subtype
):
    """Each adjudicated class with each reference verdict it admits, on a
    decided case holding a ceiling row, a parse row and a substantive row,
    all flagged. Beside it sit three undecided cases with the same rows: one
    in another scenario, one that differs from the decided case only in
    country and one that differs only in variable. Each pair runs under two
    judge verdicts. When the judge chose ceiling exhaustion, the verifier must
    not take the recorded ceiling row for its stray verdict. When it chose the
    substantive row's class, apply must still leave the ceiling row alone."""
    rows, cases = [], []
    for country, scenario, variable in (
        ("us", "scenario_000", "ssi"),
        ("us", "scenario_001", "ssi"),
        ("uk", "scenario_000", "ssi"),
        ("us", "scenario_000", "snap"),
    ):
        for model, source, subtype in (
            ("m0", "budget_exhausted_at_ceiling", "missing_output"),
            ("m1", "parse_contract_failure", "missing_output"),
            ("m2", "needs_review", "other"),
        ):
            rows.append((country, scenario, variable, model, source, subtype, True))
        cases.append(
            (
                country,
                scenario,
                variable,
                3,
                "needs_review",
                "other",
                f"note {country} {scenario} {variable}.",
                True,
            )
        )
    rows = pd.DataFrame(
        rows,
        columns=[
            "country",
            "scenario_id",
            "variable",
            "model",
            "failure_source",
            "failure_subtype",
            "reference_suspect",
        ],
    )
    rows["annotation"] = "diagnosis"
    cases = pd.DataFrame(
        cases,
        columns=[
            "country",
            "scenario_id",
            "variable",
            "wrong_model_count",
            "case_failure_sources",
            "case_failure_subtypes",
            "case_annotation",
            "reference_suspect",
        ],
    )
    _, excluded = _OUTCOMES[adjudicated]
    entry = _entry(
        country="us",
        scenario_id="scenario_000",
        variable="ssi",
        judge_failure_source=judge_source,
        judge_failure_subtype=judge_subtype,
        adjudicated_failure_source=adjudicated,
        adjudicated_failure_subtype="age_disability",
    )
    if excluded:
        entry["excluded_from_scoring"] = True
    if verdict is not None:
        entry["reference_verdict"] = verdict
        entry["reference_basis"] = "recorded basis"
        entry["judge_reference_suspect"] = True
    entries = parse_adjudications({"adjudications": [entry]}, "")
    _check_adjudication(rows, cases, entries)


def test_release_20261014_restates_only_the_reopened_cases_and_adds_its_wave(
    tmp_path,
):
    """Release 20261014 changes release 20261013b's record in two ways. Each
    decision on a case Gemini 4 Argon or Muse Spark 1.3 re-opened names that
    case's new verdict (docs/argon/judge_verdicts_20261014.json), with
    release 20261013b's verdict appended to judge_previous when the new one
    replaces it; and the 2026-10-14 wave adds two triage decisions, each
    naming its case's verdict. Everything else, every decision included, is
    release 20261013b's."""
    evidence = json.loads(EVIDENCE_20261014.read_text())
    assert evidence["base_commit"] == RELEASE_20261013B_COMMIT
    verdicts = evidence["cases"]
    base = {_case(e): e for e in _entries_at(RELEASE_20261013B_COMMIT, tmp_path)}
    # Release 20261014's record as its commit holds it (later releases change
    # the working tree's).
    entries = {_case(e): e for e in _entries_at(RELEASE_20261014_COMMIT, tmp_path)}
    assert set(entries) - set(base) == TRIAGE_CASES
    assert set(base) <= set(entries)
    assert TRIAGE_CASES <= set(verdicts) <= set(entries)
    replaced = 0
    for case, entry in entries.items():
        current = verdicts.get(case)
        if current is not None:
            assert (
                entry["judge_model"],
                entry["judge_failure_source"],
                entry["judge_failure_subtype"],
                entry.get("judge_rejudged_on") or entry.get("judged_on_utc"),
            ) == (
                current["judge_model"],
                current["case_failure_source"],
                current["case_failure_subtype"],
                current["judged_at_utc"][:10],
            ), case
            assert current["judged_at_utc"][:10] in ("2026-10-13", "2026-10-14"), case
            assert _flag_agrees(entry, current["reference_suspect"]), case
        if case in TRIAGE_CASES:
            assert entry["adjudicated_on"] == TRIAGE_WAVE
            assert entry["adjudicated_failure_source"] == "llm_error"
            assert not entry.get("excluded_from_scoring")
            assert "judge_previous" not in entry
            continue
        before = base[case]
        decision = {
            k: v
            for k, v in entry.items()
            if not k.startswith("judge") and k != "reasoning"
        }
        assert decision == {
            k: v
            for k, v in before.items()
            if not k.startswith("judge") and k != "reasoning"
        }, case
        assert entry["reasoning"] == before["reasoning"], case
        if current is None:
            assert entry == before, case
            continue
        history = entry.get("judge_previous", [])
        if history[:-1] == before.get("judge_previous", []) and history:
            replaced += 1
    # 51 restated decisions, each replacing release 20261013b's verdict.
    assert replaced == len(verdicts) - len(TRIAGE_CASES) == 51


def test_release_20261027_restates_only_the_cases_terra_reopened(tmp_path):
    """Release 20261027 changes release 20261014's record in one way: each
    decision on a case GPT-6.1 Terra or the move to policyengine-us 2.60.0
    re-opened (docs/terra/judge_provenance.json) names that case's new verdict
    (docs/terra/judge_verdicts_20261027.json), with release 20261014's verdict
    appended to judge_previous. The move regenerates no record and newly
    excludes no output, so no decision is dropped or added, and every decision
    is release 20261014's. Its reasoning is release 20261014's with this
    release's listed reasoning amendments applied (the items
    us_wording-amendments.json appends after release 20261014's), each on a
    re-opened case. Later releases change the working tree's record and
    amendments, so the test reads both as release 20261027's commit holds
    them."""
    evidence = json.loads(EVIDENCE_20261027.read_text())
    assert evidence["release"] == "dashboard-data-20261027"
    assert evidence["base_commit"] == RELEASE_20261014_COMMIT
    verdicts = evidence["cases"]
    sidecar = json.loads(
        (
            ROOT
            / "paper/snapshot/20260501/runs"
            / RUN_LABEL
            / "reference_outputs.csv.meta.json"
        ).read_text()
    )
    (upgrade,) = [
        r
        for r in sidecar["revisions"]
        if r["kind"] == "engine_upgrade"
        and r["engine_version"] == "policyengine-us 2.60.0"
    ]
    assert upgrade["regenerated_exclusions"] == upgrade["new_exclusions"] == []
    base = {_case(e): e for e in _entries_at(RELEASE_20261014_COMMIT, tmp_path)}
    entries = {_case(e): e for e in _entries_at(RELEASE_20261027_COMMIT, tmp_path)}
    assert set(entries) == set(base)
    reopened = {
        v["case_id"]
        for v in json.loads((ROOT / "docs/terra/judge_provenance.json").read_text())[
            "verdicts"
        ]
    }
    assert set(verdicts) == set(entries) & reopened
    shown = subprocess.run(
        [
            "git",
            "-C",
            str(ROOT),
            "show",
            f"{RELEASE_20261014_COMMIT}:annotations/{RUN_LABEL}/us_wording-amendments.json",
        ],
        capture_output=True,
        text=True,
    )
    assert shown.returncode == 0, shown.stderr
    earlier = json.loads(shown.stdout)["amendments"]
    listed = json.loads(
        _file_at(
            RELEASE_20261027_COMMIT,
            f"annotations/{RUN_LABEL}/us_wording-amendments.json",
        )
    )["amendments"]
    assert listed[: len(earlier)] == earlier
    reasoning: dict[str, list[dict]] = {}
    for item in listed[len(earlier) :]:
        if item["field"] == "reasoning":
            reasoning.setdefault(item["case_id"], []).append(item)
    assert reasoning and set(reasoning) <= set(verdicts)
    replaced = amended = 0
    for case, entry in entries.items():
        before = base[case]
        decision = {
            k: v
            for k, v in entry.items()
            if not k.startswith("judge") and k != "reasoning"
        }
        assert decision == {
            k: v
            for k, v in before.items()
            if not k.startswith("judge") and k != "reasoning"
        }, case
        expected = before["reasoning"]
        for item in reasoning.get(case, []):
            assert expected.count(item["old"]) == 1, case
            expected = expected.replace(item["old"], item["new"])
        assert entry["reasoning"] == expected, case
        amended += entry["reasoning"] != before["reasoning"]
        current = verdicts.get(case)
        if current is None:
            assert entry == before, case
            continue
        assert (
            entry["judge_model"],
            entry["judge_failure_source"],
            entry["judge_failure_subtype"],
            entry.get("judge_rejudged_on") or entry.get("judged_on_utc"),
        ) == (
            current["judge_model"],
            current["case_failure_source"],
            current["case_failure_subtype"],
            current["judged_at_utc"][:10],
        ), case
        assert current["judged_at_utc"][:10] == "2026-10-27", case
        assert _flag_agrees(entry, current["reference_suspect"]), case
        history = entry["judge_previous"]
        assert history[:-1] == before.get("judge_previous", []), case
        assert (
            history[-1]["judge_model"],
            history[-1]["judge_failure_source"],
            history[-1]["judge_failure_subtype"],
            history[-1]["judged_on"],
        ) == (
            before["judge_model"],
            before["judge_failure_source"],
            before["judge_failure_subtype"],
            before.get("judge_rejudged_on") or before.get("judged_on_utc"),
        ), case
        replaced += 1
    # 42 restated decisions, each replacing release 20261014's verdict; each
    # listed reasoning amendment changes its decision's text.
    assert replaced == len(verdicts) == 42
    assert amended == len(reasoning)


def test_the_fable52_release_restates_the_reopened_cases_and_adds_its_waves(
    tmp_path,
):
    """The Claude Fable 5.2 release changes release 20261027's record in three
    ways. Any decision on a case Claude Fable 5.2 re-opened names the case's
    new verdict, which the judge provenance records
    (docs/fable52/judge_provenance.json) and the dating step lists
    (docs/fable52/judge_verdicts_*.json), and appends release 20261027's
    verdict to judge_previous. The 2026-11-01 wave appends one decision, Max's
    ruling d2180 on scenario_122's state_refundable_credits: the spec
    (docs/fable52/spec.json) and the exclusion record install-exclusions
    installs (docs/fable52/proposed_exclusions.json) give its decision fields,
    and the verdict the stage binds for the case gives its judge fields. That
    verdict is new when the judge step re-opened the case, and the dating
    evidence then lists it; otherwise it is release 20261027's, which that
    release's judge provenance records (docs/terra/judge_provenance.json) and
    which predates the ruling. Each triage decision the spec lists follows, in
    the order the driver appends them (triage_items: by scenario_id and
    variable), as the driver writes it (triage_entry): its decision fields
    are the spec's, and its judge fields are the verdict the dating step
    lists for its case, a case this release re-opened. Every other decision
    keeps release 20261027's fields, its reasoning changed only by a
    reasoning amendment this release lists on a re-opened case, and the date
    conventions name this release's waves as the driver writes them
    (release_date_conventions).

    The test covers this release's spec and record: d2180's one record, no
    restated adjudication, the three triage decisions FABLE52_TRIAGE_CASES
    names and 39 restated decisions, under the tag the driver's RELEASE_TAG
    names (tests/test_finish_fable52.py pins its value)."""
    driver = _fable52_driver()
    evidence = json.loads(EVIDENCE_FABLE52.read_text())
    assert evidence["release"] == driver.RELEASE_TAG
    assert evidence["base_commit"] == RELEASE_20261027_COMMIT
    verdicts = evidence["cases"]
    spec = json.loads(FABLE52_SPEC.read_text())
    assert spec["release_tag"] == driver.RELEASE_TAG
    assert spec["restated_adjudications"] == []
    assert spec["decided_on"] == RULED_WAVE
    triage = driver.triage_items(spec)
    triaged = [f"us__{item['scenario_id']}__{item['variable']}" for item in triage]
    assert set(triaged) == FABLE52_TRIAGE_CASES
    (ruling,) = spec["adjudications"]
    (record,) = json.loads(
        (ROOT / "docs/fable52/proposed_exclusions.json").read_text()
    )["exclusions"]
    base = {_case(e): e for e in _entries_at(RELEASE_20261027_COMMIT, tmp_path)}
    entries = {_case(e): e for e in _entries_at(RELEASE_20261111_COMMIT, tmp_path)}
    # Every decision of release 20261027's in its order, then d2180's, then
    # the triage decisions in the driver's order.
    assert RULED_CASE not in base
    assert not set(triaged) & ({RULED_CASE} | set(base))
    assert list(entries) == [*base, RULED_CASE, *triaged]
    provenance = {
        v["case_id"]: v
        for v in json.loads((ROOT / "docs/fable52/judge_provenance.json").read_text())[
            "verdicts"
        ]
    }
    assert set(verdicts) == set(entries) & set(provenance)
    # A triage decision is on a case this release re-opened.
    assert set(triaged) <= set(verdicts)
    # Release 20261027's judge runs ended on its last judged day; this
    # release's judge step ran after it.
    last_judged = max(
        day
        for judge in json.loads(
            _file_at(RELEASE_20261027_COMMIT, "paper/snapshot/20260501/manifest.json")
        )["audit_annotation_artifacts"]["judge_provenance"]["by_judge"].values()
        for day in judge["judged_on_utc"]
    )
    for case, verdict in verdicts.items():
        assert verdict["judged_at_utc"][:10] > last_judged, case
        # The verdict the judge step recorded for the case.
        assert (verdict["verdict_sha256"], verdict["judged_at_utc"]) == (
            provenance[case]["verdict_sha256"],
            provenance[case]["judged_at_utc"],
        ), case
    ruled = entries[RULED_CASE]
    # adjudicate-exclusions writes the entry in release_20261006.ENTRY_FIELDS
    # order (scripts/release_20261006.py). A new decision carries no other
    # key: no judge_rejudged_on, judge_previous, judge_reference_suspect_source
    # or adjudicated_verdict.
    assert list(ruled) == [
        "country",
        "scenario_id",
        "variable",
        "judge_model",
        "judge_failure_source",
        "judge_failure_subtype",
        "adjudicated_failure_source",
        "adjudicated_failure_subtype",
        "adjudicated_on",
        "adjudicator",
        "excluded_from_scoring",
        "judge_reference_suspect",
        "reference_verdict",
        "reference_basis",
        "reasoning",
        "judged_on_utc",
    ]
    assert (
        (record["scenario_id"], record["variable"])
        == (ruling["scenario_id"], ruling["variable"])
        == ("scenario_122", "state_refundable_credits")
    )
    for field in (
        "adjudicated_failure_source",
        "adjudicated_failure_subtype",
        "reference_verdict",
        "reasoning",
    ):
        assert ruled[field] == ruling[field], field
    assert ruled["reference_basis"] == record["unlisted_input"]
    assert ruled["adjudicated_on"] == RULED_WAVE
    assert ruled["adjudicator"] == "developer"
    assert ruled["excluded_from_scoring"] is True
    bound = _judge_evidence()["cases"][RULED_CASE]["current"]
    day = ruled["judged_on_utc"]
    assert (
        ruled["judge_model"],
        ruled["judge_failure_source"],
        ruled["judge_failure_subtype"],
        day,
    ) == (
        bound["judge_model"],
        bound["case_failure_source"],
        bound["case_failure_subtype"],
        bound["judged_at_utc"][:10],
    )
    assert _flag_agrees(ruled, bound["reference_suspect"])
    if RULED_CASE in verdicts:
        assert {k: bound[k] for k in verdicts[RULED_CASE]} == verdicts[RULED_CASE]
    else:
        # Release 20261027's verdict for the case, as that release's judge
        # provenance records it.
        terra = {
            v["case_id"]: v
            for v in json.loads(
                _file_at(RELEASE_20261027_COMMIT, "docs/terra/judge_provenance.json")
            )["verdicts"]
        }
        assert (bound["verdict_sha256"], bound["judged_at_utc"]) == (
            terra[RULED_CASE]["verdict_sha256"],
            terra[RULED_CASE]["judged_at_utc"],
        )
        assert day <= last_judged < RULED_WAVE
    # Each triage decision, as triage_entry writes it: the spec item's
    # decision fields, the judge fields of the verdict the dating step lists
    # for its case (bound to the judge provenance above, and the verdict its
    # wave gives the case in the evidence), in TRIAGE_FIELDS order, with the
    # reference verdict and basis only when it affirms a reference, which it
    # does exactly when that verdict flags one.
    bound_cases = _judge_evidence()["cases"]
    for item, case in zip(triage, triaged):
        found = verdicts[case]
        assert found["judge_model"] == driver.JUDGE_MODEL, case
        assert {k: bound_cases[case]["current"][k] for k in found} == found, case
        affirms = item["reference_verdict"] == "affirmed"
        assert found["reference_suspect"] is affirms, case
        expected = {
            "country": "us",
            "scenario_id": item["scenario_id"],
            "variable": item["variable"],
            "judge_model": found["judge_model"],
            "judge_failure_source": found["case_failure_source"],
            "judge_failure_subtype": found["case_failure_subtype"],
            "adjudicated_failure_source": item["adjudicated_failure_source"],
            "adjudicated_failure_subtype": item["adjudicated_failure_subtype"],
            "adjudicated_on": item["adjudicated_on"],
            "adjudicator": "developer",
            "judge_reference_suspect": found["reference_suspect"],
            "reference_verdict": item["reference_verdict"],
            "reference_basis": item["reference_basis"],
            "reasoning": item["reasoning"],
            "judged_on_utc": found["judged_at_utc"][:10],
        }
        fields = [
            field
            for field in driver.TRIAGE_FIELDS
            if affirms or field not in ("reference_verdict", "reference_basis")
        ]
        assert list(entries[case]) == fields, case
        assert entries[case] == {field: expected[field] for field in fields}, case
    # The date conventions are release 20261027's with this release's waves
    # named: the ruled wave, then the triage wave when there is one.
    assert json.loads(_record_text(RELEASE_20261111_COMMIT))[
        "date_conventions"
    ] == driver.release_date_conventions(
        json.loads(_record_text(RELEASE_20261027_COMMIT))["date_conventions"],
        driver.decision_wave(triage),
    )
    earlier = json.loads(
        _file_at(
            RELEASE_20261027_COMMIT,
            f"annotations/{RUN_LABEL}/us_wording-amendments.json",
        )
    )["amendments"]
    listed = json.loads(
        _file_at(
            RELEASE_20261111_COMMIT,
            f"annotations/{RUN_LABEL}/us_wording-amendments.json",
        )
    )["amendments"]
    assert listed[: len(earlier)] == earlier
    reasoning: dict[str, list[dict]] = {}
    for item in listed[len(earlier) :]:
        if item["field"] == "reasoning":
            reasoning.setdefault(item["case_id"], []).append(item)
    assert set(reasoning) <= set(verdicts) & set(base)
    replaced = amended = 0
    for case, before in base.items():
        entry = entries[case]
        decision = {
            k: v
            for k, v in entry.items()
            if not k.startswith("judge") and k != "reasoning"
        }
        assert decision == {
            k: v
            for k, v in before.items()
            if not k.startswith("judge") and k != "reasoning"
        }, case
        expected = before["reasoning"]
        for item in reasoning.get(case, []):
            assert expected.count(item["old"]) == 1, case
            expected = expected.replace(item["old"], item["new"])
        assert entry["reasoning"] == expected, case
        amended += entry["reasoning"] != before["reasoning"]
        current = verdicts.get(case)
        if current is None:
            assert entry == before, case
            continue
        assert (
            entry["judge_model"],
            entry["judge_failure_source"],
            entry["judge_failure_subtype"],
            entry.get("judge_rejudged_on") or entry.get("judged_on_utc"),
        ) == (
            current["judge_model"],
            current["case_failure_source"],
            current["case_failure_subtype"],
            current["judged_at_utc"][:10],
        ), case
        assert _flag_agrees(entry, current["reference_suspect"]), case
        history = entry["judge_previous"]
        assert history[:-1] == before.get("judge_previous", []), case
        assert (
            history[-1]["judge_model"],
            history[-1]["judge_failure_source"],
            history[-1]["judge_failure_subtype"],
            history[-1]["judged_on"],
        ) == (
            before["judge_model"],
            before["judge_failure_source"],
            before["judge_failure_subtype"],
            before.get("judge_rejudged_on") or before.get("judged_on_utc"),
        ), case
        assert judge_ever_flagged(entry) == (
            judge_ever_flagged(before) or bool(current["reference_suspect"])
        ), case
        replaced += 1
    # Each listed case release 20261027 decided either fails an assert above
    # or counts here; the others are d2180's case, when re-opened, and the
    # triage cases. 39 restated decisions, each replacing release 20261027's
    # verdict: the dating step lists 42 cases, the three triage cases among
    # them, and not d2180's, whose verdict the stage carries from release
    # 20261027. Each listed reasoning amendment changes its decision's text.
    assert replaced == len(verdicts) - int(RULED_CASE in verdicts) - len(triaged) == 39
    assert amended == len(reasoning)


FLAG = st.fixed_dictionaries(
    {},
    optional={
        "judge_reference_suspect": st.booleans(),
        "judge_reference_suspect_source": st.sampled_from(["", "MOCK earlier run"]),
    },
)


@settings(max_examples=200, deadline=None)
@given(top=FLAG, previous=st.lists(FLAG, max_size=4), extra=FLAG)
def test_judge_ever_flagged_properties(top, previous, extra):
    """A case is judge-flagged exactly when the top-level verdict or any
    judge_previous item carries a flag or names the run that raised one; a
    re-judge appending to judge_previous never un-flags a case; and with no
    history the helper is the top-level flag."""
    entry = {**top, "judge_previous": previous}
    flagged = [
        bool(item.get("judge_reference_suspect"))
        or bool(item.get("judge_reference_suspect_source"))
        for item in (top, *previous)
    ]
    assert judge_ever_flagged(entry) == any(flagged)
    if judge_ever_flagged(entry):
        later = {**extra, "judge_previous": [*previous, top]}
        assert judge_ever_flagged(later)
    if not previous and not top.get("judge_reference_suspect_source"):
        assert judge_ever_flagged(entry) == bool(top.get("judge_reference_suspect"))


# Excluded outputs no model missed: their evidence is the saved answers.
SNAPSHOT_RUN = ROOT / "paper/snapshot/20260501/runs" / RUN_LABEL
NEW_DROPS = {
    ("scenario_001", "snap"): "reference_depends_on_unlisted_input",
    ("scenario_002", "tanf"): "reference_engine_defect",
    ("scenario_003", "ssi"): "reference_law_published_after_freeze",
}


def _correct(variable: str, reference: float, answer: float) -> bool:
    """The audit's full-credit rule, written out for this fixture."""
    if variable.endswith("_eligible"):
        return answer == reference
    return abs(answer - reference) <= max(0.01 * abs(reference), 1 - bool(reference))


class _Grid:
    """A stage with the first four decisions and one new drop per reason."""

    def __init__(self, root: Path):
        self.us, self.cases = root / "us", root / "audit/cases"
        self.us.mkdir()
        self.cases.mkdir(parents=True)
        self.models = ["m0", "m1", "m2"]
        self.exclusions = []
        for scenario, variable in sorted(NO_VERDICT_KEYS):
            self.exclusions.append(
                {
                    "scenario_id": scenario,
                    "variable": variable,
                    "reason_code": "reference_depends_on_unlisted_input",
                    "unlisted_input": "test",
                    "frozen_value": 0,
                    "decision": "d4418",
                    "decided_on": "2026-12-18",
                }
            )
        for (scenario, variable), reason in NEW_DROPS.items():
            basis = {
                "reference_depends_on_unlisted_input": {"unlisted_input": "test"},
                "reference_engine_defect": {
                    "root_cause": "r",
                    "defect": "d",
                    "law": "l",
                    "upstream": "u",
                },
                "reference_law_published_after_freeze": {
                    "root_cause": "r",
                    "published": "p",
                    "law": "l",
                },
            }[reason]
            self.exclusions.append(
                {
                    "scenario_id": scenario,
                    "variable": variable,
                    "reason_code": reason,
                    **basis,
                    "frozen_value": 500.0,
                    "decision": "d9001",
                    "decided_on": "2027-01-02",
                }
            )
        for entry in self.exclusions:
            entry |= {
                "alternative_reading": "other",
                "alternative_value": 1000,
                "decided_by": "developer",
                "engine_version": "policyengine-us 0",
            }
        self.answers = {
            (e["scenario_id"], e["variable"], m): str(e["frozen_value"])
            for e in self.exclusions
            for m in self.models
        }
        self.exhausted = set()

    def write(self, *, audit=True):
        """Save the answers and, unless told not to, the audit they imply."""
        (self.us / "reference_exclusions.json").write_text(
            json.dumps({"exclusions": self.exclusions})
        )
        pd.DataFrame(self.exclusions)[
            ["scenario_id", "variable", "frozen_value"]
        ].rename(columns={"frozen_value": "value"}).to_csv(
            self.us / "reference_outputs.csv", index=False
        )
        pd.DataFrame(
            [
                {
                    "scenario_id": s,
                    "variable": v,
                    "model": m,
                    "prediction": answer,
                    "failure_source": "budget_exhausted_at_ceiling"
                    if (s, v, m) in self.exhausted
                    else "",
                }
                for (s, v, m), answer in self.answers.items()
            ]
        ).to_csv(self.us / "predictions.csv", index=False)
        if not audit:
            return
        lines = []
        for entry in self.exclusions:
            s, v = entry["scenario_id"], entry["variable"]
            given = {m: self.answers[s, v, m] for m in sorted(self.models)}
            missing = [m for m, a in given.items() if a == ""]
            wrong = [
                m
                for m, a in given.items()
                if a == "" or not _correct(v, entry["frozen_value"], float(a))
            ]
            case = self.cases / f"us__{s}__{v}"
            if wrong != missing:
                case.mkdir(exist_ok=True)
            if wrong:
                lines.append(
                    {
                        "case_id": case.name,
                        "country": "us",
                        "scenario_id": s,
                        "variable": v,
                        "wrong_models": wrong,
                        "missing_models": missing,
                        "parse_failure_only": wrong == missing,
                        "recorded_failure_sources": {
                            m: "budget_exhausted_at_ceiling"
                            for m in wrong
                            if (s, v, m) in self.exhausted
                        },
                    }
                )
        (self.cases.parent / "cases.jsonl").write_text(
            "".join(json.dumps(line) + "\n" for line in lines)
        )

    def decisions(self, **kwargs):
        self.write()
        return no_verdict_decisions(self.us, self.cases, **kwargs)

    def verify(self, record):
        return verified_exclusion_keys(record, self.us, self.cases)

    def answer(self, key, model, prediction):
        self.answers[(*key, model)] = prediction


@pytest.fixture
def drops(tmp_path):
    return _Grid(tmp_path)


def _judged_exclusion(key, verdict="unlisted_input"):
    source = {
        "unlisted_input": "prompt_ambiguity",
        "engine_defect": "reference_engine_defect",
        "later_law": "reference_later_law",
    }[verdict]
    return {
        "country": "us",
        "scenario_id": key[0],
        "variable": key[1],
        "judge_model": "judge",
        "judge_failure_source": "llm_error",
        "judge_failure_subtype": "missing_output",
        "adjudicated_failure_source": source,
        "adjudicated_failure_subtype": "missing_output",
        "adjudicated_on": "2027-01-02",
        "adjudicator": "developer",
        "reasoning": "The output is excluded.",
        "excluded_from_scoring": True,
        "reference_verdict": verdict,
        "reference_basis": "test",
    }


def test_published_no_verdict_decisions_rebuild_byte_for_byte(tmp_path):
    """The committed board's decisions are what its saved answers give."""
    committed = json.loads((ANNOTATIONS / "us_adjudications.json").read_text())
    exclusions = json.loads((SNAPSHOT_RUN / "reference_exclusions.json").read_text())
    keys = {(e["scenario_id"], e["variable"]) for e in exclusions["exclusions"]}
    reference = pd.read_csv(SNAPSHOT_RUN / "reference_outputs.csv")
    truth = reference.set_index(["scenario_id", "variable"])["value"]
    rows = pd.read_csv(
        SNAPSHOT_RUN / "predictions.csv.gz",
        usecols=["scenario_id", "variable", "model", "prediction", "failure_source"],
        dtype=str,
        keep_default_na=False,
    )
    rows = rows.loc[[key in keys for key in zip(rows.scenario_id, rows.variable)]]
    cases = tmp_path / "audit/cases"
    cases.mkdir(parents=True)
    lines = []
    for (scenario, variable), grid in rows.groupby(["scenario_id", "variable"]):
        grid = grid.sort_values("model")
        value = truth.at[scenario, variable]
        blank = grid.prediction == ""
        exact = [
            answer == ""
            or not (
                float(answer) == value
                if variable.endswith("_eligible")
                else abs(float(answer) - value) <= 1
                and (value == 0 or abs((value - float(answer)) / value) <= 0.01)
            )
            for answer in grid.prediction
        ]
        wrong, missing = grid.model[exact].tolist(), grid.model[blank].tolist()
        if not wrong:
            continue
        exhausted = grid.failure_source == "budget_exhausted_at_ceiling"
        case = f"us__{scenario}__{variable}"
        if wrong != missing:
            (cases / case).mkdir()
        lines.append(
            {
                "case_id": case,
                "country": "us",
                "scenario_id": scenario,
                "variable": variable,
                "wrong_models": wrong,
                "missing_models": missing,
                "parse_failure_only": wrong == missing,
                "recorded_failure_sources": {
                    m: "budget_exhausted_at_ceiling" for m in grid.model[exhausted]
                },
            }
        )
    (tmp_path / "audit/cases.jsonl").write_text(
        "".join(json.dumps(line) + "\n" for line in lines)
    )
    rebuilt = no_verdict_decisions(SNAPSHOT_RUN, cases)
    assert json.dumps(rebuilt) == json.dumps(committed["exclusion_decisions"])
    assert verified_exclusion_keys(committed, SNAPSHOT_RUN, cases) == keys


def test_a_new_drop_nobody_missed_carries_its_rulings_evidence(drops):
    decisions = drops.decisions()
    assert [(d["scenario_id"], d["variable"]) for d in decisions] == sorted(
        NO_VERDICT_KEYS | NEW_DROPS.keys()
    )
    new = {
        (d["scenario_id"], d["variable"]): d
        for d in decisions
        if d["decision"] == "d9001"
    }
    assert {k: d["reference_verdict"] for k, d in new.items()} == {
        ("scenario_001", "snap"): "unlisted_input",
        ("scenario_002", "tanf"): "engine_defect",
        ("scenario_003", "ssi"): "later_law",
    }
    for decision in new.values():
        assert decision["decided_on"] == "2027-01-02"
        assert "ruling_key" not in decision
        assert not any(name.startswith("judge") for name in decision)
    record = {"adjudications": [], "exclusion_decisions": decisions}
    assert drops.verify(record) == NO_VERDICT_KEYS | NEW_DROPS.keys()


@pytest.mark.parametrize(
    "key, answer",
    [
        (("scenario_002", "tanf"), "900"),
        (("scenario_072", "state_refundable_credits"), "20"),
        (("scenario_102", "spouse_medicaid_eligible"), "1"),
    ],
)
def test_a_drop_a_new_model_misses_goes_to_the_judge(drops, key, answer):
    before = {"adjudications": [], "exclusion_decisions": drops.decisions()}
    drops.answer(key, "m2", answer)
    decisions = drops.decisions()
    assert key not in {(d["scenario_id"], d["variable"]) for d in decisions}
    assert len(decisions) == len(before["exclusion_decisions"]) - 1
    with pytest.raises(AdjudicationError, match=rf"grid evidence.*{key[0]}"):
        drops.verify(before)
    # Without the case's adjudication the exclusion has no decision behind it.
    with pytest.raises(AdjudicationError, match=key[0]):
        drops.verify({"adjudications": [], "exclusion_decisions": decisions})
    verdict = "engine_defect" if key[1] == "tanf" else "unlisted_input"
    record = {
        "adjudications": [_judged_exclusion(key, verdict)],
        "exclusion_decisions": decisions,
    }
    assert drops.verify(record) == NO_VERDICT_KEYS | NEW_DROPS.keys()


def test_every_drop_can_become_a_judged_case(drops):
    keys = NO_VERDICT_KEYS | NEW_DROPS.keys()
    for key in keys:
        drops.answer(key, "m0", "1" if key[1].endswith("_eligible") else "9999")
    assert drops.decisions() == []
    verdicts = {
        "reference_depends_on_unlisted_input": "unlisted_input",
        "reference_engine_defect": "engine_defect",
        "reference_law_published_after_freeze": "later_law",
    }
    judged = [
        _judged_exclusion(key, verdicts.get(NEW_DROPS.get(key), "unlisted_input"))
        for key in sorted(keys)
    ]
    assert drops.verify({"adjudications": judged, "exclusion_decisions": []}) == keys
    assert drops.verify({"adjudications": judged}) == keys
    with pytest.raises(AdjudicationError, match="missing exclusion decisions"):
        drops.verify({"adjudications": []})


def test_a_new_models_blank_stays_written_evidence(drops):
    drops.answer(("scenario_001", "snap"), "m1", "")
    drops.answer(
        ("scenario_074", "federal_income_tax_before_refundable_credits"), "m2", ""
    )
    drops.exhausted.add(
        ("scenario_074", "federal_income_tax_before_refundable_credits", "m2")
    )
    decisions = drops.decisions()
    by_key = {(d["scenario_id"], d["variable"]): d for d in decisions}
    snap = by_key["scenario_001", "snap"]
    assert (snap["evidence"], snap["correct_models"], snap["missing_models"]) == (
        "parse_only",
        2,
        ["m1"],
    )
    assert "exhausted_models" not in snap
    tax = by_key["scenario_074", "federal_income_tax_before_refundable_credits"]
    assert tax["missing_models"] == tax["exhausted_models"] == ["m2"]
    record = {"adjudications": [], "exclusion_decisions": decisions}
    assert drops.verify(record) == NO_VERDICT_KEYS | NEW_DROPS.keys()
    # The audit must record the same exhausted blanks.
    drops.exhausted.clear()
    path = drops.us / "predictions.csv"
    path.write_text(path.read_text().replace("budget_exhausted_at_ceiling", ""))
    with pytest.raises(AdjudicationError, match="audit disagrees"):
        drops.verify(record)


def test_an_answer_near_a_zero_reference_is_named_in_the_record(drops):
    key = ("scenario_072", "state_refundable_credits")
    before = {"adjudications": [], "exclusion_decisions": drops.decisions()}
    drops.answer(key, "m2", "0.75")
    with pytest.raises(AdjudicationError, match=r"scenario_072.*nonzero.*\['m2'\]"):
        drops.decisions()
    with pytest.raises(AdjudicationError, match=r"scenario_072.*nonzero.*\['m2'\]"):
        drops.verify(before)
    decisions = drops.decisions(record_nonzero=True)
    (named,) = [d for d in decisions if "nonzero_models" in d]
    assert (named["scenario_id"], named["nonzero_models"]) == ("scenario_072", ["m2"])
    assert (named["evidence"], named["correct_models"]) == ("all_correct", 3)
    record = {"adjudications": [], "exclusion_decisions": decisions}
    assert drops.verify(record) == NO_VERDICT_KEYS | NEW_DROPS.keys()


@pytest.mark.parametrize("blank", ["NA", "nan", "NaN", "NULL"])
def test_a_saved_blank_is_a_missing_answer(drops, blank):
    """The audit reads each of these as no answer."""
    drops.answer(("scenario_002", "tanf"), "m2", "")
    drops.write()
    path = drops.us / "predictions.csv"
    rows = pd.read_csv(path, dtype=str, keep_default_na=False)
    rows.loc[rows.prediction == "", "prediction"] = blank
    rows.to_csv(path, index=False)
    (tanf,) = (
        d
        for d in no_verdict_decisions(drops.us, drops.cases)
        if d["variable"] == "tanf"
    )
    assert (tanf["evidence"], tanf["missing_models"]) == ("parse_only", ["m2"])


# $101.00000000000001 is a hair over the allowance, and the last three aren't numbers.
@pytest.mark.parametrize("text", ["900", "101.00000000000001", "True", "1_00", "1e999"])
def test_a_wrong_answer_without_its_audit_case_is_refused(drops, text):
    next(e for e in drops.exclusions if e["variable"] == "tanf")["frozen_value"] = 100.0
    for model in drops.models:
        drops.answer(("scenario_002", "tanf"), model, "100")
    drops.write()
    drops.answer(("scenario_002", "tanf"), "m2", text)
    drops.write(audit=False)
    with pytest.raises(AdjudicationError, match=r"scenario_002.*wrong.*\['m2'\]"):
        no_verdict_decisions(drops.us, drops.cases)


@pytest.mark.parametrize("field", ["decision", "decided_on"])
def test_a_drop_that_names_no_ruling_is_refused(drops, field):
    drops.exclusions[-1].pop(field) if field == "decision" else drops.exclusions[
        0
    ].update({field: "2026-12-19"})
    with pytest.raises(AdjudicationError, match="does not name the decision"):
        drops.decisions()


@pytest.mark.parametrize(
    "change, message",
    [
        (lambda d: d[0].update(decision=""), "needs its decision, day, author"),
        (lambda d: d[0].update(decided_on="yesterday"), "needs its decision"),
        (lambda d: d[0].update(reference_verdict="affirmed"), "needs its decision"),
        (lambda d: d[0].update(ruling_key="aaaaaaaa"), "incorrect exclusion decision"),
        (lambda d: d[0].update(judge_model="judge"), "incorrect exclusion decision"),
        (lambda d: d[0].update(grid_sha256="x"), "needs grid_sha256"),
        (lambda d: d[0].update(nonzero_models=[]), "invalid model evidence"),
        (lambda d: d[0].update(exhausted_models=["m0"]), "invalid model evidence"),
        (lambda d: d[0].update(correct_models=2), "inconsistent model counts"),
        (lambda d: d.reverse(), "out of order"),
        (lambda d: d.append(d[-1]), "repeat an output"),
        (lambda d: d.append("text"), "must be a list of items"),
    ],
)
def test_parse_refuses_a_malformed_exclusion_decision(drops, change, message):
    decisions = drops.decisions()
    parse_adjudications({"adjudications": [], "exclusion_decisions": decisions}, "x")
    change(decisions)
    with pytest.raises(AdjudicationError, match=message):
        parse_adjudications(
            {"adjudications": [], "exclusion_decisions": decisions}, "x"
        )


@pytest.mark.parametrize("count", range(len(NO_VERDICT_KEYS) + 1))
def test_the_first_four_need_their_decisions_only_while_excluded(drops, count):
    """Any number of them can go back in the score. The others keep theirs."""
    everything = {"adjudications": [], "exclusion_decisions": drops.decisions()}
    back = set(sorted(NO_VERDICT_KEYS)[:count])
    drops.exclusions = [
        e for e in drops.exclusions if (e["scenario_id"], e["variable"]) not in back
    ]
    still = (NO_VERDICT_KEYS | NEW_DROPS.keys()) - back
    decisions = drops.decisions()
    assert {(d["scenario_id"], d["variable"]) for d in decisions} == still
    record = {"adjudications": [], "exclusion_decisions": decisions}
    parse_adjudications(record, "x")
    assert drops.verify(record) == still
    for scenario, _ in back:
        # A decision doesn't outlive the exclusion.
        with pytest.raises(AdjudicationError, match=f"grid evidence.*{scenario}"):
            drops.verify(everything)
    for k, decision in enumerate(decisions):
        without = [d for i, d in enumerate(decisions) if i != k]
        with pytest.raises(
            AdjudicationError, match=f"grid evidence.*{decision['scenario_id']}"
        ):
            drops.verify({"adjudications": [], "exclusion_decisions": without})
    with pytest.raises(
        AdjudicationError,
        match="missing exclusion decisions" if NO_VERDICT_KEYS - back else "disagree",
    ):
        drops.verify({"adjudications": []})


def test_an_output_back_in_the_score_keeps_no_adjudication_that_excludes_it(drops):
    key = sorted(NO_VERDICT_KEYS)[0]
    drops.exclusions = [
        e for e in drops.exclusions if (e["scenario_id"], e["variable"]) != key
    ]
    record = {
        "adjudications": [_judged_exclusion(key)],
        "exclusion_decisions": drops.decisions(),
    }
    with pytest.raises(AdjudicationError, match=f"decisions disagree on.*{key[0]}"):
        drops.verify(record)


def test_an_output_cannot_have_a_decision_and_an_adjudication(drops):
    record = {
        "adjudications": [_judged_exclusion(("scenario_001", "snap"))],
        "exclusion_decisions": drops.decisions(),
    }
    with pytest.raises(AdjudicationError, match="cannot also be adjudicated"):
        parse_adjudications(record, "x")
