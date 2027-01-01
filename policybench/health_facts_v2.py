"""Health and public coverage."""

from .fact_spec_v2 import (
    EARNED,
    FactSpec,
    Key,
    Settled,
    Value,
    listed,
    missing,
    person_facts,
    some,
    units,
)

SSI = "meets_ssi_disability_criteria"
PERMANENT = "is_permanently_and_totally_disabled"
MONTHS = "months_receiving_social_security_disability"
PAYROLL = "health_savings_account_payroll_contributions"
DEPOSITS = "health_savings_account_deposits"
DEDUCTION = "health_savings_account_ald"
PLAN = "high_deductible_plan"
FLAGS = {
    "is_blind": "is legally blind",
    "is_disabled": "has a condition that limits daily activities",
    SSI: "has a condition that prevents any substantial work and will last at "
    "least a year",
    PERMANENT: "cannot do any substantial work because of a condition a doctor "
    "expects to last for life",
    "is_incapable_of_self_care": "needs help washing, dressing or eating because "
    "of a physical or mental condition",
    "is_breastfeeding": "is breastfeeding",
    "is_tribal_member": "is a member of a federally recognized tribe",
}
CHILD = "has a condition that severely limits everyday activities for at least a year"
TRIBE = (
    "is_snap_abawd_indian_exempt",
    "is_american_indian_or_alaska_native_for_medicaid_ce",
    "is_american_indian_or_alaska_native_for_chip",
)
COVERAGE = {
    "champva": "the Civilian Health and Medical Program of the Department of "
    "Veterans Affairs",
    "tricare": "the military health plan TRICARE",
    "va": "the Department of Veterans Affairs",
    "indian_health_service": "the Indian Health Service",
    "other_means_tested": "a state health program for people with low income",
}
RISK = "is_wic_at_nutritional_risk"
SEVERE = "is_severely_disabled"
FACTS = (
    *(FactSpec(k, "person", "bool", "yes or no", "year") for k in (*FLAGS, PLAN)),
    FactSpec(MONTHS, "person", "count", "months", "year", 0),
    FactSpec(
        "other_coverage", "person", "enum", "plan", "year", choices=("none", *COVERAGE)
    ),
    *(FactSpec(k, "person", "money", "USD", "year", 0) for k in (PAYROLL, DEPOSITS)),
)


def _false(*keys):
    return {("person", key): False for key in keys}


ALWAYS = (
    Settled(
        "Everybody aged 65 or older has worked for at least ten years in jobs "
        "that Medicare covers.",
        {("person", "medicare_quarters_of_coverage"): 40},
        lambda h: any(row.get("age", 0) >= 65 for row in person_facts(h).values()),
    ),
    Settled(
        "Every adult pays a fair share of what the home's food and housing cost. Apart "
        "from government help that is listed, nobody outside the home pays for any of "
        "it.",
        _false(
            "ssi_lives_in_another_persons_household",
            "ssi_receives_food_from_others",
            "ssi_others_pay_all_meals",
            "ssi_receives_shelter_from_others_in_household",
            "ssi_receives_outside_shelter_support",
        )
        | {("person", "ssi_shelter_support_value"): 0.0},
    ),
    # School meals and WIC ask for it (7 CFR 245.2 and 246.2).
    Settled(
        "Everybody in the home lives together as one economic unit.",
        about=lambda h: any(
            row.get("relation") not in ("self", "spouse") and row.get("age", 0) >= 18
            for row in person_facts(h).values()
        ),
    ),
    Settled(
        "Members of a tribe live and work outside its reservation and other lands.",
        about=some("is_tribal_member"),
    ),
    # Nobody is pregnant for a whole year, so homes with a pregnancy are left out.
    Settled(
        "",
        _false(
            "is_pregnant",
            "under_60_days_postpartum",
            "has_als",
            "meets_medicare_esrd_entitlement",
            "has_health_coverage_other_than_chip",
            "is_medicaid_1115_mec_adult",
            "ssi_lives_in_medical_treatment_facility",
            "ssi_medicaid_pays_majority_of_care",
            "ssi_temporary_institutionalization_applies",
            "is_in_medicaid_facility",
            "is_in_residential_care_facility",
            "is_hospitalized_for_medicaid_ce",
            "is_in_substance_use_treatment_program",
            "is_in_medicaid_community_engagement_treatment_program",
            "is_incarcerated",
            "was_recently_incarcerated_for_medicaid_ce",
            "is_medically_frail_or_has_special_medical_needs_for_medicaid_ce",
            "is_medicaid_community_engagement_seasonal_worker",
        )
        | {
            ("person", "current_pregnancies"): 0,
            ("person", "medicaid_community_engagement_six_month_average_income"): 0.0,
            ("person", "medicaid_community_engagement_community_service_hours"): 0.0,
            # `_faces_work_rule` leaves out whoever's hours at college could decide.
            (
                "person",
                "medicaid_community_engagement_less_than_half_time_education_hours",
            ): 0.0,
        },
    ),
)
# They ask new applicants for Medicaid to work from 2026, a year before the country. The
# text doesn't say who applies when.
EARLY = ("IA", "MT", "NE")
DIRECT = (*(k for k in FLAGS if k != "is_tribal_member"), MONTHS)
SOURCES = {
    k: f"has_{k}_coverage_at_interview"
    if k == "indian_health_service"
    else f"has_{k}_health_coverage_at_interview"
    for k in COVERAGE
}
PERSON = (
    *DIRECT,
    *TRIBE,
    *SOURCES.values(),
    "under_12_months_postpartum",
    RISK,
    SEVERE,
    PAYROLL,
    DEDUCTION + "_person",
)
INPUTS = (
    *(("person", k) for k in PERSON),
    ("tax_unit", DEDUCTION),
)


def mothers(h):
    """Each mother of a baby and whom she gave birth to, by the family's facts."""
    people = person_facts(h)
    found = {}
    for parent, child in h.parent_of:
        step = parent == h.people[0] and people[child].get("relation") == "stepchild"
        baby = people[child].get("age") == 0 and not step
        if baby and people[parent].get("is_female"):
            found.setdefault(parent, []).append(child)
    return found


def _at_risk(h):
    """Whoever a clinic would look at for WIC."""
    births = mothers(h)
    return [
        person
        for person, row in person_facts(h).items()
        if person in births or row.get("is_breastfeeding") or row.get("age", 5) < 5
    ]


def _faces_work_rule(h, person) -> bool:
    """Whether a new applicant's Medicaid could depend on hours or an exemption."""
    people = person_facts(h)
    row = people[person]
    if h.state not in EARLY or not 19 <= row.get("age", 0) < 65:
        return False
    # 80 hours a month. An income of 80 hours at the minimum wage, $6,960 a year, is
    # enough too. It is the household's income for Medicaid, which wages don't show.
    works = row.get("weekly_hours_worked", 0) * row.get("weeks_worked", 0) >= 80 * 12
    student = row.get("schooling") in (
        "college full time",
        "college at least half time",
    )
    exempt = row.get("is_blind") or row.get(SSI) or row.get(MONTHS, 0) >= 24
    unit = next(members for members in units(h, "tax_unit") if person in members)
    claimed = {child for child, _ in h.dependent_of}
    child = any(p in claimed and people[p].get("age", 99) <= 13 for p in unit)
    return not (works or student or exempt or child and person not in claimed)


def problems(h) -> list[str]:
    errors = missing(h, FACTS)
    people = person_facts(h)
    births = mothers(h)
    babies = [child for children in births.values() for child in children]
    if len(set(babies)) != len(babies):
        errors.append("Two women are parents of the same baby.")
    for person, row in people.items():
        if _faces_work_rule(h, person):
            errors.append(f"{person} may face {h.state}'s work rule for Medicaid.")
        age = row.get("age")
        if row.get("is_female") is False or (age is not None and not 12 <= age <= 55):
            for key, active in (
                ("is_breastfeeding", row.get("is_breastfeeding")),
                ("birth", person in births),
            ):
                if active:
                    errors.append(f"{person} has {key} inconsistent with age or sex.")
        if row.get("is_breastfeeding") and not any(
            p != person and other.get("age", 0) < 5 for p, other in people.items()
        ):
            errors.append(f"{person} has is_breastfeeding without a child under five.")
        # Medicare would begin during the year.
        if 12 < row.get(MONTHS, 0) < 24:
            errors.append(f"{person} has {MONTHS} between 12 and 24.")
        if MONTHS in row and "social_security_disability" in row:
            if bool(row[MONTHS]) != bool(row["social_security_disability"]):
                errors.append(
                    f"{person} has conflicting {MONTHS} and social_security_disability."
                )
        # policyengine_us/parameters/gov/ssa/sga/{blind,non_blind}.yaml, 2026.
        limit = 2830 if row.get("is_blind") else 1690
        if row.get(SSI) and sum(row.get(k, 0) for k in EARNED) > 12 * limit:
            errors.append(f"{person} earns too much for {SSI}.")
        # What lasts for life also lasts the year that SSI asks for.
        if row.get(PERMANENT) and not row.get(SSI):
            errors.append(f"{person} has {PERMANENT} without {SSI}.")
        other = row.get("other_coverage")
        if other == "champva" and row.get("is_veteran"):
            errors.append(f"{person} has veteran status and CHAMPVA other_coverage.")
        if row.get(PLAN) and row.get("coverage") in ("none", "member", "outside"):
            errors.append(f"{person} holds no plan for {PLAN}.")
        total = row.get(PAYROLL, 0) + row.get(DEPOSITS, 0)
        if total:
            if not row.get(PLAN):
                errors.append(f"{person} needs a {PLAN} for health savings.")
            if other in COVERAGE:
                errors.append(f"{person} has other_coverage alongside health savings.")
            if (age or 0) >= 65 or row.get(MONTHS, 0) >= 24:
                errors.append(f"{person} has Medicare alongside health savings.")
            shared = any(r.get("plan_holder") == person for r in people.values())
            cap = 8750 if shared else 4400
            if age is None or age >= 55:
                cap += 1000
            if total > cap:
                errors.append(f"{person} exceeds the {PLAN} contribution limit.")
    # Spouses share the limit if either has a plan for a family, 26 USC 223(b)(5).
    holders = {row.get("plan_holder") for row in people.values()}
    for pair in h.married_to:
        rows = [people[p] for p in pair]
        cap = 8750 + sum(1000 for row in rows if row.get("age", 55) >= 55)
        total = sum(row.get(PAYROLL, 0) + row.get(DEPOSITS, 0) for row in rows)
        family = any(people[p].get(PLAN) and p in holders for p in pair)
        if family and total > cap:
            errors.append(
                f"{pair[0]} and {pair[1]} exceed the limit of a family {PLAN}."
            )
    return errors


def sentences(h, names) -> list[str]:
    lines = []
    births = mothers(h)
    for person, row in person_facts(h).items():
        name = names[person]
        for key, words in FLAGS.items():
            if row[key]:
                if key == SSI and row.get("age", 18) < 18:
                    words = CHILD
                lines.append(f"{name} {words}.")
        if person in births:
            babies = listed(names[child] for child in births[person])
            lines.append(f"{name} gave birth to {babies}.")
        if months := row[MONTHS]:
            span = "one month" if months == 1 else f"{months} months"
            lines.append(
                f"Before January 2026, {name} received Social Security disability "
                f"payments for {span}."
            )
        if source := COVERAGE.get(row["other_coverage"]):
            lines.append(f"{name} has health coverage through {source}.")
        if row[PLAN]:
            lines.append(f"{name}'s health plan is a high-deductible plan.")
        if amount := row[PAYROLL]:
            lines.append(
                f"{name}'s employer put ${amount:,} from {name}'s pay before tax "
                f"into {name}'s health savings account."
            )
        if amount := row[DEPOSITS]:
            lines.append(
                f"{name} put ${amount:,} directly into {name}'s health savings account."
            )
    if people := listed(names[person] for person in _at_risk(h)):
        lines.append(
            f"A health worker found too few nutrients in the diet of {people}."
        )
    return lines


def disabled(row) -> bool:
    """Whoever can't work has a limiting condition too, even if the text doesn't say so
    in these words. Needing help every day is another matter: some states' programs take
    the engine's flag for an inability to work."""
    return any(row[key] for key in ("is_disabled", SSI, PERMANENT))


def engine_inputs(h) -> dict[Key, Value]:
    people = person_facts(h)
    births, risk = mothers(h), _at_risk(h)
    inputs = {}
    for person, row in people.items():
        values = {key: row[key] for key in DIRECT} | {"is_disabled": disabled(row)}
        values.update(dict.fromkeys(TRIBE, row["is_tribal_member"]))
        for source, key in SOURCES.items():
            values[key] = row["other_coverage"] == source
        values[RISK] = person in risk
        # Oregon counts whoever is blind, can't work or needs help every day.
        values[SEVERE] = any(
            row[key] for key in ("is_blind", PERMANENT, "is_incapable_of_self_care")
        )
        values["under_12_months_postpartum"] = person in births
        values[PAYROLL] = float(row[PAYROLL])
        values[DEDUCTION + "_person"] = float(row[DEPOSITS])
        for key, value in values.items():
            inputs["person", (person,), key] = value
    # The return deducts the total. States use the person amounts to split it.
    for members in units(h, "tax_unit"):
        total = sum(people[p][DEPOSITS] for p in members)
        inputs["tax_unit", members, DEDUCTION] = float(total)
    return inputs
