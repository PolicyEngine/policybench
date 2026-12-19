"""Seventh upgrade, scored corrections, evidence and restored reference conventions."""

import copy
import hashlib
import importlib.util
import json
import re
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
from policyengine_core.parameters import Parameter

ROOT = Path(__file__).resolve().parents[1]
AUDIT = ROOT / "reference_audit/2026-12-18-engine-upgrade"
SCRIPTS = AUDIT / "scripts"
PREVIOUS = AUDIT.with_name("2026-12-17-engine-upgrade") / "reference-build"
HAND = AUDIT / "hand_corrected_narratives.json"
ENGINE = "policyengine-us 2.238.11"
DAY = "2026-12-18"
LA = ("scenario_077", "snap")
CA_TAX = ("scenario_022", "state_income_tax_before_refundable_credits")
NJ = ("scenario_095", "state_refundable_credits")
CHANGES = {
    ("scenario_064", "state_income_tax_before_refundable_credits"): 4499.41259765625,
    ("scenario_091", "state_income_tax_before_refundable_credits"): 790.9827270507812,
    NJ: 265.6000061035156,
    LA: 288.0,
}
SNAP = "latest_c_snap_hold_fy2026.py"
MN = "gov.states.mn.tax.income.credits.marriage.minimum_taxable_income"
AZ = "gov.usda.snap.income.deductions.excess_medical_expense.standard.AZ"
CA = "gov.usda.snap.income.deductions.utility.standard.main.CA"
HOLDS = [
    {
        "parameter": parameter,
        "period": period,
        "value": value,
        "basis": "verification/fix_ports.md",
    }
    for parameter, period, value in (
        (MN, "2026", 48_000),
        (AZ, "2026-10-01/2026-12-31", 145),
        (CA, "2026-10-01/2026-12-31", 663),
    )
]


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


build = load("build_upgrade_1218", SCRIPTS / "build_references_upgrade.py")
board = build.catalog
timing = load("timing_1218", SCRIPTS / "sweep_timing.py")
DRAFT = board.draft_actions(build.engine_number(ENGINE), DAY)
with pytest.MonkeyPatch.context() as patch:
    patch.setattr(sys, "path", sys.path.copy())
    patch.setitem(sys.modules, "build_references_upgrade", build)
    narratives = load("narratives_upgrade_1218", SCRIPTS / "narratives_upgrade.py")


@pytest.fixture(scope="module")
def base():
    return build.load_base()


def test_no_script_pins_an_engine_version():
    version = re.compile(r"\d+\.\d+\.\d+|(?<!\d)2_\d+_\d+(?!\d)")
    for script in SCRIPTS.glob("*.py"):
        assert not version.search(script.read_text()), script


def test_release_base_and_inherited_pins(base):
    assert build.BASE_COMMIT == "4246d1217d4a58cdf409789c03567c9a30a80fdd"
    assert build.previous_engine(base.meta) == "policyengine-us 2.173.0"
    assert sum(r["kind"] == "engine_upgrade" for r in base.meta["revisions"]) == 6
    assert build.LOCAL_FIXES == AUDIT / "fixes"
    assert len(base.reference.rows) == 1984
    assert len(base.exclusions["exclusions"]) == 50
    assert build.BASE_TRACES == (
        "reference_audit/2026-12-06-engine-upgrade/"
        "reference-build/reference_traces.json"
    )
    assert build.sha256(ROOT / build.BASE_TRACES) == build.BASE_TRACES_SHA256
    pins = build.fix_module_pins(base.meta, build.FIXES)
    assert pins == base.meta["revisions"][-1]["fix_modules"]
    assert SNAP in {pin["module"] for pin in pins}


def test_draft_actions_require_review_and_refuse_each_move(base):
    assert DRAFT == {
        "engine": ENGINE,
        "previous_engine": build.previous_engine(base.meta),
        "date": "2026-12-18",
        "draft": True,
        "approved": [],
        "regenerated_exclusions": [],
        "new_exclusions": [],
        "excluded_rechecked": [],
    }
    with pytest.raises(build.Refusal, match="draft"):
        build.validate_actions(DRAFT)
    build.validate_actions(DRAFT, allow_draft=True)
    values = base.reference.values() | CHANGES
    plan = build.plan_upgrade(base, DRAFT, values)
    assert len(plan.problems) == len(CHANGES)
    for key in CHANGES:
        assert any(p.startswith(f"unreviewed move {key}:") for p in plan.problems)
    wrong = dict(DRAFT, previous_engine=DRAFT["engine"])
    plan = build.plan_upgrade(base, wrong, values)
    assert any("previous_engine" in problem for problem in plan.problems)


@pytest.fixture
def snap(monkeypatch):
    # Use the archived module's fallback for its optional FIRST_MODELED_YEAR
    # import. Only policyengine_core and synthetic parameter leaves are needed.
    monkeypatch.setitem(sys.modules, "policyengine_us.tools.parameters", None)
    return build.load_module("snap_0928_for_1218", build.FIXES / SNAP)


def parameter_tree(omit=None):
    root = SimpleNamespace(children={})
    for path, old, new in (
        (AZ, 145, 160),
        (CA, 663, 686),
        (AZ[:-2] + "OR", 155, 177),
        (CA[:-2] + "AZ", 323, 340),
        (MN, 48_000, 49_000),
    ):
        if path == omit:
            continue
        *parts, state = path.split(".")
        parent = root
        for name in parts:
            parent.children.setdefault(name, SimpleNamespace(children={}))
            setattr(parent, name, parent.children[name])
            parent = parent.children[name]
        values = {"2025-01-01": old, "2026-10-01": new}
        if path == MN:
            values = {"2025-01-01": old, "2026-01-01": new}
        leaf = Parameter(path, data={"values": values})
        parent.children[state] = leaf
        setattr(parent, state, leaf)
    return root


def test_snap_holds_exactly_two_leaves_and_only_in_q4(snap):
    parameters = parameter_tree()
    dates = ["2026-09-30", "2026-10-01", "2026-12-31", "2027-01-01"]
    for _ in range(2):
        assert build.hold_snap_fy2026(parameters, snap) is parameters
        for path, expected in (
            (AZ, [145, 145, 145, 160]),
            (CA, [663, 663, 663, 686]),
            (AZ[:-2] + "OR", [155, 177, 177, 177]),
            (CA[:-2] + "AZ", [323, 340, 340, 340]),
        ):
            leaf = snap._node(parameters, path)
            assert [leaf(day) for day in dates] == expected, path


@pytest.mark.parametrize("path", [AZ, CA])
def test_missing_snap_leaf_refused(snap, path):
    with pytest.raises(build.Refusal, match=re.escape(path)):
        build.hold_snap_fy2026(parameter_tree(omit=path), snap)


def test_floor_then_archived_snap_helper_then_original_reform(monkeypatch, snap):
    parameters = parameter_tree()
    seen = []
    hold = snap._hold_leaf

    def record(leaf):
        assert snap._node(parameters, MN)("2026-01-01") == 48_000
        seen.append(leaf.name)
        hold(leaf)

    class Original:
        def modify_parameters(self, update):
            assert update(parameters) is parameters

        def apply(self):
            assert snap._node(parameters, AZ)("2026-10-01") == 145
            assert snap._node(parameters, CA)("2026-10-01") == 663
            seen.append("inherited")

    modules = {
        build.FIXES / SNAP: snap,
        build.FIXES / "latest_final.py": SimpleNamespace(reform=Original),
    }
    monkeypatch.setattr(snap, "_hold_leaf", record)
    monkeypatch.setattr(build, "load_module", lambda name, path: modules[path])
    build.ported_reform(build.FIXES)().apply()
    assert seen == [AZ, CA, "inherited"]
    floor = snap._node(parameters, MN)
    assert floor("2026-12-31") == 48_000
    assert floor("2027-01-01") == 49_000


def test_revision_records_all_holds():
    revision = build.upgrade_revision(
        build.Plan(), DRAFT, bundle={}, fix_modules=[], provenance={}
    )
    assert revision["parameter_holds"] == HOLDS
    assert revision["builder"].startswith(str(Path(build.__file__).relative_to(ROOT)))
    for hold in HOLDS:
        assert (AUDIT / hold["basis"]).is_file()


@pytest.fixture
def computed():
    # Captured v2 grid with the sole subsequently approved engine movement.
    return board.read_grid(PREVIOUS / "computed.csv") | {LA: 288.0}


@pytest.fixture
def historical(base):
    return {board.key(r) for r in base.exclusions["exclusions"]}


@pytest.fixture
def decisions():
    return board.load(board.DECISIONS)


@pytest.fixture
def additions():
    return board.additions_data(board.ADDITIONS)


def test_reviewed_inventory(decisions, computed, historical):
    final = AUDIT / "final_actions.json"
    actions = (
        board.load(final)
        if final.exists()
        else board.final_actions(decisions, ENGINE, DAY)
    )
    board.validate_decisions(decisions, actions, computed, historical)
    evidence = decisions["sweep"]["evidence"]
    assert len(evidence) == 91
    extra = "scenario_007|state_income_tax_before_refundable_credits"
    assert evidence[extra][-1][0] == "months_receiving_social_security_disability"
    assert sum(len({r[0] for r in rows}) > 1 for rows in evidence.values()) == 20
    assert "scenario_064|self_employment_tax" not in evidence
    assert "scenario_118|ssi" not in evidence
    assert decisions["authority"]["d4418"]["key"] == "3becd14d"
    assert decisions["authority"]["d4254"]["key"] == "5a3402ee"
    nc = [
        item
        for item in decisions["ruled_exclusions"]
        if item["mechanism"] == "nc_working_disabled_medicaid"
    ]
    assert len(nc) == 2
    for record in nc:
        assert record["law"] == "NCGS 108A-66.1"
        assert "note" not in record
        assert record["decision"] == "d4418"
        assert record["alternative_source"] == "reviewed legal reading"
        assert (record["frozen_value"], record["alternative_value"]) == (0, 1)


def test_public_readings_and_dashboard_fields(tmp_path):
    from policybench.analysis import _reference_exclusion_payload
    from policybench.reference_exclusions import load_reference_exclusions

    decisions = json.loads((AUDIT / "decisions.json").read_text())
    rulings = json.loads((AUDIT / "rulings.json").read_text())
    raw = (AUDIT / "public_text.json").read_bytes()
    digest = hashlib.sha256(raw).hexdigest()
    assert digest == "2d891cafe8253ad7096d77a6dacb302e9f37d7bc9316253f5645758c5ef97b89"
    assert digest == decisions["public_text_sha256"]
    public = json.loads(raw)

    evidence = decisions["sweep"]["evidence"]
    primary = {
        key: rulings["primary_mechanisms"].get(key, rows[0][0])
        for key, rows in evidence.items()
    }
    for item in rulings["nc_ruling"]:
        key = f"{item['scenario_id']}|{item['variable']}"
        assert key not in evidence
        primary[key] = item["mechanism"]

    records = decisions["ruled_exclusions"]
    (tmp_path / "reference_exclusions.json").write_text(
        board.dump({"exclusions": records})
    )
    assert load_reference_exclusions(tmp_path) == records
    assert len(records) == 93
    for row in records:
        key = row["scenario_id"], row["variable"]
        record_id = "|".join(key)
        name = primary[record_id]
        assert row["mechanism"] == name, key
        if key == CA_TAX:
            label = "hub wording (scenario_022 state income tax)"
        elif name == "nc_working_disabled_medicaid":
            label = (
                "both spouses qualify for NC Health Coverage for Workers "
                "with Disabilities"
            )
        else:
            label = next(r[1] for r in evidence[record_id] if r[0] == name)
        entry = public["text"][f"{name}|{label}"]
        payload = _reference_exclusion_payload(row)
        assert "mechanism" not in payload
        assert payload["unlistedInput"] == entry["unlisted_input"]
        assert payload["alternativeReading"] == entry["alternative_reading"]
        item = dict(row, cause=f"excluded_{row['reason_code']}")
        assert narratives.grounding_for(item, {key: row}) == (
            "PolicyBench does not score this output, because the reference "
            "depends on an input the prompt does not state. "
            + entry["alternative_reading"]
        )


@pytest.mark.parametrize(
    "change, message",
    [
        (None, "missing public text"),
        ({"alternative_reading": "lower. This reading ends."}, "alternative_reading"),
        ({"alternative_reading": "This reading has no stop"}, "alternative_reading"),
        ({"alternative_reading": "No This reading sentence."}, "alternative_reading"),
        ({"unlisted_input": "internal_id"}, "unlisted_input"),
        ({"unlisted_input": "a|b"}, "unlisted_input"),
    ],
)
def test_missing_or_invalid_public_text_refused(
    monkeypatch, decisions, additions, computed, historical, change, message
):
    entries = board.PUBLIC["text"]
    label = "ca_employee_expenses|hub wording (scenario_022 state income tax)"
    if change is None:
        monkeypatch.delitem(entries, label)
    else:
        monkeypatch.setitem(entries, label, entries[label] | change)
    with pytest.raises(ValueError, match=f"scenario_022.*{message}.*ca_employee"):
        board.compose(decisions["sweep"], additions, ENGINE, DAY, computed, historical)


@pytest.mark.parametrize("change", ["different", "missing", "extra"])
def test_public_primary_must_match_ruling(
    monkeypatch, decisions, additions, computed, historical, change
):
    label = f"scenario_025|{CA_TAX[1]}"
    directive = board.PUBLIC["records"][label]
    if change == "different":
        monkeypatch.setitem(directive, "primary_mechanism", "otc_costs")
    elif change == "missing":
        monkeypatch.delitem(directive, "primary_mechanism")
    else:
        monkeypatch.delitem(board.RULES["primary_mechanisms"], label)
    with pytest.raises(
        ValueError,
        match=(
            r"^public_text\.json primary_mechanism entries .* "
            r"disagree with rulings\.json primary_mechanisms "
        ),
    ):
        board.compose(decisions["sweep"], additions, ENGINE, DAY, computed, historical)


def test_public_record_requires_matching_exclusion(
    monkeypatch, decisions, additions, computed, historical
):
    monkeypatch.setitem(board.PUBLIC["records"], "scenario_077|snap", {"note": None})
    with pytest.raises(
        ValueError,
        match=r"^public_text\.json key scenario_077\|snap has no matching exclusion$",
    ):
        board.compose(decisions["sweep"], additions, ENGINE, DAY, computed, historical)


def test_r5f_imports_022_once_and_preserves_005(decisions, additions):
    evidence = decisions["sweep"]["evidence"]
    ca = evidence["|".join(CA_TAX)]
    assert {r[0] for r in ca} == {"ca_employee_expenses", "state_tax_tables"}
    mechanisms = {r[0] for r in evidence[f"scenario_005|{CA_TAX[1]}"]}
    assert "ca_employee_expenses" in mechanisms
    records = decisions["ruled_exclusions"]
    keys = [board.key(row) for row in records]
    assert not decisions["held_drops"]
    assert len(keys) == len(set(keys)) == len(evidence) + len(additions["additions"])
    assert set(keys) == {tuple(k.split("|")) for k in evidence} | {
        board.key(row) for row in board.RULES["nc_ruling"]
    }
    assert records[keys.index(("scenario_005", CA_TAX[1]))]["mechanism"] == (
        "tax_exempt_interest_source"
    )
    row = records[keys.index(CA_TAX)]
    assert row["mechanism"] == "ca_employee_expenses"
    assert row["alternative_value"] == 2462.2099609375
    assert row["alternative_reading"] != additions["sweep_confirmation"]["reading"]
    assert all(r["mechanism"] != "state_tax_tables" for r in records)


def test_unruled_only_drop_is_held(
    monkeypatch, decisions, additions, computed, historical
):
    sweep = decisions["sweep"]
    evidence = sweep["evidence"]
    table = evidence["|".join(CA_TAX)].pop()
    evidence["|".join(CA_TAX)].insert(0, table)
    evidence[f"scenario_005|{CA_TAX[1]}"] = [table]
    monkeypatch.setattr(board, "SWEEP_SHA256", board.digest(sweep))
    out = board.compose(sweep, additions, ENGINE, DAY, computed, historical)
    assert out["held_drops"] == [
        dict(
            scenario_id="scenario_005",
            variable=CA_TAX[1],
            mechanisms=["state_tax_tables"],
        )
    ]
    records = {board.key(row): row for row in out["ruled_exclusions"]}
    assert ("scenario_005", CA_TAX[1]) not in records
    assert records[CA_TAX]["mechanism"] == "ca_employee_expenses"


def test_refuse_duplicate_sweep_addition(additions, decisions, computed, historical):
    additions["additions"].append(additions["sweep_confirmation"])
    with pytest.raises(ValueError, match="duplicate sweep decision.*scenario_022"):
        board.compose(decisions["sweep"], additions, ENGINE, DAY, computed, historical)


def test_r5f_additions_pins(tmp_path, monkeypatch, additions):
    # Stand in for the hub's private file with shortened evidence paths.
    data = copy.deepcopy(additions)
    data["about"] = "Original hub description"
    for row in data["additions"]:
        del row["alternative_value"]
    data["additions"].append(data.pop("sweep_confirmation"))
    path = tmp_path / "additions.json"
    path.write_text(board.dump(data))
    with pytest.raises(ValueError, match="wrong sha256 for hub additions"):
        board.additions_data(path)
    pin = board.sha(path.read_bytes())
    monkeypatch.setitem(board.RULES, "hub_additions_sha256", pin)
    assert board.additions_data(path) == additions
    monkeypatch.setitem(board.RULES, "portable_additions_sha256", "f" * 64)
    with pytest.raises(ValueError, match="wrong sha256 for portable additions"):
        board.additions_data(path)


def test_ohio_supersession_note(decisions):
    records = {board.key(row): row for row in decisions["ruled_exclusions"]}
    row = records["scenario_025", CA_TAX[1]]
    assert row["decision"] == "d4418"
    assert "October 13 review kept" in row["note"]
    assert "December 18, 2026 board release drops" in row["note"]
    label = "|".join(board.key(row))
    directive = board.PUBLIC["records"][label]
    assert row["note"] == directive["note"]
    assert "premium" in row["note"] and "over-the-counter" in row["note"]
    assert row["mechanism"] == directive["primary_mechanism"] == "two_premium_lines"
    evidence = decisions["sweep"]["evidence"][label]
    assert [r[0] for r in evidence] == ["otc_costs", "two_premium_lines"]
    assert row["alternative_value"] == evidence[1][2] == 1737.856201171875
    assert not re.search(r"d\d{4}", row["note"])


@pytest.mark.parametrize(
    "scenario, name, message",
    [
        ("scenario_025", "head_of_household", "no sweep evidence"),
        ("scenario_022", "state_tax_tables", "unruled primary"),
    ],
)
def test_primary_requires_ruled_evidence(
    monkeypatch, decisions, additions, computed, historical, scenario, name, message
):
    label = f"{scenario}|{CA_TAX[1]}"
    monkeypatch.setitem(board.RULES["primary_mechanisms"], label, name)
    with pytest.raises(ValueError, match=f"{scenario}.*{message}.*{name}"):
        board.compose(decisions["sweep"], additions, ENGINE, DAY, computed, historical)


def test_all_four_values_and_unchanged_exclusions(base, computed, decisions):
    actions = board.final_actions(
        decisions, decisions["ruled_exclusions"][0]["engine_version"], DAY
    )
    if (AUDIT / "final_actions.json").is_file():
        actions = board.load(AUDIT / "final_actions.json")
    build.validate_actions(actions)
    plan = build.plan_upgrade(base, actions, computed)
    assert plan.problems == []
    assert plan.new_values == CHANGES
    assert not plan.within and not plan.regenerated and len(plan.rechecked) == 18
    assert computed["scenario_079", "snap"] == 2376
    changes = {board.key(item): item for item in plan.changed}
    assert "$298.49" in changes[NJ]["basis"]
    assert "$338.66" in changes[NJ]["basis"]
    assert changes[LA]["cause"] == "la_snap_11908"
    original = base.exclusions["exclusions"]
    upgraded = build.upgrade_exclusions(base.exclusions, plan, actions)
    records = upgraded["exclusions"]
    assert records == original[:-1] + decisions["ruled_exclusions"] + original[-1:]
    assert upgraded["rule"] == base.exclusions["rule"]
    assert upgraded["derivation"].startswith(base.exclusions["derivation"])
    assert set(changes) - {board.key(r) for r in records} == {NJ, LA}
    rev = build.upgrade_revision(
        plan, actions, bundle={}, fix_modules=[], provenance={}
    )
    assert {board.key(r) for r in rev["new_exclusions"]} == {
        board.key(item) for item in decisions["ruled_exclusions"]
    }


def test_reading_order_filters_and_scoped_exceptions():
    h, v = "scenario_064", "self_employment_tax"
    base = {h: {v: 0}, "scenario_118": {"ssi": 7}}
    moves = {"one": [[h, v, 0, 3]], "two": [[h, v, 0, 4]]}
    rules = [
        dict(id="farm_operating_loss_participation", decision="drop", readings=["one"]),
        dict(id="ssi_state_supplement_scope", decision="drop", readings=["ssi"]),
        dict(
            id="filtered",
            decision="drop",
            readings=[dict(reading="one", outputs=["x"])],
        ),
        dict(id="accepted", decision="drop", readings=["two", "one"]),
        dict(id="overlap", decision="drop", readings=["two"]),
    ]
    moves["ssi"] = [["scenario_118", "ssi", 7, 4]]
    rows, matches = board.match_readings(rules, moves, base)
    assert rows == [[h, v, ["accepted", "overlap"], 0, 4]]
    assert matches[f"{h}|{v}"] == [
        ["accepted", "two", 4],
        ["accepted", "one", 3],
        ["overlap", "two", 4],
    ]


def ca_addition():
    return {
        "scenario_id": CA_TAX[0],
        "variable": CA_TAX[1],
        "mechanism": "ca_employee_expenses",
        "reading": "test fixture",
        "alternative_value": 2000.0,
        "ruling": "d4418 (ruling key 3becd14d)",
    }


def nc_only(data):
    data["additions"] = [
        row
        for row in data["additions"]
        if row["mechanism"] == "nc_working_disabled_medicaid"
    ]
    return data["additions"]


def test_authorized_addition(additions):
    nc_only(additions).append(ca_addition())
    row = list(board.parse_additions(additions))[-1]
    assert board.key(row) == CA_TAX
    assert row["decision"] == "d4418"


@pytest.mark.parametrize("ruling", ["d9999", "d4425", "d4418"])
def test_unknown_open_or_unkeyed_ruling_refused(ruling, additions):
    nc_only(additions).append(dict(ca_addition(), ruling=ruling))
    with pytest.raises(ValueError, match=ruling):
        list(board.parse_additions(additions))


def test_mechanism_outside_ruling_refused(additions):
    nc_only(additions).append(dict(ca_addition(), mechanism="state_tax_tables"))
    with pytest.raises(ValueError, match="state_tax_tables.*d4418"):
        list(board.parse_additions(additions))


def test_duplicate_addition_key_refused(additions):
    nc_only(additions).extend([ca_addition(), ca_addition()])
    with pytest.raises(ValueError, match="duplicate decision"):
        list(board.parse_additions(additions))


@pytest.mark.parametrize(
    "mechanism", ["ca_employee_expenses", "nc_working_disabled_medicaid"]
)
def test_addition_outside_authorized_keys_refused(additions, mechanism):
    row = dict(ca_addition(), scenario_id="scenario_079", variable="snap")
    nc_only(additions).append(dict(row, mechanism=mechanism))
    with pytest.raises(ValueError, match=f"scenario_079.*{mechanism}.*not covered"):
        list(board.parse_additions(additions))


@pytest.mark.parametrize(
    "mutation, message",
    [
        ({"ruling": ""}, "missing ruling"),
        ({"ruling": "pending"}, "authorizing ruling id"),
        ({"ruling": "d4254"}, "wrong ruling key for d4254"),
        ({"ruling": "d4418 (ruling key 00000000)"}, "wrong ruling key for d4418"),
        ({"mechanism": "tax_table"}, "tax_table is not covered"),
        ({"reading": " "}, "missing reading"),
        ({"mechanism": ""}, "missing mechanism"),
        ({"alternative_value": float("nan")}, "non-finite"),
        ({"alternative_value": float("inf")}, "non-finite"),
        ({"alternative_value": 2377}, "must move by more than"),
        ({"alternative_value": True}, "nonnumeric alternative"),
        ({"scenario_id": "scenario_404"}, "unknown or already excluded"),
        ({"scenario_id": LA[0], "variable": LA[1]}, "must stay scored"),
        ({"scenario_id": NJ[0], "variable": NJ[1]}, "must stay scored"),
        ({"scenario_id": "scenario_064", "variable": CA_TAX[1]}, "duplicate sweep"),
    ],
)
def test_unapproved_or_invalid_addition_refused(
    monkeypatch, mutation, message, additions, decisions, computed, historical
):
    # Give only this fixture authority to reach each downstream guard.
    row = dict(ca_addition(), scenario_id="scenario_079", variable="snap")
    scopes = board.RULES["authority"]["d4418"]["addition_mechanisms"]
    keys = ["|".join(board.key(r)) for r in (row, row | mutation)]
    monkeypatch.setitem(scopes, row["mechanism"], keys)
    entries = board.PUBLIC["text"]
    ca = "ca_employee_expenses|hub wording (scenario_022 state income tax)"
    monkeypatch.setitem(entries, "ca_employee_expenses|test fixture", entries[ca])
    nc_only(additions).append(row)
    sweep = decisions["sweep"]
    out = board.compose(sweep, additions, ENGINE, DAY, computed, historical)
    assert board.key(row) in {board.key(r) for r in out["ruled_exclusions"]}
    row.update(mutation)
    with pytest.raises(ValueError, match=message):
        board.compose(sweep, additions, ENGINE, DAY, computed, historical)


@pytest.mark.parametrize("change", ["missing", "duplicate", "ruling", "flag", "wrong"])
def test_nc_is_mandatory(change, additions, decisions, computed, historical):
    rows = nc_only(additions)
    if change == "missing":
        rows.pop()
    elif change == "duplicate":
        rows.append(rows[0])
    elif change == "ruling":
        rows[0].pop("ruling")
    elif change == "flag":
        rows[0]["alternative_value"] = 2
    else:
        rows[0]["reading"] = "unrelated"
    with pytest.raises(ValueError):
        board.compose(decisions["sweep"], additions, ENGINE, DAY, computed, historical)


@pytest.mark.parametrize("change", ["authority", "sweep", "decision", "decided_by"])
def test_forged_catalog_refused(change, decisions, computed, historical):
    actions = board.final_actions(decisions, ENGINE, DAY)
    forged = copy.deepcopy(decisions)
    if change == "authority":
        forged["authority"]["d4418"]["by"] = "someone else"
    elif change == "sweep":
        forged["sweep"]["evidence"].popitem()
    else:
        forged["ruled_exclusions"][0][change] = "someone else"
    with pytest.raises(ValueError):
        board.validate_decisions(forged, actions, computed, historical)


@pytest.mark.parametrize(
    "key", [NJ, LA, ("scenario_079", "snap"), ("scenario_064", "payroll_tax")]
)
def test_any_unreviewed_change_stops(base, key, decisions, computed):
    actions = board.final_actions(decisions, ENGINE, DAY)
    computed[key] += 1e-8
    plan = build.plan_upgrade(base, actions, computed, decisions=decisions)
    assert any("invalid board decisions" in problem for problem in plan.problems)


@pytest.mark.parametrize(
    "field", ["approved", "excluded_rechecked", "ruled_exclusions"]
)
def test_missing_and_duplicate_actions_refused(base, field, decisions, computed):
    actions = board.final_actions(decisions, ENGINE, DAY)
    actions[field].append(actions[field][0])
    with pytest.raises(build.Refusal, match="twice"):
        build.validate_actions(actions)
    actions[field].pop()
    actions[field].pop()
    assert build.plan_upgrade(base, actions, computed, decisions=decisions).problems


def test_new_wheel_requires_review_and_preserves_source(
    additions, decisions, computed, historical
):
    newer = "policyengine-us 3.0.1"
    sweep = decisions["sweep"]
    with pytest.raises(ValueError, match="requires review"):
        board.compose(sweep, additions, newer, DAY, computed, historical)
    review = dict(
        reviewer="example",
        date=DAY,
        engine=newer,
        sweep_sha256=board.SWEEP_SHA256,
        applicable=True,
        basis="fixture",
        evidence_sha256="c" * 64,
    )
    nc_only(additions)
    out = board.compose(sweep, additions, newer, DAY, computed, historical, review)
    first = out["ruled_exclusions"][0]
    assert first["engine_version"] == newer
    assert first["alternative_source"] == ENGINE


def test_builder_rejects_naked_and_hybrid_actions():
    with pytest.raises(build.Refusal, match="pin"):
        build.validate_actions(dict(DRAFT, draft=False))
    with pytest.raises(build.Refusal, match="no decisions"):
        build.validate_actions(dict(DRAFT, approved=[{}]), allow_draft=True)


def test_publication_uses_exact_values_and_dynamic_exclusions(tmp_path):
    before = {LA: ("LA", 288.0), NJ: ("NJ", 265.6000061035156), CA_TAX: ("CA", 2)}
    after = before | {LA: ("LA", 288.00000000001), CA_TAX: ("CA", 3)}
    _, report = timing.compare(before, after, "old", "new", {CA_TAX})
    assert report["scored_outputs"] == 2
    assert report["scored_differ"] == ["|".join(LA)]
    assert report["excluded_differ"] == ["|".join(CA_TAX)]
    raw = "scenario_id,variable,state,recomputed\ns,v,CA,1\ns,v,CA,2\n"
    path = tmp_path / "duplicate.csv"
    path.write_text(raw)
    with pytest.raises(timing.Refusal, match="twice"):
        timing.read_computed(path)


@pytest.mark.parametrize("missing", ["", *CHANGES])
def test_exact_hand_coverage(tmp_path, missing):
    hand = board.load(HAND)
    changed = [
        {"scenario_id": k[0], "variable": k[1], "regenerated": v}
        for k, v in CHANGES.items()
    ]
    revisions = [{"kind": "engine_upgrade", "changed": changed}] * 7
    path = tmp_path / "reference_outputs.csv.meta.json"
    path.write_text(json.dumps({"revisions": revisions}))
    traces = {"|".join(k): {"trace": "fixture"} for k in CHANGES}
    (tmp_path / "reference_traces.json").write_text(json.dumps(traces))
    original = ",".join(narratives.FIELDS) + "\n"
    original += "".join(f"us,{s},{v},0,1,old,\n" for s, v in CHANGES)
    original += "us,s,v,1,5,unaltered,\n"
    if missing:
        hand.pop("|".join(missing))
        with pytest.raises(build.Refusal, match="missing hand"):
            narratives.write_narratives(tmp_path, original, hand_corrected=hand)
    else:
        rows, changes = narratives.write_narratives(
            tmp_path, original, hand_corrected=hand
        )
        assert len(changes) == 4 and rows.endswith("us,s,v,1,5,unaltered,\n")
        changed[0]["regenerated"] += 0.00001
        path.write_text(json.dumps({"revisions": revisions}))
        with pytest.raises(build.Refusal, match="four reviewed"):
            narratives.reviewed_upgrade(tmp_path)


@pytest.mark.parametrize(
    "field", ["new_exclusions", "regenerated_exclusions", "excluded_rechecked"]
)
def test_builder_rejects_conflicting_ruled_actions(decisions, field):
    actions = board.final_actions(decisions, ENGINE, DAY)
    actions[field].append(actions["ruled_exclusions"][0])
    message = f"{field} conflicts with a ruled exclusion"
    with pytest.raises(build.Refusal, match=message):
        build.validate_actions(actions)


@pytest.mark.parametrize(
    "change, expected",
    [
        ("move", "unreviewed reference changes"),
        ("frozen", "differs from the reference CSV"),
        ("recheck", "expected 18 historical rechecks"),
    ],
)
def test_builder_checks_base_after_catalog_validation(
    base, computed, decisions, change, expected
):
    # Change only the old reference so the reviewed grid and catalog still pass.
    actions = board.final_actions(
        decisions, decisions["ruled_exclusions"][0]["engine_version"], DAY
    )
    if (AUDIT / "final_actions.json").is_file():
        actions = board.load(AUDIT / "final_actions.json")
    if change == "move":
        key = LA
    elif change == "recheck":
        key = board.key(actions["excluded_rechecked"][0])
    else:
        key = CA_TAX
    old = copy.deepcopy(base)
    row = next(row for row in old.reference.rows if row.key == key)
    # A sub-EPS drift does not regenerate the value. Frozen values must match exactly.
    row.fields[2] = str(computed[key] + (build.EPS / 2 if change == "frozen" else 0))
    plan = build.plan_upgrade(old, actions, computed, decisions=decisions)
    assert not any("invalid board decisions" in p for p in plan.problems)
    assert any(expected in p for p in plan.problems)


def test_compare_draft_checks_the_pin_and_every_value(tmp_path, monkeypatch, computed):
    compare = load("compare_draft_1218", SCRIPTS / "compare_draft.py")
    monkeypatch.setattr(compare, "AUDIT", tmp_path / "draft")

    def write_grid(audit, values):
        path = audit / "reference-build/computed.csv"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            "scenario_id,variable,recomputed\n"
            + "".join(f"{s},{v},{x}\n" for (s, v), x in values.items())
        )
        return path

    draft = write_grid(compare.AUDIT, computed)
    write_grid(
        tmp_path / "2026-12-06-engine-upgrade", computed | dict.fromkeys(CHANGES, 0)
    )
    write_grid(tmp_path / "2026-12-17-engine-upgrade", computed | {LA: 0})
    grid = {}
    for (sid, var), amount in computed.items():
        grid.setdefault(sid, {})[var] = amount
    source = tmp_path / "base.json"
    source.write_text(json.dumps({"base": grid}))
    with pytest.raises(SystemExit, match="base digest differs"):
        compare.main(source)

    # Accept the fixture in place of the private run's raw file.
    pin = board.RULES["sha256"]["base.json"]
    monkeypatch.setattr(
        compare,
        "hashlib",
        SimpleNamespace(sha256=lambda raw: SimpleNamespace(hexdigest=lambda: pin)),
    )
    compare.main(source)
    grid[LA[0]][LA[1]] += 1e-8
    source.write_text(json.dumps({"base": grid}))
    with pytest.raises(SystemExit, match="unexpected movement"):
        compare.main(source)
    grid[LA[0]].pop(LA[1])
    source.write_text(json.dumps({"base": grid}))
    with pytest.raises(SystemExit, match="different grid keys"):
        compare.main(source)
    with draft.open("a") as stream:
        stream.write("scenario_077,snap,288\n")
    with pytest.raises(SystemExit, match="duplicate"):
        compare.read_grid(compare.AUDIT)


def test_december_18_ira_defect_guard(tmp_path, monkeypatch):
    # Load a copy next to a synthetic draft, with no real engine or sweep harness.
    audit = tmp_path / "reference_audit" / AUDIT.name
    script = audit / "scripts/check_defect_still_fixed.py"
    script.parent.mkdir(parents=True)
    script.write_bytes((SCRIPTS / script.name).read_bytes())
    (audit / "draft_actions.json").write_text(json.dumps(DRAFT))
    amounts = {
        "traditional_ira_contributions": 1000,
        "traditional_ira_deduction": 0,
        "traditional_401k_contributions": 2000,
        "adjusted_gross_income": 180000,
        "income_tax_before_refundable_credits": 30000,
        "income_tax_main_rates": 29962,
        "net_investment_income_tax": 38,
        "net_investment_income": 1000,
        "farm_rent_income": 1000,
    }

    def simulation(situation, reform):
        def calculate(name, year):
            assert year == build.YEAR
            return SimpleNamespace(sum=lambda: amounts[name])

        return SimpleNamespace(calculate=calculate)

    monkeypatch.setitem(
        sys.modules, "policyengine_us", SimpleNamespace(Simulation=simulation)
    )
    monkeypatch.setitem(sys.modules, "build_references_upgrade", build)
    defect = load("defect_upgrade_1218", script)
    base = SimpleNamespace(
        meta={}, scenarios_csv="scenario_id,scenario_json\nscenario_120,{}\n"
    )
    harness = SimpleNamespace(build_situation=lambda scenario: scenario)
    monkeypatch.setattr(build, "load_base", lambda: base)
    monkeypatch.setattr(build, "previous_engine", lambda meta: DRAFT["previous_engine"])
    monkeypatch.setattr(build, "fix_module_pins", lambda *args: [])
    monkeypatch.setattr(build, "harness_pin", lambda: {})
    monkeypatch.setattr(build, "load_module", lambda *args: harness)
    monkeypatch.setattr(build, "ported_reform", lambda fixes: None)
    monkeypatch.setattr(defect, "scenario_from_dict", lambda data: data)
    monkeypatch.setattr(defect.importlib.metadata, "version", lambda name: "0.0.0")
    with pytest.raises(SystemExit, match="expected policyengine-us"):
        defect.compute_scenario_120()
    monkeypatch.setattr(
        defect.importlib.metadata, "version", lambda name: defect.EXPECTED_ENGINE
    )
    monkeypatch.setattr(defect, "PREV_COMPUTED", tmp_path / "previous.csv")
    defect.PREV_COMPUTED.write_text(
        "scenario_id,variable,recomputed\n"
        "scenario_120,federal_income_tax_before_refundable_credits,29000\n"
    )
    out = tmp_path / "evidence.json"
    assert defect.main(["--out", str(out)]) == 0
    evidence = json.loads(out.read_text())
    assert evidence["engine"] == ENGINE
    (item,) = evidence["items"]
    assert item["defect_present"] is False
    assert item["traditional_ira_deduction"] == 0
    assert item["engine_value"] == 30000
    assert item["previous_engine_value_2_173_0"] == 29000
    assert item["farm_rent_niit_effect"] == 38
    for variable, wrong in (
        ("traditional_ira_contributions", 0),
        ("traditional_401k_contributions", 0),
        ("adjusted_gross_income", 150000),
        ("traditional_ira_deduction", 1),
    ):
        with monkeypatch.context() as patch:
            patch.setitem(amounts, variable, wrong)
            with pytest.raises(SystemExit, match="r02_ira_219g check failed"):
                defect.compute_scenario_120()
