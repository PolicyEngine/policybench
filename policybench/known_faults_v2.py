"""Homes for which policyengine-us 2.276.19 can't give right answers.

Each fault is one that a reader found and that the engine's maintainers have on their
list, or a point where the engine follows another rule than the question states or
takes an amount that the text doesn't give. When a newer engine is pinned, run one home
for each before you take it out.
"""

from collections.abc import Callable
from dataclasses import dataclass
from functools import cache
from math import ceil

from .answers_v2 import ANSWERS, values
from .fact_spec_v2 import person_facts, unit_facts, units
from .health_facts_v2 import mothers
from .retirement_facts_v2 import TAXABLE

BUSINESS = (
    "self_employment_income",
    "sstb_self_employment_income",
    "partnership_s_corp_income",
)
NO_LOCAL_TAX = next(a.not_in for a in ANSWERS if a.name == "local_income_tax")

STATE_LINES = {
    # AR1000ADJ 17, N-11 A-6, 1299-C 5740, IN Sch 6 861, IA Sch 1 19ee,
    # K-91, 502SU tt and NM 7-2-41.
    "educator_expense": ("AR", "HI", "IL", "IN", "IA", "KS", "MD", "NM"),
    "disability_benefits": ("AL", "CO"),  # Form 40 and CO pension subtraction
    "social_security_disability": ("CO",),  # Disability Assistance Credit
    "workers_compensation": ("ID",),  # Form 39R 20 takes off premiums.
    "non_sch_d_capital_gains": ("AL", "AR", "MT", "ND", "NJ"),
    "fsla_overtime_premium": ("AL",),  # Form 40 overtime exclusion
    "alimony_income": ("CA", "NY"),  # Schedule CA and NY Tax Law 612(w)
    "alimony_expense": ("CA", "NY"),
    "traditional_ira_contributions": ("AR",),  # AR1000ADJ 3
    "health_savings_account_deposits": ("AR",),  # AR1000ADJ 5
    "student_loan_interest": ("AR",),  # AR1000ADJ 6
    # AR1075, Kentucky education credit and G.L. c. 62, s. 3(B)(a)(11).
    "qualified_tuition_expenses": ("AR", "KY", "MA"),
    "charitable_non_cash_donations": ("MA",),  # G.L. c. 62, s. 3(B)(a)(13)
    "taxable_401k_distributions": ("MI",),  # MCL 206.30(8)
    # DC child care credits and Louisiana's credit order, R.S. 47:1675(B).
    "pre_subsidy_childcare_expenses": ("DC", "LA", "NE", "NM"),
    "housing_assistance": ("NM",),  # The rebate counts the full rent.
    "tip_income": ("NY",),  # Tax Law 612(c)(48)
    "w2_wages_from_qualified_business": ("NY",),  # Tax Law 612(c)(39)
    # Missouri's business deduction and New York's separate S election.
    "s_corp_income": ("MO", "NY"),
    "self_employment_income": ("MO",),
    "sstb_self_employment_income": ("MO",),
    "partnership_income": ("MO",),
    "is_veteran": ("NJ",),
    "is_disabled": ("NJ",),
    "meets_ssi_disability_criteria": ("NJ",),
    "is_permanently_and_totally_disabled": ("NJ",),
    "tax_exempt_interest_income": ("MS",),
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
    return (sim.calculate("nd_renters_refund", h.year) > 0).any()


def _ne(h, sim):
    people = person_facts(h)
    eligible = sim.calculate("ne_refundable_ctc_eligible_child", h.year)
    low = sim.calculate("ne_refundable_ctc_income_eligible", h.year)
    credit = sim.calculate("ne_refundable_ctc", h.year)
    for i, group in enumerate(units(h, "tax_unit")):
        if credit[i] and not low[i]:
            for p in group:
                cost = people[p]["pre_subsidy_childcare_expenses"]
                if eligible[h.people.index(p)] and not cost:
                    return True
    return False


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


def _louisiana(h, sim):
    special = sim.calculate("has_usda_elderly_disabled", h.year).any()
    limit = 4500 if special else 3000
    saved = sim.calculate("snap_assets", h.year)[0]
    return saved > limit and bool(sim.calculate("snap", h.year).any())


def _state_line(h, sim):
    return any(
        fact.value > 0
        for (_, _, name), fact in h.facts.items()
        if h.state in STATE_LINES.get(name, ())
    )


def _disability_kind(h, sim):
    for person, row in person_facts(h).items():
        disabled = row["is_disabled"]
        permanent = row["is_permanently_and_totally_disabled"]
        if disabled and not permanent:
            return True
        if h.state == "HI" and row["is_blind"] and not disabled:
            return True
        # Idaho and Arkansas ask about developmental disabilities.
        dependent = h.state == "AR" and person in dict(h.dependent_of)
        if permanent and (h.state == "ID" or dependent):
            return True
    return False


def _ar_adjustments(h, sim):
    if unit_facts(h, "household")[()].get("place_fips") == "68810":
        return True
    premiums = sim.calculate("health_insurance_premiums", h.year) > 0
    return any(((sim.calculate(n, h.year) > 0) & premiums).any() for n in BUSINESS)


def _az_household_credits(h, sim):
    people = person_facts(h)
    return (
        any(people[p]["age"] >= 65 for p, _ in h.dependent_of)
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
    return (debt > 750_000).any() or any(
        ((agi == limit) & (care > 0)).any() for limit in (40_000, 70_000, 100_000)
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
    return any(
        row["age"] < 55
        and row["social_security_disability"]
        and not row["is_permanently_and_totally_disabled"]
        and any(row[n] for n in (*TAXABLE, "taxable_private_pension_income"))
        for row in people.values()
    )


def _in_private_school(h, sim):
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


def _me_early_withdrawal(h, sim):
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
        or home["household_other_real_estate_equity"] > 0
        or home["household_rental_property_equity"] > 0
        or len(units(h, "tax_unit")) > 1
    ) and (sim.calculate("adjusted_gross_income", h.year) <= 18000).any()


def _ny_tuition(h, sim):
    return any(
        p.get("qualified_tuition_expenses", 0) > 0
        and (p["educational_assistance"] > 0 or p["finished_four_years_of_college"])
        for p in person_facts(h).values()
    )


def _nj_college(h, sim):
    people = person_facts(h)
    return any(
        people[p]["age"] < 22 and people[p]["schooling"] == "college full time"
        for p, _ in h.dependent_of
    )


def _mo_investment_income(h, sim):
    income = sim.calculate("eitc_relevant_investment_income", h.year)
    return ((sim.calculate("eitc", h.year) > 0) & (income > 4400)).any()


GAINS = ("long_term_capital_gains", "short_term_capital_gains")


def _nd_losses(h, sim):
    return any(p[n] < 0 for p in person_facts(h).values() for n in GAINS)


def _dependents_gains(h, sim):
    people = person_facts(h)
    income = (*GAINS, "qualified_dividend_income", "non_sch_d_capital_gains")
    return any(people[p][n] for p, _ in h.dependent_of for n in income)


def _nd_relative(h, sim):
    return len(h.people) > 1 and any(
        p["other_medical_expenses"] > 0
        and (p["age"] >= 65 or p["is_disabled"] or p["meets_ssi_disability_criteria"])
        for p in person_facts(h).values()
    )


def _ut_rent_with_utilities(h, sim):
    return (
        unit_facts(h, "household")[()]["utilities_in_rent"]
        and (sim.calculate("ut_renters_credit", h.year) > 0).any()
    )


def _young_widows(h, sim):
    return any(
        p["marital_history"] == "widowed" and p["age"] < 67
        for p in person_facts(h).values()
    )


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
        "Paying for one child's care qualifies another child.",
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
        _louisiana,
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
    _state_fault("AR", _ar_adjustments, "Texarkana pay or premiums may be exempt."),
    _state_fault("AZ", _az_household_credits, "Household credit limits differ."),
    _state_fault("CA", _ca_return, "Minimum tax, mortgage caps or care rates differ."),
    _state_fault("DC", _dc_federal_deductions, "Federal deductions are missing."),
    _state_fault("DE", _wilmington_professionals, "City tax misses business income."),
    _state_fault("GA", _ga_high_deductible_plan, "Plan premiums may be deductible."),
    _state_fault("IA", _ia_relief, "Deductions or retirement exclusions differ."),
    _state_fault("IN", _in_private_school, "Private school costs may be deductible."),
    _state_fault("IN", _in_lake_county, "Lake County has a property tax credit."),
    _state_fault("LA", _la_filing, "State tax shows despite no federal filing duty."),
    _state_fault("MA", _ma_water, "The credit leaves out water and sewer bills."),
    _state_fault("ME", _me_early_withdrawal, "Pension relief may start too soon."),
    _state_fault("MI", _mi_cash_aid, "Cash aid affects the property tax credit."),
    _state_fault(
        "MN",
        _minnesota,
        "Refunds and credits for rent, marriage, loans and college savings differ.",
    ),
    _state_fault("NY", _ny_care, "Business earnings for the care credit differ."),
    _state_fault("NY", _ny_district_tax, "The commuter district may tax earnings."),
    _state_fault("NY", _ny_property_credit, "Rent or property may limit the credit."),
    _state_fault("NY", _ny_tuition, "Grants or past study may limit tuition relief."),
    _state_fault("NJ", _nj_college, "A college student may bring another exemption."),
    _state_fault("MO", _mo_investment_income, "The investment income cap is lower."),
    _state_fault("ND", _nd_losses, "Losses affect the capital gain exclusion."),
    _state_fault("MT ND", _dependents_gains, "A child's gains lower the parents' tax."),
    _state_fault("ND", _nd_relative, "Care of a relative may earn a credit."),
    _state_fault("UT", _ut_rent_with_utilities, "The credit counts less of the rent."),
    _state_fault("CO PA UT", _young_widows, "A widow may qualify after two years."),
)


def found(h, simulation) -> list[str]:
    return [
        fault.name
        for fault in FAULTS
        if (not fault.states or h.state in fault.states) and fault.hits(h, simulation)
    ]
