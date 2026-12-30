"""Investments and investment income."""

from .fact_spec_v2 import FactSpec, Key, Value, missing, person_facts

OWN = "self_employment_income"
SERVICE = "sstb_self_employment_income"
PARTNER = "partnership_income"
COMPANY = "s_corp_income"
EARNINGS = "partnership_self_employment_net_earnings"
SHAREHOLDER = "s_corp_shareholder_medicare_wages"
WORKS = "works_in_the_business"
MANAGES = "manages_the_rental"
RENT = "rental_income"
FARM = "farm_operations_income"
ESTATE = "estate_income"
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
LINES = {
    INTEREST: "{n} received {a} in interest apart from state and local bonds.",
    FEDERAL: "Of that interest, {a} came from United States savings bonds or "
    "Treasury securities.",
    "tax_exempt_interest_income": "{n} received {a} in state and local bond interest.",
    "qualified_dividend_income": "{n} received {a} in qualified dividends.",
    OTHER: "{n} received {a} in nonqualified dividends.",
    TRUST: "Real estate investment trusts paid {a} of those nonqualified dividends.",
    BDC: "Business development companies paid {a} of those nonqualified dividends.",
    LONG: "{n} {result} selling investments held for more than a year.",
    SHORT: "{n} {result} selling investments held for a year or less.",
    "non_sch_d_capital_gains": "A fund paid {n} {a} in capital gains.",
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
    MANAGES: "{n} personally ran the rental for more than 750 hours and more than "
    "half of {n}'s working time.",
    FARM: "{n} {result} running a farm.",
    "farm_rent_income": "{n} {result} renting out farmland for a share of the crop.",
    ESTATE: "{n} {result} from a trust or estate's business or property "
    "without doing any work for it.",
    WAGES: "{n}'s share of wages paid to workers by all businesses was {a}.",
    "sstb_" + WAGES: "Of those wages, {a} came from {n}'s work as "
    "{sstb_self_employment_activity}.",
    PROPERTY: "{n}'s share of the original cost of business equipment and buildings "
    "was {a}.",
    "sstb_" + PROPERTY: "Of that cost, {a} was for {n}'s work as "
    "{sstb_self_employment_activity}.",
    MISC: "{n} received {a} from {miscellaneous_income_source}.",
}

FLAGS = (WORKS, MANAGES)
CROP = "farm_rent_income"
SIGNED = (LONG, SHORT, OWN, SERVICE, PARTNER, COMPANY, RENT, FARM, CROP, ESTATE)
AMOUNTS = tuple(key for key in LINES if key not in FLAGS)
REQUIRED = (
    *(
        FactSpec(key, "person", "money", "USD", "year", None if key in SIGNED else 0)
        for key in AMOUNTS
    ),
    *(FactSpec(key, "person", "bool", "yes or no", "year") for key in FLAGS),
)
FACTS: tuple[FactSpec, ...] = (
    *REQUIRED,
    *(FactSpec(key, "person", "text", "description", "year") for key in TEXT),
)
ALWAYS = (
    (
        "Interest that is free of federal tax comes from bonds of the home state "
        "and its towns, and other interest apart from United States savings bonds "
        "and Treasury securities comes from banks in the home state.",
        {
            ("person", "ca_out_of_state_municipal_bond_interest"): 0.0,
            ("tax_unit", "in_oos_municipal_obligation_interest_add_back"): 0.0,
        },
    ),
    (
        "Everything sold at a long-term gain or loss was shares or fund units, "
        "bought after 2015 and held for more than a year.",
        {},
    ),
    (
        "Nobody carried a loss over from an earlier year.",
        {
            ("person", "long_term_capital_loss_carryover"): 0.0,
            ("tax_unit", "nj_alternative_business_loss_carryforward"): 0.0,
        },
    ),
    (
        "What a business, a farm or a rental brought in is given after its costs.",
        {("spm_unit", "snap_self_employment_income_expense"): 0.0},
    ),
    (
        "People who run a farm do its work themselves, and people who rent out "
        "farmland don't help to farm it.",
        {},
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
    ("person", "passive_estate_income"),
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
            (WAGES, ("sstb_" + WAGES,)),
            (PROPERTY, ("sstb_" + PROPERTY,)),
            ("employment_income", (SHAREHOLDER,)),
        ):
            if whole in row and sum(row.get(k, 0) for k in parts) > max(0, row[whole]):
                errors.append(f"{person} has {' and '.join(parts)} above {whole}.")
        for key, sources in (
            (WORKS, (PARTNER, COMPANY)),
            (MANAGES, (RENT,)),
            (EARNINGS, (WORKS,)),
            ("sstb_" + WAGES, (SERVICE,)),
            ("sstb_" + PROPERTY, (SERVICE,)),
        ):
            if row.get(key) and not any(row.get(k) for k in sources):
                errors.append(f"{person} needs {' or '.join(sources)} for {key}.")
        if not any(
            row.get(k) for k in (OWN, PARTNER, COMPANY, RENT, FARM, CROP, ESTATE)
        ):
            for key in (WAGES, PROPERTY):
                if row.get(key, 0) > row.get("sstb_" + key, 0):
                    errors.append(f"{person} lacks a business for {key}.")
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
    lines.append(
        "Nobody in the home had any other investment, business, farm, rental, "
        "trust, estate or miscellaneous income or losses, business payroll "
        "or costs for equipment and buildings."
    )
    lines.append(
        "Except as stated, nobody in the home worked in a partnership or "
        "corporation as an owner or personally ran a rental."
    )
    return lines


def engine_inputs(h) -> dict[Key, Value]:
    inputs = {}
    for person, row in person_facts(h).items():
        values = {BEFORE.get(key, key): float(row[key]) for key in AMOUNTS}
        # These amounts classify income already in the totals.
        values[PASSIVE] = 0.0 if row[WORKS] else float(row[PARTNER] + row[COMPANY])
        values[UNMANAGED] = 0.0 if row[MANAGES] else float(row[RENT])
        values["passive_estate_income"] = float(row[ESTATE])
        values["is_self_employed"] = any(
            row[key] for key in (OWN, SERVICE, FARM, EARNINGS, SHAREHOLDER)
        )
        for key, value in values.items():
            inputs["person", (person,), key] = value
    return inputs
