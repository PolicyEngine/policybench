"""Exclude by rule the school-meal cells the engine's gaps can touch (d2758).

Max ruled d2758 on 2026-11-11: exclude by rule the free and reduced-price
school-meal cells of households that policyengine-us 2.90.4's gaps can touch,
in place of prompt conventions that contradict the law. It replaces d2754.

The rule reads two things only: the household's stated facts (the scenario a
prompt renders) and the engine's parameter files, pinned below by SHA-256. It
reads no reference and no model's answer, so it cannot select on outcomes. It
covers both outputs, free_school_meals_eligible and
reduced_price_school_meals_eligible, and writes the study's supplementary
exclusions format ({"exclusions": [{scenario_id, variable, documentation}]}).

A cell is excluded when some reading the law leaves open can give another
answer than the engine for some value of what the stated facts leave open.
The readings, each a clause with its finding:

- guideline-year: 42 U.S.C. 1758(b)(1)(A) sets income guidelines for each
  July-to-June school year, so January to June 2026 use the 2025 HHS poverty
  guideline and July to December the 2026 one; the engine uses the 2026
  guideline all year (gov/usda/school_meals/state_free_income_limit.yaml:6-9).
- program-date: the parameter files date some programs within 2026 (CT, SC, NE,
  SD and HI from 2026-07-01); the engine reads every parameter at 2026-01-01.
- F3 (GA): the FY2026 appropriation (HB 68, item 155.4) pays reduced-price
  breakfast and lunch; the engine keeps GA false by reviewer decision
  (state_covers_reduced_price_copay.yaml:210-217).
- F4 (VA): Item 125, paragraph 39 funds divisions "to reduce or eliminate" the
  reduced-price charge; the engine keeps VA false (:643-652).
- F6 (WA): RCW 28A.235.135 makes breakfast and lunch free to every student of a
  public school that serves any of grades K-4 and has 30% or more students
  eligible for free or reduced-price meals; the engine has WA false
  (state_universal_free_meals.yaml:321-322). The school is not stated, so the
  clause reaches every WA household with someone aged 5 to 17.
- F2: income the engine's school-meal income (income/sources.yaml) leaves out,
  which 7 CFR 245.6(a)(5)(ii) counts or may count: support payments, farm,
  estate and partnership income, workers' compensation, disability benefits,
  capital gains and the rest of LEFT_OUT below, and state supplementary
  payments, which the engine leaves out of school-meal income whenever SSI is
  possible. Whether some of these are income is left open: the rule takes
  each between zero and its stated amount.
- LOSS: the engine nets counted losses (a rental or self-employment loss) into
  school-meal income; whether a loss offsets other income for school meals was
  not verified, so the rule takes it between netted and zero.
- F1: the engine counts is_head_start_eligible
  (school_meals/categorical_eligibility.yaml) over the whole SPM unit, so a
  member aged 3 to 5 who passes Head Start's own income test (on Head Start
  income alone) or whose family may get SSI makes every child free; 7 CFR 245.2
  and 42 U.S.C. 1758(b)(12)(A)(iii) cover only the child enrolled in Head Start.
- F1-status: the engine also spreads a member's foster, runaway or migrant
  status over the unit; 7 CFR 245.2 covers that child.
- N5: the engine compares a float32 ratio with float32 limits
  (school_meal_tier.py:38-44); an income within $1 of a limit counts both ways.

What the stated facts leave open: SNAP and TANF (computed; when either is
positive both the engine and the law make every child free, so the rule takes
neither), SSI (computed; at most 12 times the individual federal benefit rate
a person, gov/ssa/ssi/amount/individual.yaml), and modeled unemployment
compensation (computed in AL, NY, OK and PA from weeks_unemployed when no
compensation is stated; unbounded here). A household that states SNAP or TANF
receipt, FDPIR, or homelessness is categorically eligible in law and in the
engine, so none of its cells is excluded.

Every stated field must be in one of the tables below (COUNTED, LEFT_OUT,
COMPONENTS, OVERRIDDEN_BY, NOT_INCOME and the flag sets); an unclassified one
stops the rule. tests/test_school_meal_exclusions.py checks the logic,
and tests/test_v2_free_meal_definition.py checks the field table against the
engine and the words against the engine outside the rule.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import importlib.util
import itertools
import json
import math
import re
import sys
from dataclasses import dataclass, replace
from pathlib import Path

import yaml

RULE = "d2758"
ENGINE_VERSION = "2.90.4"
YEAR = 2026
FREE_OUTPUT = "free_school_meals_eligible"
REDUCED_OUTPUT = "reduced_price_school_meals_eligible"
OUTPUTS = (FREE_OUTPUT, REDUCED_OUTPUT)
# The wording treats everyone aged 5 to 17 as attending a public K-12 school.
SCHOOL_AGES = range(5, 18)
JANUARY = "2026-01-01"
JULY = "2026-07-01"
NEXT_YEAR = "2027-01-01"
N5_DOLLARS = 1.0
INF = math.inf

# The parameter files the rule reads, as policyengine-us 2.90.4 ships them.
PARAMETER_SHA256 = {
    "gov/usda/school_meals/state_universal_free_meals.yaml": "f365567a7bdbb1d30f6fde227b5462fc31d5c23606442639fe3b41e50e51cc6b",
    "gov/usda/school_meals/state_universal_free_breakfast.yaml": "ee081112920b1b04a514960d37aec7b363a70d839d021449bcc9e9a8a894aace",
    "gov/usda/school_meals/state_covers_reduced_price_copay.yaml": "3ec74d059550e44a5f4fab67aa6682a0eba55b2c81f19a117c1e79c04a778d61",
    "gov/usda/school_meals/state_covers_reduced_price_copay_breakfast_only.yaml": "2f89c71e19a9a98ed103fc24aa9e969ebe23337e8ceeaedb354f3e2138d4bdfb",
    "gov/usda/school_meals/state_covers_reduced_price_copay_lunch_only.yaml": "16389c9f2a31907c578d3a835b13045b18528e0b922d3f3bdd7aefec6b066c99",
    "gov/usda/school_meals/state_free_income_limit.yaml": "0e106fbfb66d564909f1ac54436eb59ed56d0557a0793a4e7c42ecb5925972e7",
    "gov/usda/school_meals/state_free_income_limit_breakfast_only.yaml": "7e0b3b81c7a50c0d69f8ac2e1f42e6bb04ce64c1ee268bf99da1459be28f5bb1",
    "gov/usda/school_meals/income/limit.yaml": "55e16f65e67c8f4be430b37ad31dc02aa8e157054cb74acc01fff05550fff8e1",
    "gov/usda/school_meals/income/sources.yaml": "b4354da07012b75430828fd1137906ed6f9d80caec233658712411a4ed02df86",
    "gov/usda/school_meals/categorical_eligibility.yaml": "792c9ae44f927cf67cacada61b1aebf2f6f794b1825aeb03c10a3e26bb3aeb67",
    "gov/hhs/fpg.yaml": "d845e4d9eb377964b53b2d618f0271246dd642fc1f7327a70aa45150f20450ae",
    "gov/hhs/head_start/age_range.yaml": "db5709e75854283df5dcb49ee5ce2a252697ff31c4a931af45bd8a1126973b9e",
    "gov/hhs/head_start/income/sources.yaml": "829211d0032185a5c93ad68b1dbec737dff648badc85c23086ed0db9132384ec",
    "gov/hhs/head_start/income_limit/statutory.yaml": "901316b48318ce38c626d1d20e644781a647d69252541c85ca07bf7271775b3d",
    "gov/hhs/head_start/income_limit/discretionary.yaml": "f85fc90522d57385aab16fa471e496836ec663018c4c98553c925b38dc207eeb",
    "gov/states/household/modeled_state_unemployment_compensation.yaml": "2622aad6c8b45ed6c3b0afd642acbc948c4c28090dac6081ab7bd0f4af69d1d2",
    "gov/ssa/ssi/amount/individual.yaml": "e500c3a587d6d2fc94cace4388e9a97cff18c0c9c7fb16a34a230b2ce6fb4b74",
    "gov/ssa/ssi/eligibility/aged_threshold.yaml": "6db6fb621418f1661eb7a4ddfbc65a81c238fcf2c76bbeb7a6db8d2778b41e0b",
}
STATE_PARAMETERS = (
    "state_universal_free_meals",
    "state_universal_free_breakfast",
    "state_covers_reduced_price_copay",
    "state_covers_reduced_price_copay_breakfast_only",
    "state_covers_reduced_price_copay_lunch_only",
    "state_free_income_limit",
    "state_free_income_limit_breakfast_only",
)
# The lists the field table below was written against; the rule stops if a
# parameter file's list differs.
SCHOOL_MEAL_SOURCES = (
    "employment_income",
    "self_employment_income",
    "sstb_self_employment_income",
    "dividend_income",
    "interest_income",
    "gi_cash_assistance",
    "child_support_received",
    "social_security",
    "ssi",
    "tanf",
    "general_assistance",
    "pension_income",
    "survivor_benefits",
    "financial_assistance",
    "miscellaneous_income",
    "veterans_benefits",
    "total_unemployment_compensation",
    "strike_benefits",
    "rental_income",
    "retirement_distributions",
    "educational_assistance",
)
CATEGORICAL_ROUTES = (
    "snap",
    "receives_snap",
    "tanf",
    "receives_tanf",
    "fdpir",
    "was_in_foster_care",
    "is_homeless",
    "is_runaway_child",
    "is_migratory_child",
    "is_head_start_eligible",
)
HEAD_START_SOURCES = (
    "employment_income",
    "self_employment_income",
    "total_unemployment_compensation",
    "pension_income",
    "military_service_income",
)
# Each modeled state UI program: its state and the stated input that sets its
# weeks (variables/gov/states/*/.../<program>.py; NJ and UT read their own
# weeks inputs, default 0).
MODELED_UI_WEEKS = {
    "al_ui": ("AL", "weeks_unemployed"),
    "nj_unemployment_insurance": ("NJ", "nj_unemployment_insurance_weeks_claimed"),
    "ny_ui": ("NY", "weeks_unemployed"),
    "ok_ui": ("OK", "weeks_unemployed"),
    "pa_uc": ("PA", "weeks_unemployed"),
    "ut_ui": ("UT", "ut_ui_weeks_unemployed"),
}

# Stated person inputs that feed the engine's school-meal income, by the
# income/sources.yaml entry each feeds (through its adds lists).
COUNTED = {
    "employment_income": "employment_income",
    "employment_income_before_lsr": "employment_income",
    "self_employment_income": "self_employment_income",
    "self_employment_income_before_lsr": "self_employment_income",
    "sstb_self_employment_income": "sstb_self_employment_income",
    "sstb_self_employment_income_before_lsr": "sstb_self_employment_income",
    "qualified_dividend_income": "dividend_income",
    "non_qualified_dividend_income": "dividend_income",
    "taxable_interest_income": "interest_income",
    "tax_exempt_interest_income": "interest_income",
    "gi_cash_assistance": "gi_cash_assistance",
    "child_support_received": "child_support_received",
    "social_security_dependents": "social_security",
    "social_security_disability": "social_security",
    "social_security_retirement": "social_security",
    "social_security_survivors": "social_security",
    "general_assistance": "general_assistance",
    "taxable_private_pension_income": "pension_income",
    "taxable_public_pension_income": "pension_income",
    "tax_exempt_private_pension_income": "pension_income",
    "tax_exempt_public_pension_income": "pension_income",
    "survivor_benefits": "survivor_benefits",
    "financial_assistance": "financial_assistance",
    "miscellaneous_income": "miscellaneous_income",
    "veterans_benefits": "veterans_benefits",
    "unemployment_compensation": "total_unemployment_compensation",
    "strike_benefits": "strike_benefits",
    "rental_income": "rental_income",
    "taxable_ira_distributions": "retirement_distributions",
    "taxable_401k_distributions": "retirement_distributions",
    "taxable_sep_distributions": "retirement_distributions",
    "taxable_403b_distributions": "retirement_distributions",
    "keogh_distributions": "retirement_distributions",
    "tax_exempt_ira_distributions": "retirement_distributions",
    "tax_exempt_401k_distributions": "retirement_distributions",
    "tax_exempt_sep_distributions": "retirement_distributions",
    "tax_exempt_403b_distributions": "retirement_distributions",
    "educational_assistance": "educational_assistance",
}
# Stated person inputs that feed Head Start's gross income
# (head_start/income/sources.yaml).
HEAD_START_COUNTED = frozenset(
    {
        "employment_income",
        "employment_income_before_lsr",
        "self_employment_income",
        "self_employment_income_before_lsr",
        "unemployment_compensation",
        "taxable_private_pension_income",
        "taxable_public_pension_income",
        "tax_exempt_private_pension_income",
        "tax_exempt_public_pension_income",
        "military_service_income",
    }
)
# Income the engine's school-meal income leaves out (F2). Each counts in the
# law's income anywhere between zero and its stated amount: some are income
# under 7 CFR 245.6(a)(5)(ii) (support payments, farm and estate income,
# workers' compensation, other cash income), and for others (capital gains,
# tax refunds, memo amounts) the rule leaves it open.
LEFT_OUT = frozenset(
    {
        "alimony_income",
        "collectibles_gain_or_loss",
        "csrs_retirement_pay",
        "debt_relief",
        "disability_benefits",
        "eitc_passive_income_also_in_earned_income",
        "estate_income",
        "farm_operations_income",
        "farm_rent_income",
        "gambling_winnings",
        "illicit_income",
        "long_term_capital_gains",
        "military_retirement_pay",
        "military_retirement_pay_survivors",
        "military_service_income",
        "non_sch_d_capital_gains",
        "partnership_s_corp_income",
        "passive_estate_income",
        "pension_survivors",
        "pfml_benefits",
        "qualified_bdc_income",
        "qualified_reit_and_ptp_income",
        "s770_active_fica_income",
        "s770_passive_se_income",
        "salt_refund_income",
        "section_1202_gain",
        "short_term_capital_gains",
        "ssi_reported",
        "state_or_federal_salary",
        "taxable_federal_pension_income",
        "taxable_roth_conversions",
        "total_disability_payments",
        "workers_compensation",
        # spm_unit input: energy assistance the engine does not count.
        "spm_unit_energy_subsidy",
    }
)
# Inputs the engine adds into another input only when that input is not
# stated, since a stated value replaces the formula (variables/input/
# employment_income.py, self_employment_income.py and
# sstb_self_employment_income.py each add <name>_before_lsr and a behavioral
# response). The scenario always states employment_income. When the other
# input is stated, the engine ignores the amount, and the rule takes it as
# left-out income; otherwise it is counted (COUNTED).
OVERRIDDEN_BY = {
    "employment_income_before_lsr": "employment_income",
    "self_employment_income_before_lsr": "self_employment_income",
    "sstb_self_employment_income_before_lsr": "sstb_self_employment_income",
}
# Parts of another stated amount (the engine's documentation or the prompt's
# label says so). A part adds nothing when one of its parents is stated;
# otherwise it is left-out income like LEFT_OUT.
COMPONENTS = {
    # prompts.py labels tip income as included in gross wages.
    "tip_income": ("employment_income",),
    # fsla_overtime_premium.py: "included in employment_income".
    "fsla_overtime_premium": ("employment_income",),
    "ga_rla_hourly_component_overtime": ("employment_income",),
    # schedule_d_capital_gain_distributions.py: "already included" in
    # long_term_capital_gains.
    "schedule_d_capital_gain_distributions": ("long_term_capital_gains",),
    "long_term_capital_gains_on_collectibles": ("long_term_capital_gains",),
    "long_term_capital_gains_on_small_business_stock": ("long_term_capital_gains",),
    # partnership_self_employment_net_earnings.py: "not an additional gross
    # income source separate from partnership_income".
    "partnership_self_employment_net_earnings": (
        "partnership_income",
        "partnership_s_corp_income",
    ),
    "partnership_se_income": ("partnership_income", "partnership_s_corp_income"),
    # partnership_s_corp_income.py adds partnership_income and s_corp_income.
    "partnership_income": ("partnership_s_corp_income",),
    "s_corp_income": ("partnership_s_corp_income",),
    "passive_partnership_s_corp_income": (
        "partnership_s_corp_income",
        "partnership_income",
        "s_corp_income",
    ),
    # farm_income.py: Schedule J income averaging, part of farm income.
    "farm_income": ("farm_operations_income",),
    "military_basic_pay": ("military_service_income",),
}
# Stated amounts that are not income in the engine's school-meal income or in
# the law's: expenses, assets, contributions, deductions, wage rates and hours,
# and the weeks inputs the modeled UI reads.
NOT_INCOME = frozenset(
    {
        "alimony_expense",
        "auto_loan_balance",
        "auto_loan_interest",
        "bank_account_assets",
        "bond_assets",
        "charitable_cash_donations",
        "charitable_non_cash_donations",
        "child_support_expense",
        "domestic_production_ald",
        "educator_expense",
        "employer_sponsored_insurance_premiums",
        "first_home_mortgage_balance",
        "first_home_mortgage_interest",
        "health_insurance_premiums",
        "health_insurance_premiums_without_medicare_part_b",
        "health_savings_account_ald",
        "home_mortgage_interest",
        "hourly_wage",
        "hours_worked_last_week",
        "household_vehicles_value",
        "investment_interest_expense",
        "nj_unemployment_insurance_weeks_claimed",
        "other_health_insurance_premiums",
        "other_medical_expenses",
        "over_the_counter_health_expenses",
        "pre_subsidy_care_expenses",
        "pre_subsidy_rent",
        "qualified_passenger_vehicle_loan_interest",
        "real_estate_taxes",
        "roth_401k_contributions_desired",
        "roth_ira_contributions_desired",
        "second_home_mortgage_balance",
        "second_home_mortgage_interest",
        "selected_marketplace_plan_benchmark_ratio",
        "self_employed_pension_contributions_desired",
        "spm_unit_pre_subsidy_childcare_expenses",
        "sstb_unadjusted_basis_qualified_property",
        "stock_assets",
        "student_loan_interest",
        "traditional_401k_contributions_desired",
        "traditional_ira_contributions_desired",
        "unadjusted_basis_qualified_property",
        "unreimbursed_business_employee_expenses",
        "ut_ui_weeks_unemployed",
        "w2_wages_from_qualified_business",
        "weeks_unemployed",
    }
)
SSI_STATUS_FLAGS = frozenset({"is_blind", "meets_ssi_disability_criteria", "receives_ssi"})
STATUS_FLAGS = frozenset({"was_in_foster_care", "is_runaway_child", "is_migratory_child"})
RECEIPT_FLAGS = frozenset({"receives_snap", "receives_tanf"})
HEAD_START_FLAGS = frozenset(
    {
        "head_start_uses_discretionary_income_limit",
        "head_start_applies_housing_cost_adjustment",
    }
)
# Flags that reach the school-meal tiers only through SNAP, TANF, SSI or
# unemployment compensation eligibility, which the rule already leaves open
# (the engine's other school-meal income sources are inputs).
OTHER_FLAGS = frozenset(
    {
        "attends_eligible_educational_institution_for_american_opportunity_credit",
        "has_american_opportunity_credit_1098_t_or_exception",
        "has_american_opportunity_credit_institution_ein",
        "has_champva_health_coverage_at_interview",
        "has_esi",
        "has_indian_health_service_coverage_at_interview",
        "has_other_means_tested_health_coverage_at_interview",
        "is_disabled",
        "is_enrolled_at_least_half_time_for_american_opportunity_credit",
        "is_incapable_of_self_care",
        "is_paid_hourly",
        "is_pregnant",
        "is_pursuing_credential_for_american_opportunity_credit",
        "is_self_employed",
        "is_separated",
        "is_snap_abawd_discretionary_exempt",
        "is_surviving_spouse",
        "is_tax_unit_head",
        "is_tax_unit_spouse",
        "is_unmarried_partner_of_household_head",
        "receives_housing_assistance",
        "receives_wic",
        "takes_up_ssi_if_eligible",
    }
)

FACTORS = (
    "guideline-year",
    "program-date",
    "F3",
    "F4",
    "F6",
    "F2",
    "LOSS",
    "F1",
    "F1-status",
    "N5",
)
CLAUSES = {
    "guideline-year": (
        "guideline year: 42 U.S.C. 1758(b)(1)(A) sets the income guidelines for "
        "each July-to-June school year, so January to June 2026 use the 2025 HHS "
        "poverty guideline; the engine compares 2026 income with the 2026 "
        "guideline all year (state_free_income_limit.yaml:6-9)"
    ),
    "program-date": (
        "program date: a state program the engine's parameter files date within "
        "2026 (CT, SC, NE, SD, HI from 2026-07-01) applies to part of the year; "
        "the engine reads every parameter at 2026-01-01"
    ),
    "F3": (
        "F3 Georgia: the FY2026 appropriation (HB 68, item 155.4) pays "
        "reduced-price breakfast and lunch, and the engine notes FY2027 (HB 974); "
        "the engine keeps GA false by reviewer decision "
        "(state_covers_reduced_price_copay.yaml:210-217)"
    ),
    "F4": (
        "F4 Virginia: Appropriation Act Item 125, paragraph 39 funds divisions "
        "'to reduce or eliminate' the reduced-price charge; the engine keeps VA "
        "false as a modeling choice (state_covers_reduced_price_copay.yaml:643-652)"
    ),
    "F6": (
        "F6 Washington: RCW 28A.235.135 makes breakfast and lunch free to every "
        "student of a public school serving any of grades K-4 with 30% or more "
        "students eligible for free or reduced-price meals; the school is not "
        "stated and the engine has WA false (state_universal_free_meals.yaml:321-322)"
    ),
    "F2": (
        "F2 income left out: the engine's school-meal income "
        "(income/sources.yaml) leaves out {fields}, which 7 CFR 245.6(a)(5)(ii) "
        "counts or may count"
    ),
    "LOSS": (
        "counted loss: the engine nets {fields} below zero into school-meal "
        "income; whether a loss offsets other income for school meals is open"
    ),
    "F1": (
        "F1 Head Start: a member aged 3 to 5 may be Head Start-eligible in the "
        "engine (Head Start income at or under the guideline, or possible SSI), "
        "and the engine counts is_head_start_eligible over the whole unit "
        "(school_meals/categorical_eligibility.yaml); 7 CFR 245.2 and 42 U.S.C. "
        "1758(b)(12)(A)(iii) cover only the child enrolled in Head Start"
    ),
    "F1-status": (
        "F1 status: the engine spreads a member's foster, runaway or migrant "
        "status over the unit (school_meals/categorical_eligibility.yaml); "
        "7 CFR 245.2 covers that child"
    ),
    "N5": (
        "N5 limit: income within $1 of a limit, where the engine's float32 ratio "
        "(school_meal_tier.py:38-44) can fall either side"
    ),
}


class UnclassifiedField(ValueError):
    """A stated field the rule has no classification for."""


# Parameters ------------------------------------------------------------------

_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def _number(text) -> float:
    return float(str(text).replace("_", ""))


def _boolean(text) -> bool:
    value = str(text).strip().lower()
    if value in ("true", "1"):
        return True
    if value in ("false", "0"):
        return False
    raise ValueError(f"not a boolean: {text!r}")


def _series(node: dict, parse) -> list[tuple[str, object]]:
    out = []
    for key, value in node.items():
        if not _DATE.match(str(key)):
            continue
        if isinstance(value, dict):
            value = value["value"]
        out.append((str(key), parse(value)))
    return sorted(out)


def _at(series: list[tuple[str, object]], instant: str):
    value = None
    for start, item in series:
        if start <= instant:
            value = item
    if value is None:
        raise ValueError(f"no value at {instant}")
    return value


@dataclass(frozen=True)
class Programs:
    """One state's school-meal programs at an instant, as the parameter files
    give them."""

    universal_meals: bool
    universal_breakfast: bool
    copay_both: bool
    copay_breakfast: bool
    copay_lunch: bool
    free_limit: float
    free_limit_breakfast: float
    federal_free: float
    federal_reduced: float


@dataclass(frozen=True)
class RuleParameters:
    state: dict
    federal: dict
    guidelines: dict
    head_start_ages: tuple[float, float]
    head_start_statutory: float
    head_start_discretionary: float
    modeled_ui: tuple[str, ...]
    ssi_individual_monthly: float
    ssi_aged_threshold: float
    sha256: dict

    def programs(self, state: str, instant: str) -> Programs:
        def get(name):
            return _at(self.state[name][state], instant)

        return Programs(
            universal_meals=get("state_universal_free_meals"),
            universal_breakfast=get("state_universal_free_breakfast"),
            copay_both=get("state_covers_reduced_price_copay"),
            copay_breakfast=get("state_covers_reduced_price_copay_breakfast_only"),
            copay_lunch=get("state_covers_reduced_price_copay_lunch_only"),
            free_limit=get("state_free_income_limit"),
            free_limit_breakfast=get("state_free_income_limit_breakfast_only"),
            federal_free=_at(self.federal["FREE"], instant),
            federal_reduced=_at(self.federal["REDUCED"], instant),
        )

    def change_dates(self, state: str) -> list[str]:
        """Dates within 2026, after January 1, at which a program the household's
        state has, or the federal limits, change."""
        dates = set()
        for name in STATE_PARAMETERS:
            dates |= {start for start, _ in self.state[name][state]}
        for series in self.federal.values():
            dates |= {start for start, _ in series}
        return sorted(d for d in dates if JANUARY < d < NEXT_YEAR)

    def guideline(self, year: int, state: str, size: int) -> float:
        group = state if state in ("AK", "HI") else "CONTIGUOUS_US"
        first, additional = self.guidelines[year][group]
        return first + additional * (size - 1)


def default_parameter_root() -> Path:
    spec = importlib.util.find_spec("policyengine_us")
    if spec is None or not spec.submodule_search_locations:
        raise FileNotFoundError(
            "policyengine-us is not installed; pass the parameter folder of "
            f"policyengine-us {ENGINE_VERSION}"
        )
    return Path(list(spec.submodule_search_locations)[0]) / "parameters"


def load_parameters(root: Path | None = None) -> RuleParameters:
    """Read the pinned parameter files; refuse any that differ from 2.90.4's."""
    root = Path(root) if root is not None else default_parameter_root()
    raw = {}
    sha = {}
    for relative, expected in PARAMETER_SHA256.items():
        data = (root / relative).read_bytes()
        digest = hashlib.sha256(data).hexdigest()
        if digest != expected:
            raise ValueError(
                f"{root / relative} is not policyengine-us {ENGINE_VERSION}'s "
                f"(sha256 {digest})"
            )
        sha[relative] = digest
        raw[relative] = yaml.load(data.decode("utf-8"), Loader=yaml.BaseLoader)

    meals = "gov/usda/school_meals/"
    state = {}
    for name in STATE_PARAMETERS:
        node = raw[f"{meals}{name}.yaml"]
        parse = _number if "limit" in name else _boolean
        state[name] = {
            key: _series(value, parse)
            for key, value in node.items()
            if re.fullmatch(r"[A-Z]{2}", str(key))
        }
    limits = raw[f"{meals}income/limit.yaml"]
    federal = {
        tier: _series(limits[tier]["values"], _number) for tier in ("FREE", "REDUCED")
    }
    lists = {
        "sources": f"{meals}income/sources.yaml",
        "categorical": f"{meals}categorical_eligibility.yaml",
        "head_start": "gov/hhs/head_start/income/sources.yaml",
    }
    expected_lists = {
        "sources": SCHOOL_MEAL_SOURCES,
        "categorical": CATEGORICAL_ROUTES,
        "head_start": HEAD_START_SOURCES,
    }
    for key, relative in lists.items():
        value = tuple(_at(_series(raw[relative]["values"], list), JANUARY))
        if value != expected_lists[key]:
            raise ValueError(f"{relative} lists {value}, not the rule's list")

    fpg = raw["gov/hhs/fpg.yaml"]
    guidelines = {}
    for year in (2025, 2026):
        guidelines[year] = {
            group: (
                _at(_series(fpg["first_person"][group], _number), f"{year}-01-01"),
                _at(_series(fpg["additional_person"][group], _number), f"{year}-01-01"),
            )
            for group in ("CONTIGUOUS_US", "AK", "HI")
        }

    brackets = raw["gov/hhs/head_start/age_range.yaml"]["brackets"]
    eligible = [
        (
            _at(_series(b["threshold"], _number), JANUARY),
            _at(_series(b["amount"], _boolean), JANUARY),
        )
        for b in brackets
    ]
    eligible.sort()
    ages = [
        (low, eligible[i + 1][0] if i + 1 < len(eligible) else INF)
        for i, (low, flag) in enumerate(eligible)
        if flag
    ]
    if len(ages) != 1:
        raise ValueError("the Head Start age range is not one band")

    modeled = tuple(
        _at(
            _series(
                raw["gov/states/household/modeled_state_unemployment_compensation.yaml"][
                    "values"
                ],
                list,
            ),
            JANUARY,
        )
    )
    unknown = set(modeled) - set(MODELED_UI_WEEKS)
    if unknown:
        raise ValueError(f"modeled UI programs the rule does not know: {unknown}")

    return RuleParameters(
        state=state,
        federal=federal,
        guidelines=guidelines,
        head_start_ages=ages[0],
        head_start_statutory=_at(
            _series(
                raw["gov/hhs/head_start/income_limit/statutory.yaml"]["values"], _number
            ),
            JANUARY,
        ),
        head_start_discretionary=_at(
            _series(
                raw["gov/hhs/head_start/income_limit/discretionary.yaml"]["values"],
                _number,
            ),
            JANUARY,
        ),
        modeled_ui=modeled,
        ssi_individual_monthly=_at(
            _series(raw["gov/ssa/ssi/amount/individual.yaml"]["values"], _number),
            JANUARY,
        ),
        ssi_aged_threshold=_at(
            _series(
                raw["gov/ssa/ssi/eligibility/aged_threshold.yaml"]["values"], _number
            ),
            JANUARY,
        ),
        sha256=sha,
    )


# Stated facts ------------------------------------------------------------------


@dataclass(frozen=True)
class Facts:
    """What the rule reads from a household's stated facts."""

    scenario_id: str
    state: str
    size: int
    school_age: bool
    flagged_school_age: bool
    unflagged_school_age: bool
    any_status_flag: bool
    categorical: str | None
    counted: float
    counted_losses: float
    loss_fields: tuple[str, ...]
    left_out_low: float
    left_out_high: float
    left_out_fields: tuple[str, ...]
    ssi_people: int
    modeled_ui: bool
    head_start_age: bool
    head_start_income: float
    head_start_discretionary: bool
    head_start_housing: bool


def _people(scenario: dict) -> list[dict]:
    return list(scenario.get("adults", [])) + list(scenario.get("children", []))


def _stated(value) -> bool:
    return value is not None and value is not False and value != 0


def facts_from_scenario(scenario: dict, parameters: RuleParameters) -> Facts:
    """Classify every stated field; stop on one the rule does not know."""
    if int(scenario.get("year", YEAR)) != YEAR:
        raise ValueError(f"{scenario['id']}: the rule is for {YEAR}")
    if scenario.get("country", "us") != "us":
        raise ValueError(f"{scenario['id']}: the rule is for US households")
    state = scenario["state"]
    people = _people(scenario)
    group_inputs = {}
    for entity in ("tax_unit_inputs", "spm_unit_inputs", "household_inputs"):
        group_inputs.update(scenario.get(entity) or {})

    counted = 0.0
    losses = 0.0
    loss_fields = set()
    left_low = 0.0
    left_high = 0.0
    left_fields = set()
    head_start_income = 0.0
    ssi_people = 0
    modeled_ui = False
    head_start_age = False
    school_age = flagged = unflagged = any_status = False
    low_age, high_age = parameters.head_start_ages
    ui_programs = {
        MODELED_UI_WEEKS[program][0]: MODELED_UI_WEEKS[program][1]
        for program in parameters.modeled_ui
    }

    def classify(name, value, own):
        nonlocal counted, losses, left_low, left_high
        if isinstance(value, bool):
            if name in (
                SSI_STATUS_FLAGS
                | STATUS_FLAGS
                | RECEIPT_FLAGS
                | HEAD_START_FLAGS
                | OTHER_FLAGS
                | {"is_homeless"}
            ):
                return
            raise UnclassifiedField(f"{scenario['id']}: flag {name}")
        if not isinstance(value, (int, float)):
            raise UnclassifiedField(f"{scenario['id']}: field {name}={value!r}")
        amount = float(value)
        if name in OVERRIDDEN_BY and OVERRIDDEN_BY[name] in own:
            if amount:
                left_low += min(0.0, amount)
                left_high += max(0.0, amount)
                left_fields.add(name)
            return
        if name in COUNTED:
            counted += amount
            if amount < 0:
                losses += amount
                loss_fields.add(name)
            return
        kind = name
        if name in COMPONENTS:
            if any(_stated(own.get(parent)) for parent in COMPONENTS[name]):
                return
            kind = "component"
        if name in LEFT_OUT or kind == "component":
            if amount:
                left_low += min(0.0, amount)
                left_high += max(0.0, amount)
                left_fields.add(name)
            return
        if name in NOT_INCOME or name == "fdpir":
            return
        raise UnclassifiedField(f"{scenario['id']}: field {name}")

    for person in people:
        age = int(person["age"])
        own = {"employment_income": person.get("employment_income", 0.0)}
        own.update(person.get("inputs", {}))
        for name, value in own.items():
            classify(name, value, own)
            overridden = name in OVERRIDDEN_BY and OVERRIDDEN_BY[name] in own
            if (
                name in HEAD_START_COUNTED
                and not overridden
                and not isinstance(value, bool)
            ):
                head_start_income += float(value)
        status = any(own.get(flag) is True for flag in STATUS_FLAGS)
        any_status |= status
        if age in SCHOOL_AGES:
            school_age = True
            flagged |= status
            unflagged |= not status
        if low_age <= age < high_age:
            head_start_age = True
        if own.get("takes_up_ssi_if_eligible") is not False and (
            age >= parameters.ssi_aged_threshold
            or any(own.get(flag) is True for flag in SSI_STATUS_FLAGS)
            or _stated(own.get("ssi_reported"))
        ):
            ssi_people += 1
        weeks_input = ui_programs.get(state)
        if (
            weeks_input
            and _stated(own.get(weeks_input))
            and not _stated(own.get("unemployment_compensation"))
        ):
            modeled_ui = True
    for name, value in group_inputs.items():
        classify(name, value, group_inputs)

    categorical = None
    for flag in ("receives_snap", "receives_tanf", "is_homeless"):
        if group_inputs.get(flag) is True:
            categorical = flag
    if _stated(group_inputs.get("fdpir")):
        categorical = "fdpir"

    return Facts(
        scenario_id=str(scenario["id"]),
        state=state,
        size=len(people),
        school_age=school_age,
        flagged_school_age=flagged,
        unflagged_school_age=unflagged,
        any_status_flag=any_status,
        categorical=categorical,
        counted=counted,
        counted_losses=losses,
        loss_fields=tuple(sorted(loss_fields)),
        left_out_low=left_low,
        left_out_high=left_high,
        left_out_fields=tuple(sorted(left_fields)),
        ssi_people=ssi_people,
        modeled_ui=modeled_ui,
        head_start_age=head_start_age,
        head_start_income=head_start_income,
        head_start_discretionary=group_inputs.get(
            "head_start_uses_discretionary_income_limit"
        )
        is True,
        head_start_housing=group_inputs.get("head_start_applies_housing_cost_adjustment")
        is True,
    )


# Tiers and answers ---------------------------------------------------------------

FREE, REDUCED, PAID = "FREE", "REDUCED", "PAID"


@dataclass(frozen=True)
class Limits:
    """A reading's income limits in dollars for the household's size."""

    free_both: float
    reduced: float
    free_breakfast: float | None

    def breakpoints(self) -> list[float]:
        points = {self.free_both, self.reduced}
        if self.free_breakfast is not None:
            points.add(self.free_breakfast)
        return sorted(points)


def limits_for(programs: Programs, guideline: float, shift: float = 0.0) -> Limits:
    return Limits(
        free_both=max(programs.federal_free, programs.free_limit) * guideline + shift,
        reduced=programs.federal_reduced * guideline + shift,
        free_breakfast=(
            programs.free_limit_breakfast * guideline + shift
            if programs.free_limit_breakfast > 0
            else None
        ),
    )


def meal_tiers(income: float, programs: Programs, limits: Limits) -> tuple[str, str]:
    """Breakfast and lunch tiers with no categorical route: school_meal_tier,
    school_meal_breakfast_tier and school_meal_lunch_tier's logic."""
    reduced_band = income <= limits.reduced
    both_free = (
        income <= limits.free_both
        or programs.universal_meals
        or (reduced_band and programs.copay_both)
    )
    both = FREE if both_free else REDUCED if reduced_band else PAID
    breakfast_free = (
        both == FREE
        or programs.universal_breakfast
        or (both == REDUCED and programs.copay_breakfast)
        or (limits.free_breakfast is not None and income <= limits.free_breakfast)
    )
    breakfast = FREE if breakfast_free else REDUCED if both == REDUCED else PAID
    lunch_free = both == FREE or (both == REDUCED and programs.copay_lunch)
    lunch = FREE if lunch_free else REDUCED if both == REDUCED else PAID
    return breakfast, lunch


def answer(
    output: str,
    income: float,
    programs: Programs,
    limits: Limits,
    facts: Facts,
    whole_unit_categorical: bool,
) -> int:
    """The output for one income: 1 if a child aged 5 to 17 gets a free meal
    (free output) or a meal at the reduced price (reduced output)."""
    if not facts.school_age:
        return 0
    if whole_unit_categorical:
        return int(output == FREE_OUTPUT)
    tiers = meal_tiers(income, programs, limits)
    if output == FREE_OUTPUT:
        return int(facts.flagged_school_age or (facts.unflagged_school_age and FREE in tiers))
    return int(facts.unflagged_school_age and REDUCED in tiers)


# Intervals: (low, low_open, high, high_open) -----------------------------------


def _intersect(a, b):
    lo, lo_open = max((a[0], a[1]), (b[0], b[1]), key=lambda x: (x[0], x[1]))
    hi, hi_open = min((a[2], not a[3]), (b[2], not b[3]), key=lambda x: (x[0], x[1]))
    return (lo, lo_open, hi, not hi_open)


def _empty(a) -> bool:
    return a[0] > a[2] or (a[0] == a[2] and (a[1] or a[3]))


def _pieces(points: list[float]):
    """The pieces (a, b] of the line the limits cut it into, each with a point
    where the answer is the piece's."""
    edges = [-INF] + sorted(set(points)) + [INF]
    for low, high in zip(edges, edges[1:]):
        piece = (low, True, high, high == INF)
        point = high if high != INF else (low + 1 if low != -INF else 0.0)
        yield piece, point


def _plus(a, low: float, high: float):
    """a + [low, high]."""
    return (a[0] + low, a[1], a[2] + high, a[3] or high == INF)


# The rule --------------------------------------------------------------------------


def _law_readings(facts: Facts, parameters: RuleParameters, factors) -> list:
    starts = {JANUARY, JULY}
    if "program-date" in factors:
        starts |= set(parameters.change_dates(facts.state))
    readings = []
    for start in sorted(starts):
        instant = start if "program-date" in factors else JANUARY
        year = 2025 if ("guideline-year" in factors and start < JULY) else 2026
        programs = parameters.programs(facts.state, instant)
        options = [programs]
        if facts.state == "GA" and "F3" in factors:
            options.append(replace(programs, copay_both=True))
        if facts.state == "VA" and "F4" in factors:
            options.append(replace(programs, copay_both=True))
        if facts.state == "WA" and "F6" in factors:
            options.append(replace(programs, universal_meals=True))
        guideline = parameters.guideline(year, facts.state, facts.size)
        for option in options:
            reading = (option, limits_for(option, guideline))
            if reading not in readings:
                readings.append(reading)
    return readings


def _head_start_categorical(facts: Facts, parameters: RuleParameters, factors, guideline):
    if "F1" not in factors or not facts.head_start_age:
        return {False}
    strict = facts.head_start_discretionary
    share = (
        parameters.head_start_discretionary
        if strict
        else parameters.head_start_statutory
    )
    low = -INF if facts.head_start_housing else facts.head_start_income
    high = INF if facts.modeled_ui else facts.head_start_income
    shifts = (-N5_DOLLARS, N5_DOLLARS) if "N5" in factors else (0.0,)
    possible = set()
    for shift in shifts:
        limit = share * guideline + shift
        if low < limit or (low == limit and not strict):
            possible.add(True)
        if high > limit or (high == limit and strict):
            possible.add(False)
    if facts.ssi_people:
        possible.add(True)
    return possible


def can_differ(
    facts: Facts, parameters: RuleParameters, output: str, factors=FACTORS
) -> bool:
    """Whether a reading among those the factors allow can give another answer
    than the engine, for some value of what the stated facts leave open."""
    factors = frozenset(factors)
    if not facts.school_age or facts.categorical:
        return False
    guideline = parameters.guideline(2026, facts.state, facts.size)
    engine_programs = parameters.programs(facts.state, JANUARY)
    shifts = (-N5_DOLLARS, N5_DOLLARS) if "N5" in factors else (0.0,)
    ssi_cap = facts.ssi_people * 12 * parameters.ssi_individual_monthly
    high = INF if facts.modeled_ui else facts.counted + ssi_cap
    engine_range = (facts.counted, False, high, high == INF)
    low_extra = facts.left_out_low if "F2" in factors else 0.0
    high_extra = facts.left_out_high if "F2" in factors else 0.0
    if "F2" in factors and facts.ssi_people:
        high_extra = INF  # state supplementary payments
    if "LOSS" in factors:
        high_extra -= facts.counted_losses
    readings = _law_readings(facts, parameters, factors)
    status_spread = "F1-status" in factors and facts.any_status_flag

    for head_start in _head_start_categorical(facts, parameters, factors, guideline):
        whole_unit = head_start or status_spread
        for shift in shifts:
            engine_limits = limits_for(engine_programs, guideline, shift)
            engine_pieces = (
                [((-INF, True, INF, True), 0.0)]
                if whole_unit
                else list(_pieces(engine_limits.breakpoints()))
            )
            for piece, point in engine_pieces:
                incomes = _intersect(piece, engine_range)
                if _empty(incomes):
                    continue
                engine = answer(
                    output, point, engine_programs, engine_limits, facts, whole_unit
                )
                law_incomes = _plus(incomes, low_extra, high_extra)
                for programs, limits in readings:
                    for law_piece, law_point in _pieces(limits.breakpoints()):
                        if _empty(_intersect(law_piece, law_incomes)):
                            continue
                        law = answer(output, law_point, programs, limits, facts, False)
                        if law != engine:
                            return True
    return False


def applicable_factors(facts: Facts, parameters: RuleParameters) -> tuple[str, ...]:
    """The factors that can matter for this household."""
    out = ["guideline-year", "N5"]
    if parameters.change_dates(facts.state):
        out.append("program-date")
    if facts.state == "GA":
        out.append("F3")
    if facts.state == "VA":
        out.append("F4")
    if facts.state == "WA":
        out.append("F6")
    if facts.left_out_fields or facts.ssi_people:
        out.append("F2")
    if facts.loss_fields:
        out.append("LOSS")
    if facts.head_start_age:
        out.append("F1")
    if facts.any_status_flag:
        out.append("F1-status")
    return tuple(f for f in FACTORS if f in out)


def causes(facts: Facts, parameters: RuleParameters, output: str) -> list[tuple[str, ...]]:
    """The minimal sets of clauses that exclude the cell (empty if none)."""
    factors = applicable_factors(facts, parameters)
    if not can_differ(facts, parameters, output, factors):
        return []
    found: list[tuple[str, ...]] = []
    for size in range(1, len(factors) + 1):
        for subset in itertools.combinations(factors, size):
            if any(set(smaller) <= set(subset) for smaller in found):
                continue
            if can_differ(facts, parameters, output, subset):
                found.append(subset)
    return found


def _clause_text(name: str, facts: Facts) -> str:
    text = CLAUSES[name]
    if name == "F2":
        fields = list(facts.left_out_fields)
        if facts.ssi_people:
            fields.append("state supplementary payments (SSI is possible)")
        text = text.format(fields=", ".join(fields))
    if name == "LOSS":
        text = text.format(fields=", ".join(facts.loss_fields))
    return text


def documentation(facts: Facts, found: list[tuple[str, ...]]) -> str:
    sets = "; or ".join(" + ".join(subset) for subset in found)
    named = sorted({name for subset in found for name in subset}, key=FACTORS.index)
    details = " | ".join(_clause_text(name, facts) for name in named)
    return (
        f"{RULE} rule (stated facts and policyengine-us {ENGINE_VERSION} parameter "
        f"files only): some reading can give another answer than the engine through "
        f"{sets}. {details}"
    )


def exclusions(scenarios: list[dict], parameters: RuleParameters) -> list[dict]:
    out = []
    for scenario in scenarios:
        facts = facts_from_scenario(scenario, parameters)
        for output in OUTPUTS:
            found = causes(facts, parameters, output)
            if found:
                out.append(
                    {
                        "scenario_id": facts.scenario_id,
                        "variable": output,
                        "documentation": documentation(facts, found),
                        "rule": RULE,
                        "clauses": [list(subset) for subset in found],
                    }
                )
    return out


# Command line ------------------------------------------------------------------------


def load_set(path: Path) -> list[dict]:
    """A household set's scenarios.csv (a folder or the file)."""
    path = Path(path)
    if path.is_dir():
        path = path / "scenarios.csv"
    csv.field_size_limit(sys.maxsize)
    with path.open(newline="", encoding="utf-8") as handle:
        return [json.loads(row["scenario_json"]) for row in csv.DictReader(handle)]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--set", action="append", required=True, type=Path)
    parser.add_argument("--parameters", type=Path, default=None)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(argv)
    parameters = load_parameters(args.parameters)
    scenarios = [scenario for path in args.set for scenario in load_set(path)]
    found = exclusions(scenarios, parameters)
    rule_path = Path(__file__).resolve()
    payload = {
        "rule": RULE,
        "engine": f"policyengine-us {ENGINE_VERSION}",
        "rule_sha256": hashlib.sha256(rule_path.read_bytes()).hexdigest(),
        "parameter_sha256": parameters.sha256,
        "households": len(scenarios),
        "exclusions": found,
    }
    args.out.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    print(f"{len(found)} cells excluded among {len(scenarios)} households")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
