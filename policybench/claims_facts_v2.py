"""Who claims benefits and files returns."""

from .fact_spec_v2 import FactSpec, Key, Settled, Value, person_facts


def _all(entity, value, *names):
    return {(entity, name): value for name in names}


def _children(h):
    return any(row.get("age", 99) < 19 for row in person_facts(h).values())


# Cash from a state or county that the engine works out by itself and counts for SNAP:
# policyengine_us/parameters/gov/usda/snap/income/sources/unearned_spm_unit.yaml. What
# stays is TANF and Massachusetts's cash aid for people who are old or disabled.
RELIEF = (
    "ca_ala_general_assistance",
    "ca_cc_general_assistance",
    "ca_marin_general_relief",
    "ca_oc_general_relief",
    "ca_riv_general_relief",
    "ca_sbd_general_relief",
    "ca_scc_general_assistance",
    "ca_sf_caap",
    "ca_smc_general_assistance",
    "dc_gac",
    "dc_power",
    "la_general_relief",
    "la_general_relief_rent_contribution",
    "ny_safety_net_assistance",
    "wa_rca",
    "wa_sfa",
)
FACTS: tuple[FactSpec, ...] = ()
ALWAYS = (
    Settled(
        "Everybody applies for each benefit that is asked about below and that they "
        "qualify for, and gets it for every month of 2026 in which they qualify.",
        _all(
            "person",
            True,
            "takes_up_basic_health_program_if_eligible",
            "takes_up_chip_if_eligible",
            "takes_up_csfp_if_eligible",
            "takes_up_early_head_start_if_eligible",
            "takes_up_head_start_if_eligible",
            "takes_up_medicaid_if_eligible",
            "takes_up_medicare_if_eligible",
            "takes_up_medicare_part_d_if_eligible",
            "takes_up_part_d_lis_if_eligible",
            "takes_up_ssi_if_eligible",
            "takes_up_wic_if_eligible",
        )
        | _all(
            "spm_unit",
            True,
            "takes_up_school_meals_if_eligible",
            "takes_up_snap_if_eligible",
            "takes_up_tanf_if_eligible",
        )
        | _all("tax_unit", True, "takes_up_aca_if_eligible"),
    ),
    Settled(
        "Whoever gets cash under Temporary Assistance for Needy Families does the work "
        "or training that the program asks for.",
        about=_children,
    ),
    # The agency chooses the placement.
    Settled(
        "Any paid placement in Wisconsin Works is a community service job.",
        about=lambda h: h.state == "WI" and _children(h),
    ),
    Settled(
        "Apart from Medicare, nobody got any benefit that is asked about below before "
        "2026. But treat the three months in three years for which adults can get SNAP "
        "without enough work as used up before 2026, whoever they are.",
        _all(
            "person",
            False,
            "has_chip_health_coverage_at_interview",
            "has_medicaid_health_coverage_at_interview",
            "receives_medicaid",
            "receives_ssi",
            "receives_wic",
            "ssi_section_1619a_continuing_recipient",
        )
        | _all(
            "spm_unit",
            False,
            "receives_snap",
            "receives_tanf",
            "was_calworks_recipient",
        ),
    ),
    Settled(
        "Whoever gets SSI also gets what the state adds to it. Nobody is approved for "
        "care or other services for which a state adds more. People who are old, blind "
        "or disabled get the state's own cash aid for them if they qualify. "
        "Nobody gets general assistance, general relief or any other benefit that is "
        "neither listed above nor asked about below.",
        {
            ("person", "general_assistance"): 0.0,
            ("person", "ca_in_home_supportive_services"): 0.0,
            ("person", "ca_state_disability_insurance"): 0.0,
            ("person", "is_enrolled_in_ccdf"): False,
        }
        | _all("spm_unit", 0.0, *RELIEF),
    ),
    Settled(
        "Alaska pays nobody in the home its Permanent Fund dividend.",
        {("person", "takes_up_ak_permanent_fund_dividend_if_eligible"): False},
        about=lambda h: h.state == "AK",
    ),
    Settled(
        "Nobody got the premium tax credit in advance, and nobody has to pay back a "
        "credit from an earlier year.",
        {
            ("person", "aca_advance_ptc_paid_on_eligible_estimate"): False,
            ("tax_unit", "excess_advance_ptc_repayment"): 0.0,
            ("tax_unit", "recapture_of_investment_credit"): 0.0,
        },
    ),
    Settled(
        "Apart from what is written here, nothing from an earlier year changes the "
        "taxes for 2026.",
        {
            ("person", "oh_section_179_expense_add_back"): 0.0,
            ("tax_unit", "va_business_interest_deduction_recovery"): 0.0,
        },
    ),
    Settled(
        "Everybody files an income tax return if the law asks for it or if it brings "
        "money back, and not otherwise. They claim each deduction and credit that they "
        "can. Where they have a choice, they take what leaves the lowest tax after "
        "credits. Spouses file together.",
        _all(
            "tax_unit",
            True,
            "would_file_if_eligible_for_refundable_credit",
            "takes_up_eitc",
            "takes_up_dc_ptc",
        )
        | _all("tax_unit", False, "would_file_taxes_voluntarily"),
    ),
)
INPUTS: tuple[tuple[str, str], ...] = ()


def problems(h) -> list[str]:
    return []


def sentences(h, names) -> list[str]:
    return []


def engine_inputs(h) -> dict[Key, Value]:
    return {}
