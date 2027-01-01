"""Inputs of single states that the question settles, and homes where it doesn't.

Without its entry each of these would keep a home out, so an entry never hides an input
that couldn't change an answer. All homes are invented.
"""

import pytest

from policybench import engine_situation_v2, gate_v2, household_facts_v2, question_v2
from policybench.spending_facts_v2 import PROPERTY
from tests.test_question_v2 import JOB, PARENT, PLACES, POWER, RENT, whole

LAND, _ = PROPERTY
NAMES = {"a": "Maya", "b": "June"}
CITIES = {
    "DE": ("10001", "21200", "19901"),
    "HI": ("15003", "71550", "96813"),
    "ME": ("23005", "60545", "04101"),
    "MT": ("30111", "06550", "59101"),
    "NY": ("36001", "01000", "12207"),
    "RI": ("44007", "59000", "02903"),
    "WY": ("56021", "13900", "82001"),
}
HOME = "Everybody named here lives in the home for all of 2026"
CITIZENS = "Everybody is a citizen of the United States"


@pytest.fixture(autouse=True)
def places(monkeypatch):
    for state, place in CITIES.items():
        monkeypatch.setitem(PLACES, state, place)


def worker(state, **shared):
    pay = dict(employment_income=40000) | JOB
    return whole(
        state, RENT | POWER | shared, dict(age=32, pre_subsidy_rent=12000) | pay
    )


def family(state, **shared):
    """A mother without pay, so that cash aid is near."""
    mother = dict(
        age=30, is_female=True, pre_subsidy_rent=7200, bank_account_assets=300
    )
    child = dict(age=4, relation="child")
    return whole(state, RENT | POWER | shared, mother, child, **PARENT)


def disabled(state):
    flags = "is_disabled", "meets_ssi_disability_criteria"
    flags = dict.fromkeys((*flags, "is_permanently_and_totally_disabled"), True)
    facts = dict(age=45, pre_subsidy_rent=4800, bank_account_assets=300)
    return whole(state, RENT | POWER, facts | flags)


def older(state):
    """Owners with a gain and a loss."""
    both = dict(marital_history="married", medicare_part_b_premium=2435)
    return whole(
        state,
        dict(tenure="OWNED_OUTRIGHT", heating_type="NATURAL_GAS", gas_expense=900)
        | dict(pre_subsidy_electricity_expense=1100),
        both
        | dict(age=72, social_security_retirement=16000)
        | dict(taxable_private_pension_income=6000, stock_assets=30000)
        | dict(long_term_capital_gains=3000, short_term_capital_gains=-800)
        | dict(primary_residence_value=180000, real_estate_taxes=3400),
        both | dict(age=69, relation="spouse", social_security_retirement=9000),
        married_to=(("a", "b"),),
    )


def named(h):
    return {p: NAMES[p] for p in h.people}


def found(h):
    return {m.trial.name for m in gate_v2.unsaid(h, named(h))}


@pytest.mark.parametrize(
    "make, state, name, words",
    [
        (
            worker,
            "DE",
            "de_wilmington_nonresident_earnings",
            "in the same city, town or rural area as the home",
        ),
        (worker, "HI", "hi_required_to_itemize", CITIZENS),
        (
            worker,
            "ME",
            "me_affordability_payment_subtraction_reported",
            "any other benefit that is neither listed above nor asked about below",
        ),
        (disabled, "ME", "me_ssp_living_arrangement", HOME),
        (worker, "MT", "mt_tanf_immigration_screen_date", CITIZENS),
        (worker, "MT", "mt_tanf_qualified_status_date", CITIZENS),
        (worker, "MT", "mt_tanf_us_entry_date", CITIZENS),
        (worker, "RI", "ri_pregnancy_end_date", "What isn't written isn't the case"),
        (family, "WY", "wy_power_reported_cash_assets", "worth the same all year"),
    ],
)
def test_an_entry_that_the_question_gives(monkeypatch, make, state, name, words):
    h = make(state)
    assert words in question_v2.text(h, named(h))
    assert found(h) == set()
    for register in (gate_v2.COVERED, gate_v2.UNTRIED):
        if name in register:
            monkeypatch.delitem(register, name)
    assert found(h) == {name}


@pytest.mark.parametrize(
    "make, state, name, words",
    [
        (
            older,
            "ME",
            "schedule_d_capital_gain_distributions",
            "What was sold was shares",
        ),
        (
            worker,
            "RI",
            "ri_section_179_expense_add_back",
            "What isn't written isn't the case",
        ),
    ],
)
def test_an_input_that_the_record_sets(monkeypatch, make, state, name, words):
    h = make(state)
    assert words in question_v2.text(h, named(h))
    assert found(h) == set()
    inputs = household_facts_v2.engine_inputs

    def incomplete(h):
        return {k: v for k, v in inputs(h).items() if k[2] != name}

    monkeypatch.setattr(household_facts_v2, "engine_inputs", incomplete)
    assert found(h) == {name}


@pytest.mark.parametrize("state", ["DE", "NY"])
def test_cash_aid_in_the_year_before(monkeypatch, state):
    """These states ask about the last months, and the question says: none."""
    h = older(state)
    words = "nobody got any benefit that is asked about below before 2026"
    assert words in question_v2.text(h, named(h))
    assert found(h) == set()
    monkeypatch.setattr(engine_situation_v2, "EARLIER", ())
    assert found(h)


@pytest.mark.parametrize(
    "make, state, shared, name",
    [
        # Nobody says how much of the rent pays for heat and power.
        (
            worker,
            "ME",
            dict(utilities_in_rent=True, pre_subsidy_electricity_expense=0),
            "me_property_tax_fairness_credit_utilities_in_rent_amount",
        ),
        # Nor which part of other land the state wouldn't count.
        (family, "WY", {LAND: 60000}, "wy_power_nonexempt_parcel_equities"),
    ],
)
def test_what_the_question_leaves_open(make, state, shared, name):
    assert name in found(make(state, **shared))
