"""Properties of saved answers, from the response and repair contracts.

* extract_number preserves signed cents in standalone plain, grouped and dollar amounts.
* parse_serialized_response distinguishes missing answers and refusals from zero.
* extract_number and parse_serialized_response ignore numbers in prose.
* parse_serialized_response distinguishes numeric eligibility flags from JSON booleans.
* parse_serialized_response prefers a usable structured number to any trailer and
  falls back to the terminal value when the structured field is unusable.
* parse_serialized_response treats integers beyond float range as unusable answers.
* parse_serialized_response with preserve_first keeps the first usable value and
  first usable explanation independently across any sequence of repair attempts.
* parse_serialized_response limits each saved chunk to its requested variables.
* reparse_predictions_frame retains any saved amount when raw prose gives no answer.
* reparse_predictions_frame fills holes in saved batches without replacing valid
  values, and a second pass on the same responses changes nothing.
* reparse_predictions_frame recovers each batch unit's answers from its own raw
  response, even when several units share a model and household.
"""

import json
import string

import pandas as pd
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from policybench.batch_eval import BatchUnit, rows_from_unit
from policybench.eval_no_tools import (
    _combine_raw_responses,
    _serialize_response_payload,
    extract_number,
    extract_predictions,
)
from policybench.reparse_predictions import (
    parse_serialized_response,
    reparse_predictions_frame,
)
from tests.test_batch_eval import CHUNKED_MODEL, _answer_tool_call

amounts = st.integers(-1_000_000, 1_000_000)


def _answer(outputs):
    return _serialize_response_payload(None, tool_calls=[_answer_tool_call(outputs)])


@settings(max_examples=200, deadline=None, derandomize=True)
@given(cents=st.integers(-100_000_000, 100_000_000))
def test_standalone_amounts(cents):
    dollars, fraction = divmod(abs(cents), 100)
    sign = "-" if cents < 0 else ""
    plain = f"{sign}{dollars}.{fraction:02}"
    grouped = f"{sign}{dollars:,}.{fraction:02}"
    for token in (plain, grouped, f"${grouped}"):
        assert extract_number(token) == cents / 100
        predictions, _ = parse_serialized_response(
            _answer({"income_tax": {"value": token}}), ["income_tax"]
        )
        assert predictions == {"income_tax": cents / 100}


@pytest.mark.parametrize("raw", [None, "", "  ", "I cannot answer.", "unknown", "{}"])
def test_missing_is_distinct_from_zero(raw):
    assert parse_serialized_response(raw, ["eitc"]) == ({"eitc": None}, {"eitc": None})


@settings(max_examples=200, deadline=None, derandomize=True)
@given(words=st.text(string.ascii_letters + " \n", max_size=80), amount=amounts)
def test_numbers_in_prose_are_not_answers(words, amount):
    prose = f"Income: ${amount:,}. {words}"
    assert extract_number(prose) is None
    for raw in (prose, _answer({"eitc": {"value": prose, "explanation": prose}})):
        assert parse_serialized_response(raw, ["eitc"]) == (
            {"eitc": None},
            {"eitc": None},
        )


@pytest.mark.parametrize(
    "value, expected", [(0, 0.0), (1, 1.0), (False, None), (True, None), (None, None)]
)
def test_numeric_eligibility_flags(value, expected):
    variable = "head_medicare_eligible"
    raw = _answer({variable: {"value": value}})
    predictions, _ = parse_serialized_response(raw, [variable])
    assert predictions == {variable: expected}


@settings(max_examples=200, deadline=None, derandomize=True)
@given(value=st.one_of(amounts, st.none(), st.just("unknown")), trailer=amounts)
def test_structured_value_precedes_explanation(value, trailer):
    explanation = f"Estimate. value = {trailer}"
    outputs = {"eitc": {"value": value, "explanation": explanation}}
    expected = value if isinstance(value, int) else trailer
    for raw in (json.dumps({"outputs": outputs}), _answer(outputs)):
        assert parse_serialized_response(raw, ["eitc"]) == (
            {"eitc": expected},
            {"eitc": explanation},
        )


def test_tool_call_overflow_keeps_other_answers():
    outputs = {"eitc": {"value": 10**309}, "snap": {"value": 0}}
    predictions = extract_predictions(
        content=None,
        variables=["eitc", "snap"],
        tool_calls=[_answer_tool_call(outputs)],
    )
    assert predictions == {"eitc": None, "snap": 0.0}


@settings(max_examples=200, deadline=None, derandomize=True)
@given(exponent=st.integers(309, 400))
def test_unrepresentable_integer_is_missing(exponent):
    raw = _answer({"eitc": {"value": 10**exponent}})
    assert parse_serialized_response(raw, ["eitc"]) == ({"eitc": None}, {"eitc": None})


@settings(max_examples=200, deadline=None, derandomize=True)
@given(
    attempts=st.lists(
        st.tuples(st.none() | amounts, st.none() | amounts), min_size=1, max_size=5
    )
)
def test_repair_keeps_first_usable_cells(attempts):
    responses = []
    values = []
    explanations = []
    for value, trailer in attempts:
        entry = {"value": value}
        if trailer is not None:
            entry["explanation"] = f"Estimate. value = {trailer}"
            explanations.append(entry["explanation"])
        if value is not None or trailer is not None:
            values.append(value if value is not None else trailer)
        responses.append(_answer({"eitc": entry}))

    raw = _combine_raw_responses(responses)
    assert parse_serialized_response(raw, ["eitc"], preserve_first=True) == (
        {"eitc": values[0] if values else None},
        {"eitc": explanations[0] if explanations else None},
    )


@settings(max_examples=200, deadline=None, derandomize=True)
@given(eitc=amounts, snap=amounts, stray=amounts)
def test_chunks_only_supply_their_requested_variables(eitc, snap, stray):
    chunks = [
        {"variables": ["eitc"], "raw_response": _answer({"eitc": eitc})},
        {
            "variables": ["snap"],
            "raw_response": _answer({"snap": snap, "eitc": stray}),
        },
    ]
    raw = json.dumps({"chunked_responses": chunks})
    predictions, _ = parse_serialized_response(raw, ["eitc", "snap"])
    assert predictions == {"eitc": eitc, "snap": snap}


def _batch_rows(index, outputs, saved):
    return rows_from_unit(
        model_name=CHUNKED_MODEL,
        model_id=CHUNKED_MODEL,
        unit=BatchUnit("scenario_000", list(outputs), index),
        predictions=saved,
        explanations={},
        raw_response=_answer(outputs),
        error=None,
        result=None,
    )


@settings(max_examples=200, deadline=None, derandomize=True)
@given(saved=amounts, incoming=amounts, missing=amounts)
def test_batch_reparse_is_idempotent(saved, incoming, missing):
    outputs = {
        "eitc": {"value": incoming},
        "snap": {"value": missing, "explanation": f"Estimate. value = {missing}"},
    }
    frame = pd.DataFrame(_batch_rows(0, outputs, {"eitc": saved}))
    original = frame.copy()
    repaired = reparse_predictions_frame(frame, preserve_existing=True)
    assert repaired.set_index("variable")["prediction"].to_dict() == {
        "eitc": saved,
        "snap": missing,
    }
    assert repaired["error"].notna().tolist() == [True, False]
    pd.testing.assert_frame_equal(frame, original)
    pd.testing.assert_frame_equal(
        reparse_predictions_frame(repaired, preserve_existing=True), repaired
    )


@settings(max_examples=200, deadline=None, derandomize=True)
@given(eitc=amounts, snap=amounts)
def test_each_batch_unit_recovers_its_own_answer(eitc, snap):
    rows = _batch_rows(0, {"eitc": {"value": eitc}}, {})
    rows += _batch_rows(1, {"snap": {"value": snap}}, {})
    repaired = reparse_predictions_frame(pd.DataFrame(rows), preserve_existing=True)
    assert repaired["prediction"].tolist() == [eitc, snap]


@pytest.mark.parametrize("preserve_existing", [False, True])
def test_batch_reparse_ignores_answers_for_other_units(preserve_existing):
    first = _answer({"eitc": 12, "snap": 999, "income_tax": 999})
    second = _answer({"snap": 0, "eitc": 999})
    frame = pd.DataFrame(
        {
            "model": CHUNKED_MODEL,
            "scenario_id": "scenario_000",
            "variable": ["eitc", "snap", "income_tax"],
            "prediction": [None, None, 42],
            "raw_response": [first, second, None],
        }
    )
    repaired = reparse_predictions_frame(
        frame, include_explanations=False, preserve_existing=preserve_existing
    )
    assert repaired["prediction"].tolist() == [12, 0, 42]
    assert repaired["error"].isna().all()


@settings(max_examples=200, deadline=None, derandomize=True)
@given(saved=amounts, incidental=amounts)
def test_unreadable_response_does_not_erase_saved_amount(saved, incidental):
    frame = pd.DataFrame(_batch_rows(0, {"eitc": None}, {"eitc": saved}))
    frame["raw_response"] = f"Household income: ${incidental:,}."
    repaired = reparse_predictions_frame(frame)
    assert repaired.at[0, "prediction"] == saved
