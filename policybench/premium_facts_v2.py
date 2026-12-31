"""Health insurance premiums and out-of-pocket medical costs."""

from .fact_spec_v2 import (
    SELF_EMPLOYED,
    FactSpec,
    Key,
    Settled,
    Value,
    listed,
    missing,
    person_facts,
)

EMPLOYER = "employer_sponsored_insurance_premiums"
BEFORE = "pre_tax_health_insurance_premiums"
AFTER = "health_insurance_premiums"
CARE = "other_medical_expenses"
SUPPLIES = "medical_supplies"
MEDICINE = "over_the_counter_health_expenses"
SHARE = "employer_contribution_to_health_insurance_premiums_category"
AMOUNTS = (EMPLOYER, BEFORE, AFTER, CARE, SUPPLIES, MEDICINE)
PLANS = {
    "job": "{name}'s job provides health insurance for {members} all year.",
    "former": "{name}'s former employer provides health insurance for {members} all "
    "year.",
    "business": "{name}'s own business provides health insurance for {members} all "
    "year.",
    "marketplace": "{name} bought health insurance for {members} for all of the year "
    "on the health insurance Marketplace.",
    "direct": "{name} bought health insurance for {members} for all of the year "
    "straight from an insurance company.",
}
# Nobody in the home holds a plan that covers the person.
OTHERS = {
    "outside": "The job of somebody who lives elsewhere provides health insurance for "
    "{name} all year, and nobody in this home pays for it.",
    "none": "{name} has no health insurance that somebody bought or that comes with a "
    "job or a business.",
}
EMPLOYERS = ("job", "former", "outside")
MARKETPLACE = "has_marketplace_health_coverage_at_interview"
PRIVATE = "has_non_marketplace_direct_purchase_health_coverage_at_interview"
COSTS = {
    CARE: "medical care, after reimbursements",
    SUPPLIES: "medical supplies bought without a prescription",
    MEDICINE: "nonprescription medicine",
}
MEDICARE = "medicare_part_b_premium"
# The business that a plan of one's own belongs to, by what it pays.
KINDS = dict(
    zip(SELF_EMPLOYED, ("SCHEDULE_C", "SCHEDULE_C", "PARTNERSHIP"), strict=True)
)
KINDS["s_corp_shareholder_medicare_wages"] = "S_CORPORATION"
WORK_FOR_ONESELF = tuple(KINDS)
PLAN_BUSINESS = "self_employed_health_insurance_plan_business"
FACTS: tuple[FactSpec, ...] = (
    FactSpec(
        "coverage",
        "person",
        "enum",
        "plan",
        "year",
        choices=(*PLANS, "member", *OTHERS),
    ),
    FactSpec("plan_holder", "person", "text", "person ID", "year"),
    *(FactSpec(name, "person", "money", "USD", "year", 0) for name in AMOUNTS),
    # Only for somebody on Medicare, after any help from the state.
    FactSpec(MEDICARE, "person", "money", "USD", "year", 0, cents=True),
)
# States' own help with Marketplace premiums, which no question asks about.
STATE_HELP = (
    "assigned_ca_premium_subsidy",
    "assigned_co_premium_assistance",
    "assigned_ct_covered_connecticut",
    "assigned_ct_temporary_premium_assistance",
    "assigned_ma_connector_care",
    "assigned_md_premium_assistance",
    "assigned_nj_njhps",
    "assigned_nm_premium_assistance",
    "assigned_nm_puente_health_premium_assistance",
    "assigned_ri_rimap",
    "assigned_vt_premium_assistance",
    "assigned_wa_cascade_care_savings",
)
# The text names each plan that somebody bought. A plan at full price or with a state's
# help that it doesn't name would count as a child's coverage, which a parent needs for
# Medicaid.
ALWAYS = (
    Settled(
        "",
        {
            ("tax_unit", "takes_up_unsubsidized_aca_marketplace"): False,
            ("person", "long_term_health_insurance_premiums"): 0.0,
        }
        | {("tax_unit", name): 0.0 for name in STATE_HELP},
    ),
)
RESIDUAL = "other_health_insurance_premiums"
COMPONENT = "health_insurance_premiums_without_medicare_part_b"
INPUTS = tuple(
    ("person", name)
    for name in (
        "has_esi",
        MARKETPLACE,
        PRIVATE,
        SHARE,
        EMPLOYER,
        BEFORE,
        AFTER,
        RESIDUAL,
        COMPONENT,
        MEDICARE,
        CARE,
        MEDICINE,
        PLAN_BUSINESS,
    )
)


def _on_medicare(facts):
    """By the facts of other topics, if the record has them."""
    months = facts.get("months_receiving_social_security_disability", 0)
    return facts.get("age", 0) >= 65 or months >= 24


def _works_for_oneself(facts):
    return any(facts.get(name) for name in WORK_FOR_ONESELF)


def _kinds(facts):
    """One for each business, so two of the same kind when somebody has both."""
    return [kind for name, kind in KINDS.items() if facts.get(name)]


def _plan(people, person):
    holder = people.get(person, {}).get("plan_holder", person)
    return people.get(holder, {}).get("coverage")


def problems(h) -> list[str]:
    people = person_facts(h)
    optional = ("plan_holder", MEDICARE)
    errors = missing(h, [spec for spec in FACTS if spec.name not in optional])
    spouses = {a: b for pair in h.married_to for a, b in (pair, pair[::-1])}
    for person, facts in people.items():
        plan = facts.get("coverage")
        holder = facts.get("plan_holder")
        if plan == "member":
            if holder is None:
                errors.append(f"{person} is missing plan_holder.")
            elif (
                holder == person or people.get(holder, {}).get("coverage") not in PLANS
            ):
                errors.append(f"{person} has invalid plan_holder {holder}.")
        elif holder is not None:
            errors.append(f"{person} has an unexpected plan_holder {holder}.")
        if (MEDICARE in facts) != _on_medicare(facts):
            errors.append(f"{person}'s {MEDICARE} conflicts with being on Medicare.")
        # For Medicaid the engine counts the premium as a medical bill, also where the
        # state paid it.
        if facts.get(MEDICARE) == 0 and any(facts.get(k) for k in (AFTER, *COSTS)):
            errors.append(f"{person} has medical costs beside a paid {MEDICARE}.")
        if facts.get(EMPLOYER) and plan not in ("job", "former"):
            errors.append(f"{person} needs job coverage for {EMPLOYER}.")
        if facts.get(BEFORE) and plan != "job":
            errors.append(f"{person} needs current job coverage for {BEFORE}.")
        if facts.get(AFTER) and plan not in PLANS:
            errors.append(f"{person} must hold a plan for {AFTER}.")
        # Homes that the engine can get wrong. It leaves Medicare's premium out of the
        # deduction for people who work for themselves, and the premium counts by
        # "Purpose of Form" in https://www.irs.gov/pub/irs-prior/i7206--2025.pdf. It
        # takes a job plan of either spouse as open to both, and for Ohio's deduction
        # it takes every job plan as one that the employer helps to pay for.
        spouse = spouses.get(person)
        own = plan == "business" or _works_for_oneself(facts)
        if own and (_on_medicare(facts) or _on_medicare(people.get(spouse, {}))):
            errors.append(f"{person} works for themselves beside Medicare.")
        bought = facts.get(AFTER) and plan in ("business", "marketplace", "direct")
        # The deduction for people who work for themselves has a limit for each
        # business, and a partnership or corporation has to have the plan itself.
        kinds = _kinds(facts)
        whole = kinds in ([], ["SCHEDULE_C"]) or (
            plan == "business" and len(kinds) == 1
        )
        if bought and not whole:
            errors.append(f"{person} has {AFTER} for which no one business stands.")
        if bought and (own or h.state == "OH") and _plan(people, spouse) in EMPLOYERS:
            errors.append(f"{person} has {AFTER} beside a spouse's job plan.")
        alone = plan in ("job", "former") and not facts.get(EMPLOYER)
        if h.state == "OH" and facts.get(AFTER) and alone:
            errors.append(f"{person} has {AFTER} and no {EMPLOYER} in Ohio.")
    return errors


def sentences(h, names) -> list[str]:
    people = person_facts(h)
    lines = []
    for person, facts in people.items():
        plan = facts["coverage"]
        if plan == "member":
            continue
        name = names[person]
        if plan in OTHERS:
            lines.append(OTHERS[plan].format(name=name))
            continue
        members = [name] + [
            names[p] for p, row in people.items() if row.get("plan_holder") == person
        ]
        lines.append(PLANS[plan].format(name=name, members=listed(members)))
        if plan in ("job", "former"):
            amount = facts[EMPLOYER]
            paid = f"${amount:,} for the plan" if amount else "nothing for the plan"
            extra = f" on top of {name}'s wages" if amount and plan == "job" else ""
            lines.append(f"The employer paid {paid}{extra}.")
        payments = []
        if amount := facts[BEFORE]:
            payments.append(f"${amount:,} out of pay before tax")
        if amount := facts[AFTER]:
            payments.append(f"${amount:,} with money already taxed")
        lines.append(f"{name} paid {listed(payments) or 'nothing'} for the plan.")
    claimed = dict(h.dependent_of)
    for person, facts in people.items():
        payer = names[claimed.get(person, person)]
        whose = f"{names[person]}'s" + (" own" if person not in claimed else "")
        for key, label in COSTS.items():
            if amount := facts[key]:
                lines.append(f"{payer} paid ${amount:,} for {whose} {label}.")
        if amount := facts.get(MEDICARE):
            lines.append(f"{names[person]} paid ${amount:,.2f} for Medicare Part B.")
        elif MEDICARE in facts:
            lines.append(f"The state paid {names[person]}'s Medicare Part B premium.")
    return lines


def engine_inputs(h) -> dict[Key, Value]:
    people = person_facts(h)
    inputs = {}
    for person, facts in people.items():
        plan = _plan(people, person)
        share = "NONE"
        if facts[EMPLOYER]:
            share = "SOME" if facts[BEFORE] or facts[AFTER] else "ALL"
        values = {
            "has_esi": plan in EMPLOYERS,
            MARKETPLACE: plan == "marketplace",
            PRIVATE: plan in ("direct", "business"),
            SHARE: share,
            EMPLOYER: float(facts[EMPLOYER]),
            BEFORE: float(facts[BEFORE]),
            # Some readers take this total alone, such as the deduction for people who
            # work for themselves. Others take it for all premiums, so for somebody on
            # Medicare it would hide Medicare's own.
            AFTER: 0.0 if _on_medicare(facts) else float(facts[AFTER]),
            # The same amount again for readers that take the parts: SPM the residual,
            # Ohio and Montana the component.
            RESIDUAL: float(facts[AFTER]),
            COMPONENT: float(facts[AFTER]),
            MEDICARE: float(facts.get(MEDICARE, 0)),
            CARE: float(facts[CARE] + facts[SUPPLIES]),
            MEDICINE: float(facts[MEDICINE]),
            PLAN_BUSINESS: "UNSPECIFIED",
        }
        if len(kinds := set(_kinds(facts))) == 1:
            values[PLAN_BUSINESS] = min(kinds)
        for variable, value in values.items():
            inputs["person", (person,), variable] = value
    return inputs
