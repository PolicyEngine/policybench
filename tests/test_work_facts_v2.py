"""Invented households with wages, work expenses and unemployment."""

import re
from collections import Counter
from dataclasses import replace

import numpy as np
import pytest
from hypothesis import given
from hypothesis import strategies as st

from policybench import household_facts_v2 as households
from policybench import work_facts_v2 as work
from policybench.engine_situation_v2 import situation
from policybench.household_facts_v2 import Fact, Household

NAMES = {"a": "Iris", "b": "Ben"}
JOB = dict(employment_income=50000, weekly_hours_worked=40, weeks_worked=52)
TIPS = dict(tip_income=6000, tipped_occupation="bartender")
PAID = dict(unemployment_compensation=5200)
LONG = JOB | dict(weekly_hours_worked=45, fsla_overtime_premium=2632)


def check(h):
    return households.check(h, (work,))


def home(*rows, state="VA"):
    people = tuple(NAMES)[: len(rows)]
    facts = {}
    for person, changes in zip(people, rows, strict=True):
        row = {
            **dict.fromkeys(work.MONEY, 0),
            "is_paid_hourly": False,
            "weekly_hours_worked": 0,
            "weeks_worked": 0,
            "weeks_unemployed": 0,
            "state_withheld_income_tax": 0,
            **changes,
        }
        for key, value in row.items():
            entity = "tax_unit" if key == work.TAX else "person"
            facts[entity, (person,), key] = Fact(value, "assumed")
    return Household("example", state, 2026, people, facts)


def test_bartender():
    h = home(
        dict(
            JOB,
            **TIPS,
            is_paid_hourly=True,
            state_withheld_income_tax=1300,
        )
    )
    assert not check(h)
    assert work.sentences(h, NAMES) == [
        "Iris worked 40 hours a week for 52 weeks, including any self-employment.",
        "Iris earned $50,000 in wages before deductions.",
        "Iris was paid by the hour.",
        "Iris's wages included $6,000 in tips that customers gave freely to Iris as a "
        "bartender.",
        "The state income tax paid during the year through withholding or estimated "
        "payments for Iris totaled $1,300.",
    ]


@pytest.mark.parametrize("hours, extra", [(41, 602), (45, 2632), (60, 7143)])
def test_overtime(hours, extra):
    """At 60 hours, 40 plain ones and 20 at one and a half make 70 of the rate, and the
    extra half is 10 of these 70."""
    row = JOB | dict(weekly_hours_worked=hours, fsla_overtime_premium=extra)
    h = home(row | dict(is_paid_hourly=True))
    assert not check(h)
    line = f"Iris's wages included ${extra:,} in extra half pay for overtime."
    assert line in work.sentences(h, NAMES)


def test_long_weeks_without_overtime():
    """The text says so, or a reader could work an amount out."""
    line = "Wages include extra pay for overtime only where an amount is given."

    def said(**facts):
        h = home(JOB | facts)
        assert not check(h)
        return line in [rule.sentence for rule in work.ALWAYS if rule.about(h)]

    assert said(weekly_hours_worked=41)
    assert not said(weekly_hours_worked=40)
    assert not said(weekly_hours_worked=45, fsla_overtime_premium=2632)


def test_overtime_without_pay():
    h = home(LONG)
    facts = {k: v for k, v in h.facts.items() if k[2] != work.PAY}
    assert f"a is missing {work.PAY}." in check(replace(h, facts=facts))


def test_out_of_work():
    h = home(dict(PAID, weeks_unemployed=26), dict(workers_compensation=800))
    assert not check(h)
    assert work.sentences(h, NAMES) == [
        "Iris spent 26 weeks out of work looking for a job.",
        "Iris received $5,200 in unemployment payments and had to pay none of it back.",
        "Ben received $800 in workers' compensation.",
    ]


def test_unemployment_payments_in_every_month():
    """SNAP counts a twelfth of the year's payments in each month."""
    h = home(dict(PAID, weeks_unemployed=26), JOB)
    values = work.engine_inputs(h)
    found = {
        p: (values["person", (p,), work.START], values["person", (p,), work.MONTHS])
        for p in h.people
    }
    assert found == {"a": (1, 12), "b": (0, 0)}


@pytest.mark.parametrize("weeks,hours", [(52, 40), (26, 20), (0, 0)])
def test_average_week(weeks, hours):
    row = dict(JOB, weeks_worked=weeks) if weeks else {}
    assert work.engine_inputs(home(row))["person", ("a",), work.LAST] == hours


def test_teacher():
    h = home(
        dict(
            JOB,
            educator_expense=410,
            salt_refund_income=120,
        )
    )
    assert not check(h)
    assert work.sentences(h, NAMES) == [
        "Iris worked 40 hours a week for 52 weeks, including any self-employment.",
        "Iris earned $50,000 in wages before deductions.",
        "In 2026 Iris received a $120 refund of 2025 income tax from the state "
        "where the home is.",
        "Iris listed deductions one by one for 2025 and deducted that tax in full.",
        "Iris teaches full time in a public elementary school and spent $410 on "
        "classroom supplies without reimbursement.",
    ]


def test_tools():
    h = home(dict(JOB, unreimbursed_business_employee_expenses=70))
    assert not check(h)
    assert work.sentences(h, NAMES)[-1] == (
        "Iris spent $70 on tools and supplies required by Iris's employer, with no "
        "repayment from the employer."
    )


@pytest.mark.parametrize("key", [spec.name for spec in work.FACTS])
def test_change(key):
    row = dict(JOB, **PAID) if key == work.SCHOOL else dict(JOB, **TIPS, **PAID)
    if key == work.EXTRA:
        row = LONG | PAID | {work.EXTRA: 2631}
    row.update(weeks_worked=36, weeks_unemployed=15)
    changes = {
        work.HOURLY: True,
        work.JOB: "barista",
    }
    change = {key: changes[key] if key in changes else row.get(key, 0) + 1}
    first, second = home(row), home(row | change)
    assert not check(first) and not check(second)
    assert work.sentences(first, NAMES) != work.sentences(second, NAMES)
    assert work.engine_inputs(first) != work.engine_inputs(second)


@given(
    st.fixed_dictionaries(dict.fromkeys((*work.MONEY, work.TAX), st.integers(0, 99999)))
)
def test_amounts(amounts):
    row = dict(amounts, weekly_hours_worked=45, weeks_worked=36, weeks_unemployed=16)
    row[work.PAY] += row[work.TIPS]
    row[work.EXTRA] = 0 if row[work.TIPS] else round(work.half_pay(row))
    if row[work.TIPS]:
        row.update({work.JOB: "bartender", work.SCHOOL: 0})
    if row[work.SCHOOL]:
        row[work.TOOLS] = row[work.EXTRA] = 0
    if not row[work.PAY]:
        row[work.TOOLS] = row[work.SCHOOL] = 0
    h = home(row)
    assert not check(h)
    printed = re.findall(r"\$[\d,]+", " ".join(work.sentences(h, NAMES)))
    assert Counter(printed) == Counter(f"${row[k]:,}" for k in amounts if row[k])
    values = work.engine_inputs(h)
    for key in amounts:
        entity = "tax_unit" if key == work.TAX else "person"
        assert values[entity, ("a",), key] == row[key]


@pytest.mark.parametrize(
    "age,job,count", [(20, "bartender", 1), (21, "bartender", 0), (20, "barista", 0)]
)
def test_too_young_for_a_bar(age, job, count):
    h = home(dict(JOB, **TIPS, age=age) | {work.JOB: job})
    assert sum("bartender" in error for error in work.problems(h)) == count


@pytest.mark.parametrize("spec", work.FACTS, ids=lambda spec: spec.name)
def test_missing(spec):
    h = home(dict(JOB, **TIPS, **PAID, weeks_worked=26, weeks_unemployed=26))
    facts = dict(h.facts)
    del facts[spec.entity, ("a",), spec.name]
    assert f"a is missing {spec.name}." in check(replace(h, facts=facts))


@pytest.mark.parametrize(
    "row,key",
    [
        (dict(JOB, tip_income=50001, tipped_occupation="bartender"), work.TIPS),
        ({work.JOB: "barista"}, work.JOB),
        ({work.PAY: 1, work.WEEKS: 1}, work.HOURS),
        ({work.PAY: 1, work.HOURS: 1}, work.WEEKS),
        ({work.HOURS: 1}, work.WEEKS),
        ({work.WEEKS: 1}, work.HOURS),
        (dict(JOB, weeks_unemployed=1), work.LOOKING),
        (PAID, work.LOOKING),
        (dict(JOB, fsla_overtime_premium=1), work.EXTRA),
        (dict(LONG, educator_expense=1), work.EXTRA),
        (LONG | TIPS | {work.JOB: "taxi driver"}, "taxi driver"),
        (LONG | TIPS, "beside"),
        (LONG | dict(self_employment_income=9), "beside"),
        (LONG | dict(s_corp_shareholder_medicare_wages=9), "beside"),
        (LONG | dict(fsla_overtime_premium=2634), "don't bring"),
        (LONG | dict(fsla_overtime_premium=0, is_paid_hourly=True), "needs"),
        ({work.SCHOOL: 1}, work.SCHOOL),
        ({work.TOOLS: 1}, work.TOOLS),
        ({work.HOURLY: True}, work.HOURLY),
        (dict(JOB, self_employment_income=0, employment_income=0), work.WEEKS),
        ({"self_employment_income": 9}, work.WEEKS),
        (
            dict(JOB, works_in_the_business=True, weeks_worked=12),
            "works_in_the_business",
        ),
        # 960 hours are too few for a job and a partnership.
        (
            dict(
                JOB, works_in_the_business=True, weeks_worked=24, partnership_income=9
            ),
            "works_in_the_business",
        ),
        ({"coverage": "job"}, work.PAY),
        ({"coverage": "business"}, "business"),
        (dict(JOB, age=14), "too young"),
        (dict(JOB, age=15), work.HOURS),
        (dict(JOB, **TIPS, educator_expense=1), "teaches"),
        (dict(JOB, educator_expense=1) | {work.TOOLS: 1}, work.TOOLS),
        (dict(JOB, traditional_401k_contributions=50001), work.PAY),
        *(
            (dict(JOB, educator_expense=1) | change, work.SCHOOL)
            for change in (
                {"age": 20},
                {work.WEEKS: 35},
                {work.HOURS: 34},
                {"s_corp_shareholder_medicare_wages": 1},
            )
        ),
    ],
)
def test_problem(row, key):
    errors = check(home({}, row))
    assert len(errors) == 1 and errors[0].startswith("b ") and key in errors[0]


CLAIMED = dict(JOB, age=17, relation="child", employment_income=9000)
RETIRED = {"age": 70, "relation": "parent"}


@pytest.mark.parametrize(
    "row,where,count",
    [
        (CLAIMED, {}, 0),
        (CLAIMED | {"employment_income": 16001}, {}, 1),
        (CLAIMED | {"age": 30}, {}, 1),
        (CLAIMED | {"age": 30, "employment_income": 5000}, {}, 0),
        (CLAIMED | {"age": 20, "schooling": "college full time"}, {}, 0),
        (CLAIMED | {"age": 20, "schooling": "public high school"}, {}, 0),
        (CLAIMED | {"age": 20, "schooling": "college at least half time"}, {}, 1),
        (CLAIMED | {"long_term_capital_gains": -1}, {}, 1),
        (CLAIMED | {"taxable_interest_income": 1}, {}, 1),
        (CLAIMED | {"health_savings_account_deposits": 1}, {}, 1),
        # Neither can be a qualifying child, and both earn too much for a relative.
        (CLAIMED | {"relation": "cousin"}, {}, 1),
        (CLAIMED | {"relation": "unrelated"}, {}, 1),
        # Half of the Social Security and the wages come to 25,000 and to 25,001.
        (
            CLAIMED
            | RETIRED
            | {"employment_income": 5000, "social_security_retirement": 40000},
            {},
            0,
        ),
        (
            CLAIMED
            | RETIRED
            | {"employment_income": 5000, "social_security_survivors": 40002},
            {},
            1,
        ),
        (CLAIMED, dict(state="AL"), 1),
        (CLAIMED, dict(state="MO", place_fips="38000"), 1),
        (CLAIMED, dict(state="MO", county_fips="29510"), 1),
        (CLAIMED, dict(state="MO", place_fips="15670"), 0),
    ],
)
def test_claimed(row, where, count):
    place = dict(where)
    h = home(JOB, row, state=place.pop("state", "VA"))
    facts = {key: fact for key, fact in h.facts.items() if key[0] != "tax_unit"}
    facts["tax_unit", ("a", "b"), work.TAX] = Fact(0, "assumed")
    facts |= {("household", (), k): Fact(v, "assumed") for k, v in place.items()}
    assert len(check(replace(h, facts=facts, dependent_of=(("b", "a"),)))) == count


@pytest.mark.parametrize(
    "county,profit,count",
    [("36119", 150001, 1), ("36119", 150000, 0), ("36001", 150001, 0)],
)
def test_new_york_commuter_tax(county, profit, count):
    h = home(dict(JOB, self_employment_income=profit), state="NY")
    facts = {**h.facts, ("household", (), "county_fips"): Fact(county, "assumed")}
    assert len(check(replace(h, facts=facts))) == count


def test_input_types():
    inputs = households.engine_inputs(home(dict(JOB, **TIPS), {}), (work,))
    from policyengine_us.system import system

    for (entity, _, key), value in inputs.items():
        variable = system.variables[key]
        assert variable.entity.key == entity
        if hasattr(variable, "possible_values"):
            assert value in variable.possible_values.__members__
        else:
            assert type(value) is variable.value_type


def simulation(h, geography=None, **more):
    from policyengine_us import Simulation
    from policyengine_us.system import system

    assert not check(h)
    # The family topic has the geography.
    if geography:
        facts = dict(h.facts)
        facts["household", (), geography[0]] = Fact(geography[1], "assumed")
        h = replace(h, facts=facts)
    inputs = households.engine_inputs(h, (work,))
    for key, value in dict(age=36, **more).items():
        inputs[system.variables[key].entity.key, ("a",), key] = value
    return Simulation(situation=situation(h, inputs, system.variables))


def test_tips():
    sim = simulation(home(dict(JOB, **TIPS)))
    tax = sim.calculate("employee_social_security_tax", 2026)[0]
    assert tax == pytest.approx(3100.0000)  # 50,000 times 6.2%
    assert sim.calculate("tip_income_deduction", 2026)[0] == 6000.0000
    assert sim.calculate("irs_gross_income", 2026)[0] == 50000.0000


@pytest.mark.parametrize("hours,weeks", [(40, 52), (20, 52), (40, 26)])
def test_hours(hours, weeks):
    sim = simulation(home(dict(JOB, weekly_hours_worked=hours, weeks_worked=weeks)))
    snap = sim.calculate("snap_work_requirement_weekly_hours", 2026)[0]
    assert snap == hours * weeks / 52
    assert sim.calculate("weekly_hours_worked", 2026)[0] == hours
    monthly = sim.calculate("monthly_hours_worked", 2026)[0]
    assert monthly == pytest.approx(hours * weeks / 12)


@pytest.mark.parametrize("hours,count", [(37, 0), (37.0, 0), (37.5, 1), (8.2, 1)])
def test_whole_hours(hours, count):
    row = dict(JOB, weekly_hours_worked=hours, weeks_worked=39)
    assert len(check(home(row))) == count


def test_hours_near_a_threshold():
    """However many hours and weeks, the engine's rounding never moves somebody across
    80 hours a month (SNAP and Medicaid) or 100 (Maryland's cash aid)."""
    hours, weeks = np.arange(1, 169)[:, None], np.arange(1, 53, dtype=np.int32)
    # As in engine_inputs, SNAP's average week and monthly_hours_worked.
    average = (hours * weeks / 52).astype(np.float32)
    snap = (hours.astype(np.float32) * weeks / 52).astype(np.float32)
    for week in (average, snap):
        for limit in (80, 100):
            meets = hours * weeks >= limit * 12
            assert (((week * 52 / 12) >= limit) == meets).all()


def test_itemizer():
    def salt(paid):
        sim = simulation(
            home(dict(JOB, state_withheld_income_tax=paid)),
            real_estate_taxes=18000,
            actual_state_and_local_sales_tax=1500,
        )
        assert sim.calculate("tax_unit_itemizes", 2026)[0]
        return sim.calculate("salt_deduction", 2026)[0]

    assert salt(3000) - salt(0) == 1500.0000  # 3,000 less the 1,500 sales tax


@pytest.mark.parametrize("paid", [True, False])
def test_unemployment(paid):
    row = dict(PAID if paid else {}, weeks_unemployed=26)
    sim = simulation(home(row))
    assert sim.calculate("irs_gross_income", 2026)[0] == (5200.0000 if paid else 0)
    for month in range(1, 13):
        received = sim.calculate(
            "is_receiving_unemployment_compensation", f"2026-{month:02}"
        )
        assert received[0] == paid


@pytest.mark.parametrize(
    "state,key,code,reader,expected",
    [
        ("MO", "place_fips", "38000", "mo_kansas_city_earnings_tax", 500.0000),
        ("MO", "place_fips", "15670", "mo_kansas_city_earnings_tax", 0.0000),
        ("PA", "county_fips", "42003", "pa_philadelphia_wage_tax", 0.0000),
        # January's rate all year. The city's falls in July, so check() refuses this.
        ("PA", "county_fips", "42101", "pa_philadelphia_wage_tax", 1870.0000),
    ],
)
def test_city(state, key, code, reader, expected):
    sim = simulation(home(JOB, state=state), (key, code))
    assert sim.calculate(reader, 2026)[0] == pytest.approx(expected)


def test_philadelphia():
    h = home(JOB, state="PA")
    for county, count in (("42101", 1), ("42003", 0)):
        facts = {**h.facts, ("household", (), "county_fips"): Fact(county, "assumed")}
        assert len(check(replace(h, facts=facts))) == count


@pytest.mark.parametrize(
    "state,key,code,variable,expected",
    [
        ("DE", "place_fips", "77580", "in_wilmington", True),
        ("NY", "place_fips", "84000", "in_yonkers", True),
        ("MO", "county_fips", "29510", work.LOUIS, 50500.0000),
        ("MO", "place_fips", "38000", work.KC, 50500.0000),
        # Another state's place with the same five digits.
        ("PA", "place_fips", "77580", "in_wilmington", False),
        ("OH", "place_fips", "84000", "in_yonkers", False),
        ("KS", "place_fips", "38000", work.KC, 0.0000),
    ],
)
def test_local_inputs(state, key, code, variable, expected):
    h = home(dict(JOB, self_employment_income=300, sstb_self_employment_income=200))
    facts = dict(h.facts)
    facts["household", (), key] = Fact(code, "assumed")
    values = work.engine_inputs(replace(h, state=state, facts=facts))
    assert [v for (_, _, k), v in values.items() if k == variable] == [expected]
