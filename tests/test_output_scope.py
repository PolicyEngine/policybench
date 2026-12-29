"""Tests for policybench/output_scope.py: local taxes stay out of the state output."""

from __future__ import annotations

import ast

import numpy as np
import pytest
import yaml
from hypothesis import given, settings
from hypothesis import strategies as st

from policybench import output_scope

STATE_ENTRIES = [
    "ca_income_tax_before_refundable_credits",
    "md_income_tax_before_refundable_credits",
    "ny_income_tax_before_refundable_credits",
    "mt_income_tax_before_refundable_credits_unit",
    "nc_income_tax",
]


def test_known_local_taxes_are_recognized():
    for name in output_scope.LOCAL_INCOME_TAX_COMPONENTS:
        assert output_scope.is_local_component(name)
    for name in STATE_ENTRIES:
        assert not output_scope.is_local_component(name)
    assert output_scope.is_local_component("pa_philadelphia_wage_tax")
    assert output_scope.is_local_component("in_local_income_tax_before_credits")
    assert output_scope.is_local_component("in_county_tax")
    assert output_scope.is_local_component("ca_sf_wftc")
    # SALT variables carry "state_and_local" and are state entries.
    assert not output_scope.is_local_component(
        "va_capped_state_and_local_sales_or_income_tax"
    )


def test_only_local_aggregates_are_local_components():
    assert output_scope.is_local_component("local_income_tax")
    assert output_scope.is_local_component("local_income_tax_before_refundable_credits")
    assert not output_scope.is_local_component("state_income_tax")
    assert not output_scope.is_local_component(output_scope.STATE_AGGREGATE)
    assert not output_scope.is_local_component("state_refundable_credits")


def test_both_installed_local_aggregates_are_recognized_without_name_hints(monkeypatch):
    monkeypatch.setattr(output_scope, "LOCAL_NAME_FRAGMENTS", ())
    assert output_scope.is_local_component("nyc_income_tax")  # SALT aggregate only
    assert output_scope.is_local_component("ny_yonkers_income_tax")  # pre-refund only


@settings(max_examples=200, deadline=None)
@given(
    st.lists(
        st.sampled_from(STATE_ENTRIES + list(output_scope.LOCAL_INCOME_TAX_COMPONENTS)),
        max_size=12,
    )
)
def test_scoping_keeps_every_state_entry_in_order_and_no_local_one(entries):
    kept = output_scope.scoped_components(entries)
    assert kept == [e for e in entries if e in STATE_ENTRIES]
    assert not output_scope.local_components(kept)
    assert output_scope.scoped_components(kept) == kept
    assert sorted(kept + output_scope.local_components(entries)) == sorted(entries)


class Leaf:
    def __init__(self, value):
        self.value = list(value)
        self.updates = []

    def __call__(self, instant):
        return list(self.value)

    def update(self, period, value):
        self.updates.append(period)
        self.value = list(value)


class Node:
    pass


def tree(aggregate, refundable=None, ca_refundable=None):
    """A parameter tree holding the three scoped lists."""
    root = Node()
    leaves = {
        output_scope.STATE_AGGREGATE_PARAMETER: Leaf(aggregate),
        output_scope.STATE_REFUNDABLE_PARAMETER: Leaf(
            refundable or ["ny_refundable_credits", "ca_refundable_credits"]
        ),
        output_scope.CA_REFUNDABLE_PARAMETER: Leaf(ca_refundable or ["ca_eitc"]),
    }
    for path, leaf in leaves.items():
        node = root
        parts = path.split(".")
        for part in parts[:-1]:
            if not hasattr(node, part):
                setattr(node, part, Node())
            node = getattr(node, part)
        setattr(node, parts[-1], leaf)
    return root, leaves


def test_remove_local_components_clears_every_list_and_updates_only_when_needed():
    params, leaves = tree(
        STATE_ENTRIES + ["nyc_income_tax_before_refundable_credits"],
        ["ny_refundable_credits", "nyc_refundable_credits", "ca_refundable_credits"],
        ["ca_eitc", "ca_sf_wftc"],
    )
    assert output_scope.listed_local_components(params) == [
        "nyc_income_tax_before_refundable_credits"
    ]
    assert output_scope.all_listed_local_components(params) == [
        "nyc_income_tax_before_refundable_credits",
        "nyc_refundable_credits",
        "ca_sf_wftc",
    ]
    output_scope.remove_local_components(params)
    aggregate = leaves[output_scope.STATE_AGGREGATE_PARAMETER]
    assert aggregate.value == STATE_ENTRIES
    assert aggregate.updates == [output_scope.SCOPE_PERIOD]
    assert leaves[output_scope.STATE_REFUNDABLE_PARAMETER].value == [
        "ny_refundable_credits",
        "ca_refundable_credits",
    ]
    assert leaves[output_scope.CA_REFUNDABLE_PARAMETER].value == ["ca_eitc"]
    assert output_scope.all_listed_local_components(params) == []
    output_scope.remove_local_components(params)
    assert aggregate.updates == [output_scope.SCOPE_PERIOD]


def test_remove_local_components_refuses_to_drop_a_state_entry():
    params, _ = tree(["ca_income_tax_before_refundable_credits"])
    with pytest.raises(AssertionError):
        output_scope.remove_local_components(params)


class Sim:
    def __init__(self, values):
        self.values = values

    def calculate(self, name, period):
        return np.array([self.values[name]])


def test_scope_violations_lists_each_nonzero_local_tax():
    sim = Sim(
        {
            "nyc_income_tax_before_refundable_credits": 1_234.5,
            "md_local_income_tax_before_refundable_credits": 0.0,
        }
    )
    assert output_scope.scope_violations(
        sim, output_scope.LOCAL_INCOME_TAX_COMPONENTS, 2026
    ) == {"nyc_income_tax_before_refundable_credits": 1_234.5}


@pytest.mark.parametrize("amount", [float("nan"), float("inf"), -float("inf")])
def test_scope_violations_keeps_nonfinite_amounts(amount):
    name = "ca_sf_wftc"
    violations = output_scope.scope_violations(Sim({name: amount}), [name], 2026)
    np.testing.assert_equal(violations[name], amount)


def test_reform_is_a_policyengine_reform_built_on_first_use():
    from policyengine_core.reforms import Reform

    assert issubclass(output_scope.reform, Reform)
    assert output_scope.reform is output_scope.reform
    with pytest.raises(AttributeError):
        output_scope.no_such_attribute  # noqa: B018


def test_value_in_force_reads_the_benchmark_year_not_the_latest_key():
    values = {
        "0000-01-01": ["a"],
        "2022-01-01": ["a", "b"],
        "2027-01-01": ["a"],
    }
    assert output_scope.value_in_force(values) == ["a", "b"]
    assert output_scope.value_in_force(values, "2027-06-01") == ["a"]
    with pytest.raises(ValueError):
        output_scope.value_in_force({"2030-01-01": []})


@pytest.mark.parametrize("path", list(output_scope.SCOPED_LISTS))
def test_installed_engine_lists_no_local_entry_the_adapter_misses(path):
    """Guards every policyengine-us upgrade: a new local entry in a state list must
    be named here, and every state entry the adapter keeps must still be listed. A
    named local entry the engine has since dropped (NYC tax, on 2.173.0) is fine:
    the adapter then guards against its return."""
    entries = output_scope.installed_parameter_list(path)
    spec = output_scope.SCOPED_LISTS[path]
    for name in spec["keeps"]:
        assert name in entries
    local = output_scope.local_components(entries)
    assert set(local) <= set(spec["local"]), local
    assert not output_scope.local_components(output_scope.scoped_components(entries))


def test_aggregates_read_from_a_parameter_path_are_recognized(monkeypatch):
    """An upgrade that moves an aggregate's list into a parameter file still works."""
    monkeypatch.setattr(output_scope, "variable_adds", lambda source: "gov.local.list")
    monkeypatch.setattr(
        output_scope, "installed_parameter_list", lambda path: ["some_town_levy"]
    )
    components = output_scope._installed_local_components.__wrapped__()
    assert components == {"some_town_levy"}
    monkeypatch.setattr(output_scope, "variable_adds", lambda source: None)
    with pytest.raises(ValueError, match="no adds list"):
        output_scope._installed_local_components.__wrapped__()


def test_a_parameter_that_is_not_a_list_is_refused():
    cap = "gov.irs.deductions.itemized.interest.mortgage.pre_tcja_origination_year"
    with pytest.raises(TypeError, match="not a list"):
        output_scope.installed_parameter_list(cap)


# These formulas use local amounts to compute deductions or credit limits.
# Each exception applies only to the given variable and the named local tax.
_DEDUCTION_READS = {
    (
        "ia_itemized_deductions_reduction",
        "local_income_tax",
    ): "Iowa tests the sales tax election to adjust its itemized deduction reduction.",
    (
        "ne_itemized_deductions",
        "local_income_tax",
    ): "Nebraska takes deducted state and local income tax off itemized deductions.",
    (
        "or_itemized_deductions",
        "local_income_tax",
    ): "Oregon caps deductible local income and property taxes together.",
    (
        "ut_federal_deductions_for_taxpayer_credit",
        "local_income_tax",
    ): "Utah checks the sales tax election before subtracting deducted income tax.",
    (
        "vt_2017_itemized_deduction_addback",
        "local_income_tax",
    ): "Vermont caps the addback at itemized deductions above the standard amount.",
    (
        "mt_state_income_tax_itemized_add_back",
        "local_income_tax",
    ): "Montana subtracts other taxes from SALT to isolate deducted state income tax.",
    (
        "mt_salt_deduction",
        "local_income_tax",
    ): "Montana caps property tax plus the larger of local income and sales taxes.",
    (
        "mt_salt_deduction_indiv",
        "pa_philadelphia_wage_tax_person",
    ): "Montana assigns Philadelphia wage tax to the earner for the capped deduction.",
    (
        "mt_salt_deduction_indiv",
        "mo_kansas_city_earnings_tax_person",
    ): "Montana assigns Kansas City earnings tax to the earner for the deduction.",
    (
        "mt_salt_deduction_indiv",
        "mo_st_louis_earnings_tax_person",
    ): "Montana assigns St. Louis earnings tax to the earner for the deduction.",
    (
        "mt_salt_deduction_indiv",
        "local_income_tax",
    ): "Montana subtracts each earner's city taxes before splitting the remainder.",
    (
        "ny_itemizes",
        "nyc_income_tax_before_refundable_credits",
    ): (
        "New York compares state plus city tax when electing itemized "
        "deductions over the college tuition credit (N.Y. Tax Law 615(a), (d)(4))."
    ),
    (
        "ny_itemizes",
        "nyc_income_tax_elimination_credit",
    ): (
        "New York compares state plus city tax net of city credits when "
        "electing itemized deductions over the college tuition credit."
    ),
    (
        "ny_itemizes",
        "nyc_school_tax_credit",
    ): (
        "New York compares state plus city tax net of city credits when "
        "electing itemized deductions over the college tuition credit."
    ),
}

# State parameter lists that feed an income-base addback rather than summing a
# local tax or credit directly into state tax or state refundable credits.
_BASE_ADDBACK_LIST_ENTRIES = {
    (
        "gov.states.ny.tax.income.agi.additions.sources",
        "nyc_pass_through_entity_tax_credit",
    ): (
        "New York adds the NYC pass-through entity tax credit back to state "
        "AGI (N.Y. Tax Law 612(b)(43-a); Form IT-225 A-222)."
    ),
}


def _parameter_lists(path, key):
    """Each list in force in the benchmark year, including lists nested in the file."""
    data = yaml.load(
        path.read_bytes(), Loader=getattr(yaml, "CBaseLoader", yaml.BaseLoader)
    )
    found = {}

    def visit(node, name):
        if not isinstance(node, dict):
            return
        if isinstance(values := node.get("values"), dict):
            try:
                entries = output_scope.value_in_force(values)
            except ValueError:
                entries = None  # No value in force in the benchmark year.
            if isinstance(entries, dict):
                entries = entries.get("value")  # The {value, metadata} form.
            if isinstance(entries, list):
                flat = []
                stack = list(entries)
                while stack:
                    item = stack.pop()
                    if isinstance(item, list):
                        stack.extend(item)
                    elif isinstance(item, str):
                        flat.append(item)
                found[name] = flat
        for child, item in node.items():
            if child not in ("values", "metadata"):
                visit(item, f"{name}.{child}")

    visit(data, key)
    return found


def _parameter_file_lists(parameters, name):
    """Lists of the file holding parameter ``name``, which may be nested in it."""
    parts = name.split(".")
    for end in range(len(parts), 0, -1):
        path = parameters.joinpath(*parts[:-1][: end - 1], parts[end - 1] + ".yaml")
        if path.is_file():
            return _parameter_lists(path, ".".join(parts[:end]))
    return {}


def _module_references(source):
    """Include class attributes, all formula versions and module-level helpers."""
    tree = ast.parse(source.read_text(encoding="utf-8"), filename=str(source))
    return {
        node.value
        for node in ast.walk(tree)
        if isinstance(node, ast.Constant)
        and isinstance(node.value, str)
        and (node.value.isidentifier() or node.value.startswith("gov."))
    }


def _check_state_entries(root):
    parameters = root / "parameters"
    lists = {}
    for path in parameters.glob("gov/states/**/*.yaml"):
        key = ".".join(path.relative_to(parameters).with_suffix("").parts)
        lists.update(_parameter_lists(path, key))

    sources = {p.stem: p for p in (root / "variables/gov/states").rglob("*.py")}
    pending = {
        output_scope.STATE_AGGREGATE,
        "state_refundable_credits",
        output_scope.STATE_AGGREGATE_PARAMETER,
        output_scope.STATE_REFUNDABLE_PARAMETER,
    }
    # Formulas can read a list as p.refundable without naming its path in a string.
    pending.update(entry for entries in lists.values() for entry in entries)
    references = {}
    while pending:
        name = pending.pop()
        if name in references:
            continue
        if name.startswith("gov."):
            # A state variable can also point at a list outside gov.states.
            if name not in lists:
                lists.update(_parameter_file_lists(parameters, name))
                if name not in lists:
                    continue
            entries = lists[name]
        elif name in sources:
            entries = _module_references(sources[name])
            for local in output_scope.local_components(entries):
                assert (name, local) in _DEDUCTION_READS, (name, local)
        else:
            continue
        references[name] = entries
        pending.update(entries)
    for key, entries in lists.items():
        for local in output_scope.local_components(entries):
            if (key, local) in _BASE_ADDBACK_LIST_ENTRIES:
                continue
            assert key in output_scope.SCOPED_LISTS, (key, local)
            assert local in output_scope.SCOPED_LISTS[key]["local"], (key, local)
    return lists, references


def test_no_other_state_list_carries_a_local_entry():
    lists, references = _check_state_entries(output_scope.installed_engine_root())
    assert output_scope.SCOPED_LISTS.keys() <= lists.keys()
    assert "gov.states.ks.tax.income.credits.nonrefundable_before_eitc" in lists
    assert "gov.states.pa.dhs.liheap.payment.regions.region_1" in lists  # Nested.
    assert "nj_property_tax_credit" in references["nj_refundable_credits"]
    assert (
        "wa_capital_gains_tax" in references["wa_income_tax_before_refundable_credits"]
    )
    assert "ny_main_income_tax" in references["ny_income_tax_before_credits"]
    assert (
        "mo_income_tax_before_credits"
        in references["mo_income_tax_before_refundable_credits"]
    )
    assert "in_agi" in references["in_agi_tax"]
    assert "real_estate_taxes" in references["ny_real_property_tax_credit_potential"]
    assert (
        "de_non_refundable_eitc_potential"
        in references["de_income_tax_before_refundable_credits_separate"]
    )
    assert "tax_unit_dependents" in references["ca_exemptions"]
    for variable, local in _DEDUCTION_READS:
        assert local in references[variable]


@pytest.mark.parametrize(
    "value", ["[nyc_income_tax]", "\n    - nyc_income_tax", "*taxes"]
)
def test_state_guard_rejects_a_local_entry_in_an_unreferenced_list(tmp_path, value):
    path = tmp_path / "parameters/gov/states/ny/tax/base.yaml"
    path.parent.mkdir(parents=True)
    path.write_text(
        "taxes: &taxes [nyc_income_tax]\n"
        f"values:\n  2026-01-01: {value}\n"
        "metadata:\n  unit: list\n"
    )
    with pytest.raises(AssertionError, match="nyc_income_tax"):
        _check_state_entries(tmp_path)


@pytest.mark.parametrize(
    "text",
    [
        "group:\n  values:\n    2026-01-01: [nyc_income_tax]\n",
        "values:\n  2026-01-01:\n    value: [nyc_income_tax]\n    reference: x\n",
    ],
    ids=["nested", "value-form"],
)
def test_state_guard_reads_nested_and_annotated_lists(tmp_path, text):
    path = tmp_path / "parameters/gov/states/ny/tax/base.yaml"
    path.parent.mkdir(parents=True)
    path.write_text(text)
    with pytest.raises(AssertionError, match="nyc_income_tax"):
        _check_state_entries(tmp_path)


@pytest.mark.parametrize(
    "file, text",
    [
        ("gov/other/credits.yaml", "values:\n  2026-01-01: [nyc_income_tax]\n"),
        ("gov/other.yaml", "credits:\n  values:\n    2026-01-01: [nyc_income_tax]\n"),
    ],
    ids=["own-file", "nested"],
)
def test_state_guard_follows_a_list_outside_state_parameters(tmp_path, file, text):
    path = tmp_path / "parameters" / file
    path.parent.mkdir(parents=True)
    path.write_text(text)
    parent = tmp_path / "variables/gov/states/state_refundable_credits.py"
    parent.parent.mkdir(parents=True)
    parent.write_text(f'class {parent.stem}:\n    adds = "gov.other.credits"\n')
    with pytest.raises(AssertionError, match="nyc_income_tax"):
        _check_state_entries(tmp_path)


def test_state_guard_follows_members_of_a_list_read_by_attribute(tmp_path):
    path = tmp_path / "parameters/gov/states/wi/tax/income/credits/refundable.yaml"
    path.parent.mkdir(parents=True)
    path.write_text("values:\n  2026-01-01: [wi_bonus]\n")
    states = tmp_path / "variables/gov/states"
    states.mkdir(parents=True)
    (states / "state_refundable_credits.py").write_text(
        'class state_refundable_credits:\n    adds = ["wi_refundable_credits"]\n'
    )
    (states / "wi_refundable_credits.py").write_text(
        "class wi_refundable_credits:\n"
        "    def formula(unit, period, parameters):\n"
        "        p = parameters(period).gov.states.wi.tax.income.credits\n"
        "        return add(unit, period, p.refundable)\n"
    )
    (states / "wi_bonus.py").write_text(
        'class wi_bonus:\n    adds = ["local_income_tax"]\n'
    )
    with pytest.raises(AssertionError, match="wi_bonus.*local_income_tax"):
        _check_state_entries(tmp_path)


@pytest.mark.parametrize(
    "child, statement, local",
    [
        ("ny_income_tax_before_credits", 'adds = ["nyc_income_tax"]', "nyc_income_tax"),
        (
            "ny_income_tax_before_credits",
            'def formula(unit, period, p): return unit("nyc_income_tax", period)',
            "nyc_income_tax",
        ),
        (
            "ny_income_tax_before_credits",
            'def formula(unit, period): return add(unit, period, ["nyc_income_tax"])',
            "nyc_income_tax",
        ),
        (
            "ny_income_tax_before_credits",
            "def formula(unit, period): return helper(unit, period)\n"
            '\ndef helper(unit, period): return unit("nyc_income_tax", period)',
            "nyc_income_tax",
        ),
        ("in_agi_tax", 'subtracts = ["in_county_tax"]', "in_county_tax"),
        (
            "deductions/ny_income_tax_base",
            'adds = ["nyc_income_tax"]',
            "nyc_income_tax",
        ),
        (
            "deductions/or_itemized_deductions",
            'def formula(unit, period, p): return unit("in_county_tax", period)',
            "in_county_tax",
        ),
    ],
    ids=[
        "inline-adds",
        "entity-call",
        "literal-add",
        "helper",
        "arbitrary-name",
        "deductions-folder",
        "unreviewed-deduction-read",
    ],
)
def test_state_guard_rejects_a_local_entry(tmp_path, child, statement, local):
    states = tmp_path / "variables/gov/states"
    source = states / f"{child}.py"
    source.parent.mkdir(parents=True)
    parent = states / f"{output_scope.STATE_AGGREGATE}.py"
    parent.write_text(
        f"class {parent.stem}:\n"
        "    def formula(unit, period, parameters):\n"
        f'        return unit("{source.stem}", period)\n'
    )
    source.write_text(f"class {source.stem}:\n    {statement}\n")
    with pytest.raises(AssertionError, match=local):
        _check_state_entries(tmp_path)
