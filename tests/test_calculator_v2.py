"""Examples transcribed from question_v2.text in the order Amy, Ben, Cal."""

import json
import subprocess
import sys
from copy import deepcopy
from decimal import Decimal
from functools import cache

import pytest
from jsonschema import Draft202012Validator

from policybench import answers_v2 as answers
from policybench import census_places_v2 as places
from policybench import household_facts_v2 as records
from policybench.calculator_v2 import calculate, read, schema
from policybench.fact_spec_v2 import unit_facts, units
from tests.test_question_v2 import HOMES, JOB, PARENT, POWER, RENT, whole

PRINTED = {
    "parent_and_child": {
        "state": "CO",
        "county": "Larimer",
        "city": "Fort Collins",
        "zip_code": "80521",
        "people": [
            dict(
                name="Amy",
                age=34,
                is_female=True,
                marital_history="never married",
                weekly_hours_worked=40,
                weeks_worked=52,
                employment_income=41600,
                coverage="job",
                employer_sponsored_insurance_premiums=5400,
                health_insurance_premiums=1800,
                pre_subsidy_rent=14400,
                bank_account_assets=950,
            ),
            dict(
                name="Ben",
                age=8,
                relation="child",
                is_female=True,
                marital_history="never married",
                schooling="public elementary or middle school",
                coverage="member",
                plan_holder="Amy",
            ),
        ],
        "claimed": [["Ben", "Amy"]],
        "home": dict(
            state_withheld_income_tax=1150,
            tenure="RENTED",
            heating_type="ELECTRICITY",
            pre_subsidy_electricity_expense=1200,
        ),
    },
    "mother_and_baby": {
        "state": "MN",
        "county": "Hennepin County",
        "city": "Minneapolis",
        "zip_code": "55401",
        "people": [
            dict(
                name="Amy",
                age=29,
                is_female=True,
                marital_history="never married",
                weekly_hours_worked=40,
                weeks_worked=52,
                employment_income=19000,
                pre_subsidy_rent=15000,
                bank_account_assets=700,
            ),
            dict(name="Ben", age=0, relation="child", marital_history="never married"),
        ],
        "claimed": [["Ben", "Amy"]],
        "home": dict(
            tenure="RENTED",
            housing_assistance=6000,
            heating_type="ELECTRICITY",
            pre_subsidy_electricity_expense=1200,
        ),
    },
    "carpenter": {
        "state": "TX",
        "county": "Travis",
        "city": "Austin",
        "zip_code": "78701",
        "people": [
            dict(
                name="Amy",
                age=41,
                marital_history="never married",
                weekly_hours_worked=40,
                weeks_worked=52,
                self_employment_income=79000,
                self_employment_activity="a carpenter",
                coverage="marketplace",
                health_insurance_premiums=3000,
                primary_residence_value=310000,
                real_estate_taxes=4100,
            ),
        ],
        "home": dict(
            tenure="OWNED_OUTRIGHT",
            heating_type="ELECTRICITY",
            pre_subsidy_electricity_expense=1200,
        ),
    },
    "two_returns": {
        "state": "TX",
        "county": "Travis County",
        "city": "Austin",
        "zip_code": "78701",
        "people": [
            dict(
                name="Amy",
                age=40,
                marital_history="never married",
                pre_subsidy_rent=12000,
            ),
            dict(
                name="Ben",
                age=70,
                relation="parent",
                marital_history="never married",
                medicare_part_b_premium=2400,
            ),
        ],
        "home": dict(
            tenure="RENTED",
            heating_type="ELECTRICITY",
            pre_subsidy_electricity_expense=1200,
            returns=[{"members": ["Amy"]}, {"members": ["Ben"]}],
        ),
    },
}


def two_returns():
    return whole(
        "TX",
        RENT | POWER,
        dict(age=40, pre_subsidy_rent=12000),
        dict(age=70, relation="parent", medicare_part_b_premium=2400),
        parent_of=(("b", "a"),),
    )


def names(h):
    return dict(zip(h.people, ("Amy", "Ben", "Cal")))


def arguments(h):
    labels = names(h)
    location = unit_facts(h, "household")[()]
    county, place = location["county_fips"], location["place_fips"]
    people = {p: {"name": label} for p, label in labels.items()}
    home = {}
    groups = units(h, "tax_unit")
    returns = {g: {"members": [labels[p] for p in g]} for g in groups}
    if len(groups) > 1:
        home["returns"] = list(returns.values())
    for (entity, group, key), fact in h.facts.items():
        if key in ("county_fips", "place_fips", "zip_code"):
            continue
        row = home
        if entity == "person":
            row = people[group[0]]
        elif entity == "tax_unit" and len(groups) > 1:
            row = returns[group]
        value = fact.value
        if key == "plan_holder":
            value = labels[value]
        row[key] = float(value) if isinstance(value, Decimal) else value

    def pairs(links):
        return [[labels[a], labels[b]] for a, b in links]

    return dict(
        state=h.state,
        county=places.names()[county],
        city=places.names().get(county[:2] + place, "none"),
        zip_code=location["zip_code"],
        people=list(people.values()),
        married=pairs(h.married_to),
        parents=pairs(h.parent_of),
        claimed=pairs(h.dependent_of),
        home=home,
    )


def named(h, values):
    """Compare by name, independently of the internal IDs."""
    labels = names(h)
    return {
        (kind, tuple(map(labels.get, group)), key): labels.get(v, v)
        for (kind, group, key), v in values.items()
    }


@cache
def expected(make):
    h = make()
    return answers.key(h, names(h), strict=False)


def compare(make, data):
    h = make()
    reply = json.loads(json.dumps(calculate(data), allow_nan=False))
    assert "error" not in reply, reply
    assert 0 < len(reply["read"]) <= 25
    assert "engine" not in json.dumps(reply).lower()
    result = reply["answers"]
    assert list(result) == [a.name for a in answers.ANSWERS]
    actual = {}
    for a in answers.ANSWERS:
        entry = result[a.name]
        assert entry["period"] == ("2026" if a.kind == "money" else "December 2026")
        assert entry["unit"] == ("USD" if a.kind == "money" else "1 yes, 0 no")
        if h.state in a.not_in:
            assert "does not cover" in entry["note"]
        elif a.people:
            for name, value in entry["people"].items():
                actual[f"{name.lower()}_{a.name}"] = value
        else:
            actual[a.name] = entry["value"]
    assert actual == expected(make)


@pytest.mark.parametrize(
    "make", [f for f in (*HOMES, two_returns) if f.__name__ in PRINTED]
)
def test_from_text(make):
    data = PRINTED[make.__name__]
    original = make()
    h, labels, _ = read(data)
    assert labels == names(h)
    assert named(h, records.engine_inputs(h)) == named(
        original, records.engine_inputs(original)
    )
    compare(make, data)


@pytest.mark.parametrize("make", HOMES)
def test_from_record(make):
    compare(make, json.loads(json.dumps(arguments(make()))))


def extra_homes():
    yield whole(
        "TX",
        RENT | dict(utilities_in_rent=True),
        dict(
            age=36,
            is_female=True,
            is_breastfeeding=True,
            pre_subsidy_rent=12000,
            marital_history="divorced",
            divorce_year=2015,
            alimony_income=1000,
            alimony_expense=500,
            child_support_received=500,
            child_support_expense=800,
            social_security_dependents=1000,
            employment_income=50000,
            workers_compensation=300,
            salt_refund_income=200,
            educator_expense=100,
            traditional_ira_contributions=200,
            roth_ira_contributions=200,
            traditional_401k_contributions=200,
            roth_401k_contributions=200,
            ira_active_participant=True,
            coverage="job",
            pre_tax_health_insurance_premiums=600,
            high_deductible_plan=True,
            health_savings_account_payroll_contributions=400,
            **JOB,
        ),
        dict(age=2, relation="child", pre_subsidy_childcare_expenses=500),
        **PARENT,
    )
    yield whole(
        "TX",
        dict(tenure="OWNED_OUTRIGHT", homeowners_insurance=500),
        dict(
            age=60,
            primary_residence_value=80000,
            marital_history="widowed",
            spouse_death_year=2015,
            social_security_disability=6000,
            months_receiving_social_security_disability=30,
            medicare_part_b_premium=2100.36,
            social_security_survivors=300,
            disability_benefits=300,
            survivor_benefits=400,
            taxable_private_pension_income=500,
            tax_exempt_private_pension_income=400,
            financial_assistance=500,
            taxable_ira_distributions=300,
            tax_exempt_ira_distributions=200,
            taxable_401k_distributions=100,
            taxable_403b_distributions=100,
            is_veteran=True,
            va_rated_totally_disabled=True,
            is_disabled=True,
            is_blind=True,
            meets_ssi_disability_criteria=True,
            is_permanently_and_totally_disabled=True,
            is_incapable_of_self_care=True,
            is_tribal_member=True,
            other_coverage="va",
            other_medical_expenses=300,
            medical_supplies=200,
            over_the_counter_health_expenses=100,
        ),
    )
    yield whole(
        "TX",
        RENT
        | POWER
        | dict(
            household_vehicles_owned=1,
            household_vehicles_value=20000,
            has_cooling_expense=True,
            spm_unit_energy_subsidy=100,
            fuel_oil_expense=100,
            bottled_gas_expense=100,
            wood_expense=100,
            coal_expense=100,
            other_heating_fuel_expense=100,
            water_expense=100,
            sewage_expense=100,
            trash_expense=100,
            cooking_fuel_expense=100,
        ),
        dict(
            age=32,
            pre_subsidy_rent=12000,
            schooling="college less than half time",
            american_opportunity_credit_claimed_prior_years=1,
            educational_assistance=500,
            qualified_tuition_expenses=1000,
            pursues_degree=True,
            college_takes_federal_aid=True,
            got_form_1098_t=True,
            finished_four_years_of_college=True,
            car_loan="new",
            auto_loan_interest=300,
            auto_loan_balance=5000,
            stock_assets=20000,
            non_qualified_dividend_income=800,
            qualified_bdc_income=100,
            qualified_reit_and_ptp_income=200,
            short_term_capital_gains=300,
            non_sch_d_capital_gains=500,
            sstb_self_employment_income=5000,
            sstb_self_employment_activity="a lawyer",
            partnership_income=8000,
            partnership_activity="printing",
            works_in_the_business=True,
            partnership_self_employment_net_earnings=5000,
            w2_wages_from_qualified_business=1000,
            unadjusted_basis_qualified_property=3000,
            **JOB,
        ),
    )
    yield whole(
        "TX",
        {},
        dict(
            age=40,
            employment_income=60000,
            unreimbursed_business_employee_expenses=200,
            s_corp_income=6000,
            s_corp_shareholder_medicare_wages=60000,
            partnership_activity="printing",
            **JOB,
        ),
    )


def test_every_fact():
    seen = set()
    for original in [*(make() for make in HOMES), *extra_homes(), two_returns()]:
        h, _, _ = read(arguments(original))

        def values(record):
            return named(record, {k: v.value for k, v in record.facts.items()})

        assert values(h) == values(original)
        seen.update(
            k for (_, _, k), v in values(h).items() if v not in (0, "none", "NONE")
        )
    assert seen == set(records.SPECS)


def test_locations():
    data = PRINTED["carpenter"].copy()
    del data["county"]
    h, _, _ = read(data | dict(state="VA", city="rICHMOND", zip_code="23219"))
    assert unit_facts(h, "household")[()]["county_fips"] == "51760"
    h, _, _ = read(
        data | dict(state="MA", county="mIDdlesex", city="none", zip_code="01742")
    )
    location = unit_facts(h, "household")[()]
    assert location["county_fips"] == "25017"
    assert location["place_fips"] == "none"
    assert location["zip_code"] == "01742"


def test_places_that_are_hard_to_name():
    data = PRINTED["carpenter"].copy()

    def errors(**change):
        return calculate(data | change)["error"]

    # Written with a combining dot in the Census's file.
    alaska = dict(state="AK", county="North Slope Borough", zip_code="99723")
    for city in ("Utqia\u0121vik", "Utqiag\u0307vik"):
        h, _, _ = read(data | alaska | dict(city=city))
        assert unit_facts(h, "household")[()]["place_fips"] == "81920"
    assert "mean austin?" in " ".join(errors(city="Austinn"))
    assert errors(city=None) == ["Give the city, or none if the question names none."]
    del data["county"]
    west = dict(state="CA", city="San Francisco", zip_code="94102")
    assert errors(**west) == ["Give the county."]
    # A city that is its own county, misspelled and without a county.
    maryland = dict(state="MD", city="Baltmore", zip_code="21201")
    (message,) = errors(**maryland)
    assert "Did you mean baltimore?" in message and "county" not in message
    assert "zip_code" not in " ".join(errors(state="Texas"))


def test_other_messages_in_the_words_of_the_form():
    young = deepcopy(PRINTED["carpenter"])
    young["people"][0]["medicare_part_b_premium"] = 2434.80
    aunt = deepcopy(PRINTED["parent_and_child"])
    aunt["people"][1] = dict(name="Ben", age=20, marital_history="never married")
    aunt["people"][1] |= dict(relation="aunt or uncle")
    city = PRINTED["carpenter"] | dict(state="VA", county="Richmond city", city="none")
    taxed = PRINTED["carpenter"] | dict(state="PA", county="Philadelphia")
    for data, words in (
        (young, "medicare_part_b_premium is needed at 65"),
        (aunt, "Ben's relation or age conflicts with claimed."),
        (city | dict(zip_code="23219"), "city, so city can't be none"),
        (
            taxed | dict(city="Philadelphia", zip_code="19102"),
            "The calculator lacks some of Philadelphia's taxes.",
        ),
    ):
        assert words in " ".join(calculate(data)["error"])


def test_whole_numbers():
    data = deepcopy(PRINTED["carpenter"])
    original = read(data)
    data["people"][0]["age"] = float(data["people"][0]["age"])
    assert read(data) == original


def test_words_of_the_form():
    """The form names each fact as the question does, and errors as the form does."""
    person = schema()["properties"]["people"]["items"]["properties"]
    for key, words in {
        "is_disabled": "limits daily activities",
        "meets_ssi_disability_criteria": "severely limits everyday activities",
        "is_incapable_of_self_care": "washing, dressing or eating",
        "months_receiving_social_security_disability": "before 2026)",
        "other_medical_expenses": "this person's own medical care",
        "survivor_benefits": "life insurance",
        "disability_benefits": "employer's disability insurance",
        "long_term_capital_gains": "negative for a loss",
    }.items():
        assert words in person[key]["description"]
    data = deepcopy(PRINTED["parent_and_child"])
    data["people"][1]["relation"] = "spouse"
    parent, child = (person["name"] for person in data["people"])
    wrong = deepcopy(PRINTED["parent_and_child"])
    # The form wants the claimed person first.
    wrong["claimed"] = [[parent, child], [parent, child]]
    wrong["parents"] = [[parent, parent]]
    messages = [" ".join(calculate(d)["error"]) for d in (data, wrong)]
    assert "married" in messages[0]
    assert f"{parent} claimed by {child} repeats" in messages[1]
    assert f"{parent} parents {parent}" in messages[1]
    for word in ("married_to", "dependent_of", "parent_of", "_fips"):
        assert word not in " ".join(messages)


def test_a_result_that_is_no_number(monkeypatch):
    def fake(h, labels, strict):
        return dict.fromkeys(answers.asked(h, labels), float("nan"))

    monkeypatch.setattr(answers, "key", fake)
    assert "calculation failed" in calculate(PRINTED["carpenter"])["error"][0]


def test_return_members():
    data = deepcopy(PRINTED["two_returns"])
    returns = data["home"]["returns"]
    returns.reverse()
    returns[0]["state_withheld_income_tax"] = 200
    h, _, _ = read(data)
    assert unit_facts(h, "tax_unit")[(h.people[1],)]["state_withheld_income_tax"] == 200
    missing = ", ".join(returns.pop()["members"])
    message = f"In home.returns there is none for {missing}."
    assert message in str(calculate(data)["error"])
    assert (
        "even if they don't file"
        in schema()["properties"]["home"]["properties"]["returns"]["description"]
    )


def test_defaults():
    data = deepcopy(PRINTED["carpenter"])
    original = read(data)
    data["people"][0].update(employment_income=0, is_blind=False, schooling="none")
    assert read(data) == original


def test_collect_errors():
    data = deepcopy(PRINTED["parent_and_child"])
    data["people"][0].update(agge=34, employment_income="41600", is_disabled=0)
    data["people"][1]["plan_holder"] = "Amyy"
    data["claimed"] = [["Benn", "Amy"]]
    data["city"] = "Fort Collin"
    data["zip_code"] = 80521
    with pytest.raises(ValueError) as raised:
        read(data)
    errors = calculate(data)["error"]
    assert list(raised.value.args) == errors
    for words in (
        "agge",
        "mean age",
        "employment_income",
        "is_disabled",
        "Amyy",
        "mean Amy",
        "Benn",
        "mean Ben",
        "mean fort collins",
        "zip_code",
    ):
        assert words in " ".join(errors)


@pytest.mark.parametrize(
    "change,word",
    [
        (dict(age=True), "age"),
        (dict(age=1.5), "age"),
        (dict(age=-1), "below"),
        (dict(employment_income=float("nan")), "finite"),
        (dict(marital_history="widowed"), "spouse_death_year"),
        (dict(marital_history="divorced"), "divorce_year"),
        (dict(schooling="college full time"), "finished_four_years_of_college"),
        (dict(tip_income=20), "tipped_occupation"),
        (dict(partnership_income=100), "partnership_activity"),
        (dict(miscellaneous_income=10), "miscellaneous_income_source"),
        (dict(coverage="member"), "plan_holder"),
        (dict(age=70), "medicare_part_b_premium"),
        (dict(schooling="public high school"), "Amy's schooling"),
        (dict(coverage="markeplace"), "mean marketplace"),
    ],
)
def test_person_errors(change, word):
    data = deepcopy(PRINTED["carpenter"])
    data["people"][0].update(change)
    assert word in " ".join(calculate(data)["error"])


@pytest.mark.parametrize(
    "change,word",
    [
        (dict(people=[]), "at least one"),
        (dict(people=[{}]), "name"),
        (dict(people=[{"name": "A"}]), "marital_history"),
        (dict(people=[{"name": "A"}, {"name": "a"}]), "distinct"),
        (dict(home=[]), "object"),
        (dict(parents=[["Amy"]]), "pair"),
        (dict(married="Amy"), "list"),
        (dict(state="Texas"), "two-letter"),
        (dict(county="Traviss County"), "mean travis county"),
        (dict(county="Harris"), "city isn't in its county"),
        (dict(zip_code="7870"), "five digits"),
    ],
)
def test_home_errors(change, word):
    assert word in " ".join(calculate(PRINTED["carpenter"] | change)["error"])


def test_calculation_errors(monkeypatch):
    for error, phrase in [
        (answers.Changes("amy_medicaid"), "January to December"),
        (RuntimeError("private detail"), "calculation failed"),
    ]:

        def fail(*args, **kwargs):
            raise error

        monkeypatch.setattr(answers, "key", fail)
        message = calculate(PRINTED["carpenter"])["error"][0]
        assert phrase in message and str(error) not in message


def test_left_out(monkeypatch):
    def fake(h, labels, strict):
        assert not strict
        return dict.fromkeys(answers.asked(h, labels), 0)

    monkeypatch.setattr(answers, "key", fake)
    data = PRINTED["carpenter"].copy()
    del data["county"]
    reply = calculate(data | dict(state="MD", city="Baltimore", zip_code="21201"))
    assert (
        answers.LEFT_OUT["MD"] in reply["answers"]["state_refundable_credits"]["note"]
    )


def test_schema():
    spec = json.loads(json.dumps(schema()))
    Draft202012Validator.check_schema(spec)
    validator = Draft202012Validator(spec)
    for data in [*PRINTED.values(), *(arguments(make()) for make in HOMES)]:
        validator.validate(data)
    fields = spec["properties"]
    person = fields["people"]["items"]["properties"]
    home = fields["home"]["properties"]
    found = [k for group in (fields, person, home) for k in group]
    assert all("description" in v for k, v in {**person, **home}.items() if k != "name")
    for key in records.SPECS:
        public = {"county_fips": "county", "place_fips": "city"}.get(key, key)
        assert found.count(public) == 1
    assert "engine" not in json.dumps(spec).lower()
    # OpenAI, Anthropic and Google each document these (read in December 2026).
    known = "type description enum minimum maximum items minItems maxItems properties "
    known += "required additionalProperties"

    def keywords(node):
        yield from node
        inner = [node["items"]] if "items" in node else []
        for child in [*inner, *node.get("properties", {}).values()]:
            yield from keywords(child)

    assert set(keywords(spec)) <= set(known.split())


def test_light_import():
    code = (
        "import sys, policybench.calculator_v2; "
        "assert 'policyengine_us' not in sys.modules"
    )
    subprocess.run([sys.executable, "-c", code], check=True)
