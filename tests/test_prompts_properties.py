"""Properties of the household questions in the benchmark card.

* For US and UK scenarios, describe_household states the location and tax period.
* For generated families, describe_household gives each person one distinct
  heading in scenario order, including Spouse for US joint filer adult2.
* For these families, describe_household preserves each person's age, wages,
  other income and status under their own heading at prompt precision.
* For UK private renters, describe_household states the canonical rental area
  and whole-pound rent used by the reference.
* For US eligibility outputs, get_variable_description names the same person
  as the household heading for each applicable template.
* For US and UK families, make_no_tools_batch_prompt is byte-stable across
  repeated calls and permutations of input dictionaries.
* For US households, make_no_tools_batch_prompt and make_no_tools_batch_repair_prompt
  ignore identifiers, reference metadata and excluded inputs on every entity.
* For nonempty selections of headline outputs, make_no_tools_batch_prompt and
  make_no_tools_batch_repair_prompt ask for exactly those keys in order and
  preserve the same household facts across answer contracts.
* For JSON requests, make_no_tools_batch_prompt and make_no_tools_batch_repair_prompt
  give a parseable example using only requested keys.
* For subsets of answered outputs, make_explanation_repair_prompt repeats only
  the selected answers, with each value still attached to its own key.
"""

import json
from dataclasses import replace

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from policybench import prompts
from policybench.scenarios import (
    UK_REGION_BRMA,
    Person,
    Scenario,
    canonical_uk_scenario,
    scenario_from_dict,
    scenario_to_dict,
)
from policybench.spec import (
    PERSON_OUTPUTS,
    expand_programs_for_scenario,
    get_output_ids,
)

BATCH = prompts.make_no_tools_batch_prompt
REPAIR = prompts.make_no_tools_batch_repair_prompt
amounts = st.integers(-100_000, 100_000)
us_outputs = st.sampled_from(
    ["snap", "ssi", "tanf", "payroll_tax", "self_employment_tax", "head_wic_eligible"]
)


@st.composite
def families(draw):
    uk = draw(st.booleans())
    joint = draw(st.booleans())
    numbered = uk or draw(st.booleans())
    names = ["adult1" if numbered else "head"]
    labels = ["Adult 1" if uk else "Head"]
    if joint:
        names.append("adult2" if numbered else "spouse")
        labels.append("Adult 2" if uk else "Spouse")
    if not uk and draw(st.booleans()):
        names.append("dependent1")
        labels.append("Dependent 1")

    def person(name, age):
        # US prompts show whole dollars. UK manifests can contain fractional
        # pounds, which the reference canonicalizes before calculation.
        if uk:
            inputs = {
                "savings_interest_income": draw(amounts) / 2,
                "is_student": draw(st.booleans()),
            }
        else:
            inputs = {
                "self_employment_income": draw(amounts),
                "is_blind": draw(st.booleans()),
            }
        wage = draw(st.integers(0, 250_000))
        return Person(name, draw(age), wage / 2 if uk else wage, inputs)

    adults = [person(name, st.integers(20, 90)) for name in names]
    children = []
    for i in range(1, draw(st.integers(0, 4)) + 1):
        children.append(person(f"child{i}", st.integers(0, 15)))
        labels.append(f"Child {i}")
    scenario = Scenario(
        id="synthetic",
        country="uk" if uk else "us",
        state=draw(st.sampled_from(sorted(UK_REGION_BRMA) if uk else ["CA", "TX"])),
        year=draw(st.integers(2000, 2099)),
        filing_status=None if uk else ("joint" if joint else "single"),
        adults=adults,
        children=children,
        household_inputs=(
            {"tenure_type": "RENT_PRIVATELY", "rent": draw(st.integers(0, 99999)) / 2}
            if uk
            else {"auto_loan_balance": draw(amounts), "auto_loan_interest": 120}
        ),
    )
    return scenario, labels


@settings(max_examples=200, deadline=None, derandomize=True)
@given(families())
def test_household_facts(family):
    scenario, labels = family
    expected = canonical_uk_scenario(scenario)
    uk = scenario.country == "uk"
    header, *people, housing = prompts.describe_household(scenario).split("\n\n")
    if uk:
        assert f"- region: {scenario.state}" in header.splitlines()
        end = (scenario.year + 1) % 100
        assert f"- UK fiscal year: {scenario.year}-{end:02}" in header.splitlines()
        structure = people.pop(0)
        assert structure.startswith("Household structure:")
        area = expected.household_inputs["brma"].replace("_", " ").title()
        assert "- tenure: renting privately" in housing.splitlines()
        assert any(line.endswith(f": {area}") for line in housing.splitlines())
        rent = expected.household_inputs["rent"]
        assert f"- rent: £{rent:,.0f}" in housing.splitlines()
    else:
        assert f"- state: {scenario.state}" in header.splitlines()
        assert f"- tax year: {scenario.year}" in header.splitlines()
        for field, amount in scenario.household_inputs.items():
            assert f"- {field.replace('_', ' ')}: ${amount:,}" in housing.splitlines()
    assert [block.splitlines()[0] for block in people] == [f"{s}:" for s in labels]

    for block, person in zip(people, expected.all_people, strict=True):
        _check_person(block.splitlines()[1:], person, uk)


def _check_person(facts, person, uk):
    assert f"- age: {person.age}" in facts
    status, wording = ("is_student", "is a student") if uk else ("is_blind", "is blind")
    suffix = "" if person.inputs[status] else ": no"
    assert f"- {wording}{suffix}" in facts
    income = "savings_interest_income" if uk else "self_employment_income"
    label = "savings interest income" if uk else "self-employment income"
    money = {}
    for line in facts:
        if "$" in line or "£" in line:
            key, value = line.split(": ")
            symbol = "£" if uk else "$"
            assert value.count(symbol) == 1
            assert key not in money
            money[key] = int(value.replace(symbol, "").replace(",", ""))
    # The preface defines omitted numeric facts as zero.
    assert money.pop("- gross wages and salaries", 0) == person.employment_income
    assert money == {f"- {label}": person.inputs[income]}


@settings(max_examples=200, deadline=None, derandomize=True)
@given(families())
def test_input_order_does_not_change_question(family):
    scenario, _ = family
    variables = expand_programs_for_scenario(get_output_ids(scenario.country), scenario)
    original = BATCH(scenario, variables)
    assert BATCH(scenario, variables) == original
    # Replay a manifest with reversed object keys, preserving every list's order.
    manifest = json.dumps(scenario_to_dict(scenario))
    reordered = json.loads(
        manifest, object_pairs_hook=lambda pairs: dict(reversed(pairs))
    )
    assert BATCH(scenario_from_dict(reordered), variables) == original


@pytest.mark.parametrize("template", PERSON_OUTPUTS)
def test_person_output_roles(family_scenario, template):
    outputs = expand_programs_for_scenario([template], family_scenario)
    labels = ["Head", "Spouse", "Child 1", "Child 2"]
    if PERSON_OUTPUTS[template].get("applies_to") == "children":
        labels = labels[2:]
    for key, label in zip(outputs, labels, strict=True):
        assert f"whether {label} is eligible" in prompts.get_variable_description(key)


@settings(max_examples=200, deadline=None, derandomize=True)
@given(amounts)
def test_reference_and_excluded_facts_cannot_change_question(value):
    scenario = Scenario("synthetic", "CA", "single", [Person("head", 30, 100)])
    extra = replace(
        scenario,
        id=f"source-{value}",
        metadata={"reference": {"ssi": value}, "household_id": value},
        adults=[Person("head", 30, 100, {"ssi_reported": value, "person_id": value})],
        tax_unit_inputs={"tax_last_year": value},
        spm_unit_inputs={"spm_unit_id": value},
        household_inputs={"net_worth": value},
    )
    for builder in (BATCH, REPAIR):
        assert builder(extra, ["snap"]) == builder(scenario, ["snap"])


@settings(max_examples=200, deadline=None, derandomize=True)
@given(families(), st.data(), st.sampled_from(["tool", "json"]), st.booleans())
def test_requested_outputs(family, data, contract, explanations):
    scenario, _ = family
    available = expand_programs_for_scenario(get_output_ids(scenario.country), scenario)
    keys = data.draw(st.lists(st.sampled_from(available), min_size=1, unique=True))
    for builder in (BATCH, REPAIR):
        text = builder(scenario, keys, contract, explanations)
        assert text.count(prompts.describe_household(scenario)) == 1
        request = text.split("\n\n")[-2].splitlines()[1:]
        assert request == [
            f"- {key}: {prompts.get_variable_description(key, scenario.country)}"
            for key in keys
        ]


@pytest.mark.parametrize("builder", [BATCH, REPAIR])
@pytest.mark.parametrize(
    "explanations",
    [
        False,
        pytest.param(
            True,
            marks=pytest.mark.xfail(
                strict=True,
                raises=json.JSONDecodeError,
                reason="finding: the nested JSON example has an extra closing brace",
            ),
        ),
    ],
)
@settings(max_examples=200, deadline=None, derandomize=True)
@given(keys=st.lists(us_outputs, min_size=1, unique=True))
def test_json_example(builder, explanations, keys):
    scenario = Scenario("synthetic", "CA", "single", [Person("head", 30, 0)])
    text = builder(scenario, keys, "json", explanations)
    # Keep any trailing braces so the decoder checks the entire example.
    example = text.rsplit("for example ", 1)[1].split(". Include", 1)[0]
    assert example.startswith("{") and example.endswith("}")
    payload = json.loads(example)
    if explanations:
        assert set(payload) == {"outputs"}
        assert payload["outputs"]
        assert set(payload["outputs"]) <= set(keys)
    else:
        assert list(payload) == keys


@settings(max_examples=200, deadline=None, derandomize=True)
@given(st.dictionaries(us_outputs, amounts, min_size=2), st.data())
def test_explanation_repair(answers, data):
    scenario = Scenario("synthetic", "CA", "single", [Person("head", 30, 0)])
    keys = data.draw(st.lists(st.sampled_from(list(answers)), min_size=1, unique=True))
    text = prompts.make_explanation_repair_prompt(scenario, keys, answers)
    subset = {key: answers[key] for key in keys}
    assert text == prompts.make_explanation_repair_prompt(scenario, keys, subset)
    returned = text.split("\n\n")[-2].splitlines()[1:]
    assert returned == [f"- {key}: {answers[key]}" for key in keys]
