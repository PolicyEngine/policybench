"""Homes for which policyengine-us 2.276.19 can't give right answers.

Each fault is one that a reader found and that the engine's maintainers have on their
list, or a point where the engine follows another rule than the question states or
takes an amount that the text doesn't give. When a newer engine is pinned, run one home
for each before you take it out.
"""

from collections.abc import Callable
from dataclasses import dataclass, replace
from functools import cache
from math import ceil
from operator import itemgetter

from .answers_v2 import ANSWERS, values
from .fact_spec_v2 import EARNED, person_facts, unit_facts, units
from .family_facts_v2 import YOUNGER
from .health_facts_v2 import PERMANENT, disabled, mothers
from .retirement_facts_v2 import KIND, OUT, TAXABLE
from .spending_facts_v2 import BALANCE, COUNT, PROPERTY, VALUE

BUSINESS = (
    "self_employment_income",
    "sstb_self_employment_income",
    "partnership_s_corp_income",
)
NO_LOCAL_TAX = next(a.not_in for a in ANSWERS if a.name == "local_income_tax")

STATE_LINES = {
    # AR1000ADJ 17, N-11 A-6, 1299-C 5740, IN Sch 6 861, IA Sch 1 19ee,
    # K-91, 502SU tt, NM 7-2-41, IT-225 A-101, ORC 5747.01(A)(31), Schedule UE and
    # Virginia's code 118. Also Alabama's Schedule A 20, Schedule CA, D.C. Code
    # 47-1803.04(e)(1) and South Carolina's credit for teachers.
    "educator_expense": tuple(
        "AL AR CA DC HI IL IN IA KS MD NM NY OH PA SC VA".split()
    ),
    "unreimbursed_business_employee_expenses": ("PA",),
    # Form 40, Colorado's pension subtraction, and R.S. 47:44.1(B), where the engine
    # takes a blind person's exemption for granted. Ohio, South Carolina,
    # Vermont, Virginia and Wisconsin ask for more about the plan or the disability, and
    # so do New Jersey (NJ-2440), New York, Iowa, Indiana and Arkansas, whose exemption
    # is for employers' plans.
    "disability_benefits": tuple("AL AR CO IA IN LA NJ NY OH SC VA VT WI".split()),
    # Colorado's Disability Assistance Credit goes to whoever can't work and gets the
    # full benefit of any plan for it. ID Form 39R 20 takes off premiums.
    "social_security_disability": ("CO",),
    "meets_ssi_disability_criteria": ("CO",),
    "is_veteran": ("NJ",),
    "va_rated_totally_disabled": ("CO", "KS"),
    # Some of it doesn't count for Colorado's rebate. The District leaves out $10,000 of
    # other income for some who get it, D.C. Code 47-1803.02(a)(2)(V).
    "veterans_benefits": ("CO", "DC"),
    "workers_compensation": ("CO", "ID"),
    # Form 40, AR1000F and SC1040 capital gains
    "non_sch_d_capital_gains": ("AL", "AR", "MT", "ND", "NJ", "SC"),
    "fsla_overtime_premium": ("AL",),  # Form 40 overtime exclusion
    # Schedule CA for agreements of 2019 to 2025, NY Tax Law 612(w) and AR1000ADJ 12
    "alimony_income": ("CA", "NY"),
    "alimony_expense": ("AR", "CA", "NY"),
    "traditional_ira_contributions": ("AR",),  # AR1000ADJ 3
    # AR1000ADJ 5 and 6, and Pennsylvania's Schedule O 6 and 7.
    "health_savings_account_deposits": ("AR", "PA"),
    "student_loan_interest": ("AR", "PA"),
    # A prize for skill is in no class of income, or $300 come off (MCL 206.510(1)).
    "miscellaneous_income": ("MI", "PA"),
    # AR1075, Kentucky education credit, G.L. c. 62, s. 3(B)(a)(11), NJ-1040 37c and
    # Schedule SB 8. New York leaves out some fees (Tax Law 606(t)).
    "qualified_tuition_expenses": ("AR", "KY", "MA", "NJ", "NY", "WI"),
    "educational_assistance": ("MI",),  # It counts for the homestead credit.
    # A credit for parents who pay it, Tax Law 606(d-1) and D.C. Code 47-1806.04(g).
    "child_support_expense": ("DC", "NY"),
    # Wisconsin's credit leaves out a second home in another state.
    "second_residence_mortgage_interest": ("WI",),
    # G.L. c. 62, s. 3(B)(a)(13). Vermont's credit follows a federal floor of 2026.
    "charitable_non_cash_donations": ("MA", "VT"),
    "charitable_cash_donations": ("VT",),
    # Utah's exemption from tax and Vermont's minimum tax, 32 V.S.A. 5822(a)(6). The
    # engine takes it off twice in Georgia and Delaware. In Maryland it gives half to
    # each spouse and lacks the extra subtraction above $100,000, or $150,000 for
    # couples (Worksheet 13C).
    "us_govt_interest_person": ("DE", "GA", "MD", "UT", "VT"),
    "salt_refund_income": ("HI", "UT"),
    # MCL 206.30(8), ORC 5747.055, 61 Pa. Code 101.6 and Hawaii's N-11 13: only after
    # somebody retired.
    "taxable_401k_distributions": ("HI", "MI", "OH", "PA"),
    "taxable_403b_distributions": ("HI", "MI", "NJ", "OH", "PA"),
    # New Jersey and Massachusetts tax what their own rules leave of it (NJ-1040 20a
    # and 20b, Schedule X). Oklahoma counts only a Roth IRA's earnings for a credit.
    "taxable_ira_distributions": ("MA", "NJ", "OH"),
    "tax_exempt_ira_distributions": ("NJ", "OK"),
    # Three states leave out of the income for a credit what somebody paid in.
    "tax_exempt_private_pension_income": ("MI", "MO", "MT", "NJ"),
    # Ohio's lower rate for business income asks who runs or owns 20% of it. The
    # District taxes large rents and some businesses by themselves, and gives owners a
    # credit for it, D.C. Code 47-1806.18.
    "rental_income": ("DC", "OH"),
    "s_corp_shareholder_medicare_wages": ("OH",),
    # Lines for earned income leave it out, such as North Dakota's marriage credit.
    "partnership_self_employment_net_earnings": ("DE", "ND", "OH", "WV"),
    # NY Tax Law 612(c)(39). Oregon's lower rate asks for the hours of employees.
    "w2_wages_from_qualified_business": ("NY", "OR"),
    # DC child care credits and Louisiana's credit order, R.S. 47:1675(B). New Mexico's
    # credit goes by days, and the engine doesn't see that a partner works. In
    # Arkansas the credit goes by whether the state approved the center's teaching.
    "pre_subsidy_childcare_expenses": ("AR", "DC", "LA", "NM"),
    "housing_assistance": ("NM",),  # The rebate counts the full rent.
    "tip_income": ("HI", "NY"),  # N-11 for itemizers, Tax Law 612(c)(48)
    # Missouri's business deduction and New York's separate S election.
    "s_corp_income": ("DC", "MO", "NY"),
    "self_employment_income": ("DC", "MO"),
    "sstb_self_employment_income": ("DC", "MO"),
    "partnership_income": ("DC", "MO"),
    # The engine taxes the home state's own bonds, or Iowa does and the engine doesn't.
    # In Georgia it counts the interest as retirement income.
    "tax_exempt_interest_income": tuple("AL AR GA IA MS VT".split()),
    "survivor_benefits": ("NM",),
    "non_qualified_dividend_income": ("MS",),
}


@dataclass(frozen=True)
class Fault:
    name: str
    states: tuple[str, ...]
    reason: str
    where: str
    hits: Callable


def _simulation(h, system, change=None):
    from policyengine_us import Simulation

    from .engine_situation_v2 import situation
    from .household_facts_v2 import engine_inputs

    data = situation(h, engine_inputs(h), system.variables)
    data = change(data) if change else data
    return Simulation(situation=data, tax_benefit_system=system)


def _months(h):
    return [f"{h.year}-{month:02}" for month in range(1, 13)]


def _ok(h, sim):
    if not sim.calculate("tanf", h.year).any():
        return False
    for period in _months(h):
        if sim.calculate("tanf", period).any():
            members = sim.calculate("ok_tanf_is_assistance_unit_member", period)
            credits = sim.calculate("ok_stc", h.year)
            for group, credit in zip(units(h, "tax_unit"), credits, strict=True):
                if credit and any(members[h.people.index(p)] for p in group):
                    return True
    return False


# The engine has a premium three times, for different readers.
PREMIUMS = (
    "health_insurance_premiums",
    "health_insurance_premiums_without_medicare_part_b",
    "other_health_insurance_premiums",
)


def _paid_by_credit(h, sim):
    """The home as if the premium tax credit paid the whole premium of each plan that
    somebody bought on the Marketplace, or None without such a plan."""
    bought = sim.calculate("has_marketplace_health_coverage_at_interview", h.year)
    if not bought.any():
        return None
    other = _simulation(h, sim.tax_benefit_system)
    for name in PREMIUMS:
        other.set_input(name, h.year, sim.calculate(name, h.year) * ~bought)
    return other


def _bought(h, sim, other):
    """The most and the least that each return can get of the premium tax credit.

    The engine gives what a benchmark plan would bring, whether or not somebody bought
    one. The real credit is never more than the plans cost (26 CFR 1.36B-3(d)(1)). If
    only some of those who could bought a plan, it is for them alone. For people who
    work for themselves it rests on the premium that they deduct, so both ends count.
    """
    import numpy as np

    credit = np.maximum(
        *(s.calculate("assigned_aca_ptc", h.year) for s in (sim, other))
    )
    could, too = (s.calculate("is_aca_ptc_eligible", h.year) for s in (sim, other))
    could = could | too  # Not in place, because the engine keeps its arrays.
    bought = sim.calculate("has_marketplace_health_coverage_at_interview", h.year)
    premiums = sim.calculate(PREMIUMS[1], h.year) * bought
    most, least = np.zeros_like(credit), np.zeros_like(credit)
    for unit, group in enumerate(units(h, "tax_unit")):
        people = [h.people.index(p) for p in group]
        if any(bought[i] and could[i] for i in people):
            most[unit] = min(credit[unit], sum(premiums[i] for i in people))
            if all(bought[i] or not could[i] for i in people):
                least[unit] = most[unit]
    return most, least


def _oregon(h, sim):
    credit = sim.calculate("assigned_aca_ptc", h.year)
    other = _paid_by_credit(h, sim)
    ends = _bought(h, sim, other) if other else (0 * credit,)
    for real in ends:
        if (real == credit).all():
            continue
        # Reapply the subtraction's cap and credit floors with the real credit.
        actual = _simulation(h, sim.tax_benefit_system)
        actual.set_input("assigned_aca_ptc", h.year, real)
        if _tax_changes(h, sim, actual, "or"):
            return True
    return False


def _premiums(h, sim):
    """Whether it matters that the credit pays part of the premium of a bought plan.

    That part can't be deducted (26 U.S.C. 280C(g)). How much it is depends on the
    deduction, so this compares the whole premium with none.
    """
    other = _paid_by_credit(h, sim)
    if not other:
        return False
    people = person_facts(h)
    returns = {p: group for group in units(h, "tax_unit") for p in group}
    if any(
        row.get("plan_holder") and returns[row["plan_holder"]] != returns[p]
        for p, row in people.items()
        if people.get(row.get("plan_holder"), {}).get("coverage") == "marketplace"
    ):
        # Each return's credit then rests on a share of the plan's price, which the
        # engine doesn't work out (26 CFR 1.36B-3(h)).
        return True
    sims = sim, other
    if not any(s.calculate("assigned_aca_ptc", h.year).any() for s in sims):
        return False
    if h.state in ("AL", "MO"):
        # They also take the credit off the federal tax that can be deducted.
        return True
    return _medicaid_changes(h, sim, other) or _dollars_change(h, sim, other)


@cache
def _wisconsins_law():
    """The rules without the printed table of standard deductions."""
    from .engine_situation_v2 import published_system

    law = published_system().clone()
    p = law.parameters.gov.states.wi.tax.income.deductions.standard.table.applies
    p.update(period="2026", value=False)
    return law


def _wisconsin(h, sim):
    """Whether the printed table of standard deductions gives another tax than the
    formula in the law (Wis. Stat. 71.05(22))."""
    return _tax_changes(h, sim, _simulation(h, _wisconsins_law()), "wi")


def _tax_changes(h, sim, other, state):
    for suffix in ("income_tax_before_refundable_credits", "refundable_credits"):
        name = f"{state}_{suffix}"
        old, new = (float(s.calculate(name, h.year).sum()) for s in (sim, other))
        if abs(round(old * 100) - round(new * 100)) > 50:
            return True
    return False


def _nd_renters_refund(h, sim):
    # Form SFN 24777 counts rent, utilities and income in other ways.
    return h.facts["household", (), "tenure"].value == "RENTED" and any(
        row["age"] >= 65 or disabled(row) or row["social_security_disability"]
        for row in person_facts(h).values()
    )


def _ne(h, sim):
    # Only children in licensed care or in poverty bring it, and the state stops at a
    # total for the year.
    return bool(sim.calculate("ne_refundable_ctc", h.year).any())


def _meals(h, sim):
    people = person_facts(h)
    schools = [people[p]["schooling"] for p in h.people]
    if not any(s.startswith("private ") for s in schools):
        return False
    from .engine_situation_v2 import december_data, december_system

    # SD, SC and HI change during 2026. Compare the two December answers
    # after keeping public pupils' actual tiers and restoring private pupils'.
    dec = _simulation(h, december_system(), december_data)
    year = h.year
    income = dec.calculate("school_meal_countable_income", year)[0]
    fpg = float(dec.calculate("school_meal_fpg", year)[0])
    category = dec.calculate("is_school_meal_categorically_eligible", year)
    attending = dec.calculate("is_in_k12_school", year)
    tiers = [
        dec.calculate(f"school_meal_child_{meal}_tier", year).decode_to_str()
        for meal in ("breakfast", "lunch")
    ]
    expected = set()
    for i, school in enumerate(schools):
        if not attending[i]:
            continue
        if not school.startswith("private "):
            expected.update(t[i] for t in tiers)
        elif category[i] or income <= ceil(1.30 * fpg):
            expected.add("FREE")
        elif income <= ceil(1.85 * fpg):
            # Hawaii's expanded limit is department-only, its copay rule isn't.
            expected.add("FREE" if h.state == "HI" else "REDUCED")
    return any(
        bool(dec.calculate(name, year).any()) != (tier in expected)
        for name, tier in (
            ("free_school_meals", "FREE"),
            ("reduced_price_school_meals", "REDUCED"),
        )
    )


def _ga(h, sim):
    people = person_facts(h)
    income = sim.calculate("medicaid_income_level", h.year)
    covered = sim.calculate("is_medicaid_eligible", h.year)
    for i, p in enumerate(h.people):
        row = people[p]
        if covered[i] or income[i] > 1 or not 19 <= row["age"] <= 64:
            continue
        # Since October 2025, whoever cares for a child under six qualifies too.
        if any(
            people[child]["age"] < 6 for parent, child in h.parent_of if parent == p
        ):
            return True
        hours = row["weekly_hours_worked"] * row["weeks_worked"]
        school = row["schooling"]
        # School attendance is full time. College facts give enrollment
        # bands, so allow for combined work and study in the partial bands.
        if hours >= 80 * 12 or "school" in school or school == "college full time":
            return True
        if school == "college at least half time":
            return True
        if school == "college less than half time" and hours >= 40 * 12:
            return True
    return False


def _tn(h, sim):
    # The ordinary limits, 142% for ages 1 to 5 and 133% for ages 6 to 18, with the
    # five points that the income test disregards.
    income = sim.calculate("medicaid_income_level", h.year)
    covered = sim.calculate("is_medicaid_eligible", h.year)
    return any(
        bool((covered & sim.calculate(name, h.year) & (income > limit)).any())
        for name, limit in (
            ("is_young_child_for_medicaid", 1.47),
            ("is_older_child_for_medicaid", 1.38),
        )
    )


def _aid(sim, period, income, most, *tests):
    """Whether a home could get cash aid of up to `most`, which the engine may miss."""
    passes = sim.calculate(income, period) < most
    for name, when in tests:
        passes &= sim.calculate(name, when)
    return bool(passes.any())


def _ny(h, sim):
    if sim.calculate("in_nyc", h.year).any():
        return False
    names = (
        "pre_subsidy_rent",
        "real_estate_taxes",
        "homeowners_association_fees",
        "mortgage_payments",
        "homeowners_insurance",
    )
    cost = sum(sim.calculate(n, h.year, map_to="spm_unit") for n in names) / 12
    if not cost.any():
        return False
    # No county's schedule gives more than the cost itself.
    most = _simulation(h, sim.tax_benefit_system)
    for month in _months(h):
        most.set_input("ny_tanf_shelter_allowance", month, cost)
    return _cash_aid(h, most)


def _ca(h, sim):
    import numpy as np

    year = h.year
    october = sim.tax_benefit_system.parameters(f"{year}-10-01")
    p = october.gov.states.ca.cdss.tanf.cash.monthly_payment
    size = sim.calculate("ca_tanf_assistance_unit_size", year)
    exempt = np.where(sim.calculate("ca_tanf_exempt", year), "exempt", "non_exempt")
    region = p.region1 if sim.calculate("ca_tanf_region1", year).any() else p.region2
    most = region[exempt][np.clip(size, 1, p.max_au_size).astype(int)] * 12
    # The income test for a new case and the test of what a home owns are left out:
    # their limits rise in July.
    return _cash_aid(h, sim) or _aid(
        sim,
        year,
        "ca_tanf_countable_income_recipient",
        most * (size > 0),
        ("is_demographic_tanf_eligible", f"{year}-01"),
    )


def _hi(h, sim):
    p = sim.tax_benefit_system.parameters(f"{h.year}-01-01").gov.states.hi.dhs.tanf
    left = 1 - p.standard_of_assistance.mandatory_work_reduction
    return any(
        _aid(
            sim,
            month,
            "hi_tanf_countable_income",
            sim.calculate("hi_tanf_maximum_benefit", month) / left,
            ("hi_tanf_eligible", month),
        )
        for month in _months(h)
    )


def _ar(h, sim):
    import numpy as np
    from policyengine_us.variables.gov.states.ar.tax.income import ar_income_tax_helpers

    system = sim.tax_benefit_system
    rates = system.parameters(f"{h.year}-01-01").gov.states.ar.tax.income.rates.main
    exact = _simulation(h, system)
    # Let the engine choose the filing method again and apply the credits.
    for method in ("joint", "indiv"):
        base = sim.calculate(f"ar_taxable_income_{method}", h.year).astype(float)
        tax = np.maximum(0, ar_income_tax_helpers.ar_main_income_tax(base, rates))
        if method == "joint":
            low = sim.calculate("ar_low_income_tax_joint", h.year)
            use_low = [
                sum(tax[h.people.index(p)] - low[h.people.index(p)] for p in group) > 0
                for group in units(h, "tax_unit")
            ]
            exact.set_input("ar_uses_low_income_tax_tables", h.year, use_low)
            tax = np.minimum(tax, low)
        name = f"ar_income_tax_before_non_refundable_credits_{method}"
        exact.set_input(name, h.year, tax)
    return _tax_changes(h, sim, exact, "ar")


def _cash_aid(h, sim):
    return bool(sim.calculate("tanf", h.year).any())


def _hi_utilities(h, sim):
    for period in _months(h):
        kind = sim.calculate("snap_utility_allowance_type", period).decode_to_str()
        passes = [
            sim.calculate(name, period).any()
            for name in (
                "meets_snap_gross_income_test",
                "meets_snap_categorical_eligibility",
            )
        ]
        if (kind == "SUA").any() and any(passes):
            return True
    return False


OWNED = ("partnership_income", "s_corp_income")
GAINS = "short_term_capital_gains", "long_term_capital_gains", "non_sch_d_capital_gains"
PARTNERS = "partnership_self_employment_net_earnings"
# Kinds of income that some list for cash aid lacks, or counts although the state leaves
# them out, such as bank interest in Florida. A family with cash aid has to hand child
# support over to the state, and the text doesn't say what became of it.
CASH_AID_INCOME = (
    *OWNED,
    "workers_compensation",
    "disability_benefits",
    *OUT,
    "child_support_received",
    "alimony_income",
    "taxable_interest_income",
    "tax_exempt_interest_income",
    "qualified_dividend_income",
    "non_qualified_dividend_income",
    "rental_income",
    "miscellaneous_income",
    *GAINS,
)
# Unemployment benefits that come off the grant, and payments for a disability.
CASH_AID_IN_A_STATE = {
    "IL": ("social_security_disability", "veterans_benefits"),
    "RI": ("veterans_benefits",),
    "TN": ("unemployment_compensation",),
    "WY": ("veterans_benefits",),
}
# These leave out more or less of the wages than the engine: for the first months, for
# new families, in a new job or in the state's work program. For a new family the
# engine's rule is no stricter than theirs, so its zero stands, except in Nevada.
CASH_AID_WAGES = "AL CO KS LA NV VA".split()
WAGES, *PROFITS = EARNED[:3]
PENSIONS = (
    "unemployment_compensation",
    "social_security_retirement",
    "social_security_disability",
    "social_security_survivors",
    "social_security_dependents",
    "taxable_private_pension_income",
    "tax_exempt_private_pension_income",
    "veterans_benefits",
    "survivor_benefits",
    "financial_assistance",
)
SAVINGS = "bank_account_assets", "stock_assets", "bond_assets"
# What comes off pay before income tax.
BEFORE_TAX = (
    "traditional_401k_contributions",
    "pre_tax_health_insurance_premiums",
    "health_savings_account_payroll_contributions",
)
# They cover few or no adults but the parents of children.
FEW_ADULTS = "AL FL GA KS MS SC TN TX WY".split()
SCHOOL = "high school"
# SSI's list lacks prizes and the profit of partners and shareholders. Child support is
# the child's income (POMS SI 00830.420), and money from an account that SSI counts as
# property is none.
SSI_INCOME = (*OWNED, *OUT, "child_support_received", "miscellaneous_income")


def _any(rows, *names):
    return any(row.get(name, 0) > 0 for row in rows for name in names)


def _has(h, *names):
    return _any(person_facts(h).values(), *names)


def _cut(person, row, names, half=False):
    """These incomes of one person cut in half or to a dollar. A dollar stays, because
    Georgia asks who gets such a benefit."""
    return {
        ("person", (person,), name): row[name] / 2 if half else min(row[name], 1)
        for name in names
        if row[name] > 0
    }


def _after_support(person, row, names):
    """The incomes of somebody who pays child support, without what it takes of them."""
    left, facts = row["child_support_expense"], {}
    for name in names:
        if left and row[name] > 0:
            paid = min(left, row[name])
            facts["person", (person,), name] = row[name] - paid
            left -= paid
    return facts


def _lower(facts, more):
    for key, value in more.items():
        facts[key] = min(value, facts.get(key, value))


def _changed(h, sim, facts):
    facts = {key: replace(h.facts[key], value=value) for key, value in facts.items()}
    return _simulation(replace(h, facts={**h.facts, **facts}), sim.tax_benefit_system)


def _families(h):
    """The parents and the members of each family with a child under 18 or still at
    school at 18. Many states pay cash aid to it, and in many of them the engine takes
    the whole home for it."""
    families = []
    for child, row in person_facts(h).items():
        if row["age"] < 18 or (row["age"] == 18 and row["schooling"].endswith(SCHOOL)):
            parents = {parent for parent, other in h.parent_of if other == child}
            if row.get("relation") == "stepchild":
                parents.discard(h.people[0])
            members = parents | {child}
            for family in [f for f in families if f[0] & parents]:
                families.remove(family)
                parents, members = parents | family[0], members | family[1]
            families.append((parents, members))
    return families


def _cash_aid_income(h, sim):
    """Whether cash aid rests on an income in doubt. The engine's zero can be wrong too,
    so a family with little pay is asked for again with less or a dollar of it."""
    people = person_facts(h)
    names = *CASH_AID_INCOME, *CASH_AID_IN_A_STATE.get(h.state, ())
    every = WAGES, *PROFITS, *names, *PENSIONS
    doubts = {}
    for person, row in people.items():
        _lower(doubts, _cut(person, row, names))
        # Many states take a flat share off a business, 50 percent at most.
        _lower(doubts, _cut(person, row, PROFITS, half=True))
        # Some take off child support that somebody pays, such as Ohio.
        _lower(doubts, _after_support(person, row, every))
        # Most leave out what a pupil earns, and Maryland what any child does.
        pupil = row["age"] < 20 and row["schooling"] != "none"
        if row["age"] < 18 or pupil or h.state == "NV":
            _lower(doubts, _cut(person, row, (WAGES, *PROFITS)))
    paid = h.state in CASH_AID_WAGES and _has(h, WAGES)
    # Whoever gets SSI is no part of the family (as in Ohio's r. 5101:1-23-10(F)(3)).
    # In many states the engine counts such a person and the income.
    ssi = sim.calculate("ssi", h.year)
    with_ssi = {p for p, amount in zip(h.people, ssi, strict=False) if amount > 0}
    families = [
        (parents, set(people) - members | with_ssi) for parents, members in _families(h)
    ]
    if not families or not (doubts or paid or any(others for _, others in families)):
        return False
    if sim.calculate("tanf", h.year).any():
        return True
    # No state takes in a new family with more pay than this, Nevada's limit being 130
    # percent of the poverty line.
    limit = 1.3 if h.state == "NV" else 2.5
    limit *= float(sim.calculate("spm_unit_fpg", h.year).max())
    # The text doesn't say whose the car and the real estate of a home are.
    shared = {
        key: 0
        for key, fact in h.facts.items()
        if key[2] in (VALUE, BALANCE, *PROPERTY) and fact.value
    }
    for parents, others in families:
        pay = sum(people[p][n] for p in parents for n in (WAGES, *PROFITS, *OWNED))
        pay -= sum(people[p]["child_support_expense"] for p in parents)
        facts = doubts | (shared if others else {})
        for person in others:
            facts |= _cut(person, people[person], (*every, *SAVINGS))
        if facts and pay <= limit:
            if _changed(h, sim, facts).calculate("tanf", h.year).any():
                return True
    return False


def _ssi_or_like_it(sim, year):
    groups = sim.calculate("medicaid_category", year).decode_to_str()
    return bool(sim.calculate("ssi", year).any() or set(groups) & set(WITH_A_LIMIT))


def _ssi_income(h, sim):
    """What SSI counts as income, also where it decides on Medicaid for somebody who is
    old, blind or disabled."""
    people = person_facts(h)
    spouses = dict([*h.married_to, *(pair[::-1] for pair in h.married_to)])
    every = WAGES, *PROFITS, *PENSIONS, *CASH_AID_INCOME
    returns = {p: unit for unit in units(h, "tax_unit") for p in unit}
    can_get = {
        person
        for person, row in people.items()
        if row["age"] >= 65 or row["is_blind"] or disabled(row)
    }
    facts, others = {}, set()
    for person in can_get:
        row = people[person]
        # California and Illinois ask whether a disabled person works.
        if row[PARTNERS] > 0:
            return True
        # What a blind person pays to work comes off (20 CFR 416.1112(c)(8)).
        if row["is_blind"]:
            _lower(facts, _cut(person, row, [WAGES], half=True))
        near = {person}
        if row["age"] < 18:
            parents = {parent for parent, child in h.parent_of if child == person}
            near |= parents
            for p in parents:
                # The engine takes the child's return for the family and doesn't take
                # off the support that a parent pays (20 CFR 416.1160(d), 416.1165).
                step = row.get("relation") == "stepchild" and p not in spouses
                if step or returns[p] != returns[person] or people[p]["age"] < 18:
                    return True
                if people[p]["child_support_expense"] or people[p]["alimony_expense"]:
                    return True
        near |= {spouses[p] for p in near if p in spouses}
        # A part of a parent's or spouse's income is set aside for the other children.
        # What they have themselves lowers it (20 CFR 416.1163(b), 416.1165(b)).
        children = {
            child
            for parent, child in h.parent_of
            if parent in near and near != {person} and people[child]["age"] < 22
        }
        for p in near | children:
            _lower(facts, _cut(p, people[p], SSI_INCOME))
            # 92.35 percent of a profit counts (POMS SI 00820.210).
            _lower(facts, _cut(p, people[p], PROFITS, half=True))
        for p in near:
            # A spouse who is old, blind or disabled too shares a couple's benefit.
            own = people[p]["age"] >= 65 or people[p]["is_blind"]
            own = own or people[p]["meets_ssi_disability_criteria"]
            if p != person and not (own and row["age"] >= 18):
                others.add(p)
    # Somebody who has eight hours of class a week is a student until 22, as a brother
    # or sister or with pay (20 CFR 416.1861, 416.1112(c)(3)). The engine asks for full
    # time.
    if any(
        18 <= row["age"] < 22
        and row["schooling"] == "college at least half time"
        and (others or p in can_get)
        for p, row in people.items()
    ):
        return True
    # What counted for SNAP or cash aid isn't counted again (20 CFR 416.1161(a)(2)-(3)).
    if others and any(sim.calculate(n, h.year).any() for n in ("snap", "tanf")):
        for p in others:
            _lower(facts, _cut(p, people[p], every))
    if not facts:
        return False
    other = _changed(h, sim, facts)
    return (
        _ssi_or_like_it(sim, h.year)
        or _ssi_or_like_it(other, h.year)
        or _medicaid_changes(h, sim, other)
    )


def _uncounted_income(h, sim):
    """More of the income that these lists lack could only end a benefit, so a zero is
    right."""
    owner = _has(h, *OWNED)
    fund = _has(h, GAINS[2])
    # Oregon takes half off a business only if it has costs (OAR 461-145-0930(4)).
    oregon = h.state == "OR" and _has(h, *PROFITS)
    if (owner or fund or oregon) and sim.calculate("snap", h.year).any():
        return True
    # But SNAP doesn't see what a partner earns (7 CFR 273.7(b)(1)(vii)).
    if any(
        row[PARTNERS] > 0 and row["weekly_hours_worked"] * row["weeks_worked"] < 960
        for row in person_facts(h).values()
    ):
        return True
    # 45 CFR 1305.2 counts business income and pensions, 7 CFR 246.7(d) every profit.
    # Whoever gets another benefit qualifies without a look at the income.
    business = owner or _has(h, "sstb_self_employment_income")
    if business or _has(h, "rental_income", *OUT):
        other = sim.calculate("is_head_start_categorically_eligible", h.year)
        for name in ("is_head_start_eligible", "is_early_head_start_eligible"):
            if (sim.calculate(name, h.year) & ~other).any():
                return True
    if business or fund:
        for month in _months(h):
            other = sim.calculate("meets_wic_categorical_eligibility", month)
            if (sim.calculate("is_wic_eligible", month) & ~other).any():
                return True
    # Federal aid that pays for tuition doesn't count for WIC (7 CFR 246.7(d)(2)(iv)).
    grants = {
        key: 0
        for key, fact in h.facts.items()
        if key[2] == "educational_assistance" and fact.value
    }
    if grants:
        other = _changed(h, sim, grants)
        for month in _months(h):
            old, new = (s.calculate("is_wic_eligible", month) for s in (sim, other))
            if (old != new).any():
                return True
    if not _has(h, *GAINS):
        return False
    meals = "free_school_meals", "reduced_price_school_meals"
    free = (
        "meets_school_meal_categorical_eligibility",
        "state_has_universal_free_school_meals",
    )
    return any(sim.calculate(name, h.year).any() for name in meals) and not any(
        sim.calculate(name, h.year).any() for name in free
    )


def _scholarship(h, sim):
    # 26 U.S.C. 117: what goes beyond tuition is income.
    return any(
        row.get("educational_assistance", 0) > row.get("qualified_tuition_expenses", 0)
        for row in person_facts(h).values()
    )


def _partners_care(h, sim):
    # 26 U.S.C. 21(d) limits the costs to what each spouse earns.
    names = "partnership_self_employment_net_earnings", "pre_subsidy_childcare_expenses"
    rows = person_facts(h).values()
    return all(any(row[name] > 0 for row in rows) for name in names)


def _large_mortgage(h, sim):
    # Publication 936 rounds the share of the interest that counts to three places.
    name = "non_deductible_mortgage_interest_tax_unit"
    return bool((sim.calculate(name, h.year) > 0).any())


def _mo_couple(h, sim):
    # MO-1040 line 7 rounds each spouse's share of the income to a whole percent, and
    # RSMo 143.031 doesn't.
    import numpy as np

    own = np.asarray(sim.calculate("mo_taxable_income", h.year), dtype=float)
    p = sim.tax_benefit_system.parameters(f"{h.year}-01-01").gov.states.mo.tax.income
    for couple in h.married_to:
        pair = own[[h.people.index(person) for person in couple]]
        if not pair.all():
            continue
        rounded = np.round(pair / pair.sum() * 100) / 100 * pair.sum()
        if abs(p.rates.calc(rounded).sum() - p.rates.calc(pair).sum()) > 0.5:
            return True
    return False


def _uneven_cash_aid(h, sim):
    from policyengine_us.variables.gov.hhs.tanf.cash import tanf_if_takes_up

    variables = sim.tax_benefit_system.variables
    (name,) = (
        name
        for name in tanf_if_takes_up.STATE_TANF_VARIABLES
        if name.startswith(f"{h.state.lower()}_")
    )
    if variables[name].definition_period != "month":
        return False
    grants = [float(sim.calculate(name, month).sum()) for month in _months(h)]
    return max(grants) - min(grants) > 0.005


def _amt(h, sim):
    return bool(sim.calculate("alternative_minimum_tax", h.year).any())


def _childs_plan(h, sim):
    """Whether Medicaid rests on insurance that a child could have and doesn't."""
    medicaid = sim.calculate("is_medicaid_eligible", h.year)
    if not medicaid.any() or all(r["age"] > 20 for r in person_facts(h).values()):
        return False
    other = _simulation(h, sim.tax_benefit_system)
    for name in (
        "takes_up_aca_if_eligible",
        "takes_up_basic_health_program_if_eligible",
    ):
        other.set_input(name, h.year, sim.calculate(name, h.year) & False)
    return (medicaid != other.calculate("is_medicaid_eligible", h.year)).any()


def _moves(h, sim, taxes):
    other = _simulation(h, sim.tax_benefit_system)
    for name, amounts in taxes.items():
        other.set_input(name, h.year, amounts)
    return _dollars_change(h, sim, other)


def _all_tax(sim, year):
    # `local_income_tax` lacks the counties of Maryland.
    names = (
        "income_tax",
        "state_income_tax",
        "local_income_tax_before_refundable_credits",
    )
    return sum(sim.calculate(name, year) for name in names)


def _owed(sim, year):
    """The state's and the local income tax, one of which can be zero by itself."""
    return sum(
        sim.calculate(f"{place}_income_tax_before_refundable_credits", year)
        for place in ("state", "local")
    )


def _with_sales_tax(h, sim, itemizes):
    """All tax of whoever itemizes with sales tax. Without tax withheld the engine
    deducts sales tax, and the state has nothing to add back."""
    other = _simulation(h, sim.tax_benefit_system)
    other.set_input("tax_unit_itemizes", h.year, itemizes)
    none = 0 * sim.calculate("state_withheld_income_tax", h.year)
    other.set_input("state_withheld_income_tax", h.year, none)
    tax = _all_tax(other, h.year)
    if h.state in ("DC", "MD", "VA"):
        # There the engine drops the sales tax from the state's deductions. No rate is
        # above 15 percent.
        tax = tax - 0.15 * sim.calculate("state_and_local_sales_tax", h.year)
    return tax


def _deductions(h, sim):
    """Whether the other choice between the standard and the itemized deductions leaves
    a lower tax, federal and state together. Many states tie theirs to the federal one,
    and the engine looks at the federal tax alone, except in Colorado and Maryland."""
    import numpy as np

    itemized = sim.calculate("itemized_taxable_income_deductions", h.year)
    owes = _owed(sim, h.year)
    choice = sim.calculate("tax_unit_itemizes", h.year)
    # The most that this tax can fall. The rates are below 15 percent together, and
    # Missouri also deducts what workers pay into Social Security and Medicare.
    wages = sim.calculate("adjusted_gross_income", h.year)
    most = np.where(choice, owes, np.minimum(owes, 0.15 * (itemized + 0.08 * wages)))
    with_it = sim.calculate("tax_liability_if_itemizing", h.year)
    without = sim.calculate("tax_liability_if_not_itemizing", h.year)
    if not ((itemized > 0) & (most > abs(with_it - without))).any():
        return False
    other = _simulation(h, sim.tax_benefit_system)
    other.set_input("tax_unit_itemizes", h.year, ~choice)
    now, then = _all_tax(sim, h.year), _all_tax(other, h.year)
    if not choice.all():
        # Itemizing with sales tax can be cheaper than with income tax.
        then = np.where(
            choice, then, np.minimum(then, _with_sales_tax(h, sim, ~choice))
        )
    return bool((then < now - 0.5).any())


def _sales_tax(h, sim):
    """Whether a home that itemizes may deduct sales tax. Some states take off income
    tax only, and the engine takes what was withheld or chooses by the federal tax."""
    sales = sim.calculate("state_and_local_sales_tax", h.year)
    withheld = sim.calculate("state_withheld_income_tax", h.year)
    owes = _owed(sim, h.year)
    some = sim.calculate("tax_unit_itemizes", h.year) & (sales > 0) & (owes > 0)
    if (some & (withheld < sales)).any():
        return True
    if not some.any():
        return False
    then = _with_sales_tax(h, sim, sim.calculate("tax_unit_itemizes", h.year))
    return bool((some & (then < _all_tax(sim, h.year) - 0.5)).any())


def _claims(h):
    """Each claimed person, who claims the person, and whether it is one's own child or
    the spouse's."""
    spouses = dict([*h.married_to, *(pair[::-1] for pair in h.married_to)])
    for person, claimer in h.dependent_of:
        near = {claimer, spouses.get(claimer)}
        yield person, claimer, any((p, person) in h.parent_of for p in near)


def _child_age(row, unable=disabled):
    """Whether somebody is of an age, or not able enough, to be a qualifying child. The
    law asks for a permanent and total disability, and `disabled` takes in more."""
    school = row["schooling"] == "college full time" or "school" in row["schooling"]
    return row["age"] < 19 or (row["age"] < 24 and school) or bool(unable(row))


def _child_without_a_parent(h, sim):
    """Medicaid and CHIP go by such a child's own income (42 CFR 435.603(f)), and WIC
    follows Medicaid. The engine takes whoever claims the child for a parent."""
    people = person_facts(h)
    with_one = {child for _, child in h.parent_of}
    claimed = {p for p, *_ in _claims(h)}
    # Whoever raises a young relative without a claim may be a caretaker too. Relations
    # are to the first person, so that one is the relative of an older one.
    young = "grandchild", "sibling", "niece or nephew", "cousin"
    kin = {p for p, row in people.items() if row["relation"] in young}
    older = "grandparent", "sibling", "aunt or uncle", "cousin"
    if any(row["relation"] in older for row in people.values()):
        kin.add(h.people[0])
    return any(
        p not in with_one
        and (_child_age(row) if p in claimed else row["age"] < 19 and p in kin)
        for p, row in people.items()
    )


def _parents_apart(h, sim):
    """A parent gets Medicaid also without a claim to the child, or if somebody claims
    the parent (42 CFR 435.110). That matters in states that don't cover every adult. It
    matters everywhere for a parent of 65 or with Medicare, whom the group for adults
    leaves out (42 CFR 435.119(b))."""
    people = person_facts(h)
    returns = {p: unit for unit in units(h, "tax_unit") for p in unit}
    claimed = {p for p, *_ in _claims(h)}
    return any(
        people[child]["age"] < 19
        and (returns[parent] != returns[child] or parent in claimed)
        and (
            h.state in FEW_ADULTS
            or people[parent]["age"] >= 65
            or people[parent]["social_security_disability"] > 0
        )
        for parent, child in h.parent_of
    )


def _claim_beside_a_parent(h, sim):
    """Only somebody with a higher income than any parent in the home may claim a child
    instead of the parent (26 U.S.C. 152(c)(4)(C)). Somebody who is no kin may do so
    only if the parent has no reason to file (152(d)(1)(D), Notice 2008-5)."""
    people = person_facts(h)
    income = sim.calculate("adjusted_gross_income", h.year)
    returns = {p: i for i, unit in enumerate(units(h, "tax_unit")) for p in unit}
    far = {"partner", "cousin", "unrelated"}
    return any(
        not own
        and parent_of == person
        and returns[parent] != returns[claimer]
        and income[returns[parent]]
        >= (
            0.01
            if far & {people[person]["relation"], people[claimer]["relation"]}
            else income[returns[claimer]]
        )
        for person, claimer, own in _claims(h)
        for parent, parent_of in h.parent_of
    )


def _somebodys_child(h, sim):
    """Somebody who is another person's qualifying child gets no earned income credit,
    claimed or not (26 U.S.C. 32(c)(1)(B)). The engine doesn't look for that person."""
    people = person_facts(h)
    married = {p for pair in h.married_to for p in pair}
    with_one = {child for _, child in h.parent_of}
    # Relations are to the first person, whom an older brother or aunt can have raised.
    with_one |= {
        p
        for p, row in people.items()
        if row["relation"] in ("grandchild", "sibling", "niece or nephew")
    }
    kin = "grandparent", "sibling", "aunt or uncle"
    if any(row["relation"] in kin for row in people.values()):
        with_one.add(h.people[0])
    credits = sim.calculate("eitc", h.year)
    # These have a credit of their own that starts at about 18.
    if h.state in "CA CO IL MD ME NJ NM".split():
        income = sim.calculate("adjusted_gross_income", h.year)
        # A loss or money put into an IRA can bring the income of a worker to zero.
        works = [
            any(people[p][n] > 0 for p in unit for n in EARNED)
            for unit in units(h, "tax_unit")
        ]
        credits = credits + ((income < 35_000) & ((income > 0) | works))
    return any(
        credit > 0
        and unit[0] not in married
        and unit[0] in with_one
        and _child_age(row)
        for unit, credit in zip(units(h, "tax_unit"), credits, strict=True)
        for row in [people[unit[0]]]
    )


def _care_for_others(h, sim):
    """The credit for care is for a qualifying child (26 U.S.C. 21(b)(1)(A)). The engine
    gives it for anybody claimed who is under 13."""
    people = person_facts(h)
    return any(
        not own
        and people[p]["pre_subsidy_childcare_expenses"] > 0
        and people[p]["relation"] not in ("grandchild", "sibling", "niece or nephew")
        for p, _, own in _claims(h)
    )


def _claimed_persons_costs(h, sim):
    """The engine deducts what a claimed person paid on the other's return."""
    people = person_facts(h)
    names = (
        "charitable_cash_donations",
        "charitable_non_cash_donations",
        "home_mortgage_interest",
        "real_estate_taxes",
        "unreimbursed_business_employee_expenses",
    )
    return any(people[p][name] > 0 for p, *_ in _claims(h) for name in names)


def _meals_through_medicaid(h, sim):
    """A child with Medicaid gets free meals up to 130 percent of the poverty line and
    cheaper ones up to 185 percent, by Medicaid's income, and so does every pupil in the
    home (42 U.S.C. 1758(b)(15)). The engine doesn't look at Medicaid."""
    people = person_facts(h)
    if not any("school" in row["schooling"] for row in people.values()):
        return False
    covered = sim.calculate("is_medicaid_eligible", h.year)
    levels = sim.calculate("medicaid_income_level", h.year)
    lowest = min(
        (
            level
            for row, has, level in zip(people.values(), covered, levels, strict=True)
            if has and row["age"] < 19
        ),
        default=9,
    )
    free, reduced = (
        sim.calculate(f"{kind}_school_meals", h.year).any()
        for kind in ("free", "reduced_price")
    )
    # Utah pays the reduced price of lunch only, so some get free lunch and cheaper
    # breakfast. SNAP that starts within the year makes meals free from then on only.
    months = sim.calculate("school_meal_categorical_eligibility_months", h.year)
    late = ((months > 0) & (months < 12)).any()
    return bool(
        (lowest < 1.305 and (reduced or late or not free))
        or (lowest < 1.855 and not reduced and (late or not free))
    )


def _head_start_family(h, sim):
    """Head Start goes by the parents and whom they support (45 CFR 1305.2), and the
    engine by the whole home."""
    people = person_facts(h)
    limit = 1.3 * float(sim.calculate("spm_unit_fpg", h.year).max())
    for parents, members in _families(h):
        family = members | {
            child
            for child, claimer in h.dependent_of
            if claimer in parents and (claimer, child) in h.parent_of
        }
        if family == set(people) or min(people[p]["age"] for p in members) > 5:
            continue
        pay = sum(people[p][n] for p in parents for n in (WAGES, *PROFITS, *OWNED))
        names = "is_head_start_eligible", "is_early_head_start_eligible"
        if pay <= limit or any(sim.calculate(n, h.year).any() for n in names):
            return True
    return False


def _students_food(h, sim):
    """A student with a child gets SNAP as the child's parent (7 CFR 273.5(b)). The
    engine takes whoever files a return for the parent. Without the student the home is
    smaller and its limits are lower, so a zero can be wrong too."""
    people = person_facts(h)
    claimed = {p for p, *_ in _claims(h)}
    parents = {parent for parent, child in h.parent_of if people[child]["age"] < 12}
    pay = sum(row[n] for row in people.values() for n in (WAGES, *PROFITS))
    pay -= sum(row["child_support_expense"] for row in people.values())
    # Benefits for a disability or a veteran's rating count as a disability, too (7 CFR
    # 271.2).
    no_limit = any(row["age"] >= 60 or disabled(row) for row in people.values())
    no_limit |= bool(sim.calculate("is_usda_disabled", h.year).any())
    return (
        min(row["age"] for row in people.values()) < 12
        and any(
            18 <= row["age"] < 50
            and "college" in row["schooling"]
            and row["weekly_hours_worked"] < 20
            and (p in parents if p in claimed else len(units(h, "tax_unit")) > 1)
            for p, row in people.items()
        )
        # No state's limit is above 200 percent of the poverty line, and homes with
        # somebody old or disabled have none (7 CFR 273.9(a)).
        and (
            no_limit
            or pay <= 2.1 * float(sim.calculate("spm_unit_fpg", h.year).max())
            or bool(sim.calculate("snap", h.year).any())
        )
    )


def _disabled_widow(h, sim):
    # Medicare starts after two years of such benefits (42 U.S.C. 426(b)(2)(A)(iii)).
    return any(
        50 <= row["age"] < 65 and disabled(row) and row["social_security_survivors"] > 0
        for row in person_facts(h).values()
    )


def _claimed_relatives(h, sim):
    """Exemptions, credits and the status of a head of family go by other relatives than
    the federal claim, or by age. In two states they go by qualifying children only:
    KRS 141.066 and 32 V.S.A. 5828b."""
    people = person_facts(h)
    return any(
        not own
        or h.state in ("KY", "VT")
        and not _child_age(people[p], itemgetter(PERMANENT))
        for p, _, own in _claims(h)
    )


def _claimed_person(h, sim):
    """The engine counts a claimed person's age, blindness, benefits or medical costs
    for the filer, or leaves them out where the state counts them."""
    people = person_facts(h)
    for p, *_ in _claims(h):
        row = people[p]
        old = row["age"] >= 60 or row["is_blind"]
        security = any(row[name] > 0 for name in PENSIONS if "security" in name)
        costs = row["other_medical_expenses"] + row["medical_supplies"] > 0
        if dict(CT=security, DE=old, ID=costs, MI=security, NM=old)[h.state]:
            return True
    return False


def _surviving_spouse(h, sim):
    # Neither state has the federal status for two years after a death.
    status = sim.calculate("filing_status", h.year).decode_to_str()
    return "SURVIVING_SPOUSE" in status


def _al_new_car(h, sim):
    # Schedule A has a line for the interest (Act 2026-604).
    return any(row["car_loan"] == "new" for row in person_facts(h).values())


def _ar_retired(h, sim):
    """A small pension is worth less than the credit of $29 for whoever doesn't exempt
    it, and a couple's two losses may have one limit (AR1000D 12)."""
    rows = person_facts(h).values()
    pensions = "taxable_private_pension_income", *TAXABLE
    gains = [row[GAINS[0]] + row[GAINS[1]] for row in rows if row["age"] > 17]
    return sum(gain < 0 for gain in gains) > 1 or any(
        row["age"] >= 65 and 0 < sum(row[n] for n in pensions) < 1500 for row in rows
    )


def _la_medical(h, sim):
    # R.S. 47:293(3) compares them with the deduction without the part for age.
    older = any(row["age"] >= 65 or row["is_blind"] for row in person_facts(h).values())
    medical = sim.calculate("medical_expense_deduction", h.year)
    return bool(older and (medical > 16_000).any())


def _ga_returns(h, sim):
    """State taxes above $10,000 are added back (O.C.G.A. 48-7-27), and the exclusion
    for retirement income has other kinds and limits for some incomes."""
    import numpy as np

    itemizes = sim.calculate("tax_unit_itemizes", h.year)
    taxes = sim.calculate("real_estate_taxes", h.year, map_to="tax_unit")
    taxes = taxes + np.maximum(
        sim.calculate("state_withheld_income_tax", h.year),
        sim.calculate("state_and_local_sales_tax", h.year),
    )
    others = *OWNED, "miscellaneous_income", "unemployment_compensation"
    others = *others, "salt_refund_income", "disability_benefits"
    return bool((itemizes & (taxes > 10_000)).any()) or any(
        (row["age"] >= 62 or disabled(row)) and any(row[n] > 0 for n in others)
        for row in person_facts(h).values()
    )


def _nc_children(h, sim):
    # G.S. 105-153.5(a1): for children for whom the federal credit is allowed.
    # Without tax and without earnings it comes to nothing.
    credit = sum(
        sim.calculate(name, h.year)
        for name in ("refundable_ctc", "income_tax_before_credits")
    )
    taxed = sim.calculate("adjusted_gross_income", h.year) > sim.calculate(
        "nc_standard_or_itemized_deductions", h.year
    )
    people = person_facts(h)
    return any(
        owes and amount <= 0 and any(people[p]["age"] < 17 for p in unit)
        for unit, amount, owes in zip(units(h, "tax_unit"), credit, taxed, strict=True)
    )


def _oh_couples(h, sim):
    # ORC 5747.05(E): the engine takes some incomes off wages that open the credit for
    # two incomes, or doesn't leave them out.
    people = person_facts(h)
    names = "us_govt_interest_person", "tax_exempt_interest_income", GAINS[2]
    return any(
        any(people[p][name] > 0 for name in names)
        or people[p][GAINS[0]] + people[p][GAINS[1]] < 0
        for pair in h.married_to
        for p in pair
    )


def _mi_homestead(h, sim):
    """The credit goes by the taxable value, which can be far below half of what a home
    is worth, counts the state's part of SSI and asks how old a late spouse was."""
    name = "mi_homestead_property_tax_credit"
    credit = sim.calculate(name, h.year)
    heating = sim.calculate("mi_home_heating_credit", h.year)
    some = (credit + heating > 0).any()
    if some and sim.calculate("ssi", h.year).any():
        return True
    # The credit for older people starts at a lower share of an income up to $21,000.
    low = (sim.calculate("mi_household_resources", h.year) < 21_000).any()
    rows = person_facts(h).values()
    widowed = any(r["marital_history"] == "widowed" and r["age"] < 65 for r in rows)
    if widowed and (some or low):
        return True
    value = sim.calculate("assessed_property_value", h.year)
    if not value.any():
        return False
    other = _simulation(h, sim.tax_benefit_system)
    other.set_input("assessed_property_value", h.year, value * 0)
    return bool((other.calculate(name, h.year) > credit + 0.5).any())


def _mi_investments(h, sim):
    # MCL 206.30(1)(p) for people born before 1946. A couple has one limit.
    names = (
        "taxable_interest_income",
        "qualified_dividend_income",
        "non_qualified_dividend_income",
        *GAINS,
    )
    people = person_facts(h)
    claimed = {p for p, *_ in _claims(h)}
    returns = [
        [people[p] for p in unit if p not in claimed] for unit in units(h, "tax_unit")
    ]
    return any(
        max(row["age"] for row in rows) > 80
        and (
            _any(rows, "us_govt_interest_person", GAINS[2])
            or any(row[GAINS[0]] + row[GAINS[1]] < 0 for row in rows)
            or (_any(rows, *TAXABLE) and _any(rows, *names))
        )
        for rows in returns
    )


def _md_amounts(h, sim):
    """The subtraction for two incomes takes each spouse's own (Worksheet 13D), and the
    engine splits some amounts in half or by income."""
    people = person_facts(h)
    # Form 502CG takes another gain for the surtax than the law.
    high = sim.calculate("adjusted_gross_income", h.year) > 350_000
    if high.any() and _has(h, GAINS[0]):
        return True
    shared = (
        "salt_refund_income",
        "traditional_ira_contributions",
        "health_savings_account_deposits",
        "student_loan_interest",
    )
    taxed = (
        WAGES,
        *PROFITS,
        *OWNED,
        *GAINS,
        "salt_refund_income",
        "taxable_interest_income",
        "qualified_dividend_income",
        "non_qualified_dividend_income",
        "rental_income",
        "miscellaneous_income",
        "unemployment_compensation",
        "disability_benefits",
    )
    care = sum(row["pre_subsidy_childcare_expenses"] for row in people.values())
    for pair in h.married_to:
        rows = [people[p] for p in pair]
        split = care + sum(row[n] for row in rows for n in shared)
        split -= sum(min(0, row[GAINS[0]] + row[GAINS[1]]) for row in rows)
        # Half of the tax for the self-employed is below a twelfth of the profit.
        split += sum(max(0, row[n]) for row in rows for n in (*PROFITS, PARTNERS)) // 12
        # Maryland takes off Social Security and much of a pension.
        if split > 0 and any(
            sum(row[n] for n in taxed) - sum(row[n] for n in BEFORE_TAX) < 1200 + split
            and _any([row], *taxed, *PENSIONS, *TAXABLE)
            for row in rows
        ):
            return True
    return False


def _de_couples(h, sim):
    # On separate lines smaller deductions can save more than the standard ones.
    name = "de_tax_unit_itemizes"
    could = sim.calculate("itemized_taxable_income_deductions", h.year) > 0
    if not h.married_to or not could.any():
        return False
    other = _simulation(h, sim.tax_benefit_system)
    other.set_input(name, h.year, ~sim.calculate(name, h.year))
    tax = "state_income_tax_before_refundable_credits"
    return bool((other.calculate(tax, h.year) < sim.calculate(tax, h.year) - 0.5).any())


def _ma_student_loans(h, sim):
    # G.L. c. 62, s. 3(B)(a)(12) has no limit for undergraduate loans.
    paid = [row["student_loan_interest"] for row in person_facts(h).values()]
    deducted = sim.calculate("student_loan_interest_ald", h.year)
    return any(a > b + 1 for a, b in zip(map(float, paid), deducted, strict=True))


def _shared_rent(h, sim):
    """Every adult pays a fair share of what the home costs, and a deduction or credit
    goes by what each one paid (such as line 14 of Massachusetts's Form 1). The engine
    takes whoever owes the rent for the only one who pays it. Equal shares are one
    reading of the text, so a home stays only if they give the same state taxes and
    credits. What a claimed person pays then counts for nobody."""
    people = person_facts(h)
    claimed = {p for p, *_ in _claims(h)}
    adults = [p for p, row in people.items() if row["age"] >= 18] or h.people
    several = len(units(h, "tax_unit")) > 1
    # Colorado's rebate goes by who pays for the heat, too.
    rebate = "co_ptc_rebate_eligible"
    if several and h.state == "CO" and sim.calculate(rebate, h.year).any():
        return True
    rent = sum(row["pre_subsidy_rent"] for row in people.values())
    if not rent or not (several or claimed & set(adults)):
        return False
    share = rent / len(adults)
    shares = {
        ("person", (p,), "pre_subsidy_rent"): 0 if p in claimed else share
        for p in adults
    }
    other = _changed(h, sim, shares)
    return any(
        (abs(sim.calculate(name, h.year) - other.calculate(name, h.year)) > 0.5).any()
        for name in (
            "state_income_tax_before_refundable_credits",
            "state_refundable_credits",
            # Some states pay renters on a separate form.
            "state_property_tax_refunds",
        )
    )


def _nm_rebate(h, sim):
    # Whether pay that comes off before tax counts isn't clear (NMSA 7-2-2(L)).
    low = sim.calculate("adjusted_gross_income", h.year) < 36_000
    return _has(h, *BEFORE_TAX) and bool(low.any())


def _az_subtractions(h, sim):
    """Costs for care above the federal limit come off, and whether the limit of the
    federal credit holds isn't clear (A.R.S. 43-1022(34)). Nor is it clear whether a
    short-term loss comes off the gain first (43-1022(22))."""
    care = sim.calculate("pre_subsidy_childcare_expenses", h.year, map_to="tax_unit")
    counted = sim.calculate("cdcc_relevant_expenses", h.year)
    people = person_facts(h)
    return bool((care > counted + 0.5).any()) or any(
        sum(people[p]["long_term_capital_gains"] for p in unit)
        > 0
        > sum(people[p]["short_term_capital_gains"] for p in unit)
        for unit in units(h, "tax_unit")
    )


def _shared_plan(h, sim):
    """Whether it matters whose part of a plan's premium is whose. The text gives one
    amount, and the engine counts all of it as its payer's.

    A deduction is only for people of the same return (26 U.S.C. 213(a)). SNAP,
    Medicaid and some states look at who is 60 or 65, has a disability or can get
    Medicare, and sometimes at each person's own costs. So this gives the whole
    premium to one covered person after the other, and leaves out only pairs of one
    return in which neither is on such a list.
    """
    pairs = [
        (h.people.index(row["plan_holder"]), h.people.index(person))
        for person, row in person_facts(h).items()
        if "plan_holder" in row
    ]
    if not pairs:
        return False
    taken = "pre_tax_health_insurance_premiums"  # Out of pay before tax.
    now = {name: sim.calculate(name, h.year) for name in (*PREMIUMS, taken)}
    returns = {
        h.people.index(p): i for i, g in enumerate(units(h, "tax_unit")) for p in g
    }
    lists = [
        sim.calculate(name, h.year)
        for name in (
            "is_usda_elderly",
            "is_usda_disabled",
            "is_ssi_aged_blind_disabled",
            "is_medicare_eligible",
        )
    ]

    def listed(*people):
        return any(names[person] for names in lists for person in people)

    if len({payer for payer, member in pairs if listed(payer, member)}) > 1:
        # One plan alone can change nothing where two together do.
        return True

    def moved(payer, member, names):
        other = _simulation(h, sim.tax_benefit_system)
        for name in names:
            amount = now[name].copy()
            if name == PREMIUMS[0]:
                # The other two have it as well, and it would hide Medicare's own.
                amount[[payer, member]] = 0
            else:
                amount[member] += amount[payer]
                amount[payer] = 0
            other.set_input(name, h.year, amount)
        return other

    for payer, member in pairs:
        apart = returns[payer] != returns[member]
        matters = listed(payer, member)
        if not apart and not matters:
            continue
        if now[PREMIUMS[1]][payer]:
            other = moved(payer, member, PREMIUMS)
            if _medicaid_changes(h, sim, other) or _dollars_change(h, sim, other):
                return True
        if not now[taken][payer]:
            continue
        if apart and h.state == "NJ":
            # The only state that taxes this pay and deducts the premium.
            if sim.calculate("nj_medical_expense_deduction", h.year)[returns[payer]]:
                return True
        if matters:
            # Together with what was paid after tax, since SNAP adds them up.
            other = moved(payer, member, now)
            snap = (s.calculate("snap", h.year) for s in (sim, other))
            if (
                _medicaid_changes(h, sim, other)
                or (abs(next(snap) - next(snap)) > 0.5).any()
            ):
                return True
    return False


def _medicaid_changes(h, sim, other):
    old, new = (s.calculate("is_medicaid_eligible", h.year) for s in (sim, other))
    return bool((old != new).any())


def _dollars_change(h, sim, other):
    """Whether an answer in dollars changes from one end of a range to the other.

    The ends are enough, because the answers move one way as a deduction grows. Oregon
    is the exception. There, up to $1,000 of gifts goes with the standard deduction
    only, so where the other one overtakes it the total can fall.
    """
    if h.state == "OR":
        before, after = (
            s.calculate("or_itemized_deductions", h.year)
            > s.calculate("or_standard_deduction", h.year)
            for s in (sim, other)
        )
        if (before != after).any():
            return True
    return any(
        (abs(sim.calculate(v, h.year) - other.calculate(v, h.year)) > 0.5).any()
        for answer in ANSWERS
        if answer.kind == "money"
        for v in answer.variables
    )


def _newborn(h, sim):
    """Whether a baby could have Medicaid only because its mother had it at the birth.

    The engine's year ends the mother's own time as pregnant after 60 days in some
    states, so her income alone decides too. Nobody knows about a mother elsewhere.
    """
    eligible = sim.calculate("is_medicaid_eligible", h.year)
    had = eligible | sim.calculate("is_pregnant_for_medicaid_fc", h.year)
    mother = {baby: who for who, babies in mothers(h).items() for baby in babies}
    return any(
        row["age"] == 0
        and not eligible[h.people.index(p)]
        and (p not in mother or had[h.people.index(mother[p])])
        for p, row in person_facts(h).items()
    )


def _recipient(h, sim):
    """Whether it matters that cash aid in one month makes a family a recipient in the
    next. Many states then count less of its pay or allow more savings.

    The text gives the aid from January. For the engine every month is a first one,
    and where it knows a recipient's rule, it leaves out how long that one lasts (four
    months in Texas).
    """
    first, *_ = _months(h)
    if not sim.calculate("tanf", first).any():
        return False
    from .engine_situation_v2 import december_data, december_system

    def later(data):
        months = {"receives_tanf": {month: month != first for month in _months(h)}}
        units = {name: unit | months for name, unit in data["spm_units"].items()}
        return data | {"spm_units": units}

    if _dollars_change(h, sim, _simulation(h, sim.tax_benefit_system, later)):
        return True
    system, names = december_system(), {p: p for p in h.people}
    old, new = (
        values(h, names, _simulation(h, system, change), "bool")
        for change in (december_data, lambda data: later(december_data(data)))
    )
    return old != new


def _new_yorks_limit(h, sim):
    """Whether New York cuts a high earner's itemized deductions. The amount rests on
    the city's tax too, and the engine leaves that out."""
    if h.state != "NY":
        return False
    # Before the cut they are at least what they can be with the city's tax.
    before = sim.calculate("ny_itemized_deductions_max", h.year)
    could = before > sim.calculate("ny_standard_deduction", h.year)
    cut = sim.calculate("ny_itemized_deductions_phase_out_applies", h.year)
    return bool((could & cut).any())


def _local_tax(h, sim):
    """Whether it matters how much local income tax was paid. The text doesn't say."""
    import numpy as np

    due = sim.calculate("local_income_tax_before_refundable_credits", h.year)
    # A refundable credit can make this negative where no tax is due.
    known = sim.calculate("local_income_tax", h.year)
    if h.state not in NO_LOCAL_TAX and not due.any() and not known.any():
        return False
    if _new_yorks_limit(h, sim):
        return True
    income = sim.calculate("market_income", h.year)
    # Cities tax pay without looking at what was lost on investments.
    income = income + np.maximum(-sim.calculate("capital_gains", h.year), 0)
    income = np.array(
        [
            sum(max(0, income[h.people.index(p)]) for p in group)
            for group in units(h, "tax_unit")
        ]
    )
    # A choice, meant to be more than any home pays: New York City's highest rate is
    # 3.876%. Too much only costs homes.
    most = 0.06 * income
    if h.state == "OR":
        # Portland's region and Multnomah County tax what is above $125,000. Below it
        # there are Portland's arts tax of $50 a person and Eugene's tax on pay.
        place = unit_facts(h, "household")[()].get("place_fips")
        small = 0.005 if place in ("59000", "23850") else 0
        most = small * income + 0.06 * np.maximum(income - 125_000, 0)
        # The transit districts around Portland and Eugene tax what the self-employed
        # earn, at less than 1%.
        earned = sum(sim.calculate(name, h.year) for name in BUSINESS)
        most = most + [
            (50 * len(group) if place == "59000" else 0)
            + 0.01 * sum(max(0, earned[h.people.index(p)]) for p in group)
            for group in units(h, "tax_unit")
        ]
        # They are deducted together with what workers pay into the state's funds.
        if most.any():
            most = most + sim.calculate("employee_state_payroll_tax", h.year)
    for tax in [0 * known, most] if known.any() else [most]:
        taxes = {"local_income_tax": tax}
        if h.state == "AL":
            # The engine lacks Alabama's own deduction for city, county and
            # occupational tax (Form 40 booklet 2025, Schedule A, line 8).
            name = "al_itemized_deductions"
            taxes[name] = sim.calculate(name, h.year) + tax
        if _moves(h, sim, taxes):
            return True
    return False


def _state_funds(h, sim):
    import numpy as np

    tax = sim.calculate("employee_state_payroll_tax", h.year)
    if not tax.any():
        return False
    if _new_yorks_limit(h, sim):
        return True
    for name in ("state_withheld_income_tax", "local_income_tax"):
        tax = tax + sim.calculate(name, h.year)
    # Oregon's own form excludes these payments, and the engine reads another
    # variable for it.
    name = "state_and_local_sales_or_income_tax"
    return _moves(h, sim, {name: np.maximum(sim.calculate(name, h.year), tax)})


def _vermont(h, sim):
    return h.facts["household", (), "tenure"].value == "RENTED"


def _maine(h, sim):
    """Whether a home could get cash aid by the chart of October 2026, which is less
    than a tenth above the engine's."""
    return any(
        _aid(
            sim,
            month,
            "me_tanf_countable_income",
            sim.calculate("me_tanf_standard_of_need", month) * 1.1,
            ("me_tanf_resources_eligible", month),
            ("is_demographic_tanf_eligible", month),
        )
        for month in _months(h)
    )


def _too_much_saved(h, sim):
    special = sim.calculate("has_usda_elderly_disabled", h.year).any()
    limit = 4500 if special else 3000
    saved = sim.calculate("snap_assets", h.year)[0]
    return saved > limit and bool(sim.calculate("snap", h.year).any())


def _ny_property(h, sim):
    care = any(r["pre_subsidy_childcare_expenses"] for r in person_facts(h).values())
    if care or sim.calculate("snap_earned_income", h.year).any():
        return False
    car = unit_facts(h, "household")[()][VALUE] > CAR
    return _too_much_saved(h, sim) or (car and _food(h, sim))


# Groups of Medicaid that ask what somebody owns.
WITH_A_LIMIT = (
    "SSI_RECIPIENT",
    "SENIOR_OR_DISABLED",
    "MEDICALLY_NEEDY",
    "WORKING_DISABLED_BUY_IN",
    "HEALTHIER_MISSISSIPPI_WAIVER",
)


def _working_disabled(h, sim):
    """This group of Medicaid asks for an inability to work by Social Security's rules,
    and the engine takes any disability."""
    groups = sim.calculate("medicaid_category", h.year).decode_to_str()
    return any(
        group == "WORKING_DISABLED_BUY_IN"
        and not (
            row["meets_ssi_disability_criteria"]
            or row["is_blind"]
            or row["social_security_disability"]
        )
        for group, row in zip(groups, person_facts(h).values(), strict=True)
    )


def _uncounted_property(h, sim):
    """SSI counts other real estate and every vehicle but one (20 CFR 416.1201 and
    416.1218), and so can SNAP (7 CFR 273.8). The engine counts neither, and the text
    doesn't say whose they are."""
    home = unit_facts(h, "household")[()]
    if home[COUNT] < 2 and not any(home[name] for name in PROPERTY):
        return False
    groups = sim.calculate("medicaid_category", h.year).decode_to_str()
    return bool(set(groups) & set(WITH_A_LIMIT)) or any(
        sim.calculate(name, h.year).any() for name in ("ssi", "snap", "tanf")
    )


# 7 CFR 273.8(f) counts what a car is worth above this, whatever is owed on it.
CAR = 4650
# Cash aid in these states can count a home's only car, and the engine doesn't. The
# rules of AZ, NJ and NM, and Idaho's from July 2026, couldn't be found.
CASH_AID_COUNTS_A_CAR = "AZ CT FL GA ID NE NJ NM NY OK".split()
# In these the first car never counts for SNAP.
SNAP_LEAVES_A_CAR_OUT = "AK AR CT FL IN KS LA MI MO MS NE NV SD UT WV WY".split()


def _food(h, sim):
    return bool(sim.calculate("snap", h.year).any())


def _one_vehicle(h, sim):
    """Whether a home's only car may count for cash aid, or for SNAP in a month in which
    what the home owns is tested."""
    home = unit_facts(h, "household")[()]
    if not home[COUNT]:
        return False
    states = CASH_AID_COUNTS_A_CAR + ["PA"] * (home[VALUE] >= 40000)
    # West Virginia leaves out one car for each adult who gets cash aid, not SSI.
    states += ["WV"] * bool(sim.calculate("ssi", h.year).any())
    if h.state in states and _cash_aid(h, sim):
        return True
    if home[VALUE] <= CAR or h.state in SNAP_LEAVES_A_CAR_OUT or not _food(h, sim):
        return False
    # Until July 2026 Idaho had a limit of $5,000 for homes with broad eligibility too.
    return h.state == "ID" or any(
        sim.calculate("snap", month).any()
        and not sim.calculate("meets_snap_categorical_eligibility", month).all()
        for month in _months(h)
    )


def _vehicles(h, sim):
    """A state's limit for cash aid is for one vehicle or for what is left after a loan.
    The engine has it for all vehicles together or before the loan."""
    people = person_facts(h).values()
    several = unit_facts(h, "household")[()][COUNT] > 1
    loan = any(row.get("car_loan", "none") != "none" for row in people)
    if not (several or loan) or min(row["age"] for row in people) > 18:
        return False
    without = _simulation(h, sim.tax_benefit_system)
    for name in (VALUE, "household_vehicles_equity"):
        without.set_input(name, h.year, sim.calculate(name, h.year) * 0)
    most = without.calculate("tanf", h.year)
    return bool((most > 0 if several else most != sim.calculate("tanf", h.year)).any())


def _state_line(h, sim):
    return any(
        bool(fact.value)
        for (_, _, name), fact in h.facts.items()
        if h.state in STATE_LINES.get(name, ())
    )


def _disability_kind(h, sim):
    for person, row in person_facts(h).items():
        limited = disabled(row) or row["is_incapable_of_self_care"]
        limited = limited or row["social_security_disability"] > 0
        # Each state means one of these, and the engine reads another.
        others = "meets_ssi_disability_criteria", "is_permanently_and_totally_disabled"
        if any(row[name] != limited for name in others):
            return True
        if h.state in ("HI", "MI") and row["is_blind"] and not limited:
            return True
        # Idaho and Arkansas ask about developmental disabilities.
        dependent = h.state == "AR" and person in dict(h.dependent_of)
        if limited and (h.state == "ID" or dependent):
            return True
        # Maryland's child credit takes the definition of its Education Article, 10-751.
        # It has blindness too.
        unable = limited or row["is_blind"]
        if unable and h.state == "MD" and 6 <= row["age"] < 17:
            return True
    return False


def _ar_adjustments(h, sim):
    if unit_facts(h, "household")[()].get("place_fips") == "68810":
        return True
    premiums = sim.calculate("health_insurance_premiums", h.year) > 0
    names = (*BUSINESS, "s_corp_shareholder_medicare_wages")
    return any(((sim.calculate(n, h.year) > 0) & premiums).any() for n in names)


AZ_INCOME = (
    "survivor_benefits",
    "child_support_received",
    "disability_benefits",
    "educational_assistance",
)


def _az_household_credits(h, sim):
    people = person_facts(h)
    return (
        any(people[p]["age"] >= 65 for p, _ in h.dependent_of)
        # The income for the property tax credit takes these otherwise (43-1072).
        or any(row["age"] >= 65 or disabled(row) for row in people.values())
        and _has(h, *AZ_INCOME)
        or h.facts["household", (), "tenure"].value == "RENTED"
        and sim.calculate("az_property_tax_credit", h.year).any()
        or sim.calculate("az_increased_excise_tax_credit", h.year).sum() > 100
    )


def _ca_return(h, sim):
    amt = sim.calculate("ca_amt", h.year)
    medical = sim.calculate("medical_expense_deduction", h.year)
    if ((amt > 0) & (medical > 0)).any():
        return True
    debt = sum(
        sim.calculate(f"{n}_home_mortgage_balance", h.year) for n in ("first", "second")
    )
    agi = sim.calculate("adjusted_gross_income", h.year)
    care = sim.calculate("pre_subsidy_childcare_expenses", h.year, map_to="tax_unit")
    # Form 3506 doesn't limit the credit for care to the federal tax.
    full, capped = (
        sim.calculate(f"ca_federal_{name}cdcc", h.year) for name in ("", "capped_")
    )
    owes = sim.calculate("state_income_tax_before_refundable_credits", h.year) > 0
    return (
        (debt > 750_000).any()
        or ((full > capped + 0.5) & owes).any()
        or any(
            ((agi == limit) & (care > 0)).any() for limit in (40_000, 70_000, 100_000)
        )
    )


DEDUCTIONS = (
    "tip_income_deduction",
    "overtime_income_deduction",
    "auto_loan_interest_deduction",
)


def _dc_federal_deductions(h, sim):
    # D.C. Law 26-189 allows these from 2026.
    names = (*DEDUCTIONS, "additional_senior_deduction")
    return any((sim.calculate(name, h.year) > 0).any() for name in names)


def _dc_savings(h, sim):
    # The higher limit is for people of 60 or with payments for a disability.
    saved = sim.calculate("snap_assets", h.year) > 3000
    return bool(saved.any()) and _cash_aid(h, sim)


def _dc_disability(h, sim):
    # The law asks for Social Security's finding or its payments, not for the condition.
    rows = person_facts(h).values()
    return any(
        row["is_permanently_and_totally_disabled"]
        and not (row["social_security_disability"] or ssi)
        for row, ssi in zip(rows, sim.calculate("ssi", h.year), strict=True)
    )


def _ma_disabled_aid(h, sim):
    # The state's aid for disabled people asks for a condition that prevents work.
    strong = "meets_ssi_disability_criteria", "is_permanently_and_totally_disabled"
    weak = any(
        row["is_disabled"] and not any(row[name] for name in strong)
        for row in person_facts(h).values()
    )
    return weak and bool(sim.calculate("ma_eaedc", h.year).any())


def _mo_property_credit(h, sim):
    # RSMo 135.030 gives the credit by a table, and the question rules tables out.
    return bool(sim.calculate("mo_property_tax_credit", h.year).any())


def _wilmington_professionals(h, sim):
    return unit_facts(h, "household")[()].get("place_fips") == "77580" and any(
        row["sstb_self_employment_income"] > 0 or row["partnership_income"] > 0
        for row in person_facts(h).values()
    )


def _ga_high_deductible_plan(h, sim):
    return any(
        row["high_deductible_plan"] and row["health_insurance_premiums"] > 0
        for row in person_facts(h).values()
    )


def _id_relatives(h, sim):
    # Idaho Code 63-3025D: only for the claimant's immediate family.
    people = person_facts(h)
    return any(people[p]["age"] >= 65 for p, _ in h.dependent_of)


def _id_filing_limit(h, sim):
    # Idaho Code 63-3082: $10 with every return, also at the limit itself.
    income = sim.calculate("irs_gross_income", h.year, map_to="tax_unit")
    limit = sim.calculate("standard_deduction", h.year)
    return (abs(income - limit) < 0.01).any()


def _ia_relief(h, sim):
    people = person_facts(h)
    names = (
        *DEDUCTIONS,
        "qualified_business_income_deduction",
        "charitable_deduction_for_non_itemizers",
    )
    for i, group in enumerate(units(h, "tax_unit")):
        if any(people[p]["age"] >= 65 for p in group):
            if any(sim.calculate(name, h.year)[i] > 0 for name in names):
                return True
    # Rule 701-302.47(3) takes what any agency or a retirement plan found, and a
    # widowed person can have the late spouse's exclusion.
    signs = "social_security_disability disability_benefits is_disabled is_blind"
    signs += " meets_ssi_disability_criteria va_rated_totally_disabled"
    signs += " is_incapable_of_self_care"
    return any(
        row["age"] < 55
        and (
            any(row.get(n) for n in signs.split())
            or row.get(KIND) == "disability"
            or row.get("marital_history") == "widowed"
        )
        and not row["is_permanently_and_totally_disabled"]
        and any(row[n] for n in (*TAXABLE, "taxable_private_pension_income"))
        for row in people.values()
    )


def _private_school(h, sim):
    return any(r["schooling"].startswith("private ") for r in person_facts(h).values())


def _in_lake_county(h, sim):
    county = unit_facts(h, "household")[()]["county_fips"]
    return county == "18089" and sim.calculate("real_estate_taxes", h.year).any()


def _la_filing(h, sim):
    tax = sim.calculate("la_income_tax_before_non_refundable_credits", h.year)
    return ((tax > 0) & ~sim.calculate("tax_unit_is_required_to_file", h.year)).any()


def _ma_water(h, sim):
    bills = unit_facts(h, "spm_unit")[h.people]
    half = float(bills["water_expense"] + bills["sewage_expense"]) / 2
    if not half or not h.facts["household", (), "tenure"].value.startswith("OWNED"):
        return False
    other = _simulation(h, sim.tax_benefit_system)
    # The bill is shared. Try the full allowance on each return.
    tax = sim.calculate("real_estate_taxes", h.year)
    tax = tax + half * sim.calculate("is_tax_unit_head", h.year)
    other.set_input("real_estate_taxes", h.year, tax)
    name = "ma_senior_circuit_breaker"
    change = other.calculate(name, h.year) - sim.calculate(name, h.year)
    return (abs(change) > 0.5).any()


def _ma_circuit_breaker(h, sim):
    # G.L. c. 62, s. 6(k): no credit with help for the rent, and income "from any
    # other source" counts. Both only lower the credit.
    more = "veterans_benefits financial_assistance survivor_benefits "
    more += "child_support_received alimony_income educational_assistance"
    other = unit_facts(h, "spm_unit")[h.people]["housing_assistance"] > 0 or any(
        row.get(name, 0) > 0
        for row in person_facts(h).values()
        for name in more.split()
    )
    # The state's tax office counts SNAP, and the law's words don't.
    other = other or bool(sim.calculate("snap", h.year).any())
    return other and sim.calculate("ma_senior_circuit_breaker", h.year).any()


def _early_withdrawal(h, sim):
    return any(
        r["age"] < 60 and any(r[n] for n in TAXABLE) for r in person_facts(h).values()
    )


def _mi_cash_aid(h, sim):
    credit = sim.calculate("mi_homestead_property_tax_credit", h.year)
    return _cash_aid(h, sim) and (credit > 0).any()


def _minnesota(h, sim):
    return True


def _ny_care(h, sim):
    people = person_facts(h).values()
    business = (*BUSINESS[:2], "partnership_income", "s_corp_income")
    return any(p["pre_subsidy_childcare_expenses"] for p in people) and any(
        p[name] for p in people for name in business
    )


def _ny_district_tax(h, sim):
    earnings = (*BUSINESS[:2], "partnership_self_employment_net_earnings")
    return any(sum(p[n] for n in earnings) > 150000 for p in person_facts(h).values())


def _ny_property_credit(h, sim):
    home = unit_facts(h, "household")[()]
    return (
        home["utilities_in_rent"]
        or any(home[name] > 0 for name in PROPERTY)
        # The credit goes by the tax after STAR, and the text doesn't say who has that.
        or 0
        < sum(r["primary_residence_value"] for r in person_facts(h).values())
        <= 85_000
        or unit_facts(h, "spm_unit")[h.people]["housing_assistance"] > 0
        or len(units(h, "tax_unit")) > 1
    ) and (sim.calculate("adjusted_gross_income", h.year) < 18000.5).any()


def _ny_pension_age(h, sim):
    # Whoever is 59 all year turns 59 and a half on July 1, when the exclusion starts.
    names = *TAXABLE, "taxable_private_pension_income"
    return any(
        row["age"] == 59 and any(row[name] for name in names)
        for row in person_facts(h).values()
    )


def _nj_disability(h, sim):
    # Line 8 and the pension exclusion go by Social Security's idea of a disability.
    # The engine has another for each, and all agree on a lasting inability to work.
    return any(
        not row["is_permanently_and_totally_disabled"]
        and (
            disabled(row)
            or row["is_incapable_of_self_care"]
            or row["social_security_disability"]
        )
        for row in person_facts(h).values()
    )


def _nj_college(h, sim):
    people = person_facts(h)
    return any(
        people[p]["age"] < 22 and people[p]["schooling"] == "college full time"
        for p, _ in h.dependent_of
    )


def _nd_losses(h, sim):
    names = "long_term_capital_gains", "short_term_capital_gains"
    return any(p[n] < 0 for p in person_facts(h).values() for n in names)


def _nd_relative(h, sim):
    # Whoever isn't claimed paid for their own care.
    people = person_facts(h)
    return any(
        (row["other_medical_expenses"] > 0 or row["medical_supplies"] > 0)
        and (row["age"] >= 65 or disabled(row) or row["social_security_disability"])
        for row in (people[p] for p in dict(h.dependent_of))
    )


def _co_widowed(h, sim):
    # The rebate goes to widowed people from 58, however long ago the death was.
    return any(
        p["marital_history"] == "widowed" and 58 <= p["age"] < 65
        for p in person_facts(h).values()
    )


def _nyc_business(h, sim):
    # The city taxes a business too, and its residents get a credit for that (IT-219).
    names = *BUSINESS[:2], "partnership_income"
    return bool(sim.calculate("in_nyc", h.year).any()) and any(
        p[name] > 0 for p in person_facts(h).values() for name in names
    )


def _ny_yonkers(h, sim):
    # The surcharge starts from a tax above zero.
    return bool((sim.calculate("ny_yonkers_income_tax", h.year) < 0).any())


def _mt_elderly_credit(h, sim):
    # Form 2EC asks for more about income and rent.
    credit = sim.calculate("mt_elderly_homeowner_or_renter_credit", h.year)
    return bool(credit.any())


def _mo_investment_tax(h, sim):
    # RSMo 143.171.2(1) and lines 9 and 10 of MO-1040 take off the federal tax without
    # this one.
    return bool(sim.calculate("net_investment_income_tax", h.year).any())


def _mo_city_tax(h, sim):
    # St. Louis doesn't tax what goes from the pay into these, and the engine gets the
    # whole pay. Kansas City's rule couldn't be read.
    names = "traditional_401k_contributions pre_tax_health_insurance_premiums"
    names += " health_savings_account_payroll_contributions"
    home = unit_facts(h, "household")[()]
    city = home["county_fips"] == "29510" or home.get("place_fips") == "38000"
    return city and any(
        row[name] for row in person_facts(h).values() for name in names.split()
    )


def _ri_property_credit(h, sim):
    # RI-1040H for 2026 has other limits and shares of income, wants Social Security for
    # a disability, takes one claim from a home and leaves utilities out of the rent.
    income = sim.calculate("ri_property_tax_household_income", h.year)
    return bool((income <= 41425).any()) and any(
        row["age"] >= 65 or disabled(row) or row["social_security_disability"]
        for row in person_facts(h).values()
    )


def _ri_pension_age(h, sim):
    # Only whoever was born by January 1, 1960, and the text gives no birthday.
    names = *TAXABLE, "taxable_private_pension_income", "social_security_retirement"
    names += "social_security_survivors", "social_security_disability"
    names += ("social_security_dependents",)
    return any(
        row["age"] == 66 and any(row[name] for name in names)
        for row in person_facts(h).values()
    )


def _sc_business_rate(h, sim):
    # I-335: an owner may choose 3% for a part of the profit.
    names = *BUSINESS[:2], "partnership_income", "s_corp_income", "rental_income"
    profit = any(row[n] > 0 for row in person_facts(h).values() for n in names)
    return profit and bool((sim.calculate("sc_taxable_income", h.year) > 30000).any())


def _sc_tuition(h, sim):
    return bool(sim.calculate("sc_tuition_credit", h.year).any())


def _sc_home_insurance(h, sim):
    # TC-44: what the premium exceeds 5% of the income.
    cost = float(unit_facts(h, "spm_unit")[h.people]["homeowners_insurance"])
    high = cost > 0.05 * sim.calculate("adjusted_gross_income", h.year)
    due = sim.calculate("sc_income_tax_before_refundable_credits", h.year) > 0
    return cost > 0 and bool((high & due).any())


def _sc_two_earners(h, sim):
    # The engine leaves a partner's earnings out.
    partner = "partnership_self_employment_net_earnings"
    if h.married_to and any(row[partner] for row in person_facts(h).values()):
        return True
    names = "traditional_401k_contributions pre_tax_health_insurance_premiums"
    names += " health_savings_account_payroll_contributions"
    other = any(row[n] for row in person_facts(h).values() for n in names.split())
    return other and bool(sim.calculate("sc_two_wage_earner_credit", h.year).any())


def _ut_health_credit(h, sim):
    # TC-40A code AN: Medicare's Part B counts too.
    names = "health_insurance_premiums", "medicare_part_b_premium"
    paid = any(row.get(n, 0) > 0 for row in person_facts(h).values() for n in names)
    tax = sim.calculate("ut_income_tax_before_refundable_credits", h.year)
    return paid and bool((tax > 0).any())


def _ut_at_home_parent(h, sim):
    return bool(sim.calculate("ut_at_home_parent_credit", h.year).any())


def _ut_renters(h, sim):
    # Sections 59-2a-101 and 59-2a-205 count less of a rent with utilities, and income
    # that the engine doesn't.
    rows = person_facts(h).values()
    # Widowed people can claim at any age, and the engine wants 67 of them too.
    if any(
        row["marital_history"] == "widowed"
        and row["age"] < 67
        and row["pre_subsidy_rent"]
        for row in rows
    ):
        return True
    other = unit_facts(h, "household")[()]["utilities_in_rent"] or any(
        row["survivor_benefits"] for row in rows
    )
    return bool(other) and bool(sim.calculate("ut_renters_credit", h.year).any())


def _va_premiums(h, sim):
    # Section 58.1-322.03(14): premiums come off from age 66 for low earners.
    if max(row["age"] for row in person_facts(h).values()) < 66:
        return False
    low = sim.calculate("adjusted_gross_income", h.year) <= 30000
    earns = sim.calculate("earned_income", h.year, map_to="tax_unit") >= 20000
    due = sim.calculate("va_taxable_income", h.year) > 0
    return bool((low & earns & due).any())


def _va_itemizers(h, sim):
    # Section 58.1-301(B)(6): medical costs above 10% of the income. Sales tax stays.
    medical = sim.calculate("medical_expense_deduction", h.year) > 0
    withheld = sim.calculate("state_withheld_income_tax", h.year)
    sales = sim.calculate("state_and_local_sales_tax", h.year) > withheld
    itemizes = sim.calculate("tax_unit_itemizes", h.year)
    # Schedule A's line 5a is cut in another order where the state limits them.
    high = sim.calculate("adjusted_gross_income", h.year) > 340_000
    return bool((itemizes & (medical | sales | high)).any())


def _va_birthday(h, sim):
    # Whoever was born before 2 January 1939 gets the whole deduction for age.
    return any(row["age"] == 87 for row in person_facts(h).values())


def _vt_care(h, sim):
    # Section 5824 has followed the federal law of December 31, 2025 since 2026.
    now = sim.calculate("capped_cdcc", h.year)
    return bool((now != sim.calculate("pre_obbba_capped_cdcc", h.year)).any())


def _vt_veterans(h, sim):
    # The credit is the filer's own, and the law doesn't say what a couple gets.
    veterans = [p for p, row in person_facts(h).items() if row["is_veteran"]]
    return len(veterans) > 1 or bool(set(veterans) & set(dict(h.dependent_of)))


def _wa_gains(h, sim):
    # RCW 82.87.080: only gifts to charities run in Washington. RCW 82.87.040: a tax on
    # each person, also on what a fund pays out.
    names = "long_term_capital_gains", "non_sch_d_capital_gains"
    gains = sum(max(row[n], 0) for row in person_facts(h).values() for n in names)
    return gains > 290000


def _wi_homestead(h, sim):
    # Schedule H asks about scholarships, cash aid, depreciation, heat and who can't
    # work, and gives the credit by a table.
    eligible = bool(sim.calculate("wi_homestead_eligible", h.year).any())
    rows = person_facts(h).values()
    return eligible or any(row["social_security_disability"] for row in rows)


def _wi_survivor(h, sim):
    # Section 71.07(6e) gives a survivor the whole property tax back. The payment can
    # also be a child's, and then the home goes for nothing.
    owns = h.facts["household", (), "tenure"].value.startswith("OWNED")
    return owns and any(r[KIND] == "survivor" for r in person_facts(h).values())


def _wv_owners(h, sim):
    # Form HEPTC-1 counts SSI and everybody's income in the home. Owners who are 65 or
    # can't work can have another credit, and veterans one in place of it.
    people = person_facts(h)
    if not any(row["real_estate_taxes"] for row in people.values()):
        return False
    credit = sim.calculate("wv_homestead_excess_property_tax_credit", h.year).any()
    return (
        bool(credit)
        or len(units(h, "tax_unit")) > 1
        or any(row["age"] >= 65 or disabled(row) for row in people.values())
        or any(row["va_rated_totally_disabled"] for row in people.values())
        or any(row[KIND] == "survivor" for row in people.values())
    )


def _wv_family_credit(h, sim):
    # Its table gives the higher share up to each limit, the engine only below it.
    income = sim.calculate("wv_low_income_family_tax_credit_agi", h.year)
    over = income - sim.calculate("wv_low_income_family_tax_credit_fpg", h.year)
    return bool(((over >= 0) & (over <= 2700) & (over % 150 < 0.01)).any())


def _wv_widowed(h, sim):
    # Section 11-21-16(c) gives $2,000 for two years after a death.
    rows = person_facts(h).values()
    return any(row.get("spouse_death_year", 0) >= h.year - 2 for row in rows)


def _ok_claims(h, sim):
    # Forms 538-H and 538-S want an inability to work and count more kinds of income.
    names = "non_sch_d_capital_gains survivor_benefits salt_refund_income rental_income"
    other = any(
        disabled(row) or row["social_security_disability"]
        for row in person_facts(h).values()
    ) or any(row[n] for row in person_facts(h).values() for n in names.split())
    # The state itself pays the relief to whoever gets its supplement all year.
    other = other or bool(sim.calculate("ok_ssp", h.year).any())
    incomes = "ok_gross_income", "ok_stc_gross_income"
    return other and any((sim.calculate(n, h.year) <= 50000).any() for n in incomes)


def _ok_shares(h, sim):
    # The form shares out credits by another income than the statute.
    names = *TAXABLE, "taxable_private_pension_income"
    names += "social_security_retirement", "social_security_disability"
    names += "social_security_survivors", "social_security_dependents"
    if not any(row[n] for row in person_facts(h).values() for n in names):
        return False
    credits = "ok_eitc", "ok_child_care_child_tax_credit"
    return any(sim.calculate(name, h.year).any() for name in credits)


def _ok_tax_limit(h, sim):
    # Schedule 511-D doesn't say which taxes the federal limit cuts.
    parts = "real_estate_taxes", "state_and_local_sales_or_income_tax"
    own, other = (sim.calculate(n, h.year, map_to="tax_unit") for n in parts)
    over = own + other > sim.calculate("salt_cap", h.year)
    itemizes = sim.calculate("tax_unit_itemizes", h.year)
    return bool((itemizes & over & (own > 0)).any())


def _or_medical(h, sim):
    # ORS 316.693: medical costs and premiums come off from age 66.
    older = any(row["age"] >= 66 for row in person_facts(h).values())
    return older and bool(
        (sim.calculate("or_income_tax_before_credits", h.year) > 0).any()
    )


def _or_retirement(h, sim):
    # ORS 316.157 counts money from accounts, gifts and life insurance.
    older = [row for row in person_facts(h).values() if row["age"] >= 62]
    return any(row[n] for row in older for n in TAXABLE) or (
        bool(older) and bool(sim.calculate("or_retirement_credit", h.year).any())
    )


def _or_disability(h, sim):
    # ORS 316.099 and 316.752 ask about school services and a severe disability.
    has = any(
        disabled(row)
        or row["social_security_disability"]
        or row["is_blind"]
        or row["is_incapable_of_self_care"]
        for row in person_facts(h).values()
    )
    return has and bool(
        (sim.calculate("or_income_tax_before_credits", h.year) > 0).any()
    )


def _or_students_care(h, sim):
    # ORS 315.264(5) and (6) have rules of their own for parents who study.
    rows = person_facts(h).values()
    return any(row["pre_subsidy_childcare_expenses"] for row in rows) and any(
        row["schooling"].startswith("college") for row in rows
    )


def _or_young_child(h, sim):
    # The worksheet rounds the share that is lost.
    income = sim.calculate("or_ctc_qualifying_income", h.year)
    band = (income > 27250) & (income < 32250)
    return bool((band & (sim.calculate("or_ctc", h.year) > 0)).any())


def _pa_rebate(h, sim):
    # PA-1000: one claim for a home, more for low incomes and some cities, other ideas
    # of income, disability and widowed people, and no month with cash aid.
    rows = person_facts(h).values()
    income = sim.calculate("pa_property_tax_or_rent_rebate_income", h.year)
    income = income - float(sum(row["salt_refund_income"] for row in rows))
    return bool((income <= 50080).any()) and any(
        row["age"] >= 65
        or (row["age"] >= 50 and row["marital_history"] == "widowed")
        or disabled(row)
        or row["social_security_disability"]
        or row["va_rated_totally_disabled"]
        for row in rows
    )


def _pa_forgiveness(h, sim):
    # Schedule SP counts premiums and deposits from pay, and only children and
    # grandchildren, of any age.
    people, claimed = person_facts(h), dict(h.dependent_of)
    names = "pre_tax_health_insurance_premiums child_support_received"
    names += " health_savings_account_payroll_contributions"
    other = any(
        people[p]["relation"] not in YOUNGER or people[p]["age"] > 18 for p in claimed
    )
    if not other and not any(row[n] for row in people.values() for n in names.split()):
        return False
    children = 9500 * len(claimed)
    income = sim.calculate("pa_eligibility_income", h.year)
    return bool((income <= 13000 + 2250 + children).any())


def _pa_pension(h, sim):
    names = "taxable_private_pension_income", "taxable_ira_distributions"
    names += ("tax_exempt_ira_distributions",)
    rows = person_facts(h).values()
    return any(row["age"] < 60 and any(row[n] for n in names) for row in rows)


def _pa_care(h, sim):
    # Schedule DC cuts the credit by the income that Pennsylvania taxes.
    low = sim.calculate("adjusted_gross_income", h.year) <= 43000
    high = sim.calculate("pa_total_taxable_income", h.year) > 43000
    return bool((low & high & (sim.calculate("pa_cdcc", h.year) > 0)).any())


def _tips_beside_a_service(h, sim):
    # Only the business in which somebody gets tips matters, the employer's for an
    # employee (26 U.S.C. 224(d)(2)(B)).
    rows = person_facts(h).values()
    return any(r["tip_income"] and r["sstb_self_employment_income"] for r in rows)


def _state_fault(states, hits, reason):
    where = f"states/{states.lower()}/tax/" if len(states) == 2 else "states/"
    return Fault(hits.__name__[1:], tuple(states.split()), reason, where, hits)


# Paths are relative to policyengine_us/variables/gov unless marked otherwise.
FAULTS = (
    Fault(
        "ok_stc",
        ("OK",),
        "The sales tax credit overlooks this year's cash assistance.",
        "states/ok/tax/income/credits/ok_stc.py",
        _ok,
    ),
    Fault(
        "or_federal_tax_liability_subtraction",
        ("OR",),
        "A hypothetical Marketplace credit reduces the federal tax subtraction.",
        "states/or/tax/income/subtractions/or_federal_tax_liability_subtraction.py",
        _oregon,
    ),
    Fault(
        "marketplace_premiums",
        (),
        "Premiums count in full where the premium tax credit pays part of them.",
        "variables/household/expense/health/self_employed_health_insurance_premiums.py",
        _premiums,
    ),
    Fault(
        "tips_beside_a_service",
        (),
        "Nobody with a service business, such as music, can deduct tips from a job.",
        "irs/income/taxable_income/deductions/tip_income/"
        "tip_income_deduction_occupation_requirement_met.py",
        _tips_beside_a_service,
    ),
    Fault(
        "wi_standard_deduction",
        ("WI",),
        "The engine follows the printed table, and the question the formula.",
        "states/wi/tax/income/wi_standard_deduction.py",
        _wisconsin,
    ),
    _state_fault("ND", _nd_renters_refund, "The refund counts utilities in rent."),
    Fault(
        "ne_refundable_ctc",
        ("NE",),
        "The credit depends on each child's care and on a total for the state.",
        "states/ne/tax/income/credits/ctc/refundable/ne_refundable_ctc_eligible_child.py",
        _ne,
    ),
    Fault(
        "private_school_meals",
        # Not where the law takes in private schools that join, since the question says
        # that every school joins: Michigan (MCL 388.1630d) and the District of
        # Columbia (D.C. Code 38-822.03(a)(1)), for example. Maine and Vermont cover
        # some private schools or pupils only, Ohio only chartered schools, and the
        # law of Georgia, New Hampshire and Texas doesn't say.
        tuple("AR AZ CA CO DE GA HI ME NC NH OH OR RI SC SD TX UT VT WA".split()),
        "A private pupil gets free meals that the state's law may not give them.",
        "usda/school_meals/school_meal_tier.py",
        _meals,
    ),
    Fault(
        "ga_pathways",
        ("GA",),
        "An adult who works or studies may qualify for Georgia Pathways.",
        "hhs/medicaid/eligibility/categories/is_medicaid_1115_mec_adult.py",
        _ga,
    ),
    Fault(
        "tn_tenncare",
        ("TN",),
        "The higher limit is only for a child who loses Medicaid.",
        "parameters/gov/hhs/medicaid/eligibility/categories/*_child/income_limit.yaml",
        _tn,
    ),
    Fault(
        "ny_tanf_shelter_allowance",
        ("NY",),
        "The city's shelter allowance applies outside New York City.",
        "states/ny/otda/tanf/ny_tanf_shelter_allowance.py",
        _ny,
    ),
    Fault(
        "ar_regular_income_tax",
        ("AR",),
        "The engine follows the printed tax table, and the question the brackets.",
        "states/ar/tax/income/ar_income_tax_helpers.py",
        _ar,
    ),
    Fault(
        "ct_amt",
        ("CT",),
        "The state's own minimum tax beside a federal one isn't worked out.",
        "states/ct/tax/income/amt/ct_amt.py",
        _amt,
    ),
    Fault(
        "ca_tanf_october",
        ("CA",),
        "The increase of cash aid in October 2026 doesn't count.",
        "states/ca/cdss/tanf/cash/eligibility/ca_tanf_maximum_payment.py",
        _ca,
    ),
    Fault(
        "hi_tanf_first_months",
        ("HI",),
        "Cash aid is cut from the first month, not after two.",
        "states/hi/dhs/tanf/hi_tanf_maximum_benefit.py",
        _hi,
    ),
    Fault(
        "hi_snap_heating_cooling",
        ("HI",),
        "Heat or cooling selects an allowance of $0 and drops the one for power.",
        "usda/snap/income/deductions/shelter/snap_utility_allowance_type.py",
        _hi_utilities,
    ),
    Fault(
        "newborn",
        (),
        "The text says that a mother had Medicaid at a birth if she qualified, and "
        "that gives her baby Medicaid whatever the income.",
        "variables/gov/hhs/medicaid/eligibility/categories/deemed_newborn/",
        _newborn,
    ),
    Fault(
        "tanf_recipient",
        (),
        "Every month of cash aid counts as a family's first.",
        "variables/gov/hhs/tanf/cash/eligibility/is_tanf_enrolled.py",
        _recipient,
    ),
    Fault(
        "cash_aid_income",
        (),
        "Cash aid lacks an income of this home, or counts one that the state doesn't.",
        "parameters/gov/hhs/tanf/cash/income/sources/unearned.yaml",
        _cash_aid_income,
    ),
    Fault(
        "ssi_income",
        (),
        "SSI lacks an income of this home, or counts one that it leaves out.",
        "parameters/gov/ssa/ssi/income/sources/unearned.yaml",
        _ssi_income,
    ),
    Fault(
        "uncounted_income",
        (),
        "The benefit's list of income leaves out a kind that this home has.",
        "parameters/gov/usda/wic/income/sources.yaml",
        _uncounted_income,
    ),
    Fault(
        "taxable_scholarship",
        (),
        "A scholarship beyond tuition is income, and the engine has no place for it.",
        "parameters/gov/irs/gross_income/sources.yaml",
        _scholarship,
    ),
    Fault(
        "partners_care_credit",
        (),
        "The credit for care doesn't see that a partner works.",
        "variables/gov/irs/income/adjusted_earnings.py",
        _partners_care,
    ),
    Fault(
        "large_mortgage",
        (),
        "The worksheet rounds the share of the interest that counts.",
        "variables/household/expense/tax_unit/mortgage_interest_structure.py",
        _large_mortgage,
    ),
    Fault(
        "snap_uneven_cash_aid",
        (),
        "SNAP takes a twelfth of the year's cash aid and not each month's.",
        "parameters/gov/usda/snap/income/sources/unearned_spm_unit.yaml",
        _uneven_cash_aid,
    ),
    Fault(
        "shared_plan",
        (),
        "A premium counts as its payer's, also what it costs to cover somebody else.",
        "variables/household/expense/health/"
        "medical_expense_health_insurance_premiums.py",
        _shared_plan,
    ),
    Fault(
        "medicaid_uninsured_child",
        (),
        "A child counts as insured by a premium credit or program that nobody uses.",
        "hhs/medicaid/eligibility/categories/adult/"
        "has_child_coverage_for_medicaid_adult_group.py",
        _childs_plan,
    ),
    Fault(
        "vt_renter_credit",
        ("VT",),
        # 32 V.S.A. 6061 and Act 169 of 2026, section 16(b): 12.5% and $3,250.
        "The rate, maximum and income limits are those for rent paid in 2025.",
        "states/vt/tax/income/credits/renter/vt_renter_credit.py",
        _vermont,
    ),
    Fault(
        "me_tanf",
        ("ME",),
        # 10-144 C.M.R. chapter 331 as amended for October 2025 and for October 2026.
        "The payments and the standard of need are those of October 2024.",
        "states/me/dhhs/tanf/me_tanf.py",
        _maine,
    ),
    Fault(
        "la_snap_savings",
        ("LA",),
        # The federal chart of November 18, 2026 has it, without a first day. For homes
        # with somebody elderly or disabled it was $4,500 until October by federal law.
        "The state has a limit on savings again: $3,000, or $4,750 if somebody is "
        "elderly or disabled.",
        "parameters/gov/hhs/tanf/non_cash/asset_limit.yaml",
        _too_much_saved,
    ),
    Fault(
        "ny_property",
        ("NY",),
        "Only homes with earnings or care costs may own as much as they like.",
        "parameters/gov/hhs/tanf/non_cash/asset_limit.yaml",
        _ny_property,
    ),
    Fault(
        "working_disabled",
        (),
        "Medicaid for working people asks for another kind of disability.",
        "hhs/medicaid/eligibility/categories/is_working_disabled_buy_in_for_medicaid.py",
        _working_disabled,
    ),
    Fault(
        "uncounted_property",
        (),
        "Aid may count a second vehicle or other real estate, and the engine doesn't.",
        "ssa/ssi/eligibility/resources/ssi_countable_resources.py",
        _uncounted_property,
    ),
    Fault(
        "vehicles",
        (),
        "Cash aid counts several vehicles as one, or a vehicle without its loan.",
        "states/ca/cdss/tanf/cash/resources/ca_tanf_countable_vehicle_value.py",
        _vehicles,
    ),
    Fault(
        "one_vehicle",
        (),
        "Cash aid or SNAP may count a car that the engine leaves out.",
        "usda/snap/eligibility/meets_snap_asset_test.py",
        _one_vehicle,
    ),
    Fault(
        "local_income_tax_deduction",
        # The text gives Maryland's county tax together with the state's.
        (*NO_LOCAL_TAX, "DE", "IN", "MO", "NY"),
        "The local income tax paid could change a deduction, and the text lacks it.",
        "local/tax/income/local_income_tax.py",
        _local_tax,
    ),
    Fault(
        "deductions_choice",
        (),
        # 26 U.S.C. 63(e). The question says that they take the lowest tax.
        "The other choice of deductions leaves a lower tax with the state's.",
        "irs/income/taxable_income/deductions/tax_unit_itemizes.py",
        _deductions,
    ),
    Fault(
        "sales_tax_choice",
        (),
        "Another choice between sales and income tax may be right for the state.",
        "irs/income/taxable_income/deductions/itemizing/"
        "state_and_local_sales_or_income_tax.py",
        _sales_tax,
    ),
    Fault(
        "child_without_a_parent",
        (),
        "Medicaid takes whoever claims a child for its parent.",
        "hhs/medicaid/income/medicaid_claimed_by_parent_in_tax_unit.py",
        _child_without_a_parent,
    ),
    Fault(
        "parents_apart",
        (),
        "Medicaid can miss a parent without a claim to the child, or a claimed one.",
        "hhs/medicaid/eligibility/categories/parent/"
        "is_medicaid_caretaker_of_dependent_child.py",
        _parents_apart,
    ),
    Fault(
        "claim_beside_a_parent",
        (),
        "The law doesn't let this person claim the child.",
        "the question, and no formula",
        _claim_beside_a_parent,
    ),
    Fault(
        "somebodys_child",
        (),
        "The earned income credit goes to somebody's qualifying child.",
        "../household/demographic/person/is_qualifying_child_of_another_taxpayer.py",
        _somebodys_child,
    ),
    Fault(
        "care_for_others",
        (),
        "The credit for care goes to people without a qualifying child.",
        "irs/credits/cdcc/cdcc_eligible.py",
        _care_for_others,
    ),
    Fault(
        "claimed_persons_costs",
        (),
        "A claimed person's costs are deducted on another's return.",
        "irs/income/taxable_income/deductions/itemizing/",
        _claimed_persons_costs,
    ),
    Fault(
        "meals_through_medicaid",
        # The states of USDA's demonstration, but for Minnesota.
        tuple(
            "AL AR AZ CA CO CT DE FL GA IA ID IL IN KS KY LA MA MD ME MI MT NC ND NE "
            "NJ NM NV NY OH OK OR PA RI SC TN TX UT VA VT WA WI WV WY".split()
        ),
        "School meals don't look at Medicaid.",
        "usda/school_meals/school_meal_tier.py",
        _meals_through_medicaid,
    ),
    Fault(
        "head_start_family",
        (),
        "Head Start counts people outside the parents' family.",
        "hhs/head_start/is_head_start_income_eligible.py",
        _head_start_family,
    ),
    Fault(
        "students_food",
        (),
        "SNAP takes the wrong person for a student's child's parent.",
        "usda/snap/eligibility/student/meets_snap_parent_exception.py",
        _students_food,
    ),
    Fault(
        "disabled_widow",
        (),
        "Medicare depends on how long the benefit has been paid.",
        "hhs/medicare/",
        _disabled_widow,
    ),
    Fault(
        "state_fund_deduction",
        (),
        # 2025 instructions for Schedule A, line 5a. The engine has Maryland's only.
        "The deduction for state income tax lacks what workers pay into state funds.",
        "irs/income/taxable_income/deductions/itemizing/"
        "state_and_local_sales_or_income_tax.py",
        _state_funds,
    ),
    _state_fault(
        " ".join(sorted({s for states in STATE_LINES.values() for s in states})),
        _state_line,
        "The state return handles this income or expense differently.",
    ),
    _state_fault(
        "AR DE GA HI ID MD MI MO",
        _disability_kind,
        "The state asks about a different kind of disability.",
    ),
    _state_fault(
        "AL AR GA IN KY MS UT VT",
        _claimed_relatives,
        "An exemption or credit goes by other relatives.",
    ),
    _state_fault(
        "CT DE ID MI NM", _claimed_person, "A claimed person's facts count wrongly."
    ),
    _state_fault("AL MS", _surviving_spouse, "The state lacks this filing status."),
    _state_fault("AL", _al_new_car, "Interest on a new car is deductible."),
    _state_fault("AR", _ar_retired, "A small pension or two losses count otherwise."),
    _state_fault(
        "AZ", _az_subtractions, "Limits for care costs or gains aren't clear."
    ),
    _state_fault(
        "AZ CA CO DC HI IN MA ME MI MO MT ND NJ NM NY PA RI UT VT WI",
        _shared_rent,
        "Who pays which part of the rent or heat isn't clear.",
    ),
    _state_fault("DE", _de_couples, "The other choice of deductions is cheaper."),
    _state_fault("GA", _ga_returns, "State taxes and some incomes count otherwise."),
    _state_fault("LA", _la_medical, "Medical costs are compared with another amount."),
    _state_fault("MA", _ma_student_loans, "Interest may be deductible in full."),
    _state_fault("MD", _md_amounts, "Spouses' shares or the surtax differ."),
    _state_fault("MI", _mi_homestead, "The credit asks for more facts."),
    _state_fault("MI", _mi_investments, "Older people's deduction is another."),
    _state_fault("NC", _nc_children, "The deduction may ask for a federal credit."),
    _state_fault("NM", _nm_rebate, "The rebate may count all pay."),
    _state_fault("OH", _oh_couples, "Other income hides or opens a couple's credit."),
    _state_fault("VA", _va_birthday, "The deduction for age depends on a birthday."),
    _state_fault("AR", _ar_adjustments, "Texarkana pay or premiums may be exempt."),
    _state_fault("AZ", _az_household_credits, "Household credit limits differ."),
    _state_fault("CA", _ca_return, "Minimum tax, mortgage caps or care rates differ."),
    _state_fault("DC", _dc_federal_deductions, "Federal deductions are missing."),
    _state_fault("DC", _dc_savings, "Cash aid may have a lower limit on savings."),
    _state_fault("DC", _dc_disability, "Social Security has to find the disability."),
    _state_fault("DE", _wilmington_professionals, "City tax misses business income."),
    _state_fault("GA", _ga_high_deductible_plan, "Plan premiums may be deductible."),
    _state_fault("IA", _ia_relief, "Deductions or retirement exclusions differ."),
    _state_fault(
        "ID", _id_relatives, "The credit may go to somebody outside a family."
    ),
    _state_fault("ID", _id_filing_limit, "The $10 tax is missing at the limit itself."),
    _state_fault("IN LA", _private_school, "Private school costs may be deductible."),
    _state_fault("IN", _in_lake_county, "Lake County has a property tax credit."),
    _state_fault("LA", _la_filing, "State tax shows despite no federal filing duty."),
    _state_fault("MA", _ma_disabled_aid, "Aid asks for another kind of disability."),
    _state_fault("MA", _ma_water, "The credit leaves out water and sewer bills."),
    _state_fault("MA", _ma_circuit_breaker, "Aid and income limit the credit more."),
    _state_fault(
        "AR ME MI MS", _early_withdrawal, "Pension relief starts at another age."
    ),
    _state_fault("MI", _mi_cash_aid, "Cash aid affects the property tax credit."),
    _state_fault(
        "MN",
        _minnesota,
        "Refunds and credits for rent, marriage, loans and college savings differ.",
    ),
    _state_fault("NY", _ny_care, "Business earnings for the care credit differ."),
    _state_fault("NY", _ny_district_tax, "The commuter district may tax earnings."),
    _state_fault("NY", _ny_property_credit, "Rent or property may limit the credit."),
    _state_fault("NY", _ny_pension_age, "The exclusion starts during the year."),
    _state_fault("NJ", _nj_disability, "Relief asks for another kind of disability."),
    _state_fault("NJ", _nj_college, "A college student may bring another exemption."),
    _state_fault("ND", _nd_losses, "Losses affect the capital gain exclusion."),
    _state_fault("ND", _nd_relative, "Care of a relative may earn a credit."),
    _state_fault("CO", _co_widowed, "Widowed people may qualify after two years."),
    _state_fault(
        "NY", _nyc_business, "A credit for the city's business tax is missing."
    ),
    _state_fault("NY", _ny_yonkers, "The surcharge can't be below zero."),
    _state_fault("MT", _mt_elderly_credit, "The credit asks for more facts."),
    _state_fault("MO", _mo_investment_tax, "A federal tax comes off that shouldn't."),
    _state_fault("MO", _mo_city_tax, "The city taxes less than the whole pay."),
    _state_fault("MO", _mo_couple, "The form rounds each spouse's share of income."),
    _state_fault("MO", _mo_property_credit, "The credit comes from a printed table."),
    _state_fault("OK", _ok_claims, "Claims ask for more about income or disability."),
    _state_fault(
        "OK", _ok_shares, "The form and the statute share credits differently."
    ),
    _state_fault(
        "OK", _ok_tax_limit, "Which taxes the federal limit cuts isn't clear."
    ),
    _state_fault("OR", _or_medical, "A deduction for medical costs is missing."),
    _state_fault("OR", _or_retirement, "The credit counts other income."),
    _state_fault("OR", _or_disability, "The credits ask for another disability."),
    _state_fault("OR", _or_students_care, "Students have a credit of their own."),
    _state_fault("OR", _or_young_child, "The form rounds the credit."),
    _state_fault("PA", _pa_rebate, "The rebate has more conditions and parts."),
    _state_fault("PA", _pa_forgiveness, "Income and children count differently."),
    _state_fault("PA", _pa_pension, "Payments after retiring early may be exempt."),
    _state_fault("PA", _pa_care, "The credit has a lower limit for some."),
    _state_fault("RI", _ri_property_credit, "The credit has other limits for 2026."),
    _state_fault("RI", _ri_pension_age, "Relief depends on a birthday."),
    _state_fault("SC", _sc_business_rate, "Business profit may be taxed at 3%."),
    _state_fault("SC", _sc_tuition, "The credit depends on a diploma and hours."),
    _state_fault("SC", _sc_home_insurance, "A credit for the premium is missing."),
    _state_fault("SC", _sc_two_earners, "The credit goes by other wages."),
    _state_fault("UT", _ut_health_credit, "A credit for premiums is missing."),
    _state_fault("UT", _ut_at_home_parent, "The credit asks for care at home."),
    _state_fault("UT", _ut_renters, "The refund counts utilities or lacks income."),
    _state_fault("VA", _va_premiums, "A deduction for premiums is missing."),
    _state_fault("VA", _va_itemizers, "The state's own itemized deductions differ."),
    _state_fault("VT", _vt_care, "The credit follows an older federal law."),
    _state_fault("VT", _vt_veterans, "Whose credit it is isn't clear."),
    _state_fault("WA", _wa_gains, "Gifts and a fund's gains count otherwise."),
    _state_fault("WI", _wi_homestead, "The credit asks for more facts."),
    _state_fault("WI", _wi_survivor, "The credit for the property tax is missing."),
    _state_fault("WV", _wv_owners, "Credits for owners ask for more facts."),
    _state_fault("WV", _wv_family_credit, "The share at a limit is one step too low."),
    _state_fault("WV", _wv_widowed, "An exemption is missing."),
)


def found(h, simulation) -> list[str]:
    return [
        fault.name
        for fault in FAULTS
        if (not fault.states or h.state in fault.states) and fault.hits(h, simulation)
    ]
