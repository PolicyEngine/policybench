"""December eligibility and ordinary annual amounts for invented homes."""

import pytest

from policybench.answers_v2 import Changes, Projected, eligibility, key, values
from policybench.engine_situation_v2 import december_system, published_system, situation
from policybench.household_facts_v2 import engine_inputs
from tests.test_question_v2 import (
    HOMES,
    JOB,
    NAMES,
    PARENT,
    PLACES,
    POWER,
    RENT,
    SCHOOL,
    whole,
)


def test_parameters():
    from policyengine_core.parameters import Parameter
    from policyengine_us.system import system

    def snapshot(engine, date):
        return {
            p.name: p(date)
            for p in engine.parameters.get_descendants()
            if isinstance(p, Parameter)
        }

    january = snapshot(system, "2026-01-01")
    december = snapshot(system, "2026-12-31")
    engine = december_system()
    assert engine is december_system()
    assert snapshot(system, "2026-01-01") == january
    assert snapshot(system, "2026-12-31") == december
    changed = {}
    for name, value in december.items():
        if value != january[name]:
            area, _, path = name.removeprefix("gov.").partition(".")
            changed.setdefault(area, set()).add(path)
    assert {
        "school_meals.state_covers_reduced_price_copay.SD",
        "school_meals.state_covers_reduced_price_copay.NE",
        "school_meals.state_universal_free_breakfast.CT",
        "school_meals.state_universal_free_breakfast.SC",
        "school_meals.state_free_income_limit.HI",
    } <= changed["usda"]
    prefix = "medicaid.eligibility.categories."
    assert {
        prefix + "senior_or_disabled.assets.limit.individual.MO",
        prefix + "medically_needy.limit.income.individual.CT",
        prefix + "pregnant.postpartum_coverage.WI",
    } <= changed["hhs"]
    for date in ("2026-01-01", "2026-07-01"):
        assert snapshot(engine, date) == snapshot(published_system(), "2026-12-01")
    for date in ("2025-12-31", "2027-01-01"):
        assert snapshot(engine, date) == snapshot(published_system(), date)


@pytest.fixture(autouse=True)
def places(monkeypatch):
    for state, location in {
        "SD": ("46099", "59020", "57104"),
        "NE": ("31055", "37000", "68102"),
        "CT": ("09003", "37000", "06103"),
        "SC": ("45079", "16000", "29201"),
        "HI": ("15003", "71550", "96813"),
        "MO": ("29095", "38000", "64106"),
        "IL": ("17031", "14000", "60601"),
    }.items():
        monkeypatch.setitem(PLACES, state, location)


def december_answers(h):
    data = situation(h, engine_inputs(h), december_system().variables)
    return eligibility(h, NAMES, data)


@pytest.mark.parametrize(
    "state,wages",
    [("SD", 35000), ("NE", 37000), ("CT", 90000), ("SC", 90000), ("HI", 65000)],
)
def test_school_meals(state, wages):
    h = whole(
        state,
        RENT | POWER,
        dict(age=37, employment_income=wages, pre_subsidy_rent=9000, **JOB),
        dict(relation="child", age=8, schooling=SCHOOL),
        **PARENT,
    )
    found = december_answers(h)
    assert found["free_school_meals"] == 1
    assert found["reduced_price_school_meals"] == 0


def test_school_meals_of_a_family_whose_snap_starts_in_october():
    """Illinois's limit is 165% of the guideline: $2,908 a month for two people
    until September, $2,976 from October. Without SNAP, the meals are reduced."""
    assert 21150 * 1.65 < 35280 < 21640 * 1.65 < 21640 * 1.85
    h = whole(
        "IL",
        RENT | POWER,
        dict(age=34, is_female=True, employment_income=35280, pre_subsidy_rent=14400)
        | JOB,
        dict(relation="child", age=8, schooling=SCHOOL),
        **PARENT,
    )
    found = december_answers(h)
    assert found["free_school_meals"] == 1
    assert found["reduced_price_school_meals"] == 0


def test_a_mother_with_chip():
    """In Colorado, up to 265% of the guideline for a year after a birth."""
    assert 21640 * 2 < 50000 < 21640 * 2.65
    h = whole(
        "CO",
        RENT | POWER,
        dict(age=29, is_female=True, employment_income=50000, pre_subsidy_rent=14400)
        | JOB,
        dict(relation="child", age=0),
        **PARENT,
    )
    found = key(h, NAMES)
    assert found["maya_chip"] == found["june_chip"] == 1
    assert found["maya_medicaid"] == 0


@pytest.mark.parametrize(
    "state,income,savings,premium,care",
    [("MO", 11500, 6150, 0, 0), ("CT", 24000, 0, 2434.80, 11200)],
)
def test_medicaid_at_seventy(state, income, savings, premium, care):
    h = whole(
        state,
        RENT | POWER,
        dict(
            age=70,
            social_security_retirement=income,
            bank_account_assets=savings,
            medicare_part_b_premium=premium,
            other_medical_expenses=care,
            pre_subsidy_rent=6000,
        ),
    )
    assert december_answers(h)["maya_medicaid"] == 1


def test_medicaid_that_changes():
    """Missouri raises the limit for savings in July."""
    h = whole(
        "MO",
        RENT | POWER,
        dict(age=70, social_security_retirement=11500, bank_account_assets=6150)
        # A higher rent would bring a tax credit that keeps the home out.
        | dict(medicare_part_b_premium=0, pre_subsidy_rent=2),
    )
    with pytest.raises(Changes, match="maya_medicaid"):
        key(h, NAMES)


@pytest.mark.parametrize("make", HOMES)
def test_annual_amounts(make):
    from policyengine_us import Simulation

    h = make()
    system = published_system()
    ordinary = Simulation(
        situation=situation(h, engine_inputs(h), system.variables),
        tax_benefit_system=system,
    )
    expected = values(h, NAMES, ordinary, "money")
    found = key(h, NAMES, strict=False)
    assert {name: found[name] for name in expected} == expected


def test_published_parameters():
    from policyengine_core.parameters import Parameter
    from policyengine_us.system import system

    def amounts(engine, date):
        gov = engine.parameters(date).gov
        utility = gov.usda.snap.income.deductions.utility.standard.main
        base = gov.states.mi.tax.income.credits.home_heating.standard.base
        return utility.GA, utility.VA, base.amounts[0]

    projected = amounts(system, "2026-10-01")
    published = published_system()
    assert published is published_system()
    assert amounts(system, "2026-10-01") == projected
    stated = (405, 375, 604)
    assert all(a != b for a, b in zip(projected, stated, strict=True))
    assert amounts(system, "2025-12-31") == stated
    for date in ("2026-01-01", "2026-10-01", "2026-12-31"):
        assert amounts(published, date) == stated

    def federal(engine, date):
        gov = engine.parameters(date).gov
        return (
            gov.irs.payroll.social_security.cap,
            gov.hhs.fpg.first_person.CONTIGUOUS_US,
            gov.usda.snap.max_allotment.main.CONTIGUOUS_US["1"],
        )

    for date, maximum in (("2026-09-30", 298), ("2026-10-01", 306)):
        expected = (184_500, 15_960, maximum)
        assert federal(published, date) == federal(system, date) == expected

    def brackets(engine):
        return {
            p.name: p("2026-01-01")
            for p in engine.parameters.gov.irs.income.bracket.get_descendants()
            if isinstance(p, Parameter)
        }

    assert brackets(published) == brackets(system)


def test_published_snap(monkeypatch):
    from policyengine_us import Simulation
    from policyengine_us.system import system

    monkeypatch.setitem(PLACES, "GA", ("13121", "04000", "30303"))
    for wages in (18_000, 60_000):
        h = whole(
            "GA",
            RENT | POWER,
            dict(age=36, is_female=True, employment_income=wages, pre_subsidy_rent=8400)
            | dict(weekly_hours_worked=24, weeks_worked=52),
        )
        data = situation(h, engine_inputs(h), system.variables)
        ordinary = values(h, NAMES, Simulation(situation=data))
        found = key(h, NAMES, strict=False)
        if wages == 18_000:
            # Georgia's utility amount from October is only projected.
            with pytest.raises(Projected, match="^snap [0-9.]+ or [0-9.]+$"):
                key(h, NAMES)
            # After the earnings and standard deductions, subtract shelter
            # above half of income. Round 30% of net income up to a dollar.
            # October net is 983 - (700 + utility - 491.50).
            assert ordinary["snap"] == 9 * 183 + 3 * (306 - 107)
            assert found["snap"] == 9 * 183 + 3 * (306 - 111)
        else:
            assert found == ordinary
