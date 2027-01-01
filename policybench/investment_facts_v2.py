"""Investments and investment income."""

from .fact_spec_v2 import FactSpec, Key, Settled, Value, missing, person_facts, some

OWN = "self_employment_income"
SERVICE = "sstb_self_employment_income"
PARTNER = "partnership_income"
COMPANY = "s_corp_income"
EARNINGS = "partnership_self_employment_net_earnings"
SHAREHOLDER = "s_corp_shareholder_medicare_wages"
WORKS = "works_in_the_business"
RENT = "rental_income"
WAGES = "w2_wages_from_qualified_business"
PROPERTY = "unadjusted_basis_qualified_property"
INTEREST = "taxable_interest_income"
FEDERAL = "us_govt_interest_person"
OTHER = "non_qualified_dividend_income"
TRUST = "qualified_reit_and_ptp_income"
BDC = "qualified_bdc_income"
LONG = "long_term_capital_gains"
SHORT = "short_term_capital_gains"
MISC = "miscellaneous_income"

TEXT = {
    "self_employment_activity": (OWN,),
    "sstb_self_employment_activity": (SERVICE,),
    "partnership_activity": (PARTNER, COMPANY),
    "miscellaneous_income_source": (MISC,),
}
# Section 199A treats some services less well than other trades. The word in the text
# decides which of the two facts it can stand for.
KINDS = {
    "self_employment_activity": (
        *("a baker", "a car mechanic", "a carpenter", "a gardener"),
        *("a house painter", "a plumber", "a tailor"),
    ),
    "sstb_self_employment_activity": (
        # Some states have credits for health workers in the country.
        *("a financial adviser", "a lawyer", "a musician", "an accountant"),
        "an actor",
    ),
    "partnership_activity": (
        *("car repair", "construction", "furniture making", "landscaping"),
        "printing",
    ),
    # Oklahoma leaves out an award from a livestock show.
    "miscellaneous_income_source": (
        "a prize in a cooking contest",
        "an award for a short story",
    ),
}
LINES = {
    INTEREST: "{n} received {a} in interest apart from state and local bonds.",
    FEDERAL: "Of that interest, {a} came from United States Treasury notes.",
    "tax_exempt_interest_income": "{n} received {a} in state and local bond interest.",
    "qualified_dividend_income": "{n} received {a} in qualified dividends.",
    OTHER: "{n} received {a} in nonqualified dividends.",
    TRUST: "Real estate investment trusts paid {a} of those nonqualified dividends.",
    BDC: "Business development companies paid {a} of those nonqualified dividends.",
    LONG: "{n} {result} selling investments held for more than a year.",
    SHORT: "{n} {result} selling investments held for a year or less.",
    "non_sch_d_capital_gains": "A fund paid {n} {a} in capital gains, none of it from "
    "real estate, small businesses or collectibles.",
    OWN: "{n} {result} working independently as {self_employment_activity}.",
    SERVICE: "{n} {result} working independently as {sstb_self_employment_activity}.",
    PARTNER: "{n} {result} from a partnership in {partnership_activity}.",
    EARNINGS: "Of that amount, {a} was for {n}'s work in the partnership.",
    COMPANY: "{n} {result} as a shareholder in an S corporation in "
    "{partnership_activity}.",
    SHAREHOLDER: "Of {n}'s wages, {a} came from an S corporation in which {n} "
    "owns more than two percent.",
    WORKS: "{n} worked more than 500 hours in each listed partnership or corporation.",
    RENT: "{n} {result} renting out property.",
    WAGES: "{n}'s share of the wages that this business paid to its employees was {a}.",
    # Counts for ten years or longer (26 U.S.C. 199A(b)(6)).
    PROPERTY: "{n}'s share of what this business paid for its equipment and buildings, "
    "without the land, was {a}. It bought all of them after 2017, still uses them and "
    "writes off what they cost over several years.",
    MISC: "{n} received {a} from {miscellaneous_income_source}, which had nothing to "
    "do with work.",
}

# How much a loss of a business or a rental lowers other income depends on what the
# owner has put in and on other years. Homes with one are left out.
SIGNED = (LONG, SHORT)
AMOUNTS = tuple(key for key in LINES if key != WORKS)
REQUIRED = (
    *(
        FactSpec(key, "person", "money", "USD", "year", None if key in SIGNED else 0)
        for key in AMOUNTS
    ),
    FactSpec(WORKS, "person", "bool", "yes or no", "year"),
)
FACTS: tuple[FactSpec, ...] = (
    *REQUIRED,
    *(
        FactSpec(key, "person", "enum", "description", "year", choices=words)
        for key, words in KINDS.items()
    ),
)
ALWAYS = (
    Settled(
        "Interest that is free of federal tax comes from bonds of the home state and "
        "its towns.",
        {
            ("person", "ca_out_of_state_municipal_bond_interest"): 0.0,
            ("tax_unit", "in_oos_municipal_obligation_interest_add_back"): 0.0,
        },
        some("tax_exempt_interest_income"),
    ),
    Settled(
        "Taxable interest that didn't come from the United States government came from "
        "banks in the home state.",
        {("person", "us_bonds_for_higher_ed"): 0.0},
        some(INTEREST),
    ),
    Settled(
        # Oklahoma, for example, doesn't tax gains on its own companies. Vermont leaves
        # out 40 percent of some gains, but not where an exchange trades the shares.
        "What was sold was shares of large companies with headquarters in other "
        "states. They trade on a stock exchange, and were bought through a broker "
        "after 2015 and not received from an employer.",
        {
            ("person", "ia_employee_owner_stock_capital_gain"): 0.0,
            ("person", "schedule_d_capital_gain_distributions"): 0.0,
            (
                "person",
                "long_term_capital_gains_on_assets_eligible_for_vt_exclusion",
            ): 0.0,
            ("tax_unit", "property_sales_net_capital_gain"): 0.0,
            ("person", "collectibles_gain_or_loss"): 0.0,
            ("person", "long_term_capital_gains_on_collectibles"): 0.0,
            ("person", "long_term_capital_gains_on_small_business_stock"): 0.0,
            ("person", "section_1202_gain"): 0.0,
            ("tax_unit", "unrecaptured_section_1250_gain"): 0.0,
            ("tax_unit", "unrecaptured_section_1250_gain_before_losses"): 0.0,
        },
        some(LONG, SHORT),
    ),
    Settled(
        "Nobody paid income tax to another country, directly or through a fund or a "
        "business.",
        {("tax_unit", "foreign_tax_credit_potential"): 0.0},
        some(
            "qualified_dividend_income",
            OTHER,
            "non_sch_d_capital_gains",
            PARTNER,
            COMPANY,
        ),
    ),
    Settled(
        "Nobody borrowed money to invest.",
        {
            ("person", "investment_interest_expense"): 0.0,
            ("person", "investment_income_elected_form_4952"): 0.0,
        },
        some(INTEREST, "qualified_dividend_income", OTHER, LONG, SHORT),
    ),
    Settled(
        "Nobody who works independently had any costs for that work or paid anybody "
        "for it.",
        {
            ("spm_unit", "snap_self_employment_income_expense"): 0.0,
            ("spm_unit", "snap_self_employment_has_allowable_cost"): False,
            ("person", "sstb_" + WAGES): 0.0,
            ("person", "sstb_" + PROPERTY): 0.0,
        },
        some(OWN, SERVICE),
    ),
    Settled(
        "What a partnership, a corporation or a rental brought in is given after its "
        "costs. In 2026 and before, none of them used bonus depreciation, took a "
        "Section 179 deduction or paid interest that it couldn't deduct in full.",
        {
            ("tax_unit", "mn_additions_included_in_amt"): 0.0,
            ("tax_unit", "ct_section_179_expense_add_back"): 0.0,
            ("tax_unit", "in_bonus_depreciation_add_back"): 0.0,
            ("tax_unit", "in_section_179_expense_add_back"): 0.0,
            ("tax_unit", "ri_section_179_expense_add_back"): 0.0,
            ("person", "oh_bonus_depreciation_add_back"): 0.0,
            ("tax_unit", "va_disallowed_business_interest"): 0.0,
        },
        some(PARTNER, COMPANY, RENT),
    ),
    Settled(
        "No partnership or corporation paid or withheld state or city income tax for "
        "its owners.",
        {
            ("person", "ny_pass_through_entity_tax_direct_share"): 0.0,
            ("person", "nyc_pass_through_entity_tax_direct_share"): 0.0,
            ("tax_unit", "il_pass_through_entity_tax_credit"): 0.0,
            ("tax_unit", "il_pass_through_withholding"): 0.0,
        },
        some(PARTNER, COMPANY),
    ),
    Settled(
        # What Revenue Procedure 2019-38 asks for, in sections 3.03 and 3.05.
        "People who rent out property rent it all year to another family as its home. "
        "They choose the tenants, set the rent and pay the taxes, insurance and "
        "repairs. They have hired others to run it, who spend more than 250 hours "
        "every year finding tenants, collecting rent and making repairs, and keep a "
        "log of each job with its date, its hours and who did it. The property has "
        "books of its own. If the owners file a tax return, it includes the statement "
        "that the rental meets the IRS's safe harbor for rental real estate.",
        about=some(RENT),
    ),
    # Homes that are left out. The engine leaves a farm's profit out of SNAP, and what
    # a trust or an estate pays out has too many kinds for one sentence.
    Settled(
        "",
        {
            ("person", "farm_operations_income"): 0.0,
            ("person", "farm_rent_income"): 0.0,
            ("person", "estate_income"): 0.0,
            ("person", "passive_estate_income"): 0.0,
            ("person", "long_term_capital_loss_carryover"): 0.0,
            ("tax_unit", "nj_alternative_business_loss_carryforward"): 0.0,
            ("person", "gambling_winnings"): 0.0,
            ("person", "gambling_losses"): 0.0,
            ("person", "debt_relief"): 0.0,
            ("tax_unit", "puerto_rico_income"): 0.0,
            ("tax_unit", "specified_possession_income"): 0.0,
            ("tax_unit", "foreign_housing_exclusion"): 0.0,
            ("person", "investment_in_529_plan_indv"): 0.0,
            ("person", "count_529_contribution_beneficiaries"): 0,
            ("person", "able_contributions_person"): 0.0,
        },
    ),
)
BEFORE = {
    OWN: OWN + "_before_lsr",
    SERVICE: SERVICE + "_before_lsr",
    LONG: LONG + "_before_response",
}
PASSIVE = "passive_partnership_s_corp_income"
UNMANAGED = "rental_income_without_material_participation"
INPUTS = tuple(("person", BEFORE.get(key, key)) for key in AMOUNTS) + (
    ("person", PASSIVE),
    ("person", UNMANAGED),
    ("person", "is_self_employed"),
)


def problems(h) -> list[str]:
    errors = missing(h, REQUIRED)
    for person, row in person_facts(h).items():
        for key, sources in TEXT.items():
            if (key in row) != any(row.get(k) for k in sources):
                errors.append(f"{person} has {key} inconsistent with income.")
        for whole, parts in (
            (INTEREST, (FEDERAL,)),
            (OTHER, (TRUST, BDC)),
            (PARTNER, (EARNINGS,)),
            ("employment_income", (SHAREHOLDER,)),
        ):
            if whole in row and sum(row.get(k, 0) for k in parts) > max(0, row[whole]):
                errors.append(f"{person} has {' and '.join(parts)} above {whole}.")
        for key, sources in (
            (WORKS, (PARTNER, COMPANY)),
            (EARNINGS, (WORKS,)),
            *((k, (PARTNER, COMPANY, RENT)) for k in (WAGES, PROPERTY)),
        ):
            if row.get(key) and not any(row.get(k) for k in sources):
                errors.append(f"{person} needs {' or '.join(sources)} for {key}.")
        # Section 199A limits the deduction for each business by its own wages and
        # property. The record has one amount for all of them.
        many = sum(bool(row.get(k)) for k in (OWN, PARTNER, COMPANY, RENT)) > 1
        for key in (WAGES, PROPERTY):
            if many and row.get(key):
                errors.append(f"{person} has {key} for more than one business.")
    return errors


def sentences(h, names) -> list[str]:
    lines = []
    for person, row in person_facts(h).items():
        for key, template in LINES.items():
            value = row[key]
            if not value:
                continue
            amount = f"${abs(value):,}"
            result = ("lost " if value < 0 else "made ") + amount
            lines.append(
                template.format(n=names[person], a=amount, result=result, **row)
            )
    return lines


def engine_inputs(h) -> dict[Key, Value]:
    inputs = {}
    for person, row in person_facts(h).items():
        values = {BEFORE.get(key, key): float(row[key]) for key in AMOUNTS}
        # These amounts classify income already in the totals.
        values[PASSIVE] = 0.0 if row[WORKS] else float(row[PARTNER] + row[COMPANY])
        values[UNMANAGED] = float(row[RENT])
        values["is_self_employed"] = any(
            row[key] for key in (OWN, SERVICE, EARNINGS, SHAREHOLDER)
        )
        for key, value in values.items():
            inputs["person", (person,), key] = value
    return inputs
