"""Freeze routing and release identity for the direct OpenAI addition."""

import json
import sys
from collections import Counter
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import freeze_gpt63astra as freeze  # noqa: E402
import freeze_snapshot  # noqa: E402

d = freeze.driver


def test_freeze_recognizes_the_builder_and_serving_path(monkeypatch):
    from policybench import paper_results as paper

    assert freeze.BOARD_MODELS == 59
    spec = d.load_spec()
    spec["ruled_adjudications_written_on"] = spec["snapshot_date"]
    spec["triage_adjudications_written_on"] = spec["snapshot_date"]
    monkeypatch.setattr(d, "load_spec", lambda: spec)
    assert freeze.release_spec(d.RELEASE_TAG)["base_tag"] == d.BASE_TAG
    assert any(
        b.startswith(f"{d.REFERENCE_AUDIT}/scripts/")
        for b in freeze_snapshot.UPGRADE_BUILDERS
    )
    assert str(d.REFERENCE_AUDIT) in paper.OCTOBER_UPGRADE_AUDITS
    assert [b.split("/scripts/")[0] for b in freeze_snapshot.UPGRADE_BUILDERS] == list(
        paper.OCTOBER_UPGRADE_AUDITS
    )
    idx = paper.OCTOBER_UPGRADE_AUDITS.index(str(d.REFERENCE_AUDIT))
    assert paper.OCTOBER_UPGRADE_AUDITS[idx - 1].endswith("2026-12-17-engine-upgrade")
    assert paper.CHANGE_CAUSE_LABELS["nj_childless_eitc_10525"] == (
        "New Jersey's earned income tax credit for childless filers over 64"
    )
    assert paper.MODEL_DISPLAY_NAMES["gpt-6.3-astra"] == "GPT-6.3 Astra"
    assert "Form 1" in paper.CHANGE_CAUSE_LABELS["wi_standard_deduction_11879"]
    pins = json.loads(d.INPUT_PINS.read_bytes())
    monkeypatch.setattr(d, "head_blob", lambda _: json.dumps(pins).encode())
    assert freeze.evidence_runs() == {"gpt63astra": "gpt63-runs/astra"}
    pins["inputs"]["gpt63astra"]["run"] = "gpt63-runs/gpt63astra/run"
    with pytest.raises(SystemExit):
        freeze.evidence_runs()


def test_published_revision_and_timing_follow_the_snapshot_sidecar():
    from policybench import paper_results as paper

    published = paper.PaperResults()
    meta = json.loads((d.SNAPSHOT / d.META_NAME).read_text())
    last = [r for r in meta["revisions"] if r["kind"] == "engine_upgrade"][-1]
    assert published.last_engine_upgrade.revision == last
    audit = last["builder"].split("/scripts/")[0]
    assert published.engine_upgrade_audit_dir == audit
    timing = ROOT / audit / "verification/sweep_timing.json"
    assert published.engine_upgrade_timing == json.loads(timing.read_text())


@pytest.mark.parametrize("mode", [[], ["--dry-run"], ["--finalize"]])
def test_freeze_refuses_unset_before_touching_the_stage(mode, tmp_path, monkeypatch):
    monkeypatch.setattr(d, "PUBLICATION_CHECK_SHA256", d.UNSET)
    with pytest.raises(SystemExit, match="PUBLICATION_CHECK_SHA256"):
        freeze.main(["--stage-dir", str(tmp_path), *mode])


def test_live_description_keeps_the_base_exclusions():
    versions = json.loads(d.base_commit_blob(freeze.VERSIONS))
    live = next(
        item
        for item in versions["versions"]
        if item["artifact"].get("pointer") == "live"
    )
    records = d.base_exclusion_record()["exclusions"]
    new = freeze.count_exclusions(live["description"], records)
    version = d.RELEASE_ENGINE.removeprefix(d.ENGINE_PREFIX)
    assert d.RELEASE_ENGINE in new and f"the 18 that move on {version}" in new
    assert freeze.count_exclusions(new, records) == new


def test_freeze_rejects_undated_or_conflicting_rulings(monkeypatch):
    spec = d.load_spec()
    spec["ruled_adjudications_written_on"] = None
    monkeypatch.setattr(d, "load_spec", lambda: spec)
    with pytest.raises(SystemExit, match="ruled_adjudications_written_on"):
        freeze.release_spec(d.RELEASE_TAG)
    spec["ruled_adjudications_written_on"] = spec["snapshot_date"]
    spec["triage_adjudications_written_on"] = "2026-12-03"
    with pytest.raises(SystemExit, match="Inconsistent"):
        freeze.release_spec(d.RELEASE_TAG)
    with pytest.raises(SystemExit, match="snapshot date"):
        freeze.release_spec("dashboard-data-20261213")


def test_release_versions_require_exact_fifth_engine_count():
    base = json.loads(d.base_commit_blob(freeze.VERSIONS))
    prior = d.base_exclusion_record()["exclusions"]
    new = [{"engine_version": d.RELEASE_ENGINE} for _ in range(d.NEW_EXCLUSIONS)]
    release = freeze.release_versions(base, prior + new, "2026-12-18")
    assert release["versions"][1:] == base["versions"][1:]
    text = release["versions"][0]["description"]
    version = d.RELEASE_ENGINE.removeprefix(d.ENGINE_PREFIX)
    assert f"{d.NEW_EXCLUSIONS} from {version}" in text
    assert f"the {d.RELEASE_EXCLUSIONS} excluded outputs" in text
    assert freeze.release_versions(release, prior + new, "2026-12-18") == release
    for other in (prior[0]["engine_version"], "unknown"):
        new[0]["engine_version"] = other
        with pytest.raises(SystemExit, match="decision engine"):
            freeze.release_versions(base, prior + new, "2026-12-18")


def test_manifest_exclusion_counts_checked_independently():
    from policybench.reference_exclusions import ENGINE_DEFECT, exclusion_basis

    records = d.base_exclusion_record()["exclusions"] + [
        {"reason_code": "reference_depends_on_unlisted_input", "unlisted_input": "x"}
        for _ in range(d.NEW_EXCLUSIONS)
    ]
    summary = {
        "by_unlisted_input": dict(
            Counter(
                exclusion_basis(r) for r in records if r["reason_code"] != ENGINE_DEFECT
            )
        ),
        "outputs": len(records),
        "scored_outputs_per_model": d.BASE_OUTPUTS - len(records),
    }
    freeze.verify_exclusion_summary(summary, records)
    for field in summary:
        with pytest.raises(SystemExit, match="exclusion summary"):
            freeze.verify_exclusion_summary({**summary, field: 0}, records)
    assert not freeze.manifest_problems(
        {"reference_exclusions": {"by_unlisted_input": {"x": 0}}},
        {"reference_exclusions": {"by_unlisted_input": {"x": 1}}},
    )
    for field in ("note", "file", "by_engine_defect_root_cause"):
        assert freeze.manifest_problems(
            {"reference_exclusions": {field: "base"}},
            {"reference_exclusions": {field: "changed"}},
        )


def test_corrected_cases_have_no_active_verdict_requirement(tmp_path):
    items = [
        {"case_id": case, "parse_failure_only": False}
        for case in sorted(d.RESOLVED_CASES | {"kept"})
    ]
    (tmp_path / "cases.jsonl").write_text("\n".join(map(json.dumps, items)))
    assert freeze.judged_cases(tmp_path) == ["kept"]


def test_freezer_requires_pinned_incumbent_routing_before_writes(tmp_path, monkeypatch):
    import pandas as pd

    from policybench.model_cards import openrouter_routing_for

    serving = freeze.base_serving_config()
    model = "ergo-1.0"
    old = serving["models"][model]["evidence"]
    pins = json.loads(d.base_commit_blob(Path("docs/ergo/input_pins.json")))["inputs"][
        "ergo"
    ]
    assert pins["sha256"]["predictions.csv"] == old["source_predictions_sha256"]
    assert old["treatment_fingerprint"][
        "openrouter_provider"
    ] == openrouter_routing_for(serving["models"][model]["provider_id"])

    class FixtureRoot:
        def __truediv__(self, path):
            assert path == "results/local"
            return tmp_path

    source = tmp_path / pins["run"]
    source.mkdir(parents=True)
    monkeypatch.setattr(freeze, "ROOT", FixtureRoot())
    monkeypatch.setattr(
        d, "base_commit_blob", lambda _: json.dumps({"inputs": {"ergo": pins}}).encode()
    )
    frame = pd.DataFrame(
        [
            dict.fromkeys(freeze_snapshot.PREDICTION_EVIDENCE_COLUMNS, "1")
            | {"model": model}
        ]
    )
    with pytest.raises(SystemExit, match="ergo-1.0"):
        freeze.incumbent_evidence(
            freeze_snapshot, serving, frame, d.SNAPSHOT / "scenarios.csv"
        )
    state_path = source / "run_state.json"
    state_path.write_text(
        json.dumps(
            {"model": model, "treatment_fingerprint": old["treatment_fingerprint"]}
        )
    )
    frame.to_csv(source / "predictions.csv", index=False)
    for name in pins["sha256"]:
        pins["sha256"][name] = d.digest(source / name)
    assert freeze.incumbent_evidence(
        freeze_snapshot, serving, frame, d.SNAPSHOT / "scenarios.csv"
    ) == {model: str(state_path)}
    frame.loc[0, "prediction"] = "9"
    with pytest.raises(SystemExit, match="ergo-1.0"):
        freeze.incumbent_evidence(
            freeze_snapshot, serving, frame, d.SNAPSHOT / "scenarios.csv"
        )
    state_path.write_text("{}")
    with pytest.raises(SystemExit, match="ergo-1.0"):
        freeze.incumbent_evidence(
            freeze_snapshot, serving, frame, d.SNAPSHOT / "scenarios.csv"
        )
