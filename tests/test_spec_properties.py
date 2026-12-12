"""Properties of the benchmark output contract, using synthetic households.

* For every country and set, get_output_ids selects exactly the declared rows in order.
* For every declared ID, find_output_spec recovers its prompt and scoring metadata.
* For every output, metric_type_for_output agrees with its household or person
  aggregation and net_income_sign_for_output deducts taxes and adds benefits.
* Across all specs, binary_output_ids lists each coverage flag once, and
  is_budget_component excludes those flags even when they carry a value proxy.
* For each program set, parse_program_set resolves its short and qualified names.
* For unknown names under the default spec, parse_program_set and get_output_ids
  reject the request.
* For any selection of US headline programs, expand_programs_for_scenario emits
  household outputs once and person outputs once per applicable person.
* For each concrete person ID, parse_person_output and parse_person_eligibility_output
  recover the person and template, and output_group_id preserves the scoring group.
* For every unknown suffix on a head ID, parse_person_output and
  parse_person_eligibility_output return None.
"""

import json
from pathlib import Path
from string import ascii_lowercase

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from policybench import spec
from policybench.scenarios import Person, Scenario

# Derive the test cases independently of the loader and its country/set filters.
CATALOG = json.loads(Path(spec.__file__).with_name("benchmark_specs.json").read_text())
DEFAULT = CATALOG["default_spec"]
ROWS = {
    (spec_id, country): [spec.OutputSpec(country=country, **row) for row in rows]
    for spec_id, scope in CATALOG["specs"].items()
    for country, rows in scope["countries"].items()
}
SCOPES = sorted(
    (spec_id, country, name)
    for (spec_id, country), rows in ROWS.items()
    for name in {row.output_set for row in rows}
)
US = {row.id: row for row in ROWS[DEFAULT, "us"] if row.output_set == "headline"}
CHILD_ONLY = {"person_head_start_eligible", "person_early_head_start_eligible"}


@pytest.mark.parametrize("spec_id,country,name", SCOPES)
def test_selected_outputs(spec_id, country, name):
    rows = [row for row in ROWS[spec_id, country] if row.output_set == name]
    alias = spec_id if name == "headline" else name
    ids = spec.get_output_ids(country, alias)
    assert ids == [row.id for row in rows]
    assert len(ids) == len(set(ids))
    assert spec.parse_program_set(alias) == (spec_id, name)
    if spec_id == DEFAULT and name == "headline":
        assert spec.get_output_ids(country) == spec.get_output_ids(country, name) == ids
        assert "premium_tax_credit" not in ids
    for row in rows:
        assert row.label.strip() and row.prompt.strip() and row.pe_variable.strip()
        assert spec.find_output_spec(row.id, country, spec_id) == row
        assert spec.output_group_id(row.id) == row.id


@pytest.mark.parametrize(
    "spec_id,country,name",
    [
        pytest.param(
            *scope,
            marks=pytest.mark.xfail(
                strict=True,
                reason="finding: the parser rejects its advertised uk_audit_headline",
            ),
        )
        if scope == ("uk_audit", "uk", "headline")
        else scope
        for scope in SCOPES
    ],
)
def test_qualified_program_set(spec_id, country, name):
    # parse_program_set advertises these names in its list of valid sets.
    qualified = f"{spec_id}_{name}"
    assert spec.parse_program_set(qualified) == (spec_id, name)
    assert spec.get_output_ids(country, qualified) == [
        row.id for row in ROWS[spec_id, country] if row.output_set == name
    ]


@pytest.mark.xfail(
    strict=True,
    reason="finding: the parser accepts unknown sets after the policybench_ prefix",
)
@settings(max_examples=200, deadline=None, derandomize=True)
@given(st.text(alphabet=ascii_lowercase + "_", max_size=32))
def test_unknown_program_set(name):
    if name not in {s for scope, _, s in SCOPES if scope == DEFAULT}:
        with pytest.raises(ValueError, match="Unknown program set"):
            spec.parse_program_set(f"{DEFAULT}_{name}")


@pytest.mark.parametrize("country", sorted(CATALOG["specs"][DEFAULT]["countries"]))
def test_no_outputs_for_unknown_set(country):
    for name in ("", "missing"):
        with pytest.raises(ValueError):
            spec.get_output_ids(country, f"{DEFAULT}_{name}")


@pytest.mark.parametrize("spec_id,country", ROWS)
def test_scoring_metadata(spec_id, country):
    for row in ROWS[spec_id, country]:
        output = spec.require_output_spec(row.id, country, spec_id)
        assert spec.metric_type_for_output(row.id) == row.metric_type
        assert spec.net_income_sign_for_output(row.id) == row.net_income_sign
        assert row.net_income_sign == (-1 if row.role == "tax" else 1)
        weight = spec.impact_weight_variable_for_output(row.id)
        assert weight == row.impact_weight_variable
        if row.role == "coverage":
            assert output.is_binary and not output.is_budget_component
            assert row.impact_weight_variable
            if row.aggregation == "person":
                assert row.impact_weight_aggregation == "person"
            else:
                assert (row.aggregation, row.impact_weight_aggregation) == (
                    "any_positive",
                    "sum",
                )
        else:
            assert (row.metric_type, row.aggregation) == ("amount", "sum")
            assert output.is_budget_component


def test_binary_ids():
    expected = {
        row.id for rows in ROWS.values() for row in rows if row.metric_type == "binary"
    }
    assert sorted(spec.binary_output_ids()) == sorted(expected)
    assert set(spec.PERSON_OUTPUTS) == {
        row.id for rows in ROWS.values() for row in rows if row.aggregation == "person"
    }


@settings(max_examples=200, deadline=None, derandomize=True)
@given(
    programs=st.lists(st.sampled_from(sorted(US)), unique=True),
    spouse=st.booleans(),
    dependents=st.integers(0, 3),
    children=st.integers(0, 12),
)
def test_scenario_expansion(programs, spouse, dependents, children):
    adults = ["head", "spouse"] if spouse else ["head"]
    adults.extend(f"dependent{i + 1}" for i in range(dependents))
    scenario = Scenario(
        id="synthetic",
        state="CA",
        filing_status="joint" if spouse else "single",
        adults=[Person(name, 35, 0) for name in adults],
        children=[Person(f"child{i + 1}", 4, 0) for i in range(children)],
    )
    expected = []
    for program in programs:
        if US[program].aggregation == "person":
            people = scenario.children if program in CHILD_ONLY else scenario.all_people
            suffix = program.removeprefix("person_")
            expected.extend(f"{person.name}_{suffix}" for person in people)
        else:
            expected.append(program)
    expanded = spec.expand_programs_for_scenario(programs, scenario)
    assert expanded == expected
    assert len(expanded) == len(set(expanded))


@pytest.mark.parametrize("program", [p for p in US if US[p].aggregation == "person"])
@settings(max_examples=200, deadline=None, derandomize=True)
@given(
    person=st.one_of(
        st.sampled_from(["head", "spouse"]),
        st.builds(
            "{}{}".format,
            st.sampled_from(["adult", "dependent", "child"]),
            st.integers(min_value=1),
        ),
    )
)
def test_person_round_trip(program, person):
    row = US[program]
    template = spec.PERSON_OUTPUTS[program]
    concrete = f"{person}_{template['suffix']}"
    assert template["pe_variable"] == row.pe_variable
    assert spec.parse_person_output(concrete) == (person, program, template)
    assert spec.parse_person_eligibility_output(concrete) == (person, program, template)
    assert spec.output_group_id(concrete) == program
    assert spec.metric_type_for_output(concrete) == row.metric_type
    assert spec.net_income_sign_for_output(concrete) == row.net_income_sign
    weight = spec.impact_weight_variable_for_output(concrete)
    assert weight == row.impact_weight_variable


@settings(max_examples=200, deadline=None, derandomize=True)
@given(
    program=st.sampled_from(sorted(spec.PERSON_OUTPUTS)),
    extra=st.text(alphabet=ascii_lowercase + "_", min_size=1, max_size=20),
)
def test_unknown_suffix(program, extra):
    suffix = spec.PERSON_OUTPUTS[program]["suffix"]
    for candidate in (extra + suffix, suffix + extra):
        if candidate in {t["suffix"] for t in spec.PERSON_OUTPUTS.values()}:
            continue
        concrete = f"head_{candidate}"
        assert spec.parse_person_output(concrete) is None
        assert spec.parse_person_eligibility_output(concrete) is None
