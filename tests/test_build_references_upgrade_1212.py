"""The December 12 draft sweep, reviewed reference build and narrative rewrite."""

import csv
import datetime
import importlib.util
import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
from hypothesis import example, given
from hypothesis import strategies as st
from policyengine_core.parameters import Parameter

from scripts import finish_gpt63astra as driver

ROOT = Path(__file__).resolve().parents[1]
AUDIT = ROOT / "reference_audit/2026-12-12-engine-upgrade"
BUILD = AUDIT / "reference-build"
FINAL_ACTIONS = AUDIT / "final_actions.json"
HAND = AUDIT / "hand_corrected_narratives.json"
WISCONSIN = {
    ("scenario_064", "state_income_tax_before_refundable_credits"): 4499.41259765625,
    ("scenario_091", "state_income_tax_before_refundable_credits"): 790.9827270507812,
}
MN = "latest_c_mn_published_2026.py"
MINIMUM = "gov.states.mn.tax.income.credits.marriage.minimum_taxable_income"
JOINT_FLOOR = {
    "parameter": MINIMUM,
    "period": "2026",
    "value": 48_000,
    "basis": "verification/fix_ports.md",
}
# The original sweep and defect check used the builder at 11c6c9b4,
# before the revision recorded the hold. Preserve both receipts as issued.
FIRST_BUILDER_SHA256 = (
    "ee3fad00281426a46ec7adb4b1df9e4e187dd1c9de3a432b63c4b26406b3a883"
)
EXPLANATIONS = (
    "annotations/us_full_run_20260612_policyengine_4_16_1_populace/"
    "us_case_reference_explanations.csv"
)
EXPLANATIONS_SHA256 = "98cd2568d11520566830c5027dc2f6a0dda9a666f30b52c5b740bc2dc3082144"


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


build = load("build_upgrade_1212", AUDIT / "scripts/build_references_upgrade.py")
timing = load("sweep_timing_1212", AUDIT / "scripts/sweep_timing.py")
# The rewriter imports its sibling builder by name. Isolate it from other audits.
with pytest.MonkeyPatch.context() as patch:
    patch.setattr(sys, "path", sys.path.copy())
    patch.setitem(sys.modules, "build_references_upgrade", build)
    narratives = load(
        "narratives_upgrade_1212", AUDIT / "scripts/narratives_upgrade.py"
    )


@pytest.fixture(scope="module")
def base():
    return build.load_base()


def test_release_and_engine(base):
    assert build.BASE_COMMIT == "4246d1217d4a58cdf409789c03567c9a30a80fdd"
    assert timing.BASE_ENGINE == build.PREVIOUS_ENGINE == "policyengine-us 2.173.0"
    assert base.meta["revisions"][-1]["engine_version"] == build.PREVIOUS_ENGINE
    assert build.LOCAL_FIXES == AUDIT / "fixes"
    assert timing.BUILDER == Path(build.__file__)
    # Pin the revised builder separately from the first-pass receipts.
    assert build.sha256(timing.BUILDER) == (
        "83b6419b980940f89a90b3bcdfe7fa7151964799aceed1b786dd0460894a2bb8"
    )
    assert len(base.reference.rows) == 1984
    assert len(base.exclusions["exclusions"]) == 50
    assert build.BASE_TRACES == (
        "reference_audit/2026-12-06-engine-upgrade/reference-build/reference_traces.json"
    )
    assert build.sha256(ROOT / build.BASE_TRACES) == build.BASE_TRACES_SHA256


def test_port_preserves_all_historical_pins(base):
    pins = build.fix_module_pins(base.meta, build.FIXES)
    assert pins == base.meta["revisions"][-1]["fix_modules"]
    old = load("mn_0928", build.FIXES / MN)
    assert old.CARRIED_2026[MINIMUM] == 48_000


def floor_parameters(engine_value):
    parameter = Parameter(
        MINIMUM,
        data={"values": {"2025-01-01": 48_000, "2026-01-01": engine_value}},
    )
    node = SimpleNamespace(minimum_taxable_income=parameter)
    for name in reversed(MINIMUM.split(".")[:-1]):
        node = SimpleNamespace(**{name: node})
    return node, parameter


def test_hold_precedes_original_reform(monkeypatch):
    parameters, floor = floor_parameters(49_000)
    seen = []

    class Original:
        def modify_parameters(self, update):
            update(parameters)

        def apply(self):
            seen.append(floor("2026-01-01"))

    original = SimpleNamespace(reform=Original)
    monkeypatch.setattr(build, "load_module", lambda name, path: original)
    ported = build.ported_reform(build.FIXES)
    ported().apply()
    assert seen == [48_000]


def test_revision_records_joint_floor_hold():
    actions = json.loads((AUDIT / "draft_actions.json").read_text())
    revision = build.upgrade_revision(
        build.Plan(), actions, bundle={}, fix_modules=[], provenance={}
    )
    assert revision["parameter_holds"] == [JOINT_FLOOR]
    assert (AUDIT / revision["parameter_holds"][0]["basis"]).is_file()


@given(st.one_of(st.sampled_from([48_000, 49_000]), st.integers(0, 1_000_000)))
@example(48_000)
@example(49_000)
def test_joint_floor_holds_only_for_2026(engine_value):
    # Exercise the actual parameter update with synthetic engine values.
    node, parameter = floor_parameters(engine_value)
    assert build.hold_schedule_minimum(node) is node
    assert parameter("2025-12-31") == 48_000
    assert parameter("2026-01-01") == parameter("2026-12-31") == 48_000
    assert parameter("2027-01-01") == engine_value


def test_empty_actions_refuse_every_move(base):
    actions = json.loads((AUDIT / "draft_actions.json").read_text())
    with pytest.raises(build.Refusal, match="draft"):
        build.validate_actions(actions)
    build.validate_actions(actions, allow_draft=True)
    with (AUDIT / "reference-build/computed.csv").open(newline="") as source:
        rows = list(csv.DictReader(source))
    board = base.reference.values()
    assert [build.key_of(r) for r in rows] == list(board)
    values = {build.key_of(r): float(r["recomputed"]) for r in rows}
    moved = set()
    for row in rows:
        key = build.key_of(row)
        assert float(row["frozen"]) == board[key]
        assert row["moved"] == str(build.beyond(key[1], board[key], values[key]))
        if row["moved"] == "True":
            moved.add(key)
    plan = build.plan_upgrade(base, actions, values)
    excluded = {build.key_of(r) for r in base.exclusions["exclusions"]}
    assert len(moved & excluded) == 18
    assert moved - excluded == {
        ("scenario_064", "state_income_tax_before_refundable_credits"),
        ("scenario_091", "state_income_tax_before_refundable_credits"),
    }
    assert len(plan.problems) == len(moved)
    for key in moved:
        reason = (
            "excluded output moved without a recheck:"
            if key in excluded
            else "unreviewed move"
        )
        assert any(p.startswith(f"{reason} {key}:") for p in plan.problems)


def test_sweep_receipt_matches_the_draft():
    report = json.loads(timing.TIMING.read_text())
    sweep = report["reference_sweep"]
    actions = json.loads((AUDIT / "draft_actions.json").read_text())
    assert actions["engine"] == "policyengine-us " + sweep["engine"]
    assert actions["previous_engine"] == build.PREVIOUS_ENGINE
    after = report["pypi_after_sweep"]
    assert after["newest_at_read"] == sweep["engine"]
    assert after["yanked_newer"] == {}
    assert after["read_at_utc"] > sweep["first_output_at_utc"]
    assert sweep["builder_sha256"] == FIRST_BUILDER_SHA256
    assert sweep["first_output_sha256"] == build.sha256(
        AUDIT / "reference-build/computed.csv"
    )
    assert sweep["exit_code"] == 1


def computed_values(path):
    with path.open(newline="") as source:
        return {build.key_of(r): float(r["recomputed"]) for r in csv.DictReader(source)}


def test_defect_checks_against_previous_sweep(base):
    previous = (ROOT / build.BASE_TRACES).with_name("computed.csv")
    assert build.sha256(previous) == (
        "e064561b520730b8584c4b8768a1cc6e90b7954d8c7030ed8dc2e4909737537a"
    )

    old = computed_values(previous)
    new = computed_values(BUILD / "computed.csv")
    defects = {
        build.key_of(item)
        for item in base.exclusions["exclusions"]
        if item["reason_code"] == build.ENGINE_DEFECT
    }
    engine = json.loads((AUDIT / "draft_actions.json").read_text())["engine"]
    version = build.engine_number(engine)
    evidence = json.loads(
        (AUDIT / f"evidence/pe{version}_defect_check.json").read_text()
    )
    assert evidence["engine"] == engine
    assert evidence["builder_sha256"] == FIRST_BUILDER_SHA256
    assert evidence["generator_sha256"] == build.sha256(
        AUDIT / "scripts/check_defect_still_fixed.py"
    )
    (ira,) = evidence["items"]
    key = build.key_of(ira)
    assert key == ("scenario_120", "federal_income_tax_before_refundable_credits")
    assert ira["engine_value"] == new[key]
    assert ira["traditional_ira_contributions"] > 0
    assert ira["traditional_401k_contributions"] > 0
    assert ira["traditional_ira_deduction"] == 0
    defects.remove(key)
    assert {k[0] for k in defects} == {
        "scenario_005",
        "scenario_052",
        "scenario_080",
        "scenario_081",
    }
    for key in defects:
        assert new[key] == old[key], key


@pytest.fixture(scope="module")
def metadata():
    return json.loads((BUILD / "reference_outputs.csv.meta.json").read_text())


def test_final_actions_account_for_every_move(base, metadata):
    actions = json.loads(FINAL_ACTIONS.read_text())
    build.validate_actions(actions)
    plan = build.plan_upgrade(base, actions, computed_values(BUILD / "computed.csv"))
    assert plan.problems == []
    assert plan.new_values == WISCONSIN
    revision = metadata["revisions"][-1]
    assert plan.changed == revision["changed"]
    assert plan.rechecked == revision["excluded_outputs_rechecked"]


def test_seventh_upgrade_records_the_reviewed_changes(metadata):
    revisions = metadata["revisions"]
    assert sum(r["kind"] == "engine_upgrade" for r in revisions) == 7
    revision = revisions[-1]
    assert revision["kind"] == "engine_upgrade"
    assert revision["engine_version"] == "policyengine-us 2.222.7"
    assert revision["previous_engine_version"] == "policyengine-us 2.173.0"
    provenance = revision["provenance"]
    assert provenance["builder_sha256"] == build.sha256(timing.BUILDER)
    assert provenance["actions_sha256"] == build.sha256(FINAL_ACTIONS)
    assert revision["parameter_holds"] == [JOINT_FLOOR]
    assert len(revision["changed"]) == 2
    assert {
        build.key_of(row): row["regenerated"] for row in revision["changed"]
    } == WISCONSIN
    assert len(revision["excluded_outputs_rechecked"]) == 18
    assert revision["regenerated_exclusions"] == []
    assert revision["new_exclusions"] == []


def test_reference_csv_changes_only_the_two_wisconsin_values(base, metadata):
    path = BUILD / "reference_outputs.csv"
    assert build.sha256(path) == metadata["reference_csv_sha256"]
    expected = build.render_reference_csv(base.reference, WISCONSIN)
    assert path.read_bytes() == expected.encode()


def test_all_base_exclusions_are_retained(base):
    path = BUILD / "reference_exclusions.json"
    records = json.loads(path.read_text())["exclusions"]
    assert len(records) == 50
    assert records == base.exclusions["exclusions"]


def test_final_build_verified_the_installed_wheel():
    receipt = json.loads((AUDIT / "verification/build_receipt.json").read_text())
    assert receipt["version"] == "2.222.7"
    assert receipt["files_verified"] == 18_116
    assert receipt["editable"] is False
    assert receipt["imported_from_package"] is True
    assert receipt["problems"] == []
    assert receipt["files_mismatched"] == []
    assert receipt["files_unrecorded"] == []
    assert receipt["symlinks"] == []


def test_final_build_timing_pins_the_reviewed_inputs_and_outputs(metadata):
    final = json.loads(timing.TIMING.read_text())["final_build"]
    assert final["engine"] == "2.222.7"
    assert final["started_at_utc"] == "2026-12-13T06:14:30Z"
    assert metadata["regenerated_at_utc"] == "2026-12-13T06:16:32.561739+00:00"
    assert final["ended_at_utc"] == "2026-12-13T06:16:36Z"
    assert (
        final["started_at_utc"][:19]
        <= metadata["regenerated_at_utc"][:19]
        <= final["ended_at_utc"][:19]
    )
    assert final["builder_sha256"] == build.sha256(timing.BUILDER)
    assert final["actions_sha256"] == build.sha256(FINAL_ACTIONS)
    assert final["build_sha256"] == {
        name: build.sha256(BUILD / name)
        for name in (
            "computed.csv",
            "reference_outputs.csv",
            "reference_outputs.csv.meta.json",
            "reference_exclusions.json",
            "reference_traces.json",
        )
    }


def test_hand_corrections_state_the_reviewed_amounts_in_both_files():
    hand = json.loads(HAND.read_text())
    assert set(hand) == {"|".join(key) for key in WISCONSIN}
    for key, value in WISCONSIN.items():
        text = hand["|".join(key)]
        assert f"${value:,.2f}" in text
        assert narratives.states_amount(text, value)
    markdown = HAND.with_suffix(".md").read_text().strip()
    assert sorted(markdown.split("\n\n## ")[1:]) == [
        f"`{key}`\n\n{text}" for key, text in sorted(hand.items())
    ]


@pytest.fixture
def rewrite(tmp_path, monkeypatch):
    def refuse(**kwargs):
        pytest.fail("the narrative writer must not run")

    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.setattr("litellm.completion", refuse)
    assert narratives.BASE_COMMIT == build.BASE_COMMIT
    original = tmp_path / "base_explanations.csv"
    original.write_bytes(build.git_blob(build.BASE_COMMIT, EXPLANATIONS))
    out = tmp_path / Path(EXPLANATIONS).name

    def run(hand):
        narratives.main(
            [
                "--references",
                str(BUILD),
                "--explanations",
                str(original),
                "--hand-corrected",
                str(hand),
                "--out",
                str(out),
            ]
        )
        return out

    return run


def test_hand_corrections_rebuild_the_pinned_explanations(rewrite):
    assert build.sha256(rewrite(HAND)) == EXPLANATIONS_SHA256


def test_missing_hand_correction_requires_the_writer(rewrite, tmp_path):
    hand = json.loads(HAND.read_text())
    hand.pop("scenario_091|state_income_tax_before_refundable_credits")
    partial = tmp_path / "partial.json"
    partial.write_text(json.dumps(hand))
    with pytest.raises(build.Refusal, match="1 narratives need the writer"):
        rewrite(partial)


PINNED_FILES = {
    "REFERENCE_BUILDER_SHA256": "scripts/build_references_upgrade.py",
    "COMPUTED_SHA256": "reference-build/computed.csv",
    "REFERENCE_OUTPUTS_SHA256": "reference-build/reference_outputs.csv",
    "REFERENCE_META_SHA256": "reference-build/reference_outputs.csv.meta.json",
    "REFERENCE_EXCLUSIONS_SHA256": "reference-build/reference_exclusions.json",
    "REFERENCE_TRACES_SHA256": "reference-build/reference_traces.json",
    "UPGRADE_ACTIONS_SHA256": "final_actions.json",
    "BUILD_RECEIPT_SHA256": "verification/build_receipt.json",
    "PUBLICATION_CHECK_SHA256": "verification/sweep_timing.json",
    "UPGRADE_NARRATIVES_SCRIPT_SHA256": "scripts/narratives_upgrade.py",
    "UPGRADE_HAND_NARRATIVES_SHA256": "hand_corrected_narratives.json",
}


@pytest.fixture
def archived_pins(monkeypatch):
    """Use the December 12 build and pins even after the driver moves on."""
    timing_pin = "4c3eb10485570136d8b9632d7de40bd7c96124fddca8a33a1da9484d17a2fa3b"
    assert build.sha256(timing.TIMING) == timing_pin
    final = json.loads(timing.TIMING.read_text())["final_build"]
    hashes = final["build_sha256"]
    pins = {
        "REFERENCE_BUILDER_SHA256": final["builder_sha256"],
        "COMPUTED_SHA256": hashes["computed.csv"],
        "REFERENCE_OUTPUTS_SHA256": hashes["reference_outputs.csv"],
        "REFERENCE_META_SHA256": hashes["reference_outputs.csv.meta.json"],
        "REFERENCE_EXCLUSIONS_SHA256": hashes["reference_exclusions.json"],
        "REFERENCE_TRACES_SHA256": hashes["reference_traces.json"],
        "UPGRADE_ACTIONS_SHA256": final["actions_sha256"],
        "BUILD_RECEIPT_SHA256": (
            "f76e6c805ea3280c5d5a7925e333825e75f536290b67056f23c31fcc14a09cd9"
        ),
        "PUBLICATION_CHECK_SHA256": timing_pin,
        "UPGRADE_NARRATIVES_SCRIPT_SHA256": (
            "f2157b9e4a7199c217cd8106d635ee8819784aebe69182b3aae3b0d84d814e9d"
        ),
        "UPGRADE_HAND_NARRATIVES_SHA256": (
            "9154f3579879f97963e728fd8a5d5049ab6ce21014bbf3f236062e01aa2b0df8"
        ),
        "UPGRADED_EXPLANATIONS_SHA256": EXPLANATIONS_SHA256,
    }
    for name, value in pins.items():
        monkeypatch.setattr(driver, name, value)
    monkeypatch.setattr(driver, "REFERENCE_AUDIT", AUDIT.relative_to(ROOT))
    monkeypatch.setattr(driver, "REFERENCE_BUILD_DIR", BUILD.relative_to(ROOT))
    monkeypatch.setattr(driver, "RELEASE_ENGINE", "policyengine-us 2.222.7")
    monkeypatch.setattr(driver, "RELEASE_SCORED", 1934)
    monkeypatch.setattr(driver, "BUILD_REFERENCE_SHA256", hashes)
    return pins


def test_each_release_pin_is_the_hash_of_its_audit_file(archived_pins):
    assert set(PINNED_FILES) == set(archived_pins) - {"UPGRADED_EXPLANATIONS_SHA256"}
    for name, path in PINNED_FILES.items():
        assert archived_pins[name] == build.sha256(AUDIT / path), name


def test_committed_publication_record_passes_the_drivers_check(archived_pins):
    report = json.loads(timing.TIMING.read_text())
    record = driver.verify_publication_record()
    assert record["engine"] == report["pypi"]["newest_at_read"]
    if record["engine"] != report["reference_sweep"]["engine"]:
        assert record["scored_differ"] == []
        assert record["scored_same"] == 1934
        assert record["outputs"] == 1984
    read_day = datetime.date.fromisoformat(report["pypi"]["read_at_utc"][:10])
    driver.verify_publication_record(checked_on_or_after=read_day.isoformat())
    next_day = read_day + datetime.timedelta(days=1)
    with pytest.raises(SystemExit):
        driver.verify_publication_record(checked_on_or_after=next_day.isoformat())
