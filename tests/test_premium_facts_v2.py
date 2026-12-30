"""Invented households with annual premiums and medical costs."""

import re
from collections import Counter

import pytest
from hypothesis import given
from hypothesis import strategies as st

from policybench import household_facts_v2, premium_facts_v2
from policybench.engine_situation_v2 import situation
from policybench.household_facts_v2 import Fact, Household
from policybench.premium_facts_v2 import FACTS, engine_inputs, sentences

EMPLOYER = "employer_sponsored_insurance_premiums"
BEFORE = "pre_tax_health_insurance_premiums"
AFTER = "health_insurance_premiums"
CARE = "other_medical_expenses"
SUPPLIES = "medical_supplies"
MEDICINE = "over_the_counter_health_expenses"
SHARE = "employer_contribution_to_health_insurance_premiums_category"
AMOUNTS = (EMPLOYER, BEFORE, AFTER, CARE, SUPPLIES, MEDICINE)
NAMES = {"a": "Maya", "b": "June", "c": "Luke"}
CLOSE = (
    "Nobody in the home paid for any other private health insurance or medical care."
)


def check(h):
    return household_facts_v2.check(h, (premium_facts_v2,))


def row(plan, **changes):
    return {"coverage": plan, **dict.fromkeys(AMOUNTS, 0), **changes}


def home(*rows, state="CA"):
    people = tuple(NAMES)[: len(rows)]
    facts = {
        ("person", (person,), key): Fact(value, "assumed")
        for person, values in zip(people, rows, strict=True)
        for key, value in values.items()
    }
    return Household("example", state, 2026, people, facts)


def test_family():
    h = home(
        row("job", **{EMPLOYER: 5400, BEFORE: 1200, AFTER: 600}),
        row("member", plan_holder="a", **{CARE: 350}),
    )
    assert not check(h)
    assert sentences(h, NAMES) == [
        "Maya's job provides health insurance for Maya and June all year.",
        "The employer paid $5,400 for the plan on top of Maya's wages.",
        "Maya paid $1,200 out of pay before tax and $600 with money already "
        "taxed for the plan.",
        "June's medical care, after reimbursements, cost $350.",
        CLOSE,
    ]
    values = engine_inputs(h)
    assert values["person", ("a",), SHARE] == "SOME"
    assert values["person", ("b",), "has_esi"] is True
    assert values["person", ("b",), EMPLOYER] == 0


def test_two_plans():
    h = home(row("former", **{EMPLOYER: 2400}), row("business", **{AFTER: 950}))
    assert not check(h)
    assert sentences(h, NAMES) == [
        "Maya's former employer provides health insurance for Maya all year.",
        "The employer paid $2,400 for the plan.",
        "Maya paid nothing for the plan.",
        "June's own business provides health insurance for June all year.",
        "June paid $950 with money already taxed for the plan.",
        CLOSE,
    ]
    values = engine_inputs(h)
    assert values["person", ("a",), SHARE] == "ALL"
    assert values["person", ("b",), SHARE] == "NONE"
    assert values["person", ("b",), "has_esi"] is False


def test_direct():
    h = home(row("direct", **{AFTER: 780}), row("none", **{SUPPLIES: 30, MEDICINE: 8}))
    assert not check(h)
    assert sentences(h, NAMES) == [
        "Maya bought health insurance that covers Maya all year.",
        "Maya paid $780 with money already taxed for the plan.",
        "June has no health insurance that somebody bought or that comes with a job or "
        "a business.",
        "June's medical supplies bought without a prescription cost $30.",
        "June's nonprescription medicine cost $8.",
        CLOSE,
    ]


def test_nothing_paid():
    h = home(row("job"))
    assert sentences(h, NAMES)[1:] == [
        "The employer paid nothing for the plan.",
        "Maya paid nothing for the plan.",
        CLOSE,
    ]
    assert engine_inputs(h)["person", ("a",), SHARE] == "NONE"


def test_plan_from_elsewhere():
    h = home(row("outside"))
    assert not check(h)
    assert sentences(h, NAMES) == [
        "The job of somebody who lives elsewhere provides health insurance for Maya "
        "all year.",
        CLOSE,
    ]
    assert engine_inputs(h)["person", ("a",), "has_esi"] is True


@pytest.mark.parametrize("key", [spec.name for spec in FACTS])
def test_one_change(key):
    if key == "plan_holder":
        # No holder ID input. Switching between job and direct changes ESI.
        def example(holder):
            return home(row("job"), row("direct"), row("member", plan_holder=holder))

        first, second = example("a"), example("b")
    else:
        first = home(row("job"))
        second = home(row("direct") if key == "coverage" else row("job", **{key: 1}))
    assert not check(first) and not check(second)
    assert sentences(first, NAMES) != sentences(second, NAMES)
    assert engine_inputs(first) != engine_inputs(second)


@given(st.fixed_dictionaries(dict.fromkeys(AMOUNTS, st.integers(0, 100000))))
def test_amounts(amounts):
    h = home(row("job", **amounts))
    words = " ".join(sentences(h, NAMES))
    printed = re.findall(r"\$[\d,]+", words)
    assert Counter(printed) == Counter(f"${n:,}" for n in amounts.values() if n)
    values = {key: v for (_, _, key), v in engine_inputs(h).items()}
    assert values[CARE] == amounts[CARE] + amounts[SUPPLIES]
    assert values[MEDICINE] == amounts[MEDICINE]
    assert values[EMPLOYER] == amounts[EMPLOYER]
    assert values[BEFORE] == amounts[BEFORE]
    # Sum each alternative representation separately, as the readers do.
    assert values[AFTER] == 0
    for key in (
        "other_health_insurance_premiums",
        "health_insurance_premiums_without_medicare_part_b",
    ):
        assert sum(values[k] for k in (EMPLOYER, BEFORE, key, CARE, MEDICINE)) == sum(
            amounts.values()
        )


@pytest.mark.parametrize("key", ("coverage", *AMOUNTS))
def test_missing(key):
    person = row("job")
    del person[key]
    assert check(home(person)) == [f"a is missing {key}."]


@pytest.mark.parametrize(
    "plan,key",
    [
        ("none", EMPLOYER),
        ("direct", EMPLOYER),
        ("business", EMPLOYER),
        ("none", BEFORE),
        ("former", BEFORE),
        ("direct", BEFORE),
        ("business", BEFORE),
        ("none", AFTER),
        ("outside", EMPLOYER),
        ("outside", BEFORE),
        ("outside", AFTER),
        ("member", EMPLOYER),
        ("member", BEFORE),
        ("member", AFTER),
    ],
)
def test_wrong_payer(plan, key):
    person = row(plan, **{key: 1})
    if plan == "member":
        person["plan_holder"] = "b"
    errors = check(home(person, row("job")))
    assert len(errors) == 1 and errors[0].startswith("a ") and key in errors[0]


@pytest.mark.parametrize(
    "person",
    [
        row("member"),
        row("member", plan_holder="missing"),
        row("member", plan_holder="a"),
        row("member", plan_holder="b"),
        row("job", plan_holder="b"),
    ],
)
def test_bad_holder(person):
    errors = check(home(person, row("none")))
    assert (
        len(errors) == 1 and errors[0].startswith("a ") and "plan_holder" in errors[0]
    )


def test_input_types():
    from policyengine_us.system import system

    for (entity, members, key), value in engine_inputs(home(row("job"))).items():
        variable = system.variables[key]
        assert variable.entity.key == entity == "person" and members == ("a",)
        if key == SHARE:
            assert value in variable.possible_values.__members__
        else:
            assert type(value) is variable.value_type


def simulation(h, **more):
    from policyengine_us import Simulation
    from policyengine_us.system import system

    assert not check(h)
    more = {"age": 38, "employment_income": 60000, **more}
    if h.facts["person", ("a",), "coverage"].value == "business":
        more |= {"is_self_employed": True, "self_employment_income": 15000}
    inputs = household_facts_v2.engine_inputs(h, (premium_facts_v2,))
    inputs |= {("person", ("a",), key): value for key, value in more.items()}
    inputs["household", (), "in_oc"] = h.state == "CA"
    return Simulation(situation=situation(h, inputs, system.variables))


@pytest.mark.parametrize("payer", [BEFORE, AFTER, EMPLOYER])
def test_payroll(payer):
    sim = simulation(home(row("job", **{payer: 3000})))
    wages = 57000 if payer == BEFORE else 60000
    assert sim.calculate("employee_social_security_tax", 2026)[0] == pytest.approx(
        wages * 0.062
    )
    assert sim.calculate("employee_medicare_tax", 2026)[0] == pytest.approx(
        wages * 0.0145
    )


@pytest.mark.parametrize(
    "reader",
    [
        "medical_expense_health_insurance_premiums",
        "medicaid_eligibility_health_insurance_premiums",
        "spm_unit_health_insurance_premiums",
        "self_employed_health_insurance_premiums",
    ],
)
def test_after_tax(reader):
    plan = "business" if reader.startswith("self_employed") else "job"
    sim = simulation(home(row(plan, **{AFTER: 3000})))
    assert sim.calculate(reader, 2026)[0] == pytest.approx(3000)


@pytest.mark.parametrize(
    "plan",
    [
        "direct",
        "job",
        # The deduction for the self-employed needs the total that replaces it.
        pytest.param("business", marks=pytest.mark.xfail(strict=True)),
    ],
)
def test_medicare_premium_counts_beside_a_plan(plan):
    reader = "medical_expense_health_insurance_premiums"

    def total(person):
        sim = simulation(home(person), age=70, medicare_part_b_premium=2400)
        return sim.calculate(reader, 2026)[0]

    assert total(row("none")) == pytest.approx(2400)
    assert total(row(plan, **{AFTER: 3000})) == pytest.approx(5400)


# policyengine-us 2.276.19 reads only the direct total here, so it misses a premium
# that comes in parts. Strict: this fails as soon as a newer engine reads the parts.
DIRECT_TOTAL_ONLY = pytest.mark.xfail(strict=True, reason="reads the direct total only")


@pytest.mark.parametrize(
    "reader,months",
    [
        ("ca_liheap_countable_income", 12),
        ("nd_liheap_countable_income", 12),
        ("oh_liheap_countable_income", 12),
        ("mt_liheap_countable_income", 12),
        pytest.param("mo_ccs_adjusted_income", 1, marks=DIRECT_TOTAL_ONLY),
        pytest.param(
            "ca_oc_general_relief_countable_income_person", 1, marks=DIRECT_TOTAL_ONLY
        ),
    ],
)
def test_premium_deduction(reader, months):
    def income(amount):
        sim = simulation(home(row("job", **{AFTER: amount}), state=reader[:2].upper()))
        return sim.calculate(reader, 2026 if months == 12 else "2026-01")[0]

    assert income(0) - income(3000) == pytest.approx(3000 * months / 12)
