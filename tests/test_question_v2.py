"""The answers and the text of the next US question, with invented households."""

import re
from types import SimpleNamespace

import pytest

from policybench import claims_facts_v2, household_facts_v2
from policybench.answers_v2 import ANSWERS, asked, values
from policybench.engine_situation_v2 import situation
from policybench.fact_spec_v2 import units
from policybench.household_facts_v2 import Fact, Household
from policybench.question_v2 import TITLES, identity, text

NAMES = {"a": "Maya", "b": "June", "c": "Ruth"}


def home(*ages, state="CO", **links):
    people = tuple(NAMES)[: len(ages)]
    facts = {
        ("person", (p,), "age"): Fact(age, "assumed")
        for p, age in zip(people, ages, strict=True)
    }
    return Household("example", state, 2026, people, facts, **links)


NAMES_OF_TWO = {"a": "Maya", "b": "June"}


def topic(name, lines, always=()):
    return SimpleNamespace(
        __name__=f"policybench.{name}_facts_v2",
        FACTS=(),
        ALWAYS=tuple((sentence, {}) for sentence in always),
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
        *("maya_wic", "june_wic", "ruth_wic"),
        *("maya_medicaid", "june_medicaid", "ruth_medicaid"),
        *("maya_chip", "june_chip", "ruth_chip"),
        *("maya_medicare", "june_medicare", "ruth_medicare"),
        "june_head_start",
        "june_early_head_start",
    ]
    assert "june_head_start" in asked(home(34, 17), names)
    assert "june_head_start" not in asked(home(34, 18), names)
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
    words += " ".join(sentence for sentence, _ in claims_facts_v2.ALWAYS)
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
    """Each is what the engine takes when nobody says anything."""
    from policyengine_us.system import system

    for _, settled in claims_facts_v2.ALWAYS:
        for (entity, name), value in settled.items():
            variable = system.variables[name]
            assert variable.entity.key == entity, name
            assert type(value) is variable.value_type, name
            assert variable.default_value == value, name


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
    h = home(34, 4, parent_of=(("a", "b"),), dependent_of=(("b", "a"),))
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
    "months_old",
    "partnership_activity",
    "plan_holder",
    "pursues_degree",
    "qualified_tuition_expenses",
    "self_employment_activity",
    "spouse_death_year",
    "sstb_self_employment_activity",
    "tipped_occupation",
    "treasury_tipped_occupation_code",
    "unemployment_compensation_months",
    "unemployment_compensation_start_month",
}
PLACES = {
    "CO": ("Larimer County", "08069", "Fort Collins", "27425", "80521"),
    "FL": ("Duval County", "12031", "Jacksonville", "35000", "32202"),
    "TX": ("Travis County", "48453", "Austin", "05000", "78701"),
    "WI": ("Dane County", "55025", "Madison", "48000", "53703"),
}


def whole(state, shared, *people, **links):
    """A home with every fact of every topic. What isn't given is none or zero."""
    ids = tuple(NAMES)[: len(people)]
    keys = ("county_name", "county_fips", "place_name", "place_fips", "zip_code")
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


def mother_and_baby(months=4):
    return whole(
        "WI",
        RENT | POWER | dict(housing_assistance=6000),
        dict(age=29, is_female=True, employment_income=19000, **JOB)
        | dict(pre_subsidy_rent=15000, bank_account_assets=700),
        dict(relation="child", age=0, months_old=months),
        **PARENT,
    )


def carpenter():
    return whole(
        "TX",
        POWER | dict(tenure="OWNED_OUTRIGHT", heating_type="ELECTRICITY"),
        dict(age=41, primary_residence_value=310000, real_estate_taxes=4100, **JOB)
        | dict(self_employment_income=59000, self_employment_activity="a carpenter")
        | dict(coverage="marketplace", health_insurance_premiums=3000),
    )


@pytest.mark.parametrize(
    "make", [parent_and_child, couple_on_medicare, mother_and_baby, carpenter]
)
def test_whole_home(make):
    from policyengine_us import Simulation
    from policyengine_us.system import system

    h = make()
    names = {p: NAMES[p] for p in h.people}
    lines = re.split(r"(?<=\.) ", text(h, names).split("What to give")[0])
    assert len(lines) == len(set(lines))
    inputs = household_facts_v2.engine_inputs(h)
    sim = Simulation(situation=situation(h, inputs, system.variables))
    found = values(h, names, sim)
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
    else:
        assert found["self_employment_tax"] == pytest.approx(59000 * 0.9235 * 0.153)
        assert found["payroll_tax"] == found["state_income_tax"] == 0


@pytest.mark.parametrize("months,eligible", [(4, 1), (7, 0)])
def test_wic_after_a_birth(months, eligible):
    """A mother who doesn't breastfeed has six months."""
    from policyengine_us import Simulation
    from policyengine_us.system import system

    h = mother_and_baby(months)
    inputs = household_facts_v2.engine_inputs(h)
    sim = Simulation(situation=situation(h, inputs, system.variables))
    assert values(h, NAMES_OF_TWO, sim)["maya_wic"] == eligible
