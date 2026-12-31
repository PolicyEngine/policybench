"""Invented households with savings, property, loans and gifts."""

import re
from collections import Counter
from dataclasses import replace

import pytest
from hypothesis import given
from hypothesis import strategies as st

from policybench import household_facts_v2, spending_facts_v2
from policybench.engine_situation_v2 import situation
from policybench.fact_spec_v2 import FactSpec
from policybench.household_facts_v2 import Fact, Household
from policybench.spending_facts_v2 import FACTS, engine_inputs, sentences

TOPICS = (spending_facts_v2,)
NAMES = {"a": "Iris", "b": "Lee"}
COUNT = "household_vehicles_owned"
VALUE = "household_vehicles_value"
BALANCE = "auto_loan_balance"
INTEREST = "auto_loan_interest"
STUDENT = "student_loan_interest"
QUALIFIED = "qualified_passenger_vehicle_loan_interest_person"
CAR = {COUNT: 1, VALUE: 21000}
LOAN = {"car_loan": "new", BALANCE: 16000, INTEREST: 2400}


def home(*rows, **shared):
    people = tuple(NAMES)[: len(rows)]
    facts = {}
    for spec in FACTS:
        units = [((), shared)]
        if spec.entity == "person":
            units = [((p,), row) for p, row in zip(people, rows, strict=True)]
        for members, row in units:
            value = row.get(spec.name, "none" if spec.name == "car_loan" else 0)
            facts[spec.entity, members, spec.name] = Fact(value, "assumed")
    return Household("example", "TX", 2026, people, facts)


def check(h):
    return household_facts_v2.check(h, TOPICS)


def test_savings():
    h = home({"bank_account_assets": 1250, "stock_assets": 900}, {"bond_assets": 50})
    assert not check(h)
    assert sentences(h, NAMES) == [
        "Iris has $1,250 in bank accounts.",
        "Iris owns $900 in stocks and mutual funds.",
        "Lee owns $50 in bonds and government securities.",
    ]


@pytest.mark.parametrize("kind", ["cash", "non_cash"])
@pytest.mark.parametrize("gift,count", [(30, 1), (0, 0)])
def test_gifts_without_a_state_credit(kind, gift, count):
    h = home({f"charitable_{kind}_donations": gift})
    settled = [r.sentence for r in spending_facts_v2.ALWAYS if r.about(h)]
    assert sum("list for tax credits" in line for line in settled) == count


def test_new_car():
    h = home({**LOAN, STUDENT: 750, "charitable_cash_donations": 30}, **CAR)
    assert not check(h)
    assert sentences(h, NAMES) == [
        "The household owns one car or truck worth $21,000. It is used for everyday "
        "trips.",
        "Iris gave $30 in money to charity.",
        "Iris paid $750 in student loan interest.",
        "Iris bought a new car in 2025 for personal use.",
        "The car was built in the United States and secures the loan.",
        "Iris owes $16,000 on the car loan and paid $2,400 in interest.",
    ]


def test_property():
    h = home(
        {"charitable_non_cash_donations": 450},
        {**LOAN, "car_loan": "used"},
        household_vehicles_owned=2,
        household_vehicles_value=30200,
        household_other_real_estate_equity=48000,
        household_rental_property_equity=65000,
    )
    assert not check(h)
    assert sentences(h, NAMES) == [
        "The household owns 2 cars or trucks of equal value, worth $30,200 in all. "
        "They are used for everyday trips.",
        "The household's other real estate without tenants is worth $48,000 "
        "after debts.",
        "The household's other real estate with tenants is worth $65,000 after debts.",
        "Iris gave goods worth $450 to charity.",
        "Lee bought a used car before 2026.",
        "Lee owes $16,000 on the car loan and paid $2,400 in interest.",
    ]


@pytest.mark.parametrize(
    "key,asset",
    [
        ("taxable_interest_income", "bank_account_assets"),
        ("tax_exempt_interest_income", "bond_assets"),
        ("qualified_dividend_income", "stock_assets"),
        ("rental_income", "household_rental_property_equity"),
    ],
)
def test_what_pays_an_income(key, asset):
    """Anybody in the home may own it."""
    income = {("person", ("a",), key): Fact(700, "assumed")}
    shared = asset.startswith("household")
    for amount, count in ((0, 1), (9000, 0)):
        owned = {asset: amount}
        h = home({}, {} if shared else owned, **(owned if shared else {}))
        assert len(check(replace(h, facts=h.facts | income))) == count
    # Government securities paid all of this interest.
    h = home({"bond_assets": 5000})
    income = dict.fromkeys(("taxable_interest_income", "us_govt_interest_person"), 80)
    more = {("person", ("a",), k): Fact(v, "assumed") for k, v in income.items()}
    assert not check(replace(h, facts=h.facts | more))


@pytest.mark.parametrize("spec", FACTS, ids=lambda s: s.name)
def test_one_change(spec):
    first = home(LOAN, **CAR)
    key = spec.entity, (() if spec.entity == "household" else ("a",)), spec.name
    value = "used" if spec.name == "car_loan" else first.facts[key].value + 1
    second = replace(first, facts={**first.facts, key: Fact(value, "assumed")})
    assert not check(first) and not check(second)
    assert sentences(first, NAMES) != sentences(second, NAMES)
    assert engine_inputs(first) != engine_inputs(second)
    facts = dict(first.facts)
    del facts[key]
    assert any(f"missing {spec.name}." in e for e in check(replace(first, facts=facts)))


@given(
    st.fixed_dictionaries(
        {
            s.name: st.integers(int(s.name in (VALUE, BALANCE, INTEREST)), 100000)
            for s in FACTS
            if s.kind == "money"
        }
    )
)
def test_amounts(amounts):
    h = home(
        {**amounts, "car_loan": "new"},
        {"bank_account_assets": amounts["bank_account_assets"]},
        **{COUNT: 1, **amounts},
    )
    assert not check(h)
    printed = re.findall(r"\$[\d,]+", " ".join(sentences(h, NAMES)))
    expected = [f.value for k, f in h.facts.items() if k[-1] in amounts and f.value]
    assert Counter(printed) == Counter(f"${n:,}" for n in expected)
    values = household_facts_v2.engine_inputs(h, TOPICS)
    for key, fact in h.facts.items():
        if key[-1] not in (BALANCE, INTEREST, "car_loan"):
            assert values[key] == fact.value


@pytest.mark.parametrize(
    "row,shared,key",
    [
        ({}, {COUNT: 1}, VALUE),
        ({}, {VALUE: 100}, COUNT),
        (LOAN, {}, COUNT),
        ({**LOAN, BALANCE: 0}, CAR, BALANCE),
        ({**LOAN, INTEREST: 0}, CAR, INTEREST),
        ({BALANCE: 1}, CAR, BALANCE),
        ({INTEREST: 1}, CAR, INTEREST),
    ],
)
def test_conflict(row, shared, key):
    errors = check(home({}, row, **shared))
    assert len(errors) == 1 and key in errors[0]
    if row:
        assert errors[0].startswith("b") and "car_loan" in errors[0]


@pytest.mark.parametrize("key", ["car_loan", STUDENT])
def test_age(monkeypatch, key):
    monkeypatch.setitem(
        household_facts_v2.SPECS,
        "age",
        FactSpec("age", "person", "count", "years", "year"),
    )

    def aged(age, row):
        h = home({}, row, **CAR)
        facts = {**h.facts, ("person", ("b",), "age"): Fact(age, "assumed")}
        return check(replace(h, facts=facts))

    row = LOAN if key == "car_loan" else {STUDENT: 200}
    assert aged(15, row) == [f"b is too young for {key}."]
    assert not aged(16, row)
    assert not aged(8, {"bank_account_assets": 100})


def test_input_types():
    from policyengine_us.system import system

    used = {**LOAN, "car_loan": "used", BALANCE: 500, INTEREST: 80}
    h = home(LOAN, used, **{**CAR, COUNT: 2})
    values = household_facts_v2.engine_inputs(h, TOPICS)
    for (entity, _, key), value in values.items():
        variable = system.variables[key]
        assert variable.entity.key == entity
        assert type(value) is variable.value_type
    assert values["household", (), BALANCE] == 16500
    assert values["household", (), INTEREST] == 2480
    assert values["household", (), "household_vehicles_debt"] == 16500
    assert values["household", (), "household_vehicles_equity"] == 4500
    assert values["person", ("a",), QUALIFIED] == 2400
    assert values["person", ("b",), QUALIFIED] == 0


def simulation(h):
    from policyengine_us import Simulation
    from policyengine_us.system import system

    assert not check(h)
    values = household_facts_v2.engine_inputs(h, TOPICS)
    for i, person in enumerate(h.people):
        values["person", (person,), "age"] = 40 - i
        values["person", (person,), "employment_income"] = 50000
    return Simulation(situation=situation(h, values, system.variables))


@pytest.mark.parametrize("reader", ["snap_assets", "ssi_countable_resources"])
def test_resources(reader):
    sim = simulation(
        home({"bank_account_assets": 1000, "stock_assets": 2000, "bond_assets": 500})
    )
    assert sim.calculate(reader, 2026)[0] == 3500.0000


@pytest.mark.parametrize("kind,expected", [("new", 2400.0000), ("used", 0.0000)])
def test_interest(kind, expected):
    sim = simulation(home({**LOAN, "car_loan": kind}, **CAR))
    assert sim.calculate("auto_loan_interest_deduction", 2026)[0] == expected
    assert sim.calculate("interest_deduction", 2026)[0] == 0.0000
    assert sim.calculate("mortgage_interest", 2026)[0] == 0.0000


def test_two_returns():
    sim = simulation(home({}, LOAN, **CAR))
    assert sim.calculate("auto_loan_interest_deduction", 2026).tolist() == [
        0.0000,
        2400.0000,
    ]


@pytest.mark.parametrize("kind,expected", [("cash", 600.0000), ("non_cash", 0.0000)])
def test_gifts(kind, expected):
    sim = simulation(home({f"charitable_{kind}_donations": 600}))
    assert sim.calculate("total_charitable_donations", 2026)[0] == 600.0000
    assert sim.calculate("charitable_deduction_for_non_itemizers", 2026)[0] == expected


def test_student_interest():
    def income(interest):
        return simulation(home({STUDENT: interest})).calculate(
            "adjusted_gross_income", 2026
        )[0]

    assert income(0) - income(1800) == 1800.0000
