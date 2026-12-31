"""Homes for which policyengine-us 2.276.19 can't give right answers.

Each fault is one that a reader found and that the engine's maintainers have on their
list, or a point where the engine follows another rule than the question states. When
a newer engine is pinned, run one home for each before you take it out.
"""

from collections.abc import Callable
from dataclasses import dataclass
from math import ceil

from .fact_spec_v2 import person_facts, unit_facts, units


@dataclass(frozen=True)
class Fault:
    name: str
    states: tuple[str, ...]
    reason: str
    where: str
    hits: Callable


def _simulation(h, system):
    from policyengine_us import Simulation

    from .engine_situation_v2 import situation
    from .household_facts_v2 import engine_inputs

    data = situation(h, engine_inputs(h), system.variables)
    return Simulation(situation=data, tax_benefit_system=system)


def _ok(h, sim):
    if not sim.calculate("tanf", h.year).any():
        return False
    for month in range(1, 13):
        period = f"{h.year}-{month:02}"
        if sim.calculate("tanf", period).any():
            members = sim.calculate("ok_tanf_is_assistance_unit_member", period)
            credits = sim.calculate("ok_stc", h.year)
            for group, credit in zip(units(h, "tax_unit"), credits, strict=True):
                if credit and any(members[h.people.index(p)] for p in group):
                    return True
    return False


def _oregon(h, sim):
    if any(row["coverage"] == "marketplace" for row in person_facts(h).values()):
        return False
    ptc = sim.calculate("assigned_aca_ptc", h.year)
    if not ptc.any():
        return False
    # Reapply the subtraction's cap and credit floors without the hypothetical PTC.
    actual = _simulation(h, sim.tax_benefit_system)
    actual.set_input("assigned_aca_ptc", h.year, ptc * 0)
    return _tax_changes(h, sim, actual, "or")


def _tax_changes(h, sim, other, state):
    for suffix in ("income_tax_before_refundable_credits", "refundable_credits"):
        name = f"{state}_{suffix}"
        old, new = (float(s.calculate(name, h.year).sum()) for s in (sim, other))
        if abs(round(old * 100) - round(new * 100)) > 50:
            return True
    return False


def _nd(h, sim):
    # The question gives no split between rent and the landlord's utility bill.
    return unit_facts(h, "household")[()]["utilities_in_rent"] and bool(
        sim.calculate("nd_renters_refund", h.year).any()
    )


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
    from .engine_situation_v2 import december_system

    # SD, SC and HI change during 2026. Compare the two December answers
    # after keeping public pupils' actual tiers and restoring private pupils'.
    dec = _simulation(h, december_system())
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


def _ny(h, sim):
    if sim.calculate("in_nyc", h.year).any() or not sim.calculate("tanf", h.year).any():
        return False
    return bool(sim.calculate("ny_tanf_shelter_allowance", h.year).any())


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
    for month in range(1, 13):
        period = f"{h.year}-{month:02}"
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
    if variables[name].definition_period != "month" or not _cash_aid(h, sim):
        return False
    grants = [
        float(sim.calculate(name, f"{h.year}-{month:02}").sum())
        for month in range(1, 13)
    ]
    uneven = max(grants) - min(grants) > 0.005
    return uneven and bool(sim.calculate("snap", h.year).any())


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
        "nd_renters_refund",
        ("ND",),
        "The refund counts utilities paid through rent.",
        "states/nd/tax/property/renters_refund/nd_renters_refund.py",
        _nd,
    ),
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
        # some private schools or pupils only.
        tuple("AR AZ CA CO DE HI ME NC OR RI SC SD UT VT WA".split()),
        "A private pupil gets a meal benefit reserved for public schools.",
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
        "ca_tanf_october",
        ("CA",),
        "The increase of cash aid in October 2026 doesn't count.",
        "states/ca/cdss/tanf/cash/eligibility/ca_tanf_maximum_payment.py",
        _cash_aid,
    ),
    Fault(
        "hi_tanf_first_months",
        ("HI",),
        "Cash aid is cut from the first month, not after two.",
        "states/hi/dhs/tanf/hi_tanf_maximum_benefit.py",
        _cash_aid,
    ),
    Fault(
        "hi_snap_heating_cooling",
        ("HI",),
        "Heat or cooling selects an allowance of $0 and drops the one for power.",
        "usda/snap/income/deductions/shelter/snap_utility_allowance_type.py",
        _hi_utilities,
    ),
    Fault(
        "mn_mfip_food_part",
        ("MN",),
        "Families with cash aid get its food part in place of SNAP.",
        "states/mn/dcyf/mfip/mn_mfip.py",
        _cash_aid,
    ),
    Fault(
        "snap_uneven_cash_aid",
        (),
        "SNAP takes a twelfth of the year's cash aid and not each month's.",
        "parameters/gov/usda/snap/income/sources/unearned_spm_unit.yaml",
        _uneven_cash_aid,
    ),
)


def found(h, simulation) -> list[str]:
    return [
        fault.name
        for fault in FAULTS
        if (not fault.states or h.state in fault.states) and fault.hits(h, simulation)
    ]
