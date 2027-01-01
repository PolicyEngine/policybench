"""Employment, earnings and hours worked."""

from .fact_spec_v2 import (
    EARNED,
    SELF_EMPLOYED,
    FactSpec,
    Key,
    Settled,
    Value,
    listed,
    missing,
    person_facts,
    some,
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
CONDITIONAL = {TIPS: (JOB,)}
# Some of the occupations in Treasury's table of those that got tips before 2025, with
# their codes, from www.federalregister.gov/d/2026-07104.
TIPPED = {
    "bartender": 101,
    "waiter in a restaurant": 102,
    "cook in a restaurant": 105,
    "barista": 107,
    "dishwasher in a restaurant": 108,
    "baker": 110,
    "hotel porter": 301,
    "hotel housekeeper": 304,
    "pet groomer": 506,
    "hairdresser": 603,
    "manicurist": 605,
    "tour guide": 704,
    "parking attendant": 801,
    "taxi driver": 802,
    "pizza delivery driver": 804,
}
FACTS: tuple[FactSpec, ...] = (
    *(FactSpec(k, "person", "money", "USD", "year", 0) for k in MONEY),
    FactSpec(JOB, "person", "enum", "occupation", "year", choices=tuple(TIPPED)),
    FactSpec(HOURLY, "person", "bool", "yes or no", "year"),
    FactSpec(HOURS, "person", "hours", "hours", "week", 0, 168),
    FactSpec(WEEKS, "person", "count", "weeks", "year", 0, 52),
    FactSpec(LOOKING, "person", "count", "weeks", "year", 0, 52),
    FactSpec(TAX, "tax_unit", "money", "USD", "year", 0),
)
ALWAYS = (
    Settled(
        "Everybody who works for somebody else has one employer during the year, with "
        "100 workers, in the same city, town or rural area as the home. It is a local "
        "public school for a teacher and a private company for everybody else.",
        {("person", "employer_headcount"): 100},
        some(PAY),
    ),
    # Some public schools have a pension in place of Social Security.
    Settled(
        "Every job is covered by Social Security, by Medicare and by the state's "
        "insurance for workers if it has any.",
        about=some(PAY),
    ),
    # Some jobs are exempt, and railroads and airlines have a law of their own.
    Settled(
        "Federal law required all of the extra half pay for overtime.",
        {("person", "ga_rla_hourly_component_overtime"): 0.0},
        some(EXTRA),
    ),
    # Below $684 a week the law asks for overtime pay in most jobs (29 CFR 541.600).
    Settled(
        "Wages include extra pay for overtime only where an amount is given.",
        about=lambda h: any(
            row[PAY] and row[HOURS] > 40 and not row[EXTRA]
            for row in person_facts(h).values()
        ),
    ),
    Settled(
        "Weeks of work were spread evenly over the year, with the same hours and pay "
        "in each.",
        about=some(WEEKS),
    ),
    Settled(
        "Every month had the same share of the weeks spent looking for a job.",
        about=some(LOOKING),
    ),
    Settled(
        "Nobody works in child care or home care.",
        {("person", "co_care_worker_credit_eligible_care_worker"): False},
        some(*EARNED),
    ),
    Settled(
        "Employers take the worker's share of state programs such as paid family "
        "leave out of pay, as far as the state allows.",
        {("person", "employer_state_payroll_premium_deduction_share"): 1.0},
        some(PAY),
    ),
    Settled(
        "All tips were reported to the employer.",
        {("tax_unit", "unreported_payroll_tax"): 0.0},
        some(TIPS),
    ),
    Settled(
        "No employer offers health insurance to anybody who isn't on its plan.",
        {
            ("person", "offered_esi"): False,
            ("person", "esi_family_coverage_offered"): False,
        },
        some(PAY),
    ),
    Settled(
        "",
        {
            ("person", "is_in_work_program"): False,
            ("person", "is_snap_work_program_participant"): False,
            ("person", "is_snap_workfare_participant"): False,
            ("person", "is_snap_employment_training_student"): False,
            ("person", "is_snap_work_incentive_student"): False,
            ("person", "is_federal_work_study_participant"): False,
            ("person", "weekly_snap_work_program_hours"): 0.0,
            ("person", "medicaid_community_engagement_work_program_hours"): 0.0,
            ("person", "is_military"): False,
            ("person", "strike_benefits"): 0.0,
            ("person", "qualified_medicaid_waiver_payments"): 0.0,
            ("person", "has_applied_for_unemployment_compensation"): False,
            ("person", "is_snap_work_registration_noncompliant"): False,
            ("person", "is_snap_abawd_discretionary_exempt"): False,
            ("person", "itemized_only_educator_expense"): 0.0,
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
WORKS = "works_in_the_business"
OWNED = ("partnership_income", "s_corp_income")
TAKEN = (
    "health_savings_account_payroll_contributions",
    "pre_tax_health_insurance_premiums",
    "traditional_401k_contributions",
    "roth_401k_contributions",
)


# The Metropolitan Transportation Authority's counties tax what people earn from
# working for themselves above $150,000 (New York Tax Law, section 801, for years from
# 2026). The engine has the employers' part of that tax only.
MTA = (
    *("36005", "36027", "36047", "36059", "36061", "36071"),
    *("36079", "36081", "36085", "36087", "36103", "36119"),
)
# Income that a person whom somebody claims can't have. Seven states' taxes on the
# parent's return count it in the engine, although it belongs on the person's own.
OWN_RETURN = (
    *SELF_EMPLOYED,
    *OWNED,
    "rental_income",
    "taxable_interest_income",
    "tax_exempt_interest_income",
    "qualified_dividend_income",
    "non_qualified_dividend_income",
    "long_term_capital_gains",
    "short_term_capital_gains",
    "non_sch_d_capital_gains",
    "miscellaneous_income",
    "alimony_income",
    BENEFIT,
    REFUND,
    "disability_benefits",
    "taxable_private_pension_income",
    "taxable_ira_distributions",
    "taxable_401k_distributions",
    "taxable_403b_distributions",
    # A person whom somebody can claim can't deduct them (section 223(b)(6)).
    "health_savings_account_payroll_contributions",
    "health_savings_account_deposits",
)
SECURITY = tuple(
    f"social_security_{kind}"
    for kind in ("retirement", "disability", "survivors", "dependents")
)
YOUNGER = ("child", "stepchild", "grandchild", "sibling", "niece or nephew")


def _claimed(h, person, row, taxed) -> list[str]:
    """What a person whom somebody claims can't have."""
    filer = dict(h.dependent_of)[person]
    couple = next((pair for pair in h.married_to if filer in pair), (filer,))
    errors = [
        f"{person} is claimed by somebody and has {key}."
        for key in OWN_RETURN
        if row.get(key)
    ]
    # Below the standard deduction, for a child in the federal sense. Others can't be
    # claimed with a gross income of about $5,000 or more.
    age = row.get("age", 0)
    child = (h.people[0] in couple and row.get("relation") in YOUNGER) or any(
        (p, person) in h.parent_of for p in couple
    )
    school = row.get("schooling", "none")
    student = school == "college full time" or "school" in school
    child &= age < 19 or (age < 24 and student)
    limit = 0 if taxed or h.state == "AL" else 16_000 if child else 5_000
    if row.get(PAY, 0) > limit:
        errors.append(f"{person} is claimed by somebody and has too high {PAY}.")
    # Section 86 taxes Social Security where half of it and other income pass $25,000.
    elif 2 * row.get(PAY, 0) + sum(row.get(key, 0) for key in SECURITY) > 50_000:
        errors.append(f"{person} is claimed by somebody and has taxable {SECURITY[0]}.")
    return errors


def problems(h) -> list[str]:
    optional = {key for keys in CONDITIONAL.values() for key in keys}
    errors = missing(h, [spec for spec in FACTS if spec.name not in optional])
    # The engine takes January's rate for the year, although the rate falls in July. It
    # has none of the city's taxes on profits, interest and dividends.
    home = unit_facts(h, "household")[()]
    county, place = home.get("county_fips"), (h.state, home.get("place_fips"))
    if county == PHILADELPHIA:
        errors.append("The engine lacks some of Philadelphia's taxes.")
    taxed = county == SAINT_LOUIS or place in (KANSAS_CITY, WILMINGTON, YONKERS)
    claimed = dict(h.dependent_of)
    for person, row in person_facts(h).items():
        if person in claimed:
            errors.extend(_claimed(h, person, row, taxed))
        if county in MTA and sum(row.get(k, 0) for k in SELF_EMPLOYED) > 150_000:
            errors.append(f"{person} owes a tax on {SELF_EMPLOYED[0]} to the MTA.")
        for amount, keys in CONDITIONAL.items():
            for key in keys:
                if row.get(amount) and key not in row:
                    errors.append(f"{person} is missing {key}.")
                elif not row.get(amount) and key in row:
                    errors.append(f"{person} has {key} without {amount}.")
        pay = row.get(PAY, 0)
        hours, weeks = row.get(HOURS, 0), row.get(WEEKS, 0)
        looking = row.get(LOOKING, 0)
        if row.get(TIPS, 0) > pay:
            errors.append(f"{person} has {TIPS} above {PAY}.")
        for key in (TOOLS, SCHOOL, HOURLY):
            if row.get(key) and not pay:
                errors.append(f"{person} has {key} without {PAY}.")
        if (pay or weeks) and not hours:
            errors.append(f"{person} needs {HOURS} for {PAY if pay else WEEKS}.")
        if (pay or hours) and not weeks:
            errors.append(f"{person} needs {WEEKS} for {PAY if pay else HOURS}.")
        # The engine rounds, and takes 8.2 and 26.8 hours for less than 35. It adds
        # whole hours exactly.
        if hours % 1:
            errors.append(f"{person} has {HOURS} that aren't whole.")
        shareholder = row.get("s_corp_shareholder_medicare_wages", 0)
        business = row.get(WORKS) or any(row.get(key) for key in SELF_EMPLOYED)
        if weeks and SELF_EMPLOYED[0] in row and not (pay or business):
            errors.append(f"{person} has {WEEKS} without a job or a business.")
        if business and not weeks:
            errors.append(f"{person} needs {WEEKS} for a business.")
        # More than 500 hours in each partnership and corporation, and in other work.
        jobs = sum(bool(row.get(key)) for key in (*OWNED, *SELF_EMPLOYED[:2]))
        jobs += pay > shareholder
        if row.get(WORKS) and hours * weeks <= 500 * jobs:
            errors.append(f"{person} has {HOURS} too low for {WORKS}.")
        if row.get("coverage") == "job" and not pay:
            errors.append(f"{person} has job coverage without {PAY}.")
        if row.get("coverage") == "business" and not (business or shareholder):
            errors.append(f"{person} has business coverage without a business.")
        age = row.get("age", 16)
        if age < 15 and (pay or business or weeks):
            errors.append(f"{person} is too young for {PAY if pay else WEEKS}.")
        # 29 CFR 570.35: 18 hours in a week with school and 40 in one without.
        elif age < 16 and hours > (18 if weeks > 10 else 40):
            errors.append(f"{person} is too young for {HOURS}.")
        # Most states let people serve alcohol from 18 or 21.
        if row.get(JOB) == "bartender" and row.get("age", 21) < 21:
            errors.append(f"{person} is too young for a bartender.")
        # The text gives each person one employer.
        if row.get(SCHOOL) and row.get(TIPS):
            errors.append(f"{person} teaches and has {TIPS}.")
        # A teacher's tools could count for either deduction.
        if row.get(SCHOOL) and row.get(TOOLS):
            errors.append(f"{person} has both {SCHOOL} and {TOOLS}.")
        if sum(row.get(key, 0) for key in TAKEN) > pay:
            errors.append(f"{person} has more taken out of pay than {PAY}.")
        if (
            pay
            and row.get(SCHOOL)
            and (row.get("age", 21) < 21 or hours < 35 or weeks < 36 or shareholder)
        ):
            errors.append(f"{person} can't be a teacher for {SCHOOL}.")
        if weeks + looking > 52:
            errors.append(f"{person} has more than 52 {WEEKS} and {LOOKING} combined.")
        extra, over = row.get(EXTRA, 0), hours > 40
        # 29 CFR 541.303 and 29 U.S.C. 213(b)(17): the law on overtime leaves both out.
        exempt = row.get(SCHOOL) or row.get(JOB) == "taxi driver"
        own = business or shareholder
        if extra and not over:
            errors.append(f"{person} has {EXTRA} with {HOURS} at or below 40.")
        elif extra and exempt:
            errors.append(f"{person} has {EXTRA} as a teacher or taxi driver.")
        # The text doesn't say how much of the tips counts in the rate (29 CFR 531.60),
        # and the hours count a business too.
        elif extra and (own or row.get(TIPS)):
            errors.append(f"{person} has {EXTRA} beside {TIPS} or a business.")
        elif extra and abs(extra - half_pay(row)) > 1:
            errors.append(f"{person} has {EXTRA} that {PAY} and {HOURS} don't bring.")
        elif row.get(HOURLY) and over and not (extra or exempt or own):
            errors.append(f"{person} needs {EXTRA} for {HOURS}.")
        if row.get(BENEFIT) and not looking:
            errors.append(f"{person} has {BENEFIT} without {LOOKING}.")
    return errors


def half_pay(row):
    """The extra half pay for overtime that a year's pay holds, by 29 CFR 778.107 and
    778.109: half of the hourly rate for each hour above 40 in a week."""
    hours = row[HOURS]
    return row.get(PAY, 0) * (hours - 40) / (3 * hours - 40)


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
                f"{name}'s wages included ${tips:,} in tips that customers gave "
                f"freely to {name} as a {row[JOB]}."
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
                f"{name} received ${amount:,} in unemployment payments and had to pay "
                "none of it back."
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
            # The average of all weeks, for Medicaid's hours in a month.
            LAST: values[HOURS] * row[WEEKS] / 52,
            CODE: TIPPED.get(row.get(JOB), 0),
            # Like all income, in equal parts each month. SNAP takes a twelfth of it.
            START: 1 if row[BENEFIT] else 0,
            MONTHS: 12 if row[BENEFIT] else 0,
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
