import json
import subprocess
import sys
from dataclasses import FrozenInstanceError, replace
from datetime import date
from decimal import Decimal, localcontext
from types import SimpleNamespace

import pytest
from hypothesis import given
from hypothesis import strategies as st

from policybench import household_facts_v2 as record
from policybench.engine_situation_v2 import situation
from policybench.fact_spec_v2 import Settled, listed, missing, some, units
from policybench.household_facts_v2 import SPECS, Fact, FactSpec, Household, check
from policybench.prompt_contract_v2 import canonical_household, question_id, value_text

PEOPLE = ("zoe", "ben", "amy")
OUTPUTS = ("b", "a", "c")

EXAMPLES = (
    FactSpec("age", "person", "count", "years", "year", 0, 125),
    FactSpec("wages", "person", "money", "USD", "year", 0),
    FactSpec("profit", "person", "money", "USD", "year"),
    FactSpec("hourly_wage", "person", "money", "USD", "hour", 0, cents=True),
    FactSpec("hours", "person", "hours", "hours", "week", 0, 168),
    FactSpec("weeks", "person", "count", "weeks", "year", 0, 53),
    FactSpec("student", "person", "bool", "yes/no", "year"),
    FactSpec("birth_date", "person", "date", "date", "once"),
    FactSpec("arrival_year", "person", "year", "year", "once", 1, 9999),
    FactSpec("occupation", "person", "text", "label", "year"),
    FactSpec("marriage_date", "couple", "date", "date", "once"),
    FactSpec("joint_account", "couple", "bool", "yes/no", "year"),
    FactSpec("donations", "tax_unit", "money", "USD", "year", 0),
    FactSpec("files", "tax_unit", "bool", "yes/no", "year"),
    FactSpec("food", "spm_unit", "money", "USD", "month", 0),
    FactSpec("savings_rate", "spm_unit", "rate", "fraction", "year", 0, 1),
    FactSpec("rent", "household", "money", "USD", "month", 0),
    FactSpec("rooms", "household", "count", "rooms", "year", 0),
    FactSpec("tenure", "household", "enum", "type", "year", choices=("own", "rent")),
)


@pytest.fixture(scope="module", autouse=True)
def example_registry():
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(record, "TOPICS", ())
        patch.setattr(record, "FACTS", EXAMPLES)
        for name in tuple(SPECS):
            patch.delitem(SPECS, name)
        for spec in EXAMPLES:
            patch.setitem(SPECS, spec.name, spec)
        yield


def person(name, who="zoe"):
    return "person", (who,), name


def assumed(value):
    return Fact(value, "assumed")


FACTS = {
    person("student", "amy"): assumed(True),
    person("wages"): Fact(41600, "observed", "example"),
    person("age"): Fact(36, "imputed", "example"),
    ("household", (), "rent"): assumed(800),
    ("couple", PEOPLE[:2], "marriage_date"): assumed(date(2010, 5, 1)),
    ("tax_unit", PEOPLE, "files"): assumed(True),
    ("spm_unit", PEOPLE, "savings_rate"): assumed(0.125),
}


def home(facts=FACTS):
    return Household(
        "sample",
        "CA",
        2025,
        PEOPLE,
        facts,
        parent_of=(("zoe", "amy"),),
        married_to=(("zoe", "ben"),),
        dependent_of=(("amy", "zoe"),),
    )


def identity(h, outputs=OUTPUTS):
    return question_id(h, "example", outputs, "json")


@given(st.permutations(tuple(FACTS)))
def test_registry_order(keys):
    h = home({k: FACTS[k] for k in keys})
    assert [k for k in h.facts if k[0] == "person"] == [
        person("age"),
        person("wages"),
        person("student", "amy"),
    ]
    assert json.dumps(canonical_household(h), default=str) == json.dumps(
        canonical_household(home()), default=str
    )
    assert identity(h) == identity(home())


def test_order_of_parents():
    """Parents come in the order of the people, not of the letters in their IDs."""
    both = tuple((parent, "amy") for parent in PEOPLE if parent != "amy")
    for pairs in (both, both[::-1]):
        assert replace(home(), parent_of=pairs).parent_of == both


@given(
    st.integers(0, 125).filter(lambda n: n != 36),
    st.sampled_from(tuple(FACTS)),
    st.permutations(PEOPLE),
    st.permutations(OUTPUTS),
)
def test_identity_changes(age, key, people, outputs):
    h = home()
    original = identity(h)
    assert not check(h)
    changed = home({**FACTS, person("age"): replace(FACTS[person("age")], value=age)})
    assert not check(changed)
    assert identity(changed) != original
    assert identity(home({k: v for k, v in FACTS.items() if k != key})) != original
    reordered = identity(replace(h, people=people))
    assert (reordered == original) == (tuple(people) == PEOPLE)
    assert (identity(h, outputs) == original) == (tuple(outputs) == OUTPUTS)
    name = key[-1]
    with pytest.MonkeyPatch.context() as patch:
        patch.setitem(SPECS, name, replace(SPECS[name], unit="different"))
        assert identity(h) != original


def test_other_identity_inputs():
    h = home()
    assert len(identity(h)) == 64
    assert question_id(h, "changed", OUTPUTS, "json") != identity(h)
    assert question_id(h, "example", OUTPUTS, "csv") != identity(h)
    assert identity(replace(h, parent_of=())) != identity(h)
    assert identity(replace(h, year=2024)) != identity(h)
    assert identity(replace(h, state="NY")) != identity(h)
    assert identity(replace(h, id="other")) != identity(h)
    changed = replace(FACTS[person("age")], source="other")
    assert identity(home({**FACTS, person("age"): changed})) != identity(h)


@given(
    st.decimals(-(10**20), 10**20, places=5),
    st.sampled_from(("profit", "hourly_wage")),
)
def test_money_round_trip(amount, name):
    key = person(name)
    if name == "hourly_wage":
        amount = abs(amount)
    with localcontext() as context:
        context.prec = 5
        h = home({key: assumed(amount)})
        assert not check(h)
        value = h.facts[key].value
        text = value_text(SPECS[name], value)
        assert text.startswith("-$" if value < 0 else "$")
        assert Decimal(text.replace("$", "", 1).replace(",", "")) == value
        assert value.as_tuple().exponent == (-2 if SPECS[name].cents else 0)


def test_halves_away_from_zero():
    h = home(
        {
            person("profit"): assumed(-10.5),
            person("wages"): assumed(10.5),
            person("hourly_wage"): assumed(2.675),
        }
    )
    assert h.facts[person("profit")].value == -11
    assert h.facts[person("wages")].value == 11
    assert h.facts[person("hourly_wage")].value == Decimal("2.68")


def test_value_text_never_rounds():
    assert value_text(SPECS["wages"], 41600) == "$41,600"
    with pytest.raises(ValueError):
        value_text(SPECS["hourly_wage"], Decimal("3.125"))
    assert value_text(SPECS["hours"], 37.125) == "37.125 hours"
    assert value_text(SPECS["savings_rate"], 0.012345) == "1.2345%"
    assert value_text(SPECS["birth_date"], date(2000, 2, 1)) == "2000-02-01"
    assert value_text(SPECS["age"], 3) == "3"
    assert value_text(SPECS["student"], True) == "yes"
    assert value_text(SPECS["student"], False) == "no"


def test_missing_zero_and_no():
    h = home({person("age"): assumed(0), person("student"): assumed(False)})
    assert not check(h)
    assert type(h.facts[person("age")].value) is int
    assert h.facts[person("age")].value == 0
    assert h.facts[person("student")].value is False
    assert h.facts.get(person("wages")) is None
    with pytest.raises(KeyError):
        h.facts[person("wages")]


@pytest.mark.parametrize(
    "name,value",
    [
        ("age", True),
        ("age", 2.0),
        ("age", "5"),
        ("age", 126),
        ("hours", False),
        ("hours", 169),
        ("hours", float("inf")),
        ("wages", float("nan")),
        ("wages", Decimal("-Infinity")),
        ("wages", -0.01),
        ("wages", True),
        ("arrival_year", 0),
        ("student", 1),
        ("birth_date", "2000-02-01"),
        ("occupation", " "),
        ("tenure", "other"),
        ("savings_rate", 1.1),
    ],
)
def test_refused_values(name, value):
    key = next((k for k in FACTS if k[-1] == name), person(name))
    if name == "tenure":
        key = ("household", (), name)
    h = home({key: assumed(value)})
    assert len(check(h)) == 1 and name in check(h)[0]
    with pytest.raises(ValueError, match=name):
        identity(h)
    with pytest.raises(ValueError):
        value_text(SPECS[name], value)


@given(st.characters(categories=("Cc", "Zl", "Zp")))
def test_single_line(char):
    text = f"before{char}after"
    with pytest.raises(ValueError):
        Fact(1, "observed", text)
    assert check(home({person("occupation"): assumed(text)}))


def test_provenance():
    for kind in ("observed", "imputed"):
        for source in (None, "", " ", 1):
            with pytest.raises(ValueError):
                Fact(1, kind, source)
    for value, kind in [(1, "unknown"), (None, "assumed"), (1, "guess")]:
        with pytest.raises(ValueError):
            Fact(value, kind)
    with pytest.raises(TypeError):
        assumed([])


@given(st.integers(-1000, -1))
def test_all_problems(age):
    h = home(
        {
            person("age"): assumed(age),
            person("rent"): assumed(0),
            person("missing"): assumed(0),
            person("student"): Fact(None, "unknown", "missing"),
            person("hours", "sam"): assumed(10),
        }
    )
    errors = check(h)
    assert len(errors) == 5
    for _, (who,), name in h.facts:
        assert any(who in error and name in error for error in errors)
    with pytest.raises(ValueError):
        identity(h)


def test_relationships():
    h = home()
    for change in (
        dict(people=("zoe", "zoe")),
        dict(parent_of=[("amy", "sam")]),
        dict(parent_of=[("amy", "ben"), ("ben", "amy")]),
        dict(married_to=[("zoe", "zoe")]),
        dict(married_to=[*h.married_to, ("amy", "ben")]),
        dict(dependent_of=[("amy", "amy")]),
        dict(dependent_of=[("amy", "ben"), ("amy", "zoe")]),
        dict(dependent_of=[("amy", "ben"), ("ben", "amy")]),
        dict(dependent_of=[("zoe", "ben")]),
        dict(married_to=(), dependent_of=[("amy", "ben"), ("ben", "zoe")]),
        dict(married_to=(), dependent_of=[("ben", "zoe"), ("amy", "ben")]),
        dict(dependent_of=[("zoe", "amy")]),
    ):
        assert check(replace(h, **change))
    assert identity(replace(h, married_to=[("ben", "zoe")])) == identity(h)


def test_immutable():
    facts, people, parents = dict(FACTS), list(PEOPLE), [["zoe", "amy"]]
    h = replace(home(), facts=facts, people=people, parent_of=parents)
    facts.clear()
    people.clear()
    parents[0].clear()
    assert h == home()
    with pytest.raises(TypeError):
        h.facts[person("age")] = assumed(12)
    with pytest.raises(FrozenInstanceError):
        h.facts[person("age")].value = 12


def test_light_imports():
    code = """
import sys
import policybench.household_facts_v2
import policybench.prompt_contract_v2
assert not {"policyengine_us", "litellm"}.intersection(sys.modules)
"""
    subprocess.run([sys.executable, "-c", code], check=True)


def test_loss_text():
    assert value_text(SPECS["profit"], -11) == "-$11"


@pytest.mark.parametrize("key", [person("hours"), ("spm_unit", PEOPLE, "savings_rate")])
@given(data=st.data(), zeros=st.integers(1, 6))
def test_equal_numeric_forms(key, data, zeros):
    spec = SPECS[key[-1]]
    number = data.draw(
        st.one_of(
            st.integers(0, spec.maximum).map(Decimal),
            st.decimals(0, spec.maximum, places=5),
        )
    )
    padded = Decimal(f"{number:.5f}" + "0" * zeros)
    forms = [number, padded, float(number)]
    if number == int(number):
        forms.append(int(number))
    baseline = home({key: assumed(number)})
    stored = baseline.facts[key].value
    assert isinstance(stored, Decimal) and stored == number
    for value in forms:
        h = home({key: assumed(value)})
        assert h.facts[key].value.as_tuple() == stored.as_tuple()
        assert value_text(spec, value) == value_text(spec, number)
        assert identity(h) == identity(baseline)


def test_plain_numeric_text():
    assert value_text(SPECS["hours"], 40.0) == "40 hours"
    assert value_text(SPECS["hours"], 0.00001) == "0.00001 hours"
    assert value_text(SPECS["savings_rate"], Decimal("0.070")) == "7%"
    assert value_text(SPECS["savings_rate"], -0.0) == "0%"


def test_money_units():
    assert value_text(SPECS["wages"], 41600.0) == "$41,600"
    assert value_text(SPECS["hourly_wage"], Decimal("3.100")) == "$3.10"
    assert value_text(SPECS["hourly_wage"], 3) == "$3.00"
    with pytest.raises(ValueError):
        value_text(SPECS["profit"], -11.5)


@pytest.mark.parametrize(
    "change",
    [{"minimum": 1}, {"maximum": 100000}, {"cents": True}, {"choices": ("x",)}],
)
def test_identity_ignores_validation_metadata(monkeypatch, change):
    h = home()
    original = identity(h)
    monkeypatch.setitem(SPECS, "wages", replace(SPECS["wages"], **change))
    assert identity(h) == original


@pytest.mark.parametrize(
    "entity,first,second",
    [
        ("tax_unit", "files", "donations"),
        ("spm_unit", "savings_rate", "food"),
    ],
)
def test_unit_membership(entity, first, second):
    facts = {(entity, PEOPLE[:2], first): FACTS[entity, PEOPLE, first]}
    for members in (("ben", "zoe"), ("amy",)):
        assert not check(home({**facts, (entity, members, second): assumed(10)}))
    errors = check(home({**facts, (entity, ("ben",), second): assumed(10)}))
    assert any(entity in error and "ben" in error for error in errors)


def test_units():
    h = extended_family()
    assert units(h, "person") == [("amy",), ("zoe",), ("ben",), ("lou",), ("kim",)]
    assert units(h, "couple") == [("zoe", "ben")]
    assert units(h, "tax_unit") == [("amy", "zoe", "ben"), ("lou", "kim")]
    assert units(h, "spm_unit") == [h.people]
    assert units(h, "household") == [()]


def extended_family(facts=()):
    return Household(
        "sample",
        "CA",
        2026,
        ("amy", "zoe", "ben", "lou", "kim"),
        dict(facts),
        married_to=(("zoe", "ben"),),
        dependent_of=(("amy", "ben"), ("kim", "lou")),
    )


def topic(name="topic", facts=(), always=(), inputs=(), values=()):
    return SimpleNamespace(
        __name__=name,
        FACTS=facts,
        ALWAYS=always,
        INPUTS=inputs,
        engine_inputs=lambda h: dict(values),
    )


def test_topics_share_nothing():
    blind = topic(
        always=(Settled("Nobody is blind.", {("person", "is_blind"): False}),)
    )
    ages = topic(facts=EXAMPLES[:2], inputs=(("person", "age"),))
    assert record.registry((blind, ages)) == EXAMPLES[:2]
    for other in (
        topic(facts=EXAMPLES[1:2]),
        topic(inputs=(("person", "is_blind"),)),
        topic(always=(Settled("Everybody is 40.", {("person", "age"): 40}),)),
        blind,
    ):
        with pytest.raises(ValueError, match="More than one place"):
            record.registry((blind, ages, other))


def test_engine_inputs():
    h = extended_family()
    always = (
        Settled("Nobody is blind.", {("person", "is_blind"): False}),
        Settled("", {("tax_unit", "files"): True}, about=lambda h: False),
    )
    returns = {
        ("tax_unit", ("amy", "zoe", "ben"), "gifts"): 5.0,
        ("tax_unit", ("lou", "kim"), "gifts"): 0.0,
    }
    gifts = (("tax_unit", "gifts"),)
    good = topic("gifts", always=always, inputs=gifts, values=returns)
    inputs = record.engine_inputs(h, (good,))
    assert len(inputs) == 9
    assert inputs["person", ("kim",), "is_blind"] is False
    assert inputs["tax_unit", ("lou", "kim"), "files"] is True
    assert returns.items() <= inputs.items()

    del returns["tax_unit", ("lou", "kim"), "gifts"]
    for values in (returns, {**returns, ("tax_unit", ("lou",), "gifts"): 1.0}):
        bad = topic("gifts", inputs=gifts, values=values)
        with pytest.raises(ValueError, match="gifts: unexpected or missing .*lou"):
            record.engine_inputs(h, (bad,))


def test_engine_inputs_have_one_place():
    h = extended_family()
    ages = {("person", (p,), "age"): 40 for p in h.people}
    first = topic("first", inputs=(("person", "age"),), values=ages)
    settled = topic(always=(Settled("Everybody is 42.", {("person", "age"): 42}),))
    state = topic(always=(Settled("", {("household", "state_code"): "NY"}),))
    role = topic(inputs=(("person", "tax_unit_role_input"),))
    for topics in ((first, first), (first, settled), (state,), (role,)):
        with pytest.raises(ValueError, match="More than one place"):
            record.engine_inputs(h, topics)
        with pytest.raises(ValueError, match="More than one place"):
            record.registry(iter(topics))
    assert record.engine_inputs(h, iter((first,))) == ages
    for name in ("FACTS", "ALWAYS", "INPUTS"):
        with pytest.raises(TypeError, match=f"topic.{name} must be a tuple"):
            record.registry((SimpleNamespace(**{**vars(topic()), name: iter(())}),))


@pytest.mark.parametrize(
    "value,expected",
    [(0, False), (3, True), (False, False), (True, True), ("none", False)]
    + [("NONE", False), ("RENTED", True)],
)
def test_some(value, expected):
    h = Household("x", "CA", 2026, ("amy",), {("household", (), "a"): assumed(value)})
    assert some("a", "b")(h) is expected
    assert some("b")(h) is False


def test_missing():
    specs = (
        FactSpec("tall", "person", "bool", "yes or no", "year"),
        FactSpec("files", "tax_unit", "bool", "yes or no", "year"),
        FactSpec("rooms", "household", "count", "rooms", "year"),
    )
    tall = {("person", (p,), "tall"): assumed(True) for p in ("amy", "zoe", "ben")}
    files = {("tax_unit", ("lou", "kim"), "files"): assumed(True)}
    assert missing(extended_family(tall | files), specs) == [
        "lou is missing tall.",
        "kim is missing tall.",
        "amy and zoe and ben is missing files.",
        "the home is missing rooms.",
    ]


def test_situation():
    from policyengine_us import Simulation
    from policyengine_us.system import system

    h = extended_family()
    inputs = {
        ("person", ("amy",), "age"): 9,
        ("person", ("ben",), "is_household_head"): True,
        ("person", ("amy",), "is_in_foster_care"): True,
        ("tax_unit", ("lou", "kim"), "personal_property_taxes"): 700.0,
        ("household", (), "county_fips"): "06001",
    }
    sim = Simulation(situation=situation(h, inputs, system.variables))
    assert sim.calculate("age", 2026).tolist()[0] == 9
    assert sim.calculate("is_household_head", 2026).tolist() == [False] * 2 + [
        True,
        False,
        False,
    ]
    for month in ("2026-01", "2026-12"):
        assert (
            sim.calculate("is_in_foster_care", month).tolist() == [True] + [False] * 4
        )
    assert sim.calculate("personal_property_taxes", 2026).tolist() == [0, 700]
    assert sim.calculate("state_code_str", 2026).tolist() == ["CA"]
    assert sim.calculate("county_str", 2026).tolist() == ["ALAMEDA_COUNTY_CA"]
    assert sim.calculate("marital_unit_id", 2026).size == 4


@pytest.mark.parametrize("reverse", [False, True])
def test_roles_on_a_return(reverse):
    """An adult dependent isn't the filer's spouse, whatever the order."""
    from policyengine_us import Simulation
    from policyengine_us.system import system

    people = ("old", "filer", "lodger", "wife", "husband", "child")
    ages = dict(zip(people, (73, 42, 30, 50, 51, 9), strict=True))
    h = Household(
        "sample",
        "CA",
        2026,
        people[::-1] if reverse else people,
        married_to=(("husband", "wife"),),
        dependent_of=(("old", "filer"), ("child", "wife")),
        parent_of=(("old", "filer"), ("wife", "child")),
    )
    assert not check(h)
    inputs = {("person", (p,), "age"): age for p, age in ages.items()}
    inputs["person", ("filer",), "employment_income"] = 56000
    sim = Simulation(situation=situation(h, inputs, system.variables))

    def who(role):
        return {p for p, x in zip(h.people, sim.calculate(role, 2026)) if x}

    assert who("is_tax_unit_dependent") == {"old", "child"}
    assert who("is_tax_unit_spouse") == {h.married_to[0][1]}
    assert who("is_tax_unit_head") == {"filer", "lodger", h.married_to[0][0]}
    returns = units(h, "tax_unit")
    joint = [r for r, x in zip(returns, sim.calculate("tax_unit_married", 2026)) if x]
    assert [set(r) for r in joint] == [{"wife", "husband", "child"}]


def test_listed():
    assert [listed("abc"[:n]) for n in range(4)] == ["", "a", "a and b", "a, b, and c"]
