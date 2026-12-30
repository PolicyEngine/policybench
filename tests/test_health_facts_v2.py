"""Invented households for health facts and their 2026 program inputs."""

import re
from collections import Counter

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
PREGNANT = {"is_pregnant": True, "current_pregnancies": 1}


def check(h):
    return record.check(h, (health,))


def row(**changes):
    return {
        **dict.fromkeys(health.FLAGS, False),
        "is_pregnant": False,
        "current_pregnancies": 0,
        MONTHS: 0,
        "other_coverage": "none",
        PLAN: "none",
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
    h = home(row(is_pregnant=True, current_pregnancies=2, is_blind=True))
    assert not check(h)
    assert sentences(h, NAMES) == [
        "Rae is legally blind.",
        "Rae is pregnant and expects 2 babies.",
    ]


def test_baby():
    h = home(
        row(is_female=True, is_breastfeeding=True, is_tribal_member=True),
        row(age=0, months_old=1, other_coverage="indian_health_service", **{SSI: True}),
        parent_of=(("a", "b"),),
    )
    assert not check(h)
    assert sentences(h, NAMES) == [
        "Rae is breastfeeding.",
        "Rae is a member of a federally recognized tribe.",
        "Rae gave birth to Leo one month ago.",
        "Leo has a condition that severely limits everyday activities for at "
        "least a year.",
        "Leo has health coverage through the Indian Health Service.",
    ]


def test_savings():
    h = home(
        row(**{PLAN: "self", PAYROLL: 1200, DEPOSITS: 500}),
        row(is_disabled=True, other_coverage="va", **{MONTHS: 30}),
    )
    assert not check(h)
    assert sentences(h, NAMES) == [
        "Rae has a high-deductible health plan for one person.",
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
    base = row(**{PLAN: "self"})
    incomplete = base.copy()
    del incomplete[key]
    assert check(home(incomplete)) == [f"a is missing {key}."]
    change = {key: True if spec.kind == "bool" else 1}
    if key == "is_pregnant":
        change = PREGNANT
    elif key == "current_pregnancies":
        base.update(PREGNANT)
        change[key] = 2
    elif spec.kind == "enum":
        change[key] = spec.choices[-1]

    def pair(person):
        return home(person, row(age=0), parent_of=(("a", "b"),))

    first, second = pair(base), pair(base | change)
    assert not check(first) and not check(second)
    assert sentences(first, NAMES) != sentences(second, NAMES)
    # No plan-type input. It constrains deposits only.
    assert (engine_inputs(first) == engine_inputs(second)) == (key == PLAN)


@given(st.integers(0, 4000), st.integers(0, 4000))
def test_amounts(pay, direct):
    h = home(row(**{PLAN: "family", PAYROLL: pay, DEPOSITS: direct}))
    printed = re.findall(r"\$[\d,]+", " ".join(sentences(h, NAMES)))
    assert Counter(printed) == Counter(f"${n:,}" for n in (pay, direct) if n)


@pytest.mark.parametrize("wrong", [{"is_female": False}, {"age": 11}, {"age": 56}])
@pytest.mark.parametrize("change", [PREGNANT, {"is_breastfeeding": True}])
def test_parent(wrong, change):
    h = home(row(**wrong, **change), row(age=0), parent_of=(("a", "b"),))
    assert any(e.startswith("a ") and next(iter(change)) in e for e in check(h))


@pytest.mark.parametrize(
    "change,key",
    [
        ({"is_pregnant": True}, "current_pregnancies"),
        ({"current_pregnancies": 2}, "is_pregnant"),
        ({MONTHS: 13}, MONTHS),
        ({PLAN: "self", "coverage": "none"}, PLAN),
        ({PERMANENT: True, "self_employment_income": 20281}, PERMANENT),
        ({"is_breastfeeding": True}, "is_breastfeeding"),
        ({"social_security_disability": 1}, MONTHS),
        ({"social_security_disability": 0, MONTHS: 1}, MONTHS),
        ({SSI: True, "employment_income": 1690 * 12 + 1}, SSI),
        ({SSI: True, "is_blind": True, "employment_income": 2830 * 12 + 1}, SSI),
        ({PERMANENT: True, "employment_income": 20281}, PERMANENT),
        ({"is_veteran": True, "other_coverage": "champva"}, "other_coverage"),
        ({PAYROLL: 1}, PLAN),
        ({PLAN: "self", DEPOSITS: 1, "other_coverage": "tricare"}, "other_coverage"),
        ({PLAN: "self", PAYROLL: 1, DEPOSITS: 4400, "age": 54}, PLAN),
        ({PLAN: "family", DEPOSITS: 9751, "age": 55}, PLAN),
        ({PLAN: "self", PAYROLL: 1, "age": 65}, "Medicare"),
        ({PLAN: "self", DEPOSITS: 1, MONTHS: 24}, "Medicare"),
    ],
)
def test_contradiction(change, key):
    errors = check(home(row(**change)))
    assert len(errors) == 1 and errors[0].startswith("a ") and key in errors[0]


def test_breastfeeding_needs_a_small_child():
    parent = row(is_breastfeeding=True)
    for age, count in [(0, 0), (4, 0), (5, 1)]:
        assert len(check(home(parent, row(age=age)))) == count


def test_births():
    baby = row(age=0, months_old=3)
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


def test_pregnancy():
    sim = simulation(home(row(**PREGNANT)), age=30, is_female=True)
    assert sim.calculate("wic_category", "2026-01").decode_to_str()[0] == "PREGNANT"
    assert sim.calculate("medicaid_household_size", 2026)[0] == 1 + 1


@pytest.mark.parametrize("payer", [PAYROLL, DEPOSITS])
def test_wages_and_income(payer):
    h = home(row(**{PLAN: "self", payer: 2000}))
    sim = simulation(h, age=40, employment_income=15000)
    wages = 15000.0000 - (2000.0000 if payer == PAYROLL else 0)
    assert sim.calculate("taxable_earnings_for_social_security", 2026)[0] == wages
    assert sim.calculate("adjusted_gross_income", 2026)[0] == 15000.0000 - 2000.0000


def test_separate_returns():
    h = home(
        *(row(**{PLAN: "self", DEPOSITS: n}) for n in (100, 200, 400)),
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
    person = row(**{key: True})
    sim = simulation(home(person), age=35, takes_up_ssi_if_eligible=False)
    blind_or_ssi = key in ("is_blind", SSI)
    care = key == "is_incapable_of_self_care"
    assert sim.calculate("is_ssi_aged_blind_disabled", 2026)[0] == blind_or_ssi
    snap = sim.calculate("is_snap_work_registration_exempt_non_age", "2026-01")
    assert snap[0] == (key == "is_disabled" or care)
    assert sim.calculate("aged_blind_count", 2026)[0] == (key == "is_blind")
    needy = sim.calculate("is_in_medicaid_medically_needy_category", 2026)
    assert needy[0] == blind_or_ssi
    assert sim.calculate("medicaid_work_requirement_eligible", 2026)[0] == (
        key != PERMANENT
    )
    h = home(person, row(), dependent_of=(("a", "b"),))
    dependent = simulation(h, age=35, is_tax_unit_dependent=True)
    assert dependent.calculate("is_irs_qualifying_child", 2026)[0] == (key == PERMANENT)
    assert dependent.calculate("is_cdcc_eligible", 2026)[0] == care


@pytest.mark.parametrize("months", [0, 1, 2, 11])
def test_postpartum(months):
    baby = row(age=0, months_old=months)
    h = home(row(is_female=True), baby, parent_of=(("a", "b"),))
    assert not check(h)
    values = record.engine_inputs(h, (health,))
    assert values["person", ("a",), "under_60_days_postpartum"] == (months < 2)
    assert values["person", ("a",), "under_12_months_postpartum"] is True
    assert values["person", ("b",), "under_12_months_postpartum"] is False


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


def test_limits():
    h = home(
        row(age=55, **{PLAN: "family", DEPOSITS: 9750}),
        row(age=54, **{PLAN: "self", DEPOSITS: 4400}),
        row(employment_income=1690 * 12, **{SSI: True}),
    )
    assert not check(h)
