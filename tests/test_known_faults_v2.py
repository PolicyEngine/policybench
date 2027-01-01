"""Compare the pinned engine with the v2 rules on invented, checked homes."""

import re
import subprocess
import sys
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from policybench import known_faults_v2
from policybench.answers_v2 import KnownFault, key
from policybench.engine_situation_v2 import published_system, situation
from policybench.household_facts_v2 import engine_inputs
from policybench.known_faults_v2 import FAULTS, found
from tests.test_question_v2 import (
    JOB,
    NAMES,
    PARENT,
    PLACES,
    POWER,
    RENT,
    SCHOOL,
    parent_and_child,
    whole,
)

PUPIL = dict(age=8, relation="child", schooling=SCHOOL)
PRIVATE = PUPIL | dict(schooling="private elementary or middle school")


@pytest.fixture(autouse=True)
def places(monkeypatch):
    for state, place in {
        "OK": ("40109", "55000", "73102"),
        "OR": ("41051", "59000", "97205"),
        "ND": ("38017", "25700", "58102"),
        "NE": ("31055", "37000", "68102"),
        "GA": ("13121", "04000", "30303"),
        "TN": ("47157", "48000", "38103"),
        "AR": ("05119", "41000", "72201"),
        "SD": ("46099", "59020", "57104"),
        "CA": ("06037", "44000", "90012"),
        "DC": ("11001", "50000", "20001"),
        "HI": ("15003", "71550", "96813"),
        "IL": ("17031", "14000", "60601"),
        "ME": ("23005", "60545", "04101"),
        "MI": ("26163", "22000", "48201"),
        "AL": ("01073", "07000", "35203"),
        "IN": ("18097", "36003", "46204"),
        "LA": ("22071", "55000", "70112"),
        "VT": ("50007", "10675", "05401"),
        "NH": ("33013", "14200", "03301"),
        "OH": ("39049", "18000", "43215"),
        "WI": ("55025", "48000", "53703"),
        "MO": ("29019", "15670", "65201"),
    }.items():
        monkeypatch.setitem(PLACES, state, place)


def renter(state, wages, *children, included=False, paid=0, **facts):
    adult = dict(age=35, pre_subsidy_rent=7200) | facts
    if wages:
        adult.update(employment_income=wages, **JOB)
    ids = "bc"[: len(children)]
    return whole(
        state,
        RENT
        | (dict(utilities_in_rent=True) if included else POWER)
        | dict(state_withheld_income_tax=paid),
        adult,
        *children,
        parent_of=tuple(("a", p) for p in ids),
        dependent_of=tuple((p, "a") for p in ids),
    )


def simulated(h):
    from policyengine_us import Simulation

    system = published_system()
    data = situation(h, engine_inputs(h), system.variables)
    return Simulation(situation=data, tax_benefit_system=system)


def checked(h, *faults):
    sim = simulated(h)
    assert found(h, sim) == list(faults)
    return sim


def test_ok_stc():
    h = renter("OK", 0, PUPIL)
    # A family with cash aid doesn't get the credit.
    sim = checked(h, "ok_stc", "tanf_recipient")
    assert sim.calculate("tanf", 2026)[0] == 2700.0000
    assert sim.calculate("ok_stc", 2026)[0] == 2 * 40.0000
    assert 40.0000 * 2 * (sim.calculate("tanf", 2026)[0] == 0) == 0.0000
    with pytest.raises(KnownFault, match="ok_stc"):
        key(h, NAMES)
    checked(renter("OK", 40000, PUPIL))


def test_oregon():
    sim = checked(renter("OR", 40000), "or_federal_tax_liability_subtraction")
    credit = sim.calculate("assigned_aca_ptc", 2026)[0]
    federal = 12400 * 0.10 + (40000 - 16100 - 12400) * 0.12
    assert federal == 2620.0000  # No Marketplace policy on the real return.
    assert sim.calculate("income_tax_before_refundable_credits", 2026)[0] == federal
    subtraction = sim.calculate("or_federal_tax_liability_subtraction", 2026)[0]
    assert subtraction == pytest.approx(federal - credit, abs=0.001)
    assert credit > 0
    checked(renter("OR", 100000))


def test_nd_renters_refund():
    facts = dict(
        age=70,
        pre_subsidy_rent=6000,
        social_security_retirement=24000,
        medicare_part_b_premium=0,
    )
    sim = checked(renter("ND", 0, included=True, **facts), "nd_renters_refund")
    assert sim.calculate("nd_renters_refund", 2026)[0] == 6000 * 0.20 - 24000 * 0.04
    # One possible split of the same bill, with $50 per month for power.
    assert (6000 - 12 * 50) * 0.20 - 24000 * 0.04 == 120.0000
    # Water and garbage can be in any rent.
    checked(renter("ND", 0, **facts), "nd_renters_refund")


def test_ne_refundable_ctc():
    first = dict(age=3, relation="child", pre_subsidy_childcare_expenses=2400)
    second = dict(age=2, relation="child")
    sim = checked(renter("NE", 60000, first, second), "ne_refundable_ctc")
    assert sim.calculate("ne_refundable_ctc", 2026)[0] == 2 * 2000.0000
    paid = sum(c.get("pre_subsidy_childcare_expenses", 0) > 0 for c in (first, second))
    assert paid * 2000 == 2000.0000
    # The state stops at a total for the year, also for children who are all in care.
    checked(renter("NE", 60000, first, first | dict(age=2)), "ne_refundable_ctc")
    checked(renter("NE", 60000, PUPIL))


def test_private_school_meals():
    sim = checked(renter("CO", 80000, PRIVATE), "private_school_meals")
    assert sim.calculate("free_school_meals", 2026)[0] > 0
    assert sim.calculate("school_meal_countable_income", 2026)[0] > 21640 * 1.85
    # A public sibling preserves the yes, unless a reduced-price yes is lost.
    checked(renter("CO", 80000, PRIVATE, PUPIL))
    checked(renter("CO", 20000, PRIVATE))
    checked(parent_and_child())
    # The District's free breakfast takes in private schools that join.
    sim = checked(renter("DC", 80000, PRIVATE))
    assert sim.calculate("free_school_meals", 2026)[0] > 0
    # So does Michigan's law, and Maine's only some.
    checked(renter("MI", 80000, PRIVATE))
    checked(renter("ME", 80000, PRIVATE), "private_school_meals")


@pytest.mark.parametrize("state", ["GA", "NH", "OH", "TX"])
def test_private_schools_that_the_law_may_leave_out(state):
    """Ohio's law names chartered schools only (R.C. 3313.819). The budgets of Georgia
    and Texas and New Hampshire's RSA 189:11-a don't say whether they mean private
    ones."""
    # Reduced without the state's program, and too much for food benefits, which
    # would make the meals free.
    assert 27320 * 1.30 < 50000 <= 27320 * 1.85
    sim = checked(renter(state, 50000, PRIVATE, PRIVATE), "private_school_meals")
    assert sim.calculate("free_school_meals", 2026)[0] > 0
    assert sim.calculate("snap", 2026)[0] == 0
    checked(renter(state, 50000, PUPIL, PUPIL))


def test_december_copay():
    from tests.test_december_v2 import december_answers

    h = renter("SD", 35000, PRIVATE)
    checked(h, "private_school_meals")
    answers = december_answers(h)
    assert answers["free_school_meals"] and not answers["reduced_price_school_meals"]
    assert 21640 * 1.30 < 35000 <= 21640 * 1.85  # Reduced only for private pupils.
    checked(renter("SD", 35000, PUPIL))


def test_ga_pathways():
    sim = checked(renter("GA", 14000), "ga_pathways")
    assert not sim.calculate("is_medicaid_eligible", 2026)[0]
    assert 14000 <= 15960 and JOB["weekly_hours_worked"] * 52 / 12 >= 80
    checked(renter("GA", 25000))


def test_tn_tenncare():
    sim = checked(renter("TN", 38000, PUPIL), "tn_tenncare")
    assert sim.calculate("is_medicaid_eligible", 2026)[1]
    assert 21640 * (1.33 + 0.05) < 38000 <= 21640 * 2.16
    checked(renter("TN", 24000, PUPIL))


@pytest.mark.parametrize("wages,faults", [(31000, []), (33000, ["tn_tenncare"])])
def test_tn_tenncare_before_school(wages, faults):
    # Medicaid.gov has 142% for ages 1 to 5.
    assert 31000 < 21640 * (1.42 + 0.05) < 33000
    checked(renter("TN", wages, dict(age=3, relation="child")), *faults)


LOCAL, FUNDS = "local_income_tax_deduction", "state_fund_deduction"
OREGON, PREMIUMS = "or_federal_tax_liability_subtraction", "marketplace_premiums"
NEW_YORK = ("36061", "51000", "10025")


@pytest.mark.parametrize(
    "state, wages, paid, gifts, faults",
    [
        ("CO", 90000, 3500, 30000, [LOCAL, FUNDS]),
        ("CO", 90000, 3500, 0, []),
        ("TX", 90000, 0, 30000, []),
        # Detroit's tax makes this home itemize.
        ("MI", 90000, 3600, 12500, [LOCAL]),
        ("MI", 90000, 3600, 0, []),
        # Oregon's own deductions count without a federal election, and so do Alabama's.
        ("OR", 260000, 9000, 5000, [LOCAL]),
        ("OR", 60000, 4000, 0, []),
        # Both ends of the range give $3,910 there, and between them it is less.
        ("OR", 131000, 9000, 3550, [LOCAL]),
        ("AL", 60000, 2000, 0, [LOCAL]),
        ("AL", 20000, 500, 0, []),
        # The engine has the county's tax, but the text doesn't say what was paid.
        ("IN", 90000, 2600, 14000, [LOCAL]),
        ("IN", 90000, 2600, 0, []),
        # Los Angeles has no income tax, and the state has its disability insurance.
        ("CA", 150000, 9000, 9000, [FUNDS]),
        ("CA", 150000, 9000, 0, []),
    ],
)
def test_taxes_that_can_be_deducted(state, wages, paid, gifts, faults):
    checked(renter(state, wages, paid=paid, charitable_cash_donations=gifts), *faults)


def test_a_loss_leaves_the_citys_tax():
    """Detroit taxes the pay of somebody who also lost money on investments."""
    lost = dict(long_term_capital_gains=-90000, charitable_cash_donations=12500)
    checked(renter("MI", 90000, paid=3600, **lost), LOCAL)


def test_new_york_citys_refundable_credit(monkeypatch):
    """No city tax is due, and its credit for school taxes still lowers the federal
    deduction."""
    monkeypatch.setitem(PLACES, "NY", NEW_YORK)
    own = dict(tenure="OWNED_WITH_MORTGAGE", heating_type="ELECTRICITY")
    loan = dict(mortgage_payments=36000, first_home_mortgage_balance=500000)
    loan |= dict(first_home_mortgage_origination_year=2020)
    person = dict(age=70, marital_history="married", social_security_retirement=40000)
    person |= dict(taxable_private_pension_income=20000)
    person |= dict(medicare_part_b_premium=2434.80)
    h = whole(
        "NY",
        own | loan | POWER | dict(state_withheld_income_tax=4000),
        person
        | dict(primary_residence_value=900000, real_estate_taxes=9000)
        | dict(home_mortgage_interest=28000),
        person | dict(relation="spouse"),
        married_to=(("a", "b"),),
    )
    sim = checked(h, LOCAL)
    due = sim.calculate("local_income_tax_before_refundable_credits", 2026)[0]
    assert due == 0 > sim.calculate("local_income_tax", 2026)[0]


def test_new_yorks_limit_on_deductions(monkeypatch):
    monkeypatch.setitem(PLACES, "NY", NEW_YORK)
    gifts = dict(charitable_cash_donations=30000)
    checked(renter("NY", 600000, paid=40000, **gifts), LOCAL, FUNDS)


def test_a_deduction_of_premiums_without_a_floor(monkeypatch):
    """Idaho deducts them all, and here the credit pays them all."""
    monkeypatch.setitem(PLACES, "ID", ("16001", "08830", "83702"))
    sim = checked(renter("ID", 36000, **plan(2400)), PREMIUMS)
    assert sim.calculate("assigned_aca_ptc", 2026)[0] > 2400
    checked(renter("ID", 36000))
    # Somebody on Medicare can pay for a spouse's plan.
    part_b = dict(medicare_part_b_premium=2434.80, marital_history="married")
    holder = dict(age=68, employment_income=60000, pre_subsidy_rent=12000) | JOB
    spouse = dict(age=60, relation="spouse", marital_history="married")
    spouse |= dict(coverage="member", plan_holder="a")
    links = dict(married_to=(("a", "b"),))
    holder |= part_b | plan(9000)
    checked(whole("ID", RENT | POWER, holder, spouse, **links), PREMIUMS)


def test_a_plan_for_two_returns(monkeypatch):
    mother = dict(age=50, employment_income=90000, pre_subsidy_rent=12000) | JOB
    son = dict(age=24, relation="child", employment_income=30000) | JOB
    son |= dict(coverage="member", plan_holder="a")
    parents = dict(parent_of=(("a", "b"),))
    h = whole("TX", RENT | POWER, mother | plan(9000), son, **parents)
    checked(h, PREMIUMS)
    # Idaho deducts all of any plan. What she pays for him is part of that.
    monkeypatch.setitem(PLACES, "ID", ("16001", "08830", "83702"))
    bought = plan(9000) | dict(coverage="direct")
    checked(whole("ID", RENT | POWER, mother | bought, son, **parents), "shared_plan")
    alone = son | dict(coverage="none")
    del alone["plan_holder"]
    checked(whole("ID", RENT | POWER, mother | bought, alone, **parents))
    # New Jersey taxes the pay that goes into a job's plan, and deducts the premium.
    monkeypatch.setitem(PLACES, "NJ", ("34013", "51000", "07102"))
    job = dict(coverage="job", employer_sponsored_insurance_premiums=6000)
    job |= dict(pre_tax_health_insurance_premiums=9000)
    faults = "shared_plan", "shared_rent"
    checked(whole("NJ", RENT | POWER, mother | job, son, **parents), *faults)
    checked(whole("TX", RENT | POWER, mother | job, son, **parents))


@pytest.mark.parametrize("disability", [True, False])
def test_a_plan_for_somebody_with_a_disability(monkeypatch, disability):
    """New York's Medicaid takes off what a disabled person pays for insurance, also
    where nobody gets a benefit that SNAP looks at."""
    monkeypatch.setitem(PLACES, "NY", ("36083", "75484", "12180"))
    mother = dict(age=50, employment_income=90000, pre_subsidy_rent=12000) | JOB
    mother |= dict(coverage="direct", health_insurance_premiums=6000)
    son = dict(age=24, relation="child", coverage="member", plan_holder="a")
    son |= dict(disability_benefits=23000, meets_ssi_disability_criteria=disability)
    links = dict(parent_of=(("a", "b"),))
    h = whole("NY", RENT | POWER, mother, son, **links)
    assert ("shared_plan" in found(h, simulated(h))) == disability


@pytest.mark.parametrize("age, faults", [(60, ["shared_plan"]), (68, [])])
def test_a_plan_for_somebody_not_yet_on_medicare(age, faults):
    """Ohio deducts what somebody on Medicare pays only above 7.5% of income."""
    payer = dict(age=68, taxable_private_pension_income=60000, pre_subsidy_rent=12000)
    payer |= dict(coverage="direct", health_insurance_premiums=9000)
    payer |= dict(medicare_part_b_premium=2434.80, marital_history="married")
    spouse = dict(age=age, relation="spouse", marital_history="married")
    spouse |= dict(coverage="member", plan_holder="a")
    if age > 64:
        spouse |= dict(medicare_part_b_premium=2434.80)
    links = dict(married_to=(("a", "b"),))
    checked(whole("OH", RENT | POWER, payer, spouse, **links), *faults)


@pytest.mark.parametrize(
    "payer, member, wages, faults",
    [(62, 50, 22000, ["shared_plan"]), (50, 66, 22000, ["ssi_income", "shared_plan"])]
    + [(62, 61, 22000, ["shared_plan"]), (50, 49, 22000, []), (62, 50, 90000, [])],
)
def test_a_plan_for_old_and_young(payer, member, wages, faults):
    """SNAP takes off what people of 60 or older pay for insurance, if they get it.
    A spouse of 61 without a job doesn't."""
    pay = dict(employment_income=wages, pre_subsidy_rent=7200, coverage="job") | JOB
    pay |= dict(employer_sponsored_insurance_premiums=6000)
    pay |= dict(pre_tax_health_insurance_premiums=4800, marital_history="married")
    spouse = dict(age=member, relation="spouse", marital_history="married")
    spouse |= dict(coverage="member", plan_holder="a")
    if member > 64:
        spouse |= dict(medicare_part_b_premium=2434.80)
    links = dict(married_to=(("a", "b"),))
    h = whole("TX", RENT | POWER, dict(age=payer) | pay, spouse, **links)
    checked(h, *faults)


def test_a_plan_paid_in_two_ways():
    """Either half is enough for Texas's standard deduction of medical costs."""
    payer = dict(age=62, employment_income=12000, pre_subsidy_rent=2400) | JOB
    payer |= dict(coverage="job", employer_sponsored_insurance_premiums=6000)
    payer |= dict(pre_tax_health_insurance_premiums=600, health_insurance_premiums=600)
    spouse = dict(age=50, relation="spouse", coverage="member", plan_holder="a")
    married = dict(marital_history="married")
    links = dict(married_to=(("a", "b"),))
    h = whole("TX", RENT | POWER, payer | married, spouse | married, **links)
    checked(h, "shared_plan")


def test_a_plan_for_two_people_with_bills_of_their_own(monkeypatch):
    """New York's Medicaid tests a grown son by his own bills, also if his mother of 67
    claims him."""
    monkeypatch.setitem(PLACES, "NY", ("36083", "75484", "12180"))
    part_b = dict(medicare_part_b_premium=2434.80)
    mother = dict(age=67, taxable_private_pension_income=60000, pre_subsidy_rent=12000)
    mother |= dict(coverage="direct", health_insurance_premiums=6000) | part_b
    son = dict(age=35, relation="child", coverage="member", plan_holder="a") | part_b
    son |= dict(meets_ssi_disability_criteria=True, social_security_disability=25500)
    son |= dict(is_permanently_and_totally_disabled=True)
    son |= dict(months_receiving_social_security_disability=60)
    checked(whole("NY", RENT | POWER, mother, son, **PARENT), "shared_plan")


def test_new_yorks_limit_that_the_citys_tax_decides(monkeypatch):
    """Without the city's tax, the standard deduction is a little larger."""
    monkeypatch.setitem(PLACES, "NY", NEW_YORK)
    h = renter("NY", 600000, paid=40000, charitable_cash_donations=21200)
    sim = checked(h, LOCAL, FUNDS)
    assert not sim.calculate("ny_itemizes", 2026)[0]


def test_wisconsins_table_for_a_pension():
    person = dict(age=70, pre_subsidy_rent=9600, taxable_private_pension_income=64000)
    h = whole("WI", RENT | POWER, person | dict(medicare_part_b_premium=2434.80))
    sim = checked(h, "wi_standard_deduction")
    assert sim.calculate("wi_retirement_income_exclusion_tax", 2026)[0] > 0


def test_wisconsins_table():
    """The table takes the middle of $500, and the law 12% of what is above $20,120."""
    sim = checked(renter("WI", 40000), "wi_standard_deduction")
    printed = sim.calculate("wi_standard_deduction", 2026)[0]
    assert printed == 11544
    # Above the last step there is no deduction in either.
    checked(renter("WI", 160000))


def test_ny_tanf():
    sim = checked(renter("NY", 0, PUPIL), "ny_tanf_shelter_allowance")
    assert sim.calculate("ny_tanf_shelter_allowance", "2026-12")[0] == min(600, 283)
    # The county schedule is missing. At the low end cited in maximum.yaml
    # the same rent would yield $259, without assuming that's Troy's cap.
    assert min(600, 259) == 259.0000
    checked(renter("NY", 60000, PUPIL))


def test_ny_tanf_that_the_city_schedule_denies():
    # Rent of $1,000 a month, of which the engine counts $283.
    h = renter("NY", 14000, PUPIL, pre_subsidy_rent=12000)
    sim = checked(h, "ny_tanf_shelter_allowance")
    assert sim.calculate("tanf", 2026)[0] == 0


def test_ar_regular_income_tax():
    sim = checked(renter("AR", 50070), "ar_regular_income_tax")
    tax = sim.calculate("ar_income_tax_before_refundable_credits", 2026)[0]
    assert tax == 1352
    # The state's bounds for 2026 are $5,800, $11,500, $16,500 and $27,200.
    lower = 5700 * 0.02 + 5000 * 0.03 + 10700 * 0.034
    assert lower + (50070 - 2540 - 27200) * 0.037 - 29 == pytest.approx(
        1351.01, abs=0.001
    )
    # The middle of the table's row.
    checked(renter("AR", 50090))


def test_maines_cash_aid():
    names = found(renter("ME", 0, PUPIL), simulated(renter("ME", 0, PUPIL)))
    assert "me_tanf" in names
    checked(renter("ME", 60000, PUPIL))


def test_two_shared_plans(monkeypatch):
    """Two together can move what neither moves alone, so nobody looks further."""
    monkeypatch.setitem(NAMES, "d", "Noor")
    links = dict(married_to=(("a", "b"),))
    links |= dict(dependent_of=(("c", "a"), ("d", "a")))
    links |= dict(parent_of=tuple((p, child) for p in "ab" for child in "cd"))
    married = dict(marital_history="married")
    job = dict(coverage="job", employer_sponsored_insurance_premiums=6000) | JOB
    job |= dict(pre_tax_health_insurance_premiums=600) | married
    payers = [
        dict(age=62, employment_income=90000, pre_subsidy_rent=7200) | job,
        dict(age=61, employment_income=90000, relation="spouse") | job,
    ]
    children = [PUPIL | dict(coverage="member", plan_holder=p) for p in "ab"]
    checked(whole("TX", RENT | POWER, *payers, *children, **links), "shared_plan")


def test_vermont_renters():
    checked(renter("VT", 30000), "vt_renter_credit")
    checked(renter("VT", 90000), "vt_renter_credit")


@pytest.mark.parametrize(
    "age, savings, faults",
    [(35, 3000, []), (35, 3001, ["la_snap_savings"])]
    + [(61, 4500, []), (61, 4501, ["la_snap_savings"])],
)
def test_louisiana_savings(age, savings, faults):
    h = renter("LA", 12000, age=age, bank_account_assets=savings)
    assert checked(h, *faults).calculate("snap", 2026)[0] > 0
    checked(renter("LA", 60000, age=age, bank_account_assets=savings))


def cars(number, each=1500):
    return dict(household_vehicles_owned=number, household_vehicles_value=number * each)


def test_uncounted_property():
    """SSI counts a second car and other land, and SNAP can."""
    fault = "uncounted_property"
    old = SENIOR | dict(pre_subsidy_rent=7200)
    land = dict(household_other_real_estate_equity=50000)
    for owned, hit in ((cars(2), True), (land, True), (cars(1), False)):
        h = whole("TX", RENT | POWER | owned, old)
        sim = simulated(h)
        assert sim.calculate("ssi", 2026)[0] > 0
        assert (fault in found(h, sim)) == hit
    for owned in (cars(2), land):
        for wages in (12000, 60000):
            worker = dict(age=35, employment_income=wages, pre_subsidy_rent=7200) | JOB
            h = whole("TX", RENT | POWER | owned, worker)
            sim = simulated(h)
            assert (sim.calculate("snap", 2026)[0] > 0) == (wages == 12000)
            assert (fault in found(h, sim)) == (wages == 12000)


def test_one_vehicle(state_places):
    """What one car is worth counts where a home's property is tested, and for cash aid
    in some states."""
    fault = "one_vehicle"
    parent = dict(age=35, pre_subsidy_rent=7200)
    links = dict(parent_of=(("a", "b"),), dependent_of=(("b", "a"),))
    for state, owned, hit in (
        ("GA", cars(1), True),
        ("GA", {}, False),
        ("TX", cars(1), False),
    ):
        h = whole(state, RENT | POWER | owned, parent, PUPIL, **links)
        sim = simulated(h)
        assert sim.calculate("tanf", 2026)[0] > 0
        assert (fault in found(h, sim)) == hit
    # Idaho tests property again from July 2026.
    worker = parent | dict(employment_income=12000) | JOB
    for state, value, hit in (
        ("ID", 4651, True),
        ("ID", 4650, False),
        ("OH", 9000, False),
    ):
        h = whole(state, RENT | POWER | cars(1, value), worker)
        sim = simulated(h)
        assert sim.calculate("snap", 2026)[0] > 0
        assert (fault in found(h, sim)) == hit


def test_one_vehicle_by_hand(state_places):
    broad = dict(snap=9, meets_snap_categorical_eligibility=1)
    for state, value, amounts, hit in (
        ("PA", 40000, dict(tanf=9), True),
        ("PA", 39999, dict(tanf=9), False),
        ("OH", 4651, dict(snap=9), True),
        ("OH", 4651, broad, False),
        ("ID", 4651, broad, True),
        ("WV", 1500, dict(tanf=9, ssi=9), True),
        ("WV", 1500, dict(tanf=9), False),
        ("AR", 4651, dict(snap=9), False),
    ):
        h = whole(
            state, RENT | POWER | cars(1, value), dict(age=35, pre_subsidy_rent=1)
        )
        assert known_faults_v2._one_vehicle(h, Amounts(amounts)) == hit


def test_ny_property():
    fault = "ny_property"
    for savings, wages, hit in (
        (5000, 0, True),
        (4000, 0, False),
        (5000, 12000, False),
    ):
        h = renter("NY", wages, **SENIOR, bank_account_assets=savings)
        sim = simulated(h)
        assert sim.calculate("snap", 2026)[0] > 0
        assert (fault in found(h, sim)) == hit


def test_names_in_the_engine():
    """A misspelled name would only show for a home that comes to it."""
    source = Path(known_faults_v2.__file__).read_text()
    names = set(re.findall(r"calculate\(\s*\"(\w+)\"", source))
    assert len(names) > 80
    assert names <= set(simulated(renter("TX", 0)).tax_benefit_system.variables)


def test_vehicles():
    parent = dict(age=35, pre_subsidy_rent=7200)
    loan = dict(car_loan="used", auto_loan_balance=12000, auto_loan_interest=700)

    def left_out(owned, more, *children):
        h = whole("TX", RENT | POWER | owned, parent | more, *children, **links)
        return "vehicles" in found(h, simulated(h))

    links = dict(parent_of=(("a", "b"),), dependent_of=(("b", "a"),))
    assert left_out(cars(2), {}, PUPIL)
    assert not left_out(cars(1), {}, PUPIL)
    # Cash aid in Texas leaves out $4,650 of a car and allows $1,000 of savings.
    assert left_out(cars(1, 14000), loan, PUPIL)
    assert not left_out(cars(1, 4000), loan, PUPIL)
    assert not left_out(cars(2), dict(employment_income=90000) | JOB, PUPIL)
    links = {}
    assert not left_out(cars(2), {})


def test_light_import():
    subprocess.run(
        [
            sys.executable,
            "-c",
            "import sys, policybench.known_faults_v2\n"
            "assert 'policyengine_us' not in sys.modules",
        ],
        check=True,
    )


def plan(premium):
    return dict(coverage="marketplace", health_insurance_premiums=premium)


def test_actual_marketplace_coverage(monkeypatch):
    # The premium is deducted in Oregon, and so is Portland's arts tax.
    checked(renter("OR", 40000, **plan(6000)), PREMIUMS, LOCAL)
    with monkeypatch.context() as patch:
        patch.setitem(PLACES, "OR", ("41047", "64900", "97301"))
        sim = checked(renter("OR", 40000, **plan(6000)), PREMIUMS)
        assert 1200 < sim.calculate("assigned_aca_ptc", 2026)[0] < 5000
        # Too little to deduct, and more than the whole credit.
        checked(renter("OR", 40000, **plan(5000)))
        # The credit is never more than the plan costs.
        checked(renter("OR", 40000, **plan(1200)), OREGON)
    # Only one of two returns has a plan.
    h = whole(
        "OR",
        RENT | POWER,
        dict(age=45, employment_income=36000, pre_subsidy_rent=10800) | JOB,
        dict(age=38, relation="sibling", employment_income=79000) | JOB | plan(6000),
    )
    checked(h, OREGON)


def test_premiums_that_the_credit_pays():
    """A business deducts only what its owner pays (26 U.S.C. 280C(g))."""

    def owner(state, profit, premium):
        work = dict(self_employment_income=profit)
        work |= dict(self_employment_activity="a carpenter")
        return renter(state, 0, **work, **JOB, **plan(premium))

    sim = checked(owner("TX", 40000, 3000), PREMIUMS)
    assert sim.calculate("assigned_aca_ptc", 2026)[0] > 0
    # With the whole premium taken off, this income is too low for a credit.
    sim = checked(owner("TX", 19500, 3000), PREMIUMS)
    assert sim.calculate("assigned_aca_ptc", 2026)[0] == 0
    # Too much income for the credit.
    checked(owner("TX", 90000, 3000))
    # An employee who doesn't itemize deducts nothing, except in Missouri, whose
    # deduction for federal tax falls with the credit.
    checked(renter("TX", 40000, **plan(3000)))
    checked(renter("MO", 40000, **plan(3000)), PREMIUMS)


def test_public_sibling_keeps_free_but_private_pupil_gets_reduced():
    h = renter("CO", 49000, PRIVATE, PUPIL)
    sim = checked(h, "private_school_meals")
    assert sim.calculate("free_school_meals", 2026)[0] > 0
    assert sim.calculate("reduced_price_school_meals", 2026)[0] == 0
    assert 27320 * 1.30 < 49000 <= 27320 * 1.85


def test_ca_tanf_october():
    h = renter("CA", 0, PUPIL)
    sim = checked(h, "ca_tanf_october")
    payment = published_system().parameters.gov.states.ca.cdss.tanf.cash.monthly_payment
    before, after = (
        payment(f"2026-{month}-01").region1.non_exempt["2"] for month in ("09", "10")
    )
    assert (before, after) == (930, 947)
    assert sim.calculate("tanf", 2026)[0] == 12 * before != 9 * before + 3 * after
    checked(renter("CA", 90000, PUPIL))


@pytest.mark.parametrize(
    "interest, faults",
    [(930, ["ca_tanf_october", "cash_aid_income"]), (947, ["cash_aid_income"])],
)
def test_ca_tanf_that_only_october_brings(interest, faults):
    facts = dict(taxable_interest_income=12 * interest, bank_account_assets=500)
    sim = checked(renter("CA", 0, PUPIL, included=True, **facts), *faults)
    assert sim.calculate("tanf", 2026)[0] == 0
    assert sim.calculate("ca_tanf_countable_income_recipient", 2026) == 12 * interest


def test_ca_tanf_that_a_car_delays():
    """The limit for a car rises in July, and the engine takes January's."""
    car = dict(household_vehicles_owned=1, household_vehicles_value=46100)
    links = dict(parent_of=(("a", "b"),), dependent_of=(("b", "a"),))
    parent = dict(age=35, pre_subsidy_rent=7200)
    h = whole("CA", RENT | POWER | car, parent, PUPIL, **links)
    sim = checked(h, "ca_tanf_october")
    assert sim.calculate("tanf", 2026)[0] == 0


def test_hi_tanf_first_months():
    sim = checked(
        renter("HI", 0, PUPIL), "hi_tanf_first_months", "hi_snap_heating_cooling"
    )
    january, december = (
        sim.calculate("hi_tanf", f"2026-{month}")[0] for month in ("01", "12")
    )
    assert january == december > 0


@pytest.mark.parametrize(
    "wages,faults", [(26400, ["hi_tanf_first_months"]), (32000, [])]
)
def test_hi_tanf_that_ends_with_the_cut(wages, faults):
    sim = checked(renter("HI", wages, PUPIL, included=True), *faults)
    assert sim.calculate("tanf", 2026)[0] == 0


def test_hi_snap_heating_cooling():
    sim = checked(renter("HI", 36000, PUPIL), "hi_snap_heating_cooling")
    assert sim.calculate("snap_utility_allowance", "2026-12")[0] == 0
    checked(renter("HI", 150000, PUPIL))


@pytest.mark.parametrize("wages,faults", [(28000, []), (38000, ["newborn"])])
def test_a_baby_of_a_mother_with_medicaid(wages, faults):
    """Colorado takes a mother for a year after a birth up to 200% of the poverty line
    and a baby up to 147%, unless the mother had Medicaid at the birth."""
    mother = dict(age=29, is_female=True, employment_income=wages, **JOB)
    baby = dict(relation="child", age=0)
    h = whole("CO", RENT | POWER, mother | dict(pre_subsidy_rent=15000), baby, **PARENT)
    sim = checked(h, *faults)
    assert list(sim.calculate("is_medicaid_eligible", 2026)) == [True, not faults]


@pytest.mark.parametrize(
    "state, parent, wages, missed",
    [("AR", "mother", 38000, True), ("AR", "mother", 60000, False)]
    + [("TX", "father", 50000, True), ("TX", "father", 20000, False)],
)
def test_a_baby_whose_mother_may_have_had_medicaid(state, parent, wages, missed):
    """For the engine a mother in Arkansas stops being one after 60 days, and it knows
    nothing about a mother who lives elsewhere."""
    adult = dict(age=29, is_female=parent == "mother", employment_income=wages, **JOB)
    baby = dict(relation="child", age=0)
    h = whole(state, RENT | POWER, adult | dict(pre_subsidy_rent=15000), baby, **PARENT)
    assert ("newborn" in found(h, simulated(h))) == missed


def test_tanf_after_the_first_month():
    """Texas leaves out 90% of a recipient's pay above $120, and a third of an
    applicant's."""
    faults = "tanf_recipient", "snap_uneven_cash_aid"
    sim = checked(renter("TX", 3000, PUPIL), *faults)
    january, september = (
        sim.calculate("tx_tanf", f"2026-{month}")[0] for month in ("01", "09")
    )
    assert january == september > 0
    # Without pay the two rules are one, and without the aid nobody is a recipient.
    checked(renter("TX", 0, PUPIL), "snap_uneven_cash_aid")
    checked(renter("TX", 90000, PUPIL))


def test_snap_uneven_cash_aid():
    sim = checked(renter("IL", 0, PUPIL), "snap_uneven_cash_aid")
    months = "2026-09", "2026-10"
    grants = [sim.calculate("il_tanf", month)[0] for month in months]
    counted = [sim.calculate("snap_unearned_income", month)[0] for month in months]
    assert grants[0] < counted[0] == counted[1] < grants[1]
    checked(renter("IL", 90000, PUPIL))


@pytest.mark.parametrize("state, wages", [("MD", 32878), ("MN", 30000)])
@pytest.mark.parametrize("plan", [None, "marketplace"])
def test_medicaid_by_a_plan_that_a_child_lacks(state, wages, plan):
    """The credit in Maryland and the Basic Health Program in Minnesota count as the
    child's insurance, although the text says that the child has none."""
    bought = dict(coverage=plan, health_insurance_premiums=4800) if plan else {}
    h = whole(
        state,
        RENT | POWER,
        dict(age=44, employment_income=18000, pre_subsidy_rent=7200) | JOB,
        dict(age=20, relation="child", employment_income=wages) | JOB | bought,
        parent_of=(("a", "b"),),
    )
    faults = [] if plan else ["medicaid_uninsured_child"]
    if state == "MN":
        faults.append("minnesota")
    sim = checked(h, *faults)
    assert sim.calculate("is_medicaid_eligible", 2026)[0]


def test_ct_amt(monkeypatch):
    """The federal minimum tax leaves less out than the ordinary tax. With a large gain
    its exemption is gone, and wages of $100,000 owe more by it."""
    monkeypatch.setitem(PLACES, "CT", ("09003", "37000", "06103"))
    checked(renter("CT", 100000))
    sim = checked(renter("CT", 100000, long_term_capital_gains=1000000), "ct_amt")
    assert sim.calculate("ct_amt", 2026)[0] == 0


@pytest.fixture
def state_places(monkeypatch):
    for state, place in {
        "AZ": ("04013", "55000", "85003"),
        "DE": ("10001", "21200", "19901"),
        "ID": ("16001", "08830", "83702"),
        "IA": ("19153", "21000", "50309"),
        "MA": ("25025", "07000", "02108"),
        "MD": ("24510", "04000", "21201"),
        "NV": ("32003", "40000", "89101"),
        "PA": ("42043", "32800", "17101"),
        "RI": ("44007", "59000", "02903"),
        "SC": ("45079", "16000", "29201"),
        "UT": ("49035", "67000", "84101"),
        "VA": ("51760", "67000", "23219"),
        "WA": ("53033", "63000", "98104"),
        "WV": ("54039", "14600", "25301"),
    }.items():
        monkeypatch.setitem(PLACES, state, place)


PERMANENT = dict(
    meets_ssi_disability_criteria=True, is_permanently_and_totally_disabled=True
)
SENIOR = dict(age=65, medicare_part_b_premium=2434.80)
CARPENTER = dict(self_employment_income=3000, self_employment_activity="a carpenter")
DIRECT = dict(coverage="direct", health_insurance_premiums=1200)
OWN = POWER | dict(tenure="OWNED_OUTRIGHT", heating_type="ELECTRICITY")


def test_state_disability_kind(state_places):
    checked(renter("MD", 60000, is_disabled=True), "disability_kind")
    checked(renter("MD", 60000))
    checked(renter("HI", 150000, is_blind=True), "disability_kind")
    checked(renter("HI", 150000))
    checked(renter("ID", 12000, **PERMANENT), "disability_kind")
    checked(renter("ID", 12000))
    checked(renter("AR", 50090, PUPIL | PERMANENT), "disability_kind")
    checked(renter("AR", 50090, PUPIL))


@pytest.mark.parametrize("state", ["AR", "DE", "GA", "HI", "ID", "MD", "MI", "MO"])
def test_which_disability(state_places, state):
    """Nobody passes with one of the three. Idaho wants one from before age 22."""
    from policybench.known_faults_v2 import _disability_kind

    flags = "is_disabled", *PERMANENT
    for n in range(8):
        facts = {name: bool(n >> i & 1) for i, name in enumerate(flags)}
        # Whoever is disabled for good meets the criteria of SSI.
        if facts[flags[2]] and not facts[flags[1]]:
            continue
        left_out = _disability_kind(renter(state, 0, **facts), None)
        # The engine takes whoever can't work as disabled too.
        assert left_out == (0 < n < (8 if state == "ID" else 6))
    helped = renter(state, 0, is_incapable_of_self_care=True)
    assert _disability_kind(helped, None)
    blind = _disability_kind(renter(state, 0, is_blind=True), None)
    assert blind == (state in ("HI", "MI"))
    # Arkansas's credit for a dependent asks for a developmental one too, and
    # Maryland's credit for a child goes by the law on schools.
    child = PUPIL | dict.fromkeys(flags, True)
    left_out = _disability_kind(renter(state, 0, child), None)
    assert left_out == (state in ("AR", "ID", "MD"))


def test_states_of_the_rules():
    """Nothing else would notice a state or a rule that got lost."""
    states = {f.name: " ".join(f.states) for f in FAULTS}
    assert states["disability_kind"] == "AR DE GA HI ID MD MI MO"
    assert states["early_withdrawal"] == "AR ME MI MS"
    assert states["id_relatives"] == "ID"
    second = known_faults_v2.STATE_LINES["second_residence_mortgage_interest"]
    assert second == ("WI",)
    from policyengine_us.variables.gov.hhs.medicaid.eligibility.categories import (
        medicaid_category as groups,
    )

    names = set(groups.MedicaidCategory.__members__)
    assert set(known_faults_v2.WITH_A_LIMIT) <= names


def test_working_disabled():
    """The text of the first one doesn't say that the condition prevents work."""

    class Groups:
        def calculate(self, name, period):
            return SimpleNamespace(decode_to_str=lambda: ["WORKING_DISABLED_BUY_IN"])

    for facts, hit in (
        (dict(is_disabled=True), True),
        (dict(is_disabled=True, is_blind=True), False),
        (PERMANENT, False),
    ):
        h = renter("CA", 0, **facts)
        assert known_faults_v2._working_disabled(h, Groups()) == hit


def test_dc_disability_of_one():
    """What somebody else gets doesn't say who found this person's disability."""

    class Ssi:
        def calculate(self, name, period):
            return np.array([0, 9])

    other = dict(age=45, relation="sibling")
    h = whole(
        "DC", RENT | POWER, PERMANENT | dict(age=40, pre_subsidy_rent=9600), other
    )
    assert known_faults_v2._dc_disability(h, Ssi())


def test_dc_savings():
    for saved, hit in ((3001, True), (3000, False)):
        h = renter("DC", 0, PUPIL, bank_account_assets=saved)
        sim = Amounts(dict(snap_assets=saved, tanf=900))
        assert known_faults_v2._dc_savings(h, sim) == hit
        assert not known_faults_v2._dc_savings(h, Amounts(dict(snap_assets=saved)))


def test_state_id_relatives(state_places):
    from policybench.known_faults_v2 import _id_relatives

    adult = dict(age=50, employment_income=70000, pre_subsidy_rent=7200) | JOB
    for age in (64, 65):
        other = dict(age=age, relation="unrelated")
        other |= dict(medicare_part_b_premium=2434.80) if age == 65 else {}
        h = whole("ID", RENT | POWER, adult, other, dependent_of=(("b", "a"),))
        assert _id_relatives(h, None) == (age == 65)


def test_state_id_filing_limit(state_places):
    """The engine asks for more than the limit, and the law for as much."""
    sim = checked(renter("ID", 16100), "id_filing_limit")
    assert sim.calculate("standard_deduction", 2026)[0] == 16100
    checked(renter("ID", 16101))


def test_state_ar_owners_premium():
    owner = dict(s_corp_shareholder_medicare_wages=50090, coverage="business")
    h = renter("AR", 50090, **owner, health_insurance_premiums=1200)
    assert "ar_adjustments" in found(h, simulated(h))


def test_state_ar_adjustments(monkeypatch):
    checked(renter("AR", 0, **JOB, **CARPENTER, **DIRECT), "ar_adjustments")
    checked(renter("AR", 0, **JOB, **CARPENTER))
    checked(renter("AR", 50090))
    monkeypatch.setitem(PLACES, "AR", ("05091", "68810", "71854"))
    checked(renter("AR", 50090), "ar_adjustments")


def test_state_az_household_credits(state_places, monkeypatch):
    fault = "az_household_credits"
    worker = dict(age=35, employment_income=60000, pre_subsidy_rent=7200) | JOB
    links = dict(parent_of=(("b", "a"),), dependent_of=(("b", "a"),))
    for age, faults in [(SENIOR, [fault]), (dict(age=64), [])]:
        parent = dict(relation="parent") | age
        checked(whole("AZ", RENT | POWER, worker, parent, **links), *faults)
    checked(renter("AZ", 0, age=65, medicare_part_b_premium=0), fault)
    checked(renter("AZ", 0, age=64))
    # Five separate returns at $25 each exceed the household limit.
    monkeypatch.setitem(NAMES, "d", "Ann")
    monkeypatch.setitem(NAMES, "e", "Joy")
    adult = dict(age=35, pre_subsidy_rent=7200)
    siblings = [dict(age=age, relation="sibling") for age in range(36, 40)]
    checked(whole("AZ", RENT | POWER, adult, *siblings), fault)
    checked(whole("AZ", RENT | POWER, adult, *siblings[:-1]))


@pytest.mark.parametrize("income", [40000, 70000, 100000])
def test_state_ca_care(income):
    child = PUPIL | dict(pre_subsidy_childcare_expenses=2400)
    checked(renter("CA", income, child), "ca_return")
    checked(renter("CA", income + 1, child))


def test_state_ca_amt():
    sick = renter("CA", 200000, paid=9000, other_medical_expenses=160000)
    checked(sick, FUNDS, "ca_return")
    checked(renter("CA", 200000))


def test_state_ca_mortgages():
    home = OWN | dict(
        tenure="OWNED_WITH_MORTGAGE",
        mortgage_payments=36000,
        first_home_mortgage_balance=500000,
        first_home_mortgage_origination_year=2020,
        second_home_mortgage_origination_year=2022,
        household_other_real_estate_equity=100000,
    )
    owner = dict(
        age=50,
        taxable_private_pension_income=150000,
        primary_residence_value=800000,
        home_mortgage_interest=20000,
        second_residence_mortgage_interest=12000,
    )
    for balance, faults in [(250001, ["large_mortgage", "ca_return"]), (250000, [])]:
        loan = dict(second_home_mortgage_balance=balance)
        loan |= dict(state_withheld_income_tax=9000)
        checked(whole("CA", home | loan, owner), *faults)


@pytest.mark.parametrize(
    "state, fault", [("DC", "dc_federal_deductions"), ("IA", "ia_relief")]
)
def test_state_federal_deductions(state_places, state, fault):
    car = dict(household_vehicles_owned=1, household_vehicles_value=20000)
    worker = dict(employment_income=50000, pre_subsidy_rent=7200) | JOB
    older = SENIOR if state == "IA" else dict(age=35)
    for facts in (
        dict(tip_income=3000, tipped_occupation="barista"),
        dict(fsla_overtime_premium=2632, weekly_hours_worked=45, is_paid_hourly=True),
        dict(car_loan="new", auto_loan_balance=12000, auto_loan_interest=700),
    ):
        checked(whole(state, RENT | POWER | car, worker | older | facts), fault)
    checked(whole(state, RENT | POWER | car, worker | older))
    if state == "DC":
        checked(renter("DC", 50000, **SENIOR), fault)
    else:
        checked(renter("IA", 50000, **SENIOR, charitable_cash_donations=500), fault)
        business = dict(partnership_income=5000, partnership_activity="printing")
        checked(renter("IA", 50000, **SENIOR, **business), fault)


def test_state_ia_disability(state_places):
    facts = dict(
        social_security_disability=12000,
        months_receiving_social_security_disability=12,
        meets_ssi_disability_criteria=True,
        taxable_private_pension_income=5000,
    )
    checked(renter("IA", 0, age=54, **facts), "ia_relief")
    checked(renter("IA", 0, age=55, **facts))


@pytest.mark.parametrize(
    "sign",
    [
        dict(is_disabled=True),
        dict(meets_ssi_disability_criteria=True),
        dict(disability_benefits=20000),
        dict(is_veteran=True, veterans_benefits=9000)
        | dict(veterans_benefits_kind="disability"),
        dict(is_veteran=True, va_rated_totally_disabled=True),
        dict(is_blind=True),
        dict(marital_history="widowed", spouse_death_year=2020),
    ],
)
def test_state_ia_other_findings(state_places, sign):
    from policybench.known_faults_v2 import _ia_relief

    # Without a job most people face a work rule, which the facts can't settle.
    wages = 0 if "meets_ssi_disability_criteria" in sign else 60000
    for age, left_out in ((54, True), (55, False)):
        h = renter("IA", wages, age=age, taxable_ira_distributions=5000, **sign)
        assert _ia_relief(h, None) == left_out
    assert not _ia_relief(renter("IA", wages, age=54, **sign), None)


@pytest.mark.parametrize(
    "business",
    [
        dict(
            sstb_self_employment_income=5000, sstb_self_employment_activity="a lawyer"
        ),
        dict(partnership_income=5000, partnership_activity="printing"),
    ],
)
def test_state_wilmington(monkeypatch, business):
    monkeypatch.setitem(PLACES, "DE", ("10003", "77580", "19801"))
    checked(renter("DE", 50000, **business), "wilmington_professionals")
    monkeypatch.setitem(PLACES, "DE", ("10001", "21200", "19901"))
    checked(renter("DE", 50000, **business))


def test_state_ga_plan():
    h = renter("GA", 60000, high_deductible_plan=True, **DIRECT)
    checked(h, "ga_high_deductible_plan")
    checked(renter("GA", 60000, **DIRECT))


def test_state_private_school():
    checked(renter("IN", 60000, PRIVATE), "private_school")
    checked(renter("IN", 60000, PUPIL))


def test_state_in_lake_county(monkeypatch):
    owner = dict(age=45, primary_residence_value=160000, real_estate_taxes=2000)
    checked(whole("IN", OWN, owner))
    monkeypatch.setitem(PLACES, "IN", ("18089", "27000", "46402"))
    checked(whole("IN", OWN, owner), "in_lake_county")


def test_state_la_filing():
    checked(renter("LA", 15000), "la_filing")
    checked(renter("LA", 17000))


def test_state_ma_water(state_places):
    owner = SENIOR | dict(
        taxable_private_pension_income=40000,
        primary_residence_value=300000,
        real_estate_taxes=4000,
    )
    for cost, faults in [(1, ["ma_water"]), (0, [])]:
        bills = dict(water_expense=cost, sewage_expense=1)
        checked(whole("MA", OWN | bills, owner), *faults)


def test_state_ma_circuit_breaker(state_places):
    fault = "ma_circuit_breaker"
    person = SENIOR | dict(taxable_private_pension_income=20000, pre_subsidy_rent=18000)
    h = whole("MA", RENT | POWER | dict(housing_assistance=6000), person)
    assert fault in found(h, simulated(h))
    # With this pension there's no SNAP, which is another reason.
    owner = SENIOR | dict(taxable_private_pension_income=35000)
    owner |= dict(primary_residence_value=300000, real_estate_taxes=5500)
    for name in ("veterans_benefits", "financial_assistance", "survivor_benefits"):
        facts = {name: 12000}
        if name == "veterans_benefits":
            facts |= dict(is_veteran=True, veterans_benefits_kind="disability")
        checked(whole("MA", OWN, owner | facts), fault)
    checked(whole("MA", OWN, owner | dict(child_support_received=2000)), fault)
    alimony = DIVORCED | dict(divorce_year=2020, alimony_income=2000)
    checked(whole("MA", OWN, owner | alimony), fault)
    checked(whole("MA", OWN, owner))
    h = whole("MA", OWN, owner)
    credit = dict(ma_senior_circuit_breaker=9)
    for snap in (0, 9):
        sim = Amounts(credit | dict(snap=snap))
        assert known_faults_v2._ma_circuit_breaker(h, sim) == bool(snap)


@pytest.mark.parametrize("plan", ["ira", "401k", "403b"])
def test_state_early_withdrawal(plan):
    money = {f"taxable_{plan}_distributions": 5000}
    checked(renter("ME", 60000, age=59, **money), "early_withdrawal")
    checked(renter("ME", 60000, age=60, **money))
    if plan == "ira":
        checked(renter("MI", 60000, age=59, **money), "early_withdrawal")
        checked(renter("MI", 60000, age=60, **money))


def test_state_mi_cash_aid():
    checked(renter("MI", 0, PUPIL), "mi_cash_aid")
    checked(renter("MI", 30000, PUPIL))


DIVORCED = dict(marital_history="divorced", divorce_year=2020)
INTEREST = dict(taxable_interest_income=100, bank_account_assets=5000, bond_assets=5000)
COLLEGE = dict(
    schooling="college full time",
    pursues_degree=True,
    college_takes_federal_aid=True,
    got_form_1098_t=True,
    finished_four_years_of_college=False,
    educational_assistance=0,
    american_opportunity_credit_claimed_prior_years=0,
)


@pytest.mark.parametrize(
    "state, name, facts",
    [
        ("IL", "educator_expense", {}),
        ("AL", "disability_benefits", {}),
        ("LA", "disability_benefits", {}),
        ("CO", "social_security_disability", {}),
        ("CO", "meets_ssi_disability_criteria", {}),
        ("CO", "va_rated_totally_disabled", dict(is_veteran=True)),
        ("CO", "workers_compensation", {}),
        ("CO", "veterans_benefits", dict(is_veteran=True)),
        ("ID", "workers_compensation", {}),
        ("AR", "non_sch_d_capital_gains", dict(stock_assets=5000)),
        ("AL", "fsla_overtime_premium", dict(weekly_hours_worked=45)),
        ("CA", "alimony_income", DIVORCED),
        ("CA", "alimony_expense", DIVORCED),
        ("AR", "alimony_expense", DIVORCED),
        ("AR", "traditional_ira_contributions", {}),
        (
            "AR",
            "health_savings_account_deposits",
            DIRECT | dict(high_deductible_plan=True),
        ),
        ("AR", "student_loan_interest", {}),
        ("MA", "qualified_tuition_expenses", COLLEGE),
        ("MA", "charitable_non_cash_donations", {}),
        ("MI", "taxable_401k_distributions", {}),
        ("MI", "taxable_403b_distributions", {}),
        ("LA", "pre_subsidy_childcare_expenses", {}),
        ("SC", "non_sch_d_capital_gains", dict(stock_assets=5000)),
        ("SC", "disability_benefits", {}),
        ("OH", "disability_benefits", {}),
        ("OH", "educator_expense", {}),
        ("OH", "taxable_ira_distributions", {}),
        ("PA", "taxable_401k_distributions", {}),
        ("PA", "educator_expense", {}),
        ("PA", "student_loan_interest", {}),
        ("WI", "disability_benefits", {}),
        ("WI", "qualified_tuition_expenses", COLLEGE),
        ("VA", "disability_benefits", {}),
        ("VA", "educator_expense", {}),
        ("VT", "disability_benefits", {}),
        ("VT", "charitable_cash_donations", {}),
        ("VT", "charitable_non_cash_donations", {}),
        ("VT", "us_govt_interest_person", INTEREST),
        ("UT", "us_govt_interest_person", INTEREST),
        ("UT", "salt_refund_income", {}),
        ("HI", "salt_refund_income", {}),
        ("HI", "taxable_403b_distributions", {}),
        ("AL", "tax_exempt_interest_income", dict(bond_assets=5000)),
        ("GA", "tax_exempt_interest_income", dict(bond_assets=5000)),
        ("OK", "tax_exempt_ira_distributions", {}),
        ("AR", "pre_subsidy_childcare_expenses", {}),
        ("AR", "disability_benefits", {}),
        ("AR", "educator_expense", {}),
        ("SC", "educator_expense", {}),
        (
            "MI",
            "educational_assistance",
            COLLEGE | dict(qualified_tuition_expenses=900),
        ),
        ("DC", "child_support_expense", {}),
        ("NY", "child_support_expense", {}),
    ],
)
def test_state_line(state_places, state, name, facts):
    from policybench.known_faults_v2 import _state_line

    flag = name.startswith(("meets", "va_rated"))
    # What 45 hours a week bring for overtime.
    some = 947 if name == "fsla_overtime_premium" else 100
    for amount in (True, False) if flag else (some, 0):
        adult = dict(age=35, employment_income=18000, pre_subsidy_rent=7200) | JOB
        if name == "pre_subsidy_childcare_expenses":
            home = renter(state, 18000, PUPIL | {name: amount})
        else:
            adult |= facts | {name: amount}
            if name == "social_security_disability":
                adult["months_receiving_social_security_disability"] = int(amount > 0)
            if name == "veterans_benefits" and amount:
                adult["veterans_benefits_kind"] = "disability"
            home = whole(state, RENT | POWER, adult)
        assert _state_line(home, None) == bool(amount)


def test_state_line_is_in_the_list():
    checked(renter("AR", 50090, **DIVORCED, alimony_expense=1000), "state_line")
    checked(renter("AR", 50090, **DIVORCED))


class Amounts:
    """A simulation of one return that gives the amounts it was made with, or zero."""

    def __init__(self, amounts):
        self.amounts = amounts

    def calculate(self, name, period, map_to=None):
        # The engine's own kinds. Its amounts can't be added to a fact's exact number.
        value = self.amounts.get(name, False)
        return np.array(
            [value], dtype=bool if value is True or value is False else np.float32
        )


PENSION = dict(taxable_private_pension_income=20000)
CARE = PUPIL | dict(pre_subsidy_childcare_expenses=3000)
OWNER = CARPENTER | JOB
STOCK = dict(stock_assets=900000)
OKLAHOMA = dict(ok_gross_income=50001, ok_stc_gross_income=50001)
OREGON_TAX = dict(or_income_tax_before_credits=9)
OVER = dict(tax_unit_itemizes=True, real_estate_taxes=1, salt_cap=40400)
OVER |= dict(state_and_local_sales_or_income_tax=40400)
WIDOWED = dict(marital_history="widowed", spouse_death_year=2020)
SUPPORT = dict(child_support_received=9)
DUE = dict(adjusted_gross_income=43000, pa_total_taxable_income=43001, pa_cdcc=9)
TAXED = dict(ut_income_tax_before_refundable_credits=500)
WORKING_PARTNER = dict(
    partnership_income=9000,
    partnership_activity="printing",
    partnership_self_employment_net_earnings=9000,
    works_in_the_business=True,
)
LOW = dict(adjusted_gross_income=30000, earned_income=20000, va_taxable_income=1)
ITEMIZED = dict(tax_unit_itemizes=True, state_withheld_income_tax=900)


@pytest.mark.parametrize(
    "state, rule, facts, amounts, hit",
    [
        ("RI", "ri_property_credit", SENIOR, {}, True),
        ("RI", "ri_property_credit", dict(is_disabled=True), {}, True),
        ("RI", "ri_property_credit", {}, {}, False),
        (
            "RI",
            "ri_property_credit",
            SENIOR,
            dict(ri_property_tax_household_income=41426),
            False,
        ),
        ("RI", "ri_pension_age", SENIOR | PENSION | dict(age=66), {}, True),
        ("RI", "ri_pension_age", SENIOR | PENSION | dict(age=67), {}, False),
        ("SC", "sc_business_rate", OWNER, dict(sc_taxable_income=30001), True),
        ("SC", "sc_business_rate", OWNER, dict(sc_taxable_income=30000), False),
        ("SC", "sc_business_rate", {}, dict(sc_taxable_income=30001), False),
        ("SC", "sc_tuition", {}, dict(sc_tuition_credit=9), True),
        ("SC", "sc_tuition", {}, {}, False),
        ("SC", "sc_two_earners", {}, dict(sc_two_wage_earner_credit=9), False),
        ("UT", "ut_health_credit", SENIOR, TAXED, True),
        ("UT", "ut_health_credit", SENIOR, {}, False),
        ("UT", "ut_health_credit", {}, TAXED, False),
        ("UT", "ut_at_home_parent", {}, dict(ut_at_home_parent_credit=100), True),
        ("UT", "ut_at_home_parent", {}, {}, False),
        (
            "UT",
            "ut_renters",
            dict(survivor_benefits=9),
            dict(ut_renters_credit=9),
            True,
        ),
        ("UT", "ut_renters", {}, dict(ut_renters_credit=9), False),
        ("VA", "va_premiums", SENIOR | dict(age=66), LOW, True),
        ("VA", "va_premiums", SENIOR, LOW, False),
        (
            "VA",
            "va_premiums",
            SENIOR | dict(age=66),
            LOW | dict(adjusted_gross_income=30001),
            False,
        ),
        ("VA", "va_itemizers", {}, ITEMIZED | dict(medical_expense_deduction=9), True),
        (
            "VA",
            "va_itemizers",
            {},
            ITEMIZED | dict(state_and_local_sales_tax=901),
            True,
        ),
        (
            "VA",
            "va_itemizers",
            {},
            ITEMIZED | dict(state_and_local_sales_tax=900),
            False,
        ),
        ("VT", "vt_care", {}, dict(capped_cdcc=600), True),
        ("VT", "vt_care", {}, {}, False),
        ("OK", "ok_claims", dict(is_disabled=True), {}, True),
        ("OK", "ok_claims", dict(survivor_benefits=9), {}, True),
        ("OK", "ok_claims", dict(is_disabled=True), OKLAHOMA, False),
        (
            "OK",
            "ok_claims",
            dict(is_disabled=True),
            OKLAHOMA | dict(ok_stc_gross_income=50000),
            True,
        ),
        ("OK", "ok_claims", {}, dict(ok_ssp=9), True),
        ("OK", "ok_claims", {}, {}, False),
        ("OK", "ok_shares", SENIOR | PENSION, dict(ok_eitc=9), True),
        ("OK", "ok_shares", SENIOR | PENSION, {}, False),
        ("OK", "ok_shares", {}, dict(ok_eitc=9), False),
        ("OK", "ok_tax_limit", {}, OVER, True),
        ("OK", "ok_tax_limit", {}, OVER | dict(salt_cap=40401), False),
        ("OR", "or_medical", SENIOR | dict(age=66), OREGON_TAX, True),
        ("OR", "or_medical", SENIOR | dict(age=66), {}, False),
        ("OR", "or_medical", SENIOR, OREGON_TAX, False),
        ("OR", "or_retirement", SENIOR, dict(or_retirement_credit=9), True),
        ("OR", "or_retirement", dict(age=61), dict(or_retirement_credit=9), False),
        ("OR", "or_retirement", dict(age=62, taxable_ira_distributions=9), {}, True),
        ("OR", "or_disability", dict(is_disabled=True), OREGON_TAX, True),
        ("OR", "or_disability", {}, OREGON_TAX, False),
        (
            "OR",
            "or_young_child",
            {},
            dict(or_ctc_qualifying_income=27251, or_ctc=9),
            True,
        ),
        (
            "OR",
            "or_young_child",
            {},
            dict(or_ctc_qualifying_income=27250, or_ctc=9),
            False,
        ),
        ("PA", "pa_rebate", SENIOR, {}, True),
        ("PA", "pa_rebate", WIDOWED | dict(age=50), {}, True),
        ("PA", "pa_rebate", WIDOWED | dict(age=49), {}, False),
        (
            "PA",
            "pa_rebate",
            SENIOR,
            dict(pa_property_tax_or_rent_rebate_income=50081),
            False,
        ),
        (
            "PA",
            "pa_rebate",
            SENIOR | dict(salt_refund_income=1),
            dict(pa_property_tax_or_rent_rebate_income=50081),
            True,
        ),
        ("PA", "pa_forgiveness", SUPPORT, dict(pa_eligibility_income=15250), True),
        ("PA", "pa_forgiveness", SUPPORT, dict(pa_eligibility_income=15251), False),
        ("PA", "pa_forgiveness", {}, {}, False),
        ("PA", "pa_pension", PENSION | dict(age=59), {}, True),
        ("PA", "pa_pension", PENSION | dict(age=60), {}, False),
        ("PA", "pa_care", {}, DUE, True),
        ("PA", "pa_care", {}, DUE | dict(adjusted_gross_income=43001), False),
        ("DC", "dc_disability", PERMANENT, {}, True),
        ("DC", "dc_disability", PERMANENT, dict(ssi=9), False),
        ("DC", "dc_disability", dict(is_disabled=True), {}, False),
        ("MA", "ma_disabled_aid", dict(is_disabled=True), dict(ma_eaedc=9), True),
        ("MA", "ma_disabled_aid", dict(is_disabled=True), {}, False),
        ("MA", "ma_disabled_aid", PERMANENT, dict(ma_eaedc=9), False),
        ("MO", "mo_property_credit", {}, dict(mo_property_tax_credit=9), True),
        ("MO", "mo_property_credit", {}, {}, False),
        ("OR", "or_disability", dict(is_blind=True), OREGON_TAX, True),
        ("WI", "wi_homestead", {}, dict(wi_homestead_eligible=True), True),
        ("WI", "wi_homestead", {}, {}, False),
        ("WA", "wa_gains", STOCK | dict(long_term_capital_gains=290001), {}, True),
        ("WA", "wa_gains", STOCK | dict(non_sch_d_capital_gains=290001), {}, True),
        ("WA", "wa_gains", STOCK | dict(long_term_capital_gains=290000), {}, False),
    ],
)
def test_state_rules_by_hand(state_places, state, rule, facts, amounts, hit):
    home = renter(state, 0, **facts)
    assert getattr(known_faults_v2, f"_{rule}")(home, Amounts(amounts)) == hit


def test_state_rules_of_several_people(state_places):
    veteran = dict(age=40, is_veteran=True, pre_subsidy_rent=7200)
    for other, links, hit in (
        (dict(age=40, relation="unrelated"), {}, False),
        (dict(age=40, relation="unrelated", is_veteran=True), {}, True),
    ):
        h = whole("VT", RENT | POWER, veteran, other, **links)
        assert known_faults_v2._vt_veterans(h, None) == hit
    owner = dict(age=40, primary_residence_value=200000, real_estate_taxes=900)
    due = dict(adjusted_gross_income=40000, sc_income_tax_before_refundable_credits=9)
    for cost, amounts, hit in (
        (2001, due, True),
        (2000, due, False),
        (2001, {}, False),
    ):
        h = whole("SC", OWN | dict(homeowners_insurance=cost), owner)
        assert known_faults_v2._sc_home_insurance(h, Amounts(amounts)) == hit
    saver = dict(traditional_401k_contributions=3000, ira_active_participant=True)
    credit = Amounts(dict(sc_two_wage_earner_credit=9))
    assert known_faults_v2._sc_two_earners(renter("SC", 30000, **saver), credit)
    survivor = dict(veterans_benefits=9000, veterans_benefits_kind="survivor")
    credit = Amounts(dict(wv_homestead_excess_property_tax_credit=9))
    for more, wisconsin, virginia in (
        ({}, False, False),
        (survivor | WIDOWED, True, True),
        (dict(age=65, medicare_part_b_premium=2434.80), False, True),
        (dict(is_disabled=True), False, True),
    ):
        h = whole("WI", OWN, owner | more)
        assert known_faults_v2._wi_survivor(h, None) == wisconsin
        h = whole("WV", OWN, owner | more)
        assert known_faults_v2._wv_owners(h, Amounts({})) == virginia
        assert known_faults_v2._wv_owners(h, credit)
    assert not known_faults_v2._wv_owners(renter("WV", 0, **SENIOR), credit)
    for year, hit in ((2024, True), (2023, False)):
        h = renter("WV", 0, **WIDOWED | dict(spouse_death_year=year))
        assert known_faults_v2._wv_widowed(h, None) == hit
    for relation, age, hit in (
        ("child", 8, False),
        ("grandchild", 8, False),
        ("niece or nephew", 8, True),
        ("child", 19, True),
    ):
        links = dict(dependent_of=(("b", "a"),))
        if relation == "child":
            links["parent_of"] = (("a", "b"),)
        other = (PUPIL if age == 8 else {}) | dict(age=age, relation=relation)
        h = whole(
            "PA", RENT | POWER, dict(age=45, pre_subsidy_rent=7200), other, **links
        )
        assert known_faults_v2._pa_forgiveness(h, Amounts({})) == hit
    parent = renter("OR", 0, CARE, **COLLEGE, qualified_tuition_expenses=900)
    assert known_faults_v2._or_students_care(parent, None)
    assert not known_faults_v2._or_students_care(renter("OR", 0, CARE), None)
    for age, hit in ((66, True), (67, False)):
        senior = dict(medicare_part_b_premium=2434.80)
        h = renter("UT", 0, **WIDOWED | senior | dict(age=age))
        assert known_faults_v2._ut_renters(h, Amounts({})) == hit
    for over, hit in ((-1, False), (0, True), (1, False), (2700, True), (2850, False)):
        amounts = dict(wv_low_income_family_tax_credit_fpg=16000)
        amounts["wv_low_income_family_tax_credit_agi"] = 16000 + over
        h = renter("WV", 0)
        assert known_faults_v2._wv_family_credit(h, Amounts(amounts)) == hit
    payment = dict(social_security_disability=12000)
    payment |= dict(months_receiving_social_security_disability=12)
    for state in ("MD", "MI", "WI"):
        rule = {"WI": "wi_homestead"}.get(state, "disability_kind")
        h = renter(state, 0, **payment)
        assert getattr(known_faults_v2, f"_{rule}")(h, Amounts({}))
    utilities = renter("UT", 0, included=True)
    assert known_faults_v2._ut_renters(utilities, Amounts(dict(ut_renters_credit=9)))


@pytest.mark.parametrize(
    "state, wages, facts, faults",
    [
        ("RI", 0, SENIOR | PENSION | dict(age=66), "ri_property_credit ri_pension_age"),
        ("SC", 0, OWNER | dict(self_employment_income=100000), "sc_business_rate"),
        ("UT", 60000, SENIOR, "ut_health_credit"),
        ("VA", 30000, SENIOR | dict(age=66), "va_premiums"),
        ("VT", 60000, {}, "vt_care"),
        ("WI", 12000, {}, "wi_homestead"),
        ("OK", 12000, dict(is_disabled=True), "ok_claims"),
        ("OR", 60000, SENIOR | dict(age=66), "or_medical"),
        ("PA", 0, SENIOR, "pa_rebate"),
    ],
)
def test_state_rules_with_the_engine(state_places, state, wages, facts, faults):
    child = [CARE] if state == "VT" else []
    h = renter(state, wages, *child, **facts)
    named = set(found(h, simulated(h)))
    assert set(faults.split()) <= named
    plain = renter(state, 60000)
    new = {f.name for f in FAULTS if f.name.startswith(f"{state.lower()}_")}
    others = {"vt_renter_credit", "wi_standard_deduction"}
    assert not new & set(found(plain, simulated(plain))) - others


@pytest.fixture
def more_places(monkeypatch):
    for state, place in {
        "MS": ("28049", "36000", "39201"),
        "MT": ("30111", "06550", "59101"),
        "NJ": ("34013", "51000", "07102"),
        "NM": ("35001", "02000", "87102"),
        "PA": ("42003", "61000", "15222"),
        "UT": ("49035", "67000", "84101"),
    }.items():
        monkeypatch.setitem(PLACES, state, place)


def hits(name, h, sim=None):
    from policybench.known_faults_v2 import FAULTS

    fault = next(f for f in FAULTS if f.name == name)
    return h.state in fault.states and fault.hits(h, sim)


PARTNER = dict(partnership_activity="printing")
LAWYER = dict(sstb_self_employment_activity="a lawyer")


@pytest.mark.parametrize(
    "state, facts",
    [
        ("NY", dict(tip_income=100, tipped_occupation="bartender")),
        ("NY", PARTNER | dict(s_corp_income=100)),
        ("NY", DIVORCED | dict(alimony_income=100)),
        ("NY", DIVORCED | dict(alimony_expense=100)),
        (
            "NY",
            PARTNER
            | dict(partnership_income=100, w2_wages_from_qualified_business=500),
        ),
        ("NJ", STOCK | dict(non_sch_d_capital_gains=100)),
        ("ND", STOCK | dict(non_sch_d_capital_gains=100)),
        ("MT", STOCK | dict(non_sch_d_capital_gains=100)),
        ("NJ", dict(is_veteran=True)),
        ("MO", CARPENTER),
        ("MO", LAWYER | dict(sstb_self_employment_income=100)),
        ("MO", PARTNER | dict(partnership_income=100)),
        ("MO", PARTNER | dict(s_corp_income=100)),
        ("NM", dict(educator_expense=100)),
        ("NY", dict(educator_expense=100)),
        ("NJ", dict(disability_benefits=100)),
        ("NJ", dict(taxable_ira_distributions=100)),
        ("NJ", dict(taxable_403b_distributions=100)),
        ("NJ", dict(tax_exempt_ira_distributions=100)),
        ("NJ", dict(tax_exempt_private_pension_income=100)),
        ("MO", dict(tax_exempt_private_pension_income=100)),
        ("MT", dict(tax_exempt_private_pension_income=100)),
        ("MS", dict(bond_assets=5000, tax_exempt_interest_income=100)),
        ("MS", STOCK | dict(non_qualified_dividend_income=100)),
    ],
)
def test_more_lines(more_places, state, facts):
    wages = 12000 if facts.get("meets_ssi_disability_criteria") else 30000
    assert hits("state_line", renter(state, wages, **facts))
    assert not hits("state_line", renter(state, wages))


def test_more_care(more_places):
    assert hits("state_line", renter("NM", 30000, CARE))
    assert not hits("state_line", renter("NM", 30000, PUPIL))


def hit(name, h, sim):
    """`hits` for a fault of every state."""
    from policybench.known_faults_v2 import FAULTS

    return next(f for f in FAULTS if f.name == name).hits(h, sim)


SHARE = PARTNER | dict(partnership_income=100)
FUND = dict(non_sch_d_capital_gains=100, stock_assets=5000)
SOLD = dict(long_term_capital_gains=100, stock_assets=5000)


@pytest.mark.parametrize(
    "facts, amounts, wrong",
    [
        (SHARE, dict(snap=9), True),
        (PARTNER | dict(s_corp_income=100), dict(snap=9), True),
        (FUND, dict(snap=9), True),
        (dict(workers_compensation=100), dict(snap=9), False),
        (SHARE, dict(is_wic_eligible=True), True),
        (LAWYER | dict(sstb_self_employment_income=100), dict(snap=9), False),
        (
            LAWYER | dict(sstb_self_employment_income=100),
            dict(is_wic_eligible=True),
            True,
        ),
        # Another benefit is enough for these.
        (
            SHARE,
            dict(is_wic_eligible=True, meets_wic_categorical_eligibility=True),
            False,
        ),
        (SHARE, dict(is_head_start_eligible=True), True),
        (dict(taxable_ira_distributions=100), dict(is_head_start_eligible=True), True),
        (
            SHARE,
            dict(
                is_head_start_eligible=True, is_head_start_categorically_eligible=True
            ),
            False,
        ),
        (SOLD, dict(free_school_meals=9), True),
        (SOLD, dict(reduced_price_school_meals=9), True),
        (
            SOLD,
            dict(free_school_meals=9, state_has_universal_free_school_meals=True),
            False,
        ),
        ({}, dict(snap=9, is_wic_eligible=True, free_school_meals=9), False),
    ],
)
def test_uncounted_income(facts, amounts, wrong):
    h = renter("TX", 18000, PUPIL, **facts)
    assert hit("uncounted_income", h, Amounts(amounts)) == wrong
    assert not hit("uncounted_income", h, Amounts({}))


@pytest.mark.parametrize("state", ["OR", "TX"])
def test_oregons_businesses(state):
    h = renter(state, 0, **CARPENTER | JOB)
    assert hit("uncounted_income", h, Amounts(dict(snap=9))) == (state == "OR")


@pytest.mark.parametrize("hours, wrong", [(15, True), (19, False)])
def test_a_partners_work(hours, wrong):
    """SNAP asks for 80 hours in a month, or for enough pay."""
    adult = dict(age=35, pre_subsidy_rent=7200, weekly_hours_worked=hours)
    h = whole("TX", RENT | POWER, adult | WORKING_PARTNER | dict(weeks_worked=52))
    assert hit("uncounted_income", h, Amounts({})) == wrong


AT_WORK = dict(employment_income=2000, weekly_hours_worked=10, weeks_worked=20)
LEFT_SCHOOL = AT_WORK | dict(age=17, schooling="none")
TEEN = dict(age=16, relation="child", schooling="public high school")
POVERTY = dict(spm_unit_fpg=21640)


def asked_again(monkeypatch, name, h, sim, other):
    """Whether the rule takes the home, and the homes that it gives the engine again."""
    seen = []

    def simulation(changed, system):
        seen.append(changed)
        return other

    monkeypatch.setattr(known_faults_v2, "_simulation", simulation)
    sim.tax_benefit_system = None
    wrong = hit(name, h, sim)
    for changed in seen:
        assert engine_inputs(changed)
    changes = [
        {
            ("".join(key[1]), key[2]): fact.value
            for key, fact in changed.facts.items()
            if fact != h.facts[key]
        }
        for changed in seen
    ]
    return wrong, changes


@pytest.mark.parametrize(
    "state, wages, child, facts, paid, changes",
    [
        # Where the engine pays, one income in doubt is enough.
        ("TX", 9000, PUPIL, dict(child_support_received=900), True, []),
        ("TX", 9000, PUPIL, SHARE, True, []),
        ("TX", 9000, PUPIL, {}, True, None),
        ("LA", 9000, PUPIL, {}, True, []),
        ("TX", 9000, TEEN | AT_WORK, {}, True, []),
        # Where it doesn't, it's asked again without that income.
        (
            "TX",
            9000,
            PUPIL,
            dict(child_support_received=900, workers_compensation=9),
            False,
            [{("a", "child_support_received"): 1, ("a", "workers_compensation"): 1}],
        ),
        (
            "TX",
            9000,
            PUPIL,
            CARPENTER,
            False,
            [{("a", "self_employment_income"): 1500}],
        ),
        ("TX", 9000, TEEN | AT_WORK, {}, False, [{("b", "employment_income"): 1}]),
        ("MD", 9000, TEEN | LEFT_SCHOOL, {}, False, [{("b", "employment_income"): 1}]),
        (
            "TX",
            9000,
            PUPIL,
            dict(child_support_expense=900),
            False,
            [{("a", "employment_income"): 8100}],
        ),
        ("NV", 9000, PUPIL, {}, False, [{("a", "employment_income"): 1}]),
        ("AL", 9000, PUPIL, {}, False, None),
        ("LA", 9000, PUPIL, {}, False, None),
        ("TX", 9000, PUPIL, {}, False, None),
        # Too much pay for cash aid in any state, and in Nevada.
        ("TX", 60000, PUPIL, dict(child_support_received=900), False, None),
        ("NV", 30000, PUPIL, {}, False, None),
    ],
)
def test_cash_aid_income(
    state_places, monkeypatch, state, wages, child, facts, paid, changes
):
    h = renter(state, wages, child, **facts)
    for again in (True, False):
        sim = Amounts(POVERTY | dict(tanf=9 * paid))
        other = Amounts(dict(tanf=9 * again))
        found = asked_again(monkeypatch, "cash_aid_income", h, sim, other)
        if changes is None:
            assert found == (False, [])
        else:
            assert found == (paid or again, changes)


OLDER = dict(age=50, employment_income=30000, pre_subsidy_rent=7200) | JOB
OLDER |= dict(bank_account_assets=5000)
YOUNGER = dict(age=24, relation="child")
BABY = PUPIL | dict(age=5, relation="grandchild")
CAR = dict(household_vehicles_owned=1, household_vehicles_value=9000)
OLDERS = {("a", "employment_income"): 1, ("a", "bank_account_assets"): 1}


@pytest.mark.parametrize(
    "home, people, parents, changes",
    [
        # A grandmother's pay and savings don't count for her daughter's child.
        ({}, (OLDER, YOUNGER, BABY), "ab bc", [OLDERS]),
        ({}, (OLDER, BABY), "", [OLDERS]),
        # They do for her own, whose brother has left school.
        ({}, (OLDER, YOUNGER, PUPIL), "ab ac", []),
        (
            {},
            (OLDER, YOUNGER | LEFT_SCHOOL | dict(age=18), PUPIL),
            "ab ac",
            [{("b", "employment_income"): 1}],
        ),
        # Nobody knows whose the car is.
        (
            CAR,
            (OLDER, YOUNGER, PUPIL),
            "ab ac",
            [{("", "household_vehicles_value"): 0}],
        ),
        (CAR, (OLDER, PUPIL), "ab", []),
    ],
)
def test_cash_aid_for_a_family_in_a_shared_home(
    monkeypatch, home, people, parents, changes
):
    parents = tuple(tuple(pair) for pair in parents.split())
    h = whole("TX", RENT | POWER | home, *people, parent_of=parents)
    sim, other = Amounts(POVERTY), Amounts(dict(tanf=9))
    found = asked_again(monkeypatch, "cash_aid_income", h, sim, other)
    assert found == (bool(changes), changes)


def test_cash_aid_beside_a_stepfather(monkeypatch):
    """Nor does all of his pay count for his wife's child."""
    married = dict(marital_history="married")
    h = whole(
        "TX",
        RENT | POWER,
        dict(age=40, employment_income=12000, pre_subsidy_rent=7200) | JOB | married,
        dict(age=35, relation="spouse") | married,
        PUPIL | dict(relation="stepchild"),
        married_to=(("a", "b"),),
        parent_of=(("a", "c"), ("b", "c")),
    )
    sim, other = Amounts(POVERTY), Amounts(dict(tanf=9))
    found = asked_again(monkeypatch, "cash_aid_income", h, sim, other)
    assert found == (True, [{("a", "employment_income"): 1}])


def test_cash_aid_income_in_the_engine(state_places):
    """Michigan leaves out child support that the other parent pays directly, and the
    engine's cash aid ends."""
    h = renter("MI", 0, PUPIL, child_support_received=12000)
    sim = simulated(h)
    assert not sim.calculate("tanf", 2026).any()
    assert hit("cash_aid_income", h, sim)
    h = renter("MI", 60000, PUPIL, child_support_received=12000)
    assert not hit("cash_aid_income", h, simulated(h))


PRIZE = dict(
    miscellaneous_income=500, miscellaneous_income_source="an award for a short story"
)
RETIRED = SENIOR | dict(social_security_retirement=6000)


def test_ssi_income():
    """A prize isn't in the engine's list, and it counts (20 CFR 416.1121(f))."""
    for facts, wrong in (
        (RETIRED | PRIZE, True),
        (RETIRED, False),
        (RETIRED | PRIZE | dict(taxable_private_pension_income=60000), False),
    ):
        h = renter("TX", 0, **facts)
        assert hit("ssi_income", h, simulated(h)) == wrong


@pytest.mark.parametrize(
    "wages, child, facts, changes",
    [
        (0, PUPIL, PRIZE, None),
        (0, PUPIL, PERMANENT | PRIZE, [{("a", "miscellaneous_income"): 1}]),
        (9000, PUPIL, dict(is_blind=True), [{("a", "employment_income"): 4500}]),
        (9000, PUPIL | PERMANENT, {}, None),
        (
            0,
            PUPIL | PERMANENT,
            dict(child_support_received=900),
            [{("a", "child_support_received"): 1}],
        ),
        (0, PUPIL | PERMANENT, OWNER, [{("a", "self_employment_income"): 1500}]),
    ],
)
def test_ssi_income_of_the_people_who_count(monkeypatch, wages, child, facts, changes):
    h = renter("TX", wages, child, **facts)
    monkeypatch.setattr(known_faults_v2, "_ssi_or_like_it", lambda *_: True)
    found = asked_again(monkeypatch, "ssi_income", h, Amounts({}), Amounts({}))
    assert found == (bool(changes), changes or [])


def test_ssi_income_beside_other_aid(monkeypatch):
    """What counted for SNAP or cash aid isn't counted for SSI again."""
    h = renter("TX", 9000, PUPIL | PERMANENT)
    monkeypatch.setattr(known_faults_v2, "_ssi_or_like_it", lambda *_: True)
    for name in ("snap", "tanf"):
        sim, other = Amounts({name: 9}), Amounts({})
        found = asked_again(monkeypatch, "ssi_income", h, sim, other)
        assert found == (True, [{("a", "employment_income"): 1}])


@pytest.mark.parametrize(
    "parent, child, wrong",
    [
        ({}, PUPIL | PERMANENT, False),
        (dict(child_support_expense=900), PUPIL | PERMANENT, True),
        (dict(child_support_expense=900), PUPIL, False),
        (DIVORCED | dict(alimony_expense=900), PUPIL | PERMANENT, True),
        ({}, PUPIL | PERMANENT | dict(relation="stepchild"), True),
    ],
)
def test_ssi_of_a_child_and_its_parents(parent, child, wrong):
    h = renter("TX", 9000, child, **parent)
    assert hit("ssi_income", h, Amounts({})) == wrong


@pytest.mark.parametrize(
    "age, sick, changes",
    [
        (20, True, [{("c", "miscellaneous_income"): 1}]),
        # Nothing is set aside for a grown child or beside a healthy one.
        (22, True, None),
        (20, False, None),
    ],
)
def test_ssi_beside_a_sister_with_a_prize(monkeypatch, age, sick, changes):
    child = PUPIL | (PERMANENT if sick else {})
    sister = PRIZE | dict(age=age, relation="child", schooling="none")
    mother = dict(age=45, pre_subsidy_rent=7200, employment_income=51000) | JOB
    h = whole(
        "TX",
        RENT | POWER,
        mother,
        child,
        sister,
        parent_of=(("a", "b"), ("a", "c")),
        dependent_of=(("b", "a"),),
    )
    monkeypatch.setattr(known_faults_v2, "_ssi_or_like_it", lambda *_: True)
    found = asked_again(monkeypatch, "ssi_income", h, Amounts({}), Amounts({}))
    assert found == (bool(changes), changes or [])


@pytest.mark.parametrize("with_it, without, wrong", [(0, 1, True), (1, 1, False)])
def test_wic_and_a_grant_for_tuition(monkeypatch, with_it, without, wrong):
    student = COLLEGE | dict(educational_assistance=900, qualified_tuition_expenses=900)
    h = renter("TX", 18000, PUPIL | dict(age=3, schooling="none"), **student)
    sim, other = (Amounts(dict(is_wic_eligible=bool(x))) for x in (with_it, without))
    found = asked_again(monkeypatch, "uncounted_income", h, sim, other)
    assert found == (wrong, [{("a", "educational_assistance"): 0}])


def test_a_disabled_partner():
    """California and Illinois ask for work, and the engine doesn't see a partner's."""
    h = renter("TX", 0, is_disabled=True, **JOB, **WORKING_PARTNER)
    assert hit("ssi_income", h, None)


@pytest.mark.parametrize("grant, wrong", [(1000, False), (1001, True)])
def test_taxable_scholarship(grant, wrong):
    student = COLLEGE | dict(educational_assistance=grant)
    h = renter("TX", 18000, **student, qualified_tuition_expenses=1000)
    assert hit("taxable_scholarship", h, None) == wrong


@pytest.mark.parametrize("state", ["DE", "ND", "OH", "WV"])
def test_a_partners_line(state_places, state):
    assert hits("state_line", renter(state, 18000, **WORKING_PARTNER))
    assert not hits("state_line", renter(state, 18000))


def test_partners_care_credit():
    partner = PARTNER | dict(partnership_income=9000)
    earned = dict(partnership_self_employment_net_earnings=9000)
    works = partner | earned | dict(works_in_the_business=True)
    for facts, child, wrong in (
        (works, CARE, True),
        (partner, CARE, False),
        (works, PUPIL, False),
        ({}, CARE, False),
    ):
        h = renter("TX", 18000, child, **facts)
        assert hit("partners_care_credit", h, None) == wrong


def test_large_mortgage():
    h = renter("TX", 18000)
    name = "non_deductible_mortgage_interest_tax_unit"
    assert hit("large_mortgage", h, Amounts({name: 5}))
    assert not hit("large_mortgage", h, Amounts({}))


@pytest.mark.parametrize("second, wrong", [(4800, True), (60000, False), (0, False)])
def test_mo_couple(second, wrong):
    """$60,000 and $4,800 make 92.59 and 7.41 percent of the income."""
    one = dict(age=40, marital_history="married")
    first = one | JOB | dict(employment_income=60000, pre_subsidy_rent=7200)
    other = one | dict(relation="spouse")
    other |= dict(employment_income=second) | JOB if second else {}
    h = whole("MO", RENT | POWER, first, other, married_to=(("a", "b"),))
    assert hits("mo_couple", h, simulated(h)) == wrong


def test_a_loss():
    h = with_income(renter("OH", 30000), "a", "rental_income", -100)
    assert hits("state_line", h)


def test_more_rent(more_places):
    adult = dict(age=35, pre_subsidy_rent=7200)
    for help_paid in (100, 0):
        h = whole("NM", RENT | POWER | dict(housing_assistance=help_paid), adult)
        assert hits("state_line", h) == bool(help_paid)


def test_more_states():
    assert hits("minnesota", renter("MN", 90000))
    assert not hits("minnesota", renter("MO", 90000))
    assert hits("disability_kind", renter("MO", 30000, is_disabled=True))
    assert not hits("disability_kind", renter("MO", 30000))


@pytest.mark.parametrize(
    "work",
    [
        CARPENTER,
        LAWYER | dict(sstb_self_employment_income=500),
        PARTNER | dict(partnership_income=500),
        PARTNER | dict(s_corp_income=500),
    ],
)
def test_more_ny_care(work):
    assert hits("ny_care", renter("NY", 30000, CARE, **work))
    assert not hits("ny_care", renter("NY", 30000, PUPIL, **work))
    assert not hits("ny_care", renter("NY", 30000, CARE))


def with_income(h, person, name, amount):
    # The work and investment checks already bar dependent gains and business losses.
    from dataclasses import replace

    from policybench.household_facts_v2 import Fact

    key = "person", (person,), name
    return replace(h, facts={**h.facts, key: Fact(amount, "assumed")})


def test_more_ny_loss():
    h = renter("NY", 30000, CARE, **CARPENTER)
    assert hits("ny_care", with_income(h, "a", "self_employment_income", -500))
    assert not hits("ny_care", renter("NY", 30000, CARE))


def test_more_district_tax():
    work = CARPENTER | LAWYER | PARTNER | dict(works_in_the_business=True)
    work |= dict(
        partnership_income=47000, partnership_self_employment_net_earnings=47000
    )
    for profit in (100000, 100001):
        h = renter("NY", 30000, **work, sstb_self_employment_income=profit)
        assert hits("ny_district_tax", h) == (profit > 100000)


def test_more_nj_college(more_places):
    student = COLLEGE | dict(age=21, relation="child", qualified_tuition_expenses=1000)
    assert hits("nj_college", renter("NJ", 60000, student, age=50))
    assert not hits("nj_college", renter("NJ", 60000, student | dict(age=22), age=50))
    assert not hits("nj_college", renter("NJ", 60000, PUPIL))
    assert not hits(
        "nj_college", renter("NJ", 30000, **(student | dict(relation="self")))
    )


@pytest.mark.parametrize(
    "name", ["long_term_capital_gains", "short_term_capital_gains"]
)
def test_more_losses(name):
    assert hits("nd_losses", renter("ND", 30000, **{name: -100}))
    assert not hits("nd_losses", renter("ND", 30000, **{name: 100}))


@pytest.mark.parametrize("cost", ["other_medical_expenses", "medical_supplies"])
def test_nd_relative(cost):
    payment = dict(social_security_disability=12000)
    payment |= dict(months_receiving_social_security_disability=12)
    links = dict(dependent_of=(("b", "a"),))
    filer = dict(age=45, employment_income=60000, pre_subsidy_rent=7200) | JOB
    for facts, hit in (
        (SENIOR | dict(age=70), True),
        (dict(age=50, is_disabled=True), True),
        (payment | dict(age=50), True),
        (dict(age=50), False),
    ):
        other = facts | {cost: 1000, "relation": "cousin"}
        h = whole("ND", RENT | POWER, filer, other, **links)
        assert hits("nd_relative", h) == hit
        assert not hits("nd_relative", whole("ND", RENT | POWER, filer, other))


def test_more_widows():
    widow = dict(marital_history="widowed", spouse_death_year=2019)
    for age in (57, 58, 64):
        assert hits("co_widowed", renter("CO", 30000, **widow, age=age)) == (age > 57)
    assert not hits("co_widowed", renter("CO", 30000, **SENIOR | widow))
    assert not hits("co_widowed", renter("CO", 30000, age=60))


@pytest.mark.parametrize(
    "shared",
    [
        dict(utilities_in_rent=True),
        POWER | dict(household_other_real_estate_equity=50000),
        POWER | dict(household_rental_property_equity=50000),
        POWER,
    ],
)
def test_more_property_credit(shared):
    for wages in (18000, 18001):
        adult = JOB | dict(age=50, employment_income=wages, pre_subsidy_rent=7200)
        if shared == POWER:
            child = JOB | dict(age=24, relation="child", employment_income=30000)
            h = whole("NY", RENT | shared, adult, child, parent_of=(("a", "b"),))
        else:
            h = whole("NY", RENT | shared, adult)
        assert hits("ny_property_credit", h, simulated(h)) == (wages == 18000)


def test_more_refunds(more_places):
    for included, income in ((True, 12000), (False, 12000), (True, 90000)):
        pension = dict(taxable_private_pension_income=income)
        part_b = dict(medicare_part_b_premium=0)
        h = renter("UT", 0, included=included, age=70, **part_b, **pension)
        assert hits("ut_renters", h, simulated(h)) == (included and income == 12000)


def test_nd_renters():
    payment = dict(social_security_disability=12000)
    payment |= dict(months_receiving_social_security_disability=12)
    for facts in (SENIOR, dict(is_disabled=True), payment):
        assert hits("nd_renters_refund", renter("ND", 0, **facts))
    assert not hits("nd_renters_refund", renter("ND", 30000))
    owner = SENIOR | dict(primary_residence_value=200000, real_estate_taxes=2000)
    assert not hits("nd_renters_refund", whole("ND", OWN, owner))


def test_mo_city_tax(monkeypatch):
    saving = dict(traditional_401k_contributions=3000, ira_active_participant=True)
    for place, city in (
        (("29510", "65000", "63103"), True),
        (("29095", "38000", "64106"), True),
        (("29019", "15670", "65201"), False),
    ):
        monkeypatch.setitem(PLACES, "MO", place)
        assert hits("mo_city_tax", renter("MO", 60000, **saving)) == city
        assert not hits("mo_city_tax", renter("MO", 60000))


def test_nyc_business(monkeypatch):
    for city in (True, False):
        h = renter("NY", 30000, **CARPENTER)
        assert hits("nyc_business", h, Amounts(dict(in_nyc=city))) == city
    assert not hits("nyc_business", renter("NY", 30000), Amounts(dict(in_nyc=True)))


@pytest.mark.parametrize(
    "state, name, amounts",
    [
        ("NY", "ny_yonkers", dict(ny_yonkers_income_tax=-9)),
        ("MT", "mt_elderly_credit", dict(mt_elderly_homeowner_or_renter_credit=9)),
        ("MO", "mo_investment_tax", dict(net_investment_income_tax=9)),
    ],
)
def test_one_amount(more_places, state, name, amounts):
    h = renter(state, 30000)
    assert hits(name, h, Amounts(amounts))
    assert not hits(name, h, Amounts({}))


def test_ny_property_credit_with_help():
    adult = dict(age=50, pre_subsidy_rent=7200)
    for help_paid in (100, 0):
        h = whole("NY", RENT | POWER | dict(housing_assistance=help_paid), adult)
        assert hits("ny_property_credit", h, Amounts({})) == bool(help_paid)


def test_nj_disability(more_places):
    payment = dict(social_security_disability=12000)
    payment |= dict(months_receiving_social_security_disability=12)
    for facts, hit in (
        (dict(is_disabled=True), True),
        (dict(is_incapable_of_self_care=True), True),
        (dict(meets_ssi_disability_criteria=True), True),
        (payment, True),
        (PERMANENT, False),
        (PERMANENT | payment, False),
        ({}, False),
    ):
        assert hits("nj_disability", renter("NJ", 0, **facts)) == hit


def test_ny_pension_age():
    for age, hit in ((58, False), (59, True), (60, False)):
        h = renter("NY", 0, age=age, taxable_401k_distributions=60000)
        assert hits("ny_pension_age", h) == hit
    assert hits("ny_pension_age", renter("NY", 0, age=59, **PENSION))
    assert not hits("ny_pension_age", renter("NY", 60000, age=59))


def test_ny_property_credit_rounds():
    h = renter("NY", 18000, included=True)
    for income, hit in ((18000.35, True), (18000.5, False)):
        amounts = Amounts(dict(adjusted_gross_income=income))
        assert hits("ny_property_credit", h, amounts) == hit


def test_ms_early_withdrawal(more_places):
    for age in (59, 60):
        h = renter("MS", 60000, age=age, taxable_ira_distributions=5000)
        assert hits("early_withdrawal", h) == (age < 60)


def family(state, relation, age, *, wages=30000, own=False, claimed=True, **facts):
    """An adult of 45 with somebody younger or older."""
    row = dict(age=age, relation=relation) | facts
    older = relation == "parent"
    pairs = (("b", "a"),) if older else (("a", "b"),) if own else ()
    return whole(
        state,
        RENT | POWER,
        dict(age=45, pre_subsidy_rent=7200, employment_income=wages) | JOB,
        row,
        parent_of=pairs,
        dependent_of=(("b", "a"),) if claimed else (),
    )


@pytest.mark.parametrize(
    "state, relation, age, own, wrong",
    [
        ("KY", "child", 18, True, False),
        ("KY", "child", 20, True, True),
        ("VT", "child", 20, True, True),
        ("AL", "child", 20, True, False),
        ("AL", "sibling", 30, False, True),
        ("UT", "parent", 64, False, True),
    ],
)
def test_claimed_relatives(more_places, monkeypatch, state, relation, age, own, wrong):
    monkeypatch.setitem(PLACES, "KY", ("21111", "48006", "40202"))
    h = family(state, relation, age, own=own)
    assert hits("claimed_relatives", h) == wrong


@pytest.mark.parametrize(
    "state, age, facts, wrong",
    [
        ("DE", 59, {}, False),
        ("DE", 60, {}, True),
        ("DE", 50, dict(is_blind=True), True),
        ("NM", 64, {}, True),
        ("MI", 64, {}, False),
        ("MI", 64, dict(social_security_retirement=9000), True),
        ("CT", 64, dict(social_security_retirement=9000), True),
        ("ID", 64, dict(medical_supplies=90), True),
        ("ID", 64, dict(social_security_retirement=9000), False),
    ],
)
def test_claimed_person(
    state_places, more_places, monkeypatch, state, age, facts, wrong
):
    monkeypatch.setitem(PLACES, "CT", ("09003", "37000", "06103"))
    relation = "parent" if age > 60 else "sibling"
    assert hits("claimed_person", family(state, relation, age, **facts)) == wrong


def test_a_child_without_a_parent():
    for age, facts, wrong in (
        (18, {}, True),
        (19, {}, False),
        (30, dict(is_disabled=True), True),
        (23, COLLEGE | dict(qualified_tuition_expenses=900), True),
    ):
        h = family("TX", "sibling", age, **facts)
        assert hit("child_without_a_parent", h, None) == wrong
    assert not hit("child_without_a_parent", family("TX", "child", 8, own=True), None)
    for age, relation, wrong in (
        (18, "grandchild", True),
        (19, "grandchild", False),
        (18, "unrelated", False),
    ):
        h = family("TX", relation, age, claimed=False)
        assert hit("child_without_a_parent", h, None) == wrong
    # Relations are to the first person, here the young one.
    for age, relation, wrong in (
        (16, "grandparent", True),
        (18, "cousin", True),
        (19, "grandparent", False),
        (16, "unrelated", False),
    ):
        pupil = dict(age=age, schooling="public high school")
        other = dict(age=50, relation=relation, pre_subsidy_rent=7200)
        h = whole("TX", RENT | POWER, pupil, other)
        assert hit("child_without_a_parent", h, None) == wrong
    mother = dict(age=50, relation="parent", pre_subsidy_rent=7200)
    h = whole("TX", RENT | POWER, pupil, mother, parent_of=(("b", "a"),))
    assert not hit("child_without_a_parent", h, None)


@pytest.mark.parametrize(
    "relation, own, cost, wrong",
    [
        ("cousin", False, 900, True),
        ("unrelated", False, 900, True),
        ("unrelated", False, 0, False),
        ("sibling", False, 900, False),
        ("child", True, 900, False),
    ],
)
def test_care_for_others(relation, own, cost, wrong):
    care = dict(pre_subsidy_childcare_expenses=cost)
    h = family("TX", relation, 8, own=own, **care)
    assert hit("care_for_others", h, None) == wrong


def test_a_claimed_persons_costs():
    for gift in (900, 0):
        h = family("TX", "parent", 64, charitable_cash_donations=gift)
        assert hit("claimed_persons_costs", h, None) == bool(gift)


@pytest.mark.parametrize(
    "age, facts, credit, wrong",
    [
        (18, {}, 9, True),
        (18, {}, 0, False),
        (30, {}, 9, False),
        (30, dict(is_disabled=True), 9, True),
        (23, COLLEGE | dict(qualified_tuition_expenses=900), 9, True),
    ],
)
def test_somebodys_child(age, facts, credit, wrong):
    h = family("TX", "child", age, own=True, claimed=False, **facts)
    sim = SimpleNamespace(calculate=lambda *_: np.array([0, credit]))
    assert hit("somebodys_child", h, sim) == wrong


@pytest.mark.parametrize(
    "first, relation, other, wrong",
    [(45, "child", 18, False), (18, "sibling", 30, True), (25, "sibling", 30, False)],
)
def test_the_first_person_as_somebodys_child(first, relation, other, wrong):
    parent = dict(parent_of=(("a", "b"),)) if relation == "child" else {}
    adult = dict(age=first, pre_subsidy_rent=7200, employment_income=9000) | JOB
    h = whole("TX", RENT | POWER, adult, dict(age=other, relation=relation), **parent)
    sim = SimpleNamespace(calculate=lambda *_: np.array([9, 0]))
    assert hit("somebodys_child", h, sim) == wrong


GRANDMOTHER = dict(parent_of=(("a", "b"), ("b", "c")))


LIMITED = dict(is_disabled=True)


def saver(deposits):
    pay = dict(employment_income=6600, ira_active_participant=True) | JOB
    return pay | dict(traditional_401k_contributions=deposits)


def couple(state, first, second):
    married = dict(marital_history="married")
    return whole(
        state,
        RENT | POWER,
        dict(pre_subsidy_rent=7200) | first | married,
        dict(relation="spouse") | second | married,
        married_to=(("a", "b"),),
    )


def three(state, claimer, *incomes, child=PUPIL, **mother):
    """A grandmother, her daughter and the daughter's child."""
    first, second = (
        dict(age=age, employment_income=income) | (JOB if income else {})
        for age, income in zip((58, 30), incomes, strict=True)
    )
    return whole(
        state,
        RENT | POWER,
        first | dict(pre_subsidy_rent=7200),
        second | dict(relation="child") | mother,
        child | dict(relation="grandchild"),
        dependent_of=(("c", claimer),),
        **GRANDMOTHER,
    )


@pytest.mark.parametrize(
    "claimer, incomes, wrong",
    [
        ("a", (20000, 40000), True),
        ("a", (40000, 40000), True),
        ("a", (40000, 20000), False),
        ("b", (20000, 40000), False),
    ],
)
def test_a_claim_beside_a_parent(claimer, incomes, wrong):
    h = three("TX", claimer, *incomes)
    sim = SimpleNamespace(calculate=lambda *_: np.array(incomes))
    assert hit("claim_beside_a_parent", h, sim) == wrong


@pytest.mark.parametrize("income, wrong", [(0, False), (9000, True)])
def test_a_partners_claim(income, wrong):
    """Whoever is no kin can claim the child only of a parent who files no return."""
    h = whole(
        "TX",
        RENT | POWER,
        dict(age=35, pre_subsidy_rent=7200, employment_income=60000) | JOB,
        dict(age=34, relation="partner", employment_income=income)
        | (JOB if income else {}),
        PUPIL | dict(relation="unrelated"),
        parent_of=(("b", "c"),),
        dependent_of=(("c", "a"),),
    )
    sim = SimpleNamespace(calculate=lambda *_: np.array([60000, income]))
    assert hit("claim_beside_a_parent", h, sim) == wrong


def test_parents_apart():
    assert hit("parents_apart", three("TN", "a", 40000, 20000), None)
    assert not hit("parents_apart", three("TN", "b", 40000, 20000), None)
    assert not hit("parents_apart", three("OH", "a", 40000, 20000), None)
    # Somebody claims mother and child.
    for state, wrong in (("TN", True), ("OH", False)):
        h = three(state, "a", 40000, 0)
        h = replace(h, dependent_of=(("b", "a"), ("c", "a")))
        assert hit("parents_apart", h, None) == wrong
    # Whoever has Medicare can't be in the group for adults.
    pay = dict(social_security_disability=15000)
    pay |= dict(months_receiving_social_security_disability=36)
    mother = PERMANENT | pay | dict(medicare_part_b_premium=0)
    assert hit("parents_apart", three("OH", "a", 40000, 0, **mother), None)
    assert not hit("parents_apart", three("OH", "b", 40000, 0, **mother), None)


@pytest.mark.parametrize("state", ["CA", "CO", "MD"])
@pytest.mark.parametrize(
    "age, income, wages, wrong",
    [
        (18, 9000, 0, True),
        (18, 0, 0, False),
        (18, 0, 5200, True),
        (18, -400, 2600, True),
        (18, 35000, 0, False),
        (30, 9000, 0, False),
    ],
)
def test_a_states_credit_for_somebodys_child(state, age, income, wages, wrong):
    work = dict(employment_income=wages) | JOB if wages else {}
    h = family(state, "child", age, own=True, claimed=False, **work)
    amounts = dict(eitc=[0, 0], adjusted_gross_income=[50000, income])
    sim = SimpleNamespace(calculate=lambda name, _: np.array(amounts[name]))
    assert hit("somebodys_child", h, sim) == wrong


@pytest.mark.parametrize("facts, wrong", [(PERMANENT, False), (LIMITED, True)])
def test_a_grown_child_with_a_condition(monkeypatch, facts, wrong):
    monkeypatch.setitem(PLACES, "KY", ("21111", "48006", "40202"))
    assert hits("claimed_relatives", family("KY", "child", 30, own=True, **facts)) == (
        wrong
    )


@pytest.mark.parametrize(
    "level, free, reduced, wrong",
    [
        (1.30, 0, 1, True),
        (1.30, 1, 0, False),
        (1.31, 0, 1, False),
        (1.85, 0, 0, True),
        (1.86, 0, 0, False),
        # Utah pays for lunch, and breakfast costs the reduced price.
        (1.30, 1, 1, True),
        (1.31, 1, 1, False),
    ],
)
def test_meals_through_medicaid(level, free, reduced, wrong):
    amounts = dict(free_school_meals=free, reduced_price_school_meals=reduced)
    amounts |= dict(is_medicaid_eligible=True, medicaid_income_level=level)
    amounts |= dict(school_meal_categorical_eligibility_months=0)
    sim = Amounts(amounts)
    sim.calculate = lambda name, _: np.full(2, amounts[name])
    assert hit("meals_through_medicaid", renter("TX", 30000, PUPIL), sim) == wrong
    # Food benefits from a later month on make meals free from then on.
    for months in (1, 11, 12):
        amounts["school_meal_categorical_eligibility_months"] = months
        late = wrong or (months < 12 and level < 1.855 and not reduced)
        h = renter("TX", 30000, PUPIL)
        assert hit("meals_through_medicaid", h, sim) == late
    amounts["is_medicaid_eligible"] = False
    assert not hit("meals_through_medicaid", renter("TX", 30000, PUPIL), sim)
    other = renter("TX", 30000, dict(age=3, relation="child"))
    assert not hit("meals_through_medicaid", other, sim)


def test_head_start_goes_by_the_family():
    toddler = dict(age=3)
    sim = Amounts(dict(spm_unit_fpg=25000))
    assert hit("head_start_family", three("TX", "b", 50000, 20000, child=toddler), sim)
    rich = three("TX", "b", 50000, 60000, child=toddler)
    assert not hit("head_start_family", rich, sim)
    yes = Amounts(dict(spm_unit_fpg=25000, is_head_start_eligible=True))
    assert hit("head_start_family", rich, yes)
    assert not hit("head_start_family", three("TX", "b", 50000, 20000), sim)
    # A grown child whom they claim belongs to the family.
    both = renter(
        "TX", 20000, dict(age=3, relation="child"), dict(age=20, relation="child")
    )
    assert not hit("head_start_family", both, sim)


def test_a_students_food():
    student = COLLEGE | dict(qualified_tuition_expenses=900)
    for hours, wrong in ((19, True), (20, False)):
        work = dict(weekly_hours_worked=hours, weeks_worked=52)
        h = three("TX", "b", 20000, 9000, **student | work)
        assert hit("students_food", h, Amounts(dict(spm_unit_fpg=14000))) == wrong
    # The engine's own zero can be wrong, but not with twice the pay of the limit.
    h = three("TX", "b", 20000, 9000, **student | dict(weekly_hours_worked=9))
    for line, wrong in ((13810, True), (13800, False)):
        assert hit("students_food", h, Amounts(dict(spm_unit_fpg=line))) == wrong
    # Homes with somebody of 60 have no such limit.
    rows = dict(h.facts)
    rows["person", ("a",), "age"] = replace(rows["person", ("a",), "age"], value=60)
    assert hit("students_food", replace(h, facts=rows), Amounts({}))
    # Nor have homes with a veteran who is rated totally disabled.
    rated = Amounts(dict(is_usda_disabled=True, spm_unit_fpg=13800))
    assert hit("students_food", h, rated)
    alone = renter("TX", 0, PUPIL, **student)
    brother = renter("TX", 0, PUPIL, dict(age=19, relation="child") | student)
    for h in (alone, brother):
        assert not hit("students_food", h, Amounts(dict(spm_unit_fpg=14000)))


def test_a_disabled_widow():
    benefit = WIDOWED | dict(social_security_survivors=9000)
    for facts, wrong in (
        (PERMANENT | dict(age=50), True),
        (PERMANENT | dict(age=49), False),
        (dict(age=60), False),
    ):
        h = renter("TX", 0, **benefit | facts)
        assert hit("disabled_widow", h, None) == wrong


@pytest.mark.parametrize(
    "amounts, wrong",
    [
        (dict(state_withheld_income_tax=999), True),
        (dict(state_withheld_income_tax=1000), None),
        (dict(tax_unit_itemizes=False), False),
        (dict(state_income_tax_before_refundable_credits=0), False),
        # The state's tax can be zero, and the county's not.
        (
            dict(
                state_income_tax_before_refundable_credits=0,
                local_income_tax_before_refundable_credits=9,
            ),
            True,
        ),
        (dict(state_and_local_sales_tax=0), False),
    ],
)
def test_sales_tax_choice(monkeypatch, amounts, wrong):
    usual = dict(tax_unit_itemizes=True, state_and_local_sales_tax=1000)
    usual |= dict(state_income_tax_before_refundable_credits=900, income_tax=5000)
    sim = Amounts(usual | amounts)
    if wrong is not None:
        assert hit("sales_tax_choice", renter("NE", 60000), sim) == wrong
        return
    # The engine says what the other choice costs or saves.
    monkeypatch.setitem(PLACES, "MD", ("24510", "04000", "21201"))
    monkeypatch.setitem(PLACES, "VA", ("51760", "67000", "23219"))
    sim.tax_benefit_system = None
    for state, other, wrong in (
        ("NE", 4999, True),
        ("NE", 5000, False),
        ("MD", 5149, True),
        ("MD", 5151, False),
        ("VA", 5149, True),
    ):
        seen = taxes(monkeypatch, other)
        assert hit("sales_tax_choice", renter(state, 60000), sim) == wrong
        assert seen == [("tax_unit_itemizes", True), ("state_withheld_income_tax", 0)]


def taxes(monkeypatch, *totals):
    """Simulations that `_simulation` gives one after the other, and what goes in."""
    seen = []

    def simulation(*_):
        sim = Amounts(dict(income_tax=left.pop(0)))
        sim.set_input = lambda name, _, value: seen.append((name, *value.tolist()))
        return sim

    left = list(totals)
    monkeypatch.setattr(known_faults_v2, "_simulation", simulation)
    return seen


@pytest.mark.parametrize(
    "other, with_sales_tax, wrong",
    [(999, 1100, True), (1000, 1000, False), (1100, 999, True)],
)
def test_deductions_choice(monkeypatch, other, with_sales_tax, wrong):
    usual = dict(itemized_taxable_income_deductions=9000, tax_unit_itemizes=False)
    usual |= dict(tax_liability_if_itemizing=940, tax_liability_if_not_itemizing=900)
    usual |= dict(state_income_tax_before_refundable_credits=100)
    now = Amounts(usual | dict(income_tax=900, state_income_tax=100))
    now.tax_benefit_system = None
    seen = taxes(monkeypatch, other, with_sales_tax)
    assert hit("deductions_choice", renter("NE", 60000), now) == wrong
    itemizes = ("tax_unit_itemizes", True)
    assert seen == [itemizes, itemizes, ("state_withheld_income_tax", 0)]
    # Nothing to win: no state tax, no deductions or too much federal tax.
    for change in (
        dict(state_income_tax_before_refundable_credits=0),
        dict(itemized_taxable_income_deductions=0),
        dict(tax_liability_if_itemizing=1001),
    ):
        sim = Amounts(usual | change)
        assert not hit("deductions_choice", renter("NE", 60000), sim)
    assert len(seen) == 3


@pytest.mark.parametrize("other, wrong", [(999, True), (1000, False)])
def test_deductions_of_whoever_itemizes(monkeypatch, other, wrong):
    usual = dict(itemized_taxable_income_deductions=9000, tax_unit_itemizes=True)
    usual |= dict(tax_liability_if_itemizing=900, tax_liability_if_not_itemizing=940)
    usual |= dict(state_income_tax_before_refundable_credits=100)
    now = Amounts(usual | dict(income_tax=900, state_income_tax=100))
    now.tax_benefit_system = None
    seen = taxes(monkeypatch, other)
    assert hit("deductions_choice", renter("NE", 60000), now) == wrong
    assert seen == [("tax_unit_itemizes", False)]


def test_more_states_with_limits(state_places, more_places):
    for cost, wrong in ((3000, False), (3001, True)):
        care = dict(pre_subsidy_childcare_expenses=cost, cdcc_relevant_expenses=3000)
        assert hits("az_subtractions", renter("AZ", 60000), Amounts(care)) == wrong
    for age, wrong in ((86, False), (87, True), (88, False)):
        assert hits("va_birthday", renter("VA", 0, **SENIOR | dict(age=age))) == wrong
    for age, wrong in ((80, False), (81, True)):
        fund = SENIOR | dict(age=age, non_sch_d_capital_gains=900, stock_assets=9000)
        assert hits("mi_investments", renter("MI", 0, **fund)) == wrong
    # A couple has one limit, whoever of them has the income.
    for age, wrong in ((80, False), (81, True)):
        fund = dict(non_sch_d_capital_gains=900, stock_assets=9000)
        h = couple("MI", SENIOR | dict(age=age), SENIOR | dict(age=79) | fund)
        assert hits("mi_investments", h) == wrong
    for loss, wrong in ((-900, True), (0, False)):
        gain = dict(age=35, long_term_capital_gains=9000, stock_assets=90000)
        other = dict(age=35, short_term_capital_gains=loss, stock_assets=9000)
        h = couple("AZ", gain | dict(employment_income=60000) | JOB, other)
        assert hits("az_subtractions", h, Amounts({})) == wrong
    for pension, wrong in ((1499, True), (1500, False)):
        facts = SENIOR | dict(taxable_private_pension_income=pension)
        assert hits("ar_retired", renter("AR", 0, **facts)) == wrong
    for age, wrong in ((61, False), (62, True)):
        h = renter("GA", 0, age=age, unemployment_compensation=900, weeks_unemployed=9)
        assert hits("ga_returns", h, Amounts({})) == wrong
    for taxes, wrong in ((10000, False), (10001, True)):
        sim = Amounts(dict(tax_unit_itemizes=True, real_estate_taxes=taxes))
        assert hits("ga_returns", renter("GA", 60000), sim) == wrong
    for income, wrong in ((12750, False), (12751, True)):
        sim = Amounts(
            dict(adjusted_gross_income=income, nc_standard_or_itemized_deductions=12750)
        )
        monkey = renter("OH", 9000, PUPIL)
        assert known_faults_v2._nc_children(monkey, sim) == wrong


@pytest.mark.parametrize(
    "first, second, wrong",
    [
        (dict(salt_refund_income=2400), {}, False),
        ({}, dict(salt_refund_income=2400), True),
        (dict(salt_refund_income=2400), dict(workers_compensation=12000), False),
        (dict(salt_refund_income=2400), JOB | dict(employment_income=3599), True),
        (dict(salt_refund_income=2400), JOB | dict(employment_income=3600), False),
        (dict(salt_refund_income=900), dict(taxable_private_pension_income=90), True),
        (dict(salt_refund_income=2400), dict(disability_benefits=3599), True),
        (dict(salt_refund_income=2400), dict(disability_benefits=3600), False),
        (dict(salt_refund_income=2400), saver(3001), True),
        (dict(salt_refund_income=2400), saver(3000), False),
        ({}, JOB | dict(employment_income=900), False),
        (CARPENTER, JOB | dict(employment_income=1449), True),
        (CARPENTER, JOB | dict(employment_income=1450), False),
    ],
)
def test_md_amounts(first, second, wrong):
    """Below $1,200 and what the engine splits, it can take the wrong spouse's money."""
    worker = dict(age=40, employment_income=80000) | JOB
    h = couple("MD", worker | first, dict(age=40) | second)
    assert hits("md_amounts", h, Amounts({})) == wrong


@pytest.mark.parametrize("credit, wrong", [(0, True), (900, False)])
def test_mi_homestead(monkeypatch, credit, wrong):
    """A lower taxable value opens the credit for a home worth more than twice the
    limit."""
    sim = Amounts(
        dict(assessed_property_value=200000, mi_homestead_property_tax_credit=credit)
    )
    sim.tax_benefit_system = None
    other = Amounts(dict(mi_homestead_property_tax_credit=900))
    other.set_input = lambda *_: None
    monkeypatch.setattr(known_faults_v2, "_simulation", lambda *_: other)
    assert hits("mi_homestead", renter("MI", 30000), sim) == wrong
    assert not hits("mi_homestead", renter("MI", 30000), Amounts({}))
    for age, resources, hit in ((60, 20999, True), (60, 21000, False), (65, 9, False)):
        facts = WIDOWED | dict(age=age, medicare_part_b_premium=0)
        if age < 65:
            del facts["medicare_part_b_premium"]
        sim = Amounts(dict(mi_household_resources=resources))
        assert hits("mi_homestead", renter("MI", 0, **facts), sim) == hit


@pytest.mark.parametrize("credit, wrong", [(0, False), (9, True)])
@pytest.mark.parametrize(
    "name", ["state_refundable_credits", "state_property_tax_refunds"]
)
def test_shared_rent(monkeypatch, state_places, name, credit, wrong):
    """The rent is shared out among the adults, and an answer that moves is in doubt."""
    seen = []

    def changed(h, sim, facts):
        seen.append({key[1][0]: value for key, value in facts.items()})
        names = "state_refundable_credits", "state_property_tax_refunds"
        names = *names, "state_income_tax_before_refundable_credits"
        return Amounts(dict.fromkeys(names, 0) | {name: credit})

    monkeypatch.setattr(known_faults_v2, "_changed", changed)
    young = dict(age=17, pre_subsidy_rent=7200, employment_income=9000) | JOB
    lodger = dict(age=17, relation="unrelated")
    for h, shares in (
        (family("MI", "sibling", 40, claimed=False), {"a": 3600, "b": 3600}),
        # What a claimed person pays counts for nobody.
        (family("MI", "sibling", 40), {"a": 3600, "b": 0}),
        (whole("MI", RENT | POWER, young, lodger), {"a": 3600, "b": 3600}),
    ):
        assert hits("shared_rent", h, Amounts({})) == wrong
        assert seen.pop() == shares
    assert not hits("shared_rent", family("MI", "child", 8, own=True), Amounts({}))
    assert not seen


def test_cash_aid_beside_ssi():
    """Whoever gets SSI is no part of the family that gets cash aid."""
    h = renter("OH", 0, PUPIL, PERMANENT | dict(age=10, relation="child"))
    for ssi, wrong in ((9, True), (0, False)):
        amounts = dict(tanf=9, ssi=ssi)
        assert hit("cash_aid_income", h, Amounts(amounts)) == wrong
