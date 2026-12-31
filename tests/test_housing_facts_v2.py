"""Invented households with annual housing costs."""

import re
from collections import Counter
from dataclasses import replace

import pytest
from hypothesis import given
from hypothesis import strategies as st

from policybench import household_facts_v2
from policybench import housing_facts_v2 as housing
from policybench.engine_situation_v2 import situation
from policybench.fact_spec_v2 import units
from policybench.household_facts_v2 import Fact, Household
from policybench.housing_facts_v2 import FACTS, sentences

NAMES = {"a": "Mira", "b": "Bo"}
RENT = dict(tenure="RENTED", pre_subsidy_rent=18000)
OWN = dict(tenure="OWNED_OUTRIGHT", primary_residence_value=310000)
LOAN = dict(
    primary_residence_value=310000,
    tenure="OWNED_WITH_MORTGAGE",
    mortgage_payments=14000,
    home_mortgage_interest=9000,
    first_home_mortgage_balance=200000,
    first_home_mortgage_origination_year=2020,
    real_estate_taxes=4000,
)
SECOND = dict(
    second_home_mortgage_balance=70000,
    second_home_mortgage_origination_year=2019,
    second_residence_mortgage_interest=2000,
)


def home(values, b=None, state="TX"):
    h = Household("example", state, 2026, ("a", "b") if b is not None else ("a",))
    facts = {}
    for spec in FACTS:
        default = {"enum": "NONE", "bool": False}.get(spec.kind, 0)
        for members in units(h, spec.entity):
            row = b if members == ("b",) else values
            value = row.get(spec.name, default)
            facts[spec.entity, members, spec.name] = Fact(value, "assumed")
    return replace(h, facts=facts)


def check(h):
    return household_facts_v2.check(h, (housing,))


def inputs(h):
    assert not check(h)
    return household_facts_v2.engine_inputs(h, (housing,))


def test_tenants():
    h = home(
        dict(
            tenure="RENTED",
            pre_subsidy_rent=6000,
            housing_assistance=3000,
            utilities_in_rent=True,
            heating_type="NATURAL_GAS",
        ),
        dict(pre_subsidy_rent=12000),
    )
    assert sentences(h, NAMES) == [
        "The household rents the home.",
        "Mira owed $6,000 in rent before any help.",
        "Bo owed $12,000 in rent before any help.",
        "The housing authority paid $3,000 of the rent.",
        "Rent covers heat, electricity, gas and water.",
        "The main heat source is natural gas.",
    ]
    data = inputs(h)
    for p, paid in (("a", 5000), ("b", 10000)):
        assert data["tax_unit", (p,), "rent_is_shared_with_another_tax_unit"]
        assert data["person", (p,), "wi_property_tax_credit_rent_with_heat"] == paid
        assert data["person", (p,), "wi_property_tax_credit_rent_without_heat"] == 0


def test_owner():
    h = home(LOAN | SECOND)
    assert not check(h)
    assert sentences(h, NAMES) == [
        "The household owns the home with a mortgage.",
        "Mira's share of the home would sell for $310,000.",
        "Mira paid $4,000 in property tax.",
        "Payments on the main home's mortgage came to $14,000 in principal and "
        "interest.",
        "The mortgage for Mira on the main home began in 2020, and its average balance "
        "in 2026 was $200,000.",
        "Mira paid $9,000 in mortgage interest.",
        "The mortgage for Mira on the second home began in 2019, and its average "
        "balance in 2026 was $70,000.",
        "The second home is for personal use only.",
        "Mira paid $2,000 in mortgage interest.",
        "The home is unheated.",
    ]


def test_free_home():
    h = home(
        dict(
            heating_type="ELECTRICITY",
            pre_subsidy_electricity_expense=1200,
            phone_expense=300,
            has_cooling_expense=True,
            spm_unit_energy_subsidy=100,
        )
    )
    assert not check(h)
    assert sentences(h, NAMES) == [
        "The household lives in the home rent free and does not own the home.",
        "The main heat source is electricity.",
        "The household pays separately for summer cooling.",
        "Bills before any help came to $1,200 for electricity and $300 for "
        "phone service.",
        "The government provided $100 for heat or electricity.",
    ]


@pytest.mark.parametrize("spec", FACTS, ids=lambda s: s.name)
def test_one_change(spec):
    key = spec.name
    base = LOAN | SECOND if key in (*LOAN, *SECOND, housing.INSURANCE) else RENT
    if key == "has_cooling_expense":
        base = base | dict(pre_subsidy_electricity_expense=600)
    if key == "tenure":
        first, second = home({}), home(OWN)
    else:
        value = {"bool": True, "enum": "WOOD"}.get(spec.kind, base.get(key, 0) + 1)
        first, second = home(base), home(base | {key: value})
    assert sentences(first, NAMES) != sentences(second, NAMES)
    assert inputs(first) != inputs(second)
    incomplete = {k: v for k, v in first.facts.items() if k[2] != key}
    assert any(f"missing {key}." in e for e in check(replace(first, facts=incomplete)))


@given(
    st.fixed_dictionaries(dict.fromkeys(housing.BILLS, st.integers(0, 100000))),
    st.integers(1, 18000),
    st.integers(0, 100),
)
def test_amounts(bills, rent, aid):
    tenant = RENT | dict(pre_subsidy_rent=rent, housing_assistance=min(aid, rent))
    for base in (LOAN | SECOND, tenant):
        h = home(base | bills | dict(spm_unit_energy_subsidy=aid))
        if base is tenant:
            h = home(base | bills | {housing.INSURANCE: 0, housing.SUBSIDY: aid})
        assert not check(h)
        amounts = [s.name for s in FACTS if s.kind == "money"]
        expected = Counter(
            f"${f.value:,}" for k, f in h.facts.items() if k[2] in amounts and f.value
        )
        words = " ".join(sentences(h, NAMES))
        assert Counter(re.findall(r"\$[\d,]+", words)) == expected


MORTGAGE = (
    "mortgage_payments",
    "home_mortgage_interest",
    "first_home_mortgage_balance",
)
BUNDLED = (
    "gas_expense",
    "pre_subsidy_electricity_expense",
    "water_expense",
    "wood_expense",
)


@pytest.mark.parametrize(
    "base,key,value",
    [
        (OWN, "pre_subsidy_rent", 1),
        (RENT, "pre_subsidy_rent", 0),
        (RENT, "real_estate_taxes", 1),
        (RENT, "homeowners_insurance", 1),
        (RENT, "housing_assistance", 18001),
        (LOAN, "tenure", "RENTED"),
        (LOAN, "mortgage_payments", 8999),
        (LOAN, "first_home_mortgage_origination_year", 0),
        (LOAN, "first_home_mortgage_origination_year", 2026),
        (SECOND, "second_home_mortgage_origination_year", 0),
        (SECOND, "second_home_mortgage_origination_year", 2026),
        (SECOND, "second_home_mortgage_balance", 0),
        (SECOND, "second_residence_mortgage_interest", 0),
        (OWN, "primary_residence_value", 0),
        (OWN, "utilities_in_rent", True),
        ({"heating_type": "NATURAL_GAS"}, "gas_expense", 0),
        ({"heating_type": "ELECTRICITY"}, "pre_subsidy_electricity_expense", 0),
        ({"has_cooling_expense": True}, "pre_subsidy_electricity_expense", 0),
        *[(LOAN, k, 0) for k in MORTGAGE],
        *[(OWN, k, 1) for k in MORTGAGE],
        *[(RENT | dict(utilities_in_rent=True), k, 1) for k in BUNDLED],
    ],
)
def test_problem(base, key, value):
    assert any("a " in e and key in e for e in check(home(base | {key: value})))


def test_wrong_borrower():
    h = home(OWN | SECOND, dict(second_residence_mortgage_interest=500))
    assert any(
        e.startswith("b ") and "second_residence_mortgage_interest" in e
        for e in check(h)
    )


def test_input_types():
    from policyengine_us.system import system

    for (entity, _, key), value in inputs(home(LOAN | SECOND, {})).items():
        variable = system.variables[key]
        assert variable.entity.key == entity
        if key in ("heating_type", "tenure_type"):
            assert value in variable.possible_values.__members__
            choices = housing.HEAT if key == "heating_type" else housing.TENURE
            assert choices.keys() <= variable.possible_values.__members__.keys()
        else:
            assert type(value) is variable.value_type


def simulation(h, wages=0):
    from policyengine_us import Simulation
    from policyengine_us.system import system

    data = inputs(h)
    data["person", ("a",), "employment_income"] = wages
    for p in h.people:
        data["person", (p,), "age"] = 38
    return Simulation(situation=situation(h, data, system.variables))


@pytest.mark.parametrize("aid", [0, 7000])
def test_rent(aid):
    h = home(RENT | dict(housing_assistance=aid))
    assert inputs(h)["spm_unit", h.people, "wy_power_shelter_qualified"] is not bool(
        aid
    )
    sim = simulation(h)
    assert sim.calculate("housing_assistance", 2026)[0] == aid
    assert sim.calculate("rent", 2026)[0] == 18000.0000 - aid
    assert bool(sim.calculate("receives_housing_assistance", 2026)[0]) == bool(aid)
    takeup = sim.calculate("takes_up_housing_assistance_if_eligible", 2026)[0]
    assert bool(takeup) == bool(aid)


@pytest.mark.parametrize(
    "facts,first,child,count",
    [
        (RENT, dict(age=33), 7, 0),
        (RENT, dict(age=65), 7, 1),
        (RENT, dict(age=33, is_blind=True), 7, 1),
        ({}, dict(age=33), 7, 1),
        ({}, dict(age=33), 19, 0),
        (OWN, dict(age=33), 7, 1),
        (OWN | dict(real_estate_taxes=600), dict(age=33), 7, 0),
        (OWN | dict(homeowners_insurance=900), dict(age=33), 7, 0),
    ],
)
def test_wyoming(facts, first, child, count):
    h = home(facts, {}, "WY")
    ages = {("a",): first, ("b",): dict(age=child)}
    more = {
        ("person", p, key): Fact(value, "assumed")
        for p, row in ages.items()
        for key, value in row.items()
    }
    h = replace(h, facts=h.facts | more)
    assert sum("WY's TANF" in error for error in housing.problems(h)) == count


@pytest.mark.parametrize(
    "state,first,second,count",
    [
        ("KS", dict(age=33), dict(age=2, relation="child"), 0),
        ("KS", dict(age=33), dict(age=2, relation="niece or nephew"), 1),
        ("SD", dict(age=70), dict(age=2, relation="child"), 1),
        ("KS", dict(age=33), dict(age=70, relation="unrelated"), 0),
        ("TX", dict(age=70), dict(age=2, relation="grandchild"), 0),
    ],
)
def test_shared_home(state, first, second, count):
    h = home(OWN, {}, state)
    people = {("a",): first, ("b",): second}
    facts = {
        ("person", p, key): Fact(value, "assumed")
        for p, row in people.items()
        for key, value in row.items()
    }
    one = {
        ("tax_unit", ("a", "b"), key): fact
        for (entity, members, key), fact in h.facts.items()
        if entity == "tax_unit" and members == ("a",)
    }
    rest = {key: fact for key, fact in h.facts.items() if key[0] != "tax_unit"}
    claims = (("b", "a"),) if second["age"] < 19 else ()
    facts |= rest | one if claims else h.facts
    assert len(check(replace(h, facts=facts, dependent_of=claims))) == count


def test_insurance():
    before, after = home(OWN), home(OWN | dict(homeowners_insurance=1800))
    assert sentences(after, NAMES)[-1] == (
        "Bills before any help came to $1,800 for insurance on the home."
    )
    costs = [simulation(h).calculate("housing_cost", 2026)[0] for h in (before, after)]
    assert costs[1] - costs[0] == 1800.0000


def test_shelter():
    h = home(RENT | dict(pre_subsidy_rent=6000), dict(pre_subsidy_rent=12000))
    sim = simulation(h)
    assert sim.calculate("housing_cost", 2026)[0] == 18000.0000


def test_itemized():
    sim = simulation(home(LOAN), wages=60000)
    assert sim.calculate("deductible_mortgage_interest", 2026)[0] == 9000.0000
    assert sim.calculate("capped_property_taxes", 2026)[0] == 4000.0000
    reader = "itemized_taxable_income_deductions"
    baseline = simulation(home(OWN), wages=60000).calculate(reader, 2026)[0]
    assert sim.calculate(reader, 2026)[0] - baseline == 13000.0000


@pytest.mark.parametrize("included", [True, False])
def test_snap_heat(included):
    h = home(
        RENT
        | dict(
            utilities_in_rent=included,
            heating_type="NATURAL_GAS",
            gas_expense=0 if included else 600,
        )
    )
    sim = simulation(h)
    assert bool(sim.calculate("has_heating_cooling_expense", 2026)[0]) != included
    assert sim.calculate("heating_expense", 2026)[0] == (0 if included else 600.0000)


def test_head_start():
    bills = dict(wood_expense=500, gas_expense=100, pre_subsidy_electricity_expense=200)
    sim = simulation(home(dict(heating_type="WOOD", **bills)))
    assert sim.calculate("head_start_housing_cost", 2026)[0] == 800.0000


BILLED = dict(utilities_in_rent=True, heating_type="WOOD")


@pytest.mark.parametrize(
    "facts,base",
    [
        (OWN | dict(real_estate_taxes=1000), 1000),
        (RENT | dict(pre_subsidy_rent=4000), 4000 * 0.25),
        (RENT | BILLED | dict(housing_assistance=13000), 5000 * 0.20),
        # Rent that covers the bills of a home without heat.
        (RENT | dict(BILLED, heating_type="NONE", pre_subsidy_rent=4000), 4000 * 0.25),
    ],
)
def test_wisconsin(facts, base):
    sim = simulation(home(facts, state="WI"))
    assert sim.calculate("wi_property_tax_credit_potential", 2026)[0] == base * 0.12
