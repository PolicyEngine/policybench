"""The answers and the text of the next US question, with invented households."""

import re
from dataclasses import replace
from types import SimpleNamespace

import pytest

from policybench import answers_v2, claims_facts_v2, household_facts_v2
from policybench.answers_v2 import ANSWERS, asked, values
from policybench.engine_situation_v2 import situation
from policybench.fact_spec_v2 import Settled, units
from policybench.household_facts_v2 import Fact, Household
from policybench.question_v2 import TITLES, identity, text

NAMES = {"a": "Maya", "b": "June", "c": "Ruth"}


def home(*ages, state="TX", **links):
    people = tuple(NAMES)[: len(ages)]
    facts = {
        ("person", (p,), key): Fact(value, "assumed")
        for p, age in zip(people, ages, strict=True)
        for key, value in (("age", age), ("is_female", True))
    }
    return Household("example", state, 2026, people, facts, **links)


NAMES_OF_TWO = {"a": "Maya", "b": "June"}


def topic(name, lines, always=()):
    return SimpleNamespace(
        __name__=f"policybench.{name}_facts_v2",
        FACTS=(),
        ALWAYS=tuple(Settled(sentence) for sentence in always),
        INPUTS=(),
        problems=lambda h: [],
        sentences=lambda h, names: lines,
        engine_inputs=lambda h: {},
    )


def test_every_topic_has_a_title():
    found = [
        t.__name__.split(".")[-1].removesuffix("_facts_v2")
        for t in household_facts_v2.TOPICS
    ]
    assert list(TITLES) == found


def test_keys():
    h = home(34, 9, 71)
    names = NAMES
    keys = list(asked(h, names))
    assert keys[:13] == [answer.name for answer in ANSWERS if not answer.people]
    assert keys[13:] == [
        "maya_wic",
        *("maya_medicaid", "june_medicaid", "ruth_medicaid"),
        *("maya_chip", "june_chip"),
        *("maya_medicare", "june_medicare", "ruth_medicare"),
    ]
    assert "local_income_tax" in keys
    assert "local_income_tax" not in asked(home(34, state="OH"), names)
    for age, name, there in (
        (5, "head_start", True),
        # From six, it depends on when the state's children have to go to school.
        (6, "head_start", False),
        (5, "wic", True),
        (11, "wic", False),
        (12, "wic", True),
        (55, "chip", True),
        (56, "chip", False),
    ):
        assert (f"june_{name}" in asked(home(34, age), names)) == there
    with pytest.raises(ValueError, match="have the name June"):
        asked(h, names | {"c": "June"})


def test_text():
    topics = (
        topic("work", ["Maya worked 40 hours a week."], ["Nobody is a soldier."]),
        topic("health", []),
        topic("housing", ["Maya rents the home."]),
    )
    h, names = home(34, 9), {"a": "Maya", "b": "June"}
    parts = text(h, names, topics).split("\n\n")
    assert parts[1:5] == [
        "Work",
        "Maya worked 40 hours a week. Nobody is a soldier.",
        "Housing",
        "Maya rents the home.",
    ]
    lines = parts[-1].splitlines()
    assert [line[2:].split(":")[0] for line in lines] == list(asked(h, names))
    assert "- june_medicare: Is June eligible for Medicare?" in lines
    assert "{" not in "".join(parts)


@pytest.mark.parametrize(
    "state,left_out", [("NJ", "ANCHOR"), ("NY", "the STAR credit"), ("CO", "")]
)
def test_refunds_left_out(state, left_out):
    h = replace(home(34), state=state)
    words = asked(h, {"a": "Maya"})["state_refundable_credits"][2]
    assert words.count("Leave out") == 1 + bool(left_out)
    assert f"pays it out. Leave out {left_out}" in words or not left_out


def test_names():
    h = home(34, 9)
    assert text(h, NAMES_OF_TWO, ())
    for names in ({"a": "Maya"}, {"a": "Maya", "b": "June 2"}, NAMES):
        with pytest.raises(ValueError, match="one plain name"):
            text(h, names, ())
    with pytest.raises(ValueError, match="distinct people"):
        text(Household("x", "CO", 2026, ()), {}, ())


def test_words_name_no_engine():
    words = " ".join(a.words for a in ANSWERS)
    for t in household_facts_v2.TOPICS:
        words += " ".join(rule.sentence for rule in t.ALWAYS)
    assert not re.search(r"PolicyEngine|_|\$\d", words)


def test_identity(monkeypatch):
    monkeypatch.setattr(household_facts_v2, "TOPICS", (claims_facts_v2,))
    h, names = home(34, 9), {"a": "Maya", "b": "June"}
    first = identity(h, names, "json")
    assert first == identity(h, names, "json")
    assert first != identity(h, names, "tool")
    assert first != identity(h, names | {"b": "Rosa"}, "json")
    assert first != identity(home(34, 10), names, "json")


def test_claims_agree_with_the_engine():
    """Each is what the engine takes when nobody says anything, but for one."""
    from policyengine_us.system import system

    other = "takes_up_ak_permanent_fund_dividend_if_eligible"
    for rule in claims_facts_v2.ALWAYS:
        for (entity, name), value in rule.inputs.items():
            variable = system.variables[name]
            assert variable.entity.key == entity, name
            assert type(value) is variable.value_type, name
            assert (variable.default_value == value) is (name != other), name


def test_alaska(monkeypatch):
    monkeypatch.setitem(PLACES, "AK", ("02020", "03000", "99501"))
    for state, says in ("AK", True), ("TX", False):
        adult = dict(age=34, employment_income=40000, pre_subsidy_rent=12000) | JOB
        h = whole(state, RENT | POWER, adult)
        assert ("Permanent Fund" in text(h, {"a": "Maya"})) is says


def test_relief():
    """No cash that the text rules out counts for SNAP."""
    from policyengine_us.system import system

    sources = system.parameters("2026-01-01").gov.usda.snap.income.sources
    stay = {"tanf", "ma_eaedc", "snap_reported_unit_cash_assistance"}
    ends = "_countable_for_snap"
    found = {name.removesuffix(ends) for name in sources.unearned_spm_unit}
    assert found - stay == set(claims_facts_v2.RELIEF)


def test_answers_fit_the_engine():
    from policyengine_us.system import system

    for answer in ANSWERS:
        for name in answer.variables:
            variable = system.variables[name]
            assert variable.value_type in (float, bool), name
            if answer.people:
                assert variable.entity.key == "person", name


def test_values():
    from policyengine_us import Simulation
    from policyengine_us.system import system

    names = {"a": "Maya", "b": "June"}
    links = dict(parent_of=(("a", "b"),), dependent_of=(("b", "a"),))
    h = home(34, 4, state="CO", **links)
    inputs = household_facts_v2.engine_inputs(h, (claims_facts_v2,))
    inputs |= {key: fact.value for key, fact in h.facts.items()}
    inputs["person", ("a",), "employment_income"] = 14000
    sim = Simulation(situation=situation(h, inputs, system.variables))
    found = values(h, names, sim)
    assert list(found) == list(asked(h, names))
    # 7.65% for Social Security and Medicare, and 0.44% for Colorado's paid leave.
    assert found["payroll_tax"] == pytest.approx(14000 * (0.0765 + 0.0044))
    months = [sim.calculate("snap", f"2026-{m:02}").sum() for m in range(1, 13)]
    assert found["snap"] == pytest.approx(sum(months)) and found["snap"] > 0
    assert found["federal_refundable_credits"] > 0
    assert found["june_wic"] == found["june_head_start"] == 1
    assert found["maya_wic"] == found["maya_medicare"] == 0
    assert found["june_early_head_start"] == found["free_school_meals"] == 0
    kinds = {key: answer.kind for key, (answer, _, _) in asked(h, names).items()}
    assert all(v in (0, 1) for key, v in found.items() if kinds[key] == "bool")


# Facts that only some people or homes have.
SOME = {
    "american_opportunity_credit_claimed_prior_years",
    "college_takes_federal_aid",
    "divorce_year",
    "educational_assistance",
    "finished_four_years_of_college",
    "got_form_1098_t",
    "medicare_part_b_premium",
    "miscellaneous_income_source",
    "partnership_activity",
    "plan_holder",
    "pursues_degree",
    "qualified_tuition_expenses",
    "self_employment_activity",
    "spouse_death_year",
    "sstb_self_employment_activity",
    "tipped_occupation",
}
PLACES = {
    "CO": ("08069", "27425", "80521"),
    "FL": ("12031", "35000", "32202"),
    "NY": ("36083", "75484", "12180"),
    "TX": ("48453", "05000", "78701"),
    "MN": ("27053", "43000", "55401"),
    "MD": ("24510", "04000", "21201"),
}


def whole(state, shared, *people, **links):
    """A home with every fact of every topic. What isn't given is none or zero."""
    ids = tuple(NAMES)[: len(people)]
    keys = ("county_fips", "place_fips", "zip_code")
    given = {("household", (), k): v for k, v in zip(keys, PLACES[state], strict=True)}
    for person, row in zip(ids, people, strict=True):
        base = {"marital_history": "never married", "relation": "self"}
        given |= {("person", (person,), k): v for k, v in (base | row).items()}
    empty = Household("whole", state, 2026, ids, **links)
    facts = {}
    for t in household_facts_v2.TOPICS:
        for spec in t.FACTS:
            none = "none" if "none" in spec.choices else "NONE"
            zero = {"bool": False, "enum": none}.get(spec.kind, 0)
            for members in units(empty, spec.entity):
                key = spec.entity, members, spec.name
                value = given.pop(key, shared.get(spec.name))
                if value is None and spec.name in SOME:
                    continue
                facts[key] = Fact(zero if value is None else value, "assumed")
    assert not given
    h = Household("whole", state, 2026, ids, facts, **links)
    assert not household_facts_v2.check(h)
    return h


RENT = dict(tenure="RENTED", heating_type="ELECTRICITY")
POWER = dict(pre_subsidy_electricity_expense=1200)
JOB = dict(weekly_hours_worked=40, weeks_worked=52)
PARENT = dict(parent_of=(("a", "b"),), dependent_of=(("b", "a"),))
SCHOOL = "public elementary or middle school"


def parent_and_child():
    return whole(
        "CO",
        RENT | POWER | dict(state_withheld_income_tax=1150),
        dict(age=34, is_female=True, employment_income=41600, **JOB)
        | dict(pre_subsidy_rent=14400, bank_account_assets=950, coverage="job")
        | dict(employer_sponsored_insurance_premiums=5400)
        | dict(health_insurance_premiums=1800),
        dict(relation="child", age=8, is_female=True, schooling=SCHOOL)
        | dict(coverage="member", plan_holder="a"),
        **PARENT,
    )


def couple_on_medicare():
    # The state pays Medicare's premium for people on SSI.
    couple = dict(marital_history="married", medicare_part_b_premium=0)
    return whole(
        "FL",
        RENT | POWER,
        couple
        | dict(age=72, is_female=True, pre_subsidy_rent=9000)
        # Both live on Social Security.
        | dict(social_security_retirement=9000),
        couple | dict(age=69, relation="spouse", social_security_retirement=6000),
        married_to=(("a", "b"),),
    )


def mother_and_baby(breastfeeding=False):
    return whole(
        "MN",
        RENT | POWER | dict(housing_assistance=6000),
        dict(age=29, is_female=True, employment_income=19000, **JOB)
        | dict(pre_subsidy_rent=15000, bank_account_assets=700)
        | dict(is_breastfeeding=breastfeeding),
        dict(relation="child", age=0),
        **PARENT,
    )


def carpenter():
    return whole(
        "TX",
        POWER | dict(tenure="OWNED_OUTRIGHT", heating_type="ELECTRICITY"),
        dict(age=41, primary_residence_value=310000, real_estate_taxes=4100, **JOB)
        # Too much for the premium tax credit, which would pay part of the premium.
        | dict(self_employment_income=79000, self_employment_activity="a carpenter")
        | dict(coverage="marketplace", health_insurance_premiums=3000),
    )


def test_what_only_some_homes_need(monkeypatch):
    monkeypatch.setitem(PLACES, "IN", ("18097", "36003", "46204"))
    parent = dict(age=32, pre_subsidy_rent=12000, employment_income=40000) | JOB
    extra = dict(
        is_paid_hourly=True, weekly_hours_worked=45, fsla_overtime_premium=2105
    )

    def words(state, age, **more):
        school = SCHOOL if age else "none"
        child = dict(relation="child", age=age, schooling=school)
        h = whole(state, RENT | POWER, parent | more, child, **PARENT)
        return text(h, NAMES_OF_TWO)

    for state, age in (("IN", 8), ("IN", 0), ("TX", 8), ("TX", 0)):
        found = words(state, age)
        assert "can cook and store food." in found
        assert ("for all of 2025 too, and" in found) == (state == "IN" and age > 0)
        assert ("its mother had Medicaid if" in found) == (age == 0)
        assert "Federal law required" not in found
    assert "Federal law required all of the extra half" in words("TX", 8, **extra)
    # Printed tables go by steps, and this form's too.
    assert "a printed table. Round on the way only where the rules" in words("TX", 8)
    assert "of the poverty line, as Form 8962 does." in words("TX", 8)
    assert "behind a pension" in words("TX", 8, taxable_401k_distributions=900)


def owners_and_student():
    """Something of most kinds."""
    plan = dict(coverage="member", plan_holder="a")
    return whole(
        "NY",
        dict(tenure="OWNED_WITH_MORTGAGE", mortgage_payments=14000)
        | dict(first_home_mortgage_balance=200000, second_home_mortgage_balance=70000)
        | dict(first_home_mortgage_origination_year=2020)
        | dict(second_home_mortgage_origination_year=2019)
        | dict(heating_type="NATURAL_GAS", gas_expense=900, phone_expense=300)
        | dict(pre_subsidy_electricity_expense=800, state_withheld_income_tax=3000)
        | dict(household_other_real_estate_equity=50000, household_vehicles_owned=1)
        | dict(household_rental_property_equity=90000, household_vehicles_value=9000),
        dict(age=52, is_female=True, marital_history="married")
        | dict(employment_income=90000, weekly_hours_worked=45, weeks_worked=40)
        | dict(weeks_unemployed=10, unemployment_compensation=4000)
        | dict(tip_income=5000, tipped_occupation="barista", is_paid_hourly=True)
        | dict(primary_residence_value=400000)
        | dict(real_estate_taxes=6000, home_mortgage_interest=9000)
        | dict(second_residence_mortgage_interest=2000, rental_income=8000)
        | dict(partnership_income=9000, partnership_activity="printing")
        | dict(works_in_the_business=True, taxable_interest_income=700)
        | dict(us_govt_interest_person=100, tax_exempt_interest_income=50)
        | dict(qualified_dividend_income=500, long_term_capital_gains=2000)
        | dict(bank_account_assets=9000, stock_assets=100000, bond_assets=9000)
        | dict(charitable_cash_donations=900, charitable_non_cash_donations=300)
        | dict(student_loan_interest=400, coverage="job", high_deductible_plan=True)
        | dict(health_insurance_premiums=2000, health_savings_account_deposits=1000)
        | dict(employer_sponsored_insurance_premiums=9000)
        | dict(
            miscellaneous_income=40,
            miscellaneous_income_source="an award for a short story",
        ),
        dict(relation="spouse", age=50, marital_history="married", weeks_worked=50)
        | dict(self_employment_income=20000, self_employment_activity="a baker")
        | dict(weekly_hours_worked=20, is_veteran=True, veterans_benefits=3000)
        | dict(veterans_benefits_kind="disability", **plan),
        dict(relation="child", age=20, schooling="college full time")
        | dict(pursues_degree=True, college_takes_federal_aid=True)
        | dict(got_form_1098_t=True, finished_four_years_of_college=False)
        | dict(qualified_tuition_expenses=4000, educational_assistance=0)
        | dict(american_opportunity_credit_claimed_prior_years=0, **plan),
        married_to=(("a", "b"),),
        parent_of=(("a", "c"), ("b", "c")),
        dependent_of=(("c", "a"),),
    )


HOMES = (
    parent_and_child,
    couple_on_medicare,
    mother_and_baby,
    carpenter,
    owners_and_student,
)


def others(spec, value):
    if spec.kind == "bool":
        return [not value]
    if spec.kind in ("enum", "text"):
        return [choice for choice in spec.choices if choice != value]
    if spec.kind in ("count", "year"):
        near = {0, 1, 2, 3, value - 1, value + 1}
    else:
        near = {-50, 0, 1, value + 1, value + 100}
    return sorted(near - {value})


@pytest.mark.parametrize("make", HOMES)
def test_the_text_has_whatever_the_engine_gets(make):
    """A change of one fact that leaves the text alone leaves the inputs alone."""
    h = make()
    names = {p: NAMES[p] for p in h.people}
    words, inputs = text(h, names), household_facts_v2.engine_inputs(h)
    valid = 0
    for key, fact in h.facts.items():
        for value in others(household_facts_v2.SPECS[key[2]], fact.value):
            near = replace(h, facts=dict(h.facts) | {key: Fact(value, "assumed")})
            if household_facts_v2.check(near):
                continue
            valid += 1
            if text(near, names) == words:
                assert household_facts_v2.engine_inputs(near) == inputs, (key, value)
    assert valid > 100


def test_a_business_moved_with_its_work():
    """The deduction for a business depends on what it does, so the words that say so
    can't go with the other kind of business."""
    h = carpenter()
    facts = dict(h.facts)
    for (entity, who, key), fact in h.facts.items():
        if key in ("self_employment_income", "self_employment_activity"):
            facts[entity, who, "sstb_" + key] = fact
            del facts[entity, who, key]
            if key == "self_employment_income":
                facts[entity, who, key] = replace(fact, value=0)
    (error,) = household_facts_v2.check(replace(h, facts=facts))
    assert "sstb_self_employment_activity" in error


@pytest.mark.parametrize("make", HOMES)
def test_whole_home(make):
    h = make()
    names = {p: NAMES[p] for p in h.people}
    lines = re.split(r"(?<=\.) ", text(h, names).split("What to give")[0])
    assert len(lines) == len(set(lines))
    faults = {mother_and_baby: "minnesota", owners_and_student: "state_line"}
    if make in faults:
        with pytest.raises(answers_v2.KnownFault, match=faults[make]):
            answers_v2.key(h, names)
    found = answers_v2.key(h, names, strict=make not in faults)
    assert all(value >= 0 for value in found.values())
    if make is parent_and_child:
        assert found["payroll_tax"] == pytest.approx(41600 * (0.0765 + 0.0044))
        # The job's plan covers June, and Colorado serves every pupil for free.
        assert found["june_chip"] == found["premium_tax_credit"] == 0
        assert found["free_school_meals"] == 1
    elif make is couple_on_medicare:
        assert found["maya_medicare"] == found["june_medicare"] == 1
        assert found["federal_income_tax"] == found["payroll_tax"] == 0
        # Two people get 1,491.00 a month in 2026, less 1,250.00 of Social Security
        # apart from the first 20.00.
        assert found["ssi"] == pytest.approx(12 * (1491 - 1230))
    elif make is mother_and_baby:
        assert found["june_wic"] == found["june_early_head_start"] == 1
    elif make is owners_and_student:
        assert found["federal_income_tax"] > 0 and found["state_income_tax"] > 0
        assert found["ruth_medicaid"] == found["snap"] == 0
    else:
        assert found["self_employment_tax"] == pytest.approx(79000 * 0.9235 * 0.153)
        assert found["payroll_tax"] == found["state_income_tax"] == 0


@pytest.mark.parametrize("breastfeeding", [True, False])
def test_wic_after_a_birth(breastfeeding):
    """In December the baby is 11 months old. WIC then helps a mother who
    breastfeeds, and any other has six months."""
    h = mother_and_baby(breastfeeding)
    found = answers_v2.key(h, NAMES_OF_TWO, strict=False)
    assert found["maya_wic"] == breastfeeding


# At $55,000 Maryland would help the child to pay for a plan.
@pytest.mark.parametrize("wages", [55000, 85000])
@pytest.mark.parametrize("plan", [None, "marketplace"])
def test_a_childs_plan(plan, wages):
    """Medicaid takes a parent only if the child has insurance, which in Maryland goes
    for children below 21. Nobody has a plan that the text doesn't name."""
    from policyengine_us import Simulation
    from policyengine_us.system import system

    bought = dict(coverage=plan, health_insurance_premiums=4800) if plan else {}
    h = whole(
        "MD",
        {},
        dict(age=44, employment_income=18000, **JOB),
        dict(age=20, relation="child", employment_income=wages, **JOB) | bought,
        parent_of=(("a", "b"),),
    )
    inputs = household_facts_v2.engine_inputs(h)
    sim = Simulation(situation=situation(h, inputs, system.variables))
    found = values(h, NAMES_OF_TWO, sim)
    assert found["maya_medicaid"] == bool(plan)
    assert (found["premium_tax_credit"] == 0) == bool(plan)


def test_hours_in_a_month():
    """Work is spread over the year. In Maryland, 32 hours for 24 weeks are 64 hours
    a month, and below 100 hours cash aid takes off half as much for child care."""

    def answers(weeks):
        h = whole(
            "MD",
            {},  # Without costs of the home, SNAP stays below its maximum.
            dict(age=25, employment_income=8400)
            | dict(weekly_hours_worked=32, weeks_worked=weeks),
            dict(age=4, relation="child", pre_subsidy_childcare_expenses=2400),
            **PARENT,
        )
        # From February the state would count less of her pay, as a recipient's.
        with pytest.raises(answers_v2.KnownFault, match="tanf_recipient"):
            answers_v2.key(h, NAMES_OF_TWO)
        found = answers_v2.key(h, NAMES_OF_TWO, strict=False)
        return found["tanf"], found["snap"]

    (tanf, snap), (more_tanf, less_snap) = answers(24), answers(38)
    # Child care of 200.00 a month counts in full or up to 100.00.
    assert more_tanf - tanf == pytest.approx(12 * 100)
    # SNAP falls by 30 percent of the cash aid.
    assert snap - less_snap == pytest.approx(12 * 30, abs=12)


@pytest.mark.parametrize("age, said", [(17, False), (18, True)])
def test_a_home_with_more_grown_people_is_one_economic_unit(age, said):
    adult = dict(age=45, employment_income=30000, pre_subsidy_rent=7200) | JOB
    h = whole("TX", RENT | POWER, adult, dict(age=age, relation="child"), **PARENT)
    names = {p: NAMES[p] for p in h.people}
    assert ("one economic unit" in text(h, names)) == said
