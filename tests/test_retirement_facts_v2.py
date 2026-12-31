"""Invented households with retirement income and savings."""

import re
from collections import Counter
from dataclasses import replace

import pytest
from hypothesis import given
from hypothesis import strategies as st

from policybench import household_facts_v2 as record
from policybench import retirement_facts_v2 as topic
from policybench.engine_situation_v2 import situation
from policybench.retirement_facts_v2 import FACTS, engine_inputs, sentences

NAMES = {"a": "Ana", "b": "Bo", "c": "Cal"}
ZERO = {"money": 0, "bool": False, "enum": "none"}


def row(**changes):
    return {s.name: ZERO[s.kind] for s in FACTS} | changes


def home(*rows, **links):
    people = tuple(NAMES)[: len(rows)]
    facts = {
        ("person", (p,), key): record.Fact(value, "assumed")
        for p, values in zip(people, rows, strict=True)
        for key, value in values.items()
    }
    return record.Household("example", "TX", 2026, people, facts, **links)


def check(h):
    return record.check(h, (topic,))


@pytest.mark.parametrize(
    "age,amount,count", [(40, 9, 1), (59, 9, 1), (60, 9, 0), (40, 0, 0)]
)
def test_early_withdrawal(age, amount, count):
    h = home(row(age=age, taxable_ira_distributions=amount))
    settled = [r.sentence for r in topic.ALWAYS if r.about(h)]
    assert sum("early withdrawals" in line for line in settled) == count


def test_pension():
    h = home(
        row(
            social_security_retirement=20000,
            taxable_private_pension_income=8000,
            tax_exempt_private_pension_income=500,
        )
    )
    assert not check(h)
    assert sentences(h, NAMES) == [
        "Ana received $20,000 in Social Security retirement benefits on Ana's record.",
        "Ana received $8,000 from the part of Ana's pension funded by the employer.",
        "Ana received $500 from the part of Ana's pension that returned money Ana "
        "had paid in from income already taxed.",
    ]


def test_parent():
    h = home(
        row(social_security_disability=14000),
        row(social_security_dependents=3500, social_security_survivors=700),
        parent_of=(("a", "b"),),
    )
    assert not check(h)
    assert sentences(h, NAMES) == [
        "Ana received $14,000 in Social Security disability benefits on Ana's record.",
        "Bo received $700 in Social Security on a deceased parent's record.",
        "Bo received $3,500 in Social Security on Ana's record.",
    ]


def test_saver():
    h = home(
        row(ira_active_participant=True, roth_401k_contributions=1800),
        row(
            veterans_benefits=6000,
            veterans_benefits_kind="disability",
            is_veteran=True,
        ),
    )
    assert not check(h)
    assert sentences(h, NAMES) == [
        "Ana put $1,800 into a Roth 401(k) for 2026.",
        "Ana took part in an employer's retirement plan in 2026.",
        "Bo received $6,000 from the Department of Veterans Affairs as compensation "
        "for a disability from military service.",
        "Bo is a veteran.",
    ]


@pytest.mark.parametrize("spec", FACTS, ids=lambda s: s.name)
def test_one_change(spec):
    key = spec.name
    first = row(is_veteran=True, ira_active_participant=True)
    second = first | {key: 1 if spec.kind == "money" else not first[key]}
    if key in (topic.KIND, topic.VA):
        first.update(veterans_benefits=3, veterans_benefits_kind="disability")
        second = first | {key: "survivor" if key == topic.KIND else 4}
    a, b = home(first), home(second)
    assert not check(a) and not check(b)
    assert sentences(a, NAMES) != sentences(b, NAMES)
    assert engine_inputs(a) != engine_inputs(b)
    del first[key]
    assert f"a is missing {key}." in check(home(first))


@given(st.fixed_dictionaries(dict.fromkeys(topic.AMOUNTS, st.integers(0, 3000))))
def test_amounts(amounts):
    kind = "survivor" if amounts[topic.VA] else "none"
    h = home(row(**amounts, ira_active_participant=True, veterans_benefits_kind=kind))
    assert not check(h)
    printed = re.findall(r"\$[\d,]+", " ".join(sentences(h, NAMES)))
    assert Counter(printed) == Counter(f"${n:,}" for n in amounts.values() if n)
    inputs = engine_inputs(h)
    for key, amount in amounts.items():
        assert inputs["person", ("a",), key] == amount


@pytest.mark.parametrize(
    "changes,key",
    [
        (dict(age=61, social_security_retirement=1), topic.RETIRE),
        (dict(veterans_benefits=1), topic.KIND),
        *(
            (dict(age=66, marital_history=history) | {key: 1}, key)
            for history, key in (
                ("never married", topic.DEPENDENT),
                ("widowed", topic.DEPENDENT),
                ("never married", topic.SURVIVOR),
                ("divorced", topic.SURVIVOR),
            )
        ),
        (dict(veterans_benefits_kind="survivor"), topic.VA),
        (dict(veterans_benefits=1, veterans_benefits_kind="disability"), topic.VETERAN),
        (dict(va_rated_totally_disabled=True), topic.TOTAL),
        (dict(roth_401k_contributions=1), topic.ACTIVE),
        (
            dict(
                traditional_401k_contributions=100,
                roth_401k_contributions=1,
                employment_income=100,
                ira_active_participant=True,
            ),
            topic.PLAN[0],
        ),
        (
            dict.fromkeys(topic.EARNED, 0) | dict(roth_ira_contributions=1),
            topic.IRA[1],
        ),
        # A baker with 1,000 of profit, whose pension doesn't count.
        (
            dict.fromkeys(topic.EARNED, 0)
            | dict(self_employment_income=1000, traditional_ira_contributions=901)
            | dict(taxable_private_pension_income=35000),
            topic.IRA[0],
        ),
        (
            dict.fromkeys(topic.EARNED, 0)
            | dict(employment_income=5000, pre_tax_health_insurance_premiums=1000)
            | dict(roth_ira_contributions=4001),
            topic.IRA[1],
        ),
    ],
)
def test_problem(changes, key):
    errors = check(home(row(**changes)))
    assert len(errors) == 1 and errors[0].startswith("a ") and key in errors[0]


def test_wisconsin_veteran():
    veteran = home(row(is_veteran=True, va_rated_totally_disabled=True))
    assert not check(veteran)
    assert len(check(replace(veteran, state="WI"))) == 1


def test_records():
    child = row(age=9, social_security_survivors=1, social_security_dependents=2)
    h = home(row(), child, parent_of=(("a", "b"),))
    assert any("b has" in e and topic.DEPENDENT in e for e in check(h))
    h = home(row(), row(social_security_dependents=2), married_to=(("a", "b"),))
    assert any(topic.DEPENDENT in e for e in check(h))
    h = home(row(), row(), child, parent_of=(("a", "c"), ("b", "c")))
    assert any("c has" in e and topic.SURVIVOR in e for e in check(h))


@pytest.mark.parametrize(
    "age,ira,plan",
    [
        (49, 7500, 24500),
        (50, 8600, 32500),
        (60, 8600, 35750),
        (63, 8600, 35750),
        (64, 8600, 32500),
    ],
)
def test_limits(age, ira, plan):
    for pair, limit in ((topic.IRA, ira), (topic.PLAN, plan)):
        for a in pair:
            values = row(age=age, ira_active_participant=True, **{a: limit})
            assert not check(home(values))
            for key in pair:
                errors = check(home(values | {key: values[key] + 1}))
                assert len(errors) == 1 and key in errors[0]


@pytest.mark.parametrize("state, amount", [("PA", 3600), ("OH", 0)])
def test_life_insurance(state, amount):
    """Pennsylvania's poverty income reads it by its own name."""
    h = replace(home(row(survivor_benefits=3600)), state=state)
    values = engine_inputs(h)
    assert values["person", ("a",), "survivor_benefits"] == 3600
    assert values["person", ("a",), "life_insurance_benefits"] == amount


def test_input_types():
    from policyengine_us.system import system

    h = home(row(), row(veterans_benefits=1, veterans_benefits_kind="survivor", age=9))
    inputs = record.engine_inputs(h, (topic,))
    assert inputs["person", ("b",), topic.CHILD] is True
    assert inputs["person", ("b",), topic.VETERAN] is False
    for (entity, members, key), value in inputs.items():
        variable = system.variables[key]
        assert variable.entity.key == entity
        if not isinstance(value, str):
            assert type(value) is variable.value_type
        if getattr(variable, "possible_values", None):
            assert value in variable.possible_values.__members__


def simulation(*rows):
    from policyengine_us import Simulation
    from policyengine_us.system import system

    h = home(*rows, married_to=(("a", "b"),) if len(rows) == 2 else ())
    assert not check(h)
    inputs = record.engine_inputs(h, (topic,))
    for person, values in zip(h.people, rows, strict=True):
        # Keep SSI payments out of SNAP while testing SSI's income calculation.
        inputs["person", (person,), "takes_up_ssi_if_eligible"] = False
        for key in ("age", "employment_income", "self_employment_income"):
            if key in values:
                inputs["person", (person,), key] = values[key]
    return Simulation(situation=situation(h, inputs, system.variables))


@pytest.mark.parametrize(
    "key,agi", [(topic.PLAN[0], 10000.0000), (topic.PLAN[1], 15000.0000)]
)
def test_payroll(key, agi):
    sim = simulation(
        row(age=35, employment_income=15000, ira_active_participant=True, **{key: 5000})
    )
    assert sim.calculate("adjusted_gross_income", 2026)[0] == agi
    assert sim.calculate("employee_social_security_tax", 2026)[0] == 930.0000


@pytest.mark.parametrize(
    "key,agi",
    [
        ("taxable_ira_distributions", 4000.0000),
        ("tax_exempt_ira_distributions", 0.0000),
    ],
)
def test_withdrawal(key, agi):
    sim = simulation(row(age=68, **{key: 4000}))
    assert sim.calculate("adjusted_gross_income", 2026)[0] == agi
    assert sim.calculate("retirement_distributions", 2026)[0] == 4000.0000


def test_ira_from_a_business():
    earned = dict.fromkeys(topic.EARNED, 0) | dict(sstb_self_employment_income=9000)
    assert not check(home(row(**earned, roth_ira_contributions=1)))


def test_spousal_ira():
    sim = simulation(
        row(age=40, employment_income=45000),
        row(
            age=39,
            employment_income=0,
            self_employment_income=0,
            traditional_ira_contributions=6000,
        ),
    )
    assert sum(sim.calculate("traditional_ira_deduction", 2026)) == 6000.0000
    assert list(sim.calculate("traditional_ira_contributions", 2026)) == [0, 6000]


def test_income():
    sim = simulation(row(age=68, social_security_retirement=20000))
    assert sim.calculate("snap_unearned_income", "2026-01")[0] == pytest.approx(
        20000.0000 / 12, abs=0.001
    )
    sim = simulation(row(age=40, disability_benefits=6000))
    assert sim.calculate("irs_gross_income", 2026)[0] == 6000.0000


@pytest.mark.parametrize("kind", ["disability", "survivor"])
def test_veterans(kind):
    sim = simulation(
        row(
            age=68,
            veterans_benefits=6000,
            veterans_benefits_kind=kind,
            is_veteran=kind != "survivor",
        )
    )
    assert sim.calculate("irs_gross_income", 2026)[0] == 0.0000
    assert sim.calculate("snap_unearned_income", "2026-01")[0] == 500.0000
    assert sim.calculate("ssi_unearned_income", 2026)[0] == 6000.0000
    assert sim.calculate("ssi_countable_income", "2026")[0] == 5760.0000
