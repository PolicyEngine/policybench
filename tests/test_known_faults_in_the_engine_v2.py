"""Homes for which the pinned engine gives a wrong answer, or one of several right ones.

Each row names the rule that leaves the home out and, for most, the engine's amounts.
When an amount changes with a newer engine, look whether the fault is repaired and the
rule can go.
"""

import pytest

from policybench import known_faults_v2
from tests.test_known_faults_v2 import simulated
from tests.test_question_v2 import (
    JOB,
    PARENT,
    PLACES,
    POWER,
    RENT,
    SCHOOL,
    whole,
)

TAX = "state_income_tax_before_refundable_credits"
FEDERAL = "income_tax_before_refundable_credits"
REFUND = "state_refundable_credits"
CITY = "local_income_tax_before_refundable_credits"
PLACE = {
    "AL": ("01073", "07000", "35203"),
    "AR": ("05119", "41000", "72201"),
    "AZ": ("04013", "55000", "85003"),
    "CA": ("06037", "44000", "90012"),
    "CO": ("08069", "27425", "80521"),
    "CT": ("09003", "37000", "06103"),
    "DC": ("11001", "50000", "20001"),
    "DE": ("10001", "21200", "19901"),
    "GA": ("13121", "04000", "30303"),
    "HI": ("15003", "71550", "96813"),
    "IA": ("19153", "21000", "50309"),
    "ID": ("16001", "08830", "83702"),
    "IL": ("17031", "14000", "60601"),
    "IN": ("18097", "36003", "46204"),
    "KS": ("20177", "71000", "66603"),
    "KY": ("21111", "48006", "40202"),
    "LA": ("22071", "55000", "70112"),
    "MA": ("25025", "07000", "02108"),
    "MD": ("24510", "04000", "21201"),
    "ME": ("23005", "60545", "04101"),
    "MI": ("26163", "22000", "48201"),
    "MO": ("29019", "15670", "65201"),
    "MS": ("28049", "36000", "39201"),
    "MT": ("30111", "06550", "59101"),
    "NC": ("37183", "55000", "27601"),
    "NE": ("31055", "37000", "68102"),
    "NJ": ("34013", "51000", "07102"),
    "NM": ("35001", "02000", "87102"),
    "NY": ("36083", "75484", "12180"),
    "OH": ("39049", "18000", "43215"),
    "OK": ("40109", "55000", "73102"),
    "TN": ("47157", "48000", "38103"),
    "TX": ("48453", "05000", "78701"),
    "UT": ("49035", "67000", "84101"),
    "VA": ("51760", "67000", "23219"),
    "VT": ("50007", "10675", "05401"),
}
HOME = RENT | POWER
OWN = POWER | dict(tenure="OWNED_OUTRIGHT", heating_type="ELECTRICITY")
PART_B = dict(medicare_part_b_premium=2434.80)
NO_PART_B = dict(medicare_part_b_premium=0)
TWO = dict(marital_history="married")
MATE = TWO | dict(relation="spouse")
WIDOWED = dict(marital_history="widowed", spouse_death_year=2020)
PAIR = dict(married_to=(("a", "b"),))
KIN = dict(dependent_of=(("b", "a"),))
MOTHER = dict(parent_of=(("b", "a"),), dependent_of=(("b", "a"),))
CHILD = dict(relation="child", age=8, schooling=SCHOOL)
CANT_WORK = dict(
    is_disabled=True,
    meets_ssi_disability_criteria=True,
    is_permanently_and_totally_disabled=True,
)
STUDENT = dict(
    schooling="college full time",
    pursues_degree=True,
    college_takes_federal_aid=True,
    got_form_1098_t=True,
    finished_four_years_of_college=False,
    american_opportunity_credit_claimed_prior_years=0,
    qualified_tuition_expenses=0,
    educational_assistance=0,
)
PRIZE = dict(miscellaneous_income_source="a prize in a cooking contest")
THREE = dict(parent_of=(("a", "b"), ("b", "c")))
PARTNERS = dict(parent_of=(("a", "c"), ("b", "c")), dependent_of=(("c", "a"),))


INSURED = CANT_WORK | dict(
    social_security_disability=8000,
    months_receiving_social_security_disability=36,
    **PART_B,
)
PARTNERSHIP = dict(partnership_activity="printing")
PENSIONER = PART_B | dict(social_security_retirement=11500, bank_account_assets=15000)


def loan(owed, paid, **more):
    return (
        POWER
        | dict(tenure="OWNED_WITH_MORTGAGE", heating_type="ELECTRICITY")
        | dict(first_home_mortgage_balance=owed, mortgage_payments=paid)
        | dict(first_home_mortgage_origination_year=2021)
        | more
    )


def withheld(amount, home=HOME):
    return home | dict(state_withheld_income_tax=amount)


def owner(value, tax, interest=0):
    return dict(
        primary_residence_value=value,
        real_estate_taxes=tax,
        home_mortgage_interest=interest,
    )


def pay(wages, **more):
    return dict(employment_income=wages, **JOB) | more


def little(wages, hours=10, weeks=20):
    return dict(employment_income=wages, weekly_hours_worked=hours, weeks_worked=weeks)


def treasury(interest):
    return dict(
        taxable_interest_income=interest,
        us_govt_interest_person=interest,
        bond_assets=25 * interest,
    )


def adult(age=35, rent=7200, *more, **facts):
    row = dict(age=age, pre_subsidy_rent=rent)
    for part in more:
        row |= part
    return row | facts


CHOICE = "deductions_choice"
AT_HIS_MOTHERS = (
    [
        adult(45, 14400) | pay(90000),
        dict(age=70, relation="parent", social_security_retirement=15000) | PART_B,
    ],
    dict(parent_of=(("b", "a"),)),
)
LINE = "state_line"
# The rule, the engine's amounts, the state, the shared facts, the people and the links.
HOMES = {
    "OK choice": (
        CHOICE,
        {TAX: 2154.50, FEDERAL: 5020},
        "OK",
        loan(160000, 14000, state_withheld_income_tax=2000),
        [dict(age=45) | pay(60000) | owner(300000, 3500, 10000)],
    ),
    "GA choice": (
        CHOICE,
        {TAX: 3992, FEDERAL: 12070},
        "GA",
        loan(200000, 15000, state_withheld_income_tax=4200),
        [dict(age=45) | pay(95000) | owner(350000, 3500, 8200)],
    ),
    "VA choice": (
        CHOICE,
        {TAX: 4648.40, FEDERAL: 12070},
        "VA",
        loan(180000, 14000, state_withheld_income_tax=4800),
        [dict(age=45) | pay(95000) | owner(350000, 3600, 7500)],
    ),
    "DC choice": (
        CHOICE,
        {TAX: 7792.50, FEDERAL: 17372},
        "DC",
        loan(110000, 12000, state_withheld_income_tax=7500),
        [dict(age=35) | pay(120000) | owner(420000, 3500, 6000)],
    ),
    "MA choice": (
        CHOICE,
        {TAX: 2780, FEDERAL: 5020},
        "MA",
        withheld(2700, OWN),
        [
            dict(age=62, taxable_private_pension_income=60000)
            | dict(other_medical_expenses=15000)
            | owner(300000, 2500)
        ],
    ),
    "NE choice": (
        CHOICE,
        {TAX: 1850.46, FEDERAL: 5020},
        "NE",
        withheld(2000, OWN),
        [dict(age=45) | pay(60000) | owner(700000, 13900)],
    ),
    "MO choice": (
        CHOICE,
        {TAX: 3215.33, FEDERAL: 10970},
        "MO",
        loan(170000, 15600, state_withheld_income_tax=3000),
        [dict(age=45) | pay(90000) | owner(300000, 3000, 9800)],
    ),
    "UT choice": (
        CHOICE,
        {TAX: 6506.90, FEDERAL: 15230},
        "UT",
        loan(360000, 30000, state_withheld_income_tax=5500),
        [
            TWO | dict(age=45) | pay(150000) | owner(600000, 5200, 22000),
            MATE | {"age": 45},
        ],
        PAIR,
    ),
    "MT choice": (
        CHOICE,
        {TAX: 5753.20, FEDERAL: 14867},
        "MT",
        loan(360000, 30000, state_withheld_income_tax=6300),
        [
            TWO
            | dict(age=45, charitable_cash_donations=2000)
            | pay(90000)
            | owner(600000, 4800, 22000),
            MATE | dict(age=45) | pay(60000),
        ],
        PAIR,
    ),
    "MD sales tax": (
        "sales_tax_choice",
        {TAX: 508},
        "MD",
        loan(230000, 18000),
        [dict(age=62, taxable_ira_distributions=32000) | owner(300000, 5000, 12000)],
    ),
    "DC sales tax": (
        "sales_tax_choice",
        {TAX: 1510},
        "DC",
        loan(230000, 18000),
        [dict(age=62, taxable_ira_distributions=45000) | owner(470000, 4000, 12500)],
    ),
    "NE sales tax": (
        "sales_tax_choice",
        {TAX: 1525.13, FEDERAL: 4912},
        "NE",
        withheld(1000, OWN),
        [dict(age=45) | pay(60000) | owner(800000, 16000)],
    ),
    "MO sales tax": (
        "sales_tax_choice",
        {TAX: 2706.10},
        "MO",
        loan(260000, 24000, state_withheld_income_tax=400),
        [dict(age=45) | pay(90000) | owner(400000, 4000, 16000)],
    ),
    "CO sales tax": (
        "sales_tax_choice",
        {},
        "CO",
        loan(500000, 40000, state_withheld_income_tax=500),
        [
            TWO | dict(age=45) | pay(150000) | owner(700000, 5000, 30000),
            MATE | {"age": 45},
        ],
        PAIR,
    ),
    "MS unrelated": (
        "claimed_relatives",
        {TAX: 1208},
        "MS",
        HOME,
        [adult() | pay(50000), dict(age=30, relation="unrelated")],
        KIN,
    ),
    "AL unrelated": (
        "claimed_relatives",
        {TAX: 685},
        "AL",
        HOME,
        [adult() | pay(20000), dict(age=30, relation="unrelated")],
        KIN,
    ),
    "GA partner's child": (
        "claimed_relatives",
        {TAX: 1496.50},
        "GA",
        HOME,
        [
            adult(30, 12000) | pay(60000),
            dict(age=28, is_female=True, relation="partner", bank_account_assets=3000),
            dict(age=3, relation="unrelated"),
        ],
        dict(parent_of=(("b", "c"),), dependent_of=(("b", "a"), ("c", "a"))),
    ),
    "KY sibling": (
        "claimed_relatives",
        {TAX: 0},
        "KY",
        HOME,
        [adult() | pay(21500), dict(age=30, relation="sibling")],
        KIN,
    ),
    "IN grandchild": (
        "claimed_relatives",
        {TAX: 988.25},
        "IN",
        HOME,
        [adult(60) | pay(40000), CHILD | dict(relation="grandchild")],
        KIN,
    ),
    "UT mother": (
        "claimed_relatives",
        {TAX: 106.40},
        "UT",
        withheld(300, OWN),
        [
            dict(age=52) | pay(40000) | owner(300000, 1500),
            dict(age=80, relation="parent") | NO_PART_B,
        ],
        MOTHER,
    ),
    "VT grown child": (
        "claimed_relatives",
        {REFUND: 252.32},
        "VT",
        OWN,
        [
            dict(age=50) | little(10000, 15, 50) | owner(200000, 2500),
            dict(age=21, relation="child"),
        ],
        PARENT,
    ),
    "VT cousin": (
        "claimed_relatives",
        {REFUND: 1347.29},
        "VT",
        OWN,
        [
            dict(age=40) | little(15000, 20, 50) | owner(200000, 2500),
            dict(age=4, relation="cousin"),
        ],
        KIN,
    ),
    "AL widowed parent": (
        "surviving_spouse",
        {TAX: 738.75},
        "AL",
        HOME,
        [adult() | WIDOWED | pay(28000, spouse_death_year=2025), CHILD],
        PARENT,
    ),
    "MS widowed parent": (
        "surviving_spouse",
        {TAX: 876},
        "MS",
        HOME,
        [adult() | WIDOWED | pay(50000, spouse_death_year=2025), CHILD],
        PARENT,
    ),
    "AL new car": (
        "al_new_car",
        {TAX: 1858.40},
        "AL",
        loan(160000, 14000, household_vehicles_owned=1, household_vehicles_value=32000),
        [
            dict(age=62, taxable_ira_distributions=50000)
            | dict(car_loan="new", auto_loan_balance=30000, auto_loan_interest=2400)
            | owner(250000, 1000, 6000)
        ],
    ),
    "AL teacher": (
        LINE,
        {TAX: 2406.60},
        "AL",
        HOME,
        [adult(educator_expense=2000) | pay(60000)],
    ),
    "AR small pension": (
        "ar_retired",
        {TAX: 949},
        "AR",
        HOME,
        [adult(67, taxable_private_pension_income=500) | PART_B | pay(39990)],
    ),
    "AR two losses": (
        "ar_retired",
        {TAX: 1375},
        "AR",
        HOME,
        [
            adult(long_term_capital_gains=-10000) | TWO | pay(60030),
            MATE | dict(age=35, long_term_capital_gains=-10000),
        ],
        PAIR,
    ),
    "AR bonds": (
        LINE,
        {},
        "AR",
        HOME,
        [adult(tax_exempt_interest_income=2000, bond_assets=50000) | pay(60000)],
    ),
    "LA medical costs": (
        "la_medical",
        {TAX: 451.60},
        "LA",
        HOME,
        [
            adult(70, taxable_private_pension_income=60000)
            | PART_B
            | dict(other_medical_expenses=40000)
        ],
    ),
    "GA state taxes": (
        "ga_returns",
        {TAX: 8060.15},
        "GA",
        loan(450000, 30000, state_withheld_income_tax=9000),
        [
            TWO
            | dict(age=40, charitable_cash_donations=4000)
            | pay(150000)
            | owner(650000, 6500, 18000),
            MATE | dict(age=40) | pay(60000),
        ],
        PAIR,
    ),
    "GA partnership": (
        "ga_returns",
        {TAX: 1996},
        "GA",
        HOME,
        [
            adult(
                66, 12000, partnership_income=60000, partnership_activity="landscaping"
            )
            | PART_B
        ],
    ),
    "GA prize": (
        "ga_returns",
        {TAX: 1646.70},
        "GA",
        HOME,
        [adult(66, 12000, miscellaneous_income=3000) | PRIZE | PART_B | pay(50000)],
    ),
    "GA disability insurance": (
        "ga_returns",
        {TAX: 1247.50},
        "GA",
        HOME,
        [adult(63, 12000, disability_benefits=40000)],
    ),
    "GA Treasury": (
        LINE,
        {TAX: 2894.20},
        "GA",
        HOME,
        [adult(63) | treasury(2000) | pay(80000)],
    ),
    "VA high income": (
        "va_itemizers",
        {TAX: 32097.09},
        "VA",
        loan(500000, 40000, state_withheld_income_tax=32000),
        [
            TWO | dict(age=45) | pay(350000) | owner(1000000, 10000, 24000),
            MATE | dict(age=45) | pay(250000),
        ],
        PAIR,
    ),
    "VA 87": (
        "va_birthday",
        {TAX: 2474.90},
        "VA",
        HOME,
        [adult(87, 12000, taxable_private_pension_income=60000) | PART_B],
    ),
    "NC no federal credit": (
        "nc_children",
        {TAX: 34.91},
        "NC",
        HOME,
        [
            adult(40, 9000, unemployment_compensation=23000)
            | dict(weeks_unemployed=52),
            CHILD,
        ],
        PARENT,
    ),
    "IN disability insurance": (
        LINE,
        {TAX: 306.80},
        "IN",
        HOME,
        [adult(55, disability_benefits=14400) | CANT_WORK],
    ),
    "OH fund": (
        "oh_couples",
        {TAX: 1677.82},
        "OH",
        HOME,
        [
            adult() | TWO | pay(80000),
            MATE | dict(age=35, non_sch_d_capital_gains=2000, stock_assets=50000),
        ],
        PAIR,
    ),
    "OH loss": (
        "oh_couples",
        {TAX: 1697.38},
        "OH",
        HOME,
        [
            adult() | TWO | pay(80000),
            MATE | dict(age=35, long_term_capital_gains=-5000) | little(3000),
        ],
        PAIR,
    ),
    "OH Treasury": (
        "oh_couples",
        {TAX: 1738.62},
        "OH",
        HOME,
        [
            adult() | TWO | pay(80000),
            MATE | dict(age=35) | treasury(2000) | little(1000, 5, 10),
        ],
        PAIR,
    ),
    "MI withdrawal at 82": (
        "mi_investments",
        {TAX: 0},
        "MI",
        HOME,
        [
            adult(82, taxable_ira_distributions=30000, qualified_dividend_income=12000)
            | dict(stock_assets=400000, social_security_retirement=18000)
            | PART_B
        ],
    ),
    "MI loss at 82": (
        "mi_investments",
        {TAX: 471.75},
        "MI",
        HOME,
        [
            adult(82, taxable_private_pension_income=30000, stock_assets=100000)
            | dict(qualified_dividend_income=2000, long_term_capital_gains=-20000)
            | dict(social_security_retirement=30000)
            | PART_B
        ],
    ),
    "MI Treasury at 82": (
        "mi_investments",
        {TAX: 1194.25},
        "MI",
        HOME,
        [adult(82, 12000) | treasury(6000) | PART_B | pay(40000)],
    ),
    "MI fund at 82": (
        "mi_investments",
        {TAX: 1704.25},
        "MI",
        HOME,
        [
            adult(82, 12000, non_sch_d_capital_gains=6000, stock_assets=150000)
            | PART_B
            | pay(40000)
        ],
    ),
    "MI own money back": (
        LINE,
        {REFUND: 1011.55},
        "MI",
        HOME,
        [
            adult(68, 12000, social_security_retirement=18000)
            | dict(taxable_private_pension_income=12000)
            | dict(tax_exempt_private_pension_income=6000)
            | PART_B
        ],
    ),
    "MI SSI": (
        "mi_homestead",
        {"mi_homestead_property_tax_credit": 1274.30},
        "MI",
        HOME,
        [adult(45) | CANT_WORK],
    ),
    "MI widowed": (
        "mi_homestead",
        {REFUND: 1272},
        "MI",
        HOME,
        [adult(60, 12000) | WIDOWED | pay(20000)],
    ),
    "MI owner": (
        "mi_homestead",
        {REFUND: 0},
        "MI",
        OWN,
        [dict(age=45) | owner(400000, 4000) | pay(40000)],
    ),
    "MI prize": (
        LINE,
        {REFUND: 225.60},
        "MI",
        HOME,
        [adult(miscellaneous_income=1000) | PRIZE | pay(39000)],
    ),
    "MI child's benefits": (
        "claimed_person",
        {REFUND: 2115.19},
        "MI",
        HOME,
        [
            adult(40, 12000) | WIDOWED | pay(30000),
            CHILD | dict(social_security_survivors=12000),
        ],
        PARENT,
    ),
    "CT child's benefits": (
        "claimed_person",
        {TAX: 6377.50},
        "CT",
        HOME,
        [
            adult(68, 14400, social_security_retirement=30000) | PART_B | pay(120000),
            dict(relation="child", age=16, schooling="public high school")
            | dict(social_security_dependents=12000),
        ],
        PARENT,
    ),
    "DE mother": (
        "claimed_person",
        {TAX: 1849.38},
        "DE",
        HOME,
        [adult(45, 12000) | pay(50000), dict(age=70, relation="parent") | NO_PART_B],
        MOTHER,
    ),
    "ID child's costs": (
        "claimed_person",
        {TAX: 2563.43},
        "ID",
        loan(320000, 24000, state_withheld_income_tax=3000),
        [
            TWO | dict(age=40) | pay(90000) | owner(450000, 3000, 18000),
            MATE | dict(age=40),
            CHILD | dict(other_medical_expenses=20000),
        ],
        PAIR | PARTNERS,
    ),
    "NM mother": (
        "claimed_person",
        {REFUND: 41},
        "NM",
        HOME,
        [adult(35, 14400) | pay(24000), dict(age=70, relation="parent") | PART_B],
        MOTHER,
    ),
    "NJ tuition": (
        LINE,
        {TAX: 2248.15},
        "NJ",
        HOME,
        [adult() | STUDENT | pay(70000, qualified_tuition_expenses=8000)],
    ),
    "NY tuition": (
        LINE,
        {REFUND: 320},
        "NY",
        HOME,
        [adult() | STUDENT | pay(70000, qualified_tuition_expenses=8000)],
    ),
    "NY disability insurance": (
        LINE,
        {TAX: 228},
        "NY",
        HOME,
        [adult(50, disability_benefits=15000) | CANT_WORK],
    ),
    "NY small home": (
        "ny_property_credit",
        {REFUND: 200},
        "NY",
        OWN,
        [
            dict(age=70, taxable_private_pension_income=12000)
            | owner(80000, 1200)
            | NO_PART_B
        ],
    ),
    "MD Treasury": (
        LINE,
        {TAX: 2586.13},
        "MD",
        HOME,
        [
            adult(35, 12000) | TWO | pay(70000),
            MATE | dict(age=35) | treasury(2400),
        ],
        PAIR,
    ),
    "MD refund": (
        "md_amounts",
        {TAX: 3175.13},
        "MD",
        withheld(3000),
        [
            adult(40, 12000, salt_refund_income=2400) | TWO | pay(80000),
            MATE | dict(age=40) | little(1500, 10, 10),
        ],
        PAIR,
    ),
    "MD savings": (
        "md_amounts",
        {TAX: 2776.13},
        "MD",
        HOME,
        [
            adult(40, 12000) | TWO | pay(80000),
            MATE
            | dict(age=40, traditional_ira_contributions=7500)
            | little(1500, 10, 10),
        ],
        PAIR,
    ),
    "DE couple": (
        "de_couples",
        {TAX: 3812.50},
        "DE",
        OWN,
        [
            TWO | dict(age=40) | pay(80000) | owner(900000, 6000),
            MATE | dict(age=40) | little(3000),
        ],
        PAIR,
    ),
    "DE Treasury": (
        LINE,
        {TAX: 3697},
        "DE",
        HOME,
        [adult(63, 12000) | treasury(2000) | pay(80000)],
    ),
    "DC rent": (
        LINE,
        {TAX: 4350},
        "DC",
        HOME | dict(household_rental_property_equity=300000),
        [adult(45, 12000, rental_income=15000) | pay(70000)],
    ),
    "DC teacher": (
        LINE,
        {TAX: 3152.25},
        "DC",
        HOME,
        [adult(40, 12000, educator_expense=850) | pay(70000)],
    ),
    "DC veteran": (
        LINE,
        {TAX: 2525},
        "DC",
        HOME,
        [
            adult(40, 12000, is_veteran=True, veterans_benefits=12000)
            | dict(veterans_benefits_kind="disability")
            | pay(60000)
        ],
    ),
    "MA withdrawal": (
        LINE,
        {TAX: 1980},
        "MA",
        HOME,
        [adult(62, 12000, taxable_ira_distributions=10000) | pay(40000)],
    ),
    "MA student loan": (
        "ma_student_loans",
        {TAX: 3896.67},
        "MA",
        HOME,
        [adult(28, 24000, student_loan_interest=3000) | pay(90000)],
    ),
    "IA bonds": (
        LINE,
        {TAX: 1628.20},
        "IA",
        withheld(1700),
        [
            adult(45, 12000, tax_exempt_interest_income=2000, bond_assets=50000)
            | pay(60000)
        ],
    ),
    "IA disability insurance": (
        LINE,
        {TAX: 70.20},
        "IA",
        HOME,
        [adult(50, disability_benefits=19000) | CANT_WORK],
    ),
    "KS veteran": (
        LINE,
        {TAX: 2418.86},
        "KS",
        withheld(2400),
        [
            adult(45, 12000, is_veteran=True, va_rated_totally_disabled=True)
            | pay(60000)
        ],
    ),
    "VT bonds": (
        LINE,
        {},
        "VT",
        withheld(2000, OWN),
        [
            dict(age=50, tax_exempt_interest_income=3000, bond_assets=80000)
            | owner(300000, 4000)
            | pay(60000)
        ],
    ),
    "CO mother with a son": (
        "shared_rent",
        {REFUND: 0},
        "CO",
        OWN,
        [
            dict(age=45) | pay(50000) | owner(400000, 2400),
            dict(age=70, relation="parent", social_security_retirement=15000) | PART_B,
        ],
        dict(parent_of=(("b", "a"),)),
    ),
    "AZ care": (
        "az_subtractions",
        {TAX: 1521.25},
        "AZ",
        withheld(1500),
        [
            adult(35, 14400) | TWO | pay(60000),
            MATE | dict(age=35) | pay(40000),
            dict(relation="child", age=4, pre_subsidy_childcare_expenses=12000),
        ],
        PAIR | PARTNERS,
    ),
    "AZ owner": (
        "az_household_credits",
        {"az_property_tax_credit": 502},
        "AZ",
        OWN,
        [
            dict(age=72, social_security_retirement=18000, survivor_benefits=6000)
            | PART_B
            | owner(150000, 900)
        ],
    ),
    "CA care": (
        "ca_return",
        {TAX: 220.40},
        "CA",
        withheld(1500),
        [
            adult(35, 14400, long_term_capital_gains=40000) | TWO | pay(20000),
            MATE | dict(age=35) | pay(20000),
            dict(relation="child", age=4, pre_subsidy_childcare_expenses=6000),
        ],
        PAIR | PARTNERS,
    ),
    "CA teacher": (
        LINE,
        {TAX: 2097.12},
        "CA",
        withheld(2500),
        [
            adult(35, 14400, educator_expense=2000, charitable_cash_donations=8000)
            | pay(70000)
        ],
    ),
    "HI mother's gifts": (
        "claimed_persons_costs",
        {TAX: 1561.62},
        "HI",
        withheld(3000),
        [
            adult(35, 14400, charitable_cash_donations=12000) | pay(60000),
            dict(age=64, relation="parent", charitable_cash_donations=3000),
        ],
        MOTHER,
    ),
    "HI tips": (
        LINE,
        {TAX: 1413.81},
        "HI",
        withheld(3000),
        [
            adult(35, 14400, tip_income=15000, charitable_cash_donations=9000)
            | dict(tipped_occupation="waiter in a restaurant")
            | pay(60000)
        ],
    ),
    "HI 401(k)": (
        LINE,
        {TAX: 1247.62},
        "HI",
        HOME,
        [
            adult(70, 14400, taxable_401k_distributions=40000)
            | dict(social_security_retirement=20000)
            | PART_B
        ],
    ),
    # With the deduction for $9,000 in tips the tax would be $1,080 less.
    "TX tips and music": (
        "tips_beside_a_service",
        {FEDERAL: 4112.18},
        "TX",
        HOME,
        [
            adult(35, 12000, tip_income=9000, sstb_self_employment_income=10000)
            | dict(tipped_occupation="waiter in a restaurant")
            | dict(sstb_self_employment_activity="a musician")
            | pay(45000)
        ],
    ),
    "NM life insurance": (
        LINE,
        {REFUND: 94},
        "NM",
        HOME,
        [adult(45, 14400, survivor_benefits=6000) | pay(22000)],
    ),
    "NM savings": (
        "nm_rebate",
        {},
        "NM",
        HOME,
        [
            adult(35, 14400, traditional_401k_contributions=2000)
            | dict(ira_active_participant=True)
            | pay(32000)
        ],
    ),
    "unmarried parents, one without income": (
        "ssi_income",
        {"ssi": 606},
        "TX",
        HOME,
        [
            adult() | pay(48000),
            dict(age=34, relation="partner"),
            CHILD | CANT_WORK,
        ],
        PARTNERS,
    ),
    "grandmother claims the child": (
        "ssi_income",
        {"ssi": 11928},
        "TX",
        HOME,
        [
            adult(58) | pay(60000),
            dict(age=30, relation="child") | pay(48000),
            CHILD | CANT_WORK | dict(relation="grandchild"),
        ],
        THREE | dict(dependent_of=(("c", "a"),)),
    ),
    "widowed stepfather": (
        "ssi_income",
        {"ssi": 0},
        "TX",
        HOME,
        [
            adult(45) | WIDOWED | pay(60000),
            CHILD
            | CANT_WORK
            | dict(relation="stepchild", social_security_survivors=6000),
        ],
        PARENT,
    ),
    "a parent pays support": (
        "ssi_income",
        {"ssi": 0},
        "TX",
        HOME,
        [adult(child_support_expense=84000) | pay(120000), CHILD | CANT_WORK],
        PARENT,
    ),
    "SSI beside SNAP": (
        "ssi_income",
        {"ssi": 9384},
        "TX",
        HOME,
        [
            adult(45) | TWO | pay(24000),
            MATE | dict(age=45) | CANT_WORK,
            CHILD,
        ],
        PAIR | PARTNERS,
    ),
    "grandmother raises a child": (
        "child_without_a_parent",
        {},
        "TX",
        HOME,
        [
            adult(50) | pay(50000),
            CHILD | dict(relation="grandchild", social_security_survivors=15000),
        ],
        KIN,
    ),
    "partner's child in care": (
        "care_for_others",
        {"cdcc": 1050},
        "TX",
        HOME,
        [
            adult() | pay(60000),
            dict(age=23, relation="partner") | little(12000, 20, 52),
            dict(relation="unrelated", age=4, pre_subsidy_childcare_expenses=5000),
        ],
        dict(parent_of=(("b", "c"),), dependent_of=(("c", "a"),)),
    ),
    "young mother at her mother's": (
        "somebodys_child",
        {"eitc": 3451},
        "TX",
        HOME,
        [
            adult(45) | pay(40000),
            dict(age=18, relation="child") | pay(30000),
            dict(age=1, relation="grandchild"),
        ],
        THREE | dict(dependent_of=(("c", "b"),)),
    ),
    "grown son who can't work much": (
        "somebodys_child",
        {"eitc": 664},
        "TX",
        HOME,
        [
            adult(60) | pay(50000),
            dict(age=30, relation="child", is_disabled=True) | little(9000, 10, 52),
        ],
        dict(parent_of=(("a", "b"),)),
    ),
    "Head Start at a grandmother's": (
        "head_start_family",
        {"is_head_start_eligible": 0},
        "TX",
        HOME,
        [
            adult(50) | pay(60000),
            dict(age=25, relation="child") | pay(16000),
            dict(age=4, relation="grandchild"),
        ],
        THREE | dict(dependent_of=(("c", "b"),)),
    ),
    "student mother at her sister's": (
        "students_food",
        {},
        "TX",
        HOME,
        [
            adult(30) | pay(20000),
            dict(age=28, relation="sibling") | STUDENT | little(12000, 15, 52),
            CHILD | dict(relation="niece or nephew"),
        ],
        dict(parent_of=(("b", "c"),), dependent_of=(("c", "b"),)),
    ),
    "mother whose partner claims the child": (
        "parents_apart",
        {"is_medicaid_eligible": 1},
        "TN",
        HOME,
        [
            adult() | pay(40000),
            dict(age=34, relation="partner") | little(9000, 12, 52),
            CHILD,
        ],
        PARTNERS,
    ),
    "grandmother with the lower income": (
        "claim_beside_a_parent",
        {},
        "TX",
        HOME,
        [
            adult(58) | pay(20000),
            dict(age=30, relation="child") | pay(40000),
            CHILD | dict(relation="grandchild"),
        ],
        THREE | dict(dependent_of=(("c", "a"),)),
    ),
    "mother and a child with SSI": (
        "cash_aid_income",
        {"tanf": 7680},
        "OH",
        HOME,
        [adult(30), CHILD | CANT_WORK, CHILD | dict(age=10)],
        dict(parent_of=(("a", "b"), ("a", "c")), dependent_of=(("b", "a"), ("c", "a"))),
    ),
    "father with SSI": (
        "cash_aid_income",
        {"tanf": 0},
        "OH",
        HOME,
        [adult(45) | TWO | INSURED, MATE | dict(age=40), CHILD],
        PAIR | PARTNERS,
    ),
    "SSI beside SNAP and a second condition": (
        "ssi_income",
        {"ssi": 9384},
        "TX",
        HOME,
        [
            adult(45, is_disabled=True) | TWO | pay(24000),
            MATE | dict(age=45) | CANT_WORK,
            CHILD,
        ],
        PAIR | PARTNERS,
    ),
    "SSI beside an older father's pay": (
        "ssi_income",
        {},
        "TX",
        HOME,
        [adult(66) | PART_B | pay(30000), CHILD | CANT_WORK, CHILD],
        dict(parent_of=(("a", "b"), ("a", "c")), dependent_of=(("b", "a"), ("c", "a"))),
    ),
    "SSI beside a brother at college": (
        "ssi_income",
        {"ssi": 606},
        "TX",
        HOME,
        [
            adult(45) | pay(48000),
            CHILD | CANT_WORK,
            dict(age=19, relation="child")
            | STUDENT
            | dict(schooling="college at least half time"),
        ],
        dict(parent_of=(("a", "b"), ("a", "c")), dependent_of=(("b", "a"), ("c", "a"))),
    ),
    "student mother whom her sister claims": (
        "students_food",
        {"snap": 0},
        "OK",
        HOME,
        [
            adult(30) | pay(29000),
            dict(age=28, relation="sibling", bank_account_assets=1500) | STUDENT,
            CHILD | dict(relation="niece or nephew"),
        ],
        dict(parent_of=(("b", "c"),), dependent_of=(("b", "a"), ("c", "a"))),
    ),
    "mother whom her partner claims": (
        "parents_apart",
        {"is_medicaid_eligible": 0},
        "TX",
        HOME,
        [adult() | pay(40000), dict(age=34, relation="partner"), CHILD],
        dict(parent_of=(("a", "c"), ("b", "c")), dependent_of=(("b", "a"), ("c", "a"))),
    ),
    "father of 67": (
        "parents_apart",
        {},
        "OH",
        HOME,
        [
            adult(45) | pay(45000),
            dict(age=67, relation="partner", social_security_retirement=14000) | PART_B,
            CHILD,
        ],
        PARTNERS,
    ),
    "mother with Medicare": (
        "parents_apart",
        {},
        "OH",
        HOME,
        [
            adult(40) | pay(40000),
            dict(age=38, relation="partner")
            | INSURED
            | dict(social_security_disability=15000),
            CHILD,
        ],
        PARTNERS,
    ),
    "partner's child": (
        "claim_beside_a_parent",
        {FEDERAL: 5940},
        "OH",
        HOME,
        [
            adult() | pay(60000),
            dict(age=34, relation="partner") | pay(30000),
            CHILD | dict(relation="unrelated"),
        ],
        dict(parent_of=(("b", "c"),), dependent_of=(("c", "a"),)),
    ),
    "lunch and breakfast in Utah": (
        "meals_through_medicaid",
        {"reduced_price_school_meals": 316.80},
        "UT",
        HOME,
        [
            adult(30) | pay(25000),
            CHILD,
            dict(age=35, relation="partner") | little(15000, 20, 52),
        ],
        PARENT,
    ),
    "MO above the limit for taxes": (
        "sales_tax_choice",
        {TAX: 25966.39},
        "MO",
        withheld(26000, OWN),
        [
            dict(age=45, charitable_cash_donations=40000)
            | pay(620000)
            | owner(900000, 9000)
        ],
    ),
    "MD standard deduction": (
        CHOICE,
        {FEDERAL: 1660, TAX: 1154},
        "MD",
        loan(130000, 12000),
        [dict(age=62, taxable_ira_distributions=32000) | owner(300000, 3500, 7200)],
    ),
    "MI couple of 82 and 79": (
        "mi_investments",
        {TAX: 0},
        "MI",
        HOME,
        [
            adult(82, taxable_ira_distributions=60000, social_security_retirement=18000)
            | TWO
            | PART_B,
            MATE
            | dict(age=79, qualified_dividend_income=24000, stock_assets=800000)
            | dict(social_security_retirement=12000)
            | PART_B,
        ],
        PAIR,
    ),
    "MD refund and compensation": (
        "md_amounts",
        {TAX: 3175.13},
        "MD",
        withheld(3000),
        [
            adult(40, 12000, salt_refund_income=2400) | TWO | pay(80000),
            MATE | dict(age=40, workers_compensation=12000) | little(1500, 10, 10),
        ],
        PAIR,
    ),
    "MD refund alone": (
        "md_amounts",
        {TAX: 3061.13},
        "MD",
        withheld(3000),
        [
            adult(40, 12000) | TWO | pay(80000),
            MATE | dict(age=40, salt_refund_income=2400),
        ],
        PAIR,
    ),
    "MD refund and partnership": (
        "md_amounts",
        {TAX: 3153.75},
        "MD",
        withheld(3000),
        [
            adult(40, 12000, salt_refund_income=1500) | TWO | pay(80000),
            MATE | dict(age=40, partnership_income=1500) | PARTNERSHIP,
        ],
        PAIR,
    ),
    "MD child with a disability": (
        "disability_kind",
        {REFUND: 2492.15},
        "MD",
        HOME,
        [adult() | pay(15000), CHILD | CANT_WORK],
        PARENT,
    ),
    "MD grown son at home": (
        "somebodys_child",
        {REFUND: 664},
        "MD",
        HOME,
        [adult(45) | pay(50000), dict(age=18, relation="child") | little(9000, 15, 52)],
        dict(parent_of=(("a", "b"),)),
    ),
    "IL grown son at home": (
        "somebodys_child",
        {REFUND: 132.80},
        "IL",
        HOME,
        [adult(45) | pay(50000), dict(age=18, relation="child") | little(9000, 15, 52)],
        dict(parent_of=(("a", "b"),)),
    ),
    "DC partner": (
        LINE,
        {TAX: 4350},
        "DC",
        HOME,
        [adult(45, 12000, partnership_income=15000) | PARTNERSHIP | pay(70000)],
    ),
    "AR unrelated": (
        "claimed_relatives",
        {TAX: 949},
        "AR",
        HOME,
        [adult() | pay(39990), dict(age=30, relation="unrelated")],
        KIN,
    ),
    "KY son with a condition": (
        "claimed_relatives",
        {TAX: 0},
        "KY",
        HOME,
        [adult(50) | pay(21500), dict(age=30, relation="child", is_disabled=True)],
        PARENT,
    ),
    "VT son with a condition": (
        "claimed_relatives",
        {REFUND: 252.32},
        "VT",
        OWN,
        [
            dict(age=50) | little(10000, 15, 50) | owner(200000, 2500),
            dict(age=30, relation="child", is_disabled=True),
        ],
        PARENT,
    ),
    "AZ gain and loss of two spouses": (
        "az_subtractions",
        {TAX: 726.25},
        "AZ",
        HOME,
        [
            adult(35, 12000, long_term_capital_gains=15000, stock_assets=90000)
            | TWO
            | pay(60000),
            MATE | dict(age=35, short_term_capital_gains=-10000, stock_assets=20000),
        ],
        PAIR,
    ),
    "MA sisters": (
        "shared_rent",
        {TAX: 4160},
        "MA",
        HOME,
        [adult(45, 24000) | pay(60000), dict(age=40, relation="sibling") | pay(40000)],
    ),
    "ME mother with a son": ("shared_rent", {REFUND: 155}, "ME", HOME, *AT_HIS_MOTHERS),
    "HI mother with a son": ("shared_rent", {REFUND: 220}, "HI", HOME, *AT_HIS_MOTHERS),
    "VA sales tax": (
        "sales_tax_choice",
        {FEDERAL: 2120.80, TAX: 867.78},
        "VA",
        loan(350000, 30000, state_withheld_income_tax=760),
        [dict(age=45) | pay(45000) | owner(450000, 4500, 20000)],
    ),
    "MD little income": (
        CHOICE,
        {FEDERAL: 190, TAX: 489, CITY: 364.80},
        "MD",
        loan(130000, 12000),
        [dict(age=62, taxable_ira_distributions=18000) | owner(300000, 3500, 6800)],
    ),
    "MD city tax alone": (
        "sales_tax_choice",
        {TAX: 0, CITY: 313.60},
        "MD",
        loan(280000, 24000),
        [
            dict(age=66, taxable_ira_distributions=32500, bank_account_assets=40000)
            | dict(taxable_interest_income=500)
            | PART_B
            | owner(400000, 4500, 14500)
        ],
    ),
    "MD refund and disability insurance": (
        "md_amounts",
        {TAX: 3175.13},
        "MD",
        withheld(3000),
        [
            adult(40, 12000, salt_refund_income=2400) | TWO | pay(80000),
            MATE | dict(age=40, disability_benefits=1500),
        ],
        PAIR,
    ),
    "MD refund and a 401(k)": (
        "md_amounts",
        {TAX: 3175.13},
        "MD",
        withheld(3000),
        [
            adult(40, 12000, salt_refund_income=2400) | TWO | pay(80000),
            MATE
            | dict(age=40, traditional_401k_contributions=3500)
            | dict(ira_active_participant=True)
            | little(5000, 10, 50),
        ],
        PAIR,
    ),
    "MD blind child": (
        "disability_kind",
        {REFUND: 1992.15},
        "MD",
        HOME,
        [adult(bank_account_assets=10000) | pay(15000), CHILD | dict(is_blind=True)],
        PARENT,
    ),
    "MA mother whom her son claims": (
        "shared_rent",
        {TAX: 2310},
        "MA",
        HOME,
        [
            adult(45, 12000) | pay(60000),
            dict(age=70, relation="parent", social_security_retirement=15000) | PART_B,
        ],
        dict(parent_of=(("b", "a"),), dependent_of=(("b", "a"),)),
    ),
    "CO pupil of 19": (
        "somebodys_child",
        {REFUND: 166},
        "CO",
        HOME,
        [
            adult(45) | pay(50000),
            dict(age=19, relation="child", schooling="public high school")
            | little(9000, 15, 52),
        ],
        dict(parent_of=(("a", "b"),)),
    ),
    "SSI beside a sister's prize": (
        "ssi_income",
        {"ssi": 2088},
        "TX",
        HOME,
        [
            adult(45) | pay(51000),
            CHILD | CANT_WORK,
            dict(age=20, relation="child", miscellaneous_income=6000)
            | PRIZE
            | STUDENT
            | little(9000, 20, 52),
        ],
        dict(parent_of=(("a", "b"), ("a", "c")), dependent_of=(("b", "a"),)),
    ),
    "disabled student with pay": (
        "ssi_income",
        {"ssi": 8238},
        "TX",
        HOME,
        [
            adult(50) | pay(60000),
            dict(age=20, relation="child", meets_ssi_disability_criteria=True)
            | STUDENT
            | dict(schooling="college at least half time")
            | little(8400, 10, 52),
        ],
        dict(parent_of=(("a", "b"),)),
    ),
    "student mother at a grandmother of 62": (
        "students_food",
        {"snap": 0},
        "NM",
        HOME,
        [
            adult(62, 37200) | pay(60000),
            dict(age=27, relation="child", bank_account_assets=2000) | STUDENT,
            CHILD | dict(relation="grandchild"),
        ],
        THREE | dict(dependent_of=(("b", "a"), ("c", "a"))),
    ),
    "student mother at a veteran's": (
        "students_food",
        {"snap": 0},
        "NM",
        HOME,
        [
            adult(55, 37200, is_veteran=True, va_rated_totally_disabled=True)
            | pay(60000),
            dict(age=27, relation="child", bank_account_assets=2000) | STUDENT,
            CHILD | dict(relation="grandchild"),
        ],
        THREE | dict(dependent_of=(("b", "a"), ("c", "a"))),
    ),
    "UT two with a refund for the rent": (
        "shared_rent",
        {"state_property_tax_refunds": 420},
        "UT",
        HOME,
        [
            adult(72, 6000, **PENSIONER),
            dict(age=68, relation="unrelated") | PENSIONER,
        ],
    ),
    "CO pupil who puts all pay into an IRA": (
        "somebodys_child",
        {"co_eitc": 99.45},
        "CO",
        HOME,
        [
            adult(45) | pay(50000),
            dict(age=19, relation="child", schooling="public high school")
            | little(5200, 10, 52)
            | dict(traditional_ira_contributions=5200),
        ],
        dict(parent_of=(("a", "b"),)),
    ),
    "a pupil first and a grandmother": (
        "child_without_a_parent",
        {"is_medicaid_eligible": 1},
        "TX",
        HOME,
        [
            dict(age=16, schooling="public high school"),
            adult(50, relation="grandparent"),
        ],
    ),
    "food benefits from October": (
        "meals_through_medicaid",
        {"reduced_price_school_meals": 0},
        "KY",
        HOME,
        [
            adult(30, 24000) | pay(32000),
            CHILD | dict(pre_subsidy_childcare_expenses=3600),
            dict(age=35, relation="partner") | pay(22000),
        ],
        PARENT,
    ),
    "grandchild whom nobody claims": (
        "child_without_a_parent",
        {"is_medicaid_eligible": 1},
        "TX",
        HOME,
        [adult(50), CHILD | dict(relation="grandchild")],
    ),
    # Texas pays the reduced price itself, and Kansas doesn't.
    "pupils and child support": (
        "meals_through_medicaid",
        {"free_school_meals": 0},
        "KS",
        HOME,
        [
            adult(38, child_support_received=12000)
            | dict(marital_history="divorced", divorce_year=2020)
            | pay(34000),
            CHILD,
            CHILD | dict(age=10),
        ],
        dict(parent_of=(("a", "b"), ("a", "c")), dependent_of=(("b", "a"), ("c", "a"))),
    ),
    "a pupil and her mother's partner": (
        "meals_through_medicaid",
        {"free_school_meals": 0, "reduced_price_school_meals": 0},
        "TX",
        HOME,
        [
            adult(30) | pay(25000),
            dict(age=32, relation="partner") | pay(40000),
            CHILD,
        ],
        dict(parent_of=(("a", "c"),), dependent_of=(("c", "a"),)),
    ),
}


@pytest.fixture(autouse=True)
def places(monkeypatch):
    for state, place in PLACE.items():
        monkeypatch.setitem(PLACES, state, place)


def rule(name):
    return next(f for f in known_faults_v2.FAULTS if f.name == name)


def gets_wrong(name):
    fault, amounts, state, shared, people, *links = HOMES[name]
    h = whole(state, shared, *people, **(links[0] if links else {}))
    sim = simulated(h)
    fault = rule(fault)
    assert not fault.states or state in fault.states
    taken = bool(fault.hits(h, sim))
    got = {variable: float(sim.calculate(variable, 2026).sum()) for variable in amounts}
    assert (taken, got) == (True, pytest.approx(amounts, abs=0.6))


# The other half is in test_known_faults_in_the_engine_2_v2.py.
@pytest.mark.parametrize("name", [*HOMES][::2])
def test_homes_that_the_engine_gets_wrong(name):
    gets_wrong(name)


# Homes much like these whose answers are right, so the same rules have to keep them.
KEPT = {
    "TX tips and a husband's music": (
        "tips_beside_a_service",
        "TX",
        HOME,
        [
            TWO
            | adult(35, 12000, tip_income=9000)
            | dict(tipped_occupation="waiter in a restaurant")
            | pay(45000),
            MATE
            | dict(age=36, sstb_self_employment_income=10000)
            | dict(sstb_self_employment_activity="a musician")
            | JOB,
        ],
        PAIR,
    ),
    "NE small deductions": (
        CHOICE,
        "NE",
        withheld(2000, OWN),
        [dict(age=45) | pay(60000) | owner(250000, 4000)],
    ),
    "MO large deductions": (
        CHOICE,
        "MO",
        loan(450000, 40000, state_withheld_income_tax=3000),
        [dict(age=45) | pay(90000) | owner(600000, 5000, 26000)],
    ),
    "NE usual withholding": (
        "sales_tax_choice",
        "NE",
        withheld(3000, OWN),
        [dict(age=45) | pay(60000) | owner(800000, 16000)],
    ),
    "MD usual withholding": (
        "sales_tax_choice",
        "MD",
        loan(350000, 30000, state_withheld_income_tax=8500),
        [dict(age=45) | pay(120000) | owner(450000, 5000, 20000)],
    ),
    "MI smaller home": (
        "mi_homestead",
        "MI",
        OWN,
        [dict(age=45) | owner(200000, 4000) | pay(40000)],
    ),
    "GA smaller state taxes": (
        "ga_returns",
        "GA",
        loan(450000, 30000, state_withheld_income_tax=4000),
        [dict(age=40) | pay(90000) | owner(450000, 4000, 26000)],
    ),
    "DE couple with small deductions": (
        "de_couples",
        "DE",
        OWN,
        [
            TWO | dict(age=40) | pay(80000) | owner(300000, 1000),
            MATE | dict(age=40) | pay(70000),
        ],
        PAIR,
    ),
    "MA smaller interest": (
        "ma_student_loans",
        "MA",
        HOME,
        [adult(28, 24000, student_loan_interest=2000) | pay(60000)],
    ),
    "NC working parent": (
        "nc_children",
        "NC",
        HOME,
        [adult(40, 9000) | pay(30000), CHILD],
        PARENT,
    ),
    "AZ smaller costs": (
        "az_subtractions",
        "AZ",
        withheld(1500),
        [
            adult(35, 14400) | TWO | pay(60000),
            MATE | dict(age=35) | pay(40000),
            dict(relation="child", age=4, pre_subsidy_childcare_expenses=2900),
        ],
        PAIR | PARTNERS,
    ),
    "CA care beside wages": (
        "ca_return",
        "CA",
        withheld(3000),
        [
            adult(35, 14400) | TWO | pay(61000),
            MATE | dict(age=35) | pay(45000),
            dict(relation="child", age=4, pre_subsidy_childcare_expenses=6000),
        ],
        PAIR | PARTNERS,
    ),
    "a parent and a child with SSI": (
        "ssi_income",
        "TX",
        HOME,
        [adult() | pay(48000), CHILD | CANT_WORK],
        PARENT,
    ),
    "a young mother alone": (
        "somebodys_child",
        "TX",
        HOME,
        [adult(18) | pay(30000), dict(age=1, relation="child")],
        PARENT,
    ),
    "grandmother with the higher income": (
        "claim_beside_a_parent",
        "TX",
        HOME,
        [
            adult(58) | pay(40000),
            dict(age=30, relation="child") | pay(20000),
            CHILD | dict(relation="grandchild"),
        ],
        THREE | dict(dependent_of=(("c", "a"),)),
    ),
    "CA brothers with good pay": (
        "shared_rent",
        "CA",
        withheld(4000),
        [adult(45, 24000) | pay(90000), dict(age=40, relation="sibling") | pay(95000)],
    ),
    "MA parent with a student": (
        "shared_rent",
        "MA",
        withheld(2500),
        [
            adult(45, 24000) | pay(60000),
            dict(age=19, relation="child") | STUDENT,
        ],
        PARENT,
    ),
    "a family with cash aid": (
        "cash_aid_income",
        "TX",
        HOME,
        [adult(30), CHILD],
        PARENT,
    ),
    "a pupil with Medicaid": (
        "meals_through_medicaid",
        "TX",
        HOME,
        [adult(30) | pay(25000), CHILD],
        PARENT,
    ),
    "a pupil without Medicaid": (
        "meals_through_medicaid",
        "TX",
        HOME,
        [adult(30) | pay(60000), CHILD],
        PARENT,
    ),
}


def keeps(name):
    fault, state, shared, people, *links = KEPT[name]
    h = whole(state, shared, *people, **(links[0] if links else {}))
    fault = rule(fault)
    assert not fault.states or state in fault.states
    assert not fault.hits(h, simulated(h))
