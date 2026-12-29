"""Outputs whose reference depends on an unlisted input are scored for no model."""

import json
import subprocess
from collections import Counter
from pathlib import Path

import pandas as pd
import pytest

from policybench.analysis import (
    _reference_exclusion_payload,
    analyze_no_tools,
    build_dashboard_payload,
)
from policybench.reference_exclusions import (
    FILENAME,
    ReferenceExclusionError,
    exclusion_basis,
    exclusion_keys,
    load_reference_exclusions,
    read_reference_csv,
    scored_reference_for,
    split_reference,
    verify_exclusions_against_reference,
)

ROOT = Path(__file__).resolve().parents[1]
RUN_LABEL = "us_full_run_20260612_policyengine_4_16_1_populace"
RUN_DIR = ROOT / "paper" / "snapshot" / "20260501" / "runs" / RUN_LABEL
RELEASE_20261220_COMMIT = "20fbbb33d9a0e6e46fa0e2ca2ab8385e570210a4"


def _entry(**overrides: object) -> dict:
    entry = {
        "scenario_id": "scenario_001",
        "variable": "ssi",
        "reason_code": "reference_depends_on_unlisted_input",
        "unlisted_input": "meets_ssi_disability_criteria",
        "alternative_reading": "The 'is disabled' fact is read as the SSI criterion.",
        "frozen_value": 0.0,
        "alternative_value": 11928.0,
        "engine_version": "policyengine-us 1.755.4",
        "decided_on": "2026-09-05",
        "decided_by": "developer",
    }
    entry.update(overrides)
    return entry


def _reference() -> pd.DataFrame:
    return pd.DataFrame(
        [
            ("scenario_001", "ssi", 0.0, None),
            ("scenario_001", "snap", 1200.0, None),
            ("scenario_002", "ssi", 500.0, None),
        ],
        columns=["scenario_id", "variable", "value", "impact_weight"],
    )


def test_split_removes_only_excluded_outputs_and_verifies_frozen_values():
    scored, excluded = split_reference(_reference(), [_entry()])
    assert list(zip(scored["scenario_id"], scored["variable"])) == [
        ("scenario_001", "snap"),
        ("scenario_002", "ssi"),
    ]
    assert list(zip(excluded["scenario_id"], excluded["variable"])) == [
        ("scenario_001", "ssi")
    ]
    with pytest.raises(ReferenceExclusionError, match="does not match"):
        verify_exclusions_against_reference(_reference(), [_entry(frozen_value=7.0)])
    with pytest.raises(ReferenceExclusionError, match="not a reference"):
        verify_exclusions_against_reference(
            _reference(), [_entry(scenario_id="scenario_999")]
        )


def test_load_validates_the_record(tmp_path: Path):
    path = tmp_path / FILENAME
    assert load_reference_exclusions(path) == []
    path.write_text(json.dumps({"exclusions": [_entry()]}))
    assert exclusion_keys(load_reference_exclusions(path)) == {("scenario_001", "ssi")}
    path.write_text(json.dumps({"exclusions": [_entry(alternative_value=0.0)]}))
    with pytest.raises(ReferenceExclusionError, match="same reference"):
        load_reference_exclusions(path)
    path.write_text(json.dumps({"exclusions": [_entry(reason_code="vibes")]}))
    with pytest.raises(ReferenceExclusionError, match="reason_code"):
        load_reference_exclusions(path)
    path.write_text(json.dumps({"exclusions": [_entry(), _entry()]}))
    with pytest.raises(ReferenceExclusionError, match="duplicate"):
        load_reference_exclusions(path)
    path.write_text(json.dumps({"exclusions": [_entry(decided_by="")]}))
    with pytest.raises(ReferenceExclusionError, match="missing"):
        load_reference_exclusions(path)


@pytest.mark.parametrize(
    ("field", "value"), [("frozen_value", "nan"), ("alternative_value", "inf")]
)
def test_scored_reference_rejects_nonfinite_exclusion_amount(tmp_path, field, value):
    reference_path = tmp_path / "reference_outputs.csv"
    _reference().to_csv(reference_path, index=False)
    (tmp_path / FILENAME).write_text(
        json.dumps({"exclusions": [_entry(**{field: value})]})
    )

    with pytest.raises(ReferenceExclusionError, match="non-finite values"):
        scored_reference_for(reference_path)


def test_scored_reference_decodes_local_file_url_once(tmp_path):
    root = tmp_path / "reference %20"
    root.mkdir()
    reference_path = root / "reference_outputs.csv"
    _reference().to_csv(reference_path, index=False)
    (root / FILENAME).write_text(json.dumps({"exclusions": [_entry()]}))

    scored, exclusions = scored_reference_for(reference_path.as_uri())

    assert exclusions == [_entry()]
    assert len(scored) == 2


def test_read_reference_csv_checks_exclusion_keys_for_file_url(tmp_path):
    reference_path = tmp_path / "reference_outputs.csv"
    reference_path.write_text("scenario_id,variable,value\n001,ssi,0\n")
    (tmp_path / FILENAME).write_text(
        json.dumps({"exclusions": [_entry(scenario_id="001")]})
    )

    url = reference_path.as_uri()
    assert read_reference_csv(url)["scenario_id"].tolist() == ["001"]
    with pytest.raises(ReferenceExclusionError, match="was parsed as"):
        read_reference_csv(url, dtype={"scenario_id": int})


def test_scored_reference_rejects_nonfinite_excluded_csv_value(tmp_path):
    reference_path = tmp_path / "reference_outputs.csv"
    reference = _reference()
    reference.loc[0, "value"] = float("nan")
    reference.to_csv(reference_path, index=False)
    (tmp_path / FILENAME).write_text(json.dumps({"exclusions": [_entry()]}))

    with pytest.raises(ReferenceExclusionError, match="non-finite reference"):
        scored_reference_for(reference_path)


def test_scoring_ignores_excluded_outputs_symmetrically(tmp_path: Path):
    reference = _reference()
    predictions = pd.DataFrame(
        [
            # Model A matches the frozen reference on the excluded output; B does
            # not. Both are right on everything else, so both must score 100.
            ("a", "scenario_001", "ssi", 0.0),
            ("a", "scenario_001", "snap", 1200.0),
            ("a", "scenario_002", "ssi", 500.0),
            ("b", "scenario_001", "ssi", 11928.0),
            ("b", "scenario_001", "snap", 1200.0),
            ("b", "scenario_002", "ssi", 500.0),
        ],
        columns=["model", "scenario_id", "variable", "prediction"],
    )
    scenarios = pd.DataFrame(
        {
            "scenario_id": ["scenario_001", "scenario_002"],
            "country": ["us", "us"],
            "state": ["WI", "CA"],
            "filing_status": ["SINGLE", "SINGLE"],
            "num_adults": [1, 1],
            "num_children": [0, 0],
            "total_income": [10000.0, 20000.0],
        }
    )
    exclusions = [_entry()]
    scored, excluded = split_reference(reference, exclusions)
    analysis = analyze_no_tools(scored, predictions, scenarios=scenarios)
    payload = build_dashboard_payload(
        scored,
        predictions,
        analysis,
        scenarios,
        policyengine_bundles={"us": {"model_version": "test"}},
        excluded_reference=excluded,
        reference_exclusions=exclusions,
    )
    stats = {row["model"]: row for row in payload["modelStats"]}
    assert stats["a"]["exact"] == stats["b"]["exact"] == 100.0
    assert stats["a"]["n"] == stats["b"]["n"] == 2
    rows = payload["scenarioPredictions"]["scenario_001"]["ssi"]
    assert rows["a"]["scored"] is False and rows["b"]["scored"] is False
    assert rows["b"]["excludedInput"] == "meets_ssi_disability_criteria"
    assert payload["scenarioPredictions"]["scenario_001"]["snap"]["a"]["scored"] is True
    assert [e["variable"] for e in payload["referenceExclusions"]] == ["ssi"]
    # Without the record nothing changes shape and every row is scored.
    plain = build_dashboard_payload(
        reference,
        predictions,
        analyze_no_tools(reference, predictions, scenarios=scenarios),
        scenarios,
        policyengine_bundles={"us": {"model_version": "test"}},
    )
    assert plain["referenceExclusions"] == []
    assert plain["scenarioPredictions"]["scenario_001"]["ssi"]["b"]["scored"] is True
    assert plain["modelStats"][0]["n"] == 3


@pytest.fixture(scope="module")
def release_20261220(tmp_path_factory) -> Path:
    """Release dashboard-data-20261220's references and exclusion record, from git."""
    run = tmp_path_factory.mktemp("20261220")
    for name in ("reference_outputs.csv", FILENAME):
        path = (RUN_DIR / name).relative_to(ROOT).as_posix()
        blob = subprocess.run(
            ["git", "-C", str(ROOT), "show", f"{RELEASE_20261220_COMMIT}:{path}"],
            check=True,
            capture_output=True,
        ).stdout
        (run / name).write_bytes(blob)
    return run


def test_frozen_snapshot_carries_the_exclusion_record(release_20261220):
    """This tree's record is release 20261220's, less what a later release returned to
    scoring and with what it took out."""
    before = exclusion_keys(load_reference_exclusions(release_20261220 / FILENAME))
    meta = json.loads((RUN_DIR / "reference_outputs.csv.meta.json").read_text())
    for revision in meta["revisions"]:
        if revision["date"] > "2026-12-20":
            before |= exclusion_keys(revision["new_exclusions"])
            before -= exclusion_keys(revision["returned_exclusions"])
    scored, exclusions = scored_reference_for(RUN_DIR / "reference_outputs.csv")
    assert exclusion_keys(exclusions) == before
    reference = pd.read_csv(RUN_DIR / "reference_outputs.csv")
    assert len(scored) == len(reference) - len(exclusions)
    verify_exclusions_against_reference(reference, exclusions)


def test_release_20261220_carries_its_exclusion_record(release_20261220):
    scored, exclusions = scored_reference_for(
        release_20261220 / "reference_outputs.csv"
    )
    # 52 through release 20260922c; the 2026-09-29 engine upgrade added three
    # unlisted-input records (taxability of a state and local tax refund), and
    # the audit excluded one more on review (scenario_023's head Medicaid
    # eligibility, which turns on the SSA disability definition). The
    # 2026-10-05 audits added eight unlisted-input records: three federal
    # income tax outputs whose SALT deduction takes the engine's estimate of
    # state income tax withheld (reference_audit/2026-10-05), scenario_114's
    # Virginia income tax, whose itemized deductions start from a federal
    # medical deduction that counts a modeled Medicare Part B premium
    # (reference_audit/2026-10-05-medicare-part-b), and four
    # payroll tax outputs that count an employee share of a state paid-leave
    # or disability premium the employer may but need not deduct
    # (reference_audit/2026-10-05-payroll). The 2026-10-06 rulings (d1022,
    # d994) added ten: four engine defects the reference adversary confirmed,
    # two scope cells, and Louisiana's two 2026 state income tax outputs, whose
    # standard deduction Louisiana published after the freeze. The 2026-10-10
    # move to policyengine-us 2.38.6 regenerated the outputs whose defects
    # that release fixes, the four 2026-10-06 defects and 14 2026-09-22
    # engine-defect records, and excluded two Indiana county income tax
    # outputs it moves onto a county no prompt states. The 2026-10-13 move to
    # policyengine-us 2.41.0 regenerated nine more 2026-09-22 engine-defect
    # records and excluded nothing new, and so did the 2026-10-23 move to
    # policyengine-us 2.60.0. The 2026-11-01 ruling (d2180) added one
    # unlisted-input record on 2.60.0: scenario_122's Minnesota refundable
    # credits, whose renter's credit turns on a Certificate of Rent Paid no
    # prompt states (reference_audit/2026-10-29-mn-renters-crp).
    # The 2026-12-18 move to policyengine-us 2.238.19 (d4418 / d4067) added 93
    # unlisted-input records (91 unchanged alternative readings + 2 Wisconsin
    # Form 1 outputs under #11879).
    assert len(exclusions) == 143
    reasons = Counter(e["reason_code"] for e in exclusions)
    assert reasons == Counter(
        {
            "reference_engine_defect": 5,
            "reference_depends_on_unlisted_input": 136,
            "reference_law_published_after_freeze": 2,
        }
    )
    assert Counter(e["engine_version"] for e in exclusions) == Counter(
        {
            "policyengine-us 1.755.4": 29,
            "policyengine-us 2.15.17": 18,
            "policyengine-us 2.38.6": 2,
            "policyengine-us 2.60.0": 1,
            "policyengine-us 2.238.19": 93,
        }
    )
    assert Counter(e["decided_on"] for e in exclusions) == Counter(
        {
            "2026-09-05": 11,
            "2026-09-22": 18,
            "2026-09-29": 4,
            "2026-10-05": 8,
            "2026-10-06": 6,
            "2026-10-10": 2,
            "2026-11-01": 1,
            "2026-12-18": 93,
        }
    )
    inputs = {
        e["unlisted_input"]
        for e in exclusions
        if e["reason_code"] == "reference_depends_on_unlisted_input"
    }
    assert {
        "meets_ssi_disability_criteria",
        "months_receiving_social_security_disability",
    } <= inputs
    october = {
        (e["scenario_id"], e["variable"]): e
        for e in exclusions
        if e["decided_on"] == "2026-10-05"
    }
    assert set(october) == {
        ("scenario_022", "federal_income_tax_before_refundable_credits"),
        ("scenario_081", "federal_income_tax_before_refundable_credits"),
        ("scenario_114", "federal_income_tax_before_refundable_credits"),
        ("scenario_114", "state_income_tax_before_refundable_credits"),
        ("scenario_032", "payroll_tax"),
        ("scenario_043", "payroll_tax"),
        ("scenario_081", "payroll_tax"),
        ("scenario_082", "payroll_tax"),
    }
    assert {e["reason_code"] for e in october.values()} == {
        "reference_depends_on_unlisted_input"
    }
    assert {e["engine_version"] for e in october.values()} == {
        "policyengine-us 2.15.17"
    }
    reference = pd.read_csv(release_20261220 / "reference_outputs.csv")
    assert len(scored) == len(reference) - len(exclusions)
    verify_exclusions_against_reference(reference, exclusions)


def _later_law_entry(**overrides: object) -> dict:
    return _defect_entry(
        **{
            "reason_code": "reference_law_published_after_freeze",
            "root_cause": "r13_snap_fy2027_parameters",
            "published": "USDA-FNS FY2027 SNAP COLA memo, 2026-08-21",
            **overrides,
        }
    )


def _defect_entry(**overrides: object) -> dict:
    entry = {
        "scenario_id": "scenario_001",
        "variable": "snap",
        "reason_code": "reference_engine_defect",
        "root_cause": "r15_snap_mortgage_interest",
        "defect": "SNAP shelter costs leave out the listed mortgage interest",
        "law": "7 CFR 273.9(d)(6)(ii)(A)",
        "alternative_reading": "Mortgage payments, including interest, count.",
        "frozen_value": 1200.0,
        "alternative_value": 1956.24,
        "engine_version": "policyengine-us 1.755.4",
        "upstream": "PolicyEngine/policyengine-us#0000",
        "decided_on": "2026-09-22",
        "decided_by": "developer",
    }
    entry.update(overrides)
    return entry


def test_engine_defect_entries_validate_and_name_their_root_cause(tmp_path):
    path = tmp_path / FILENAME
    path.write_text(json.dumps({"exclusions": [_entry(), _defect_entry()]}))
    entries = load_reference_exclusions(path)
    assert [exclusion_basis(e) for e in entries] == [
        "meets_ssi_disability_criteria",
        "r15_snap_mortgage_interest",
    ]
    scored, excluded = split_reference(_reference(), entries)
    assert len(scored) == 1 and len(excluded) == 2


def test_a_corrected_value_worked_out_from_the_law_says_so_on_the_board():
    """The board credits a defect's or a later law's other value to the engine unless
    the record gives another source, and an unlisted input's never gains the field."""
    by_law = "20% of a federal credit of $500"
    for source, shown in (
        (None, None),
        ("policyengine-us 1.755.4", None),
        (by_law, by_law),
    ):
        for made in (_defect_entry, _later_law_entry):
            entry = made(**({"alternative_source": source} if source else {}))
            assert _reference_exclusion_payload(entry).get("alternativeSource") == shown
    entry = _entry(alternative_source="reviewed legal reading")
    assert "alternativeSource" not in _reference_exclusion_payload(entry)


def test_no_published_exclusion_changes_on_the_board():
    """No record decided by the 2026-12-20 release gives such a source, so none gains
    the field."""
    for entry in load_reference_exclusions(RUN_DIR / FILENAME):
        if entry["decided_on"] <= "2026-12-20":
            assert "alternativeSource" not in _reference_exclusion_payload(entry)


def test_engine_defect_entries_require_the_defect_fields(tmp_path):
    path = tmp_path / FILENAME
    for field in ("root_cause", "defect", "law", "upstream"):
        path.write_text(json.dumps({"exclusions": [_defect_entry(**{field: ""})]}))
        with pytest.raises(ReferenceExclusionError, match=field):
            load_reference_exclusions(path)
    # An unlisted-input entry still needs its input; a defect entry does not.
    path.write_text(json.dumps({"exclusions": [_entry(unlisted_input="")]}))
    with pytest.raises(ReferenceExclusionError, match="unlisted_input"):
        load_reference_exclusions(path)


def test_later_law_entries_name_what_was_published(tmp_path):
    path = tmp_path / FILENAME
    entry = _defect_entry(
        reason_code="reference_law_published_after_freeze",
        root_cause="r13_snap_fy2027_parameters",
        published="USDA-FNS FY2027 SNAP COLA memo, 2026-08-21",
        law="7 U.S.C. 2012(u), 2017(a)",
        upstream="",
    )
    path.write_text(json.dumps({"exclusions": [entry]}))
    assert exclusion_basis(load_reference_exclusions(path)[0]) == (
        "r13_snap_fy2027_parameters"
    )
    path.write_text(json.dumps({"exclusions": [entry | {"published": ""}]}))
    with pytest.raises(ReferenceExclusionError, match="published"):
        load_reference_exclusions(path)
