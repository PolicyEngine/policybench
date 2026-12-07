"""The free and reduced-price school-meal definitions against policyengine-us
2.90.4, the engine the study's references come from (d2727, d2758).

The words. by_the_words() answers the two v2-pilot definitions from two
readings recorded here and in scripts/school_meal_state_records.json, not
from the engine's school-meal income or the rule's ranges:

- Income: LAW_READING gives each stated field the law's treatment with its
  citation (7 CFR 245.6(a)(5)(ii) and the USDA Eligibility Manual for School
  Meals, June 29, 2017 edition, the newest the record could open): counted in
  full, open (anywhere from zero to the stated amount: the law counts it only
  in part or only in some cases), excluded, or not income. A negative
  self-employment, farm or rental amount counts as zero (Manual p. 28).
  Anyone who may be a child (anyone under 18, and anyone at any age who is
  neither the Head nor the Spouse, wherever the household lists them) has
  earnings counted only from regular employment (Manual pp. 29-30), so
  theirs are open. The
  engine supplies only what no stated fact gives: its computed SSI, TANF and
  modeled unemployment compensation, and SNAP and TANF for categorical
  eligibility. Where SSI is possible, state
  supplementary payments leave the top of the range open.
- States: the records file lists each jurisdiction's programs with citations
  and the 51-jurisdiction survey's verdict on each. A program a school joins
  or must join applies; one a school gets only on a condition applies in one
  reading and not in another, in the school years its periods name (MD's
  breakfast program at 40% schools, OR's 70% sites, WA's K-4 schools, GA's
  and VA's budget programs, the survey's AL, CO, FL, TX and WV breakfast or
  meal programs, and the programs the engine models whose law conditions a
  school's taking part or the student's $0: CO's, MI's and MN's free meals,
  HI's 300% limit, NE's copay, NH's breakfast copay, RI's copay, UT's lunch
  payment and WA's copay). The test keeps its own list of those conditions
  (LAW_CONDITIONS), read from the cited texts, and reads each both ways
  whatever the records say. A jurisdiction whose record is not complete (one
  with a program row no verifier of the survey examined; since pass 5, none)
  may have a program the record does not list, so the words also read it
  with breakfast and lunch free for all. "complete" mode reads every record
  as complete, which tests
  the clauses that name a program; the real mode tests the rule as it
  stands; and "unrecorded" mode reads every record as not complete, which
  tests that default wherever a record may lose its verdict.

- Medicaid: MEDICAID_READING gives each stated field Medicaid's treatment
  (42 CFR 435.603 and 26 U.S.C. 36B(d)(2)(B) and 62(a), whose text the record
  saved): counted in its modified adjusted gross income (at 92% at the low end
  where self-employment tax applies), open, never counted, a possible
  deduction (for anyone, or only for the self-employed), or nothing. The
  words read a direct certification with Medicaid (FNS's demonstrations,
  Manual pp. 36-37; FNS names 44 states but not which, so any state) as
  possible: free where the Medicaid ratio can be at or under 130%, reduced
  price where it can fall from 130% to 185%, and none. medicaid_households
  reads the child's household from 435.603 on its own: the words read
  "Child N" as a child of the head or spouse, and also as a child whose
  household may leave the head out where the household lists another adult
  or where the stated ages rule out a parent (every head and spouse less
  than 13 years older than the child; the draw gives the label by age).
  Where a head or spouse under 18 is the only member aged 5 to 17, beside
  another adult, the words leave that member's ratio open from five points
  below zero, with no top ((d)(2) and the Manual's p. 37). The Head and
  Spouse are the members the household flags, wherever it lists them: the
  draw lists a head or spouse under 18 among the children, and the prompt
  heads that member "Head" or "Spouse" (head_and_spouse).
- The household's children: the definitions ask whether "the household's
  children" get the meals and treat everyone aged 5 to 17 as at school.
  Where everyone that age is the Head or Spouse, the words answer 0 (no
  child) as well as for that member (only_head_or_spouse_at_school).

Each reading gives an answer for January to June 2026 (school year 2025-26:
the 2025 HHS poverty guideline and that year's programs) and July to December
(2026-27). A child stated as having been in foster care is read both as a
foster child now (7 CFR 245.2: placed by a court or a State agency) and as a
former one, who qualifies by income. The words count no Head Start route for
anyone aged 5 to 17, whom the definitions treat as K-12 students, and no
free meal beyond the student's own federal eligibility and state programs:
the definitions' school makes meals free only through those (from d2758
round 3), so not through the Community Eligibility Provision, Provision 2 or
3, a non-pricing program, a summer meal program or its own funds.

The rule. scripts/school_meal_exclusions.py (d2758) excludes each cell where a
reading among those its clauses list can part from the engine.

(a) The records' programs the engine models equal its parameters at
    2026-01-01 and 2026-07-01; the programs the records say it leaves out are
    not in them; the guidelines are the engine's; no other state parameter
    feeds the tiers; the sets the source comment records are the engine's.
    Every stated field has a Medicaid reading, and the rule's Medicaid field
    sets class each field as MEDICAID_READING does (a differential check).
(b) A grid: every state and D.C.; incomes at 100% to 350% of the 2026
    guideline, each federal and state limit exactly among them; eleven kinds
    of household, each with the names, flags and lists the draw gives
    (wages only; a child aged 4 beside one aged 10, with rental income;
    child support, which Medicaid never counts; alimony, which the engine
    leaves out; a Dependent aged 18 beside a child; educational assistance,
    which the law excludes in whole or part; a child stated as having been
    in foster care beside a sibling; a head aged 62, a Dependent aged 30
    with no income and a child; the same with a spouse; a spouse aged 17
    beside a head of 40 and a child; and a head aged 17 beside a spouse of
    30 and a child). In both
    modes, for both outputs, every cell the rule keeps has the engine's answer
    as the words' only answer, and every cell it excludes meets the condition
    of each clause it names. Named cells hold each clause to a case. The
    same check runs once more with every record read as not complete, which
    holds the default clause (UNRECORDED) to the grid. One household outside
    the grid holds the earnings clause to the engine for an adult who is
    neither the head nor the spouse: a head at 100% of the guideline beside
    a Dependent aged 30 who earns 60% of it and a child. Another holds a head
    under 18, whom the draw lists among the children, to the engine: a head
    of 17, a Dependent with Social Security and a child. Others hold the
    round-4 readings to the engine: five households with a head or spouse
    under 18, another adult and no other child (DCM and CHILDREN); a head
    too young to be a child's parent beside one older (DCM, then kept); a
    spouse of 17 as the only member aged 5 to 17, in Kansas and California,
    beside the same household with a child of 6 (CHILDREN, then kept); and a
    kept cell beside a spouse under 18 and a child.
(c) The batch simulation gives the reference path's answer, household by
    household, on a sample of the grid and of each set in (e). Only
    households that state the same formula variables share a batch, since
    policyengine-core turns a variable stated for one household into an
    input for every household in the simulation; a regression test holds
    that.
(d) The rule's field table against the engine: each counted field moves the
    engine's school-meal income by its amount (at +$1,000, and at -$1,000
    for the fields that can be losses) and each other field leaves it alone;
    the Head Start income fields; SSI under the rule's cap; no modeled
    unemployment compensation where the rule finds none.
(e) The study's development households and the board's 100: the check of (b).
(f) Hypothesis: drawn households with the roles the draw builds (a head,
    at times a spouse, a head or spouse under 18 or a Dependent with Social
    Security, children aged 0 to 17), some with an amount that may lower
    Medicaid's income, through the same check.
(g) At each limit exactly, the engine gives the inclusive answer the words
    give ("at or below", "up to").

Version. The module runs under policyengine-us 2.90.4. It skips under the
board's pin in pyproject.toml (CI and the pr249 environment install it) and
fails under any other version, so a moved study pin cannot pass silently.
"""

from __future__ import annotations

import collections
import dataclasses
import importlib.metadata
import itertools
import json
import math
import os
import re
import sys
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import school_meal_exclusions as rule  # noqa: E402
import tool_pilot_argon as pilot  # noqa: E402

pytest.importorskip("policyengine_us")
INSTALLED = importlib.metadata.version("policyengine-us")
BOARD_PIN = re.search(
    r'"policyengine-us==([^"]+)"', (ROOT / "pyproject.toml").read_text()
).group(1)
STUDY_PIN = pilot.FREE_MEAL_DEFINITION_ENGINE
if INSTALLED == BOARD_PIN and INSTALLED != STUDY_PIN:
    pytest.skip(
        f"policyengine-us {INSTALLED} is the board's pin; this module checks the "
        f"study's {STUDY_PIN}",
        allow_module_level=True,
    )
if INSTALLED != STUDY_PIN or rule.ENGINE_VERSION != STUDY_PIN:
    pytest.fail(
        f"policyengine-us {INSTALLED} is installed; the free-meals definition and "
        f"the d2758 rule were read from {STUDY_PIN} (rule: {rule.ENGINE_VERSION}). "
        "Re-read them against the new engine before moving the pin.",
        pytrace=False,
    )

import household_set as hs  # noqa: E402

from policybench.scenarios import (  # noqa: E402
    Person,
    Scenario,
    scenario_from_dict,
    scenario_to_dict,
)

pytestmark = pytest.mark.slow

FREE_OUTPUT, REDUCED_OUTPUT = rule.FREE_OUTPUT, rule.REDUCED_OUTPUT
OUTPUTS = (FREE_OUTPUT, REDUCED_OUTPUT)
FREE, REDUCED, PAID = "FREE", "REDUCED", "PAID"
STATES = (
    "AL AK AZ AR CA CO CT DE DC FL GA HI ID IL IN IA KS KY LA ME MD MA MI MN MS "
    "MO MT NE NV NH NJ NM NY NC ND OH OK OR PA RI SC SD TN TX UT VT VA WA WV WI WY"
).split()
MODES = ("real", "complete")

# The law: income ------------------------------------------------------------

# 42 U.S.C. 1758(b)(1)(A): free meals at or below 130% of the poverty
# guideline, reduced-price meals at or below 185%; schools apply the
# guidelines for each July-to-June school year.
FEDERAL_FREE = 1.30
FEDERAL_REDUCED = 1.85
# The HHS poverty guidelines (first person, each additional person); test (a)
# holds them to gov/hhs/fpg.yaml.
GUIDELINES = {
    2025: {
        "CONTIGUOUS_US": (15_650, 5_500),
        "AK": (19_550, 6_880),
        "HI": (17_990, 6_330),
    },
    2026: {
        "CONTIGUOUS_US": (15_960, 5_680),
        "AK": (19_950, 7_100),
        "HI": (18_360, 6_530),
    },
}

COUNTED = "counted"
OPEN = "open"
EXCLUDED = "excluded"
NOT_INCOME = "not income"
CFR = "7 CFR 245.6(a)(5)(ii)"
# The Eligibility Manual for School Meals (FNS, June 29, 2017; SP 36-2017),
# printed page numbers; evidence/d2727/sources/usda-eligibility-manual-2017.
MANUAL = "Manual"
_EARNINGS = (COUNTED, f"{CFR} 'earnings, wages'; {MANUAL} p. 26")
_BUSINESS = (
    COUNTED,
    f"{MANUAL} pp. 26-28: net income from self-owned business, including farms; a "
    "loss is zero",
)
_INVEST = (
    COUNTED,
    f"{CFR} 'investments'; {MANUAL} p. 26 investment income, earned interest",
)
_SUPPORT = (COUNTED, f"{CFR} 'support payments'; {MANUAL} pp. 26, 29")
_SOCIAL = (COUNTED, f"{CFR} 'social security'; {MANUAL} pp. 26, 29")
_PENSION = (COUNTED, f"{CFR} 'pensions'; {MANUAL} p. 26")
_WITHDRAWN = (
    COUNTED,
    f"{CFR}: 'cash amounts received or withdrawn from any source, including savings, "
    f"investments'; {MANUAL} p. 26",
)
_PART_OF = (
    OPEN,
    "stated apart from an amount it may be part of; the prompt does not say",
)
_LUMP = f"{MANUAL} p. 26 counts regular payments; p. 32 does not count lump sums"
# The law's reading of each stated amount (persons and groups alike).
LAW_READING = {
    "employment_income": _EARNINGS,
    "employment_income_before_lsr": _EARNINGS,
    "self_employment_income": _BUSINESS,
    "self_employment_income_before_lsr": _BUSINESS,
    "sstb_self_employment_income": _BUSINESS,
    "sstb_self_employment_income_before_lsr": _BUSINESS,
    "farm_operations_income": _BUSINESS,
    "farm_rent_income": (
        COUNTED,
        f"{MANUAL} p. 27: gross receipts include money from the rental of land; a "
        "loss is zero (p. 28)",
    ),
    "rental_income": (
        COUNTED,
        f"{MANUAL} pp. 26, 28: net rental income, treated like self-employment; a "
        "loss is zero",
    ),
    "qualified_dividend_income": _INVEST,
    "non_qualified_dividend_income": _INVEST,
    "taxable_interest_income": _INVEST,
    "tax_exempt_interest_income": _INVEST,
    "child_support_received": _SUPPORT,
    "alimony_income": _SUPPORT,
    "social_security_dependents": _SOCIAL,
    "social_security_disability": _SOCIAL,
    "social_security_retirement": _SOCIAL,
    "social_security_survivors": _SOCIAL,
    "general_assistance": (
        COUNTED,
        f"{CFR} 'welfare'; {MANUAL} p. 26 regular cash assistance from State or local "
        "governments",
    ),
    "taxable_private_pension_income": _PENSION,
    "taxable_public_pension_income": _PENSION,
    "tax_exempt_private_pension_income": _PENSION,
    "tax_exempt_public_pension_income": _PENSION,
    "taxable_ira_distributions": _WITHDRAWN,
    "taxable_401k_distributions": _WITHDRAWN,
    "taxable_sep_distributions": _WITHDRAWN,
    "taxable_403b_distributions": _WITHDRAWN,
    "keogh_distributions": _WITHDRAWN,
    "tax_exempt_ira_distributions": _WITHDRAWN,
    "tax_exempt_401k_distributions": _WITHDRAWN,
    "tax_exempt_sep_distributions": _WITHDRAWN,
    "tax_exempt_403b_distributions": _WITHDRAWN,
    "unemployment_compensation": (
        COUNTED,
        f"{CFR} 'unemployment compensation'; {MANUAL} p. 26",
    ),
    "strike_benefits": (COUNTED, f"{MANUAL} p. 26 strike benefits"),
    "workers_compensation": (COUNTED, f"{MANUAL} p. 26 worker's compensation"),
    "disability_benefits": (
        COUNTED,
        f"{MANUAL} p. 26 private pensions or disability benefits",
    ),
    "estate_income": (COUNTED, f"{MANUAL} p. 26 income from trusts or estates"),
    "pfml_benefits": (COUNTED, f"{CFR} 'other cash income'"),
    # Open: counted only in part or only in some cases.
    "educational_assistance": (
        OPEN,
        f"20 U.S.C. 1087uu; {MANUAL} pp. 30-31: student aid not available to pay for "
        "meals is excluded",
    ),
    "veterans_benefits": (
        OPEN,
        f"{MANUAL} p. 26 counts veterans' benefits; p. 30 adopts 20 CFR 416 App. to "
        "Subpart K, which excludes VA payments for children with spina bifida or "
        "certain birth defects (V(k), V(l))",
    ),
    "financial_assistance": (OPEN, _LUMP),
    "gi_cash_assistance": (OPEN, _LUMP),
    "miscellaneous_income": (OPEN, _LUMP),
    "survivor_benefits": (
        OPEN,
        f"{MANUAL} p. 26 counts pensions and annuities; p. 32 does not count lump "
        "sums such as insurance payouts",
    ),
    "military_service_income": (
        OPEN,
        f"{MANUAL} pp. 26, 28, 32: military pay counts, but not combat pay, FSSA or "
        "privatized housing allowances",
    ),
    "military_basic_pay": (OPEN, f"{MANUAL} pp. 26, 28, 32"),
    "long_term_capital_gains": (
        OPEN,
        f"{MANUAL} names no capital gains; p. 32 does not count lump sums",
    ),
    "short_term_capital_gains": (OPEN, f"{MANUAL} names no capital gains; p. 32"),
    "non_sch_d_capital_gains": (OPEN, f"{MANUAL} names no capital gains; p. 32"),
    "section_1202_gain": (OPEN, f"{MANUAL} names no capital gains; p. 32"),
    "collectibles_gain_or_loss": (OPEN, f"{MANUAL} names no capital gains; p. 32"),
    "long_term_capital_gains_on_collectibles": (
        OPEN,
        f"{MANUAL} names no capital gains; p. 32",
    ),
    "long_term_capital_gains_on_small_business_stock": (
        OPEN,
        f"{MANUAL} names no capital gains; p. 32",
    ),
    "schedule_d_capital_gain_distributions": (
        OPEN,
        f"{MANUAL} names no capital gains; p. 32",
    ),
    "partnership_s_corp_income": (
        OPEN,
        f"{MANUAL} p. 26 counts net business income; a partner's share need not be "
        "paid out",
    ),
    "partnership_income": (
        OPEN,
        f"{MANUAL} p. 26; a partner's share need not be paid out",
    ),
    "s_corp_income": (
        OPEN,
        f"{MANUAL} p. 26; a shareholder's share need not be paid out",
    ),
    "partnership_se_income": (
        OPEN,
        f"{MANUAL} p. 26; a partner's share need not be paid out",
    ),
    "partnership_self_employment_net_earnings": (
        OPEN,
        f"{MANUAL} p. 26; a partner's share need not be paid out",
    ),
    "passive_partnership_s_corp_income": (
        OPEN,
        f"{MANUAL} p. 26; a partner's share need not be paid out",
    ),
    "qualified_bdc_income": (
        OPEN,
        f"{MANUAL} p. 26 investment income; it may repeat dividends stated elsewhere",
    ),
    "qualified_reit_and_ptp_income": (
        OPEN,
        f"{MANUAL} p. 26 investment income; it may repeat dividends stated elsewhere",
    ),
    "salt_refund_income": (OPEN, "a tax refund; the Manual names none"),
    "debt_relief": (OPEN, "cancelled debt is not cash received; the Manual names none"),
    "gambling_winnings": (OPEN, f"{MANUAL} p. 30 infrequent earnings, p. 32 lump sums"),
    "illicit_income": (OPEN, f"{CFR} 'other cash income'; the Manual names none"),
    "taxable_roth_conversions": (
        OPEN,
        "a conversion is not cash received; the Manual names none",
    ),
    "ssi_reported": (
        OPEN,
        f"{MANUAL} p. 26 counts SSI; the test adds the engine's computed SSI too",
    ),
    "state_or_federal_salary": _PART_OF,
    "taxable_federal_pension_income": _PART_OF,
    "csrs_retirement_pay": _PART_OF,
    "military_retirement_pay": _PART_OF,
    "military_retirement_pay_survivors": _PART_OF,
    "pension_survivors": _PART_OF,
    "total_disability_payments": _PART_OF,
    "passive_estate_income": _PART_OF,
    "eitc_passive_income_also_in_earned_income": _PART_OF,
    "s770_active_fica_income": _PART_OF,
    "s770_passive_se_income": _PART_OF,
    "farm_income": _PART_OF,
    "tip_income": _PART_OF,
    "fsla_overtime_premium": _PART_OF,
    "ga_rla_hourly_component_overtime": _PART_OF,
    # Excluded.
    "spm_unit_energy_subsidy": (
        EXCLUDED,
        f"{MANUAL} p. 32: Low-income Home Energy Assistance Act payments",
    ),
    "fdpir": (NOT_INCOME, "a categorical route (7 CFR 245.2), not income"),
    # A loss of property and a limit: income is counted before deductions
    # (Manual p. 24), and neither is money received.
    "casualty_loss": (
        NOT_INCOME,
        f"{MANUAL} p. 24 counts income before deductions; a loss of property is not "
        "money received",
    ),
    "sstb_w2_wages_from_qualified_business": (
        NOT_INCOME,
        "a limit on the qualified business income deduction (26 U.S.C. 199A(b)(2), "
        "not opened), as w2_wages_from_qualified_business",
    ),
    "unrecaptured_section_1250_gain": (
        OPEN,
        f"part of the long-term capital gain; {MANUAL} names no capital gains; p. 32",
    ),
    # investment_income_elected_form_4952.py:8-11: "net capital gain and
    # qualified dividends the taxpayer elects to include in investment
    # income" (Form 4952 line 4g). The prompt prints it with no word that it
    # is a part, so where the member states neither (PARTS) it is open.
    "investment_income_elected_form_4952": (
        OPEN,
        f"part of qualified dividends or the long-term capital gain; {CFR} "
        f"'investments', {MANUAL} p. 26 investment income; it names no capital gains",
    ),
}
# Amounts that are not income: expenses (Manual p. 29: money a household pays
# out is not excluded from its income), assets (only cash withdrawn counts),
# wage rates, hours and weeks.
LAW_READING.update(
    {
        name: (NOT_INCOME, "an expense, asset, rate, hours or weeks")
        for name in (
            "alimony_expense auto_loan_balance auto_loan_interest bank_account_assets "
            "bond_assets charitable_cash_donations charitable_non_cash_donations "
            "child_support_expense domestic_production_ald educator_expense "
            "employer_sponsored_insurance_premiums first_home_mortgage_balance "
            "first_home_mortgage_interest health_insurance_premiums "
            "health_insurance_premiums_without_medicare_part_b "
            "health_savings_account_ald "
            "home_mortgage_interest hourly_wage hours_worked_last_week "
            "household_vehicles_value investment_interest_expense "
            "nj_unemployment_insurance_weeks_claimed other_health_insurance_premiums "
            "other_medical_expenses over_the_counter_health_expenses "
            "pre_subsidy_care_expenses pre_subsidy_rent "
            "qualified_passenger_vehicle_loan_interest real_estate_taxes "
            "roth_401k_contributions_desired roth_ira_contributions_desired "
            "second_home_mortgage_balance second_home_mortgage_interest "
            "selected_marketplace_plan_benchmark_ratio "
            "self_employed_pension_contributions_desired "
            "spm_unit_pre_subsidy_childcare_expenses "
            "sstb_unadjusted_basis_qualified_property stock_assets "
            "student_loan_interest "
            "traditional_401k_contributions_desired "
            "traditional_ira_contributions_desired "
            "unadjusted_basis_qualified_property "
            "unreimbursed_business_employee_expenses "
            "ut_ui_weeks_unemployed w2_wages_from_qualified_business weeks_unemployed"
        ).split()
    }
)
# A loss here counts as zero (Manual p. 28).
LOSS_IS_ZERO = frozenset(
    {
        "self_employment_income",
        "self_employment_income_before_lsr",
        "sstb_self_employment_income",
        "sstb_self_employment_income_before_lsr",
        "farm_operations_income",
        "farm_rent_income",
        "rental_income",
    }
)
# Earnings: a child, at any age, has them counted only from full-time or
# regular part-time employment (Manual p. 29), and infrequent earnings are not
# counted (p. 30). A son or daughter away at college is a child (pp. 22-23),
# and the prompt states no one's relationship or enrollment, so the stated
# earnings of anyone listed as a child, anyone under 18 and any adult other
# than the head and spouse are open (pass 5, p5-fed-u1 and its verifier).
EARNINGS = frozenset(
    {
        "employment_income",
        "employment_income_before_lsr",
        "self_employment_income",
        "self_employment_income_before_lsr",
        "sstb_self_employment_income",
        "sstb_self_employment_income_before_lsr",
    }
)
# A part of another stated amount adds nothing when one of those is stated
# (the prompt's label or the engine's documentation says so).
PARTS = {
    "tip_income": ("employment_income",),
    "fsla_overtime_premium": ("employment_income",),
    "ga_rla_hourly_component_overtime": ("employment_income",),
    "schedule_d_capital_gain_distributions": ("long_term_capital_gains",),
    "long_term_capital_gains_on_collectibles": ("long_term_capital_gains",),
    "long_term_capital_gains_on_small_business_stock": ("long_term_capital_gains",),
    "partnership_self_employment_net_earnings": (
        "partnership_income",
        "partnership_s_corp_income",
    ),
    "partnership_se_income": ("partnership_income", "partnership_s_corp_income"),
    "partnership_income": ("partnership_s_corp_income",),
    "s_corp_income": ("partnership_s_corp_income",),
    "passive_partnership_s_corp_income": (
        "partnership_s_corp_income",
        "partnership_income",
        "s_corp_income",
    ),
    "farm_income": ("farm_operations_income",),
    "military_basic_pay": ("military_service_income",),
    # A tax-unit amount the engine's documentation calls part of a member's
    # long-term capital gain (unrecaptured_section_1250_gain.py).
    "unrecaptured_section_1250_gain": ("long_term_capital_gains",),
    # A member's amount elected out of its qualified dividends and net
    # capital gain (investment_income_elected_form_4952.py:8-11).
    "investment_income_elected_form_4952": (
        "qualified_dividend_income",
        "long_term_capital_gains",
    ),
}
# An input the engine ignores when its parent is stated: the prompt shows
# both, so the law may count it or not.
BESIDE_PARENT = {
    "employment_income_before_lsr": "employment_income",
    "self_employment_income_before_lsr": "self_employment_income",
    "sstb_self_employment_income_before_lsr": "sstb_self_employment_income",
}
# Computed benefits the law counts (SSI, welfare, unemployment
# compensation); the test takes their amounts from the engine.
COMPUTED_INCOME = ("tanf", "ssi", "total_unemployment_compensation")
STATUS_FLAGS = ("was_in_foster_care", "is_runaway_child", "is_migratory_child")
# 42 U.S.C. 1382c(a)(1)(A): aged is 65 or older.
SSI_AGE = 65
SSI_FLAGS = ("is_blind", "meets_ssi_disability_criteria", "receives_ssi")


def guideline(year: int, state: str, size: int) -> int:
    first, extra = GUIDELINES[year].get(state, GUIDELINES[year]["CONTIGUOUS_US"])
    return first + extra * (size - 1)


def _stated(value) -> bool:
    return value is not None and value is not False and value != 0


def _with_members_stated(data: dict, groups: dict) -> dict:
    """The group inputs beside every input a listed person states (as True):
    a group amount that is part of a member's (PARTS) adds nothing beside
    it."""
    stated = {
        name: True
        for person in _people(data)
        for name, value in (person.get("inputs") or {}).items()
        if _stated(value)
    }
    return {**stated, **groups}


def law_income_range(data: dict, value: dict) -> tuple[float, float]:
    """The income the law counts for a household, as a range, from the
    stated facts by LAW_READING and the engine's computed benefits."""
    low = high = 0.0
    ssi_possible = False
    stated_ui = 0.0
    people = _people(data)
    # The prompt's Head and Spouse (or its one adult), wherever the household
    # lists them; anyone else may be a child of the household.
    parents = head_and_spouse(data)

    def add(name, amount, own, minor):
        nonlocal low, high
        if isinstance(amount, bool) or name == "age":
            return
        assert name in LAW_READING, f"the test has no law reading for {name}"
        if name in PARTS and any(_stated(own.get(p)) for p in PARTS[name]):
            return
        treatment, _ = LAW_READING[name]
        if treatment in (NOT_INCOME, EXCLUDED):
            return
        amount = float(amount)
        if name in LOSS_IS_ZERO:
            amount = max(0.0, amount)
        if (
            treatment == OPEN
            or (name in EARNINGS and minor)
            or (name in BESIDE_PARENT and _stated(own.get(BESIDE_PARENT[name])))
        ):
            low += min(0.0, amount)
            high += max(0.0, amount)
        else:
            low += amount
            high += amount

    for person in people:
        own = {"employment_income": person.get("employment_income", 0.0)}
        own.update(person.get("inputs") or {})
        minor = int(person["age"]) < 18 or not any(person is p for p in parents)
        for name, amount in own.items():
            add(name, amount, own, minor)
        stated_ui += float(own.get("unemployment_compensation", 0.0) or 0.0)
        if own.get("takes_up_ssi_if_eligible") is not False and (
            int(person["age"]) >= SSI_AGE
            or any(own.get(flag) is True for flag in SSI_FLAGS)
            or _stated(own.get("ssi_reported"))
        ):
            ssi_possible = True
    groups = _groups(data)
    for name, amount in groups.items():
        add(name, amount, _with_members_stated(data, groups), False)
    computed = (
        value["ssi"]
        + value["tanf"]
        + value["total_unemployment_compensation"]
        - stated_ui
    )
    low += computed
    high += computed
    if ssi_possible:
        # 42 U.S.C. 1382e: a state supplement, which the law counts too.
        high = math.inf
    return low, high


# The law: state programs -------------------------------------------------------

RECORDS_PATH = ROOT / "scripts" / "school_meal_state_records.json"
RECORDS = json.loads(RECORDS_PATH.read_text(encoding="utf-8"))
JURISDICTIONS = RECORDS["jurisdictions"]
KINDS = (
    "universal_meals",  # breakfast and lunch free for all students
    "universal_breakfast",  # breakfast free for all students
    "copay_both",  # both meals free for students who qualify for reduced price
    "copay_breakfast",  # breakfast only
    "copay_lunch",  # lunch only
)
LIMIT_KINDS = ("free_limit", "free_limit_breakfast")
ENGINE_NAMES = {
    "universal_meals": "state_universal_free_meals",
    "universal_breakfast": "state_universal_free_breakfast",
    "copay_both": "state_covers_reduced_price_copay",
    "copay_breakfast": "state_covers_reduced_price_copay_breakfast_only",
    "copay_lunch": "state_covers_reduced_price_copay_lunch_only",
    "free_limit": "state_free_income_limit",
    "free_limit_breakfast": "state_free_income_limit_breakfast_only",
}
SCHOOL_YEAR = {False: "2025-26", True: "2026-27"}
PARTICIPATION = ("all", "opt-in", "condition")


def programs_in(state: str, july: bool) -> list[dict]:
    return [
        p for p in JURISDICTIONS[state]["programs"] if SCHOOL_YEAR[july] in p["periods"]
    ]


def _with(option: dict, program: dict) -> dict:
    if program["kind"] in LIMIT_KINDS:
        return {
            **option,
            program["kind"]: max(option[program["kind"]], program["share"]),
        }
    return {**option, program["kind"]: True}


# The test's own list, read from the cited texts, of the programs whose law
# makes a school's taking part, or the student's $0, turn on a fact the prompt
# does not state. The test reads each both ways whatever the records say, and
# test_the_records_mark_each_law_condition checks that the records mark each
# one "condition", so the rule reads it both ways too.
LAW_CONDITIONS = {
    "CO-meals": (
        "CO",
        "C.R.S. 22-82.9-204(3)(a)-(b): the community eligibility provision 'for "
        "all schools that qualify', 'as a condition of participating in the "
        "program'",
    ),
    "S-CO": (
        "CO",
        "C.R.S. 22-82.8-103(3)(b): free breakfast at a school with 70% or more "
        "eligible students",
    ),
    "MI-meals": (
        "MI",
        "MCL 388.1630d(2)(c): 'all eligible participating entities must elect CEP'",
    ),
    "MN-meals": (
        "MN",
        "Minn. Stat. 124D.111, subd. 1c: a school at or above 62.5% takes part "
        "through the community eligibility provision",
    ),
    "UT-copay-lunch": (
        "UT",
        "Utah Code 53F-2-423(7)(b): an LEA 'may ask the parent of an eligible "
        "student to cover the remaining cost'",
    ),
    "WA-copay": (
        "WA",
        "2025 c 424 s 508(1)(a): the breakfast copay paid 'for public school "
        "districts' as an allowable use",
    ),
    "WA-copay-lunch": ("WA", "RCW 28A.235.160(9): a district exempted for good cause"),
    "RI-copay": (
        "RI",
        "R.I. Gen. Laws 16-8-10, 16-8-10.1(a): 'To the extent that federal, "
        "state, and other funds are available'",
    ),
    "NH-copay-breakfast": (
        "NH",
        "RSA 189:11-a VII(b): a school 'may apply for and receive' the payment, "
        "and no text the survey's researcher and verifier agree on bars a charge",
    ),
    "HI-limit-july": (
        "HI",
        "HRS 302A-404(c): 'every student enrolled in a department school'",
    ),
    "NE-copay-july": (
        "NE",
        "Neb. Rev. Stat. 79-10,139.04: a school 'may apply' and the department "
        "'shall annually select schools'",
    ),
}


def law_options(
    state: str, july: bool, complete: bool, unrecorded: bool = False
) -> list[dict]:
    """The readings of a state's programs the law leaves open for the
    definitions' school: each program it joins or must join applies; one a
    school must meet a condition to join (the records' "condition", or the
    test's own LAW_CONDITIONS) applies in one reading and not in another; and
    where the record is not complete, a program it does not list may make
    breakfast and lunch free for all students. complete reads every record as
    complete, and unrecorded reads every record as not complete."""
    options = [{**dict.fromkeys(KINDS, False), **dict.fromkeys(LIMIT_KINDS, 0.0)}]
    for program in programs_in(state, july):
        if program["participation"] == "condition" or program["id"] in LAW_CONDITIONS:
            options = options + [_with(option, program) for option in options]
        else:
            options = [_with(option, program) for option in options]
    if unrecorded or not (complete or JURISDICTIONS[state]["complete"]):
        options = options + [{**option, "universal_meals": True} for option in options]
    unique = []
    for option in options:
        if option not in unique:
            unique.append(option)
    return unique


def toggling_states() -> set[str]:
    """States with a program a school must meet a condition to join, or one
    the engine does not model."""
    return {
        state
        for state, record in JURISDICTIONS.items()
        for p in record["programs"]
        if p["participation"] == "condition"
        or p["engine"] is None
        or p["id"] in LAW_CONDITIONS
    }


JULY_STATES = frozenset(
    state
    for state, record in JURISDICTIONS.items()
    for p in record["programs"]
    if p["engine"] is not None and p["periods"] == [SCHOOL_YEAR[True]]
)


# The law: direct certification with Medicaid (DCM) -----------------------------

# FNS's demonstrations under section 18(c) of the National School Lunch Act
# (42 U.S.C. 1769(c); Manual pp. 36-37) certify children free when the family
# income Medicaid has for them, "before expenses and deductions", is at or
# under 130% of the poverty level, and reduced price at or under 185%. Medicaid
# sums the MAGI-based income of the child's household (42 CFR 435.603(d), (e);
# evidence/d2727/sources/ecfr-42-cfr-435-603): 26 U.S.C. 36B(d)(2)(B)'s
# modified adjusted gross income (adjusted gross income plus tax-exempt
# interest and untaxed Social Security; sources/usc-26-36b), a lump sum only
# in its month ((e)(1)), no scholarship used for education ((e)(2)), and no
# income of a child not expected to file ((d)(2)(i)). The words take each way
# what the law leaves open: whether "before expenses and deductions" keeps the
# deductions of 26 U.S.C. 62(a) (sources/usc-26-62); whether a state takes off
# five points ((d)(4)); whether a pregnant woman counts as one or two for the
# others ((b)); who is in the child's household ((f), read in
# medicaid_households below); and whether Medicaid's poverty level is still
# 2025's. Stated annual amounts are read as a steady monthly rate ((h)
# counts current monthly income), and a pregnancy as one expected child.
DCM_FREE = 1.30
DCM_REDUCED = 1.85
DCM_POINTS = 0.05
MAGI = "MAGI"  # counted (at the low end, at the share given)
MAGI_OPEN = "open"  # counted in some cases or months only
MAGI_NEVER = "never counted"
LOWERS = "may lower"  # a possible deduction from gross income or wages
LOWERS_SE = "may lower if self-employed"
NOTHING = "nothing"  # neither income nor a deduction
# Net earnings from self-employment, farming or a partnership less the
# deduction for half of self-employment tax (26 U.S.C. 164(f), 62(a)(1); not
# opened): at most half of 15.3% of 92.35% comes off, so the low end counts
# 92%.
SE_SHARE = 0.92
_IN_AGI = "in adjusted gross income (26 U.S.C. 61, not opened)"
_SE = f"net earnings, less half of self-employment tax: {SE_SHARE:.0%} at the low end"
MEDICAID_READING: dict[str, tuple[str, float, str]] = {
    "employment_income": (MAGI, 1.0, _IN_AGI),
    "employment_income_before_lsr": (MAGI, 1.0, _IN_AGI),
    "self_employment_income": (MAGI, SE_SHARE, _SE),
    "self_employment_income_before_lsr": (MAGI, SE_SHARE, _SE),
    "sstb_self_employment_income": (MAGI, SE_SHARE, _SE),
    "sstb_self_employment_income_before_lsr": (MAGI, SE_SHARE, _SE),
    "farm_operations_income": (MAGI, SE_SHARE, _SE),
    "partnership_s_corp_income": (
        MAGI,
        SE_SHARE,
        _SE + "; a partner's share counts whether or not paid out",
    ),
    "partnership_income": (MAGI, SE_SHARE, _SE),
    "s_corp_income": (
        MAGI,
        SE_SHARE,
        "a shareholder's share counts whether or not paid out; 92% bounds it from "
        "below",
    ),
    "rental_income": (MAGI, 1.0, _IN_AGI + "; 62(a)(4) nets rental expenses"),
    "farm_rent_income": (MAGI, 1.0, _IN_AGI),
    "qualified_dividend_income": (MAGI, 1.0, _IN_AGI),
    "non_qualified_dividend_income": (MAGI, 1.0, _IN_AGI),
    "taxable_interest_income": (MAGI, 1.0, _IN_AGI),
    "tax_exempt_interest_income": (MAGI, 1.0, "36B(d)(2)(B)(ii)"),
    "social_security_dependents": (
        MAGI,
        1.0,
        "36B(d)(2)(B)(iii) adds the untaxed part",
    ),
    "social_security_disability": (MAGI, 1.0, "36B(d)(2)(B)(iii)"),
    "social_security_retirement": (MAGI, 1.0, "36B(d)(2)(B)(iii)"),
    "social_security_survivors": (MAGI, 1.0, "36B(d)(2)(B)(iii)"),
    "taxable_private_pension_income": (MAGI, 1.0, "taxable by its name"),
    "taxable_public_pension_income": (MAGI, 1.0, "taxable by its name"),
    "taxable_ira_distributions": (MAGI, 1.0, "taxable by its name"),
    "taxable_401k_distributions": (MAGI, 1.0, "taxable by its name"),
    "taxable_sep_distributions": (MAGI, 1.0, "taxable by its name"),
    "taxable_403b_distributions": (MAGI, 1.0, "taxable by its name"),
    "unemployment_compensation": (MAGI, 1.0, "26 U.S.C. 85 (not opened)"),
    "child_support_received": (MAGI_NEVER, 0.0, "not gross income (not opened)"),
    "tax_exempt_private_pension_income": (MAGI_NEVER, 0.0, "tax-exempt by its name"),
    "tax_exempt_public_pension_income": (MAGI_NEVER, 0.0, "tax-exempt by its name"),
    "tax_exempt_ira_distributions": (MAGI_NEVER, 0.0, "tax-exempt by its name"),
    "tax_exempt_401k_distributions": (MAGI_NEVER, 0.0, "tax-exempt by its name"),
    "tax_exempt_sep_distributions": (MAGI_NEVER, 0.0, "tax-exempt by its name"),
    "tax_exempt_403b_distributions": (MAGI_NEVER, 0.0, "tax-exempt by its name"),
    "workers_compensation": (MAGI_NEVER, 0.0, "26 U.S.C. 104(a)(1) (not opened)"),
    "veterans_benefits": (MAGI_NEVER, 0.0, "38 U.S.C. 5301 (not opened)"),
    "ssi_reported": (
        MAGI_NEVER,
        0.0,
        "not a social security benefit under 26 U.S.C. 86(d) (not opened)",
    ),
    # Possible deductions from gross income (62(a)) or from wages.
    "alimony_expense": (
        LOWERS,
        0.0,
        "62(a)(10) before P.L. 115-97 11051(b)(2)(A) repealed it; the instrument's "
        "date is not stated",
    ),
    "educator_expense": (LOWERS, 0.0, "62(a)(2)(D)"),
    "unreimbursed_business_employee_expenses": (
        LOWERS,
        0.0,
        "62(a)(2)(B) to (E), for some employees",
    ),
    "self_employed_pension_contributions_desired": (LOWERS, 0.0, "62(a)(6)"),
    "traditional_ira_contributions_desired": (LOWERS, 0.0, "62(a)(7)"),
    "student_loan_interest": (LOWERS, 0.0, "62(a)(17)"),
    "health_savings_account_ald": (LOWERS, 0.0, "62(a)(19)"),
    "traditional_401k_contributions_desired": (
        LOWERS,
        0.0,
        "an elective deferral comes out of taxable wages (not opened)",
    ),
    "employer_sponsored_insurance_premiums": (
        LOWERS,
        0.0,
        "a premium paid through a cafeteria plan comes out of taxable wages (26 "
        "U.S.C. 125, not opened)",
    ),
    "pre_subsidy_care_expenses": (
        LOWERS,
        0.0,
        "care paid through a dependent care assistance program comes out of taxable "
        "wages (26 U.S.C. 129, not opened)",
    ),
    "spm_unit_pre_subsidy_childcare_expenses": (
        LOWERS,
        0.0,
        "as pre_subsidy_care_expenses",
    ),
    "health_insurance_premiums": (
        LOWERS_SE,
        0.0,
        "the self-employed health insurance deduction (26 U.S.C. 162(l), not opened)",
    ),
    "health_insurance_premiums_without_medicare_part_b": (
        LOWERS_SE,
        0.0,
        "as health_insurance_premiums",
    ),
    "other_health_insurance_premiums": (LOWERS_SE, 0.0, "as health_insurance_premiums"),
    "casualty_loss": (
        LOWERS,
        0.0,
        "62(a)(1) or (a)(4) where the property lost served a trade, business or "
        "rental; the words do not say",
    ),
}
# Every other income field is open (a lump sum, (e)(1); a scholarship,
# (e)(2); counted under some instruments or in some cases; or part of another
# stated amount); every other amount that is not income is no deduction (62(a)
# does not list it: assets, rates, itemized and personal expenses, Roth
# contributions, gifts and car-loan interest, which a non-itemizer deducts from
# adjusted gross income, and the domestic production deduction, which 62(a)
# no longer lists).
for _name, (_treatment, _) in LAW_READING.items():
    if _name not in MEDICAID_READING:
        MEDICAID_READING[_name] = (
            (NOTHING, 0.0, "62(a) does not list it")
            if _treatment == NOT_INCOME
            else (MAGI_OPEN, 0.0, "counted in some cases or months only")
        )
# Whoever states one of these is self-employed for the premium deduction.
SELF_EMPLOYED = frozenset(
    {
        "self_employment_income",
        "self_employment_income_before_lsr",
        "sstb_self_employment_income",
        "sstb_self_employment_income_before_lsr",
        "farm_operations_income",
        "farm_income",
        "partnership_se_income",
        "partnership_self_employment_net_earnings",
    }
)


def _own(person: dict) -> dict:
    return {
        "employment_income": person.get("employment_income", 0.0),
        **(person.get("inputs") or {}),
    }


def medicaid_amounts(own: dict) -> tuple[float, float]:
    """The least and most MAGI-based income one person (or the group inputs)
    can have by MEDICAID_READING."""
    low = high = 0.0
    self_employed = any(_stated(own.get(name)) for name in SELF_EMPLOYED)
    for name, amount in own.items():
        if (
            isinstance(amount, bool)
            or not isinstance(amount, (int, float))
            or not amount
        ):
            continue
        if name == "age" or (
            name in PARTS and any(_stated(own.get(p)) for p in PARTS[name])
        ):
            continue
        assert name in MEDICAID_READING, f"the test has no Medicaid reading for {name}"
        treatment, share, _ = MEDICAID_READING[name]
        beside = name in BESIDE_PARENT and _stated(own.get(BESIDE_PARENT[name]))
        if treatment == MAGI and not beside:
            low += amount * share if amount > 0 else amount
            high += max(0.0, amount)
        elif treatment in (MAGI, MAGI_OPEN):
            low += min(0.0, amount)
            high += max(0.0, amount)
        elif treatment == LOWERS or (treatment == LOWERS_SE and self_employed):
            low -= max(0.0, amount)
    return low, high


def _flagged(person: dict, name: str) -> bool:
    return (person.get("inputs") or {}).get(name) is True


def head_and_spouse(data: dict) -> list[dict]:
    """The prompt's Head and Spouse: the members the household flags as the
    tax unit's head or spouse, adults or children, or its first adult where
    it flags no one. The draw lists anyone under 18 among the children, a
    head or spouse too, with the member's flags and its name "head" or
    "spouse"; the prompt heads the member "Head" or "Spouse" by that name and
    prints no list of children, so the words name its role. Where a child is
    flagged and no adult is, every adult is one other than the head and
    spouse."""
    flagged = [
        person
        for person in _people(data)
        if _flagged(person, "is_tax_unit_head")
        or _flagged(person, "is_tax_unit_spouse")
    ]
    return flagged or list(data.get("adults", []))[:1]


def listed_children(data: dict) -> list[dict]:
    """The members listed as children, but for a head or spouse among them."""
    parents = head_and_spouse(data)
    return [
        child
        for child in data.get("children", [])
        if not any(child is p for p in parents)
    ]


# A natural parent is at least this many years older than the child. Where
# every head and spouse is less, the stated ages rule out a parent among them.
NO_PARENT_GAP = 13
# A head or spouse under this age may be another listed adult's child.
YOUNG_CORE_AGE = 18


def medicaid_households(
    data: dict,
) -> list[tuple[list[dict], bool, list[dict], list[dict]]]:
    """Each reading of a school-age member's Medicaid household: the adults
    in it, whether the household's top is open (the member may be claimed by
    someone other than its parent), the heads or spouses the reading counts
    as children, and the listed children in it. This is the test's own
    reading of 42 CFR 435.603
    (evidence/d2727/sources/ecfr-42-cfr-435-603), not the rule's.

    The prompt puts every listed person in one tax unit, which the head
    files for, so the head claims each child.
    - The head or spouse is the child's parent. (f)(2): the child's
      household is the household of the taxpayer who claims it, and (f)(1)
      makes that the taxpayer and everyone the taxpayer expects to claim. So
      it holds the head, the spouse ((f)(4)) and every child, and an adult
      other than those two if the head claims that adult. The prompt's
      "Dependent" label says so, but the reading takes both ways.
    - The child is not the head's or spouse's child ((b): a child is a
      natural, adopted or step child): a grandchild, niece, nephew or
      sibling. (f)(2)(i) takes "individuals other than a spouse or child" of
      the taxpayer out of the taxpayer's household, and (f)(3)(iii) gives a
      child under the State's age (19, or 21 for a full-time student,
      (f)(3)(iv)) the child itself and, if they live with it, its parents and
      its siblings under that age. The head and spouse are not in it. An
      adult other than those two is in it as the child's parent or as such a
      sibling, and out of it otherwise; the facts do not say which, so every
      subset of those adults is a reading. The facts do not say which listed
      children are siblings either, so every subset of the listed children
      is a reading too: a smaller household, where a loss weighs more. The
      head claims the child without being its parent, so the top is open
      ((d)(3), in medicaid_range).

    Which reading holds turns on whose child "Child N" is. The prompt labels
    the people Head, Spouse, Dependent N and Child N within one tax and
    benefit unit, and the draw gives the label "Child N" to every member
    under 18 who is neither the head nor the spouse, by age alone
    (policybench/scenarios.py, _person_role_label). The words read "Child N"
    as a child of the head or spouse, and take the second reading too in
    three cases: where the household also lists another adult, who may be
    the child's parent; where some listed child has every head and spouse
    less than NO_PARENT_GAP years older, since the stated ages then rule out
    a natural parent among them; and where the words say a listed child is
    not related to the head or spouse ("is related to head or spouse: no"
    under the child), so it is neither's child ((b)) and (f)(2)(i) applies.
    Said of another adult, the words move that adult's own household, not a
    child's. Said of the head or spouse, they may say the two are no couple,
    which would leave a child's household with one of them; this function
    does not take that reading, and the rule stops on such a household where
    someone is aged 5 to 17 (round 4, call 47), so no cell of one is checked.
    Where the household lists only a head, a
    spouse and children with a parent's ages, the words set the second
    reading aside (round 4, the lead's call 2).

    A head or spouse under 18 beside another adult, with no other child
    listed, is itself the household's school-age member, and three passages
    reach its household: (d)(2)(ii) takes the income of a tax dependent who
    need not file out of the taxpayer's household income while counting the
    dependent in the household; (d)(2)(i) takes out the income of a member
    under the State's age who lives with a parent and need not file, and a
    listed adult may be that parent (a looser reading reaches any age); and
    the demonstrations certify a child who lives with a child on Medicaid
    (Manual p. 37). The facts settle no filing test, so the words take
    each: each head or spouse under 18 counts as the reading's child (one
    more member; its income only as a loss), with any subset of the other
    adults, and either without an adult head or spouse and the top open, or,
    for (d)(2)(i), in the head's household beside the adult head or spouse.

    The Head and Spouse are head_and_spouse's, wherever the household lists
    them: a head or spouse under 18, whom the draw lists among the children,
    is the Head or Spouse here and not a listed child."""
    adults = list(data.get("adults", []))
    children = listed_children(data)
    parents = head_and_spouse(data)
    others = [a for a in adults if not any(a is p for p in parents)]
    no_parent_by_age = any(
        all(int(p["age"]) - int(child["age"]) < NO_PARENT_GAP for p in parents)
        for child in children
    )
    not_theirs = any(
        (child.get("inputs") or {}).get("is_related_to_head_or_spouse") is False
        for child in children
    )
    second = bool(children) and (bool(others) or no_parent_by_age or not_theirs)
    young = [p for p in parents if int(p["age"]) < YOUNG_CORE_AGE]
    grown = [p for p in parents if int(p["age"]) >= YOUNG_CORE_AGE]
    young_alone = bool(young) and bool(others) and not children
    siblings = [
        list(listed)
        for count in range(1, len(children) + 1)
        for listed in itertools.combinations(children, count)
    ]
    readings = []
    for count in range(len(others) + 1):
        for chosen in itertools.combinations(others, count):
            readings.append(([*parents, *chosen], False, [], children))
            if second:
                for listed in siblings:
                    readings.append((list(chosen), True, [], listed))
            if young_alone:
                readings.append((list(chosen), True, young, []))
                readings.append(([*grown, *chosen], False, young, []))
    return readings


def medicaid_range(data: dict, value: dict) -> tuple[float, float]:
    """The lowest and highest ratio of Medicaid household income to the
    poverty guideline over the readings of the child's household
    (medicaid_households): the lowest on the 2026 guideline less five points,
    every pregnant member adding one and each child adding only a loss; the
    highest on the 2025 guideline, with each child's income (a child expected
    to file).

    The lowest leaves a child's income out in every reading. (d)(2)(i) leaves
    it out where the child is in a parent's household and need not file;
    where no parent is in the household, leaving it out can only lower the
    lowest. A head or spouse a reading counts as a child is one such child.

    The highest has no bound in two cases. The engine computes unemployment
    compensation from stated weeks (paid in some weeks, at a monthly rate the
    year's total does not show). Or a reading has the child claimed by
    someone other than its parent: (d)(3) lets a State add "actually
    available cash support" from the person who claims such a child, and the
    facts state no amount."""
    if not head_and_spouse(data):
        return math.inf, math.inf
    base_low, base_high = medicaid_amounts(_with_members_stated(data, _groups(data)))
    lowest, highest = math.inf, -math.inf
    for members, open_top, as_children, children in medicaid_households(data):
        amounts = [medicaid_amounts(_own(person)) for person in members]
        child_amounts = [
            medicaid_amounts(_own(person)) for person in [*children, *as_children]
        ]
        size = len(members) + len(children) + len(as_children)
        extra = sum(
            _flagged(person, "is_pregnant")
            for person in [*members, *children, *as_children]
        )
        low = (
            base_low
            + sum(a for a, _ in amounts)
            + sum(min(0.0, a) for a, _ in child_amounts)
        )
        high = base_high + sum(b for _, b in amounts) + sum(b for _, b in child_amounts)
        lowest = min(
            lowest, low / guideline(2026, data["state"], size + extra) - DCM_POINTS
        )
        highest = max(
            highest,
            math.inf if open_top else high / guideline(2025, data["state"], size),
        )
    stated_ui = sum(
        float(_own(p).get("unemployment_compensation", 0.0) or 0.0)
        for p in _people(data)
    )
    if value["total_unemployment_compensation"] - stated_ui > 0.005:
        highest = math.inf
    return lowest, highest


def dcm_statuses(low: float, high: float) -> list:
    """Medicaid's certification in the readings: none (a state outside the
    demonstrations, or a child not on Medicaid), free, or reduced price."""
    out = [None]
    if low <= DCM_FREE:
        out.append(FREE)
    if low <= DCM_REDUCED and high > DCM_FREE:
        out.append(REDUCED)
    return out


def meals_by_the_words(
    income: float, g: float, option: dict, dcm=None, limit_reads_certificate=False
):
    """Breakfast and lunch under the definition's routes: federal free meals
    (130%), federal reduced price (185%), either by income or by Medicaid's
    certification, a state's higher free limit (for both meals or
    breakfast), universal meals or breakfast, and coverage of the reduced
    price for both meals or one.

    The definition counts a state program that "makes meals free up to an
    income limit above the federal one". For a child whom Medicaid certifies
    at the reduced price while the household's income is above 185%, the
    words do not say which income that limit reads: the household's, or the
    certification's (at or under 185%, so under any higher limit).
    limit_reads_certificate gives the second reading."""
    if income <= FEDERAL_FREE * g:
        federal = FREE
    elif income <= FEDERAL_REDUCED * g:
        federal = REDUCED
    else:
        federal = PAID
    certified_reduced = dcm == REDUCED and federal == PAID
    if dcm == FREE:
        federal = FREE
    elif certified_reduced:
        federal = REDUCED
    counted = (
        FEDERAL_REDUCED * g if certified_reduced and limit_reads_certificate else income
    )
    higher = option["free_limit"] > 0 and counted <= option["free_limit"] * g
    higher_breakfast = (
        option["free_limit_breakfast"] > 0
        and counted <= option["free_limit_breakfast"] * g
    )
    common = federal == FREE or higher or option["universal_meals"]
    breakfast_free = (
        common
        or higher_breakfast
        or option["universal_breakfast"]
        or (federal == REDUCED and (option["copay_both"] or option["copay_breakfast"]))
    )
    lunch_free = common or (
        federal == REDUCED and (option["copay_both"] or option["copay_lunch"])
    )
    return (
        FREE if breakfast_free else federal,
        FREE if lunch_free else federal,
    )


@dataclass(frozen=True)
class Case:
    """What the words read: the state and size; whether a child aged 5 to 17
    has a status of their own other than foster care (runaway, migrant), has
    only a foster-care status, or has none; categorical eligibility for the
    whole family (SNAP, TANF, FDPIR, homelessness); the range of the income
    the law counts; the range of the Medicaid ratio (none by default); and
    whether every member aged 5 to 17 is the Head or Spouse
    (only_head_or_spouse_at_school)."""

    state: str
    size: int
    status: bool
    foster: bool
    plain: bool
    categorical: bool
    low: float
    high: float
    medicaid_low: float = math.inf
    medicaid_high: float = math.inf
    head_or_spouse_only: bool = False


def by_the_words(
    output: str,
    case: Case,
    periods=("january_to_june", "july_to_december"),
    complete: bool = False,
    unrecorded: bool = False,
):
    if not (case.status or case.foster or case.plain):
        return {0}
    # The definitions ask whether "the household's children" get the meals,
    # then say to treat everyone aged 5 to 17 as attending a public K-12
    # school. Where everyone that age is the Head or Spouse, a reader may
    # find no child in the household and answer 0, or answer for that member
    # by the age sentence: the words give both.
    no_child = {0} if case.head_or_spouse_only else set()
    if case.categorical:
        return {int(output == FREE_OUTPUT)} | no_child
    answers = set(no_child)
    # A foster child now is categorically eligible; a former one is not.
    foster_readings = (True, False) if case.foster else (True,)
    for period in periods:
        july = period == "july_to_december"
        g = guideline(2026 if july else 2025, case.state, case.size)
        for option in law_options(case.state, july, complete, unrecorded):
            cuts = {FEDERAL_FREE * g, FEDERAL_REDUCED * g} | {
                option[kind] * g for kind in LIMIT_KINDS if option[kind]
            }
            incomes = {case.low, case.high} - {math.inf}
            if case.high == math.inf:
                incomes.add(max(cuts) + 1)
            for cut in cuts:
                if case.low <= cut <= case.high:
                    incomes.add(cut)
                if case.low <= cut < case.high:
                    incomes.add(min(cut + 0.01, case.high))
            for income in incomes:
                for dcm in dcm_statuses(case.medicaid_low, case.medicaid_high):
                    # Which income a state's higher limit reads for a child
                    # certified at the reduced price: both ways.
                    for by_certificate in (False, True) if dcm == REDUCED else (False,):
                        meals = meals_by_the_words(
                            income, g, option, dcm, by_certificate
                        )
                        for foster_now in foster_readings:
                            categorical = case.status or (case.foster and foster_now)
                            by_income = case.plain or (case.foster and not foster_now)
                            if output == FREE_OUTPUT:
                                answers.add(
                                    int(categorical or (by_income and FREE in meals))
                                )
                            else:
                                answers.add(int(by_income and REDUCED in meals))
    return answers


# The engine --------------------------------------------------------------------

ENGINE_VARIABLES = (
    "free_school_meals",
    "reduced_price_school_meals",
    "school_meal_countable_income",
    "head_start_gross_income",
    "snap",
    *COMPUTED_INCOME,
)
GROUPS = ("marital_units", "tax_units", "spm_units", "families", "households")


@lru_cache(maxsize=1)
def reference_system():
    return hs.reference_system()


@lru_cache(maxsize=1)
def parameters():
    return rule.load_parameters()


@lru_cache(maxsize=3)
def rule_parameters(mode: str):
    """The rule's parameters: as they stand, with every state record read as
    complete, or ("unrecorded") with every record read as not complete."""
    p = parameters()
    if mode == "real":
        return p
    return dataclasses.replace(
        p,
        records={
            state: dataclasses.replace(record, complete=mode == "complete")
            for state, record in p.records.items()
        },
    )


def _formula_inputs(situation: dict) -> frozenset:
    """The variables with a formula (or adds or subtracts) that a situation
    states, with their periods. policyengine-core makes a variable stated for
    any entity an input for that entity's whole population, with the default
    value elsewhere (simulation_builder.py add_variable_value and
    finalize_variables_init), so a household that states such a variable
    would replace the formula of every household batched with it. A pure
    input left unstated takes its default anyway."""
    variables = reference_system().variables
    stated = set()
    for plural in ("people", *GROUPS):
        for data in situation[plural].values():
            for name, value in data.items():
                if name == "members":
                    continue
                variable = variables.get(name)
                if variable is None or not variable.is_input_variable():
                    periods = tuple(sorted(value)) if isinstance(value, dict) else ()
                    stated.add((name, periods))
    return frozenset(stated)


def simulate(scenarios, variables=ENGINE_VARIABLES) -> list[dict[str, float]]:
    """Each household's variables, summed over its entities. Households that
    state the same formula variables share one simulation, each under its
    own prefix, so each gets what its own simulation gives."""
    situations = [hs.situation_for(scenario) for scenario in scenarios]
    batches: dict[frozenset, list[int]] = {}
    for index, situation in enumerate(situations):
        batches.setdefault(_formula_inputs(situation), []).append(index)
    out: list = [None] * len(scenarios)
    for indices in batches.values():
        values = _simulate_batch([situations[i] for i in indices], variables)
        for index, value in zip(indices, values):
            out[index] = value
    return out


def _simulate_batch(situations, variables) -> list[dict[str, float]]:
    from policyengine_us import Simulation

    merged = {"people": {}, **{group: {} for group in GROUPS}}
    for index, situation in enumerate(situations):
        prefix = f"s{index}_"
        for name, data in situation["people"].items():
            merged["people"][prefix + name] = data
        for group in GROUPS:
            for key, data in situation[group].items():
                merged[group][prefix + key] = {
                    **data,
                    "members": [prefix + member for member in data["members"]],
                }
    simulation = Simulation(tax_benefit_system=reference_system(), situation=merged)
    out = [dict.fromkeys(variables, 0.0) for _ in situations]
    for variable in variables:
        values = simulation.calculate(variable, hs.YEAR)
        entity = reference_system().variables[variable].entity.key
        ids = simulation.populations[entity].ids
        assert len(ids) == len(values), variable
        for entity_id, value in zip(ids, values):
            index = int(str(entity_id).split("_", 1)[0][1:])
            out[index][variable] += float(value)
    return out


def reference_value(scenario, output: str) -> int:
    """The output by the ground-truth path household_set uses."""
    from policyengine_us import Simulation

    from policybench.ground_truth import _extract_person_value, _pe_variable_for_output

    simulation = Simulation(
        tax_benefit_system=reference_system(), situation=hs.situation_for(scenario)
    )
    result = simulation.calculate(_pe_variable_for_output(output, "us"), hs.YEAR)
    value = float(_extract_person_value(result, scenario, output))
    assert value in (0.0, 1.0)
    return int(value)


def engine_answers(values: dict) -> dict[str, int]:
    return {
        FREE_OUTPUT: int(values["free_school_meals"] > 0),
        REDUCED_OUTPUT: int(values["reduced_price_school_meals"] > 0),
    }


# Households and the check ------------------------------------------------------


def _people(data: dict) -> list[dict]:
    return list(data.get("adults", [])) + list(data.get("children", []))


def _groups(data: dict) -> dict:
    merged = {}
    for entity in ("tax_unit_inputs", "spm_unit_inputs", "household_inputs"):
        merged.update(data.get(entity) or {})
    return merged


def stated_categorical(data: dict) -> bool:
    groups = _groups(data)
    return (
        groups.get("receives_snap") is True
        or groups.get("receives_tanf") is True
        or groups.get("is_homeless") is True
        or bool(groups.get("fdpir"))
    )


def school_age_flags(data: dict) -> tuple[bool, bool, bool]:
    """(a status other than foster care, foster care only, no status) among
    those aged 5 to 17."""
    status = foster = plain = False
    for person in _people(data):
        if 5 <= int(person["age"]) <= 17:
            inputs = person.get("inputs") or {}
            other = any(inputs.get(f) is True for f in STATUS_FLAGS[1:])
            status |= other
            foster |= not other and inputs.get("was_in_foster_care") is True
            plain |= not other and inputs.get("was_in_foster_care") is not True
    return status, foster, plain


def only_head_or_spouse_at_school(data: dict) -> bool:
    """Whether someone is aged 5 to 17 and everyone that age is the prompt's
    Head or Spouse (head_and_spouse), so the household lists no child of
    school age."""
    parents = head_and_spouse(data)
    at_school = [p for p in _people(data) if 5 <= int(p["age"]) <= 17]
    return bool(at_school) and all(
        any(person is parent for parent in parents) for person in at_school
    )


def stated_unemployment_compensation(data: dict) -> float:
    """The unemployment compensation the household states. The engine's
    total_unemployment_compensation returns a stated amount in place of a
    modeled one, so it is a stated fact, not a computed benefit."""
    return sum(
        float((person.get("inputs") or {}).get("unemployment_compensation", 0.0) or 0.0)
        for person in _people(data)
    )


def stated_excluded_income(data: dict) -> float:
    """The stated amounts the law excludes: energy assistance (Manual p. 32)."""
    stated = [_groups(data)] + [person.get("inputs") or {} for person in _people(data)]
    return sum(
        max(0.0, float(amount))
        for inputs in stated
        for name, amount in inputs.items()
        if LAW_READING.get(name, (None,))[0] == EXCLUDED
        and not isinstance(amount, bool)
    )


def income_ranges(data: dict, value: dict, law_range: tuple[float, float]) -> dict:
    """The test's own income ranges for the income triggers: the law's
    (law_income_range), the engine's school-meal income and the engine's Head
    Start income. The rule cannot compute SSI, TANF or unemployment
    compensation, so where the engine pays any, each engine range runs from
    the income without them to no bound; where SSI is possible (the law's
    range has no bound), the engine's has none either. Unemployment
    compensation the household states is not computed: the engine returns
    it, and the rule counts it as stated."""
    low, high = law_range
    computed = (
        value["ssi"]
        + value["tanf"]
        + value["total_unemployment_compensation"]
        - stated_unemployment_compensation(data)
    )
    # Half a cent of room: the engine's amounts are float32.
    unbounded = computed > 0.005 or high == math.inf

    def spread(amount):
        return (amount - computed, math.inf if unbounded else amount)

    return {
        "law": (low, high),
        "engine": spread(value["school_meal_countable_income"]),
        "head_start": spread(value["head_start_gross_income"]),
    }


def clause_conditions(
    data: dict,
    facts: rule.Facts,
    medicaid_low: float = math.inf,
    unrecorded: bool = False,
    incomes: dict | None = None,
) -> dict[str, bool]:
    """Whether each clause's trigger is in the household: read from the stated
    facts (state, ages, fields), the state records, the test's own list of
    conditioned programs, the test's own Medicaid ratio and, for the income
    clauses, the test's own income ranges (income_ranges: the law's income
    and the engine's), which check_households passes in. A caller without the
    engine's values passes none, and the income clauses then read the range
    the rule takes (its counted income, the SSI cap, left-out, open and loss
    amounts). unrecorded reads every record as not complete."""
    p = parameters()
    state = data["state"]
    size = len(_people(data))
    ages = [int(person["age"]) for person in _people(data)]
    persons = [
        {
            "employment_income": person.get("employment_income", 0.0),
            **(person.get("inputs") or {}),
        }
        for person in _people(data)
    ]
    # Who may be the household's child, as law_income_range reads it: anyone
    # but the Head and Spouse, wherever the household lists them (anyone
    # under 18 is read by age below).
    parents = head_and_spouse(data)
    may_be_child = [not any(person is a for a in parents) for person in _people(data)]
    if incomes is None:
        cap = facts.ssi_people * 12 * p.ssi_individual_monthly
        open_low = getattr(facts, "open_low", 0.0)
        open_high = getattr(facts, "open_high", 0.0)
        law_low = facts.counted + min(0.0, facts.left_out_low) + open_low
        law_high = (
            math.inf
            if (facts.modeled_ui or facts.ssi_people)
            else facts.counted
            + cap
            + facts.left_out_high
            + open_high
            - facts.counted_losses
        )
        engine_low = facts.counted
        engine_high = math.inf if facts.modeled_ui else facts.counted + cap
        head_start_low = head_start_high = facts.head_start_income
    else:
        law_low, law_high = incomes["law"]
        engine_low, engine_high = incomes["engine"]
        head_start_low, head_start_high = incomes["head_start"]
    shares = {FEDERAL_FREE, FEDERAL_REDUCED}
    for july in (False, True):
        for option in law_options(state, july, True):
            shares |= {option[kind] for kind in LIMIT_KINDS}
    engine = p.programs(state, rule.JANUARY)
    shares |= {engine.free_limit, engine.free_limit_breakfast}
    shares.discard(0.0)

    def meets(low, high, a, b):  # [low, high] meets (a, b]
        return high > a and low <= b

    g25, g26 = guideline(2025, state, size), guideline(2026, state, size)
    # The law's income, or the engine's where the law may count it too (a
    # loss the law reads as zero leaves the engine's income below the law's).
    band_low, band_high = min(law_low, engine_low), max(law_high, engine_high)
    if incomes is not None:
        # The law and the engine both leave energy assistance out, so neither
        # range holds it. The rule's F2 counts it anywhere from zero to the
        # stated amount (a margin), so the rule's range reaches up by that
        # amount, and the band does too.
        band_high += stated_excluded_income(data)
    gap = any(meets(band_low - 1, band_high + 1, s * g25, s * g26) for s in shares)
    engine_limits = [
        s * g26
        for s in (
            FEDERAL_FREE,
            FEDERAL_REDUCED,
            engine.free_limit,
            engine.free_limit_breakfast,
        )
        if s
    ]
    head_start_limits = [p.head_start_statutory * g26, p.head_start_discretionary * g26]
    youngest, oldest = p.head_start_ages
    # N5 is the engine's float32 comparison, so it reads the engine's income.
    near = any(
        meets(engine_low - 1, engine_high + 1, limit - 1, limit)
        or abs(engine_low - limit) <= 1
        for limit in engine_limits
    ) or (
        any(youngest <= age < oldest for age in ages)
        and any(
            meets(head_start_low - 1, head_start_high + 1, limit - 1, limit)
            or abs(head_start_low - limit) <= 1
            for limit in head_start_limits
        )
    )
    open_stated = any(
        name in LAW_READING
        and not isinstance(value, bool)
        and value
        and (
            LAW_READING[name][0] in (OPEN, EXCLUDED)
            or (name in EARNINGS and (person_age < 18 or child))
        )
        for person, person_age, child in zip(persons, ages, may_be_child)
        for name, value in person.items()
    )
    conditions = {
        "guideline-year": gap,
        "program-date": state in JULY_STATES,
        "UNRECORDED": unrecorded or not JURISDICTIONS[state]["complete"],
        "F2": bool(facts.left_out_fields) or facts.ssi_people > 0,
        "U1": open_stated,
        "DCM": medicaid_low <= DCM_REDUCED,
        "LOSS": any(
            name in rule.COUNTED
            and isinstance(value, (int, float))
            and not isinstance(value, bool)
            and value < 0
            for person in persons
            for name, value in person.items()
        ),
        "F1": any(3 <= age < 6 for age in ages),
        "F1-status": any(
            person.get(flag) is True for person in persons for flag in STATUS_FLAGS
        ),
        "FOSTER": any(
            5 <= age <= 17 and person.get("was_in_foster_care") is True
            for person, age in zip(persons, ages)
        ),
        "CHILDREN": only_head_or_spouse_at_school(data),
        "N5": near,
    }
    # A program's clause: the program is one of this state's and reads both
    # ways (the engine does not model it, or a school gets it only on a
    # condition). test_every_record_is_well_formed holds every program's
    # periods to the two school years of 2026.
    for program in JURISDICTIONS[state]["programs"]:
        conditions[program["id"]] = (
            program["engine"] is None
            or program["participation"] == "condition"
            or program["id"] in LAW_CONDITIONS
        )
    return conditions


@dataclass
class Checked:
    scenario_id: str
    output: str
    engine: int
    words: set
    causes: list
    categorical: bool


def check_households(dicts, values, law_ranges, mode: str):
    """For each household and output: the engine's answer, the words' answers
    and the rule's clauses, in one mode. Returns the checked cells and every
    problem: a cell the rule keeps whose words have another answer, or a
    clause the rule names whose trigger the household lacks."""
    p = rule_parameters(mode)
    complete = mode == "complete"
    unrecorded = mode == "unrecorded"
    checked, problems = [], []
    for data, value, (low, high) in zip(dicts, values, law_ranges):
        facts = rule.facts_from_scenario(data, p)
        status, foster, plain = school_age_flags(data)
        categorical = stated_categorical(data) or value["snap"] > 0 or value["tanf"] > 0
        medicaid_low, medicaid_high = medicaid_range(data, value)
        case = Case(
            data["state"],
            len(_people(data)),
            status,
            foster,
            plain,
            categorical,
            low,
            high,
            medicaid_low,
            medicaid_high,
            only_head_or_spouse_at_school(data),
        )
        engine = engine_answers(value)
        conditions = clause_conditions(
            data,
            facts,
            medicaid_low,
            unrecorded,
            income_ranges(data, value, (low, high)),
        )
        for output in OUTPUTS:
            found = rule.causes(facts, p, output)
            words = by_the_words(output, case, complete=complete, unrecorded=unrecorded)
            if not found and words != {engine[output]}:
                problems.append(
                    ("kept", data["id"], output, engine[output], sorted(words))
                )
            for subset in found:
                missing = [name for name in subset if not conditions.get(name, False)]
                if missing:
                    problems.append(("clause", data["id"], output, subset, missing))
            checked.append(
                Checked(
                    str(data["id"]), output, engine[output], words, found, categorical
                )
            )
    return checked, problems


def assert_no_problems(problems, label: str) -> None:
    """Every problem at once, counted by state and kind, so one run names them all."""
    if problems:
        by = collections.Counter(
            (kind, str(sid).rsplit("_", 1)[0], output[:4])
            for kind, sid, output, *_ in problems
        )
        raise AssertionError(
            f"{label}: {len(problems)} problems; by (kind, household, output): "
            f"{dict(sorted(by.items())[:60])}; first: {problems[:20]}"
        )


def report(name: str, payload) -> None:
    folder = os.environ.get("POLICYBENCH_FREE_MEAL_REPORT")
    if folder:
        path = Path(folder) / f"{name}.json"
        path.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n")


def summarize(checked: list[Checked]) -> dict:
    out = {}
    for output in OUTPUTS:
        rows = [c for c in checked if c.output == output]
        excluded = [c for c in rows if c.causes]
        names = sorted({name for c in excluded for s in c.causes for name in s})
        out[output] = {
            "cells": len(rows),
            "excluded": len(excluded),
            # The words agree because the engine makes the household
            # categorical (SNAP or TANF), which the rule does not read...
            "excluded_engine_categorical": sum(1 for c in excluded if c.categorical),
            # ...or because no reading parts from the engine here.
            "excluded_readings_agree": sum(
                1 for c in excluded if not c.categorical and c.words == {c.engine}
            ),
            "by_clause": {
                name: sum(1 for c in excluded if any(name in s for s in c.causes))
                for name in names
            },
        }
    return out


# (a) ----------------------------------------------------------------------------


def _parameters_at(instant: str):
    return reference_system().parameters(instant).gov.usda.school_meals


def _states_on(node) -> set[str]:
    return {state for state in STATES if bool(node[state])}


def _limits_on(node) -> dict[str, float]:
    return {state: float(node[state]) for state in STATES if float(node[state]) > 0}


def test_every_record_is_well_formed():
    assert sorted(JURISDICTIONS) == sorted(STATES)
    ids = []
    for state, record in JURISDICTIONS.items():
        assert isinstance(record["complete"], bool), state
        assert record["source"].strip(), state
        # A record is complete only on a verified verdict of the survey.
        verdict = record["verdict"]
        assert verdict["basis"] in rule.VERDICT_BASES and verdict["source"].strip(), (
            state
        )
        assert record["complete"] == (verdict["basis"] in rule.COMPLETE_BASES), state
        for item in record["no_clause"]:
            assert item["class"] in rule.NO_CLAUSE_CLASSES, (state, item)
            assert item["reason"].strip(), (state, item)
        for p in record["programs"]:
            assert p["verdict"].strip(), (state, p)
            ids.append(p["id"])
            assert p["kind"] in KINDS + LIMIT_KINDS, (state, p)
            assert (p["share"] is not None) == (p["kind"] in LIMIT_KINDS), (state, p)
            assert p["citation"].strip() and p["name"].strip(), (state, p)
            assert p["cited"] in ("opened", "engine-cited"), (state, p)
            assert p["participation"] in PARTICIPATION, (state, p)
            assert bool(p["condition"]) == (p["participation"] == "condition"), (
                state,
                p,
            )
            assert p["periods"] and set(p["periods"]) <= set(SCHOOL_YEAR.values()), (
                state,
                p,
            )
            assert p["engine"] in (None, ENGINE_NAMES[p["kind"]]), (state, p)
            if p["engine"] is None:
                assert p["engine_note"], (state, p)
    assert len(ids) == len(set(ids)), "program ids repeat"


def test_the_records_mark_each_law_condition():
    """Each program the test reads both ways on its own reading of the law is
    one the records mark "condition", so the rule reads it both ways too; and
    each modeled program the records mark "condition" is on the test's list."""
    for pid, (state, words) in LAW_CONDITIONS.items():
        (program,) = [p for p in JURISDICTIONS[state]["programs"] if p["id"] == pid]
        assert program["participation"] == "condition", (state, pid, words)
    marked = {
        p["id"]
        for record in JURISDICTIONS.values()
        for p in record["programs"]
        if p["participation"] == "condition" and p["engine"] is not None
    }
    assert marked <= set(LAW_CONDITIONS), marked - set(LAW_CONDITIONS)


@pytest.mark.parametrize("instant,july", [("2026-01-01", False), ("2026-07-01", True)])
def test_the_records_programs_the_engine_models_are_its_parameters(instant, july):
    meals = _parameters_at(instant)
    for kind, name in ENGINE_NAMES.items():
        modeled = [
            (state, p)
            for state in STATES
            for p in programs_in(state, july)
            if p["kind"] == kind and p["engine"] is not None
        ]
        left_out = {
            state
            for state in STATES
            for p in programs_in(state, july)
            if p["kind"] == kind and p["engine"] is None
        }
        node = getattr(meals, name)
        if kind in LIMIT_KINDS:
            assert _limits_on(node) == pytest.approx(
                {state: p["share"] for state, p in modeled}
            ), (instant, kind)
            engine = set(_limits_on(node))
        else:
            engine = _states_on(node)
            assert engine == {state for state, _ in modeled}, (instant, kind)
        assert not engine & left_out, (instant, kind)
    assert float(meals.income.limit.FREE) == pytest.approx(FEDERAL_FREE)
    assert float(meals.income.limit.REDUCED) == pytest.approx(FEDERAL_REDUCED)


def test_the_source_comments_recorded_sets_are_the_engines_for_2026():
    meals = _parameters_at("2026-01-01")
    for name, states in pilot.FREE_MEAL_STATES_2026.items():
        assert _states_on(getattr(meals, name)) == set(states), name
    for name, limits in pilot.FREE_MEAL_INCOME_LIMITS_2026.items():
        assert _limits_on(getattr(meals, name)) == pytest.approx(limits), name


def test_no_other_state_parameter_feeds_the_school_meal_tiers():
    meals = _parameters_at("2026-01-01")
    found = {name for name in meals._children if name.startswith("state_")}
    assert found == set(ENGINE_NAMES.values())
    assert set(rule.STATE_PARAMETERS) == found


def test_the_guidelines_are_the_engines():
    for year, groups in GUIDELINES.items():
        fpg = reference_system().parameters(f"{year}-01-01").gov.hhs.fpg
        for group, (first, extra) in groups.items():
            assert float(fpg.first_person[group]) == first, (year, group)
            assert float(fpg.additional_person[group]) == extra, (year, group)
    p = parameters()
    for year in (2025, 2026):
        for state in ("AL", "AK", "HI"):
            assert p.guideline(year, state, 3) == guideline(year, state, 3)


def test_every_field_the_rule_classes_has_a_law_reading():
    fields = set(rule.COUNTED) | rule.LEFT_OUT | set(rule.COMPONENTS) | rule.NOT_INCOME
    assert not fields - set(LAW_READING), sorted(fields - set(LAW_READING))
    for name, (treatment, citation) in LAW_READING.items():
        assert treatment in (COUNTED, OPEN, EXCLUDED, NOT_INCOME), name
        assert citation.strip(), name


def test_every_field_has_a_medicaid_reading_and_the_rule_classes_it_the_same():
    """Differential: the rule's Medicaid field sets (DCM_COUNTED,
    DCM_NOT_COUNTED, DCM_NOT_DEDUCTIONS, DCM_SELF_EMPLOYED_ONLY,
    SELF_EMPLOYMENT_FIELDS) against this module's MEDICAID_READING, written
    from the law's text."""
    assert set(LAW_READING) <= set(MEDICAID_READING)
    amounts = set(rule.COUNTED) | rule.LEFT_OUT | set(rule.COMPONENTS) | rule.NOT_INCOME
    differences = []
    for name, (treatment, share, citation) in MEDICAID_READING.items():
        assert citation.strip(), name
        expected = {
            "counted share": rule.DCM_COUNTED.get(name),
            "never": name in rule.DCM_NOT_COUNTED,
            "lowers": name in rule.NOT_INCOME
            and name not in rule.DCM_NOT_DEDUCTIONS
            and name not in rule.DCM_SELF_EMPLOYED_ONLY,
            "lowers if self-employed": name in rule.DCM_SELF_EMPLOYED_ONLY,
            # The rule reads fdpir as a categorical route, not an amount.
            "nothing": name in rule.DCM_NOT_DEDUCTIONS or name not in amounts,
        }
        mine = {
            "counted share": share if treatment == MAGI else None,
            "never": treatment == MAGI_NEVER,
            "lowers": treatment == LOWERS,
            "lowers if self-employed": treatment == LOWERS_SE,
            "nothing": treatment == NOTHING,
        }
        if mine != expected:
            differences.append((name, treatment, expected))
    assert not differences, differences
    assert SELF_EMPLOYED == rule.SELF_EMPLOYMENT_FIELDS


# (b) ----------------------------------------------------------------------------

SHARES = (1.00, 1.30, 1.60, 1.85, 2.00, 2.24, 2.25, 2.50, 3.00, 3.50)
# Each kind of household: the ages of its listed children (oldest first, as
# the draw numbers them), how its income splits (a field on the head, or
# "member.field" on another member), and inputs stated on the first listed
# child.
KINDS_OF_HOUSEHOLD = {
    "wages": ((10,), {"employment_income": 1.0}, {}),
    "preschool": ((10, 4), {"employment_income": 0.6, "rental_income": 0.4}, {}),
    "support": ((10,), {"employment_income": 0.5, "child_support_received": 0.5}, {}),
    "alimony": ((10,), {"employment_income": 0.7, "alimony_income": 0.3}, {}),
    # A Dependent aged 18 beside a child: the draw lists a member of 18 among
    # the adults, never the children.
    "older": ((10,), {"employment_income": 1.0}, {}),
    "eduaid": ((10,), {"employment_income": 0.8, "educational_assistance": 0.2}, {}),
    "foster": ((12, 10), {"employment_income": 1.0}, {"was_in_foster_care": True}),
    # An adult other than the head and spouse, with no income, beside the
    # child: the child may be that adult's, with a Medicaid household that
    # leaves the head out (medicaid_households).
    "dependent": ((10,), {"employment_income": 1.0}, {}),
    "dependent_couple": ((10,), {"employment_income": 1.0}, {}),
    # A spouse aged 17, whom the draw lists among the children, beside a
    # child of 10, with a head aged 40 who earns the income: the spouse is
    # the Spouse, and the head's age leaves a parent among them.
    "young_spouse": ((10,), {"employment_income": 1.0}, {}),
    # A head aged 17, listed among the children, with no income; a spouse
    # aged 30 who earns the income; and a child of 6: the head is the Head,
    # and the spouse's age leaves a parent among them. (A head under 18
    # beside a Dependent is check-6's household, an engine case below.)
    "young_head": ((6,), {"spouse.employment_income": 1.0}, {}),
}
# The members of a kind beside its listed children, each (name, age, flags),
# as the draw builds them (policybench/scenarios.py, _person_role_label and
# _build_people_from_household): the head, the spouse, then the others by
# age; both flags on every member, the children's too; and anyone under 18
# listed among the children, a head or spouse too. Every other kind has a
# head aged 40.
_HEAD = {"is_tax_unit_head": True, "is_tax_unit_spouse": False}
_SPOUSE = {"is_tax_unit_head": False, "is_tax_unit_spouse": True}
_DEPENDENT = {"is_tax_unit_head": False, "is_tax_unit_spouse": False}
MEMBERS_OF_HOUSEHOLD = {
    "older": (("head", 40, _HEAD), ("dependent1", 18, _DEPENDENT)),
    "dependent": (("head", 62, _HEAD), ("dependent1", 30, _DEPENDENT)),
    "dependent_couple": (
        ("head", 62, _HEAD),
        ("spouse", 60, _SPOUSE),
        ("dependent1", 30, _DEPENDENT),
    ),
    "young_spouse": (("head", 40, _HEAD), ("spouse", 17, _SPOUSE)),
    "young_head": (("head", 17, _HEAD), ("spouse", 30, _SPOUSE)),
}
ONE_HEAD = (("head", 40, _HEAD),)


def grid_household(kind: str, state: str, share: float) -> Scenario:
    ages, parts, child_inputs = KINDS_OF_HOUSEHOLD[kind]
    members = MEMBERS_OF_HOUSEHOLD.get(kind, ONE_HEAD)
    total = share * guideline(2026, state, len(members) + len(ages))
    placed = [
        (*(key.split(".", 1) if "." in key else ("head", key)), part)
        for key, part in parts.items()
    ]
    amounts = {(who, field): round(total * part, 2) for who, field, part in placed}
    # The first part takes the rounding remainder, so the parts add to the
    # total.
    first = tuple(placed[0][:2])
    amounts[first] = round(
        total - sum(v for key, v in amounts.items() if key != first), 2
    )
    people = []
    for name, age, flags in members:
        own = {field: v for (who, field), v in amounts.items() if who == name}
        wages = own.pop("employment_income", 0.0)
        people.append(Person(name, age, wages, {**flags, **own}))
    for i, age in enumerate(ages, start=1):
        inputs = {**_DEPENDENT, **(child_inputs if i == 1 else {})}
        people.append(Person(f"child{i}", age, 0.0, inputs))
    return Scenario(
        id=f"{kind}_{state}_{share:.2f}",
        state=state,
        filing_status=None,
        adults=[person for person in people if person.age >= 18],
        children=[person for person in people if person.age < 18],
    )


@lru_cache(maxsize=1)
def grid():
    scenarios = [
        grid_household(kind, state, share)
        for kind in KINDS_OF_HOUSEHOLD
        for state in STATES
        for share in SHARES
    ]
    return scenarios, simulate(scenarios)


@lru_cache(maxsize=3)
def grid_checked(mode: str):
    scenarios, values = grid()
    dicts = [scenario_to_dict(s) for s in scenarios]
    ranges = [law_income_range(d, v) for d, v in zip(dicts, values)]
    checked, problems = check_households(dicts, values, ranges, mode)
    return {c.scenario_id + "|" + c.output: c for c in checked}, problems


def test_the_engine_counts_the_grids_stated_income_but_alimony():
    scenarios, values = grid()
    for scenario, value in zip(scenarios, values):
        stated = sum(
            person.employment_income
            + sum(
                v
                for f, v in person.inputs.items()
                if not isinstance(v, bool) and f != "alimony_income"
            )
            for person in scenario.all_people
        )
        computed = sum(value[name] for name in COMPUTED_INCOME)
        assert value["school_meal_countable_income"] == pytest.approx(
            stated + computed, abs=0.02
        ), scenario.id


@pytest.mark.parametrize("mode", MODES)
def test_outside_the_rule_the_words_and_the_engine_agree_on_the_grid(mode):
    cells, problems = grid_checked(mode)
    checked = list(cells.values())
    assert len(checked) == 2 * len(STATES) * len(SHARES) * len(KINDS_OF_HOUSEHOLD)
    summary = summarize(checked)
    report("grid" if mode == "real" else "grid-complete", summary)
    assert_no_problems(problems, f"grid ({mode})")
    if mode == "complete":
        # With every record read as complete, the rule keeps most of the grid:
        # it is not a blanket exclusion.
        for output in OUTPUTS:
            assert summary[output]["excluded"] < summary[output]["cells"] / 2, summary


NAMED = {
    # (household, output): the rule's clause sets, every record read as
    # complete. Kansas has no state program, and its record is complete.
    ("wages_GA_1.60", FREE_OUTPUT): [("F3",)],
    ("wages_GA_1.60", REDUCED_OUTPUT): [("F3",)],
    # Virginia: the reduced-price funding a food authority may elect (F4) and
    # the breakfast payments a division may use to lower the price (S-VA).
    ("wages_VA_1.60", FREE_OUTPUT): [("F4",), ("S-VA",)],
    ("wages_VA_1.60", REDUCED_OUTPUT): [("F4",)],
    ("wages_VA_2.50", FREE_OUTPUT): [("S-VA",)],
    ("wages_VA_2.50", REDUCED_OUTPUT): [],
    ("wages_WA_2.50", FREE_OUTPUT): [("F6",)],
    ("wages_WA_2.50", REDUCED_OUTPUT): [],
    # Washington's breakfast payment is a budget's allowable use: without it
    # breakfast is at the reduced price, and without the lunch mandate too
    # (a district exempted for good cause) no meal is free.
    ("wages_WA_1.60", FREE_OUTPUT): [("WA-copay",)],
    ("wages_WA_1.60", REDUCED_OUTPUT): [("WA-copay",)],
    ("wages_MD_2.50", FREE_OUTPUT): [("U2",)],
    ("wages_MD_2.50", REDUCED_OUTPUT): [],
    ("wages_OR_3.50", FREE_OUTPUT): [("U3",)],
    ("wages_OR_2.50", FREE_OUTPUT): [],
    # The survey's programs the engine does not model: free breakfast at
    # some schools (AL, FL, TX), free meals at some schools (WV) or under an
    # agency directive (OK). Breakfast alone leaves lunch at the reduced
    # price, so only the free output moves.
    ("wages_AL_2.50", FREE_OUTPUT): [("S-AL",)],
    ("wages_AL_1.60", FREE_OUTPUT): [("S-AL",)],
    ("wages_AL_1.60", REDUCED_OUTPUT): [],
    ("wages_FL_2.50", FREE_OUTPUT): [("S-FL",)],
    ("wages_TX_2.50", FREE_OUTPUT): [("S-TX",)],
    ("wages_TX_1.60", FREE_OUTPUT): [],
    ("wages_WV_1.60", FREE_OUTPUT): [("S-WV",)],
    ("wages_WV_1.60", REDUCED_OUTPUT): [("S-WV",)],
    ("wages_OK_2.50", FREE_OUTPUT): [("S-OK",)],
    # Programs the engine models that a school gets only on a condition.
    # Utah's lunch payment (an LEA may ask parents to cover a shortfall):
    # without it no meal is free, and breakfast is at the reduced price
    # either way.
    ("wages_UT_1.60", FREE_OUTPUT): [("UT-copay-lunch",)],
    ("wages_UT_1.60", REDUCED_OUTPUT): [],
    # Michigan's free meals for all (a district at or above the Community
    # Eligibility Provision's minimum must elect that provision, which the
    # definitions' school does not operate): without them the federal limits
    # apply, so the free output moves above 130% of the guideline and the
    # reduced output from 130% to 185%.
    ("wages_MI_1.00", FREE_OUTPUT): [],
    ("wages_MI_1.60", FREE_OUTPUT): [("MI-meals",)],
    ("wages_MI_1.60", REDUCED_OUTPUT): [("MI-meals",)],
    ("wages_MI_2.50", FREE_OUTPUT): [("MI-meals",)],
    ("wages_MI_2.50", REDUCED_OUTPUT): [],
    # Minnesota's free meals for all (a school at or above the federal 62.5%
    # identified student percentage joins only through that provision):
    # without them the state still pays the reduced-price charge, so only
    # the free output moves, and only above 185%.
    ("wages_MN_1.60", FREE_OUTPUT): [],
    ("wages_MN_1.60", REDUCED_OUTPUT): [],
    ("wages_MN_2.50", FREE_OUTPUT): [("MN-meals",)],
    ("wages_MN_2.50", REDUCED_OUTPUT): [],
    # Colorado's free meals for all (a participating authority must take the
    # Community Eligibility Provision where the department finds the school
    # qualifies): without them the state still pays the reduced-price
    # charge, so only the free output moves, and only above 185%. Breakfast
    # After the Bell (S-CO) frees only breakfast, in the reading without
    # them, and names no cell of its own.
    ("wages_CO_1.60", FREE_OUTPUT): [],
    ("wages_CO_1.60", REDUCED_OUTPUT): [],
    ("wages_CO_2.50", FREE_OUTPUT): [("CO-meals",)],
    ("wages_CO_2.50", REDUCED_OUTPUT): [],
    # Rhode Island's coverage of the reduced price holds only "to the extent
    # that federal, state, and other funds are available": without it both
    # meals are at the reduced price, so both outputs move from 130% to 185%.
    ("wages_RI_1.60", FREE_OUTPUT): [("RI-copay",)],
    ("wages_RI_1.60", REDUCED_OUTPUT): [("RI-copay",)],
    ("wages_RI_2.50", FREE_OUTPUT): [],
    # New Hampshire's breakfast coverage, where the survey's researcher and
    # verifier disagree on whether a school may charge: without it no meal is
    # free, and lunch is at the reduced price either way.
    ("wages_NH_1.60", FREE_OUTPUT): [("NH-copay-breakfast",)],
    ("wages_NH_1.60", REDUCED_OUTPUT): [],
    ("wages_NH_2.50", FREE_OUTPUT): [],
    # Pennsylvania's free breakfast for all holds (no condition), so only the
    # rules the grid's other states share can name its cells.
    ("wages_PA_1.60", FREE_OUTPUT): [],
    ("wages_PA_2.50", FREE_OUTPUT): [],
    # Arkansas's copay program beside free breakfast for all has no
    # condition: the survey's verifier held the cell and faulted only a
    # note on the fund that pays for it.
    ("wages_AR_1.60", FREE_OUTPUT): [],
    ("wages_AR_1.60", REDUCED_OUTPUT): [],
    # Illinois: both listed programs change no student's price, so no clause.
    ("wages_IL_2.50", FREE_OUTPUT): [],
    ("wages_IL_1.60", REDUCED_OUTPUT): [],
    # Medicaid leaves the aid out too (DCM).
    ("eduaid_KS_1.60", FREE_OUTPUT): [("U1",), ("DCM",)],
    ("eduaid_KS_1.60", REDUCED_OUTPUT): [("U1",), ("DCM",)],
    # Child support is never Medicaid income: at 250% of the guideline,
    # Medicaid's ratio runs from 120% to 128%, so it certifies free or not at
    # all; at 300%, from 145% to 154%, so reduced price or not at all.
    ("support_KS_2.50", FREE_OUTPUT): [("DCM",)],
    ("support_KS_2.50", REDUCED_OUTPUT): [],
    ("support_KS_3.00", FREE_OUTPUT): [],
    ("support_KS_3.00", REDUCED_OUTPUT): [("DCM",)],
    ("support_MD_3.00", FREE_OUTPUT): [("U2",), ("DCM",)],
    # North Dakota makes meals free up to 225% of the guideline and pays no
    # reduced-price copay. At 300%, half of it child support, Medicaid can
    # certify the child at the reduced price: the meals are free if the
    # state's limit reads the certification, and at the reduced price if it
    # reads the household's income.
    ("support_ND_3.00", FREE_OUTPUT): [("DCM",)],
    ("support_ND_3.00", REDUCED_OUTPUT): [("DCM",)],
    # A Dependent with no income beside a child: read as the Dependent's
    # child, the child has a Medicaid household without the head and with no
    # income, so Medicaid certifies it free (or, with cash support from the
    # head counted, at the reduced price). A lone head keeps the child
    # (wages_KS_2.50 below).
    ("dependent_KS_1.60", FREE_OUTPUT): [("DCM",)],
    ("dependent_KS_1.60", REDUCED_OUTPUT): [("DCM",)],
    ("dependent_KS_2.50", FREE_OUTPUT): [("DCM",)],
    ("dependent_KS_2.50", REDUCED_OUTPUT): [("DCM",)],
    ("dependent_couple_KS_2.50", FREE_OUTPUT): [("DCM",)],
    ("eduaid_KS_2.50", FREE_OUTPUT): [],
    ("foster_KS_2.50", FREE_OUTPUT): [("FOSTER",)],
    ("foster_KS_1.60", FREE_OUTPUT): [("FOSTER",)],
    ("foster_KS_2.50", REDUCED_OUTPUT): [],
    ("foster_KS_1.60", REDUCED_OUTPUT): [("F1-status",)],
    ("wages_CT_2.50", FREE_OUTPUT): [("program-date",)],
    ("wages_SD_1.60", FREE_OUTPUT): [("program-date",)],
    # Hawaii's 300% limit (department schools only) and Nebraska's copay
    # program (a pilot a school applies to) start in July and stand on a
    # condition. The engine reads January, before either, so the reading
    # without the program is the engine's and program-date alone names the
    # cell; above the program's reach the cell is kept.
    ("wages_HI_2.50", FREE_OUTPUT): [("program-date",)],
    ("wages_HI_3.50", FREE_OUTPUT): [],
    ("wages_NE_1.60", FREE_OUTPUT): [("program-date",)],
    ("wages_NE_1.60", REDUCED_OUTPUT): [("program-date",)],
    ("wages_NE_2.50", FREE_OUTPUT): [],
    ("preschool_KS_1.60", FREE_OUTPUT): [("F1",)],
    ("preschool_KS_1.60", REDUCED_OUTPUT): [("F1",)],
    ("alimony_KS_1.60", FREE_OUTPUT): [("F2",)],
    ("alimony_KS_1.60", REDUCED_OUTPUT): [("F2",)],
    ("wages_KS_1.30", FREE_OUTPUT): [("guideline-year",), ("N5",)],
    ("wages_KS_1.60", FREE_OUTPUT): [],
    ("wages_KS_1.60", REDUCED_OUTPUT): [],
    ("wages_KS_2.50", FREE_OUTPUT): [],
}


@pytest.mark.parametrize("key", sorted(NAMED), ids=lambda k: f"{k[0]}-{k[1][:4]}")
def test_named_cells(key):
    household, output = key
    checked = grid_checked("complete")[0][f"{household}|{output}"]
    assert checked.causes == NAMED[key], (key, checked)
    if NAMED[key] and not checked.categorical:
        # The exclusion is real: some reading of the words parts from the engine.
        assert checked.words != {checked.engine}, checked


def test_the_engine_counts_an_earning_dependents_wages():
    """The earnings clause (U1) for an adult who is neither the head nor the
    spouse, held to the engine on one household: a Kansas head with wages at
    100% of the size-3 guideline, a Dependent aged 30 who earns 60% of it
    and a child of 10. The engine counts both adults' wages, so the unit is
    at 160%: not free, reduced price. The Dependent may be the household's
    child, whose earnings the law counts only from regular work; without
    them the unit is at 100% and the meals are free. So the rule names U1
    for both cells, beside DCM (the child's Medicaid household may leave the
    head out)."""
    base = guideline(2026, "KS", 3)
    head_wages, dependent_wages = round(1.00 * base, 2), round(0.60 * base, 2)
    scenario = Scenario(
        id="dependent_earner_KS",
        state="KS",
        filing_status=None,
        adults=[
            Person("head", 62, head_wages, dict(_HEAD)),
            Person("dependent1", 30, dependent_wages, dict(_DEPENDENT)),
        ],
        children=[Person("child1", 10, 0.0)],
    )
    (value,) = simulate([scenario])
    # The setup is the case it claims: no computed benefit and no SNAP, so
    # the engine's income is the stated wages and no categorical route
    # decides the answer.
    assert value["snap"] == 0, value
    assert all(value[name] == 0 for name in COMPUTED_INCOME), value
    assert value["school_meal_countable_income"] == pytest.approx(
        head_wages + dependent_wages, abs=0.02
    )
    assert engine_answers(value) == {FREE_OUTPUT: 0, REDUCED_OUTPUT: 1}
    data = scenario_to_dict(scenario)
    income = law_income_range(data, value)
    # The law counts the head's wages, and the Dependent's anywhere from
    # zero to the stated amount.
    assert income == pytest.approx((head_wages, head_wages + dependent_wages))
    for mode in MODES:
        checked, problems = check_households([data], [value], [income], mode)
        assert not problems, (mode, problems)
        assert [cell.output for cell in checked] == list(OUTPUTS)
        for cell in checked:
            assert cell.causes == [("U1",), ("DCM",)], (mode, cell)
            # The exclusion is real: a reading of the words parts from the
            # engine.
            assert cell.words != {cell.engine}, (mode, cell)


def test_the_engine_reads_a_head_under_18_listed_among_the_children():
    """A head under 18, held to the engine on check-6's household (C6-2): in
    Kansas, a head of 17 with no income, whom the draw lists among the
    children (flagged head and named "head", so the prompt heads the member
    "Head"); a Dependent of 45 with $45,000 of Social Security; and a child
    of 6. The engine reads the member of 17 as the head and counts the
    Social Security, so the unit is at 165% of the size-3 guideline: not
    free, reduced price. The words read the member of 17 as the Head too, so
    the Dependent is an adult other than the head and spouse: the child may
    be the Dependent's, in a Medicaid household without the head and with no
    income, which Medicaid certifies free. So the rule names DCM for both
    cells."""
    amount = 45_000.0
    scenario = Scenario(
        id="young_head_KS",
        state="KS",
        filing_status=None,
        adults=[
            Person(
                "dependent1",
                45,
                0.0,
                {**_DEPENDENT, "social_security_retirement": amount},
            ),
        ],
        children=[
            Person("head", 17, 0.0, dict(_HEAD)),
            Person("child1", 6, 0.0, dict(_DEPENDENT)),
        ],
    )
    (value,) = simulate([scenario])
    # The setup is the case it claims: no computed benefit and no SNAP, so
    # the engine's income is the stated Social Security and no categorical
    # route decides the answer.
    assert value["snap"] == 0, value
    assert all(value[name] == 0 for name in COMPUTED_INCOME), value
    assert value["school_meal_countable_income"] == pytest.approx(amount, abs=0.02)
    assert engine_answers(value) == {FREE_OUTPUT: 0, REDUCED_OUTPUT: 1}
    data = scenario_to_dict(scenario)
    assert [person["name"] for person in head_and_spouse(data)] == ["head"]
    assert medicaid_range(data, value) == (pytest.approx(-DCM_POINTS), math.inf)
    income = law_income_range(data, value)
    assert income == pytest.approx((amount, amount))
    for mode in MODES:
        checked, problems = check_households([data], [value], [income], mode)
        assert not problems, (mode, problems)
        assert [cell.output for cell in checked] == list(OUTPUTS)
        for cell in checked:
            assert cell.causes == [("DCM",)], (mode, cell)
            # The exclusion is real: a reading of the words parts from the
            # engine.
            assert cell.words != {cell.engine}, (mode, cell)


def role_household(sid: str, state: str, members) -> Scenario:
    """A household as the draw lists one: each member (name, age, wages,
    inputs) with both flags by its name, and anyone under 18 among the
    children, a head or spouse too."""
    flags = {"head": _HEAD, "spouse": _SPOUSE}
    people = [
        Person(name, age, float(wages), {**flags.get(name, _DEPENDENT), **inputs})
        for name, age, wages, inputs in members
    ]
    return Scenario(
        id=sid,
        state=state,
        filing_status=None,
        adults=[person for person in people if person.age >= 18],
        children=[person for person in people if person.age < 18],
    )


# A head or spouse under 18 with another adult and no other child: check-7c's
# smallest C1 and C2 households, verify-7's part D and check-7a's Kansas rows
# 1 and 4 (round 4, the lead's call 28).
YOUNG_CORE_HOUSEHOLDS = {
    "c1": (
        ("head", 17, 0.0, {"taxable_interest_income": 21_640.0}),
        ("dependent1", 18, 0.0, {"social_security_disability": 10_820.0}),
    ),
    "c2": (
        ("head", 17, 0.0, {"social_security_survivors": 34_624.0}),
        ("dependent1", 45, 0.0, {}),
    ),
    "verify7_d": (
        ("head", 18, 0.0, {"social_security_survivors": 45_000.0}),
        ("spouse", 17, 0.0, {}),
        ("dependent1", 45, 0.0, {}),
    ),
    "check7a_row1": (
        ("head", 17, 0.0, {"social_security_survivors": 25_000.0}),
        ("dependent1", 45, 0.0, {"social_security_retirement": 10_000.0}),
    ),
    "check7a_row4": (
        ("head", 30, 30_000.0, {}),
        ("spouse", 17, 0.0, {}),
        ("dependent1", 50, 0.0, {"social_security_retirement": 15_000.0}),
    ),
}


@pytest.mark.parametrize("name", sorted(YOUNG_CORE_HOUSEHOLDS))
def test_the_engine_with_a_head_or_spouse_under_18_and_no_listed_child(name):
    """In Kansas, a head or spouse under 18 is the household's only member
    aged 5 to 17, beside another adult. The words read that member's
    Medicaid household from 435.603(d)(2) and the Manual's p. 37 with no
    filing test, so its ratio runs from five points below zero with no top
    (medicaid_households): Medicaid may certify it free. And the words give
    0 as well (the household lists no child). So the rule names DCM and
    CHILDREN for both cells, and the free cell's words hold 0 and 1."""
    scenario = role_household(
        f"young_core_{name}_KS", "KS", YOUNG_CORE_HOUSEHOLDS[name]
    )
    (value,) = simulate([scenario])
    data = scenario_to_dict(scenario)
    assert medicaid_range(data, value) == (pytest.approx(-DCM_POINTS), math.inf)
    assert only_head_or_spouse_at_school(data)
    income = law_income_range(data, value)
    for mode in MODES:
        checked, problems = check_households([data], [value], [income], mode)
        assert not problems, (mode, problems)
        assert [cell.output for cell in checked] == list(OUTPUTS)
        for cell in checked:
            assert cell.causes == [("DCM",), ("CHILDREN",)], (mode, cell)
            assert 0 in cell.words, (mode, cell)
        assert checked[0].words == {0, 1}, (mode, checked[0])


def test_the_engine_with_no_parent_by_age():
    """check-7c's smallest AGE-GAP household: in Kansas, a head of 19 with
    wages at 160% of the size-2 guideline and a child of 14. The head is
    less than 13 years older than the child, so the stated ages rule out a
    natural parent, and the words also read the child's Medicaid household
    without the head: the child alone, with no income, whom Medicaid may
    certify free, and the top open (cash support from the head). The rule
    names DCM for both cells. With a head of 27 the head may be the parent,
    the words read only the head's household (155% to 164%), and the rule
    keeps both cells: the engine's reduced price is the words' only
    answer."""
    wages = round(1.6 * guideline(2026, "KS", 2), 2)
    young = role_household(
        "age_gap_KS", "KS", (("head", 19, wages, {}), ("child1", 14, 0.0, {}))
    )
    older = role_household(
        "age_gap_control_KS", "KS", (("head", 27, wages, {}), ("child1", 14, 0.0, {}))
    )
    values = simulate([young, older])
    for scenario, value, causes in (
        (young, values[0], [("DCM",)]),
        (older, values[1], []),
    ):
        data = scenario_to_dict(scenario)
        low, high = medicaid_range(data, value)
        if causes:
            assert (low, high) == (pytest.approx(-DCM_POINTS), math.inf)
        else:
            assert low == pytest.approx(1.6 - DCM_POINTS)
            assert high == pytest.approx(wages / guideline(2025, "KS", 2))
        income = law_income_range(data, value)
        for mode in MODES:
            checked, problems = check_households([data], [value], [income], mode)
            assert not problems, (scenario.id, mode, problems)
            for cell in checked:
                assert cell.causes == causes, (scenario.id, mode, cell)


def test_the_engine_with_a_member_stated_unrelated_to_the_head():
    """Call 39, in Kansas. A head of 40 with wages at 191% of the size-2
    guideline and a child of 10 stated not related to the head or spouse:
    the child is not the head's, so the words also read its Medicaid
    household without the head (the child alone, no income, the top open),
    and the rule names DCM for both cells. Without the statement the head's
    household (186% after the five points, to 195% of the 2025 guideline)
    is the only reading, and both cells are kept. A Dependent of 45 stated
    unrelated beside the head's own child of 10 changes no reading: the
    words and the rule give what they give without the statement."""
    unrelated = {"is_related_to_head_or_spouse": False}
    wages = round(1.91 * guideline(2026, "KS", 2), 2)
    stated = role_household(
        "unrelated_child_KS",
        "KS",
        (("head", 40, wages, {}), ("child1", 10, 0.0, unrelated)),
    )
    control = role_household(
        "unrelated_control_KS", "KS", (("head", 40, wages, {}), ("child1", 10, 0.0, {}))
    )
    wages3 = round(1.91 * guideline(2026, "KS", 3), 2)
    beside = role_household(
        "unrelated_dependent_KS",
        "KS",
        (
            ("head", 40, wages3, {}),
            ("dependent1", 45, 0.0, unrelated),
            ("child1", 10, 0.0, {}),
        ),
    )
    beside_control = role_household(
        "unrelated_dependent_control_KS",
        "KS",
        (
            ("head", 40, wages3, {}),
            ("dependent1", 45, 0.0, {}),
            ("child1", 10, 0.0, {}),
        ),
    )
    scenarios = [stated, control, beside, beside_control]
    values = simulate(scenarios)
    found = {}
    for scenario, value in zip(scenarios, values):
        data = scenario_to_dict(scenario)
        income = law_income_range(data, value)
        found[scenario.id] = [medicaid_range(data, value)]
        for mode in MODES:
            checked, problems = check_households([data], [value], [income], mode)
            assert not problems, (scenario.id, mode, problems)
            found[scenario.id].append([cell.causes for cell in checked])
    low, high = found[stated.id][0]
    assert (low, high) == (pytest.approx(-DCM_POINTS), math.inf)
    assert all(causes == [[("DCM",)]] * 2 for causes in found[stated.id][1:])
    low, high = found[control.id][0]
    assert low == pytest.approx(1.91 - DCM_POINTS)
    assert high == pytest.approx(wages / guideline(2025, "KS", 2))
    assert all(causes == [[], []] for causes in found[control.id][1:])
    assert found[beside.id] == found[beside_control.id]


def test_the_words_weigh_a_loss_in_a_smaller_household():
    """Round 4, call 43: the readings that reach a household smaller than the
    listed one, where a loss weighs more, on the test's own side. Check-7c's
    h17/s30/none/d45 household in Kansas: a head of 17 earning 135% of the
    size-3 guideline, a spouse of 30 whose business loses a quarter of it,
    and a Dependent of 45. Under (d)(2)(i) the head's own income is out of
    the head's household, so the spouse's loss stands alone in a household
    of two. And a head of 40 beside a Dependent of 45 with a $3,000 capital
    loss and two children: the (f)(3)(iii) household of one child with the
    Dependent as its parent, without its sibling, is a household of two.
    No engine values: no unemployment compensation is computed."""
    base = guideline(2026, "KS", 3)
    young = role_household(
        "loss_young_KS",
        "KS",
        (
            ("head", 17, 1.35 * base, {}),
            ("spouse", 30, 0.0, {"self_employment_income": -0.25 * base}),
            ("dependent1", 45, 0.0, {}),
        ),
    )
    beside = role_household(
        "loss_beside_KS",
        "KS",
        (
            ("head", 40, 1.91 * guideline(2026, "KS", 4), {}),
            ("dependent1", 45, 0.0, {"long_term_capital_gains": -3_000.0}),
            ("child1", 10, 0.0, {}),
            ("child2", 6, 0.0, {}),
        ),
    )
    value = {"total_unemployment_compensation": 0.0}
    low, high = medicaid_range(scenario_to_dict(young), value)
    assert low == pytest.approx(-0.25 * base / guideline(2026, "KS", 2) - DCM_POINTS)
    assert high == math.inf
    low, high = medicaid_range(scenario_to_dict(beside), value)
    assert low == pytest.approx(-3_000.0 / guideline(2026, "KS", 2) - DCM_POINTS)
    assert high == math.inf


@pytest.mark.parametrize("state", ["KS", "CA"])
def test_the_engine_where_every_school_age_member_is_the_head_or_spouse(state):
    """check-7b's household: a head of 54 with $23,219 of Social Security and
    a spouse of 17, whom the draw lists among the children, in Kansas (no
    state program) and California (free meals for all). The definitions ask
    whether "the household's children" get the meals, then treat everyone
    aged 5 to 17 as at school: a reader may find no child and answer 0, or
    answer for the spouse (107% of the size-2 guideline: free). The words
    give both, so the rule names CHILDREN for both cells, even the reduced
    cell, where both readings give 0 (a margin). With a child of 6 listed
    too, the household has a child, the words give one answer, and the rule
    keeps both cells."""
    head = ("head", 54, 0.0, {"social_security_retirement": 23_219.0})
    spouse = ("spouse", 17, 0.0, {})
    alone = role_household(f"children_{state}", state, (head, spouse))
    beside = role_household(
        f"children_control_{state}", state, (head, spouse, ("child1", 6, 0.0, {}))
    )
    values = simulate([alone, beside])
    for scenario, value, causes in (
        (alone, values[0], [("CHILDREN",)]),
        (beside, values[1], []),
    ):
        data = scenario_to_dict(scenario)
        assert only_head_or_spouse_at_school(data) == bool(causes)
        income = law_income_range(data, value)
        for mode in MODES:
            checked, problems = check_households([data], [value], [income], mode)
            assert not problems, (scenario.id, mode, problems)
            for cell in checked:
                assert cell.causes == causes, (scenario.id, mode, cell)
            if causes:
                assert [cell.words for cell in checked] == [{0, 1}, {0}], checked


def test_the_engine_keeps_a_cell_beside_a_spouse_under_18_and_a_child():
    """A kept cell with a spouse under 18 (round 4, the lead's call 32): in
    Kansas, a head of 40 with wages at 100% of the size-3 guideline, a
    spouse of 17, whom the draw lists among the children, with Social
    Security survivors' benefits at 60% of it, and a child of 6. The head
    is 23 years older than the spouse and 34 older than the child, so the
    stated ages leave a parent, and no adult but the head and spouse is
    listed: the words read only the head's Medicaid household, where the
    spouse's benefits count in full (155% to 164%). The engine counts both
    incomes (160%: reduced price, not free), the law counts both, Medicaid
    certifies at most the reduced price, and the child is a listed child,
    so the engine's answer is the words' only answer and the rule keeps both
    cells."""
    base = guideline(2026, "KS", 3)
    wages, benefits = round(1.0 * base, 2), round(0.6 * base, 2)
    scenario = role_household(
        "kept_young_spouse_KS",
        "KS",
        (
            ("head", 40, wages, {}),
            ("spouse", 17, 0.0, {"social_security_survivors": benefits}),
            ("child1", 6, 0.0, {}),
        ),
    )
    (value,) = simulate([scenario])
    # The setup is the case it claims: no computed benefit and no SNAP, so
    # the engine's income is the stated wages and benefits and no
    # categorical route decides the answer.
    assert value["snap"] == 0, value
    assert all(value[name] == 0 for name in COMPUTED_INCOME), value
    assert value["school_meal_countable_income"] == pytest.approx(
        wages + benefits, abs=0.02
    )
    assert engine_answers(value) == {FREE_OUTPUT: 0, REDUCED_OUTPUT: 1}
    data = scenario_to_dict(scenario)
    assert [p["name"] for p in head_and_spouse(data)] == ["head", "spouse"]
    assert len(medicaid_households(data)) == 1
    low, high = medicaid_range(data, value)
    assert low == pytest.approx(1.6 - DCM_POINTS)
    assert high == pytest.approx((wages + benefits) / guideline(2025, "KS", 3))
    assert not only_head_or_spouse_at_school(data)
    income = law_income_range(data, value)
    assert income == pytest.approx((wages + benefits, wages + benefits))
    for mode in MODES:
        checked, problems = check_households([data], [value], [income], mode)
        assert not problems, (mode, problems)
        for cell in checked:
            assert cell.causes == [], (mode, cell)
            assert cell.words == {cell.engine}, (mode, cell)


REAL_NAMED = {
    # (household, output): the rule's clause sets with the records as they
    # stand. Every record is complete, so the default reaches no cell: above
    # each state's own programs the free cell is kept, and Texas's is named by
    # its breakfast program alone.
    ("wages_HI_3.50", FREE_OUTPUT): [],
    ("wages_NE_2.50", FREE_OUTPUT): [],
    ("wages_ND_3.00", FREE_OUTPUT): [],
    ("wages_TX_2.50", FREE_OUTPUT): [("S-TX",)],
    ("wages_KS_2.50", FREE_OUTPUT): [],
    ("wages_KS_1.60", REDUCED_OUTPUT): [],
    # Colorado's free meals read both ways (CO-meals); Pennsylvania's free
    # breakfast holds.
    ("wages_CO_2.50", FREE_OUTPUT): [("CO-meals",)],
    ("wages_CO_1.60", REDUCED_OUTPUT): [],
    ("wages_PA_2.50", FREE_OUTPUT): [],
    ("wages_PA_1.60", REDUCED_OUTPUT): [],
    # Rhode Island's and New Hampshire's coverage read both ways.
    ("wages_RI_1.60", FREE_OUTPUT): [("RI-copay",)],
    ("wages_RI_1.60", REDUCED_OUTPUT): [("RI-copay",)],
    ("wages_NH_1.60", FREE_OUTPUT): [("NH-copay-breakfast",)],
}


@pytest.mark.parametrize("key", sorted(REAL_NAMED), ids=lambda k: f"{k[0]}-{k[1][:4]}")
def test_named_cells_with_the_records_as_they_stand(key):
    household, output = key
    checked = grid_checked("real")[0][f"{household}|{output}"]
    assert checked.causes == REAL_NAMED[key], (key, checked)
    assert all("UNRECORDED" not in s for s in checked.causes), checked


def test_unrecorded_names_only_a_record_that_is_not_complete():
    """With the records as they stand, the default clause names no cell of a
    state whose record is complete."""
    for cell in grid_checked("real")[0].values():
        state = cell.scenario_id.split("_")[-2]
        if JURISDICTIONS[state]["complete"]:
            assert all("UNRECORDED" not in s for s in cell.causes), cell


UNRECORDED_NAMED = (
    # Where a record is not complete, a program it does not list can move the
    # free output's 0 and the reduced output's 1: Kansas (no program),
    # Texas (the copay program covers 130% to 185%) and North Dakota (free
    # to 225%).
    ("wages_KS_2.50", FREE_OUTPUT),
    ("wages_KS_1.60", REDUCED_OUTPUT),
    ("wages_TX_2.50", FREE_OUTPUT),
    ("wages_ND_3.00", FREE_OUTPUT),
)


def test_an_incomplete_record_is_unrecorded():
    """Every record read as not complete: the rule keeps a cell only where
    the engine's answer is the words' only answer, with free meals for all
    among the words' readings in every state; and the default names the
    cells an unlisted program can move."""
    cells, problems = grid_checked("unrecorded")
    report("grid-unrecorded", summarize(list(cells.values())))
    assert_no_problems(problems, "grid (unrecorded)")
    for household, output in UNRECORDED_NAMED:
        checked = cells[f"{household}|{output}"]
        assert ("UNRECORDED",) in checked.causes, checked
        assert checked.words != {checked.engine}, checked
    # A cell the engine's own programs already settle is kept.
    assert cells[f"wages_KS_1.00|{FREE_OUTPUT}"].causes == []
    assert cells[f"wages_CA_2.50|{FREE_OUTPUT}"].causes == []


# (c) ----------------------------------------------------------------------------


def test_the_batch_simulation_is_the_reference_path():
    scenarios, values = grid()
    sample = list(range(0, len(scenarios), 97))
    for index in sample:
        engine = engine_answers(values[index])
        for output in OUTPUTS:
            assert reference_value(scenarios[index], output) == engine[output], (
                scenarios[index].id,
                output,
            )


def test_a_stated_formula_variable_does_not_reach_another_household():
    """Self-employment income stated beside one household's
    self_employment_income_before_lsr: batched, each household keeps what
    its own simulation gives."""
    alone = _probe("self_employment_income_before_lsr", 1_000.0)
    other = _probe("self_employment_income", 5_000.0)
    together = simulate([alone, other])
    assert together[0] == simulate([alone])[0]
    assert together[1] == simulate([other])[0]
    assert together[0]["school_meal_countable_income"] == pytest.approx(101_000.0)


# (d) ----------------------------------------------------------------------------

# Fields stated at -$1,000 too: the losses the rule nets (LOSS).
LOSS_PROBES = (
    "self_employment_income",
    "sstb_self_employment_income",
    "rental_income",
)


def _probe(
    field,
    amount: float,
    wages: float = 100_000.0,
    state: str = "TX",
    beside: dict | None = None,
):
    """A household of one adult and a child aged 10, with ``field`` stated on
    the entity the engine defines it for (and the adult's ``beside`` inputs);
    None if the engine has no such variable."""
    person_inputs = dict(beside or {})
    groups = {"tax_unit": {}, "spm_unit": {}, "household": {}}
    if field is not None:
        variable = reference_system().variables.get(hs.RENAME.get(field, field))
        if variable is None:
            return None
        entity = variable.entity.key
        (person_inputs if entity == "person" else groups[entity])[field] = amount
    suffix = "".join(f"_with_{name}" for name in sorted(beside or {}))
    sign = "minus_" if amount < 0 else ""
    return Scenario(
        id=f"probe_{field}_{sign}{wages:.0f}{suffix}",
        state=state,
        filing_status=None,
        adults=[Person("adult1", 40, wages, person_inputs)],
        children=[Person("child1", 10, 0.0)],
        tax_unit_inputs=groups["tax_unit"],
        spm_unit_inputs=groups["spm_unit"],
        household_inputs=groups["household"],
    )


# Flags the draw prints that reach the school-meal answers only through SNAP,
# TANF, SSI or UI, whose path through the engine was read for the rule
# (runs/d2758-round4/probes/b8/engine-readings.md): the flag, the member who
# states it ("adult" or "child") and the stated value. _flag_probe's Texas
# household cannot reach the related flag's one live path, Montana's and DC's
# TANF; test_the_related_flag_through_montana_and_dc_tanf takes it (call 52).
FLAG_PROBES = (
    ("is_military", "adult", True),
    ("is_related_to_head_or_spouse", "child", False),
)


def _flag_probe(flag: str, member: str, value: bool, wages: float) -> Scenario:
    """_probe's household (one adult and a child aged 10, Texas) with
    ``flag`` stated as ``value`` on the adult or the child."""
    adult = {flag: value} if member == "adult" else {}
    child = {flag: value} if member == "child" else {}
    return Scenario(
        id=f"probe_{flag}_{member}_{value}_{wages:.0f}",
        state="TX",
        filing_status=None,
        adults=[Person("adult1", 40, wages, adult)],
        children=[Person("child1", 10, 0.0, child)],
    )


def test_the_rules_field_table_is_the_engines():
    """Each field the rule classes, stated at $1,000 beside $100,000 of wages
    and beside none (and the loss fields at -$1,000), and each input a stated
    parent overrides, stated beside that parent: the engine's school-meal
    income and Head Start income move exactly as the rule's counted income
    and Head Start income do. Every person states employment_income
    (Scenario.to_pe_household), so the employment_income_before_lsr probes
    are overridden ones already. Each flag of FLAG_PROBES, stated, moves
    neither income nor either answer."""
    from policybench.scenarios import PE_DROPPED_INPUTS

    p = parameters()
    fields = sorted(
        set(rule.COUNTED) | rule.LEFT_OUT | set(rule.COMPONENTS) | rule.NOT_INCOME
    )
    probes, missing, flag_pairs = [], [], []
    for wages in (100_000.0, 0.0):
        base = _probe(None, 0.0, wages)
        probes.append((base, base))
        for field in fields:
            scenario = _probe(field, 1_000.0, wages)
            if scenario is None:
                missing.append(field)
            else:
                probes.append((base, scenario))
        for field in LOSS_PROBES:
            probes.append((base, _probe(field, -1_000.0, wages)))
        for child, parent in sorted(rule.OVERRIDDEN_BY.items()):
            with_parent = _probe(parent, 1_000.0, wages)
            both = _probe(child, 1_000.0, wages, beside={parent: 1_000.0})
            if with_parent is not None and both is not None:
                probes.append((with_parent, both))
        for flag, member, value in FLAG_PROBES:
            flagged = _flag_probe(flag, member, value, wages)
            probes.append((base, flagged))
            flag_pairs.append((base, flagged))
    dropped = set().union(*PE_DROPPED_INPUTS.values())
    assert set(missing) <= dropped, sorted(set(missing) - dropped)
    unique = {s.id: s for pair in probes for s in pair}
    values = dict(zip(unique, simulate(list(unique.values()))))
    mismatches = []
    for base, scenario in probes:
        b, v = values[base.id], values[scenario.id]
        adult = base.adults[0]
        if adult.inputs.get("employment_income", adult.employment_income) > 10_000:
            assert b["snap"] == 0 and b["tanf"] == 0, ("SNAP or TANF", base.id)
        facts_base = rule.facts_from_scenario(scenario_to_dict(base), p)
        facts = rule.facts_from_scenario(scenario_to_dict(scenario), p)
        # Computed benefits (SSI, TANF, UI) are not stated fields: take them
        # out of the engine's income before comparing.
        computed = sum(v[name] - b[name] for name in COMPUTED_INCOME)
        # A stated unemployment_compensation is what
        # total_unemployment_compensation returns
        # (variables/household/income/person/total_unemployment_compensation.py),
        # a stated field the rule counts: take only the rest as computed.
        computed -= scenario.adults[0].inputs.get(
            "unemployment_compensation", 0.0
        ) - base.adults[0].inputs.get("unemployment_compensation", 0.0)
        moved = v["school_meal_countable_income"] - b["school_meal_countable_income"]
        expected = facts.counted - facts_base.counted
        if abs(moved - computed - expected) > 0.01:
            mismatches.append(("school meals", scenario.id, moved, computed, expected))
        moved = v["head_start_gross_income"] - b["head_start_gross_income"]
        expected = facts.head_start_income - facts_base.head_start_income
        if abs(moved - expected) > 0.01:
            mismatches.append(("head start", scenario.id, moved, expected))
    for base, flagged in flag_pairs:
        before = engine_answers(values[base.id])
        after = engine_answers(values[flagged.id])
        if before != after:
            mismatches.append(("answers", flagged.id, before, after))
    # Every mismatch at once, so one run names them all.
    assert not mismatches, mismatches


def test_the_related_flag_through_montana_and_dc_tanf():
    """Call 52 (C9b-8). The related flag's one live engine path is the TANF
    child test of Montana (mt_tanf_demographic_eligible_person.py:25) and of
    DC (dc_tanf_demographic_eligible_person.py:23): a child stated not
    related to the head or spouse is no TANF child. Montana pays 35% of the
    2023 guideline less countable income (mt/dhs/tanf/income_standards/
    payment_fpg_rate.yaml, payment_fpg_year.yaml); DC pays $629 a month for
    two from 2025-10-01 (dc/dhs/tanf/standard_payment/amount.yaml:53). In
    each, a head of 40 who worked 40 hours last week (the work tests) and a
    child of 10, at no wages and at $4,800 a year, with the flag unstated and
    stated False on the child: TANF is paid without the statement and not
    with it (the path is reached); the engine's school-meal income moves by
    the TANF alone; the rule takes the unrelated reading (DCM_UNRELATED);
    each cell whose engine answer the statement moves is one the rule
    excludes; and the words and the rule agree on every cell in each mode.
    At these points no school-meal answer moves; the clause on moved answers
    guards a later engine change. The messages carry the engine's values."""
    unrelated = {"is_related_to_head_or_spouse": False}
    hours = {"hours_worked_last_week": 40.0}
    pairs = []
    for state in ("MT", "DC"):
        for wages in (0.0, 4_800.0):
            pairs.append(
                tuple(
                    role_household(
                        f"related_{state}_{wages:.0f}_{label}",
                        state,
                        (("head", 40, wages, hours), ("child1", 10, 0.0, child)),
                    )
                    for label, child in (("unstated", {}), ("false", unrelated))
                )
            )
    scenarios = [scenario for pair in pairs for scenario in pair]
    values = dict(zip((s.id for s in scenarios), simulate(scenarios)))
    p = parameters()
    for base, stated in pairs:
        b, v = values[base.id], values[stated.id]
        record = (stated.id, {name: (b[name], v[name]) for name in ENGINE_VARIABLES})
        assert b["tanf"] > 0 and v["tanf"] == 0, record
        moved = v["school_meal_countable_income"] - b["school_meal_countable_income"]
        assert moved == pytest.approx(v["tanf"] - b["tanf"], abs=0.01), record
        facts = rule.facts_from_scenario(scenario_to_dict(stated), p)
        assert rule.DCM_UNRELATED in facts.dcm_reasons, record
        before, after = engine_answers(b), engine_answers(v)
        for output in OUTPUTS:
            if before[output] != after[output]:
                assert rule.causes(facts, p, output), (output, record)
        for scenario in (base, stated):
            data = scenario_to_dict(scenario)
            value = values[scenario.id]
            income = law_income_range(data, value)
            for mode in MODES:
                _, problems = check_households([data], [value], [income], mode)
                assert not problems, (scenario.id, mode, problems, record)


def test_ssi_stays_under_the_rules_cap():
    cap = 12 * parameters().ssi_individual_monthly
    scenarios = [
        Scenario(
            id=f"ssi_{state}",
            state=state,
            filing_status=None,
            adults=[Person("adult1", 70, 0.0), Person("adult2", 72, 0.0)],
            children=[Person("child1", 10, 0.0)],
        )
        for state in ("AL", "CA", "NJ", "NY")
    ]
    for scenario, value in zip(scenarios, simulate(scenarios)):
        assert 0 < value["ssi"] <= 2 * cap + 0.01, (scenario.id, value["ssi"])


def test_no_modeled_unemployment_compensation_where_the_rule_finds_none():
    p = parameters()
    scenarios = []
    for state in STATES:
        for weeks in sorted({w for _, w in rule.MODELED_UI_WEEKS.values()}):
            scenario = Scenario(
                id=f"ui_{state}_{weeks}",
                state=state,
                filing_status=None,
                adults=[Person("adult1", 40, 30_000.0, {weeks: 10.0})],
                children=[Person("child1", 10, 0.0)],
            )
            facts = rule.facts_from_scenario(scenario_to_dict(scenario), p)
            if not facts.modeled_ui:
                scenarios.append(scenario)
    for scenario, value in zip(scenarios, simulate(scenarios)):
        assert value["total_unemployment_compensation"] == 0, scenario.id
    assert len(scenarios) > len(STATES)


# (e) ----------------------------------------------------------------------------

BOARD_SET = (
    ROOT
    / "paper/snapshot/20260501/runs/us_full_run_20260612_policyengine_4_16_1_populace"
)


# The study's own household sets live outside the repository; name their
# folders in POLICYBENCH_FREE_MEAL_SETS (separated by os.pathsep).
STUDY_SET_NAMES = ("mctest-0fb05b6-20", "mafree-0fb05b6-80")


def _study_sets() -> list[Path]:
    """The board's set, each of the study's sets (a bare name where its folder
    is not given, which the test skips with that name), and any other folder
    given."""
    extra = os.environ.get("POLICYBENCH_FREE_MEAL_SETS", "")
    given = [Path(p) for p in extra.split(os.pathsep) if p]
    by_name = {path.name: path for path in given}
    paths = [BOARD_SET] + [by_name.get(name, Path(name)) for name in STUDY_SET_NAMES]
    return paths + [path for path in given if path.name not in STUDY_SET_NAMES]


@pytest.mark.parametrize("path", _study_sets(), ids=lambda p: p.name)
def test_outside_the_rule_the_words_and_the_engine_agree_for_study_households(path):
    if path.name in STUDY_SET_NAMES and not path.is_dir():
        pytest.skip(
            f"the study's set {path.name} is not here: name its folder in "
            "POLICYBENCH_FREE_MEAL_SETS"
        )
    dicts = rule.load_set(path)
    scenarios = [scenario_from_dict(d) for d in dicts]
    values = simulate(scenarios)
    ranges = [law_income_range(d, v) for d, v in zip(dicts, values)]
    all_problems = []
    for mode in MODES:
        checked, problems = check_households(dicts, values, ranges, mode)
        report(
            f"set-{path.name}" + ("" if mode == "real" else "-complete"),
            summarize(checked),
        )
        assert len(checked) == 2 * len(dicts)
        all_problems += [(mode, *problem) for problem in problems]
    assert not all_problems, all_problems[:40]
    # A differential sample: the batches give the reference path's answers.
    for index in range(0, len(scenarios), 10):
        engine = engine_answers(values[index])
        for output in OUTPUTS:
            assert reference_value(scenarios[index], output) == engine[output], (
                scenarios[index].id,
                output,
            )


# (f) ----------------------------------------------------------------------------


@st.composite
def drawn_households(draw):
    """A household with the roles the draw builds (policybench/scenarios.py,
    _person_role_label and _build_people_from_household): a head, with or
    without a spouse; at times a head or spouse under 18, listed among the
    children (beside another adult, since the draw needs one of 18 or more);
    at times an adult Dependent whose only income is Social Security under
    $50,000 (d1029 leaves out a Dependent with other income or more);
    children aged 0 to 17, oldest first; both flags on every member, and
    each member named by its role. The head carries the income, part of it
    of one other kind and a deduction at times."""
    state = draw(st.sampled_from(STATES))
    young = draw(st.sampled_from((None, None, "head", "spouse")))
    head_age = (
        draw(st.integers(14, 17))
        if young == "head"
        else draw(st.sampled_from((19, 24, 30, 40, 55, 70)))
    )
    has_spouse = young == "spouse" or draw(st.booleans())
    spouse_age = (
        draw(st.integers(14, 17))
        if young == "spouse"
        else draw(st.sampled_from((19, 30, 40, 60)))
    )
    an_adult = head_age >= 18 or (has_spouse and spouse_age >= 18)
    has_dependent = not an_adult or draw(st.booleans())
    dependent_age = draw(st.sampled_from((18, 20, 30, 45, 63, 70)))
    ages = sorted(
        draw(st.lists(st.integers(0, 17), min_size=0 if young else 1, max_size=3)),
        reverse=True,
    )
    size = 1 + has_spouse + has_dependent + len(ages)
    if draw(st.booleans()):
        share = draw(st.sampled_from(SHARES))
    else:
        share = draw(st.integers(0, 350)) / 100
    total = share * guideline(2026, state, size)
    kind = draw(
        st.sampled_from(
            (
                "employment_income",
                "rental_income",
                "child_support_received",
                "alimony_income",
                "educational_assistance",
            )
        )
    )
    part = draw(st.sampled_from((0.0, 0.25, 0.5)))
    inputs = (
        {kind: round(total * part, 2)} if kind != "employment_income" and part else {}
    )
    social_security = 0.0
    if has_dependent:
        social_security = min(
            49_999.0, round(total * draw(st.sampled_from((0.0, 0.25, 0.5))), 2)
        )
    wages = max(0.0, round(total - sum(inputs.values()) - social_security, 2))
    deduction = draw(
        st.sampled_from(
            (
                None,
                "traditional_401k_contributions_desired",
                "other_health_insurance_premiums",
                "charitable_cash_donations",
            )
        )
    )
    if deduction:
        inputs[deduction] = round(0.2 * total, 2)
    foster = draw(st.booleans()) and draw(st.booleans())
    people = [Person("head", head_age, wages, {**_HEAD, **inputs})]
    if has_spouse:
        people.append(Person("spouse", spouse_age, 0.0, dict(_SPOUSE)))
    if has_dependent:
        field = (
            "social_security_retirement"
            if dependent_age >= 62
            else "social_security_survivors"
        )
        own = {field: social_security} if social_security else {}
        people.append(Person("dependent1", dependent_age, 0.0, {**_DEPENDENT, **own}))
    for i, age in enumerate(ages, start=1):
        own = {"was_in_foster_care": True} if foster and i == 1 else {}
        people.append(Person(f"child{i}", age, 0.0, {**_DEPENDENT, **own}))
    return Scenario(
        id=f"drawn_{state}_{share}",
        state=state,
        filing_status=None,
        adults=[person for person in people if person.age >= 18],
        children=[person for person in people if person.age < 18],
    )


@settings(
    max_examples=25,
    deadline=None,
    derandomize=True,
    suppress_health_check=[HealthCheck.too_slow],
)
@given(drawn_households())
def test_outside_the_rule_the_words_and_the_engine_agree_for_drawn_households(scenario):
    value = simulate([scenario])[0]
    for output in OUTPUTS:
        assert reference_value(scenario, output) == engine_answers(value)[output]
    data = scenario_to_dict(scenario)
    income = law_income_range(data, value)
    for mode in MODES:
        _, problems = check_households([data], [value], [income], mode)
        assert not problems, (mode, problems)


# (g) ----------------------------------------------------------------------------


def test_at_each_limit_exactly_the_engine_is_inclusive():
    """A parent and a child aged 10 with wages at 130%, 185% and the state's
    free limit of the 2026 guideline exactly, in each state with no July 2026
    program and none a school must meet a condition to join or the engine
    leaves out, and with SNAP not taken up, so no categorical route decides
    the answer: the engine gives the words' July-to-December answer (the
    2026 guideline the engine uses all year), every record read as complete.
    The engine compares a float32 ratio with float32 limits
    (school_meal_tier.py); the words compare the stated amount with the limit
    in dollars."""
    scenarios = []
    for state in STATES:
        if state in JULY_STATES | toggling_states():
            continue
        g = guideline(2026, state, 2)
        (option,) = law_options(state, False, True)
        for share in sorted(
            {FEDERAL_FREE, FEDERAL_REDUCED, option["free_limit"]} - {0.0}
        ):
            wages = round(share * g, 2)
            # The setup is the case it claims: the wages sit at the limit.
            assert wages <= share * g and share * g - wages < 0.005, (state, share)
            scenarios.append(
                Scenario(
                    id=f"limit_{state}_{share:.2f}",
                    state=state,
                    filing_status=None,
                    adults=[Person("adult1", 40, wages)],
                    children=[Person("child1", 10, 0.0)],
                    spm_unit_inputs={"takes_up_snap_if_eligible": False},
                )
            )
    checked = 0
    for scenario, value in zip(scenarios, simulate(scenarios)):
        assert value["snap"] == 0, scenario.id
        if value["tanf"] > 0:
            continue
        data = scenario_to_dict(scenario)
        low, high = law_income_range(data, value)
        case = Case(
            scenario.state,
            2,
            False,
            False,
            True,
            False,
            low,
            high,
            *medicaid_range(data, value),
        )
        engine = engine_answers(value)
        for output in OUTPUTS:
            words = by_the_words(output, case, ("july_to_december",), complete=True)
            assert words == {engine[output]}, (scenario.id, output, engine[output])
        checked += 1
    report("limits", {"households": len(scenarios), "checked": checked})
    assert checked >= 40, (checked, len(scenarios))
