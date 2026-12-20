"""Unit tests for the Gemini Helium release driver, freezer, run gates, and dating."""

from __future__ import annotations

import copy
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import date_helium_judge_verdicts as dating  # noqa: E402
import finish_helium as driver  # noqa: E402
import freeze_helium as freeze  # noqa: E402
import run_gates_helium as gates  # noqa: E402


def test_helium_driver_pins_and_queued_wording_binding():
    assert driver.BASE_TAG == "dashboard-data-20261219"
    assert driver.BASE_MODELS == 59
    assert driver.BOARD_MODELS == 60
    assert driver.BASE_EXCLUSIONS == 143
    assert driver.RELEASE_EXCLUSIONS == 143
    assert driver.RELEASE_SCORED == 1841
    assert driver.BASE_ENGINE == "policyengine-us 2.238.19"
    assert driver.RELEASE_ENGINE == "policyengine-us 2.239.12"
    assert driver.UPGRADED_CASES == frozenset({"us__scenario_100__tanf"})
    # Step 1 of docs/queued_wording.md: index 2 stays sweep_timing.json,
    # docs/queued_wording.json is appended at the end.
    assert driver.REPOSITORY_INPUT_FILES[2] == Path(
        "reference_audit/2026-12-20-engine-upgrade/verification/sweep_timing.json"
    )
    assert driver.REPOSITORY_INPUT_FILES[-1] == Path("docs/queued_wording.json")
    hashes = driver.repository_input_hashes(ROOT)
    assert "docs/queued_wording.json" in hashes


def test_queued_wording_staging_loader_and_restoration_exemption(tmp_path):
    pending = driver.pending_queued_amendments()
    assert len(pending) == 12
    assert len(driver.queued_reworded_notes()) == 12

    # Idempotent staging preserves any own amendment after the queued items.
    own = {
        "case_id": "us__scenario_000__snap",
        "field": "case_annotation",
        "old": "old phrase",
        "new": "new phrase",
        "reason": "own test amendment",
    }
    (tmp_path / driver.AMENDMENTS).write_text(
        json.dumps({"note": "Own note.", "amendments": [own]})
    )
    driver.stage_queued_amendments(tmp_path)
    first = json.loads((tmp_path / driver.AMENDMENTS).read_text())
    driver.stage_queued_amendments(tmp_path)
    second = json.loads((tmp_path / driver.AMENDMENTS).read_text())
    assert first == second
    assert len(second["amendments"]) == 13
    assert second["amendments"][:12] == pending
    assert second["amendments"][-1] == own
    assert "docs/queued_wording.json" in second["note"]

    # Step 3: load_amendments accepts queued items on non-rejudged cases,
    # while refusing arbitrary non-rejudged amendments.
    loaded = driver.load_amendments(tmp_path, frozenset({"us__scenario_000__snap"}))
    assert len(loaded) == 13
    with pytest.raises(SystemExit, match="was not re-judged"):
        driver.load_amendments(tmp_path, frozenset())

    # Step 4: base_restoration_problems exempts ONLY caseAnnotation on reworded_notes.
    case = pending[0]["case_id"]
    _, scenario, variable = case.split("__", 2)
    base_cell = {
        "prediction": 0.0,
        "exact": False,
        "failureSource": "prompt_ambiguity",
        "failureSubtype": "state_local_rule",
        "caseAnnotation": "old note",
    }
    live = {
        "countries": {
            "us": {
                "country": "us",
                "scenarios": [],
                "policyengineBundles": {},
                "globalWeights": {},
                "referenceExclusions": [],
                "heatmap": [],
                "scenarioPredictions": {scenario: {variable: {"gpt-6-sol": base_cell}}},
            }
        }
    }
    reworded = copy.deepcopy(live)
    reworded["countries"]["us"]["scenarioPredictions"][scenario][variable]["gpt-6-sol"][
        "caseAnnotation"
    ] = "new note"
    assert driver.base_restoration_problems(reworded, live, {"gpt-6-sol"}) != []
    assert (
        driver.base_restoration_problems(
            reworded,
            live,
            {"gpt-6-sol"},
            reworded_notes=frozenset({case}),
        )
        == []
    )
    # Changing a class field on a reworded-only case is still refused.
    reworded["countries"]["us"]["scenarioPredictions"][scenario][variable]["gpt-6-sol"][
        "failureSource"
    ] = "llm_error"
    assert (
        driver.base_restoration_problems(
            reworded,
            live,
            {"gpt-6-sol"},
            reworded_notes=frozenset({case}),
        )
        != []
    )


def test_seed_digest_skips_base_developer_resolved_cases(tmp_path):
    cases = tmp_path / "cases"
    for name in sorted(driver.BASE_DEVELOPER_RESOLVED_CASES):
        d = cases / name
        d.mkdir(parents=True)
        (d / "prompt.md").write_text("prompt")
    normal = cases / "us__scenario_001__snap"
    normal.mkdir(parents=True)
    (normal / "prompt.md").write_text("p1")
    (normal / "verdict.json").write_text("{}")

    seed = driver.seed_digest(tmp_path)
    assert list(seed) == ["us__scenario_001__snap"]

    # Unexpectedly judged developer-resolved case in seed is refused.
    la = cases / sorted(driver.BASE_DEVELOPER_RESOLVED_CASES)[0]
    (la / "verdict.json").write_text("{}")
    with pytest.raises(SystemExit, match="unexpectedly judged"):
        driver.seed_digest(tmp_path)


def test_freeze_versions_and_committed_amendments_step6(tmp_path):
    base_versions = json.loads(driver.base_commit_blob(freeze.VERSIONS))
    exclusions = driver.base_exclusion_record()["exclusions"]
    updated = freeze.release_versions(base_versions, exclusions, "2026-12-19")
    assert updated["versions"][0]["description"].endswith(" - 60 models")
    assert "93 from 2.238.19" in updated["versions"][0]["description"]
    assert freeze.release_versions(updated, exclusions, "2026-12-19") == updated

    # Step 6: committed_amendments names the release tag in its trail note.
    pending = driver.pending_queued_amendments()
    (tmp_path / driver.AMENDMENTS).write_text(
        json.dumps({"note": "Queued prompt_ambiguity wording.", "amendments": pending})
    )
    merged = json.loads(freeze.committed_amendments(tmp_path))
    assert f"release {driver.RELEASE_TAG}'s wording amendments" in merged["note"]
    assert merged["amendments"][-12:] == pending


def test_dating_fills_december_18_wave_from_pr425(tmp_path, monkeypatch):
    base = dating.base_evidence()
    assert list(base["wave_releases"]) == dating.BASE_WAVES
    assert base["wave_releases"]["2026-12-18"]["commit"] is None
    monkeypatch.setattr(driver, "load_spec", lambda: {"triage_adjudications": []})
    after = dating.updated_evidence(base, tmp_path, driver.base_adjudication_record())
    filled = after["wave_releases"]["2026-12-18"]
    assert filled["commit"] == driver.BASE_COMMIT
    assert filled["pull_request"] == 425
    assert filled["release"] == "dashboard-data-20261219"
    assert filled["committed_on"] == "2026-12-19"
    # Every 2026-12-18 decision gets a published verdict record.
    w18_cases = [
        dating.case_id(e)
        for e in driver.base_adjudication_record()["adjudications"]
        if e["adjudicated_on"] == "2026-12-18"
    ]
    assert len(w18_cases) == 91
    assert all("published" in after["cases"][c] for c in w18_cases)
    assert (
        dating.updated_evidence(after, tmp_path, driver.base_adjudication_record())
        == after
    )


def test_run_gates_enforces_d4438_cap():
    spec = driver.load_spec()
    gates.validate_spec(spec, driver.MODELS, gates.RULING_CAPS)
    bad = copy.deepcopy(spec)
    bad["caps"]["d4438"]["cap_usd"] = 50.0
    with pytest.raises(gates.GateError):
        gates.validate_spec(bad, driver.MODELS, gates.RULING_CAPS)


def _freeze_snapshot_audit_note(annotation_row_count: int) -> str:
    """Evaluate the exact audit_annotation_artifacts.note expression in
    scripts/freeze_snapshot.py for DEVELOPER_RESOLUTIONS=None."""
    import ast

    tree = ast.parse((ROOT / "scripts/freeze_snapshot.py").read_text())
    for node in ast.walk(tree):
        if not isinstance(node, ast.Dict):
            continue
        for key, value in zip(node.keys, node.values):
            if (
                isinstance(key, ast.Constant)
                and key.value == "audit_annotation_artifacts"
                and isinstance(value, ast.Dict)
            ):
                for subkey, subval in zip(value.keys, value.values):
                    if isinstance(subkey, ast.Constant) and subkey.value == "note":
                        expr = ast.Expression(subval)
                        ast.fix_missing_locations(expr)
                        return eval(
                            compile(expr, "scripts/freeze_snapshot.py", "eval"),
                            {"__builtins__": {}},
                            {
                                "annotation_row_count": annotation_row_count,
                                "DEVELOPER_RESOLUTIONS": None,
                            },
                        )
    raise AssertionError("audit_annotation_artifacts.note not found in freeze_snapshot")


def _flatten_str_expr(node) -> str | None:
    """Flatten a Python string literal, f-string, or ``+`` concatenation."""
    import ast

    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if isinstance(node, ast.JoinedStr):
        return "".join(
            part.value
            if isinstance(part, ast.Constant) and isinstance(part.value, str)
            else "{}"
            for part in node.values
        )
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        left, right = _flatten_str_expr(node.left), _flatten_str_expr(node.right)
        if left is not None and right is not None:
            return left + right
    return None


def _python_string_literals(path: Path) -> list[str]:
    """Return every string constant, f-string, and literal ``+`` expression in
    a Python module (including implicit adjacent literal concatenation)."""
    import ast

    tree = ast.parse(path.read_text())
    strings: list[str] = []
    for node in ast.walk(tree):
        text = _flatten_str_expr(node)
        if text is not None:
            strings.append(text)
    return strings


def _has_unconditional_within_basis_boilerplate(path: Path) -> bool:
    needle = "no score changes at the exact-match tolerance"
    return any(
        needle in " ".join(text.split()).lower()
        for text in _python_string_literals(path)
    )


def test_manifest_and_freeze_snapshot_document_budget_exhausted_at_ceiling():
    """Both scripts/freeze_snapshot.py and the committed snapshot manifest note
    match verbatim and enumerate all scored failure_source classes, the
    excluded-output qualifier, and zero reference-suspect rows."""
    import csv

    manifest = json.loads((ROOT / "paper/snapshot/20260501/manifest.json").read_text())
    note = manifest["audit_annotation_artifacts"]["note"]
    ann_path = (
        ROOT
        / manifest["audit_annotation_artifacts"]["path"]
        / "us_audit_row_annotations.csv"
    )
    with ann_path.open() as fh:
        row_count = sum(1 for _ in csv.DictReader(fh))
    generated_note = _freeze_snapshot_audit_note(row_count)
    assert note == generated_note

    for needle in (
        "llm_error",
        "parse_contract_failure",
        "budget_exhausted_at_ceiling",
        "excluded-output rows carry descriptive exclusion classes unless "
        "unparsed or ceiling-exhausted",
        "zero rows are reference-suspect",
    ):
        assert needle in note
    assert (
        "Row-level failure_source values are llm_error for substantive misses "
        "and parse_contract_failure" not in note
    )


def test_20261220_upgrade_erratum_and_future_builder_within_basis_guard():
    """The 2026-12-20 audit keeps its pinned builder/sidecar byte-exact and
    documents the within_basis erratum in README.md; any future upgrade builder
    is barred from claiming within-$1 moves cause no exact-match score changes."""
    import hashlib

    audit = ROOT / "reference_audit/2026-12-20-engine-upgrade"
    builder_path = audit / "scripts/build_references_upgrade.py"
    builder_sha = hashlib.sha256(builder_path.read_bytes()).hexdigest()
    meta_sha = hashlib.sha256(
        (audit / "reference-build/reference_outputs.csv.meta.json").read_bytes()
    ).hexdigest()
    assert builder_sha == driver.REFERENCE_BUILDER_SHA256
    assert (
        meta_sha == driver.RELEASE_REFERENCE_SHA256["reference_outputs.csv.meta.json"]
    )

    readme = (audit / "README.md").read_text()
    assert "## Erratum" in readme
    for needle in (
        "within_basis",
        "claude-fable-5.2",
        "gpt-6-astra",
        "132efe07",
        "60d3befe",
    ):
        assert needle in readme

    # Positive control: the AST-level detector MUST flag the pinned 2026-12-20
    # builder (whose within_basis splits the phrase across adjacent literals).
    assert _has_unconditional_within_basis_boilerplate(builder_path)

    # Any upgrade audit strictly newer than 2026-12-20 must not reuse the
    # unconditional "no score changes at the exact-match tolerance" boilerplate.
    for path in sorted(
        (ROOT / "reference_audit").glob("*/scripts/build_references_upgrade.py")
    ):
        folder = path.parents[1].name
        if folder > "2026-12-20-engine-upgrade":
            assert not _has_unconditional_within_basis_boilerplate(path), folder
