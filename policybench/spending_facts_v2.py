"""Household purchases and spending."""

from .fact_spec_v2 import (
    FactSpec,
    Key,
    Settled,
    Value,
    missing,
    person_facts,
    some,
    unit_facts,
)

COUNT = "household_vehicles_owned"
VALUE = "household_vehicles_value"
BALANCE = "auto_loan_balance"
INTEREST = "auto_loan_interest"
STUDENT = "student_loan_interest"
QUALIFIED = "qualified_passenger_vehicle_loan_interest_person"
PROPERTY = {
    "household_other_real_estate_equity": "without tenants",
    "household_rental_property_equity": "with tenants",
}
PERSONAL = {
    "bank_account_assets": "has ${:,} in bank accounts",
    "stock_assets": "owns ${:,} in stocks and mutual funds",
    "bond_assets": "owns ${:,} in bonds and government securities",
    "charitable_cash_donations": "gave ${:,} in money to charity",
    "charitable_non_cash_donations": "gave goods worth ${:,} to charity",
    STUDENT: "paid ${:,} in student loan interest",
}
FACTS = (
    FactSpec(COUNT, "household", "count", "vehicles", "year", 0),
    *(FactSpec(k, "household", "money", "USD", "year", 0) for k in (VALUE, *PROPERTY)),
    *(
        FactSpec(k, "person", "money", "USD", "year", 0)
        for k in (*PERSONAL, BALANCE, INTEREST)
    ),
    FactSpec(
        "car_loan", "person", "enum", "car", "year", choices=("none", "new", "used")
    ),
)
OWNED = ("bank_account_assets", "stock_assets", "bond_assets", *PROPERTY, VALUE)
ALWAYS = (
    Settled(
        "What people have in accounts and what they own is worth the same all year.",
        about=some(*OWNED),
    ),
    Settled(
        "Gifts of money went straight to public charities, and none to a "
        "donor-advised fund.",
        {
            ("person", "charitable_cash_donations_non_50_pct_orgs"): 0.0,
            ("tax_unit", "ny_state_only_charitable_deduction"): 0.0,
        },
        some("charitable_cash_donations"),
    ),
    Settled(
        "Gifts of goods were used clothes and household goods in good condition, given "
        "to public charities.",
        {
            ("person", "charitable_non_cash_donations_non_50_pct_orgs"): 0.0,
            ("person", "charitable_capital_gain_donations_50_pct_orgs"): 0.0,
            ("person", "charitable_capital_gain_donations_non_50_pct_orgs"): 0.0,
        },
        some("charitable_non_cash_donations"),
    ),
    # Arizona and Colorado, for example, have such lists. Vermont's credit is for a gift
    # to any charity, and stays.
    Settled(
        "None of the gifts went to a school, college or university, or to an "
        "organization on a state's list for tax credits.",
        {
            ("tax_unit", f"az_charitable_contributions_to_qualifying_{kind}"): 0.0
            for kind in ("charitable_organizations", "foster_care_organizations")
        }
        | {("tax_unit", "co_non_refundable_credits"): 0.0},
        some("charitable_cash_donations", "charitable_non_cash_donations"),
    ),
    Settled(
        "Nobody kept receipts for sales tax, and nobody bought a car, a boat, "
        "a plane or a home in 2026.",
        {
            ("tax_unit", "actual_state_and_local_sales_tax"): 0.0,
            ("tax_unit", "major_purchase_sales_tax"): 0.0,
            ("tax_unit", "purchased_qualifying_new_clean_vehicle"): False,
            ("tax_unit", "purchased_qualifying_used_clean_vehicle"): False,
        },
    ),
    Settled(
        "Student loans paid for the borrower's own time at college, and the "
        "borrower is the one who has to repay them.",
        about=some(STUDENT),
    ),
    Settled(
        "Nobody owes a yearly tax on a car or on other belongings.",
        {("tax_unit", "personal_property_taxes"): 0.0},
        some(COUNT),
    ),
    Settled(
        "",
        {
            ("person", "mn_k12_education_subtraction_qualifying_expenses_person"): 0.0,
            ("tax_unit", "mn_subtractions_included_in_amt"): 0.0,
        },
    ),
)
INPUTS = (
    *(("person", k) for k in (*PERSONAL, QUALIFIED)),
    *(("household", k) for k in (COUNT, VALUE, *PROPERTY, BALANCE, INTEREST)),
    ("household", "household_vehicles_debt"),
    ("household", "household_vehicles_equity"),
)


# Whatever pays an income has to be in the text too, by the facts of other topics.
TAXABLE, FEDERAL = "taxable_interest_income", "us_govt_interest_person"
PAYS = {
    "bank_account_assets": (TAXABLE,),
    "bond_assets": (FEDERAL, "tax_exempt_interest_income"),
    "stock_assets": (
        "qualified_dividend_income",
        "non_qualified_dividend_income",
        "non_sch_d_capital_gains",
    ),
    "household_rental_property_equity": ("rental_income",),
}


def problems(h) -> list[str]:
    errors = missing(h, FACTS)
    home = unit_facts(h, "household")[()]
    people = person_facts(h).values()
    for asset, incomes in PAYS.items():
        owned = any(row.get(asset, home.get(asset, 1)) for row in people)
        for key in incomes:
            # The interest includes what government securities paid.
            paid = [row.get(key, 0) for row in people]
            if key == TAXABLE:
                paid = [n - row.get(FEDERAL, 0) for n, row in zip(paid, people)]
            if any(paid) and not owned:
                errors.append(f"The home has {key} without {asset}.")
    if COUNT in home and VALUE in home and bool(home[COUNT]) != bool(home[VALUE]):
        errors.append(f"The home's {COUNT} and {VALUE} disagree.")
    for person, row in person_facts(h).items():
        if "car_loan" in row:
            loan = row["car_loan"] != "none"
            for key in (BALANCE, INTEREST):
                if key in row and bool(row[key]) != loan:
                    errors.append(f"{person}'s car_loan conflicts with {key}.")
            if loan and home.get(COUNT) == 0:
                errors.append(f"{person} has a car_loan but {COUNT} is zero.")
        if "age" in row and row["age"] < 16:
            if row.get("car_loan") in ("new", "used"):
                errors.append(f"{person} is too young for car_loan.")
            if row.get(STUDENT):
                errors.append(f"{person} is too young for {STUDENT}.")
    return errors


def sentences(h, names) -> list[str]:
    home = unit_facts(h, "household")[()]
    lines = []
    if count := home[COUNT]:
        # New Mexico's cash aid counts what is only for recreation, and some states
        # take off the value of one vehicle.
        if count == 1:
            lines.append(
                f"The household owns one car or truck worth ${home[VALUE]:,}. It is "
                "used for everyday trips."
            )
        else:
            lines.append(
                f"The household owns {count} cars or trucks of equal value, worth "
                f"${home[VALUE]:,} in all. They are used for everyday trips."
            )
    for key, tenants in PROPERTY.items():
        if amount := home[key]:
            lines.append(
                f"The household's other real estate {tenants} is worth "
                f"${amount:,} after debts."
            )
    for person, row in person_facts(h).items():
        name = names[person]
        for key, words in PERSONAL.items():
            if amount := row[key]:
                lines.append(f"{name} {words.format(amount)}.")
        if row["car_loan"] == "none":
            continue
        if row["car_loan"] == "new":
            lines.append(f"{name} bought a new car in 2025 for personal use.")
            lines.append("The car was built in the United States and secures the loan.")
        else:
            lines.append(f"{name} bought a used car before 2026.")
        lines.append(
            f"{name} owes ${row[BALANCE]:,} on the car loan and paid "
            f"${row[INTEREST]:,} in interest."
        )
    return lines


def engine_inputs(h) -> dict[Key, Value]:
    home = unit_facts(h, "household")[()]
    people = person_facts(h)
    inputs = {("household", (), COUNT): home[COUNT]}
    for key in (VALUE, *PROPERTY):
        inputs["household", (), key] = float(home[key])
    debt = sum(row[BALANCE] for row in people.values())
    inputs["household", (), BALANCE] = float(debt)
    inputs["household", (), INTEREST] = float(sum(r[INTEREST] for r in people.values()))
    inputs["household", (), "household_vehicles_debt"] = float(debt)
    inputs["household", (), "household_vehicles_equity"] = float(home[VALUE] - debt)
    for person, row in people.items():
        for key in PERSONAL:
            inputs["person", (person,), key] = float(row[key])
        # The household alternative would add the amount to the head's return.
        qualified = row[INTEREST] if row["car_loan"] == "new" else 0
        inputs["person", (person,), QUALIFIED] = float(qualified)
    return inputs
