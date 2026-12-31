"""Compare the pinned engine with the v2 rules on invented, checked homes."""

import subprocess
import sys

import pytest

from policybench.answers_v2 import KnownFault, key
from policybench.engine_situation_v2 import published_system, situation
from policybench.household_facts_v2 import engine_inputs
from policybench.known_faults_v2 import found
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
    checked(renter("ND", 0, **facts), "nd_renters_refund")


def test_ne_refundable_ctc():
    first = dict(age=3, relation="child", pre_subsidy_childcare_expenses=2400)
    second = dict(age=2, relation="child")
    sim = checked(renter("NE", 60000, first, second), "ne_refundable_ctc", "state_line")
    assert sim.calculate("ne_refundable_ctc", 2026)[0] == 2 * 2000.0000
    paid = sum(c.get("pre_subsidy_childcare_expenses", 0) > 0 for c in (first, second))
    assert paid * 2000 == 2000.0000
    checked(renter("NE", 60000, first, first | dict(age=2)), "state_line")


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
    checked(whole("NJ", RENT | POWER, mother | job, son, **parents), "shared_plan")
    checked(whole("TX", RENT | POWER, mother | job, son, **parents))


@pytest.mark.parametrize("disability, faults", [(True, ["shared_plan"]), (False, [])])
def test_a_plan_for_somebody_with_a_disability(monkeypatch, disability, faults):
    """New York's Medicaid takes off what a disabled person pays for insurance, also
    where nobody gets a benefit that SNAP looks at."""
    monkeypatch.setitem(PLACES, "NY", ("36083", "75484", "12180"))
    mother = dict(age=50, employment_income=90000, pre_subsidy_rent=12000) | JOB
    mother |= dict(coverage="direct", health_insurance_premiums=6000)
    son = dict(age=24, relation="child", coverage="member", plan_holder="a")
    son |= dict(disability_benefits=23000, meets_ssi_disability_criteria=disability)
    links = dict(parent_of=(("a", "b"),))
    checked(whole("NY", RENT | POWER, mother, son, **links), *faults)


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
    [(62, 50, 22000, ["shared_plan"]), (50, 66, 22000, ["shared_plan"])]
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


@pytest.mark.parametrize("interest,faults", [(930, ["ca_tanf_october"]), (947, [])])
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
        "ID": ("16001", "08830", "83702"),
        "IA": ("19153", "21000", "50309"),
        "MA": ("25025", "07000", "02108"),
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
    checked(renter("CA", 200000, other_medical_expenses=160000), FUNDS, "ca_return")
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
    for balance, faults in [(250001, ["ca_return"]), (250000, [])]:
        loan = dict(second_home_mortgage_balance=balance)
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
        dict(fsla_overtime_premium=2000, weekly_hours_worked=45, is_paid_hourly=True),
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


def test_state_in_private_school():
    checked(renter("IN", 60000, PRIVATE), "in_private_school")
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


@pytest.mark.parametrize("plan", ["ira", "401k", "403b"])
def test_state_me_early_withdrawal(plan):
    money = {f"taxable_{plan}_distributions": 5000}
    checked(renter("ME", 60000, age=59, **money), "me_early_withdrawal")
    checked(renter("ME", 60000, age=60, **money))


def test_state_mi_cash_aid():
    checked(renter("MI", 0, PUPIL), "mi_cash_aid")
    checked(renter("MI", 30000, PUPIL))


DIVORCED = dict(marital_history="divorced", divorce_year=2020)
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
        ("CO", "social_security_disability", {}),
        ("ID", "workers_compensation", {}),
        ("AR", "non_sch_d_capital_gains", dict(stock_assets=5000)),
        ("AL", "fsla_overtime_premium", dict(weekly_hours_worked=45)),
        ("CA", "alimony_income", DIVORCED),
        ("CA", "alimony_expense", DIVORCED),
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
        ("LA", "pre_subsidy_childcare_expenses", {}),
    ],
)
def test_state_line(state_places, state, name, facts):
    from policybench.known_faults_v2 import _state_line

    for amount in (100, 0):
        adult = dict(age=35, employment_income=18000, pre_subsidy_rent=7200) | JOB
        if name == "pre_subsidy_childcare_expenses":
            home = renter(state, 18000, PUPIL | {name: amount})
        else:
            adult |= facts | {name: amount}
            if name == "social_security_disability":
                adult["months_receiving_social_security_disability"] = int(amount > 0)
            home = whole(state, RENT | POWER, adult)
        assert _state_line(home, None) == bool(amount)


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
STOCK = dict(stock_assets=5000)
CARE = PUPIL | dict(pre_subsidy_childcare_expenses=1200)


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
        ("NJ", dict(is_disabled=True)),
        ("NJ", dict(meets_ssi_disability_criteria=True)),
        ("NJ", PERMANENT),
        ("MO", CARPENTER),
        ("MO", LAWYER | dict(sstb_self_employment_income=100)),
        ("MO", PARTNER | dict(partnership_income=100)),
        ("MO", PARTNER | dict(s_corp_income=100)),
        ("NM", dict(educator_expense=100)),
        ("MS", dict(bond_assets=5000, tax_exempt_interest_income=100)),
        ("MS", STOCK | dict(non_qualified_dividend_income=100)),
    ],
)
def test_more_lines(more_places, state, facts):
    wages = 12000 if facts.get("meets_ssi_disability_criteria") else 30000
    assert hits("state_line", renter(state, wages, **facts))
    assert not hits("state_line", renter(state, wages))


@pytest.mark.parametrize("state", ["NE", "NM"])
def test_more_care(more_places, state):
    assert hits("state_line", renter(state, 30000, CARE))
    assert not hits("state_line", renter(state, 30000, PUPIL))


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


@pytest.mark.parametrize(
    "change",
    [dict(educational_assistance=100), dict(finished_four_years_of_college=True)],
)
def test_more_ny_tuition(change):
    student = COLLEGE | dict(qualified_tuition_expenses=1000)
    assert hits("ny_tuition", renter("NY", 30000, **(student | change)))
    assert not hits("ny_tuition", renter("NY", 30000, **student))
    student["qualified_tuition_expenses"] = 0
    assert not hits("ny_tuition", renter("NY", 30000, **(student | change)))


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


@pytest.mark.parametrize("state", ["ND", "MT"])
@pytest.mark.parametrize(
    "name, amount",
    [
        ("long_term_capital_gains", -100),
        ("short_term_capital_gains", 100),
        ("qualified_dividend_income", 100),
        ("non_sch_d_capital_gains", 100),
    ],
)
def test_more_gains(more_places, state, name, amount):
    income = STOCK | {name: amount}
    h = renter(state, 30000, PUPIL | STOCK)
    assert hits("dependents_gains", with_income(h, "b", name, amount))
    assert not hits("dependents_gains", renter(state, 30000, PUPIL, **income))


@pytest.mark.parametrize("facts", [SENIOR, dict(is_disabled=True), PERMANENT])
def test_more_relative(facts):
    costs = dict(other_medical_expenses=600)
    assert hits("nd_relative", renter("ND", 12000, PUPIL, **facts, **costs))
    assert not hits("nd_relative", renter("ND", 12000, **facts, **costs))
    assert not hits("nd_relative", renter("ND", 12000, PUPIL, **facts))
    assert not hits("nd_relative", renter("ND", 12000, PUPIL, **costs))


@pytest.mark.parametrize("state", ["CO", "PA", "UT"])
def test_more_widows(more_places, state):
    widow = dict(marital_history="widowed", spouse_death_year=2019)
    for age in (66, 67):
        person = SENIOR | widow | dict(age=age)
        assert hits("young_widows", renter(state, 30000, **person)) == (age < 67)
    assert not hits("young_widows", renter(state, 30000, **SENIOR))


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


@pytest.mark.parametrize(
    "wages, interest, fault",
    [(18000, 4401, True), (18000, 4400, False), (90000, 4401, False)],
)
def test_more_investment_income(wages, interest, fault):
    h = renter(
        "MO", wages, PUPIL, bank_account_assets=90000, taxable_interest_income=interest
    )
    assert hits("mo_investment_income", h, simulated(h)) == fault


@pytest.mark.parametrize(
    "state, name", [("ND", "nd_renters_refund"), ("UT", "ut_rent_with_utilities")]
)
def test_more_refunds(more_places, state, name):
    for included, income in ((True, 12000), (False, 12000), (True, 90000)):
        h = renter(
            state,
            0,
            included=included,
            age=70,
            medicare_part_b_premium=0,
            taxable_private_pension_income=income,
        )
        assert hits(name, h, simulated(h)) == (
            income == 12000 and (included or state == "ND")
        )
