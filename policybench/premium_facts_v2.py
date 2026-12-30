"""Health insurance premiums and out-of-pocket medical costs."""

from .fact_spec_v2 import FactSpec, Key, Value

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
    "direct": "{name} bought health insurance that covers {members} all year.",
}
# Nobody in the home holds a plan that covers the person.
OTHERS = {
    "outside": "The job of somebody who lives elsewhere provides health insurance for "
    "{name} all year.",
    "none": "{name} has no health insurance that somebody bought or that comes with a "
    "job or a business.",
}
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
)


def _people(h):
    people = {person: {} for person in h.people}
    for (entity, members, name), fact in h.facts.items():
        if entity == "person":
            people[members[0]][name] = fact.value
    return people


def problems(h) -> list[str]:
    people = _people(h)
    errors = []
    for person, facts in people.items():
        for name in ("coverage", *AMOUNTS):
            if name not in facts:
                errors.append(f"{person} is missing {name}.")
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
        if facts.get(EMPLOYER) and plan not in ("job", "former"):
            errors.append(f"{person} needs job coverage for {EMPLOYER}.")
        if facts.get(BEFORE) and plan != "job":
            errors.append(f"{person} needs current job coverage for {BEFORE}.")
        if facts.get(AFTER) and plan not in PLANS:
            errors.append(f"{person} must hold a plan for {AFTER}.")
    return errors


def _join(items):
    if len(items) < 3:
        return " and ".join(items)
    return ", ".join(items[:-1]) + ", and " + items[-1]


def sentences(h, names) -> list[str]:
    people = _people(h)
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
        lines.append(PLANS[plan].format(name=name, members=_join(members)))
        if amount := facts[EMPLOYER]:
            extra = f" on top of {name}'s wages" if plan == "job" else ""
            lines.append(f"The employer paid ${amount:,} for the plan{extra}.")
        payments = []
        if amount := facts[BEFORE]:
            payments.append(f"${amount:,} out of pay before tax")
        if amount := facts[AFTER]:
            payments.append(f"${amount:,} with money already taxed")
        if payments:
            lines.append(f"{name} paid {_join(payments)} for the plan.")
    for person, facts in people.items():
        for key, label in (
            (CARE, "medical care, after reimbursements,"),
            (SUPPLIES, "medical supplies bought without a prescription"),
            (MEDICINE, "nonprescription medicine"),
        ):
            if amount := facts[key]:
                lines.append(f"{names[person]}'s {label} cost ${amount:,}.")
    lines.append(
        "Nobody in the home paid for any other private health insurance or medical "
        "care."
    )
    return lines


def engine_inputs(h) -> dict[Key, Value]:
    people = _people(h)
    inputs = {}
    for person, facts in people.items():
        holder = facts.get("plan_holder", person)
        plan = people[holder]["coverage"]
        share = "NONE"
        if facts[EMPLOYER]:
            share = "SOME" if facts[BEFORE] or facts[AFTER] else "ALL"
        values = {
            "has_esi": plan in ("job", "former", "outside"),
            SHARE: share,
            EMPLOYER: float(facts[EMPLOYER]),
            BEFORE: float(facts[BEFORE]),
            # The deduction for the self-employed reads this total alone. Elsewhere it
            # would replace the component below and Medicare's premium with it.
            AFTER: float(facts[AFTER]) if plan == "business" else 0.0,
            # SPM reads the residual, while Ohio and Montana read the component.
            "other_health_insurance_premiums": float(facts[AFTER]),
            "health_insurance_premiums_without_medicare_part_b": float(facts[AFTER]),
            CARE: float(facts[CARE] + facts[SUPPLIES]),
            MEDICINE: float(facts[MEDICINE]),
        }
        for variable, value in values.items():
            inputs["person", (person,), variable] = value
    return inputs
