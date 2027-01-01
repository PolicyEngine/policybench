"""Which answers depend on a fact the next US question leaves open?"""

from collections import defaultdict
from dataclasses import dataclass

import numpy as np

from . import answers_v2, household_facts_v2
from .engine_situation_v2 import (
    december_data,
    december_system,
    published_system,
    situation,
)
from .fact_spec_v2 import EARNED
from .family_facts_v2 import CARE
from .spending_facts_v2 import PROPERTY
from .work_facts_v2 import JOB

ESTIMATES = {
    "county": "County of residence from FIPS or the first county in the state.",
    "combined_sales_tax_rate": "Locality rate, sometimes from a state average.",
    "local_sales_tax": "Local sales tax paid from the optional tables.",
    "state_sales_tax": "State sales tax paid from the optional tables.",
    "estimated_care_and_support_costs": "Living costs from poverty guidelines.",
    "medicare_irmaa_magi_two_years_prior": "Earlier income from current income.",
    "self_employed_health_insurance_employer_plan_eligible": (
        "Subsidized plan access from a worker's or spouse's job coverage."
    ),
}

ABSENT = "No such payment, receipt or transaction was mentioned."
TABLE = (
    "With actual_state_and_local_sales_tax and major_purchase_sales_tax zero, "
    "this is the engine's optional table calculation."
)
# From the states' own lists for 2025 or 2026: Alabama's Schedule OC, Ohio's Schedule of
# Credits, New Mexico's PIT-CR, Oklahoma's Schedule 511-C, Michigan's MI-1040 lines 18
# and 19, Kentucky's Form 740 line 31, Mississippi's Form 80-105 line 26, for the tax
# that a partnership or corporation paid. North Dakota and New Hampshire have none. The
# real homes are drawn only after a second look at every state's list.
LISTED = (
    "The engine doesn't work these out. Each one on the state's list needs a cost, a "
    "gift, an investment, a certificate or a status that the text doesn't mention."
)
STATUS = "The text gives nobody this status, and what isn't written isn't the case."
AT_HOME = "Everybody lives in the home all year, and no home is a facility."
RECIPIENT = (
    "known_faults_v2 leaves out homes where a recipient of cash aid has other rules."
)
EARLIER_YEAR = "The text says that nothing from an earlier year changes the taxes."
CARE_IS_PAID = (
    "The text says what each child's care cost, and that nobody helps to pay for it."
)
YEARLY = "Without an entry for a month the engine takes the fact for the year."
COVERED = {
    "aca_take_up_draw": "Engine sampling instead of takes_up_aca_if_eligible.",
    "county": "The question gives the county and sets county_fips.",
    "local_sales_tax": TABLE,
    "state_sales_tax": TABLE,
    "charitable_cash_donations_50_pct_orgs": (
        "All cash gifts in charitable_cash_donations went to public charities."
    ),
    "charitable_non_cash_donations_50_pct_orgs": (
        "All goods in charitable_non_cash_donations went to public charities."
    ),
    "qualified_passenger_vehicle_loan_interest": (
        "Each borrower's qualified_passenger_vehicle_loan_interest_person is set."
    ),
    "medicaid_tax_dependent_exception_non_custodial_parent": (
        "Every dependent lives with the filer (lives_with_claiming_taxpayer)."
    ),
    **dict.fromkeys(
        ("de_wilmington_nonresident_earnings", "ny_yonkers_nonresident_earnings"),
        "All jobs are in the home locality identified by place_fips.",
    ),
    "self_employed_health_insurance_employer_plan_eligible": (
        "The text says who has a job's plan, and that no employer offers another."
    ),
    "or_federal_pension_subtraction": (
        "Every workplace pension is private (taxable_private_pension_income)."
    ),
    **dict.fromkeys(
        ("csrs_retirement_pay", "taxable_federal_pension_income"),
        "Every workplace pension is private.",
    ),
    **dict.fromkeys(
        ("roth_401k_contributions_desired", "traditional_401k_contributions_desired"),
        "The text gives what was paid in, and the engine then takes that.",
    ),
    "state_or_federal_salary": (
        "Every employer is a private company, or for a teacher a local public school."
    ),
    "eitc_passive_income_also_in_earned_income": (
        "Who has earnings from a partnership works there (works_in_the_business)."
    ),
    **dict.fromkeys(
        (
            # Oklahoma lets a family take the earnings of the year before for its EITC,
            # and counts the EITC paid in the year as income for two other credits.
            "ok_gross_income_federal_eitc_received",
            "ok_gross_income_state_eitc_received",
            "pre_tax_contributions_last_year",
            "self_employment_income_last_year",
        ),
        EARLIER_YEAR,
    ),
    "me_affordability_payment_subtraction_reported": (
        "The text says that nobody got a benefit that it doesn't list, so none of this "
        "payment is in the federal income."
    ),
    **dict.fromkeys(
        (
            "al_ssp_care_setting",
            "al_ssp_living_arrangement",
            "ky_ssp_category",
            "nc_sa_care_setting",
            "or_ssp_category",
            "wi_ssi_e_certified",
        ),
        "Nobody is approved for care or services for which the state adds more to SSI.",
    ),
    "nm_business_sale_net_capital_gain": (
        "What was sold was shares on a stock exchange, and no business."
    ),
    "wi_school_property_tax_credit_marital_status": (
        "The text says who is married, and every couple lives and files together. The "
        "engine takes everybody else for unmarried."
    ),
    "ct_amt": (
        "Only for those who owe the federal alternative minimum tax (C.G.S. 12-700a), "
        "where known_faults_v2 leaves the home out."
    ),
    **dict.fromkeys(
        (
            "ct_ssp_has_therapeutic_diet",
            "fl_tca_has_verified_pregnancy_work_restriction",
            "is_deaf",
            "is_deceased",
            "is_migratory_child",
            "is_runaway_child",
            # Vermont helps with the care of older children under a court's supervision.
            "is_under_court_supervision",
            "md_tca_child_support_noncooperation",
            "oh_has_taken_oh_lump_sum_credits",
            "ok_ssp_is_excluded",
            # Somebody whom the state has put outside the family's case.
            "ri_works_is_excluded_from_assistance_unit",
            # For a child who left a hospital or a home with less SSI.
            "ssi_resource_deeming_waiver",
        ),
        STATUS,
    ),
    **dict.fromkeys(
        ("separate_filer_itemizes", "separate_filer_spouse_exemption_eligible"),
        "Spouses file together, and nobody has one outside the home.",
    ),
    "hi_required_to_itemize": (
        "Spouses file together, everybody is a citizen, and no return is for a part of "
        "the year."
    ),
    # These only set what a state pays for a child's care, or a fee that it allows.
    **dict.fromkeys(
        (
            "childcare_attending_days_per_month",
            "childcare_days_per_week",
            "childcare_hours_per_day",
            "co_ccap_aggregate_childcare_for_eligible_children",
            "co_ccap_child_has_authorized_care",
            "co_quality_rating_of_child_care_facility",
            "meets_ccdf_activity_test",
            "tx_ccs_care_schedule",
            "tx_ccs_provider_full_day_charge",
        ),
        CARE_IS_PAID,
    ),
    # The text gives the facts and not how the law counts them.
    **dict.fromkeys(
        (
            "business_is_qualified",
            "self_employment_income_would_be_qualified",
            "sstb_self_employment_income_would_be_qualified",
        ),
        "The text says what each business does, and 26 CFR 1.199A-5(b)(2) says which "
        "services don't qualify in full.",
    ),
    "rental_income_would_be_qualified": (
        "The text gives the hours, the log, the books, the statement and the tenants "
        "that make a rental a business (Rev. Proc. 2019-38, sections 3.03 and 3.05)."
    ),
    **dict.fromkeys(
        ("fl_tca_received_cash_assistance", "ia_fip_is_recipient"), RECIPIENT
    ),
    "ia_fip_months_since_application": "Nobody got cash aid before 2026.",
    **dict.fromkeys(
        (
            "mt_tanf_has_verified_child_support",
            "mt_tanf_verified_child_support",
            "wv_works_in_secondary_school",
        ),
        YEARLY,
    ),
    "ri_works_secondary_school_exit_month": "Nobody's schooling changes in 2026.",
    "az_charitable_credit_exclusion_non_50_pct": "All gifts went to public charities.",
    "ny_inflation_refund_credit": "New York paid it in 2025.",
    "adopted_this_year": (
        "The text says that nothing else happened, such as an adoption."
    ),
    **dict.fromkeys(
        (
            "ak_resides_in_assisted_living_home",
            "ak_ssp_excluded_institutional_setting",
            "ca_in_medical_care_facility",
            "ct_ssp_resides_in_boarding_home",
            "dc_ossp_in_adult_foster_care",
            "de_ssp_living_arrangement",
            "fl_oss_community_care_type",
            "fl_oss_program_track",
            "ga_ssp_in_nursing_home_or_institutionalized_hospice",
            "hi_oss_care_facility_type",
            "ia_ssa_care_additional_deductions",
            "ia_ssa_care_initial_partial_month",
            "ia_ssa_care_partial_month_days",
            "ia_ssa_rcf_daily_rate",
            "in_out_of_home_care_facility",
            "in_resides_in_licensed_residential_facility",
            "in_resides_in_unlicensed_residential_facility",
            "is_in_adult_residential_care",
            "md_paa_living_arrangement",
            "me_ssp_living_arrangement",
            "mi_ssp_living_arrangement",
            "mt_ssp_payment_category",
            "nc_sa_partial_month_days",
            "ne_aabd_alternate_living_arrangement",
            "nj_ssp_care_setting",
            "nv_oss_care_setting",
            "ny_ssp_care_setting",
            "oh_rss_certified",
            "oh_rss_partial_month_days",
            "or_ssp_partial_month_days",
            "pa_ssp_care_home",
            "ri_ssp_certified_residential_care",
            "sd_ssp_care_died_or_transferred",
            "sd_ssp_care_joint_entry",
            "sd_ssp_care_partial_month_days",
            "sd_ssp_care_setting",
            "sd_ssp_care_single_entry",
            "va_ag_allowable_income_exclusions",
            "va_ag_certified",
            "va_ag_facility_rate",
            "va_ag_is_joint_initial_month",
            "va_ag_partial_month_days",
            "vt_aabd_care_setting",
        ),
        AT_HOME,
    ),
    **dict.fromkeys(
        (
            "al_non_refundable_credits",
            "al_refundable_credits",
            "ky_refundable_credits",
            "mi_non_refundable_credits",
            "ms_refundable_credits",
            "nd_refundable_credits",
            "nh_refundable_credits",
            "nj_non_refundable_credits",
            "nm_non_refundable_credits",
            "oh_refundable_credits",
            "ok_other_adjustments",
        ),
        LISTED,
    ),
    **dict.fromkeys(
        (
            "after_school_expenses",
            "al_other_federal_payment_credits",
            "az_charitable_credit_contributions_paid_after_year_end",
            "az_families_tax_rebate_subtraction_reported",
            "boarder_income",
            "ct_chet_contributions",
            "ct_chet_eligible_carryforward",
            "ct_funeral_honor_guard_compensation",
            "ct_licensed_family_child_care_homes",
            "fdpir",
            "in_healthcare_sharing_deduction",
            "in_nol",
            "in_nol_add_back",
            "in_tax_add_back",
            "ks_personal_property_taxes",
            "mi_qualifying_moving_expense_adjustment",
            "military_basic_pay",
            "mn_personal_property_taxes",
            "non_public_school_tuition",
            "ny_safety_net_assistance_received",
            "oh_owf_verified_private_adult_care",
            "roomer_income",
            "savers_credit_relevant_able_distributions",
            "ssi_resource_deeming_excluded_military_resources",
            "va_529_plan_carryforward",
            "va_national_guard_pay",
            "va_utility_interconnect_upgrade_expenses",
            "vt_2017_itemized_deduction_addback",
            "wy_ssp_gambling_winnings_deductions",
            "wy_ssp_monthly_gambling_winnings",
        ),
        ABSENT,
    ),
    **dict.fromkeys(
        (
            "az_530a_distribution",
            "casualty_loss",
            "claim_of_right_repayment",
            "early_withdrawal_penalty",
            "estate_income_net_investment_income_adjustment",
            "estate_royalty_income",
            "foreign_earned_income_exclusion_allocable_deductions",
            "foreign_earned_income_exclusion_amount",
            "foreign_earned_income_exclusion_disallowed_deductions",
            "foreign_housing_deduction",
            "form_4972_lumpsum_distributions",
            "home_mortgage_points",
            "homeowners_association_fees",
            "ia_farm_capital_gain",
            "illicit_income",
            "is_barred_from_american_opportunity_credit_due_to_improper_claims",
            "k12_tuition_and_fees",
            "keogh_distributions",
            "military_retirement_pay",
            "military_retirement_pay_survivors",
            "military_service_income",
            "mortgage_insurance_premiums",
            "ny_geothermal_energy_system_credit_carryover",
            "ny_qualified_geothermal_energy_system_expenditures",
            "ny_qualified_solar_energy_systems_equipment_expenditures",
            "other_limited_miscellaneous_deductions",
            "other_net_gain",
            "pension_survivors",
            "refundable_payroll_tax_credit",
            "roth_403b_contributions_desired",
            "second_residence_mortgage_insurance_premiums",
            "second_residence_mortgage_points",
            "self_employed_pension_contributions_desired",
            "tax_exempt_401k_distributions",
            "tax_exempt_403b_distributions",
            "tax_exempt_public_pension_income",
            "tax_exempt_sep_distributions",
            "tax_preparation_fees",
            "tax_unit_stillborn_children",
            "taxable_public_pension_income",
            "taxable_roth_conversions",
            "taxable_sep_distributions",
            "traditional_403b_contributions_desired",
        ),
        ABSENT,
    ),
}


# What a partnership pays somebody for work isn't business income (26 CFR
# 1.199A-3(b)(2)(ii)(I)), and a partner's share of the profit is. The text doesn't say
# which of them a partner got for work.
FOR_WORK = ("partnership_self_employment_net_earnings",)
# Settled as none, unless one of these facts has a value that starts so. Then the input
# could mean something that the text doesn't say, and it's tried like the others.
BUSINESS = (
    "self_employment_income",
    "sstb_self_employment_income",
    "partnership_income",
)
# The text doesn't say whether what a worker buys for the job is for a school.
SUPPLIES = ("educator_expense", "unreimbursed_business_employee_expenses")
# These states count property only as somebody reports it, and don't say here what of it
# is exempt.
REPORTED = (
    "ia_fip_available_real_estate_equity",
    "ia_fip_exempt_real_estate_equity",
    "ms_tanf_reported_real_estate_equity",
    "nd_tanf_reported_real_estate_equity",
    "nm_works_countable_non_liquid_resources",
    "wv_works_countable_real_estate_equity",
    "wy_power_countable_real_estate_equity",
    "wy_power_nonexempt_parcel_equities",
)
# These go by how ill somebody is, or by who gives care at home. Who needs help every
# day could have a claim to more.
HELP = "is_incapable_of_self_care"
IMPAIRED = (
    *("is_blind", "is_disabled", HELP, "is_permanently_and_totally_disabled"),
    "meets_ssi_disability_criteria",
)
HELPED = ("ia_ssa_category", "il_aabd_is_bedfast")
# What these add goes by who else lives in the home and who pays for what. The text
# settles it for somebody who lives alone.
ALONE = {
    "ct_ssp_lives_with_others",
    "ia_ssa_category",
    "ma_state_living_arrangement",
    "nh_ssp_has_essential_person",
    "vt_aabd_ep_level",
}
ACCOUNTS = ("bank_account_assets", "bond_assets", "stock_assets")
# The record gives these for the year, and for some homes the engine asks for the year
# before too. The text says that nobody got cash aid then, and that nothing from an
# earlier year changes the taxes. Hawaii would look there for weeks of work that count
# for its insurance against illness. Nothing else goes by last year's age.
YEAR_BEFORE = {
    "age",
    "health_savings_account_payroll_contributions",
    "pre_tax_health_insurance_premiums",
    "receives_tanf",
    "roth_401k_contributions",
    "traditional_401k_contributions",
    "weeks_worked",
}
UNLESS = {
    "partnership_s_corp_income_would_be_qualified": (FOR_WORK, ""),
    **dict.fromkeys(REPORTED, (tuple(PROPERTY), "")),
    **dict.fromkeys(HELPED, ((HELP,), "")),
    # A dollar a month for whoever has Medicare and full Medicaid and still has too much
    # for the state's help with Medicare's premium. Without care that Medicaid approves,
    # only disabled people who work can have all of it.
    "ia_ssa_smme_coverage_eligible": (EARNED, ""),
    # Aid to the Blind goes to people in their own homes.
    "mo_ssp_living_arrangement": (("is_blind",), ""),
    # Only from April, and only for a month without the state's help for child care.
    "nd_tanf_work_child_care_expenses": ((CARE,), ""),
    "cost_of_attending_college": (("schooling",), "college"),
    # A credit for money given to foster care charities that the state approved.
    "ms_charitable_contributions_to_qualifying_foster_care_organizations": (
        ("charitable_cash_donations",),
        "",
    ),
    # The text calls a stepchild that, and everybody else's parents are their own.
    "mo_tanf_parent_1_is_biological_or_adoptive": (("relation",), "stepchild"),
    "mo_tanf_parent_2_is_biological_or_adoptive": (("relation",), "stepchild"),
    "net_premium_tax_credit": (("coverage",), "marketplace"),
    # Renting out property of one's own is no business there (Adm. Code 11-502(d)).
    "nyc_unincorporated_business_credit": (BUSINESS, ""),
    "oh_educator_expense_deduction_person": (SUPPLIES, ""),
    "spm_unit_pre_subsidy_childcare_expenses": (
        ("pre_subsidy_childcare_expenses",),
        "",
    ),
    "va_educator_expenses": (SUPPLIES, ""),
}


UNTRIED = {
    "ia_fip_birth_date": "FIP falls back to annual age, fixed by the text.",
    "ia_fip_qualified_entry_date": "Citizens have no FIP immigration waiting period.",
    "il_tanf_lpr_admission_date": "Everybody is a citizen.",
    "mt_tanf_immigration_screen_date": "Everybody is a citizen.",
    "mt_tanf_qualified_status_date": "Everybody is a citizen.",
    "mt_tanf_us_entry_date": "Everybody is a citizen.",
    "ri_pregnancy_end_date": (
        "Nobody is pregnant, and under_12_months_postpartum is set for each baby's "
        "mother, which is enough for the state's longer Medicaid."
    ),
    "block_geoid": "Only picks the rate that combined_sales_tax_rate tries.",
    "tax_unit_id": "A label for the tax unit already specified by its members.",
    "medicaid_claiming_tax_unit_id": "The dependent's claimant is already specified.",
    "state_fips": "The state is fixed by state_code and the county FIPS prefix.",
    "orr_eligibility_date": "WA refugee assistance excludes US citizens.",
    "social_security_retirement_source": "The text gives reported retirement benefits.",
    "social_security_disability_source": "The text gives reported disability benefits.",
    "social_security_survivors_source": "The text gives reported survivor benefits.",
    "social_security_dependents_source": "The text gives reported dependent benefits.",
    "social_security_retirement_data_year": "No earlier survey year is projected.",
    "social_security_retirement_data_year_age": "No survey age is carried forward.",
    "social_security_retirement_data_year_reported": "Benefits are for 2026 itself.",
}


SNAPSHOT = "medicaid_ltss_couple_countable_resources_at_first_institutionalization"
LATE = {
    "ia_ssa_dependent_countable_income": (
        "Counts only for a certified dependent, which a trial of ia_ssa_category shows."
    ),
    "has_long_distance_medical_travel_for_medicaid_ce": (
        "No grant of a medical travel hardship exception is described."
    ),
    "ny_geothermal_energy_system_service_date": "No geothermal system was installed.",
    "ny_geothermal_lease_years_elapsed": "There is no geothermal lease to date.",
    "ny_qualified_geothermal_lease_total_payments": "No geothermal lease was paid.",
    SNAPSHOT + "_explicit_marker": "Set by the engine when a snapshot is supplied.",
    SNAPSHOT + "_precision_residual": "Rounding remainder of that same snapshot.",
    "aca_take_up_reference_coshare": "Only used with a simulated ACA take-up draw.",
    "aca_take_up_reference_net_premium_share": "Only prices simulated ACA take-up.",
    "aca_take_up_reference_probability": "The home specifies actual ACA take-up.",
    "ne_school_readiness_credit_child_care_worker_rating": (
        "Nobody works in child care so no worker qualifies for the credit."
    ),
}


# A state's own adjustments of income, for transactions that no home should have. The
# real homes are drawn only after every state's own list was compared with the text.
ADJUSTMENTS = ("_other_additions", "_other_subtractions")
# Without local sales taxes, so that the state's rate is the whole rate.
ONE_RATE = "CT DC DE IN KY MA MD ME MI MT NH NJ OR RI".split()


@dataclass(frozen=True)
class Trial:
    name: str
    member: str
    value: object


@dataclass
class Move:
    trial: Trial
    changes: dict[str, tuple[float, float]]


def _home(h):
    inputs = household_facts_v2.engine_inputs(h)
    return situation(h, inputs, published_system().variables)


def _sides():
    """The two kinds of answer, with the system and the data that the key takes them
    from."""
    return (
        ("money", published_system(), lambda home: home),
        ("bool", december_system(), december_data),
    )


BLANK = {"count", "empty_array", "filled_array", "full", "np", "zeros"}
BLANK |= {"bool", "float32", "float64", "int32"}


def _blank(v, year) -> bool:
    """Whether a formula reads nothing and gives only zero or no.

    The engine gives such a formula to some monthly inputs, so that an entry for one
    month isn't carried on to the next. They are inputs all the same.
    """
    formula = v.get_formula(str(year))
    if formula is None:
        return False
    code = formula.__code__
    said = {c for c in code.co_consts if not isinstance(c, tuple)}
    return set(code.co_names) <= BLANK and said - {formula.__doc__, None} <= {0}


def _traced_simulation():
    from policyengine_us import Simulation

    # Each search has its own set, shared with clones and nested branches.
    class Traced(Simulation):
        requested = set()

        def get_holder(self, variable_name):
            if self.trace:
                self.requested.add(variable_name)
            return super().get_holder(variable_name)

    return Traced


def _inputs(sim, home, year):
    seen = defaultdict(set)
    for node in sim.tracer.browse_trace():
        seen[node.name].add(str(node.period))
    supplied = {k for group in home.values() for row in group.values() for k in row}
    # Some intended inputs (including immigration status) fall back to a
    # formula when omitted. The topics declare these even if the writer slips.
    expected = set(ESTIMATES)
    for topic in household_facts_v2.TOPICS:
        expected.update(name for _, name in topic.INPUTS)
        for rule in topic.ALWAYS:
            expected.update(name for _, name in rule.inputs)
    missing = {}
    for name in sorted(seen.keys() | sim.requested):
        v = sim.tax_benefit_system.variables[name]
        # A holder check alone counts for raw inputs. For computed values
        # supplying an input would only replace the engine's own result.
        if (v.formulas or v.adds or v.subtracts) and (
            name not in seen or not (name in expected or _blank(v, year))
        ):
            continue
        if name in sim.input_variables and name not in supplied:
            continue  # Engine-generated inputs, e.g. employment_income_before_lsr.
        periods = seen.get(name) or {str(year)}
        if v.definition_period == "eternity":
            periods = {"ETERNITY"}
        elif v.definition_period == "year":
            periods = {p[:4] for p in periods}
        elif v.definition_period == "month":
            for p in tuple(periods):
                if len(p) == 4:
                    periods.remove(p)
                    periods.update(f"{p}-{i:02}" for i in range(1, 13))
        for member, row in home[v.entity.plural].items():
            given = set(map(str, row.get(name, {})))
            gaps = periods - given
            if gaps:
                # One trial covers the whole year, preserving supplied months.
                if v.definition_period == "month":
                    years = {p[:4] for p in gaps}
                    gaps = {f"{y}-{i:02}" for y in years for i in range(1, 13)} - given
                missing.setdefault(name, {})[member] = gaps
    return missing


def _trace(h, names, home, kind, system):
    sim = _traced_simulation()(situation=home, tax_benefit_system=system)
    sim.trace = True
    before = answers_v2.values(h, names, sim, kind)
    missing = _inputs(sim, home, h.year)
    return before, {k: sim.tax_benefit_system.variables[k] for k in missing}, missing


def reads(h, names):
    """Unset names and their engine definitions, including side calculations."""
    home, found = _home(h), {}
    for kind, system, data in _sides():
        found |= _trace(h, names, data(home), kind, system)[1]
    return found


def others(v):
    # Other Social Security calculation routes require separate earnings records.
    if (
        v.name in UNTRIED
        or v.name.endswith("_id")
        or (v.name.startswith("social_security_") and v.name.endswith("_source"))
    ):
        return ()
    if v.value_type is bool:
        if v.formulas:
            return (False, True)
        return (not v.default_value,)
    if hasattr(v, "possible_values"):
        # A formula can select a non-default choice. Include the default too.
        return tuple(
            x.name for x in v.possible_values if v.formulas or x != v.default_value
        )
    if v.name in ("snap_alien_qualifying_quarters", "ssi_qualifying_quarters_earnings"):
        return (1, 41)
    if v.name == "social_security_birth_month":
        return (1, 12)
    if v.name == "current_pregnancy_month":
        return (1, 7, 9)
    if v.name == "ne_school_readiness_credit_child_care_worker_rating":
        return (0, 1, 2, 3, 4, 5)
    if v.name == "co_quality_rating_of_child_care_facility":
        return (1, 3, 5)
    if v.unit == "hour":
        return (1, 6, 13, 18) if v.name == "childcare_hours_per_day" else (1, 100)
    if v.unit == "day":
        return (1, 7)
    if v.unit == "days":
        return (1, 28)
    if v.unit == "year":
        return (0, 1, 10, 16)
    if v.unit == "kW":
        return (0.25, 2)
    if v.value_type is int:
        # Some rules end after four months, and others after a year.
        return (1, 4, 12) if "months" in v.name else (1, 3)
    if v.value_type is float:
        if v.unit == "/1":
            return (0, 0.25, 0.75, 1)
        if v.name == "head_start_compulsory_school_age":
            # No state requires school before the age of five, except of children in
            # Iowa's state preschool, and the text puts nobody in one (National Center
            # for Education Statistics, State Education Practices, table 5.1).
            return (5, 7)
        if v.unit not in (None, "currency-USD"):
            return (1, 3)
        # What somebody owns is one amount, also where it's asked by the month.
        return (100, 30000) if v.definition_period == "month" else (1200, 30000)
    return ()


def _axes(people, count):
    """Repeat the whole situation, shifting every nonzero link by the same step."""
    return [
        dict(
            name=key,
            period=str(period),
            index=i,
            count=count,
            min=value,
            max=value + (count - 1) * len(people),
        )
        for i, row in enumerate(people.values())
        for key in ("person_id", "parent_1_id", "parent_2_id")
        for period, value in row[key].items()
        if value
    ]


def _simulation(home, trials, variables, missing, system):
    edits = defaultdict(list)
    for i, trial in enumerate(trials):
        if trial:
            members = list(home[variables[trial.name].entity.plural])
            index = i * len(members) + members.index(trial.member)
            value = trial.value
            if isinstance(value, str):
                value = variables[trial.name].possible_values[value].index
            for period in missing[trial.name][trial.member]:
                edits[trial.name, period].append((index, value))
    estimates = {}
    for (name, period), rows in edits.items():
        v = variables[name]
        if v.formulas or v.adds or v.subtracts:
            indices, values = zip(*rows, strict=True)
            estimates[name, period] = np.array(indices), np.array(values)

    class Copies(_traced_simulation()):
        # A situation input replaces a formula for every row. Keep the formula
        # live everywhere except the rows testing that estimate.
        def _run_formula(self, variable, population, period):
            result = super()._run_formula(variable, population, period)
            key = variable.name, str(period)
            if key in estimates:
                if np.ndim(result):
                    result = result.copy()
                else:  # A formula can give one number for everybody.
                    result = np.full(population.count, result, variable.dtype)
                indices, values = estimates[key]
                result[indices] = values
            return result

    axes = {"axes": [_axes(home["people"], len(trials))]}
    sim = Copies(situation=home | axes, tax_benefit_system=system)
    for (name, period), rows in edits.items():
        existing = sim.get_array(name, period)
        if existing is None and (name, period) in estimates:
            continue
        holder = sim.get_holder(name)
        data = holder.default_array() if existing is None else existing.copy()
        for index, value in rows:
            data[index] = value
        sim.set_input(name, period, data)
    return sim


def moves(h, names):
    """Return the moves and the names for which there was no sensible trial.

    Money moves under the published rules and a yes or no under December's, as in the
    key.
    """
    home, found, untried = _home(h), {}, {}
    for kind, system, data in _sides():
        new, left = _search(h, names, data(home), kind, system)
        untried |= dict.fromkeys(left)
        for trial, changes in new.items():
            found.setdefault(trial, {}).update(changes)
    return [Move(trial, changes) for trial, changes in found.items()], list(untried)


def _search(h, names, home, kind, system):
    before, variables, missing = _trace(h, names, home, kind, system)
    trials = [None]
    untried = []
    for name, v in variables.items():
        # The text settles these. Some can't take every value either: Indiana's local
        # tax has no rate for the other 3,000 counties.
        if covered(h, name):
            continue
        choices = outside_rate(h) if name == "combined_sales_tax_rate" else others(v)
        if not choices:
            untried.append(name)
        for member in missing[name]:
            trials.extend(Trial(name, member, value) for value in choices)
    trials.append(None)
    sim = _simulation(home, trials, variables, missing, system)
    ids = sim.calculate("person_id", h.year)
    if len(set(ids)) != len(ids):
        raise ValueError("Repeated person identifiers")
    sim.trace = True
    changes = defaultdict(dict)
    for key, (answer, person, _) in answers_v2.asked(h, names).items():
        if answer.kind != kind:
            continue
        total = 0
        for name in answer.variables:
            v = sim.tax_benefit_system.variables[name]
            last = v.definition_period == "month" and answer.kind == "bool"
            result = sim.calculate(name, f"{h.year}-12" if last else h.year)
            rows = np.asarray(result, dtype=float).reshape(len(trials), -1)
            total += rows[:, h.people.index(person)] if person else rows.sum(axis=1)
        if answer.kind == "bool":
            total = (total > 0).astype(float)
        if total[0] != before[key] or total[-1] != before[key]:
            raise ValueError(f"Unchanged copies disagree on {key}")
        for i in np.flatnonzero(abs(total - before[key]) > 0.005):
            changes[i][key] = before[key], float(total[i])
    late = _inputs(sim, home, h.year).keys() - variables.keys()
    untried.extend(sorted(late))
    return {trials[i]: changes[i] for i in sorted(changes)}, untried


def outside_rate(h):
    """The sales tax rate outside every place, where these homes are.

    With the county alone the engine takes the county's average rate. Without local
    rates of its own it takes the state's, and others show whether it matters. The
    highest one is meant to be more than any place has.
    """
    from policyengine_us.tools.local_sales_tax_rates import locality_sales_tax_rates

    if h.state == "HI":  # The state takes 4 percent and a county at most 0.5.
        return (0.05,)
    outside = locality_sales_tax_rates(h.year).outside_places
    county = h.facts["household", (), "county_fips"].value
    return (float(outside[county]),) if county in outside.index else (0.05, 0.10, 0.15)


def covered(h, name) -> bool:
    """Whether the text settles an input, or it's another state's."""
    from policyengine_us.system import system
    from policyengine_us.tools.local_sales_tax_rates import locality_sales_tax_rates

    state = system.variables[name].defined_for
    if state in household_facts_v2.STATES and state != h.state:
        return True
    county = h.facts.get(("household", (), "county_fips"))
    counties = {
        "in_smc": {"06081"},
        "in_nyc": {"36005", "36047", "36061", "36081", "36085"},
    }.get(state)
    if counties and county is not None and county.value not in counties:
        return True
    if name == "combined_sales_tax_rate":
        # Outside every place the rate can go by the census block, which the text lacks.
        # Elsewhere the engine has no local rates and takes the state's rate alone.
        official = locality_sales_tax_rates(h.year).state.index
        place = h.facts.get(("household", (), "place_fips"))
        return h.state in ONE_RATE or (
            h.state in official and place is not None and place.value != "none"
        )
    if (name, h.state) in (
        ("ia_fip_reported_caretaker_role", "IA"),
        ("in_out_of_home_care_facility", "CA"),
        ("mi_ssp_living_arrangement", "MI"),
        ("mo_tanf_is_non_parent_caretaker", "MO"),
    ):
        # The state adds more, or less, to the SSI of a child whom another takes in, or
        # has other rules of cash aid for whoever does that.
        minors = {
            who[0]
            for (_, who, key), fact in h.facts.items()
            if key == "age" and fact.value < 19
        }
        # Whom the text calls a stepchild is that of the first person. Iowa's engine
        # takes that one for a parent.
        step = {
            (h.people[0], who[0])
            for (_, who, key), fact in h.facts.items()
            if key == "relation" and fact.value == "stepchild"
        }
        if step and h.state == "IA":
            return False
        return minors <= {child for _, child in set(h.parent_of) - step}
    if name == "business_is_sstb":
        # Health, law, the arts and some other services. The text names the work of
        # everybody in business. Tips from a job in such a business, the employer's
        # too, can't be deducted (26 U.S.C. 224(d)(2)). Restaurants, hotels and taxis
        # aren't any (26 CFR 1.199A-5(b)), and a bartender could work at a theater.
        return all(
            any(word in fact.value for word in ("hotel", "pizza", "restaurant", "taxi"))
            for (_, _, key), fact in h.facts.items()
            if key == JOB
        )
    if name == "ri_works_is_case_head":
        # Meant for parents who are minors themselves. The engine takes anybody whom the
        # input names. Nobody is pregnant.
        parents = {parent for parent, _ in h.parent_of}
        return all(
            fact.value >= 20
            for (_, who, key), fact in h.facts.items()
            if key == "age" and who[0] in parents
        )
    if name == "wy_power_reported_cash_assets":
        # Less can count than the accounts hold, such as pay from the same month. Up to
        # the limit that matters only beside other land, which is tried for itself.
        limit = system.parameters(f"{h.year}-01-01").gov.states.wy.dfs.power.resources
        return limit.limit >= sum(
            fact.value for (_, _, key), fact in h.facts.items() if key in ACCOUNTS
        )
    if (name, h.state) == ("spm_unit_pre_subsidy_childcare_expenses", "TX"):
        return True  # Counts only beyond what the text gives for each child.
    if name in YEAR_BEFORE:
        return any(key[2] == name for key in household_facts_v2.engine_inputs(h))
    if name == "ia_fip_receives_state_supplementary_assistance":
        # Iowa adds to the SSI of people who are old, blind or disabled.
        return not any(
            fact.value >= 65 if key == "age" else fact.value and key in IMPAIRED
            for (_, _, key), fact in h.facts.items()
        )
    if name in ALONE:
        if len(h.people) > 1:
            return False
        if name not in UNLESS:
            return True
    if name in UNLESS:
        facts, start = UNLESS[name]
        return not any(
            key in facts and fact.value and str(fact.value).startswith(start)
            for (_, _, key), fact in h.facts.items()
        )
    return name in COVERED or name.endswith(ADJUSTMENTS)


def unsaid(h, names):
    """The moves by inputs that the text leaves open. A home with any can't be used."""
    found, untried = moves(h, names)
    for name in untried:
        if name not in UNTRIED and name not in LATE:
            found.append(Move(Trial(name, "", None), {}))
    return [m for m in found if not covered(h, m.trial.name)]
