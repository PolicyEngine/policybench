"""Output contracts from the benchmark card, prompts and scoring code.

* For every spec, country and set, get_output_ids selects exactly the declared
  outputs once in catalog order, keeping the Premium Tax Credit off the headline.
* For each catalog row, find_output_spec recovers its description, PolicyEngine
  variable and scoring metadata in its own country and spec, and finds nothing
  under a country or spec that does not declare it.
* For every tax, credit or benefit, metric_type_for_output identifies an amount
  summed over the household and net_income_sign_for_output deducts only taxes.
* For every coverage flag, impact_weight_variable_for_output names a value proxy
  that net_income_sign_for_output adds when the person or household qualifies.
* Across all specs, binary_output_ids lists each binary output once and
  OutputSpec.is_budget_component excludes every such flag.
* For every declared set, parse_program_set resolves its short and qualified names.
* For every unknown set, parse_program_set and get_output_ids reject the request.
* For each set missing from a country, get_output_ids rejects the combination
  instead of substituting another country's outputs.
* For any selection of US headline programs, expand_programs_for_scenario emits
  each household output once and each person output once per applicable person.
* For every expanded person ID, parse_person_output and parse_person_eligibility_output
  recover the person and template, and output_group_id preserves its scoring group.
* For each template, parse_person_output and parse_person_eligibility_output reject
  IDs missing a person or ending in an unrecognized suffix.
"""

import json
from pathlib import Path

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from policybench import spec
from policybench.scenarios import Person, Scenario

# Read the catalog independently so a loader or filter bug cannot drop test cases.
CATALOG = json.loads(Path(spec.__file__).with_name("benchmark_specs.json").read_text())
DEFAULT = CATALOG["default_spec"]
ROWS = [
    (spec_id, spec.OutputSpec(country=country, **row))
    for spec_id, scope in CATALOG["specs"].items()
    for country, rows in scope["countries"].items()
    for row in rows
]
SCOPES = {}
for spec_id, row in ROWS:
    SCOPES.setdefault((spec_id, row.country, row.output_set), []).append(row.id)
US = {
    row.id: row
    for sid, row in ROWS
    if (sid, row.country, row.output_set) == (DEFAULT, "us", "headline")
}
CHILD_ONLY = {"person_head_start_eligible", "person_early_head_start_eligible"}


def _program_sets():
    # parse_program_set advertises short and qualified names in its error message.
    for sid, country, name in SCOPES:
        if name == "headline":
            yield sid, country, name, sid
        if sid == DEFAULT:
            yield sid, country, name, name
            if name == "headline":
                yield sid, country, name, None

        qualified = f"{sid}_{name}"
        if qualified == "uk_audit_headline":
            yield pytest.param(
                sid,
                country,
                name,
                qualified,
                marks=pytest.mark.xfail(
                    strict=True,
                    raises=ValueError,
                    reason="finding: parser lists uk_audit_headline but rejects it",
                ),
            )
        else:
            yield sid, country, name, qualified


@pytest.mark.parametrize("spec_id,country,name,alias", list(_program_sets()))
def test_output_selection(spec_id, country, name, alias):
    assert spec.parse_program_set(alias) == (spec_id, name)
    ids = spec.get_output_ids(country, alias)
    assert ids == SCOPES[spec_id, country, name]
    assert len(ids) == len(set(ids))
    if spec_id == DEFAULT and name == "headline":
        assert "premium_tax_credit" not in ids


@pytest.mark.parametrize("name", ["x", "x_headline"])
def test_unknown_program_set(name):
    with pytest.raises(ValueError, match="Unknown program set"):
        spec.parse_program_set(name)


@pytest.mark.parametrize("name", ["policybench_", "policybench_x"])
@pytest.mark.xfail(
    strict=True,
    raises=pytest.fail.Exception,
    reason="finding: the parser accepts undeclared sets after the policybench_ prefix",
)
def test_unknown_qualified_program_set(name):
    with pytest.raises(ValueError, match="Unknown program set"):
        spec.parse_program_set(name)


@pytest.mark.parametrize("country", sorted(CATALOG["specs"][DEFAULT]["countries"]))
@pytest.mark.parametrize("name", ["x", "x_headline", "policybench_", "policybench_x"])
def test_unknown_set_has_no_outputs(country, name):
    with pytest.raises(ValueError):
        spec.get_output_ids(country, name)


@pytest.mark.parametrize(
    "country,name", [("us", "uk_audit"), ("uk", "excluded_prompt_issue")]
)
def test_set_unavailable_in_country(country, name):
    with pytest.raises(ValueError, match="No outputs for country"):
        spec.get_output_ids(country, name)


@pytest.mark.parametrize(
    "spec_id,row", ROWS, ids=[f"{sid}-{row.country}-{row.id}" for sid, row in ROWS]
)
def test_output_contract(spec_id, row):
    output = spec.find_output_spec(row.id, country=row.country, spec_id=spec_id)
    assert output == row
    assert output.label.strip() and output.prompt.strip() and output.pe_variable.strip()
    assert spec.output_group_id(row.id) == row.id
    assert spec.metric_type_for_output(row.id) == row.metric_type
    assert spec.net_income_sign_for_output(row.id) == row.net_income_sign
    assert spec.impact_weight_variable_for_output(row.id) == row.impact_weight_variable

    if row.role == "coverage":
        # analysis._signed_contributions adds the proxy value when eligible.
        assert row.metric_type == "binary"
        assert output.is_binary and not output.is_budget_component
        assert row.net_income_sign == 1
        assert row.impact_weight_variable
        aggregations = row.aggregation, row.impact_weight_aggregation
        if row.id in spec.PERSON_OUTPUTS:
            assert aggregations == ("person", "person")
        else:
            assert aggregations == ("any_positive", "sum")
    else:
        assert (row.metric_type, row.aggregation) == ("amount", "sum")
        assert output.is_budget_component and not output.is_binary
        assert row.net_income_sign == (-1 if row.role == "tax" else 1)


@pytest.mark.parametrize("spec_id", sorted(CATALOG["specs"]))
def test_lookup_stays_in_its_country(spec_id):
    declared = {(row.id, row.country) for sid, row in ROWS if sid == spec_id}
    for output_id in {row.id for _, row in ROWS}:
        for country in {row.country for _, row in ROWS}:
            found = spec.find_output_spec(output_id, country=country, spec_id=spec_id)
            assert (found is not None) == ((output_id, country) in declared)


def test_binary_ids():
    expected = {row.id for _, row in ROWS if row.metric_type == "binary"}
    assert sorted(spec.binary_output_ids()) == sorted(expected)
    assert set(spec.PERSON_OUTPUTS) == {
        row.id for _, row in ROWS if row.aggregation == "person"
    }


def _check_expansion(programs, scenario):
    expected = []
    for program in programs:
        row = US[program]
        if row.aggregation != "person":
            expected.append(program)
            continue

        template = spec.PERSON_OUTPUTS[program]
        assert template["pe_variable"] == row.pe_variable
        people = scenario.children if program in CHILD_ONLY else scenario.all_people
        for person in people:
            concrete = f"{person.name}_{program.removeprefix('person_')}"
            expected.append(concrete)
            parsed = (person.name, program, template)
            assert spec.parse_person_output(concrete) == parsed
            assert spec.parse_person_eligibility_output(concrete) == parsed
            assert spec.output_group_id(concrete) == program
            assert spec.metric_type_for_output(concrete) == row.metric_type
            assert spec.net_income_sign_for_output(concrete) == row.net_income_sign
            weight = spec.impact_weight_variable_for_output(concrete)
            assert weight == row.impact_weight_variable

    expanded = spec.expand_programs_for_scenario(programs, scenario)
    assert expanded == expected
    assert len(expanded) == len(set(expanded))


def _household(spouse, dependents, children):
    adults = ["head", "spouse"] if spouse else ["head"]
    adults.extend(f"dependent{i + 1}" for i in range(dependents))
    return Scenario(
        id="synthetic",
        state="CA",
        filing_status="joint" if spouse else "single",
        adults=[Person(name, 35, 0) for name in adults],
        children=[Person(f"child{i + 1}", 4, 0) for i in range(children)],
    )


@pytest.mark.parametrize(
    "programs", [[], list(US)] + [[p] for p in US], ids=["empty", "all", *US]
)
def test_headline_expansion(programs, sample_scenarios):
    for scenario in [*sample_scenarios, _household(True, 1, 10)]:
        _check_expansion(programs, scenario)


@settings(max_examples=200, deadline=None, derandomize=True)
@given(
    programs=st.lists(st.sampled_from(sorted(US)), unique=True),
    spouse=st.booleans(),
    dependents=st.integers(0, 3),
    children=st.integers(0, 12),
)
def test_program_subsets_and_households(programs, spouse, dependents, children):
    _check_expansion(programs, _household(spouse, dependents, children))


@pytest.mark.parametrize("program", sorted(spec.PERSON_OUTPUTS))
def test_invalid_person_ids(program):
    suffix = spec.PERSON_OUTPUTS[program]["suffix"]
    for invalid in (f"_{suffix}", f"head_{suffix}_x", f"head_x{suffix}"):
        assert spec.parse_person_output(invalid) is None
        assert spec.parse_person_eligibility_output(invalid) is None
