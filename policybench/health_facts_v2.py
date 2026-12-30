"""Health and public coverage."""

from .fact_spec_v2 import FactSpec, Key, Value, missing, person_facts, units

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
PLANS = {"self": "one person", "family": "a family"}
FACTS = (
    *(
        FactSpec(k, "person", "bool", "yes or no", "year")
        for k in (*FLAGS, "is_pregnant")
    ),
    FactSpec("current_pregnancies", "person", "count", "babies", "year", 0),
    FactSpec("months_since_birth", "person", "count", "months", "year", 0, 12),
    FactSpec(MONTHS, "person", "count", "months", "year", 0),
    FactSpec(
        "other_coverage", "person", "enum", "plan", "year", choices=("none", *COVERAGE)
    ),
    FactSpec(PLAN, "person", "enum", "plan", "year", choices=("none", *PLANS)),
    *(FactSpec(k, "person", "money", "USD", "year", 0) for k in (PAYROLL, DEPOSITS)),
)


def _false(*keys):
    return {("person", key): False for key in keys}


ALWAYS = (
    (
        "Nobody has ALS or kidney failure.",
        _false("has_als", "meets_medicare_esrd_entitlement"),
    ),
    (
        "Everybody aged 65 or older has worked for at least ten years in jobs "
        "that Medicare covers.",
        {("person", "medicare_quarters_of_coverage"): 40},
    ),
    (
        "Nobody lives in a hospital, a nursing home or another institution.",
        _false(
            "ssi_lives_in_medical_treatment_facility",
            "ssi_medicaid_pays_majority_of_care",
            "ssi_temporary_institutionalization_applies",
            "is_in_medicaid_facility",
            "is_in_residential_care_facility",
            "is_hospitalized_for_medicaid_ce",
        ),
    ),
    (
        "Everybody pays a fair share of the home's food and housing, and nobody "
        "outside the home pays for any of it.",
        _false(
            "ssi_lives_in_another_persons_household",
            "ssi_receives_food_from_others",
            "ssi_others_pay_all_meals",
            "ssi_receives_shelter_from_others_in_household",
            "ssi_receives_outside_shelter_support",
        )
        | {("person", "ssi_shelter_support_value"): 0.0},
    ),
    (
        "Nobody is in treatment for alcohol or drug use, and nobody has been "
        "in prison or jail.",
        _false(
            "is_in_substance_use_treatment_program",
            "is_in_medicaid_community_engagement_treatment_program",
            "is_incarcerated",
            "was_recently_incarcerated_for_medicaid_ce",
        ),
    ),
)
DIRECT = (
    *(k for k in FLAGS if k != "is_tribal_member"),
    "is_pregnant",
    "current_pregnancies",
    MONTHS,
)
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
    "under_60_days_postpartum",
    "under_12_months_postpartum",
    PAYROLL,
    DEDUCTION + "_person",
)
INPUTS = (
    *(("person", k) for k in PERSON),
    ("tax_unit", DEDUCTION),
)


def problems(h) -> list[str]:
    errors = missing(h, FACTS)
    people = person_facts(h)
    for person, row in people.items():
        age = row.get("age")
        recent = row.get("months_since_birth", 12) < 12
        if row.get("is_female") is False or (age is not None and not 12 <= age <= 55):
            for key, active in (
                ("is_pregnant", row.get("is_pregnant")),
                ("is_breastfeeding", row.get("is_breastfeeding")),
                ("months_since_birth", recent),
            ):
                if active:
                    errors.append(f"{person} has {key} inconsistent with age or sex.")
        if "is_pregnant" in row and "current_pregnancies" in row:
            if row["is_pregnant"] != bool(row["current_pregnancies"]):
                errors.append(
                    f"{person} has current_pregnancies inconsistent with is_pregnant."
                )
        if recent and not any(
            parent == person and people[child].get("age", 0) < 1
            for parent, child in h.parent_of
        ):
            errors.append(f"{person} has months_since_birth under 12 without a baby.")
        if row.get("is_breastfeeding") and not any(
            p != person and other.get("age", 0) < 5 for p, other in people.items()
        ):
            errors.append(f"{person} has is_breastfeeding without a child under five.")
        if MONTHS in row and "social_security_disability" in row:
            if bool(row[MONTHS]) != bool(row["social_security_disability"]):
                errors.append(
                    f"{person} has conflicting {MONTHS} and social_security_disability."
                )
        # policyengine_us/parameters/gov/ssa/sga/{blind,non_blind}.yaml, 2026.
        limit = 2830 if row.get("is_blind") else 1690
        for key in (SSI, PERMANENT):
            if row.get(key) and row.get("employment_income", 0) > 12 * limit:
                errors.append(
                    f"{person} has employment_income inconsistent with {key}."
                )
        other = row.get("other_coverage")
        if other == "champva" and row.get("is_veteran"):
            errors.append(f"{person} has veteran status and CHAMPVA other_coverage.")
        total = row.get(PAYROLL, 0) + row.get(DEPOSITS, 0)
        if total:
            plan = row.get(PLAN)
            if plan == "none" or row.get("coverage") == "none":
                errors.append(f"{person} needs a {PLAN} for health savings.")
            if other in COVERAGE:
                errors.append(f"{person} has other_coverage alongside health savings.")
            if (age or 0) >= 65 or row.get(MONTHS, 0) >= 24:
                errors.append(f"{person} has Medicare alongside health savings.")
            cap = 8750 if plan == "family" else 4400
            if age is None or age >= 55:
                cap += 1000
            if plan in PLANS and total > cap:
                errors.append(f"{person} exceeds the {PLAN} contribution limit.")
    return errors


def sentences(h, names) -> list[str]:
    lines = []
    for person, row in person_facts(h).items():
        name = names[person]
        for key, words in FLAGS.items():
            if row[key]:
                if key == SSI and row.get("age", 18) < 18:
                    words = CHILD
                lines.append(f"{name} {words}.")
        if row["is_pregnant"]:
            count = row["current_pregnancies"]
            babies = "one baby" if count == 1 else f"{count} babies"
            lines.append(f"{name} is pregnant and expects {babies}.")
        since = row["months_since_birth"]
        if since < 12:
            span = ("less than a month", "one month", f"{since} months")[min(since, 2)]
            lines.append(f"On January 1, 2026, {name} had given birth {span} before.")
        if months := row[MONTHS]:
            span = "one month" if months == 1 else f"{months} months"
            lines.append(
                f"Before January 2026, {name} received Social Security disability "
                f"payments for {span}."
            )
        if source := COVERAGE.get(row["other_coverage"]):
            lines.append(f"{name} has health coverage through {source}.")
        if plan := PLANS.get(row[PLAN]):
            lines.append(f"{name} has a high-deductible health plan for {plan}.")
        if amount := row[PAYROLL]:
            lines.append(
                f"{name}'s employer put ${amount:,} from {name}'s pay before tax "
                f"into {name}'s health savings account."
            )
        if amount := row[DEPOSITS]:
            lines.append(
                f"{name} put ${amount:,} directly into {name}'s health savings account."
            )
    return lines + [
        "There are no other disabilities, pregnancies, births in the past year, "
        "cases of breastfeeding or months of Social Security disability payments.",
        "There are no other tribal memberships, military, veterans', tribal or "
        "state health plans, high-deductible plans or health savings deposits.",
    ]


def engine_inputs(h) -> dict[Key, Value]:
    people = person_facts(h)
    inputs = {}
    for person, row in people.items():
        values = {key: row[key] for key in DIRECT}
        values.update(dict.fromkeys(TRIBE, row["is_tribal_member"]))
        for source, key in SOURCES.items():
            values[key] = row["other_coverage"] == source
        values["under_60_days_postpartum"] = row["months_since_birth"] < 2
        values["under_12_months_postpartum"] = row["months_since_birth"] < 12
        values[PAYROLL] = float(row[PAYROLL])
        values[DEDUCTION + "_person"] = float(row[DEPOSITS])
        for key, value in values.items():
            inputs["person", (person,), key] = value
    # The return deducts the total. States use the person amounts to split it.
    for members in units(h, "tax_unit"):
        total = sum(people[p][DEPOSITS] for p in members)
        inputs["tax_unit", members, DEDUCTION] = float(total)
    return inputs
