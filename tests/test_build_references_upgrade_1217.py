"""December 17 upgrade planning, FY2026 holds and the three reviewed narratives."""

import csv
import importlib.util
import json
import re
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
from policyengine_core.parameters import Parameter

from scripts import finish_gpt63astra as driver

ROOT = Path(__file__).resolve().parents[1]
AUDIT = ROOT / "reference_audit/2026-12-17-engine-upgrade"
SCRIPTS = AUDIT / "scripts"
BUILD = AUDIT / "reference-build"
FINAL_ACTIONS = AUDIT / "final_actions.json"
TIMING = AUDIT / "verification/sweep_timing.json"
RECEIPT = AUDIT / "verification/build_receipt.json"
HAND = AUDIT / "hand_corrected_narratives.json"
DRAFT = json.loads((AUDIT / "draft_actions.json").read_text())
BUILD_FILES = (
    "computed.csv",
    "reference_outputs.csv",
    "reference_outputs.csv.meta.json",
    "reference_exclusions.json",
    "reference_traces.json",
)
NJ = ("scenario_095", "state_refundable_credits")
CHANGES = {
    ("scenario_064", "state_income_tax_before_refundable_credits"): 4499.41259765625,
    ("scenario_091", "state_income_tax_before_refundable_credits"): 790.9827270507812,
    NJ: 265.6000061035156,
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


build = load("build_upgrade_1217", SCRIPTS / "build_references_upgrade.py")
with pytest.MonkeyPatch.context() as patch:
    patch.setattr(sys, "path", sys.path.copy())
    patch.setitem(sys.modules, "build_references_upgrade", build)
    narratives = load("narratives_upgrade_1217", SCRIPTS / "narratives_upgrade.py")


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
        "engine": "policyengine-us 2.237.2",
        "previous_engine": build.previous_engine(base.meta),
        "date": "2026-12-17",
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
    return build.load_module("snap_0928_for_1217", build.FIXES / SNAP)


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


def test_narratives_state_each_amount_in_both_files():
    hand = json.loads(HAND.read_text())
    old = AUDIT.with_name("2026-12-12-engine-upgrade") / HAND.name
    assert {k: v for k, v in hand.items() if k != "|".join(NJ)} == json.loads(
        old.read_text()
    )
    assert set(hand) == {"|".join(key) for key in CHANGES}
    for key, value in CHANGES.items():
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
    original = tmp_path / "base_explanations.csv"
    original.write_bytes(driver.base_commit_blob(driver.REFERENCE_EXPLANATIONS))
    out = tmp_path / driver.REFERENCE_EXPLANATIONS.name

    def run(references, hand=HAND):
        narratives.main(
            [
                "--references",
                str(references),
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


@pytest.fixture
def references(tmp_path, base):
    changed = [
        {"scenario_id": key[0], "variable": key[1], "regenerated": value}
        for key, value in CHANGES.items()
    ]
    revision = build.upgrade_revision(
        build.Plan(changed=changed), DRAFT, bundle={}, fix_modules=[], provenance={}
    )
    meta = {"revisions": [*base.meta["revisions"], revision]}
    traces = {"|".join(key): {"trace": "fixture"} for key in CHANGES}
    (tmp_path / "reference_outputs.csv.meta.json").write_text(json.dumps(meta))
    (tmp_path / "reference_exclusions.json").write_text(json.dumps(base.exclusions))
    (tmp_path / "reference_traces.json").write_text(json.dumps(traces))
    return tmp_path


def test_three_hand_corrections_rewrite_without_a_writer(rewrite, references):
    with rewrite(references).open(newline="") as file:
        rows = {build.key_of(r): r for r in csv.DictReader(file)}
    hand = json.loads(HAND.read_text())
    for key, value in CHANGES.items():
        assert float(rows[key]["reference_value"]) == value
        assert rows[key]["explanation"] == hand["|".join(key)]


@pytest.mark.parametrize("delta", [-1, 1])
def test_rewriter_requires_exactly_seven_upgrades(rewrite, references, delta):
    path = references / "reference_outputs.csv.meta.json"
    meta = json.loads(path.read_text())
    if delta < 0:
        meta["revisions"].pop(-2)
    else:
        meta["revisions"].append(meta["revisions"][-1])
    path.write_text(json.dumps(meta))
    with pytest.raises(build.Refusal, match="seventh"):
        rewrite(references)


def test_rewriter_refuses_wrong_number_of_changes(rewrite, references):
    path = references / "reference_outputs.csv.meta.json"
    meta = json.loads(path.read_text())
    meta["revisions"][-1]["changed"].pop()
    path.write_text(json.dumps(meta))
    with pytest.raises(build.Refusal, match="exactly three"):
        rewrite(references)


@pytest.mark.parametrize("key", CHANGES)
def test_missing_hand_correction_refused_without_model(rewrite, references, key):
    hand = json.loads(HAND.read_text())
    hand.pop("|".join(key))
    partial = references / "partial.json"
    partial.write_text(json.dumps(hand))
    with pytest.raises(build.Refusal, match="1 narratives need the writer"):
        rewrite(references, partial)


def require_files(*files):
    missing = [str(path.relative_to(AUDIT)) for path in files if not path.is_file()]
    if missing:
        if driver.PUBLICATION_CHECK_SHA256 != driver.UNSET or (
            TIMING.is_file() and "publication_check" in json.loads(TIMING.read_text())
        ):
            pytest.fail(f"Publication evidence is missing {', '.join(missing)}")
        pytest.skip(f"Awaiting the lead's December 17 build: {', '.join(missing)}")


def test_final_actions_account_for_every_move(base):
    computed = BUILD / "computed.csv"
    sidecar = BUILD / "reference_outputs.csv.meta.json"
    require_files(FINAL_ACTIONS, computed, sidecar)
    actions = json.loads(FINAL_ACTIONS.read_text())
    build.validate_actions(actions)
    assert actions["engine"] == DRAFT["engine"]
    assert actions["previous_engine"] == DRAFT["previous_engine"]
    with computed.open(newline="") as source:
        rows = list(csv.DictReader(source))
    board = base.reference.values()
    assert [build.key_of(r) for r in rows] == list(board)
    values = {build.key_of(r): float(r["recomputed"]) for r in rows}
    assert board["scenario_079", "snap"] == values["scenario_079", "snap"] == 2376
    for row in rows:
        key = build.key_of(row)
        assert float(row["frozen"]) == board[key]
        assert row["moved"] == str(build.beyond(key[1], board[key], values[key]))
    plan = build.plan_upgrade(base, actions, values)
    assert plan.problems == []
    assert plan.new_values == CHANGES
    metadata = json.loads(sidecar.read_text())
    revisions = metadata["revisions"]
    assert revisions[:-1] == base.meta["revisions"]
    assert sum(r["kind"] == "engine_upgrade" for r in revisions) == 7
    revision = revisions[-1]
    assert revision["kind"] == "engine_upgrade"
    assert revision["engine_version"] == actions["engine"]
    assert revision["previous_engine_version"] == actions["previous_engine"]
    assert revision["parameter_holds"] == HOLDS
    assert revision["provenance"]["builder_sha256"] == build.sha256(build.__file__)
    assert revision["provenance"]["actions_sha256"] == build.sha256(FINAL_ACTIONS)
    assert revision["changed"] == plan.changed
    assert revision["excluded_outputs_rechecked"] == plan.rechecked
    assert revision["regenerated_exclusions"] == revision["new_exclusions"] == []
    causes = {build.key_of(item): item["cause"] for item in plan.changed}
    assert causes[NJ] == "nj_childless_eitc_10525"


def test_only_three_references_change_and_exclusions_are_retained(base):
    path = BUILD / "reference_outputs.csv"
    exclusions = BUILD / "reference_exclusions.json"
    sidecar = BUILD / "reference_outputs.csv.meta.json"
    require_files(path, exclusions, sidecar)
    assert build.sha256(path) == json.loads(sidecar.read_text())["reference_csv_sha256"]
    expected = build.render_reference_csv(base.reference, CHANGES)
    assert path.read_bytes() == expected.encode()
    records = json.loads(exclusions.read_text())["exclusions"]
    assert records == base.exclusions["exclusions"]


def computed_values(path):
    with path.open(newline="") as source:
        return {build.key_of(r): float(r["recomputed"]) for r in csv.DictReader(source)}


def test_defect_evidence_matches_the_sweep(base):
    version = build.engine_number(DRAFT["engine"])
    path = AUDIT / f"evidence/pe{version}_defect_check.json"
    computed = BUILD / "computed.csv"
    require_files(path, computed)
    evidence = json.loads(path.read_text())
    assert evidence["engine"] == DRAFT["engine"]
    assert evidence["builder_sha256"] == build.sha256(build.__file__)
    assert evidence["generator_sha256"] == build.sha256(
        SCRIPTS / "check_defect_still_fixed.py"
    )
    (ira,) = evidence["items"]
    check_defect_values(base, ira, computed_values(computed))


def check_defect_values(base, ira, values):
    key = ("scenario_120", "federal_income_tax_before_refundable_credits")
    assert build.key_of(ira) == key
    assert ira["engine_value"] == values[key]
    assert ira["traditional_ira_contributions"] > 0
    assert ira["traditional_401k_contributions"] > 0
    assert ira["traditional_ira_deduction"] == 0
    previous = (ROOT / build.BASE_TRACES).with_name("computed.csv")
    assert build.sha256(previous) == (
        "e064561b520730b8584c4b8768a1cc6e90b7954d8c7030ed8dc2e4909737537a"
    )
    old = computed_values(previous)
    defects = {
        build.key_of(item)
        for item in base.exclusions["exclusions"]
        if item["reason_code"] == build.ENGINE_DEFECT
    }
    defects.remove(key)
    assert defects == {
        ("scenario_005", "federal_income_tax_before_refundable_credits"),
        ("scenario_052", "federal_income_tax_before_refundable_credits"),
        ("scenario_080", "snap"),
        ("scenario_081", "state_income_tax_before_refundable_credits"),
    }
    for defect in defects:
        assert values[defect] == old[defect], defect


def test_pennsylvania_snap_regression_refused(base):
    values = computed_values((ROOT / build.BASE_TRACES).with_name("computed.csv"))
    ira = {
        "scenario_id": "scenario_120",
        "variable": "federal_income_tax_before_refundable_credits",
        "traditional_ira_contributions": 1,
        "traditional_401k_contributions": 1,
        "traditional_ira_deduction": 0,
    }
    ira["engine_value"] = values[build.key_of(ira)]
    check_defect_values(base, ira, values)
    assert values["scenario_080", "snap"] == 3240
    values["scenario_080", "snap"] = 3576
    with pytest.raises(AssertionError, match="scenario_080"):
        check_defect_values(base, ira, values)


def test_build_receipt_verified_the_wheel():
    require_files(RECEIPT)
    receipt = json.loads(RECEIPT.read_text())
    assert receipt["version"] == build.engine_number(DRAFT["engine"])
    assert receipt["files_verified"] > 0
    assert receipt["editable"] is False
    assert receipt["imported_from_package"] is True
    for key in ("problems", "files_mismatched", "files_unrecorded", "symlinks"):
        assert receipt[key] == []


def test_sweep_timing_and_first_output():
    require_files(TIMING, BUILD / "computed.csv")
    check_sweep_timing(json.loads(TIMING.read_text()), BUILD / "computed.csv")


def check_sweep_timing(report, computed):
    sweep = report["reference_sweep"]
    assert sweep["engine"] == build.engine_number(DRAFT["engine"])
    assert sweep["exit_code"] == 1
    assert sweep["builder_sha256"] == build.sha256(build.__file__)
    assert sweep["first_output_sha256"] == build.sha256(computed)
    assert sweep["engine_install"]["version"] == sweep["engine"]
    assert sweep["engine_install"]["fresh_bytecode_cache"] is True
    after = report["pypi_after_sweep"]
    assert after["source"] == "https://pypi.org/pypi/policyengine-us/json"
    assert after["read_at_utc"] > sweep["first_output_at_utc"]
    if "publication_check" in report:
        assert after["read_at_utc"] < report["pypi"]["read_at_utc"]
    uploads = after["wheel_uploaded_at_utc"]
    installed = sweep["engine_installed_at_utc"][:19]
    first = sweep["first_output_at_utc"][:19]
    assert uploads[sweep["engine"]][:19] <= installed <= first
    assert all(
        stamp[:19] >= first
        for version, stamp in uploads.items()
        if version != sweep["engine"]
    )


def test_final_build_receipt():
    require_files(TIMING, FINAL_ACTIONS, *(BUILD / name for name in BUILD_FILES))
    check_final_build(json.loads(TIMING.read_text()), FINAL_ACTIONS, BUILD)


def check_final_build(report, actions, directory):
    final = report["final_build"]
    assert final["engine"] == report["reference_sweep"]["engine"]
    assert final["builder_sha256"] == build.sha256(build.__file__)
    assert final["actions_sha256"] == build.sha256(actions)
    assert final["build_sha256"] == {
        name: build.sha256(directory / name) for name in BUILD_FILES
    }
    metadata = json.loads((directory / "reference_outputs.csv.meta.json").read_text())
    assert (
        report["pypi_after_sweep"]["read_at_utc"][:19]
        <= final["started_at_utc"][:19]
        <= metadata["regenerated_at_utc"][:19]
        <= final["ended_at_utc"][:19]
    )
    if "publication_check" in report:
        assert final["ended_at_utc"] <= report["pypi"]["read_at_utc"]


@pytest.mark.parametrize(
    "missing", ["reference_sweep", "builder_sha256", "pypi_after_sweep", "final_build"]
)
def test_publication_requires_complete_timing(tmp_path, missing):
    engine = build.engine_number(DRAFT["engine"])
    actions = tmp_path / "final_actions.json"
    actions.write_text("{}")
    for name in BUILD_FILES:
        (tmp_path / name).write_text(name)
    (tmp_path / "reference_outputs.csv.meta.json").write_text(
        json.dumps({"regenerated_at_utc": "2026-12-17T12:06:00.123+00:00"})
    )
    computed = tmp_path / "computed.csv"
    initial = {
        "source": "https://pypi.org/pypi/policyengine-us/json",
        "read_at_utc": "2026-12-17T12:04:00Z",
        "newest_at_read": engine,
        "wheel_uploaded_at_utc": {engine: "2026-12-17T12:01:00Z"},
        "yanked_newer": {},
    }
    report = {
        "reference_sweep": {
            "engine": engine,
            "exit_code": 1,
            "engine_installed_at_utc": "2026-12-17T12:02:00Z",
            "engine_install": {"version": engine, "fresh_bytecode_cache": True},
            "first_output_at_utc": "2026-12-17T12:03:00Z",
            "first_output_sha256": build.sha256(computed),
            "builder_sha256": build.sha256(build.__file__),
        },
        "pypi_after_sweep": initial,
        "final_build": {
            "engine": engine,
            "started_at_utc": "2026-12-17T12:05:00Z",
            "ended_at_utc": "2026-12-17T12:07:00Z",
            "builder_sha256": build.sha256(build.__file__),
            "actions_sha256": build.sha256(actions),
            "build_sha256": {
                name: build.sha256(tmp_path / name) for name in BUILD_FILES
            },
        },
        "pypi": dict(initial, read_at_utc="2026-12-17T12:08:00Z"),
        "publication_check": {"engine": engine},
    }
    check_sweep_timing(report, computed)
    check_final_build(report, actions, tmp_path)
    if missing == "builder_sha256":
        del report["reference_sweep"][missing]
    else:
        del report[missing]
    try:
        with pytest.raises((AssertionError, KeyError), match=missing):
            check_sweep_timing(report, computed)
            check_final_build(report, actions, tmp_path)
    except pytest.skip.Exception:
        pytest.fail("A publication record must not skip timing checks")


@pytest.mark.parametrize("pinned", [False, True])
def test_publication_requires_the_final_build_files(tmp_path, monkeypatch, pinned):
    timing = tmp_path / "sweep_timing.json"
    if pinned:
        monkeypatch.setattr(driver, "PUBLICATION_CHECK_SHA256", "a" * 64)
    else:
        timing.write_text(json.dumps({"publication_check": {}}))
    monkeypatch.setitem(globals(), "TIMING", timing)
    monkeypatch.setitem(globals(), "AUDIT", tmp_path)
    with pytest.raises(pytest.fail.Exception, match="reference_traces.json"):
        require_files(timing, tmp_path / "reference_traces.json")


def test_driver_pins_and_publication_check(rewrite):
    if driver.REFERENCE_AUDIT != AUDIT.relative_to(ROOT):
        pytest.skip("Superseded by a later reference audit")
    require_files(TIMING, FINAL_ACTIONS, RECEIPT, *(BUILD / n for n in BUILD_FILES))
    report = json.loads(TIMING.read_text())
    if "publication_check" not in report:
        assert driver.PUBLICATION_CHECK_SHA256 == driver.UNSET
        pytest.skip("Awaiting the lead's publication check")
    driver.require_release_pins()
    assert driver.REFERENCE_AUDIT == AUDIT.relative_to(ROOT)
    assert driver.COMPUTED_SHA256 == build.sha256(BUILD / "computed.csv")
    traces = BUILD / "reference_traces.json"
    assert driver.REFERENCE_TRACES_SHA256 == build.sha256(traces)
    assert driver.UPGRADE_ACTIONS_SHA256 == build.sha256(FINAL_ACTIONS)
    assert driver.BUILD_RECEIPT_SHA256 == build.sha256(RECEIPT)
    assert driver.UPGRADE_NARRATIVES_SCRIPT_SHA256 == build.sha256(narratives.__file__)
    assert driver.UPGRADE_HAND_NARRATIVES_SHA256 == build.sha256(HAND)
    assert driver.UPGRADED_EXPLANATIONS_SHA256 == build.sha256(rewrite(BUILD))
    day = report["pypi"]["read_at_utc"][:10]
    record = driver.verify_publication_record(checked_on_or_after=day)
    assert record["engine"] == report["pypi"]["newest_at_read"]
