"""Invented households with annual premiums and medical costs."""

import re
from collections import Counter
from dataclasses import replace
from decimal import Decimal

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
PRIVATE = "has_non_marketplace_direct_purchase_health_coverage_at_interview"
AMOUNTS = (EMPLOYER, BEFORE, AFTER, CARE, SUPPLIES, MEDICINE)
MEDICARE = "medicare_part_b_premium"
MONTHS = "months_receiving_social_security_disability"
OWN = "self_employment_income"
SERVICE = "sstb_self_employment_income"
PARTNER = "partnership_self_employment_net_earnings"
NAMES = {"a": "Maya", "b": "June", "c": "Luke"}


def check(h):
    return household_facts_v2.check(h, (premium_facts_v2,))


def row(plan, **changes):
    enrolled = changes.get("age", 0) >= 65 or changes.get(MONTHS, 0) >= 24
    medicare = {MEDICARE: 2400} if enrolled else {}
    return {"coverage": plan, **dict.fromkeys(AMOUNTS, 0), **medicare, **changes}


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
        "June paid $350 for June's own medical care, after reimbursements.",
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
    ]
    values = engine_inputs(h)
    assert values["person", ("a",), SHARE] == "ALL"
    assert values["person", ("b",), SHARE] == "NONE"
    assert values["person", ("b",), "has_esi"] is False


def test_direct():
    h = home(row("direct", **{AFTER: 780}), row("none", **{SUPPLIES: 30, MEDICINE: 8}))
    assert not check(h)
    assert sentences(h, NAMES) == [
        "Maya bought health insurance for Maya for all of the year straight from an "
        "insurance company.",
        "Maya paid $780 with money already taxed for the plan.",
        "June has no health insurance that somebody bought or that comes with a job or "
        "a business.",
        "June paid $30 for June's own medical supplies bought without a prescription.",
        "June paid $8 for June's own nonprescription medicine.",
    ]


def test_nothing_paid():
    h = home(row("job"))
    assert sentences(h, NAMES)[1:] == [
        "The employer paid nothing for the plan.",
        "Maya paid nothing for the plan.",
    ]
    assert engine_inputs(h)["person", ("a",), SHARE] == "NONE"


def test_plan_from_elsewhere():
    h = home(row("outside"))
    assert not check(h)
    assert sentences(h, NAMES) == [
        "The job of somebody who lives elsewhere provides health insurance for Maya "
        "all year, and nobody in this home pays for it.",
    ]
    assert engine_inputs(h)["person", ("a",), "has_esi"] is True


def test_who_pays_for_a_child():
    h = replace(
        home(row("marketplace"), row("member", plan_holder="a", **{CARE: 90})),
        dependent_of=(("b", "a"),),
    )
    assert sentences(h, NAMES) == [
        "Maya bought health insurance for Maya and June for all of the year on the "
        "health insurance Marketplace.",
        "Maya paid nothing for the plan.",
        "Maya paid $90 for June's medical care, after reimbursements.",
    ]


@pytest.mark.parametrize(
    "plan,flag",
    [
        ("job", "has_esi"),
        ("former", "has_esi"),
        ("marketplace", "has_marketplace_health_coverage_at_interview"),
        ("direct", PRIVATE),
        ("business", PRIVATE),
    ],
)
def test_coverage_of_everybody_on_the_plan(plan, flag):
    h = home(row(plan), row("member", plan_holder="a"), row("none"))
    flags = ("has_esi", "has_marketplace_health_coverage_at_interview", PRIVATE)
    values = engine_inputs(h)
    for person, covered in (("a", True), ("b", True), ("c", False)):
        found = [f for f in flags if values["person", (person,), f]]
        assert found == [flag] * covered


@pytest.mark.parametrize("key", [spec.name for spec in FACTS])
def test_one_change(key):
    if key == "plan_holder":
        # No holder ID input. Switching between job and direct changes ESI.
        def example(holder):
            return home(row("job"), row("direct"), row("member", plan_holder=holder))

        first, second = example("a"), example("b")
    elif key == MEDICARE:
        first, second = (home(row("job", age=70, **{key: n})) for n in (0, 2434.8))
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
    for key in (
        AFTER,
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
        if key in (SHARE, premium_facts_v2.PLAN_BUSINESS):
            assert value in variable.possible_values.__members__
        else:
            assert type(value) is variable.value_type


def simulation(h, **more):
    """Facts of other topics, such as an age, go to the engine as they are."""
    from policyengine_us import Simulation
    from policyengine_us.system import system

    assert not premium_facts_v2.problems(h)
    own = {spec.name for spec in FACTS}
    inputs = {("person", (p,), "age"): 38 for p in h.people}
    inputs["person", ("a",), "employment_income"] = 60000
    for key, fact in h.facts.items():
        if key[2] not in own:
            amount = isinstance(fact.value, Decimal)
            inputs[key] = float(fact.value) if amount else fact.value
    inputs |= {("person", ("a",), key): value for key, value in more.items()}
    inputs["household", (), "in_oc"] = h.state == "CA"
    inputs |= household_facts_v2.engine_inputs(h, (premium_facts_v2,))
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
    h = home(row("job", **{AFTER: 3000}))
    if reader.startswith("self_employed"):
        h = home(row("business", self_employment_income=15000, **{AFTER: 3000}))
        assert premium(h, reader, is_self_employed=True) == pytest.approx(3000)
    else:
        assert premium(h, reader) == pytest.approx(3000)


def premium(h, reader, **more):
    return simulation(h, **more).calculate(reader, 2026)[0]


@pytest.mark.parametrize("plan", ["business", "marketplace", "direct"])
def test_deduction_of_somebody_who_works_for_oneself(plan):
    h = home(row(plan, self_employment_income=71165, **{AFTER: 3097}), state="PA")
    more = dict(is_self_employed=True, employment_income=0)
    reader = "self_employed_health_insurance_ald"
    assert premium(h, reader, **more) == pytest.approx(3097)


@pytest.mark.parametrize("plan", ["job", "direct", "marketplace"])
def test_medicare_premium_counts_beside_a_plan(plan):
    reader = "medical_expense_health_insurance_premiums"
    assert premium(home(row("none", age=70)), reader) == pytest.approx(2400)
    both = home(row(plan, age=70, **{AFTER: 3000}))
    assert premium(both, reader) == pytest.approx(5400)


def test_who_paid_for_medicare():
    h = home(
        row("none", age=70, **{MEDICARE: 2434.8}),
        row("none", age=40, **{MONTHS: 24, MEDICARE: 0}),
    )
    assert not check(h)
    lines = sentences(h, NAMES)
    assert lines[1:3] == [
        "June has no health insurance that somebody bought or that comes with a job or "
        "a business.",
        "Maya paid $2,434.80 for Medicare Part B.",
    ]
    assert lines[-1] == "The state paid June's Medicare Part B premium."
    for person in (
        row("none", age=64, **{MEDICARE: 0}),
        row("none") | {"age": 65},
        row("none", age=65, **{MEDICARE: 0, "medical_supplies": 1}),
    ):
        errors = check(home(person))
        assert len(errors) == 1 and MEDICARE in errors[0]


@pytest.mark.parametrize(
    "first,second,state,refused",
    [
        (row("business", age=64, **{AFTER: 9}), row("none"), "CA", False),
        (row("business", age=65), row("none"), "CA", True),
        (row("business"), row("none", age=65), "CA", True),
        (row("none", age=65, self_employment_income=5), row("none"), "CA", True),
        (row("none", age=65), row("none"), "CA", False),
        (row("business", age=65, **{AFTER: 9}), row("none"), "CA", True),
        (row("business", age=40, **{MONTHS: 24, AFTER: 9}), row("none"), "CA", True),
        (row("business", age=40, **{MONTHS: 23, AFTER: 9}), row("none"), "CA", False),
        (row("direct", age=70, **{AFTER: 9}), row("none"), "CA", False),
        (
            row("direct", age=70, self_employment_income=5, **{AFTER: 9}),
            row("none"),
            "CA",
            True,
        ),
        (row("business", **{AFTER: 9}), row("outside"), "CA", True),
        (row("business", **{AFTER: 9}), row("job"), "CA", True),
        (row("business", **{AFTER: 9}), row("direct"), "CA", False),
        (row("direct", **{AFTER: 9}), row("job"), "CA", False),
        (row("direct", **{AFTER: 9}), row("job"), "OH", True),
        (row("job", **{AFTER: 9}), row("none"), "OH", True),
        (row("former", **{AFTER: 9}), row("none"), "OH", True),
        (row("job", **{AFTER: 9, EMPLOYER: 1}), row("none"), "OH", False),
        (row("job", **{BEFORE: 9}), row("none"), "OH", False),
        (row("job", **{AFTER: 9}), row("none"), "PA", False),
        # A partner's plan has to be the partnership's, and one plan has one business.
        (row("business", **{AFTER: 9, PARTNER: 5}), row("none"), "CA", False),
        (row("marketplace", **{AFTER: 9, PARTNER: 5}), row("none"), "CA", True),
        (row("marketplace", **{AFTER: 9, OWN: 5}), row("none"), "CA", False),
        (row("business", **{AFTER: 9, OWN: 5, PARTNER: 5}), row("none"), "CA", True),
        (row("business", **{AFTER: 9, OWN: 5, SERVICE: 5}), row("none"), "CA", True),
    ],
)
def test_homes_the_engine_cannot_take(first, second, state, refused):
    h = replace(home(first, second, state=state), married_to=(("a", "b"),))
    assert len(premium_facts_v2.problems(h)) == refused


@pytest.mark.parametrize(
    "work,business",
    [
        ({}, "UNSPECIFIED"),
        ({OWN: 5, SERVICE: 5}, "SCHEDULE_C"),
        ({PARTNER: 5}, "PARTNERSHIP"),
        ({"s_corp_shareholder_medicare_wages": 5}, "S_CORPORATION"),
        ({OWN: 5, PARTNER: 5}, "UNSPECIFIED"),
    ],
)
def test_the_business_of_a_plan(work, business):
    inputs = engine_inputs(home(row("business", **work)))
    assert inputs["person", ("a",), premium_facts_v2.PLAN_BUSINESS] == business


def test_marketplace_credit():
    """A job plan bars the credit. Whether a plan bought elsewhere does isn't settled
    here: the engine gives what the home could get on the Marketplace."""

    def credit(plan):
        return premium(home(row(plan), state="PA"), "aca_ptc", employment_income=30000)

    assert credit("none") > 0
    for plan in ("marketplace", "direct", "business"):
        assert credit(plan) == pytest.approx(credit("none"))
    for plan in ("job", "former", "outside"):
        assert credit(plan) == 0


def test_private_coverage_and_chip():
    def eligible(plan):
        h = replace(
            home(
                row(plan, employment_income=48000),
                row("none" if plan == "none" else "member", age=9),
                state="PA",
            ),
            dependent_of=(("b", "a"),),
            parent_of=(("a", "b"),),
        )
        if plan != "none":
            holder = {("person", ("b",), "plan_holder"): Fact("a", "assumed")}
            h = replace(h, facts={**h.facts, **holder})
        return bool(simulation(h).calculate("is_chip_eligible", 2026)[1])

    assert eligible("none")
    assert not any(map(eligible, ("business", "marketplace", "direct")))


DIRECT_TOTAL_ONLY = ("mo_ccs_adjusted_income", "ca_oc_general_relief")


@pytest.mark.parametrize(
    "reader,months",
    [
        ("ca_liheap_countable_income", 12),
        ("nd_liheap_countable_income", 12),
        ("oh_liheap_countable_income", 12),
        ("mt_liheap_countable_income", 12),
        ("mo_ccs_adjusted_income", 1),
        ("ca_oc_general_relief_countable_income_person", 1),
    ],
)
def test_premium_deduction(reader, months):
    def income(amount, age):
        plan = row("job", age=age, **{AFTER: amount, EMPLOYER: 100})
        h = home(plan, state=reader[:2].upper())
        period = 2026 if months == 12 else "2026-01"
        return simulation(h).calculate(reader, period)[0]

    assert income(0, 38) - income(3000, 38) == pytest.approx(3000 * months / 12)
    # policyengine-us 2.276.19 reads only the direct total in two places, so it misses
    # the premium of somebody on Medicare there. A repaired engine changes the zero.
    expected = 0 if reader.startswith(DIRECT_TOTAL_ONLY) else 3000 * months / 12
    assert income(0, 70) - income(3000, 70) == pytest.approx(expected)


def test_every_state_that_helps_with_premiums():
    from policyengine_us.variables.gov.aca import enrolls_in_aca_marketplace as engine

    assert set(premium_facts_v2.STATE_HELP) == set(
        engine.STATE_MARKETPLACE_PREMIUM_SUBSIDIES
    )
