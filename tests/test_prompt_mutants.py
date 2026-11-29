"""Prompt regressions identified by the mutation audit."""

import pytest

from policybench import prompts
from policybench.scenarios import Person, Scenario


def make_scenario(country="us", **kwargs):
    uk = country == "uk"
    return Scenario(
        id="synthetic",
        state="WALES" if uk else "CA",
        filing_status=None if uk else "single",
        adults=[Person("adult1" if uk else "head", 40, 0)],
        country=country,
        **kwargs,
    )


@pytest.mark.parametrize(
    ("field", "value", "country", "line"),
    [
        pytest.param(
            "council_tax",
            1786,
            "uk",
            "- annual Council Tax liability (after the single person discount, "
            "if any; before Council Tax Reduction): £1,786",
            id="P06",
        ),
        pytest.param(
            "date_of_birth", 19800102, "uk", "- date of birth: 2 January 1980", id="P08"
        ),
        pytest.param(
            "current_education",
            "UPPER_SECONDARY",
            "uk",
            "- current education: secondary school",
            id="P10",
        ),
        pytest.param(
            "aa_category",
            "HIGHER",
            "uk",
            "- Attendance Allowance award: higher rate",
            id="P11",
        ),
        pytest.param(
            "local_authority",
            "BRISTOL_CITY_OF",
            "uk",
            "- council (local authority): Bristol, City of",
            id="P12",
        ),
        pytest.param(
            "selected_marketplace_plan_benchmark_ratio",
            0.995,
            "us",
            "- selected Marketplace plan: a benchmark Silver plan, or a plan "
            "with about the same pre-subsidy premium",
            id="M02",
        ),
        pytest.param(
            "selected_marketplace_plan_benchmark_ratio",
            0.75,
            "us",
            "- selected Marketplace plan: a lower-premium plan costing about "
            "75% as much as the local benchmark Silver plan before subsidies",
            id="P22",
        ),
        pytest.param(
            "selected_marketplace_plan_benchmark_ratio",
            1.25,
            "us",
            "- selected Marketplace plan: a higher-premium plan costing about "
            "125% as much as the local benchmark Silver plan before subsidies",
            id="P23",
        ),
    ],
)
def test_input_fact(field, value, country, line):
    assert prompts._format_input_line(field, value, country) == line


@pytest.mark.parametrize(
    ("country", "person", "lines"),
    [
        pytest.param("us", Person("spouse", 40, 0), ["Spouse:"], id="P14"),
        pytest.param("us", Person("dependent2", 10, 0), ["Dependent 2:"], id="P15"),
        pytest.param(
            "uk", Person("qyp1", 17, 0), ["Qualifying young person 1:"], id="P16"
        ),
        pytest.param("us", Person("head", 40, 0), ["- age: 40"], id="H03"),
        pytest.param(
            "us",
            Person("child1", 16, -500),
            ["- gross wages and salaries: $-500"],
            id="H05",
        ),
        pytest.param(
            "us",
            Person("head", 40, 0, {"tip_income": 20, "interest_income": 30}),
            [
                "- interest income: $30",
                "- tip income included in gross wages and salaries above: $20",
            ],
            id="H06",
        ),
    ],
)
def test_person_facts(country, person, lines):
    actual = prompts.describe_person(person, country).splitlines()
    assert [line for line in actual if line in lines] == lines


def test_P04_uk_council_tax_unit():
    assert prompts.get_variable_description("council_tax", "uk") == (
        "annual Council Tax liability"
    )


def test_P18_private_request_line():
    # The private helper has no production caller.
    assert prompts._variable_request_line("snap") == (
        "- snap: annual SNAP (food stamps) benefit amount"
    )


@pytest.mark.parametrize(
    ("country", "inputs", "expected"),
    [
        pytest.param(
            "us",
            {"tax_unit_inputs": {"tip_income": 20, "interest_income": 30}},
            "Tax unit:\n- interest income: $30\n"
            "- tip income included in gross wages and salaries above: $20",
            id="H10",
        ),
        pytest.param("uk", {"year": 2026}, "- UK fiscal year: 2026-27", id="H14"),
        pytest.param(
            "uk",
            {"metadata": {"benunit_ids": [1, 2]}},
            "- benefit units in household: 2",
            id="H15",
        ),
    ],
)
def test_household_fact(country, inputs, expected):
    assert expected in prompts.describe_household(make_scenario(country, **inputs))


def test_H12_keep_empty_entity_heading_out():
    scenario = make_scenario(tax_unit_inputs={"tax_last_year": 10})
    assert "Tax unit:" not in prompts.describe_household(scenario)


def test_H16_separate_benefit_units():
    scenario = make_scenario("uk", metadata={"benunit_ids": [1, 2]})
    assert "Household structure:" not in prompts.describe_household(scenario)


def test_H17_couple_relationship():
    scenario = make_scenario("uk")
    scenario.adults.append(Person("adult2", 39, 0))
    assert (
        "Adult 1 and Adult 2 are a couple, not married or in a civil partnership"
        in prompts.describe_household(scenario)
    )


def test_H19_child_order():
    scenario = make_scenario(children=[Person("child2", 8, 0), Person("child1", 9, 0)])
    text = prompts.describe_household(scenario)
    child_headings = [line for line in text.splitlines() if line.startswith("Child ")]
    assert child_headings == ["Child 2:", "Child 1:"]


KEYS = ["ssi", "snap"]
BATCH = prompts.make_no_tools_batch_prompt
REPAIR = prompts.make_no_tools_batch_repair_prompt
ANNUAL = "give the annual amount."
DECIMAL = "give a decimal (e.g. 0.25 for 25%)."
ZERO = "even if the value is 0."
FLAT = '{"ssi": 1234.5, "snap": 1234.5}'
ONLY_LISTED = "Do not include any keys that are not listed below."


# S03 and S04 exercise the standalone builder, which has only test callers.
@pytest.mark.parametrize(
    "expected",
    [pytest.param(ANNUAL, id="S03"), pytest.param(DECIMAL, id="S04")],
)
def test_single_output_units(expected):
    assert expected in prompts.make_no_tools_prompt(make_scenario(), KEYS[0])


@pytest.mark.parametrize(
    ("builder", "contract", "explanations", "expected"),
    [
        pytest.param(BATCH, "tool", False, "including any overtime pay", id="P01"),
        pytest.param(
            BATCH,
            "tool",
            True,
            "submit 0 only when it says not eligible or no",
            id="P03",
        ),
        pytest.param(BATCH, "json", False, FLAT, id="B04"),
        pytest.param(BATCH, "json", True, ZERO, id="B06"),
        pytest.param(BATCH, "json", True, "with a numeric `value`", id="B07"),
        pytest.param(BATCH, "json", False, ZERO, id="B08"),
        pytest.param(BATCH, "tool", True, ANNUAL, id="B10"),
        pytest.param(BATCH, "tool", True, DECIMAL, id="B11"),
        pytest.param(REPAIR, "json", False, FLAT, id="R03"),
        pytest.param(REPAIR, "json", True, ZERO, id="R05"),
        pytest.param(
            REPAIR,
            "json",
            True,
            "Each explanation must support the numeric value",
            id="R06",
        ),
        pytest.param(REPAIR, "json", True, ONLY_LISTED, id="R07"),
        pytest.param(REPAIR, "tool", True, ONLY_LISTED, id="R09"),
        pytest.param(REPAIR, "tool", True, ANNUAL, id="R10"),
        pytest.param(REPAIR, "tool", True, DECIMAL, id="R11"),
    ],
)
def test_batch_contract_text(builder, contract, explanations, expected):
    text = builder(
        make_scenario(),
        KEYS,
        answer_contract=contract,
        include_explanations=explanations,
    )
    assert expected in " ".join(text.split())


def test_R04_nested_repair_example_uses_a_requested_key():
    text = REPAIR(make_scenario(), KEYS, answer_contract="json")
    example = text.split("for example ", 1)[1]
    # Check the example's key without pinning the known extra closing brace.
    assert example.startswith('{"outputs": {"ssi":')


@pytest.mark.parametrize(
    "builder", [pytest.param(BATCH, id="B02"), pytest.param(REPAIR, id="R02")]
)
def test_requested_order(builder):
    text = builder(make_scenario(), KEYS)
    requested_lines = [
        line for line in text.splitlines() if line.startswith(("- ssi:", "- snap:"))
    ]
    assert [line.split(":", 1)[0] for line in requested_lines] == ["- ssi", "- snap"]


def test_R01_uk_definition_in_output_repair():
    text = REPAIR(make_scenario("uk"), ["income_tax"])
    assert "household total annual UK Income Tax liability" in text


def test_E01_uk_definition_in_explanation_repair():
    text = prompts.make_explanation_repair_prompt(
        make_scenario("uk"), ["income_tax"], {"income_tax": 17.5}
    )
    assert "household total annual UK Income Tax liability" in text


def test_E02_exact_previously_returned_values():
    text = prompts.make_explanation_repair_prompt(
        make_scenario(), KEYS, {"ssi": 17.5, "snap": 42.25, "other": 1.2}
    )
    assert "\n- ssi: 17.5\n- snap: 42.25\n" in text
    assert "\n- other:" not in text


def test_E04_explanation_trailer_matches_answer():
    text = prompts.make_explanation_repair_prompt(
        make_scenario(), KEYS, {"ssi": 17.5, "snap": 42.25}
    )
    assert "where X exactly matches the already-returned numeric answer." in " ".join(
        text.split()
    )
