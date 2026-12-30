"""Employment, earnings and hours worked."""

from calendar import month_name

from .fact_spec_v2 import (
    FactSpec,
    Key,
    Value,
    listed,
    missing,
    person_facts,
    unit_facts,
)

PAY = "employment_income"
TIPS = "tip_income"
JOB = "tipped_occupation"
CODE = "treasury_tipped_occupation_code"
EXTRA = "fsla_overtime_premium"
HOURLY = "is_paid_hourly"
HOURS = "weekly_hours_worked"
WEEKS = "weeks_worked"
LOOKING = "weeks_unemployed"
BENEFIT = "unemployment_compensation"
START = "unemployment_compensation_start_month"
MONTHS = "unemployment_compensation_months"
TAX = "state_withheld_income_tax"
TOOLS = "unreimbursed_business_employee_expenses"
SCHOOL = "educator_expense"
REFUND = "salt_refund_income"
INJURY = "workers_compensation"
MONEY = (PAY, TIPS, EXTRA, BENEFIT, INJURY, REFUND, TOOLS, SCHOOL)
CONDITIONAL = {TIPS: (JOB, CODE), BENEFIT: (START, MONTHS)}
FACTS: tuple[FactSpec, ...] = (
    *(FactSpec(k, "person", "money", "USD", "year", 0) for k in MONEY),
    FactSpec(JOB, "person", "text", "occupation", "year"),
    FactSpec(CODE, "person", "count", "code", "year", 0),
    FactSpec(HOURLY, "person", "bool", "yes or no", "year"),
    FactSpec(HOURS, "person", "hours", "hours", "week", 0, 168),
    FactSpec(WEEKS, "person", "count", "weeks", "year", 0, 52),
    FactSpec(LOOKING, "person", "count", "weeks", "year", 0, 52),
    FactSpec(START, "person", "count", "month", "year", 1, 12),
    FactSpec(MONTHS, "person", "count", "months", "year", 1, 12),
    FactSpec(TAX, "tax_unit", "money", "USD", "year", 0),
)
ALWAYS = (
    (
        "Everybody who works for somebody else has one employer during the year, with "
        "100 workers, in the same city, town or rural area as the home. It is a public "
        "school for a teacher and a private company for everybody else.",
        {("person", "employer_headcount"): 100},
    ),
    (
        "Employers take the worker's share of state programs such as paid family "
        "leave out of pay, as far as the state allows.",
        {("person", "employer_state_payroll_premium_deduction_share"): 1.0},
    ),
    (
        "No employer offers health insurance to anybody who isn't on its plan.",
        {
            ("person", "offered_esi"): False,
            ("person", "esi_family_coverage_offered"): False,
        },
    ),
    (
        "Nobody takes part in a work or training program.",
        {
            ("person", "is_in_work_program"): False,
            ("person", "is_snap_work_program_participant"): False,
            ("person", "is_snap_workfare_participant"): False,
            ("person", "is_snap_employment_training_student"): False,
            ("person", "is_snap_work_incentive_student"): False,
            ("person", "is_federal_work_study_participant"): False,
            ("person", "weekly_snap_work_program_hours"): 0.0,
            ("person", "medicaid_community_engagement_work_program_hours"): 0.0,
        },
    ),
    ("Nobody is on active military duty.", {("person", "is_military"): False}),
    (
        "Nobody got strike pay, and Medicaid pays nobody to look after somebody at "
        "home.",
        {
            ("person", "strike_benefits"): 0.0,
            ("person", "qualified_medicaid_waiver_payments"): 0.0,
        },
    ),
)
# States and Census codes of the places that tax wages.
PHILADELPHIA, SAINT_LOUIS = "42101", "29510"
KANSAS_CITY, WILMINGTON, YONKERS = ("MO", "38000"), ("DE", "77580"), ("NY", "84000")
PHILLY = "pa_philadelphia_wage_tax_taxable_wages"
RESIDENT = "pa_philadelphia_wage_tax_resident"
KC = "mo_kansas_city_earnings_tax_taxable_earnings"
LOUIS = "mo_st_louis_earnings_tax_taxable_earnings"
MODELED = "modeled_state_unemployment_compensation"
LAST = "hours_worked_last_week"
PERSON = (*MONEY, HOURLY, HOURS, LAST, WEEKS, LOOKING, CODE, START, MONTHS, MODELED)
INPUTS = (
    *(("person", k) for k in (*PERSON, PHILLY, RESIDENT, KC, LOUIS)),
    ("tax_unit", TAX),
    ("household", "in_wilmington"),
    ("household", "in_yonkers"),
)


# Facts of other topics that a job or a business has to fit.
BUSINESS = (
    "self_employment_income",
    "sstb_self_employment_income",
    "farm_operations_income",
    "partnership_self_employment_net_earnings",
    "works_in_the_business",
)
TAKEN = (
    "health_savings_account_payroll_contributions",
    "pre_tax_health_insurance_premiums",
    "traditional_401k_contributions",
    "roth_401k_contributions",
)


def problems(h) -> list[str]:
    optional = {key for keys in CONDITIONAL.values() for key in keys}
    errors = missing(h, [spec for spec in FACTS if spec.name not in optional])
    # The engine takes January's rate for the year, although the rate falls in July. It
    # has none of the city's taxes on profits, interest and dividends.
    if unit_facts(h, "household")[()].get("county_fips") == PHILADELPHIA:
        errors.append("The engine lacks some of Philadelphia's taxes.")
    for person, row in person_facts(h).items():
        for amount, keys in CONDITIONAL.items():
            for key in keys:
                if row.get(amount) and key not in row:
                    errors.append(f"{person} is missing {key}.")
                elif not row.get(amount) and key in row:
                    errors.append(f"{person} has {key} without {amount}.")
        pay = row.get(PAY, 0)
        hours, weeks = row.get(HOURS, 0), row.get(WEEKS, 0)
        looking = row.get(LOOKING, 0)
        if row.get(TIPS, 0) + row.get(EXTRA, 0) > pay:
            errors.append(f"{person} has {TIPS} and {EXTRA} above {PAY}.")
        for key in (TOOLS, SCHOOL, HOURLY):
            if row.get(key) and not pay:
                errors.append(f"{person} has {key} without {PAY}.")
        if (pay or weeks) and not hours:
            errors.append(f"{person} needs {HOURS} for {PAY if pay else WEEKS}.")
        if (pay or hours) and not weeks:
            errors.append(f"{person} needs {WEEKS} for {PAY if pay else HOURS}.")
        business = any(row.get(key) for key in BUSINESS)
        if weeks and BUSINESS[0] in row and not (pay or business):
            errors.append(f"{person} has {WEEKS} without a job or a business.")
        if business and not weeks:
            errors.append(f"{person} needs {WEEKS} for a business.")
        if row.get("works_in_the_business") and hours * weeks <= 500:
            errors.append(f"{person} has {WEEKS} too short for works_in_the_business.")
        if row.get("coverage") == "job" and not pay:
            errors.append(f"{person} has job coverage without {PAY}.")
        if sum(row.get(key, 0) for key in TAKEN) > pay:
            errors.append(f"{person} has more taken out of pay than {PAY}.")
        if (
            pay
            and row.get(SCHOOL)
            and (
                row.get("age", 22) < 22
                or hours < 35
                or weeks < 36
                or row.get("s_corp_shareholder_medicare_wages")
            )
        ):
            errors.append(f"{person} can't be a teacher for {SCHOOL}.")
        if weeks + looking > 52:
            errors.append(f"{person} has more than 52 {WEEKS} and {LOOKING} combined.")
        if row.get(EXTRA) and hours <= 40:
            errors.append(f"{person} has {EXTRA} with {HOURS} at or below 40.")
        if row.get(BENEFIT) and not looking:
            errors.append(f"{person} has {BENEFIT} without {LOOKING}.")
        if row.get(START, 0) + row.get(MONTHS, 0) > 13:
            errors.append(f"{person} has {MONTHS} running past December.")
    return errors


def _span(n, unit):
    return f"{n} {unit}" + ("" if n == 1 else "s")


def sentences(h, names) -> list[str]:
    lines = []
    for person, row in person_facts(h).items():
        name = names[person]
        if row[WEEKS]:
            lines.append(
                f"{name} worked {_span(row[HOURS], 'hour')} a week for "
                f"{_span(row[WEEKS], 'week')}, including any self-employment."
            )
        if pay := row[PAY]:
            lines.append(f"{name} earned ${pay:,} in wages before deductions.")
        if row[HOURLY]:
            lines.append(f"{name} was paid by the hour.")
        if tips := row[TIPS]:
            lines.append(
                f"{name}'s wages included ${tips:,} in tips customers gave freely "
                f"for the job of {row[JOB]}."
            )
        if extra := row[EXTRA]:
            lines.append(
                f"{name}'s wages included ${extra:,} in extra half pay for overtime."
            )
        if looking := row[LOOKING]:
            lines.append(
                f"{name} spent {_span(looking, 'week')} out of work looking for a job."
            )
        if amount := row[BENEFIT]:
            lines.append(
                f"{name} received ${amount:,} in unemployment payments after any "
                f"repayments over {_span(row[MONTHS], 'month')} starting in "
                f"{month_name[row[START]]}."
            )
        if amount := row[INJURY]:
            lines.append(f"{name} received ${amount:,} in workers' compensation.")
        if amount := row[REFUND]:
            lines.append(
                f"In 2026 {name} received a ${amount:,} refund of 2025 income tax "
                "from the state where the home is."
            )
            lines.append(
                f"{name} listed deductions one by one for 2025 and deducted that "
                "tax in full."
            )
        if amount := row[TOOLS]:
            lines.append(
                f"{name} spent ${amount:,} on tools and supplies required by "
                f"{name}'s employer, with no repayment from the employer."
            )
        if amount := row[SCHOOL]:
            lines.append(
                f"{name} teaches full time in a public elementary school and spent "
                f"${amount:,} on classroom supplies without reimbursement."
            )
    tax = "state and county" if h.state == "MD" else "state"
    for members, row in unit_facts(h, "tax_unit").items():
        if amount := row[TAX]:
            group = listed(names[p] for p in members)
            lines.append(
                f"The {tax} income tax paid during the year through withholding or "
                f"estimated payments for {group} totaled ${amount:,}."
            )
    return lines


def engine_inputs(h) -> dict[Key, Value]:
    home = unit_facts(h, "household")[()]
    county, place = home.get("county_fips"), (h.state, home.get("place_fips"))
    inputs = {
        ("household", (), "in_wilmington"): place == WILMINGTON,
        ("household", (), "in_yonkers"): place == YONKERS,
    }
    for members, row in unit_facts(h, "tax_unit").items():
        inputs["tax_unit", members, TAX] = float(row[TAX])
    for person, row in person_facts(h).items():
        values = {key: float(row[key]) for key in (*MONEY, HOURS, LOOKING)}
        profit = sum(
            float(row.get(key, 0))
            for key in ("self_employment_income", "sstb_self_employment_income")
        )
        earnings = values[PAY] + max(0.0, profit)
        values |= {
            HOURLY: row[HOURLY],
            WEEKS: row[WEEKS],
            LAST: values[HOURS],
            CODE: row.get(CODE, 0),
            START: row.get(START, 0),
            MONTHS: row.get(MONTHS, 0),
            # Reported zero otherwise falls back to a state calculation.
            MODELED: 0.0,
            RESIDENT: county == PHILADELPHIA,
            PHILLY: values[PAY] if county == PHILADELPHIA else 0.0,
            KC: earnings if place == KANSAS_CITY else 0.0,
            LOUIS: earnings if county == SAINT_LOUIS else 0.0,
        }
        for key, value in values.items():
            inputs["person", (person,), key] = value
    return inputs
