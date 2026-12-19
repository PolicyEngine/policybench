"""Ergo published the last open wave. Astra can only append its own."""

import copy
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import date_gpt63astra_judge_verdicts as dating  # noqa: E402

d = dating.driver


def test_no_new_wave_is_an_exact_round_trip(tmp_path, monkeypatch):
    base = dating.base_evidence()
    assert list(base["wave_releases"]) == dating.BASE_WAVES
    assert all(x["commit"] for x in base["wave_releases"].values())
    monkeypatch.setattr(d, "load_spec", lambda: {"triage_adjudications": []})
    assert dating.updated_evidence(base, tmp_path, d.base_adjudication_record()) == base
    assert (
        dating.OUT.name
        == f"judge_verdicts_{dating.release_day_label(d.RELEASE_TAG)}.json"
    )
    for section in ("wave_releases", "cases"):
        changed = copy.deepcopy(base)
        changed[section][next(iter(base[section]))] = {}
        with pytest.raises(SystemExit):
            dating.updated_evidence(changed, tmp_path, d.base_adjudication_record())


def test_a_new_wave_preserves_december_3(monkeypatch):
    old = d.base_adjudication_record()["date_conventions"]
    day = d.load_spec()["snapshot_date"]
    monkeypatch.setattr(
        d, "load_spec", lambda: {"triage_adjudications_written_on": day}
    )
    assert d.release_date_conventions(old) == old
    updated = d.release_date_conventions(old, d.DecisionWave(day, False, True))
    assert f"2026-11-11, 2026-12-03 or {day})" in updated
    assert dating.recorded_written_day({"date_conventions": updated}, day) == day


def test_dating_refuses_unset_pins_before_reading_the_stage(tmp_path, monkeypatch):
    monkeypatch.setattr(d, "BUILD_RECEIPT_SHA256", d.UNSET)
    with pytest.raises(SystemExit, match="BUILD_RECEIPT_SHA256"):
        dating.main(["--stage-dir", str(tmp_path)])


@pytest.fixture
def wave(monkeypatch):
    day = "2026-12-18"
    key = {
        "scenario_id": "scenario_064",
        "variable": "state_income_tax_before_refundable_credits",
    }
    previous = {**key, "adjudicated_on": "2026-12-03", "reasoning": "prior ruling"}
    spec = d.load_spec()
    spec.update(
        ruled_decided_on=day,
        ruled_adjudications_written_on=day,
        triage_adjudications_written_on=day,
        restated_adjudications=[key],
    )
    ruled = [
        {"scenario_id": sid, "variable": var, "decision": "d4418"}
        for sid, var in sorted(dating.NO_VERDICT_KEYS)
    ] + [{**key, "decision": "d4418"}]
    monkeypatch.setattr(d, "ruled_exclusions", lambda: ruled)
    monkeypatch.setattr(d, "base_adjudications", lambda: [previous])
    monkeypatch.setattr(d, "load_spec", lambda: spec)
    record = {
        "adjudications": [
            {
                **key,
                "country": "us",
                "adjudicated_on": day,
                "adjudicator": "developer",
                "decision": "d4418",
                "excluded_from_scoring": True,
                "reference_verdict": "unlisted_input",
                "previous_adjudication": copy.deepcopy(previous),
            },
            *[dict(item, country="us") for item in d.triage_items(spec)],
        ],
        "date_conventions": d.release_date_conventions(
            d.base_adjudication_record()["date_conventions"],
            d.decision_wave(d.triage_items(spec)),
        ),
    }
    return spec, record


def test_ruled_and_triage_shared_day_preserves_published_waves(
    wave, tmp_path, monkeypatch
):
    spec, record = wave
    assert dating.EVIDENCE != dating.BASE_EVIDENCE
    assert dating.EVIDENCE.parent.parent == d.ROOT / d.REFERENCE_AUDIT
    assert dating.new_waves(record) == {"2026-12-18": "2026-12-18"}
    base = dating.base_evidence()
    for item in record["adjudications"]:
        item.update(
            judge_model="claude-opus-5",
            judged_on_utc="2026-09-02",
            judge_failure_source="llm_error",
            judge_failure_subtype="state_local_rule",
        )
    verdict = {
        "case_failure_source": "llm_error",
        "case_failure_subtype": "state_local_rule",
        "reference_suspect": False,
    }
    meta = {
        "judge_model_requested": "opus",
        "judge_model_reported": ["claude-opus-5"],
        "judged_at_utc": "2026-09-02T12:00:00Z",
        "verdict_sha256": "b" * 64,
    }
    monkeypatch.setattr(dating, "bound_verdict", lambda _: (verdict, meta))
    after = dating.updated_evidence(base, tmp_path, record)
    for day in dating.BASE_WAVES:
        assert after["wave_releases"][day] == base["wave_releases"][day]
    assert list(after["wave_releases"])[-1] == spec["ruled_decided_on"]
    assert dating.updated_evidence(after, tmp_path, record) == after
    record["adjudications"][0]["judge_model"] = "developer"
    with pytest.raises(SystemExit, match="judge_model"):
        dating.updated_evidence(base, tmp_path, record)


@pytest.mark.parametrize(
    "mutation",
    [
        "missing",
        "duplicate",
        "no_history",
        "changed_history",
        "wrong_ruling",
        "wrong_day",
        "wrong_writer",
        "invented_judge",
        "unwritten",
        "triage_conflict",
    ],
)
def test_invalid_ruled_wave_is_refused(wave, mutation):
    spec, record = wave
    items = record["adjudications"]
    if mutation == "missing":
        items.pop()
    elif mutation == "duplicate":
        items.append(items[0])
    elif mutation == "no_history":
        del items[0]["previous_adjudication"]
    elif mutation == "changed_history":
        items[0]["previous_adjudication"]["reasoning"] = "rewritten"
    elif mutation == "wrong_ruling":
        items[0]["decision"] = "d4254"
    elif mutation == "wrong_day":
        items[0]["adjudicated_on"] = "2026-12-03"
    elif mutation == "wrong_writer":
        items[0]["adjudicator"] = "judge"
    elif mutation == "invented_judge":
        sid, var = sorted(dating.NO_VERDICT_KEYS)[0]
        items.append(dict(items[0], scenario_id=sid, variable=var))
    elif mutation == "unwritten":
        spec["ruled_adjudications_written_on"] = None
    else:
        spec["triage_adjudications_written_on"] = "2026-12-19"
    with pytest.raises(SystemExit):
        dating.new_waves(record, spec)


def test_no_developer_resolution_in_judge_provenance(tmp_path, monkeypatch):
    case = sorted(d.RESOLVED_CASES)[0]
    monkeypatch.setattr(
        dating, "bound_provenance", lambda _: {"verdicts": [{"case_id": case}]}
    )
    with pytest.raises(SystemExit, match="developer resolution"):
        dating.restatements(tmp_path, {"adjudications": []})


def test_dating_refuses_a_changed_verdict(tmp_path):
    (tmp_path / "verdict.json").write_text("{}")
    (tmp_path / "verdict.meta.json").write_text(
        json.dumps({"verdict_sha256": "b" * 64})
    )
    with pytest.raises(SystemExit, match="sidecar"):
        dating.bound_verdict(tmp_path)


def test_dating_rejects_rebound_verdict_and_resolution_evidence(tmp_path, monkeypatch):
    stage = tmp_path.resolve()
    item = {"country": "us", "scenario_id": "scenario_064", "variable": "tax"}
    case = stage / "audit/cases" / dating.case_id(item)
    case.mkdir(parents=True)
    us = stage / "publish" / d.RUN_NAME / "us"
    us.mkdir(parents=True)
    resolution = stage / "audit/developer_resolutions.json"
    monkeypatch.setattr(d, "resolution_files", lambda _: [resolution])
    for name in (
        "predictions.csv",
        "reference_outputs.csv",
        "reference_exclusions.json",
    ):
        (us / name).write_text("test")
    for name in ("cases.jsonl", resolution.name):
        (stage / "audit" / name).write_text("test")
    for name in d.RESOLVED_CASES:
        folder = stage / "audit/cases" / name
        folder.mkdir()
        (folder / "prompt.md").write_text("test")
    for name in ("verdict.json", "verdict.meta.json", "prompt.md"):
        (case / name).write_text("test")
    files = {
        str(path.relative_to(stage)): d.digest(path)
        for path in stage.rglob("*")
        if path.is_file()
    }
    record = {"adjudications": [item]}
    dating.verify_dating_inputs(stage, record, {"files": files})
    for path in (resolution, case / "verdict.json", case / "verdict.meta.json"):
        path.write_text("changed")
        with pytest.raises(SystemExit, match="dating evidence changed"):
            dating.verify_dating_inputs(stage, record, {"files": files})
        path.write_text("test")


def test_default_codex_judge_model_resolves_to_reported_model():
    assert (
        dating._judge(
            {
                "judge_model_requested": "default",
                "judge_model_reported": ["gpt-5.6-sol"],
            }
        )
        == "gpt-5.6-sol"
    )
