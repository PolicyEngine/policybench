"""Tests for policybench/output_scope.py: local taxes stay out of the state output."""

from __future__ import annotations

import ast

import numpy as np
import pytest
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


def _formula_variables(source):
    """Literal variable names include entity calls and lists passed to add()."""
    tree = ast.parse(source.read_text(encoding="utf-8"), filename=str(source))
    return [
        node.value
        for method in ast.walk(tree)
        if isinstance(method, ast.FunctionDef) and method.name.startswith("formula")
        for node in ast.walk(method)
        if isinstance(node, ast.Constant)
        and isinstance(node.value, str)
        and node.value.isidentifier()
    ]


def _check_state_entries(sources, parameter_lists):
    """Check lists and formula literals, following state tax and credit totals."""
    lists = dict(parameter_lists)
    sources = dict(sources)
    sources.pop("state_non_refundable_credits", None)
    feeders = {name for entries in lists.values() for name in entries}
    feeders.update(name for name in sources if "refundable" in name)
    while feeders:
        name = feeders.pop()
        source = sources.pop(name, None)
        if source is None or output_scope.is_local_component(name):
            continue
        adds = output_scope.variable_adds(source)
        if isinstance(adds, str):
            if adds not in lists:
                lists[adds] = output_scope.installed_parameter_list(adds)
            feeders.update(lists[adds])
        elif adds:
            lists[name] = adds
            feeders.update(adds)
        if variables := _formula_variables(source):
            lists.setdefault(name, []).extend(variables)
            feeders.update(
                var for var in variables if "income_tax" in var or "refundable" in var
            )

    unscoped = {
        key: output_scope.local_components(entries)
        for key, entries in lists.items()
        if key not in output_scope.SCOPED_LISTS
    }
    assert not any(unscoped.values()), {k: v for k, v in unscoped.items() if v}
    return lists


def test_no_other_state_list_carries_a_local_entry():
    root = output_scope.installed_engine_root()
    parameters = root / "parameters"
    lists = {}
    for path in parameters.glob("gov/states/**/*.yaml"):
        key = ".".join(path.relative_to(parameters).with_suffix("").parts)
        # Formulas read some credit lists directly, so take every one by name. The
        # household-level state_non_refundable_credits total feeds neither output.
        if "refundable" not in key or key.endswith(".state_non_refundable_credits"):
            continue
        try:
            entries = output_scope.installed_parameter_list(key)
        except (KeyError, TypeError, ValueError):
            continue  # a rate, an amount or a list not yet in force in 2026
        lists[key] = entries

    # Deductions can legitimately read local taxes when computing taxable income.
    sources = {
        p.stem: p
        for p in (root / "variables/gov/states").rglob("*.py")
        if not {"taxable_income", "deductions", "exemptions"}.intersection(p.parts)
    }
    lists = _check_state_entries(sources, lists)

    assert output_scope.SCOPED_LISTS.keys() <= lists.keys()
    assert "gov.states.ks.tax.income.credits.nonrefundable_before_eitc" in lists
    assert "nj_property_tax_credit" in lists["nj_refundable_credits"]
    assert "wa_capital_gains_tax" in lists["wa_income_tax_before_refundable_credits"]
    assert "ny_main_income_tax" in lists["ny_income_tax_before_credits"]
    mo_entries = lists["mo_income_tax_before_refundable_credits"]
    assert "mo_income_tax_before_credits" in mo_entries


@pytest.mark.parametrize(
    "statement",
    [
        'adds = "gov.states.ny.tax.income.credits.refundable"',
        'adds = ["nyc_income_tax"]',
        'def formula(unit, period, p): return unit("nyc_income_tax", period)',
        'def formula(unit, period, p): return add(unit, period, ["nyc_income_tax"])',
    ],
    ids=["parameter", "inline-adds", "entity-call", "literal-add"],
)
def test_state_guard_rejects_a_local_entry(tmp_path, monkeypatch, statement):
    parent = tmp_path / "ny_income_tax_before_refundable_credits.py"
    parent.write_text(
        f"class {parent.stem}:\n"
        "    def formula(unit, period, parameters):\n"
        '        return unit("ny_income_tax_before_credits", period)\n'
    )
    child = tmp_path / "ny_income_tax_before_credits.py"
    child.write_text(f"class {child.stem}:\n    {statement}\n")
    monkeypatch.setattr(
        output_scope, "installed_parameter_list", lambda path: ["nyc_income_tax"]
    )
    with pytest.raises(AssertionError, match="nyc_income_tax"):
        _check_state_entries({parent.stem: parent, child.stem: child}, {})
