"""Inputs of single states that the question settles, and homes where it doesn't.

Without its entry each of these would keep a home out, so an entry never stands for an
input that couldn't change an answer. All homes are invented.
"""

import pytest

from policybench import gate_v2, household_facts_v2, question_v2
from policybench.spending_facts_v2 import PROPERTY
from tests.test_question_v2 import JOB, PLACES, POWER, RENT, SCHOOL, whole

LAND, _ = PROPERTY
NAMES = {"a": "Maya", "b": "June", "c": "Ruth", "d": "Owen"}
# The county, the place and the ZIP code of one city.
CITIES = {
    row[:2]: tuple(row[3:].split())
    for row in """
AK 02020 03000 99501
AL 01073 07000 35203
CA 06067 64000 95814
CT 09003 37000 06103
DC 11001 50000 20001
DE 10001 21200 19901
HI 15003 71550 96813
IA 19153 21000 50309
ID 16001 08830 83702
IL 17167 72000 62701
IN 18097 36003 46204
KY 21111 48006 40202
MA 25025 07000 02108
MD 24510 04000 21201
ME 23005 60545 04101
MT 30111 06550 59101
NC 37183 55000 27601
ND 38017 25700 58102
NE 31055 37000 68102
NH 33011 45140 03101
NJ 34013 51000 07102
NM 35001 02000 87102
NY 36001 01000 12207
OH 39049 18000 43215
OK 40109 55000 73102
PA 42043 32800 17101
RI 44007 59000 02903
VA 51760 67000 23219
VT 50007 10675 05401
WI 55025 48000 53703
WV 54039 14600 25301
WY 56021 13900 82001
""".strip().splitlines()
}
HOME = "Everybody named here lives in the home for all of 2026"
CITIZENS = "Everybody is a citizen of the United States"
YEARS = "nothing from an earlier year changes the taxes for 2026"
UNWRITTEN = "What isn't written isn't the case"
NO_HELP = "nobody helps to pay for it"


@pytest.fixture(autouse=True)
def places(monkeypatch):
    for state, place in CITIES.items():
        monkeypatch.setitem(PLACES, state, place)


def worker(state, **shared):
    pay = dict(employment_income=40000) | JOB
    return whole(
        state, RENT | POWER | shared, dict(age=32, pre_subsidy_rent=12000) | pay
    )


def family(state, savings=300, **shared):
    """A mother without pay, so that cash aid is near."""
    return whole(
        state,
        RENT | POWER | shared,
        dict(
            age=30, is_female=True, pre_subsidy_rent=7200, bank_account_assets=savings
        ),
        dict(age=4, relation="child"),
        dict(age=8, relation="child", schooling=SCHOOL),
        parent_of=(("a", "b"), ("a", "c")),
        dependent_of=(("b", "a"), ("c", "a")),
    )


def one_child(state):
    """A mother without pay and her only child."""
    return whole(
        state,
        RENT | POWER,
        dict(age=34, is_female=True, pre_subsidy_rent=6000, bank_account_assets=200),
        dict(age=8, relation="child", schooling=SCHOOL),
        parent_of=(("a", "b"),),
        dependent_of=(("b", "a"),),
    )


def older(state):
    """Owners with pensions, a gain and a loss."""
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


def partner(state):
    """Somebody who has a share of a partnership and doesn't work there."""
    return whole(
        state,
        RENT | POWER,
        dict(age=35, pre_subsidy_rent=11000, bank_account_assets=2000)
        | dict(employment_income=9000, weekly_hours_worked=10, weeks_worked=52)
        | dict(partnership_income=6000, partnership_activity="printing"),
    )


def mother_with_pay(state):
    """A mother with a job and a son of 14."""
    pay = dict(employment_income=40000, is_female=True) | JOB
    return whole(
        state,
        RENT | POWER,
        dict(age=38, pre_subsidy_rent=12000, bank_account_assets=900) | pay,
        dict(age=14, relation="child", schooling="public high school"),
        parent_of=(("a", "b"),),
        dependent_of=(("b", "a"),),
    )


def gainer(state):
    """Somebody who sold shares."""
    money = dict(employment_income=40000, long_term_capital_gains=14000) | JOB
    return whole(
        state,
        RENT | POWER,
        dict(age=40, pre_subsidy_rent=12000, stock_assets=50000) | money,
    )


def saver(state):
    """Somebody who lives on interest."""
    money = dict(taxable_interest_income=30000, bank_account_assets=700000)
    return whole(state, RENT | POWER, dict(age=40, pre_subsidy_rent=12000) | money)


def named(h):
    return {p: NAMES[p] for p in h.people}


def found(h):
    return {m.trial.name for m in gate_v2.unsaid(h, named(h))}


def without(monkeypatch, *names):
    """The gate as if it had no entry for these inputs."""
    settled = gate_v2.covered
    monkeypatch.setattr(
        gate_v2, "covered", lambda h, name: name not in names and settled(h, name)
    )
    for name in names:
        monkeypatch.delitem(gate_v2.UNTRIED, name, raising=False)


DATES = (
    "mt_tanf_immigration_screen_date",
    "mt_tanf_qualified_status_date",
    "mt_tanf_us_entry_date",
)
OK_EITC = "ok_gross_income_federal_eitc_received", "ok_gross_income_state_eitc_received"


@pytest.mark.parametrize(
    "make, state, names, words",
    [
        (
            worker,
            "DE",
            ("de_wilmington_nonresident_earnings",),
            "in the same city, town or rural area as the home",
        ),
        (worker, "HI", ("hi_required_to_itemize",), CITIZENS),
        (
            worker,
            "ME",
            ("me_affordability_payment_subtraction_reported",),
            "any other benefit that is neither listed above nor asked about below",
        ),
        (worker, "MT", DATES, CITIZENS),
        (worker, "RI", ("ri_pregnancy_end_date",), UNWRITTEN),
        (one_child, "RI", ("ri_works_is_case_head",), UNWRITTEN),
        (saver, "VA", ("state_or_federal_salary",), UNWRITTEN),
        (saver, "VT", ("csrs_retirement_pay",), UNWRITTEN),
        (family, "IA", ("ia_fip_reported_caretaker_role",), HOME),
        (
            family,
            "IA",
            ("ia_fip_receives_state_supplementary_assistance",),
            UNWRITTEN,
        ),
        (family, "MA", ("boarder_income", "roomer_income"), UNWRITTEN),
        (family, "MD", ("md_tca_child_support_noncooperation",), UNWRITTEN),
        (
            gainer,
            "NM",
            ("nm_business_sale_net_capital_gain",),
            "What was sold was shares",
        ),
        (family, "OK", ("self_employment_income_last_year",), YEARS),
        (family, "RI", ("ri_works_is_excluded_from_assistance_unit",), UNWRITTEN),
        (
            mother_with_pay,
            "WI",
            ("wi_school_property_tax_credit_marital_status",),
            "Maya has never married.",
        ),
        (family, "WV", ("wv_works_countable_real_estate_equity",), UNWRITTEN),
        (family, "WY", ("wy_power_reported_cash_assets",), "worth the same all year"),
        (older, "OK", OK_EITC, YEARS),
        (partner, "CA", ("eitc_passive_income_also_in_earned_income",), UNWRITTEN),
    ],
)
def test_entries_that_the_question_gives(monkeypatch, make, state, names, words):
    h = make(state)
    assert words in question_v2.text(h, named(h))
    assert found(h) == set()
    without(monkeypatch, *names)
    assert found(h) == set(names)


@pytest.mark.parametrize(
    "make, state, name, words",
    [
        (
            older,
            "ME",
            "schedule_d_capital_gain_distributions",
            "What was sold was shares",
        ),
        (worker, "ID", "property_sales_net_capital_gain", UNWRITTEN),
        (
            worker,
            "VT",
            "long_term_capital_gains_on_assets_eligible_for_vt_exclusion",
            UNWRITTEN,
        ),
        (worker, "RI", "ri_section_179_expense_add_back", UNWRITTEN),
    ],
)
def test_inputs_that_the_record_sets(monkeypatch, make, state, name, words):
    h = make(state)
    assert words in question_v2.text(h, named(h))
    assert found(h) == set()
    inputs = household_facts_v2.engine_inputs

    def incomplete(h):
        return {k: v for k, v in inputs(h).items() if k[2] != name}

    monkeypatch.setattr(household_facts_v2, "engine_inputs", incomplete)
    assert found(h) == {name}


@pytest.mark.parametrize(
    "state, words",
    [
        ("DE", "nobody got any benefit that is asked about below before 2026"),
        ("HI", YEARS),
        ("NY", "nobody got any benefit that is asked about below before 2026"),
    ],
)
def test_what_a_state_asks_about_the_year_before(monkeypatch, state, words):
    h = older(state)
    assert words in question_v2.text(h, named(h))
    assert found(h) == set()
    without(monkeypatch, *gate_v2.YEAR_BEFORE)
    assert found(h)


def test_a_status_that_opens_other_questions(monkeypatch):
    """A court's supervision would count for care that nobody here pays for."""
    h = mother_with_pay("VT")
    assert UNWRITTEN in question_v2.text(h, named(h))
    assert found(h) == set()
    without(monkeypatch, "is_under_court_supervision")
    assert found(h)


def test_the_year_before_only_beside_the_year(monkeypatch):
    """What the record itself leaves out is still found."""
    h, inputs = worker("DE"), household_facts_v2.engine_inputs
    assert all(gate_v2.covered(h, name) for name in gate_v2.YEAR_BEFORE)

    def incomplete(h):
        return {k: v for k, v in inputs(h).items() if k[2] != "receives_tanf"}

    monkeypatch.setattr(household_facts_v2, "engine_inputs", incomplete)
    assert "receives_tanf" in found(h)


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
        (family, "WV", {LAND: 60000}, "wv_works_countable_real_estate_equity"),
        (family, "WY", {LAND: 60000}, "wy_power_nonexempt_parcel_equities"),
        # Nor whether the state counts all that the accounts hold.
        (family, "WY", dict(savings=5100), "wy_power_reported_cash_assets"),
    ],
)
def test_what_the_question_leaves_open(make, state, shared, name):
    assert name in found(make(state, **shared))
