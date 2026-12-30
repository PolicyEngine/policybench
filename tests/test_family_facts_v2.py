"""Invented families in New York in 2026."""

import re
from collections import Counter
from dataclasses import replace

import pytest
from hypothesis import given
from hypothesis import strategies as st

from policybench import family_facts_v2 as family
from policybench import household_facts_v2 as record
from policybench.engine_situation_v2 import situation
from policybench.family_facts_v2 import CARE, COLLEGE, PAYMENTS, PRIOR, sentences
from policybench.household_facts_v2 import Fact, Household

NAMES = dict(a="Iris", b="Owen", c="Lee", d="Ruth")
NY = dict(
    county_fips="36047",
    place_fips="51000",
    zip_code="11201",
)
ALBANY = dict(
    county_fips="36001",
    place_fips="none",
    zip_code="12009",
)
TROY = dict(
    county_fips="36083",
    place_fips="75484",
    zip_code="12180",
)
HERE = "The home is in New York City, in Kings County, New York, with ZIP code 11201."
OWNER = "Iris runs the home."


def row(relation="self", age=38, history="never married", **changes):
    return {
        "relation": relation,
        "age": age,
        "is_female": relation == "self",
        "marital_history": history,
        "schooling": "none",
        **dict.fromkeys(PAYMENTS.keys() - set(COLLEGE), 0),
        **changes,
    }


CHILD = row("child", 9, schooling="public elementary or middle school")
STUDENT = row(
    age=22,
    schooling="college full time",
    pursues_degree=True,
    college_takes_federal_aid=True,
    got_form_1098_t=True,
    finished_four_years_of_college=False,
    qualified_tuition_expenses=4000,
    educational_assistance=0,
    **{PRIOR: 0},
)
DIVORCED = row(history="divorced", divorce_year=2017)
LINKS = dict(parent_of=(("a", "b"),), dependent_of=(("b", "a"),))
PAIR = (("a", "b"),)


def home(*rows, location=NY, **links):
    people = tuple(NAMES)[: len(rows)]
    facts = {("household", (), k): Fact(v, "assumed") for k, v in location.items()}
    for p, data in zip(people, rows, strict=True):
        facts.update({("person", (p,), k): Fact(v, "assumed") for k, v in data.items()})
    return Household("invented", "NY", 2026, people, facts, **links)


def check(h):
    return record.check(h, (family,))


def inputs(h):
    assert not check(h)
    return record.engine_inputs(h, (family,))


def test_student():
    h = home(STUDENT | {PRIOR: 1, "educational_assistance": 750}, location=ALBANY)
    assert not check(h)
    assert sentences(h, NAMES) == [
        "The home is in Albany County, New York, with ZIP code 12009, in none of the "
        "Census Bureau's places.",
        OWNER,
        "Iris is a woman of 22.",
        "Iris has never married.",
        "Iris attends college full time.",
        "Iris is working toward a degree.",
        "Iris's college accepts federal student aid.",
        "Iris received Form 1098-T with the college's tax number.",
        "The American opportunity credit was claimed for Iris in one earlier year.",
        "Iris's tuition and required fees cost $4,000.",
        "Iris received $750 in scholarships and grants.",
    ]


def test_parent():
    h = home(
        DIVORCED | dict(alimony_income=900, child_support_received=2100),
        CHILD | {CARE: 3000},
        **LINKS,
    )
    assert not check(h)
    assert sentences(h, NAMES) == [
        HERE,
        OWNER,
        "Iris is a woman of 38.",
        "Iris divorced in 2017.",
        "Iris received $2,100 in court-ordered child support.",
        "Iris received $900 in alimony.",
        "Owen is a boy of 9.",
        "Owen is Iris's child.",
        "Owen has never married.",
        "Owen attends public elementary or middle school full time.",
        "Care for Owen cost $3,000 so the adults could work.",
        "Iris claims Owen as a dependent.",
    ]


def couple():
    return home(
        row(history="married"),
        row("spouse", 42, "married"),
        row("child", 3),
        row("sibling", 35, "widowed", is_female=True, spouse_death_year=2015),
        married_to=PAIR,
        parent_of=(("a", "c"), ("b", "c")),
        dependent_of=(("c", "b"),),
    )


def test_couple():
    h = couple()
    assert not check(h)
    assert sentences(h, NAMES) == [
        HERE,
        OWNER,
        "Iris is a woman of 38.",
        "Owen is a man of 42.",
        "Lee is a boy of 3.",
        "Lee is Iris's child.",
        "Lee has never married.",
        "Ruth is a woman of 35.",
        "Ruth is Iris's sibling.",
        "Ruth's spouse died in 2015.",
        "Iris and Owen are married.",
        "Owen is a parent of Lee.",
        "Owen claims Lee as a dependent.",
    ]


@pytest.mark.parametrize("key", [s.name for s in family.FACTS])
def test_one_change(key):
    if key in NY:
        # Averill Park is in Troy's county, and a new county needs a home outside.
        near = ALBANY | dict(place_fips="03320")
        base = TROY | (dict(place_fips="none") if key == "county_fips" else {})
        a = home(row(), location=base)
        b = home(row(), location=base | {key: near[key]})
    elif key == "relation":
        a = home(row(), row("partner"))
        b = home(row(), row("sibling"))
    elif key == CARE:
        a, b = home(row(), CHILD, **LINKS), home(row(), CHILD | {CARE: 1}, **LINKS)
    elif key == "marital_history":
        a, b = home(row()), home(DIVORCED)
    elif key == "spouse_death_year":
        a, b = (home(row(history="widowed", spouse_death_year=y)) for y in (2015, 2025))
    else:
        base = STUDENT if key in COLLEGE or key == "schooling" else DIVORCED
        value = base[key]
        if key == "schooling":
            other = "college at least half time"
        else:
            other = not value if isinstance(value, bool) else value + 1
        a, b = home(base), home(base | {key: other})
    assert inputs(a) != inputs(b)
    assert sentences(a, NAMES) != sentences(b, NAMES)


@given(st.fixed_dictionaries(dict.fromkeys(PAYMENTS, st.integers(0, 100000))))
def test_amounts(amounts):
    adult = STUDENT | DIVORCED | {"schooling": "college full time"}
    adult.update(amounts)
    adult[CARE] = 0
    h = home(adult, CHILD | {CARE: amounts[CARE]}, **LINKS)
    words = " ".join(sentences(h, NAMES))
    assert Counter(re.findall(r"\$[\d,]+", words)) == Counter(
        f"${n:,}" for n in amounts.values() if n
    )
    data = inputs(h)
    for k, amount in amounts.items():
        assert sum(data["person", (p,), k] for p in h.people) == amount


@pytest.mark.parametrize("key", COLLEGE)
def test_college_required_only_for_students(key):
    for h in (
        home({k: v for k, v in STUDENT.items() if k != key}),
        home(row(**{key: 0 if key in PAYMENTS or key == PRIOR else False})),
    ):
        assert any("schooling" in e and key in e for e in check(h))


@pytest.mark.parametrize(
    "h,key",
    [
        (home(row("parent")), "relation"),
        (home(row(), row()), "relation"),
        (home(row(), row("spouse")), "married_to"),
        (home(row(), row("partner"), married_to=PAIR), "partner"),
        (home(row(), row("sibling"), married_to=PAIR), "spouse"),
        (home(row(), CHILD), "parent_of"),
        (home(row(history="married")), "marital_history"),
        (home(row(), row("spouse"), married_to=PAIR), "marital_history"),
        (home(row(history="divorced")), "divorce_year"),
        (home(row(divorce_year=2018)), "divorce_year"),
        (home(DIVORCED | dict(divorce_year=2027)), "divorce_year"),
        (home(row(history="widowed")), "spouse_death_year"),
        (home(row(spouse_death_year=2025)), "spouse_death_year"),
        (home(row(history="widowed", spouse_death_year=2026)), "spouse_death_year"),
        (home(row(history="widowed", spouse_death_year=2027)), "spouse_death_year"),
        (
            home(row(), CHILD, row("sibling"), dependent_of=(("c", "b"), ("b", "a"))),
            "dependent_of",
        ),
        (
            home(
                row(history="married"),
                row("spouse", history="married"),
                row("parent"),
                married_to=PAIR,
                dependent_of=(("a", "c"),),
            ),
            "dependent_of",
        ),
        (home(row(), dependent_of=(("a", "x"),)), "dependent_of"),
        (
            home(
                row(),
                CHILD,
                row("sibling"),
                row("parent"),
                parent_of=PAIR,
                dependent_of=(("b", "a"), ("d", "c")),
            ),
            "home costs",
        ),
        (home(row(age=4, schooling="public high school")), "schooling"),
        (home(row(age=21, schooling="private high school")), "schooling"),
        (home(STUDENT | dict(age=15)), "schooling"),
        (home(row(age=8, **{CARE: 1})), CARE),
        (home(row(), CHILD | {"age": 13, CARE: 1}, **LINKS), CARE),
        (home(row(alimony_income=1)), "alimony_income"),
        (home(row(alimony_expense=1)), "alimony_expense"),
        (home(row(), location=NY | dict(county_fips="06001")), "county_fips"),
        (home(row(), location=ALBANY | dict(place_fips="99999")), "place_fips"),
        (home(row(), location=NY | dict(zip_code="1120")), "zip_code"),
        (home(row(), location=NY | dict(place_fips="none")), "place_fips"),
        (home({k: v for k, v in row().items() if k != "age"}), "missing age"),
        (home(row(), location=NY | dict(place_fips="84000")), "place_fips"),
        (home(row(), row("aunt or uncle", 23), dependent_of=(("b", "a"),)), "relation"),
        (home(row(age=20), row("sibling", 20), dependent_of=(("b", "a"),)), "age"),
        (home(row(), location=ALBANY | dict(county_fips="36047")), "county_fips"),
        # Codes of the wrong length, and a village of Albany County seen from Troy's.
        (home(row(), location=ALBANY | dict(place_fips="001")), "place_fips"),
        (home(row(), location=ALBANY | dict(county_fips="3601000")), "county_fips"),
        (home(row(), location=TROY | dict(county_fips="36001")), "place_fips"),
        (
            home(
                row(history="widowed", spouse_death_year=2025),
                row("grandchild", 8),
                dependent_of=(("b", "a"),),
            ),
            "spouse_death_year",
        ),
        # Her own child, whom she doesn't claim, may live on her money or on its own.
        (
            home(
                row(age=60, history="widowed", spouse_death_year=2025),
                row("child", 26),
                parent_of=PAIR,
            ),
            "spouse_death_year",
        ),
        (home(row(), row("parent", 38), parent_of=(("b", "a"),)), "too young"),
        (home(row(), row("grandparent", 30)), "conflicts with age"),
        (home(row(), row("grandchild", 40)), "conflicts with age"),
        (home(row(), location=NY | dict(county_fips="36001")), "county_fips"),
        (
            home(row(), row("sibling"), row("cousin", 9), dependent_of=(("c", "b"),)),
            "needs parent_of",
        ),
    ],
)
def test_problems(h, key):
    assert any(key in e for e in check(h))


@pytest.mark.parametrize(
    "relation,words,related",
    [
        ("niece or nephew", "nephew", True),
        ("aunt or uncle", "uncle", True),
        ("cousin", "cousin", False),
        ("unrelated", "", False),
    ],
)
def test_relatives(relation, words, related):
    age = 30 if relation == "aunt or uncle" else 15
    h = home(row(), row(relation, age), dependent_of=(("b", "a"),))
    values = inputs(h)
    assert values["person", ("b",), "is_related_to_head_or_spouse"] == related
    # Massachusetts counts a cousin for its cash aid.
    local = values["person", ("b",), "is_tafdc_related_to_head_or_spouse"]
    assert local == (relation != "unrelated")
    line = f"Owen is Iris's {words}." if words else "Owen is unrelated to Iris."
    assert line in sentences(h, NAMES)


def test_baby():
    h = home(row(), row("child", 0), **LINKS)
    assert inputs(h)["person", ("b",), "age"] == 11 / 12
    assert inputs(h)["person", ("b",), "birth_year"] == 2026
    assert "Owen is a boy born on January 1, 2026." in sentences(h, NAMES)


@pytest.mark.parametrize(
    "schooling,there", [("public high school", True), ("none", False)]
)
def test_meals_at_school(schooling, there):
    h = home(row(), row("child", 16, schooling=schooling), **LINKS)
    settled = " ".join(rule.sentence for rule in family.ALWAYS if rule.about(h))
    assert ("Every school serves" in settled) == there


@pytest.mark.parametrize("state,count", [("WI", 1), ("MA", 1), ("MN", 0)])
def test_babies_and_tanf(state, count):
    h = home(row(), row("child", 0), **LINKS)
    h = Household(h.id, state, h.year, h.people, h.facts, h.parent_of, h.married_to)
    assert sum("age 0" in error for error in check(h)) == count


@pytest.mark.parametrize(
    "state,relation,age,count",
    [
        ("MA", "unrelated", 9, 1),
        ("MA", "cousin", 17, 1),
        ("MA", "unrelated", 18, 0),
        ("MA", "sibling", 9, 0),
        ("CT", "unrelated", 9, 0),
    ],
)
def test_a_child_of_no_kin(state, relation, age, count):
    h = home(row(), row(relation, age), dependent_of=(("b", "a"),))
    h = replace(h, state=state)
    assert sum("no kin" in error for error in check(h)) == count


@pytest.mark.parametrize(
    "state,school,pay,count",
    [
        ("RI", "none", 0, 1),
        ("RI", "public high school", 9000, 0),
        ("MI", "public high school", 9000, 1),
        ("MI", "public high school", 0, 0),
        ("MI", "none", 9000, 0),
        ("OH", "none", 9000, 0),
    ],
)
def test_turning_18_and_tanf(state, school, pay, count):
    h = home(row(), row("child", 18, schooling=school), **LINKS)
    facts = {**h.facts, ("person", ("b",), "employment_income"): Fact(pay, "assumed")}
    h = Household(h.id, state, h.year, h.people, facts, h.parent_of)
    assert sum("is 18" in error for error in family.problems(h)) == count


def test_independent_work_at_18_in_michigan():
    """Michigan's TANF counts it, and the student isn't anybody's dependent here."""
    h = home(row(), row("child", 18, schooling="public high school"), **LINKS)
    key = ("person", ("b",), "sstb_self_employment_income")
    h = replace(
        h, state="MI", dependent_of=(), facts=h.facts | {key: Fact(9600, "assumed")}
    )
    assert any("is 18" in error for error in family.problems(h))


@pytest.mark.parametrize("age,count", [(17, 0), (18, 1)])
def test_too_old_for_middle_school(age, count):
    school = "public elementary or middle school"
    h = home(row(), row("child", age, schooling=school), **LINKS)
    assert sum("too old" in error for error in family.problems(h)) == count


@pytest.mark.parametrize("age,count", [(17, 0), (18, 1), (19, 0)])
def test_finishing_high_school(age, count):
    h = home(row(), row("child", age, schooling="public high school"), **LINKS)
    settled = [rule.sentence for rule in family.ALWAYS if rule.about(h)]
    assert sum("before turning 19" in line for line in settled) == count
    assert inputs(h)["person", ("b",), "nd_tanf_expected_to_finish_school_before_19"]


def test_census_places():
    names = family.census_names()
    assert names["36061"] == "New York County"
    assert names["2938000"] == "Kansas City"
    assert {code[:2] for code in names} == {
        getattr(family.states, state).fips for state in record.STATES
    }
    assert names["0236400"] == "Juneau"
    assert not [name for name in names.values() if name.endswith(" and")]
    assert set(family.COVERED) <= names.keys()
    places = [(code[:2], name) for code, name in names.items() if len(code) == 7]
    assert len(set(places)) == len(places) > 30_000


@pytest.mark.parametrize(
    "state,county,place,where",
    [
        ("MD", "24510", "04000", "in Baltimore, Maryland"),
        ("MO", "29510", "65000", "in St. Louis, Missouri"),
        ("KY", "21111", "48006", "in Louisville, in Jefferson County, Kentucky"),
        ("DC", "11001", "50000", "in Washington, District of Columbia"),
    ],
)
def test_cities(state, county, place, where):
    code = dict(county_fips=county, place_fips=place, zip_code="20001")
    h = home(row(), location=code)
    h = Household(h.id, state, h.year, h.people, h.facts)
    assert not check(h)
    assert sentences(h, NAMES)[0] == f"The home is {where}, with ZIP code 20001."
    wrong = dict(h.facts) | {("household", (), "place_fips"): Fact("none", "assumed")}
    assert check(Household(h.id, state, h.year, h.people, wrong))


@pytest.mark.parametrize(
    "state,county,place,fits",
    [
        ("MD", "24510", "04000", True),
        ("MD", "24005", "04000", False),  # Baltimore isn't in Baltimore County.
        ("MO", "29189", "65000", False),  # Nor is St. Louis in St. Louis County.
        ("DE", "10003", "77580", True),
        ("DE", "10005", "77580", False),  # Wilmington, and Sussex County
        ("CT", "09003", "37000", True),  # Hartford
        ("CT", "09110", "37000", False),  # The engine doesn't have the regions.
        ("NV", "32510", "09700", True),
        ("NV", "32510", "510", False),
    ],
)
def test_places_and_counties(state, county, place, fits):
    code = dict(county_fips=county, place_fips=place, zip_code="20001")
    h = home(row(), location=code)
    h = Household(h.id, state, h.year, h.people, h.facts)
    assert (not check(h)) == fits


def test_counties_are_the_engines():
    from policyengine_us.tools.geography.county_helpers import (
        load_county_fips_dataset,
    )

    table = load_county_fips_dataset()
    known = dict(zip(table["county_fips"], table["county_name"], strict=True))
    ours = {k: v for k, v in family.census_names().items() if len(k) == 5}
    assert ours.items() <= known.items()


def test_input_types():
    from policyengine_us.system import system

    for (entity, _, key), value in inputs(couple()).items():
        variable = system.variables[key]
        assert variable.entity.key == entity
        if hasattr(variable, "possible_values"):
            assert value in variable.possible_values.__members__
        else:
            assert type(value) is variable.value_type, key


def simulation(h):
    from policyengine_us import Simulation
    from policyengine_us.system import system

    data = inputs(h)
    data["person", ("a",), "employment_income"] = 40000
    return Simulation(situation=situation(h, data, system.variables))


def test_returns():
    sim = simulation(couple())
    statuses = sim.calculate("filing_status", 2026).decode_to_str()
    assert list(statuses) == ["JOINT", "SINGLE"]
    assert list(sim.calculate("parent_1_id", 2026)) == [0, 0, 1, 0]
    assert list(sim.calculate("parent_2_id", 2026)) == [0, 0, 2, 0]


@pytest.mark.parametrize(
    "year,status",
    [
        (None, "HEAD_OF_HOUSEHOLD"),
        (2025, "SURVIVING_SPOUSE"),
        (2015, "HEAD_OF_HOUSEHOLD"),
    ],
)
def test_parent_return(year, status):
    adult = row(history="widowed", spouse_death_year=year) if year else row()
    sim = simulation(home(adult, CHILD, **LINKS))
    assert sim.calculate("filing_status", 2026).decode_to_str()[0] == status


@pytest.mark.parametrize("location,city", [(NY, True), (ALBANY, False)])
def test_city(location, city):
    sim = simulation(home(row(), location=location))
    assert sim.calculate("in_nyc", 2026)[0] == city


@pytest.mark.parametrize("children", [1, 2])
def test_care(children):
    kids = [CHILD | {CARE: 3000}, row("child", 6)][:children]
    links = (("a", "b"), ("a", "c"))[:children]
    claims = tuple((b, a) for a, b in links)
    h = home(row(), *kids, parent_of=links, dependent_of=claims)
    sim = simulation(h)
    assert sim.calculate("cdcc_qualifying_childcare_expenses", 2026)[0] == 3000.0000
    monthly = sim.calculate("snap_dependent_care_deduction", "2026-01")[0]
    assert monthly == 3000.0000 / 12


@pytest.mark.parametrize("finished,credit", [(False, 2500.0000), (True, 0.0000)])
def test_tuition(finished, credit):
    # 100% of the first $2,000 plus 25% of the next $2,000.
    sim = simulation(home(STUDENT | dict(finished_four_years_of_college=finished)))
    assert sim.calculate("american_opportunity_credit", 2026)[0] == credit


def test_support():
    adult = DIVORCED | dict(child_support_received=2100, alimony_income=900)
    before = simulation(home(DIVORCED, CHILD, **LINKS))
    after = simulation(home(adult, CHILD, **LINKS))
    key = "school_meal_countable_income"
    difference = after.calculate(key, 2026)[0] - before.calculate(key, 2026)[0]
    assert difference == 2100.0000 + 900.0000
