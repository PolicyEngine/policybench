"""The December 12 rehearsal keeps historical pins and refuses unreviewed moves."""

import csv
import importlib.util
import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
from hypothesis import example, given
from hypothesis import strategies as st
from policyengine_core.parameters import Parameter

ROOT = Path(__file__).resolve().parents[1]
AUDIT = ROOT / "reference_audit/2026-12-12-engine-upgrade"
MN = "latest_c_mn_published_2026.py"
MINIMUM = "gov.states.mn.tax.income.credits.marriage.minimum_taxable_income"
# The original sweep and defect check used the builder at 11c6c9b4,
# before the revision recorded the hold. Preserve both receipts as issued.
FIRST_BUILDER_SHA256 = (
    "ee3fad00281426a46ec7adb4b1df9e4e187dd1c9de3a432b63c4b26406b3a883"
)


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


build = load("build_upgrade_1212", AUDIT / "scripts/build_references_upgrade.py")
timing = load("sweep_timing_1212", AUDIT / "scripts/sweep_timing.py")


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
    assert revision["parameter_holds"] == [
        {
            "parameter": MINIMUM,
            "period": "2026",
            "value": 48_000,
            "basis": "verification/fix_ports.md",
        }
    ]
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
    assert report["pypi"]["newest_at_read"] == sweep["engine"]
    assert sweep["builder_sha256"] == FIRST_BUILDER_SHA256
    assert sweep["first_output_sha256"] == build.sha256(
        AUDIT / "reference-build/computed.csv"
    )
    assert sweep["exit_code"] == 1


def test_defect_checks_against_previous_sweep(base):
    previous = (ROOT / build.BASE_TRACES).with_name("computed.csv")
    assert build.sha256(previous) == (
        "e064561b520730b8584c4b8768a1cc6e90b7954d8c7030ed8dc2e4909737537a"
    )

    def values(path):
        with path.open(newline="") as source:
            return {
                build.key_of(r): float(r["recomputed"]) for r in csv.DictReader(source)
            }

    old = values(previous)
    new = values(AUDIT / "reference-build/computed.csv")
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
