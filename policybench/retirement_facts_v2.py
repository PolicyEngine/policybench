"""Retirement savings and pensions."""

from .fact_spec_v2 import (
    EARNED,
    FactSpec,
    Key,
    Settled,
    Value,
    missing,
    person_facts,
    some,
)

RETIRE = "social_security_retirement"
DISABILITY = "social_security_disability"
SURVIVOR = "social_security_survivors"
DEPENDENT = "social_security_dependents"
VA = "veterans_benefits"
KIND = "veterans_benefits_kind"
VETERAN = "is_veteran"
TOTAL = "va_rated_totally_disabled"
ACTIVE = "ira_active_participant"
HISTORY = "marital_history"
WISCONSIN = "wi_veterans_property_tax_credit_"
IRA = ("traditional_ira_contributions", "roth_ira_contributions")
PRETAX = (
    "health_savings_account_payroll_contributions",
    "pre_tax_health_insurance_premiums",
)
PLAN = ("traditional_401k_contributions", "roth_401k_contributions")
# No pension for low-income veterans. The engine takes $20 a month off it for SSI, and
# SSA doesn't (secure.ssa.gov/poms.nsf/lnx/0500830302, section B.1).
PAYMENTS = {
    "none": "",
    "disability": "compensation for a disability from military service",
    "survivor": "survivor compensation as the {relation} of a disabled veteran",
}
AMOUNTS = {
    RETIRE: "received {} in Social Security retirement benefits on {name}'s record",
    DISABILITY: "received {} in Social Security disability benefits on {name}'s record",
    SURVIVOR: "received {} in Social Security on a deceased {relative}'s record",
    DEPENDENT: "received {} in Social Security on {record} record",
    "taxable_private_pension_income": "received {} from the part of {name}'s "
    "pension funded by the employer",
    "tax_exempt_private_pension_income": "received {} from the part of {name}'s "
    "pension that returned money {name} had paid in from income already taxed",
    "disability_benefits": "received {} from an employer's disability insurance",
    "survivor_benefits": "received {} in regular payments of life insurance "
    "proceeds without interest after a relative died",
    VA: "received {} from the Department of Veterans Affairs as {payment}",
    "financial_assistance": "received {} in cash from friends or relatives "
    "living elsewhere",
    "taxable_ira_distributions": "took {} in cash from a traditional IRA",
    "tax_exempt_ira_distributions": "took {} in cash from a Roth IRA opened long ago",
    "taxable_401k_distributions": "took {} in cash from a traditional 401(k)",
    "taxable_403b_distributions": "took {} in cash from a traditional 403(b)",
    IRA[0]: "put {} into a traditional IRA for 2026",
    IRA[1]: "put {} into a Roth IRA for 2026",
    PLAN[0]: "put {} into a traditional 401(k) for 2026",
    PLAN[1]: "put {} into a Roth 401(k) for 2026",
}
FLAGS = {
    VETERAN: "is a veteran",
    TOTAL: "has a permanent 100 percent disability rating from the Department of "
    "Veterans Affairs for an injury from military service",
    ACTIVE: "took part in an employer's retirement plan in 2026",
}
FACTS = (
    *(FactSpec(k, "person", "money", "USD", "year", 0) for k in AMOUNTS),
    *(FactSpec(k, "person", "bool", "yes or no", "year") for k in FLAGS),
    FactSpec(KIND, "person", "enum", "payment", "year", choices=tuple(PAYMENTS)),
)
TAXABLE = (
    "taxable_ira_distributions",
    "taxable_401k_distributions",
    "taxable_403b_distributions",
)
OUT = (
    "taxable_ira_distributions",
    "tax_exempt_ira_distributions",
    "taxable_401k_distributions",
    "taxable_403b_distributions",
)
ALWAYS = (
    Settled(
        "Every workplace pension is a private company's plan that promises a fixed "
        "amount each month for life (a defined-benefit plan), and the person had "
        "retired from it at the plan's normal age.",
        about=some(
            "taxable_private_pension_income", "tax_exempt_private_pension_income"
        ),
    ),
    Settled(
        "Every job behind a pension, a 401(k) or a 403(b) was covered by Social "
        "Security.",
        {("person", "retirement_benefits_from_ss_exempt_employment"): 0.0},
        some(
            "taxable_private_pension_income",
            "tax_exempt_private_pension_income",
            "taxable_401k_distributions",
            "taxable_403b_distributions",
        ),
    ),
    Settled(
        "Employers alone paid for their disability insurance.",
        {("person", "tax_exempt_disability_benefits"): 0.0},
        some("disability_benefits"),
    ),
    Settled(
        "Nobody took money out of a retirement account in 2024 or 2025.",
        about=some(*IRA, *PLAN),
    ),
    Settled(
        "Money taken out of an account was kept, and none of it moved to another "
        "account.",
        about=some(*OUT),
    ),
    # The tax would also lower what Oregon takes, for one, and California has its own.
    Settled(
        "Whoever took money out before age 59 and a half did so for a reason that "
        "frees it from the additional tax on early withdrawals.",
        {("tax_unit", "qualified_retirement_penalty"): 0.0},
        lambda h: any(
            row.get("age", 0) < 60 and any(row.get(key) for key in TAXABLE)
            for row in person_facts(h).values()
        ),
    ),
    Settled(
        "",
        {
            ("person", "retired_on_total_disability"): False,
            ("person", "disability_benefits_before_minimum_retirement_age"): 0.0,
            ("person", "total_disability_payments"): 0.0,
            ("person", "permanent_disability_retirement_pay_weeks"): 0.0,
            ("person", "wa_pte_retired_due_to_disability"): False,
            ("person", "railroad_benefits"): 0.0,
            ("person", "gi_cash_assistance"): 0.0,
            ("tax_unit", WISCONSIN + "spouse_claim_status"): "NOT_CLAIMED",
            ("tax_unit", WISCONSIN + "retirement_income_exclusion_claimed"): False,
        },
    ),
)
RATINGS = (
    "is_fully_disabled_service_connected_veteran",
    "is_permanently_disabled_veteran",
    "is_va_100_percent_permanent_service_connected_disabled_veteran",
)
CHILD = "is_surviving_child_of_disabled_veteran"
SPOUSE = "is_surviving_spouse_of_disabled_veteran"
SERVICE = "is_service_connected_disabled_veteran"
PENSION = "receives_veterans_pension"
LIFE = "life_insurance_benefits"
# Colorado's rebate and Pennsylvania's poverty income read life insurance under its own
# name. Other programs behind our answers that count it read survivor_benefits too.
INSURED = ("CO", "PA")
INPUTS = tuple(
    ("person", k)
    for k in (
        *AMOUNTS,
        VETERAN,
        ACTIVE,
        *RATINGS,
        SERVICE,
        PENSION,
        CHILD,
        SPOUSE,
        LIFE,
    )
)


def _family(h, person, facts):
    parents = [p for p, child in h.parent_of if child == person]
    partners = dict(h.married_to)
    partners.update((b, a) for a, b in h.married_to)
    spouse = partners.get(person)
    child = facts["age"] < 18 if "age" in facts else bool(parents)
    return parents, spouse, child


def _worker(facts):
    return facts.get(RETIRE) or facts.get(DISABILITY)


def _compensation(row):
    """What section 219 lets a person put into an IRA, for a couple together. A tenth
    is more than the half of the self-employment tax that it takes off."""
    taken = (PLAN[0], *PRETAX)
    pay = row["employment_income"] - sum(row.get(key, 0) for key in taken)
    own = sum(row[key] for key in EARNED if key != "employment_income")
    return max(pay, 0) + own * 9 // 10


def problems(h) -> list[str]:
    errors = missing(h, FACTS)
    people = person_facts(h)
    for person, row in people.items():
        if not AMOUNTS.keys() <= row.keys():
            continue
        parents, spouse, child = _family(h, person, row)
        age = row.get("age")
        if row[RETIRE] and age is not None and age < 62:
            errors.append(f"{person} has {RETIRE} before age 62.")
        if child and row[SURVIVOR] and len(parents) >= 2:
            errors.append(f"{person} has no deceased parent for {SURVIVOR}.")
        if row[DEPENDENT]:
            if child:
                records = sum(bool(_worker(people[p])) for p in parents)
                if not records and len(parents) + bool(row[SURVIVOR]) >= 2:
                    errors.append(f"{person} has no parent's record for {DEPENDENT}.")
            elif spouse and not _worker(people[spouse]):
                errors.append(f"{person} has no spouse's record for {DEPENDENT}.")
            elif not spouse and row.get(HISTORY, "divorced") != "divorced":
                errors.append(f"{person} has no former spouse for {DEPENDENT}.")
        widowed = row.get(HISTORY, "widowed") == "widowed"
        if not child and not widowed and (row[SURVIVOR] or row.get(KIND) == "survivor"):
            errors.append(f"{person} has no deceased spouse for {SURVIVOR} or {VA}.")
        # A credit for the property tax of a disabled veteran takes the place of others.
        if h.state == "WI" and row.get(TOTAL):
            errors.append(f"{person} has {TOTAL} in Wisconsin.")
        kind = row.get(KIND)
        if kind is not None and bool(row[VA]) != (kind != "none"):
            errors.append(f"{person} has inconsistent {VA} and {KIND}.")
        if row.get(VETERAN) is False:
            if kind == "disability":
                errors.append(f"{person} needs {VETERAN} for {KIND} {kind}.")
            if row.get(TOTAL):
                errors.append(f"{person} needs {VETERAN} for {TOTAL}.")

        ira, plan = (sum(row[k] for k in pair) for pair in (IRA, PLAN))
        wages = row.get("employment_income")
        if plan and wages is not None and plan > wages:
            errors.append(f"{person} paid more than wages into {' and '.join(PLAN)}.")
        if plan and row.get(ACTIVE) is False:
            errors.append(f"{person} needs {ACTIVE} for {' and '.join(PLAN)}.")
        earners = [row] + ([people[spouse]] if spouse else [])
        if ira and all(k in r for r in earners for k in EARNED):
            paid = sum(r.get(k, 0) for r in earners for k in IRA)
            if paid > sum(map(_compensation, earners)):
                errors.append(f"{person} lacks earnings for {' and '.join(IRA)}.")
        # gov/irs/gross_income/retirement_contributions: limit/{ira,401k}.yaml,
        # catch_up/age_threshold.yaml and catch_up/limit/{ira,k401}.yaml.
        if age is not None:
            extra = 11_250 if 60 <= age <= 63 else 8_000 if age >= 50 else 0
            if plan > 24_500 + extra:
                errors.append(f"{person} exceeds the limit for {' and '.join(PLAN)}.")
            if ira > (8_600 if age >= 50 else 7_500):
                errors.append(f"{person} exceeds the limit for {' and '.join(IRA)}.")
    return errors


def sentences(h, names) -> list[str]:
    lines = []
    people = person_facts(h)
    for person, row in people.items():
        name = names[person]
        parents, spouse, child = _family(h, person, row)
        if child:
            worker = next((p for p in parents if _worker(people[p])), None)
            record = f"{names[worker]}'s" if worker else "a living parent's"
        else:
            record = f"{names[spouse]}'s" if spouse else "a former spouse's"
        payment = PAYMENTS[row[KIND]].format(
            relation="child" if child else "surviving spouse"
        )
        for key, words in AMOUNTS.items():
            if amount := row[key]:
                phrase = words.format(
                    f"${amount:,}",
                    name=name,
                    relative="parent" if child else "spouse",
                    record=record,
                    payment=payment,
                )
                lines.append(f"{name} {phrase}.")
        lines.extend(f"{name} {words}." for k, words in FLAGS.items() if row[k])
    return lines


def engine_inputs(h) -> dict[Key, Value]:
    inputs = {}
    for person, row in person_facts(h).items():
        _, _, child = _family(h, person, row)
        survivor = row[KIND] == "survivor"
        # Actual contributions override scaling for everybody, including nonpayers.
        values = {
            **{k: float(row[k]) for k in AMOUNTS},
            VETERAN: row[VETERAN],
            ACTIVE: row[ACTIVE],
            **dict.fromkeys(RATINGS, row[TOTAL]),
            SERVICE: row[TOTAL] or row[KIND] == "disability",
            PENSION: False,
            CHILD: survivor and child,
            SPOUSE: survivor and not child,
            LIFE: float(row["survivor_benefits"]) if h.state in INSURED else 0.0,
        }
        for key, value in values.items():
            inputs["person", (person,), key] = value
    return inputs
