"""The answers and the text of the next US question, with invented households."""

import re
from types import SimpleNamespace

import pytest

from policybench import claims_facts_v2, household_facts_v2
from policybench.answers_v2 import ANSWERS, asked, values
from policybench.engine_situation_v2 import situation
from policybench.fact_spec_v2 import FactSpec
from policybench.household_facts_v2 import Fact, Household
from policybench.question_v2 import TITLES, identity, text

NAMES = {"a": "Maya", "b": "June", "c": "Ruth"}
AGE = FactSpec("age", "person", "count", "years", "year", 0)


@pytest.fixture(autouse=True)
def ages(monkeypatch):
    monkeypatch.setitem(household_facts_v2.SPECS, "age", AGE)


def home(*ages, state="CO", **links):
    people = tuple(NAMES)[: len(ages)]
    facts = {
        ("person", (p,), "age"): Fact(age, "assumed")
        for p, age in zip(people, ages, strict=True)
    }
    return Household("example", state, 2026, people, facts, **links)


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
    names = NAMES | {"c": "Ruth"}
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
