"""Tests for AI-alone evaluation (mocked LiteLLM calls)."""

import json
import time
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import litellm
import pytest
from hypothesis import given
from hypothesis import strategies as st

from policybench.config import (
    COUNTRY_PROGRAMS,
    GPT_56_MODELS,
    GPT_RESPONSES_MODELS,
    MODELS,
    PRICE_OVERRIDES_PER_1M,
)
from policybench.eval_no_tools import (
    REASONING_EFFORT_OVERRIDES,
    RequestWallTimeoutError,
    SensitivityKnobError,
    _build_answer_tool,
    _build_resume_metadata,
    _combined_cost_is_estimated,
    _completion_controls,
    _enforce_explanation_value_contract,
    _format_error,
    _gpt_responses_cache_rates,
    _reconstruct_token_cost,
    _request_explanations_once,
    _request_timeout_seconds,
    _request_wall_timeout_seconds,
    _required_explanation_chunk_size,
    _responses_request_kwargs,
    _run_request_with_wall_timeout,
    _scenario_hash,
    _thinking_configuration,
    _write_resume_metadata,
    extract_explanations,
    extract_number,
    extract_predictions,
    is_retryable_provider_error_text,
    load_repeated_predictions,
    run_no_tools_eval,
    run_no_tools_single_output_eval,
    run_repeated_no_tools_eval,
    run_single_no_tools,
)
from policybench.prompts import make_no_tools_batch_prompt, make_no_tools_prompt
from policybench.scenarios import Person, Scenario


def _write_resume_sidecar(
    output_path,
    scenarios,
    *,
    models=None,
    programs=None,
    task="eval_no_tools_batch",
    run_id=None,
    include_explanations=True,
):
    models = {"gpt-5.4": "gpt-5.4"} if models is None else models
    programs = ["income_tax"] if programs is None else programs
    metadata = _build_resume_metadata(
        task=task,
        scenarios=scenarios,
        models=models,
        programs=programs,
        run_id=run_id,
        include_explanations=include_explanations,
    )
    _write_resume_metadata(str(output_path), metadata)


@pytest.fixture
def mini_scenario():
    return Scenario(
        id="mini",
        state="CA",
        filing_status="single",
        adults=[Person(name="adult1", age=35, employment_income=50_000.0)],
        year=2026,
    )


def _chat_tool_response(
    arguments: str | None,
    *,
    finish_reason: str,
    prompt_tokens: int = 12,
    completion_tokens: int = 3,
    function_name: str = "submit_outputs",
):
    tool_calls = []
    if arguments is not None:
        tool_calls = [
            SimpleNamespace(
                function=SimpleNamespace(
                    name=function_name,
                    arguments=arguments,
                )
            )
        ]
    message = SimpleNamespace(
        content=None,
        tool_calls=tool_calls,
        function_call=None,
    )
    return SimpleNamespace(
        choices=[SimpleNamespace(message=message, finish_reason=finish_reason)],
        usage=litellm.Usage(
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            total_tokens=prompt_tokens + completion_tokens,
        ),
    )


@pytest.fixture
def rich_scenario():
    return Scenario(
        id="rich",
        state="CA",
        filing_status="head_of_household",
        adults=[
            Person(
                name="adult1",
                age=35,
                employment_income=50_000.0,
                inputs={
                    "real_estate_taxes": 4_000.0,
                    "home_mortgage_interest": 9_000.0,
                    "weekly_hours_worked": 40.0,
                },
            )
        ],
        children=[Person(name="child1", age=8, employment_income=0.0)],
        tax_unit_inputs={"health_savings_account_ald": 800.0},
        spm_unit_inputs={"spm_unit_pre_subsidy_childcare_expenses": 2_400.0},
        household_inputs={"auto_loan_interest": 300.0},
        year=2026,
    )


@pytest.fixture
def uk_scenario():
    return Scenario(
        id="uk-mini",
        country="uk",
        state="LONDON",
        filing_status=None,
        adults=[
            Person(
                name="adult1",
                age=42,
                employment_income=42_000.0,
                inputs={
                    "gender": "FEMALE",
                    "marital_status": "MARRIED",
                    "savings_interest_income": 120.0,
                    "private_pension_contributions": 600.0,
                    "hours_worked": 38.0,
                },
            )
        ],
        children=[
            Person(
                name="child1",
                age=12,
                employment_income=0.0,
                inputs={"is_student": True},
            )
        ],
        household_inputs={
            "tenure_type": "RENT_PRIVATELY",
            "rent": 14_400.0,
            "savings": 2_500.0,
            "household_wealth": 22_000.0,
        },
        year=2026,
    )


class TestExtractNumber:
    def test_plain_number(self):
        assert extract_number("5000") == 5000.0

    def test_number_with_commas(self):
        assert extract_number("5,000") == 5000.0

    def test_number_with_dollar_sign(self):
        assert extract_number("$5,000") == 5000.0

    def test_decimal(self):
        assert extract_number("0.25") == 0.25

    def test_negative(self):
        assert extract_number("-1500") == -1500.0

    def test_none_for_json_object(self):
        assert extract_number('{"value": 3500}') is None

    def test_none_for_json_object_with_extra_text(self):
        assert (
            extract_number('{"value": 3500}\nThe household has no refundable credits.')
            is None
        )

    def test_none_for_truncated_json_prefix(self):
        assert extract_number('{"value": 4923') is None

    def test_none_for_multiline_response_with_numeric_final_line(self):
        assert (
            extract_number("I estimate the federal income tax is modest.\n\n3500")
            is None
        )

    def test_none_for_explanatory_sentence(self):
        assert extract_number("The income tax is approximately 3500.") is None

    def test_none_for_empty(self):
        assert extract_number("") is None

    def test_none_for_no_number(self):
        assert extract_number("I cannot determine this.") is None

    def test_none_for_multiple_numbers_in_explanation(self):
        assert extract_number("Between 3000 and 5000, I estimate 4200.") is None

    def test_none_for_verbose_response_without_standalone_final_answer(self):
        assert (
            extract_number(
                "Adult 2 has $24,002 of wage income, so the household owes "
                "about $11,271 in income tax."
            )
            is None
        )

    def test_none_for_age_in_verbose_boolean_response(self):
        assert (
            extract_number(
                "Adult 2 is 42 years old and therefore the household should "
                "qualify for Medicaid."
            )
            is None
        )


class TestExtractPredictions:
    def test_extract_predictions_returns_mapping(self):
        predictions = extract_predictions(
            content='{"income_tax": 4923, "federal_refundable_credits": 0}',
            variables=["income_tax", "federal_refundable_credits"],
            tool_calls=None,
        )
        assert predictions == {"income_tax": 4923.0, "federal_refundable_credits": 0.0}

    def test_extract_predictions_accepts_outputs_as_json_string(self):
        predictions = extract_predictions(
            content=json.dumps(
                {
                    "outputs": (
                        json.dumps(
                            {
                                "income_tax": {
                                    "value": 4923,
                                    "explanation": (
                                        "Taxable income is moderate. value = 4923"
                                    ),
                                },
                                "federal_refundable_credits": {
                                    "value": 0,
                                    "explanation": "No refundable credits. value = 0",
                                },
                            }
                        )
                        + '"\n'
                    )
                }
            ),
            variables=["income_tax", "federal_refundable_credits"],
            tool_calls=None,
        )
        assert predictions == {
            "income_tax": 4923.0,
            "federal_refundable_credits": 0.0,
        }

    def test_extract_predictions_rejects_truncated_payload(
        self,
    ):
        predictions = extract_predictions(
            content=(
                '{"outputs":{"income_tax":{"value":4923,'
                '"explanation":"Moderate taxable income'
            ),
            variables=["income_tax", "federal_refundable_credits"],
            tool_calls=None,
        )
        assert predictions == {"income_tax": None, "federal_refundable_credits": None}

    def test_extract_explanations_returns_mapping(self):
        explanations = extract_explanations(
            content=(
                '{"outputs": {"income_tax": {"value": 4923, '
                '"explanation": "Taxable income is moderate."}, '
                '"federal_refundable_credits": {"value": 0, '
                '"explanation": ""}}}'
            ),
            variables=["income_tax", "federal_refundable_credits"],
            tool_calls=None,
        )
        assert explanations == {
            "income_tax": "Taxable income is moderate.",
            "federal_refundable_credits": None,
        }

    def test_extract_explanations_accepts_outputs_as_json_string(self):
        explanations = extract_explanations(
            content=json.dumps(
                {
                    "outputs": (
                        json.dumps(
                            {
                                "income_tax": {
                                    "value": 4923,
                                    "explanation": (
                                        "Taxable income is moderate. value = 4923"
                                    ),
                                },
                                "federal_refundable_credits": {
                                    "value": 0,
                                    "explanation": "",
                                },
                            }
                        )
                        + '"\n'
                    )
                }
            ),
            variables=["income_tax", "federal_refundable_credits"],
            tool_calls=None,
        )
        assert explanations == {
            "income_tax": "Taxable income is moderate. value = 4923",
            "federal_refundable_credits": None,
        }

    def test_extract_explanations_recovers_complete_blocks_from_truncated_payload(self):
        explanations = extract_explanations(
            content=(
                '{"outputs":{"income_tax":{"value":4923,'
                '"explanation":"Moderate taxable income."},'
                '"federal_refundable_credits":{"value":0,'
                '"explanation":"Income too high'
            ),
            variables=["income_tax", "federal_refundable_credits"],
            tool_calls=None,
        )
        assert explanations == {
            "income_tax": "Moderate taxable income.",
            "federal_refundable_credits": None,
        }

    def test_extract_predictions_does_not_scrape_stray_numbers_from_prose(self):
        predictions = extract_predictions(
            content=(
                "For free school meals, household income must be at or below "
                "130% of the federal poverty level."
            ),
            variables=["free_school_meals_eligible"],
            tool_calls=None,
        )
        assert predictions == {"free_school_meals_eligible": None}


def test_no_tools_prompt_contains_household_info(mini_scenario):
    """Prompt should describe the household."""
    prompt = make_no_tools_prompt(mini_scenario, "income_tax")
    prompt_lower = prompt.lower()
    assert "household:" in prompt_lower
    assert "filing status:" not in prompt_lower
    assert "head:" in prompt_lower
    assert "household structure:" not in prompt_lower
    assert "all listed people live together" in prompt_lower
    assert "one household group for tax and benefit calculations" in prompt_lower
    assert "head is the filer" not in prompt_lower
    assert "filing status is not provided" not in prompt_lower
    assert "infer it from the household" not in prompt_lower
    assert "state: ca" in prompt_lower
    assert "gross wages and salaries: $50,000" in prompt
    assert "tax year: 2026" in prompt_lower
    assert "all listed facts describe the full tax-benefit year" in prompt_lower
    assert "unless explicitly stated otherwise" not in prompt_lower
    assert "constant throughout the tax-benefit year" in prompt_lower
    assert "no within-year income volatility" in prompt_lower
    assert "wage and salary amounts are annual totals" in prompt_lower
    assert "hourly wage is a straight-time rate" in prompt_lower
    assert "treat any unlisted numeric input as 0" in prompt_lower
    assert "unlisted household fact, boolean, or status input as false" in prompt_lower
    assert "program take-up" in prompt_lower
    assert "proxy assumption" not in prompt_lower


def test_no_tools_prompt_uses_leaf_wage_inputs_only():
    scenario = Scenario(
        id="wage-leaves",
        state="CA",
        filing_status="single",
        adults=[
            Person(
                name="head",
                age=35,
                employment_income=50_000.0,
                inputs={"tip_income": 5_000.0},
            )
        ],
        year=2026,
    )

    prompt = make_no_tools_prompt(scenario, "income_tax")

    assert "gross wages and salaries: $50,000" in prompt
    assert "tip income included in gross wages and salaries above: $5,000" in prompt
    assert "employment income: $50,000" not in prompt
    assert "ordinary wages" not in prompt
    assert "overtime premium" not in prompt


def test_no_tools_prompt_supports_uk_households(uk_scenario):
    prompt = make_no_tools_prompt(uk_scenario, "income_tax")
    prompt_lower = prompt.lower()
    assert "region: london" in prompt_lower
    assert "filing status" not in prompt_lower
    assert "household structure:" in prompt_lower
    assert "all listed people live together in one uk benefit unit" in prompt_lower
    assert "requested outputs are household totals" in prompt_lower
    assert "adult 1:" in prompt_lower
    assert "head:" not in prompt_lower
    assert "household total annual uk income tax liability" in prompt_lower
    assert "excluding capital gains tax" in prompt_lower
    assert "tenure: renting privately" in prompt_lower
    assert "£42,000" in prompt
    assert "£14,400" in prompt
    assert "currency amount" in prompt_lower


def test_no_tools_prompt_identifies_uk_two_adult_benefit_unit(uk_scenario):
    uk_scenario.adults.append(Person(name="adult2", age=39, employment_income=12_000.0))

    prompt = make_no_tools_prompt(uk_scenario, "universal_credit").lower()

    assert "adult 2:" in prompt
    assert "adult 1 and adult 2 are a couple" in prompt


def test_uk_output_prompts_define_target_quantities(uk_scenario):
    prompt = make_no_tools_batch_prompt(
        uk_scenario,
        ["national_insurance", "child_benefit", "universal_credit"],
    )
    prompt_lower = prompt.lower()

    assert "excluding employer national insurance" in prompt_lower
    assert "for qualifying children and young people" in prompt_lower
    assert "gross child benefit" in prompt_lower
    assert "before the high income child benefit charge" in prompt_lower
    assert "do not apply an income test" in prompt_lower
    assert "do not subtract hicbc" in prompt_lower
    assert "even when hicbc would recover it through tax" in prompt_lower
    assert "do not require stated benefit receipt" in prompt_lower


def test_no_tools_prompt_asks_for_numeric(mini_scenario):
    """Prompt should request a numeric response contract."""
    prompt = make_no_tools_prompt(mini_scenario, "income_tax")
    assert "numeric" in prompt.lower()
    assert "submit_outputs" in prompt
    assert "plain text" in prompt.lower()


def test_no_tools_prompt_supports_json_contract(mini_scenario):
    """Gemini path should be able to request JSON output instead of a tool call."""
    prompt = make_no_tools_prompt(mini_scenario, "income_tax", answer_contract="json")
    assert '{"income_tax": 1234.5}' in prompt
    assert "submit_outputs" not in prompt


def test_no_tools_batch_prompt_requests_all_variables(mini_scenario):
    """Batch benchmark prompt should ask for every output in one response."""
    prompt = make_no_tools_batch_prompt(
        mini_scenario,
        [
            "federal_income_tax_before_refundable_credits",
            "federal_refundable_credits",
        ],
    )
    prompt_lower = prompt.lower()
    assert "provide the following policy quantities" in prompt_lower
    assert "- federal_income_tax_before_refundable_credits:" in prompt
    assert "- federal_refundable_credits:" in prompt
    assert "submit_outputs" in prompt
    assert "include every requested key exactly once" in prompt.lower()


def test_no_tools_batch_prompt_requires_explanations_by_default(mini_scenario):
    prompt = make_no_tools_batch_prompt(
        mini_scenario,
        [
            "federal_income_tax_before_refundable_credits",
            "federal_refundable_credits",
        ],
    )
    assert "`outputs` object" in prompt
    assert "`explanations` object" not in prompt
    assert "numeric `value`" in prompt
    assert "specific, concise `explanation`" in prompt
    assert "required" in prompt.lower()
    assert (
        "do not leave any explanation blank" in prompt.lower()
        or "non-empty" in prompt.lower()
    )
    assert "must support the numeric value" in prompt.lower()
    assert "do not write that you will use one value" in prompt.lower()
    assert "end each explanation with `value = x`" in prompt.lower()
    assert "1/0 eligibility outputs" in prompt.lower()
    assert "12 words" not in prompt


def test_answer_tool_requires_explanations_by_default():
    tool = _build_answer_tool(
        [
            "federal_income_tax_before_refundable_credits",
            "federal_refundable_credits",
        ],
        country="us",
    )

    parameters = tool["function"]["parameters"]
    assert parameters["required"] == ["outputs"]
    outputs_schema = parameters["properties"]["outputs"]
    assert outputs_schema["required"] == [
        "federal_income_tax_before_refundable_credits",
        "federal_refundable_credits",
    ]
    first_answer = outputs_schema["properties"][
        "federal_income_tax_before_refundable_credits"
    ]
    assert first_answer["required"] == ["value", "explanation"]


def test_answer_tool_constrains_binary_outputs():
    tool = _build_answer_tool(["head_medicare_eligible"], country="us")
    value_schema = tool["function"]["parameters"]["properties"]["outputs"][
        "properties"
    ]["head_medicare_eligible"]["properties"]["value"]

    assert value_schema["type"] == "integer"
    assert value_schema["enum"] == [0, 1]


def test_structured_value_wins_over_mismatched_explanation_trailer(caplog):
    predictions, explanations = _enforce_explanation_value_contract(
        {"head_medicare_eligible": 1.0},
        {
            "head_medicare_eligible": (
                "Head is age 63, so Medicare eligibility is no. value = 0"
            )
        },
        ["head_medicare_eligible"],
    )

    assert predictions["head_medicare_eligible"] == 1.0
    assert explanations["head_medicare_eligible"].endswith("value = 0")
    assert "head_medicare_eligible" in caplog.text
    assert "structured" in caplog.text.lower()
    assert "explanation" in caplog.text.lower()


def test_terminal_explanation_value_rescues_missing_structured_value():
    predictions, explanations = _enforce_explanation_value_contract(
        {"head_medicare_eligible": None},
        {
            "head_medicare_eligible": (
                "Head is age 63, so Medicare eligibility is no. value = 0"
            )
        },
        ["head_medicare_eligible"],
    )

    assert predictions["head_medicare_eligible"] == 0.0
    assert explanations["head_medicare_eligible"].endswith("value = 0")

    # A decimal trailer too large for a float overflows to infinity, which is
    # neither a usable value nor a valid explanation trailer.
    predictions, explanations = _enforce_explanation_value_contract(
        {"head_medicare_eligible": None},
        {"head_medicare_eligible": f"Head is age 63. value = {'1' * 400}"},
        ["head_medicare_eligible"],
    )

    assert predictions["head_medicare_eligible"] is None
    assert explanations["head_medicare_eligible"] is None


def test_no_tools_prompt_includes_nonzero_raw_inputs_across_entities(rich_scenario):
    """Prompt should expose the same raw nonzero inputs passed to PE."""
    prompt = make_no_tools_prompt(
        rich_scenario,
        "federal_income_tax_before_refundable_credits",
    )
    prompt_lower = prompt.lower()
    assert "real estate taxes: $4,000" in prompt_lower
    assert "home mortgage interest: $9,000" in prompt_lower
    assert "hours worked per week" not in prompt_lower
    assert "tax unit:" in prompt_lower
    assert "health savings account deduction: $800" in prompt_lower
    assert "benefit inputs:" in prompt_lower
    assert "pre-subsidy childcare expenses: $2,400" in prompt_lower
    assert "household inputs:" in prompt_lower
    assert "auto loan interest: $300" in prompt_lower


def test_no_tools_prompt_omits_prior_year_inputs(rich_scenario):
    """Prior-year inputs are outside the current-year tax-benefit prompt scope."""
    rich_scenario.adults[0].inputs["employment_income_last_year"] = 49_000.0
    rich_scenario.adults[0].inputs["employer_quarterly_payroll_expense_override"] = -1
    rich_scenario.adults[0].inputs["has_marketplace_health_coverage"] = True
    rich_scenario.adults[0].inputs["has_medicaid_health_coverage_at_interview"] = True
    rich_scenario.adults[0].inputs["hours_worked_last_week"] = 40.0
    rich_scenario.adults[0].inputs["is_wic_at_nutritional_risk"] = True
    rich_scenario.adults[0].inputs["medicare_enrolled"] = True
    rich_scenario.adults[0].inputs["self_employment_income_last_year"] = 2_000.0
    rich_scenario.adults[0].inputs["va_ccsp_is_full_day"] = True
    rich_scenario.tax_unit_inputs["some_last_year_tax_unit_input"] = 1.0
    rich_scenario.tax_unit_inputs["selected_marketplace_plan_benchmark_ratio"] = 1.0
    rich_scenario.spm_unit_inputs["last_year_spm_unit_input"] = 1.0
    rich_scenario.household_inputs["household_last_year_input"] = 1.0
    rich_scenario.household_inputs["net_worth"] = 250_000.0

    prompt = make_no_tools_prompt(
        rich_scenario,
        "federal_income_tax_before_refundable_credits",
    )
    prompt_lower = prompt.lower()

    assert "last year" not in prompt_lower
    assert "last-year" not in prompt_lower
    assert "employer quarterly payroll expense override" not in prompt_lower
    assert "employment income last year" not in prompt_lower
    assert "has medicaid health coverage at interview" not in prompt_lower
    assert "has marketplace health coverage" not in prompt_lower
    assert "usual weekly hours worked: 40" in prompt_lower
    assert "hours worked last week" not in prompt_lower
    assert "hours worked per week" not in prompt_lower
    assert "is enrolled in medicare" not in prompt_lower
    assert "is wic at nutritional risk" not in prompt_lower
    assert "self-employment income last year" not in prompt_lower
    assert "selected marketplace plan: a benchmark silver plan" in prompt_lower
    assert "va ccsp is full day" not in prompt_lower
    assert "net worth" not in prompt_lower


def test_no_tools_prompt_omits_aotc_suggestive_inputs(rich_scenario):
    """AOTC is not supported in Enhanced CPS, so omit misleading inputs."""
    rich_scenario.adults[0].inputs.update(
        {
            "four_year_college_student": True,
            "is_eligible_for_american_opportunity_credit": True,
            "is_full_time_college_student": True,
            "is_part_time_college_student": True,
            "qualified_tuition_expenses": 4_000.0,
            "technical_institution_student": True,
        }
    )
    rich_scenario.tax_unit_inputs["tuition_and_fees"] = 4_000.0

    prompt = make_no_tools_prompt(
        rich_scenario,
        "federal_income_tax_before_refundable_credits",
    )
    prompt_lower = prompt.lower()

    assert "american opportunity" not in prompt_lower
    assert "college student" not in prompt_lower
    assert "qualified tuition" not in prompt_lower
    assert "technical institution" not in prompt_lower
    assert "tuition and fees" not in prompt_lower


def test_federal_tax_before_refundable_prompt_defines_credit_timing(mini_scenario):
    """Federal tax-before-refundable prompt should define credit timing."""
    prompt = make_no_tools_prompt(
        mini_scenario,
        "federal_income_tax_before_refundable_credits",
    )
    prompt_lower = prompt.lower()
    assert "federal individual income tax" in prompt_lower
    assert "after nonrefundable credits" in prompt_lower
    assert "before refundable credits" in prompt_lower
    assert "nonrefundable portion of ctc" in prompt_lower
    assert "does not subtract eitc" in prompt_lower


def test_federal_refundable_credits_prompt_distinguishes_it_from_ptc(mini_scenario):
    """Federal refundable credits prompt should distinguish it from PTC."""
    prompt = make_no_tools_prompt(mini_scenario, "federal_refundable_credits")
    prompt_lower = prompt.lower()
    assert "total refundable federal income tax credits" in prompt_lower
    assert "eitc" in prompt_lower
    assert "refundable ctc" in prompt_lower
    assert "exclude the aca premium tax credit" in prompt_lower


def test_premium_tax_credit_prompt_places_ptc_in_health(mini_scenario):
    """ACA PTC prompt should ask for Marketplace premium assistance."""
    prompt = make_no_tools_prompt(mini_scenario, "premium_tax_credit")
    prompt_lower = prompt.lower()
    assert "aca premium tax credit" in prompt_lower
    assert "marketplace health insurance premium assistance" in prompt_lower
    assert "what the household knows about the plan they selected" in prompt_lower
    assert "benchmark premium" in prompt_lower
    assert "selected plan costs about the same" in prompt_lower
    assert "return 0 if" in prompt_lower


def test_compact_tax_breakdown_prompts_are_explicit(mini_scenario):
    """Headline tax breakdown should have two federal income-tax pieces."""
    prompt = make_no_tools_batch_prompt(
        mini_scenario,
        [
            "federal_income_tax_before_refundable_credits",
            "federal_refundable_credits",
            "premium_tax_credit",
        ],
    )
    prompt_lower = prompt.lower()

    assert "after nonrefundable credits" in prompt_lower
    assert "before refundable credits" in prompt_lower
    assert "total refundable federal income tax credits" in prompt_lower
    assert "refundable ctc" in prompt_lower
    assert "exclude the aca premium tax credit" in prompt_lower
    assert "marketplace health insurance premium assistance" in prompt_lower


def test_free_school_meals_prompt_clarifies_household_boolean(mini_scenario):
    """School meals prompt should ask for household
    free-meal eligibility, not dollars."""
    prompt = make_no_tools_prompt(mini_scenario, "free_school_meals_eligible")
    prompt_lower = prompt.lower()
    assert "positive annual free school meal support" in prompt_lower
    assert "reduced-price meals do not count as 1" in prompt_lower


def test_medicaid_prompt_clarifies_anyone_in_household(mini_scenario):
    """Medicaid prompt should ask for person-level eligibility."""
    prompt = make_no_tools_prompt(mini_scenario, "head_medicaid_eligible")
    prompt_lower = prompt.lower()
    assert "head is eligible for medicaid" in prompt_lower
    assert "not whether they are currently enrolled" in prompt_lower
    assert "(1 if yes, 0 if no)" in prompt_lower


def test_state_income_tax_before_refundable_prompt_is_explicit(mini_scenario):
    """State pre-credit tax prompt should distinguish it from final state tax."""
    prompt = make_no_tools_prompt(
        mini_scenario, "state_income_tax_before_refundable_credits"
    )
    prompt_lower = prompt.lower()
    assert "state individual income tax after nonrefundable credits" in prompt_lower
    assert "before refundable credits" in prompt_lower
    assert "excluding local income and payroll taxes" in prompt_lower


def test_state_refundable_credits_prompt_is_explicit(mini_scenario):
    """State refundable credits prompt should not be conflated with final state tax."""
    prompt = make_no_tools_prompt(mini_scenario, "state_refundable_credits")
    assert "total refundable state individual income tax credits" in prompt.lower()


@patch("policybench.eval_no_tools.responses")
def test_run_single_no_tools(mock_responses, mini_scenario):
    """GPT-5 models should use Responses API and extract tool-call answers."""
    response = SimpleNamespace(
        output_text="",
        output=[
            SimpleNamespace(
                type="function_call",
                name="submit_outputs",
                arguments=(
                    '{"outputs": {"income_tax": {"value": 3500, '
                    '"explanation": "Wage income drives tax. value = 3500"}}}'
                ),
            )
        ],
        usage=SimpleNamespace(
            input_tokens=12,
            output_tokens=3,
            total_tokens=15,
            cost=0.00123,
            input_tokens_details=SimpleNamespace(cached_tokens=4),
            output_tokens_details=SimpleNamespace(reasoning_tokens=2),
        ),
    )
    mock_responses.return_value = response

    result = run_single_no_tools(mini_scenario, "income_tax", "gpt-5.4")

    assert result["prediction"] == 3500.0
    assert result["predictions"]["income_tax"] == 3500.0
    assert "submit_outputs" in result["raw_response"]
    assert "3500" in result["raw_response"]
    assert result["error"] is None
    assert result["prompt_tokens"] == 12
    assert result["completion_tokens"] == 3
    assert result["total_tokens"] == 15
    assert result["reasoning_tokens"] == 2
    assert result["cached_prompt_tokens"] == 4
    assert result["cache_write_prompt_tokens"] is None
    assert result["provider_reported_cost_usd"] == 0.00123
    assert result["reconstructed_cost_usd"] is not None
    assert result["total_cost_usd"] == result["reconstructed_cost_usd"]
    assert result["cost_is_estimated"] is True
    assert result["estimated_cost_usd"] == result["total_cost_usd"]
    assert result["elapsed_seconds"] is not None
    assert result["elapsed_seconds"] >= 0
    mock_responses.assert_called_once()
    assert mock_responses.call_args.kwargs["timeout"] == 20
    assert mock_responses.call_args.kwargs["max_output_tokens"] == 4096
    assert mock_responses.call_args.kwargs["tools"][0]["name"] == "submit_outputs"
    assert mock_responses.call_args.kwargs["tool_choice"]["name"] == "submit_outputs"
    assert "temperature" not in mock_responses.call_args.kwargs
    assert "reasoning_effort" not in mock_responses.call_args.kwargs


@patch("policybench.eval_no_tools.completion")
def test_run_single_no_tools_does_not_retry_auth_error(mock_completion, mini_scenario):
    """Authentication failures should fail fast instead of backing off."""
    mock_completion.side_effect = litellm.AuthenticationError(
        message="missing key",
        llm_provider="anthropic",
        model="claude-opus-4-6",
    )

    with pytest.raises(litellm.AuthenticationError):
        run_single_no_tools(mini_scenario, "income_tax", "claude-opus-4-6")

    mock_completion.assert_called_once()


@patch("policybench.eval_no_tools.completion")
def test_run_single_no_tools_uses_default_completion_budget_for_claude(
    mock_completion, mini_scenario
):
    """Anthropic models should get the extended cap without GPT reasoning knobs."""
    message = MagicMock()
    message.content = None
    message.tool_calls = [
        SimpleNamespace(
            function=SimpleNamespace(
                name="submit_outputs",
                arguments=(
                    '{"outputs": {"income_tax": {"value": 3500, '
                    '"explanation": "Wage income drives tax. value = 3500"}}}'
                ),
            )
        )
    ]
    message.function_call = None

    response = MagicMock()
    response.choices = [MagicMock(message=message)]
    response.usage = litellm.Usage(
        prompt_tokens=12, completion_tokens=3, total_tokens=15
    )
    mock_completion.return_value = response

    run_single_no_tools(mini_scenario, "income_tax", "claude-opus-4-6")

    assert mock_completion.call_args.kwargs["max_completion_tokens"] == 4096
    assert "reasoning_effort" not in mock_completion.call_args.kwargs
    assert "response_format" not in mock_completion.call_args.kwargs


@patch("policybench.eval_no_tools.completion")
def test_run_single_no_tools_repairs_partial_batch_response(
    mock_completion, mini_scenario
):
    """A follow-up repair request should fill in missing Anthropic keys."""
    first_message = MagicMock()
    first_message.content = None
    first_message.tool_calls = [
        SimpleNamespace(
            function=SimpleNamespace(
                name="submit_outputs",
                arguments=(
                    '{"outputs": {'
                    '"federal_income_tax_before_refundable_credits": '
                    '{"value": 3500, "explanation": '
                    '"Tax before credits. value = 3500"}}}'
                ),
            )
        )
    ]
    first_message.function_call = None

    second_message = MagicMock()
    second_message.content = None
    second_message.tool_calls = [
        SimpleNamespace(
            function=SimpleNamespace(
                name="submit_outputs",
                arguments=(
                    '{"outputs": {"federal_refundable_credits": '
                    '{"value": 1200, "explanation": '
                    '"Low earnings qualify. value = 1200"}}}'
                ),
            )
        )
    ]
    second_message.function_call = None

    first_response = MagicMock()
    first_response.choices = [MagicMock(message=first_message)]
    first_response.usage = litellm.Usage(
        prompt_tokens=12,
        completion_tokens=3,
        total_tokens=15,
    )

    second_response = MagicMock()
    second_response.choices = [MagicMock(message=second_message)]
    second_response.usage = litellm.Usage(
        prompt_tokens=4,
        completion_tokens=2,
        total_tokens=6,
    )

    mock_completion.side_effect = [first_response, second_response]

    result = run_single_no_tools(
        mini_scenario,
        ["federal_income_tax_before_refundable_credits", "federal_refundable_credits"],
        "claude-opus-4-6",
        include_explanations=False,
    )

    assert result["predictions"] == {
        "federal_income_tax_before_refundable_credits": 3500.0,
        "federal_refundable_credits": 1200.0,
    }
    assert result["error"] is None
    assert result["prompt_tokens"] == 16
    assert result["completion_tokens"] == 5
    assert result["total_tokens"] == 21
    assert [record["phase"] for record in result["spend_ledger"]] == [
        "initial",
        "repair",
    ]
    assert [record["status"] for record in result["spend_ledger"]] == [
        "parse_error",
        "ok",
    ]
    assert mock_completion.call_count == 2
    repair_prompt = mock_completion.call_args_list[1].kwargs["messages"][0]["content"]
    assert (
        "provide only the following listed policy quantities" in repair_prompt.lower()
    )
    assert "- federal_refundable_credits:" in repair_prompt
    assert "- federal_income_tax_before_refundable_credits:" not in repair_prompt
    assert '"responses"' in result["raw_response"]


@patch("policybench.eval_no_tools.completion")
def test_length_empty_retries_same_request_with_doubled_budget(
    mock_completion,
    mini_scenario,
    monkeypatch,
    caplog,
):
    monkeypatch.setattr("policybench.eval_no_tools.MAX_REPAIR_ROUNDS", 0)
    mock_completion.side_effect = [
        _chat_tool_response(None, finish_reason="length", completion_tokens=256),
        _chat_tool_response(
            '{"outputs":{"income_tax":{"value":3500}}}',
            finish_reason="stop",
        ),
    ]

    result = run_single_no_tools(
        mini_scenario,
        "income_tax",
        "claude-opus-4-6",
        include_explanations=False,
        _allow_chunking=False,
    )

    assert result["prediction"] == 3500.0
    assert result["budget_escalation_count"] == 1
    first_kwargs, second_kwargs = [
        call.kwargs for call in mock_completion.call_args_list
    ]
    assert first_kwargs["max_completion_tokens"] == 256
    assert second_kwargs["max_completion_tokens"] == 512
    assert second_kwargs["messages"] == first_kwargs["messages"]
    assert "model=claude-opus-4-6" in caplog.text
    assert "scenario=mini" in caplog.text
    assert "from_budget=256 to_budget=512" in caplog.text
    assert [
        record["completion_budget_tokens"] for record in result["spend_ledger"]
    ] == [
        256,
        512,
    ]
    assert result["spend_ledger"][1]["escalated_from_budget_tokens"] == 256


@patch("policybench.eval_no_tools.completion")
def test_xai_length_empty_uses_max_tokens_across_multiple_escalations(
    mock_completion,
    mini_scenario,
    monkeypatch,
):
    monkeypatch.setattr("policybench.eval_no_tools.MAX_REPAIR_ROUNDS", 0)
    mock_completion.side_effect = [
        _chat_tool_response(None, finish_reason="length", completion_tokens=256),
        _chat_tool_response(None, finish_reason="length", completion_tokens=512),
        _chat_tool_response(
            '{"outputs":{"income_tax":{"value":3500}}}',
            finish_reason="stop",
        ),
    ]

    result = run_single_no_tools(
        mini_scenario,
        "income_tax",
        "xai/grok-4-1-fast-non-reasoning",
        include_explanations=False,
        _allow_chunking=False,
    )

    assert result["prediction"] == 3500.0
    assert [call.kwargs["max_tokens"] for call in mock_completion.call_args_list] == [
        256,
        512,
        1024,
    ]
    assert result["budget_escalation_count"] == 2


@patch("policybench.eval_no_tools.completion")
def test_length_partial_keeps_valid_cells_and_escalates_only_missing_cells(
    mock_completion,
    mini_scenario,
    monkeypatch,
):
    monkeypatch.setattr("policybench.eval_no_tools.MAX_REPAIR_ROUNDS", 0)
    first_variable = "federal_income_tax_before_refundable_credits"
    second_variable = "federal_refundable_credits"
    mock_completion.side_effect = [
        _chat_tool_response(
            '{"outputs":{"federal_income_tax_before_refundable_credits":'
            '{"value":3500}}}',
            finish_reason="length",
            completion_tokens=256,
        ),
        _chat_tool_response(
            '{"outputs":{"federal_income_tax_before_refundable_credits":'
            '{"value":9999},"federal_refundable_credits":{"value":1200}}}',
            finish_reason="stop",
        ),
    ]

    result = run_single_no_tools(
        mini_scenario,
        [first_variable, second_variable],
        "claude-opus-4-6",
        include_explanations=False,
        _allow_chunking=False,
    )

    assert result["predictions"] == {
        first_variable: 3500.0,
        second_variable: 1200.0,
    }
    assert result["budget_escalation_count"] == 1
    retry_kwargs = mock_completion.call_args_list[1].kwargs
    assert retry_kwargs["max_completion_tokens"] == 512
    retry_prompt = retry_kwargs["messages"][0]["content"]
    assert f"- {second_variable}:" in retry_prompt
    assert f"- {first_variable}:" not in retry_prompt


@patch("policybench.eval_no_tools.completion")
def test_length_missing_explanation_escalates_completion_budget(
    mock_completion,
    mini_scenario,
    monkeypatch,
):
    monkeypatch.setattr("policybench.eval_no_tools.MAX_REPAIR_ROUNDS", 0)
    mock_completion.side_effect = [
        _chat_tool_response(
            '{"outputs":{"income_tax":{"value":3500}}}',
            finish_reason="length",
            completion_tokens=4096,
        ),
        _chat_tool_response(
            '{"outputs":{"income_tax":{"value":3500,'
            '"explanation":"Computed tax. value = 3500"}}}',
            finish_reason="stop",
        ),
    ]

    result = run_single_no_tools(
        mini_scenario,
        "income_tax",
        "claude-opus-4-6",
        include_explanations=True,
        _allow_chunking=False,
    )

    assert result["prediction"] == 3500.0
    assert result["explanations"]["income_tax"].endswith("value = 3500")
    assert [
        call.kwargs["max_completion_tokens"] for call in mock_completion.call_args_list
    ] == [4096, 8192]
    assert result["budget_escalation_count"] == 1


@patch("policybench.eval_no_tools.completion")
def test_stop_finish_never_escalates(
    mock_completion,
    mini_scenario,
    monkeypatch,
):
    monkeypatch.setattr("policybench.eval_no_tools.MAX_REPAIR_ROUNDS", 0)
    mock_completion.return_value = _chat_tool_response(None, finish_reason="stop")

    result = run_single_no_tools(
        mini_scenario,
        "income_tax",
        "claude-opus-4-6",
        include_explanations=False,
        _allow_chunking=False,
    )

    assert result["prediction"] is None
    assert result["budget_escalation_count"] == 0
    mock_completion.assert_called_once()


@patch("policybench.eval_no_tools.completion")
def test_length_exhaustion_at_ceiling_is_distinct_ordinary_miss(
    mock_completion,
    mini_scenario,
    monkeypatch,
):
    monkeypatch.setattr(
        "policybench.eval_no_tools._completion_budget_ceiling",
        lambda _model_id: 256,
        raising=False,
    )
    mock_completion.return_value = _chat_tool_response(
        None,
        finish_reason="length",
        completion_tokens=256,
    )

    result = run_no_tools_eval(
        [mini_scenario],
        models={"Claude": "claude-opus-4-6"},
        programs=["income_tax"],
        include_explanations=False,
    )

    row = result.iloc[0]
    assert row["prediction"] is None
    assert row["failure_source"] == "budget_exhausted_at_ceiling"
    assert "budget_escalation_count" not in result.columns
    mock_completion.assert_called_once()


@patch("policybench.eval_no_tools.completion")
def test_escalation_lands_exactly_on_provider_ceiling(
    mock_completion,
    mini_scenario,
    monkeypatch,
):
    monkeypatch.setattr(
        "policybench.eval_no_tools._completion_budget_ceiling",
        lambda _model_id: 300,
    )
    mock_completion.side_effect = [
        _chat_tool_response(None, finish_reason="length", completion_tokens=256),
        _chat_tool_response(None, finish_reason="length", completion_tokens=300),
    ]

    result = run_single_no_tools(
        mini_scenario,
        "income_tax",
        "claude-opus-4-6",
        include_explanations=False,
        _allow_chunking=False,
    )

    assert [
        call.kwargs["max_completion_tokens"] for call in mock_completion.call_args_list
    ] == [256, 300]
    assert result["failure_sources"] == {"income_tax": "budget_exhausted_at_ceiling"}


@patch("policybench.eval_no_tools.responses")
def test_responses_incomplete_max_output_tokens_escalates(
    mock_responses, mini_scenario
):
    mock_responses.side_effect = [
        SimpleNamespace(
            status="incomplete",
            incomplete_details=SimpleNamespace(reason="max_output_tokens"),
            output_text="",
            output=[],
            usage=SimpleNamespace(
                input_tokens=12,
                output_tokens=256,
                total_tokens=268,
            ),
        ),
        SimpleNamespace(
            status="completed",
            incomplete_details=None,
            output_text="",
            output=[
                SimpleNamespace(
                    type="function_call",
                    name="submit_outputs",
                    arguments='{"outputs":{"income_tax":{"value":3500}}}',
                )
            ],
            usage=SimpleNamespace(
                input_tokens=12,
                output_tokens=3,
                total_tokens=15,
            ),
        ),
    ]

    result = run_single_no_tools(
        mini_scenario,
        "income_tax",
        "gpt-5.4",
        include_explanations=False,
        _allow_chunking=False,
    )

    assert result["prediction"] == 3500.0
    assert [
        call.kwargs["max_output_tokens"] for call in mock_responses.call_args_list
    ] == [
        256,
        512,
    ]


@patch("policybench.eval_no_tools.responses")
def test_responses_bare_incomplete_at_requested_budget_escalates(
    mock_responses, mini_scenario
):
    mock_responses.side_effect = [
        SimpleNamespace(
            status="incomplete",
            incomplete_details=None,
            output_text="",
            output=[],
            usage=SimpleNamespace(
                input_tokens=12,
                output_tokens=256,
                total_tokens=268,
            ),
        ),
        SimpleNamespace(
            status="completed",
            incomplete_details=None,
            output_text="",
            output=[
                SimpleNamespace(
                    type="function_call",
                    name="submit_outputs",
                    arguments='{"outputs":{"income_tax":{"value":3500}}}',
                )
            ],
            usage=SimpleNamespace(
                input_tokens=12,
                output_tokens=3,
                total_tokens=15,
            ),
        ),
    ]

    result = run_single_no_tools(
        mini_scenario,
        "income_tax",
        "gpt-5.4",
        include_explanations=False,
        _allow_chunking=False,
    )

    assert result["prediction"] == 3500.0
    assert [
        call.kwargs["max_output_tokens"] for call in mock_responses.call_args_list
    ] == [256, 512]


@patch("policybench.eval_no_tools.responses")
def test_responses_bare_incomplete_below_requested_budget_does_not_escalate(
    mock_responses,
    mini_scenario,
    monkeypatch,
):
    monkeypatch.setattr("policybench.eval_no_tools.MAX_REPAIR_ROUNDS", 0)
    mock_responses.return_value = SimpleNamespace(
        status="incomplete",
        incomplete_details=None,
        output_text="",
        output=[],
        usage=SimpleNamespace(
            input_tokens=12,
            output_tokens=100,
            total_tokens=112,
        ),
    )

    result = run_single_no_tools(
        mini_scenario,
        "income_tax",
        "gpt-5.4",
        include_explanations=False,
        _allow_chunking=False,
    )

    assert result["prediction"] is None
    assert result["budget_escalation_count"] == 0
    mock_responses.assert_called_once()


@patch("policybench.eval_no_tools.completion")
def test_budget_escalation_count_lands_in_eval_manifest(
    mock_completion,
    mini_scenario,
    tmp_path,
):
    mock_completion.side_effect = [
        _chat_tool_response(None, finish_reason="length", completion_tokens=256),
        _chat_tool_response(
            '{"outputs":{"income_tax":{"value":3500}}}',
            finish_reason="stop",
        ),
    ]
    output_path = tmp_path / "predictions.csv"

    run_no_tools_eval(
        [mini_scenario],
        models={"Claude": "claude-opus-4-6"},
        programs=["income_tax"],
        output_path=str(output_path),
        include_explanations=False,
    )

    manifest = json.loads((tmp_path / "predictions.csv.meta.json").read_text())
    assert manifest["budget_escalation_count"] == 1


@patch("policybench.eval_no_tools.completion")
def test_escalated_repair_error_preserves_partial_payload_and_count(
    mock_completion,
    mini_scenario,
    monkeypatch,
):
    monkeypatch.setattr("policybench.eval_no_tools.MAX_REPAIR_ROUNDS", 1)
    first_variable = "federal_income_tax_before_refundable_credits"
    second_variable = "federal_refundable_credits"
    mock_completion.side_effect = [
        _chat_tool_response(None, finish_reason="stop"),
        _chat_tool_response(
            '{"outputs":{"federal_income_tax_before_refundable_credits":'
            '{"value":3500}}}',
            finish_reason="length",
            completion_tokens=256,
        ),
        RequestWallTimeoutError("escalated request timed out"),
    ]

    result = run_single_no_tools(
        mini_scenario,
        [first_variable, second_variable],
        "claude-opus-4-6",
        include_explanations=False,
        _allow_chunking=False,
    )

    assert result["predictions"] == {
        first_variable: 3500.0,
        second_variable: None,
    }
    assert result["budget_escalation_count"] == 1
    assert len(result["spend_ledger"]) == 3
    assert "RequestWallTimeoutError" in result["error"]


@patch("policybench.eval_no_tools.completion")
def test_escalated_initial_error_preserves_partial_payload_and_count(
    mock_completion,
    mini_scenario,
    monkeypatch,
):
    monkeypatch.setattr("policybench.eval_no_tools.MAX_REPAIR_ROUNDS", 0)
    first_variable = "federal_income_tax_before_refundable_credits"
    second_variable = "federal_refundable_credits"
    mock_completion.side_effect = [
        _chat_tool_response(
            '{"outputs":{"federal_income_tax_before_refundable_credits":'
            '{"value":3500}}}',
            finish_reason="length",
            completion_tokens=256,
        ),
        RequestWallTimeoutError("escalated request timed out"),
    ]

    result = run_single_no_tools(
        mini_scenario,
        [first_variable, second_variable],
        "claude-opus-4-6",
        include_explanations=False,
        _allow_chunking=False,
    )

    assert result["predictions"] == {
        first_variable: 3500.0,
        second_variable: None,
    }
    assert result["budget_escalation_count"] == 1
    assert len(result["spend_ledger"]) == 2
    assert "RequestWallTimeoutError" in result["error"]


@patch("policybench.eval_no_tools.completion")
def test_escalated_initial_error_without_valid_cells_propagates(
    mock_completion,
    mini_scenario,
):
    mock_completion.side_effect = [
        _chat_tool_response(
            None,
            finish_reason="length",
            completion_tokens=256,
        ),
        RequestWallTimeoutError("escalated request timed out"),
    ]

    with pytest.raises(RequestWallTimeoutError, match="escalated request timed out"):
        run_single_no_tools(
            mini_scenario,
            "income_tax",
            "claude-opus-4-6",
            include_explanations=False,
            _allow_chunking=False,
        )


@patch("policybench.eval_no_tools.completion")
def test_length_empty_explanation_followup_escalates_budget(
    mock_completion,
    mini_scenario,
    monkeypatch,
):
    monkeypatch.setattr("policybench.eval_no_tools.MAX_REPAIR_ROUNDS", 0)
    mock_completion.side_effect = [
        _chat_tool_response(
            '{"outputs":{"income_tax":{"value":3500}}}',
            finish_reason="stop",
            completion_tokens=100,
        ),
        _chat_tool_response(
            None,
            finish_reason="length",
            completion_tokens=4096,
            function_name="submit_explanations",
        ),
        _chat_tool_response(
            '{"income_tax":"Computed tax. value = 3500"}',
            finish_reason="stop",
            function_name="submit_explanations",
        ),
    ]

    result = run_single_no_tools(
        mini_scenario,
        "income_tax",
        "claude-opus-4-6",
        include_explanations=True,
        _allow_chunking=False,
    )

    assert result["prediction"] == 3500.0
    assert result["explanations"]["income_tax"].endswith("value = 3500")
    assert [
        call.kwargs["max_completion_tokens"] for call in mock_completion.call_args_list
    ] == [4096, 4096, 8192]
    assert result["budget_escalation_count"] == 1
    assert [record["phase"] for record in result["spend_ledger"]] == [
        "initial",
        "explanation_repair",
        "explanation_repair",
    ]


@patch("policybench.eval_no_tools._request_predictions_once")
def test_repair_does_not_overwrite_valid_prediction(
    mock_request_predictions,
    mini_scenario,
    caplog,
):
    mock_request_predictions.side_effect = [
        {
            "predictions": {"income_tax": 3_500.0},
            "explanations": {"income_tax": None},
            "raw_response": "initial",
        },
        {
            "predictions": {"income_tax": 3_400.0},
            "explanations": {
                "income_tax": "Repair explanation. value = 3500",
            },
            "raw_response": "repair",
        },
    ]

    result = run_single_no_tools(
        mini_scenario,
        "income_tax",
        "claude-opus-4-6",
        include_explanations=True,
        _allow_chunking=False,
    )

    assert result["prediction"] == 3_500.0
    assert result["predictions"]["income_tax"] == 3_500.0
    assert result["explanations"]["income_tax"].endswith("value = 3500")
    assert result["repair_disagreements"] == [
        {
            "variable": "income_tax",
            "field": "prediction",
            "original": 3_500.0,
            "repair": 3_400.0,
        }
    ]
    assert "income_tax" in caplog.text
    assert "repair" in caplog.text.lower()


@patch("policybench.eval_no_tools._request_predictions_once")
def test_repair_fills_missing_prediction(mock_request_predictions, mini_scenario):
    mock_request_predictions.side_effect = [
        {
            "predictions": {"income_tax": None},
            "explanations": {"income_tax": None},
            "raw_response": "initial",
        },
        {
            "predictions": {"income_tax": 3_500.0},
            "explanations": {},
            "raw_response": "repair",
        },
    ]

    result = run_single_no_tools(
        mini_scenario,
        "income_tax",
        "claude-opus-4-6",
        include_explanations=False,
        _allow_chunking=False,
    )

    assert result["prediction"] == 3_500.0
    assert result["predictions"]["income_tax"] == 3_500.0
    assert result["repair_disagreements"] == []


@patch("policybench.eval_no_tools.completion")
def test_run_single_no_tools_repairs_missing_explanations(
    mock_completion, mini_scenario
):
    first_message = MagicMock()
    first_message.content = None
    first_message.tool_calls = [
        SimpleNamespace(
            function=SimpleNamespace(
                name="submit_outputs",
                arguments=(
                    '{"outputs":{"federal_income_tax_before_refundable_credits":'
                    '{"value":3500},"federal_refundable_credits":{"value":1200}}}'
                ),
            )
        )
    ]
    first_message.function_call = None

    second_message = MagicMock()
    second_message.content = None
    second_message.tool_calls = [
        SimpleNamespace(
            function=SimpleNamespace(
                name="submit_outputs",
                arguments=(
                    '{"outputs":'
                    '{"federal_income_tax_before_refundable_credits":'
                    '{"value":3500,"explanation":"Tax after allowances. value = 3500"},'
                    '"federal_refundable_credits":'
                    '{"value":1200,"explanation":'
                    '"Credit from low earnings. value = 1200"}}}'
                ),
            )
        )
    ]
    second_message.function_call = None

    first_response = MagicMock()
    first_response.choices = [MagicMock(message=first_message)]
    first_response.usage = litellm.Usage(
        prompt_tokens=12,
        completion_tokens=3,
        total_tokens=15,
    )

    second_response = MagicMock()
    second_response.choices = [MagicMock(message=second_message)]
    second_response.usage = litellm.Usage(
        prompt_tokens=4,
        completion_tokens=2,
        total_tokens=6,
    )

    mock_completion.side_effect = [first_response, second_response]

    result = run_single_no_tools(
        mini_scenario,
        ["federal_income_tax_before_refundable_credits", "federal_refundable_credits"],
        "claude-opus-4-6",
        include_explanations=True,
        _allow_chunking=False,
    )

    assert result["error"] is None
    assert result["explanations"] == {
        "federal_income_tax_before_refundable_credits": (
            "Tax after allowances. value = 3500"
        ),
        "federal_refundable_credits": "Credit from low earnings. value = 1200",
    }
    repair_prompt = mock_completion.call_args_list[1].kwargs["messages"][0]["content"]
    assert "required outputs and/or explanations" in repair_prompt.lower()


@patch("policybench.eval_no_tools.completion")
def test_explanation_only_repair_requires_terminal_value(
    mock_completion,
    mini_scenario,
):
    """Explanation-only repair should enforce the same value consistency contract."""

    def response_for(arguments: str):
        message = MagicMock()
        message.content = None
        message.tool_calls = [
            SimpleNamespace(
                function=SimpleNamespace(
                    name=(
                        "submit_explanations"
                        if "Taxable wage income only" in arguments
                        else "submit_outputs"
                    ),
                    arguments=arguments,
                )
            )
        ]
        message.function_call = None
        response = MagicMock()
        response.choices = [MagicMock(message=message)]
        response.usage = litellm.Usage(
            prompt_tokens=4,
            completion_tokens=2,
            total_tokens=6,
        )
        return response

    values_only = '{"outputs": {"income_tax": {"value": 3500}}}'
    final_explanation = '{"income_tax": "Taxable wage income only. value = 3500"}'
    mock_completion.side_effect = [
        response_for(values_only),
        response_for(values_only),
        response_for(values_only),
        response_for(final_explanation),
    ]

    result = run_single_no_tools(
        mini_scenario,
        "income_tax",
        "claude-opus-4-6",
        include_explanations=True,
        _allow_chunking=False,
    )

    assert result["error"] is None
    assert result["explanations"]["income_tax"] == (
        "Taxable wage income only. value = 3500"
    )
    explanation_prompt = mock_completion.call_args_list[-1].kwargs["messages"][0][
        "content"
    ]
    assert "End each explanation with `value = X`" in explanation_prompt


@patch("policybench.eval_no_tools.completion")
def test_explanation_only_repair_rejects_mismatched_terminal_value(
    mock_completion,
    mini_scenario,
):
    """A repair explanation with a different final value should remain missing."""

    def response_for(arguments: str):
        message = MagicMock()
        message.content = None
        message.tool_calls = [
            SimpleNamespace(
                function=SimpleNamespace(
                    name=(
                        "submit_explanations"
                        if "Taxable wage income only" in arguments
                        else "submit_outputs"
                    ),
                    arguments=arguments,
                )
            )
        ]
        message.function_call = None
        response = MagicMock()
        response.choices = [MagicMock(message=message)]
        response.usage = litellm.Usage(
            prompt_tokens=4,
            completion_tokens=2,
            total_tokens=6,
        )
        return response

    values_only = '{"outputs": {"income_tax": {"value": 3500}}}'
    bad_explanation = '{"income_tax": "Taxable wage income only. value = 3400"}'
    mock_completion.side_effect = [
        response_for(values_only),
        response_for(values_only),
        response_for(values_only),
        response_for(bad_explanation),
    ]

    result = run_single_no_tools(
        mini_scenario,
        "income_tax",
        "claude-opus-4-6",
        include_explanations=True,
        _allow_chunking=False,
    )

    assert result["predictions"]["income_tax"] == 3500
    assert result["explanations"]["income_tax"] is None
    assert result["error"] == "Missing explanations after repair: income_tax"


@patch("policybench.eval_no_tools.completion")
def test_run_single_no_tools_chunks_claude_explanation_batches(
    mock_completion, mini_scenario
):
    variables = COUNTRY_PROGRAMS["us"]
    chunk_size = _required_explanation_chunk_size("claude-sonnet-4-6", True)
    chunks = [
        variables[i : i + chunk_size] for i in range(0, len(variables), chunk_size)
    ]
    chunk_payloads = [
        {
            "outputs": {
                variable: {
                    "value": float(index + 1),
                    "explanation": f"Explanation for {variable}. value = {index + 1}",
                }
                for index, variable in enumerate(chunk)
            },
        }
        for chunk in chunks
    ]

    responses = []
    for payload in chunk_payloads:
        message = MagicMock()
        message.content = None
        message.tool_calls = [
            SimpleNamespace(
                function=SimpleNamespace(
                    name="submit_outputs",
                    arguments=json.dumps(payload),
                )
            )
        ]
        message.function_call = None

        response = MagicMock()
        response.choices = [MagicMock(message=message)]
        response.usage = litellm.Usage(
            prompt_tokens=10,
            completion_tokens=5,
            total_tokens=15,
        )
        responses.append(response)

    mock_completion.side_effect = responses

    result = run_single_no_tools(
        mini_scenario,
        variables,
        "claude-sonnet-4-6",
        include_explanations=True,
    )

    assert result["error"] is None
    assert len(result["predictions"]) == len(variables)
    assert len(result["explanations"]) == len(variables)
    assert all(result["explanations"][variable] for variable in variables)
    assert result["prompt_tokens"] == 10 * len(chunks)
    assert result["completion_tokens"] == 5 * len(chunks)
    assert mock_completion.call_count == len(chunks)
    assert '"chunked_responses"' in result["raw_response"]


@patch("policybench.eval_no_tools.completion")
def test_run_single_no_tools_preserves_successful_chunks_after_provider_failure(
    mock_completion,
    mini_scenario,
):
    """Chunked Claude requests should keep successes after a later failure."""
    message = MagicMock()
    message.content = None
    message.tool_calls = [
        SimpleNamespace(
            function=SimpleNamespace(
                name="submit_outputs",
                arguments=(
                    '{"outputs":{"federal_income_tax_before_refundable_credits":'
                    '{"value":3500,"explanation":"Tax after credits. value = 3500"}}}'
                ),
            )
        )
    ]
    message.function_call = None
    response = MagicMock()
    response.choices = [MagicMock(message=message)]
    response.usage = litellm.Usage(
        prompt_tokens=10,
        completion_tokens=5,
        total_tokens=15,
    )
    mock_completion.side_effect = [
        response,
        RequestWallTimeoutError("Provider request timed out"),
    ]

    result = run_single_no_tools(
        mini_scenario,
        ["federal_income_tax_before_refundable_credits", "federal_refundable_credits"],
        "claude-sonnet-4-6",
        include_explanations=True,
    )

    assert (
        result["predictions"]["federal_income_tax_before_refundable_credits"] == 3500.0
    )
    assert result["predictions"]["federal_refundable_credits"] is None
    assert "RequestWallTimeoutError" in result["error"]
    assert [record["status"] for record in result["spend_ledger"]] == [
        "ok",
        "provider_error",
    ]
    assert mock_completion.call_count == 2


@patch("policybench.eval_no_tools.completion")
def test_fatal_later_chunk_keeps_prior_call_spend(mock_completion, mini_scenario):
    message = MagicMock()
    message.content = None
    message.tool_calls = [
        SimpleNamespace(
            function=SimpleNamespace(
                name="submit_outputs",
                arguments=(
                    '{"outputs":{"federal_income_tax_before_refundable_credits":'
                    '{"value":3500,"explanation":"Tax result. value = 3500"}}}'
                ),
            )
        )
    ]
    message.function_call = None
    response = MagicMock()
    response.choices = [MagicMock(message=message)]
    response.usage = litellm.Usage(
        prompt_tokens=10,
        completion_tokens=5,
        total_tokens=15,
    )
    auth_error = litellm.AuthenticationError(
        message="bad key",
        llm_provider="anthropic",
        model="claude-sonnet-4-6",
    )
    mock_completion.side_effect = [response, auth_error]

    with pytest.raises(litellm.AuthenticationError) as raised:
        run_single_no_tools(
            mini_scenario,
            [
                "federal_income_tax_before_refundable_credits",
                "federal_refundable_credits",
            ],
            "claude-sonnet-4-6",
            include_explanations=True,
        )

    assert [record["status"] for record in raised.value.spend_ledger] == [
        "ok",
        "provider_error",
    ]


@patch("policybench.eval_no_tools.completion")
def test_run_single_no_tools_marks_missing_predictions_after_repair(
    mock_completion, mini_scenario
):
    """Rows should remain retryable when keys are still missing after repair."""
    message = MagicMock()
    message.content = None
    message.tool_calls = [
        SimpleNamespace(
            function=SimpleNamespace(
                name="submit_outputs",
                arguments='{"federal_income_tax_before_refundable_credits": 3500}',
            )
        )
    ]
    message.function_call = None

    response = MagicMock()
    response.choices = [MagicMock(message=message)]
    response.usage = litellm.Usage(
        prompt_tokens=12, completion_tokens=3, total_tokens=15
    )
    mock_completion.side_effect = [response, response, response]

    result = run_single_no_tools(
        mini_scenario,
        ["federal_income_tax_before_refundable_credits", "federal_refundable_credits"],
        "claude-opus-4-6",
        include_explanations=False,
    )

    assert (
        result["predictions"]["federal_income_tax_before_refundable_credits"] == 3500.0
    )
    assert result["predictions"]["federal_refundable_credits"] is None
    assert (
        "Missing predictions after repair: federal_refundable_credits"
        == result["error"]
    )
    assert mock_completion.call_count == 3


@patch("policybench.eval_no_tools.responses")
def test_run_single_no_tools_falls_back_to_text_content(mock_responses, mini_scenario):
    """Responses API text output should still parse without structured content."""
    response = SimpleNamespace(
        output_text=(
            '{"outputs": {"income_tax": {"value": 777, '
            '"explanation": "Wage income drives tax. value = 777"}}}'
        ),
        output=[
            SimpleNamespace(
                type="message",
                content=[
                    SimpleNamespace(
                        type="output_text",
                        text=(
                            '{"outputs": {"income_tax": {"value": 777, '
                            '"explanation": "Wage income drives tax. value = 777"}}}'
                        ),
                    )
                ],
            )
        ],
        usage=SimpleNamespace(input_tokens=12, output_tokens=3, total_tokens=15),
    )
    mock_responses.return_value = response

    result = run_single_no_tools(mini_scenario, "income_tax", "gpt-5.4")

    assert result["prediction"] == 777.0
    assert result["predictions"]["income_tax"] == 777.0
    assert result["raw_response"] == (
        '{"outputs": {"income_tax": {"value": 777, '
        '"explanation": "Wage income drives tax. value = 777"}}}'
    )


@patch("policybench.eval_no_tools.responses")
def test_run_single_no_tools_supports_multiple_variables(mock_responses, mini_scenario):
    """Batch path should parse a full mapping from one Responses API tool call."""
    response = SimpleNamespace(
        output_text="",
        output=[
            SimpleNamespace(
                type="function_call",
                name="submit_outputs",
                arguments=(
                    '{"outputs": {'
                    '"federal_income_tax_before_refundable_credits": '
                    '{"value": 3500, "explanation": '
                    '"Tax before credits. value = 3500"}, '
                    '"federal_refundable_credits": '
                    '{"value": 0, "explanation": "Income too high. value = 0"}}}'
                ),
            )
        ],
        usage=SimpleNamespace(input_tokens=12, output_tokens=3, total_tokens=15),
    )
    mock_responses.return_value = response

    result = run_single_no_tools(
        mini_scenario,
        ["federal_income_tax_before_refundable_credits", "federal_refundable_credits"],
        "gpt-5.4",
    )

    assert result["predictions"] == {
        "federal_income_tax_before_refundable_credits": 3500.0,
        "federal_refundable_credits": 0.0,
    }
    assert "submit_outputs" in result["raw_response"]


@patch("policybench.eval_no_tools.completion")
def test_run_single_no_tools_uses_json_contract_for_gemini(
    mock_completion, mini_scenario
):
    """Gemini should use JSON structured output instead of the tool-call transport."""
    message = MagicMock()
    message.content = (
        '{"outputs": {"income_tax": {"value": 3500, '
        '"explanation": "Wage income drives tax. value = 3500"}}}'
    )
    message.tool_calls = None
    message.function_call = None

    response = MagicMock()
    response.choices = [MagicMock(message=message)]
    response.usage = litellm.Usage(
        prompt_tokens=12, completion_tokens=3, total_tokens=15
    )
    mock_completion.return_value = response

    result = run_single_no_tools(
        mini_scenario,
        "income_tax",
        "gemini/gemini-3.1-pro-preview",
    )

    assert result["prediction"] == 3500.0
    assert result["predictions"]["income_tax"] == 3500.0
    assert mock_completion.call_args.kwargs["response_format"] == {
        "type": "json_object"
    }
    assert mock_completion.call_args.kwargs["max_completion_tokens"] == 16384
    assert mock_completion.call_args.kwargs["timeout"] == 120
    assert "tools" not in mock_completion.call_args.kwargs
    assert "tool_choice" not in mock_completion.call_args.kwargs


@patch("policybench.eval_no_tools.completion")
def test_run_single_no_tools_supports_deepseek_json_contract(
    mock_completion, mini_scenario
):
    """DeepSeek is manually runnable, but excluded from default benchmark runs."""
    message = MagicMock()
    message.content = (
        '{"outputs": {"income_tax": {"value": 2400, '
        '"explanation": "Taxable wages exceed allowance. value = 2400"}}}'
    )
    message.tool_calls = None
    message.function_call = None

    response = MagicMock()
    response.choices = [MagicMock(message=message)]
    response.usage = litellm.Usage(
        prompt_tokens=12, completion_tokens=3, total_tokens=15
    )
    mock_completion.return_value = response

    result = run_single_no_tools(
        mini_scenario,
        "income_tax",
        MODELS["deepseek-v4-pro"],
    )

    assert result["prediction"] == 2400.0
    assert result["predictions"]["income_tax"] == 2400.0
    assert (
        result["explanations"]["income_tax"]
        == "Taxable wages exceed allowance. value = 2400"
    )
    assert mock_completion.call_args.kwargs["model"] == "deepseek/deepseek-v4-pro"
    assert mock_completion.call_args.kwargs["max_completion_tokens"] >= 192
    assert mock_completion.call_args.kwargs["response_format"] == {
        "type": "json_object"
    }
    assert "tools" not in mock_completion.call_args.kwargs
    assert "tool_choice" not in mock_completion.call_args.kwargs


@patch("policybench.eval_no_tools.completion")
def test_run_single_no_tools_uses_xai_max_tokens(mock_completion, mini_scenario):
    """xAI models should use chat-completions function calling with max_tokens."""
    message = MagicMock()
    message.content = None
    message.tool_calls = [
        {
            "function": {
                "name": "submit_outputs",
                "arguments": (
                    '{"outputs": {"income_tax": {"value": 1234, '
                    '"explanation": "Wage income drives tax. value = 1234"}}}'
                ),
            }
        }
    ]
    message.function_call = None

    response = MagicMock()
    response.choices = [MagicMock(message=message)]
    response.usage = litellm.Usage(
        prompt_tokens=12, completion_tokens=3, total_tokens=15
    )
    mock_completion.return_value = response

    result = run_single_no_tools(
        mini_scenario, "income_tax", "xai/grok-4-1-fast-non-reasoning"
    )

    assert result["prediction"] == 1234.0
    assert result["predictions"]["income_tax"] == 1234.0
    assert mock_completion.call_args.kwargs["max_tokens"] == 4096
    assert "max_completion_tokens" not in mock_completion.call_args.kwargs
    assert (
        mock_completion.call_args.kwargs["tools"][0]["function"]["name"]
        == "submit_outputs"
    )


def test_default_models_include_new_provider_variants():
    """Keep newly added provider variants addressable by stable local names."""
    assert MODELS["grok-4.3"] == "xai/grok-4.3"


def test_gpt_56_family_is_in_the_default_roster():
    expected = {
        "gpt-5.6-sol": {"input": 5.0, "output": 30.0},
        "gpt-5.6-terra": {"input": 2.5, "output": 15.0},
        "gpt-5.6-luna": {"input": 1.0, "output": 6.0},
    }
    assert set(GPT_56_MODELS) == set(expected)
    for model_id, prices in expected.items():
        assert MODELS[model_id] == model_id
        assert PRICE_OVERRIDES_PER_1M[model_id] == prices


@patch("policybench.eval_no_tools.completion")
def test_json_contract_explanation_repair_stays_in_json_mode(
    mock_completion, mini_scenario
):
    message = MagicMock()
    message.content = json.dumps(
        {"income_tax": "Calculated from the supplied answer. value = 123"}
    )
    message.tool_calls = None
    message.function_call = None
    response = MagicMock()
    response.choices = [MagicMock(message=message)]
    response.usage = litellm.Usage(
        prompt_tokens=10,
        completion_tokens=5,
        total_tokens=15,
    )
    mock_completion.return_value = response

    result = _request_explanations_once(
        mini_scenario,
        ["income_tax"],
        {"income_tax": 123.0},
        "gemini/gemini-3.5-flash",
    )

    kwargs = mock_completion.call_args.kwargs
    assert kwargs["response_format"] == {"type": "json_object"}
    assert "tools" not in kwargs
    assert "tool_choice" not in kwargs
    assert "valid JSON object" in kwargs["messages"][0]["content"]
    assert result["explanations"]["income_tax"].endswith("value = 123")


@patch("policybench.eval_no_tools.completion")
def test_explanation_repair_honors_the_tool_choice_escape_hatch(
    mock_completion, mini_scenario, monkeypatch
):
    """A tool_choice=auto sensitivity run must not force the tool on its
    repair calls: Fable 5.1 rejects a forced tool outright, and on other
    Claudes a forced repair would silently drop thinking mid-scenario."""
    message = MagicMock()
    message.content = json.dumps(
        {"income_tax": "Calculated from the supplied answer. value = 123"}
    )
    message.tool_calls = None
    message.function_call = None
    response = MagicMock()
    response.choices = [MagicMock(message=message)]
    response.usage = litellm.Usage(
        prompt_tokens=10, completion_tokens=5, total_tokens=15
    )
    mock_completion.return_value = response

    _request_explanations_once(
        mini_scenario, ["income_tax"], {"income_tax": 123.0}, "claude-opus-5"
    )
    forced = mock_completion.call_args.kwargs
    assert forced["tool_choice"]["function"]["name"] == "submit_explanations"

    monkeypatch.setenv("POLICYBENCH_TOOL_CHOICE", "auto")
    _request_explanations_once(
        mini_scenario, ["income_tax"], {"income_tax": 123.0}, "claude-opus-5"
    )
    auto = mock_completion.call_args.kwargs
    assert auto["tool_choice"] == "auto"
    assert auto["tools"], "the explanation tool stays declared under auto"


def test_contract_override_declares_the_tool_on_a_json_model(
    mini_scenario, monkeypatch
):
    """Fable 5.1's board row runs the JSON contract because the API rejects a
    forced tool; its thinking sensitivity run declares the tool and leaves the
    choice to the model, which needs both escape hatches together."""
    from policybench.eval_no_tools import _chat_completion_request_kwargs

    _, board = _chat_completion_request_kwargs(
        mini_scenario, ["snap"], "claude-fable-5-1"
    )
    assert board["response_format"] == {"type": "json_object"}
    assert "tools" not in board

    monkeypatch.setenv("POLICYBENCH_CONTRACT_OVERRIDE", "tool")
    monkeypatch.setenv("POLICYBENCH_TOOL_CHOICE", "auto")
    _, sensitivity = _chat_completion_request_kwargs(
        mini_scenario, ["snap"], "claude-fable-5-1"
    )
    assert sensitivity["tool_choice"] == "auto"
    assert sensitivity["tools"][0]["function"]["name"] == "submit_outputs"
    assert "response_format" not in sensitivity


def test_thinking_metadata_uses_the_request_builders_configuration(
    mini_scenario, monkeypatch
):
    monkeypatch.setitem(REASONING_EFFORT_OVERRIDES, "gpt-5.4", "high")

    thinking = _thinking_configuration("gpt-5.4")
    _, request_kwargs = _responses_request_kwargs(
        mini_scenario,
        ["income_tax"],
        "gpt-5.4",
    )

    assert thinking == {"reasoning_effort": "high"}
    assert request_kwargs["reasoning"] == {"effort": "high"}


def test_resume_metadata_records_the_effective_treatment(mini_scenario, monkeypatch):
    """The sensitivity knobs change the request without changing the model id,
    so the resume sidecar must carry the treatment or a resumed file could
    splice rows from two conditions."""
    from policybench.eval_no_tools import RESUME_METADATA_VERSION

    base = _build_resume_metadata(
        task="eval_no_tools_batch",
        scenarios=[mini_scenario],
        models={"fable": "claude-fable-5-1"},
        programs=["income_tax"],
        run_id=None,
        include_explanations=True,
    )
    assert base["metadata_version"] == RESUME_METADATA_VERSION == 7
    assert base["treatment"]["fable"] == {
        "answer_contract": "json",
        "tool_choice_mode": None,
        "explanation_chunk_size": None,
        "contract_override": None,
        "max_repair_rounds": 2,
        "initial_completion_budget_tokens": 16384,
        "thinking": {"mode": "provider_default"},
        "request_timeout_seconds": 600,
    }

    monkeypatch.setenv("POLICYBENCH_CONTRACT_OVERRIDE", "tool")
    monkeypatch.setenv("POLICYBENCH_TOOL_CHOICE", "auto")
    sensitivity = _build_resume_metadata(
        task="eval_no_tools_batch",
        scenarios=[mini_scenario],
        models={"fable": "claude-fable-5-1"},
        programs=["income_tax"],
        run_id=None,
        include_explanations=True,
    )
    assert sensitivity["treatment"]["fable"] == {
        "answer_contract": "tool",
        "tool_choice_mode": "auto",
        "explanation_chunk_size": None,
        "contract_override": "tool",
        "max_repair_rounds": 2,
        "initial_completion_budget_tokens": 16384,
        "thinking": {"mode": "provider_default"},
        "request_timeout_seconds": 600,
    }
    assert sensitivity["treatment"] != base["treatment"]


@pytest.mark.parametrize("countries", [("us",), ("uk",), ("us", "uk")])
def test_resume_sidecar_is_byte_identical_with_provenance_file(
    mini_scenario, uk_scenario, tmp_path, monkeypatch, countries
):
    """A supervised worker reads PolicyEngine provenance from the file its
    supervisor wrote; the sidecar it writes must not change by a byte."""
    from policybench.policyengine_runtime import (
        POLICYENGINE_PROVENANCE_ENV,
        write_policyengine_provenance,
    )

    by_country = {"us": mini_scenario, "uk": uk_scenario}
    kwargs = {
        "task": "eval_no_tools_batch",
        "scenarios": [by_country[country] for country in countries],
        "models": {"gpt-5.4": "gpt-5.4"},
        "programs": ["income_tax"],
        "run_id": None,
        "include_explanations": True,
    }
    monkeypatch.delenv(POLICYENGINE_PROVENANCE_ENV, raising=False)
    computed = tmp_path / "computed.csv"
    _write_resume_metadata(str(computed), _build_resume_metadata(**kwargs))

    provenance = tmp_path / "policyengine_provenance.json"
    assert write_policyengine_provenance(provenance, {"us", "uk"})
    monkeypatch.setenv(POLICYENGINE_PROVENANCE_ENV, str(provenance))
    monkeypatch.setattr(
        "policybench.policyengine_runtime.policyengine_bundles_for_countries",
        lambda requested: pytest.fail("computed PolicyEngine provenance"),
    )
    from_file = tmp_path / "from_file.csv"
    _write_resume_metadata(str(from_file), _build_resume_metadata(**kwargs))

    sidecar = (tmp_path / "from_file.csv.meta.json").read_bytes()
    assert sidecar == (tmp_path / "computed.csv.meta.json").read_bytes()
    assert sorted(json.loads(sidecar)["policyengine_bundles"]) == sorted(countries)


def test_resume_metadata_uses_precomputed_policyengine_bundles(
    mini_scenario, uk_scenario, monkeypatch
):
    """The supervisor passes its copy of the run's bundles; only the countries
    of the given scenarios are recorded, in sorted order."""
    monkeypatch.setattr(
        "policybench.policyengine_runtime.policyengine_bundles_for_countries",
        lambda countries: pytest.fail("computed PolicyEngine provenance"),
    )
    held = {"uk": {"country_id": "uk"}, "us": {"country_id": "us"}}

    def bundles_for(scenarios):
        return _build_resume_metadata(
            task="eval_no_tools_batch",
            scenarios=scenarios,
            models={"gpt-5.4": "gpt-5.4"},
            programs=["income_tax"],
            run_id=None,
            include_explanations=True,
            policyengine_bundles=held,
        )["policyengine_bundles"]

    assert bundles_for([mini_scenario]) == {"us": {"country_id": "us"}}
    assert list(bundles_for([uk_scenario, mini_scenario])) == ["uk", "us"]


def test_resume_metadata_records_max_repair_rounds(mini_scenario, monkeypatch):
    monkeypatch.setattr("policybench.eval_no_tools.MAX_REPAIR_ROUNDS", 5)

    metadata = _build_resume_metadata(
        task="eval_no_tools_batch",
        scenarios=[mini_scenario],
        models={"model": "test-model"},
        programs=["income_tax"],
        run_id=None,
        include_explanations=True,
    )

    assert metadata["treatment"]["model"]["max_repair_rounds"] == 5


@patch("policybench.eval_no_tools.run_single_no_tools")
def test_run_no_tools_eval_rejects_resume_under_a_different_treatment(
    mock_run_single_no_tools, mini_scenario, tmp_path, monkeypatch
):
    """A board-condition output must not be resumed under the auto knob."""
    pd = pytest.importorskip("pandas")
    output_path = tmp_path / "predictions.csv"
    pd.DataFrame(
        [
            {
                "model": "fable",
                "scenario_id": "mini",
                "variable": "income_tax",
                "prediction": 123.0,
                "raw_response": "123",
                "error": None,
            }
        ]
    ).to_csv(output_path, index=False)
    _write_resume_sidecar(
        output_path,
        [mini_scenario],
        models={"fable": "claude-fable-5-1"},
        programs=["income_tax"],
    )

    monkeypatch.setenv("POLICYBENCH_CONTRACT_OVERRIDE", "tool")
    monkeypatch.setenv("POLICYBENCH_TOOL_CHOICE", "auto")
    with pytest.raises(ValueError, match="treatment"):
        run_no_tools_eval(
            [mini_scenario],
            models={"fable": "claude-fable-5-1"},
            programs=["income_tax"],
            output_path=str(output_path),
        )
    mock_run_single_no_tools.assert_not_called()


def test_sensitivity_knobs_are_rejected_on_the_responses_transport(
    mini_scenario, monkeypatch
):
    """The Responses builders send the forced tool only; a knobbed run on a
    gpt-5 model must fail fast instead of being fingerprinted as auto."""
    from policybench.eval_no_tools import _responses_request_kwargs

    _responses_request_kwargs(mini_scenario, ["snap"], "gpt-5.6-sol")

    monkeypatch.setenv("POLICYBENCH_TOOL_CHOICE", "auto")
    with pytest.raises(SensitivityKnobError, match="Responses API"):
        _responses_request_kwargs(mini_scenario, ["snap"], "gpt-5.6-sol")

    monkeypatch.delenv("POLICYBENCH_TOOL_CHOICE")
    monkeypatch.setenv("POLICYBENCH_CONTRACT_OVERRIDE", "json")
    with pytest.raises(SensitivityKnobError, match="POLICYBENCH_CONTRACT_OVERRIDE"):
        _responses_request_kwargs(mini_scenario, ["snap"], "gpt-5.6-sol")


@pytest.mark.parametrize(
    "runner",
    [run_no_tools_eval, run_no_tools_single_output_eval],
)
def test_eval_entrypoints_reject_responses_sensitivity_before_writing(
    runner, mini_scenario, monkeypatch, tmp_path
):
    output = tmp_path / f"{runner.__name__}.csv"
    monkeypatch.setenv("POLICYBENCH_TOOL_CHOICE", "auto")

    with patch("policybench.eval_no_tools.run_single_no_tools") as request:
        with pytest.raises(SensitivityKnobError, match="Responses API"):
            runner(
                [mini_scenario],
                models={"gpt": "gpt-5.6-sol"},
                programs=["income_tax"],
                output_path=str(output),
            )

    request.assert_not_called()
    assert not output.exists()
    assert not output.with_suffix(".csv.meta.json").exists()


def test_eval_no_tools_cli_rejects_responses_sensitivity_without_predictions(
    mini_scenario, monkeypatch, tmp_path
):
    from policybench.cli import main

    output = tmp_path / "predictions.csv"
    monkeypatch.setenv("POLICYBENCH_TOOL_CHOICE", "auto")
    monkeypatch.setattr(
        "policybench.cli._load_eval_scenarios", lambda _args: [mini_scenario]
    )
    monkeypatch.setattr("policybench.cache.enable_cache", lambda: None)
    monkeypatch.setattr(
        "sys.argv",
        [
            "policybench",
            "eval-no-tools",
            "--num-scenarios",
            "1",
            "--model",
            "gpt-5.6-sol",
            "--program",
            "snap",
            "--output",
            str(output),
        ],
    )

    with patch("policybench.eval_no_tools.responses") as request:
        with pytest.raises(SystemExit, match="Responses API"):
            main()

    request.assert_not_called()
    assert not output.exists()
    assert not output.with_suffix(".csv.meta.json").exists()


@patch("policybench.eval_no_tools.responses")
def test_explanation_repair_rejects_knobs_on_the_responses_transport(
    mock_responses, mini_scenario, monkeypatch
):
    monkeypatch.setenv("POLICYBENCH_TOOL_CHOICE", "auto")
    with pytest.raises(ValueError, match="Responses API"):
        _request_explanations_once(
            mini_scenario, ["income_tax"], {"income_tax": 123.0}, "gpt-5.6-sol"
        )
    mock_responses.assert_not_called()


@pytest.mark.parametrize(
    "model_id",
    [
        "claude-fable-5",
        "claude-fable-5-1",
        "claude-fable-5-2",
        "claude-opus-5-5",
        "claude-sonnet-5-5",
        "claude-opus-5-6",
        "claude-sonnet-5-6",
        "claude-haiku-5-5",
    ],
)
def test_local_claude_models_resolve_without_remote_cost_map(model_id):
    """Every Claude model eval_no_tools registers locally routes to Anthropic
    and carries the configured list prices, whether the entry came from the
    remote cost map or from the local registration."""
    from litellm import get_llm_provider

    display_id = next(
        name for name, configured in MODELS.items() if configured == model_id
    )
    prices = PRICE_OVERRIDES_PER_1M[display_id]
    assert model_id in litellm.model_cost
    _, provider, _, _ = get_llm_provider(model_id)
    assert provider == "anthropic"
    entry = litellm.model_cost[model_id]
    assert entry["input_cost_per_token"] == pytest.approx(prices["input"] / 1_000_000)
    assert entry["output_cost_per_token"] == pytest.approx(prices["output"] / 1_000_000)
    assert entry["cache_read_input_token_cost"] == pytest.approx(
        prices["cache_read"] / 1_000_000
    )
    assert entry["cache_creation_input_token_cost"] == pytest.approx(
        prices["cache_write"] / 1_000_000
    )


@pytest.mark.parametrize("model_id", sorted(GPT_56_MODELS))
def test_gpt_56_provider_resolves_without_remote_cost_map(model_id):
    from litellm import get_llm_provider

    assert model_id in litellm.model_cost
    _, provider, _, _ = get_llm_provider(model_id)
    assert provider == "openai"
    entry = litellm.model_cost[model_id]
    assert entry["supports_reasoning"] is True
    # Assert the cost map's internal shape, not its absolute rates: OpenAI cut
    # Terra/Luna prices 2026-07-30, so litellm's current map no longer matches
    # PRICE_OVERRIDES_PER_1M — which intentionally keeps the rates the recorded
    # July runs were billed at, so historical costUsd reconstructions stay
    # byte-stable. The multipliers (10% cache read, 1.25x cache write, 2x/1.5x
    # long-context) are OpenAI's published structure and survive repricing.
    input_rate = entry["input_cost_per_token"]
    output_rate = entry["output_cost_per_token"]
    assert input_rate > 0 and output_rate > 0
    assert entry["cache_read_input_token_cost"] == pytest.approx(input_rate * 0.1)
    assert entry["cache_creation_input_token_cost"] == pytest.approx(input_rate * 1.25)
    assert entry["input_cost_per_token_above_272k_tokens"] == pytest.approx(
        input_rate * 2
    )
    assert entry["output_cost_per_token_above_272k_tokens"] == pytest.approx(
        output_rate * 1.5
    )

    cached_input_cost, _ = litellm.cost_per_token(
        model=model_id, cache_read_input_tokens=1_000_000
    )
    cache_write_cost, _ = litellm.cost_per_token(
        model=model_id, cache_creation_input_tokens=1_000_000
    )
    # Same map-internal comparison as above: cost_per_token must price cache
    # traffic off the entry's own rates, whatever OpenAI's current list is.
    assert cached_input_cost == pytest.approx(input_rate * 0.1 * 1_000_000)
    assert cache_write_cost == pytest.approx(input_rate * 1.25 * 1_000_000)


@pytest.mark.parametrize(
    ("input_tokens", "output_tokens", "details", "expected"),
    [
        (100_000, 0, {"cache_write_tokens": 100_000}, 0.625),
        (100_000, 0, {"cached_tokens": 100_000}, 0.05),
        (300_000, 10_000, {"cache_write_tokens": 300_000}, 4.2),
    ],
)
def test_gpt_56_responses_usage_reconstructs_cache_and_long_context_cost(
    input_tokens, output_tokens, details, expected
):
    from policybench.eval_no_tools import _extract_usage_metadata

    response = SimpleNamespace(
        usage=SimpleNamespace(
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            total_tokens=input_tokens + output_tokens,
            input_tokens_details=details,
            output_tokens_details={},
            cost=0.01,
        )
    )

    usage = _extract_usage_metadata(
        response, "gpt-5.6-sol", [{"role": "user", "content": "x"}], ""
    )

    assert usage["reconstructed_cost_usd"] == pytest.approx(expected)
    assert usage["total_cost_usd"] == pytest.approx(expected)
    assert usage["provider_reported_cost_usd"] == pytest.approx(0.01)
    assert usage["cache_write_prompt_tokens"] == details.get("cache_write_tokens")
    assert usage["cost_is_estimated"] is False


def test_combined_cost_is_estimated_when_any_call_uses_map():
    assert (
        _combined_cost_is_estimated(
            [
                {"total_cost_usd": 0.1, "cost_is_estimated": False},
                {"total_cost_usd": 0.2, "cost_is_estimated": True},
            ]
        )
        is True
    )


@patch("policybench.eval_no_tools.litellm.cost_per_token")
def test_price_override_is_canonical_and_resolves_display_alias(mock_cost_per_token):
    """PolicyBench prices beat provider/map prices, including display-name keys."""
    from policybench.eval_no_tools import _extract_usage_metadata

    response = SimpleNamespace(
        usage=SimpleNamespace(
            prompt_tokens=100,
            completion_tokens=10,
            total_tokens=110,
            cost=99.0,
        )
    )

    usage = _extract_usage_metadata(
        response,
        "deepseek/deepseek-v4-pro",
        [{"role": "user", "content": "x"}],
        "answer",
    )
    expected = (100 * 0.435 + 10 * 0.87) / 1_000_000

    assert usage["provider_reported_cost_usd"] == 99.0
    assert usage["reconstructed_cost_usd"] == pytest.approx(expected)
    assert usage["total_cost_usd"] == pytest.approx(expected)
    assert usage["cost_is_estimated"] is False
    mock_cost_per_token.assert_not_called()


def test_deepseek_models_are_public_defaults():
    """DeepSeek V4 and V4.1 models are public default models in MODELS. V4.1
    Flash runs on the native API under DeepSeek's current name for it,
    deepseek-flash, not under the retired deepseek-v4-flash name."""
    assert MODELS["deepseek-v4-pro"] == "deepseek/deepseek-v4-pro"
    assert MODELS["deepseek-v4-flash"] == "deepseek/deepseek-v4-flash"
    assert MODELS["deepseek-v4.1-flash"] == "deepseek/deepseek-flash"


def test_deepseek_v4_1_flash_is_priced_at_the_peak_list_rate():
    """V4.1 Flash is priced at the peak list rate: $0.30 cache-miss input,
    $0.006 cache-hit input and $1.20 output per 1M (pricing page, read
    2026-09-28); off-peak rates are half and are not used."""
    assert PRICE_OVERRIDES_PER_1M["deepseek-v4.1-flash"] == {
        "input": 0.30,
        "output": 1.20,
        "cache_read": 0.006,
    }


@pytest.mark.parametrize(
    ("completion_tokens", "cached_prompt_tokens", "expected"),
    [
        (0, 0, 0.30),
        (1_000_000, 0, 1.50),
        (0, 1_000_000, 0.006),
        (1_000_000, 250_000, 0.75 * 0.30 + 0.25 * 0.006 + 1.20),
    ],
)
@patch("policybench.eval_no_tools.litellm.cost_per_token")
def test_deepseek_v4_1_flash_override_reconstructs_token_costs(
    mock_cost_per_token, completion_tokens, cached_prompt_tokens, expected
):
    """Cache hits bill at the hit rate, misses at the input rate, and the
    litellm map (whose deepseek-flash entry carries off-peak windows) is
    never consulted."""
    reconstructed = _reconstruct_token_cost(
        model_name="deepseek-v4.1-flash",
        model_id="deepseek/deepseek-flash",
        prompt_tokens=1_000_000,
        completion_tokens=completion_tokens,
        cached_prompt_tokens=cached_prompt_tokens,
    )

    assert reconstructed.usd == pytest.approx(expected)
    assert reconstructed.is_estimated is False
    mock_cost_per_token.assert_not_called()


def test_grok_4_7_is_a_public_default():
    """Grok 4.7 is a default model priced at $2 / $6 per 1M with $0.50 cached
    input (docs.x.ai model page and the live language-models record, read
    2026-09-28)."""
    assert MODELS["grok-4.7"] == "xai/grok-4.7"
    assert PRICE_OVERRIDES_PER_1M["grok-4.7"] == {
        "input": 2.0,
        "output": 6.0,
        "cache_read": 0.50,
    }


@patch("policybench.eval_no_tools.litellm.cost_per_token")
def test_grok_4_7_override_reproduces_xais_reported_charge(mock_cost_per_token):
    """Differential check against the provider's own bill. The 2026-09-28
    reasoning probe (results/local/adds202609/grok47/) used 1,276 prompt
    tokens, 1,152 of them cached, and 1 answer plus 8,187 reasoning tokens,
    which litellm folds into completion_tokens for xAI. xAI reported
    cost_in_usd_ticks 499,520,000 at 10^10 ticks per USD."""
    from policybench.eval_no_tools import _extract_usage_metadata

    response = SimpleNamespace(
        usage=SimpleNamespace(
            prompt_tokens=1_276,
            completion_tokens=8_188,
            total_tokens=9_464,
            prompt_tokens_details=SimpleNamespace(cached_tokens=1_152),
            completion_tokens_details=SimpleNamespace(reasoning_tokens=8_187),
        )
    )

    usage = _extract_usage_metadata(
        response, "xai/grok-4.7", [{"role": "user", "content": "x"}], "Unknown"
    )

    assert usage["total_cost_usd"] == pytest.approx(499_520_000 / 10**10)
    assert usage["cost_is_estimated"] is False
    mock_cost_per_token.assert_not_called()


def test_claude_fable_5_is_a_public_default():
    """Claude Fable 5 is a default model with a priced fallback (litellm's cost
    map may lag brand-new Anthropic models)."""
    from policybench.config import PRICE_OVERRIDES_PER_1M

    assert MODELS["claude-fable-5"] == "claude-fable-5"
    assert PRICE_OVERRIDES_PER_1M["claude-fable-5"] == {
        "input": 10.0,
        "output": 50.0,
        "cache_read": 1.0,
        "cache_write": 12.5,
    }


@pytest.mark.parametrize(
    ("cached_prompt_tokens", "cache_write_prompt_tokens", "expected"),
    [
        (1_000_000, 0, 0.25),
        (0, 1_000_000, 12.5),
    ],
)
def test_claude_fable_5_1_override_reconstructs_cache_costs(
    cached_prompt_tokens,
    cache_write_prompt_tokens,
    expected,
):
    reconstructed = _reconstruct_token_cost(
        model_name="claude-fable-5.1",
        model_id="claude-fable-5-1",
        prompt_tokens=1_000_000,
        completion_tokens=0,
        cached_prompt_tokens=cached_prompt_tokens,
        cache_write_prompt_tokens=cache_write_prompt_tokens,
    )

    assert reconstructed.usd == pytest.approx(expected)
    assert reconstructed.is_estimated is False


@pytest.mark.parametrize(
    ("prompt_tokens", "completion_tokens", "cached", "cache_write", "expected"),
    [
        (1_000_000, 0, 0, 0, 8.0),
        (0, 1_000_000, 0, 0, 40.0),
        (1_000_000, 0, 1_000_000, 0, 0.20),
        (1_000_000, 0, 0, 1_000_000, 10.0),
    ],
)
def test_claude_fable_5_2_override_reconstructs_token_costs(
    prompt_tokens,
    completion_tokens,
    cached,
    cache_write,
    expected,
):
    """Claude Fable 5.2 is priced at $8 / $40 per 1M input/output tokens, $0.20
    cache reads and $10 five-minute cache writes
    (platform.claude.com/docs/en/models/fable-5-2/overview, read 2026-11-09)."""
    assert PRICE_OVERRIDES_PER_1M["claude-fable-5.2"] == {
        "input": 8.0,
        "output": 40.0,
        "cache_read": 0.20,
        "cache_write": 10.0,
    }
    reconstructed = _reconstruct_token_cost(
        model_name="claude-fable-5.2",
        model_id="claude-fable-5-2",
        prompt_tokens=prompt_tokens,
        completion_tokens=completion_tokens,
        cached_prompt_tokens=cached,
        cache_write_prompt_tokens=cache_write,
    )

    assert reconstructed.usd == pytest.approx(expected)
    assert reconstructed.is_estimated is False


def test_override_without_cache_rates_keeps_inclusive_prompt_pricing():
    reconstructed = _reconstruct_token_cost(
        model_name="deepseek-v4-pro",
        model_id="deepseek/deepseek-v4-pro",
        prompt_tokens=1_000_000,
        completion_tokens=0,
        cached_prompt_tokens=1_000_000,
    )

    assert reconstructed.usd == pytest.approx(0.435)
    assert reconstructed.is_estimated is False


def test_claude_fable_5_provider_resolves_without_remote_cost_map():
    """litellm routes unprefixed models via its model-cost map, whose remote
    refresh can time out mid-run and whose bundled backup lags brand-new
    models. Importing the eval module must register Fable 5 locally so
    provider routing and pricing never depend on the remote fetch."""
    import litellm
    from litellm import get_llm_provider

    assert "claude-fable-5" in litellm.model_cost
    _, provider, _, _ = get_llm_provider("claude-fable-5")
    assert provider == "anthropic"
    entry = litellm.model_cost["claude-fable-5"]
    assert entry["input_cost_per_token"] == 10e-6
    assert entry["output_cost_per_token"] == 50e-6


def test_request_wall_timeout_exceeds_provider_timeout():
    """Local wall timeouts should give providers a small grace period."""
    assert _request_wall_timeout_seconds({"timeout": 20}) == 50
    assert _request_wall_timeout_seconds({"timeout": 120}) == 180


def test_completion_budget_scales_with_output_count():
    """Large households can expand to many person-level outputs."""
    variables = [f"output_{index}" for index in range(32)]

    assert (
        _completion_controls("gpt-5.4", variables=["income_tax"])[
            "max_completion_tokens"
        ]
        == 4096
    )
    assert (
        _completion_controls(
            "gpt-5.4",
            variables=["income_tax"],
            include_explanations=False,
        )["max_completion_tokens"]
        == 256
    )
    assert (
        _completion_controls("gpt-5.4", variables=variables)["max_completion_tokens"]
        > 256
    )
    assert (
        _completion_controls("xai/grok-4-1-fast-non-reasoning", variables=variables)[
            "max_tokens"
        ]
        > 256
    )
    assert (
        _completion_controls("claude-opus-4-7", variables=["income_tax"])[
            "max_completion_tokens"
        ]
        == 4096
    )
    # gpt-5.5 reasons by default when unconfigured; reasoning bills against
    # the completion budget, so it gets thinking-class headroom (the pinned-low
    # era budgets left small chunks at ~2k tokens, which medium-effort
    # reasoning exhausted before emitting any answer).
    assert (
        _completion_controls("gpt-5.5", variables=["income_tax"])[
            "max_completion_tokens"
        ]
        == 16384
    )
    # Gemini gets a higher cap so verbose large-household answers do not truncate;
    # other models stay at the 4096 ceiling above.
    assert (
        _completion_controls("gemini/gemini-3.5-flash", variables=variables)[
            "max_completion_tokens"
        ]
        == 16384
    )


def test_claude_explanation_runs_use_single_output_chunks():
    """Claude providers can omit outputs in larger chunks, so keep them small."""
    assert _required_explanation_chunk_size("claude-sonnet-4-6", True) == 1
    assert _required_explanation_chunk_size("claude-opus-4-7", True) == 1
    assert _required_explanation_chunk_size("gpt-5.5", True) == 3
    assert _required_explanation_chunk_size("claude-sonnet-4-6", False) is None


def test_thinking_default_claude_models_get_headroom():
    """Fable 5 always thinks and Sonnet 5 thinks by default when the request
    omits the thinking param (ours do). Thinking tokens share the completion
    budget, so both need the higher ceiling and a longer request timeout than
    other Claude models."""
    for model_id in ("claude-fable-5", "claude-sonnet-5"):
        assert (
            _completion_controls(model_id, variables=["income_tax"])[
                "max_completion_tokens"
            ]
            == 16384
        )
        assert _required_explanation_chunk_size(model_id, True) == 1
        assert _request_timeout_seconds(model_id) == 300
    # Other Claude models keep their existing budget and timeout.
    assert _request_timeout_seconds("claude-opus-4-8") == 120
    assert (
        _completion_controls("claude-opus-4-8", variables=["income_tax"])[
            "max_completion_tokens"
        ]
        == 4096
    )


def test_claude_sonnet_5_is_a_public_default():
    """Sonnet 5 is a default model with a priced fallback; litellm's bundled
    map already carries it at the standard $3/$15 rate."""
    from policybench.config import PRICE_OVERRIDES_PER_1M

    assert MODELS["claude-sonnet-5"] == "claude-sonnet-5"
    assert PRICE_OVERRIDES_PER_1M["claude-sonnet-5"] == {
        "input": 3.0,
        "output": 15.0,
    }


def test_claude_sonnet_5_5_is_a_public_default():
    """Sonnet 5.5 is a default model priced at the standard $2 / $10 rate with
    $2.50 five-minute cache writes (pricing page, read 2026-09-28) and $0.10
    cache reads, 0.05x base input (the same page's footnote 2, read
    2026-10-08)."""
    assert MODELS["claude-sonnet-5.5"] == "claude-sonnet-5-5"
    assert PRICE_OVERRIDES_PER_1M["claude-sonnet-5.5"] == {
        "input": 2.0,
        "output": 10.0,
        "cache_read": 0.10,
        "cache_write": 2.50,
    }


@pytest.mark.parametrize(
    (
        "completion_tokens",
        "cached_prompt_tokens",
        "cache_write_prompt_tokens",
        "expected",
    ),
    [
        (0, 0, 0, 2.0),
        (1_000_000, 0, 0, 12.0),
        (0, 1_000_000, 0, 0.10),
        (0, 0, 1_000_000, 2.50),
    ],
)
def test_claude_sonnet_5_5_override_reconstructs_token_costs(
    completion_tokens,
    cached_prompt_tokens,
    cache_write_prompt_tokens,
    expected,
):
    reconstructed = _reconstruct_token_cost(
        model_name="claude-sonnet-5.5",
        model_id="claude-sonnet-5-5",
        prompt_tokens=1_000_000,
        completion_tokens=completion_tokens,
        cached_prompt_tokens=cached_prompt_tokens,
        cache_write_prompt_tokens=cache_write_prompt_tokens,
    )

    assert reconstructed.usd == pytest.approx(expected)
    assert reconstructed.is_estimated is False


@pytest.mark.parametrize(
    ("model", "prompt", "completion", "read", "write", "expected"),
    [
        ("claude-opus-5.6", 1_000_000, 0, 0, 0, 4.0),
        ("claude-opus-5.6", 0, 1_000_000, 0, 0, 20.0),
        ("claude-opus-5.6", 1_000_000, 0, 1_000_000, 0, 0.20),
        ("claude-opus-5.6", 1_000_000, 0, 0, 1_000_000, 5.0),
        ("claude-sonnet-5.6", 1_000_000, 0, 0, 0, 2.0),
        ("claude-sonnet-5.6", 0, 1_000_000, 0, 0, 10.0),
        ("claude-sonnet-5.6", 1_000_000, 0, 1_000_000, 0, 0.10),
        ("claude-sonnet-5.6", 1_000_000, 0, 0, 1_000_000, 2.50),
    ],
)
def test_claude_5_6_override_reconstructs_token_costs(
    model, prompt, completion, read, write, expected
):
    reconstructed = _reconstruct_token_cost(
        model_name=model,
        model_id=MODELS[model],
        prompt_tokens=prompt,
        completion_tokens=completion,
        cached_prompt_tokens=read,
        cache_write_prompt_tokens=write,
    )
    assert reconstructed.usd == pytest.approx(expected)
    assert reconstructed.is_estimated is False


def test_claude_haiku_5_5_is_a_public_default():
    """Haiku 5.5 is a default model priced at $0.10 / $0.50 per 1M with $0.01
    cache reads and $0.125 five-minute cache writes, the rates the pricing
    page gives for prompts up to 100,000 tokens (read 2026-10-08); every
    PolicyBench prompt is far below that line."""
    assert MODELS["claude-haiku-5.5"] == "claude-haiku-5-5"
    assert PRICE_OVERRIDES_PER_1M["claude-haiku-5.5"] == {
        "input": 0.10,
        "output": 0.50,
        "cache_read": 0.01,
        "cache_write": 0.125,
    }


@pytest.mark.parametrize(
    (
        "completion_tokens",
        "cached_prompt_tokens",
        "cache_write_prompt_tokens",
        "expected",
    ),
    [
        (0, 0, 0, 0.10),
        (1_000_000, 0, 0, 0.60),
        (0, 1_000_000, 0, 0.01),
        (0, 0, 1_000_000, 0.125),
    ],
)
def test_claude_haiku_5_5_override_reconstructs_token_costs(
    completion_tokens,
    cached_prompt_tokens,
    cache_write_prompt_tokens,
    expected,
):
    reconstructed = _reconstruct_token_cost(
        model_name="claude-haiku-5.5",
        model_id="claude-haiku-5-5",
        prompt_tokens=1_000_000,
        completion_tokens=completion_tokens,
        cached_prompt_tokens=cached_prompt_tokens,
        cache_write_prompt_tokens=cache_write_prompt_tokens,
    )

    assert reconstructed.usd == pytest.approx(expected)
    assert reconstructed.is_estimated is False


def test_local_claude_registration_works_without_the_remote_cost_map():
    """With litellm's remote cost map off (LITELLM_LOCAL_MODEL_COST_MAP), its
    bundled backup lacks the newest Claude ids, and importing eval_no_tools
    must register each at the configured override prices. The parametrized
    test above reads the already-loaded map, which the remote fetch can fill,
    so it cannot fail when a local entry is missing; this one runs a fresh
    interpreter where only the local registration can supply the entry."""
    import subprocess
    import sys

    code = """
import json, os
os.environ["LITELLM_LOCAL_MODEL_COST_MAP"] = "True"
import litellm
from policybench.config import MODELS, PRICE_OVERRIDES_PER_1M
newest = (
    "claude-haiku-5-5", "claude-sonnet-5-5", "claude-opus-5-6", "claude-sonnet-5-6",
)
bundled = [m for m in newest if m in litellm.model_cost]
import policybench.eval_no_tools as harness
out = {"bundled_already": bundled, "models": {}}
for display in harness._LOCAL_CLAUDE_MODELS:
    entry = litellm.model_cost.get(MODELS[display])
    prices = PRICE_OVERRIDES_PER_1M[display]
    out["models"][display] = entry is not None and all(
        abs(entry[key] - prices[name] / 1e6) < 1e-15
        for key, name in (
            ("input_cost_per_token", "input"),
            ("output_cost_per_token", "output"),
            ("cache_read_input_token_cost", "cache_read"),
            ("cache_creation_input_token_cost", "cache_write"),
        )
    ) and entry["litellm_provider"] == "anthropic"
print("RESULT " + json.dumps(out))
"""
    result = subprocess.run(
        [sys.executable, "-c", code], capture_output=True, text=True, timeout=300
    )
    assert result.returncode == 0, result.stderr[-2000:]
    line = next(row for row in result.stdout.splitlines() if row.startswith("RESULT "))
    out = json.loads(line.removeprefix("RESULT "))
    # The premise: the bundled backup does not carry these ids, so the entries
    # checked below can only come from the local registration.
    assert out["bundled_already"] == []
    assert {
        "claude-haiku-5.5",
        "claude-sonnet-5.5",
        "claude-opus-5.6",
        "claude-sonnet-5.6",
    } <= out["models"].keys()
    assert all(out["models"].values()), out["models"]


def test_muse_spark_1_3_routes_through_openrouter_at_metas_standard_rate():
    """Muse Spark 1.3 runs through OpenRouter, whose one endpoint for the id
    is Meta's own, at Meta's standard-mode rate: $1.25 / $4.25 per 1M
    input/output tokens and $0.15 cached input, at every prompt length. The
    contributor-mode listing is a different endpoint and is not the board's."""
    assert MODELS["muse-spark-1.3"] == "openrouter/meta/muse-spark-1.3"
    assert PRICE_OVERRIDES_PER_1M["muse-spark-1.3"] == {
        "input": 1.25,
        "output": 4.25,
        "cache_read": 0.15,
    }


@pytest.mark.parametrize(
    ("prompt_tokens", "completion_tokens", "cached_prompt_tokens", "expected"),
    [
        (1_000_000, 0, 0, 1.25),
        (0, 1_000_000, 0, 4.25),
        (1_000_000, 1_000_000, 0, 5.50),
        (1_000_000, 0, 1_000_000, 0.15),
        (1_000_000, 0, 250_000, 0.975),
        # The smoke's largest household: 2,080 prompt and 6,966 completion
        # tokens, which Meta billed at $0.0322.
        (2_080, 6_966, 0, 0.0322055),
    ],
)
def test_muse_spark_1_3_override_reconstructs_token_costs(
    prompt_tokens, completion_tokens, cached_prompt_tokens, expected
):
    reconstructed = _reconstruct_token_cost(
        model_name="muse-spark-1.3",
        model_id="openrouter/meta/muse-spark-1.3",
        prompt_tokens=prompt_tokens,
        completion_tokens=completion_tokens,
        cached_prompt_tokens=cached_prompt_tokens,
    )

    assert reconstructed.usd == pytest.approx(expected)
    assert reconstructed.is_estimated is False


def test_muse_wonder_routes_through_openrouter_at_metas_list_price():
    """Muse Wonder runs through OpenRouter, whose one endpoint for the id is
    Meta's own, at Meta's list price: $4 / $20 per 1M input/output tokens
    and $0.20 cached input, at every prompt length."""
    assert MODELS["muse-wonder"] == "openrouter/meta/muse-wonder"
    assert PRICE_OVERRIDES_PER_1M["muse-wonder"] == {
        "input": 4.0,
        "output": 20.0,
        "cache_read": 0.20,
    }


@pytest.mark.parametrize(
    ("prompt_tokens", "completion_tokens", "cached_prompt_tokens", "expected"),
    [
        (1_000_000, 0, 0, 4.0),
        (0, 1_000_000, 0, 20.0),
        (1_000_000, 1_000_000, 0, 24.0),
        (1_000_000, 0, 1_000_000, 0.20),
        (1_000_000, 0, 250_000, 3.05),
    ],
)
def test_muse_wonder_override_reconstructs_token_costs(
    prompt_tokens, completion_tokens, cached_prompt_tokens, expected
):
    reconstructed = _reconstruct_token_cost(
        model_name="muse-wonder",
        model_id="openrouter/meta/muse-wonder",
        prompt_tokens=prompt_tokens,
        completion_tokens=completion_tokens,
        cached_prompt_tokens=cached_prompt_tokens,
    )

    assert reconstructed.usd == pytest.approx(expected)
    assert reconstructed.is_estimated is False


def test_ergo_routes_through_openrouter_to_amazon_bedrock_us_at_amazons_us_rate():
    """Amazon Ergo-1.0 runs through OpenRouter, routed to its
    amazon-bedrock/us endpoint alone, at the rate Amazon's pricing page and
    Bedrock model card list for the US cross-Region profile: $1.10 / $3.30
    per 1M input/output tokens, $0.033 cached input and $1.375 cache
    writes."""
    from policybench.model_cards import card_for

    assert MODELS["ergo-1.0"] == "openrouter/amazon/ergo-1.0"
    assert PRICE_OVERRIDES_PER_1M["ergo-1.0"] == {
        "input": 1.10,
        "output": 3.30,
        "cache_read": 0.033,
        "cache_write": 1.375,
    }
    assert card_for("openrouter/amazon/ergo-1.0").openrouter_provider == (
        "amazon-bedrock/us"
    )


@pytest.mark.parametrize(
    (
        "prompt_tokens",
        "completion_tokens",
        "cached_prompt_tokens",
        "cache_write_prompt_tokens",
        "expected",
    ),
    [
        (1_000_000, 0, 0, 0, 1.10),
        (0, 1_000_000, 0, 0, 3.30),
        (1_000_000, 1_000_000, 0, 0, 4.40),
        (1_000_000, 0, 1_000_000, 0, 0.033),
        (1_000_000, 0, 250_000, 0, 0.83325),
        # 500,000 uncached at $1.10, 250,000 cached at $0.033, 250,000
        # written to the cache at $1.375 and 1M output at $3.30. With the
        # writes at the input rate the whole cost would be $4.13325.
        (1_000_000, 1_000_000, 250_000, 250_000, 4.202),
    ],
)
def test_ergo_override_reconstructs_token_costs(
    prompt_tokens,
    completion_tokens,
    cached_prompt_tokens,
    cache_write_prompt_tokens,
    expected,
):
    reconstructed = _reconstruct_token_cost(
        model_name="ergo-1.0",
        model_id="openrouter/amazon/ergo-1.0",
        prompt_tokens=prompt_tokens,
        completion_tokens=completion_tokens,
        cached_prompt_tokens=cached_prompt_tokens,
        cache_write_prompt_tokens=cache_write_prompt_tokens,
    )

    assert reconstructed.usd == pytest.approx(expected)
    assert reconstructed.is_estimated is False


def test_gemini_4_argon_runs_first_party_at_googles_dated_rate():
    """Gemini 4 Argon runs on the first-party Gemini API, like the other
    Gemini rows, at the rate Google's pricing page lists through 2026-11-30:
    $2 / $10 per 1M input/output tokens and $0.10 cached input, at every
    prompt length (the page doubles all three from 2026-12-01)."""
    assert MODELS["gemini-4-argon"] == "gemini/gemini-4-argon"
    assert PRICE_OVERRIDES_PER_1M["gemini-4-argon"] == {
        "input": 2.0,
        "output": 10.0,
        "cache_read": 0.10,
    }


@pytest.mark.parametrize(
    ("prompt_tokens", "completion_tokens", "cached_prompt_tokens", "expected"),
    [
        (1_000_000, 0, 0, 2.0),
        (0, 1_000_000, 0, 10.0),
        (1_000_000, 1_000_000, 0, 12.0),
        (1_000_000, 0, 1_000_000, 0.10),
        (1_000_000, 0, 250_000, 1.525),
        # The gauntlet's whole-scenario probe used 2,619 completion tokens
        # (reasoning included); the same request's prompt is 2,762 tokens in
        # the harness probe. That is the card's $0.032.
        (2_762, 2_619, 0, 0.031714),
    ],
)
def test_gemini_4_argon_override_reconstructs_token_costs(
    prompt_tokens, completion_tokens, cached_prompt_tokens, expected
):
    reconstructed = _reconstruct_token_cost(
        model_name="gemini-4-argon",
        model_id="gemini/gemini-4-argon",
        prompt_tokens=prompt_tokens,
        completion_tokens=completion_tokens,
        cached_prompt_tokens=cached_prompt_tokens,
    )

    assert reconstructed.usd == pytest.approx(expected)
    assert reconstructed.is_estimated is False


@given(
    prompt_tokens=st.integers(min_value=0, max_value=1_048_576),
    completion_tokens=st.integers(min_value=0, max_value=131_072),
    cached_share=st.floats(min_value=0.0, max_value=1.0),
)
def test_gemini_4_argon_cost_is_linear_in_tokens_and_bounded_by_the_cache_rates(
    prompt_tokens, completion_tokens, cached_share
):
    """Invariants of the override's reconstruction: the cost is the sum of
    uncached input at $2, cached input at $0.10 and output at $10 per 1M; it
    is never negative; and it lies between the all-cached and the uncached
    cost of the same call."""
    cached = int(prompt_tokens * cached_share)

    def cost(cached_prompt_tokens):
        return _reconstruct_token_cost(
            model_name="gemini-4-argon",
            model_id="gemini/gemini-4-argon",
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            cached_prompt_tokens=cached_prompt_tokens,
        ).usd

    expected = (
        (prompt_tokens - cached) * 2.0 + cached * 0.10 + completion_tokens * 10.0
    ) / 1_000_000
    assert cost(cached) == pytest.approx(expected, abs=1e-12)
    assert cost(cached) >= 0
    assert cost(prompt_tokens) - 1e-12 <= cost(cached) <= cost(0) + 1e-12


def test_gemini_4_carbon_runs_first_party_at_googles_dated_rate():
    """Gemini 4 Carbon runs on the first-party Gemini API, like the other
    Gemini rows, at the rate Google's pricing page lists through 2026-11-30:
    $2 / $10 per 1M input/output tokens and $0.10 cached input, at every
    prompt length (the page doubles all three from 2026-12-01). The override
    holds that one rate and the reconstruction takes no date, so the entry
    prices a request at these rates whenever it is made."""
    assert MODELS["gemini-4-carbon"] == "gemini/gemini-4-carbon"
    assert PRICE_OVERRIDES_PER_1M["gemini-4-carbon"] == {
        "input": 2.0,
        "output": 10.0,
        "cache_read": 0.10,
    }


@pytest.mark.parametrize(
    ("prompt_tokens", "completion_tokens", "cached_prompt_tokens", "expected"),
    [
        (1_000_000, 0, 0, 2.0),
        (0, 1_000_000, 0, 10.0),
        (1_000_000, 1_000_000, 0, 12.0),
        (1_000_000, 0, 1_000_000, 0.10),
        (1_000_000, 0, 250_000, 1.525),
        # The card-free gauntlet's whole-scenario probe (json-full): 1,271
        # prompt and 7,257 completion tokens (6,056 of them reasoning), no
        # cached input, the counts the harness's usage extraction returned
        # for that call. The gauntlet priced it at $0.075112 from litellm's
        # map at the same rates; that is the card's $0.075.
        (1_271, 7_257, 0, 0.075112),
    ],
)
def test_gemini_4_carbon_override_reconstructs_token_costs(
    prompt_tokens, completion_tokens, cached_prompt_tokens, expected
):
    reconstructed = _reconstruct_token_cost(
        model_name="gemini-4-carbon",
        model_id="gemini/gemini-4-carbon",
        prompt_tokens=prompt_tokens,
        completion_tokens=completion_tokens,
        cached_prompt_tokens=cached_prompt_tokens,
    )

    assert reconstructed.usd == pytest.approx(expected)
    assert reconstructed.is_estimated is False


def test_gemini_4_hydrogen_runs_first_party_at_googles_list_rate():
    """Gemini 4 Hydrogen runs on the first-party Gemini API, like the other
    Gemini rows, at the paid-tier rate on Google's pricing page: $1.50 /
    $7.50 per 1M input/output tokens and $0.075 cached input, at every prompt
    length, with no dated change."""
    assert MODELS["gemini-4-hydrogen"] == "gemini/gemini-4-hydrogen"
    assert PRICE_OVERRIDES_PER_1M["gemini-4-hydrogen"] == {
        "input": 1.5,
        "output": 7.5,
        "cache_read": 0.075,
    }


@pytest.mark.parametrize(
    ("prompt_tokens", "completion_tokens", "cached_prompt_tokens", "expected"),
    [
        (1_000_000, 0, 0, 1.5),
        (0, 1_000_000, 0, 7.5),
        (1_000_000, 1_000_000, 0, 9.0),
        (1_000_000, 0, 1_000_000, 0.075),
        (1_000_000, 0, 250_000, 1.14375),
        # The card-free gauntlet's whole-scenario probe (tool-full): 2,762
        # prompt and 11,947 completion tokens, priced with no cached input.
        # The gauntlet's report gives no prompt count; 2,762 is the count
        # Google returned for the harness-path probe's forced call on
        # scenario 0, the same request (the same messages, answer tool and
        # 16,384-token budget), which reported no cached input. That is the
        # card's $0.094.
        (2_762, 11_947, 0, 0.0937455),
    ],
)
def test_gemini_4_hydrogen_override_reconstructs_token_costs(
    prompt_tokens, completion_tokens, cached_prompt_tokens, expected
):
    reconstructed = _reconstruct_token_cost(
        model_name="gemini-4-hydrogen",
        model_id="gemini/gemini-4-hydrogen",
        prompt_tokens=prompt_tokens,
        completion_tokens=completion_tokens,
        cached_prompt_tokens=cached_prompt_tokens,
    )

    assert reconstructed.usd == pytest.approx(expected)
    assert reconstructed.is_estimated is False


def test_gemini_helium_runs_first_party_at_googles_paid_rate():
    assert MODELS["gemini-helium"] == "gemini/gemini-helium"
    assert PRICE_OVERRIDES_PER_1M["gemini-helium"] == {
        "input": 1.5,
        "output": 7.5,
        "cache_read": 0.075,
    }


@pytest.mark.parametrize(
    ("prompt", "completion", "cached", "expected"),
    [
        (10_000, 0, 0, 0.015),
        (0, 2_000, 0, 0.015),
        (10_000, 0, 10_000, 0.00075),
        (10_000, 2_000, 5_000, 0.022875),
    ],
)
def test_gemini_helium_override_reconstructs_token_costs(
    prompt, completion, cached, expected
):
    reconstructed = _reconstruct_token_cost(
        model_name="gemini-helium",
        model_id="gemini/gemini-helium",
        prompt_tokens=prompt,
        completion_tokens=completion,
        cached_prompt_tokens=cached,
        cache_write_prompt_tokens=0,
    )
    assert reconstructed.usd == pytest.approx(expected)
    assert reconstructed.is_estimated is False


def test_gemini_4_neon_runs_first_party_at_googles_list_rate():
    """Gemini 4 Neon runs on the first-party Gemini API, like the other
    Gemini rows, at the paid-tier rate on Google's pricing page: $3 / $15 per
    1M input/output tokens (output includes thinking tokens) and $0.15
    cached input, at every prompt length, with no introductory rate and no
    dated change. The page lists no free tier for the model."""
    assert MODELS["gemini-4-neon"] == "gemini/gemini-4-neon"
    assert PRICE_OVERRIDES_PER_1M["gemini-4-neon"] == {
        "input": 3.0,
        "output": 15.0,
        "cache_read": 0.15,
    }


@pytest.mark.parametrize(
    ("prompt_tokens", "completion_tokens", "cached_prompt_tokens", "expected"),
    [
        (1_000_000, 0, 0, 3.0),
        (0, 1_000_000, 0, 15.0),
        (1_000_000, 1_000_000, 0, 18.0),
        (1_000_000, 0, 1_000_000, 0.15),
        (1_000_000, 0, 250_000, 2.2875),
    ],
)
def test_gemini_4_neon_override_reconstructs_token_costs(
    prompt_tokens, completion_tokens, cached_prompt_tokens, expected
):
    reconstructed = _reconstruct_token_cost(
        model_name="gemini-4-neon",
        model_id="gemini/gemini-4-neon",
        prompt_tokens=prompt_tokens,
        completion_tokens=completion_tokens,
        cached_prompt_tokens=cached_prompt_tokens,
    )

    assert reconstructed.usd == pytest.approx(expected)
    assert reconstructed.is_estimated is False


# Google's listed per-1M rates (input, cached input, output; Carbon's are the
# rates the page lists through 2026-11-30), written out here and not read from
# PRICE_OVERRIDES_PER_1M, so the property below checks the override against
# the page's figures.
GEMINI_LISTED_RATES_PER_1M = {
    "gemini-4-carbon": (2.0, 0.10, 10.0),
    "gemini-4-hydrogen": (1.5, 0.075, 7.5),
    "gemini-helium": (1.5, 0.075, 7.5),
    "gemini-4-neon": (3.0, 0.15, 15.0),
}


@given(
    model=st.sampled_from(sorted(GEMINI_LISTED_RATES_PER_1M)),
    prompt_tokens=st.integers(min_value=0, max_value=1_048_576),
    completion_tokens=st.integers(min_value=0, max_value=131_072),
    cached_share=st.floats(min_value=0.0, max_value=1.0),
)
def test_gemini_listed_rate_costs_are_linear_and_bounded_by_the_cache_rate(
    model, prompt_tokens, completion_tokens, cached_share
):
    """Invariants of each override's reconstruction: the cost is the sum of
    uncached input, cached input and output at Google's listed rates; it is
    never negative; and it lies between the all-cached and the uncached cost
    of the same call."""
    input_rate, cached_rate, output_rate = GEMINI_LISTED_RATES_PER_1M[model]
    cached = int(prompt_tokens * cached_share)

    def cost(cached_prompt_tokens):
        return _reconstruct_token_cost(
            model_name=model,
            model_id=MODELS[model],
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            cached_prompt_tokens=cached_prompt_tokens,
        ).usd

    expected = (
        (prompt_tokens - cached) * input_rate
        + cached * cached_rate
        + completion_tokens * output_rate
    ) / 1_000_000
    assert cost(cached) == pytest.approx(expected, abs=1e-12)
    assert cost(cached) >= 0
    assert cost(prompt_tokens) - 1e-12 <= cost(cached) <= cost(0) + 1e-12


@pytest.mark.parametrize(
    (
        "prompt_tokens",
        "completion_tokens",
        "cached_prompt_tokens",
        "cache_write_prompt_tokens",
        "expected",
    ),
    [
        # 200k prompt tokens stay below the 272k long-context line.
        (200_000, 0, 0, 0, 0.2),
        (0, 1_000_000, 0, 0, 5.0),
        (200_000, 0, 200_000, 0, 0.01),
        (200_000, 0, 0, 200_000, 0.25),
        # The card review's case: the smoke's first ledger entry recorded
        # 2,046 prompt tokens, 1,914 of them cached, and 1,959 completion
        # tokens. At a tenth for cache reads it came to $0.0101184.
        (2_046, 1_959, 1_914, 0, 0.0100227),
        # Above 272k prompt tokens input and cache double; output takes 1.5x.
        (300_000, 10_000, 300_000, 0, 0.105),
        (300_000, 0, 0, 300_000, 0.75),
    ],
)
def test_gpt_6_1_terra_override_reconstructs_token_costs(
    prompt_tokens,
    completion_tokens,
    cached_prompt_tokens,
    cache_write_prompt_tokens,
    expected,
):
    """GPT-6.1 Terra is priced at $1 / $5 per 1M input/output tokens, $0.05
    cached input (a twentieth, where the GPT-5.6 line reads at a tenth) and
    $1.25 cache writes (developers.openai.com/api/docs/models/gpt-6.1-terra,
    read 2026-10-26)."""
    assert PRICE_OVERRIDES_PER_1M["gpt-6.1-terra"] == {
        "input": 1.0,
        "output": 5.0,
        "cache_read": 0.05,
    }
    reconstructed = _reconstruct_token_cost(
        model_name="gpt-6.1-terra",
        model_id="gpt-6.1-terra",
        prompt_tokens=prompt_tokens,
        completion_tokens=completion_tokens,
        cached_prompt_tokens=cached_prompt_tokens,
        cache_write_prompt_tokens=cache_write_prompt_tokens,
    )

    assert reconstructed.usd == pytest.approx(expected)
    assert reconstructed.is_estimated is False


@pytest.mark.parametrize(
    (
        "model",
        "prompt_tokens",
        "completion_tokens",
        "cached_prompt_tokens",
        "cache_write_prompt_tokens",
        "expected",
    ),
    [
        # GPT-6.2 Astra: $8 / $40 per 1M, $0.40 cached input and $10 cache
        # writes (30-minute retention) up to 272k input tokens.
        ("gpt-6.2-astra", 200_000, 0, 0, 0, 1.6),
        ("gpt-6.2-astra", 0, 1_000_000, 0, 0, 40.0),
        ("gpt-6.2-astra", 200_000, 0, 200_000, 0, 0.08),
        ("gpt-6.2-astra", 200_000, 0, 0, 200_000, 2.0),
        # Above 272k input tokens, the whole request: $16 input, $0.80 cached
        # input, $20 cache writes and $60 output per 1M.
        ("gpt-6.2-astra", 300_000, 0, 0, 0, 4.8),
        ("gpt-6.2-astra", 300_000, 10_000, 300_000, 0, 0.84),
        ("gpt-6.2-astra", 300_000, 0, 0, 300_000, 6.0),
        # The onboarding smoke's two requests (2026-11-19): 2,236 prompt
        # tokens, 2,104 of them cached, and 848 completion tokens; then 2,710
        # prompt tokens, 2,578 of them cache writes, and 902 completion tokens.
        ("gpt-6.2-astra", 2_236, 848, 2_104, 0, 0.0358176),
        ("gpt-6.2-astra", 2_710, 902, 0, 2_578, 0.062916),
        # GPT-6.2 Sol: $2 / $10 per 1M, $0.10 cached input and $2.50 cache
        # writes (30-minute retention) up to 272k input tokens.
        ("gpt-6.2-sol", 200_000, 0, 0, 0, 0.4),
        ("gpt-6.2-sol", 0, 1_000_000, 0, 0, 10.0),
        ("gpt-6.2-sol", 200_000, 0, 200_000, 0, 0.02),
        ("gpt-6.2-sol", 200_000, 0, 0, 200_000, 0.5),
        # Above 272k input tokens: $4 input, $0.20 cached input, $5 cache
        # writes and $15 output.
        ("gpt-6.2-sol", 300_000, 0, 0, 0, 1.2),
        ("gpt-6.2-sol", 300_000, 10_000, 300_000, 0, 0.21),
        ("gpt-6.2-sol", 300_000, 0, 0, 300_000, 1.5),
        # The onboarding smoke's two requests, with Astra's prompt and cache
        # counts and 2,013 and 1,377 completion tokens.
        ("gpt-6.2-sol", 2_236, 2_013, 2_104, 0, 0.0206044),
        ("gpt-6.2-sol", 2_710, 1_377, 0, 2_578, 0.020479),
        # GPT-6.3 Astra has the same Standard rates as GPT-6.2 Astra
        # (https://developers.openai.com/api/docs/pricing, read 2026-12-11).
        ("gpt-6.3-astra", 200_000, 0, 0, 0, 1.6),
        ("gpt-6.3-astra", 0, 100_000, 0, 0, 4.0),
        ("gpt-6.3-astra", 200_000, 0, 200_000, 0, 0.08),
        ("gpt-6.3-astra", 200_000, 0, 0, 200_000, 2.0),
        ("gpt-6.3-astra", 300_000, 0, 0, 0, 4.8),
        ("gpt-6.3-astra", 300_000, 10_000, 300_000, 0, 0.84),
        ("gpt-6.3-astra", 300_000, 0, 0, 300_000, 6.0),
    ],
)
def test_gpt_6_2_and_6_3_overrides_reconstruct_token_costs(
    model,
    prompt_tokens,
    completion_tokens,
    cached_prompt_tokens,
    cache_write_prompt_tokens,
    expected,
):
    """GPT-6.2 Astra and GPT-6.2 Sol are priced at OpenAI's Standard-tier list
    rates, cache reads at a twentieth of input, and the long-context rates
    for a request above 272k input tokens (developers.openai.com/api/docs/
    models/gpt-6.2-astra and /gpt-6.2-sol, and /api/docs/pricing, read
    2026-11-17). The long-context cache-write cases take the pricing page's
    "Long context 30m write" rates, $20 and $5 per 1M (read 2026-11-20).
    GPT-6.3 Astra lists the same rates as GPT-6.2 Astra, including $20 per 1M
    for long-context 30-minute cache writes (developers.openai.com/api/docs/
    models/gpt-6.3-astra and /api/docs/pricing, read 2026-12-11)."""
    assert PRICE_OVERRIDES_PER_1M["gpt-6.2-astra"] == {
        "input": 8.0,
        "output": 40.0,
        "cache_read": 0.40,
    }
    assert PRICE_OVERRIDES_PER_1M["gpt-6.2-sol"] == {
        "input": 2.0,
        "output": 10.0,
        "cache_read": 0.10,
    }
    assert PRICE_OVERRIDES_PER_1M["gpt-6.3-astra"] == {
        "input": 8.0,
        "output": 40.0,
        "cache_read": 0.40,
    }
    reconstructed = _reconstruct_token_cost(
        model_name=model,
        model_id=model,
        prompt_tokens=prompt_tokens,
        completion_tokens=completion_tokens,
        cached_prompt_tokens=cached_prompt_tokens,
        cache_write_prompt_tokens=cache_write_prompt_tokens,
    )

    assert reconstructed.usd == pytest.approx(expected)
    assert reconstructed.is_estimated is False


@pytest.mark.parametrize("model_id", ["gpt-6.2-astra", "gpt-6.2-sol", "gpt-6.3-astra"])
def test_gpt_6_2_and_6_3_requests_force_the_answer_tool_and_set_no_reasoning(
    mini_scenario, model_id
):
    """The GPT-6.2 Astra and Sol cards, onboarded 2026-11-19, keep the GPT-6.1
    cards' treatment: the board's forced answer tool on the Responses API,
    which OpenAI says tool calling on these models requires and on which both
    models' gauntlet tool probes passed, 3/3 and 16/16, and the thinking
    class's 16,384-token starting budget and 300s timeout. The
    request carries no reasoning parameter, so each model runs at OpenAI's
    default effort, which OpenAI's pages do not state. It also leaves out
    temperature, top_p, logprobs and top_logprobs, which OpenAI's
    latest-model guide says to omit for these models. The GPT-6.3 Astra
    card, written 2026-12-11 before onboarding, sends the same request.
    The OpenAI model page and guides we checked for it state neither a
    default effort nor whether tool calling requires the Responses API, so
    its onboarding probes test this request."""
    from policybench.eval_no_tools import (
        ANSWER_FUNCTION_NAME,
        _answer_contract_for_model,
        _uses_responses_api,
    )

    assert MODELS[model_id] == GPT_RESPONSES_MODELS[model_id] == model_id
    assert _uses_responses_api(model_id)
    assert _answer_contract_for_model(model_id, env={}) == "tool"
    assert _thinking_configuration(model_id) == {"mode": "provider_default"}
    assert _request_timeout_seconds(model_id) == 300

    _, kwargs = _responses_request_kwargs(mini_scenario, ["income_tax"], model_id)

    assert kwargs["tool_choice"] == {
        "type": "function",
        "name": ANSWER_FUNCTION_NAME,
    }
    assert [tool["name"] for tool in kwargs["tools"]] == [ANSWER_FUNCTION_NAME]
    assert kwargs["max_output_tokens"] == 16_384
    assert kwargs["timeout"] == 300
    for omitted in (
        "reasoning",
        "reasoning_effort",
        "temperature",
        "top_p",
        "logprobs",
        "top_logprobs",
    ):
        assert omitted not in kwargs


# Each Responses-API GPT row's cache read and write rates per 1M tokens, as
# OpenAI lists them, written out here so the pricing tests do not derive their
# expectations from the helper they test (Terra card review r2). GPT-6.1,
# GPT-6.2 and GPT-6.3 Astra read at a twentieth of input, and earlier models
# at a tenth. Every row writes at 1.25x input. For GPT-6.3 Astra, see
# https://developers.openai.com/api/docs/pricing, read 2026-12-11.
LISTED_CACHE_RATES_PER_1M = {
    "gpt-6.3-astra": (0.40, 10.0),
    "gpt-6.2-astra": (0.40, 10.0),
    "gpt-6.2-sol": (0.10, 2.50),
    "gpt-6.1-terra": (0.05, 1.25),
    "gpt-6.1-sol": (0.10, 2.50),
    "gpt-6-sol": (0.20, 2.50),
    "gpt-6-luna": (0.01, 0.125),
    "gpt-6-astra": (1.0, 12.5),
    "gpt-5.6-sol": (0.5, 6.25),
    "gpt-5.6-terra": (0.25, 3.125),
    "gpt-5.6-luna": (0.1, 1.25),
}


def test_every_responses_model_has_a_listed_cache_rate():
    assert set(LISTED_CACHE_RATES_PER_1M) == set(GPT_RESPONSES_MODELS)


@pytest.mark.parametrize(
    ("model", "read", "write"),
    [(model, *rates) for model, rates in LISTED_CACHE_RATES_PER_1M.items()],
)
def test_responses_models_read_the_cache_at_their_listed_rate(model, read, write):
    """Each Responses-API GPT row prices its cache at the rate its override
    lists, or at the GPT-5.6 line's tenth and 1.25x when it lists none. The
    GPT-6.1, GPT-6.2 and GPT-6.3 rows read at a twentieth (the bug the Terra
    card review found: the reconstruction hard-coded a tenth)."""
    assert _gpt_responses_cache_rates(PRICE_OVERRIDES_PER_1M[model]) == (
        pytest.approx(read / 1_000_000),
        pytest.approx(write / 1_000_000),
    )
    # 200k prompt tokens, all read from (or written to) the cache: below the
    # 272k long-context line, so a fifth of the per-1M rate.
    for cached, cache_write, rate in ((200_000, 0, read), (0, 200_000, write)):
        reconstructed = _reconstruct_token_cost(
            model_name=model,
            model_id=GPT_RESPONSES_MODELS[model],
            prompt_tokens=200_000,
            completion_tokens=0,
            cached_prompt_tokens=cached,
            cache_write_prompt_tokens=cache_write,
        )
        assert reconstructed.usd == pytest.approx(rate / 5)


@pytest.mark.parametrize(
    "model",
    ["gpt-6.1-terra", "gpt-6.1-sol", "gpt-6.2-astra", "gpt-6.2-sol", "gpt-6.3-astra"],
)
def test_effective_litellm_map_entry_carries_the_cache_rates(model):
    """The litellm map entry in effect for the id (the local registration,
    or litellm's own entry, since the registration skips ids litellm already
    knows) carries the reconstruction's short-context cache read and write
    rates (``_gpt_responses_cache_rates``) and twice that read rate above
    272k prompt tokens."""
    entry = litellm.model_cost[GPT_RESPONSES_MODELS[model]]
    read, write = _gpt_responses_cache_rates(PRICE_OVERRIDES_PER_1M[model])
    assert entry["cache_read_input_token_cost"] == pytest.approx(read)
    assert entry["cache_read_input_token_cost_above_272k_tokens"] == pytest.approx(
        2 * read
    )
    assert entry["cache_creation_input_token_cost"] == pytest.approx(write)


@given(
    model=st.sampled_from(sorted(GPT_RESPONSES_MODELS)),
    prompt_tokens=st.integers(min_value=0, max_value=1_050_000),
    completion_tokens=st.integers(min_value=0, max_value=128_000),
    cached_share=st.floats(min_value=0.0, max_value=1.0),
    write_share=st.floats(min_value=0.0, max_value=1.0),
)
def test_responses_cost_is_the_sum_of_its_priced_token_classes(
    model, prompt_tokens, completion_tokens, cached_share, write_share
):
    """For every Responses-API GPT row and every usage: the cost is uncached
    input, cache reads, cache writes and output, each at its listed rate (all
    input classes doubled and output 1.5x above 272k prompt tokens); it is
    never negative; and caching the whole prompt never costs more than
    caching none of it, since every listed read rate is below input. For
    GPT-6.2 Astra and GPT-6.2 Sol the doubled cache-write rate, $20 and $5
    per 1M, is the listed one (OpenAI's pricing page, "Long context 30m
    write", read 2026-11-20)."""
    rates = PRICE_OVERRIDES_PER_1M[model]
    cached = int(prompt_tokens * cached_share)
    written = int((prompt_tokens - cached) * write_share)

    def cost(cached_prompt_tokens, cache_write_prompt_tokens):
        return _reconstruct_token_cost(
            model_name=model,
            model_id=GPT_RESPONSES_MODELS[model],
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            cached_prompt_tokens=cached_prompt_tokens,
            cache_write_prompt_tokens=cache_write_prompt_tokens,
        ).usd

    read, write = (r / 1_000_000 for r in LISTED_CACHE_RATES_PER_1M[model])
    long = prompt_tokens > 272_000
    scale_in, scale_out = (2, 1.5) if long else (1, 1)
    expected = (
        scale_in
        * (
            (prompt_tokens - cached - written) * rates["input"] / 1_000_000
            + cached * read
            + written * write
        )
        + scale_out * completion_tokens * rates["output"] / 1_000_000
    )
    assert cost(cached, written) == pytest.approx(expected, rel=1e-9, abs=1e-12)
    assert cost(cached, written) >= 0
    assert cost(prompt_tokens, 0) <= cost(0, 0) + 1e-12


def test_gemini_4_argon_request_forces_the_answer_tool_and_sets_no_reasoning(
    mini_scenario,
):
    """The Gemini API accepts a forced function call on Gemini 4 Argon, so
    its card selects the board's forced answer tool (the older Gemini rows
    answer as JSON by the family default). The request carries no reasoning
    parameter: the model reasons at Google's default. It takes the
    thinking-default class's 300s timeout and the Gemini family's
    16,384-token starting budget."""
    from policybench.eval_no_tools import (
        ANSWER_FUNCTION_NAME,
        _answer_contract_for_model,
        _chat_completion_request_kwargs,
    )

    model_id = "gemini/gemini-4-argon"
    assert _answer_contract_for_model(model_id, env={}) == "tool"
    assert _thinking_configuration(model_id) == {"mode": "provider_default"}
    assert _request_timeout_seconds(model_id) == 300

    _, kwargs = _chat_completion_request_kwargs(mini_scenario, ["income_tax"], model_id)

    assert kwargs["tool_choice"] == {
        "type": "function",
        "function": {"name": ANSWER_FUNCTION_NAME},
    }
    assert [tool["function"]["name"] for tool in kwargs["tools"]] == [
        ANSWER_FUNCTION_NAME
    ]
    assert kwargs["max_completion_tokens"] == 16_384
    assert kwargs["timeout"] == 300
    assert "response_format" not in kwargs
    for reasoning_key in ("reasoning", "reasoning_effort", "thinking"):
        assert reasoning_key not in kwargs


def test_gemini_4_carbon_request_asks_for_json_and_sets_no_reasoning(mini_scenario):
    """Gemini 4 Carbon's card selects the JSON contract: in the card-free
    gauntlet the API accepted the forced answer tool, but the model reasoned
    until the 16,384-token budget ran out (0 of 3 outputs parsed), and the
    JSON probes passed 3/3 and 16/16. So the request declares no tool and
    asks for a JSON object. It carries no reasoning parameter, so the model
    reasons at Google's default, medium per Google's thinking guide. It takes
    the card's 900s timeout and the Gemini family's 16,384-token starting
    budget."""
    from policybench.eval_no_tools import (
        _answer_contract_for_model,
        _chat_completion_request_kwargs,
    )

    model_id = "gemini/gemini-4-carbon"
    assert _answer_contract_for_model(model_id, env={}) == "json"
    assert _thinking_configuration(model_id) == {"mode": "provider_default"}
    assert _request_timeout_seconds(model_id) == 900

    messages, kwargs = _chat_completion_request_kwargs(
        mini_scenario, ["income_tax"], model_id
    )

    assert kwargs["response_format"] == {"type": "json_object"}
    assert "tools" not in kwargs
    assert "tool_choice" not in kwargs
    assert "JSON object" in messages[0]["content"]
    assert kwargs["max_completion_tokens"] == 16_384
    assert kwargs["timeout"] == 900
    for reasoning_key in ("reasoning", "reasoning_effort", "thinking"):
        assert reasoning_key not in kwargs


def test_gemini_4_hydrogen_request_forces_the_answer_tool_and_sets_no_reasoning(
    mini_scenario,
):
    """The Gemini API accepts a forced function call on Gemini 4 Hydrogen and
    the card-free gauntlet passed 3/3 and 16/16 on it, so its card selects
    the board's forced answer tool, as Gemini 4 Argon's does (the older
    Gemini rows answer as JSON by the family default). The request carries no
    reasoning parameter, so the model reasons at Google's default, high per
    Google's thinking guide. It takes the card's 600s timeout and the Gemini
    family's 16,384-token starting budget."""
    from policybench.eval_no_tools import (
        ANSWER_FUNCTION_NAME,
        _answer_contract_for_model,
        _chat_completion_request_kwargs,
    )

    model_id = "gemini/gemini-4-hydrogen"
    assert _answer_contract_for_model(model_id, env={}) == "tool"
    assert _thinking_configuration(model_id) == {"mode": "provider_default"}
    assert _request_timeout_seconds(model_id) == 600

    _, kwargs = _chat_completion_request_kwargs(mini_scenario, ["income_tax"], model_id)

    assert kwargs["tool_choice"] == {
        "type": "function",
        "function": {"name": ANSWER_FUNCTION_NAME},
    }
    assert [tool["function"]["name"] for tool in kwargs["tools"]] == [
        ANSWER_FUNCTION_NAME
    ]
    assert kwargs["max_completion_tokens"] == 16_384
    assert kwargs["timeout"] == 600
    assert "response_format" not in kwargs
    for reasoning_key in ("reasoning", "reasoning_effort", "thinking"):
        assert reasoning_key not in kwargs


def test_gemini_helium_probe_and_board_force_the_same_tool(mini_scenario):
    from policybench.eval_no_tools import (
        ANSWER_FUNCTION_NAME,
        _chat_completion_request_kwargs,
    )
    from policybench.onboard import _probe_request

    model_id = MODELS["gemini-helium"]
    variables = ["income_tax"]
    _, board = _chat_completion_request_kwargs(mini_scenario, variables, model_id)
    _, probe, _ = _probe_request(mini_scenario, variables, model_id, "tool")

    assert board == {**probe, "caching": True}
    assert board["tool_choice"] == {
        "type": "function",
        "function": {"name": ANSWER_FUNCTION_NAME},
    }
    assert [tool["function"]["name"] for tool in board["tools"]] == [
        ANSWER_FUNCTION_NAME
    ]
    assert board["timeout"] == 600
    assert board["max_completion_tokens"] == 16_384
    assert _thinking_configuration(model_id) == {"mode": "provider_default"}
    for key in ("reasoning", "reasoning_effort", "thinking", "response_format"):
        assert key not in board


def test_gemini_4_neon_request_forces_the_answer_tool_and_sets_no_reasoning(
    mini_scenario,
):
    """Gemini 4 Neon's card, written before the model's onboarding, takes
    Gemini 4 Hydrogen's contract, the board's forced answer tool; Google's
    model page lists function calling as supported, and in both
    two-household smokes every household answered every output through it.
    The request carries no reasoning parameter, so the model reasons at
    Google's default, high per Google's thinking guide, as Hydrogen does. It
    takes the card's 600s timeout, set by extrapolating measured rates to
    65,536 tokens, and the card's own starting budget, the 65,536-token
    ceiling: in the first smoke, at the Gemini family's 16,384, one
    household's first two requests ran out of budget with no usable output.
    The first request, an answers-only repair request and
    _initial_completion_budget_tokens, which the supervisor's and the resume
    sidecar's fingerprints both call, all give 65,536, so a length finish
    has no rung left."""
    from policybench.completion_budget import next_completion_budget
    from policybench.eval_no_tools import (
        ANSWER_FUNCTION_NAME,
        _answer_contract_for_model,
        _chat_completion_request_kwargs,
        _completion_budget_ceiling,
        _initial_completion_budget_tokens,
    )

    model_id = "gemini/gemini-4-neon"
    assert _answer_contract_for_model(model_id, env={}) == "tool"
    assert _thinking_configuration(model_id) == {"mode": "provider_default"}
    assert _request_timeout_seconds(model_id) == 600

    _, kwargs = _chat_completion_request_kwargs(mini_scenario, ["income_tax"], model_id)
    _, repair = _chat_completion_request_kwargs(
        mini_scenario,
        ["income_tax"],
        model_id,
        repair=True,
        include_explanations=False,
    )

    assert kwargs["tool_choice"] == {
        "type": "function",
        "function": {"name": ANSWER_FUNCTION_NAME},
    }
    assert [tool["function"]["name"] for tool in kwargs["tools"]] == [
        ANSWER_FUNCTION_NAME
    ]
    assert kwargs["max_completion_tokens"] == 65_536
    assert repair["max_completion_tokens"] == 65_536
    assert _initial_completion_budget_tokens(model_id, ["income_tax"]) == 65_536
    assert next_completion_budget(65_536, _completion_budget_ceiling(model_id)) is None
    assert kwargs["timeout"] == 600
    assert "response_format" not in kwargs
    for reasoning_key in ("reasoning", "reasoning_effort", "thinking"):
        assert reasoning_key not in kwargs


def test_ergo_request_forces_the_answer_tool_routes_to_bedrock_us_and_sets_no_reasoning(
    mini_scenario,
):
    """Amazon Ergo-1.0's onboarded card uses the forced answer tool with a
    600s timeout and 65,536-token starting budget. Amazon says the model always
    reasons and that a reasoning effort of none is an error, so the request
    carries no reasoning parameter, and no temperature or other sampling
    setting. Every request goes to OpenRouter's amazon-bedrock/us endpoint
    alone, with fallbacks off, and caches under a namespace that names that
    routing."""
    from policybench.eval_no_tools import (
        ANSWER_FUNCTION_NAME,
        _answer_contract_for_model,
        _chat_completion_request_kwargs,
        _initial_completion_budget_tokens,
    )

    model_id = "openrouter/amazon/ergo-1.0"
    routing = {
        "only": ["amazon-bedrock/us"],
        "allow_fallbacks": False,
        "require_parameters": True,
    }
    assert _answer_contract_for_model(model_id, env={}) == "tool"
    assert _thinking_configuration(model_id) == {"mode": "provider_default"}
    assert _request_timeout_seconds(model_id) == 600
    assert _initial_completion_budget_tokens(model_id, ["income_tax"]) == 65_536

    _, kwargs = _chat_completion_request_kwargs(mini_scenario, ["income_tax"], model_id)
    _, repair = _chat_completion_request_kwargs(
        mini_scenario,
        ["income_tax"],
        model_id,
        repair=True,
        include_explanations=False,
    )

    for request in (kwargs, repair):
        assert request["tool_choice"] == {
            "type": "function",
            "function": {"name": ANSWER_FUNCTION_NAME},
        }
        assert [tool["function"]["name"] for tool in request["tools"]] == [
            ANSWER_FUNCTION_NAME
        ]
        assert request["max_completion_tokens"] == 65_536
        assert request["timeout"] == 600
        assert request["extra_body"] == {"provider": routing}
        assert request["cache"]["namespace"].endswith(
            ":openrouter/amazon/ergo-1.0:openrouter_provider="
            + json.dumps(routing, sort_keys=True, separators=(",", ":"))
        )
        assert "response_format" not in request
        for unsent_key in (
            "reasoning",
            "reasoning_effort",
            "thinking",
            "temperature",
            "top_p",
            "seed",
        ):
            assert unsent_key not in request


# The gemini/ ids whose starting budget is the Gemini family's 16,384 tokens
# (GEMINI_JSON_MAX_COMPLETION_TOKENS): every gemini/ roster id and gemini/
# card that sets no completion_token_cap, and one card-less gemini/ id.
GEMINI_FAMILY_STARTING_BUDGET_IDS = (
    "gemini/gemini-2.5-flash",
    "gemini/gemini-3-flash-preview",
    "gemini/gemini-3.1-flash-lite-preview",
    "gemini/gemini-3.1-pro-preview",
    "gemini/gemini-3.5-flash",
    "gemini/gemini-3.5-flash-lite",
    "gemini/gemini-3.6-flash",
    "gemini/gemini-3.7-flash",
    "gemini/gemini-3.8-flash",
    "gemini/gemini-4-argon",
    "gemini/gemini-4-carbon",
    "gemini/gemini-4-hydrogen",
    "gemini/gemini-helium",
)
CARDLESS_GEMINI_ID = "gemini/gemini-2.5-flash"


def _gemini_card_ids() -> list[str]:
    from policybench.model_cards import MODEL_CARDS

    return sorted(
        model_id for model_id in MODEL_CARDS if model_id.startswith("gemini/")
    )


def test_every_gemini_id_has_a_pinned_starting_budget():
    """Every gemini/ roster id and gemini/ card is either pinned at the
    family's 16,384-token starting budget below or sets its own budget with
    completion_token_cap, so a new gemini/ row cannot skip both."""
    from policybench.model_cards import MODEL_CARDS, card_for

    gemini_ids = {
        model_id for model_id in MODELS.values() if model_id.startswith("gemini/")
    } | set(_gemini_card_ids())
    capped = {
        model_id
        for model_id in gemini_ids
        if MODEL_CARDS.get(model_id) is not None
        and MODEL_CARDS[model_id].completion_token_cap is not None
    }
    # Gemini 4 Neon starts at its 65,536-token ceiling (its own test above).
    assert capped == {"gemini/gemini-4-neon"}
    assert MODEL_CARDS["gemini/gemini-4-neon"].completion_token_cap == 65_536
    assert gemini_ids - capped == set(GEMINI_FAMILY_STARTING_BUDGET_IDS) - {
        CARDLESS_GEMINI_ID
    }
    assert card_for(CARDLESS_GEMINI_ID) is None


@pytest.mark.parametrize("model_id", GEMINI_FAMILY_STARTING_BUDGET_IDS)
def test_gemini_ids_without_a_card_budget_keep_the_family_starting_budget(
    model_id,
):
    """A gemini/ card's completion_token_cap leaves every other gemini/ id
    where it was: 16,384 tokens for 1, 3, 16 and 20 outputs, in the request
    controls with and without explanations (the board's requests and
    answers-only ones), and in the initial-budget helper with explanations.
    The supervisor's and the resume sidecar's fingerprints both call that
    helper, _initial_completion_budget_tokens."""
    from policybench.eval_no_tools import _initial_completion_budget_tokens

    for variable_count in (1, 3, 16, 20):
        variables = [f"v{i}" for i in range(variable_count)]
        for include_explanations in (True, False):
            assert _completion_controls(
                model_id,
                include_explanations=include_explanations,
                variables=variables,
            ) == {"max_completion_tokens": 16_384}
        assert _initial_completion_budget_tokens(model_id, variables) == 16_384


@pytest.mark.parametrize(
    ("cap", "ceiling", "expected"),
    [
        # Above the family's 16,384 and below the ceiling: the card's value.
        (24_576, 65_536, 24_576),
        # At the ceiling: the first request is the last rung.
        (65_536, 65_536, 65_536),
        # Above the ceiling: clamped to it, as for every card.
        (98_304, 65_536, 65_536),
    ],
)
def test_a_gemini_card_completion_token_cap_is_its_starting_budget(
    mini_scenario, monkeypatch, cap, ceiling, expected
):
    """A gemini/ card's completion_token_cap sets the budget of its first
    request and of its answers-only repair requests (base and cap both, as a
    thinking-budget card's does on other providers), clamped to the card's
    escalation ceiling."""
    from policybench.eval_no_tools import (
        _chat_completion_request_kwargs,
        _initial_completion_budget_tokens,
    )
    from policybench.model_cards import MODEL_CARDS, ModelCard

    model_id = "gemini/gemini-capped-test"
    monkeypatch.setitem(
        MODEL_CARDS,
        model_id,
        ModelCard(
            litellm_id=model_id,
            answer_contract="tool",
            request_timeout_seconds=600,
            thinking_budget=True,
            completion_token_cap=cap,
            provider_max_completion_tokens=ceiling,
        ),
    )

    _, first = _chat_completion_request_kwargs(mini_scenario, ["income_tax"], model_id)
    _, repair = _chat_completion_request_kwargs(
        mini_scenario,
        ["income_tax"],
        model_id,
        repair=True,
        include_explanations=False,
    )
    assert first["max_completion_tokens"] == expected
    assert repair["max_completion_tokens"] == expected
    for variable_count in (1, 3, 16, 20):
        variables = [f"v{i}" for i in range(variable_count)]
        for include_explanations in (True, False):
            assert _completion_controls(
                model_id,
                include_explanations=include_explanations,
                variables=variables,
            ) == {"max_completion_tokens": expected}
        assert _initial_completion_budget_tokens(model_id, variables) == expected


@pytest.mark.parametrize("model_id", _gemini_card_ids())
def test_every_gemini_card_reads_its_completion_token_cap(
    mini_scenario, monkeypatch, model_id
):
    """Fails if the gemini/ branch ignores the card: each gemini/ card, given
    a 24,576-token completion_token_cap (under every gemini/ ceiling), starts
    its first and answers-only repair requests at 24,576, not 16,384."""
    import dataclasses

    from policybench.eval_no_tools import (
        _chat_completion_request_kwargs,
        _completion_budget_ceiling,
    )
    from policybench.model_cards import MODEL_CARDS

    monkeypatch.setitem(
        MODEL_CARDS,
        model_id,
        dataclasses.replace(MODEL_CARDS[model_id], completion_token_cap=24_576),
    )
    assert _completion_budget_ceiling(model_id) >= 24_576

    _, first = _chat_completion_request_kwargs(mini_scenario, ["income_tax"], model_id)
    _, repair = _chat_completion_request_kwargs(
        mini_scenario,
        ["income_tax"],
        model_id,
        repair=True,
        include_explanations=False,
    )
    assert first["max_completion_tokens"] == 24_576
    assert repair["max_completion_tokens"] == 24_576


def test_a_gemini_card_completion_token_cap_reaches_the_probe_and_batch_requests(
    mini_scenario, monkeypatch
):
    """The onboarding gauntlet's probes and the Gemini batch body build their
    budget from the same controls, so they start at the card's value too."""
    from policybench import onboard
    from policybench.batch_eval import BatchUnit, GeminiBatchAdapter
    from policybench.model_cards import MODEL_CARDS, ModelCard

    model_id = "gemini/gemini-capped-test"
    monkeypatch.setitem(
        MODEL_CARDS,
        model_id,
        ModelCard(
            litellm_id=model_id,
            answer_contract="tool",
            thinking_budget=True,
            completion_token_cap=65_536,
            provider_max_completion_tokens=65_536,
        ),
    )

    for contract in ("tool", "json"):
        _, probe, _ = onboard._probe_request(
            mini_scenario, ["income_tax"], model_id, contract
        )
        assert probe["max_completion_tokens"] == 65_536
    body = GeminiBatchAdapter(client=MagicMock()).build_request_body(
        mini_scenario, BatchUnit(mini_scenario.id, ["income_tax"], 0), model_id
    )
    assert body["config"]["max_output_tokens"] == 65_536


@patch("policybench.eval_no_tools.completion")
def test_a_gemini_card_starting_at_its_ceiling_never_escalates(
    mock_completion, mini_scenario, monkeypatch
):
    """A first request at the ceiling is the only rung: a length finish with
    the outputs missing ends after one request, with no escalation and no
    repair request, and those outputs are recorded as
    budget_exhausted_at_ceiling."""
    from policybench.model_cards import MODEL_CARDS, ModelCard

    model_id = "gemini/gemini-capped-test"
    monkeypatch.setitem(
        MODEL_CARDS,
        model_id,
        ModelCard(
            litellm_id=model_id,
            answer_contract="tool",
            request_timeout_seconds=600,
            thinking_budget=True,
            completion_token_cap=65_536,
            provider_max_completion_tokens=65_536,
        ),
    )
    mock_completion.return_value = _chat_tool_response(
        None, finish_reason="length", completion_tokens=65_536
    )

    result = run_single_no_tools(mini_scenario, "income_tax", model_id)

    assert [
        call.kwargs["max_completion_tokens"] for call in mock_completion.call_args_list
    ] == [65_536]
    assert result["budget_escalation_count"] == 0
    assert result["failure_sources"] == {"income_tax": "budget_exhausted_at_ceiling"}


def test_claude_haiku_5_5_reasons_by_default_but_not_under_the_forced_tool():
    """Haiku 5.5 thinks when the request omits the thinking parameter, so it
    is a thinking-default Claude: provider-default thinking, the thinking
    class's 300s timeout and 16,384-token budget. It accepts the board's
    forced answer tool (Sonnet 5.5 and Opus 5.5 reject it), so its row runs
    the tool contract, under which Anthropic models skip thinking."""
    from policybench.eval_no_tools import (
        THINKING_DEFAULT_CLAUDE_MODELS,
        _answer_contract_for_model,
    )

    assert "claude-haiku-5-5" in THINKING_DEFAULT_CLAUDE_MODELS
    assert _thinking_configuration("claude-haiku-5-5") == {"mode": "provider_default"}
    assert _answer_contract_for_model("claude-haiku-5-5", env={}) == "tool"
    assert _request_timeout_seconds("claude-haiku-5-5") == 300


def test_gpt_55_uses_longer_full_output_timeout():
    """GPT-5.5 needs the longer frontier-model timeout on full prompts."""
    assert _request_timeout_seconds("gpt-5.5") == 60


def test_xai_models_use_longer_timeout():
    """xAI models need more than the generic 20s request timeout."""
    assert _request_timeout_seconds("xai/grok-4.3") == 420
    assert _request_timeout_seconds("xai/grok-4.20") == 420
    assert _request_timeout_seconds("xai/grok-4.1-fast") == 420


def test_format_error_redacts_before_truncation():
    # The userinfo delimiter would fall outside the stored 500 characters.
    error = RuntimeError(
        "RateLimitError\nhttps://user:" + "private" * 80 + "@host.test/path"
    )
    formatted = _format_error(error)
    assert formatted == "RuntimeError: RateLimitError https://[REDACTED]@host.test/path"
    assert is_retryable_provider_error_text(formatted)
    assert _format_error(ValueError("a" * 501)) == "ValueError: " + "a" * 500


def test_onboarding_redacts_probe_error_before_shortening():
    from policybench import onboard

    error = RuntimeError("authentication failed: Bearer " + "private" * 60)
    with patch.object(onboard, "_probe_request", side_effect=error):
        probe = onboard._run_probe("test", None, ["x"], "test", "tool")
    assert probe.environment_error
    assert probe.error == "RuntimeError: authentication failed: Bearer [REDACTED]"


def test_explanation_journal_redacts_provider_and_trace_errors(tmp_path):
    import asyncio

    from policybench import case_reference_explanations as explanations

    journal = tmp_path / "journal.jsonl"
    cases = [
        (
            explanations.CaseKey("us", "s", "snap"),
            {
                "scenario_summary": "household",
                "pe_variable": "snap",
                "reference_value": 1,
                "trace_text": trace,
            },
        )
        for trace in ("trace", "[trace unavailable: Bearer private-trace]")
    ]
    error = ValueError("Bearer private-key")
    with patch.object(litellm, "acompletion", side_effect=error):
        assert asyncio.run(explanations._run_batch(cases, 1, 2026, journal)) == 2
    errors = [json.loads(line)["error"] for line in journal.read_text().splitlines()]
    assert sorted(errors) == [
        "ValueError: Bearer [REDACTED]",
        "[trace unavailable: Bearer [REDACTED]]",
    ]


def test_provider_error_text_classification():
    """Stored provider failures should trigger orchestration retry, not scoring."""
    assert is_retryable_provider_error_text("BadGatewayError: upstream failed")
    assert is_retryable_provider_error_text("APIResponseValidationError: bad body")
    assert is_retryable_provider_error_text("RateLimitError: provider overloaded")
    assert not is_retryable_provider_error_text("RateLimitError: insufficient_quota")
    assert not is_retryable_provider_error_text(
        "Missing predictions after repair: income_tax"
    )


def test_request_wall_timeout_interrupts_hung_request(monkeypatch):
    """The local timeout should prevent a provider request from hanging the run."""
    monkeypatch.setattr(
        "policybench.eval_no_tools.REQUEST_WALL_TIMEOUT_GRACE_SECONDS", 0
    )
    monkeypatch.setattr("policybench.eval_no_tools.REQUEST_WALL_TIMEOUT_MULTIPLIER", 1)

    def slow_request(**_kwargs):
        time.sleep(1)

    with pytest.raises(RequestWallTimeoutError):
        _run_request_with_wall_timeout(slow_request, {"timeout": 0.05})


@patch(
    "policybench.eval_no_tools.litellm.cost_per_token",
    return_value=(0.003, 0.00156),
)
@patch("policybench.eval_no_tools.responses")
def test_run_single_no_tools_falls_back_to_litellm_cost_map(
    mock_responses,
    mock_cost_per_token,
    mini_scenario,
):
    """Responses cost should be reconstructed when the provider omits billed cost."""
    response = SimpleNamespace(
        output_text=(
            '{"outputs": {"federal_refundable_credits": {"value": 123, '
            '"explanation": "Low earnings qualify. value = 123"}}}'
        ),
        output=[
            SimpleNamespace(
                type="message",
                content=[
                    SimpleNamespace(
                        type="output_text",
                        text=(
                            '{"outputs": {"federal_refundable_credits": '
                            '{"value": 123, "explanation": '
                            '"Low earnings qualify. value = 123"}}}'
                        ),
                    )
                ],
            )
        ],
        usage=SimpleNamespace(
            input_tokens=9,
            output_tokens=2,
            total_tokens=11,
            input_tokens_details=SimpleNamespace(cached_tokens=0),
            output_tokens_details=SimpleNamespace(reasoning_tokens=1),
            cost=None,
        ),
    )
    mock_responses.return_value = response

    result = run_single_no_tools(mini_scenario, "federal_refundable_credits", "gpt-5.4")

    assert result["provider_reported_cost_usd"] is None
    assert result["reconstructed_cost_usd"] == 0.00456
    assert result["total_cost_usd"] == 0.00456
    assert result["cost_is_estimated"] is True
    assert result["estimated_cost_usd"] == 0.00456
    assert result["reasoning_tokens"] == 1
    mock_cost_per_token.assert_called_once_with(
        model="gpt-5.4",
        prompt_tokens=9,
        completion_tokens=2,
        cache_read_input_tokens=0,
        cache_creation_input_tokens=0,
    )


@patch("policybench.eval_no_tools.run_single_no_tools")
def test_run_no_tools_eval_skips_households_without_applicable_outputs(
    mock_run_single_no_tools,
    mini_scenario,
    rich_scenario,
    capsys,
    tmp_path,
    monkeypatch,
):
    monkeypatch.setattr(
        "policybench.eval_no_tools.resolve_policyengine_bundles",
        lambda countries, env=None: {},
    )
    variable = "child1_head_start_eligible"
    mock_run_single_no_tools.return_value = {
        "predictions": {variable: 0.0},
        "raw_response": None,
    }

    output_path = tmp_path / "predictions.csv"
    scenarios = [mini_scenario, rich_scenario]
    eval_options = {
        "models": {"gemini-3.1-pro-preview": "gemini/gemini-3.1-pro-preview"},
        "programs": ["person_head_start_eligible"],
        "output_path": str(output_path),
    }
    df = run_no_tools_eval(scenarios, **eval_options)

    mock_run_single_no_tools.assert_called_once()
    assert mock_run_single_no_tools.call_args.args[:2] == (rich_scenario, [variable])
    assert df["scenario_id"].tolist() == [rich_scenario.id]
    assert df["variable"].tolist() == [variable]
    metadata = json.loads((tmp_path / "predictions.csv.meta.json").read_text())
    assert metadata["policyengine_bundles"] == {}
    assert capsys.readouterr().out.rstrip().endswith("Progress: 1/1 (100%)")

    # Simulate stale checkpoint rows for a skipped household and an unrelated model.
    for stale_rows in (
        df.assign(scenario_id=mini_scenario.id),
        df.assign(model="stale-model"),
    ):
        stale_rows.to_csv(output_path, mode="a", header=False, index=False)

    mock_run_single_no_tools.reset_mock()
    run_no_tools_eval(scenarios, **eval_options)

    mock_run_single_no_tools.assert_not_called()
    assert capsys.readouterr().out.rstrip().endswith("Progress: 1/1 (100%)")


@pytest.mark.parametrize("with_family", [True, False])
@patch("policybench.eval_no_tools.run_single_no_tools")
def test_run_no_tools_eval_records_first_applicable_request_budget(
    mock_run_single_no_tools,
    mini_scenario,
    family_scenario,
    tmp_path,
    monkeypatch,
    with_family,
):
    monkeypatch.setattr(
        "policybench.eval_no_tools.resolve_policyengine_bundles",
        lambda countries, env=None: {},
    )
    monkeypatch.delenv("POLICYBENCH_TOOL_CHOICE", raising=False)
    monkeypatch.delenv("POLICYBENCH_CONTRACT_OVERRIDE", raising=False)

    def respond(_scenario, variables, _model_id, **_kwargs):
        return {"predictions": dict.fromkeys(variables, 0.0), "raw_response": None}

    mock_run_single_no_tools.side_effect = respond
    model_id = "gpt-5.4-nano"
    scenarios = [mini_scenario, family_scenario] if with_family else [mini_scenario]
    eval_options = {
        "models": {model_id: model_id},
        "programs": ["person_head_start_eligible", "person_early_head_start_eligible"],
        "output_path": str(tmp_path / "predictions.csv"),
        "include_explanations": False,
    }
    df = run_no_tools_eval(scenarios, **eval_options)

    metadata_path = tmp_path / "predictions.csv.meta.json"
    metadata = json.loads(metadata_path.read_text())
    assert metadata["scenario_count"] == len(scenarios)
    assert metadata["scenario_hash"] == _scenario_hash(scenarios)
    treatment = metadata["treatment"][model_id]
    budget_field = "initial_completion_budget_tokens"
    if not with_family:
        mock_run_single_no_tools.assert_not_called()
        assert df.empty
        assert treatment[budget_field] is None
        return

    mock_run_single_no_tools.assert_called_once()
    assert len(df) == 4
    _, request = _responses_request_kwargs(
        *mock_run_single_no_tools.call_args.args, include_explanations=False
    )
    assert treatment[budget_field] == request["max_output_tokens"] == 288

    treatment[budget_field] = 256
    metadata_path.write_text(json.dumps(metadata))
    mock_run_single_no_tools.reset_mock()
    with monkeypatch.context() as changed:
        changed.setattr(
            "policybench.eval_no_tools.MAX_REPAIR_ROUNDS",
            treatment["max_repair_rounds"] + 1,
        )
        with pytest.raises(ValueError, match="treatment"):
            run_no_tools_eval(scenarios, **eval_options)

    resumed = run_no_tools_eval(scenarios, **eval_options)
    mock_run_single_no_tools.assert_not_called()
    assert resumed["variable"].tolist() == df["variable"].tolist()
    resumed_metadata = json.loads(metadata_path.read_text())
    assert resumed_metadata["treatment"][model_id][budget_field] == 288


@patch("policybench.eval_no_tools.run_single_no_tools")
def test_run_no_tools_eval_skips_remaining_model_after_fatal_error(
    mock_run_single_no_tools,
    mini_scenario,
):
    """A fatal model error should not abort the whole benchmark."""
    auth_error = litellm.AuthenticationError(
        message="missing key",
        llm_provider="anthropic",
        model="claude-opus-4-6",
    )
    mock_run_single_no_tools.side_effect = auth_error

    df = run_no_tools_eval(
        [mini_scenario],
        models={"claude-opus-4.6": "claude-opus-4-6"},
        programs=["income_tax", "federal_refundable_credits"],
    )

    assert df.empty
    mock_run_single_no_tools.assert_called_once()


@patch("policybench.eval_no_tools.run_single_no_tools")
def test_run_no_tools_eval_stops_after_insufficient_quota(
    mock_run_single_no_tools,
    mini_scenario,
):
    """Quota exhaustion should stop instead of filling rows with API errors."""
    quota_error = litellm.RateLimitError(
        message="insufficient_quota: check billing details",
        llm_provider="openai",
        model="gpt-5.4-nano",
    )
    mock_run_single_no_tools.side_effect = quota_error

    df = run_no_tools_eval(
        [mini_scenario],
        models={"gpt-5.4-nano": "gpt-5.4-nano"},
        programs=["income_tax", "federal_refundable_credits"],
    )

    assert df.empty
    mock_run_single_no_tools.assert_called_once()


@patch("policybench.eval_no_tools.run_single_no_tools")
def test_run_no_tools_eval_reraises_provider_failures(
    mock_run_single_no_tools,
    mini_scenario,
):
    """Provider failures should fail the chunk process so orchestration retries it."""
    timeout_error = RequestWallTimeoutError("provider call exceeded wall timeout")
    mock_run_single_no_tools.side_effect = timeout_error

    with pytest.raises(RequestWallTimeoutError):
        run_no_tools_eval(
            [mini_scenario],
            models={"gpt-5.5": "gpt-5.5"},
            programs=["income_tax", "federal_refundable_credits"],
        )

    mock_run_single_no_tools.assert_called_once()


@patch("policybench.eval_no_tools.run_single_no_tools")
def test_run_no_tools_eval_reraises_litellm_provider_failures(
    mock_run_single_no_tools,
    mini_scenario,
):
    """LiteLLM server-side failures should also leave chunks retryable."""
    provider_error = litellm.BadGatewayError(
        message="upstream provider failed",
        llm_provider="anthropic",
        model="claude-sonnet-4-6",
    )
    mock_run_single_no_tools.side_effect = provider_error

    with pytest.raises(litellm.BadGatewayError):
        run_no_tools_eval(
            [mini_scenario],
            models={"claude-sonnet-4.6": "claude-sonnet-4-6"},
            programs=["income_tax"],
        )

    mock_run_single_no_tools.assert_called_once()


@patch("policybench.eval_no_tools.run_single_no_tools")
def test_run_no_tools_single_output_eval_reraises_provider_failures(
    mock_run_single_no_tools,
    mini_scenario,
):
    """Single-output ablations should also let orchestration retry provider failures."""
    timeout_error = RequestWallTimeoutError("provider call exceeded wall timeout")
    mock_run_single_no_tools.side_effect = timeout_error

    with pytest.raises(RequestWallTimeoutError):
        run_no_tools_single_output_eval(
            [mini_scenario],
            models={"gpt-5.5": "gpt-5.5"},
            programs=["income_tax"],
        )

    mock_run_single_no_tools.assert_called_once()


@patch("policybench.eval_no_tools.run_single_no_tools")
def test_run_no_tools_eval_resumes_from_existing_output(
    mock_run_single_no_tools,
    mini_scenario,
    tmp_path,
):
    """Existing rows should be loaded and skipped on resume."""
    output_path = tmp_path / "predictions.csv"
    pd = pytest.importorskip("pandas")
    pd.DataFrame(
        [
            {
                "model": "gpt-5.4",
                "scenario_id": "mini",
                "variable": "income_tax",
                "prediction": 123.0,
                "raw_response": "123",
                "error": None,
            }
        ]
    ).to_csv(output_path, index=False)
    _write_resume_sidecar(
        output_path,
        [mini_scenario],
        models={"gpt-5.4": "gpt-5.4"},
        programs=["income_tax", "federal_refundable_credits"],
    )

    mock_run_single_no_tools.return_value = {
        "predictions": {"income_tax": 123.0, "federal_refundable_credits": 456.0},
        "prediction": 123.0,
        "raw_response": "456",
        "error": None,
    }

    df = run_no_tools_eval(
        [mini_scenario],
        models={"gpt-5.4": "gpt-5.4"},
        programs=["income_tax", "federal_refundable_credits"],
        output_path=str(output_path),
    )

    assert len(df) == 2
    assert set(df["variable"]) == {"income_tax", "federal_refundable_credits"}
    assert df.loc[df["variable"] == "income_tax", "prediction"].iloc[0] == 123.0
    assert mock_run_single_no_tools.call_count == 1


@patch("policybench.eval_no_tools.run_single_no_tools")
def test_run_no_tools_eval_treats_empty_checkpoint_as_no_rows(
    mock_run_single_no_tools,
    mini_scenario,
    tmp_path,
):
    output_path = tmp_path / "predictions.csv"
    output_path.write_text("\n")
    _write_resume_sidecar(
        output_path,
        [mini_scenario],
        models={"gpt-5.4": "gpt-5.4"},
        programs=["income_tax"],
    )
    mock_run_single_no_tools.return_value = {
        "predictions": {"income_tax": 123.0},
        "prediction": 123.0,
        "raw_response": "123",
        "error": None,
    }

    df = run_no_tools_eval(
        [mini_scenario],
        models={"gpt-5.4": "gpt-5.4"},
        programs=["income_tax"],
        output_path=str(output_path),
    )

    assert len(df) == 1
    assert df["prediction"].tolist() == [123.0]
    mock_run_single_no_tools.assert_called_once()


@patch("policybench.eval_no_tools.run_single_no_tools")
def test_run_no_tools_eval_retries_rows_with_existing_errors(
    mock_run_single_no_tools,
    mini_scenario,
    tmp_path,
):
    """Error rows should not count as completed when resuming."""
    output_path = tmp_path / "predictions.csv"
    pd = pytest.importorskip("pandas")
    pd.DataFrame(
        [
            {
                "model": "gpt-5.4",
                "scenario_id": "mini",
                "variable": "income_tax",
                "prediction": None,
                "raw_response": None,
                "error": "AuthenticationError: missing key",
            },
            {
                "model": "gpt-5.4",
                "scenario_id": "mini",
                "variable": "federal_refundable_credits",
                "prediction": 456.0,
                "raw_response": "456",
                "error": None,
            },
        ]
    ).to_csv(output_path, index=False)
    _write_resume_sidecar(
        output_path,
        [mini_scenario],
        models={"gpt-5.4": "gpt-5.4"},
        programs=["income_tax", "federal_refundable_credits"],
    )

    mock_run_single_no_tools.return_value = {
        "predictions": {"income_tax": 123.0, "federal_refundable_credits": 456.0},
        "prediction": 123.0,
        "raw_response": "123",
        "error": None,
    }

    df = run_no_tools_eval(
        [mini_scenario],
        models={"gpt-5.4": "gpt-5.4"},
        programs=["income_tax", "federal_refundable_credits"],
        output_path=str(output_path),
    )

    assert len(df) == 2
    assert set(df["variable"]) == {"income_tax", "federal_refundable_credits"}
    assert df.loc[df["variable"] == "income_tax", "prediction"].iloc[0] == 123.0
    assert mock_run_single_no_tools.call_count == 1


@patch("policybench.eval_no_tools.run_single_no_tools")
def test_run_no_tools_eval_resumes_existing_model_contract_misses(
    mock_run_single_no_tools,
    mini_scenario,
    tmp_path,
):
    """Stored model output failures should not get extra attempts on resume."""
    output_path = tmp_path / "predictions.csv"
    pd = pytest.importorskip("pandas")
    pd.DataFrame(
        [
            {
                "model": "gpt-5.4",
                "scenario_id": "mini",
                "variable": "income_tax",
                "prediction": None,
                "explanation": "",
                "raw_response": '{"outputs": {}}',
                "error": "Missing predictions after repair: income_tax",
            },
            {
                "model": "gpt-5.4",
                "scenario_id": "mini",
                "variable": "federal_refundable_credits",
                "prediction": 456.0,
                "explanation": "Low earnings qualify. value = 456",
                "raw_response": "456",
                "error": None,
            },
        ]
    ).to_csv(output_path, index=False)
    _write_resume_sidecar(
        output_path,
        [mini_scenario],
        models={"gpt-5.4": "gpt-5.4"},
        programs=["income_tax", "federal_refundable_credits"],
    )

    df = run_no_tools_eval(
        [mini_scenario],
        models={"gpt-5.4": "gpt-5.4"},
        programs=["income_tax", "federal_refundable_credits"],
        output_path=str(output_path),
    )

    assert len(df) == 2
    assert df.loc[df["variable"] == "income_tax", "prediction"].isna().iloc[0]
    mock_run_single_no_tools.assert_not_called()


@patch("policybench.eval_no_tools.run_single_no_tools")
def test_run_no_tools_eval_retries_rows_with_missing_predictions(
    mock_run_single_no_tools,
    mini_scenario,
    tmp_path,
):
    """Rows without a parsed prediction should be retried on resume."""
    output_path = tmp_path / "predictions.csv"
    pd = pytest.importorskip("pandas")
    pd.DataFrame(
        [
            {
                "model": "gpt-5.4",
                "scenario_id": "mini",
                "variable": "income_tax",
                "prediction": None,
                "raw_response": '{"outputs":',
                "error": None,
            },
            {
                "model": "gpt-5.4",
                "scenario_id": "mini",
                "variable": "federal_refundable_credits",
                "prediction": 456.0,
                "raw_response": "456",
                "error": None,
            },
        ]
    ).to_csv(output_path, index=False)
    _write_resume_sidecar(
        output_path,
        [mini_scenario],
        models={"gpt-5.4": "gpt-5.4"},
        programs=["income_tax", "federal_refundable_credits"],
    )

    mock_run_single_no_tools.return_value = {
        "predictions": {"income_tax": 123.0, "federal_refundable_credits": 456.0},
        "prediction": 123.0,
        "raw_response": "123",
        "error": None,
    }

    df = run_no_tools_eval(
        [mini_scenario],
        models={"gpt-5.4": "gpt-5.4"},
        programs=["income_tax", "federal_refundable_credits"],
        output_path=str(output_path),
    )

    assert len(df) == 2
    assert df.loc[df["variable"] == "income_tax", "prediction"].iloc[0] == 123.0
    assert mock_run_single_no_tools.call_count == 1


@patch("policybench.eval_no_tools.run_single_no_tools")
def test_run_no_tools_eval_writes_resume_metadata(
    mock_run_single_no_tools,
    mini_scenario,
    tmp_path,
):
    """Each checkpointed output should include a metadata sidecar for safe resume."""
    output_path = tmp_path / "predictions.csv"
    mock_run_single_no_tools.return_value = {
        "predictions": {"income_tax": 123.0},
        "prediction": 123.0,
        "raw_response": "123",
        "error": None,
    }

    run_no_tools_eval(
        [mini_scenario],
        models={"gpt-5.4": "gpt-5.4"},
        programs=["income_tax"],
        output_path=str(output_path),
    )

    metadata_path = tmp_path / "predictions.csv.meta.json"
    assert metadata_path.exists()
    metadata = json.loads(metadata_path.read_text())
    assert metadata["task"] == "eval_no_tools_batch"
    assert metadata["scenario_count"] == 1
    assert metadata["programs"] == ["income_tax"]
    assert metadata["models"] == {"gpt-5.4": "gpt-5.4"}
    assert metadata["policyengine_bundles"]["us"]["model_package"] == "policyengine-us"
    assert metadata["response_contract"]["answer_function_name"] == "submit_outputs"
    assert (
        metadata["response_contract"]["response_shape"]
        == "outputs.{variable}.{value,explanation}"
    )
    assert len(metadata["response_contract"]["prompt_template_sha256"]) == 64
    assert metadata["completion_budget_escalation"] == {
        "default_ceiling": 128000,
        "model_ceilings": {"gpt-5.4": 128000},
        "strategy": "double_on_length_with_missing_payload",
    }


@patch("policybench.eval_no_tools.run_single_no_tools")
def test_run_no_tools_eval_rejects_existing_output_without_metadata(
    mock_run_single_no_tools,
    mini_scenario,
    tmp_path,
):
    """Existing CSVs without a sidecar should not be resumed silently."""
    output_path = tmp_path / "predictions.csv"
    pd = pytest.importorskip("pandas")
    pd.DataFrame(
        [
            {
                "model": "gpt-5.4",
                "scenario_id": "mini",
                "variable": "income_tax",
                "prediction": 123.0,
                "raw_response": "123",
                "error": None,
            }
        ]
    ).to_csv(output_path, index=False)

    with pytest.raises(ValueError, match="missing its resume metadata sidecar"):
        run_no_tools_eval(
            [mini_scenario],
            models={"gpt-5.4": "gpt-5.4"},
            programs=["income_tax"],
            output_path=str(output_path),
        )

    mock_run_single_no_tools.assert_not_called()


@patch("policybench.eval_no_tools.run_single_no_tools")
def test_run_no_tools_eval_rejects_mismatched_resume_metadata(
    mock_run_single_no_tools,
    mini_scenario,
    tmp_path,
):
    """A sidecar from a different benchmark configuration should fail fast."""
    output_path = tmp_path / "predictions.csv"
    pd = pytest.importorskip("pandas")
    pd.DataFrame(
        [
            {
                "model": "gpt-5.4",
                "scenario_id": "mini",
                "variable": "income_tax",
                "prediction": 123.0,
                "raw_response": "123",
                "error": None,
            }
        ]
    ).to_csv(output_path, index=False)
    metadata_path = tmp_path / "predictions.csv.meta.json"
    metadata_path.write_text(
        json.dumps(
            {
                "metadata_version": 1,
                "task": "eval_no_tools_batch",
                "run_id": None,
                "include_explanations": False,
                "scenario_count": 1,
                "scenario_hash": "different",
                "programs": ["income_tax"],
                "models": {"gpt-5.4": "gpt-5.4"},
                "policyengine_bundles": {"us": {"model_version": "different"}},
            }
        )
    )

    with pytest.raises(
        ValueError, match="does not match the requested benchmark settings"
    ):
        run_no_tools_eval(
            [mini_scenario],
            models={"gpt-5.4": "gpt-5.4"},
            programs=["income_tax"],
            output_path=str(output_path),
        )

    mock_run_single_no_tools.assert_not_called()


@patch("policybench.eval_no_tools.run_single_no_tools")
def test_run_no_tools_eval_includes_run_id(
    mock_run_single_no_tools,
    mini_scenario,
):
    """Repeated runs should stamp each output row with a run_id."""
    mock_run_single_no_tools.return_value = {
        "predictions": {"income_tax": 123.0},
        "prediction": 123.0,
        "raw_response": "123",
        "error": None,
    }

    df = run_no_tools_eval(
        [mini_scenario],
        models={"gpt-5.4": "gpt-5.4"},
        programs=["income_tax"],
        run_id="run_000",
    )

    assert df["run_id"].tolist() == ["run_000"]


@patch("policybench.eval_no_tools.run_single_no_tools")
def test_run_no_tools_eval_stores_required_explanations(
    mock_run_single_no_tools,
    mini_scenario,
):
    mock_run_single_no_tools.return_value = {
        "predictions": {"income_tax": 123.0},
        "explanations": {"income_tax": "Used wage income and filing status."},
        "prediction": 123.0,
        "raw_response": "123",
        "error": None,
    }

    df = run_no_tools_eval(
        [mini_scenario],
        models={"gpt-5.4": "gpt-5.4"},
        programs=["income_tax"],
    )

    assert df["explanation"].tolist() == ["Used wage income and filing status."]


@patch("policybench.eval_no_tools.run_single_no_tools")
def test_run_no_tools_single_output_eval_writes_one_row_per_call(
    mock_run_single_no_tools,
    mini_scenario,
    tmp_path,
):
    output_path = tmp_path / "predictions.csv"
    mock_run_single_no_tools.side_effect = [
        {
            "predictions": {"income_tax": 123.0},
            "explanations": {"income_tax": "Taxable wage income only."},
            "prediction": 123.0,
            "raw_response": "first",
            "error": None,
            "elapsed_seconds": 1.5,
            "prompt_tokens": 10,
            "completion_tokens": 5,
            "total_tokens": 15,
            "reasoning_tokens": 2,
            "cached_prompt_tokens": 0,
            "provider_reported_cost_usd": 0.01,
            "reconstructed_cost_usd": 0.01,
            "total_cost_usd": 0.01,
            "cost_is_estimated": False,
            "estimated_cost_usd": 0.01,
        },
        {
            "predictions": {"federal_refundable_credits": 456.0},
            "explanations": {
                "federal_refundable_credits": "Low earnings with one child."
            },
            "prediction": 456.0,
            "raw_response": "second",
            "error": None,
            "elapsed_seconds": 2.0,
            "prompt_tokens": 11,
            "completion_tokens": 6,
            "total_tokens": 17,
            "reasoning_tokens": 3,
            "cached_prompt_tokens": 0,
            "provider_reported_cost_usd": 0.02,
            "reconstructed_cost_usd": 0.02,
            "total_cost_usd": 0.02,
            "cost_is_estimated": False,
            "estimated_cost_usd": 0.02,
        },
    ]

    df = run_no_tools_single_output_eval(
        [mini_scenario],
        models={"gpt-5.4-mini": "gpt-5.4-mini"},
        programs=["income_tax", "federal_refundable_credits"],
        output_path=str(output_path),
    )

    assert len(df) == 2
    assert set(df["variable"]) == {"income_tax", "federal_refundable_credits"}
    assert set(df["explanation"]) == {
        "Taxable wage income only.",
        "Low earnings with one child.",
    }
    assert mock_run_single_no_tools.call_count == 2


@patch("policybench.eval_no_tools.run_single_no_tools")
def test_run_no_tools_single_output_eval_resumes_model_contract_misses(
    mock_run_single_no_tools,
    mini_scenario,
    tmp_path,
):
    output_path = tmp_path / "predictions.csv"
    pd = pytest.importorskip("pandas")
    pd.DataFrame(
        [
            {
                "model": "gpt-5.4-mini",
                "scenario_id": "mini",
                "variable": "income_tax",
                "prediction": None,
                "explanation": "",
                "raw_response": '{"outputs": {}}',
                "error": "Missing predictions after repair: income_tax",
            }
        ]
    ).to_csv(output_path, index=False)
    _write_resume_sidecar(
        output_path,
        [mini_scenario],
        models={"gpt-5.4-mini": "gpt-5.4-mini"},
        programs=["income_tax"],
        task="eval_no_tools_single_output",
    )

    df = run_no_tools_single_output_eval(
        [mini_scenario],
        models={"gpt-5.4-mini": "gpt-5.4-mini"},
        programs=["income_tax"],
        output_path=str(output_path),
    )

    assert len(df) == 1
    assert df["prediction"].isna().iloc[0]
    mock_run_single_no_tools.assert_not_called()


@patch("policybench.eval_no_tools.run_single_no_tools")
def test_run_no_tools_single_output_eval_treats_empty_checkpoint_as_no_rows(
    mock_run_single_no_tools,
    mini_scenario,
    tmp_path,
):
    output_path = tmp_path / "predictions.csv"
    output_path.write_text("\n")
    _write_resume_sidecar(
        output_path,
        [mini_scenario],
        models={"gpt-5.4-mini": "gpt-5.4-mini"},
        programs=["income_tax"],
        task="eval_no_tools_single_output",
    )
    mock_run_single_no_tools.return_value = {
        "predictions": {"income_tax": 123.0},
        "explanations": {"income_tax": "Taxable wage income only."},
        "prediction": 123.0,
        "raw_response": "123",
        "error": None,
    }

    df = run_no_tools_single_output_eval(
        [mini_scenario],
        models={"gpt-5.4-mini": "gpt-5.4-mini"},
        programs=["income_tax"],
        output_path=str(output_path),
    )

    assert len(df) == 1
    assert df["prediction"].tolist() == [123.0]
    mock_run_single_no_tools.assert_called_once()


@patch("policybench.eval_no_tools.run_no_tools_eval")
def test_run_repeated_no_tools_eval_writes_one_file_per_run(
    mock_run_no_tools_eval,
    mini_scenario,
    tmp_path,
):
    """Repeated evaluation should create separate artifacts and preserve run ids."""

    def fake_run(*args, **kwargs):
        pd = pytest.importorskip("pandas")
        frame = pd.DataFrame(
            [
                {
                    "run_id": kwargs["run_id"],
                    "model": "gpt-5.4",
                    "scenario_id": "mini",
                    "variable": "income_tax",
                    "prediction": 123.0,
                    "raw_response": "123",
                    "error": None,
                    "provider_response_id": f"resp-{kwargs['run_id']}",
                }
            ]
        )
        frame.to_csv(kwargs["output_path"], index=False)
        return frame

    mock_run_no_tools_eval.side_effect = fake_run

    df = run_repeated_no_tools_eval(
        [mini_scenario],
        repeats=2,
        output_dir=str(tmp_path),
        models={"gpt-5.4": "gpt-5.4"},
        programs=["income_tax"],
    )

    assert set(df["run_id"]) == {"run_000", "run_001"}
    assert (tmp_path / "run_000.csv").exists()
    assert (tmp_path / "run_001.csv").exists()


def test_load_repeated_predictions_adds_run_id_from_filename(tmp_path):
    """Repeated-run loader should infer run ids when the column is missing."""
    pd = pytest.importorskip("pandas")
    pd.DataFrame(
        [
            {
                "model": "gpt-5.4",
                "scenario_id": "mini",
                "variable": "income_tax",
                "prediction": 123.0,
            }
        ]
    ).to_csv(tmp_path / "run_000.csv", index=False)
    pd.DataFrame(
        [
            {
                "model": "gpt-5.4",
                "scenario_id": "mini",
                "variable": "income_tax",
                "prediction": 456.0,
                "run_id": "already_set",
            }
        ]
    ).to_csv(tmp_path / "run_001.csv", index=False)

    df = load_repeated_predictions(str(tmp_path))

    assert set(df["run_id"]) == {"run_000", "already_set"}


def test_load_repeated_predictions_keeps_only_run_ids_literal(tmp_path):
    (tmp_path / "runs.csv").write_text(
        "run_id,model,scenario_id,variable,prediction,notes\n"
        "NA,a,s1,snap,NA,NULL\n"
        "NULL,a,s1,snap,,ok\n"
        "001,a,s1,snap,100,\n"
    )

    frame = load_repeated_predictions(str(tmp_path))

    assert frame["run_id"].tolist() == ["NA", "NULL", "001"]
    assert frame["prediction"].isna().tolist() == [True, True, False]
    assert frame.loc[2, "prediction"] == 100
    assert frame["notes"].isna().tolist() == [True, False, True]


@pytest.mark.parametrize(
    "suffix", [",", ",   ", ""], ids=["empty", "spaces", "missing"]
)
def test_load_repeated_predictions_rejects_blank_run_id(tmp_path, suffix):
    (tmp_path / "broken.csv").write_text(
        "model,scenario_id,variable,prediction,run_id\n"
        "a,s1,snap,100,valid\n"
        f"a,s2,snap,100{suffix}\n"
    )

    with pytest.raises(ValueError, match=r"broken\.csv.*run_id"):
        load_repeated_predictions(str(tmp_path))


def test_tool_choice_env_override_flips_to_auto(mini_scenario, monkeypatch):
    """POLICYBENCH_TOOL_CHOICE=auto is the sensitivity-run escape hatch:
    Anthropic models skip thinking under a forced tool, so sensitivity runs
    need auto — while the default (canonical board) stays forced."""
    from policybench.eval_no_tools import _chat_completion_request_kwargs

    variables = ["snap"]

    _, forced = _chat_completion_request_kwargs(
        mini_scenario, variables, "claude-opus-5"
    )
    assert forced["tool_choice"]["function"]["name"] == "submit_outputs"

    monkeypatch.setenv("POLICYBENCH_TOOL_CHOICE", "auto")
    _, auto = _chat_completion_request_kwargs(mini_scenario, variables, "claude-opus-5")
    assert auto["tool_choice"] == "auto"
    assert auto["tools"], "the answer tool stays declared under auto"


def test_chunk_override_env_runs_whole_scenario(monkeypatch):
    """POLICYBENCH_CHUNK_OVERRIDE=none is the sensitivity-run sibling of the
    tool_choice knob: grandfathered chunked Claudes run whole-scenario so
    their sensitivity runs share the roster's request shape."""
    from policybench.eval_no_tools import _required_explanation_chunk_size

    assert _required_explanation_chunk_size("claude-fable-5", True) == 1

    monkeypatch.setenv("POLICYBENCH_CHUNK_OVERRIDE", "none")
    assert _required_explanation_chunk_size("claude-fable-5", True) is None
    assert _required_explanation_chunk_size("claude-sonnet-5", True) is None


def test_uk_prompt_states_role_specific_disability_and_birth_facts():
    scenario = Scenario(
        id="uk-disability",
        country="uk",
        state="WALES",
        filing_status=None,
        adults=[
            Person(
                name="adult1",
                age=73,
                employment_income=0.0,
                inputs={
                    "is_disabled_for_benefits": True,
                    "date_of_birth": 19530403.0,
                    "gender": "FEMALE",
                    "hours_worked": 1_820.0,
                },
            )
        ],
        children=[
            Person(
                name="child1",
                age=17,
                employment_income=0.0,
                inputs={
                    "is_disabled_for_benefits": True,
                    "current_education": "POST_SECONDARY",
                },
            ),
            Person(
                name="child2",
                age=19,
                employment_income=0.0,
                inputs={"current_education": "TERTIARY"},
            ),
        ],
        year=2026,
    )

    prompt = make_no_tools_batch_prompt(scenario, ["universal_credit"])

    assert (
        "- assessed as having limited capability for work and work-related "
        "activity (LCWRA); if entitled to Universal Credit, the award has "
        "included the LCWRA element since before 6 April 2026"
    ) in prompt
    assert (
        "- is disabled (lower rate disabled child addition in Universal Credit)"
    ) in prompt
    assert "is disabled for benefits" not in prompt
    assert "- date of birth: 3 April 1953" in prompt
    assert "- gender: Female" in prompt
    assert "- annual hours worked: 1,820" in prompt
    assert (
        "- current education: full-time non-advanced education (school or "
        "college, below higher-education level)"
    ) in prompt
    assert "- age when the current education or training began: 16" in prompt
    assert "- current education: advanced (higher) education" in prompt


@pytest.mark.slow
def test_pe_uk_gives_a_lone_lcwra_household_the_protected_health_element():
    """The UK prompt says LCWRA was held before 6 April 2026; check PE-UK agrees.

    PE-UK draws new-claimant status per benefit unit from a fixed seed. A
    household simulated alone takes the first draw, which is an existing
    claimant, so it gets more than the new-claimant rate. If PE-UK changes the
    draw, this fails and the prompt wording has to change with it.
    """
    from policyengine_uk import CountryTaxBenefitSystem

    from policybench.ground_truth import calculate_ground_truth

    scenario = Scenario(
        id="uk-lcwra",
        country="uk",
        state="NORTH_EAST",
        filing_status=None,
        adults=[
            Person(
                name="adult1",
                age=35,
                employment_income=0.0,
                inputs={"is_disabled_for_benefits": True},
            )
        ],
        household_inputs={"tenure_type": "OWNED_OUTRIGHT"},
        year=2026,
    )
    from policyengine_uk import Simulation

    sim = Simulation(situation=scenario.to_pe_uk_situation())
    lcwra = float(sim.calculate("uc_LCWRA_element", 2026)[0])
    new_claimant_monthly = float(
        CountryTaxBenefitSystem().parameters.gov.dwp.universal_credit.rebalancing.new_claimant_health_element(
            "2026-06-01"
        )
    )
    assert lcwra > new_claimant_monthly * 12
    reference = calculate_ground_truth([scenario], ["universal_credit"], year=2026)
    assert reference["value"].iloc[0] > 0
