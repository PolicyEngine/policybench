"""Invented households for health facts and their 2026 program inputs."""

import re
from collections import Counter
from dataclasses import replace

import pytest
from hypothesis import given
from hypothesis import strategies as st

from policybench import health_facts_v2 as health
from policybench import household_facts_v2 as record
from policybench.engine_situation_v2 import situation
from policybench.health_facts_v2 import (
    DEPOSITS,
    FACTS,
    MONTHS,
    PAYROLL,
    PERMANENT,
    PLAN,
    SSI,
    engine_inputs,
    sentences,
)

NAMES = {"a": "Rae", "b": "Leo", "c": "Kit"}


def check(h):
    return record.check(h, (health,))


def row(**changes):
    return {
        **dict.fromkeys(health.FLAGS, False),
        MONTHS: 0,
        "other_coverage": "none",
        PLAN: False,
        PAYROLL: 0,
        DEPOSITS: 0,
        **changes,
    }


def home(*rows, **links):
    people = tuple(NAMES)[: len(rows)]
    facts = {
        ("person", (p,), key): record.Fact(value, "assumed")
        for p, values in zip(people, rows, strict=True)
        for key, value in values.items()
    }
    return record.Household("example", "CA", 2026, people, facts, **links)


def test_twins():
    links = (("a", "b"), ("a", "c"))
    mother = row(is_female=True, is_blind=True)
    h = home(mother, row(age=0), row(age=0), parent_of=links)
    assert not check(h)
    assert sentences(h, NAMES) == [
        "Rae is legally blind.",
        "Rae gave birth to Leo and Kit.",
        "A health worker found too few nutrients in the diet of Rae, Leo, and Kit.",
    ]


def test_baby():
    h = home(
        row(is_female=True, is_breastfeeding=True, is_tribal_member=True),
        row(age=0, other_coverage="indian_health_service", **{SSI: True}),
        parent_of=(("a", "b"),),
    )
    assert not check(h)
    assert sentences(h, NAMES) == [
        "Rae is breastfeeding.",
        "Rae is a member of a federally recognized tribe.",
        "Rae gave birth to Leo.",
        "Leo has a condition that severely limits everyday activities for at "
        "least a year.",
        "Leo has health coverage through the Indian Health Service.",
        "A health worker found too few nutrients in the diet of Rae and Leo.",
    ]


def test_savings():
    h = home(
        row(**{PLAN: True, PAYROLL: 1200, DEPOSITS: 500}),
        row(is_disabled=True, other_coverage="va", **{MONTHS: 30}),
    )
    assert not check(h)
    assert sentences(h, NAMES) == [
        "Rae's health plan is a high-deductible plan.",
        "Rae's employer put $1,200 from Rae's pay before tax into Rae's health "
        "savings account.",
        "Rae put $500 directly into Rae's health savings account.",
        "Leo has a condition that limits daily activities.",
        "Before January 2026, Leo received Social Security disability payments "
        "for 30 months.",
        "Leo has health coverage through the Department of Veterans Affairs.",
    ]


@pytest.mark.parametrize("spec", FACTS, ids=lambda spec: spec.name)
def test_one_change(spec):
    key = spec.name
    base = row(**{PLAN: key != PLAN})
    incomplete = base.copy()
    del incomplete[key]
    assert check(home(incomplete)) == [f"a is missing {key}."]
    change = {key: True if spec.kind == "bool" else 1}
    if spec.kind == "enum":
        change[key] = spec.choices[-1]
    if key == PERMANENT:
        change["meets_ssi_disability_criteria"] = True

    def pair(person):
        return home(person, row(age=0), parent_of=(("a", "b"),))

    first, second = pair(base), pair(base | change)
    assert not check(first) and not check(second)
    assert sentences(first, NAMES) != sentences(second, NAMES)
    # No plan-type input. It constrains deposits only.
    assert (engine_inputs(first) == engine_inputs(second)) == (key == PLAN)


@given(st.integers(0, 4000), st.integers(0, 4000))
def test_amounts(pay, direct):
    h = home(row(**{PLAN: True, PAYROLL: pay, DEPOSITS: direct}))
    printed = re.findall(r"\$[\d,]+", " ".join(sentences(h, NAMES)))
    assert Counter(printed) == Counter(f"${n:,}" for n in (pay, direct) if n)


@pytest.mark.parametrize("wrong", [{"is_female": False}, {"age": 11}, {"age": 56}])
def test_parent(wrong):
    parent = row(is_breastfeeding=True, **wrong)
    h = home(parent, row(age=0), parent_of=(("a", "b"),))
    assert any(e.startswith("a has is_breastfeeding") for e in check(h))


@pytest.mark.parametrize(
    "change,key",
    [
        ({MONTHS: 13}, MONTHS),
        ({PLAN: True, "coverage": "none"}, PLAN),
        ({PLAN: True, "coverage": "outside"}, PLAN),
        ({PERMANENT: True}, PERMANENT),
        ({SSI: True, "self_employment_income": 20281}, SSI),
        ({"is_breastfeeding": True}, "is_breastfeeding"),
        ({"social_security_disability": 1}, MONTHS),
        ({"social_security_disability": 0, MONTHS: 1}, MONTHS),
        ({SSI: True, "employment_income": 1690 * 12 + 1}, SSI),
        ({SSI: True, "is_blind": True, "employment_income": 2830 * 12 + 1}, SSI),
        ({SSI: True, PERMANENT: True, "employment_income": 20281}, SSI),
        ({"is_veteran": True, "other_coverage": "champva"}, "other_coverage"),
        ({PAYROLL: 1}, PLAN),
        ({PLAN: True, DEPOSITS: 1, "other_coverage": "tricare"}, "other_coverage"),
        ({PLAN: True, PAYROLL: 1, DEPOSITS: 4400, "age": 54}, PLAN),
        ({PLAN: True, DEPOSITS: 5401, "age": 55}, PLAN),
        ({PLAN: True, PAYROLL: 1, "age": 65}, "Medicare"),
        ({PLAN: True, DEPOSITS: 1, MONTHS: 24}, "Medicare"),
    ],
)
def test_contradiction(change, key):
    errors = check(home(row(**change)))
    assert len(errors) == 1 and errors[0].startswith("a ") and key in errors[0]


WORKER = dict(age=35, weekly_hours_worked=20, weeks_worked=50)


@pytest.mark.parametrize(
    "state,facts,count",
    [
        ("NE", dict(age=35), 1),
        ("MT", dict(WORKER, weeks_worked=47), 1),
        ("MT", dict(WORKER, weeks_worked=48), 0),
        # Pay that would do, though deductions could take the return below it.
        ("MT", dict(age=35, employment_income=6960), 1),
        ("NE", dict(WORKER, weekly_hours_worked=12, employment_income=60000), 1),
        ("IA", dict(WORKER, weekly_hours_worked=19), 1),
        ("IA", WORKER, 0),
        ("NE", dict(age=35, schooling="college at least half time"), 0),
        ("NE", dict(age=35, schooling="college less than half time"), 1),
        ("NE", {"age": 35, SSI: True}, 0),
        ("NE", dict(age=18), 0),
        ("NE", dict(age=65), 0),
        ("KS", dict(age=35), 0),
    ],
)
def test_medicaid_for_new_applicants(state, facts, count):
    h = replace(home(row(**facts)), state=state)
    assert sum("work rule" in error for error in health.problems(h)) == count


@pytest.mark.parametrize(
    "age,claimed,count", [(13, True, 0), (14, True, 1), (9, False, 1)]
)
def test_a_child_and_the_work_rule(age, claimed, count):
    links = dict(dependent_of=(("b", "a"),)) if claimed else {}
    h = replace(home(row(age=35), row(age=age), **links), state="NE")
    assert sum("work rule" in error for error in health.problems(h)) == count


def test_breastfeeding_needs_a_small_child():
    parent = row(is_breastfeeding=True)
    for age, count in [(0, 0), (4, 0), (5, 1)]:
        assert len(check(home(parent, row(age=age)))) == count


def test_births():
    baby = row(age=0)
    mother = row(is_female=True, age=30)

    def errors(*people, **links):
        return check(home(*people, **links))

    link = (("a", "b"),)
    assert not errors(mother, baby, parent_of=link)
    assert "birth" in errors(mother | {"age": 56}, baby, parent_of=link)[0]
    # A father, a stepmother and a grown-up's baby elsewhere say nothing of a birth.
    for parent in (mother | {"is_female": False}, mother):
        step = {"relation": "stepchild"} if parent == mother else {}
        h = home(parent, baby | step, parent_of=link)
        values = record.engine_inputs(h, (health,))
        assert not check(h)
        assert not values["person", ("a",), "under_12_months_postpartum"]
        assert not values["person", ("a",), health.RISK]
        assert values["person", ("b",), health.RISK]
    both = (("a", "c"), ("b", "c"))
    assert "same baby" in errors(mother, mother, baby, parent_of=both)[0]


@pytest.mark.parametrize("source", health.COVERAGE)
def test_input_types(source):
    from policyengine_us.system import system

    h = home(row(other_coverage=source), row(), row(), married_to=(("b", "c"),))
    values = record.engine_inputs(h, (health,))
    for (entity, members, key), value in values.items():
        variable = system.variables[key]
        assert variable.entity.key == entity
        assert type(value) is variable.value_type
        if key in health.SOURCES.values():
            assert value == (members == ("a",) and key == health.SOURCES[source])


def simulation(h, **more):
    from policyengine_us import Simulation
    from policyengine_us.system import system

    assert not check(h)
    inputs = record.engine_inputs(h, (health,))
    inputs.update({("person", ("a",), key): val for key, val in more.items()})
    # SNAP receipt can independently satisfy Medicaid's work requirement.
    inputs["spm_unit", h.people, "takes_up_snap_if_eligible"] = False
    if h.dependent_of:
        inputs["person", ("b",), "age"] = 60
    inputs["household", (), "in_oc"] = True
    return Simulation(situation=situation(h, inputs, system.variables))


@pytest.mark.parametrize("age,months", [(50, 30), (50, 6), (67, 0)])
def test_medicare(age, months):
    h = home(row(**{MONTHS: months}))
    sim = simulation(h, age=age, social_security_disability=15000 if months else 0)
    assert sim.calculate("is_medicare_eligible", 2026)[0] == (age >= 65 or months >= 24)


@pytest.mark.parametrize("payer", [PAYROLL, DEPOSITS])
def test_wages_and_income(payer):
    h = home(row(**{PLAN: True, payer: 2000}))
    sim = simulation(h, age=40, employment_income=15000)
    wages = 15000.0000 - (2000.0000 if payer == PAYROLL else 0)
    assert sim.calculate("taxable_earnings_for_social_security", 2026)[0] == wages
    assert sim.calculate("adjusted_gross_income", 2026)[0] == 15000.0000 - 2000.0000


def test_separate_returns():
    h = home(
        *(row(**{PLAN: True, DEPOSITS: n}) for n in (100, 200, 400)),
        married_to=(("a", "b"),),
    )
    values = record.engine_inputs(h, (health,))
    assert values["tax_unit", ("a", "b"), "health_savings_account_ald"] == 300.0000
    assert values["tax_unit", ("c",), "health_savings_account_ald"] == 400.0000
    for p, amount in zip(h.people, (100.0000, 200.0000, 400.0000), strict=True):
        assert values["person", (p,), "health_savings_account_ald_person"] == amount


@pytest.mark.parametrize(
    "key", ["is_blind", "is_disabled", SSI, PERMANENT, "is_incapable_of_self_care"]
)
def test_disability(key):
    # Isolate work registration from disability payments triggered by SSI.
    person = row(**{key: True} | ({SSI: True} if key == PERMANENT else {}))
    sim = simulation(home(person), age=35, takes_up_ssi_if_eligible=False)
    blind_or_ssi = key in ("is_blind", SSI, PERMANENT)
    care = key == "is_incapable_of_self_care"
    assert sim.calculate("is_ssi_aged_blind_disabled", 2026)[0] == blind_or_ssi
    # Whoever can't work is exempt, with or without a payment for it.
    snap = sim.calculate("is_snap_work_registration_exempt_non_age", "2026-01")
    assert snap[0] == (key != "is_blind")
    assert sim.calculate("aged_blind_count", 2026)[0] == (key == "is_blind")
    needy = sim.calculate("is_in_medicaid_medically_needy_category", 2026)
    assert needy[0] == blind_or_ssi
    assert sim.calculate("medicaid_work_requirement_eligible", 2026)[0]
    h = home(person, row(), dependent_of=(("a", "b"),))
    dependent = simulation(h, age=35, is_tax_unit_dependent=True)
    assert dependent.calculate("is_irs_qualifying_child", 2026)[0] == (key == PERMANENT)
    assert dependent.calculate("is_cdcc_eligible", 2026)[0] == care


def test_postpartum():
    h = home(row(is_female=True), row(age=0), parent_of=(("a", "b"),))
    values = record.engine_inputs(h, (health,))
    assert values["person", ("a",), "under_12_months_postpartum"] is True
    assert values["person", ("b",), "under_12_months_postpartum"] is False


@pytest.mark.parametrize("key", health.FLAGS)
def test_severe_disability(key):
    values = record.engine_inputs(home(row(**{key: True})), (health,))
    limited = key in ("is_disabled", SSI, PERMANENT, "is_incapable_of_self_care")
    assert values["person", ("a",), "is_disabled"] is limited
    severe = key in ("is_blind", PERMANENT, "is_incapable_of_self_care")
    assert values["person", ("a",), health.SEVERE] is severe


def test_tribe():
    h = home(row(is_tribal_member=True), row())
    values = record.engine_inputs(h, (health,))
    for key in (
        "is_snap_abawd_indian_exempt",
        "is_american_indian_or_alaska_native_for_medicaid_ce",
        "is_american_indian_or_alaska_native_for_chip",
    ):
        assert values["person", ("a",), key] is True
        assert values["person", ("b",), key] is False


@pytest.mark.parametrize("second,count", [(0, 0), (1, 1)])
def test_spouses_share_a_familys_limit(second, count):
    h = home(
        row(age=54, **{PLAN: True, DEPOSITS: 8750}),
        row(age=55, **{PLAN: True, PAYROLL: 1000 + second}),
        row(age=9, plan_holder="a"),
        married_to=(("a", "b"),),
    )
    assert sum("limit of a family" in error for error in health.problems(h)) == count


def test_limits():
    h = home(
        row(age=55, **{PLAN: True, DEPOSITS: 9750}),
        row(age=54, **{PLAN: True, DEPOSITS: 4400}),
        row(employment_income=1690 * 12, plan_holder="a", **{SSI: True}),
    )
    assert not check(h)
