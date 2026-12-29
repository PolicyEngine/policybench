"""The publication conventions the Claude Opus 5.6 and Claude Sonnet 5.6 release adds,
and how its build loads them.

No engine runs here. Each module meets a made-up tree in the engine's shape: the
published amounts through 2025, and raised ones from 2026, as the engine projects them.
The base key and the September modules' pins are the real ones, read from git.

The build's list, ADDED_CONVENTIONS, may lose a name. These tests then still check both
modules, and hold the build to whatever the list says.
"""

from __future__ import annotations

import hashlib
import importlib.util
import json
import os
import shutil
import sys
import types
from argparse import Namespace
from importlib.metadata import version
from pathlib import Path

import pytest
from policyengine_core.parameters import ParameterNode

import policybench
from policybench.release_facts import load_release_facts

ROOT = Path(__file__).resolve().parents[1]
FACTS = load_release_facts(ROOT / "docs/claude56/release.json")
AUDIT = ROOT / "reference_audit" / FACTS.audit_dir
FIXES = AUDIT / "fixes"
SEPTEMBER = ROOT / "reference_audit/2026-09-28/fixes"
LOCAL, ARKANSAS = "latest_c_irs_local_sales_tax_2025", "latest_c_ar_published_2026"
INFINITE = float("inf")


def load(path: Path):
    spec = importlib.util.spec_from_file_location(f"convention_{path.stem}", path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


builder = load(AUDIT / "scripts/build_references_upgrade.py")
local, arkansas = (load(FIXES / f"{name}.py") for name in (LOCAL, ARKANSAS))
MODULES = {LOCAL: local, ARKANSAS: arkansas}


# --- A tree in the engine's shape --------------------------------------------


def series(published, raised=None) -> dict:
    return {
        "2015-01-01": published,
        "2026-01-01": published if raised is None else raised,
    }


def local_tables() -> dict:
    """The four tables, raised by 2% from 2026, and the engine's zeros for a place
    with no table."""
    tables = {
        letter: {
            str(size): {
                str(row): series(int(amount), int(amount) * 1.02)
                for row, amount in enumerate(line.split(), 1)
            }
            for size, line in enumerate(sizes, 1)
        }
        for letter, sizes in local.TABLES.items()
    }
    empty = {str(s): {str(r): series(0) for r in range(1, 20)} for s in range(1, 7)}
    return {**tables, "NONE": empty}


SCALE_TYPES = {"amount": "single_amount", "rate": "marginal_rate"}


def scale(child: str, rows, kind: str | None = None) -> dict:
    """Brackets whose bounds the engine raises by 3% and rounds to $100. The type says
    how the engine reads them."""
    return {
        "metadata": {"type": kind or SCALE_TYPES[child]},
        "brackets": [
            {
                "threshold": series(
                    bound,
                    bound if bound in (0, INFINITE) else round(bound * 0.0103) * 100,
                ),
                child: series(value),
            }
            for bound, value in rows
        ],
    }


def arkansas_schedule() -> dict:
    """The schedule typed from the 2026 Acts, not from the module."""
    lower = [(0, 0.0), (5_600, 0.02), (11_200, 0.03), (16_000, 0.034), (26_400, 0.037)]
    steps = [(94_700 + 100 * n, 290 - 10 * n) for n in range(30)]
    return {
        "use_published_reduction": {"2015-01-01": True, "2026-01-01": False},
        "rate": scale("amount", [*lower, (INFINITE, 0.059), (INFINITE, 0.066)]),
        "reduction": scale("amount", [(0, 0), (5_600, 111.98)]),
        "high_income": {
            "threshold": series(94_700, 97_500),
            "rate": scale("rate", [(0, 0.02), (4_700, 0.037)]),
            "bracket_adjustment": scale("amount", steps),
        },
        "tax_table": {"threshold": series(100_000)},
    }


def tree(tables: dict | None = None, schedule: dict | None = None) -> Namespace:
    """Both corners of the parameter tree, under the names the engine gives them."""
    tax = ParameterNode("local", data=local_tables() if tables is None else tables)
    main = ParameterNode(
        "main", data=arkansas_schedule() if schedule is None else schedule
    )
    itemized = Namespace(
        salt_and_real_estate=Namespace(local_sales_tax_table=Namespace(tax=tax))
    )
    income = Namespace(rates=Namespace(main=main))
    return Namespace(
        gov=Namespace(
            irs=Namespace(deductions=Namespace(itemized=itemized)),
            states=Namespace(ar=Namespace(tax=Namespace(income=income))),
        ),
        corners=(tax, main),
    )


def values(parameters: Namespace) -> dict[str, tuple]:
    """Every parameter's value in 2025, 2026 and 2027."""
    return {
        leaf.name: tuple(leaf(f"{year}-01-01") for year in (2025, 2026, 2027))
        for corner in parameters.corners
        for leaf in corner.get_descendants()
        if hasattr(leaf, "values_list")
    }


def changes(module, parameters: Namespace) -> dict[str, tuple]:
    """What a module changes on a tree: each parameter's values before and after."""
    before = values(parameters)
    assert module._convention(parameters) is parameters
    after = values(parameters)
    assert set(before) == set(after)
    return {
        name: (before[name], after[name])
        for name in before
        if before[name] != after[name]
    }


# --- What each module holds ---------------------------------------------------


@pytest.mark.parametrize("name, moved", [(LOCAL, 456), (ARKANSAS, 36)])
def test_a_module_holds_the_published_amount_for_2026_alone(name, moved):
    changed = changes(MODULES[name], tree())
    assert len(changed) == moved
    assert {path.split(".")[0] for path in changed} == {
        "local" if name == LOCAL else "main"
    }
    for path, (before, after) in changed.items():
        published, raised, later = before
        assert raised != published, path
        assert after == (published, published, later), path


@pytest.mark.parametrize("name", MODULES)
def test_a_module_applies_more_than_once(name):
    """The engine applies a reform again after it looks for structural reforms."""
    parameters = tree()
    assert changes(MODULES[name], parameters)
    assert changes(MODULES[name], parameters) == {}


def test_the_two_modules_touch_different_parameters():
    both, order = tree(), (local, arkansas)
    first, second = (changes(module, both) for module in order)
    assert not set(first) & set(second)
    other = tree()
    for module in reversed(order):
        changes(module, other)
    assert values(both) == values(other)


def test_no_september_module_reaches_these_parameters():
    for path in SEPTEMBER.glob("*.py"):
        text = path.read_text()
        assert "local_sales_tax_table" not in text, path.name
        assert ".states.ar." not in text, path.name


def test_the_local_tables_are_the_printed_ones():
    """Amounts a second reader took from page 18 of the instructions."""
    read = {
        ("A", 1): {1: 56, 2: 77, 3: 87},
        ("B", 1): {1: 69, 2: 93, 3: 105},
        ("C", 1): {1: 88, 2: 119, 3: 133},
        ("A", 2): {9: 145, 10: 152},
        ("B", 2): {9: 177, 10: 186},
    }
    for (letter, size), amounts in read.items():
        line = local.TABLES[letter][size - 1].split()
        assert {row: int(line[row - 1]) for row in amounts} == amounts
    for letter, sizes in local.TABLES.items():
        rows = [[int(amount) for amount in line.split()] for line in sizes]
        assert len(rows) == 6 and {len(row) for row in rows} == {19}, letter
        # The tax rises with income and with family size.
        assert all(row == sorted(set(row)) for row in rows), letter
        assert all(list(c) == sorted(set(c)) for c in zip(*rows)), letter


# --- What stops a module ------------------------------------------------------


def broken_tables(change) -> Namespace:
    tables = local_tables()
    change(tables)
    return tree(tables=tables)


@pytest.mark.parametrize(
    "change",
    [
        lambda t: t["D"]["6"].update({"19": series(348, 355)}),
        lambda t: t.pop("D"),
        lambda t: t.update(E=t["D"]),
        lambda t: t["D"].pop("6"),
        lambda t: t["D"].update({"7": t["D"]["6"]}),
        lambda t: t["D"]["6"].pop("19"),
        lambda t: t["D"]["6"].update({"20": series(400)}),
    ],
    ids=[
        "an amount",
        "no table D",
        "a table E",
        "no size 6",
        "a size 7",
        "no row 19",
        "a row 20",
    ],
)
def test_changed_local_tables_stop_the_module_before_it_writes(change):
    """Each fault is in the last table, so the ones before it would have been
    written first."""
    parameters = broken_tables(change)
    before = values(parameters)
    with pytest.raises(local.Refusal):
        local._convention(parameters)
    assert values(parameters) == before


def bound_moved(schedule):
    """The engine's file gives another amount than the Act's."""
    schedule["high_income"]["rate"]["brackets"][1]["threshold"] = series(4_800, 4_900)


def adjustment_moved(schedule):
    schedule["high_income"]["bracket_adjustment"]["brackets"][29]["amount"] = series(5)


@pytest.mark.parametrize(
    "change",
    [
        bound_moved,
        adjustment_moved,
        lambda s: s["high_income"].update(threshold=series(95_000, 97_800)),
        lambda s: s["rate"]["brackets"][4].update(amount=series(0.039)),
        lambda s: s["rate"]["brackets"].pop(),
        lambda s: s["high_income"]["rate"]["brackets"].pop(),
        lambda s: s["high_income"]["bracket_adjustment"]["brackets"].pop(),
        lambda s: s["rate"]["brackets"][5].update(threshold=series(40_000)),
        lambda s: s.update(use_published_reduction={"2015-01-01": True}),
        lambda s: s.update(top_rate={"threshold": series(250_000, 257_500)}),
        lambda s: s["high_income"].update(cap=series(100_000, 103_000)),
        lambda s: s.pop("reduction"),
    ],
    ids=[
        "the $4,700 bound",
        "an adjustment",
        "the $94,700 bound",
        "a rate",
        "a lower row gone",
        "a high-income row gone",
        "an adjustment row gone",
        "a retired row back",
        "a card for 2026",
        "a new schedule",
        "a new high-income amount",
        "the printed reduction gone",
    ],
)
def test_a_changed_arkansas_schedule_stops_the_module_before_it_writes(change):
    schedule = arkansas_schedule()
    change(schedule)
    parameters = tree(schedule=schedule)
    before = values(parameters)
    with pytest.raises(arkansas.Refusal):
        arkansas._convention(parameters)
    assert values(parameters) == before


def rescaled(path: str, child: str, kind: str | None = None):
    """The same bounds and values under another child name or read as another kind."""

    def change(schedule):
        *above, name = path.split(".")
        node = schedule
        for step in above:
            node = node[step]
        rows = [
            [next(iter(bracket[key].values())) for key in bracket]
            for bracket in node[name]["brackets"]
        ]
        node[name] = scale(child, rows, kind)

    return change


SCALE_FAULTS = {
    "the lower schedule holds rates": (rescaled("rate", "rate"), "holds .*'rate'"),
    "the lower schedule adds up": (
        rescaled("rate", "amount", "marginal_amount"),
        "read as a MarginalAmountTaxScale",
    ),
    "the high-income rates hold amounts": (
        rescaled("high_income.rate", "amount"),
        "holds .*'amount'",
    ),
    "the high-income rates are averages": (
        rescaled("high_income.rate", "average_rate", "marginal_rate"),
        "holds .*'average_rate'",
    ),
    "the adjustments hold rates": (
        rescaled("high_income.bracket_adjustment", "rate"),
        "holds .*'rate'",
    ),
    "the adjustments add up": (
        rescaled("high_income.bracket_adjustment", "amount", "marginal_amount"),
        "read as a MarginalAmountTaxScale",
    ),
    "one amount in a scale's place": (
        lambda s: s["high_income"].update(rate=series(0.037)),
        "isn't a scale",
    ),
    "a scale in one amount's place": (
        lambda s: s["high_income"].update(threshold=scale("amount", [(0, 94_700)])),
        "isn't one amount",
    ),
}


def filler(size: int = 6, row: int = 19, **changed) -> dict:
    """The zeros for a place with no table, up to one size and one row. ``changed`` is
    the last cell."""
    rows = {
        str(s): {str(r): series(0) for r in range(1, row + 1)}
        for s in range(1, size + 1)
    }
    if changed:
        rows[str(size)][str(row)] = series(**changed)
    return rows


FILLER_FAULTS = {
    "no filler": (lambda t: t.pop("NONE"), "gained or lost .*NONE"),
    "an amount in it": (lambda t: t.update(NONE=filler(published=5)), "is 5 in 2025"),
    "an amount from 2026": (
        lambda t: t.update(NONE=filler(published=0, raised=1)),
        "is 1 in 2026",
    ),
    "no last row": (lambda t: t.update(NONE=filler(row=18)), "gained or lost .*19"),
    "no last size": (lambda t: t.update(NONE=filler(size=5)), "gained or lost .*6"),
    "one zero for all of it": (lambda t: t.update(NONE=series(0)), "holds no rows"),
}


def unasserted(name: str) -> types.ModuleType:
    """The module as Python runs it with its assertions off."""
    path = FIXES / f"{name}.py"
    module = types.ModuleType(f"unasserted_{name}")
    exec(compile(path.read_text(), str(path), "exec", optimize=2), module.__dict__)
    return module


def refuses_before_it_writes(module, parameters: Namespace, message: str) -> None:
    before = values(parameters)
    with pytest.raises(module.Refusal, match=message):
        module._convention(parameters)
    assert values(parameters) == before


@pytest.mark.parametrize(
    "read", [MODULES.get, unasserted], ids=["as it runs", "no assertions"]
)
@pytest.mark.parametrize("fault", SCALE_FAULTS)
def test_another_kind_of_scale_stops_the_arkansas_module(fault, read):
    """The numbers are the Act's. The engine would work out another tax from them."""
    change, message = SCALE_FAULTS[fault]
    schedule = arkansas_schedule()
    change(schedule)
    refuses_before_it_writes(read(ARKANSAS), tree(schedule=schedule), message)


@pytest.mark.parametrize(
    "read", [MODULES.get, unasserted], ids=["as it runs", "no assertions"]
)
@pytest.mark.parametrize("fault", FILLER_FAULTS)
def test_a_changed_filler_stops_the_local_table_module(fault, read):
    """The filler is read after the four tables, so they would have been written."""
    change, message = FILLER_FAULTS[fault]
    refuses_before_it_writes(read(LOCAL), broken_tables(change), message)


def test_the_modules_stop_with_assertions_off_too():
    """One fault each that the first versions left to an assertion."""
    schedule = arkansas_schedule()
    schedule.update(use_published_reduction={"2015-01-01": True})
    refuses_before_it_writes(
        unasserted(ARKANSAS), tree(schedule=schedule), "a card of raised bounds"
    )
    moved = broken_tables(lambda t: t["D"]["6"].update({"19": series(348, 355)}))
    refuses_before_it_writes(unasserted(LOCAL), moved, "is 348 in 2025 and not 347")


@pytest.mark.parametrize("name", MODULES)
def test_a_module_writes_the_same_with_assertions_off(name):
    assert changes(unasserted(name), tree()) == changes(MODULES[name], tree())


# --- How the build loads them -------------------------------------------------


@pytest.fixture(scope="module")
def base():
    return builder.load_base()


@pytest.fixture(params=["as listed", "without the first", "none"])
def listed(request, monkeypatch):
    """The build's list as it is, one name shorter, and empty."""
    names = dict(builder.ADDED_CONVENTIONS)
    if request.param == "without the first":
        names = dict(list(names.items())[1:])
    if request.param == "none":
        names = {}
    monkeypatch.setattr(builder, "ADDED_CONVENTIONS", names)
    return names


def conventions(pins: list[dict]) -> int:
    """The count the freeze reads from the sidecar: its latest_c_ modules."""
    return sum(pin["module"].startswith("latest_c_") for pin in pins)


def test_the_pins_are_the_bases_then_the_listed_modules(base, listed):
    inherited = builder.last_upgrade(base.meta)["fix_modules"]
    pins = builder.fix_module_pins(base.meta, builder.FIXES)
    added = pins[len(inherited) :]
    assert pins[: len(inherited)] == inherited
    assert [pin["module"] for pin in added] == [f"{name}.py" for name in listed]
    for pin in added:
        assert (ROOT / pin["path"]).parent == FIXES
        assert builder.sha256(ROOT / pin["path"]) == pin["sha256"]
    assert conventions(pins) == conventions(inherited) + len(listed)
    assert len({pin["module"] for pin in pins}) == len(pins)
    json.dumps(pins)


def test_the_record_says_how_many_conventions_were_added(listed):
    actions = {
        "date": "MOCK",
        "previous_engine": "policyengine-us 1.0.0",
        "engine": "policyengine-us 2.0.0",
        "returned_exclusions": [],
    }
    said = builder.upgrade_sentence(builder.Plan(), actions)
    more = {0: "", 1: " and one more", 2: " and two more"}[len(listed)]
    assert f" with the same pre-freeze conventions{more} ({builder.AUDIT_REL}), " in (
        said
    )


def test_the_listed_modules_run_after_the_september_ones(listed, monkeypatch):
    ran = []

    def stand_in(name, path):
        def apply(system):
            ran.append(path)

        return Namespace(reform=type("reform", (), {"apply": apply}))

    monkeypatch.setattr(builder, "load_module", stand_in)
    system = builder.ported_reform(builder.FIXES)()
    system.modify_parameters = lambda change: ran.append("hold")
    system.apply()
    assert ran == [
        "hold",
        "hold",
        SEPTEMBER / "latest_final.py",
        *(FIXES / f"{name}.py" for name in listed),
    ]


@pytest.mark.parametrize("name", MODULES)
def test_each_modules_reform_applies_its_convention(name):
    parameters, module = tree(), MODULES[name]
    before = values(parameters)
    module.reform.apply(Namespace(modify_parameters=lambda change: change(parameters)))
    assert values(parameters) != before
    assert module.FIX_ID == name and module.DESCRIPTION


@pytest.mark.parametrize("fault", ["edited", "missing"])
def test_a_module_that_is_not_the_pinned_one_is_refused(
    base, fault, monkeypatch, tmp_path
):
    if not builder.ADDED_CONVENTIONS:
        pytest.skip("this release adds no convention")
    folder = tmp_path / "fixes"
    shutil.copytree(FIXES, folder, ignore=shutil.ignore_patterns("__pycache__"))
    path = folder / f"{list(builder.ADDED_CONVENTIONS)[-1]}.py"
    if fault == "edited":
        path.write_text(path.read_text() + "\n")
    else:
        path.unlink()
    monkeypatch.setattr(builder, "ADDED_FIXES", folder)
    with pytest.raises(builder.Refusal, match="is not the module"):
        builder.fix_module_pins(base.meta, builder.FIXES)
    monkeypatch.setattr(builder, "load_module", lambda name, path: None)
    with pytest.raises(builder.Refusal, match="is not the module"):
        builder.ported_reform(builder.FIXES)


def engine_corners(package: Path) -> tuple[ParameterNode, ParameterNode]:
    """The two corners as an installed engine's own files have them, before it raises
    any amount. Only these files are read, and no engine is built."""
    at = package / "parameters/gov"
    local_tax = (
        at / "irs/deductions/itemized/salt_and_real_estate/local_sales_tax_table"
    )
    main = at / "states/ar/tax/income/rates/main"
    return (
        ParameterNode("local", directory_path=str(local_tax)).children["tax"],
        ParameterNode("main", directory_path=str(main)),
    )


def corner_problems(package: Path) -> list[str]:
    """What the modules' own guards let through: a card flag that isn't plainly false
    for 2026, a bound or an amount that isn't a number, and a name that is one other
    name written another way (1 beside "1")."""
    problems = []
    tables, main = engine_corners(package)
    if main.children["use_published_reduction"]("2026-01-01") is not False:
        problems.append("the card flag for 2026 isn't false")

    def walk(node, where):
        children = getattr(node, "children", None)
        if children:
            names = [str(name) for name in children]
            if len(set(names)) != len(names) or not all(
                isinstance(name, str) for name in children
            ):
                problems.append(f"{where} has names that aren't plain text: {names}")
            for name, child in children.items():
                walk(child, f"{where}.{name}")
        for index, bracket in enumerate(getattr(node, "brackets", ())):
            walk(bracket, f"{where}[{index}]")
        if children or hasattr(node, "brackets"):
            return
        value = node("2026-01-01")
        if type(value) not in (int, float) and not where.endswith("reduction"):
            problems.append(f"{where} is {value!r} in 2026")

    walk(tables, "local")
    for name in ("high_income", "rate"):
        walk(main.children[name], name)
    return problems


def test_the_release_engines_own_files_hold_what_the_modules_expect():
    """Each module stops at a change it knows of. This looks for the ones it would let
    through, in the engine the references are built on."""
    if version("policyengine-us") != FACTS.engine_version:
        pytest.skip("the project moves to the release's engine on the release commit")
    package = importlib.util.find_spec("policyengine_us").submodule_search_locations[0]
    assert corner_problems(Path(package)) == []


# --- The tree the sweep hands them -------------------------------------------


@pytest.fixture
def sweep_applies(base, monkeypatch, tmp_path):
    """``board_release.py`` as a sweep loads it, with the release's builder and modules,
    applied to a tree. MOCK: the sidecar, and what the September modules and the holds
    do, which ``between`` stands in for."""
    audit = tmp_path / "reference_audit" / FACTS.audit_dir
    meantime, sha = {}, {}
    for name, text in (
        ("build_references_upgrade.py", f"from {builder.__name__} import *\n"),
        ("board_exclusions.py", ""),
    ):
        path = audit / "scripts" / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
        sha[name] = hashlib.sha256(text.encode()).hexdigest()
    revision = {
        "fix_modules": builder.fix_module_pins(base.meta, builder.FIXES),
        "provenance": {
            "builder_sha256": sha["build_references_upgrade.py"],
            "importer_sha256": sha["board_exclusions.py"],
        },
    }
    build = audit / "reference-build"
    build.mkdir()
    (build / "reference_outputs.csv.meta.json").write_text(
        json.dumps({"revisions": [revision]})
    )
    for name in ("board_release.py", "checked_reform.py"):
        shutil.copy2(FIXES / name, tmp_path)
    shutil.copy2(builder.SALES_TAX_SOURCE, tmp_path)
    monkeypatch.setattr(policybench, "__file__", str(tmp_path / "policybench/x.py"))
    real = builder.load_module

    def load_module(name, path):
        if path.parent == FIXES:
            return real(name, path)
        apply = staticmethod(lambda system: meantime["between"](system.parameters))
        return Namespace(reform=type("reform", (), {"apply": apply}))

    monkeypatch.setattr(builder, "load_module", load_module)
    monkeypatch.setattr(builder, "hold_schedule_minimum", lambda parameters: None)
    monkeypatch.setattr(builder, "hold_snap_fy2026", lambda parameters, snap: None)
    board = load(tmp_path / "board_release.py")

    def apply(parameters, between=lambda parameters: None):
        meantime["between"] = between
        system = Namespace(
            parameters=parameters, modify_parameters=lambda change: change(parameters)
        )
        board.reform.apply(system)

    return apply


def corner(parameters: Namespace, name: str) -> Namespace:
    """The part of the tree one module changes."""
    return Namespace(corners=(parameters.corners[[LOCAL, ARKANSAS].index(name)],))


def put(path: str, value, period: str = "2026"):
    """Give one parameter another value. A number in the path is a scale's row."""

    def change(part):
        (node,) = part.corners
        for step in path.split("."):
            rows = getattr(node, "brackets", None)
            node = node.children[step] if rows is None else rows[int(step)]
        node.update(period=period, value=value)

    return change


def number_a_size(part):
    """Table A gets a second size 1, named by a number."""
    sizes = part.corners[0].children["A"].children
    sizes[1] = sizes["1"]


# None of these stops the module itself.
ANOTHER_VALUE = {
    "a table's amount": (LOCAL, put("A.1.1", 60)),
    "a later year's amount": (LOCAL, put("D.6.19", 400, "2027")),
    "a bound": (ARKANSAS, put("high_income.threshold", 95_000)),
    "a scale's bound": (ARKANSAS, put("rate.1.threshold", 5_800)),
    "a bound of the tax table": (ARKANSAS, put("tax_table.threshold", 90_000)),
}
ANOTHER_FORM = {
    "a size named by a number": (LOCAL, number_a_size),
    "no card flag": (ARKANSAS, put("use_published_reduction", None)),
    "a number for the card flag": (ARKANSAS, put("use_published_reduction", 0)),
    "a flag for a rate": (ARKANSAS, put("rate.0.amount", False)),
    "no amount in a retired row": (ARKANSAS, put("rate.5.amount", None)),
    "no number in a retired row": (ARKANSAS, put("rate.5.amount", float("nan"))),
}


def test_the_sweep_applies_the_listed_modules_each_time(sweep_applies):
    """The engine applies a reform again after it looks for structural reforms."""
    direct, swept = tree(), tree()
    for name in builder.ADDED_CONVENTIONS:
        MODULES[name]._convention(direct)
    for _ in range(2):
        sweep_applies(swept)
        assert values(swept) == values(direct) != values(tree())


@pytest.mark.parametrize(
    "fault, loaded",
    [
        *((fault, False) for fault in [*ANOTHER_VALUE, *ANOTHER_FORM]),
        *((fault, True) for fault in ANOTHER_FORM),
    ],
)
def test_the_sweep_stops_where_a_module_wouldnt(sweep_applies, fault, loaded):
    """Something changes a module's part of the tree after the engine loads it, or the
    engine loads it in a form the module would misread."""
    name, change = {**ANOTHER_VALUE, **ANOTHER_FORM}[fault]
    if name not in builder.ADDED_CONVENTIONS:
        pytest.skip("the build doesn't apply this module")
    parameters, alone = tree(), tree()
    change(corner(alone, name))
    assert MODULES[name]._convention(alone) is alone
    if loaded:
        change(corner(parameters, name))
    seen = []

    def between(parameters):
        if not loaded:
            change(corner(parameters, name))
        seen.append(repr(values(corner(parameters, name))))

    why = "it would misread" if loaded else "this changed after the engine loaded it"
    with pytest.raises(ValueError, match=f"{name} stops: .*{why}"):
        sweep_applies(parameters, between)
    assert [repr(values(corner(parameters, name)))] == seen


# --- The tree every other engine hands them -----------------------------------


class MockSystem:
    """MOCK: an engine whose tree is the two parts alone. A hold gives Arkansas's card
    flag another value for 2026 once the engine has loaded them, if ``card`` is one."""

    card = False

    def __init__(self, reform):
        self.parameters = tree()
        reform.apply(self)
        print("the reform took")

    def modify_parameters(self, change):
        if self.card is not False:
            put("use_published_reduction", self.card)(corner(self.parameters, ARKANSAS))
        try:
            change(self.parameters)
        except AttributeError:
            pass  # a hold on a part this tree doesn't have


@pytest.fixture(params=[False, None], ids=["as loaded", "no card flag"])
def card(request):
    if request.param is None and ARKANSAS not in builder.ADDED_CONVENTIONS:
        pytest.skip("the build doesn't apply this module")
    return request.param


CHANGED = f"{ARKANSAS} stops: this changed after the engine loaded it"
SCRIPTS = {
    "alternative_values.py": lambda script, base: script.Engine(base).system(),
    "check_defect_still_fixed.py": lambda script, base: script.compute_figures(
        base, []
    ),
}


@pytest.mark.parametrize("name", SCRIPTS)
def test_the_evidence_scripts_stop_where_the_sweep_does(
    base, card, name, monkeypatch, capsys
):
    """The September modules are the real ones."""
    engine = types.ModuleType("policyengine_us")
    engine.CountryTaxBenefitSystem = type("system", (MockSystem,), {"card": card})
    engine.Simulation = None
    monkeypatch.setitem(sys.modules, engine.__name__, engine)
    script = load(AUDIT / "scripts" / name)
    if card is False:
        SCRIPTS[name](script, base)
        assert "the reform took" in capsys.readouterr().out
    else:
        with pytest.raises(ValueError, match=CHANGED):
            SCRIPTS[name](script, base)


def test_a_build_stops_where_the_sweep_does(base, card, monkeypatch, tmp_path):
    """The real runner, builder and September modules, on a MOCK install. It has no
    simulation, so a build that gets past the reform stops there."""
    from tests.test_sweep_timing import _fake_install

    timing, engine = load(AUDIT / "scripts/sweep_timing.py"), FACTS.engine_version
    source = (
        f"from tests.{Path(__file__).stem} import MockSystem\n"
        "class CountryTaxBenefitSystem(MockSystem):\n"
        f"    card = {card}\n"
    )
    site = _fake_install(tmp_path, engine, {"policyengine_us/__init__.py": source})
    env = {**timing.sweep_env(), "PYTHONPATH": f"{site}{os.pathsep}{ROOT}"}
    monkeypatch.setattr(timing, "sweep_env", lambda: env)
    actions, out = tmp_path / "draft.json", tmp_path / "first"
    before = builder.previous_engine(base.meta)
    draft = {"engine": FACTS.engine, "previous_engine": before, "date": "2026-12-23"}
    actions.write_text(json.dumps({**draft, "draft": True}))
    args = ["--actions", str(actions), "--out-dir", str(out), "--allow-draft"]
    ran, _ = timing.run_on_engine(Path(sys.prefix), engine, tmp_path / "receipt", args)
    said = "cannot import name 'Simulation'" if card is False else CHANGED
    assert ran.returncode == 1 and said in ran.stderr
    assert ("the reform took" in ran.stdout) is (card is False)
    assert not out.exists()


# ---------------------------------------------------------------------------
# What the unlisted-input sweep of these references rests on
# ---------------------------------------------------------------------------


def _swept_build(folder: Path) -> tuple[object, dict, dict]:
    """The sweep's own check, and a MOCK build in ``folder`` that it passes: its
    sidecar, and the hashes of the references and exclusions being swept."""
    sources = load(FIXES / "board_release_sources.py")
    audit = folder / sources.AUDIT
    files = {
        "scripts/build_references_upgrade.py": "builder",
        "scripts/board_exclusions.py": "importer",
        "harness.py": "harness",
        "fixes/one.py": "one",
        "reference-build/reference_exclusions.json": "exclusions",
    }
    sha = {}
    for name, text in files.items():
        path = audit / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
        sha[name] = hashlib.sha256(text.encode()).hexdigest()
    swept = {
        "reference_sha256": hashlib.sha256(b"references").hexdigest(),
        "exclusions_sha256": sha["reference-build/reference_exclusions.json"],
    }
    meta = {
        "reference_csv_sha256": swept["reference_sha256"],
        "revisions": [
            {"kind": "engine_upgrade"},
            {
                "engine_version": f"policyengine-us {version('policyengine-us')}",
                "provenance": {
                    "builder_sha256": sha["scripts/build_references_upgrade.py"],
                    "importer_sha256": sha["scripts/board_exclusions.py"],
                    "harness": f"{sources.AUDIT}/harness.py",
                    "harness_sha256": sha["harness.py"],
                    "policyengine_core": version("policyengine-core"),
                },
                "fix_modules": [
                    {
                        "module": "one.py",
                        "path": f"{sources.AUDIT}/fixes/one.py",
                        "sha256": sha["fixes/one.py"],
                    }
                ],
            },
        ],
    }
    path = audit / "reference-build/reference_outputs.csv.meta.json"
    path.write_text(json.dumps(meta))
    return sources, meta, swept


def test_the_sweep_names_every_file_its_reference_system_rests_on(tmp_path):
    sources, meta, swept = _swept_build(tmp_path)
    found = sources.sources(meta, swept, tmp_path)
    assert set(found) == {
        "reference_build_sha256",
        *(
            f"{sources.AUDIT}/{name}"
            for name in (
                "scripts/build_references_upgrade.py",
                "scripts/board_exclusions.py",
                "harness.py",
                "fixes/one.py",
            )
        ),
    }
    for name, digest in found.items():
        if name != "reference_build_sha256":
            assert hashlib.sha256((tmp_path / name).read_bytes()).hexdigest() == digest


@pytest.mark.parametrize(
    "name",
    [
        "scripts/build_references_upgrade.py",
        "scripts/board_exclusions.py",
        "harness.py",
        "fixes/one.py",
    ],
)
def test_the_sweep_refuses_a_file_the_build_doesnt_pin(tmp_path, name):
    sources, meta, swept = _swept_build(tmp_path)
    (tmp_path / sources.AUDIT / name).write_text("changed")
    with pytest.raises(ValueError, match="differs from the reference build"):
        sources.sources(meta, swept, tmp_path)


@pytest.mark.parametrize("package", ["policyengine-us", "policyengine-core"])
def test_the_sweep_refuses_another_engine_or_core(tmp_path, monkeypatch, package):
    sources, meta, swept = _swept_build(tmp_path)
    monkeypatch.setattr(
        sources, "version", lambda name: "0.0.1" if name == package else version(name)
    )
    with pytest.raises(ValueError, match=f"{package} 0.0.1 is installed"):
        sources.sources(meta, swept, tmp_path)


def test_the_sweep_refuses_the_references_of_another_build(tmp_path):
    sources, meta, swept = _swept_build(tmp_path)
    meta["revisions"][0]["kind"] = "other"
    with pytest.raises(ValueError, match="aren't the ones"):
        sources.sources(meta, swept, tmp_path)


@pytest.mark.parametrize("name", ["reference", "exclusions"])
@pytest.mark.parametrize("digest", ["0" * 64, None])
def test_the_sweep_refuses_another_builds_references_or_exclusions(
    tmp_path, name, digest
):
    """The sidecar is the build's, and the file beside it isn't."""
    sources, meta, swept = _swept_build(tmp_path)
    with pytest.raises(ValueError, match="reference_.* being swept isn't the build's"):
        sources.sources(meta, {**swept, f"{name}_sha256": digest}, tmp_path)
