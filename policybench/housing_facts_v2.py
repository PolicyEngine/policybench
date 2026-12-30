"""Housing tenure and costs."""

from .fact_spec_v2 import (
    FactSpec,
    Key,
    Settled,
    Value,
    listed,
    missing,
    some,
    unit_facts,
)

TENURE = {
    "OWNED_OUTRIGHT": "The household owns the home without a mortgage.",
    "OWNED_WITH_MORTGAGE": "The household owns the home with a mortgage.",
    "RENTED": "The household rents the home.",
    "NONE": "The household lives in the home rent free and does not own the home.",
}
HEAT = {
    "ELECTRICITY": "electricity",
    "NATURAL_GAS": "natural gas",
    "FUEL_OIL": "fuel oil",
    "KEROSENE": "kerosene",
    "PROPANE": "propane",
    "WOOD": "wood",
    "COAL": "coal",
    "SOLAR": "solar energy",
    "OTHER": "another fuel",
    "NONE": "",
}
RENT = "pre_subsidy_rent"
HELP = "housing_assistance"
VALUE = "primary_residence_value"
TAX = "real_estate_taxes"
PAY = "mortgage_payments"
POWER = "pre_subsidy_electricity_expense"
GAS = "gas_expense"
COOL = "has_cooling_expense"
SUBSIDY = "spm_unit_energy_subsidy"
LOANS = {
    "main": (
        "first_home_mortgage_balance",
        "first_home_mortgage_origination_year",
        "home_mortgage_interest",
    ),
    "second": (
        "second_home_mortgage_balance",
        "second_home_mortgage_origination_year",
        "second_residence_mortgage_interest",
    ),
}
FUELS = {
    "fuel_oil_expense": "fuel oil or kerosene",
    "bottled_gas_expense": "propane",
    "wood_expense": "wood",
    "coal_expense": "coal",
    "other_heating_fuel_expense": "other heating fuel",
}
INSURANCE = "homeowners_insurance"
BILLS = {
    POWER: "electricity",
    GAS: "natural gas",
    **FUELS,
    "water_expense": "water",
    "sewage_expense": "sewer service",
    "trash_expense": "trash collection",
    "cooking_fuel_expense": "separate cooking fuel",
    "phone_expense": "phone service",
    INSURANCE: "insurance on the home",
}
FACTS = (
    FactSpec("tenure", "household", "enum", "tenure", "year", choices=tuple(TENURE)),
    FactSpec("utilities_in_rent", "household", "bool", "yes/no", "year"),
    FactSpec("heating_type", "spm_unit", "enum", "fuel", "year", choices=tuple(HEAT)),
    FactSpec(COOL, "spm_unit", "bool", "yes/no", "year"),
    *(
        FactSpec(key, entity, "money", "USD", "year", 0)
        for entity, keys in (
            ("person", (RENT, VALUE, TAX, *(loan[2] for loan in LOANS.values()))),
            ("spm_unit", (HELP, PAY, SUBSIDY, *BILLS)),
            ("tax_unit", [loan[0] for loan in LOANS.values()]),
        )
        for key in keys
    ),
    *(
        FactSpec(year, "tax_unit", "year", "year", "year", 0)
        for _, year, _ in LOANS.values()
    ),
)
ALWAYS = (
    Settled(
        "Each mortgage paid only for buying the home, and nobody has changed or "
        "replaced it since.",
        {
            ("tax_unit", "first_home_non_acquisition_debt"): 0.0,
            ("tax_unit", "second_home_non_acquisition_debt"): 0.0,
        },
        some(*(loan[0] for loan in LOANS.values())),
    ),
    # Michigan's credit for heating counts from November to October.
    Settled(
        "Bills for the home were the same in late 2025 as in 2026.",
        about=some(*BILLS),
    ),
    Settled(
        "The property tax is for the home that the household lives in, which is taxed "
        "as a main home. It was the same in 2025.",
        about=some(TAX),
    ),
    Settled(
        "The landlord pays ordinary property tax on the home, and has given the "
        "tenants the state's certificate of rent paid if the state has one.",
        {
            ("tax_unit", "mn_renters_credit_property_tax_exempt"): False,
            ("tax_unit", "nd_renters_refund_property_tax_exempt"): False,
            ("tax_unit", "mn_renters_credit_qualifying_crp"): True,
        },
        some(RENT),
    ),
    Settled(
        "",
        {
            ("tax_unit", "solar_electric_property_expenditures"): 0.0,
            ("tax_unit", "solar_water_heating_property_expenditures"): 0.0,
            ("tax_unit", "geothermal_heat_pump_property_expenditures"): 0.0,
            ("tax_unit", "small_wind_energy_property_expenditures"): 0.0,
            ("tax_unit", "qualified_battery_storage_technology_expenditures"): 0.0,
            ("household", "is_in_public_housing"): False,
            ("household", "is_sro"): False,
            ("household", "is_shared_living"): False,
            ("spm_unit", "sd_tanf_is_shared_living"): False,
        },
    ),
)
WITH = "wi_property_tax_credit_rent_with_heat"
WITHOUT = "wi_property_tax_credit_rent_without_heat"
SHARED = "rent_is_shared_with_another_tax_unit"
POWER_SHELTER = "wy_power_shelter_qualified"
DIRECT = {
    s.name: s for s in FACTS if s.entity != "household" and s.name != "phone_expense"
}
INPUTS = (
    *((s.entity, s.name) for s in DIRECT.values()),
    ("household", "tenure_type"),
    ("household", "tenant_pays_utilities"),
    ("spm_unit", "heat_expense_included_in_rent"),
    ("spm_unit", "phone_cost"),
    ("spm_unit", "heating_cooling_expense"),
    ("spm_unit", "receives_housing_assistance"),
    ("spm_unit", "wy_power_shelter_qualified"),
    ("spm_unit", "takes_up_housing_assistance_if_eligible"),
    ("person", WITH),
    ("person", WITHOUT),
    ("tax_unit", SHARED),
)


def parts(h):
    return (
        unit_facts(h, "household")[()],
        unit_facts(h, "spm_unit")[h.people],
        {p: row for (p,), row in unit_facts(h, "person").items()},
        unit_facts(h, "tax_unit"),
    )


def _shares(people, returns) -> bool:
    """Whether children may live with somebody outside their family's TANF case."""
    family = ("self", "spouse", "child", "stepchild")
    return any(row.get("age", 99) < 19 for row in people.values()) and (
        len(returns) > 1
        or any(
            row.get("relation", "self") not in family
            or row.get("age", 0) >= 65
            or row.get("meets_ssi_disability_criteria")
            for row in people.values()
        )
    )


def problems(h) -> list[str]:
    errors = missing(h, FACTS)
    if errors:
        return errors
    home, bills, people, returns = parts(h)
    who = listed(h.people)
    # These states pay less TANF to a family that shares its home with others.
    if h.state in ("KS", "SD") and _shares(people, returns):
        errors.append(f"{who} may share the home in the sense of {h.state}'s TANF.")
    rented = home["tenure"] == "RENTED"
    owned = home["tenure"].startswith("OWNED")
    mortgage = home["tenure"] == "OWNED_WITH_MORTGAGE"
    rent = sum(row[RENT] for row in people.values())
    # Wyoming pays less TANF if nobody pays for the home, if somebody in it gets SSI,
    # and to a parent under 18. Bills for power or water may not count.
    if h.state == "WY" and any(row.get("age", 99) < 19 for row in people.values()):
        parents = {parent for parent, _ in h.parent_of}
        taxed = any(row[TAX] for row in people.values())
        if not (rent or mortgage or taxed or bills[INSURANCE]) or any(
            row.get("age", 0) >= 65
            or row.get("is_blind")
            or row.get("meets_ssi_disability_criteria")
            or (person in parents and row.get("age", 18) < 18)
            for person, row in people.items()
        ):
            errors.append(f"{who} may get less of WY's TANF.")
    equity = home.get("household_other_real_estate_equity", 1)
    if any(row[LOANS["second"][0]] for row in returns.values()) and not equity:
        errors.append(f"{who} needs other real estate for a second home.")
    for person, row in people.items():
        for key, allowed in ((RENT, rented), (TAX, owned), (VALUE, owned)):
            if row[key] and not allowed:
                errors.append(f"{person} has {key} inconsistent with tenure.")
    if bills[INSURANCE] and not owned:
        errors.append(f"{who} has {INSURANCE} inconsistent with tenure.")
    if rented and not rent:
        errors.append(f"{who} needs {RENT} for rented tenure.")
    if owned and not any(row[VALUE] for row in people.values()):
        errors.append(f"{who} needs {VALUE} for owned tenure.")
    if bills[HELP] > rent:
        errors.append(f"{who} has {HELP} above {RENT}.")
    for label, (balance, year, interest) in LOANS.items():
        for members, row in returns.items():
            group = listed(members)
            if bool(row[balance]) != bool(row[year]) or row[year] >= h.year:
                errors.append(f"{group} has invalid {year} for {balance}.")
            if bool(row[balance]) != any(people[p][interest] for p in members):
                errors.append(f"{group} has inconsistent {balance} and {interest}.")
        if label == "main":
            total = sum(row[interest] for row in people.values())
            if total > bills[PAY]:
                errors.append(f"{who} has {interest} above {PAY}.")
            for key, amount in (
                (balance, any(row[balance] for row in returns.values())),
                (interest, total),
                (PAY, bills[PAY]),
            ):
                if mortgage != bool(amount):
                    errors.append(f"{who} has {key} inconsistent with tenure.")
    if home["utilities_in_rent"]:
        if not rented:
            errors.append(f"{who} needs rented tenure for utilities_in_rent.")
        for key in (POWER, GAS, *FUELS, "water_expense", COOL):
            if bills[key]:
                errors.append(f"{who} has {key} despite utilities_in_rent.")
    else:
        heat = bills["heating_type"]
        if heat == "NATURAL_GAS" and not bills[GAS]:
            errors.append(f"{who} needs {GAS} for natural gas heating_type.")
        if (heat == "ELECTRICITY" or bills[COOL]) and not bills[POWER]:
            errors.append(f"{who} needs {POWER} for electric heat or cooling.")
    return errors


def sentences(h, names) -> list[str]:
    home, bills, people, returns = parts(h)
    lines = [TENURE[home["tenure"]]]
    for person, row in people.items():
        name = names[person]
        if rent := row[RENT]:
            lines.append(f"{name} owed ${rent:,} in rent before any help.")
        if value := row[VALUE]:
            lines.append(f"{name}'s share of the home would sell for ${value:,}.")
        if tax := row[TAX]:
            lines.append(f"{name} paid ${tax:,} in property tax.")
    if help_paid := bills[HELP]:
        lines.append(f"The housing authority paid ${help_paid:,} of the rent.")
    if paid := bills[PAY]:
        lines.append(
            f"Payments on the main home's mortgage came to ${paid:,} in principal and "
            "interest."
        )
    for label, (balance, year, interest) in LOANS.items():
        for members, row in returns.items():
            if amount := row[balance]:
                payers = listed(names[p] for p in members if people[p][interest])
                lines.append(
                    f"The mortgage for {payers} on the {label} home began in "
                    f"{row[year]}, and its average balance in {h.year} was ${amount:,}."
                )
                if label == "second":
                    lines.append("The second home is for personal use only.")
                for p in members:
                    if cost := people[p][interest]:
                        lines.append(f"{names[p]} paid ${cost:,} in mortgage interest.")
    if home["utilities_in_rent"]:
        heat = "" if bills["heating_type"] == "NONE" else "heat, "
        lines.append(f"Rent covers {heat}electricity, gas and water.")
    fuel = HEAT[bills["heating_type"]]
    lines.append(
        f"The main heat source is {fuel}." if fuel else "The home is unheated."
    )
    if bills[COOL]:
        lines.append("The household pays separately for summer cooling.")
    costs = [f"${bills[k]:,} for {label}" for k, label in BILLS.items() if bills[k]]
    if costs:
        lines.append(f"Bills before any help came to {listed(costs)}.")
    if aid := bills[SUBSIDY]:
        lines.append(f"The government provided ${aid:,} for heat or electricity.")
    return lines


def engine_inputs(h) -> dict[Key, Value]:
    home, bills, people, returns = parts(h)
    included = home["utilities_in_rent"]
    heated = included and bills["heating_type"] != "NONE"
    inputs = {}
    for key, fact in h.facts.items():
        if spec := DIRECT.get(key[2]):
            inputs[key] = float(fact.value) if spec.kind == "money" else fact.value
    inputs["household", (), "tenure_type"] = home["tenure"]
    inputs["household", (), "tenant_pays_utilities"] = not included
    assisted = bills[HELP] > 0
    for key, value in {
        "heat_expense_included_in_rent": heated,
        "phone_cost": float(bills["phone_expense"]),
        # Head Start adds this to gas and electricity. SNAP uses the fuel bills.
        "heating_cooling_expense": float(sum(bills[k] for k in FUELS)),
        "receives_housing_assistance": assisted,
        "takes_up_housing_assistance_if_eligible": assisted,
        # Wyoming pays less cash to a home with help from the housing authority.
        POWER_SHELTER: not assisted,
    }.items():
        inputs["spm_unit", h.people, key] = value
    # Wisconsin replaces rent with the two categories. Match rent's allocation.
    rent = sum(row[RENT] for row in people.values())
    for person, row in people.items():
        paid = float(row[RENT] * (rent - bills[HELP]) / rent) if rent else 0.0
        inputs["person", (person,), WITH] = paid if heated else 0.0
        inputs["person", (person,), WITHOUT] = 0.0 if heated else paid
    paying = [unit for unit in returns if any(people[p][RENT] for p in unit)]
    for unit in returns:
        inputs["tax_unit", unit, SHARED] = unit in paying and len(paying) > 1
    return inputs
