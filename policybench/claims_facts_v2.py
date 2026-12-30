"""Who claims benefits and files returns. The same in every home."""

from .fact_spec_v2 import FactSpec, Key, Value


def _all(entity, value, *names):
    return {(entity, name): value for name in names}


FACTS: tuple[FactSpec, ...] = ()
ALWAYS = (
    (
        "Everybody applies for each benefit that they qualify for, and gets it for "
        "every month of 2026 in which they qualify.",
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
    (
        "Apart from Medicare, nobody got any of these benefits before 2026, and nobody "
        "gets a child care subsidy.",
        _all(
            "person",
            False,
            "is_enrolled_in_ccdf",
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
    (
        "Nobody gets general assistance in cash from a state or a county.",
        {
            ("person", "general_assistance"): 0.0,
            ("spm_unit", "ny_safety_net_assistance"): 0.0,
        },
    ),
    (
        "Nobody got the premium tax credit in advance, and nobody owes money for an "
        "earlier year's taxes.",
        {
            ("person", "aca_advance_ptc_paid_on_eligible_estimate"): False,
            ("tax_unit", "excess_advance_ptc_repayment"): 0.0,
            ("tax_unit", "recapture_of_investment_credit"): 0.0,
        },
    ),
    (
        "A health worker found that everybody who is pregnant, gave birth in the past "
        "year or is under five eats too little of what they need.",
        _all("person", True, "is_wic_at_nutritional_risk"),
    ),
    (
        "Everybody files each income tax return that the law asks for or that brings "
        "money back, and claims each deduction and credit that they can. Spouses file "
        "together.",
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
