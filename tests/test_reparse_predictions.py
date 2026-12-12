import json

import pandas as pd
import pytest

from policybench.reparse_predictions import (
    parse_serialized_response,
    reparse_predictions_frame,
)


def _tool_response(arguments: dict) -> str:
    return json.dumps(
        {
            "tool_calls": [
                {
                    "name": "submit_outputs",
                    "arguments": json.dumps(arguments),
                }
            ]
        }
    )


def test_parse_serialized_response_accepts_nested_outputs_string() -> None:
    raw_response = json.dumps(
        {
            "responses": [
                _tool_response(
                    {
                        "outputs": json.dumps(
                            {
                                "spouse_chip_eligible": {
                                    "value": 0,
                                    "explanation": (
                                        "Spouse is an adult, not CHIP eligible. "
                                        "value = 0"
                                    ),
                                }
                            }
                        )
                    }
                )
            ]
        }
    )

    predictions, explanations = parse_serialized_response(
        raw_response,
        ["spouse_chip_eligible"],
    )

    assert predictions == {"spouse_chip_eligible": 0.0}
    assert explanations == {
        "spouse_chip_eligible": "Spouse is an adult, not CHIP eligible. value = 0"
    }


def test_parse_serialized_response_recovers_complete_blocks_from_truncated_json() -> (
    None
):
    raw_response = json.dumps(
        {
            "responses": [
                (
                    '{"outputs":{"income_tax":{"value":4923,'
                    '"explanation":"Tax before credits. value = 4923"},'
                    '"federal_refundable_credits":{"value":0,'
                    '"explanation":"'
                )
            ]
        }
    )

    predictions, explanations = parse_serialized_response(
        raw_response,
        ["income_tax", "federal_refundable_credits"],
    )

    assert predictions == {
        "income_tax": 4923.0,
        "federal_refundable_credits": None,
    }
    assert explanations == {
        "income_tax": "Tax before credits. value = 4923",
        "federal_refundable_credits": None,
    }


def test_parse_serialized_response_recovers_nested_variable_blocks() -> None:
    raw_response = json.dumps(
        {
            "responses": [
                json.dumps(
                    {
                        "outputs": {
                            "income_tax": {
                                "value": 545.2,
                                "explanation": "Tax on earnings. value = 545.2",
                                "pension_credit": {
                                    "value": 0,
                                    "explanation": "Not old enough. value = 0",
                                },
                            }
                        }
                    }
                )
            ]
        }
    )

    predictions, explanations = parse_serialized_response(
        raw_response,
        ["income_tax", "pension_credit"],
    )

    assert predictions == {"income_tax": 545.2, "pension_credit": 0.0}
    assert explanations == {
        "income_tax": "Tax on earnings. value = 545.2",
        "pension_credit": "Not old enough. value = 0",
    }


def test_reparse_predictions_frame_updates_missing_values_from_raw_response() -> None:
    raw_response = json.dumps(
        {
            "chunked_responses": [
                {
                    "variables": ["spouse_chip_eligible"],
                    "raw_response": json.dumps(
                        {
                            "responses": [
                                _tool_response(
                                    {
                                        "outputs": json.dumps(
                                            {
                                                "spouse_chip_eligible": {
                                                    "value": 0,
                                                    "explanation": (
                                                        "Spouse is age 61, so not "
                                                        "CHIP eligible. value = 0"
                                                    ),
                                                }
                                            }
                                        )
                                    }
                                )
                            ]
                        }
                    ),
                }
            ]
        }
    )
    predictions = pd.DataFrame(
        [
            {
                "model": "claude-sonnet-4.6",
                "scenario_id": "scenario_000",
                "variable": "spouse_chip_eligible",
                "prediction": None,
                "explanation": None,
                "raw_response": raw_response,
                "error": (
                    "Missing predictions after repair: spouse_chip_eligible; "
                    "Missing explanations after repair: spouse_chip_eligible"
                ),
            }
        ]
    )

    reparsed = reparse_predictions_frame(predictions)

    assert reparsed["prediction"].iloc[0] == 0
    assert "age 61" in reparsed["explanation"].iloc[0]
    assert pd.isna(reparsed["error"].iloc[0])


@pytest.mark.parametrize("preserve_existing", [False, True])
def test_reparse_uses_the_response_for_each_chunk(preserve_existing) -> None:
    from tests.test_batch_eval import CHUNKED_MODEL

    first = _tool_response({"outputs": {"eitc": 12, "snap": 999}})
    second = _tool_response({"outputs": {"snap": 0, "eitc": 999}})
    predictions = pd.DataFrame(
        {
            "model": CHUNKED_MODEL,
            "scenario_id": "scenario_000",
            "variable": ["eitc", "snap"],
            "prediction": [None, None],
            "raw_response": [first, second],
        }
    )

    reparsed = reparse_predictions_frame(
        predictions, include_explanations=False, preserve_existing=preserve_existing
    )

    assert reparsed["prediction"].tolist() == [12, 0]
    assert reparsed["error"].isna().all()


def test_reparse_predictions_frame_keeps_existing_values_when_raw_is_unparsed() -> None:
    predictions = pd.DataFrame(
        [
            {
                "model": "gemini",
                "scenario_id": "scenario_000",
                "variable": "income_tax",
                "prediction": 123.0,
                "explanation": "Already parsed. value = 123",
                "raw_response": "provider-specific raw text",
                "error": None,
            }
        ]
    )

    reparsed = reparse_predictions_frame(predictions)

    assert reparsed["prediction"].iloc[0] == 123.0
    assert reparsed["explanation"].iloc[0] == "Already parsed. value = 123"
    assert pd.isna(reparsed["error"].iloc[0])


def test_reparse_updates_batch_provenance_so_rerun_reuses_csv(tmp_path) -> None:
    from policybench.batch_eval import run_batch_eval
    from policybench.reparse_predictions import reparse_prediction_file
    from policybench.scenarios import Person, Scenario
    from tests.test_batch_eval import MISSING, WHOLE_SCENARIO_MODEL, ScriptedAdapter

    scenario = Scenario(
        id="scenario_000",
        state="CA",
        filing_status="single",
        adults=[Person(name="adult1", age=30, employment_income=20_000.0)],
        children=[],
    )
    script = [
        {"eitc": {"value": 5.0, "explanation": "A. value = 5"}},
        MISSING,
        MISSING,
    ]
    adapter = ScriptedAdapter(script)
    run_kwargs = dict(
        scenarios=[scenario],
        programs=["eitc", "snap"],
        model_name=WHOLE_SCENARIO_MODEL,
        model_id=WHOLE_SCENARIO_MODEL,
        run_dir=tmp_path,
        adapter=adapter,
        poll_seconds=0,
        sleep=lambda _s: None,
        log=lambda *_a, **_k: None,
    )
    run_batch_eval(**run_kwargs)
    output = tmp_path / "by_model" / f"{WHOLE_SCENARIO_MODEL}.csv"
    before_bytes = output.read_bytes()

    changed = reparse_prediction_file(output)
    assert changed == 1
    assert output.read_bytes() != before_bytes

    status_calls = adapter.status_calls
    reused = run_batch_eval(**run_kwargs)
    assert adapter.status_calls == status_calls
    assert reused["error"].notna().any()

    # Refuses to certify an already-tampered batch CSV.
    output.write_bytes(output.read_bytes() + b"\n")

    with pytest.raises(ValueError, match="CSV sha256 differs"):
        reparse_prediction_file(output)

    # A malformed replacement must be refused before the CSV parser runs.
    output.write_bytes(b'prediction\n"unterminated\n')
    with pytest.raises(ValueError, match="CSV sha256 differs"):
        reparse_prediction_file(output)


@pytest.mark.parametrize("retry_reparse", [False, True])
def test_reparse_interruption_never_strands_valid_csv(
    tmp_path, monkeypatch, retry_reparse
) -> None:
    import os
    from pathlib import Path

    from policybench.batch_eval import run_batch_eval
    from policybench.reparse_predictions import reparse_prediction_file
    from policybench.scenarios import Person, Scenario
    from tests.test_batch_eval import MISSING, WHOLE_SCENARIO_MODEL, ScriptedAdapter

    scenario = Scenario(
        id="scenario_000",
        state="CA",
        filing_status="single",
        adults=[Person(name="adult1", age=30, employment_income=20_000.0)],
        children=[],
    )
    script = [
        {"eitc": {"value": 5.0, "explanation": "A. value = 5"}},
        MISSING,
        MISSING,
    ]

    # Case 1: crash on CSV rename (Phase 2) keeps old CSV verified for both
    # batch rerun and a retried reparse.
    dir1 = tmp_path / "phase2_crash"
    adapter1 = ScriptedAdapter(script)
    kwargs1 = dict(
        scenarios=[scenario],
        programs=["eitc", "snap"],
        model_name=WHOLE_SCENARIO_MODEL,
        model_id=WHOLE_SCENARIO_MODEL,
        run_dir=dir1,
        adapter=adapter1,
        poll_seconds=0,
        sleep=lambda _s: None,
        log=lambda *_a, **_k: None,
    )
    run_batch_eval(**kwargs1)
    output1 = dir1 / "by_model" / f"{WHOLE_SCENARIO_MODEL}.csv"
    real_replace = os.replace

    def fail_csv_replace(src, dst):
        if Path(dst) == output1:
            raise OSError("simulated crash before reparse CSV rename")
        return real_replace(src, dst)

    monkeypatch.setattr(os, "replace", fail_csv_replace)
    with pytest.raises(OSError, match="simulated crash"):
        reparse_prediction_file(output1)

    monkeypatch.setattr(os, "replace", real_replace)
    assert "pending_reparse" in json.loads(
        output1.with_suffix(".batch.json").read_text()
    )
    calls1 = adapter1.status_calls
    run_batch_eval(**kwargs1)
    assert adapter1.status_calls == calls1
    assert "pending_reparse" not in json.loads(
        output1.with_suffix(".batch.json").read_text()
    )
    assert reparse_prediction_file(output1) == 1

    # Case 2: crash on final provenance rename (Phase 3) leaves reparsed CSV on
    # disk and verified via pending_reparse; either retry can finalize it.
    dir2 = tmp_path / "phase3_crash"
    adapter2 = ScriptedAdapter(script)
    kwargs2 = dict(
        scenarios=[scenario],
        programs=["eitc", "snap"],
        model_name=WHOLE_SCENARIO_MODEL,
        model_id=WHOLE_SCENARIO_MODEL,
        run_dir=dir2,
        adapter=adapter2,
        poll_seconds=0,
        sleep=lambda _s: None,
        log=lambda *_a, **_k: None,
    )
    run_batch_eval(**kwargs2)
    output2 = dir2 / "by_model" / f"{WHOLE_SCENARIO_MODEL}.csv"
    prov2 = output2.with_suffix(".batch.json")
    prov_replaces = 0

    def fail_second_prov_replace(src, dst):
        nonlocal prov_replaces
        if Path(dst) == prov2:
            prov_replaces += 1
            if prov_replaces == 2:
                raise OSError("simulated crash after reparse CSV rename")
        return real_replace(src, dst)

    monkeypatch.setattr(os, "replace", fail_second_prov_replace)
    with pytest.raises(OSError, match="simulated crash"):
        reparse_prediction_file(output2)

    monkeypatch.setattr(os, "replace", real_replace)
    assert "pending_reparse" in json.loads(prov2.read_text())
    if retry_reparse:
        assert reparse_prediction_file(output2) == 0
        assert "pending_reparse" not in json.loads(prov2.read_text())
    calls2 = adapter2.status_calls
    reused2 = run_batch_eval(**kwargs2)
    assert adapter2.status_calls == calls2
    assert reused2["error"].notna().any()
    assert "pending_reparse" not in json.loads(prov2.read_text())


@pytest.mark.parametrize(
    ("initial_value", "repair_value"),
    [
        (123.0, 999.0),
        (float("nan"), 123.0),
        (float("inf"), 123.0),
        (float("-inf"), 123.0),
    ],
)
def test_reparse_preserves_batch_disagreement_value_on_rerun(
    tmp_path, initial_value, repair_value
) -> None:
    from policybench.batch_eval import run_batch_eval
    from policybench.reparse_predictions import reparse_prediction_file
    from policybench.scenarios import Person, Scenario
    from tests.test_batch_eval import ERROR, WHOLE_SCENARIO_MODEL, ScriptedAdapter

    scenario = Scenario(
        id="scenario_000",
        state="CA",
        filing_status="single",
        adults=[Person(name="adult1", age=30, employment_income=20_000.0)],
        children=[],
    )
    script = [
        {"eitc": {"value": initial_value, "explanation": "No terminal value."}},
        {"eitc": {"value": repair_value, "explanation": "Recomputed. value = 999"}},
        ERROR,
    ]
    adapter = ScriptedAdapter(script)
    run_kwargs = dict(
        scenarios=[scenario],
        programs=["eitc", "snap"],
        model_name=WHOLE_SCENARIO_MODEL,
        model_id=WHOLE_SCENARIO_MODEL,
        run_dir=tmp_path,
        adapter=adapter,
        poll_seconds=0,
        sleep=lambda _s: None,
        log=lambda *_a, **_k: None,
    )
    first = run_batch_eval(**run_kwargs)
    eitc_first = first.loc[first["variable"] == "eitc"].iloc[0]
    assert eitc_first["prediction"] == 123.0
    assert eitc_first["explanation"] == "Recomputed. value = 999"

    # Also reparse the cell a pre-fix runner would have saved.
    legacy = first.copy()
    legacy.loc[legacy["variable"] == "eitc", "prediction"] = initial_value
    reparsed = reparse_predictions_frame(legacy, preserve_existing=True)
    assert reparsed.loc[reparsed["variable"] == "eitc", "prediction"].iloc[0] == 123.0

    output = tmp_path / "by_model" / f"{WHOLE_SCENARIO_MODEL}.csv"
    before_bytes = output.read_bytes()
    assert reparse_prediction_file(output) == 1
    assert output.read_bytes() != before_bytes

    status_calls = adapter.status_calls
    rerun = run_batch_eval(**run_kwargs)
    assert adapter.status_calls == status_calls
    eitc_rerun = rerun.loc[rerun["variable"] == "eitc"].iloc[0]
    assert eitc_rerun["prediction"] == 123.0
    assert eitc_rerun["explanation"] == "Recomputed. value = 999"
