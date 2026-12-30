"""December eligibility and ordinary annual amounts for invented homes."""

import pytest

from policybench.answers_v2 import Changes, eligibility, key, values
from policybench.engine_situation_v2 import december_system, situation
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
        assert snapshot(engine, date) == snapshot(system, "2026-12-01")
    for date in ("2025-12-31", "2027-01-01"):
        assert snapshot(engine, date) == snapshot(system, date)


@pytest.fixture(autouse=True)
def places(monkeypatch):
    for state, location in {
        "SD": ("46099", "59020", "57104"),
        "NE": ("31055", "37000", "68102"),
        "CT": ("09003", "37000", "06103"),
        "SC": ("45079", "16000", "29201"),
        "HI": ("15003", "71550", "96813"),
        "MO": ("29095", "38000", "64106"),
    }.items():
        monkeypatch.setitem(PLACES, state, location)


def december_answers(h):
    data = situation(h, engine_inputs(h), december_system().variables)
    return eligibility(h, NAMES, data)


@pytest.mark.parametrize(
    "state,wages",
    [("SD", 35000), ("NE", 35000), ("CT", 90000), ("SC", 90000), ("HI", 65000)],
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
        | dict(medicare_part_b_premium=0, pre_subsidy_rent=6000),
    )
    with pytest.raises(Changes, match="maya_medicaid"):
        key(h, NAMES)


@pytest.mark.parametrize("make", HOMES)
def test_annual_amounts(make):
    from policyengine_us import Simulation
    from policyengine_us.system import system

    h = make()
    ordinary = Simulation(situation=situation(h, engine_inputs(h), system.variables))
    expected = values(h, NAMES, ordinary, "money")
    found = key(h, NAMES)
    assert {name: found[name] for name in expected} == expected
